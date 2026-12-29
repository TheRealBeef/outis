"""Builder tools for room sets (scripts/dev/assets/asset_tool.py room-check / room-sheet / room-prompt /
room-save): check a set in every style without a cast, render its review sheet (the set light + dark, the
empty shell, a person walking through it), fill the set prompt (Manual/Agent/Guides/Making interiors)."""
from __future__ import annotations

import io
import json
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C
from src.gallery.visuals import interiors as IN
from src.gallery.visuals.words import snake as _snake

GUIDE_PAGE = "Making interiors"


def _stage(W: int = 1280, H: int = 720):
    from src.gallery.visuals.cutout import Stage
    st = Stage(W, H, H * C.INTERIOR_GROUND)
    st.perspective = C.INTERIOR_PERSPECTIVE_DEFAULT
    return st


def check(raw: Any, styles: Sequence[str] = C.ASSET_STYLES) -> Tuple[Dict[str, Any], List[str]]:
    """(room, problems) of a set (a file's dict, or a set id) in every style: its data, each slot item's pack in
    each style and its items row, placement (planes, walls, ceiling, neighbours), what the frame shows of each
    item, doors against a INTERIOR_REFERENCE_PERSON_CM person, building links."""
    from src.gallery.visuals.cutout import Lib, _V
    stage = _stage()
    sid = raw if isinstance(raw, str) else ""
    data = IN.load_set(raw) if isinstance(raw, str) else raw
    if data is None:
        return IN._empty(), [f"no set {raw!r} in {C.INTERIOR_SETS_DIR}; sets: {', '.join(IN.set_ids()) or 'none'}"]
    room, errs = IN.clean_set(data, f"set {sid or (data or {}).get('id') or '?'}")
    if sid and room["id"] and room["id"] != _snake(sid):
        errs.append(f"set {sid}: id {room['id']!r} is not its file name ({sid}.json)")
    if errs:
        return room, errs
    out: List[str] = []
    for style in styles:
        v = _V()
        rp = IN.plan_room(v, room, stage, Lib(None), {}, style, where=f"{style}")
        out += [e if e.startswith(style) else f"{style}: {e}" for e in v.errors]
        if rp is not None:
            out += [f"{style}: {n}" for n in IN.through_notes(rp.placed, C.INTERIOR_REFERENCE_PERSON_CM,
                                                                f"a {C.INTERIOR_REFERENCE_PERSON_CM:g} cm person")]
            out += [f"{style}: {n}" for n in IN.sight_issues(rp.box, rp.placed, stage.W, stage.H)]
    out += IN.link_errors()
    return room, list(dict.fromkeys(out))


def missing_items(room: Dict[str, Any], styles: Sequence[str] = C.ASSET_STYLES) -> Dict[str, List[str]]:
    """{item: [styles with no pack]} over a set's slots (what a builder still has to make)."""
    from src.gallery.visuals import assets as AS
    out: Dict[str, List[str]] = {}
    for e in room["slots"].values():
        have = set(AS.styles_of(e["item"]))
        lack = [s for s in styles if s not in have]
        if lack:
            out.setdefault(e["item"], lack)
    return out


def _spec(room_raw: Any, style: str, theme: str, still: float, W: int, H: int,
          path: Optional[List[List[float]]] = None) -> Dict[str, Any]:
    """A cutout call of the room with one person: standing at the ground line's centre, or walking ``path``."""
    spec = {"recipe": "cutout", "still": still, "width": W, "height": H, "style": style, "captions": False,
            "camera": False, "scenery": {"room": room_raw}, "end_hold": 0.5,
            "characters": [{"id": "walker", "rig": "person", "at": "centre"}], "beats": []}
    if path:
        spec["characters"][0]["at"] = path[0]
        spec["fit"] = 4
        spec["beats"] = [{"who": "walker", "do": "walk", "path": path}]
    return spec


def walk_path(rp: Any) -> List[List[float]]:
    """A path through the room in screen px: up the widest free lane of the floor (in front of the front row to
    behind the middle row), then across behind the middle row: the person passes in front of and behind the
    furniture by where it stands."""
    b = rp.box
    W2 = b.Wm / 2
    mid = [p for p in rp.placed if p.place == "floor" and p.slot.startswith("floor_middle_")]
    edges = sorted([(-W2, -W2)] + [(p.x - p.w / 2, p.x + p.w / 2) for p in mid] + [(W2, W2)])
    best, lane = -1.0, 0.0
    reach = -W2
    for a, c in edges:
        if a - reach > best:
            best, lane = a - reach, (a + reach) / 2
        reach = max(reach, c)
    back = [p for p in rp.placed if p.place == "floor" and p.slot.startswith("floor_back_")]
    d_mid = max([p.d + p.dep / 2 for p in mid] or [b.D * C.INTERIOR_MIDDLE_ROW])
    d_back = min([p.d - p.dep / 2 for p in back] or [b.D])
    d_end = (d_mid + d_back) / 2
    d0 = max(b.front() + 0.35, -C.INTERIOR_FRONT_ROW_M - 0.5)
    across = -0.3 * W2 if lane > 0 else 0.3 * W2
    pts = [b.pt(lane, 0.0, d0), b.pt(lane, 0.0, d_end), b.pt(across, 0.0, d_end)]
    return [[round(x, 1), round(y, 1)] for x, y in pts]


def sheet(raw: Any, out: str, styles: Sequence[str] = C.ASSET_STYLES, W: int = 640, H: int = 360
          ) -> Tuple[str, List[str]]:
    """The set's review sheet (PNG at ``out``): per style a row of the set (light) with a person walking through it
    at three moments, the set on the dark theme, and the empty shell. -> (path, notes and errors per style)."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import render
    from src.gallery.visuals.asset_sheet import _font
    from src.gallery.visuals.schema import VisualError
    room_raw = raw if isinstance(raw, (str, dict)) else str(raw)
    if isinstance(room_raw, dict):
        room_raw = {k: room_raw[k] for k in ("size", "walls", "floor", "ceiling", "slots") if k in room_raw}
    room, _e = IN.clean_call(room_raw)
    empty = {"set": room_raw, "slots": {k: None for k in room["slots"]}} if isinstance(room_raw, str) else {
        **room_raw, "slots": {k: None for k in room["slots"]}}
    cols = [("walk 0 s", room_raw, "light", 0.0, True), ("walk 2 s", room_raw, "light", 2.0, True),
            ("walk 3.6 s", room_raw, "light", 3.6, True), ("dark theme, 2 s", room_raw, "dark", 2.0, True),
            ("empty shell, a person", empty, "light", 0.0, False)]
    pad, head = 8, 22
    sheet_im = Image.new("RGB", (pad + len(cols) * (W + pad), pad + len(styles) * (H + head + pad)), "#f4f1ea")
    draw = ImageDraw.Draw(sheet_im)
    font = _font(14)
    notes: List[str] = []
    for j, style in enumerate(styles):
        y = pad + j * (H + head + pad)
        path = None
        try:
            with IN.collecting() as got:
                render("recipe", _spec(room_raw, style, "light", 0.0, W, H), fmt="png", scale=1.0)
            path = walk_path(got[-1]) if got else None
        except VisualError:
            path = None
        for i, (label, rr, theme, t, walker) in enumerate(cols):
            x = pad + i * (W + pad)
            draw.text((x, y + 2), f"{style}: {label}", fill="#333333", font=font)
            try:
                v = render("recipe", _spec(rr, style, theme, t, W, H, path if walker else None), fmt="png",
                           scale=1.0, theme=theme)
                im = Image.open(io.BytesIO(v.png)).convert("RGB")
                if i == 1:
                    notes += [f"{style}: {n}" for n in (getattr(v, "notes", None) or []) if n.startswith("room")]
            except VisualError as exc:
                im = Image.new("RGB", (W, H), "#ffdddd")
                ImageDraw.Draw(im).text((10, 10), str(exc)[:400], fill="#880000", font=font)
                if i in (0, len(cols) - 1):
                    notes.append(f"{style} {label}: {exc}")
            sheet_im.paste(im.resize((W, H)), (x, y + head))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    sheet_im.save(out)
    return out, list(dict.fromkeys(notes))


def save(raw: Dict[str, Any], force: bool = False) -> Tuple[Optional[str], List[str]]:
    """Validate a set dict (every style) and write INTERIOR_SETS_DIR/<id>.json; refused with problems unless force."""
    room, found = check(raw)
    if not room.get("id"):
        return None, found or ["the set has no id"]
    if found and not force:
        return None, found
    os.makedirs(C.INTERIOR_SETS_DIR, exist_ok=True)
    path = os.path.join(C.INTERIOR_SETS_DIR, f"{room['id']}.json")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(raw, indent=1, ensure_ascii=False) + "\n")
    return path, found


# ── the set prompt ────────────────────────────────────────────────────────

def prompt_template() -> str:
    path = os.path.join(C.MANUAL_SOURCE_DIR, C.MANUAL_AGENT_FOLDER, C.MANUAL_AGENT_GUIDES_FOLDER, GUIDE_PAGE + ".md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"^## Prompt\s*\n.*?^```text\n(.*?)^```", text, re.S | re.M)
    if not m:
        raise ValueError(f"{GUIDE_PAGE}: no ## Prompt section with a ```text block")
    return m.group(1)


def _fixtures() -> str:
    """Pack items with an items-row room use (fixtures) and their places."""
    from src.gallery.visuals import assets as AS
    rows = []
    for iid, row in sorted(AS.item_rows().items()):
        r = row.get("room")
        if isinstance(r, dict) and r.get("place"):
            got = AS.styles_of(iid)
            rows.append(f"{iid} ({r['place']}" + (f", mount_cm {r['mount_cm']:g}" if isinstance(
                r.get("mount_cm"), (int, float)) else "") + (", walk-through" if r.get("through") else "")
                + ("" if len(got) == len(C.ASSET_STYLES) else f"; packs: {', '.join(got) or 'none'}") + ")")
    return ", ".join(rows) or "none yet"


def prompt(set_id: str, about: str = "", building: str = "") -> str:
    """The set prompt filled for one set (new or existing)."""
    from src.gallery.visuals import asset_styles as ST
    sid = _snake(set_id)
    have = IN.load_set(sid)
    room, _e = IN.clean_set(have, sid) if have else (None, [])
    missing = missing_items(room) if room else {}
    style_rooms = "\n".join(f"- {s}: {((ST.load(s) or {}).get('room') or {}).get('rule', '')}"
                            for s in C.ASSET_STYLES)
    with open(os.path.join(C.INTERIOR_SETS_DIR, "kitchen.json"), encoding="utf-8") as fh:
        example = fh.read().strip()
    fill = {
        "set": sid, "about": about or (room or {}).get("about") or "(say what the room holds)",
        "building": building or ", ".join(b for b, ss in IN.buildings().items() if sid in ss) or "(none named)",
        "slots": ", ".join(C.INTERIOR_SLOTS),
        "places": "; ".join(f"{k}: {v}" for k, v in C.INTERIOR_PLACES.items()),
        "materials": "walls " + " | ".join(C.INTERIOR_WALL_MATERIALS) + "; floor " + " | ".join(C.INTERIOR_FLOOR_MATERIALS)
                     + "; colours " + " | ".join(C.ASSET_COLOUR_WORDS) + " or #rrggbb",
        "size": "a room kind's real size (" + ", ".join(
            f"{k} {w:g} x {h:g} x {d:g}" for k, (w, h, d) in C.INTERIOR_SIZE_PRESETS.items()) + "; width x height x "
            "depth behind the cast's ground line, about 1.5 m more floor shows in front) or width, height, depth ("
            + ", ".join(f"{k} {a:g}-{b:g}" for k, (a, b) in C.INTERIOR_SIZE_RANGE.items()) + ")",
        "style_rooms": style_rooms, "fixtures": _fixtures(),
        "state": ("existing set; items still missing packs: " + "; ".join(
            f"{i} ({', '.join(s)})" for i, s in missing.items())) if have and missing else
        ("existing set, every item drawn: check and improve it" if have else "new set"),
        "example": example, "rows": C.INTERIOR_FRONT_ROW_M,
    }
    return prompt_template().format(**fill)
