"""A chat visual edited as a one-panel storyboard. The visual's board (``v-<image id>`` in the chat's /
project's boards) is seeded from its render without its own placement, then that placement is laid over the
blocks. The editor's Look / Fields tabs change its fields, the canvas its layout. Preview and Apply keep the
visual's kind and look: a block / recipe gets ``fields.placement`` (placement.py: by element key, so a look
change keeps every part that still exists); a scene visual takes the board's layout into its own elements."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.storyboard import placement as PL


def board_id(image_id: str) -> str:
    from src.storyboard.store import clean_id
    return clean_id(f"{C.STORYBOARD_VISUAL_PREFIX}{str(image_id or '')[:8]}")


def _kind(spec: Dict[str, Any]) -> str:
    from src.gallery.visuals import free_kind
    from src.gallery.visuals.cards import is_method
    from src.gallery.visuals.card_build import is_built
    if is_method(spec.get("template")) or is_built(spec.get("fields")):
        return "recipe"
    return free_kind(spec.get("template"))


def _compiled(owner, session_id, spec: Dict[str, Any], fields: Dict[str, Any], theme: Optional[str]):
    """(flattened scene without placement, private keys, render fields) of a recipe / scene visual."""
    from src.gallery.visual_sources import prepare
    from src.gallery.visuals import scene_spec
    from src.storyboard.seed import flatten_plain_groups
    f = {k: v for k, v in dict(fields or {}).items() if k != PL.KEY}
    if theme:
        f["theme"] = theme
    rf, _stored, _n = prepare(spec["template"], f, owner=owner, session_id=session_id)
    scene = scene_spec(spec["template"], rf, theme=theme or spec.get("theme"), style=spec.get("style"),
                       still_cards=True)
    if scene is None:
        return None, {}, rf
    return flatten_plain_groups(scene), {k: v for k, v in scene.items() if str(k).startswith("_")}, rf


def _geo(scene: Dict[str, Any], W: int, H: int) -> Tuple[List[str], Dict[str, Tuple[float, ...]]]:
    from src.storyboard.seed import element_geometry, element_keys
    keys = element_keys(scene)
    g = element_geometry(scene)
    kx, ky = W / float(g["width"]), H / float(g["height"])
    return keys, {keys[int(e["key"])]: (e["box"][0] * kx, e["box"][1] * ky, e["box"][2] * kx, e["box"][3] * ky, e["rot"])
                  for e in g["elements"] if int(e["key"]) < len(keys)}


def ensure(owner: Optional[str], session_id: Optional[str], image_id: str, *, refresh: bool = False):
    """(scope, read() or None, reason): the visual's board, seeded when missing (or ``refresh``: panel 1 again)."""
    from src.gallery import visual_library as VL
    from src.storyboard import store
    from src.storyboard.doc import empty, validate
    from src.storyboard.seed import panel_from_scene
    scope = store.scope_for(owner, session_id=session_id)
    bid = board_id(image_id)
    cur = store.read(scope, bid)
    if cur is not None and not refresh and not cur.get("error"):
        return scope, cur, ""
    try:
        spec = VL.spec_of_image(owner, image_id)
    except Exception as exc:  # noqa: BLE001
        return scope, cur, str(exc)[:200]
    if _kind(spec) == "frames":
        W, H = C.STORYBOARD_DEFAULT_SIZE
        doc = empty(str((spec.get("fields") or {}).get("title") or "Frames")[:80], W, H)
        doc["panels"][0]["blocks"] = [{"kind": "image", "label": "The animation", "x": 0, "y": 0, "w": W, "h": H,
                                       "link": f"gallery:{image_id}", "description": "imported frames"}]
        doc["visual"] = {"image_id": image_id}
        doc, _n = validate(doc)
        r = store.save(scope, bid, doc, base=cur["hash"] if cur else "")
        return scope, r, ""
    if _kind(spec) not in ("recipe", "scene"):
        return scope, cur, "a still template has no parts to lay out"
    fields = dict(spec.get("fields") or {})
    try:
        flat, _priv, _rf = _compiled(owner, session_id, spec, fields, None)
    except Exception as exc:  # noqa: BLE001
        return scope, cur, str(exc).split("\n")[0][:200]
    if flat is None:
        return scope, cur, "nothing to lay out"
    from src.storyboard.seed import element_geometry
    g = element_geometry(flat)
    W, H = int(g["width"]), int(g["height"])
    panel, _notes = panel_from_scene(flat, width=W, height=H, label=str(fields.get("title") or spec["template"]),
                                     gallery_id=image_id, theme=spec.get("theme"), style=spec.get("style"))
    pl = PL.clean(fields.get(PL.KEY))
    if pl:
        _overlay(panel, pl, flat, W, H)
    doc = (cur or {}).get("doc") if cur and not cur.get("error") else None
    doc = dict(doc or empty(str(fields.get("title") or "Visual")[:80], W, H))
    doc.update(width=W, height=H, panels=[panel], visual={"image_id": image_id})
    doc, _n = validate(doc)
    r = store.save(scope, bid, doc, base=cur["hash"] if cur else "")
    return scope, r, ""


def _overlay(panel: Dict[str, Any], pl: Dict[str, Any], flat: Dict[str, Any], W: int, H: int) -> None:
    """The visual's stored placement on its freshly seeded blocks (moved parts, removed ones, order, added)."""
    from src.storyboard.seed import element_keys
    keys = element_keys(flat)
    fw, fh = pl.get("frame") or [W, H]
    kx, ky = W / fw, H / fh
    by_key = {}
    for b in panel["blocks"]:
        link = str(b.get("link") or "")
        if link.startswith("el:") and link[3:].isdigit() and int(link[3:]) < len(keys):
            by_key[keys[int(link[3:])]] = b
    for k, box in (pl.get("parts") or {}).items():
        b = by_key.get(k)
        if b is not None:
            b.update(x=box[0] * kx, y=box[1] * ky, w=box[2] * kx, h=box[3] * ky, rotate=box[4])
    drop = set(pl.get("drop") or [])
    added = [dict(a, x=a["x"] * kx, y=a["y"] * ky, w=a["w"] * kx, h=a["h"] * ky) for a in pl.get("added") or []
             if all(k in a for k in ("x", "y", "w", "h"))]
    kept = [b for k, b in by_key.items() if k not in drop]
    order = pl.get("order")
    if order:
        out = []
        for k in order:
            if k.startswith("+") and k[1:].isdigit() and int(k[1:]) < len(added):
                out.append(added[int(k[1:])])
            elif k in by_key and k not in drop:
                out.append(by_key[k])
        out += [b for b in kept if b not in out]
    else:
        out = [b for b in panel["blocks"] if b in kept] + added
    panel["blocks"] = out


def touched(doc: Optional[Dict[str, Any]]) -> bool:
    """The board's panel differs from the render it was seeded from."""
    from src.storyboard import render
    if not doc or not doc.get("panels"):
        return False
    panel = doc["panels"][0]
    src = (panel.get("source") or {}).get("scene")
    if not isinstance(src, dict):
        return False
    composed, _n = render.panel_scene(doc, panel)
    return json.dumps(composed.get("elements"), sort_keys=True, default=str) != \
        json.dumps(src.get("elements"), sort_keys=True, default=str)


def compose(owner: Optional[str], session_id: Optional[str], image_id: str, fields: Dict[str, Any],
            theme: Optional[str], doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """{kind, fields (render-ready), plain (fields to store), layout, notes, spec} for a preview or an apply."""
    from src.gallery import visual_library as VL
    from src.gallery.visual_sources import prepare
    from src.storyboard import render
    spec = VL.spec_of_image(owner, image_id)
    kind = spec["template"]
    plain = {k: v for k, v in dict(fields or {}).items() if k != PL.KEY}
    if theme:
        plain["theme"] = theme
    out: Dict[str, Any] = {"kind": kind, "plain": plain, "layout": False, "notes": [], "spec": spec}
    panel = (doc or {}).get("panels", [None])[0] if doc and doc.get("panels") else None
    src_scene = ((panel or {}).get("source") or {}).get("scene")
    fk = _kind(spec)
    if panel is None or not isinstance(src_scene, dict) or fk not in ("recipe", "scene"):
        if PL.clean((fields or {}).get(PL.KEY)):
            plain[PL.KEY] = fields[PL.KEY]
        out["fields"] = prepare(kind, plain, owner=owner, session_id=session_id)[0]
        return out
    keys_old, geo_old = _geo(src_scene, doc["width"], doc["height"])
    pl = PL.from_board(doc, keys_old, geo_old)
    if fk == "recipe":
        if pl:
            plain[PL.KEY] = pl
            out["layout"] = True
            new, _p, _rf = _compiled(owner, session_id, spec, plain, theme)
            if new is not None:
                from src.storyboard.seed import element_keys
                have = set(element_keys(new))
                lost = sorted({k for k in list(pl.get("parts") or {}) + list(pl.get("order") or [])
                               if not k.startswith("+") and k not in have})
                if lost:
                    out["notes"].append("this look has no " + ", ".join(lost[:8]) + ": those parts follow the look")
        out["fields"] = prepare(kind, plain, owner=owner, session_id=session_id)[0]
        return out
    flat, private, _rf = _compiled(owner, session_id, spec, plain, theme)
    out["fields"] = prepare(kind, plain, owner=owner, session_id=session_id)[0]
    if flat is None or not pl or len(flat.get("elements") or []) != len(src_scene.get("elements") or []):
        return out
    doc2 = json.loads(json.dumps(doc, default=str))
    doc2["panels"][0]["source"]["scene"] = json.loads(json.dumps(flat, default=str))
    composed, notes = render.panel_scene(doc2, doc2["panels"][0])
    stored = {k: v for k, v in composed.items() if not str(k).startswith("_")}
    if theme:
        stored["theme"] = theme
    out.update(layout=True, notes=notes, plain=stored, fields={**composed, **private, **({"theme": theme} if theme else {})})
    return out


def layout_note(pl: Optional[Dict[str, Any]], title: str) -> str:
    """Short line for the chat note: what the board changed."""
    if not pl:
        return ""
    bits: List[str] = []
    if pl.get("parts"):
        bits.append(f"moved / resized {len(pl['parts'])} part(s)")
    if pl.get("drop"):
        bits.append(f"removed {len(pl['drop'])}")
    if pl.get("added"):
        bits.append(f"added {len(pl['added'])}")
    if pl.get("order") and not pl.get("added"):
        bits.append("changed what sits in front")
    return f"I rearranged its layout on storyboard {title}: " + (", ".join(bits) or "small changes") + \
        " (kept as its placement; its look stays editable)"


def preview_bytes(owner, session_id, image_id: str, fields: Dict[str, Any], theme: Optional[str],
                  doc: Optional[Dict[str, Any]], motion: bool) -> Tuple[bytes, str]:
    """(bytes, media type) of the live preview: the poster frame PNG, or the animation."""
    from src.gallery import visual_library as VL
    from src.gallery.visuals import render
    from src.gallery.visuals.encode import MEDIA
    c = compose(owner, session_id, image_id, fields, theme, doc)
    v = render(c["kind"], c["fields"], fmt="webp", scale=C.VISUAL_PREVIEW_SCALE)
    if motion or v.frames <= 1:
        return v.raster, MEDIA[v.fmt]
    return VL.still_png(v.raster, int(getattr(v, "poster_ms", 0) or 0)), "image/png"


def apply(owner, session_id, image_id: str, fields: Dict[str, Any], theme: Optional[str],
          doc: Optional[Dict[str, Any]], *, caption_source: Optional[str] = None) -> Dict[str, Any]:
    """Re-render in place (previous render to the Trash, ``undo``): the same kind with its fields (+ placement /
    the scene's own layout); returns render_and_save's result + ``note`` + ``layout``."""
    from src.gallery import visual_library as VL
    from src.tools.impl.visuals import render_and_save
    c = compose(owner, session_id, image_id, fields, theme, doc)
    spec = c["spec"]
    made = spec.get("made_by") if isinstance(spec.get("made_by"), dict) else {}
    made_by = {**{k: v for k, v in made.items() if k != "at"}, "route": made.get("route") or "adjust", "adjusted": True}
    out = render_and_save(spec["template"], dict(c["plain"]), owner=owner, replace_id=image_id, keep_previous=True,
                          made_by=made_by, caption_source=caption_source)
    out.pop("output", None)
    out.pop("images", None)
    old = dict(spec.get("fields") or {})
    old.setdefault("theme", spec.get("theme"))
    title = str((fields or {}).get("title") or old.get("title") or spec.get("template") or "visual")[:80]
    new = {k: v for k, v in dict(c["plain"]).items() if k != PL.KEY}
    note = VL.adjust_note({k: v for k, v in old.items() if k != PL.KEY}, new, title=title, image_id=image_id)
    if c["layout"]:
        line = layout_note(c["plain"].get(PL.KEY) if isinstance(c["plain"], dict) else None, (doc or {}).get("title", ""))
        line = line or f"I rearranged its layout on storyboard {(doc or {}).get('title', '')}"
        note = (note[:-1] + " " + line + ".]") if note.endswith("]") else f"{note} {line}."
    if c["notes"]:
        note = (note[:-1] + " (" + "; ".join(c["notes"]) + ").]") if note.endswith("]") else note
    out.update(note=note, layout=c["layout"])
    return out
