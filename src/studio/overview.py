"""Everything about one Animation library item, for the item window (``static/js/gallery/itemOverview.js``) and
the ``studio`` chat chip.

- ``overview(owner, ref)``: header (name, kind, style / pack, source, tags, folder, collections, pack on / off),
  preview choices (views, states, expressions, variants, colour slots, motion params, rigs to try a clip /
  expression on), the motions that suit it, settings (rig colours / variants; scalar fields of other vault kinds),
  how it is drawn (parts tree, joints, pivots, z order, drawings, views, states, face parts, style sheet rules,
  size, ground, builder file, version history), L1 call examples and the raw JSON.
- ``render(owner, ref, settings)``: the live preview of the item with those settings (cutout engine; animated
  WebP with a motion, else a still PNG; other kinds: their library preview), cached per settings in the preview
  cache (``previews._cached``).
- ``checks(owner, ref)``: the self-check list (pack / saved rigs: ``asset_sheet.issues``; motions: validation +
  seam notes).
- ``apply(owner, ref, ...)``: save the changed settings as a new version (own items) or as your own copy.
- ``chip(owner, ref, settings)`` / ``ref_text(owner, ref_id)``: the composer chip (context ref kind ``studio``)
  and what the agent reads for it: the item, the chosen settings and the visual-tool call that uses exactly this.
"""
from __future__ import annotations

import copy
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_WORD = re.compile(r"^[A-Za-z0-9_ ./@:-]{1,80}$")
_SETTING_KEYS = ("view", "state", "expression", "motion", "on", "style", "colours", "variant", "params", "person",
                 "bones", "facing", "fields")
_LEAF_SKIP = {"name", "channels", "by_kind", "by_plan", "views", "states", "variants", "asset", "map",
              "root", "contacts", "follow", "advance", "slots", "spec", "layout", "placement", "frames"}


class OverviewError(ValueError):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def _SL():
    from src.studio import library as SL
    return SL


# ── settings ──────────────────────────────────────────────────────────────

def clean_settings(raw: Any) -> Dict[str, Any]:
    """The preview / chip settings, cleaned: words for view / state / expression / motion / on / style / facing,
    {slot: #hex} colours, {param: word} variant, {name: number} motion params, {path: scalar} fields, flags."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except ValueError:
            raise OverviewError("settings: a JSON object.")
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    for k in ("view", "state", "expression", "motion", "on", "style", "facing"):
        v = raw.get(k)
        if isinstance(v, str) and v.strip() and _WORD.match(v.strip()):
            out[k] = v.strip()
    cols = raw.get("colours") if isinstance(raw.get("colours"), dict) else {}
    cols = {str(s)[:40]: str(c) for s, c in list(cols.items())[:C.STUDIO_OVERVIEW_MAX_FIELDS]
            if isinstance(c, str) and _HEX.match(c)}
    if cols:
        out["colours"] = cols
    var = raw.get("variant") if isinstance(raw.get("variant"), dict) else {}
    var = {str(p)[:40]: str(v)[:40] for p, v in list(var.items())[:12] if isinstance(v, str) and v.strip()}
    if var:
        out["variant"] = var
    params = raw.get("params") if isinstance(raw.get("params"), dict) else {}
    clean_p = {}
    for p, v in params.items():
        lim = C.CUTOUT_MOTION_PARAMS.get(str(p))
        if lim and isinstance(v, (int, float)) and not isinstance(v, bool):
            clean_p[str(p)] = round(max(lim[1], min(lim[2], float(v))), 3)
    if clean_p:
        out["params"] = clean_p
    fields = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
    fields = {str(k)[:80]: v for k, v in list(fields.items())[:C.STUDIO_OVERVIEW_MAX_FIELDS]
              if isinstance(v, (str, int, float, bool)) and not (isinstance(v, str) and len(v) > 400)}
    if fields:
        out["fields"] = fields
    for k in ("person", "bones"):
        if raw.get(k) is True:
            out[k] = True
    return out


def _sig(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


# ── item data ─────────────────────────────────────────────────────────────

def _rig_name(p: Dict[str, Any]) -> str:
    """The name a cutout character's ``rig`` takes: ``style/item`` for a pack item, the saved name otherwise."""
    return p["name"]


def _resolved_rig(owner: Optional[str], name: str) -> Optional[Dict[str, Any]]:
    from src.storyboard.rig_pose import _rig_of
    return _rig_of(name, owner)


def _style_of(owner: Optional[str], row: Dict[str, Any], settings: Dict[str, Any]) -> str:
    from src.studio.previews import _style
    return _style(settings.get("style") or row.get("style") or "", owner)


def _pack_rows(owner: Optional[str]) -> List[Dict[str, Any]]:
    from src.gallery import asset_packs as AP
    from src.gallery.visuals import assets as AS
    off = AP.state(owner)
    return [a for a in AS.rows() if AS.is_on(a["style"], a["id"], off)]


def _rig_choice(a: Dict[str, Any]) -> Dict[str, str]:
    return {"rig": f"{a['style']}/{a['id']}", "label": f"{a['name']} ({C.ASSET_STYLE_LABELS.get(a['style'], a['style'])})",
            "template": a.get("template") or ""}


def _spread(rows: List[Dict[str, Any]], style: str) -> List[Dict[str, Any]]:
    refs = set(C.STUDIO_PREVIEW_REF_RIGS.values()) | set(C.STUDIO_PREVIEW_CLIP_RIGS.values())
    seen: Dict[Tuple[str, str, str], int] = {}
    rank: Dict[int, int] = {}
    for a in sorted(rows, key=lambda a: a["name"]):
        key = (a["style"], a.get("template") or "", a.get("subgroup") or "")
        rank[id(a)] = seen.get(key, 0)
        seen[key] = rank[id(a)] + 1
    return sorted(rows, key=lambda a: (a["style"] != style, a["style"], a["id"] not in refs, rank[id(a)], a["name"]))


def _rigs_for_clip(owner: Optional[str], data: Dict[str, Any], style: str) -> List[Dict[str, str]]:
    """Library rigs (the asked style first) and saved rigs a clip can play on."""
    from src.gallery import visual_library as VL
    want = [str(k) for k in (data.get("for") or []) if isinstance(k, str)]
    ok = set(want) if want else {"biped", "quadruped", "bird"}
    rows = _spread([a for a in _pack_rows(owner) if (a.get("template") or "") in ok], style)
    out = [_rig_choice(a) for a in rows[:C.STUDIO_OVERVIEW_MAX_RIGS]]
    for it in VL.list_items(owner, "rig")[:C.STUDIO_OVERVIEW_MAX_RIGS]:
        out.append({"rig": it["name"], "label": f"{it['name']} (yours)", "template": ""})
    return out


def _face_rigs(owner: Optional[str], style: str) -> List[Dict[str, str]]:
    rows = [a for a in _pack_rows(owner) if (a.get("template") or "") in ("biped", "quadruped", "bird")]
    rows.sort(key=lambda a: (a["style"] != style, a["id"] != C.STUDIO_PREVIEW_FACE_RIG, a["style"], a["name"]))
    return [_rig_choice(a) for a in rows[:C.STUDIO_OVERVIEW_MAX_RIGS]]


def _default_rig(owner: Optional[str], kind: str, name: str, data: Dict[str, Any], style: str) -> str:
    if kind == "motion":
        from src.studio.previews import _clip_rig
        return _clip_rig(name, data, style)
    from src.gallery.visuals import assets as AS
    row = AS.find(C.STUDIO_PREVIEW_FACE_RIG, style)
    return f"{row['style']}/{row['id']}" if row else f"{style}/{C.STUDIO_PREVIEW_FACE_RIG}"


def _motion_data(owner: Optional[str], p: Dict[str, Any]) -> Dict[str, Any]:
    from src.studio.previews import _motion_data as md
    try:
        return md(owner, p["name"], p["builtin"])
    except LookupError as exc:
        raise OverviewError(str(exc), 404)


def _label(name: str) -> str:
    return name.replace("_", " ").capitalize()


def _expressions(owner: Optional[str]) -> List[Dict[str, str]]:
    from src.gallery import visual_library as VL
    out = [{"name": n, "label": _label(n)} for n in C.FACE_EXPRESSIONS]
    out += [{"name": it["name"], "label": f"{it['name']} (yours)"} for it in VL.list_items(owner, "expression")]
    return out


# ── how it is drawn ───────────────────────────────────────────────────────

def _parts_tree(rig: Dict[str, Any]) -> List[Dict[str, Any]]:
    by_parent: Dict[str, List[Dict[str, Any]]] = {}
    for p in rig["parts"]:
        by_parent.setdefault(p.get("parent") or "", []).append(p)
    out: List[Dict[str, Any]] = []

    def walk(parent: str, depth: int) -> None:
        for p in by_parent.get(parent, []):
            drawings = ["plain"] + [s for s in (p.get("swaps") or {}) if s != "plain"]
            shapes = len((p.get("drawing") or {}).get("shapes") or []) if isinstance(p.get("drawing"), dict) else 0
            out.append({"id": p["id"], "parent": p.get("parent") or "", "depth": depth, "std": p.get("std") or "",
                        "z": p.get("z", 0), "joint": [round(float(x), 1) for x in (p.get("joint") or [0, 0])[:2]],
                        "rest": round(float(p.get("rest") or 0.0), 1), "lag": p.get("lag") or 0,
                        "drawings": drawings, "shapes": shapes, "emit": bool(p.get("emit"))})
            if depth < 30:
                walk(p["id"], depth + 1)
    walk("", 0)
    seen = {r["id"] for r in out}
    for p in rig["parts"]:
        if p["id"] not in seen:
            out.append({"id": p["id"], "parent": p.get("parent") or "", "depth": 0, "std": p.get("std") or "",
                        "z": p.get("z", 0), "joint": list(p.get("joint") or [0, 0])[:2], "rest": 0, "lag": 0,
                        "drawings": ["plain"], "shapes": 0, "emit": False})
    return out


def _pose_sets(raw: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    """Views / states of the source file: {name, parts: ["part: swap front, z 3, pivot (x, y)"]}."""
    out = []
    for name, sets in (raw.get(key) or {}).items():
        if not isinstance(sets, dict):
            continue
        rows = []
        for pid, props in sets.items():
            if not isinstance(props, dict):
                continue
            bits = []
            for k, v in props.items():
                if k == "swap":
                    bits.append(f"drawing {v}")
                elif k in ("joint_x", "joint_y"):
                    continue
                else:
                    bits.append(f"{k} {v:g}" if isinstance(v, (int, float)) else f"{k} {v}")
            if "joint_x" in props or "joint_y" in props:
                bits.append(f"pivot ({props.get('joint_x', '-')}, {props.get('joint_y', '-')})")
            rows.append(f"{pid}: {', '.join(bits)}" if bits else pid)
        out.append({"name": name, "parts": rows})
    return out


def _builder_file(item_id: str) -> str:
    rel = f"scripts/dev/assets/items/{item_id}.py"
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return rel if os.path.isfile(os.path.join(root, rel)) else ""


def _history(owner: Optional[str], page_id: str) -> List[Dict[str, Any]]:
    if not page_id:
        return []
    try:
        from src.vault import history as VH
        rows = VH.history(owner, page_id, limit=C.STUDIO_OVERVIEW_MAX_HISTORY).get("versions") or []
    except Exception:  # noqa: BLE001
        return []
    return [{"v": r["v"], "ts": r["ts"], "author": r.get("author") or "", "op": r.get("op") or "",
             "current": bool(r.get("current"))} for r in rows]


def _rig_drawn(owner: Optional[str], p: Dict[str, Any], row: Dict[str, Any], rig: Dict[str, Any],
               raw: Dict[str, Any]) -> Dict[str, Any]:
    from src.gallery.visuals import asset_styles as ST
    from src.gallery.visuals import face_rig as FR
    meta = rig.get("asset") or {}
    by_id = {x["id"]: x for x in rig["parts"]}
    faces = []
    for slot, parts in FR.face_parts(rig).items():
        for fp in parts:
            faces.append({"slot": slot, "part": fp["id"],
                          "drawings": ["plain"] + [s for s in (by_id.get(fp["id"], {}).get("swaps") or {})
                                                   if s != "plain"]})
    style = meta.get("style") or ""
    sheet = ST.load(style) if style else None
    rules = ""
    if sheet:
        try:
            rules = ST.sheet_text(sheet, meta.get("kind"))
        except Exception:  # noqa: BLE001
            rules = ""
    size = meta.get("size_cm")
    out = {
        "template": meta.get("template") or rig.get("kind") or "", "asset_kind": meta.get("kind") or "",
        "plan": meta.get("plan") or "", "drawn": meta.get("drawn") or "side", "unit": rig.get("unit"),
        "size_cm": size if isinstance(size, dict) else ({"h": size} if size else None),
        "ground": meta.get("ground"), "shadow": rig.get("shadow", meta.get("shadow")),
        "line": raw.get("line") or rig.get("line"), "merge_outline": raw.get("merge_outline") or [],
        "colours": rig.get("colours") or {}, "parts": _parts_tree(rig),
        "views": _pose_sets(raw, "views"), "states": _pose_sets(raw, "states"),
        "variants": {k: list(v) for k, v in (raw.get("variants") or {}).items() if isinstance(v, dict)},
        "face": faces, "style_rules": rules, "base": raw.get("base") or "",
    }
    if p["builtin"]:
        out["file"] = f"resources/assets/{meta.get('style')}/{meta.get('group')}/{meta.get('id')}.json"
        out["builder"] = _builder_file(str(meta.get("id") or ""))
    return out


def _motion_drawn(data: Dict[str, Any]) -> Dict[str, Any]:
    def rows(chans: Any, where: str) -> List[Dict[str, Any]]:
        return [{"joint": j, "where": where, "props": {k: (len(v) if isinstance(v, list) else "formula")
                                                      for k, v in props.items()}}
                for j, props in (chans or {}).items() if isinstance(props, dict)]
    joints = rows(data.get("channels"), "")
    for k, chans in (data.get("by_kind") or {}).items():
        joints += rows(chans, f"for {k}")
    for k, e in (data.get("by_plan") or {}).items():
        if isinstance(e, dict):
            joints += rows(e.get("channels"), f"{k} gait")
    return {"clip_kind": data.get("kind") or "cycle", "length": data.get("length"), "travel": data.get("travel"),
            "additive": bool(data.get("additive")), "for": data.get("for") or [], "blend": data.get("blend"),
            "joints": joints, "by_kind": sorted((data.get("by_kind") or {})),
            "by_plan": sorted((data.get("by_plan") or {})), "own_params": data.get("params") or {},
            "contacts": data.get("contacts") or {}}


def _leaves(data: Any, prefix: str = "", depth: int = 0) -> List[Dict[str, Any]]:
    """Editable scalar fields of an item's JSON (colours as colour pickers)."""
    out: List[Dict[str, Any]] = []
    if not isinstance(data, dict) or depth > 2:
        return out
    for k, v in data.items():
        if (not prefix and k in _LEAF_SKIP) or k.startswith("_"):
            continue
        path = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, bool):
            out.append({"path": path, "type": "bool", "value": v})
        elif isinstance(v, (int, float)):
            out.append({"path": path, "type": "number", "value": v})
        elif isinstance(v, str):
            if _HEX.match(v):
                out.append({"path": path, "type": "colour", "value": v})
            elif len(v) <= 400:
                out.append({"path": path, "type": "text", "value": v})
        elif isinstance(v, dict):
            out += _leaves(v, path, depth + 1)
        if len(out) >= C.STUDIO_OVERVIEW_MAX_FIELDS:
            break
    return out[:C.STUDIO_OVERVIEW_MAX_FIELDS]


def _set_path(obj: Dict[str, Any], path: str, value: Any) -> bool:
    parts = path.split(".")
    cur = obj
    for p in parts[:-1]:
        if not isinstance(cur.get(p), dict):
            return False
        cur = cur[p]
    if parts[-1] not in cur or isinstance(cur[parts[-1]], (dict, list)):
        return False
    old = cur[parts[-1]]
    if isinstance(old, bool):
        value = bool(value)
    elif isinstance(old, (int, float)):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return False
        value = int(value) if isinstance(old, int) and value.is_integer() else value
    else:
        value = str(value)
    cur[parts[-1]] = value
    return True


# ── calls ─────────────────────────────────────────────────────────────────

def _char_id(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:20] or "item"


def _character(rig: str, cid: str, s: Dict[str, Any], *, with_look: bool = True) -> Dict[str, Any]:
    ch: Dict[str, Any] = {"id": cid, "rig": rig, "at": "centre"}
    if with_look:
        for k in ("view", "state"):
            if s.get(k):
                ch[k] = s[k]
        if s.get("colours"):
            ch["colours"] = dict(s["colours"])
        if s.get("variant"):
            ch["variant"] = dict(s["variant"])
    if s.get("expression"):
        ch["face"] = s["expression"]
    if s.get("facing") in ("left", "right"):
        ch["facing"] = s["facing"]
    return ch


def _beat(cid: str, s: Dict[str, Any], motion: str = "") -> Dict[str, Any]:
    do = motion or s.get("motion") or "idle"
    if do.startswith("state:"):
        do = do[6:]
    b: Dict[str, Any] = {"who": cid, "do": do}
    if s.get("params"):
        b["params"] = dict(s["params"])
    return b


def call_example(owner: Optional[str], ref: str, settings: Optional[Dict[str, Any]] = None
                 ) -> Optional[Dict[str, Any]]:
    """The visual-tool arguments that use this item with these settings (L1, by name), or None."""
    SL = _SL()
    p = SL.parse_ref(ref)
    kind, name = p["kind"], p["name"]
    s = settings or {}
    if kind == "rig":
        cid = _char_id(name.split("/")[-1])
        return {"recipe": "cutout", "characters": [_character(name, cid, s)], "beats": [_beat(cid, s)]}
    if kind == "motion":
        rig = s.get("on") or "person"
        cid = _char_id(rig.split("/")[-1])
        return {"recipe": "cutout", "characters": [_character(rig, cid, s, with_look=False)],
                "beats": [_beat(cid, s, name)]}
    if kind == "expression":
        rig = s.get("on") or "person"
        cid = _char_id(rig.split("/")[-1])
        return {"recipe": "cutout", "characters": [{**_character(rig, cid, {}), "face": name}],
                "beats": [_beat(cid, s, s.get("motion") or "talk")]}
    if kind == "look":
        return {"template": "title_card", "fields": {"title": "Title", "look": name}}
    if kind == "effect":
        return {"template": "scene", "fields": {"elements": [], "effects": [name]}}
    if kind == "face":
        return {"template": "scene", "fields": {"elements": [{"type": "face", "x": 240, "y": 135, "size": 160,
                                                              "parts": name}]}}
    if kind == "card":
        return {"template": "card", "fields": {"method": name}}
    if kind == "template":
        return {"saved": name}
    return None


def _use(owner: Optional[str], ref: str, row: Dict[str, Any]) -> Dict[str, Any]:
    kind, name = row["kind"], row["name"]
    lines = {
        "rig": f'Any animate_puppets cutout character: "rig": "{name}"; every motion plays on it by its joint names.',
        "motion": f'Any cutout beat: "do": "{name}", on a rig with the joints it moves.',
        "expression": f'A character\'s "face": "{name}", or a beat\'s "expression": "{name}".',
        "face": f'A scene face element: "parts": "{name}".',
        "look": f'Any make tool call: "look": "{name}".',
        "template": f'make_graphic "saved": "{name}".',
        "card": f'make_graphic template "card" with method "{name}".',
        "effect": f'Any effects list: "effects": ["{name}"].',
        "storyboard": "Open it in the storyboard; the agent edits it with manage_storyboard.",
        "video": "Open it in the video timeline; the agent renders it with render_video.",
        "sfx": f'A cutout sound or video sound: "sfx": "{name}".',
    }
    call = call_example(owner, ref, {})
    return {"line": lines.get(kind, ""), "call": call, "create": kind in ("rig", "motion", "expression", "look",
                                                                           "card", "template", "effect"),
            "storyboard": kind in ("rig", "motion")}


# ── overview ──────────────────────────────────────────────────────────────

def overview(owner: Optional[str], ref: str) -> Dict[str, Any]:
    from src.gallery import asset_packs as AP
    with AP.scope(owner):
        return _overview(owner, ref)


def _head(owner: Optional[str], p: Dict[str, Any], row: Dict[str, Any]) -> Dict[str, Any]:
    from src.studio.library import kinds
    label = next((k["label"] for k in kinds() if k["kind"] == row["kind"]), row["kind"])
    pack = row.get("pack") or None
    head = {"ref": row["ref"], "kind": row["kind"], "kind_label": label, "name": row["name"],
            "label": row["label"], "builtin": row["builtin"], "description": row.get("description") or "",
            "where": row.get("where") or "", "tags": row.get("tags") or [], "folder": row.get("folder") or "",
            "collections": row.get("collections") or [], "style": row.get("style") or "",
            "style_label": C.ASSET_STYLE_LABELS.get(row.get("style") or "", ""), "pack": pack,
            "source": ("Built-in pack" if pack else "Built-in") if row["builtin"] else "Yours",
            "scope": row.get("scope"), "url": row.get("url") or "", "clip": row.get("clip") or ""}
    if pack:
        from src.gallery import asset_packs as AP
        from src.gallery.visuals import assets as AS
        head["enabled"] = AS.is_on(pack["style"], p["name"].split("/")[-1], AP.state(owner))
    return head


def _overview(owner: Optional[str], ref: str) -> Dict[str, Any]:
    SL = _SL()
    p = SL.parse_ref(ref)
    row = SL.find(owner, ref)
    if row is None:
        raise OverviewError(f"{ref}: no such item (it may have been deleted or its pack turned off).", 404)
    if not row.get("folder") and row.get("pack_folder"):
        row["folder"] = row["pack_folder"]
    kind, name = p["kind"], p["name"]
    out: Dict[str, Any] = {"head": _head(owner, p, row), "preview": {}, "motions": [], "settings": {},
                           "drawn": None, "use": _use(owner, ref, row), "json": None, "history": []}
    style = _style_of(owner, row, {})
    data = None
    if kind not in ("storyboard", "video", "sfx"):
        try:
            data = SL.get_data(owner, ref)["data"]
        except Exception:  # noqa: BLE001
            data = None
        out["json"] = data
        out["history"] = _history(owner, row.get("page_id") or "")
    prev = out["preview"]
    prev["live"] = kind in ("rig", "motion", "expression")
    prev["anim"] = kind in ("motion",)
    if kind == "rig":
        rig = _resolved_rig(owner, name)
        if rig is None:
            raise OverviewError(f"{ref}: the rig does not load.", 409)
        from src.gallery.visuals import assets as AS, motion_matrix as MM
        raw = data if isinstance(data, dict) else {}
        if not p["builtin"] and isinstance(data, dict):
            base = data.get("base")
            raw = {**(AS.load(base) or {}), **{k: v for k, v in data.items() if k != "base"}, "base": base or ""} \
                if base else data
        drawn = (rig.get("asset") or {}).get("drawn") or "side"
        sets = rig.get("states") or {}
        prev["views"] = list(dict.fromkeys([drawn] + [v for v in (rig.get("views") or {}) if v in C.ASSET_VIEWS]))
        prev["states"] = [s for s in sets if not AS._per_view_name(s, sets)]
        prev["expressions"] = _expressions(owner) if _has_face(rig) else []
        prev["bones"] = True
        prev["person"] = (rig.get("asset") or {}).get("id") != C.STUDIO_PREVIEW_FACE_RIG
        try:
            names = MM.applicable(rig)
        except Exception:  # noqa: BLE001
            names = []
        out["motions"] = [{"name": n, "label": ("State: " + _label(n[6:])) if n.startswith("state:") else _label(n)}
                          for n in names]
        variants = [{"param": k, "values": [x for x in v if x != "default"]}
                    for k, v in (rig.get("variants") or {}).items() if isinstance(v, dict)]
        cols = rig.get("colours") or {}
        for param, (slot, choices) in AS.PARAM_SLOTS.items():
            if param in ("skin_tone", "hair_colour") and slot in cols:
                variants.append({"param": param, "values": list(choices)})
        out["settings"] = {"colours": [{"slot": k, "value": v} for k, v in cols.items()
                                       if isinstance(v, str) and _HEX.match(v)
                                       and not k.endswith(("_far", "_shade", "_light"))],
                           "variants": variants, "params": _param_rows()}
        out["drawn"] = {"type": "rig", **_rig_drawn(owner, p, row, rig, raw if isinstance(raw, dict) else {})}
    elif kind == "motion":
        clip = _motion_data(owner, p)
        prev["rigs"] = _rigs_for_clip(owner, clip, style)
        prev["on"] = _default_rig(owner, "motion", name, clip, style)
        prev["bones"] = False
        out["settings"] = {"params": _param_rows(), "fields": [] if p["builtin"] else _leaves(data or {})}
        out["drawn"] = {"type": "motion", **_motion_drawn(clip)}
    elif kind == "expression":
        prev["rigs"] = _face_rigs(owner, style)
        prev["on"] = _default_rig(owner, "expression", name, data or {}, style)
        out["motions"] = [{"name": n, "label": _label(n)} for n in ("talk", "idle", "nod", "wave")]
        out["settings"] = {"fields": _leaves(data or {})}
        out["drawn"] = {"type": "expression", "slots": {k: v for k, v in (data or {}).items() if k != "name"}}
    elif kind in ("storyboard", "video", "sfx"):
        out["settings"] = {}
    else:
        out["settings"] = {"fields": _leaves(data or {})}
        out["drawn"] = {"type": kind, "keys": sorted((data or {}).keys())}
    prev["themes"] = True
    return out


def _has_face(rig: Dict[str, Any]) -> bool:
    from src.gallery.visuals import face_rig as FR
    try:
        return any(FR.face_parts(rig).get(s) for s in ("eyes", "mouth"))
    except Exception:  # noqa: BLE001
        return False


def _param_rows() -> List[Dict[str, Any]]:
    return [{"name": k, "default": v[0], "min": v[1], "max": v[2]} for k, v in C.CUTOUT_MOTION_PARAMS.items()]


# ── live preview ──────────────────────────────────────────────────────────

def render(owner: Optional[str], ref: str, settings: Dict[str, Any], *, theme: str = "dark",
           anim: bool = True) -> Tuple[bytes, str]:
    from src.gallery import asset_packs as AP
    with AP.scope(owner):
        return _render(owner, ref, clean_settings(settings), theme=theme, anim=anim)


def _render(owner: Optional[str], ref: str, s: Dict[str, Any], *, theme: str, anim: bool) -> Tuple[bytes, str]:
    from src.studio import previews as SP
    SL = _SL()
    p = SL.parse_ref(ref)
    kind, name = p["kind"], p["name"]
    theme = "light" if str(theme or "").lower() == "light" else "dark"
    row = SL.find(owner, ref)
    if row is None:
        raise LookupError(f"{ref}: no such item")
    style = _style_of(owner, row, s)
    if kind == "rig" and s.get("bones") and not s.get("motion"):
        return SP.preview(owner, ref, style=style, bones=True, theme=theme)
    if kind == "rig":
        rig, data = name, {}
    elif kind == "motion":
        data = _motion_data(owner, p)
        rig = s.get("on") or _default_rig(owner, "motion", name, data, style)
        s = {**s, "motion": name}
    elif kind == "expression":
        data = SP._vault_data(owner, "expression", name)
        rig = s.get("on") or _default_rig(owner, "expression", name, data, style)
        if s.get("fields"):
            data = _edited(owner, "expression", name, s["fields"])
            s = {**s, "expression": {"expression": name,
                                     "define": {name: {k: v for k, v in data.items() if k != "name"}}}}
        else:
            s = {**s, "expression": name}
    elif s.get("fields") and kind in _EDIT_PREVIEW:
        data = _edited(owner, kind, name, s["fields"])
        sig = _sig([C.STUDIO_PREVIEW_VERSION, "edit", data, theme])
        return SP._cached(owner, ref, "ed-" + SP._h(sig, 12), sig, lambda: _EDIT_PREVIEW[kind](owner, name, data, theme))
    else:
        return SP.preview(owner, ref, style=s.get("style") or "", theme=theme, anim=anim)
    sig = _sig([C.STUDIO_PREVIEW_VERSION, data, rig, s, theme, anim, row.get("updated"),
                SP._sig(SP._vault_data(owner, "rig", name)) if kind == "rig" and not p["builtin"] else ""])
    variant = "ov-" + SP._h(sig, 12)
    return SP._cached(owner, ref, variant, sig, lambda: _draw(owner, rig, s, theme, anim and bool(s.get("motion"))))


def _edited(owner: Optional[str], kind: str, name: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    """The saved item with the unsaved field changes (paths that do not exist are left out)."""
    from src.studio import previews as SP
    data = copy.deepcopy(SP._vault_data(owner, kind, name))
    for path, value in fields.items():
        _set_path(data, path, value)
    return data


def _ed_look(owner: Optional[str], name: str, data: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    from src.studio import previews as SP
    look = {k: v for k, v in data.items() if k not in ("name", "description")}
    return SP._still(owner, "title_card", {"title": data.get("name") or name, "subtitle": "A subtitle in this look",
                                           "kicker": "Look", "look": look, "theme": theme, "width": 480,
                                           "height": 270})


def _ed_template(owner: Optional[str], name: str, data: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    from src.gallery import visual_library as VL
    from src.studio import previews as SP
    kind, fields = VL.fill(data, {})
    fields.setdefault("theme", theme)
    return SP._still(owner, kind, fields)


def _ed_card(owner: Optional[str], name: str, data: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    from src.studio import previews as SP
    return SP._card(owner, name, data, theme)


def _ed_effect(owner: Optional[str], name: str, data: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    from src.studio import previews as SP
    return SP._effect(data, theme)


def _ed_face(owner: Optional[str], name: str, data: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    from src.gallery.visuals import face_rig as FR
    from src.studio import previews as SP
    px = C.STUDIO_PREVIEW_PX
    parts = {k: v for k, v in data.items() if k in ("size",) + FR.SLOTS}
    v = SP._prepared(owner, "scene", {"width": px, "height": px, "background": "none", "theme": theme,
                                      "elements": [{"type": "face", "x": px / 2, "y": px / 2, "size": px * 0.7,
                                                    "parts": parts, "blink": False}]},
                     fmt="png", scale=1.0, embed_fonts=False)
    return v.png or v.raster, "png"


_EDIT_PREVIEW = {"look": _ed_look, "template": _ed_template, "card": _ed_card, "effect": _ed_effect,
                 "face": _ed_face}


def _draw(owner: Optional[str], rig: str, s: Dict[str, Any], theme: str, anim: bool) -> Tuple[bytes, str]:
    from src.studio import previews as SP
    cid = "a"
    ch = {**_character(rig, cid, s), "blink": False, "vary": False}
    ch.pop("at", None)
    chars = [ch]
    if s.get("person"):
        from src.gallery.visuals import assets as AS
        st = rig.split("/")[0] if "/" in rig else ""
        ref_row = AS.find(C.STUDIO_PREVIEW_FACE_RIG, st or None)
        ref_rig = f"{ref_row['style']}/{ref_row['id']}" if ref_row else C.STUDIO_PREVIEW_FACE_RIG
        chars = [{**ch, "at": round(0.36 * C.STUDIO_OVERVIEW_PX)},
                 {"id": "ref", "rig": ref_rig, "at": round(0.68 * C.STUDIO_OVERVIEW_PX), "blink": False,
                  "vary": False, "facing": "left"}]
    else:
        chars = [{**ch, "at": "centre"}]
    beats: List[Dict[str, Any]] = []
    px = C.STUDIO_OVERVIEW_PX
    if s.get("motion"):
        b = _beat(cid, s)
        beats = [b]
        if not str(s["motion"]).startswith("state:"):
            from src.gallery.visuals import motions as MO
            clip = MO.builtin(b["do"]) or {}
            length = float(clip.get("length") or 1.0)
            once = (clip.get("kind") or "cycle") == "once"
            if not once:
                times = max(1, round(min(C.STUDIO_PREVIEW_MAX_SECONDS, max(2 * length, 1.0)) / length))
                b["times"] = times
                b["length"] = round(times * length, 3)
    camera: Any = {"framing": "full", "subject": cid, "follow": cid, "lag": 0, "lead_room": 0, "bounds": "none"}
    if s.get("person"):
        camera = None
    from src.gallery.visuals.theme import palette
    bg = palette(theme, "classic").bg
    if not anim:
        still = 0 if not beats else max(0.0, float(beats[0].get("length") or 1.0) * 0.5)
        v = SP._cutout(owner, chars, beats, px=px * 2, still=round(still, 2), camera=camera)
        return _on_page(SP._crop_png(v.png or v.raster, px=px), bg), "png"
    fields: Dict[str, Any] = {"recipe": "cutout", "width": px, "height": px, "scenery": "none", "background": bg,
                              "captions": False, "characters": chars, "beats": beats, "fps": C.STUDIO_PREVIEW_FPS}
    if camera:
        fields["camera"] = camera
    v = SP._prepared(owner, "recipe", fields, fmt="webp", scale=1.0, embed_fonts=False)
    return v.raster, "webp"


def _on_page(png: bytes, colour: str) -> bytes:
    """A transparent still on the theme's page colour."""
    import io
    from PIL import Image, ImageColor
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    page = Image.new("RGBA", im.size, ImageColor.getrgb(colour) + (255,))
    page.alpha_composite(im)
    buf = io.BytesIO()
    page.convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ── checks ────────────────────────────────────────────────────────────────

def checks(owner: Optional[str], ref: str) -> Dict[str, Any]:
    from src.gallery import asset_packs as AP
    SL = _SL()
    p = SL.parse_ref(ref)
    with AP.scope(owner):
        if p["kind"] == "rig":
            from src.gallery.visuals import asset_sheet as SH, assets as AS
            if p["builtin"]:
                raw = AS.load(p["name"])
            else:
                raw = SL.get_data(owner, ref)["data"]
            if raw is None:
                return {"issues": ["rig: does not load"], "ran": True}
            try:
                _rig, found = SH.issues(raw)
            except Exception as exc:  # noqa: BLE001
                found = [f"check: could not run ({str(exc)[:200]})"]
            return {"issues": found, "ran": True}
        if p["kind"] == "motion":
            from src.gallery.visuals import motions as MO
            clip, errors = MO.validate_clip(copy.deepcopy(_motion_data(owner, p)))
            return {"issues": list(errors) + ([] if errors else MO.seam_notes(clip)), "ran": True}
    return {"issues": [], "ran": False}


# ── save settings ─────────────────────────────────────────────────────────

def apply(owner: Optional[str], ref: str, settings: Any, *, copy_as: bool = False, name: str = "",
          author: str = "user") -> Dict[str, Any]:
    """Save the changed settings: colours (rigs) and scalar fields (other vault kinds). Built-ins and ``copy_as``
    make your own copy (``name`` or "<item> copy"); your own item gets a new version. Returns the item's row."""
    SL = _SL()
    p = SL.parse_ref(ref)
    kind = p["kind"]
    s = clean_settings(settings)
    if kind in ("storyboard", "video", "sfx"):
        raise OverviewError(f"{kind} items are changed in their own window.")
    if SL.find(owner, ref) is None:
        raise OverviewError(f"{ref}: no such item.", 404)
    copy_as = copy_as or p["builtin"]
    from src.gallery import visual_library as VL
    from src.gallery.visuals.saved_looks import clean_name
    if kind == "rig" and p["builtin"]:
        data: Dict[str, Any] = {"base": p["name"]}
    else:
        data = copy.deepcopy(SL.get_data(owner, ref)["data"])
    if kind == "rig":
        if s.get("colours"):
            data["colours"] = {**(data.get("colours") or {}), **s["colours"]}
    bad = [k for k, v in (s.get("fields") or {}).items() if not _set_path(data, k, v)]
    if bad:
        raise OverviewError(f"fields: no such setting {', '.join(bad[:5])}.")
    if copy_as:
        taken = [r["name"] for r in VL.list_items(owner, kind)]
        stem = p["name"].split("/")[-1] if p["builtin"] else p["name"]
        data["name"] = clean_name(name) or SL._free_name(taken, stem)
        row = SL.save_data(owner, kind, data, author=author)
        SL._copy_org(owner, ref, row["ref"])
        return row
    data["name"] = p["name"]
    return SL.save_data(owner, kind, data, author=author)


# ── chat chip ─────────────────────────────────────────────────────────────

def chip(owner: Optional[str], ref: str, settings: Any) -> Dict[str, Any]:
    """The composer chip {kind: "studio", id, label} for this item with these settings."""
    SL = _SL()
    row = SL.find(owner, ref)
    if row is None:
        raise OverviewError(f"{ref}: no such item.", 404)
    s = {k: v for k, v in clean_settings(settings).items() if k not in ("bones", "person")}
    rid = json.dumps({"ref": row["ref"], **({"s": s} if s else {})}, separators=(",", ":"), ensure_ascii=False)
    if len(rid) > C.STUDIO_CHIP_ID_MAX:
        raise OverviewError("too many settings for one chip: change fewer colours.")
    bits = [s[k] for k in ("view", "state", "motion", "expression") if s.get(k)]
    if s.get("on"):
        bits.append("on " + s["on"])
    if s.get("colours"):
        bits.append(f"{len(s['colours'])} colour{'s' if len(s['colours']) != 1 else ''}")
    label = row["label"] + (f" ({', '.join(bits)})" if bits else "")
    return {"kind": "studio", "id": rid, "label": label[:200]}


def ref_text(owner: Optional[str], ref_id: str) -> Optional[str]:
    """What the agent reads for a ``studio`` chip: the item, the user's settings, the visual-tool call."""
    try:
        got = json.loads(ref_id)
    except ValueError:
        return None
    if not isinstance(got, dict) or not isinstance(got.get("ref"), str):
        return None
    SL = _SL()
    try:
        row = SL.find(owner, got["ref"])
    except Exception:  # noqa: BLE001
        return None
    if row is None:
        return None
    s = clean_settings(got.get("s") or {})
    head = _head(owner, SL.parse_ref(row["ref"]), row)
    lines = [f"Studio library item: {row['label']} ({head['kind_label'].rstrip('s').lower()}, {head['source'].lower()}"
             + (f", {head['style_label']} style" if head["style_label"] else "") + f"). Ref {row['ref']}."]
    if row.get("description"):
        lines.append(f"About: {row['description']}")
    shown = {k: v for k, v in s.items() if k != "fields"}
    if shown:
        lines.append("The user's settings: " + json.dumps(shown, ensure_ascii=False, separators=(", ", ": ")))
    if s.get("fields"):
        lines.append("Changed (not saved) fields: " + json.dumps(s["fields"], ensure_ascii=False))
    call = call_example(owner, row["ref"], s)
    if call is not None:
        from src.tools.impl.visual_tools import make_tool_for
        lines.append(f"Use exactly this with {make_tool_for(call)} (L1, by name; change the scene around it as asked):")
        lines.append(json.dumps(call, ensure_ascii=False))
    else:
        lines.append(_use(owner, row["ref"], row)["line"])
    if row["kind"] in ("rig", "motion", "expression"):
        lines.append("find_visual action=show kind=rig / motion / expression with the name gives its full JSON.")
    return "\n".join(lines)
