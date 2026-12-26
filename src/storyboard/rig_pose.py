"""Cutout characters on the storyboard (level L3 for the user and the agent).

A ``character`` block carries ``rig`` (library asset or saved name), ``pose`` {joint (part id or standard name):
degrees from rest}, ``facing`` left|right and ``act`` {do: motion name, speed} (a rig motion pick). The same block
id in later panels = keyframes: its box (bottom centre = where it stands) and pose at each panel start.

``catalogue(owner)`` rigs + motions for the editor; ``pose_svg(owner, rig, pose, facing)`` the posed rig as SVG
with joint handle positions; ``board_cutout(doc, panels, owner)`` -> visual-tool recipe cutout fields."""
from __future__ import annotations

import contextvars
import json
import math
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals import motions as M
from src.gallery.visuals import rigs as R


RIG_OWNER: contextvars.ContextVar = contextvars.ContextVar("storyboard_rig_owner", default=None)


def _lib(owner: Optional[str], rigs: List[str] = (), motions: List[str] = ()):
    from src.gallery.visual_library import cutout_library
    from src.gallery.visuals.cutout import Lib
    return Lib(cutout_library(owner, list(rigs), list(motions)))


def _rig_of(name: Any, owner: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """A rig by name: the owner's saved rig (``owner`` or ``RIG_OWNER``), else a library asset in the default art
    style. None when unknown."""
    name = str(name or "").strip()
    if not name:
        return None
    who = owner or RIG_OWNER.get()
    try:
        if who:
            return _lib(who, [name]).rig(name)[0]
        from src.gallery.visuals.cutout import Lib
        return Lib(None).rig(name)[0]
    except Exception:
        return None


def _library_rigs(owner: Optional[str] = None) -> List[Dict[str, Any]]:
    """The asset library's rigs in the default art style (was the hand-drawn built-ins); with an owner, only their
    enabled packs / items."""
    from src.gallery.visuals import assets as AS
    off = None
    if owner:
        from src.gallery import asset_packs as AP
        off = AP.state(owner)
    out = []
    for iid in AS.item_ids(AS.default_on(off), off):
        try:
            rig = AS.pack_rig(iid, None, off)
        except ValueError:
            continue
        if rig is not None:
            out.append(rig)
    return out


def catalogue(owner: Optional[str]) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    rigs = [{"name": (r.get("asset") or {}).get("id") or r["name"], "label": r["name"], "kind": r["kind"],
             "saved": False} for r in _library_rigs(owner)]
    motions = [{"name": n, "kind": M.builtin(n)["kind"], "additive": bool(M.builtin(n).get("additive")),
                "label": n.replace("_", " ").capitalize(), "saved": False} for n in M.names()]
    try:
        rigs += [{"name": r["name"], "label": r["name"], "kind": r.get("kind") or "object", "saved": True}
                 for r in VL.list_items(owner, "rig")]
        motions += [{"name": m["name"], "label": m["name"], "kind": m.get("kind") or "cycle",
                     "additive": bool(m.get("additive")), "saved": True} for m in VL.list_items(owner, "motion")]
    except Exception:
        pass
    from src.gallery.visuals.cutout import SPEEDS
    return {"rigs": rigs, "motions": motions, "speeds": list(SPEEDS)}


def _hex(colour: Any, palette) -> str:
    from src.gallery.visuals.scene import resolve_colour
    if colour in (None, "none", "transparent"):
        return "none"
    out = resolve_colour(palette, colour)
    return out or "none"


def pose_svg(owner: Optional[str], rig_name: str, pose: Optional[Dict[str, Any]] = None, facing: str = "right",
             theme: str = "dark") -> Dict[str, Any]:
    """{svg, view [x, y, w, h], joints [{id, std, label, x, y, rotate}], name} in rig px (ground y = 0).
    ValueError naming the choices for an unknown rig."""
    from src.gallery.visuals.theme import palette
    lib = _lib(owner, [rig_name])
    rig, errors = lib.rig(rig_name)
    if rig is None:
        raise ValueError(errors[0] if errors else f"unknown rig {rig_name!r}")
    face = -1 if str(facing or "").lower() == "left" else 1
    clean = {}
    for k, v in (pose or {}).items():
        try:
            clean[str(k)] = float(v)
        except (TypeError, ValueError):
            continue
    idx = R.joint_index(rig)
    per_part: Dict[str, Dict[str, float]] = {}
    for j, deg in clean.items():
        for pid in R.resolve_joint(idx, j):
            per_part[pid] = {"rotate": deg}
    T = R.pose_transforms(rig, per_part)
    pal = palette(theme, "classic")
    body: List[str] = []
    pts_all: List[Tuple[float, float]] = []
    for p in sorted(rig["parts"], key=lambda q: q["z"]):
        s, a, tx, ty = T[p["id"]]
        a2, tx2 = face * a, face * tx
        r = math.radians(a2)
        m = (s * math.cos(r), s * math.sin(r), -s * math.sin(r), s * math.cos(r), tx2, ty)
        els = R.drawing_elements(rig, p["drawing"], mirror=face < 0)
        paths = []
        for el in els:
            if el["type"] != "path":
                x, y, w, h = el["x"], el["y"], el["w"], el["h"]
                paths.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="none" '
                             f'stroke="{_hex("muted", pal)}" stroke-dasharray="4 3"/>')
                corners = [(x, y), (x + w, y), (x, y + h), (x + w, y + h)]
            else:
                pts = el["points"]
                d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + (" Z" if el.get("closed") else "")
                fill = _hex(el.get("fill"), pal) if el.get("closed") else "none"
                stroke = _hex(el.get("stroke"), pal) if el.get("stroke") else "none"
                sw = el.get("stroke_width") or 0
                paths.append(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" '
                             'stroke-linejoin="round" stroke-linecap="round"/>')
                corners = pts
            for x, y in corners:
                pts_all.append((m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]))
        body.append(f'<g data-part="{p["id"]}" transform="matrix({",".join(f"{v:.4f}" for v in m)})">'
                    + "".join(paths) + "</g>")
    joints = []
    from src.gallery.visuals.cutout import _tip
    by_id = {p["id"]: p for p in rig["parts"]}
    for p in rig["parts"]:
        par = T[p["parent"]] if p["parent"] else R.IDENT
        x, y = R.apply(par, *p["joint"])
        hx, hy = R.apply(T[p["id"]], *_tip(p, by_id))
        joints.append({"id": p["id"], "std": p["std"], "label": (p["std"] or p["id"]).replace("_", " "),
                       "x": round(face * x, 2), "y": round(y, 2), "hx": round(face * hx, 2), "hy": round(hy, 2),
                       "rotate": round(per_part.get(p["id"], {}).get("rotate", 0.0), 1)})
    xs = [q[0] for q in pts_all] or [0.0]
    ys = [q[1] for q in pts_all] or [0.0]
    pad = 6.0
    view = [min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(0.0, max(ys)) - min(ys) + 2 * pad]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(f"{v:.1f}" for v in view)}" '
           f'preserveAspectRatio="xMidYMax meet">' + "".join(body) + "</svg>")
    return {"svg": svg, "view": [round(v, 2) for v in view], "joints": joints, "name": rig["name"],
            "kind": rig["kind"], "height": round(view[3], 1)}


def has_characters(doc: Dict[str, Any], panels: Optional[List[Dict[str, Any]]] = None) -> bool:
    return any(b.get("kind") == "character" for p in (panels or doc.get("panels") or []) for b in p.get("blocks") or [])


def _stand(b: Dict[str, Any]) -> Tuple[float, float]:
    return round(b["x"] + b["w"] / 2, 1), round(b["y"] + b["h"], 1)


def _safe_stand(b: Dict[str, Any], W: float) -> Tuple[float, float]:
    """Stand point with the block's box kept inside the title-safe width (5 % margins)."""
    x, y = _stand(b)
    half = min(b["w"] / 2, W * 0.45)
    return round(min(max(x, W * 0.05 + half), W * 0.95 - half), 1), y


def board_cutout(doc: Dict[str, Any], panels: List[Dict[str, Any]], owner: Optional[str]
                 ) -> Tuple[Dict[str, Any], List[str]]:
    """Cutout recipe fields from character blocks: positions and poses per panel become keyframes (L3 beats),
    an act plays that motion between this panel and the next. Other blocks of the first panel are drawn as
    rough stand-ins behind the characters. (fields, notes)"""
    from src.storyboard import render
    W, H = int(doc.get("width") or C.STORYBOARD_DEFAULT_SIZE[0]), int(doc.get("height") or C.STORYBOARD_DEFAULT_SIZE[1])
    notes: List[str] = []
    from src.storyboard.doc import hidden_layers, layer_of
    hid = hidden_layers(doc)
    if hid:
        panels = [{**p, "blocks": [b for b in p.get("blocks") or [] if layer_of(b) not in hid]} for p in panels]
    durs = _readable_durations(panels, notes)
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d
    total = t
    from src.storyboard import attach as SA
    panels = SA.follow_plain(doc, panels, notes)
    att = SA.events(doc, panels)
    kind_of = {b["id"]: b.get("kind") for p in panels for b in p.get("blocks") or []}
    carriers = {e["to"] for bid, es in att.items() if kind_of.get(bid) == "character"
                for e in es if kind_of.get(e["to"]) not in ("character", None)}
    seen: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    for i, p in enumerate(panels):
        for n, b in enumerate(p.get("blocks") or []):
            if b.get("kind") == "character" and b.get("rig"):
                seen.setdefault(b["id"], []).append((i, {**b, "_order": n}))
            elif b["id"] in carriers:
                seen.setdefault(b["id"], []).append((i, {**b, "kind": "character", "rig": SA.carrier_rig(b),
                                                         "carrier": True}))
    names = sorted({b["rig"] for rows in seen.values() for _i, b in rows if isinstance(b["rig"], str)})
    lib = _lib(owner, names)
    fled: Dict[str, set] = {}
    for rows in seen.values():
        for i, b in rows:
            a = b.get("act") or {}
            if a.get("to") in seen and a.get("flee"):
                fled.setdefault(a["to"], set()).add(i)
    chars, beats = [], []
    cast_fit: Dict[str, float] = {}
    for cid, rows in seen.items():
        first = rows[0][1]
        rig, _e = lib.rig(first["rig"])
        if rig is None:
            notes.append(f"{cid}: unknown rig {first['rig']!r}; skipped")
            continue
        x0, y0, x1, y1 = R.bounds(rig)
        fit = cast_fit.setdefault("k", _cast_fit(lib, seen, W, H))
        size = round(max(0.1, min(10.0, first["h"] / max(1.0, y1 - y0) / fit)), 3)
        sx, sy = _safe_stand(first, W)
        moved = [i + 1 for i, b in rows if abs(_safe_stand(b, W)[0] - _stand(b)[0]) > 0.5]
        if moved:  # A held position is never silent
            notes.append(f"{cid}: stand point moved inside the 5 % side margins in panel(s) "
                         f"{', '.join(map(str, moved[:6]))} (its box reached past the title-safe width)")
        chars.append({"id": cid, "rig": first["rig"], "at": [sx, sy], "scale": size,
                      "facing": first.get("facing") or "right", "label": first.get("label") or cid})
        if first.get("z") not in (None, ""):
            chars[-1]["z"] = first["z"]
        if len({json.dumps(b.get("z")) for _i, b in rows}) > 1:
            notes.append(f"{cid}: z changes between panels; the animation keeps its first z ({first.get('z')})")
        if att.get(cid):
            chars[-1]["attach"] = [SA.cutout_event(e, starts, durs, len(panels) - 1, carrier_box=e["to"] in carriers)
                                   for e in att[cid] if e["to"] in seen]
            if not chars[-1]["attach"]:
                chars[-1].pop("attach")
        if first.get("carrier"):
            beats += _carrier_path(rows, cid, starts, W)
        for k, (i, b) in enumerate(rows):
            nxt = rows[k + 1] if k + 1 < len(rows) else None
            if i in fled.get(cid, ()):
                continue
            t0 = starts[i]
            t1 = starts[nxt[0]] if nxt else starts[i] + durs[i]
            dur = max(0.1, t1 - t0)
            here, there = _safe_stand(b, W), (_safe_stand(nxt[1], W) if nxt else _safe_stand(b, W))
            path = [list(here), list(there)] if math.dist(here, there) > 2 else None
            if (nxt and nxt[0] in fled.get(cid, ())) or (k and rows[k - 1][0] in fled.get(cid, ())):
                path = None
            act = b.get("act") or {}
            beat: Dict[str, Any] = {"who": cid, "start": round(t0, 3), "length": round(dur, 3)}
            if act.get("do"):
                beat["do"] = act["do"]
                if act.get("speed") not in (None, ""):
                    beat["speed"] = act["speed"]
                if act.get("to") in seen:
                    beat["to"] = act["to"]
                    beat.pop("length")
                    for k in ("gap", "flee"):
                        if act.get(k) not in (None, ""):
                            beat[k] = act[k]
                    path = None
                elif act.get("to"):
                    notes.append(f"{cid}: act.to {act['to']!r} is no character block on this board; it is ignored")
            else:
                pose_a = dict(b.get("pose") or {})
                pose_b = dict((nxt[1].get("pose") if nxt else b.get("pose")) or {})
                joints = set(pose_a) | set(pose_b)
                if not joints and not path:
                    beats += _block_motion(b, cid, t0, dur, k == 0, notes, cdef=chars[-1])
                    continue
                beat["do"] = "pose"
                beat["keys"] = [{"t": 0, "pose": {j: pose_a.get(j, 0) for j in joints}},
                                {"t": round(dur, 3), "pose": {j: pose_b.get(j, 0) for j in joints}}] if joints else \
                    [{"t": 0, "pose": {"root": 0}}, {"t": round(dur, 3), "pose": {"root": 0}}]
                if not path:
                    beat["layer"] = "add"
            beats += _block_motion(b, cid, t0, dur, k == 0, notes, acting=bool(act.get("do")), cdef=chars[-1])
            if path:
                beat["path"] = path
            face = b.get("facing")
            if face in ("left", "right"):
                beat["facing"] = face
            beats.append(beat)
    layered = bool(doc.get("layers")) or any(b.get("layer") for p in panels for b in p.get("blocks") or [])
    if layered:
        _layer_cast(chars, seen)
    back, front = [], []
    scenery = (panels[0].get("scenery") if panels else None) or doc.get("scenery") or "none"
    for b in (panels[0].get("blocks") or []) if panels else []:
        if b.get("kind") not in ("character", "group", "note") and b["id"] not in carriers:
            els = _backed(b, durs[0], notes) if b.get("kind") == "text" and scenery != "none" \
                else render.block_elements(b)
            on = [SA.cutout_event(e, starts, durs, len(panels) - 1, carrier_box=e["to"] in carriers, element=True)
                  for e in att.get(b["id"], ()) if e["to"] in seen]
            if on and els:
                front.append(SA.attached_element(els, b, on if len(on) > 1 else on[0]))
            else:
                back += _on_layer(els, b) if layered else els
    first = {b.get("id") for b in ((panels[0].get("blocks") or []) if panels else [])}
    later = sorted({str(b.get("id")) for p in panels[1:] for b in (p.get("blocks") or [])
                    if b.get("kind") not in ("character", "group", "note") and b.get("id") not in first})
    if later:
        notes.append(f"not drawn: {', '.join(later[:6])} (text / shape blocks of later panels; a character board "
                     "draws the first panel's blocks as its backdrop: put them in panel 1, or add titles in edit_video)")
    if len({json.dumps(p.get("scenery") or doc.get("scenery"), sort_keys=True, default=str) for p in panels}) > 1:
        notes.append("one backdrop per animation: the first panel's scenery is used for all panels")
    fields = {"recipe": "cutout", "width": W, "height": H, "scenery": scenery, "duration": round(total, 3),
              "_board": True,
              "characters": chars,
              "beats": sorted(beats, key=lambda bt: bt["start"])}
    if layered:
        hid = hidden_layers(doc)
        names = [L["name"] for L in doc.get("layers") or [] if isinstance(L, dict) and L.get("name")
                 and L["name"] not in hid]
        if names:
            looks = render.layer_looks(doc)
            fields["layers"] = [{"name": n, **looks.get(n, {})} for n in names]
    if back:
        fields["elements_back"] = back
    if front:
        fields["elements_front"] = front
    alt = board_alt(doc, panels)
    if alt:
        fields["alt"] = alt
    return fields, notes


def _layer_cast(chars: List[Dict[str, Any]], seen: Dict[str, List[Tuple[int, Dict[str, Any]]]]) -> None:
    """Each character on its block's layer (first panel it is in); within a layer the board's list order is the
    z-order, so each sits above the one before it."""
    from src.storyboard.doc import layer_of
    pos: Dict[str, Tuple[int, int]] = {}
    for c in chars:
        rows = seen.get(c["id"]) or []
        if rows:
            i, b = rows[0]
            c["layer"] = layer_of(b)
            pos[c["id"]] = (i, rows[0][1].get("_order", 0))
    by_layer: Dict[str, List[Dict[str, Any]]] = {}
    for c in sorted((c for c in chars if c.get("layer")), key=lambda c: pos.get(c["id"], (0, 0))):
        by_layer.setdefault(c["layer"], []).append(c)
    for row in by_layer.values():
        for prev, c in zip(row, row[1:]):
            if c.get("z") is None and prev.get("z") is None:
                c["above"] = prev["id"]


def _on_layer(els: List[Dict[str, Any]], b: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A backdrop block's pieces on its stored layer (no stored layer: behind the cast, as before)."""
    if not b.get("layer"):
        return els
    return [{**e, "layer": b["layer"]} for e in els]


def _carrier_path(rows: List[Tuple[int, Dict[str, Any]]], cid: str, starts: List[float], W: float
                  ) -> List[Dict[str, Any]]:
    """A carrier block's own motion path (its centre's route) as a pose beat along the same route at its bottom
    centre (where the box rig stands)."""
    out = []
    for i, b in rows:
        pa = b.get("path") or {}
        pts = pa.get("points") or []
        if len(pts) < 2:
            continue
        dy = b["h"] / 2.0
        start = float(pa.get("delay") or 0.0)
        out.append({"who": cid, "do": "pose", "start": round(starts[i] + start, 3),
                    "length": round(max(0.1, float(pa.get("duration") or 1.0)), 3),
                    "path": [[round(x, 1), round(y + dy, 1)] for x, y in pts],
                    "keys": [{"t": 0, "pose": {"root": 0}}, {"t": round(max(0.1, float(pa.get("duration") or 1.0)), 3),
                                                             "pose": {"root": 0}}]})
    return out


_ACTS = {"gallop": "gallops", "walk": "walks", "run": "runs", "hop": "hops", "crouch_pounce": "pounces",
         "jump": "jumps", "wave": "waves", "graze": "grazes", "look_around": "looks around", "nod": "nods",
         "crouch": "crouches", "cower": "cowers", "flinch": "flinches"}


def board_alt(doc: Dict[str, Any], panels: List[Dict[str, Any]]) -> str:
    """Alt text of a board render: the board title, then per panel its number and title, caption words and block
    descriptions ('What it conveys') and what the characters do (acts), capped at 400 characters."""
    from src.gallery.visuals import text as T
    parts: List[str] = []
    title = str(doc.get("title") or "").strip()
    one = len(panels) == 1
    for i, p in enumerate(panels):
        bits: List[str] = []
        ptitle = str(p.get("title") or "").strip()
        for b in p.get("blocks") or []:
            if b.get("kind") == "text":
                words = str(b.get("label") or b.get("text") or "").strip()
                if words:
                    bits.append(f'"{words}"')
            desc = str(b.get("description") or "").strip()
            if desc:
                bits.append(desc)
            act = b.get("act") or {}
            if b.get("kind") == "character" and act.get("do"):
                who = str(b.get("label") or b.get("id") or "").replace("_", " ")
                verb = _ACTS.get(str(act["do"]), "does " + str(act["do"]).replace("_", " "))
                to = act.get("to")
                tgt = f" {'on' if act['do'] == 'crouch_pounce' else 'after' if act.get('flee') else 'to'} the " \
                    f"{str(to).replace('_', ' ')}" if to else ""
                bits.append(f"the {who} {verb}{tgt}" + (", which flees" if act.get("flee") else ""))
        if not bits and not ptitle:
            continue
        head = ("" if one else f"{i + 1} ") + (ptitle + ": " if ptitle and bits else ptitle)
        line = head + "; ".join(bits)
        parts.append(line.strip().rstrip(":"))
    body = ". ".join(x[:1].upper() + x[1:] if x[:1].islower() else x for x in parts)
    text = ". ".join(x for x in (title, body) if x)
    return T.clean("Animation: " + text + ".", 400) if text else ""


def _readable_durations(panels: List[Dict[str, Any]], notes: List[str]) -> List[float]:
    """Panel lengths, each lengthened so its captions (text blocks with motion picks) stay fully shown for
    STORYBOARD_READ_SECONDS_PER_WORD a word (at least STORYBOARD_READ_MIN_SECONDS)."""
    from src import constants as C
    from src.storyboard.doc import timing
    out = []
    for i, p in enumerate(panels):
        d = float(p.get("duration") or 3.0)
        for b in p.get("blocks") or []:
            if b.get("kind") != "text" or not b.get("motion"):
                continue
            words = len(str(b.get("label") or b.get("text") or "").split())
            need = max(C.STORYBOARD_READ_MIN_SECONDS, C.STORYBOARD_READ_SECONDS_PER_WORD * words)
            hold = timing(b, d)["hold"]
            if words and hold < need - 0.05 and (b.get("motion") or {}).get("hold") is None:
                d += need - hold
                notes.append(f"panel {i + 1}: runs {d:.1f}s (was {float(p.get('duration') or 3.0):.1f}s) so "
                             f"{b.get('id') or 'the caption'} stays readable for {need:.1f}s; set the panel duration "
                             "or the text's hold to change it")
        out.append(d)
    return out


_ENTER_POP = ("fade", "scale", "zoom", "pop", "grow", "blur")


def _block_motion(b: Dict[str, Any], cid: str, t0: float, dur: float, first: bool, notes: List[str],
                  acting: bool = False, cdef: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """A character block's motion picks as cutout beats / character keys: enter rise / drop -> the whole character
    comes up from below its ground line (clipped there) or down from above, fade / scale -> fades in,
    slide_* -> slides in (first panel it shows in only); emphasis scale / pulse / bounce -> a grounded swell
    from its feet (cutout character ``emphasis``). Others: a note."""
    mo = b.get("motion") or {}
    out: List[Dict[str, Any]] = []
    cdef = cdef if cdef is not None else {}
    en, em = mo.get("enter") or {}, mo.get("emphasis") or {}
    if en and first:
        eff = str(en.get("effect") or "fade")
        d = max(0.2, float(en.get("duration") or 0.6))
        start = round(t0 + float(en.get("delay") or 0.0), 3)
        if eff in ("rise", "drop", "slam") or eff in _ENTER_POP:
            whole = "rise" if eff == "rise" else "drop" if eff in ("drop", "slam") else "fade"
            cdef["enter"] = {"effect": whole, "start": start, "length": round(d, 3)}
            if whole == "fade" and eff != "fade":
                notes.append(f"motion.enter {eff} on character {cid} drawn as a fade-in (characters do not scale)")
        elif eff.startswith("slide_") or eff.startswith("wipe_"):
            x = -3.0 if eff.endswith("right") else 3.0
            keys = [{"t": 0, "root": {"x": x}, "pose": {}}, {"t": round(d, 3), "root": {"x": 0}, "pose": {},
                                                             "ease": "out"}]
            out.append({"who": cid, "do": "pose", "layer": "add", "start": start, "keys": keys})
        else:
            notes.append(f"motion.enter {eff} on character {cid} ignored; use act / beats")
    elif en and not first:
        pass
    if em and (em.get("effect") or "none") != "none":
        eff = str(em.get("effect"))
        d = max(0.3, float(em.get("duration") or 0.5))
        start = round(t0 + (float(en.get("duration") or 0.0) if en and first else 0.0)
                      + float(em.get("delay") or 0.0), 3)
        if acting:
            notes.append(f"motion.emphasis on character {cid} skipped where its act plays (panel at {t0:g}s)")
        elif eff in ("scale", "pulse", "bounce", "pop", "jello", "wobble"):
            cdef.setdefault("emphasis", []).append({"start": start, "length": round(d, 3)})
            notes.append(f"motion.emphasis {eff} on character {cid}: grows about 12 % from its feet and settles "
                         f"({start:g}-{start + d:g}s)")
        else:
            notes.append(f"motion.emphasis {eff} on character {cid} ignored; use act / beats")
    if mo.get("exit"):
        notes.append(f"motion.exit on character {cid} ignored; use act / beats (to: offscreen_left / right)")
    return out


def _backed(b: Dict[str, Any], panel_seconds: float = 0.0, notes: Optional[List[str]] = None
            ) -> List[Dict[str, Any]]:
    """A text block over scenery (sky, clouds, sun) gets a dark rounded backing plate sized to the words and light
    text, so it reads on any backdrop; moves with the block's motion picks. Enter typewriter types the words
    out letter by letter (reveal) under the plate."""
    from src.gallery.visuals import text as T
    from src.storyboard import render
    els = render._plain_elements(b)
    txt = next((e for e in els if e.get("type") == "text"), None)
    if txt is not None:
        size = float(txt["size"])
        w = min(float(txt.get("w") or b["w"]), T.measure(txt["text"], size, int(txt.get("weight") or 600),
                                                          "sans") + size * 1.2)
        side = {"top_left": "left", "top_right": "right"}.get(txt.get("anchor"), "centre")
        x = {"left": b["x"], "centre": b["x"] + (b["w"] - w) / 2, "right": b["x"] + b["w"] - w}[side]
        if side == "left":
            txt["x"] = round(x + size * 0.6, 1)
        elif side == "right":
            txt["x"] = round(x + w - size * 0.6, 1)
        h = size * 1.7
        line = T.line_height(size, 1.4) if hasattr(T, "line_height") else size * 1.4  # words hang from txt y
        plate = {"type": "rect", "x": round(x, 1), "y": round(float(txt["y"]) + line / 2 - h / 2, 1), "w": round(w, 1),
                 "h": round(h, 1), "r": round(h / 2, 1), "fill": "#0b0e14", "opacity": 0.62}
        if b.get("rotate"):
            plate["rotate"] = b["rotate"]
        if not (b.get("style") or {}).get("colour"):
            txt["colour"] = "#ffffff"
        els = [plate] + els
    if b.get("opacity") is not None:
        for e in els:
            e["opacity"] = b["opacity"] * (e.get("opacity") or 1)
    en = (b.get("motion") or {}).get("enter") or {}
    if en.get("effect") == "typewriter" and txt is not None:
        from src.storyboard.doc import timing
        tm = timing(b, panel_seconds)
        a, z = tm["start"], tm["start"] + max(0.1, tm["enter"])
        txt["animate"] = {**(txt.get("animate") or {}), "reveal": [[round(a, 3), 0, "linear"], [round(z, 3), 1]]}
        txt["reveal"] = 0
        plate = els[0] if els and els[0].get("type") == "rect" else None
        if plate is not None:
            plate["animate"] = {"opacity": [[round(a, 3), 0], [round(a + 0.15, 3), plate.get("opacity", 1)]]}
            pw, ph = float(plate["w"]), float(plate["h"])
            plate["animate"]["w"] = [[round(a, 3), round(min(pw, ph * 1.4), 1), "linear"], [round(z, 3), round(pw, 1)]]
        b = {**b, "motion": {**b["motion"], "enter": {**en, "effect": "none"}}}
    return render.with_motion(els, b, panel_seconds=panel_seconds)


def _cast_fit(lib, seen: Dict[str, List[Tuple[int, Dict[str, Any]]]], W: int, H: int) -> float:
    from src.gallery.visuals.cutout import fit_scale
    rigs = [r for r in (lib.rig(rows[0][1]["rig"])[0] for rows in seen.values()) if r is not None]
    return fit_scale(rigs, W, H) if rigs else 1.0


def default_box(rig_name: str, W: int, H: int, owner: Optional[str] = None) -> Optional[Tuple[float, float]]:
    """(w, h) of a character block left without w / h: the rig at the library cast's frame fit. None when the rig
    is unknown."""
    from src.gallery.visuals.cutout import fit_scale
    rig = _rig_of(rig_name, owner)
    if rig is None:
        return None
    from src.gallery.visuals.assets import relative_sizes
    lib = [r for r in _library_rigs() if (r.get("asset") or {}).get("kind") == "character"]
    people = ([r for r in lib if (r.get("asset") or {}).get("id") == "person"] or lib)[:1]
    cast = people + [rig]
    real = relative_sizes({str(i): r for i, r in enumerate(cast)})
    k = fit_scale(cast, W, H, scales=[real.get(str(i), 1.0) for i in range(len(cast))])
    k *= real.get(str(len(cast) - 1), 1.0)
    x0, y0, x1, y1 = R.bounds(rig)
    return round(max(1.0, x1 - x0) * k, 1), round(max(1.0, y1 - y0) * k, 1)


def seed_characters(fields: Dict[str, Any], W: int, H: int, owner: Optional[str]) -> List[Dict[str, Any]]:
    """Character blocks for a cutout recipe's cast, boxed as the cutout draws them at its start (frame fit, size,
    place, facing): bottom centre = where each stands. [] when it is not a cutout."""
    from src.gallery.visuals import cutout as CU
    low = {CU._snake(k): v for k, v in (fields or {}).items()}
    raw = low.get("characters")
    if not isinstance(raw, list) or not raw:
        return []
    rigs = [c.get("rig") if isinstance(c, dict) else c for c in raw]
    lib = _lib(owner, [r for r in rigs if isinstance(r, str)])
    v = CU._V()
    gr = CU._word(v, "ground", low.get("ground"), CU.GROUNDS, "ground", 0.3, 0.98)
    stage = CU.Stage(W, H, H * (gr if gr is not None else CU.GROUNDS["middle"]))
    stage.perspective = CU._perspective_of(v, low)
    try:
        chars = CU._cast(v, low, lib, stage)
    except Exception:  # a cast the cutout cannot build: no character blocks
        return []
    out = []
    for ch in chars.values():
        x0, y0, x1, y1 = R.bounds(ch.rig)
        w, h = max(1.0, x1 - x0) * ch.k, max(1.0, y1 - y0) * ch.k
        raw_c = next((c for c in raw if isinstance(c, dict) and CU._snake(c.get("id") or c.get("rig")) == ch.id), {})
        rig_name = raw_c.get("rig") if isinstance(raw_c.get("rig"), str) else ch.id
        out.append({"id": ch.id, "kind": "character", "label": str(raw_c.get("label") or ch.id), "rig": rig_name,
                    "x": round(ch.x - w / 2, 1), "y": round(ch.y - h, 1), "w": round(w, 1), "h": round(h, 1),
                    "facing": "left" if ch.facing < 0 else "right"})
    return out


def cutout_fields(args: Any) -> Optional[Dict[str, Any]]:
    """The cutout recipe's fields in visual-tool args ({recipe: "cutout", ...} or {recipe: {type: cutout, ...}})."""
    if not isinstance(args, dict):
        return None
    rec = args.get("recipe")
    if isinstance(rec, dict) and str(rec.get("type") or "").strip().lower() == "cutout":
        return rec
    if isinstance(rec, str) and rec.strip().lower() == "cutout":
        return args
    return None


def swap_in_characters(panel: Dict[str, Any], args: Any, W: int, H: int, owner: Optional[str]) -> List[str]:
    """A seeded cutout panel: each character's part blocks (``<id>-<part>``) become one character block (rig,
    facing, frame-fit box) where the first part sat in the order. Notes."""
    fields = cutout_fields(args)
    chars = seed_characters(fields, W, H, owner) if fields else []
    if not chars:
        return []
    low = {str(k).lower(): v for k, v in fields.items()}
    panel["blocks"] = list(chars)
    panel["scenery"] = low.get("scenery") if low.get("scenery") not in (None, "") else "plain"
    src = panel.setdefault("source", {"kind": "visual"})
    src["cutout"] = {k: v for k, v in fields.items() if not str(k).startswith("_") and str(k).lower() != "recipe"}
    src["cast"] = [{k: c.get(k) for k in ("id", "rig", "x", "y", "w", "h", "facing")} for c in chars]
    beats = low.get("beats") if isinstance(low.get("beats"), list) else []
    notes = [f"characters {', '.join(c['id'] for c in chars)} as character blocks (rig, pose, frame-fit size); "
             f"scenery {panel['scenery'] if isinstance(panel['scenery'], str) else panel['scenery'].get('preset', 'meadow')}"
             " as the panel backdrop; the cutout's " + (f"{len(beats)} beat(s)" if beats else "fields")
             + " kept with the panel: draw_custom storyboard=\"<id>#<panel>\" replays them (moved character blocks "
             "start where the board puts them)"]
    if low.get("elements_back") or low.get("elements_front"):
        notes.append("the cutout's own elements_back / elements_front are not on the board (add them as blocks)")
    return notes


def seeded_cutout(doc: Dict[str, Any], panels: List[Dict[str, Any]], owner: Optional[str]
                  ) -> Optional[Tuple[Dict[str, Any], List[str]]]:
    """One panel seeded from a cutout -> (the cutout's own fields, notes): its beats, camera and timing replayed as
    seeded, with the board's edits on top: a moved / turned character block starts there, a removed one
    leaves with its beats, a new character block or other block joins as on a character board
    (board_cutout). None when the render is not exactly one such panel."""
    if len(panels) != 1:
        return None
    p = panels[0]
    src = p.get("source") or {}
    base = src.get("cutout")
    if not isinstance(base, dict) or not base:
        return None
    import copy
    W, H = int(doc.get("width") or C.STORYBOARD_DEFAULT_SIZE[0]), int(doc.get("height") or C.STORYBOARD_DEFAULT_SIZE[1])
    fields = copy.deepcopy(base)
    fields["recipe"] = "cutout"
    fields["width"], fields["height"] = W, H
    notes: List[str] = []
    was = {str(c.get("id")): c for c in src.get("cast") or [] if isinstance(c, dict)}
    now = {str(b.get("id")): b for b in p.get("blocks") or [] if b.get("kind") == "character"}
    chars = [c for c in fields.get("characters") or [] if isinstance(c, dict)]
    gone = [cid for cid in was if cid not in now]
    if gone:
        from src.gallery.visuals.cutout import _snake
        keep = [c for c in chars if _snake(c.get("id") or c.get("rig")) not in gone]
        beats = [b for b in fields.get("beats") or [] if not (isinstance(b, dict) and _snake(b.get("who")) in gone)]
        dropped = len(fields.get("beats") or []) - len(beats)
        fields["characters"], fields["beats"] = keep, beats
        notes.append(f"{', '.join(gone)} taken off the board: left out with {dropped} beat(s)")
        chars = keep
    by_id = {}
    for c in chars:
        from src.gallery.visuals.cutout import _snake
        by_id[_snake(c.get("id") or c.get("rig"))] = c
    for cid, b in now.items():
        old = was.get(cid)
        c = by_id.get(cid)
        if old is None or c is None:
            continue
        moved = any(abs(float(b.get(k) or 0) - float(old.get(k) or 0)) > 1.0 for k in ("x", "y"))
        if moved:
            c["at"] = list(_stand(b))
            notes.append(f"{cid} starts where the board puts it ({c['at'][0]:g}, {c['at'][1]:g} px)")
        if b.get("facing") in ("left", "right") and b.get("facing") != old.get("facing"):
            c["facing"] = b["facing"]
            notes.append(f"{cid} starts facing {b['facing']} (turned on the board)")
        if abs(float(b.get("h") or 0) - float(old.get("h") or 0)) > 1.0:
            notes.append(f"{cid} was resized on the board; the cutout keeps its own size (set scale in the call)")
    extra = [b for b in p.get("blocks") or [] if b.get("kind") != "character" or str(b.get("id")) not in was]
    if extra:
        board, bnotes = board_cutout(doc, [{**p, "blocks": extra}], owner)
        new_chars = [c for c in board.get("characters") or [] if str(c.get("id")) not in was]
        if new_chars:
            fields["characters"] = list(fields.get("characters") or []) + new_chars
            fields["beats"] = list(fields.get("beats") or []) + [b for b in board.get("beats") or []
                                                               if str(b.get("who")) in {c["id"] for c in new_chars}]
            notes.append(f"{', '.join(c['id'] for c in new_chars)} added on the board (no beats of their own)")
        for k in ("elements_back", "elements_front"):
            if board.get(k):
                fields[k] = list(fields.get(k) or []) + board[k]
        notes += bnotes
    if p.get("scenery") not in (None, "") and p.get("scenery") != base.get("scenery"):
        fields["scenery"] = p["scenery"]
    return fields, notes


def character_elements(b: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Static scene elements of a character block in its pose: the board thumbnails and wireframes. Library
    assets, and the reading owner's saved rigs (``RIG_OWNER``); [] (a box) when the rig cannot be found."""
    rig = _rig_of(b.get("rig"))
    if rig is None:
        return []
    face = -1 if b.get("facing") == "left" else 1
    idx = R.joint_index(rig)
    per_part: Dict[str, Dict[str, float]] = {}
    for j, deg in (b.get("pose") or {}).items():
        for pid in R.resolve_joint(idx, str(j)):
            per_part[pid] = {"rotate": float(deg)}
    T = R.pose_transforms(rig, per_part)
    x0, y0, x1, y1 = R.bounds(rig)
    k = max(0.01, b["h"] / max(1.0, y1 - y0))
    sx, sy = _stand(b)
    out = []
    for p in sorted(rig["parts"], key=lambda q: q["z"]):
        s, a, tx, ty = T[p["id"]]
        s, a, tx, ty = k * s, face * a, sx + face * k * tx, sy + k * ty
        rx, ry = R._rot(-a, tx, ty)
        out.append({"type": "group", "origin": [0, 0], "x": round(rx / s, 2), "y": round(ry / s, 2), "rotate": round(a, 2),
                    "scale": round(s, 4), "children": R.drawing_elements(rig, p["drawing"], mirror=face < 0)})
    return out
