"""Seed storyboard panels from what the agent made: a scene / recipe / block / template visual (visual-tool
args or its Gallery item; one block per top-level element, boxes measured where the render shows it: the
poster frame, else mid-way through a moving scene) or an edit_video edit list (one panel per clip of the
base track, overlay and text clips inside it)."""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.storyboard.doc import StoryboardError

_PRIVATE = ("_theme", "_style", "_defaults", "_images", "_dflt", "_clean")


def _clean_scene(scene: Dict[str, Any]) -> Dict[str, Any]:
    return {k: copy.deepcopy(v) for k, v in scene.items() if k not in _PRIVATE}


_PLAIN_GROUP_KEYS = {"type", "children", "id"}


def flatten_plain_groups(scene: Dict[str, Any]) -> Dict[str, Any]:
    """Groups that only hold children (no offset, motion, stagger or effect: recipes and blocks wrap layers in
    them) replaced by their children, so each part becomes its own block. Same drawing."""
    out = _clean_scene(scene)

    def walk(els):
        flat = []
        for e in els or []:
            if isinstance(e, dict) and str(e.get("type") or "").lower() == "group" \
                    and set(e) <= _PLAIN_GROUP_KEYS and isinstance(e.get("children"), list) \
                    and not any(isinstance(c, dict) and ("z" in c or "z" in (c.get("animate") or {}))
                                for c in e["children"]):
                flat.extend(walk(e["children"]))
            else:
                flat.append(e)
        return flat
    if isinstance(out.get("elements"), list) and not out.get("keyframes"):
        out["elements"] = walk(out["elements"])
    return out


def _label_of(n, pr: Dict[str, Any]) -> str:
    if n.type == "text":
        txt = str(pr.get("text") or "")
        if "{}" in txt and pr.get("value") is not None:
            txt = txt.replace("{}", "#")
        return " ".join(txt.split())[:C.STORYBOARD_LABEL_MAX]
    if n.type == "icon":
        return f"icon {pr.get('name') or ''}".strip()
    if n.type == "group":
        todo = list(n.children)
        while todo:
            c = todo.pop(0)
            if c.type == "text" and c.props.get("text"):
                return " ".join(str(c.props["text"]).split())[:C.STORYBOARD_LABEL_MAX]
            todo.extend(c.children)
        return n.id or "group"
    return n.id or ""


def _kind_of(n) -> Tuple[str, Optional[str]]:
    t = n.type
    if t == "text":
        return "text", None
    if t in ("image", "sprite"):
        return "image", None
    if t in ("line",):
        return "line", None
    if t == "arrow":
        return "arrow", None
    if t == "circle":
        return "shape", "ellipse"
    if t == "group":
        kinds, todo = set(), list(n.children)
        while todo:
            c = todo.pop()
            if c.type == "group":
                todo.extend(c.children)
            else:
                kinds.add(c.type)
        return ("text" if kinds == {"text"} else "element"), None
    return "shape", "rect"


def _colour(pr: Dict[str, Any]) -> Optional[str]:
    for k in ("fill", "colour", "stroke"):
        v = pr.get(k)
        if isinstance(v, str) and re.match(r"^(#[0-9a-fA-F]{6}|[a-z][a-z0-9_]{0,19})$", v.strip()) \
                and v.strip().lower() != "none":
            return v.strip()
    return None


def element_geometry(scene: Dict[str, Any], t: Optional[float] = None) -> Dict[str, Any]:
    """{width, height, t, background (picture count), elements: [{key, type, kind, shape, label, box, rot,
    colour, ref, id}]} for the scene's top-level elements in draw order (bottom first), measured by the scene
    renderer's own layout (props + bbox). ``t`` given: at that time; else a still at 0 and a moving scene by its
    layout pass: each element at its fullest size over the length (a reveal / scale-in measured built, not
    mid-way). VisualError when the scene does not validate."""
    from src.gallery.visuals import scene as S
    from src.gallery.visuals.defaults import current, heading_of
    fields = _clean_scene(scene)
    d = S.validate(fields)
    dflt = current()
    r = S._R(d, S._palette(None, dflt.theme, "classic"), {}, 1.0)
    r.app_font = dflt.app_font
    r.font = r.app_font if d["font"] == "theme" else (d["font"] or dflt.font)
    r.head = heading_of(r.font)
    dur = float(d["duration"] or 0.0)
    if t is not None:
        times = [float(t)]
    elif d["frames"] > 1 and dur > 0:
        times = [dur * i / 12 for i in range(13)]
        if d.get("poster") is not None:  # The built frame, never the out (blocks animate out)
            built_t = float(d["poster"])
            times = [tt for tt in times if tt <= built_t + 1e-6] + [built_t]
    else:
        times = [0.0]
    nodes = d["nodes"]
    bg = sum(1 for n in nodes if str(n.path).startswith("background"))
    out: List[Dict[str, Any]] = []
    for n in nodes:
        m = re.match(r"^elements\[(\d+)\]", str(n.path))
        if not m:
            continue
        key = str(int(m.group(1)) - bg)
        built = float(d["poster"]) if d.get("poster") is not None else dur * 0.6
        cands = []
        for tt in times:
            try:
                pr_t = S._props(n, tt - n.tshift, r)
                b = S._bbox(n, pr_t, r, tt - n.tshift)
            except Exception:
                continue
            s = float(pr_t.get("scale", 1) or 1)
            if abs(s - 1) > 1e-6:
                cx, cy = S.pivot(n, pr_t, r, tt - n.tshift)
                b = (cx + (b[0] - cx) * s, cy + (b[1] - cy) * s, cx + (b[2] - cx) * s, cy + (b[3] - cy) * s)
            cands.append((max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1]), tt, b, pr_t))
        if not cands:
            continue
        top = max(c[0] for c in cands)
        _a, _t, (x0, y0, x1, y1), pr = min((c for c in cands if c[0] >= top * 0.99 - 1e-6),
                                           key=lambda c: abs(c[1] - built))
        kind, shape = _kind_of(n)
        out.append({"key": key, "type": n.type, "kind": kind, "shape": shape, "label": _label_of(n, pr),
                    "box": [x0, y0, max(1.0, x1 - x0), max(1.0, y1 - y0)],
                    "rot": float(pr.get("rotate", 0) or 0), "colour": _colour(pr),
                    "ref": pr.get("ref") if n.type in ("image", "sprite") else None, "id": n.id or ""})
    return {"width": d["width"], "height": d["height"], "t": times[0] if len(times) == 1 else None, "background": bg,
            "elements": out, "duration": dur, "moving": d["frames"] > 1}


_FAMILY = {"text": "words", "group": "words", "rect": "shape", "circle": "shape", "path": "shape", "icon": "shape",
           "line": "line", "arrow": "line", "image": "image", "sprite": "image", "gradient": "fill", "noise": "fill",
           "repeat": "words"}


def element_keys(scene: Dict[str, Any]) -> List[str]:
    """Stable keys of a scene's top-level elements: ``#<id>`` when it has one, else its family (words, shape,
    line, image, fill) + ordinal (``words~2``), so a look change that keeps the parts keeps their keys."""
    out, seen = [], {}
    for e in scene.get("elements") or []:
        if not isinstance(e, dict):
            out.append(f"x~{len(out) + 1}")
            continue
        if e.get("id"):
            key = f"#{e['id']}"
        else:
            fam = _FAMILY.get(str(e.get("type") or "").lower(), str(e.get("type") or "x").lower())
            seen[fam] = seen.get(fam, 0) + 1
            key = f"{fam}~{seen[fam]}"
        n = 2
        base = key
        while key in out:
            key, n = f"{base}~{n}", n + 1
        out.append(key)
    return out


def _enter_fade(raw: Any) -> Optional[Dict[str, Any]]:
    """Enter pick from an element's own opacity track that starts near 0."""
    keys = ((raw or {}).get("animate") or {}).get("opacity") if isinstance(raw, dict) else None
    if not isinstance(keys, list) or len(keys) < 2:
        return None
    try:
        pts = [(float(k[0]), float(k[1])) for k in keys if isinstance(k, (list, tuple)) and len(k) >= 2]
    except (TypeError, ValueError):
        return None
    if not pts or pts[0][1] > 0.1:
        return None
    up = next((t for t, v in pts if v >= 0.9), None)
    if up is None:
        return None
    return {"effect": "fade", "delay": round(pts[0][0], 3), "duration": round(max(0.1, up - pts[0][0]), 3)}


def motion_from_scene(scene: Dict[str, Any], sx: float, sy: float, samples: int = 8) -> Dict[str, Dict[str, Any]]:
    """{element key: {path?, motion?}} from the scene's animation: the centre sampled over the length (a path
    when it travels over 4 px), an opacity track rising from 0 as an enter fade."""
    out: Dict[str, Dict[str, Any]] = {}
    raw_els = scene.get("elements") or []
    for i, raw in enumerate(raw_els):
        fade = _enter_fade(raw)
        if fade:
            out.setdefault(str(i), {})["motion"] = {"enter": fade}
    try:
        first = element_geometry(scene, t=0.0)
    except Exception:  # noqa: BLE001
        return out
    if not first.get("moving") or first["duration"] <= 0:
        return out
    dur = first["duration"]
    tracks: Dict[str, List[List[float]]] = {}
    for n in range(samples):
        t = dur * n / (samples - 1)
        try:
            geo = first if n == 0 else element_geometry(scene, t=t)
        except Exception:  # noqa: BLE001
            continue
        for e in geo["elements"]:
            x, y, w, h = e["box"]
            tracks.setdefault(e["key"], []).append([round((x + w / 2) * sx, 1), round((y + h / 2) * sy, 1)])
    from src.storyboard.doc import thin
    for key, pts in tracks.items():
        if len(pts) >= 2 and max(abs(p[0] - pts[0][0]) + abs(p[1] - pts[0][1]) for p in pts) > 4:
            out.setdefault(key, {})["path"] = {"points": thin(pts, 1.5), "duration": round(dur, 3)}
    return out


_NOUNS = {"rect": "box", "rectangle": "box", "circle": "circle", "ellipse": "oval", "path": "shape", "poly": "shape",
          "polygon": "shape"}


def _place_name(kind: str, x: float, y: float, w: float, h: float, fw: float, fh: float) -> str:
    cx, cy = (x + w / 2) / (fw or 1), (y + h / 2) / (fh or 1)
    row = "top" if cy < 1 / 3 else "bottom" if cy > 2 / 3 else ""
    col = "left" if cx < 1 / 3 else "right" if cx > 2 / 3 else ""
    if kind == "line":
        flat = w >= h
        where = row if flat else col
        return f"{where.capitalize()} rule" if where else ("Rule" if flat else "Divider")
    pos = " ".join(p for p in (row, col) if p) or "centre"
    return f"{pos.capitalize()} {_NOUNS.get(kind, str(kind or 'shape').replace('_', ' '))}"


def _number_repeats(blocks: List[Dict[str, Any]]) -> None:
    seen: Dict[str, int] = {}
    total: Dict[str, int] = {}
    for b in blocks:
        total[b["label"]] = total.get(b["label"], 0) + 1
    for b in blocks:
        lab = b["label"]
        if total[lab] < 2:
            continue
        seen[lab] = seen.get(lab, 0) + 1
        if seen[lab] > 1:
            b["label"] = f"{lab} {seen[lab]}"[:C.STORYBOARD_LABEL_MAX]


def panel_from_scene(scene: Dict[str, Any], *, width: int, height: int, label: str = "",
                     gallery_id: str = "", theme: Optional[str] = None, style: Optional[str] = None,
                     title: str = "", keep_scene: bool = True) -> Tuple[Dict[str, Any], List[str]]:
    """(panel, notes): one block per element (the biggest STORYBOARD_SEED_MAX_BLOCKS when there are more), boxes
    scaled from the scene's frame to the board's; the scene kept as the panel's source (``keep_scene`` False: a
    cutout, whose source is its own recipe fields, rig_pose.swap_in_characters)."""
    scene = flatten_plain_groups(scene)
    geo = element_geometry(scene)
    sx, sy = width / float(geo["width"]), height / float(geo["height"])
    els = geo["elements"]
    notes: List[str] = []
    if len(els) > C.STORYBOARD_SEED_MAX_BLOCKS:
        big = sorted(els, key=lambda e: -(e["box"][2] * e["box"][3]))[:C.STORYBOARD_SEED_MAX_BLOCKS]
        keep = {e["key"] for e in big}
        notes.append(f"{len(els) - len(keep)} small element(s) not put on the board (they stay in the render)")
        els = [e for e in els if e["key"] in keep]
    blocks = []
    anim = motion_from_scene(scene, sx, sy)
    for e in els:
        x, y, w, h = e["box"]
        # Whole px, so a measured -0.85 never reads as a 0-1 fraction note on every write
        b: Dict[str, Any] = {"kind": e["kind"], "label": e["label"], "x": round(x * sx), "y": round(y * sy),
                             "w": max(1, round(w * sx)), "h": max(1, round(h * sy)), "rotate": e["rot"],
                             "link": f"el:{e['key']}", "style": {}}
        if e["shape"] == "ellipse":
            b["style"]["shape"] = "ellipse"
        if e["colour"]:
            b["style"]["colour"] = e["colour"]
        if e["id"] and re.match(r"^[A-Za-z0-9_-]{1,40}$", e["id"]):
            b["id"] = e["id"]
        if not b["label"] and w >= geo["width"] * 0.95 and h >= geo["height"] * 0.95:
            b["label"] = "Background"
        if not b["label"] and e["type"] in ("image", "sprite"):
            b["label"] = "Picture"
        if not b["label"]:
            b["label"] = _place_name(e["type"], x, y, w, h, geo["width"], geo["height"])
        b.update(anim.get(e["key"]) or {})
        blocks.append(b)
    _number_repeats(blocks)
    if geo["background"]:
        notes.append("the picture background stays as it is (not a block)")
    src: Dict[str, Any] = {"kind": "visual", "label": label or "visual", "scene": _clean_scene(scene),
                           "seeded": [e["key"] for e in els]}
    if anim:
        src["motion"] = {k: v for k, v in anim.items() if k in src["seeded"]}
    if gallery_id:
        src["gallery_id"] = gallery_id
    if theme:
        src["theme"] = theme
    if style:
        src["style"] = style
    if not keep_scene:
        for k in ("scene", "seeded", "motion"):
            src.pop(k, None)
    elif len(json.dumps(src["scene"], default=str)) > C.STORYBOARD_SOURCE_MAX_BYTES:
        src.pop("scene")
        src.pop("seeded")
        notes.append("the scene is too big to keep with the board: blocks are a sketch of it, a render from the "
                     "board draws them fresh")
    dur = float(scene.get("duration") or 0) or float(geo.get("duration") or 0) or C.STORYBOARD_DEFAULT_SECONDS
    panel = {"title": title or label, "duration": min(dur, C.STORYBOARD_MAX_SECONDS), "blocks": blocks,
             "source": src}
    return panel, notes


def scene_from_args(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]
                    ) -> Tuple[Dict[str, Any], str, Optional[str], Optional[str]]:
    """visual-tool args (scene / recipe / block / template + animate / mermaid) -> (scene, label, theme, style)."""
    from src.gallery.visuals import VisualError, free_kind, scene_spec
    from src.gallery.visual_sources import prepare
    from src.tools.impl.visuals import build_request
    if not isinstance(args, dict) or not args:
        raise StoryboardError("visual: make tool args, e.g. {\"scene\": {...}} or {\"recipe\": \"title_card\", ...}")
    try:
        from src.tools.impl.visual_tools import clip_visual_args
        kind, fields = build_request(clip_visual_args(args))
        render_fields, _stored, _note = prepare(kind, fields, owner=owner, session_id=session_id)
        scene = scene_spec(kind, render_fields, theme=args.get("theme"), style=args.get("style"),
                           still_cards=True)
    except (VisualError, ValueError) as exc:
        raise StoryboardError(f"visual: {exc}".split("\n\nExpected:")[0][:1500])
    if scene is None:
        raise StoryboardError(f"visual: a still {kind} template has no elements to lay out; seed from a scene, "
                              "recipe, block or a template with animate")
    label = str((fields or {}).get("title") or kind)
    if free_kind(kind) == "recipe" or kind != "scene":
        label = f"{kind}: {label}" if label != kind else kind
    return scene, label[:C.STORYBOARD_LABEL_MAX], scene.get("_theme"), scene.get("_style")


def _picture_seconds(owner: Optional[str], gid: str) -> float:
    """An animated raster Gallery item's length in seconds (0 = still or unknown)."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import store as vstore
    try:
        with SessionLocal() as db:
            row = db.query(GalleryImage).filter(GalleryImage.id == gid).first()
            rel = row.vault_path if row is not None else ""
        if not rel:
            return 0.0
        from PIL import Image
        with Image.open(vstore.owner_root(owner) / rel) as im:
            n = getattr(im, "n_frames", 1)
            total = 0
            for i in range(n if n > 1 else 0):
                im.seek(i)
                total += int(im.info.get("duration") or 0)
        return total / 1000.0
    except Exception:  # noqa: BLE001
        return 0.0


def picture_panel(owner: Optional[str], gid: str, title: str, width: int, height: int
                  ) -> Tuple[Dict[str, Any], List[str]]:
    """A Gallery item with no parts to lay out (imported frames, Manim, a still chart) as one picture block filling
    the panel, linked to the item (what Adjust does for a frames card)."""
    secs = _picture_seconds(owner, gid)
    block = {"id": "picture", "kind": "image", "label": (title or "The picture")[:C.STORYBOARD_LABEL_MAX],
             "x": 0, "y": 0, "w": width, "h": height, "link": f"gallery:{gid}",
             "description": "the Gallery item as one picture"}
    panel = {"title": (title or "Picture")[:80], "blocks": [block],
             "duration": min(secs or C.STORYBOARD_DEFAULT_SECONDS, C.STORYBOARD_MAX_SECONDS),
             "source": {"kind": "visual", "label": title or "picture", "gallery_id": gid}}
    return panel, [f"gallery {gid} has no parts to lay out: one picture block (link gallery:{gid}) fills the "
                   "panel; add blocks around or over it"]


def gallery_source(owner: Optional[str], gid: str) -> Dict[str, Any]:
    """A Gallery item's spec: {"kind": "visual", "args"} for visual-tool, {"kind": "video", "spec", "video"} for
    edit_video renders. StoryboardError otherwise."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    key = str(gid or "").strip().removeprefix("gallery:")
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == key, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is None:
            raise StoryboardError(f"gallery_id {key}: not a Gallery item of yours")
        model = str(row.model or "")
        if model.startswith("make_video:"):
            from src.video import sources
            side = sources.read_video_spec(row) or {}
            if isinstance(side.get("edit_list"), dict):
                return {"kind": "video", "spec": side["edit_list"], "video": side.get("video_id") or ""}
        spec = vault_gallery.read_spec(row)
        title = row.prompt or ""
    if not isinstance(spec, dict) or not spec.get("template"):
        raise StoryboardError(f"gallery_id {key}: not a visual or edit_video item (nothing to lay out)")
    tpl = spec["template"]
    if tpl == "frames":
        return {"kind": "picture", "title": title, "gallery_id": key}
    fields = dict(spec.get("fields") or {})
    if tpl == "scene":
        args: Dict[str, Any] = {"scene": fields}
    elif tpl in _recipe_names():
        args = {"recipe": {"type": tpl, **fields}}
    else:
        args = {"template": tpl, "fields": fields}
    for k in ("theme", "style"):
        if spec.get(k):
            args[k] = spec[k]
    return {"kind": "visual", "args": args, "title": title, "gallery_id": key}


def _recipe_names() -> set:
    try:
        from src.gallery.visuals.recipes import RECIPES
        return set(RECIPES)
    except Exception:
        return set()


def latest_visual(owner: Optional[str], session_id: Optional[str]) -> Optional[str]:
    """Newest visual-tool / edit_video Gallery item of this chat."""
    if not session_id:
        return None
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage.id).filter(GalleryImage.session_id == session_id,
                                             GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        q = q.filter((GalleryImage.model.like("make_visual:%")) | (GalleryImage.model.like("make_video:%")))
        hit = q.order_by(GalleryImage.created_at.desc()).first()
    return hit[0] if hit else None


# ── video edit list -> panels ─────────────────────────────────────────────

_TEXT_BOX = {"title": (0.1, 0.38, 0.8, 0.24), "lower_third": (0.06, 0.72, 0.5, 0.14),
             "caption": (0.1, 0.84, 0.8, 0.1)}


def _clip_name(kind: str, c: Dict[str, Any]) -> str:
    if c.get("label"):
        return str(c["label"])
    if kind == "text":
        return str(c.get("text") or "Text")
    if c.get("visual"):
        return "Animation"
    s = str(c.get("src") or "")
    return s.split("/")[-1] if s and not s.startswith("gallery:") else (f"Gallery {s[8:16]}" if s else kind)


def _clip_box(c: Dict[str, Any], W: int, H: int, frame=None) -> Tuple[float, float, float, float, float]:
    """A picture clip's box (video placement, shared units) in board px with its turn (left, top, w, h, rotate):
    the box about the clip's turned centre, so the block turned about its centre is the clip's picture
    whatever its origin. The picture's own size is unknown here, so it counts as frame-shaped. No placement
    = the whole frame."""
    from src.video import placement as P
    fw, fh = frame or (float(W), float(H))
    try:
        return P.clip_box_on_board(c, (fw, fh), (fw, fh), (float(W), float(H)))
    except Exception:  # noqa: BLE001
        return 0.0, 0.0, float(W), float(H), 0.0


def panels_from_video(spec: Dict[str, Any], *, width: int, height: int, video_id: str = "",
                      ) -> Tuple[List[Dict[str, Any]], List[str]]:
    """(panels, notes): one panel per clip of the first picture track (video / image / animation), in time order;
    clips of later picture tracks and text clips that overlap it become blocks on it (track order = z-order)."""
    from src.video.spec import place, validate
    clean, _n = validate(spec)
    placed = place(clean, {})
    pics = [t for t in placed["tracks"] if t["kind"] in ("video", "image", "animation") and t["clips"]]
    texts = [t for t in placed["tracks"] if t["kind"] == "text" and t["clips"]]
    notes: List[str] = []
    if pics:
        base = pics[0]
        spans = [(c["start"], c["end"], c, base["kind"]) for c in base["clips"]]
    elif texts:
        base = texts[0]
        spans = [(c["start"], c["end"], c, "text") for c in base["clips"]]
    else:
        raise StoryboardError("video: the edit list has no picture or text clips to lay out")
    spans.sort(key=lambda s: s[0])
    if len(spans) > C.STORYBOARD_MAX_PANELS:
        notes.append(f"only the first {C.STORYBOARD_MAX_PANELS} of {len(spans)} clips became panels")
        spans = spans[:C.STORYBOARD_MAX_PANELS]
    clips_kept: Dict[str, Any] = {}
    panels = []
    for start, end, c, kind in spans:
        mid = (start + end) / 2.0
        blocks = []
        layers = [(kind, c)] + [(t["kind"], x) for t in placed["tracks"] if t is not base
                                and t["kind"] in ("video", "image", "animation", "text")
                                for x in t["clips"] if x["start"] <= mid < x["end"]]
        for lk, x in layers:
            name = _clip_name(lk, x)
            if lk == "text":
                fx, fy, fw, fh = _TEXT_BOX.get(x.get("style") or "title", _TEXT_BOX["title"])
                box = (fx * width, fy * height, fw * width, fh * height)
                word = "top_left" if x.get("style") == "lower_third" else "top"  # words hang from the box top
                if x.get("x") not in (None, "") or x.get("y") not in (None, ""):
                    from src.gallery.visuals import units as U
                    from src.video import placement as P
                    vf = P.frame_of(placed)
                    px, py, _given = P.text_point(x, vf)
                    word = P.text_anchor(x)
                    ax, ay = U.anchor_frac(word)
                    bw, bh = box[2], box[3]
                    box = (px * width / vf[0] - ax * bw, py * height / vf[1] - ay * bh, bw, bh)
                style = {"emphasis": "high"} if x.get("style") == "title" else {}
                blocks.append({"kind": "text", "label": name, "description": x.get("subtitle") or "",
                               "x": box[0], "y": box[1], "w": box[2], "h": box[3], "anchor": word, "style": style,
                               "link": f"clip:{x['id']}"})
            else:
                from src.video import placement as P
                bx, by, bw, bh, rot = _clip_box(x, width, height, P.frame_of(placed))
                blocks.append({"kind": "image", "label": name, "x": bx, "y": by, "w": bw, "h": bh,
                               **({"rotate": round(rot, 1)} if rot else {}),
                               "description": "video clip" if lk == "video" else "",
                               "link": f"clip:{x['id']}"})
            clips_kept[x["id"]] = {k: v for k, v in x.items() if k not in ("start", "end", "dur")} | {"_kind": lk}
        panels.append({"title": _clip_name(kind, c)[:C.STORYBOARD_LABEL_MAX], "duration": round(end - start, 2) or
                       C.STORYBOARD_DEFAULT_SECONDS, "blocks": blocks[:C.STORYBOARD_MAX_BLOCKS],
                       "source": {"kind": "video", "video": video_id, "label": f"video {video_id or ''}".strip(),
                                  "clips": {k: v for k, v in clips_kept.items()
                                            if any(b.get("link") == f"clip:{k}" for b in blocks)}}})
    return panels, notes
