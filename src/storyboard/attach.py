""""Attach to…" on the storyboard.

A block carries ``attach {to (block id), part (a character's rig part; "" = the block itself), point top |
centre | bottom | joint, follow position | position_rotation | position_rotation_scale, from (panel id, default
the panel it sits on), until (panel id, default the board's end)}``. Every copy of the block (the same id in later
panels) may carry it; equal ones are one event.

Rendering (the visual attach constraint, ``src/gallery/visuals/attach.py``, does the motion):

* character on a character part -> cutout character ``attach`` events (seconds from the panel times);
* plain block on a character part -> an ``elements_front`` group with ``attach`` (its anchor on the part point);
* character on a plain block -> the carrier becomes a one-part box rig character (``carrier_rig``), so it keeps
  its panel keyframes and the character rides its ``body`` part;
* plain block on a plain block -> board level (``follow_plain``): the attached block's box per panel follows the
  target's box (and its motion path), keeping the offset drawn in its first panel.

Anchors: a character's ground point; a plain block's bottom centre on ``top``, its top centre on ``bottom``,
else its centre.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

KEYS = ("to", "part", "point", "follow", "from", "until")
PLAIN_POINTS = tuple(p for p in C.ATTACH_POINTS if p != "joint")
_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_PART = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def clean(raw: Any, where: str, errors: List[str], notes: List[str]) -> Optional[Dict[str, Any]]:
    """The block's attach as stored (shape only; ids are checked against the board by ``check``)."""
    if raw in (None, "", {}, False):
        return None
    if isinstance(raw, str):
        raw = {"to": raw}
    if not isinstance(raw, dict):
        errors.append(f'{where}: {{"to": "<block id>", "part": "hand_r", "point": "centre", "follow": '
                      '"position_rotation", "from": "<panel id>", "until": "<panel id>"}')
        return None
    out: Dict[str, Any] = {}
    for k, v in raw.items():
        if k not in KEYS:
            notes.append(f"{where}.{k} ignored (attach keys: {', '.join(KEYS)})")
    to = str(raw.get("to") or "").strip()
    if not _ID.match(to):
        errors.append(f"{where}.to: the id of the block it rides on")
        return None
    out["to"] = to
    part = str(raw.get("part") or "").strip()
    if part:
        if not _PART.match(part):
            errors.append(f"{where}.part: a rig part id or joint name (hand_r, head, ...)")
        else:
            out["part"] = part
    point = str(raw.get("point") or "").strip().lower().replace("center", "centre")
    if point:
        if point not in C.ATTACH_POINTS:
            errors.append(f"{where}.point: one of {', '.join(C.ATTACH_POINTS)}")
        else:
            out["point"] = point
    fol = raw.get("follow")
    if fol not in (None, ""):
        from src.gallery.visuals.attach import follow_key
        k = follow_key(fol)
        if k is None:
            errors.append(f"{where}.follow: one of {', '.join(C.ATTACH_FOLLOWS)}")
        else:
            out["follow"] = k
    for k in ("from", "until"):
        v = raw.get(k)
        if v not in (None, ""):
            if not _ID.match(str(v).strip()):
                errors.append(f"{where}.{k}: a panel id")
            else:
                out[k] = str(v).strip()
    return out


def check(doc: Dict[str, Any], notes: List[str]) -> None:
    """Drop attaches whose target or panels are gone (a note each); a block never rides on itself."""
    pids = [p["id"] for p in doc.get("panels") or []]
    kinds: Dict[str, str] = {}
    for p in doc.get("panels") or []:
        for b in p.get("blocks") or []:
            kinds.setdefault(b["id"], b.get("kind") or "shape")
    for pi, p in enumerate(doc.get("panels") or []):
        for b in p.get("blocks") or []:
            a = b.get("attach")
            if not a:
                continue
            why = ""
            if a["to"] == b["id"]:
                why = "itself"
            elif a["to"] not in kinds:
                why = f"no block {a['to']} on the board"
            elif kinds[a["to"]] in ("note", "group"):
                why = f"{a['to']} is a {kinds[a['to']]} (not drawn)"
            if why:
                notes.append(f"panels[{pi}] {b['id']}.attach dropped: {why}")
                b.pop("attach")
                continue
            for k in ("from", "until"):
                if a.get(k) and a[k] not in pids:
                    notes.append(f"panels[{pi}] {b['id']}.attach.{k} {a[k]} is no panel; from the panel it sits "
                                 "on" if k == "from" else "until the end")
                    a.pop(k)
            if kinds[a["to"]] != "character" and a.get("part"):
                a.pop("part")


def events(doc: Dict[str, Any], panels: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """{block id: [{to, part, point, follow, i0, i1}]} over ``panels`` (indexes into it, inclusive; ``panels`` may
    be a part of the board), in order; a later event cuts the one before it short."""
    full = {p["id"]: n for n, p in enumerate(doc.get("panels") or [])}
    pos = [full.get(p["id"], n) for n, p in enumerate(panels)]
    out: Dict[str, List[Dict[str, Any]]] = {}
    seen = set()
    for p in doc.get("panels") or panels:
        here = full.get(p["id"], 0)
        for b in p.get("blocks") or []:
            a = b.get("attach")
            if not a:
                continue
            f0 = full.get(a.get("from"), here)
            f1 = full.get(a.get("until"), len(full) - 1)
            got = [n for n, k in enumerate(pos) if f0 <= k <= f1]
            if not got:
                continue
            sig = (b["id"], a["to"], a.get("part") or "", a.get("point") or "", a.get("follow") or "", f1)
            if (sig, f0) in seen or (not a.get("from") and any(s == sig and lo <= here for s, lo in seen)):
                continue
            seen.add((sig, f0))
            out.setdefault(b["id"], []).append({"to": a["to"], "part": a.get("part") or "",
                                                "point": a.get("point") or "", "follow": a.get("follow") or
                                                C.ATTACH_DEFAULT_FOLLOW, "i0": got[0], "i1": got[-1]})
    for evs in out.values():
        evs.sort(key=lambda e: e["i0"])
        for a, b in zip(evs, evs[1:]):
            if b["i0"] <= a["i1"]:
                a["i1"] = b["i0"] - 1
        evs[:] = [e for e in evs if e["i1"] >= e["i0"]]
    return {k: v for k, v in out.items() if v}


def anchor(b: Dict[str, Any], point: str) -> Tuple[float, float]:
    """The attached block's own point that lands on the target point."""
    cx = b["x"] + b["w"] / 2.0
    if b.get("kind") == "character" or point == "top":
        return cx, b["y"] + b["h"]
    if point == "bottom":
        return cx, b["y"]
    return cx, b["y"] + b["h"] / 2.0


def target_point(b: Dict[str, Any], point: str) -> Tuple[float, float]:
    """A plain block's point (top / centre / bottom middle), turned with the block about its pivot (its box
    centre or ``origin``, as it is drawn)."""
    from src.storyboard.render import pivot
    cx, cy = b["x"] + b["w"] / 2.0, b["y"] + b["h"] / 2.0
    dy = {"top": -b["h"] / 2.0, "bottom": b["h"] / 2.0}.get(point, 0.0)
    px, py = pivot(b)
    rx, ry = _turn(cx - px, cy + dy - py, float(b.get("rotate") or 0.0))
    return px + rx, py + ry


def _turn(dx: float, dy: float, deg: float) -> Tuple[float, float]:
    a = math.radians(deg)
    return dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)


def follow_plain(doc: Dict[str, Any], panels: List[Dict[str, Any]], notes: Optional[List[str]] = None
                 ) -> List[Dict[str, Any]]:
    """``panels`` (copies) with plain-on-plain attaches applied: in each panel of an event the attached block
    sits where the target's point now is plus the offset drawn in its first panel (turned / scaled with the
    target per follow), turns with it, and copies the target's motion path (shifted). A target missing from a
    panel ends the event there. Chains resolve in board order of targets (a target attached itself is placed
    first)."""
    evs = events(doc, panels)
    if not evs:
        return panels
    kinds = {b["id"]: b.get("kind") for p in panels for b in p.get("blocks") or []}
    plain = {bid: [e for e in es if kinds.get(e["to"]) != "character" and kinds.get(bid) != "character"]
             for bid, es in evs.items()}
    plain = {k: v for k, v in plain.items() if v}
    if not plain:
        return panels
    out = copy.deepcopy(panels)
    order: List[str] = []

    def visit(bid: str, depth: int = 0) -> None:
        if bid in order or depth > C.ATTACH_MAX_DEPTH:
            return
        for e in plain.get(bid, ()):
            if e["to"] in plain:
                visit(e["to"], depth + 1)
        order.append(bid)
    for bid in plain:
        visit(bid)
    for bid in order:
        for e in plain[bid]:
            first = _find(out[e["i0"]], bid)
            tgt0 = _find(out[e["i0"]], e["to"])
            if first is None or tgt0 is None:
                continue
            point = e["point"] if e["point"] in PLAIN_POINTS else "centre"
            ax, ay = anchor(first, point)
            px, py = target_point(tgt0, point)
            rot0, w0 = float(tgt0.get("rotate") or 0.0), max(1.0, float(tgt0["w"]))
            off = _turn(ax - px, ay - py, -rot0)
            own_rot = float(first.get("rotate") or 0.0) - rot0
            last = first
            turns, scales = e["follow"] != "position", e["follow"] == "position_rotation_scale"
            for j in range(e["i0"], e["i1"] + 1):
                tgt = _find(out[j], e["to"])
                if tgt is None:
                    if notes is not None:
                        notes.append(f"{bid}: {e['to']} is not in panel {j + 1}; let go there")
                    break
                me = _find(out[j], bid)
                if me is None:
                    me = copy.deepcopy(last)
                    me.pop("motion", None)
                    _insert_over(out[j], me, e["to"])
                rot = float(tgt.get("rotate") or 0.0)
                k = float(tgt["w"]) / w0 if scales else 1.0
                ox, oy = _turn(off[0] * k, off[1] * k, rot if turns else 0.0)
                tx, ty = target_point(tgt, point)
                if scales:
                    me["w"], me["h"] = round(first["w"] * k, 1), round(first["h"] * k, 1)
                nax, nay = tx + ox, ty + oy
                cax, cay = anchor(me, point)
                me["x"], me["y"] = round(me["x"] + nax - cax, 1), round(me["y"] + nay - cay, 1)
                if turns:
                    me["rotate"] = round(own_rot + rot, 1)
                pa = tgt.get("path")
                if pa and len(pa.get("points") or []) >= 2:
                    (tcx, tcy), (mcx, mcy) = _centre(tgt), _centre(me)
                    me["path"] = {**pa, "points": [[round(x + mcx - tcx, 1), round(y + mcy - tcy, 1)]
                                                   for x, y in pa["points"]]}
                elif me.get("path"):
                    me.pop("path")
                last = me
    return out


def _centre(b: Dict[str, Any]) -> Tuple[float, float]:
    return b["x"] + b["w"] / 2.0, b["y"] + b["h"] / 2.0


def _find(panel: Dict[str, Any], bid: str) -> Optional[Dict[str, Any]]:
    return next((b for b in panel.get("blocks") or [] if b["id"] == bid), None)


def _insert_over(panel: Dict[str, Any], b: Dict[str, Any], over: str) -> None:
    blocks = panel.setdefault("blocks", [])
    i = next((n for n, x in enumerate(blocks) if x["id"] == over), len(blocks) - 1)
    blocks.insert(i + 1, b)


# ── character boards (cutout) ─────────────────────────────────────────────

def carrier_rig(b: Dict[str, Any]) -> Dict[str, Any]:
    """A plain block that carries a character, as a one-part object rig drawn as its box (ground y = 0 at the
    box bottom, x = 0 at its middle): part ``body``."""
    w, h = max(2.0, float(b["w"])), max(2.0, float(b["h"]))
    colour = (b.get("style") or {}).get("colour") or ("text" if b.get("kind") == "text" else "accent")
    shape: Dict[str, Any] = {"shape": "rect", "x": -w / 2, "y": -h, "w": w, "h": h, "fill": "$body"}
    if (b.get("style") or {}).get("shape") == "ellipse":
        shape = {"shape": "ellipse", "cx": 0, "cy": -h / 2, "rx": w / 2, "ry": h / 2, "fill": "$body"}
    return {"name": str(b.get("label") or b["id"])[:60], "kind": "object", "colours": {"body": colour},
            "parts": [{"id": "body", "joint": [0, -h / 2], "shapes": [shape]}]}


def cutout_event(e: Dict[str, Any], starts: List[float], durs: List[float], last: int,
                 carrier_box: bool = False, element: bool = False) -> Dict[str, Any]:
    """One board event as a cutout / scene attach spec (seconds)."""
    point = e["point"] or ("centre" if element else "top")
    if carrier_box and point == "joint":
        point = "centre"
    out: Dict[str, Any] = {"to": e["to"], "point": point, "follow": e["follow"]}
    if e["part"] and not carrier_box:
        out["part"] = e["part"]
    if e["i0"] > 0:
        out["from"] = round(starts[e["i0"]], 3)
    if e["i1"] < last:
        out["until"] = round(starts[e["i1"]] + durs[e["i1"]], 3)
    return out


def attached_element(els: List[Dict[str, Any]], b: Dict[str, Any], spec: Any) -> Dict[str, Any]:
    """A plain block's elements as one group whose own x, y is the block's anchor (what lands on the point)."""
    first = spec[0] if isinstance(spec, list) else spec
    ax, ay = anchor(b, first.get("point") or "centre")
    inner = {"type": "group", "x": round(-ax, 1), "y": round(-ay, 1), "children": els}
    return {"type": "group", "x": round(ax, 1), "y": round(ay, 1), "children": [inner], "attach": spec}


# ── a seeded panel / a visual's Adjust: attach in the scene itself ────────

_WRAP_KEYS = {"type", "x", "y", "scale", "rotate", "children", "animate", "ease", "along"}


def _inner(el: Dict[str, Any]) -> Dict[str, Any]:
    """The drawn element under the one-child wrapper groups the board adds (move / motion): an id there gets the
    whole chain's transform, its own animation included."""
    while el.get("type") == "group" and not el.get("id") and set(el) <= _WRAP_KEYS \
            and isinstance(el.get("children"), list) and len(el["children"]) == 1 and isinstance(el["children"][0], dict):
        el = el["children"][0]
    return el


def _ref_time(scene: Dict[str, Any]) -> float:
    """The time the board's boxes were measured at (seed.element_geometry's built frame)."""
    try:
        from src.gallery.visuals import scene as S
        from src.storyboard.seed import _clean_scene
        d = S.validate(_clean_scene(scene))
    except Exception:  # noqa: BLE001
        return 0.0
    if d.get("poster") is not None:
        return float(d["poster"])
    return float(d["duration"] or 0.0) * 0.6 if d["frames"] > 1 else 0.0


def attach_scene(scene: Dict[str, Any], pairs: List[Dict[str, Any]], notes: Optional[List[str]] = None
                 ) -> Dict[str, Any]:
    """``scene`` with riders attached to their targets by the scene's own attach (``scene._attach_m``), so a rider
    follows everything that moves its target: the render's own animation, the board's move and motion. ``pairs``
    = [{rider (element index), target (index), point, follow, box (rider's box in scene px)}]. The rider keeps the
    place it has at the measured time (its anchor's offset in the target's frame then). Unchanged (+ a note)
    when the result does not validate."""
    if not pairs:
        return scene
    from src.gallery.visuals import scene as S
    out = copy.deepcopy(scene)
    els = out.get("elements") or []
    used = set()

    def ids(n):
        if isinstance(n, dict):
            if n.get("id"):
                used.add(str(n["id"]))
            for c in n.get("children") or []:
                ids(c)
    for e in els:
        ids(e)
    tid: Dict[int, str] = {}
    for p in pairs:
        i = p["target"]
        if i in tid or not 0 <= i < len(els):
            continue
        inner = _inner(els[i])
        if not inner.get("id"):
            n = 1
            while f"att-{i}-{n}" in used:
                n += 1
            inner["id"] = f"att-{i}-{n}"
            used.add(inner["id"])
        tid[i] = str(inner["id"])
    t = _ref_time(out)
    wraps: Dict[int, Dict[str, Any]] = {}
    for p in pairs:
        i, j = p["rider"], p["target"]
        if j not in tid or not 0 <= i < len(els) or i == j:
            continue
        try:
            a, b, c, d, e, f = S.world_transform(out, tid[j], t)
        except Exception:  # noqa: BLE001
            continue
        det = a * d - b * c
        if abs(det) < 1e-9:
            continue
        x, y, w, h = p["box"]
        ax, ay = anchor({"x": x, "y": y, "w": w, "h": h}, p.get("point") or "centre")
        X, Y = ax - e, ay - f
        at = [round((d * X - c * Y) / det, 2), round((-b * X + a * Y) / det, 2)]
        inner = {"type": "group", "x": round(-ax, 1), "y": round(-ay, 1), "children": [els[i]]}
        wraps[i] = {"type": "group", "x": round(ax, 1), "y": round(ay, 1), "children": [inner],
                    "attach": {"to": tid[j], "at": at, "follow": p.get("follow") or C.ATTACH_DEFAULT_FOLLOW}}
    if not wraps:
        return scene
    out["elements"] = [wraps.get(i, e) for i, e in enumerate(els)]
    try:
        from src.storyboard.seed import _clean_scene
        S.validate(_clean_scene(out))
    except Exception as exc:  # noqa: BLE001
        if notes is not None:
            notes.append(f"attach not applied ({str(exc)[:160]})")
        return scene
    return out
