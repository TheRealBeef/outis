"""Asset check sheets and style contact grids (real cutout renders, so they match scenes).

``check_sheet(raw)`` -> (picture, issues): for one asset: every view, the rest pose, three poses, a motion strip
(walk / hop / sway / state change by kind template), the named states, its real size next to a reference person,
the rest pose and poses again on a dark ground, and the self-check list (rigs.validate_rig errors,
assets.check, asset_styles.check). ``contact_grid(raws)`` -> one picture of many assets side by side on light and
dark (a style family at a glance). Used by visual-tool action=check_rig and scripts/dev/assets/. No storage.
"""
from __future__ import annotations

import copy
import io
import textwrap
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C

POSES = {
    "biped": (("crouch", 0.6), ("jump", 0.45), ("wave", 0.5)),
    "quadruped": (("crouch", 0.6), ("jump", 0.45), ("look_around", 1.0)),
    "bird": (("crouch", 0.6), ("jump", 0.45), ("flap", 0.1)),
    "fish": (("swim", 0.25), ("swim", 0.75), ("flinch", 0.3)),
    "snake": (("slither", 0.3), ("slither", 0.8), ("flinch", 0.3)),
    "plant": (("sway", 0.75), ("sway", 2.25), ("tremble", 0.05)),
}
MOTION = {"biped": "walk", "quadruped": "", "bird": "fly", "fish": "swim", "snake": "slither",
          "plant": "sway"}
GESTURES = {"biped": (("wave", 0.5), ("wave", 0.75), ("jump", 0.45))}  # poses whose hand must clear the face
_FOLLOW = {"follow": "asset", "lag": 0, "lead_room": 0, "bounds": "none"}
PAIR_START = 0.5
_ID = "asset"


def _font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _shot(raw: Dict[str, Any], *, t: float = 0.0, beats: Sequence[Dict[str, Any]] = (), extra: Optional[Dict] = None,
          cast: Optional[List[Dict[str, Any]]] = None, px: int = C.ASSET_SHEET_RENDER_PX, wide: float = 1.0,
          theme: str = "light", camera: Any = False):
    """One transparent still of the asset (cropped to what was drawn) and the engine's notes; ``theme`` decides
    theme-token colours (an icon line in "text" turns light on dark); ``camera`` _FOLLOW keeps a travelling clip
    in frame."""
    from PIL import Image
    from src.gallery.visuals import render
    char = {"id": _ID, "rig": raw, "at": "centre", "scale": "huge", "shadow": True, "blink": False, "vary": False,
            **(extra or {})}
    spec = {"recipe": "cutout", "still": t, "width": round(px * wide), "height": px, "scenery": "none",
            "background": "none", "captions": False, "camera": camera, "characters": cast or [char],
            "beats": list(beats)}
    v = render("recipe", spec, fmt="png", scale=1.0, theme=theme)
    im = Image.open(io.BytesIO(v.png)).convert("RGBA")
    box = im.getchannel("A").getbbox()
    return (im.crop(box) if box else im.crop((0, 0, 4, 4))), list(getattr(v, "notes", None) or [])


def _clip_len(name: str) -> float:
    from src.gallery.visuals import motions as M
    clip = M.builtin(name)
    return float(clip["length"]) if clip else 1.0


def plan(rig: Dict[str, Any]) -> Dict[str, Any]:
    """What the sheet shows for a validated rig: views, poses, motion clip, states."""
    from src.gallery.visuals import assets as AS
    tpl = AS.template_of(rig)
    drawn = (rig.get("asset") or {}).get("drawn", "side")
    views = [drawn] + [v for v in C.ASSET_VIEWS if v != drawn and v in (rig.get("views") or {})]
    motion = MOTION.get(tpl)
    if motion == "":
        motion = rig.get("gait") or "walk"
    states = [s for s in (rig.get("states") or {}) if not AS._per_view_name(s, rig.get("states") or {})]
    motion_state = ""
    if not motion:
        from src.gallery.visuals import prop_motion as PM
        own, motion_state = PM.default_motion(rig)
        motion = own or motion
    from src.gallery.visuals import prop_motion as PM
    if not motion and not PM.motion_off(rig):
        from src.gallery.visuals import motions as M
        stds = {p.get("std") or p["id"] for p in rig.get("parts") or []}
        if tpl == "vehicle_wheeled" and M.builtin("drive"):
            motion = "drive"
        elif "prop" in stds and len(states) < 2:
            motion = "sway"
    return {"template": tpl, "views": views, "poses": list(POSES.get(tpl, ())), "motion": motion,
            "states": states, "motion_state": motion_state}


def issues(raw: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """(validated rig or None, the self-check list: validation errors, asset check, style rules)."""
    from src.gallery.visuals import asset_styles as ST
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    rig, errors = R.validate_rig(copy.deepcopy(raw))
    if errors:
        return None, [f"rig: {e}" for e in errors]
    from src.gallery.visuals import asset_shape as SC
    return rig, ([f"asset: {x}" for x in AS.check(rig)] + [f"style: {x}" for x in ST.check(rig)]
                 + [f"sheet: {x}" for x in sheet_checks(rig)] + [f"shape: {x}" for x in SC.shape_flags(rig)[0]])


def _part_box(rig: Dict[str, Any], T: Dict[str, Any], pid: str) -> Optional[Tuple[float, float, float, float]]:
    from src.gallery.visuals import rigs as R
    p = next((q for q in rig["parts"] if q["id"] == pid), None)
    if p is None or pid not in T:
        return None
    pts = [R.apply(T[pid], x, y) for pp, _c in R._all_points(p["drawing"]) for x, y in pp]
    if not pts:
        return None
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _engine_clears(rig: Dict[str, Any], T: Dict[str, Any], pose: Dict[str, Any], root: Dict[str, Any],
                   hand: str) -> bool:
    """pose_read (what renders use) reads this arm clear of the head, or its fix pass clears it in a library
    gesture, so renders never show it: not an asset fault."""
    from src.gallery.visuals import pose_read as PR
    side = hand[-2:]
    try:
        faults = [f for f in PR.frame_faults(rig, T, pose) if f["rule"] == "limb_head" and f["limb"].endswith(side)]
        fr = {"pose": pose, "root": root, "T": T}
        return all(PR.clearing_turn(rig, fr, f) is not None for f in faults)
    except Exception:  # noqa: BLE001
        return False


def sheet_checks(rig: Dict[str, Any]) -> List[str]:
    """What the picture rows show but the asset / style checks miss: a hand over the face in a gesture pose, a
    drawing out of proportion with size_cm, views that change the size, creatures that cannot blink, variant
    drawings missing a view."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import rigs as R
    out: List[str] = []
    tpl = AS.template_of(rig)
    meta = rig.get("asset") or {}
    by_std = {p.get("std"): p["id"] for p in rig["parts"] if p.get("std")}
    head = by_std.get("head")
    gviews: List[Tuple[str, Dict[str, Any]]] = [("", rig)] if GESTURES.get(tpl) and head else []
    for view in (rig.get("views") or {}) if gviews else ():
        try:
            gviews.append((view, AS.prepare(rig, {"view": view}, "view")[0]))
        except Exception:
            continue
    for view, vr in gviews:
        for clip_name, t in GESTURES.get(tpl, ()):
            clip = M.builtin(clip_name)
            if not clip:
                continue
            b = M.retarget(clip, vr)
            pose, root = M.sample(b, (t / clip["length"]) % 1.0, t, M.param_env(clip, {}))
            T = R.pose_transforms(vr, {**pose, "__root__": root})
            hb = _part_box(vr, T, head)
            if hb:
                hb = (hb[0], hb[1] + 0.4 * (hb[3] - hb[1]), hb[2], hb[3])
            for hand in ("hand_r", "hand_l"):
                box = _part_box(vr, T, by_std.get(hand, "")) if by_std.get(hand) else None
                if not (box and hb):
                    continue
                ix = max(0.0, min(box[2], hb[2]) - max(box[0], hb[0]))
                iy = max(0.0, min(box[3], hb[3]) - max(box[1], hb[1]))
                area = max(1e-6, (box[2] - box[0]) * (box[3] - box[1]))
                if ix * iy / area > 0.35 and not _engine_clears(vr, T, pose, root, hand):
                    out.append(f"pose {clip_name} {t:g}s{f' ({view} view)' if view else ''}: {hand} is over the "
                               "head (reads as eating / coughing): longer arms or shoulders out and down so a raised "
                               "forearm clears the head")
                    break
    from src.gallery.visuals import assets as _AS
    x0, y0, x1, y1 = _AS.fit_box(rig)
    w0, h0 = max(1.0, x1 - x0), max(1.0, y1 - y0)
    cm = meta.get("size_cm") or {}
    drawn = meta.get("drawn", "side")
    if cm.get("w") and cm.get("h"):
        real, got = cm["w"] / cm["h"], w0 / h0
        if abs(got / real - 1) > 0.25:
            out.append(f"size_cm w/h {real:.2f} but the {drawn} drawing is {got:.2f} wide per tall: draw it to "
                       f"proportion, or give size_cm the squashed w (about {cm['h'] * got:.0f})")
    for view in (rig.get("views") or {}):
        try:
            vr, _e, _n = AS.prepare(rig, {"view": view}, "view")
        except Exception:
            continue
        a0, b0, a1, b1 = R.bounds(vr)
        vw, vh = max(1.0, a1 - a0), max(1.0, b1 - b0)
        if abs(vh / h0 - 1) > 0.15:
            out.append(f"view {view} is {vh / h0:.2f} x the {drawn} view's height (the asset grows or shrinks "
                       "when it turns): same height in every view")
        if view == "front" and drawn == "side" and cm.get("w") and cm.get("h"):
            depth = cm.get("d")
            if depth is None:
                if vw > 0.8 * w0 and cm["w"] > 1.6 * cm["h"]:
                    out.append(f"view front is {vw / w0:.2f} x the side view's width for a long thing: draw it "
                               "at its real width (give size_cm.d, the depth in cm)")
            else:
                head = _head_width(vr)
                want = max(depth / cm["h"], head / vh)
                if abs((vw / vh) / want - 1) > C.ASSET_FRONT_WIDTH_TOLERANCE:
                    out.append(f"view front is {vw / vh:.2f} wide per tall but the real depth (size_cm d/h "
                               f"{depth / cm['h']:.2f}) and its head ({head / vh:.2f}) want about {want:.2f}: "
                               "redraw the front body to that width (d stays the real depth in cm, never the "
                               "drawn width)")
    from src.gallery.visuals import asset_styles as ST
    sheet = ST.load(meta.get("style")) if meta.get("style") else None
    if tpl in ("biped", "quadruped", "bird", "fish", "snake") and (sheet or {}).get("blink"):
        eyes = [p for p in rig["parts"] if p.get("std") in ("eye_l", "eye_r")]
        if eyes and not any("closed" in (p.get("swaps") or {}) for p in eyes):
            out.append("eyes: no \"closed\" drawing on eye_r / eye_l, so it never blinks (add one, and "
                       "\"closed_<view>\" for each view that redraws the eye)")
        for view, ps in (rig.get("views") or {}).items():
            redrawn = {pid for pid, props in AS._per_part(rig, ps).items() if props.get("swap")}
            lack = [p["id"] for p in eyes if p["id"] in redrawn and "closed" in (p.get("swaps") or {})
                    and f"closed_{view}" not in p["swaps"]]
            if lack:
                out.append(f"eyes: no \"closed_{view}\" drawing on {', '.join(lack)} (no blink in the {view} view)")
    return out + tail_taper(rig) + head_turn_reveal(rig)


def _head_width(vr: Dict[str, Any]) -> float:
    """The drawn width of the head and everything on it (ears, tufts) in a prepared view."""
    from src.gallery.visuals import pose_read as PR
    from src.gallery.visuals import rigs as R
    head = next((p["id"] for p in vr["parts"] if (p.get("std") or p["id"]) == "head"), None)
    if head is None:
        return 0.0
    ids = set(PR._desc(vr, head))
    parts = [p for p in vr["parts"] if p["id"] in ids]
    if not any(p.get("drawing") for p in parts):
        return 0.0
    x0, _y0, x1, _y1 = R.bounds({"parts": parts})
    return max(0.0, x1 - x0)


def _masks(vr: Dict[str, Any], T: Dict[str, Any], box: Tuple[float, float, float, float], px: int
           ) -> Dict[str, Any]:
    """{part id: filled mask ("L", 0 / 255)} of a posed rig in one fixed frame (open strokes left out)."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import rigs as R
    x0, y0, x1, y1 = box
    k = px / max(1.0, x1 - x0, y1 - y0)
    size = (round((x1 - x0) * k) + 2, round((y1 - y0) * k) + 2)
    out = {}
    for p in vr["parts"]:
        if p["id"] not in T or not p.get("drawing"):
            continue
        m = Image.new("L", size, 0)
        d = ImageDraw.Draw(m)
        for pts, closed in R._all_points(p["drawing"]):
            if closed and len(pts) > 2:
                d.polygon([((R.apply(T[p["id"]], x, y)[0] - x0) * k, (R.apply(T[p["id"]], x, y)[1] - y0) * k)
                           for x, y in pts], fill=255)
        out[p["id"]] = m
    return out


def head_turn_reveal(rig: Dict[str, Any], px: int = 160) -> List[str]:
    """In a facing view, an extra part (no std joint) only the head hides at rest (a harness handle tucked behind
    the skull, a mane) that sticks out past the body when a head clip turns the head (look_around)."""
    from PIL import ImageChops
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import pose_read as PR
    from src.gallery.visuals import rigs as R
    clip = M.builtin(C.ASSET_HEAD_TURN_CLIP)
    if not clip or not M.suits(clip, rig):
        return []
    out: List[str] = []
    for view in (rig.get("views") or {}):
        if view == "side":
            continue
        try:
            vr = AS.prepare(rig, {"view": view}, "view")[0]
        except Exception:  # noqa: BLE001
            continue
        head = next((p["id"] for p in vr["parts"] if (p.get("std") or p["id"]) == "head"), None)
        if head is None:
            continue
        heads = set(PR._desc(vr, head))
        skip, up = set(heads), {p["id"]: p.get("parent") for p in vr["parts"]}
        q = up.get(head)
        while q:
            skip.add(q)
            q = up.get(q)
        order = {p["id"]: (float(p.get("z") or 0), i) for i, p in enumerate(vr["parts"])}
        b = M.retarget(clip, vr)
        poses = [R.pose_transforms(vr, {})]
        for i in range(1, C.ASSET_HEAD_TURN_SAMPLES + 1):
            t = clip["length"] * i / (C.ASSET_HEAD_TURN_SAMPLES + 1)
            pose, root = M.sample(b, t / clip["length"], t, M.param_env(clip, {}))
            poses.append(R.pose_transforms(vr, {**pose, "__root__": root}))
        x0, y0, x1, y1 = R.bounds(vr)
        pad = 0.5 * max(x1 - x0, y1 - y0)
        box = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        frames = [_masks(vr, T, box, px * 2) for T in poses]

        def cnt(im) -> int:
            return sum(im.histogram()[1:])

        def shown(ms, pid):
            m = ms[pid]
            area = cnt(m) or 1
            vis = m
            for q, mq in ms.items():
                if q != pid and order[q] > order[pid]:
                    vis = ImageChops.subtract(vis, mq)
            body = None
            for q, mq in ms.items():
                if q != pid and q not in heads:
                    body = mq if body is None else ImageChops.lighter(body, mq)
            outside = vis if body is None else ImageChops.subtract(vis, body)
            return cnt(vis) / area, cnt(outside) / area

        std = {p["id"]: p.get("std") or p["id"] for p in vr["parts"]}
        for pid in frames[0]:
            if pid in skip or M._in_template(rig, std[pid]):
                continue
            rest_vis, rest_out = shown(frames[0], pid)
            if rest_vis > C.ASSET_HEAD_TURN_HIDDEN:
                continue
            worst = max(shown(ms, pid)[1] for ms in frames[1:] if pid in ms) if len(frames) > 1 else 0.0
            if worst - rest_out > C.ASSET_HEAD_TURN_SHOWN:
                out.append(f"view {view}: {pid} hides behind the head ({rest_vis:.0%} in sight at rest) and "
                           f"{worst:.0%} of it shows past the body when the head turns ({C.ASSET_HEAD_TURN_CLIP}): "
                           "draw it where the body covers it, or give it an empty drawing in this view")
    return out


def tail_taper(rig: Dict[str, Any], px: int = 240) -> List[str]:
    """[] or one finding: the tail chain (std tail*, rest pose) about as wide near its tip as at its widest is a
    rod. Rasterises the tail parts, walks the joint chain to the far point and measures 20 cross-sections:
    width at 80-90 % of the length / widest in the first 60 % > ASSET_TAIL_TAPER_MAX. Tails shorter than
    ASSET_TAIL_MIN_LENGTH x their width (a puff) are skipped."""
    import numpy as np
    from PIL import Image, ImageDraw
    from src.gallery.visuals import rigs as R
    tails = sorted((q for q in rig["parts"] if str(q.get("std") or "").startswith("tail")),
                   key=lambda q: str(q.get("std")))
    polys = [(poly, closed) for q in tails for poly, closed in R._all_points(q["drawing"])]
    xs = [x for poly, _c in polys for x, _y in poly]
    ys = [y for poly, _c in polys for _x, y in poly]
    if not xs:
        return []
    x0, y0 = min(xs), min(ys)
    k = px / max(1e-6, max(xs) - x0, max(ys) - y0)
    im = Image.new("L", (px + 9, px + 9), 0)
    d = ImageDraw.Draw(im)
    for poly, closed in polys:
        pts = [((x - x0) * k + 4, (y - y0) * k + 4) for x, y in poly]
        if closed and len(pts) > 2:
            d.polygon(pts, fill=255)
        elif len(pts) > 1:
            d.line(pts, fill=255, width=2)
    mask = np.asarray(im) > 0
    joints = [np.array(((q["joint"][0] - x0) * k + 4, (q["joint"][1] - y0) * k + 4)) for q in tails]
    pix = np.argwhere(mask)[:, ::-1].astype(float)
    last = joints[-1]
    d0 = last - joints[-2] if len(joints) > 1 else pix.mean(0) - last
    if not pix.size or np.hypot(*d0) < 1e-6:
        return []
    d0 = d0 / np.hypot(*d0)
    axis = joints + [pix[np.argmax((pix - last) @ d0)]]
    segs = [(a, b) for a, b in zip(axis, axis[1:]) if np.hypot(*(b - a)) > 1.0]
    total = sum(float(np.hypot(*(b - a))) for a, b in segs)
    if total < 4:
        return []
    h, w = mask.shape

    def inside(x: float, y: float) -> bool:
        xi, yi = int(round(x)), int(round(y))
        return 0 <= xi < w and 0 <= yi < h and bool(mask[yi, xi])

    def width_at(s: float) -> float:
        for a, b in segs:
            ln = float(np.hypot(*(b - a)))
            if s <= ln or (a is segs[-1][0]):
                u = (b - a) / ln
                c, n = a + u * min(s, ln), np.array([-u[1], u[0]])
                break
            s -= ln
        if not inside(*c):
            return 0.0
        lo = hi = 0.0
        while hi < total and inside(*(c + n * (hi + 1))):
            hi += 1
        while lo < total and inside(*(c - n * (lo + 1))):
            lo += 1
        return lo + hi + 1
    widths = [width_at(total * (i + 0.5) / 20) for i in range(20)]
    body = [x for x in widths[1:12] if x]
    base = max(body) if body else 0.0
    if not base or total < C.ASSET_TAIL_MIN_LENGTH * base:
        return []
    ratio = float(np.median(widths[16:18])) / base
    peak = max(range(12, 19), key=lambda i: widths[i])
    if widths[peak] > base * C.ASSET_TAIL_TUFT_SWELL and peak <= 16:
        ratio = float(np.median(widths[18:20])) / widths[peak]
    if ratio <= C.ASSET_TAIL_TAPER_MAX:
        return []
    return [f"tail: {ratio:.2f} x as wide near the tip as at its widest (a rod): taper it to a tip about half that "
            "width or less (each tail piece narrower than the one before; a brush may swell, then ends in a point)"]


def outline_dark(im: Any) -> List[str]:
    """[] or one finding: the silhouette ring of a dark-theme still (transparent ground) against ASSET_SHEET_DARK.
    ``dark_contrast`` passes when any fill near the edge stands out, so a near-black outline on a light fill
    passed while the outline itself vanished. CIELAB delta E, so a dark red / brown outline that reads by
    hue passes. The same measure drives the renderer: a style with ``render.outline_lift`` lifts its ink
    past this threshold (``rig_render.lift_dark``), so with it on a finding means a stroke of the rig's own
    (an explicit dark stroke colour) or a style without the lift."""
    import numpy as np
    a = np.asarray(im.getchannel("A"), dtype=np.float32) / 255.0
    rgb = np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0
    solid, empty = a >= 0.9, a < 0.1
    empty = np.pad(empty, 2, constant_values=True)
    near = np.zeros_like(solid)
    for dy in range(5):
        for dx in range(5):
            near |= empty[dy:dy + solid.shape[0], dx:dx + solid.shape[1]]
    ring = solid & near
    if int(ring.sum()) < 40:
        return []

    def lab(c: Any) -> Any:
        c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
        m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
        xyz = c @ m.T / np.array([0.9505, 1.0, 1.089])
        f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
        return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)
    bg = np.array([int(C.ASSET_SHEET_DARK[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32) / 255.0
    de = np.linalg.norm(lab(rgb[ring]) - lab(bg), axis=-1)
    share = float((de < C.ASSET_OUTLINE_DARK_DE).mean())
    if share <= C.ASSET_OUTLINE_DARK_SHARE:
        return []
    mean = rgb[ring][de < C.ASSET_OUTLINE_DARK_DE].mean(0) * 255
    return [f"dark theme: the outline (about #{''.join(f'{int(round(x)):02x}' for x in mean)}) melts into the dark "
            f"ground on {share:.0%} of the silhouette: lift the line colour to a mid-dark tone of the main hue "
            "(contrast >= 1.8 on the dark ground; a black thing gets a lighter rim), drop explicit dark strokes, or "
            "use a style with render outline_lift"]


def _scaled(im, k: float, nearest: bool):
    from PIL import Image
    w, h = max(1, round(im.width * k)), max(1, round(im.height * k))
    return im.resize((w, h), Image.NEAREST if nearest else Image.LANCZOS)


def _row(label: str, tiles: List[Tuple[str, Any]], bg: str, k: float, nearest: bool, tile_h: int, width: int):
    """A labelled row: tiles bottom-aligned (ground line shared) with captions under them. A caption never runs
    into the next tile (each cell is as wide as its caption) and tiles past the width wrap onto another line
    (nine moon phases all show), at the same scale."""
    from PIL import Image, ImageDraw
    gap, cap, head = 18, 20, 26
    ink = "#e9e6df" if bg == C.ASSET_SHEET_DARK else "#3a342e"
    font = _font(13)
    pics = [(c, _scaled(im, k, nearest)) for c, im in tiles]
    lines: List[List[Tuple[str, Any, int]]] = [[]]
    x = 12
    for c, p in pics:
        cw = max(p.width, 60, round(font.getlength(c)) + 6 if hasattr(font, "getlength") else 7 * len(c))
        if lines[-1] and x + cw > width:
            lines.append([])
            x = 12
        lines[-1].append((c, p, cw))
        x += cw + gap
    hs = [max([p.height for _c, p, _w in ln] + [tile_h]) + cap + 8 for ln in lines]
    h = head + sum(hs)
    row = Image.new("RGB", (width, h), bg)
    d = ImageDraw.Draw(row)
    d.text((12, 4), label, fill=ink, font=_font(16))
    top = head
    for ln, lh in zip(lines, hs):
        x, base = 12, top + lh - cap - 6
        for c, p, cw in ln:
            row.paste(p, (x, base - p.height), p)
            d.text((x, base + 3), c, fill=ink, font=font)
            x += cw + gap
        top += lh
    return row


def check_sheet(raw: Dict[str, Any], *, width: int = 1600) -> Tuple[Any, List[str]]:
    """(PIL picture, self-check list) for one asset (a raw rig, as saved)."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rig_render as RR
    rig, found = issues(raw)
    if rig is None:
        im = Image.new("RGB", (width, 120), C.ASSET_SHEET_LIGHT)
        ImageDraw.Draw(im).multiline_text((12, 12), "\n".join(found[:6]), fill="#a02020", font=_font(14))
        return im, found
    p = plan(rig)
    nearest = RR.options(rig)["mode"] == "pixel"
    meta = rig.get("asset") or {}
    views = [(v, _shot(raw, extra=None if v == p["views"][0] else {"view": v})[0]) for v in p["views"]]
    rest = views[0][1]
    poses = [(f"{clip} {t:g}s", _shot(raw, t=t, beats=[{"who": _ID, "do": clip}])[0]) for clip, t in p["poses"]]
    states = [(s, _shot(raw, extra={"state": s})[0]) for s in p["states"]]
    strip: List[Tuple[str, Any]] = []
    n = C.ASSET_SHEET_STRIP_FRAMES
    if p["motion"]:
        L = _clip_len(p["motion"])
        for i in range(n):
            t = L * (i + 0.5) / n
            strip.append((f"{t:.2f}s", _shot(raw, t=t, beats=[{"who": _ID, "do": p["motion"]}], wide=1.6,
                                             camera=_FOLLOW,
                                             extra={"state": p["motion_state"]} if p["motion_state"] else None)[0]))
        motion_label = (f"Motion: {p['motion']} (one cycle, {n} frames"
                        + (f", state {p['motion_state']})" if p["motion_state"] else ")"))
    else:
        motion_label = ("Motion: none for this template (states: the State changes row)" if len(p["states"]) > 1
                        else "Motion: none for this template (no states)")
    pairs = _pair_tiles(raw, p)
    tallest = max(im.height for _c, im in views + poses + states + [("", rest)])
    k = C.ASSET_SHEET_TILE_PX / max(1, tallest)
    ref = _reference(rig)
    size_im = _size_pair(raw, ref)  # Asset beside the person, never over them
    cm = (meta.get("size_cm") or {})
    size_label = (f"Real size: {cm.get('h') or cm.get('w')} cm {'tall' if cm.get('h') else 'long'} beside a "
                  f"{_ref_cm(ref):g} cm person" if cm else
                  "Real size: none (asset.size_cm missing, so it is not to scale)")
    L, D = C.ASSET_SHEET_LIGHT, C.ASSET_SHEET_DARK
    th = C.ASSET_SHEET_TILE_PX
    rows = [
        _row("Views + rest pose", views, L, k, nearest, th, width),
        _row("Poses", [("rest", rest)] + poses, L, k, nearest, th, width),
    ]
    close = _closeups(raw, rig, p)
    if close:
        rows.insert(1, _row("Close-up (rest, each view)", close, L, 1.0, nearest, C.ASSET_SHEET_CLOSEUP_PX, width))
    if strip:
        ks = min(k, (width - 24 - 18 * n) / max(1, sum(im.width for _c, im in strip)))
        rows.append(_row(motion_label, strip, L, ks, nearest, th, width))
    else:
        rows.append(_row(motion_label, [], L, k, nearest, 40, width))
    if states:
        rows.append(_row("States", states, L, k, nearest, th, width))
    if pairs:
        kp = min(k, max(k * 0.5, (width - 24 - 18 * len(pairs)) / max(1, sum(im.width for _c, im in pairs))))
        rows.append(_row("State changes (every pair: halfway, done)", pairs, L, kp, nearest, th, width))
    var_tiles, cross = _variant_tiles(raw, rig, p)
    seen = [dict(states)] + [{s: im for (s, im) in ((c[:-len(f" ({v})")], im) for c, im in cross
                                                    if c.endswith(f" ({v})"))} for v in p["views"][1:]]
    found = found + AS.state_picture_issues(seen)
    for v in p["views"]:
        vt = [(c, im) for c, im, vv in var_tiles if vv == v]
        if vt:
            kv = min(k, (width - 24 - 18 * len(vt)) / max(1, sum(im.width for _c, im in vt)))
            rows.append(_row(f"Variants ({v} view)", vt, L, kv, nearest, th, width))
    if cross:
        rows.append(_row("View x state", cross, L, k, nearest, th, width))
    rows += _face_rows(raw, rig, p, L, nearest, width)
    ksz = min(1.0, th * 1.2 / max(1, size_im.height), (width - 24) / max(1, size_im.width))
    size_tiles = [("", size_im)]
    small = _small_share(raw, ref)
    if small is not None and small < C.ASSET_SHEET_INSET_SHARE:
        W, H = size_im.size
        # The item's own box plus a margin, never past the person's right edge (the bottom-right corner crop
        # took a sliver of the person beside narrow things)
        x0, y0, x1, y1 = size_im.info.get("item_box") or (W // 2, 0, W, H)
        m = max(4, (y1 - y0) // 4)
        x0 = max(size_im.info.get("person_right", 0) + 1, x0 - m)
        z = C.ASSET_SHEET_INSET_ZOOM
        inset = _scaled(size_im.crop((x0, max(0, y0 - m), min(W, x1 + m), H)), z, nearest)
        size_tiles.append((f"x{z:g} inset ({small:.0%} of the person)", inset))
    rows.append(_row(size_label, size_tiles, L, ksz, nearest, th, width))
    wear = _wear_tiles(raw, rig, ref, p)
    if wear:
        kw = min(1.0, th * 1.3 / max(im.height for _c, im in wear))
        rows.append(_row('Worn / held: attach {"to": "<person>"} (asset.wear), front and side', wear, L, kw,
                         nearest, int(th * 1.3), width))
    from src.gallery.visuals import asset_shape as SC
    rows.append(_row(SC.SHAPE_ROW, SC.overlay_tiles(SC.shape_flags(rig)[1]), L, 1.0, False, 260, width))
    from src.gallery.visuals import asset_styles as ST
    bare, _n = _shot(raw, extra={"shadow": False})
    found = found + [f"style: {x}" for x in ST.edge_contrast(rig, bare)]
    for v in p["views"]:
        dbare, _n = _shot(raw, extra={"shadow": False, **({} if v == p["views"][0] else {"view": v})}, theme="dark")
        found = found + [f"style: {x}" + (f" ({v} view)" if v != p["views"][0] else "")
                         for x in ST.dark_contrast(rig, dbare) + outline_dark(dbare)]
    dark = [(v, _shot(raw, extra=None if v == p["views"][0] else {"view": v}, theme="dark")[0]) for v in p["views"]]
    dark[1:1] = [(f"{clip} {t:g}s", _shot(raw, t=t, beats=[{"who": _ID, "do": clip}], theme="dark")[0])
                 for clip, t in p["poses"]]
    rows.append(_row("On dark (dark theme)", dark, D, k, nearest, th, width))
    head = (f"{meta.get('style', '?')}/{meta.get('id', rig.get('name', '?'))}  ·  {rig.get('name', '')}  ·  "
            f"template {p['template']}  ·  {len(rig['parts'])} parts")
    lines = ["Self-check: all clear" if not found else f"Self-check: {len(found)} to look at"]
    lines += ["- " + x for x in found]
    wrapped = [w for ln in lines for w in (textwrap.wrap(ln, 150, subsequent_indent="  ") or [""])]
    foot_h = 16 * len(wrapped) + 20
    total = 40 + sum(r.height for r in rows) + foot_h
    sheet = Image.new("RGB", (width, total), L)
    d = ImageDraw.Draw(sheet)
    d.text((12, 10), head, fill="#1e1a16", font=_font(20))
    y = 40
    for r in rows:
        sheet.paste(r, (0, y))
        d.line([(0, y), (width, y)], fill="#d6d0c4", width=1)
        y += r.height
    d.multiline_text((12, y + 8), "\n".join(wrapped), fill="#1e1a16" if not found else "#7a2a10", font=_font(13),
                     spacing=3)
    return sheet, found


def _pair_tiles(raw: Dict[str, Any], p: Dict[str, Any]) -> List[Tuple[str, Any]]:
    """Every ordered state change a -> b in every view, starting from a drawn in and playing do b: a halfway still
    and the end still (an absolute state ends the same whatever came before; a hinge seen from the front
    folds by its scale_y). Capped at ASSET_SHEET_MAX_PAIRS changes."""
    states = p["states"]
    if len(states) < 2:
        return []
    out: List[Tuple[str, Any]] = []
    half = PAIR_START + C.ASSET_STATE_BLEND_SECONDS * 0.5
    done = PAIR_START + C.ASSET_STATE_BLEND_SECONDS + 0.15
    n = 0
    for v in p["views"]:
        view = {} if v == p["views"][0] else {"view": v}
        for a in states:
            for b in states:
                if a == b or n >= C.ASSET_SHEET_MAX_PAIRS:
                    continue
                n += 1
                cap = f"{a}>{b}" + (f" ({v})" if view else "")
                for t, tag in ((half, " 1/2"), (done, "")):
                    out.append((cap + tag, _shot(raw, t=t, beats=[{"who": _ID, "do": b, "start": PAIR_START}],
                                                 extra={"state": a, **view})[0]))
    return out


def recheck(root: Optional[str] = None, *, full: bool = False, style: str = "", item: str = ""
            ) -> Dict[str, List[str]]:
    """The self-check of every saved pack item under ``root`` (default ASSET_PACKS_DIR): {"<style>/<item>": issues}
    ([] = clear). ``full`` renders each check sheet too (edge / dark contrast need the pictures; ~2 s an
    item). Run after any tooling or style-sheet change: a pack saved clear may fail a later check
    (scripts/dev/assets/asset_tool.py recheck). ``item``: only that item id."""
    import json
    import os
    base = root or C.ASSET_PACKS_DIR
    out: Dict[str, List[str]] = {}
    for st in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        sp = os.path.join(base, st)
        if st not in C.ASSET_STYLES or not os.path.isdir(sp) or (style and st != style):
            continue
        for group in sorted(os.listdir(sp)):
            gp = os.path.join(sp, group)
            for fn in sorted(os.listdir(gp)) if os.path.isdir(gp) else []:
                if not fn.endswith(".json") or (item and fn[:-5] != item):
                    continue
                name = f"{st}/{fn[:-5]}"
                try:
                    with open(os.path.join(gp, fn), encoding="utf-8") as fh:
                        raw = json.load(fh)
                except (OSError, ValueError) as exc:
                    out[name] = [f"file: unreadable ({exc})"]
                    continue
                if not isinstance(raw, dict):
                    out[name] = ["file: not a rig object"]
                    continue
                meta = raw.get("asset") or {}
                found = check_sheet(raw)[1] if full else issues(raw)[1]
                if meta.get("style") and meta["style"] != st:
                    found = found + [f"pack: asset.style {meta['style']} saved under {st}/"]
                out[name] = found
    return out


def _closeups(raw: Dict[str, Any], rig: Dict[str, Any], p: Dict[str, Any]) -> List[Tuple[str, Any]]:
    """The face of each view's rest pose, rendered large (faces and front views are too small to judge on the views
    row): the top of the body (head and shoulders), moved down to a face drawn lower. [] without a head part."""
    from src.gallery.visuals import assets as AS
    if not any(q.get("std") == "head" for q in rig["parts"]):
        return []
    out = []
    side = C.ASSET_SHEET_CLOSEUP_PX
    for v in p["views"]:
        first = v == p["views"][0]
        im, _n = _shot(raw, extra={"shadow": False, **({} if first else {"view": v})}, px=side * 3)
        a, b = _face_span(rig if first else AS.prepare(rig, {"view": v}, "sheet")[0])
        top = im.crop((0, int(im.height * a), im.width, max(int(im.height * a) + 1, int(im.height * b))))
        k = min(side / max(1, top.height), C.ASSET_SHEET_CLOSEUP_PX * 1.6 / max(1, top.width))
        out.append((v, _scaled(top, k, _nearest(rig))))
    return out


def _face_span(vr: Dict[str, Any]) -> Tuple[float, float]:
    """(from, to) shares of a view's height that show the face: the top ASSET_SHEET_CLOSEUP_SHARE when eyes and
    mouth lie in it, else that much (more for a taller face) down to just under them."""
    from src.gallery.visuals import face_rig as FR
    from src.gallery.visuals import rigs as R
    share = C.ASSET_SHEET_CLOSEUP_SHARE
    fp = FR.face_parts(vr)
    ids = [q["id"] for q in fp["eyes"] + fp["mouth"]]
    T = R.pose_transforms(vr, {})
    boxes = [b for b in (_part_box(vr, T, i) for i in ids) if b]
    _x0, y0, _x1, y1 = R.bounds(vr)
    H = max(1e-6, y1 - y0)
    if not boxes:
        return 0.0, share
    top, low = (min(b[1] for b in boxes) - y0) / H, (max(b[3] for b in boxes) - y0) / H
    pad = C.ASSET_SHEET_CLOSEUP_PAD
    if low + pad <= share:
        return 0.0, share
    share = min(1.0, max(share, low - top + 2 * pad))
    a = max(0.0, min(1.0, low + pad) - share)
    return a, a + share


def _face_rows(raw: Dict[str, Any], rig: Dict[str, Any], p: Dict[str, Any], bg: str, nearest: bool,
               width: int) -> List[Any]:
    """The Face rows: per view, the head close-up blinking and in each sheet expression (the rig's own parts
    swapped), then a lip-sync strip (the mouth over FACE_SHEET_LINE) per view."""
    from src.gallery.visuals import face_rig as FR
    from src.gallery.visuals import lipsync as LS
    fp = FR.face_parts(rig)
    if not (fp["eyes"] or fp["mouth"]):
        return []
    side = C.ASSET_SHEET_CLOSEUP_PX
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    boxes = {}
    for v in p["views"]:
        rv = rig if v == p["views"][0] else AS.prepare(rig, {"view": v}, "sheet")[0]
        heads = {q["id"] for q in rv["parts"] if q.get("std") == "head"}
        near = [q for q in rv["parts"] if q["id"] in heads or q.get("parent") in heads]
        pts = [pt for q in near for pp, _c in R._all_points(q["drawing"]) for pt in pp]
        if not pts:
            boxes[v] = (0.0, 0.0, 1.0, 1.0)
            continue
        x0, y0, x1, y1 = R.bounds(rv)
        hx0, hy0 = min(q[0] for q in pts), min(q[1] for q in pts)
        hx1, hy1 = max(q[0] for q in pts), max(q[1] for q in pts)
        pad = 0.12 * max(hx1 - hx0, hy1 - hy0)
        W, H = max(1e-6, x1 - x0), max(1e-6, y1 - y0)
        boxes[v] = (max(0.0, (hx0 - pad - x0) / W), max(0.0, (hy0 - pad - y0) / H),
                    min(1.0, (hx1 + pad - x0) / W), min(1.0, (hy1 + pad - y0) / H))

    def crop(view, extra, **kw):
        im, _n = _shot(raw, extra={**extra, "shadow": False}, px=side * 3, **kw)
        a, b, c, d = boxes[view]
        im = im.crop((int(im.width * a), int(im.height * b), max(int(im.width * a) + 1, int(im.width * c)),
                      max(int(im.height * b) + 1, int(im.height * d))))
        k = min(side / max(1, im.height), side * 1.4 / max(1, im.width))
        return _scaled(im, k, nearest)

    def fit(tiles):
        return min(1.0, (width - 24 - 18 * len(tiles)) / max(1, sum(im.width for _c, im in tiles)))
    rows = []
    vis = LS.track({"text": C.FACE_SHEET_LINE})["visemes"]
    picks, seen = [], set()
    for i, (t, v) in enumerate(vis):
        nxt = vis[i + 1][0] if i + 1 < len(vis) else t + 0.1
        if v not in seen or len(picks) < C.FACE_SHEET_STRIP_FRAMES - 3:
            picks.append((round((t + nxt) / 2, 3), v))
            seen.add(v)
        if len(picks) >= C.FACE_SHEET_STRIP_FRAMES:
            break
    for v in p["views"]:
        ex = {} if v == p["views"][0] else {"view": v}
        tiles = [("blink", crop(v, {**ex, "face": {"slots": {"eyes": [[0, "closed"]]}}}))]
        tiles += [(name, crop(v, {**ex, "face": name})) for name in FR.sheet_expressions(rig)]
        kt = fit(tiles)
        rows.append(_row(f"Face ({v} view): blink + expressions on the rig's own parts", tiles, bg, kt,
                         nearest, int(side * kt), width))
        if fp["mouth"]:
            strip = [(f"{t:.2f}s {vv}", crop(v, {**ex, "face": True}, t=t,
                                             beats=[{"who": _ID, "do": "idle", "say": C.FACE_SHEET_LINE}]))
                     for t, vv in picks]
            ks = fit(strip)
            rows.append(_row(f"Lip sync ({v} view): \"{C.FACE_SHEET_LINE}\"", strip, bg, ks, nearest, int(side * ks),
                             width))
    return rows


def _nearest(rig: Dict[str, Any]) -> bool:
    from src.gallery.visuals import rig_render as RR
    return RR.options(rig)["mode"] == "pixel"


def _variant_tiles(raw: Dict[str, Any], rig: Dict[str, Any], p: Dict[str, Any]):
    """([(caption, still, view)] of every rig variant value in every view, [(caption, still)] of every state in
    every other view): the combinations a scene can ask for."""
    views = p["views"]
    drawn = views[0]
    tiles = []
    for param, vals in (rig.get("variants") or {}).items():
        for value in vals:
            if value == "default":
                continue
            for v in views:
                extra = {"variant": {param: value}, **({"view": v} if v != drawn else {})}
                tiles.append((f"{param} {value}", _shot(raw, extra=extra)[0], v))
    cross = [(f"{s} ({v})", _shot(raw, extra={"state": s, "view": v})[0]) for v in views[1:] for s in p["states"]]
    per_view = C.ASSET_SHEET_MAX_COMBOS
    return ([t for v in views for t in [x for x in tiles if x[2] == v][:per_view]],
            cross[:C.ASSET_SHEET_MAX_COMBOS])


def _size_pair(raw: Dict[str, Any], ref: Any):
    """The reference person and the asset at one cm scale, the asset to the right of the person's box plus a gap (a
    fixed left / right spot drew wide things like a car over the person); feet on one ground line. Without
    size_cm the asset is drawn at the person's height."""
    from PIL import Image
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    person, _n = _shot(raw, cast=[{"id": _ID, "rig": ref, "at": "centre", "scale": "huge", "shadow": False,
                                   "blink": False, "vary": False}])
    item, _n = _shot(raw, extra={"shadow": False})
    rig, _e = R.validate_rig(copy.deepcopy(raw))
    cm = AS.real_height_cm(rig) if rig else None
    ref_cm = _ref_cm(ref)
    h = max(1, round(person.height * (cm or ref_cm) / ref_cm))
    item = item.resize((max(1, round(item.width * h / max(1, item.height))), h), Image.LANCZOS)
    gap = max(8, person.height // 6)
    out = Image.new("RGBA", (person.width + gap + item.width, max(person.height, item.height)), (0, 0, 0, 0))
    out.paste(person, (0, out.height - person.height), person)
    out.paste(item, (person.width + gap, out.height - item.height), item)
    out.info["item_box"] = (person.width + gap, out.height - item.height, out.width, out.height)
    out.info["person_right"] = person.width
    return out


def _small_share(raw: Dict[str, Any], ref: Any) -> Optional[float]:
    """The asset's real height as a share of the reference person's (None without size_cm)."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    rig, errs = R.validate_rig(copy.deepcopy(raw))
    if rig is None:
        return None
    cm = AS.real_height_cm(rig)
    if not cm:
        return None
    return cm / max(1.0, _ref_cm(ref))


def _wear_tiles(raw: Dict[str, Any], rig: Dict[str, Any], ref: Any, p: Dict[str, Any]) -> List[Tuple[str, Any]]:
    if not (rig.get("asset") or {}).get("wear"):
        return []
    out = []
    for pv in ("front", "side"):
        iv = pv if pv in p["views"] else ""
        cast = [{"id": "person", "rig": ref, "at": "centre", "scale": "huge", "view": pv, "shadow": False,
                 "blink": False, "vary": False},
                {"id": _ID, "rig": raw, "attach": {"to": "person"}, "shadow": False, "vary": False,
                 **({"view": iv} if iv else {})}]
        try:
            im, _n = _shot(raw, cast=cast, px=C.ASSET_SHEET_RENDER_PX)
        except Exception as exc:  # noqa: BLE001
            from PIL import Image
            im = Image.new("RGBA", (40, 40), (200, 40, 40, 255))
            pv = f"{pv}: {str(exc)[:60]}"
        out.append((f"on a {pv} person", im))
    return out


def _reference(rig: Dict[str, Any]) -> Any:
    """The size reference: the same style's pack person, else the default art style's."""
    from src.gallery.visuals import assets as AS
    style = (rig.get("asset") or {}).get("style")
    if style and AS.find(C.ASSET_REFERENCE_PERSON, style):
        return f"{style}/{C.ASSET_REFERENCE_PERSON}"
    return C.ASSET_REFERENCE_PERSON


def _ref_cm(ref: Any) -> float:
    """The reference person's real height (its pack size_cm; ASSET_PIXEL_REF_CM without)."""
    from src.gallery.visuals import assets as AS
    try:
        rig = AS.pack_rig(ref) if isinstance(ref, str) else None
    except ValueError:
        rig = None
    return float((AS.real_height_cm(rig) if rig else None) or C.ASSET_PIXEL_REF_CM)


def contact_grid(raws: Sequence[Dict[str, Any]], *, cols: int = 6, cell: int = 220,
                 labels: Optional[Sequence[str]] = None) -> Any:
    """Many assets side by side, each on light (left half of the grid) and dark (right half)."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import rig_render as RR
    from src.gallery.visuals import rigs as R
    tiles = []
    for i, raw in enumerate(raws):
        rig, _e = R.validate_rig(copy.deepcopy(raw))
        pics = []
        for theme in ("light", "dark"):
            im, _n = _shot(raw, extra={"shadow": False}, theme=theme)
            k = (cell - 34) / max(im.width, im.height, 1)
            pics.append(_scaled(im, k, bool(rig) and RR.options(rig)["mode"] == "pixel"))
        name = (labels[i] if labels and i < len(labels) else
                f"{(raw.get('asset') or {}).get('style', '')}/{(raw.get('asset') or {}).get('id', raw.get('name', ''))}")
        tiles.append((name, pics))
    cols = max(1, min(cols, len(tiles) or 1))
    nrows = (len(tiles) + cols - 1) // cols
    half = cols * cell
    out = Image.new("RGB", (half * 2 + 8, max(1, nrows) * cell), "#ffffff")
    for side, bg, ink in ((0, C.ASSET_SHEET_LIGHT, "#3a342e"), (1, C.ASSET_SHEET_DARK, "#e9e6df")):
        pane = Image.new("RGB", (half, max(1, nrows) * cell), bg)
        d = ImageDraw.Draw(pane)
        for j, (name, pics) in enumerate(tiles):
            im = pics[side]
            cx, cy = (j % cols) * cell, (j // cols) * cell
            pane.paste(im, (cx + (cell - im.width) // 2, cy + cell - 22 - im.height), im)
            d.text((cx + 6, cy + cell - 18), name[:34], fill=ink, font=_font(12))
        out.paste(pane, (side * (half + 8), 0))
    return out


def png(im) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def aim_rows(raw: Dict[str, Any], names: Sequence[str], *, frames: int = 6, tile_h: int = 150,
             theme: str = "light", view: str = "") -> List[Any]:
    """contact-strip rows of the aim clips (reach / point / give) played the way the motion matrix plays them: at
    the target ``motion_matrix.aim_setup`` places per body plan (give: to a twin), the whole stage in each
    tile, the target ringed; a refusal is written on its row."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import motion_matrix as MM
    from src.gallery.visuals import render
    from src.gallery.visuals import rigs as R
    rig, errs = R.validate_rig(copy.deepcopy(raw))
    if errs:
        raise ValueError("; ".join(errs[:3]))
    bg = C.ASSET_SHEET_LIGHT if theme == "light" else C.ASSET_SHEET_DARK
    ink = "#1e1a16" if theme == "light" else "#e8e4dc"
    width, height, label_w = 640, 360, 170
    x0 = width * 0.15
    rows = []
    for name in names:
        me = {"id": "a", "rig": raw, "at": x0, "facing": "right", "blink": False, "vary": False, "scale": "large",
              **({"view": view} if view else {})}
        base = {"recipe": "cutout", "width": width, "height": height, "scenery": "none", "captions": False,
                "camera": False, "background": bg}
        problem, tiles, target = "", [], None
        try:
            stand = None
            if name == "reach":
                with MM._captured() as got:
                    render("recipe", {**base, "still": 0.1, "characters": [me], "beats": []}, fmt="png", scale=0.25)
                if got.get("ch") is not None and got.get("frames"):
                    stand = (*got["frames"][0]["xy"], got["ch"].k)
            extra, beats = MM.aim_setup(rig, raw, name, x0, width, height, stand)
            target = next((b["to"] for b in beats if b.get("do") in ("reach", "point") and b.get("who") == "a"
                           and isinstance(b.get("to"), list)), None)
            span = max(MM.play(raw, name, width=width, height=height).get("times") or [1.2])
            for i in range(frames):
                t = span * (i + 0.5) / frames
                v = render("recipe", {**base, "still": round(t, 3), "characters": [me] + extra, "beats": beats},
                           fmt="png", scale=1.0, theme=theme)
                im = Image.open(io.BytesIO(v.png)).convert("RGB")
                if target is not None:
                    k = im.width / width
                    tx, ty, rr = target[0] * k, target[1] * k, 6 * k
                    ImageDraw.Draw(im).ellipse([tx - rr, ty - rr, tx + rr, ty + rr], outline="#1f6fd1", width=3)
                tiles.append(im)
        except Exception as exc:  # noqa: BLE001  # the refusal is the finding: on the row, not dropped
            problem = f"{type(exc).__name__}: {exc}"
        if tiles:
            from PIL import ImageChops
            plain = Image.new("RGB", tiles[0].size, bg)
            boxes = [ImageChops.difference(im, plain).getbbox() for im in tiles]
            boxes = [b for b in boxes if b]
            if boxes:
                pad = 8
                box = (max(0, min(b[0] for b in boxes) - pad), max(0, min(b[1] for b in boxes) - pad),
                       min(tiles[0].width, max(b[2] for b in boxes) + pad),
                       min(tiles[0].height, max(b[3] for b in boxes) + pad))
                tiles = [im.crop(box) for im in tiles]
            k = tile_h / max(1, tiles[0].height)
            tiles = [im.resize((max(1, round(im.width * k)), tile_h)) for im in tiles]
        w = max(label_w + sum(t.width + 8 for t in tiles) + 8, 900)
        row = Image.new("RGB", (w, tile_h + 16), bg)
        d = ImageDraw.Draw(row)
        d.text((8, 8), name, fill=ink, font=_font(15))
        d.text((8, 28), "at a target (matrix setup)" if not problem else "not played", fill=ink, font=_font(12))
        if problem:
            d.multiline_text((label_w, 8), "\n".join(textwrap.wrap(problem, 110)[:6]), fill="#c0392b",
                             font=_font(13))
        x = label_w
        for tile in tiles:
            row.paste(tile, (x, 8))
            x += tile.width + 8
        rows.append(row)
    return rows
