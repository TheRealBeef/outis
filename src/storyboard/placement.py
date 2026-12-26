"""Placement overrides: a visual's own layout changes kept beside its fields, so it stays the same kind (block
/ recipe) with its look editable. ``fields.placement``::

    {"frame": [W, H],                          # board frame the boxes are in (scaled to the render's size)
     "parts": {<element key>: [x, y, w, h, rotate]},   # moved / resized / turned parts "origin": {<element
     key>: <block origin>},  # the pivot of a turned part (board px; default its centre) "drop": [<element
     key>, ...],             # parts taken out "order": [<element key> | "+<n>", ...],   # bottom to top
     when changed (+n = added[n]) "added": [<storyboard block>, ...],       # parts drawn in on the board
     (text, shapes, pictures) "attach": {<key | +n>: {"to": <key | +n>, "point": ..., "follow": ...}}}   #
     rides on another part

Element keys are ``seed.element_keys`` of the compiled scene (plain groups flattened): ``#id`` or family +
ordinal, so after a look change every part that still exists keeps its place; the rest render as the look puts
them. ``apply`` runs inside the render (``visuals._render_composed``) on the compiled scene."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

KEY = "placement"


def clean(raw: Any) -> Optional[Dict[str, Any]]:
    """A placement dict with only the known keys and sane shapes; None when empty or unusable."""
    if not isinstance(raw, dict):
        return None
    out: Dict[str, Any] = {}
    fr = raw.get("frame")
    if isinstance(fr, (list, tuple)) and len(fr) == 2 and all(isinstance(v, (int, float)) and v > 0 for v in fr):
        out["frame"] = [float(fr[0]), float(fr[1])]
    parts = {}
    for k, v in (raw.get("parts") or {}).items() if isinstance(raw.get("parts"), dict) else []:
        if isinstance(v, (list, tuple)) and len(v) == 5 and all(isinstance(x, (int, float)) for x in v):
            parts[str(k)[:60]] = [round(float(x), 1) for x in v]
    if parts:
        out["parts"] = parts
    piv = {str(k)[:60]: v for k, v in (raw.get("origin") or {}).items()
           if str(k)[:60] in parts and (isinstance(v, str) or isinstance(v, dict) or
                                        isinstance(v, (list, tuple)) and len(v) == 2)} \
        if isinstance(raw.get("origin"), dict) else {}
    if piv:
        out["origin"] = piv
    for k in ("drop", "order"):
        if isinstance(raw.get(k), list) and raw[k]:
            out[k] = [str(x)[:60] for x in raw[k]][:400]
    if isinstance(raw.get("added"), list) and raw["added"]:
        out["added"] = [b for b in raw["added"] if isinstance(b, dict)][:60]
    att = {}
    for k, v in (raw.get("attach") or {}).items() if isinstance(raw.get("attach"), dict) else []:
        if isinstance(v, dict) and isinstance(v.get("to"), str) and v["to"] != k:
            att[str(k)[:60]] = {x: str(v[x])[:60] for x in ("to", "point", "follow") if v.get(x)}
    if att:
        out["attach"] = att
    return out if any(k in out for k in ("parts", "drop", "order", "added", "attach")) else None


def apply(scene: Dict[str, Any], placement: Any, notes: Optional[List[str]] = None) -> Dict[str, Any]:
    """The compiled scene with ``placement`` laid over it."""
    from src.storyboard import render as R
    from src.storyboard.seed import element_geometry, element_keys, flatten_plain_groups
    pl = clean(placement)
    if not pl:
        return scene
    private = {k: v for k, v in scene.items() if str(k).startswith("_")}
    flat = flatten_plain_groups(scene)
    els = list(flat.get("elements") or [])
    keys = element_keys(flat)
    try:
        geo = {keys[int(e["key"])]: e for e in element_geometry(flat)["elements"] if int(e["key"]) < len(keys)}
    except Exception:  # noqa: BLE001
        return scene
    sw = float(flat.get("width") or 0) or 1.0
    sh = float(flat.get("height") or 0) or 1.0
    fw, fh = pl.get("frame") or [sw, sh]
    kx, ky = sw / fw, sh / fh
    drop = set(pl.get("drop") or [])
    by_key: Dict[str, Dict[str, Any]] = {}
    for k, e in zip(keys, els):
        if k in drop:
            continue
        box = (pl.get("parts") or {}).get(k)
        if box is not None and k in geo:
            g = geo[k]
            blk = R._scaled({"x": box[0], "y": box[1], "w": box[2], "h": box[3],
                             **({"origin": pl["origin"][k]} if k in (pl.get("origin") or {}) else {})}, kx, ky)
            e = R._moved(copy.deepcopy(e), tuple(g["box"]), g["rot"],
                         (blk["x"], blk["y"], blk["w"], blk["h"]), box[4], R.pivot(blk))
        by_key[k] = e
    added, boxes = {}, {}
    for i, b in enumerate(pl.get("added") or []):
        try:
            if "rotation" in b:
                from src.storyboard.doc import upgrade
                b = upgrade({"width": fw, "height": fh, "panels": [{"blocks": [dict(b)]}]}
                            )["panels"][0]["blocks"][0]
            sb = R._scaled(dict(b, x=float(b["x"]), y=float(b["y"]), w=float(b["w"]), h=float(b["h"]),
                                id=""), kx, ky)
            if sb.get("layer") and sb["layer"] not in C.LAYER_NAMES:
                sb.pop("layer")
            added[f"+{i}"] = R._as_block(R.block_elements(sb), sb, set())
            boxes[f"+{i}"] = (sb["x"], sb["y"], sb["w"], sb["h"])
        except (KeyError, TypeError, ValueError):
            continue
    att = pl.get("attach") or {}
    for k in added:
        if (k in att or any(v.get("to") == k for v in att.values())) and len(added[k]) > 1:
            added[k] = [{"type": "group", "children": added[k]}]
    order = [k for k in (pl.get("order") or []) if k in by_key or k in added]
    if not order:
        order = [k for k in keys if k in by_key]
    placed = set(order)
    for idx, k in enumerate(keys):
        if k not in by_key or k in placed:
            continue
        before = next((keys[j] for j in range(idx - 1, -1, -1) if keys[j] in placed), None)
        order.insert(order.index(before) + 1 if before else 0, k)
        placed.add(k)
    for k in added:
        if k not in placed:
            order.append(k)
    out_els: List[Dict[str, Any]] = []
    at_index: Dict[str, int] = {}
    for k in order:
        if k in by_key:
            at_index[k] = len(out_els)
            out_els.append(by_key[k])
        else:
            if len(added.get(k) or []) == 1:
                at_index[k] = len(out_els)
            out_els.extend(added.get(k) or [])
    gone = [k for k in list((pl.get("parts") or {})) + list(pl.get("order") or []) if not k.startswith("+")
            and k not in keys and k not in drop]
    if gone and notes is not None:
        notes.append("layout kept for the parts this look still has; not placed: " + ", ".join(sorted(set(gone))[:8]))
    result = {**flat, **private, "elements": out_els}
    if att:
        from src.storyboard import attach as SA
        pairs = []
        for k, v in att.items():
            if k not in at_index or v.get("to") not in at_index:
                continue
            box = (pl.get("parts") or {}).get(k)
            if box is not None:
                box = (box[0] * kx, box[1] * ky, box[2] * kx, box[3] * ky)
            elif k in boxes:
                box = boxes[k]
            elif k in geo:
                box = tuple(geo[k]["box"])
            else:
                continue
            pairs.append({"rider": at_index[k], "target": at_index[v["to"]], "point": v.get("point") or "centre",
                          "follow": v.get("follow"), "box": box})
        result = {**SA.attach_scene({k: v for k, v in result.items() if not str(k).startswith("_")}, pairs, notes),
                  **private}
    return result


def from_board(doc: Dict[str, Any], keys_old: List[str], geo_old: Dict[str, Tuple[float, ...]]
               ) -> Optional[Dict[str, Any]]:
    """Placement of a visual's board (panel 1): parts the user moved / resized / turned (vs. the render it was
    seeded from, ``geo_old`` in board px by key), parts taken off, a changed order, blocks drawn in. None when the
    board is as seeded."""
    panel = doc["panels"][0]
    seeded = (panel.get("source") or {}).get("seeded") or []
    parts, order, added, linked, pivots = {}, [], [], set(), {}
    key_of: Dict[str, str] = {}
    for b in panel["blocks"]:
        link = str(b.get("link") or "")
        if link.startswith("el:") and link[3:].isdigit() and int(link[3:]) < len(keys_old):
            k = keys_old[int(link[3:])]
            key_of[b["id"]] = k
            linked.add(k)
            order.append(k)
            g = geo_old.get(k)
            cur = [b["x"], b["y"], b["w"], b["h"], float(b.get("rotate") or 0)]
            if g is None or any(abs(a - c) > (0.5 if i == 4 else 2) for i, (a, c) in enumerate(zip(cur, g))):
                parts[k] = [round(v, 1) for v in cur]
            if b.get("origin") not in (None, ""):
                pivots[k] = b["origin"]
        elif b["kind"] not in ("note", "group"):
            key_of[b["id"]] = f"+{len(added)}"
            order.append(f"+{len(added)}")
            added.append({k: b[k] for k in ("kind", "label", "description", "x", "y", "w", "h", "rotate", "style",
                                            "link", "opacity", "origin", "z", "layer", "anchor")
                          if b.get(k) not in (None, "", {})})
    drop = [keys_old[int(i)] for i in seeded if str(i).isdigit() and int(i) < len(keys_old)
            and keys_old[int(i)] not in linked]
    natural = [k for k in keys_old if k in linked]
    out: Dict[str, Any] = {"frame": [doc["width"], doc["height"]]}
    if parts:
        out["parts"] = parts
    if pivots:
        out["origin"] = pivots
    if drop:
        out["drop"] = drop
    if added or order != natural:
        out["order"] = order
    if added:
        out["added"] = added
    att = {}
    for b in panel["blocks"]:
        a = b.get("attach") or {}
        if b["id"] in key_of and a.get("to") in key_of:
            att[key_of[b["id"]]] = {"to": key_of[a["to"]], "point": a.get("point") or "centre",
                                    **({"follow": a["follow"]} if a.get("follow") else {})}
    if att:
        out["attach"] = att
    return clean(out)
