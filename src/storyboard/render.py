"""Storyboard -> layout intent for visual-tool / edit_video.

* ``panel_scene``: a scene for one panel. A panel seeded from a visual starts from that scene: its elements in the
  board's z-order, moved / scaled / turned to their blocks (wrapped in a group, so their own animation stays),
  removed ones dropped, new blocks drawn fresh. Other blocks draw as rough stand-ins (text, shapes, arrows,
  linked pictures; placeholders for unlinked pictures; notes and groups are not drawn).
* ``wireframe``: every block as a labelled box (the read preview for vision models).
* ``apply_to_scene``: an agent-written scene + a panel: elements whose id is a block id (or the block's
  ``el:<id>`` link) follow the board's order; missing positions come from the blocks; ``exact`` puts them on
  the block boxes.
* ``edit_list``: an edit_video draft: one animation clip per panel (its scene), video-linked blocks as video
  clips underneath.
"""
from __future__ import annotations

import copy
import io
import math
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.storyboard.doc import StoryboardError

_EMPH_WEIGHT = {"low": 400, "normal": 600, "high": 800}
_EMPH_STROKE = {"low": 2, "normal": 4, "high": 6}
_EMPH_OPACITY = {"low": 0.4, "normal": 0.85, "high": 1.0}
_KIND_COLOUR = {"text": "text", "image": "s2", "logo": "s3", "shape": "accent", "arrow": "muted", "line": "muted",
                "note": "warn", "group": "border", "element": "s1"}


def _g(b: Dict[str, Any], k: str, d: Any = None) -> Any:
    return (b.get("style") or {}).get(k, d)


def _centre(b: Dict[str, Any]) -> Tuple[float, float]:
    return b["x"] + b["w"] / 2.0, b["y"] + b["h"] / 2.0


def _text_size(b: Dict[str, Any], text: str) -> float:
    lines = max(1, math.ceil(len(text) * 0.55 * (b["h"] * 0.5) / max(b["w"], 1.0)))
    return max(10.0, min(b["h"] * 0.6 / lines, b["w"] / max(4, len(text)) * 1.9, 220.0))


def _text_el(b: Dict[str, Any], text: str, *, colour: str, size: Optional[float] = None,
             weight: Optional[int] = None, centred: bool = False) -> Dict[str, Any]:
    """The words' block sits with its ``anchor`` (default top_left) on that point of the box, wrapped to the box
    width, lines aligned to the anchor's side; a baseline word puts the first line's baseline on the box
    bottom. ``centred`` = a caption in the middle of the box (picture placeholders)."""
    from src.gallery.visuals import units as U
    word = "centre" if centred else (b.get("anchor") if b.get("anchor") in U.ANCHORS else C.VISUAL_ANCHOR_DEFAULT)
    fx, fy = U.anchor_frac(word)
    el = {"type": "text", "text": text, "x": round(b["x"] + b["w"] * fx, 1), "y": round(b["y"] + b["h"] * fy, 1),
          "anchor": word, "size": round(size or _text_size(b, text), 1),
          "w": round(b["w"], 1), "colour": colour,
          "weight": weight or _EMPH_WEIGHT.get(_g(b, "emphasis", "normal"), 600)}
    _turn(el, b)
    return el


def _turn(el: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """The block's rotate (+ clockwise) and pivot on a stand-in element. The pivot is the block box's centre (or
    its ``origin``), so every part of the block turns about the same point."""
    if not b.get("rotate"):
        return el
    el["rotate"] = b["rotate"]
    o = b.get("origin")
    if isinstance(o, list):
        el["origin"] = list(o)
    else:
        px, py = pivot(b)
        el["origin"] = [round(px, 2), round(py, 2)]
    return el


def v1_text_shift(b: Dict[str, Any], W: float, H: float) -> Tuple[float, float]:
    """(dy, pivot dx): px to move a units-1 text block down so its words, drawn centred on the box before and
    hanging from the box top now, stay in place (half the box height less half the words' block height,
    measured by the scene's own text layout), and where the words' centre (the old rotation pivot) sits from
    the box centre across."""
    from src.storyboard.seed import element_geometry
    box = {k: float(b[k]) for k in ("x", "y", "w", "h")}
    st = dict(b.get("style") or {})
    blk = {**box, "style": st, "label": b.get("label"), "anchor": b.get("anchor")}
    text = b.get("label") or b.get("description") or "Text"
    el = _text_el(blk, text, colour="text")
    el.pop("rotate", None)
    el.pop("origin", None)
    geo = element_geometry({"width": int(W), "height": int(H), "elements": [el]})
    x0, top, wide, high = geo["elements"][0]["box"]
    dy = round(box["y"] + box["h"] / 2.0 - high / 2.0 - top, 1)
    return dy, round(x0 + wide / 2.0 - (box["x"] + box["w"] / 2.0), 1)


def _linked_ref(b: Dict[str, Any]) -> Optional[str]:
    link = str(b.get("link") or "")
    if link.startswith("gallery:"):
        return link[8:]
    if link and not link.startswith(("el:", "clip:")) and link.lower().endswith(
            (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")):
        return link
    return None


def block_elements(b: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Rough stand-in elements for one block (empty for notes and groups), wrapped in a group that plays its
    motion picks / path when it has any."""
    els = _plain_elements(b)
    if b.get("opacity") is not None and els:
        for e in els:
            e["opacity"] = b["opacity"]
    return with_z(with_motion(els, b), b)


def with_z(els: List[Dict[str, Any]], b: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The block's z (depth in its layer; a number or "ground") on its top-level elements."""
    if b.get("z") not in (None, ""):
        for e in els:
            e["z"] = b["z"]
    return els


def pivot(b: Dict[str, Any]) -> Tuple[float, float]:
    """The point a block turns about: its box centre, or its ``origin``."""
    o = b.get("origin")
    if isinstance(o, list):
        return float(o[0]), float(o[1])
    if not o:
        return _centre(b)
    from src.gallery.visuals import units as U
    word, dx, dy = (o.get("anchor"), o.get("dx", 0), o.get("dy", 0)) if isinstance(o, dict) else (o, 0, 0)
    fx, fy = U.anchor_frac(U.anchor(word))
    return b["x"] + fx * b["w"] + float(dx or 0), b["y"] + fy * b["h"] + float(dy or 0)


def _plain_elements(b: Dict[str, Any]) -> List[Dict[str, Any]]:
    kind = b["kind"]
    if kind == "character":
        from src.storyboard.rig_pose import character_elements
        drawn = character_elements(b)
        if drawn:
            return drawn
        kind = "image"
    colour = _g(b, "colour") or ("text" if kind == "text" else "accent")
    rot = b.get("rotate") or 0
    if kind in ("note", "group"):
        return []
    if kind == "text":
        return [_text_el(b, b.get("label") or b.get("description") or "Text", colour=colour)]
    if kind in ("image", "logo", "element"):
        ref = _linked_ref(b)
        if ref:
            el = {"type": "image", "ref": ref, "x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"],
                  "fit": "contain" if kind == "logo" else "cover"}
            return [_turn(el, b)]
        frame = {"type": "rect", "x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"], "fill": "surface",
                 "stroke": "muted", "stroke_width": 2, "r": min(b["w"], b["h"]) / 2 if kind == "logo" else 6}
        out = [_turn(frame, b)]
        cap = b.get("label") or ("Logo" if kind == "logo" else "Picture")
        out.append(_text_el(b, cap, colour="muted",
                            size=max(10.0, min(b["h"] * 0.12, 28.0)), weight=500, centred=True))
        return out
    if kind in ("arrow", "line"):
        cx, cy = _centre(b)
        px, py = pivot(b)
        a = math.radians(rot)
        ca, sa = math.cos(a), math.sin(a)

        def turn(x, y):
            return px + (x - px) * ca - (y - py) * sa, py + (x - px) * sa + (y - py) * ca
        (x0, y0), (x1, y1) = turn(cx - b["w"] / 2.0, cy), turn(cx + b["w"] / 2.0, cy)
        return [{"type": kind, "x": round(x0, 1), "y": round(y0, 1), "x2": round(x1, 1),
                 "y2": round(y1, 1), "stroke": colour,
                 "stroke_width": _EMPH_STROKE.get(_g(b, "emphasis", "normal"), 4)}]
    shape = {"type": "rect", "x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"], "fill": colour,
             "opacity": _EMPH_OPACITY.get(_g(b, "emphasis", "normal"), 0.85),
             "r": min(b["w"], b["h"]) / 2.0 if _g(b, "shape") == "ellipse" else 8}
    return [_turn(shape, b)]


def _keys_add(anim: Dict[str, List], prop: str, keys: List[List[float]]) -> None:
    anim.setdefault(prop, []).extend(keys)


def motion_animate(b: Dict[str, Any], *, panel_seconds: float = 0.0) -> Tuple[Dict[str, Any], float]:
    """(animate tracks for a wrapper group, end time) from a block's motion picks: enter (fade / rise / drop /
    scale / rotate; other effects fade), emphasis (a pulse mid-hold), exit (the enter's reverse)."""
    from src.storyboard.doc import timing
    mo = b.get("motion") or {}
    if not mo:
        return {}, 0.0
    tm = timing(b, panel_seconds or 0.0)
    anim: Dict[str, List] = {}
    h = float(b.get("h") or 100)

    def phase(pick, t0, t1, out):
        eff = pick.get("effect") or "fade"
        if eff == "none":
            return
        k = float(pick.get("distance") or 1.0)
        a, z = (0.0, 1.0) if not out else (1.0, 0.0)
        _keys_add(anim, "opacity", [[t0, a], [t1, z]])
        if eff in ("rise", "drop", "slam"):
            off = h * 0.4 * k * (1 if eff == "rise" else -1)
            _keys_add(anim, "y", [[t0, off if not out else 0.0], [t1, 0.0 if not out else -off]])
        elif eff == "scale":
            _keys_add(anim, "scale", [[t0, 0.6 if not out else 1.0], [t1, 1.0 if not out else 0.6]])
        elif eff == "rotate":
            _keys_add(anim, "rotate", [[t0, -20.0 if not out else 0.0], [t1, 0.0 if not out else 20.0]])
    end = 0.0
    if mo.get("enter"):
        t0 = tm["start"]
        phase(mo["enter"], t0, t0 + tm["enter"], False)
        end = t0 + tm["enter"]
    hold_end = tm["start"] + tm["enter"] + tm["hold"]
    if mo.get("emphasis") and (mo["emphasis"].get("effect") or "none") != "none":
        # The pulse's own delay / duration; keys never before 0 (no enter / zero hold)
        em = mo["emphasis"]
        half = max(0.05, float(em.get("duration") or 0.3) / 2)
        if em.get("delay") is not None:
            mid = tm["start"] + tm["enter"] + float(em["delay"]) + half
        else:
            mid = tm["start"] + tm["enter"] + tm["hold"] / 2
        mid = max(mid, half)
        _keys_add(anim, "scale", [[mid - half, 1.0], [mid, 1.08], [mid + half, 1.0]])
        end = max(end, mid + half)
    if mo.get("exit"):
        phase(mo["exit"], hold_end, hold_end + tm["exit"], True)
        end = hold_end + tm["exit"]
    for prop, keys in anim.items():
        keys.sort(key=lambda k: k[0])
        anim[prop] = [[round(t, 3), round(v, 3)] for t, v in keys]
    return anim, end


def with_motion(els: List[Dict[str, Any]], b: Dict[str, Any], *, panel_seconds: float = 0.0) -> List[Dict[str, Any]]:
    """``els`` in a group playing the block's motion picks and path (centre follows it), else ``els``."""
    if not els or not (b.get("motion") or b.get("path")):
        return els
    g: Dict[str, Any] = {"type": "group", "children": els}
    anim, _end = motion_animate(b, panel_seconds=panel_seconds)
    if anim:
        g["animate"] = anim
        ease = ((b.get("motion") or {}).get("enter") or {}).get("ease")
        if ease:
            g["ease"] = ease
    pa = b.get("path")
    if pa and len(pa.get("points") or []) >= 2:
        start = float(pa.get("delay") or ((b.get("motion") or {}).get("enter") or {}).get("delay") or 0.0)
        dur = float(pa.get("duration") or 1.0)
        g["along"] = {"points": pa["points"], "start": round(start, 3), "end": round(start + dur, 3),
                      "ease": pa.get("ease") or "in_out"}
    return [g]


def _scaled(b: Dict[str, Any], kx: float, ky: float) -> Dict[str, Any]:
    out = dict(b, x=b["x"] * kx, y=b["y"] * ky, w=b["w"] * kx, h=b["h"] * ky)
    if b.get("path"):
        out["path"] = dict(b["path"], points=[[p[0] * kx, p[1] * ky] for p in b["path"]["points"]])
    o = b.get("origin")
    if isinstance(o, list):
        out["origin"] = [o[0] * kx, o[1] * ky]
    elif isinstance(o, dict):
        out["origin"] = dict(o, dx=float(o.get("dx") or 0) * kx, dy=float(o.get("dy") or 0) * ky)
    return out


def _moved(raw: Dict[str, Any], was: Tuple[float, float, float, float], was_rot: float,
           box: Tuple[float, float, float, float], rot: float,
           pivot_at: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
    """``raw`` (bounds ``was``) placed on ``box``: a group shifted by the centre move, scaled about its centre by
    the smaller size ratio, turned by the rotation change about ``pivot_at`` (the block's origin, scene px;
    None = the box centre). Unchanged within 1 px / 0.5 deg: ``raw`` itself."""
    wx, wy, ww, wh = was
    bx, by, bw, bh = box
    dx, dy = (bx + bw / 2.0) - (wx + ww / 2.0), (by + bh / 2.0) - (wy + wh / 2.0)
    s = min(bw / max(ww, 1.0), bh / max(wh, 1.0))
    dr = rot - was_rot
    if abs(dx) < 1 and abs(dy) < 1 and abs(s - 1) < 0.02 and abs(dr) < 0.5:
        return raw
    g: Dict[str, Any] = {"type": "group", "x": round(dx, 1), "y": round(dy, 1), "children": [raw]}
    if abs(s - 1) >= 0.02:
        g["scale"] = round(s, 3)
    if abs(dr) >= 0.5:
        cx, cy = bx + bw / 2.0, by + bh / 2.0
        if pivot_at is None or (abs(pivot_at[0] - cx) < 0.5 and abs(pivot_at[1] - cy) < 0.5):
            g["rotate"] = round(dr, 1)
        else:
            g = {"type": "group", "rotate": round(dr, 1), "origin": [round(pivot_at[0], 2), round(pivot_at[1], 2)],
                 "children": [g]}
    return g


def _seeded_block(b: Dict[str, Any], raw_els: List[Dict[str, Any]], boxes: Dict[str, Any], placed: set,
                  src: Dict[str, Any], kx: float, ky: float, seconds: float) -> List[Dict[str, Any]]:
    """Elements of one block of a seeded panel: its source element moved onto the block (own animation kept, or
    the block's motion picks), else a stand-in."""
    link = str(b.get("link") or "")
    key = link[3:] if link.startswith("el:") else None
    if key is not None and key.isdigit() and int(key) < len(raw_els) and key not in placed:
        placed.add(key)
        e = boxes.get(key)
        raw = copy.deepcopy(raw_els[int(key)])
        if e is None:
            return [raw]
        box = (b["x"] * kx, b["y"] * ky, b["w"] * kx, b["h"] * ky)
        px, py = pivot(b)
        moved = _moved(raw, tuple(e["box"]), e["rot"], box, float(b.get("rotate") or 0), (px * kx, py * ky))
        own = (src.get("motion") or {}).get(key) or {}
        if b.get("motion") == own.get("motion") and b.get("path") == own.get("path"):
            return with_z([moved], b)
        return with_z(with_motion([moved], _scaled(b, kx, ky), panel_seconds=seconds), b)
    return block_elements(_scaled(b, kx, ky))


def layer_looks(doc: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """{layer: {opacity?, blend?}} for board layers with a look (drawn as scene layers draw theirs: the layer's
    blocks in one group with that opacity / blend)."""
    return {L["name"]: {k: L[k] for k in ("opacity", "blend") if k in L}
            for L in doc.get("layers") or [] if "opacity" in L or "blend" in L}


def _as_block(made: List[Dict[str, Any]], b: Dict[str, Any], taken: set) -> List[Dict[str, Any]]:
    """A block's elements as ONE top-level scene element named by the block id, in the block's layer, carrying its
    z: the scene sorts z inside each board layer only, and its stacking line names blocks and real layers.
    One element without an id takes the id; else a plain group wraps them."""
    from src.storyboard.doc import layer_of
    if not made:
        return made
    from src.storyboard.attach import _inner
    bid = b.get("id") if b.get("id") and b["id"] not in taken else None
    if len(made) == 1 and not made[0].get("layer"):
        el = made[0]
        if _inner(el).get("id"):
            bid = None
    else:
        kids = []
        for e in made:
            e = dict(e)
            lay = e.pop("layer", None)
            if lay and not b.get("layer"):
                b = dict(b, layer=lay)
            for k in ("above", "below", "front", "back"):
                e.pop(k, None)
            kids.append(e)
        el = {"type": "group", "children": kids}
    if bid:
        el["id"] = bid
        taken.add(bid)
    if layer_of(b) != C.LAYER_DEFAULT:
        el["layer"] = layer_of(b)
    else:
        el.pop("layer", None)
    if b.get("z") not in (None, ""):
        el["z"] = b["z"]
    return [el]


def _strip_child_layer(el: Dict[str, Any]) -> None:
    """A group child cannot take ``layer`` (the top-level element carries it)."""
    for c in el.get("children") or []:
        if isinstance(c, dict):
            c.pop("layer", None)
            _strip_child_layer(c)


def _scene_layers(doc: Dict[str, Any], base: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
    """The board's declared layers as scene layers (order back to front, opacity / blend looks); a seeded scene's
    own declared layers kept. [] when the board declares none."""
    rows = [{"name": L["name"], **{k: L[k] for k in ("opacity", "blend") if k in L}}
            for L in doc.get("layers") or []]
    if not rows:
        return list(base or [])
    names = {r["name"] for r in rows}
    return [L for L in base or [] if isinstance(L, dict) and L.get("name") not in names] + rows


def layers_as_groups(sc: Dict[str, Any]) -> Dict[str, Any]:
    """A panel scene's board layers as one group per layer, back to front (layer look on the group), for places
    that nest the scene in a group (a group child cannot take ``layer``); z still compares inside each layer
    only."""
    from src.gallery.visuals import layering as LY
    els = sc.get("elements") or []
    decl = [L for L in sc.get("layers") or [] if isinstance(L, dict) and L.get("name")]
    if not decl and not any(isinstance(e, dict) and e.get("layer") for e in els):
        return sc
    looks = {L["name"]: {k: L[k] for k in ("opacity", "blend") if k in L} for L in decl}
    rows: Dict[str, List[Dict[str, Any]]] = {}
    for e in els:
        e = dict(e)
        rows.setdefault(e.pop("layer", None) or C.LAYER_DEFAULT, []).append(e)
    out = []
    for name in LY.order([L["name"] for L in decl] + [n for n in rows if n not in looks
                                                        and n not in C.LAYER_NAMES]):
        if rows.get(name):
            out.append({"type": "group", "id": f"_layer_{name}"[:60], "children": rows[name], **looks.get(name, {})})
    return {**{k: v for k, v in sc.items() if k != "layers"}, "elements": out}


def panel_scene(doc: Dict[str, Any], panel: Dict[str, Any], *, transparent: bool = False,
                skip_video: bool = False) -> Tuple[Dict[str, Any], List[str]]:
    """(scene fields, notes) drawing one panel at the board's frame (a seeded panel: its source's frame)."""
    from src.storyboard.seed import element_geometry
    from src.storyboard import attach as SA
    W, H = doc["width"], doc["height"]
    src = panel.get("source") or {}
    scene_src = src.get("scene") if isinstance(src.get("scene"), dict) else None
    if scene_src is None:
        panel = SA.follow_plain(doc, [panel])[0]
    notes: List[str] = []
    from src.storyboard.doc import hidden_layers, layer_of, stack
    hid = hidden_layers(doc)
    blocks = stack([b for b in panel["blocks"] if not (skip_video and _video_link(b, src))
                    and layer_of(b) not in hid])  # Z inside the layer wins over list order
    if scene_src is not None:
        base = copy.deepcopy(scene_src)
        raw_els = list(base.get("elements") or [])
        geo = element_geometry(scene_src)
        sw, sh = float(geo["width"]), float(geo["height"])
        kx, ky = sw / W, sh / H
        boxes = {e["key"]: e for e in geo["elements"]}
        seeded = set(src.get("seeded") or [])
        placed = set()
        out: List[Dict[str, Any]] = [copy.deepcopy(e) for i, e in enumerate(raw_els)
                                     if str(i) not in seeded]  # never on the board: under the rest, as they were
        at_index: Dict[str, int] = {}
        live = SA.events(doc, [panel])
        taken = {str(e.get("id")) for e in out if isinstance(e, dict) and e.get("id")}
        taken |= {str(e.get("id")) for e in raw_els if isinstance(e, dict) and e.get("id")}
        for b in blocks:
            made = _seeded_block(b, raw_els, boxes, placed, src, kx, ky, float(panel["duration"]))
            made = _as_block(made, b, taken)
            if len(made) == 1:
                at_index[b["id"]] = len(out)
            out.extend(made)
        pairs = [{"rider": at_index[b["id"]], "target": at_index[live[b["id"]][0]["to"]],
                  "point": live[b["id"]][0]["point"] or "centre", "follow": live[b["id"]][0]["follow"],
                  "box": (b["x"] * kx, b["y"] * ky, b["w"] * kx, b["h"] * ky)}
                 for b in blocks if b["id"] in live and b["id"] in at_index and live[b["id"]][0]["to"] in at_index]
        gone = sorted(seeded - placed, key=lambda k: int(k) if k.isdigit() else 0)
        if gone:
            notes.append(f"{len(gone)} element(s) of the source left out (taken off the board)")
        base["elements"] = out or [{"type": "rect", "x": 0, "y": 0, "w": 1, "h": 1, "opacity": 0}]
        lays = _scene_layers(doc, base.get("layers"))
        if lays:
            base["layers"] = lays
        if pairs:
            base = SA.attach_scene(base, pairs, notes)
        if transparent:
            base["background"] = "none"
        return base, notes
    taken: set = set()
    els = [e for b in blocks for e in _as_block(block_elements(b), b, taken)]
    skipped = sum(1 for b in blocks if b["kind"] in ("note", "group"))
    if skipped:
        notes.append(f"{skipped} note / group block(s) are guidance, not drawn")
    scene = {"width": W, "height": H, "background": "none" if transparent else "bg",
             "elements": els or [{"type": "rect", "x": 0, "y": 0, "w": 1, "h": 1, "opacity": 0}]}
    lays = _scene_layers(doc)
    if lays:
        scene["layers"] = lays
    if any(b.get("motion") or b.get("path") for b in blocks):
        scene["duration"] = float(panel["duration"])
    if panel.get("title"):
        scene["title"] = panel["title"]
    return scene, notes


def wireframe(doc: Dict[str, Any], panel: Dict[str, Any]) -> Dict[str, Any]:
    """Scene of labelled boxes, one per block, bottom to top, with the panel title."""
    W, H = doc["width"], doc["height"]
    k = W / 1280.0
    els: List[Dict[str, Any]] = []
    from src.storyboard.doc import stack
    for b in stack(panel["blocks"]):
        colour = _g(b, "colour") or _KIND_COLOUR.get(b["kind"], "accent")
        if b["kind"] in ("arrow", "line"):
            el = block_elements(b)[0]
            el["stroke"] = colour
            els.append(el)
            continue
        box = {"type": "rect", "x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"], "fill": colour,
               "opacity": 0.22 if b["kind"] != "note" else 0.45, "r": min(b["w"], b["h"]) / 2.0
               if _g(b, "shape") == "ellipse" or b["kind"] == "logo" else 6}
        edge = {"type": "rect", "x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"], "fill": "none",
                "stroke": colour, "stroke_width": 2 * k, "r": box["r"]}
        if b["kind"] in ("group", "image", "logo", "element"):
            edge["dash"] = [8 * k, 6 * k]
        els += [_turn(box, b), _turn(edge, b)]
        cap = f"{b['id']} {b['kind']}" + (f": {b['label']}" if b.get("label") else "")
        els.append(_turn({"type": "text", "text": cap[:80], "x": b["x"] + 8 * k, "y": b["y"] + 8 * k,
                          "anchor": "top_left", "size": max(11.0, min(20 * k, b["h"] * 0.3)), "colour": "text",
                          "weight": 600, "w": max(20.0, b["w"] - 16 * k)}, b))
    title = panel.get("title") or panel["id"]
    els.append({"type": "text", "text": f"{title} ({panel['duration']:g} s)", "x": W - 12 * k, "y": H - 12 * k,
                "anchor": "bottom_right", "size": 16 * k, "colour": "muted"})
    over, strip, sh = motion_overlay(doc, panel)
    els += over
    if strip:
        els.append({"type": "rect", "x": 0, "y": H, "w": W, "h": sh, "fill": "surface"})
        els += strip
    return {"width": W, "height": int(round(H + sh)), "background": "bg", "elements": els}


def preview_jpeg(doc: Dict[str, Any], panel: Dict[str, Any]) -> bytes:
    """Wireframe as a JPEG at STORYBOARD_PREVIEW_WIDTH (the read action's image for vision models)."""
    from PIL import Image
    from src.gallery.visuals import render
    w = C.STORYBOARD_PREVIEW_WIDTH
    # Drawn at a render scale (about twice the preview width), never a different coordinate space
    k = min(1.0, w * C.STORYBOARD_PREVIEW_SUPERSAMPLE / max(1.0, float(doc["width"])))
    wf = wireframe(doc, panel)
    wf = {**wf, "width": max(64, int(round(wf["width"] * k))), "height": max(64, int(round(wf["height"] * k))),
          "elements": [{"type": "group", "scale": round(k, 5), "origin": [0, 0], "children": wf["elements"]}]}
    vis = render("scene", wf, fmt="png", scale=1.0)
    im = Image.open(io.BytesIO(vis.raster)).convert("RGB")
    if im.width > w:
        im = im.resize((w, max(1, round(im.height * w / im.width))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def intent_lines(doc: Dict[str, Any], panel: Dict[str, Any]) -> List[str]:
    """What the board asks for, bottom to top: the agent refines from these."""
    from src.storyboard.doc import stack
    out = []
    for i, b in enumerate(stack(panel["blocks"])):
        line = f"{i + 1}. {b['id']} {b['kind']}"
        if b.get("label"):
            line += f" {b['label']!r}"
        if b.get("layer"):
            line += f" layer {b['layer']}"
        if b.get("z") not in (None, ""):
            line += f" z {b['z']}"
        line += f" at [{int(b['x'])},{int(b['y'])},{int(b['w'])},{int(b['h'])}]"
        if b.get("rotate"):
            line += f" rotate {b['rotate']} (clockwise)"
        if b.get("description"):
            line += f": {b['description']}"
        out.append(line)
    return out


# ── agent scene + board ───────────────────────────────────────────────────

def apply_to_scene(scene: Dict[str, Any], doc: Dict[str, Any], panel: Dict[str, Any], *,
                   exact: bool = False) -> Tuple[Dict[str, Any], List[str]]:
    """(scene, notes): elements matched to blocks (element id = block id, or block link el:<element id>) take the
    board's z-order among themselves; rough: missing x / y / w / h come from the block (scaled to the scene's
    frame); exact: matched elements are placed on their block boxes."""
    from src.storyboard.seed import element_geometry
    out = copy.deepcopy(scene)
    inner = out.get("scene") if isinstance(out.get("scene"), dict) else out
    els = inner.get("elements")
    if not isinstance(els, list):
        return out, ["the scene has no elements list: the storyboard was not applied"]
    sw = float(inner.get("width") or C.VISUAL_SCENE_DEFAULT_SIZE[0])
    sh = float(inner.get("height") or C.VISUAL_SCENE_DEFAULT_SIZE[1])
    kx, ky = sw / doc["width"], sh / doc["height"]
    by_id: Dict[str, Dict[str, Any]] = {}
    for b in panel["blocks"]:
        by_id.setdefault(b["id"], b)
        link = str(b.get("link") or "")
        if link.startswith("el:") and not link[3:].isdigit():
            by_id.setdefault(link[3:], b)
    matched = [(i, by_id[str(e.get("id"))]) for i, e in enumerate(els)
               if isinstance(e, dict) and str(e.get("id") or "") in by_id]
    notes: List[str] = []
    for i, b in matched:
        e = els[i]
        box = (b["x"] * kx, b["y"] * ky, b["w"] * kx, b["h"] * ky)
        if e.get("x") is None and e.get("cx") is None:
            from src.gallery.visuals import units as U
            bx, by, bw, bh = box
            if e.get("type") == "circle":
                e.setdefault("r", round(min(bw, bh) / 2, 1))
                side = 2 * float(e["r"]) if isinstance(e["r"], (int, float)) else min(bw, bh)
                bx, by, bw, bh = bx + (bw - side) / 2, by + (bh - side) / 2, side, side
            elif e.get("type") == "text":
                e.setdefault("anchor", b.get("anchor") or C.VISUAL_ANCHOR_DEFAULT)
                e.setdefault("w", round(bw, 1))
            try:
                fx, fy = U.anchor_frac(U.anchor(e.get("anchor")))
            except U.UnitError:
                fx, fy = 0.0, 0.0
            e["x"], e["y"] = round(bx + fx * bw, 1), round(by + fy * bh, 1)
        if e.get("type") in ("rect", "image", "gradient", "noise", "sprite") and e.get("w") is None:
            e["w"], e["h"] = round(box[2], 1), round(box[3], 1)
        if e.get("rotate") is None and b.get("rotate"):
            e["rotate"] = b["rotate"]
            o = b.get("origin")
            if e.get("origin") is None and o not in (None, ""):
                if isinstance(o, list):
                    e["origin"] = [round(o[0] * kx, 2), round(o[1] * ky, 2)]
                elif isinstance(o, dict):
                    e["origin"] = dict(o, dx=float(o.get("dx") or 0) * kx, dy=float(o.get("dy") or 0) * ky)
                else:
                    e["origin"] = o
        if e.get("z") is None and b.get("z") not in (None, ""):
            e["z"] = b["z"]
    if exact and matched:
        try:
            geo = element_geometry(inner)
        except Exception as exc:  # noqa: BLE001
            geo = None
            notes.append(f"exact placement skipped ({str(exc).splitlines()[0][:160]})")
        if geo:
            boxes = {int(e["key"]): e for e in geo["elements"] if e["key"].lstrip("-").isdigit()}
            for i, b in matched:
                g = boxes.get(i)
                if g is not None:
                    box = (b["x"] * kx, b["y"] * ky, b["w"] * kx, b["h"] * ky)
                    px, py = pivot(b)
                    els[i] = _moved(els[i], tuple(g["box"]), g["rot"], box, float(b.get("rotate") or 0),
                                    (px * kx, py * ky))
    for i, b in matched:
        if b.get("layer") and els[i].get("layer") is None:
            if els[i].get("type") == "group" and els[i].get("z") is None and b.get("z") not in (None, ""):
                els[i]["z"] = b["z"]
            els[i]["layer"] = b["layer"]
            _strip_child_layer(els[i])
    if any(b.get("layer") for _i, b in matched) and doc.get("layers"):
        inner["layers"] = _scene_layers(doc, inner.get("layers"))
    from src.storyboard.doc import stack
    z = {b["id"]: i for i, b in enumerate(stack(panel["blocks"]))}
    slots = [i for i, _b in matched]
    ordered = sorted(matched, key=lambda m: z[m[1]["id"]])
    new_els = list(els)
    for slot, (i, _b) in zip(slots, ordered):
        new_els[slot] = els[i]
    inner["elements"] = new_els
    hit = {b["id"] for _i, b in matched}
    missing = [b for b in panel["blocks"] if b["id"] not in hit and b["kind"] not in ("note", "group")]
    if matched:
        notes.append(f"storyboard {panel['id']}: {len(matched)} element(s) follow the board's order"
                     + (" and boxes" if exact else " (rough placement; set exact for the block boxes)"))
    else:
        notes.append(f"storyboard {panel['id']}: no element ids match its blocks (give elements the block ids)")
    if missing:
        notes.append("not drawn yet: " + "; ".join(
            f"{b['id']} {b['kind']} {b.get('label') or ''}".strip() + (f" ({b['description']})" if b.get("description") else "")
            for b in missing[:12]))
    guide = [b for b in panel["blocks"] if b["kind"] == "note"]
    if guide:
        notes.append("notes on the board: " + "; ".join(b.get("label") or b.get("description") or "" for b in guide[:8]))
    return out, notes


# ── edit_video draft ──────────────────────────────────────────────────────

def _video_link(b: Dict[str, Any], src: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The video clip a block stands for (link clip:<id> of the seeded edit list, or a video file / Gallery
    video id with kind image + description 'video clip')."""
    link = str(b.get("link") or "")
    if link.startswith("clip:"):
        c = (src.get("clips") or {}).get(link[5:])
        if isinstance(c, dict) and c.get("_kind") == "video":
            return c
        return None
    if link.lower().endswith((".mp4", ".webm", ".mov", ".mkv")):
        return {"src": link, "_kind": "video"}
    return None


def preset_for(doc: Dict[str, Any]) -> str:
    return "shorts_1080x1920" if doc["height"] > doc["width"] else C.VIDEO_DEFAULT_PRESET


def edit_list(doc: Dict[str, Any], panels: List[Dict[str, Any]], owner: Optional[str] = None
              ) -> Tuple[Dict[str, Any], List[str]]:
    """(edit_video edit list, notes): panels in order, each ``duration`` long; its scene as an animation clip
    (transparent over video-linked blocks, which become video clips at their boxes). A panel seeded from a cutout
    is its cutout (beats replayed, rig_pose.seeded_cutout)."""
    if not panels:
        raise StoryboardError("storyboard: no panels")
    vids: List[Dict[str, Any]] = []
    anims: List[Dict[str, Any]] = []
    notes: List[str] = []
    t = 0.0
    W, H = doc["width"], doc["height"]
    for p in panels:
        src = p.get("source") or {}
        dur = float(p["duration"])
        from src.storyboard.doc import hidden_layers, layer_of
        hid = hidden_layers(doc)
        under = [(b, _video_link(b, src)) for b in p["blocks"] if layer_of(b) not in hid]
        under = [(b, c) for b, c in under if c]
        for b, c in under:
            clip = {k: v for k, v in c.items() if not k.startswith("_") and k not in (
                "id", "start", "duration", "x", "y", "w", "h", "anchor", "scale", "scale_x", "scale_y", "rotate",
                "origin", "transition")}
            clip.update({"start": round(t, 3), "duration": round(dur, 3)})
            full = b["w"] >= W * 0.95 and b["h"] >= H * 0.95 and abs(b["x"]) < W * 0.03 and abs(b["y"]) < H * 0.03
            if not full or b.get("rotate"):
                from src.video import placement as VP
                clip.update(VP.board_clip(b, (float(W), float(H)), VP.frame_of(preset_for(doc))))
            elif b.get("z") not in (None, ""):
                from src.storyboard.doc import zkey
                clip["z"] = zkey(b)
            vids.append(clip)
        from src.storyboard.rig_pose import seeded_cutout
        seeded = None if under else seeded_cutout(doc, [p], owner)
        if seeded is not None:  # The cutout itself, never a still of its cast
            fields, n = seeded
            notes += [f"{p['id']}: {x}" for x in n]
            from src.tools.impl.visual_tools import make_tool_for
            anims.append({"visual": {"tool": make_tool_for(fields), **fields}, "start": round(t, 3),
                          "duration": round(dur, 3),
                          "label": (p.get("title") or p["id"])[:60]})
            t += dur
            continue
        scene, n = panel_scene(doc, p, transparent=bool(under), skip_video=True)
        notes += [f"{p['id']}: {x}" for x in n]
        if not _moves(scene):
            scene.pop("duration", None)
        anims.append({"visual": {"tool": "draw_custom", "scene": scene}, "start": round(t, 3),
                      "duration": round(dur, 3), "label": (p.get("title") or p["id"])[:60]})
        t += dur
    tracks = []
    if vids:
        tracks.append({"kind": "video", "clips": vids})
    tracks.append({"kind": "animation", "clips": anims})
    return {"title": doc["title"], "preset": preset_for(doc), "units": C.VISUAL_UNITS_VERSION,
            "tracks": tracks}, notes


def _moves(scene: Dict[str, Any]) -> bool:
    def moving(els: Any) -> bool:
        return any(isinstance(e, dict) and (e.get("animate") or e.get("along") or moving(e.get("children")))
                   for e in els or [])
    return moving(scene.get("elements")) or bool(scene.get("keyframes")) or bool(scene.get("states"))


# ── keyframes across panels -> one tweened scene ──────────────────────────

def has_moves(doc: Dict[str, Any], panels: Optional[List[Dict[str, Any]]] = None) -> bool:
    from src.storyboard.doc import moves
    sub = {**doc, "panels": panels or doc["panels"]}
    return bool(moves(sub))


def states_scene(doc: Dict[str, Any], panels: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Panels as scene states at their start times: a block id in consecutive panels tweens its box, turn and
    opacity (the keyframes the user drew); new ids fade in, gone ones fade out. Attached blocks follow their
    target's boxes ."""
    from src.storyboard import attach as SA
    from src.storyboard.doc import hidden_layers, layer_names, layer_of, stack, zkey
    panels = SA.follow_plain(doc, panels)
    rank = {n: i for i, n in enumerate(layer_names(doc))}
    hid = hidden_layers(doc)
    looks = layer_looks(doc)
    states, t = [], 0.0
    for p in panels:
        els = []
        for b in stack(p["blocks"]):
            if layer_of(b) in hid:
                continue
            look = looks.get(layer_of(b), {})
            parts = _plain_elements(b)
            zc = rank.get(layer_of(b), 0) * C.STORYBOARD_LAYER_Z_SPAN + zkey(b)
            for i, e in enumerate(parts):
                e["z"] = round(zc, 2)
                e["id"] = b["id"] if i == 0 else f"{b['id']}-{i}"
                if b.get("opacity") is not None or "opacity" in look:
                    e["opacity"] = round(float(1 if b.get("opacity") is None else b["opacity"])
                                         * float(look.get("opacity", 1)), 4)
                if look.get("blend"):
                    e["blend"] = look["blend"]
                els.append(e)
        states.append({"t": round(t, 3), "elements": els})
        t += float(p["duration"])
    return {"width": doc["width"], "height": doc["height"], "background": "bg", "states": states,
            "duration": round(t, 3), "title": doc.get("title") or ""}


# ── unrelated panels -> one scene, each in its own time window ────────────

_COMPOSABLE = {"width", "height", "background", "bg", "background_colour", "elements", "keyframes", "duration",
               "title", "fps", "font", "loop", "alt", "theme", "style", "poster", "note",
               "_compiled", "_route"}
_STEP = 0.001


def board_scene(doc: Dict[str, Any], panels: List[Dict[str, Any]]
                ) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """(one scene playing every panel in turn, notes): each panel's ``panel_scene`` in a group that shows only in
    its window (panel durations, back to back; a cut between panels) and whose clock starts at the window
    (``start``: its own animation plays from its first second). A seeded panel at another frame size is
    scaled into the board's frame (centred). None when a panel's scene uses whole-scene features a group
    cannot carry (the notes say which)."""
    from src.gallery.visuals.scene import background_elements
    W, H = float(doc["width"]), float(doc["height"])
    els: List[Dict[str, Any]] = []
    keyframes: List[Dict[str, Any]] = []
    notes: List[str] = []
    fps = None
    compiled = False
    t = 0.0
    last = len(panels) - 1
    for i, p in enumerate(panels):
        sc, n = panel_scene(doc, p)
        sc = layers_as_groups(sc)
        notes += [f"{p['id']}: {x}" for x in n]
        extra = sorted(k for k in sc if str(k).lower() not in _COMPOSABLE)
        if extra:
            return None, [f"panel {p['id']}'s scene uses {', '.join(extra)}"]
        sw, sh = float(sc.get("width") or W), float(sc.get("height") or H)
        bg = sc.get("background", sc.get("bg", "bg"))
        inner: Dict[str, Any] = {"type": "group",
                                 "children": background_elements(bg, sw, sh, sc.get("background_colour", "bg"))
                                 + list(sc.get("elements") or [])}
        if t > 0:
            inner["start"] = round(t, 3)
        if abs(sw - W) > 0.5 or abs(sh - H) > 0.5:
            k = min(W / sw, H / sh)
            placed = {"type": "group", "x": round((W - sw * k) / 2, 2), "y": round((H - sh * k) / 2, 2),
                      "children": [dict(inner, scale=round(k, 5), origin=[0, 0])]}
            inner = {"type": "group", "children": [{"type": "rect", "x": 0, "y": 0, "w": W, "h": H, "fill": "bg"},
                                                   placed]}
        t1 = t + float(p["duration"])
        keys = [[0.0, 1.0]] if i == 0 else [[0.0, 0.0], [round(t - _STEP, 3), 0.0], [round(t, 3), 1.0]]
        if i < last:
            keys += [[round(t1 - _STEP, 3), 1.0], [round(t1, 3), 0.0]]
        els.append({"type": "group", "id": f"panel-{p['id']}", "children": [inner],
                    "animate": {"opacity": keys}})
        for kf in sc.get("keyframes") or []:
            if isinstance(kf, dict):
                tk = kf.get("t", kf.get("at", kf.get("time")))
                if isinstance(tk, (int, float)):
                    keyframes.append({**{k: x for k, x in kf.items() if k not in ("at", "time")}, "t": tk + t})
        if sc.get("fps"):
            fps = max(fps or 0, float(sc["fps"]))
        compiled = compiled or bool(sc.get("_compiled"))
        t = t1
    scene: Dict[str, Any] = {"width": int(W), "height": int(H), "background": "bg", "elements": els,
                             "duration": round(t, 3), "title": doc.get("title") or "",
                             "_duration_exact": True}
    if keyframes:
        scene["keyframes"] = keyframes
    if fps:
        scene["fps"] = fps
    if compiled:
        scene["_compiled"] = True
    return scene, notes


# ── read preview extras: ghosts, moves, paths, timing strip ───────────────

def _arrow(x0, y0, x1, y1, colour, k):
    return {"type": "arrow", "x": round(x0, 1), "y": round(y0, 1), "x2": round(x1, 1), "y2": round(y1, 1),
            "stroke": colour, "stroke_width": 2 * k, "dash": [8 * k, 6 * k]}


def motion_overlay(doc: Dict[str, Any], panel: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], float]:
    """(elements on the frame: previous-panel ghosts + move arrows + path lines, timing strip elements below the
    frame, strip height)."""
    from src.storyboard.doc import timing
    W, H = doc["width"], doc["height"]
    k = W / 1280.0
    on: List[Dict[str, Any]] = []
    i = next((n for n, p in enumerate(doc["panels"]) if p["id"] == panel["id"]), 0)
    prev = {b["id"]: b for b in doc["panels"][i - 1]["blocks"]} if i > 0 else {}
    for b in panel["blocks"]:
        o = prev.get(b["id"])
        if o and (abs(o["x"] - b["x"]) > 2 or abs(o["y"] - b["y"]) > 2 or abs(o["w"] - b["w"]) > 2
                  or abs(o["h"] - b["h"]) > 2):
            on.append(_turn({"type": "rect", "x": o["x"], "y": o["y"], "w": o["w"], "h": o["h"], "fill": "none",
                             "stroke": "muted", "stroke_width": 2 * k, "dash": [5 * k, 5 * k], "opacity": 0.7},
                            o))
            (ax, ay), (bx, by) = _centre(o), _centre(b)
            on.append(_arrow(ax, ay, bx, by, "warn", k))
        pa = b.get("path")
        if pa and len(pa.get("points") or []) >= 2:
            pts = pa["points"]
            on.append({"type": "path", "points": pts[:-1] + [pts[-1]], "fill": "none", "stroke": "s5",
                       "stroke_width": 3 * k, "dash": [10 * k, 6 * k]})
            on.append(_arrow(pts[-2][0], pts[-2][1], pts[-1][0], pts[-1][1], "s5", k))
    rows = [(b, timing(b, float(panel["duration"]))) for b in panel["blocks"] if b.get("motion") or b.get("path")]
    strip: List[Dict[str, Any]] = []
    if not rows:
        return on, strip, 0.0
    row_h, pad, label_w = 26 * k, 10 * k, 220 * k
    total = max(float(panel["duration"]), max(t["start"] + t["enter"] + t["hold"] + t["exit"] for _b, t in rows))
    span = W - label_w - 2 * pad
    sx = span / max(total, 0.1)
    y = H + pad
    for b, t in rows:
        strip.append({"type": "text", "text": f"{b['id']} {b.get('label') or b['kind']}"[:28], "x": pad,
                      "y": y + row_h / 2, "anchor": "left", "size": 13 * k, "colour": "text"})
        x0 = pad + label_w + t["start"] * sx
        for part, colour in (("enter", "good"), ("hold", "s2"), ("exit", "bad")):
            w = t[part] * sx
            if w > 0.5:
                strip.append({"type": "rect", "x": round(x0, 1), "y": round(y + 4 * k, 1), "w": round(w, 1),
                              "h": round(row_h - 8 * k, 1), "fill": colour, "opacity": 0.8, "r": 3 * k})
            x0 += w
        y += row_h
    return on, strip, (y - H) + pad


def ref_frames(scope, ref: str) -> Tuple[List[bytes], str]:
    """(up to STORYBOARD_REF_FRAMES JPEG frames, note) of a reference clip (Gallery id or a file in the chat's /
    project's folder): first, middle and last frame of an animation; videos give their id only."""
    from PIL import Image
    from src.video import sources
    s = str(ref or "").strip()
    if s and not s.startswith("gallery:") and not s.startswith("/") and "/" not in s and len(s) >= 16:
        s = f"gallery:{s}"
    try:
        path = sources.resolve(scope, s)
    except Exception as exc:  # noqa: BLE001
        return [], f"reference {ref}: {exc}"
    if path.suffix.lower() in (".mp4", ".webm", ".mov", ".mkv"):
        return [], f"reference {ref} is a video: inspect_media shows its frames"
    try:
        im = Image.open(str(path))
        n = int(getattr(im, "n_frames", 1) or 1)
        picks = sorted({0, n // 2, n - 1})[:C.STORYBOARD_REF_FRAMES]
        out = []
        for i in picks:
            im.seek(i)
            fr = im.convert("RGB")
            fr.thumbnail((C.STORYBOARD_PREVIEW_WIDTH // 2, C.STORYBOARD_PREVIEW_WIDTH // 2))
            buf = io.BytesIO()
            fr.save(buf, "JPEG", quality=80)
            out.append(buf.getvalue())
        return out, f"reference {ref}: {len(out)} of {n} frame(s)"
    except Exception as exc:  # noqa: BLE001
        return [], f"reference {ref}: not readable ({exc})"
