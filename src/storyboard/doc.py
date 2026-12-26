"""Storyboard document: validation (path-named errors), z-order, edit ops, the compact view the agent reads and
the change summary "Send to agent" posts.

Shape::

    {"title", "width", "height", "units": 2,        # panel frame in px; block boxes are px in it
     "panels": [{"id", "title", "duration" (s), "notes",
                 "blocks": [{"id", "kind", "label", "description", "x", "y", "w", "h", "rotate", "origin"?, "z"?,
                             "anchor"? (text: where the words sit), "style": {"colour", "emphasis", "shape"},
                             "link", "group"}],
                 "source": {"kind": visual|video, "scene"?, "seeded"?, "gallery_id"?, "video"?, "clips"?}}]}

The shared placement convention (src/gallery/visuals/units.py). Input x, y, w, h take px, "NN%", position /
size / offscreen words and ``anchor`` (which point of the box x, y name; default top_left, a character its
feet: bottom); stored as the top-left box in px (a board with ``units`` is stored: its boxes are placed and
a text block's ``anchor`` only says where its words sit). ``rotate`` (aliases rotation, angle) degrees
clockwise, as given, about the box centre (``origin`` moves the pivot). ``z`` (number or "ground") = depth
inside the block's layer, higher in front whatever the list order; blocks without z sit at 0 and keep list
order (bottom to top). Boards stored without ``units`` convert once on load (``upgrade``). ``link``:
``el:<key>`` = an element of the panel's source scene, ``clip:<id>`` = a clip of the seeded video,
``gallery:<id>`` / a workspace or wiki path = a real picture or video.
"""
from __future__ import annotations

import copy
import json
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

ERRORS_MAX = 12
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_COLOUR_RE = re.compile(r"^(#[0-9a-fA-F]{6}|[a-z][a-z0-9_]{0,19})$")
_KIND_ALIASES = {"picture": "image", "photo": "image", "img": "image", "placeholder": "image", "video": "image",
                 "rect": "shape", "box": "shape", "ellipse": "shape", "circle": "shape", "sticky": "note",
                 "sticky_note": "note", "comment": "note", "title": "text", "caption": "text", "heading": "text",
                 "connector": "line"}
_BLOCK_KEYS = {"id", "kind", "label", "description", "x", "y", "w", "h", "rotate", "z", "style", "link", "group",
               "anchor", "origin", "at",
               "opacity", "motion", "path", "ref", "notes", "guessed", "rig", "pose", "facing", "act",
               "attach",
               "layer"}
_PANEL_KEYS = {"id", "title", "duration", "notes", "blocks", "source", "ref", "scenery"}
MOTION_PHASES = ("enter", "emphasis", "exit")
_STYLE_KEYS = {"colour", "emphasis", "shape", "align"}
_DOC_KEYS = {"title", "width", "height", "panels", "based_on", "code", "visual", "scenery", "layers", "units"}
_LAYER_KEYS = ("name", "hidden", "locked", "opacity", "blend")


class StoryboardError(ValueError):
    """Invalid storyboard or op; message is model-facing (errors + reference)."""

    def __init__(self, errors):
        self.errors = [errors] if isinstance(errors, str) else list(errors)
        super().__init__(self.text())

    def text(self) -> str:
        lines = self.errors[:ERRORS_MAX]
        more = len(self.errors) - len(lines)
        head = "Storyboard not accepted:\n- " + "\n- ".join(lines)
        if more > 0:
            head += f"\n- ... {more} more"
        return head + "\n" + reference()


def reference() -> str:
    w, h = C.STORYBOARD_DEFAULT_SIZE
    return ("Reference: board {title, width, height (panel frame px, default " f"{w}x{h}" "), panels: [{id, title, "
            "duration s, notes, blocks: [...]}]}; block {id, kind " + "|".join(C.STORYBOARD_BLOCK_KINDS)
            + ", label (short name; a text block's words), description (what it conveys), x, y, w, h (px of the "
            "panel frame, \"NN%\" of it, or words: x left_edge|left|centre|right|right_edge, y top_edge|top|middle|"
            "bottom|bottom_edge, offscreen_left|right|top|bottom; w / h full|three_quarters|two_thirds|half|third|"
            "quarter|fifth|tenth; no 0-1 fractions), anchor (which point of the box x, y are: "
            + "|".join(C.VISUAL_ANCHORS) + "; default top_left, a character block bottom (its feet); stored as the "
            "top-left box; a text block keeps it: its words sit at that point of the box, lines to that side, "
            "wrapped at w), box [x, y, w, h], at [x, y] or [x, y, z], rotate (deg, + clockwise, as given: 720 = two "
            "turns, about the box centre; origin moves the pivot: an anchor word, xy, [x, y] or {anchor, dx, dy}), "
            "z (depth inside its layer: higher in front whatever the list order, or ground = its bottom edge px, "
            "lower on screen in front; none = 0, list order), style {colour (theme token or #rrggbb), emphasis "
            "low|normal|high, shape rect|ellipse; no align: use anchor}, link (el:<key> source element | clip:<id> | gallery:<id> | file path), "
            "group (a group block's id), opacity 0-1, motion {enter | emphasis | exit: {effect (look motion "
            "catalogue: fade, rise, drop, scale, wipe_left, typewriter, ...), duration, delay, ease, distance, unit, "
            "order, stagger}, hold s}, path {points [[x, y], ...] (the centre's route: px, \"NN%\" or words), duration, ease}, ref (a "
            "reference clip: \"move like this\"), notes, guessed (inferred from code), attach {to (block id it rides "
            "on), part (a character's rig part, e.g. hand_r; none = the block), point top|centre|bottom|joint, "
            "follow position|position_rotation|position_rotation_scale, from / until (panel ids; default this "
            "panel to the end)}}; character block (cutout, L3): "
            "{kind character, rig (fox, rabbit, ... or saved), pose {joint: degrees from rest}, facing left|right (drawn "
            "upright: no rotate), act "
            "{do: motion, speed, to (chased block id), gap " + "|".join(C.CUTOUT_GAPS) + ", flee true}}; board / "
            "panel scenery " + "|".join(C.CUTOUT_SCENERY) + " (cutout backdrop), box bottom centre = where it stands, h = its height (w / h left out = its "
            "library size at the frame fit); the same id in later panels = "
            "position + pose keyframes, an act plays that motion until the next panel; panel ref too; the same "
            "block id in the next panel with another box / turn / opacity = a move (keyframe); blocks listed bottom "
            "to top. ops: add_panel {panel?, after?} | edit_panel "
            "{panel, title?, duration?, notes?} | remove_panel | move_panel {panel, to (1-based)} | duplicate_panel | "
            "add {panel, block} | edit {panel, block, ...fields; dx / dy move by a distance: px, \"NNpx\" or \"NN%\"} | remove {panel, block} | duplicate {panel, block} | "
            "front | back | forward | backward {panel, block} (list order inside its layer; a block's z wins over it) | order {panel, blocks: [ids "
            "bottom->top]} | edit_board {title?, width?, height?} | layer {name, to? (1 = back), hidden?, locked?, "
            "opacity? (0-1), blend? (" + "|".join(_blends()) + "), rename?, remove?}; panel = id or 1-based number. "
            "Layers: block layer " + "|".join(C.LAYER_NAMES)
            + " or a board layer (board layers [{name, hidden, locked, opacity, blend}] back to front; no layer = "
            + C.LAYER_DEFAULT + "); blocks stay sorted by layer; add / edit take above or below <block id> "
            "(right over / under it, in its layer) and layer (moves it to the front of that layer).")


def _blends() -> Tuple[str, ...]:
    from src.gallery.visuals.scene import BLENDS
    return BLENDS


def _layer_look(row: Dict[str, Any], key: str, val: Any) -> Optional[str]:
    """Set a layer's ``opacity`` (0-1; 1 drops it) or ``blend`` (scene blends; normal drops it) on ``row``; the
    error text when ``val`` is not one."""
    if key == "opacity":
        v = _num(val)
        if v is None or not 0 <= v <= 1:
            return "opacity: a number 0 (clear) to 1 (solid)"
        if v >= 1:
            row.pop("opacity", None)
        else:
            row["opacity"] = round(v, 3)
        return None
    b = re.sub(r"[^a-z_]+", "_", str(val or "").strip().lower()).strip("_") or "normal"
    b = {"soft": "soft_light", "softlight": "soft_light", "lighten": "screen", "additive": "add"}.get(b, b)
    if b not in _blends():
        return f"blend: one of {', '.join(_blends())}"
    if b == "normal":
        row.pop("blend", None)
    else:
        row["blend"] = b
    return None


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else None
    if isinstance(v, str):
        try:
            f = float(v.strip())
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def _text(v: Any, cap: int) -> str:
    return " ".join(str(v or "").split())[:cap] if not isinstance(v, (dict, list)) else ""


def _para(v: Any, cap: int) -> str:
    """Multi-line text (notes, descriptions): line breaks kept, runs of spaces folded."""
    if isinstance(v, (dict, list)) or v is None:
        return ""
    lines = [" ".join(ln.split()) for ln in str(v).replace("\r", "").split("\n")]
    return "\n".join(lines).strip()[:cap]


def _r1(v: float) -> float:
    r = round(float(v), 1)
    return int(r) if r == int(r) else r


class _Chk:
    def __init__(self):
        self.errors: List[str] = []
        self.notes: List[str] = []

    def err(self, where: str, msg: str):
        self.errors.append(f"{where}: {msg}")


def kind_of(raw: Any) -> Tuple[str, Optional[str]]:
    """(kind, shape hint) from a kind name or alias; kind "" when unknown."""
    k = re.sub(r"[^a-z_]+", "_", str(raw or "").strip().lower()).strip("_")
    shape = "ellipse" if k in ("ellipse", "circle") else ("rect" if k in ("rect", "box") else None)
    k = _KIND_ALIASES.get(k, k)
    return (k if k in C.STORYBOARD_BLOCK_KINDS else ""), shape


def _style(chk: _Chk, raw: Any, where: str, shape_hint: Optional[str], stored: bool = True) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if raw in (None, "", {}):
        raw = {}
    if not isinstance(raw, dict):
        chk.err(where, 'style is an object like {"colour": "accent", "emphasis": "high"}')
        return out
    for k, v in raw.items():
        key = "colour" if k == "color" else k
        if key not in _STYLE_KEYS:
            chk.notes.append(f"{where}.{k} ignored (style keys: {', '.join(sorted(_STYLE_KEYS))})")
            continue
        if v in (None, ""):
            continue
        val = str(v).strip().lower() if key != "colour" else str(v).strip()
        if key == "colour" and not _COLOUR_RE.match(val):
            chk.err(f"{where}.colour", "a theme token (accent, text, muted, surface, bg, good, bad, warn, s1-s8) "
                                       "or #rrggbb")
            continue
        if key == "align" and not stored:
            from src.gallery.visuals import units as U
            chk.err(f"{where}.align", "align is not a key: x, y are the anchor point of the text block; "
                                      + U.ANCHOR_HELP)
            continue
        allowed = {"emphasis": C.STORYBOARD_EMPHASIS, "shape": C.STORYBOARD_SHAPES,
                   "align": C.STORYBOARD_ALIGN}.get(key)
        if allowed and val not in allowed:
            chk.err(f"{where}.{key}", " | ".join(allowed))
            continue
        out[key] = val
    if shape_hint and "shape" not in out:
        out["shape"] = shape_hint
    return out


def depth(v: Any) -> Any:
    """A block's z (a number, or "ground"); None when it is neither."""
    if isinstance(v, str) and v.strip().lower() == C.VISUAL_Z_GROUND:
        return C.VISUAL_Z_GROUND
    n = _num(v)
    return None if n is None else _r1(n)


def place(chk: "_Chk", b: Dict[str, Any], where: str, W: float, H: float, *,
          default_anchor: str = C.VISUAL_ANCHOR_DEFAULT) -> Dict[str, float]:
    """{x, y, w, h} (top-left box, px) from the block's x, y, w, h in the shared units and its ``anchor`` (default
    ``default_anchor``: top_left; a character block bottom, its feet). Missing values: the default box (35 %
    in, 30 % of the frame). Sizes are held to 1 px .. 4 frames and the box to -2 .. 3 frames (a note says
    so)."""
    from src.gallery.visuals import units as U
    frame = (float(W), float(H))
    try:
        anc = U.anchor(b.get("anchor"), where=where + ".anchor", default=default_anchor)
    except U.UnitError as exc:
        chk.err(where + ".anchor", str(exc).split(": ", 1)[-1])
        anc = default_anchor
    fx, fy = U.anchor_frac(anc)
    dflt = {"x": W * 0.35, "y": H * 0.35, "w": W * 0.3, "h": H * 0.3}
    got: Dict[str, float] = {}
    for k in ("w", "h", "x", "y"):
        raw = b.get(k)
        if raw in (None, ""):
            got[k] = dflt[k]
            if k in ("x", "y") and ("anchor" in b or anc != C.VISUAL_ANCHOR_DEFAULT):
                got[k] += (fx if k == "x" else fy) * got["w" if k == "x" else "h"]
            continue
        axis = "x" if k in ("x", "w") else "y"
        try:
            if k in ("w", "h"):
                v = U.length(raw, axis, frame, where=f"{where}.{k}")
            else:
                size = got["w" if k == "x" else "h"]
                v = U.position(raw, axis, frame, where=f"{where}.{k}", box=size, anchor_frac=fx if k == "x" else fy)
        except U.UnitError as exc:
            chk.err(f"{where}.{k}", str(exc).split(": ", 1)[-1])
            v = dflt[k]
        note = U.fraction_note(f"{where}.{k}", raw)
        if note:
            chk.notes.append(note)
        got[k] = v
    side = {"x": W, "y": H, "w": W, "h": H}
    for k in ("w", "h"):
        held = min(max(got[k], 1.0), side[k] * 4)
        if abs(held - got[k]) > 0.05:  # A clamp is never silent
            chk.notes.append(f"{where}.{k} {_r1(got[k])} held to {_r1(held)} px (1 px to 4 frames)")
        got[k] = held
    got["x"] -= fx * got["w"]
    got["y"] -= fy * got["h"]
    for k in ("x", "y"):
        held = min(max(got[k], -side[k] * 2), side[k] * 3)
        if abs(held - got[k]) > 0.05:
            chk.notes.append(f"{where}.{k}: the box's {'left' if k == 'x' else 'top'} {_r1(got[k])} held to "
                             f"{_r1(held)} px (-2 to 3 frames)")
        got[k] = held
    return {k: _r1(got[k]) for k in ("x", "y", "w", "h")}


def _origin(chk: "_Chk", raw: Any, where: str, anchor: Any, W: float, H: float) -> Any:
    """The rotate pivot as stored: an anchor word (that point of the box), [x, y] (frame px) or {anchor, dx, dy};
    "xy" = the anchor point x, y named. None = the box centre (default)."""
    from src.gallery.visuals import units as U
    if raw in (None, "", "centre", "center"):
        return None
    help_ = ("origin: an anchor word (" + ", ".join(C.VISUAL_ANCHORS) + "), \"xy\" (the point x, y name), "
             "[x, y] (a point in the frame) or {\"anchor\": word, \"dx\": px, \"dy\": px}")
    try:
        if isinstance(raw, str):
            if raw.strip().lower() == "xy":
                return U.anchor(anchor, where=where)
            return U.anchor(raw, where=where)
        if isinstance(raw, (list, tuple)) and len(raw) == 2:
            for i, v in enumerate(raw):
                note = U.fraction_note(f"{where}[{i}]", v)
                if note:
                    chk.notes.append(note)
            return [_r1(U.position(raw[0], "x", (W, H), where=where)), _r1(U.position(raw[1], "y", (W, H), where=where))]
        if isinstance(raw, dict) and set(raw) <= {"anchor", "dx", "dy"}:
            out = {"anchor": U.anchor(raw.get("anchor"), where=where)}
            for k in ("dx", "dy"):
                if raw.get(k) not in (None, ""):  # a distance: px, "NNpx" or "NN%" (position words refused)
                    out[k] = _r1(U.offset(raw[k], "x" if k == "dx" else "y", (W, H), where=f"{where}.{k}"))
                    note = U.fraction_note(f"{where}.{k}", raw[k])
                    if note:
                        chk.notes.append(note)
            return out
    except U.UnitError as exc:
        chk.err(where, str(exc).split(": ", 1)[-1])
        return None
    chk.err(where, help_)
    return None


def _block(chk: _Chk, raw: Any, where: str, W: int, H: int, stored: bool = False) -> Optional[Dict[str, Any]]:
    """One clean block. ``stored`` = a block of a saved board (units 2): its x, y, w, h are the top-left box
    already and a text block's ``anchor`` only says where its words sit in that box; otherwise (agent input)
    ``anchor`` names which point of the box x, y are (default top_left; a character block bottom, its feet)."""
    if not isinstance(raw, dict):
        chk.err(where, "a block is an object {kind, label, x, y, w, h, ...}")
        return None
    b = {("description" if k in ("desc", "intent") else "rotate" if k in ("rotation", "angle") else k): v
         for k, v in raw.items()}
    if isinstance(b.get("box"), (list, tuple)) and len(b["box"]) == 4:
        b.update(zip(("x", "y", "w", "h"), b.pop("box")))
    if isinstance(b.get("at"), (list, tuple)) and len(b["at"]) in (2, 3):
        b.update(zip(("x", "y", "z"), b.pop("at")))
    elif b.get("at") not in (None, ""):
        chk.err(where + ".at", "[x, y] or [x, y, z]")
        b.pop("at")
    for k in list(b):
        if k not in _BLOCK_KEYS:
            from src.gallery.visuals.words import close
            hint = f"; it goes in style: {{\"style\": {{\"{k}\": ...}}}}" if k in ("colour", "color", "emphasis", "shape") \
                else close(k, sorted(_BLOCK_KEYS), 0.7)
            chk.notes.append(f"{where}.{k} ignored{hint}")
            b.pop(k)
    kind, shape = kind_of(b.get("kind") or "shape")
    if not kind:
        chk.err(where + ".kind", " | ".join(C.STORYBOARD_BLOCK_KINDS))
        kind = "shape"
    out: Dict[str, Any] = {"id": str(b.get("id") or "").strip(), "kind": kind,
                           "label": _text(b.get("label"), C.STORYBOARD_LABEL_MAX),
                           "description": _para(b.get("description"), C.STORYBOARD_TEXT_MAX)}
    from src.gallery.visuals import units as U
    dflt_anchor = C.VISUAL_ANCHOR_DEFAULT
    if kind == "character" and not stored:
        dflt_anchor = "bottom"
        if b.get("w") in (None, "") and b.get("h") in (None, "") and isinstance(b.get("rig"), str) \
                and b["rig"].strip():
            from src.storyboard.rig_pose import default_box
            box = default_box(b["rig"].strip()[:60], W, H)
            if box:
                b["w"], b["h"] = box
                if b.get("x") in (None, ""):
                    b["x"] = W * 0.5 if b.get("anchor") in (None, "") else b.get("x")
                if b.get("y") in (None, "") and b.get("anchor") in (None, ""):
                    b["y"] = H * 0.65
    out.update(place(chk, {k: v for k, v in b.items() if k != "anchor"} if stored else b, where, W, H,
                     default_anchor=C.VISUAL_ANCHOR_DEFAULT if stored else dflt_anchor))
    if kind == "text" and b.get("anchor") not in (None, ""):
        try:
            word = U.anchor(b["anchor"], where=where + ".anchor")
            if word != C.VISUAL_ANCHOR_DEFAULT:
                out["anchor"] = word
        except U.UnitError:
            pass
    rot = 0.0
    if b.get("rotate") not in (None, ""):
        rot = _num(b.get("rotate"))
        if rot is None:
            chk.err(where + ".rotate", "degrees (a number; + turns clockwise)")
            rot = 0.0
        elif abs(rot) > C.STORYBOARD_ROTATE_MAX:
            chk.err(where + ".rotate", f"{rot:g}: degrees from -{C.STORYBOARD_ROTATE_MAX:g} to "
                                       f"{C.STORYBOARD_ROTATE_MAX:g} (720 = two turns)")
            rot = 0.0
    if kind == "character" and rot:  # A character stands upright (cutout); never silent
        chk.notes.append(f"{where}.rotate {rot:g} dropped: a character block is drawn upright; turn it with pose "
                         "(joint degrees) or lean with a motion")
        rot = 0.0
    out["rotate"] = _r1(rot)
    org = _origin(chk, b.get("origin"), where + ".origin", None if stored else b.get("anchor") or dflt_anchor, W, H)
    if org is not None:
        out["origin"] = org
    if b.get("z") not in (None, ""):
        z = depth(b["z"])
        if z is None:
            from src.gallery.visuals import units as U
            chk.err(where + ".z", U.Z_HELP)
        else:
            out["z"] = z
    out["style"] = _style(chk, b.get("style"), where + ".style", shape, stored)
    if "align" in out["style"]:
        al = out["style"].pop("align")
        if kind == "text" and "anchor" not in out and al in C.STORYBOARD_ALIGN_ANCHOR:
            if C.STORYBOARD_ALIGN_ANCHOR[al] != C.VISUAL_ANCHOR_DEFAULT:
                out["anchor"] = C.STORYBOARD_ALIGN_ANCHOR[al]
            chk.notes.append(f"{where}.style.align {al} is now anchor {C.STORYBOARD_ALIGN_ANCHOR[al]} (lines "
                             "align to the anchor's side)")
    link = b.get("link")
    if link not in (None, ""):
        if not isinstance(link, str) or len(link) > 300:
            chk.err(where + ".link", "el:<key>, clip:<id>, gallery:<id> or a file path")
        else:
            out["link"] = link.strip()
    if b.get("opacity") not in (None, ""):
        op = _num(b.get("opacity"))
        if op is None or not 0 <= op <= 1:
            chk.err(where + ".opacity", "0-1")
        elif op < 1:
            out["opacity"] = round(op, 3)
    mo = motion(chk, b.get("motion"), where + ".motion")
    if mo:
        out["motion"] = mo
    pa = path(chk, b.get("path"), where + ".path", (float(W), float(H)))
    if pa:
        out["path"] = pa
    for k, cap in (("ref", 300), ("notes", C.STORYBOARD_TEXT_MAX)):
        if b.get(k) not in (None, ""):
            out[k] = (_text(b[k], cap) if k == "ref" else _para(b[k], cap))
    if b.get("guessed") is True:
        out["guessed"] = True
    grp = b.get("group")
    if grp not in (None, ""):
        out["group"] = str(grp).strip()[:40]
    if b.get("layer") not in (None, ""):
        from src.gallery.visuals.layering import clean_name
        out["layer"] = clean_name(b["layer"]) or str(b["layer"])[:C.LAYER_NAME_MAX]
    if kind == "character":
        _character(chk, b, out, where, W, H)
    if b.get("attach") not in (None, "", {}, False):
        from src.storyboard import attach as SA
        errs: List[str] = []
        att = SA.clean(b["attach"], where + ".attach", errs, chk.notes)
        for e in errs:
            chk.err(e.split(":", 1)[0], e.split(":", 1)[1].strip())
        if att:
            out["attach"] = att
    return out


def _character(chk: "_Chk", b: Dict[str, Any], out: Dict[str, Any], where: str,
               W: int = C.STORYBOARD_DEFAULT_SIZE[0], H: int = C.STORYBOARD_DEFAULT_SIZE[1]) -> None:
    rig = b.get("rig")
    if not isinstance(rig, str) or not rig.strip():
        from src.gallery.visuals.assets import item_ids
        chk.err(where + ".rig", "a rig name: " + ", ".join(sorted(item_ids())[:C.CUTOUT_RIG_EXAMPLES])
                + " ... (every one: find_visual action=list kind=rig) or a saved rig")
    else:
        out["rig"] = rig.strip()[:60]
    pose = b.get("pose")
    if pose not in (None, "", {}):
        if not isinstance(pose, dict):
            chk.err(where + ".pose", "{joint: degrees from rest}, e.g. {\"head\": -15, \"tail_1\": 20}")
        else:
            clean = {}
            for j, v in list(pose.items())[:64]:
                n = _num(v)
                if n is None or not re.match(r"^[a-z][a-z0-9_]{0,39}$", str(j)):
                    chk.err(f"{where}.pose.{j}", "degrees (a number) for a joint name")
                    continue
                clean[str(j)] = _r1(((n + 180.0) % 360.0) - 180.0)
            if clean:
                out["pose"] = clean
    face = b.get("facing")
    if face not in (None, ""):
        if face not in ("left", "right"):
            chk.err(where + ".facing", "left or right")
        else:
            out["facing"] = face
    act = b.get("act")
    if act not in (None, "", {}):
        if isinstance(act, str):
            act = {"do": act}
        if not isinstance(act, dict) or not str(act.get("do") or "").strip():
            chk.err(where + ".act", '{"do": "<motion name>", "speed": "normal"}: plays from this panel to the next')
        else:
            out["act"] = {"do": str(act["do"]).strip()[:60]}
            if act.get("speed") not in (None, ""):
                out["act"]["speed"] = act["speed"] if _num(act["speed"]) is None else _num(act["speed"])
            if isinstance(act.get("to"), str) and _ID_RE.match(act["to"].strip()):
                out["act"]["to"] = act["to"].strip()
                if act.get("gap") in C.CUTOUT_GAPS:
                    out["act"]["gap"] = act["gap"]
                if act.get("flee") not in (None, "", False):
                    out["act"]["flee"] = act["flee"] if isinstance(act["flee"], str) else True
            elif act.get("to") not in (None, ""):
                chk.err(where + ".act.to", "the id of the character block it goes after, e.g. \"rabbit\"")


def _source(chk: _Chk, raw: Any, where: str) -> Optional[Dict[str, Any]]:
    if raw in (None, "", {}):
        return None
    if not isinstance(raw, dict) or raw.get("kind") not in ("visual", "video"):
        chk.notes.append(f"{where} ignored (set by seed)")
        return None
    out = {k: copy.deepcopy(v) for k, v in raw.items()
           if k in ("kind", "scene", "seeded", "gallery_id", "video", "clips", "label", "theme", "style", "motion",
                    "cutout", "cast")}
    if "cutout" in out and (not isinstance(out["cutout"], dict)
                            or len(json.dumps(out["cutout"], default=str)) > C.STORYBOARD_SOURCE_MAX_BYTES):
        out.pop("cutout")
        out.pop("cast", None)
        chk.notes.append(f"{where}.cutout dropped (over {C.STORYBOARD_SOURCE_MAX_BYTES // 1024} KB): a render draws "
                         "the character blocks with no beats")
    if "cast" in out and not (isinstance(out["cast"], list) and all(isinstance(x, dict) for x in out["cast"])):
        out.pop("cast")
    if "scene" in out and (not isinstance(out["scene"], dict)
                           or len(json.dumps(out["scene"], default=str)) > C.STORYBOARD_SOURCE_MAX_BYTES):
        out.pop("scene")
        out.pop("seeded", None)
        chk.notes.append(f"{where}.scene dropped (over {C.STORYBOARD_SOURCE_MAX_BYTES // 1024} KB)")
    if "seeded" in out and not (isinstance(out["seeded"], list) and all(isinstance(x, str) for x in out["seeded"])):
        out.pop("seeded")
    return out


# ── motion intent ─────────────────────────────────────────────────────────

_MOTION_FALLBACK = {"effects": ("fade", "rise", "drop", "scale", "rotate", "blur", "wipe_left", "wipe_right",
                                "wipe_up", "wipe_down", "typewriter", "slam", "glitch", "jitter", "none"),
                    "params": {"duration": ("number", 0.1, 4, 0.8), "delay": ("number", 0, 5, 0.0),
                               "ease": ("choice", ("linear", "in", "out", "in_out", "back", "bounce", "expo", "step"),
                                        None, "expo"),
                               "distance": ("number", 0, 4, 1.0), "stagger": ("number", 0, 1, 0.05),
                               "unit": ("choice", ("char", "word", "line", "block"), None, "block"),
                               "order": ("choice", ("sequential", "reverse", "random", "centre_out"), None,
                                         "sequential")}}
_MOTION_CACHE: Dict[str, Any] = {}


def motion_catalogue() -> Dict[str, Any]:
    """{effects: {name: {label, help}}, params: {name: {type, min, max, step, choices, default, label, hint}}}
    from the look part catalogue's motion slot (src/gallery/visuals/looks.py), with a small fallback."""
    if _MOTION_CACHE:
        return _MOTION_CACHE
    try:
        from src.gallery.visuals import looks
        slot = looks.part_catalogue()["slots"]["motion"]
        effects = {k: {"label": v.get("label") or k, "help": v.get("help") or ""} for k, v in slot["parts"].items()}
        params = {k: dict(v) for k, v in (slot.get("common") or {}).items()}
        params["delay"]["max"] = max(float(params.get("delay", {}).get("max") or 5), C.STORYBOARD_MAX_SECONDS)
    except Exception:  # noqa: BLE001
        effects = {k: {"label": k.replace("_", " ").capitalize(), "help": ""} for k in _MOTION_FALLBACK["effects"]}
        params = {}
        for k, (t, a, b, d) in _MOTION_FALLBACK["params"].items():
            params[k] = {"type": "choice", "choices": list(a), "default": d} if t == "choice" else \
                {"type": "number", "min": a, "max": b, "default": d}
    _MOTION_CACHE.update(effects=effects, params=params)
    return _MOTION_CACHE


def motion(chk: "_Chk", raw: Any, where: str) -> Optional[Dict[str, Any]]:
    """{enter | emphasis | exit: {effect, + catalogue params}, hold (s)}; effects + params from motion_catalogue."""
    if raw in (None, "", {}):
        return None
    if not isinstance(raw, dict):
        chk.err(where, 'motion is {"enter": {"effect": "rise", "duration": 0.6}, "hold": 2, "exit": {...}}')
        return None
    cat = motion_catalogue()
    out: Dict[str, Any] = {}
    for phase, val in raw.items():
        if phase == "hold":
            h = _num(val)
            if h is None or not 0 <= h <= C.STORYBOARD_MAX_SECONDS:
                chk.err(f"{where}.hold", f"0-{C.STORYBOARD_MAX_SECONDS:g} s")
            else:
                out["hold"] = _r1(h)
            continue
        if phase not in MOTION_PHASES:
            chk.notes.append(f"{where}.{phase} ignored (enter, emphasis, exit, hold)")
            continue
        if isinstance(val, str):
            val = {"effect": val}
        if not isinstance(val, dict):
            chk.err(f"{where}.{phase}", '{"effect": ..., "duration": s, "delay": s, "ease": ...}')
            continue
        eff = str(val.get("effect") or "").strip().lower()
        if eff not in cat["effects"]:
            chk.err(f"{where}.{phase}.effect", " | ".join(cat["effects"]))
            continue
        clean: Dict[str, Any] = {"effect": eff}
        for k, v in val.items():
            if k == "effect" or v in (None, ""):
                continue
            spec = cat["params"].get(k)
            if spec is None:
                chk.notes.append(f"{where}.{phase}.{k} ignored (params: {', '.join(cat['params'])})")
                continue
            if spec.get("type") == "choice":
                if str(v) not in [str(c) for c in spec.get("choices") or []]:
                    chk.err(f"{where}.{phase}.{k}", " | ".join(str(c) for c in spec.get("choices") or []))
                    continue
                clean[k] = str(v)
            elif spec.get("type") == "bool":
                clean[k] = bool(v)
            else:
                n = _num(v)
                lo, hi = spec.get("min"), spec.get("max")
                if n is None or (lo is not None and n < lo) or (hi is not None and n > hi):
                    chk.err(f"{where}.{phase}.{k}", f"a number {lo}-{hi}")
                    continue
                clean[k] = round(n, 3)
        out[phase] = clean
    return out or None


def thin(points: List[List[float]], tol: float) -> List[List[float]]:
    """Ramer-Douglas-Peucker: drop points closer than ``tol`` px to the line through their neighbours."""
    if len(points) < 3:
        return [list(p) for p in points]

    def rdp(pts):
        (x0, y0), (x1, y1) = pts[0], pts[-1]
        dx, dy = x1 - x0, y1 - y0
        norm = math.hypot(dx, dy) or 1e-9
        best, at = -1.0, 0
        for i in range(1, len(pts) - 1):
            px, py = pts[i]
            d = abs(dy * px - dx * py + x1 * y0 - y1 * x0) / norm if (dx or dy) else math.hypot(px - x0, py - y0)
            if d > best:
                best, at = d, i
        if best <= tol:
            return [pts[0], pts[-1]]
        return rdp(pts[:at + 1])[:-1] + rdp(pts[at:])
    return [list(p) for p in rdp([tuple(p) for p in points])]


def path(chk: "_Chk", raw: Any, where: str, frame: Tuple[float, float] = C.STORYBOARD_DEFAULT_SIZE
         ) -> Optional[Dict[str, Any]]:
    """{points: [[x, y], ...] (the block centre's route: px, "NN%" or position words, stored as board px),
    duration?, ease?, delay?}; thinned to at most STORYBOARD_PATH_POINTS."""
    from src.gallery.visuals import units as U
    if raw in (None, "", {}):
        return None
    if isinstance(raw, list):
        raw = {"points": raw}
    pts = raw.get("points") if isinstance(raw, dict) else None
    if not isinstance(pts, list) or len(pts) < 2:
        chk.err(where, '{"points": [[x, y], [x, y], ...]} (at least 2; px, "NN%" or position words)')
        return None
    clean = []
    for i, p in enumerate(pts):
        if not (isinstance(p, (list, tuple)) and len(p) >= 2):
            chk.err(f"{where}.points[{i}]", '[x, y] (px, "NN%" or position words)')
            return None
        try:
            xy = [U.position(p[j], ax, frame, where=f"{where}.points[{i}][{j}]", nobox="a point is not a box")
                  for j, ax in ((0, "x"), (1, "y"))]
        except U.UnitError as exc:
            chk.errors.append(str(exc))
            return None
        for j in (0, 1):
            note = U.fraction_note(f"{where}.points[{i}][{j}]", p[j])
            if note:
                chk.notes.append(note)
        clean.append([_r1(xy[0]), _r1(xy[1])])
    tol = 1.0
    while len(clean) > C.STORYBOARD_PATH_POINTS:
        clean = thin(clean, tol)
        tol *= 2
    out: Dict[str, Any] = {"points": clean}
    for k in ("duration", "delay"):
        if raw.get(k) not in (None, ""):
            n = _num(raw[k])
            if n is None or not 0 <= n <= C.STORYBOARD_MAX_SECONDS:
                chk.err(f"{where}.{k}", "seconds")
            else:
                out[k] = round(n, 3)
    if raw.get("ease"):
        out["ease"] = str(raw["ease"])[:20]
    return out


def timing(b: Dict[str, Any], panel_seconds: float) -> Dict[str, float]:
    """Timing strip bar of a block: start (enter delay), enter, hold, exit (s). Without picks: the whole panel."""
    mo = b.get("motion") or {}
    en, ex = mo.get("enter") or {}, mo.get("exit") or {}
    dflt = float(motion_catalogue()["params"].get("duration", {}).get("default") or 0.8)
    start = float(en.get("delay") or 0.0)
    enter = float(en.get("duration") or dflt) if en else 0.0
    exit_ = float(ex.get("duration") or dflt) if ex else 0.0
    hold = float(mo["hold"]) if mo.get("hold") is not None else max(0.0, panel_seconds - start - enter - exit_)
    return {"start": round(start, 3), "enter": round(enter, 3), "hold": round(hold, 3), "exit": round(exit_, 3)}


def set_timing(b: Dict[str, Any], start: float, enter: float, hold: float, exit_: float) -> Dict[str, Any]:
    """The timing strip's edit back into the motion picks (enter delay / duration, hold, exit duration); an
    enter or exit bar on a block without a pick adds a fade."""
    mo = dict(b.get("motion") or {})
    if enter > 0 or start > 0:
        mo["enter"] = {**(mo.get("enter") or {"effect": "fade"}), "delay": round(start, 3),
                       "duration": round(max(enter, 0.1), 3)}
    mo["hold"] = round(max(hold, 0.0), 3)
    if exit_ > 0:
        mo["exit"] = {**(mo.get("exit") or {"effect": "fade"}), "duration": round(max(exit_, 0.1), 3)}
    else:
        mo.pop("exit", None)
    b["motion"] = mo
    return b


def moves(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Keyframes across panels: the same block id in consecutive panels with another box, turn or opacity."""
    out = []
    ps = doc.get("panels") or []
    for a, b in zip(ps, ps[1:]):
        prev = {x["id"]: x for x in a["blocks"]}
        for blk in b["blocks"]:
            o = prev.get(blk["id"])
            if o is None:
                continue
            ch = {}
            for k in ("x", "y", "w", "h"):
                if abs(float(o[k]) - float(blk[k])) > 2:
                    ch[k] = [o[k], blk[k]]
            if abs(float(o.get("rotate") or 0) - float(blk.get("rotate") or 0)) > 0.5:
                ch["rotate"] = [o.get("rotate") or 0, blk.get("rotate") or 0]
            if abs(float(o.get("opacity", 1)) - float(blk.get("opacity", 1))) > 0.01:
                ch["opacity"] = [o.get("opacity", 1), blk.get("opacity", 1)]
            if ch:
                out.append({"block": blk["id"], "from": a["id"], "to": b["id"], "changes": ch})
    return out


def _next_id(prefix: str, used) -> str:
    n = 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"


def fill_block_ids(panels: List[Dict[str, Any]], others: List[Dict[str, Any]]) -> None:
    """Seeded blocks without an id get one unused anywhere on the board (``others`` = the panels kept), so a block
    in the next panel is a move only when it is the same element (was: b1.. per panel)."""
    used = {str(b.get("id")) for p in list(others) + list(panels) for b in p.get("blocks") or [] if b.get("id")}
    for p in panels:
        for b in p.get("blocks") or []:
            if not b.get("id"):
                b["id"] = _next_id("b", used)
                used.add(b["id"])


def validate(raw: Any) -> Tuple[Dict[str, Any], List[str]]:
    """(clean board, notes) or StoryboardError. Ids filled, z = list index."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise StoryboardError(f"not valid JSON ({exc})")
    if not isinstance(raw, dict):
        raise StoryboardError("a storyboard is an object {title, panels: [...]}")
    if "units" in raw and _units_of(raw) < C.VISUAL_UNITS_VERSION:
        raw = upgrade(raw)
    stored = "units" in raw
    chk = _Chk()
    for k in raw:
        if k not in _DOC_KEYS:
            chk.notes.append(f"{k} ignored")
    dw, dh = C.STORYBOARD_DEFAULT_SIZE
    lo, hi = C.STORYBOARD_SIDE_RANGE
    size = []
    for k, d in (("width", dw), ("height", dh)):
        v = _num(raw.get(k)) if raw.get(k) not in (None, "") else float(d)
        if v is None or not lo <= v <= hi:
            chk.err(k, f"{lo}-{hi} px")
            v = float(d)
        size.append(int(round(v)))
    W, H = size
    doc: Dict[str, Any] = {"title": _text(raw.get("title"), C.STORYBOARD_LABEL_MAX) or "Storyboard",
                           "width": W, "height": H, "units": C.VISUAL_UNITS_VERSION, "panels": []}
    bo = raw.get("based_on")
    if isinstance(bo, dict) and bo.get("board"):
        doc["based_on"] = {k: _text(bo.get(k), 80) for k in ("board", "title", "scope", "version") if bo.get(k)}
    code = raw.get("code")
    if isinstance(code, dict) and code.get("script"):
        doc["code"] = {k: _text(code.get(k), 300) for k in ("script", "scene", "hash", "preview_hash", "requested")
                       if code.get(k)}
        if isinstance(code.get("beats"), list):
            doc["code"]["beats"] = [_text(x, 40) for x in code["beats"][:C.STORYBOARD_MAX_PANELS]]
    if raw.get("scenery") not in (None, ""):
        sc = _scenery(chk, raw["scenery"], "scenery")
        if sc is not None:
            doc["scenery"] = sc
    layers = _layers(chk, raw.get("layers"))
    if layers:
        doc["layers"] = layers
    from src.gallery.visuals import layering as LY
    names = LY.order([L["name"] for L in layers])
    rank = {n: i for i, n in enumerate(names)}
    vis = raw.get("visual")
    if isinstance(vis, dict) and vis.get("image_id"):
        doc["visual"] = {"image_id": _text(vis.get("image_id"), 80)}
    panels = raw.get("panels")
    if panels in (None, ""):
        panels = []
    if not isinstance(panels, list):
        chk.err("panels", "a list of panels")
        panels = []
    if len(panels) > C.STORYBOARD_MAX_PANELS:
        chk.err("panels", f"{len(panels)} panels; at most {C.STORYBOARD_MAX_PANELS}")
    used_p: set = set()
    for pi, p in enumerate(panels[:C.STORYBOARD_MAX_PANELS]):
        where = f"panels[{pi}]"
        if not isinstance(p, dict):
            chk.err(where, "a panel is an object {title, duration, blocks}")
            continue
        for k in p:
            if k not in _PANEL_KEYS:
                chk.notes.append(f"{where}.{k} ignored")
        pid = str(p.get("id") or "").strip()
        if pid and not _ID_RE.match(pid):
            chk.err(where + ".id", "letters, digits, - and _")
            pid = ""
        if not pid or pid in used_p:
            pid = _next_id("p", used_p)
        used_p.add(pid)
        dur = _num(p.get("duration")) if p.get("duration") not in (None, "") else C.STORYBOARD_DEFAULT_SECONDS
        if dur is None or not 0.1 <= dur <= C.STORYBOARD_MAX_SECONDS:
            chk.err(where + ".duration", f"0.1-{C.STORYBOARD_MAX_SECONDS:g} s")
            dur = C.STORYBOARD_DEFAULT_SECONDS
        blocks = p.get("blocks") or []
        if not isinstance(blocks, list):
            chk.err(where + ".blocks", "a list of blocks")
            blocks = []
        if len(blocks) > C.STORYBOARD_MAX_BLOCKS:
            chk.err(where + ".blocks", f"{len(blocks)} blocks; at most {C.STORYBOARD_MAX_BLOCKS} per panel")
        clean = [b for b in (_block(chk, b, f"{where}.blocks[{bi}]", W, H, stored)
                             for bi, b in enumerate(blocks[:C.STORYBOARD_MAX_BLOCKS])) if b is not None]
        used_b: set = set()
        for b in clean:
            if b["id"] and not _ID_RE.match(b["id"]):
                b["id"] = ""
            if b["id"] in used_b:
                b["id"] = ""
            if b["id"]:
                used_b.add(b["id"])
        for b in clean:
            if not b["id"]:
                b["id"] = _next_id("b", used_b)
                used_b.add(b["id"])
        groups = {b["id"] for b in clean if b["kind"] == "group"}
        for b in clean:
            if b.get("group") and b["group"] not in groups:
                chk.notes.append(f"{where}: {b['id']}.group {b['group']} is not a group block here; dropped")
                b.pop("group")
        for bi, b in enumerate(clean):
            if b.get("layer") and b["layer"] not in rank:
                chk.errors.append(LY.unknown_layer(f"{where}.blocks[{bi}].layer", b["layer"], names))
                b.pop("layer")
            elif b.get("layer") == C.LAYER_DEFAULT:
                b.pop("layer")
        clean.sort(key=lambda b: rank.get(b.get("layer") or C.LAYER_DEFAULT, 0))
        panel = {"id": pid, "title": _text(p.get("title"), C.STORYBOARD_LABEL_MAX), "duration": _r1(dur),
                 "notes": _para(p.get("notes"), C.STORYBOARD_NOTES_MAX), "blocks": clean}
        if p.get("ref") not in (None, ""):
            panel["ref"] = _text(p["ref"], 300)
        if p.get("scenery") not in (None, ""):
            sc = _scenery(chk, p["scenery"], where + ".scenery")
            if sc is not None:
                panel["scenery"] = sc
        src = _source(chk, p.get("source"), where + ".source")
        if src:
            panel["source"] = src
        doc["panels"].append(panel)
    from src.storyboard import attach as SA
    SA.check(doc, chk.notes)
    if chk.errors:
        raise StoryboardError(chk.errors)
    if len(json.dumps(doc, default=str)) > C.STORYBOARD_MAX_BYTES:
        raise StoryboardError(f"board is over {C.STORYBOARD_MAX_BYTES // 1024} KB as JSON; split it")
    return doc, chk.notes[:20]


def _layers(chk: "_Chk", raw: Any) -> List[Dict[str, Any]]:
    """Board layers [{name, hidden, locked, opacity, blend}] back to front (built-ins need no entry)."""
    from src.gallery.visuals import layering as LY
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        chk.err("layers", '[{"name": "sky"}, {"name": "foreground", "locked": true}] (back to front)')
        return []
    out: List[Dict[str, Any]] = []
    for i, L in enumerate(raw[:C.LAYER_MAX]):
        L = {"name": L} if isinstance(L, str) else L
        if not isinstance(L, dict) or not LY.clean_name(L.get("name")):
            chk.err(f"layers[{i}]", "{name, hidden?, locked?, opacity?, blend?}")
            continue
        name = LY.clean_name(L["name"])
        if any(x["name"] == name for x in out):
            chk.err(f"layers[{i}].name", f"{name!r} is declared twice")
            continue
        row: Dict[str, Any] = {"name": name}
        for k in ("hidden", "locked"):
            if L.get(k) is True:
                row[k] = True
        for k in ("opacity", "blend"):
            if L.get(k) not in (None, ""):
                bad = _layer_look(row, k, L[k])
                if bad:
                    chk.err(f"layers[{i}].{k}", bad.split(": ", 1)[1])
        for k in L:
            if k not in _LAYER_KEYS:
                chk.notes.append(f"layers[{i}].{k} ignored (layer keys: {', '.join(_LAYER_KEYS)})")
        out.append(row)
    if len(raw) > C.LAYER_MAX:
        chk.err("layers", f"{len(raw)} layers; at most {C.LAYER_MAX}")
    return out


def layer_names(doc: Dict[str, Any]) -> List[str]:
    """Every layer of the board back to front (built-ins filled in)."""
    from src.gallery.visuals import layering as LY
    return LY.order([L["name"] for L in doc.get("layers") or []])


def hidden_layers(doc: Dict[str, Any]) -> set:
    return {L["name"] for L in doc.get("layers") or [] if L.get("hidden")}


def layer_of(b: Dict[str, Any]) -> str:
    return b.get("layer") or C.LAYER_DEFAULT


def stack(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Blocks back to front as drawn: by layer (the list keeps them sorted), then z inside the layer (none = 0;
    higher in front), ties in list order. z "ground" is the block's bottom edge in px (lower on screen in
    front), the same number the scene renderer sorts by (convention)."""
    out: List[Dict[str, Any]] = []
    run: List[Tuple[int, Dict[str, Any]]] = []

    def flush():
        out.extend(b for _i, b in sorted(run, key=lambda ib: (zkey(ib[1]), ib[0])))
    cur = None
    for i, b in enumerate(blocks):
        if layer_of(b) != cur:
            flush()
            cur, run = layer_of(b), []
        run.append((i, b))
    flush()
    return out


def zkey(b: Dict[str, Any]) -> float:
    """A block's depth number: its z, 0 without one, its bottom edge (px) for "ground"."""
    z = b.get("z")
    if z == C.VISUAL_Z_GROUND:
        return float(b["y"]) + float(b["h"])
    return 0.0 if z in (None, "") else float(z)


def stacking_line(doc: Dict[str, Any], panel: Dict[str, Any]) -> str:
    """"midground: a, b (z 2), c (z ground)" per layer back to front, when blocks carry z or layers; "" otherwise
    (list order is the stacking order)."""
    blocks = panel.get("blocks") or []
    if not any(b.get("z") not in (None, "") or b.get("layer") for b in blocks):
        return ""
    rows: Dict[str, List[str]] = {}
    for b in stack(blocks):
        rows.setdefault(layer_of(b), []).append(b["id"] + (f" (z {b['z']})" if b.get("z") not in (None, "") else ""))
    return "; ".join(f"{L}: {', '.join(ids)}" for L, ids in rows.items())


def tie_notes(panel: Dict[str, Any]) -> List[str]:
    """Blocks in one layer whose boxes overlap with the same z (or none): list order decides who is in front, so
    say so (capped, like scene results). z "ground" decides itself."""
    out: List[str] = []
    blocks = [b for b in stack(panel.get("blocks") or []) if b.get("z") != C.VISUAL_Z_GROUND
              and b.get("kind") != "note"]
    for i, a in enumerate(blocks):
        for b in blocks[i + 1:]:
            if layer_of(a) != layer_of(b) or zkey(a) != zkey(b):
                continue
            if min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]) > 0.5 and \
                    min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]) > 0.5:
                zs = f"the same z ({zkey(a):g})" if zkey(a) else "no z on either"
                out.append(f"{a['id']} and {b['id']} overlap in {layer_of(a)} with {zs}; list order put {b['id']} "
                           "in front. Give them different z values.")
    if len(out) > C.VISUAL_TIE_MAX_NOTES:
        out = out[:C.VISUAL_TIE_MAX_NOTES] + [f"... {len(out) - C.VISUAL_TIE_MAX_NOTES} more overlapping pairs "
                                              "decided by list order"]
    return out


def _scenery(chk, v: Any, where: str) -> Optional[Any]:
    """A cutout scenery preset name or {preset, grass, flowers, trees, clouds, sun, wind}."""
    if isinstance(v, str) and v.strip().lower() in C.CUTOUT_SCENERY:
        return v.strip().lower()
    if isinstance(v, dict) and str(v.get("preset") or "meadow").strip().lower() in C.CUTOUT_SCENERY:
        return {str(k)[:20]: x for k, x in list(v.items())[:12]
                if isinstance(x, (str, int, float, bool)) or (str(k).strip().lower() == "room" and isinstance(x, dict))}
    chk.err(where, f"a scenery preset ({', '.join(C.CUTOUT_SCENERY)}) or {{preset, grass, flowers, trees, clouds, "
                   "sun, wind}, or {\"room\": \"<set>\"} (an interior, about=rooms)")
    return None


def empty(title: str = "Storyboard", width: Optional[int] = None, height: Optional[int] = None) -> Dict[str, Any]:
    dw, dh = C.STORYBOARD_DEFAULT_SIZE
    doc, _ = validate({"title": title, "width": width or dw, "height": height or dh,
                       "panels": [{"title": "", "blocks": []}]})
    return doc


# ── edit ops ──────────────────────────────────────────────────────────────

def find_panel(doc: Dict[str, Any], ref: Any) -> Tuple[int, Dict[str, Any]]:
    """Panel by id or 1-based number (``#2`` too); StoryboardError naming the panels otherwise."""
    panels = doc.get("panels") or []
    key = str(ref if ref is not None else "").strip().lstrip("#")
    for i, p in enumerate(panels):
        if p["id"] == key:
            return i, p
    if key.isdigit() and 1 <= int(key) <= len(panels):
        return int(key) - 1, panels[int(key) - 1]
    names = ", ".join(f"{i + 1}={p['id']}" for i, p in enumerate(panels)) or "none"
    raise StoryboardError(f"no panel {key or '(none given)'} (panels: {names})")


def _find_block(panel: Dict[str, Any], ref: Any) -> Tuple[int, Dict[str, Any]]:
    key = str(ref or "").strip()
    for i, b in enumerate(panel["blocks"]):
        if b["id"] == key:
            return i, b
    ids = ", ".join(b["id"] for b in panel["blocks"][:30]) or "none"
    raise StoryboardError(f"no block {key or '(none given)'} in panel {panel['id']} (blocks: {ids})")


def z_move(blocks: List[Dict[str, Any]], idx: int, how: str) -> List[Dict[str, Any]]:
    """Copy of ``blocks`` (bottom to top) with block ``idx`` brought to the front / sent to the back / one step,
    inside its layer (validation keeps blocks sorted by layer)."""
    out = list(blocks)
    b = out.pop(idx)
    same = [i for i, x in enumerate(out) if layer_of(x) == layer_of(b)]
    if how == "front":
        out.insert(same[-1] + 1 if same else idx, b)
    elif how == "back":
        out.insert(same[0] if same else idx, b)
    elif how == "forward":
        nxt = [i for i in same if i >= idx]
        out.insert(nxt[0] + 1 if nxt else idx, b)
    elif how == "backward":
        prv = [i for i in same if i < idx]
        out.insert(prv[-1] if prv else idx, b)
    else:
        raise StoryboardError(f"z-order: {' | '.join(C.STORYBOARD_Z_OPS)}")
    return out


def apply_ops(doc: Dict[str, Any], ops: Any) -> Tuple[Dict[str, Any], List[str]]:
    """(validated board after ``ops``, notes). StoryboardError names the failing op (nothing applied)."""
    if isinstance(ops, str):
        try:
            ops = json.loads(ops)
        except ValueError as exc:
            raise StoryboardError(f"ops is not valid JSON ({exc})")
    if isinstance(ops, dict):
        ops = [ops]
    if not isinstance(ops, list) or not ops:
        raise StoryboardError("ops: a list like [{\"op\": \"front\", \"panel\": 1, \"block\": \"b2\"}]")
    if len(ops) > C.STORYBOARD_OPS_MAX:
        raise StoryboardError(f"{len(ops)} ops; at most {C.STORYBOARD_OPS_MAX} per call")
    work = copy.deepcopy(doc)
    if "units" not in work:
        work, _n = validate(work)
    try:
        base = set(validate(copy.deepcopy(work))[1])
    except StoryboardError:
        base = set()
    done: List[str] = []
    said: List[str] = []
    for i, op in enumerate(ops):
        try:
            op_notes: List[str] = []
            done.append(_apply_one(work, op, op_notes))
            work, vnotes = validate(work)
        except StoryboardError as exc:
            raise StoryboardError([f"ops[{i}]: {e}" for e in exc.errors])
        for n in op_notes + [n for n in vnotes if n not in base]:
            if n not in said:
                said.append(n)
        base |= set(vnotes)
    out, _notes = validate(work)
    return out, done + said


OPS = ("add", "edit", "remove", "duplicate", "order", *C.STORYBOARD_Z_OPS, "add_panel", "edit_panel", "remove_panel",
       "move_panel", "duplicate_panel", "edit_board", "layer")
_REL = ("above", "below")


def _relative(panel: Dict[str, Any], block: Dict[str, Any], how: str, ref: Any, layer: Any = None) -> None:
    """Put ``block`` right over / under block ``ref`` (it joins that block's layer)."""
    _ti, tgt = _find_block(panel, ref)
    if tgt is block:
        raise StoryboardError(f"{how}: a block cannot be {how} itself")
    from src.gallery.visuals.layering import clean_name
    if layer not in (None, "") and clean_name(layer) != layer_of(tgt):
        raise StoryboardError(f"{how} {tgt['id']}: it is in layer {layer_of(tgt)!r}, not {layer!r}; drop one")
    zb, zt = depth(block.get("z")), depth(tgt.get("z"))  # Z wins over list order
    if (zb is not None or zt is not None) and C.VISUAL_Z_GROUND not in (zb, zt):
        zb_, zt_ = float(zb or 0), float(zt or 0)
        if (how == "above" and zb_ < zt_) or (how == "below" and zb_ > zt_):
            raise StoryboardError(f"{block.get('id') or 'the block'}: {how} {tgt['id']!r} but z {zb_:g} puts it "
                                  f"{'under' if how == 'above' else 'over'} {tgt['id']!r} (z {zt_:g}); z is the "
                                  "absolute depth in the layer (higher = in front) and wins over list order: drop "
                                  f"the z or the {how}")
    if tgt.get("layer"):
        block["layer"] = tgt["layer"]
    else:
        block.pop("layer", None)
    blocks = panel["blocks"]
    blocks.remove(block)
    at = blocks.index(tgt)
    blocks.insert(at + 1 if how == "above" else at, block)


def _layer_op(doc: Dict[str, Any], op: Dict[str, Any]) -> str:
    """Add / change / move / rename / remove one board layer (all layers declared after)."""
    from src.gallery.visuals.layering import clean_name
    name = clean_name(op.get("name") or op.get("layer"))
    if not name:
        raise StoryboardError('layer: {"op": "layer", "name": "sky", "to"?: 1 (back), "hidden"?, "locked"?, '
                              '"opacity"?: 0-1, "blend"?, "rename"?, "remove"?: true}; layers: '
                              + ", ".join(layer_names(doc)))
    rows = {L["name"]: L for L in doc.get("layers") or []}
    full = [dict(rows.get(n) or {"name": n}) for n in layer_names(doc)]
    names = [L["name"] for L in full]
    said = []
    if name not in names:
        if len(full) >= C.LAYER_MAX + len(C.LAYER_NAMES):
            raise StoryboardError(f"at most {C.LAYER_MAX} layers")
        full.insert(names.index(C.LAYER_DEFAULT) + 1, {"name": name})
        said.append("added")
    row = next(L for L in full if L["name"] == name)
    if op.get("remove") is True:
        if name in C.LAYER_NAMES:
            raise StoryboardError(f"layer {name}: built-in layers stay; hide it instead")
        full.remove(row)
        for p in doc["panels"]:
            for b in p["blocks"]:
                if b.get("layer") == name:
                    b.pop("layer")
        doc["layers"] = full
        return f"layer {name} removed (its blocks are in {C.LAYER_DEFAULT})"
    for k in ("hidden", "locked"):
        if k in op:
            if op[k]:
                row[k] = True
            else:
                row.pop(k, None)
            said.append(f"{k} {bool(op[k])}".lower())
    for k in ("opacity", "blend"):
        if op.get(k) not in (None, ""):
            bad = _layer_look(row, k, op[k])
            if bad:
                raise StoryboardError(f"layer {name}: {bad}")
            said.append(f"{k} {row.get(k, 1 if k == 'opacity' else 'normal')}")
    if op.get("rename") not in (None, ""):
        new = clean_name(op["rename"])
        if name in C.LAYER_NAMES:
            raise StoryboardError(f"layer {name}: built-in names stay; add a new layer and move blocks to it")
        if not new or new in [L["name"] for L in full]:
            raise StoryboardError(f"rename: {op['rename']!r} is empty or taken; layers: {', '.join(names)}")
        row["name"] = new
        for p in doc["panels"]:
            for b in p["blocks"]:
                if b.get("layer") == name:
                    b["layer"] = new
        said.append(f"renamed from {name}")
    if op.get("to") not in (None, ""):
        to = _num(op["to"])
        if to is None:
            raise StoryboardError("layer: to = 1-based position, 1 = the back")
        full.remove(row)
        full.insert(int(min(max(to, 1), len(full) + 1)) - 1, row)
        said.append(f"moved to {full.index(row) + 1}")
    doc["layers"] = full
    return f"layer {row['name']} " + (", ".join(said) or "unchanged") + "; order: " + ", ".join(L["name"] for L in full)


_GEOMETRY = ("x", "y", "w", "h", "anchor", "box", "at", "rotation", "angle", "rotate", "z")


def _edit_box(doc: Dict[str, Any], block: Dict[str, Any], op: Dict[str, Any], notes: List[str]) -> None:
    """An edit's x, y, w, h (shared units; ``anchor`` names which point of the box x, y are, and the point a resize
    keeps when x / y are left out; a character's default is its feet, bottom; on a text block it is also
    where the words sit), box [x, y, w, h], at [x, y(, z)], rotate (aliases), z, origin ("xy" = the point
    this op's anchor names)."""
    from src.gallery.visuals import units as U
    g = {k: op[k] for k in ("x", "y", "w", "h", "anchor") if k in op}
    if isinstance(op.get("box"), (list, tuple)) and len(op["box"]) == 4:
        g.update(zip(("x", "y", "w", "h"), op["box"]))
    if isinstance(op.get("at"), (list, tuple)) and len(op["at"]) in (2, 3):
        g.update(zip(("x", "y"), op["at"][:2]))
        if len(op["at"]) == 3:
            block["z"] = op["at"][2]
    for k in ("rotate", "rotation", "angle"):
        if k in op:
            block["rotate"] = op[k]
    if "z" in op:
        if op["z"] in (None, ""):
            block.pop("z", None)
        else:
            block["z"] = op["z"]
    dflt = "bottom" if block.get("kind") == "character" else C.VISUAL_ANCHOR_DEFAULT
    try:
        word = U.anchor(g.get("anchor"), where="edit.anchor", default=dflt)
    except U.UnitError as exc:
        raise StoryboardError(str(exc))
    if isinstance(op.get("origin"), str) and op["origin"].strip().lower() == "xy":
        block["origin"] = word
    if block.get("kind") == "text" and "anchor" in g:
        if word == C.VISUAL_ANCHOR_DEFAULT:
            block.pop("anchor", None)
        else:
            block["anchor"] = word
    if not g:
        return
    fx, fy = U.anchor_frac(word)
    raw = {"anchor": word, "w": g.get("w", block["w"]), "h": g.get("h", block["h"])}
    raw["x"] = g["x"] if "x" in g else float(block["x"]) + fx * float(block["w"])
    raw["y"] = g["y"] if "y" in g else float(block["y"]) + fy * float(block["h"])
    chk = _Chk()
    box = place(chk, raw, "edit", float(doc["width"]), float(doc["height"]))
    if chk.errors:
        raise StoryboardError(chk.errors)
    notes += chk.notes
    block.update(box)


def _apply_one(doc: Dict[str, Any], op: Any, notes: Optional[List[str]] = None) -> str:
    notes = [] if notes is None else notes
    if not isinstance(op, dict) or not op.get("op"):
        raise StoryboardError('each op is {"op": ..., ...}')
    name = str(op["op"]).strip().lower()
    if name not in OPS:
        import difflib
        hit = difflib.get_close_matches(name, OPS, n=1, cutoff=0.6)
        raise StoryboardError(f"unknown op {name}; ops: {', '.join(OPS)}"
                              + (f" (did you mean {hit[0]}?)" if hit else "")
                              + ". Move or resize a block with edit {panel, block, dx, dy} or {x, y, w, h}")
    panels = doc["panels"]
    if name == "layer":
        return _layer_op(doc, op)
    if name == "edit_board":
        for k in ("title", "width", "height", "scenery", "layers"):
            if op.get(k) not in (None, ""):
                doc[k] = op[k]
        return "board edited"
    if name == "add_panel":
        raw = op.get("panel") if isinstance(op.get("panel"), dict) else {}
        new = {"title": raw.get("title", op.get("title", "")), "duration": raw.get("duration", op.get("duration")),
               "notes": raw.get("notes", op.get("notes", "")), "blocks": raw.get("blocks") or []}
        if len(panels) >= C.STORYBOARD_MAX_PANELS:
            raise StoryboardError(f"at most {C.STORYBOARD_MAX_PANELS} panels")
        at = len(panels)
        if op.get("after") not in (None, ""):
            at = find_panel(doc, op["after"])[0] + 1
        used = {p["id"] for p in panels}
        new["id"] = _next_id("p", used)
        panels.insert(at, new)
        return f"added panel {new['id']} at {at + 1}"
    pi, panel = find_panel(doc, op.get("panel"))
    if name == "edit_panel":
        for k in ("title", "duration", "notes", "scenery"):
            if k in op:
                panel[k] = op[k]
        return f"panel {panel['id']} edited"
    if name == "remove_panel":
        panels.pop(pi)
        return f"panel {panel['id']} removed"
    if name == "move_panel":
        to = _num(op.get("to"))
        if to is None:
            raise StoryboardError("move_panel: to = 1-based position")
        panels.pop(pi)
        at = int(min(max(to, 1), len(panels) + 1)) - 1
        panels.insert(at, panel)
        return f"panel {panel['id']} moved to {at + 1}"
    if name == "duplicate_panel":
        if len(panels) >= C.STORYBOARD_MAX_PANELS:
            raise StoryboardError(f"at most {C.STORYBOARD_MAX_PANELS} panels")
        dup = copy.deepcopy(panel)
        dup["id"] = _next_id("p", {p["id"] for p in panels})
        panels.insert(pi + 1, dup)
        return f"panel {panel['id']} duplicated as {dup['id']}"
    blocks = panel["blocks"]
    if name == "add":
        raw = op.get("block") if isinstance(op.get("block"), dict) else \
            {k: v for k, v in op.items() if k not in ("op", "panel")}
        if len(blocks) >= C.STORYBOARD_MAX_BLOCKS:
            raise StoryboardError(f"at most {C.STORYBOARD_MAX_BLOCKS} blocks per panel")
        new = dict(raw)
        used = {b["id"] for b in blocks}
        if not new.get("id") or new["id"] in used:
            new["id"] = _next_id("b", used)
        rel = [(k, new.pop(k)) for k in _REL if new.get(k) not in (None, "")]
        chk = _Chk()
        new = _block(chk, new, "add", int(doc["width"]), int(doc["height"]))
        if chk.errors:
            raise StoryboardError(chk.errors)
        notes += chk.notes
        blocks.append(new)
        if len(rel) > 1:
            raise StoryboardError("add: above or below, not both")
        if rel:
            _relative(panel, new, rel[0][0], rel[0][1], new.get("layer"))
        return f"added {new['id']} to {panel['id']}"
    if name == "order":
        ids = op.get("blocks")
        if not isinstance(ids, list) or not ids:
            raise StoryboardError("order: blocks = ids bottom to top")
        picked = [_find_block(panel, x) for x in ids]
        slots = sorted(i for i, _b in picked)
        out = list(blocks)
        for slot, (_i, b) in zip(slots, picked):
            out[slot] = b
        if len({id(b) for b in out}) != len(out):
            raise StoryboardError("order: a block is named twice")
        panel["blocks"] = out
        return f"z-order of {panel['id']} set"
    bi, block = _find_block(panel, op.get("block"))
    if name == "edit":
        rel = [k for k in _REL if op.get(k) not in (None, "")]
        if len(rel) > 1:
            raise StoryboardError("edit: above or below, not both")
        from src.gallery.visuals.layering import clean_name
        _edit_box(doc, block, op, notes)
        if "layer" in op and not rel and (clean_name(op["layer"]) or C.LAYER_DEFAULT) != layer_of(block):
            blocks.remove(block)
            blocks.append(block)
        for k, v in op.items():
            if k in ("op", "panel", "block", *_REL):
                continue
            if k == "layer" and v in (None, ""):
                block.pop("layer", None)
                continue
            if k == "style" and isinstance(v, dict):
                if "align" in v:
                    from src.gallery.visuals import units as U
                    raise StoryboardError("style.align: align is not a key: x, y are the anchor point of the text "
                                          "block; " + U.ANCHOR_HELP)
                block["style"] = {**(block.get("style") or {}), **v}
                block["style"] = {sk: sv for sk, sv in block["style"].items() if sv not in (None, "")}
            elif k in ("dx", "dy"):
                axis = "x" if k == "dx" else "y"
                from src.gallery.visuals import units as U
                try:
                    d = U.offset(v, axis, (float(doc["width"]), float(doc["height"])), where=f"edit.{k}")
                except U.UnitError as exc:
                    raise StoryboardError(str(exc))
                note = U.fraction_note(f"edit.{k}", v)
                if note:
                    notes.append(note)
                block[axis] = float(block[axis]) + d
            elif k == "origin" and isinstance(v, str) and v.strip().lower() == "xy":
                continue
            elif k in _GEOMETRY:
                continue
            elif v is None and k in ("link", "group"):
                block.pop(k, None)
            else:
                block[k] = v
        if rel:
            _relative(panel, block, rel[0], op[rel[0]], op.get("layer"))
        return f"{block['id']} edited"
    if name == "remove":
        blocks.pop(bi)
        for b in blocks:
            if b.get("group") == block["id"]:
                b.pop("group")
        return f"{block['id']} removed"
    if name == "duplicate":
        if len(blocks) >= C.STORYBOARD_MAX_BLOCKS:
            raise StoryboardError(f"at most {C.STORYBOARD_MAX_BLOCKS} blocks per panel")
        dup = copy.deepcopy(block)
        dup["id"] = _next_id("b", {b["id"] for b in blocks})
        dup["x"] = float(dup["x"]) + 16
        dup["y"] = float(dup["y"]) + 16
        if str(dup.get("link") or "").startswith("el:"):
            dup.pop("link")
        blocks.insert(bi + 1, dup)
        return f"{block['id']} duplicated as {dup['id']}"
    if name in C.STORYBOARD_Z_OPS:
        panel["blocks"] = z_move(blocks, bi, name)
        return f"{block['id']} {name}"
    raise StoryboardError(f"unknown op {name}")


# ── compact view + change summary ─────────────────────────────────────────

def _box(b: Dict[str, Any]) -> List[float]:
    return [_r1(b["x"]), _r1(b["y"]), _r1(b["w"]), _r1(b["h"])]


def compact_block(b: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"id": b["id"], "kind": b["kind"]}
    if b.get("label"):
        out["label"] = b["label"]
    if b.get("description"):
        out["desc"] = b["description"]
    out["box"] = [int(round(v)) for v in _box(b)]
    if b.get("rotate"):
        out["rotate"] = b["rotate"]
    for k in ("origin", "z"):
        if b.get(k) not in (None, ""):
            out[k] = b[k]
    if b.get("style"):
        out["style"] = b["style"]
    for k in ("layer", "link", "group", "opacity", "motion", "path", "ref", "notes", "guessed", "rig", "pose", "facing",
              "act", "attach"):
        if b.get(k) not in (None, "", {}, False):
            out[k] = b[k]
    return out


def compact(doc: Dict[str, Any], panel: Optional[Dict[str, Any]] = None) -> str:
    """One JSON line per panel (blocks bottom to top) under a head line."""
    panels = [panel] if panel is not None else doc["panels"]
    lines = []
    for p in panels:
        row: Dict[str, Any] = {"panel": p["id"], "n": doc["panels"].index(p) + 1 if p in doc["panels"] else None}
        if p.get("title"):
            row["title"] = p["title"]
        row["dur"] = p["duration"]
        if p.get("notes"):
            row["notes"] = p["notes"]
        if p.get("ref"):
            row["ref"] = p["ref"]
        timed = {b["id"]: list(timing(b, float(p["duration"])).values()) for b in p["blocks"]
                 if b.get("motion") or b.get("path")}
        if timed:
            row["timing"] = timed
        mv = [m for m in moves(doc) if m["to"] == p["id"]]
        if mv:
            row["moves_from_prev"] = [{"block": m["block"], **m["changes"]} for m in mv]
        src = p.get("source") or {}
        if src:
            row["from"] = src.get("label") or src.get("kind")
        row["blocks"] = [compact_block(b) for b in p["blocks"]]
        st = stacking_line(doc, p)
        if st:
            row["stacking_back_to_front"] = st  # Final order per layer (z wins over list order)
        ties = tie_notes(p)
        if ties:
            row["same_z_overlaps"] = ties
        lines.append(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    return "\n".join(lines)


def _name(b: Dict[str, Any]) -> str:
    lab = b.get("label") or b["kind"]
    return f"{b['id']} {b['kind']} {lab!r}" if b.get("label") else f"{b['id']} {b['kind']}"


def summary(old: Optional[Dict[str, Any]], new: Dict[str, Any], *, limit: int = 60) -> List[str]:
    """Change lines from ``old`` to ``new`` (None = everything is new). Geometry within 2 px counts as same."""
    out: List[str] = []
    if old is None:
        for i, p in enumerate(new["panels"]):
            out.append(f"panel {i + 1} {p['id']}{(' ' + repr(p['title'])) if p.get('title') else ''}: "
                       f"{len(p['blocks'])} block(s): " + ", ".join(_name(b) for b in p["blocks"][:12]))
        return out[:limit]
    if old.get("title") != new.get("title"):
        out.append(f"board title -> {new['title']!r}")
    if (old.get("width"), old.get("height")) != (new.get("width"), new.get("height")):
        out.append(f"frame -> {new['width']}x{new['height']}")
    if (old.get("layers") or []) != (new.get("layers") or []):
        out.append("layers -> " + layers_line(new))
    old_p = {p["id"]: p for p in old.get("panels") or []}
    new_p = {p["id"]: p for p in new["panels"]}
    for pid in old_p:
        if pid not in new_p:
            out.append(f"removed panel {pid}{(' ' + repr(old_p[pid]['title'])) if old_p[pid].get('title') else ''}")
    common_old = [p["id"] for p in old.get("panels") or [] if p["id"] in new_p]
    common_new = [p["id"] for p in new["panels"] if p["id"] in old_p]
    if common_old != common_new:
        out.append("panel order -> " + ", ".join(p["id"] for p in new["panels"]))
    for i, p in enumerate(new["panels"]):
        head = f"panel {i + 1} {p['id']}"
        if p["id"] not in old_p:
            out.append(f"added {head}{(' ' + repr(p['title'])) if p.get('title') else ''} with "
                       + (", ".join(f"{_name(b)} at {[int(v) for v in _box(b)]}" for b in p["blocks"][:12]) or "no blocks"))
            continue
        o = old_p[p["id"]]
        for k in ("title", "duration", "notes", "ref"):
            if o.get(k) != p.get(k):
                out.append(f"{head}: {k} -> {p.get(k)!r}")
        ob = {b["id"]: b for b in o["blocks"]}
        nb = {b["id"]: b for b in p["blocks"]}
        for bid, b in ob.items():
            if bid not in nb:
                out.append(f"{head}: removed {_name(b)}")
        for b in p["blocks"]:
            if b["id"] not in ob:
                desc = f" ({b['description']})" if b.get("description") else ""
                out.append(f"{head}: added {_name(b)} at {[int(v) for v in _box(b)]}{desc}")
                continue
            a = ob[b["id"]]
            moved = abs(a["x"] - b["x"]) > 2 or abs(a["y"] - b["y"]) > 2
            sized = abs(a["w"] - b["w"]) > 2 or abs(a["h"] - b["h"]) > 2
            bits = []
            if moved and sized:
                bits.append(f"moved + resized to {[int(v) for v in _box(b)]}")
            elif moved:
                bits.append(f"moved to {[int(b['x']), int(b['y'])]}")
            elif sized:
                bits.append(f"resized to {[int(b['w']), int(b['h'])]}")
            if abs((a.get("rotate") or 0) - (b.get("rotate") or 0)) > 0.5:
                bits.append(f"rotated to {b.get('rotate') or 0}° (clockwise)")
            if a.get("z") != b.get("z") or a.get("origin") != b.get("origin"):
                bits += [f"{k} -> {b.get(k)!r}" if b.get(k) not in (None, "") else f"{k} cleared"
                         for k in ("z", "origin") if a.get(k) != b.get(k)]
            for k in ("label", "description", "kind", "link", "group", "notes", "ref", "layer"):
                if (a.get(k) or "") != (b.get(k) or ""):
                    bits.append(f"{k} -> {b.get(k)!r}" if b.get(k) else f"{k} cleared")
            for k in ("motion", "path", "opacity"):
                if a.get(k) != b.get(k):
                    bits.append(f"{k} -> {json.dumps(b.get(k), ensure_ascii=False)}" if b.get(k) is not None
                                else f"{k} cleared")
            if (a.get("style") or {}) != (b.get("style") or {}):
                bits.append(f"style -> {json.dumps(b.get('style') or {}, ensure_ascii=False)}")
            if a.get("attach") != b.get("attach"):
                at = b.get("attach")
                bits.append(f"attached to {at['to']}" + (f" {at['part']}" if at.get("part") else "") +
                            f" ({json.dumps(at, ensure_ascii=False)})" if at else "detached")
            if bits:
                out.append(f"{head}: {_name(b)} " + "; ".join(bits))
        keep_old = [b["id"] for b in o["blocks"] if b["id"] in nb]
        keep_new = [b["id"] for b in p["blocks"] if b["id"] in ob]
        if keep_old != keep_new:
            out.append(f"{head}: z-order now (bottom -> top) " + ", ".join(b["id"] for b in p["blocks"]))
    if len(out) > limit:
        out = out[:limit] + [f"... {len(out) - limit} more change(s)"]
    return out


def layers_line(doc: Dict[str, Any]) -> str:
    """"background, sky (hidden), mist (opacity 0.5, blend screen), midground, ..." back to front."""
    rows = {L["name"]: L for L in doc.get("layers") or []}

    def marks(L: Dict[str, Any]) -> str:
        got = [k for k in ("hidden", "locked") if L.get(k)] + [f"{k} {L[k]}" for k in ("opacity", "blend") if k in L]
        return f" ({', '.join(got)})" if got else ""
    return ", ".join(n + marks(rows.get(n, {})) for n in layer_names(doc))


def stats(doc: Dict[str, Any]) -> str:
    n = sum(len(p["blocks"]) for p in doc["panels"])
    out = f"{len(doc['panels'])} panel(s), {n} block(s), frame {doc['width']}x{doc['height']}"
    if doc.get("layers") or any(b.get("layer") for p in doc["panels"] for b in p["blocks"]):
        out += f", layers back to front: {layers_line(doc)}"
    return out


def _units_of(raw: Any) -> int:
    from src.gallery.visuals import units as U
    return U.version(raw)


def upgrade(raw: Any) -> Any:
    """A board stored before the shared placement convention (no ``units`` or units 1) as a units-2 board drawing
    the same picture: the old default frame (1280 x 720) written out, block px unchanged, ``rotation`` ->
    ``rotate``, the stored list-index ``z`` dropped (list order kept), text blocks' align start|middle|end
    -> the anchor top_left|top|top_right and y moved so the words (centred on the box before, hanging from
    its top now) stay where they were, seeded source scenes via units.upgrade_scene. Paths, poses, attach,
    placement overrides: px, unchanged. A units-2 board comes back as it is."""
    from src.gallery.visuals import units as U
    if not isinstance(raw, dict) or U.version(raw) >= C.VISUAL_UNITS_VERSION:
        return raw
    out = copy.deepcopy(raw)
    fw, fh = C.VISUAL_FRAME_V1["storyboard"]
    for k, d in (("width", fw), ("height", fh)):
        if out.get(k) in (None, ""):
            out[k] = d
    W, H = _num(out["width"]) or fw, _num(out["height"]) or fh
    for p in out.get("panels") or []:
        if not isinstance(p, dict):
            continue
        for b in p.get("blocks") or []:
            if not isinstance(b, dict):
                continue
            for k in ("rotation", "angle"):
                if k in b:
                    v = b.pop(k)
                    b.setdefault("rotate", v)
            b.pop("z", None)
            st = b.get("style") if isinstance(b.get("style"), dict) else None
            if st and st.get("align") in C.STORYBOARD_ALIGN_V1:
                st["align"] = C.STORYBOARD_ALIGN_V1[st["align"]]
            if kind_of(b.get("kind") or "shape")[0] == "text":
                al = (st or {}).pop("align", "centre")
                b["anchor"] = C.STORYBOARD_ALIGN_ANCHOR.get(al, "top")
                try:
                    from src.storyboard.render import v1_text_shift
                    dy, pdx = v1_text_shift(b, W, H)
                except Exception:  # noqa: BLE001
                    dy, pdx = 0.0, 0.0
                if dy and _num(b.get("y")) is not None:
                    b["y"] = _r1(_num(b["y"]) + dy)
                if (_num(b.get("rotate")) or 0) % 360 and (dy or pdx):
                    b["origin"] = {"anchor": "centre", "dx": _r1(pdx), "dy": _r1(-dy)}
        src = p.get("source")
        if isinstance(src, dict) and isinstance(src.get("scene"), dict):
            src["scene"] = U.upgrade_scene(src["scene"], C.VISUAL_FRAME_V1["scene"])
    out["units"] = C.VISUAL_UNITS_VERSION
    return out
