"""Asset library: metadata on rigs, kind templates, variants, named states / views, built-in packs.

An asset is a rig (rigs.py format) with four optional keys (checked by ``validate_into`` from ``rigs.validate_rig``)::

A pose set is {part id or standard joint: degrees | drawing name | {rotate, x, y, scale, swap, z}}. Catalogue
params (emoji_catalogue: skin_tone, hair, colour) work without a variants entry where the rig has the slot
(``skin`` / ``hair``; colour = the first colour slot or ``asset.main``).

The user's own saved rigs stay in the vault library.

States are absolute (each state sets every part / prop any state sets; the missing ones are filled with the
rest value at validation, and ``state_pair_issues`` checks every change a -> b ends where b drawn alone
ends); scale_x / scale_y in states (hinges seen from the front fold by squashing about the hinge) bake into
the drawing; ``TEMPLATES`` / ``ASSET_ITEMS_FILE`` fix the drawn view and the required views per item, the
same in every style; ``item_row`` = the item's hue families (``hues`` checked) and parts' colours.
"""
from __future__ import annotations

import contextvars
import copy
import json
import math
import os
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals.words import close as _close, snake as _snake

KINDS = C.ASSET_KINDS
STYLES = C.ASSET_STYLES
VIEWS = C.ASSET_VIEWS
_LIMBS = ("arm_upper_l", "arm_upper_r", "arm_lower_l", "arm_lower_r", "leg_upper_l", "leg_upper_r",
          "leg_lower_l", "leg_lower_r")
TEMPLATES: Dict[str, Dict[str, Any]] = {
    "biped": {"rig_kind": "biped", "required": ("hips", "neck", "head") + _LIMBS + ("hand_l", "hand_r", "foot_l",
                                                                                     "foot_r"),
              "one_of": (("spine", "chest"),),
              "optional": ("eye_l", "eye_r", "brow_l", "brow_r", "jaw", "mouth", "hair",
                           "ear_l", "ear_r", "prop"),
              "drawn": "side", "views": ("side", "three_quarter", "front"),
              "slots": ("skin", "hair", "shirt", "trousers", "shoe")},
    "quadruped": {"rig_kind": "quadruped", "required": ("hips", "chest", "head") + _LIMBS,
                  "optional": ("neck", "hand_l", "hand_r", "foot_l", "foot_r", "tail_1", "tail_2", "tail_3", "tail_4",
                               "ear_l", "ear_r", "eye_l", "eye_r", "jaw", "nose"),
                  "drawn": "side", "views": ("side", "front"), "slots": ("fur", "belly")},
    "bird": {"rig_kind": "bird", "required": ("hips", "head", "wing_l", "wing_r", "leg_upper_l", "leg_upper_r"),
             "optional": ("neck", "tail_1", "wing_tip_l", "wing_tip_r", "leg_lower_l", "leg_lower_r", "foot_l",
                          "foot_r", "eye_l", "eye_r", "jaw"),
             "drawn": "side", "views": ("side",), "slots": ("body",)},
    "fish": {"rig_kind": "fish", "required": ("hips", "head", "tail_1"),
             "optional": ("tail_2", "tail_3", "fin_l", "fin_r", "fin_top", "eye_l", "eye_r", "jaw"),
             "drawn": "side", "views": ("side",), "slots": ("body",)},
    "snake": {"rig_kind": "snake", "required": ("hips", "head", "tail_1", "tail_2", "tail_3"),
              "optional": ("neck", "tail_4", "tail_5", "tail_6", "jaw", "eye_l", "eye_r"),
              "drawn": "side", "views": ("side",), "slots": ("body",)},
    "plant": {"rig_kind": "plant", "required": ("stem_1",),
              "optional": ("stem_2", "stem_3", "stem_4", "stem_5", "stem_6", "leaf", "bloom"),
              "drawn": "side", "views": ("side",), "slots": ()},
    "object_rigid": {"rig_kind": "object", "required": ("body",), "optional": ("prop", "screen"),
                     "drawn": "side", "views": ("side",), "slots": ()},
    "object_hinged": {"rig_kind": "object", "required": ("body",), "one_of": (("lid", "door", "screen", "handle"),),
                      "optional": ("lid", "door", "screen", "handle", "prop"),
                      "drawn": "three_quarter", "views": ("three_quarter", "side"), "slots": (), "states": True},
    "vehicle_wheeled": {"rig_kind": "vehicle", "required": ("body", "wheel_1", "wheel_2"),
                        "optional": ("wheel_3", "wheel_4", "door", "lid", "screen", "prop"),
                        "drawn": "side", "views": ("side", "front"), "slots": ("body",)},
}
ALL_PLANS = tuple(dict.fromkeys(p for ps in C.ASSET_PLANS.values() for p in ps))
KIND_TEMPLATE = {"character": "biped", "creature": "quadruped", "object": "object_rigid", "plant": "plant",
                 "vehicle": "vehicle_wheeled", "food": "object_rigid", "prop": "object_rigid", "place": "object_rigid"}
PARAM_SLOTS = {"skin_tone": ("skin", C.ASSET_SKIN_TONES), "hair": ("hair", C.ASSET_HAIR_COLOURS),
               "hair_colour": ("hair", C.ASSET_HAIR_COLOURS),
               "colour": ("", C.ASSET_COLOUR_WORDS)}
PARAM_ALIASES = {"skin": "skin_tone", "skin_colour": "skin_tone", "skin_color": "skin_tone", "tone": "skin_tone",
                 "hair_colour": "hair", "hair_color": "hair", "color": "colour", "coat": "colour",
                 "fur": "colour"}
POSE_PROPS = ("rotate", "x", "y", "scale", "scale_x", "scale_y", "swap", "z")
VIEW_PROPS = ("joint_x", "joint_y")
STATE_REST = {"rotate": 0.0, "x": 0.0, "y": 0.0, "scale": 1.0, "scale_x": 1.0, "scale_y": 1.0, "swap": "plain"}
_ID = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
_CPS = re.compile(r"^[0-9A-F]{4,6}( [0-9A-F]{4,6})*$")
_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _style(v: Any) -> str:
    s = _snake(v)
    return {"childish": "rounded", "cute": "rounded", "chunky": "rounded", "picture_book": "rounded",
            "round": "rounded", "simplified": "simple", "crisp": "simple", "office": "professional",
            "corporate": "professional", "explainer": "professional", "clipart": "professional",
            "clip_art": "professional"}.get(s, s)


def template_of(rig: Dict[str, Any]) -> str:
    meta = rig.get("asset") or {}
    if meta.get("template"):
        return meta["template"]
    if meta.get("kind"):
        return KIND_TEMPLATE.get(meta["kind"], "object_rigid")
    return {"biped": "biped", "quadruped": "quadruped", "bird": "bird", "fish": "fish", "snake": "snake",
            "plant": "plant", "vehicle": "vehicle_wheeled"}.get(rig.get("kind") or "", "object_rigid")


def plans_of(template: str) -> Tuple[str, ...]:
    """The body plans of a kind template (first = default); when it has none."""
    return tuple(C.ASSET_PLANS.get(template, ()))


def layer_of(rig: Dict[str, Any]) -> str:
    """"" for an ordinary item. A backdrop / ground piece goes on the background layer of a cutout scene unless the
    character gives a layer, and casts no ground shadow."""
    meta = (rig or {}).get("asset") or {}
    got = meta.get("layer") or (item_row(rig).get("layer") if meta.get("id") else "")
    got = _snake(got or "")
    return got if got in C.ASSET_LAYER_USES else ""


def plan_of(rig: Dict[str, Any]) -> str:
    """The rig's body plan: asset ``plan`` > items.json row ``plan`` > the emoji catalogue's > the template's
    default ("" when the template has no plans). Cached on the rig (``_plan``)."""
    got = rig.get("_plan")
    if isinstance(got, str):
        return got
    plans = plans_of(template_of(rig))
    plan = ""
    if plans:
        meta = rig.get("asset") or {}
        cands = [meta.get("plan")]
        if meta.get("id"):
            cands.append(item_row(rig).get("plan"))
            try:
                from src.gallery.visuals import emoji_catalogue as EC
                cands.append((EC.find(meta["id"]) or {}).get("plan"))
            except Exception:
                pass
        plan = next((_snake(c) for c in cands if c and _snake(c) in plans), plans[0])
    rig["_plan"] = plan
    return plan


def standard_joints(rig: Dict[str, Any]) -> Tuple[str, ...]:
    """The joints an asset of this template + plan keeps (required + standard + plan's)."""
    tpl = template_of(rig)
    return tuple(dict.fromkeys(tuple(TEMPLATES[tpl]["required"]) + tuple(C.ASSET_STANDARD_JOINTS.get(tpl, ()))
                               + tuple(C.ASSET_PLAN_JOINTS.get(plan_of(rig), ()))))


# ── validation (called by rigs.validate_rig) ──────────────────────────────

def _index(rig: Dict[str, Any]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for p in rig.get("parts") or []:
        for key in {p["id"], p.get("std") or ""} - {""}:
            out.setdefault(key, []).append(p["id"])
    return out


def _clean_meta(raw: Any, err) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        err("asset", '{"id": "fox", "style": "simple", "kind": "creature", "size_cm": 45, ...} (asset metadata)')
        return {}
    low = {_snake(k): v for k, v in raw.items()}
    keys = {"id", "name", "emoji", "group", "subgroup", "tags", "style", "kind", "template", "size_cm", "ground",
            "drawn", "aliases", "main", "tier",
            "shadow", "motion", "no_motion",
            "plan",
            "age",
            "wear",
            "layer"}
    out: Dict[str, Any] = {}
    for k in low:
        if k not in keys:
            err(f"asset.{k}", "unknown asset key; use " + ", ".join(sorted(keys)) + _close(k, keys))
    for k in ("id", "group"):
        if low.get(k) not in (None, ""):
            v = _snake(low[k])
            if _ID.match(v):
                out[k] = v
            else:
                err(f"asset.{k}", "lower-case words joined by _ (like hot_beverage)")
    for k, n in (("name", 80), ("subgroup", 40)):
        if low.get(k) not in (None, ""):
            out[k] = str(low[k]).strip()[:n]
    if low.get("emoji") not in (None, ""):
        cps = str(low["emoji"]).strip().upper().replace("U+", "")
        if _CPS.match(cps):
            out["emoji"] = cps
        else:
            err("asset.emoji", 'code points in hex, like "1F98A" or "1F9D1 200D 1F4BB" (from the catalogue)')
    for k in ("tags", "aliases"):
        v = low.get(k)
        if v in (None, ""):
            continue
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list):
            err(f"asset.{k}", "a list of words")
            continue
        out[k] = list(dict.fromkeys(str(x).strip().casefold()[:40] for x in v if str(x).strip()))[:24]
    if low.get("style") not in (None, ""):
        s = _style(low["style"])
        if s in STYLES:
            out["style"] = s
        else:
            err("asset.style", f"one of {', '.join(STYLES)}" + _close(s, STYLES))
    if low.get("kind") not in (None, ""):
        k = _snake(low["kind"])
        if k in KINDS:
            out["kind"] = k
        else:
            err("asset.kind", f"one of {', '.join(KINDS)}" + _close(k, KINDS))
    if low.get("template") not in (None, ""):
        t = _snake(low["template"])
        if t in TEMPLATES:
            out["template"] = t
        else:
            err("asset.template", f"one of {', '.join(TEMPLATES)}" + _close(t, TEMPLATES))
    sz = low.get("size_cm")
    if sz not in (None, ""):
        if isinstance(sz, dict):
            got = {k: _num(sz.get(k)) for k in ("h", "w", "d") if sz.get(k) is not None}
        else:
            got = {"h": _num(sz)}
        if not got or any(v is None or v <= 0 for v in got.values()):
            err("asset.size_cm", "real height in cm (a number) or {\"h\": cm, \"w\": cm, \"d\": cm}, > 0")
        else:
            out["size_cm"] = got
    g = low.get("ground")
    if g not in (None, ""):
        if isinstance(g, (list, tuple)) and len(g) == 2 and None not in (_num(g[0]), _num(g[1])):
            out["ground"] = [_num(g[0]), _num(g[1])]
        else:
            err("asset.ground", "[x, y]: where it touches the ground, rig coords (y = 0 is the ground)")
    if low.get("drawn") not in (None, ""):
        d = _snake(low["drawn"])
        if d in VIEWS:
            out["drawn"] = d
        else:
            err("asset.drawn", f"the view the drawing shows: {', '.join(VIEWS)}" + _close(d, VIEWS))
    if low.get("main") not in (None, ""):
        out["main"] = _snake(low["main"])
    if low.get("shadow") is not None:
        from src.gallery.visuals import prop_motion as PM
        spec, errs = PM.shadow_spec(low["shadow"], "asset.shadow")
        for e in errs:
            err("asset.shadow", e)
        if not errs:
            out["shadow"] = low["shadow"] if isinstance(low["shadow"], (bool, str)) else spec
    if low.get("motion") not in (None, ""):
        out["motion"] = _snake(low["motion"])
    if low.get("no_motion") not in (None, "", []):
        got = low["no_motion"] if isinstance(low["no_motion"], list) else [low["no_motion"]]
        out["no_motion"] = [_snake(x) for x in got]
    if low.get("layer") not in (None, ""):
        ly = _snake(low["layer"])
        if ly in C.ASSET_LAYER_USES:
            out["layer"] = ly
        else:
            err("asset.layer", "scenery use: " + "; ".join(f"{k} ({v})" for k, v in C.ASSET_LAYER_LABELS.items())
                + _close(ly, tuple(C.ASSET_LAYER_USES)))
    if low.get("plan") not in (None, ""):
        pl = _snake(low["plan"])
        if pl in ALL_PLANS:
            out["plan"] = pl
        else:
            err("asset.plan", "a body plan: " + "; ".join(f"{t}: {', '.join(ps)}" for t, ps in C.ASSET_PLANS.items())
                + _close(pl, ALL_PLANS))
    if low.get("age") not in (None, ""):
        ag = _snake(low["age"])
        if ag in C.ASSET_AGES:
            out["age"] = ag
        else:
            err("asset.age", f"one of {', '.join(C.ASSET_AGES)}" + _close(ag, C.ASSET_AGES))
    if low.get("wear") not in (None, "", {}):
        from src.gallery.visuals import attach as AT
        hint, errs = AT.clean_hint(low["wear"])
        for e in errs:
            where, _sep, fix = e.partition(": ")
            err(where, fix)
        if not errs:
            out["wear"] = hint
    if low.get("tier") not in (None, ""):
        t = _num(low["tier"])
        if t in (1.0, 2.0, 3.0):
            out["tier"] = int(t)
        else:
            err("asset.tier", "1, 2 or 3 (catalogue tier)")
    return out


def _clean_poseset(rig: Dict[str, Any], raw: Any, where: str, err, view: bool = False,
                   px_numbers: bool = False) -> Dict[str, Dict[str, Any]]:
    """{joint: props} with joint resolved to part ids at use; props {rotate, x, y, scale, swap, z}.  x / y are rig
    units (1 = the rig's unit, like motions); "NNpx" = rig px; ``px_numbers``: a units-1 rig whose plain
    numbers are px."""
    allowed = POSE_PROPS + (VIEW_PROPS if view else C.ASSET_STATE_STEPS)
    if not isinstance(raw, dict):
        err(where, '{joint: degrees | drawing name | {"rotate", "x", "y" (rig units, or "NNpx"), "scale", "swap", "z"}}')
        return {}
    idx = _index(rig)
    by_id = {p["id"]: p for p in rig.get("parts") or []}
    out: Dict[str, Dict[str, Any]] = {}
    for j, v in raw.items():
        jk = _snake(j)
        if jk not in idx:
            err(f"{where}.{j}", f"no part or joint {jk!r}; parts: {', '.join(list(by_id)[:20])}" + _close(jk, idx))
            continue
        if isinstance(v, str):
            props: Dict[str, Any] = {"swap": _snake(v) if v else ""}
        elif _num(v) is not None:
            props = {"rotate": _num(v)}
        elif isinstance(v, dict):
            props = {}
            for p, x in v.items():
                pk = _snake(p)
                if pk not in allowed:
                    err(f"{where}.{j}.{p}", f"one of {', '.join(allowed)}" + _close(pk, allowed)
                        + (" (joint_x / joint_y only in views)" if pk in VIEW_PROPS else ""))
                elif pk == "swap":
                    props["swap"] = _snake(x) if x else ""
                elif pk == "fade":
                    if x:
                        props["fade"] = 1.0
                elif pk == "delay":
                    if _num(x) is None or not 0 <= _num(x) <= C.ASSET_STATE_DELAY_MAX:
                        err(f"{where}.{j}.delay", f"0-{C.ASSET_STATE_DELAY_MAX:g}: the share of the change over "
                                                  "before this part starts")
                    else:
                        props["delay"] = _num(x)
                elif pk in ("x", "y", "arc"):
                    got = rig_units(x, rig.get("unit") or 1.0, px_numbers)
                    if got is None:
                        err(f"{where}.{j}.{p}", 'rig units (a number: 1 = the rig\'s unit, its hip height, as in '
                                                'motions) or "NNpx" (rig px)')
                    else:
                        props[pk] = got
                elif _num(x) is None:
                    err(f"{where}.{j}.{p}", "a number")
                else:
                    props[pk] = _num(x)
        else:
            err(f"{where}.{j}", "degrees, a drawing name, or {rotate, x, y, scale, swap, z}")
            continue
        sw = props.get("swap")
        if sw and sw != "plain":
            missing = [pid for pid in idx[jk] if sw not in (by_id[pid].get("swaps") or {})]
            if missing:
                have = sorted({s for pid in idx[jk] for s in (by_id[pid].get("swaps") or {})})
                err(f"{where}.{j}.swap", f"{missing[0]} has no drawing {sw!r}; its swaps: {', '.join(have) or 'none'}"
                    + _close(sw, have))
                props.pop("swap")
        if props:
            out[jk] = props
    return out


def rig_units(v: Any, unit: float, px_numbers: bool = False) -> Optional[float]:
    """A rig-space offset in rig units: a number (px when ``px_numbers``: a units-1 rig) or "NNpx"."""
    if isinstance(v, str) and v.strip().endswith("px"):
        n = _num(v.strip()[:-2])
        return None if n is None else round(n / (unit or 1.0), 6)
    n = _num(v)
    if n is None:
        return None
    return round(n / (unit or 1.0), 6) if px_numbers else n


def _units_of(raw: Dict[str, Any]) -> int:
    try:
        return int(raw.get("units") or 1)
    except (TypeError, ValueError):
        return 1


def upgrade_rig_units(raw: Any) -> Any:
    """A raw rig with its state / view x, y as rig-unit numbers and ``units: 2`` (units-1 numbers were rig px;
    "NNpx" strings resolve too). Deterministic; a rig already at units 2 with numbers only comes back
    unchanged."""
    if not isinstance(raw, dict):
        return raw
    v1 = _units_of(raw) < C.VISUAL_UNITS_VERSION

    def pxs(ps):
        return any(isinstance(pr, dict) and any(isinstance(pr.get(k), str) for k in ("x", "y"))
                   for ps_ in (ps or {}).values() if isinstance(ps_, dict) for pr in ps_.values())
    if not v1 and not any(pxs(raw.get(k)) for k in ("states", "views")):
        return raw
    from src.gallery.visuals.rigs import validate_rig as _clean_rig
    probe = {k: v for k, v in raw.items() if k not in ("states", "views")}
    rig, _errs = _clean_rig(probe)
    unit = float((rig or {}).get("unit") or 1.0)
    out = copy.deepcopy(raw)
    for key in ("states", "views"):
        for name, ps in (out.get(key) or {}).items():
            if not isinstance(ps, dict):
                continue
            for j, pr in ps.items():
                if not isinstance(pr, dict):
                    continue
                for k in ("x", "y"):
                    if k in pr:
                        got = rig_units(pr[k], unit, v1)
                        if got is not None:
                            pr[k] = got
    out["units"] = C.VISUAL_UNITS_VERSION
    return out


def validate_into(rig: Dict[str, Any], low: Dict[str, Any], err) -> None:
    """Asset keys of a raw rig (``low``: snake-cased keys) -> ``rig``; ``err(where, fix)`` for each problem."""
    meta = _clean_meta(low.get("asset"), err) if low.get("asset") not in (None, "", {}) else {}
    if meta:
        rig["asset"] = meta
        tpl = meta.get("template") or (KIND_TEMPLATE.get(meta["kind"]) if meta.get("kind") else None)
        if tpl and not low.get("kind"):
            rig["kind"] = TEMPLATES[tpl]["rig_kind"]
    for key, names in (("states", None), ("views", VIEWS)):
        raw = low.get(key)
        if raw in (None, "", {}):
            continue
        if not isinstance(raw, dict):
            err(key, f'{{"name": {{joint: degrees | drawing | {{rotate, x, y, swap}}}}}}')
            continue
        sets: Dict[str, Dict[str, Any]] = {}
        for name, ps in raw.items():
            nk = _snake(name)
            if not nk:
                continue
            if names and nk not in names:
                err(f"{key}.{name}", f"one of {', '.join(names)}" + _close(nk, names))
                continue
            sets[nk] = _clean_poseset(rig, ps, f"{key}.{name}", err, view=key == "views",
                                      px_numbers=_units_of(low) < C.VISUAL_UNITS_VERSION)
        rig[key] = _absolute(rig, sets) if key == "states" else sets
    raw = low.get("variants")
    if raw not in (None, "", {}):
        if not isinstance(raw, dict):
            err("variants", '{"skin_tone": {"dark": {"colours": {"skin": "#5a3826"}}}, "build": {...}}')
            return
        by_id = {p["id"]: p for p in rig.get("parts") or []}
        out: Dict[str, Dict[str, Any]] = {}
        for param, values in raw.items():
            pk = _snake(param)
            if not isinstance(values, dict):
                err(f"variants.{param}", '{value: {"colours": {slot: colour}, "swaps": {part: drawing}}}')
                continue
            vals: Dict[str, Any] = {}
            for value, spec in values.items():
                vk, where = _snake(value), f"variants.{param}.{value}"
                if vk == "default" and not isinstance(spec, dict):
                    vals["default"] = _snake(spec)
                    continue
                if not isinstance(spec, dict):
                    err(where, '{"colours": {slot: colour}, "swaps": {part: drawing name}}')
                    continue
                clean: Dict[str, Any] = {}
                cols = spec.get("colours", spec.get("colors")) or {}
                if isinstance(cols, dict):
                    bad = [k for k in cols if _snake(k) not in rig.get("colours", {})]
                    if bad:
                        err(f"{where}.colours", f"no colour slot {bad[0]!r}; slots: {', '.join(rig.get('colours', {}))}")
                    clean["colours"] = {_snake(k): str(c) for k, c in cols.items() if _snake(k) in rig.get("colours", {})
                                        and (_HEX.match(str(c)) or re.match(r"^[a-z][a-z0-9_]{0,19}$", str(c)))}
                swaps = spec.get("swaps") or {}
                if isinstance(swaps, dict):
                    clean["swaps"] = {}
                    for pid, name in swaps.items():
                        p = by_id.get(_snake(pid))
                        if p is None:
                            err(f"{where}.swaps.{pid}", "no part " + repr(_snake(pid)) + _close(_snake(pid), by_id))
                        elif _snake(name) and _snake(name) not in (p.get("swaps") or {}):
                            err(f"{where}.swaps.{pid}", f"{p['id']} has no drawing {_snake(name)!r}")
                        else:
                            clean["swaps"][p["id"]] = _snake(name)
                vals[vk] = clean
            out[pk] = vals
        rig["variants"] = out


def _absolute(rig: Dict[str, Any], sets: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """States are absolute. Every state sets every joint / prop any state of the same view sets (the missing ones
    at their rest value: rotate 0, swap "plain", scale 1, z the part's own), so a change a -> b ends where b
    drawn alone ends whatever came before (closed -> open used to stay closed when "open" only turned the
    lid). delay / arc / fade stay the state's own. A view with any "<state>@<view>" set gets one for every state (copied from the base set and
    filled)."""
    if not sets:
        return sets
    z_of = {}
    for p in rig.get("parts") or []:
        for key in {p["id"], p.get("std") or ""} - {""}:
            z_of.setdefault(key, p.get("z", 0))
    bases = [n for n in sets if not _per_view_name(n, sets)]
    groups = {"": {b: b for b in bases}}
    for v in VIEWS:
        if any(f"{b}_{v}" in sets for b in bases):
            groups[v] = {b: f"{b}_{v}" for b in bases}
    out = {k: {j: dict(pr) for j, pr in ps.items()} for k, ps in sets.items()}
    for v, names in groups.items():
        for b, n in names.items():
            if n not in out:
                out[n] = {j: dict(pr) for j, pr in sets[b].items()}
        touched: Dict[str, set] = {}
        for n in names.values():
            for j, props in out[n].items():
                touched.setdefault(j, set()).update(k for k in props if k not in C.ASSET_STATE_STEPS)
        for n in names.values():
            for j, props in touched.items():
                row = out[n].setdefault(j, {})
                for pr in props:
                    if pr not in row:
                        row[pr] = z_of.get(j, 0) if pr == "z" else STATE_REST.get(pr, 0.0)
    return out


def _scale_drawing(drawing: Dict[str, Any], jx: float, jy: float, sx: float, sy: float) -> Dict[str, Any]:
    """A part drawing squashed about its joint (a held scale_x / scale_y state: a lid seen from the front folds
    flat on its hinge). Unrotated ellipses / circles stay ellipses; other shapes become their outline points
    (polys, lines)."""
    from src.gallery.visuals import rigs as R
    out = dict(drawing)
    shapes = []
    for sh in drawing.get("shapes") or []:
        keep = {k: v for k, v in sh.items() if k in ("fill", "stroke", "opacity", "stroke_width", "width")}
        if sh.get("shape") in ("ellipse", "circle") and not sh.get("rotate"):
            rx = sh.get("rx", sh.get("r", 0.0))
            ry = sh.get("ry", sh.get("r", 0.0))
            shapes.append({"shape": "ellipse", "cx": jx + (sh["cx"] - jx) * sx, "cy": jy + (sh["cy"] - jy) * sy,
                           "rx": abs(rx * sx), "ry": abs(ry * sy), **keep})
            continue
        if sh.get("shape") == "poly" and sh.get("holes"):
            def sc(pp):
                return [[round(jx + (x - jx) * sx, 3), round(jy + (y - jy) * sy, 3)] for x, y in pp]
            shapes.append({"shape": "poly", "points": sc(sh["points"]), "holes": [sc(h) for h in sh["holes"]],
                           "smooth": bool(sh.get("smooth")), **keep})
            continue
        for pts, closed in R.shape_points(sh):
            q = [[round(jx + (x - jx) * sx, 3), round(jy + (y - jy) * sy, 3)] for x, y in pts]
            if closed and len(q) >= 3:
                shapes.append({"shape": "poly", "points": q, "smooth": False, **keep})
            elif not closed and len(q) >= 2:
                shapes.append({"shape": "line", "points": q, "smooth": False, **keep})
    out["shapes"] = shapes
    return out


def _shift_drawing(drawing: Dict[str, Any], dx: float, dy: float) -> Dict[str, Any]:
    """A part drawing moved by (dx, dy) rig px (a held state x / y offset). Paths become their outline points
    (polys, lines); smoothing kept."""
    from src.gallery.visuals import rigs as R
    out = dict(drawing)
    shapes = []
    for sh in drawing.get("shapes") or []:
        k = sh.get("shape")
        q = dict(sh)
        if k in ("ellipse", "circle"):
            q["cx"], q["cy"] = sh["cx"] + dx, sh["cy"] + dy
        elif k == "capsule":
            q["a"] = [sh["a"][0] + dx, sh["a"][1] + dy]
            q["b"] = [sh["b"][0] + dx, sh["b"][1] + dy]
        elif k in ("poly", "line"):
            q["points"] = [[round(x + dx, 3), round(y + dy, 3)] for x, y in sh["points"]]
            if sh.get("holes"):
                q["holes"] = [[[round(x + dx, 3), round(y + dy, 3)] for x, y in h] for h in sh["holes"]]
        elif k == "path":
            keep = {kk: v for kk, v in sh.items() if kk in ("fill", "stroke", "opacity", "stroke_width", "width")}
            for pts, closed in R.shape_points(sh):
                pp = [[round(x + dx, 3), round(y + dy, 3)] for x, y in pts]
                shapes.append({"shape": "poly" if closed else "line", "points": pp, "smooth": False, **keep})
            continue
        shapes.append(q)
    out["shapes"] = shapes
    for kind in ("image", "sprite"):
        if drawing.get(kind):
            pic = dict(drawing[kind])
            pic["at"] = [pic["at"][0] + dx, pic["at"][1] + dy]
            out[kind] = pic
    return out


def _shift_part(rig: Dict[str, Any], pid: str, dx: float, dy: float) -> None:
    """Part ``pid`` and everything hanging off it moved by (dx, dy) rig px (drawings, every swap drawing, joints):
    a state's x / y held as drawn."""
    kids: Dict[str, List[str]] = {}
    for p in rig["parts"]:
        if p.get("parent"):
            kids.setdefault(p["parent"], []).append(p["id"])
    by_id = {p["id"]: p for p in rig["parts"]}
    todo = [pid]
    while todo:
        p = by_id[todo.pop()]
        p["drawing"] = _shift_drawing(p["drawing"], dx, dy)
        if p.get("swaps"):
            p["swaps"] = {n: _shift_drawing(d, dx, dy) for n, d in p["swaps"].items()}
        p["joint"] = [p["joint"][0] + dx, p["joint"][1] + dy]
        todo += kids.get(p["id"], [])


# ── using states, views, variants ─────────────────────────────────────────

def _per_part(rig: Dict[str, Any], poseset: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    idx = _index(rig)
    out: Dict[str, Dict[str, Any]] = {}
    for j, props in poseset.items():
        for pid in idx.get(j, []):
            out.setdefault(pid, {}).update(props)
    return out


def state_names(rig: Dict[str, Any]) -> List[str]:
    return list((rig.get("states") or {}))


def view_drawing(part: Dict[str, Any], name: str, view: str, view_swap: str = "") -> str:
    """Drawing ``name`` of a part as seen in ``view``: "<name>@<view>" (stored "<name>_<view>"), else "<name>@<the
    view's own drawing name>", else ``name`` itself (its side drawing)."""
    sw = part.get("swaps") or {}
    for v in (view, view_swap):
        if v and name and f"{name}_{v}" in sw:
            return f"{name}_{v}"
    return name


def variant_drawing(part: Dict[str, Any], name: str, variant: str) -> str:
    if variant and name and f"{name}_{variant}" in (part.get("swaps") or {}):
        return f"{name}_{variant}"
    return name


def _state_set(rig: Dict[str, Any], key: str, view: str) -> Optional[Dict[str, Any]]:
    """The pose set of state ``key``; "<state>@<view>" (stored "<state>_<view>") wins in that view."""
    sets = rig.get("states") or {}
    if view and f"{key}_{view}" in sets:
        return sets[f"{key}_{view}"]
    return sets.get(key)


def _state_steps(rig: Dict[str, Any], key: str, view: str) -> Dict[str, Dict[str, float]]:
    """{part: {delay, arc, fade}} state ``key`` sets on how its parts get there."""
    out = {}
    for pid, props in _per_part(rig, _state_set(rig, key, view) or {}).items():
        row = {k: v for k, v in props.items() if k in C.ASSET_STATE_STEPS}
        if row:
            out[pid] = row
    return out


def state_clip(rig: Dict[str, Any], name: Any) -> Optional[Dict[str, Any]]:
    """A beat ``do "<state>"``: a held one-shot easing into that named state (None when the rig has no such state).
    In a character view the state's per-view set / drawings are used."""
    key = _snake(name)
    view = rig.get("_view") or ""
    poseset = _state_set(rig, key, view)
    if poseset is None:
        return None
    from src.gallery.visuals import motions as M
    chans: Dict[str, Dict[str, list]] = {}
    by_id = {p["id"]: p for p in rig["parts"]}
    for pid, props in _per_part(rig, poseset).items():
        p = by_id[pid]
        baked = p.get("baked") or {}
        for prop, x in props.items():
            if prop in C.ASSET_STATE_STEPS:
                continue
            if prop == "rotate":
                x -= baked.get("rotate", 0.0)
            elif prop in ("scale_x", "scale_y"):
                x = x / baked.get(prop, 1.0)
            elif prop in ("x", "y"):
                x = x - baked.get(prop, 0.0)
            elif prop == "swap":
                vs = baked.get("view_swap") or ""
                if isinstance(x, str) and "@" in x:
                    x = x.replace("@", "_")
                if x in ("", "plain"):
                    x = baked.get("variant") or ""
                else:
                    x = variant_drawing(p, x, baked.get("variant") or "")
                if x:
                    x = view_drawing(p, x, view, vs)
                elif vs:
                    x = vs
                else:
                    x = "plain" if baked.get("swap") else ""
            chans.setdefault(pid, {})[prop] = [[0, x]] if prop in M.STEP_PROPS else [[0, x], [1, x]]
    steps = _state_steps(rig, key, view)
    back = {n: _state_steps(rig, n, view) for n in rig.get("states") or {}
            if n != key and not _per_view_name(n, rig["states"])}
    back = {n: got for n, got in back.items() if got}
    clip, errors = M.validate_clip({"name": key, "kind": "once", "length": 1.0, "channels": chans, "hold": True,
                                    "blend": C.ASSET_STATE_SLOW_BLEND_SECONDS if steps or back else C.ASSET_STATE_BLEND_SECONDS,
                                    "description": f"state {key} of {rig.get('name') or 'the asset'}"})
    if steps or back:
        clip["steps"], clip["steps_back"] = steps, back
    return None if errors else clip


def bake(rig: Dict[str, Any], poseset: Dict[str, Dict[str, Any]], where: str, view: str = ""
         ) -> Tuple[Dict[str, Any], List[str]]:
    """The rig drawn in a pose set (rotate, swap, z, x / y in rig units become its rest; scale needs a beat).
    ``view``: the pose set is that view's: a part already showing a variant / state drawing takes that
    drawing's "@<view>" drawing, else keeps it (side drawing) rather than the view's plain drawing."""
    out = copy.deepcopy(rig)
    errors: List[str] = []
    if view and not out.get("_drawn_box"):
        from src.gallery.visuals.rigs import bounds  # keep the drawn view's box, so turning never changes the size
        out["_drawn_box"] = list(bounds(rig))
    by_id = {p["id"]: p for p in out["parts"]}
    for pid, props in _per_part(out, poseset).items():
        p = by_id[pid]
        baked = p.setdefault("baked", {})
        if "rotate" in props:
            p["rest"] = (p.get("rest") or 0.0) + props["rotate"]
            baked["rotate"] = baked.get("rotate", 0.0) + props["rotate"]
        sw = props.get("swap")
        if isinstance(sw, str) and "@" in sw:
            sw = sw.replace("@", "_")
        if isinstance(sw, str) and sw not in ("", "plain"):
            sw = variant_drawing(p, sw, baked.get("variant") or "")
        if sw:
            p["swaps"] = {**(p.get("swaps") or {})}
            p["swaps"].setdefault("plain", p["drawing"])
            if view:
                baked["view_swap"] = sw
                cur = baked.get("swap") if baked.get("swap") not in (None, "", "plain") else baked.get("variant")
                if cur:
                    sw = view_drawing(p, cur, view, sw)
            if sw == "plain":
                p["drawing"] = p["swaps"]["plain"]
            elif sw in p["swaps"]:
                p["drawing"] = p["swaps"][sw]
            baked["swap"] = sw
        if "z" in props:
            p["z"] = props["z"]
        if view and any(k in props for k in VIEW_PROPS):
            p["joint"] = [float(props.get("joint_x", p["joint"][0])), float(props.get("joint_y", p["joint"][1]))]
        for k in ("scale_x", "scale_y"):
            if k in props:
                want = max(C.ASSET_STATE_MIN_SCALE, props[k]) if props[k] >= 0 else min(-C.ASSET_STATE_MIN_SCALE,
                                                                                         props[k])
                rel = want / baked.get(k, 1.0)
                if abs(rel - 1.0) > 1e-6:
                    jx, jy = p["joint"]
                    sx, sy = (rel, 1.0) if k == "scale_x" else (1.0, rel)
                    p["drawing"] = _scale_drawing(p["drawing"], jx, jy, sx, sy)
                    p["swaps"] = {n: _scale_drawing(d, jx, jy, sx, sy) for n, d in (p.get("swaps") or {}).items()}
                baked[k] = want
        dx = float(props.get("x", baked.get("x", 0.0))) - baked.get("x", 0.0)
        dy = float(props.get("y", baked.get("y", 0.0))) - baked.get("y", 0.0)
        if dx or dy:
            u = float(out.get("unit") or 1.0)
            _shift_part(out, pid, dx * u, dy * u)
            baked["x"], baked["y"] = baked.get("x", 0.0) + dx, baked.get("y", 0.0) + dy
        if "scale" in props:
            errors.append(f"{where}: {pid} scale only plays in a beat (do the state); held as drawn here")
    if view:
        out["_view"] = view
    return out, errors


def apply_variant(rig: Dict[str, Any], choice: Any, where: str = "variant") -> Tuple[Dict[str, Any], List[str]]:
    """{param: value} -> the rig with those colours / drawings (rig variants first, then catalogue params)."""
    if choice in (None, "", {}):
        return rig, []
    if not isinstance(choice, dict):
        return rig, [f'{where}: {{"skin_tone": "dark", "hair": "red"}} (params: '
                     + ", ".join(sorted(set(rig.get("variants") or {}) | set(PARAM_SLOTS))) + ")"]
    out = copy.deepcopy(rig)
    errors: List[str] = []
    table = out.get("variants") or {}
    by_id = {p["id"]: p for p in out["parts"]}
    def _late(kv):
        pk, vk = _snake(kv[0]), _snake(kv[1])
        pk = pk if pk in table else PARAM_ALIASES.get(pk, pk)
        return pk not in table or (pk == "hair" and vk not in (table.get("hair") or {}))
    for param, value in sorted(choice.items(), key=_late):
        pk, vk = _snake(param), _snake(value)
        if pk not in table:
            pk = PARAM_ALIASES.get(pk, pk)
        if pk == "hair" and vk not in C.ASSET_HAIR_COLOURS and vk not in (table.get("hair") or {}):
            pk = "hair_style"
        spec = (table.get(pk) or {}).get(vk)
        if isinstance(spec, str):
            spec = (table.get(pk) or {}).get(spec) if spec != vk else None
            spec = spec if isinstance(spec, dict) else {}
        if spec is None and vk == "default" and pk in table:
            spec = {}
        if spec is not None:
            out["colours"].update(spec.get("colours") or {})
            for pid, name in (spec.get("swaps") or {}).items():
                p = by_id[pid]
                if name:
                    p["swaps"] = {"plain": p["drawing"], **p["swaps"]}
                    p["drawing"] = p["swaps"][name]
                    p.setdefault("baked", {})["variant"] = name
            continue
        if pk in PARAM_SLOTS:
            slot, colours = PARAM_SLOTS[pk]
            slot = slot or (out.get("asset") or {}).get("main") or next(iter(out["colours"]), "")
            colour = ((_swatch(out, vk) if pk == "colour" else None) or colours.get(vk)
                      or (str(value) if _HEX.match(str(value)) else None))
            if slot not in out["colours"]:
                errors.append(f"{where}.{param}: {out.get('name') or 'this rig'} has no {slot or 'colour'} slot")
            elif colour is None:
                errors.append(f"{where}.{param}: one of {', '.join(colours)} or #rrggbb" + _close(vk, colours))
            else:
                out["colours"][slot] = colour
                if slot + "_far" in out["colours"]:
                    out["colours"][slot + "_far"] = _shade(colour, 0.82)
                from src.gallery.visuals import rig_render as RR
                opts = RR.options(out)
                for tone in ("shade", "light"):
                    if f"{slot}_{tone}" in out["colours"] and RR._hex(colour):
                        out["colours"][f"{slot}_{tone}"] = RR.tone_of(colour, tone, opts)
                from src.gallery.visuals import rig_render as RR
                RR.coat(out, slot, colour)
            continue
        have = table.get(pk)
        if have:
            errors.append(f"{where}.{param}: one of {', '.join(k for k in have if k != 'default')}" + _close(vk, have))
        else:
            errors.append(f"{where}.{param}: no such variant; params: "
                          + ", ".join(sorted(set(table) | set(PARAM_SLOTS))) + _close(pk, set(table) | set(PARAM_SLOTS)))
    _hair_contrast(out, {_snake(k): _snake(x) for k, x in choice.items()})
    return out, errors


def _lum(hexcol: Any) -> Optional[float]:
    if not (isinstance(hexcol, str) and _HEX.match(hexcol)):
        return None
    h = hexcol.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    lin = [(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4) for c in (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _hair_contrast(rig: Dict[str, Any], choice: Dict[str, str]) -> None:
    """A skin_tone with no hair colour asked for: hair that would merge with the skin (dark curls on dark skin read
    as one ball) turns black, its explicit tones with it."""
    cols = rig.get("colours") or {}
    if "skin_tone" not in choice or choice.get("hair_colour") or choice.get("hair") in C.ASSET_HAIR_COLOURS:
        return
    ls, lh = _lum(cols.get("skin")), _lum(cols.get("hair"))
    if ls is None or lh is None or (max(ls, lh) + 0.05) / (min(ls, lh) + 0.05) >= C.ASSET_HAIR_SKIN_CONTRAST:
        return
    black = C.ASSET_HAIR_COLOURS["black"]
    if (max(ls, _lum(black)) + 0.05) / (min(ls, _lum(black)) + 0.05) <= (max(ls, lh) + 0.05) / (min(ls, lh) + 0.05):
        return
    cols["hair"] = black
    from src.gallery.visuals import rig_render as RR
    for tone in ("shade", "light"):
        if f"hair_{tone}" in cols:
            cols[f"hair_{tone}"] = RR.tone_of(black, tone, RR.options(rig))


def _swatch(rig: Dict[str, Any], word: str) -> Optional[str]:
    """A colour word as the asset style's own swatch ("green" -> the sheet's accent_green / green), so a colour
    param stays inside the style's palette; None when the sheet has none."""
    style = (rig.get("asset") or {}).get("style")
    if not style or not word:
        return None
    from src.gallery.visuals import asset_styles as ST
    sw = ((ST.load(style) or {}).get("palette") or {}).get("swatches") or {}
    return sw.get(word) or sw.get(f"accent_{word}")


def _shade(hexcol: str, k: float) -> str:
    h = hexcol.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c * k))) for c in (r, g, b))


def prepare(rig: Dict[str, Any], fields: Dict[str, Any], where: str
            ) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """A character's ``variant`` / ``view`` / ``state`` on its rig (the cached rig is never changed).
    (rig, errors, notes)."""
    errors: List[str] = []
    notes: List[str] = []
    if fields.get("variant") not in (None, "", {}):
        rig, errs = apply_variant(rig, fields["variant"], where + ".variant")
        errors += errs
    # Variant, then state, then view (a view keeps the variant / state drawing and takes its
    # "<drawing>@<view>" form; a state's "<state>@<view>" set wins in that view)
    drawn = (rig.get("asset") or {}).get("drawn", "side")
    view = _snake(fields.get("view")) if fields.get("view") not in (None, "") else ""
    if view == drawn:
        view = ""
    for key, table in (("state", "states"), ("view", "views")):
        v = fields.get(key)
        if v in (None, ""):
            continue
        name = _snake(v)
        sets = rig.get(table) or {}
        if key == "view" and name == drawn:
            continue
        if name not in sets:
            have = list(dict.fromkeys([s for s in sets if key == "view" or not _per_view_name(s, sets)] + (
                [drawn] if key == "view" else [])))
            errors.append(f"{where}.{key}: {rig.get('name') or 'this rig'} has "
                          + (f"{table}: {', '.join(have)}" if have else f"no {table}") + _close(name, have))
            continue
        pset = _state_set(rig, name, view) if key == "state" else sets[name]
        rig, held = bake(rig, pset, f"{where}.{key}", view=name if key == "view" else "")
        if key == "state":
            rig["_state"] = name
        notes += held
    return rig, errors, notes


def _per_view_name(name: str, sets: Dict[str, Any]) -> bool:
    """A "<state>@<view>" entry (stored "<state>_<view>") of a state that exists on its own."""
    return any(name == f"{base}_{v}" for base in sets for v in VIEWS + ("tq",) if base != name)


def fit_box(rig: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """The box that sizes the rig in a frame: its drawn view's bounds when a view is baked in (a front view is
    narrower, and frame fit by its own box drew it ~1.5x bigger), else its bounds."""
    box = rig.get("_drawn_box")
    if isinstance(box, (list, tuple)) and len(box) == 4:
        return tuple(float(x) for x in box)
    if any("drawing" not in p for p in rig.get("parts") or []):
        from src.gallery.visuals.rigs import validate_rig
        got, errs = validate_rig(copy.deepcopy(rig))
        if errs:
            raise ValueError("rig: " + "; ".join(errs[:3]))
        rig = got
    from src.gallery.visuals.rigs import bounds
    x0, y0, x1, y1 = bounds(rig)
    g = ((rig.get("asset") or {}).get("ground") or [0.0, y1])[1]
    return x0, y0, x1, max(y1, g)


def real_height_cm(rig: Dict[str, Any]) -> Optional[float]:
    sz = (rig.get("asset") or {}).get("size_cm") or {}
    if sz.get("h"):
        return sz["h"]
    if sz.get("w"):
        x0, y0, x1, y1 = fit_box(rig)
        return sz["w"] * max(1.0, y1 - y0) / max(1.0, x1 - x0)
    return None


def relative_sizes(rigs: Dict[str, Dict[str, Any]]) -> Dict[str, float]:
    """{id: size multiplier} so assets with real sizes keep their real ratio (the tallest = 1); rigs without
    size_cm keep their own size."""
    real = {}
    for cid, rig in rigs.items():
        cm = real_height_cm(rig)
        if cm:
            x0, y0, x1, y1 = fit_box(rig)
            real[cid] = (cm, max(1.0, y1 - y0))
    if len(real) < 2:
        return {}
    ref = max(real, key=lambda k: real[k][0])
    cm_ref, px_ref = real[ref]
    return {cid: (cm / cm_ref) * (px_ref / px) for cid, (cm, px) in real.items()}


def check(rig: Dict[str, Any]) -> List[str]:
    """What an asset still lacks (template joints, views, size, ground contact, states): the self-check list."""
    out: List[str] = []
    meta = rig.get("asset") or {}
    tpl_name = template_of(rig)
    tpl = TEMPLATES[tpl_name]
    have = set(_index(rig))
    miss = [j for j in tpl["required"] if j not in have]
    if miss:
        out.append(f"template {tpl_name}: missing joints {', '.join(miss)} (std names, so motions retarget)")
    for group in tpl.get("one_of", ()):
        if not any(j in have for j in group):
            out.append(f"template {tpl_name}: needs one of {', '.join(group)}")
    plans = plans_of(tpl_name)
    if plans and not meta.get("plan"):
        out.append(f"asset.plan missing: the {tpl_name} body plan, one of {', '.join(plans)} (default gaits follow "
                   "it)")
    elif meta.get("plan") and meta["plan"] not in plans:
        out.append(f"asset.plan {meta['plan']}: not a {tpl_name} plan" + (f"; one of {', '.join(plans)}" if plans
                                                                         else " (this template has none)"))
    std_miss = [j for j in standard_joints(rig) if j not in have and j not in miss]
    if std_miss:
        out.append(f"plan {plan_of(rig) or tpl_name}: missing standard joints {', '.join(std_miss)} (keep every "
                   "standard joint, a tiny or empty drawing where the part is hardly seen, so every clip finds it)")
    bad_tones = sorted({str(c) for p in rig.get("parts") or [] for d in [p.get("drawing") or {}] + list(
        (p.get("swaps") or {}).values()) for sh in d.get("shapes") or [] for c in (sh.get("fill"), sh.get("stroke"))
        if isinstance(c, str) and c.startswith("$") and "." in c and c.split(".", 1)[1] not in ("shade", "light")})
    front = (rig.get("views") or {}).get("front") or {}
    by_std = {p.get("std") or p["id"]: p["id"] for p in rig.get("parts") or []}
    for a, b in (("foot_r", "foot_l"), ("hand_r", "hand_l"), ("leg_upper_r", "leg_upper_l")):
        pa, pb = (front.get(by_std.get(k, "")) if isinstance(front, dict) else None for k in (a, b))
        xa = pa.get("joint_x") if isinstance(pa, dict) else None
        xb = pb.get("joint_x") if isinstance(pb, dict) else None
        if isinstance(xa, (int, float)) and isinstance(xb, (int, float)) and xa > xb + 0.5:
            out.append(f"front view: {a} is on the viewer's right of {b}; the near side (_r) goes on the viewer's "
                       "left in every style (it faces the viewer)")
            break
    if bad_tones:
        out.append(f"colour tones {', '.join(bad_tones[:4])}: a slot takes .shade or .light only (or its own slot)")
    for k in ("id", "style", "kind", "size_cm"):
        if not meta.get(k):
            out.append(f"asset.{k} missing")
    drawn = meta.get("drawn", "side")
    views = set(rig.get("views") or {}) | {drawn}
    want_drawn, want_views = required_views(rig)
    if drawn != want_drawn:
        out.append(f"drawn {drawn}: every style draws this item {want_drawn} (asset templates / items table); "
                   f"draw the main drawing {want_drawn} and the others as views")
    lack = [v for v in want_views if v not in views]
    if lack:
        out.append(f"views missing: {', '.join(lack)} (every style of this item has {', '.join(want_views)})")
    if tpl.get("states") and not rig.get("states"):
        out.append("hinged object without states (e.g. open / closed)")
    out += colour_slot_issues(rig)
    out += state_pair_issues(rig)
    out += state_ground_issues(rig)
    out += state_look_issues(rig)
    out += hue_issues(rig)
    x0, y0, x1, y1 = fit_box(rig)
    _gx, gy = meta.get("ground") or [0.0, y1]
    if (meta.get("ground") or rig.get("kind") != "plant") and abs(gy) > C.ASSET_GROUND_TOLERANCE * max(1.0, y1 - y0):
        out.append(f"ground contact at y {gy:g}: draw it so the contact is at y 0 (the ground line)")
    sz = meta.get("size_cm") or {}
    if sz.get("h") and sz.get("w") and y1 > y0 and x1 > x0:
        want, got = sz["w"] / sz["h"], (x1 - x0) / (y1 - y0)
        tol = C.ASSET_SIZE_RATIO_TOLERANCE
        if meta.get("style"):
            from src.gallery.visuals import asset_styles as ST
            tol = float(((ST.load(meta["style"]) or {}).get("detail") or {}).get("size_tolerance") or tol)
        if abs(got / want - 1) > tol:
            out.append(f"size_cm w / h = {want:.2f} but the drawing is {got:.2f} wide per height: redraw it, or "
                       f"set w to about {sz['h'] * got:.0f}")
    if meta.get("emoji") or meta.get("name") or meta.get("id"):
        from src.gallery.visuals import emoji_catalogue as EC
        item = EC.find(meta.get("name") or meta.get("id"))
        for param in (item or {}).get("params") or {}:
            if param in ("view", "state"):
                want = (item["params"][param])
                got = rig.get("views" if param == "view" else "states") or {}
                lack = [w for w in want if _snake(w) not in got and _snake(w) != drawn]
                if lack:
                    out.append(f"catalogue {param}s not drawn: {', '.join(lack)}")
            elif param in PARAM_SLOTS:
                slot = PARAM_SLOTS[param][0] or meta.get("main") or next(iter(rig.get("colours") or {}), "")
                if param not in (rig.get("variants") or {}) and slot not in (rig.get("colours") or {}):
                    out.append(f"catalogue param {param}: needs a {slot or 'colour'} slot or a variants entry")
            elif param not in (rig.get("variants") or {}) and param not in ("facing", "members", "variant"):
                out.append(f"catalogue param {param} ({', '.join(item['params'][param])}): no variants entry")
    if meta.get("kind") in C.FACE_ASSET_KINDS:
        from src.gallery.visuals import face_rig as FR
        out += FR.contract_issues(rig)
    return out + view_gaps(rig) + variant_issues(rig)


def variant_issues(rig: Dict[str, Any]) -> List[str]:
    """Every value of every variant applies alone without an error or a crash (a value literally named ``default``
    was once read as the default pointer and crashed the render)."""
    out: List[str] = []
    for param, vals in (rig.get("variants") or {}).items():
        for value in vals or {}:
            try:
                _r, errs = apply_variant(rig, {param: value})
            except Exception as e:  # noqa: BLE001  # a crash is the finding
                errs = [f"crashes ({type(e).__name__}: {e})"]
            if errs:
                out.append(f"variant {param} {value}: {errs[0]}")
    return out


_ITEMS: Dict[str, Any] = {"mt": None, "rows": {}}


def item_rows() -> Dict[str, Dict[str, Any]]:
    """``ASSET_ITEMS_FILE`` rows {item id: {hue, colours, drawn, views}} (mtime-cached; {} when missing)."""
    try:
        mt = os.stat(C.ASSET_ITEMS_FILE).st_mtime_ns
    except OSError:
        return {}
    with _LOCK:
        if _ITEMS["mt"] == mt:
            return _ITEMS["rows"]
    data = _read_meta(C.ASSET_ITEMS_FILE) or {}
    rows = {_snake(k): v for k, v in (data.get("items") or {}).items() if isinstance(v, dict)}
    with _LOCK:
        _ITEMS.update(mt=mt, rows=rows)
    return rows


def set_item_row(item_id: str, row: Optional[Dict[str, Any]], *, merge: bool = True,
                 append: bool = False, path: Optional[str] = None) -> Dict[str, Any]:
    """Add / change (``merge``: keys over the old row; None values drop a key; ``append``: a list adds its
    new entries to the row's list) or, with ``row`` None, remove one
    items-table row. Parallel builders each write a row: the read-change-write runs under an exclusive lock
    on a side file (``ASSET_ITEMS_LOCK``) and lands by an atomic replace, so no writer drops another's row.
    Returns the stored row ({} when removed)."""
    import fcntl
    import tempfile
    lock = (path + ".lock") if path else C.ASSET_ITEMS_LOCK
    path = path or C.ASSET_ITEMS_FILE
    key = _snake(item_id)
    if not _ID.match(key):
        raise ValueError(f"item id {item_id!r}: lower-case letters, digits, _")
    bad = hue_words_unknown((row or {}).get("hues"))
    if bad:
        raise ValueError(f"hues {', '.join(map(repr, bad))} not a hue family; use "
                         + ", ".join(hue_words()) + " (a tone such as cream / gold / tan: its family, and say the "
                         "tone in \"colours\")")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(lock, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            data = _read_meta(path) or {}
            items = data.setdefault("items", {})
            if row is None:
                items.pop(key, None)
                got: Dict[str, Any] = {}
            else:
                old = items.get(key) or {}
                if append:
                    row = {k: old[k] + [x for x in v if x not in old[k]]
                           if isinstance(v, list) and isinstance(old.get(k), list) else v for k, v in row.items()}
                got = {**old, **row} if merge or append else dict(row)
                got = {k: v for k, v in got.items() if v is not None}
                items[key] = got
            fd, tmp = tempfile.mkstemp(prefix=".items-", suffix=".json", dir=os.path.dirname(path) or ".")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
            os.replace(tmp, path)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)
    return got


def hue_words() -> List[str]:
    """The hue family words an items row may use (colour words + neutral)."""
    return list(dict.fromkeys(list(C.ASSET_COLOUR_WORDS) + list(NEUTRAL_HUES)))


def hue_words_unknown(hues: Any) -> List[str]:
    """Hue words of a row's ``hues`` outside :func:`hue_words` ([] when none or not a list)."""
    if not isinstance(hues, list):
        return [] if hues is None else [str(hues)]
    known = set(hue_words())
    return [str(h) for h in hues if str(h) not in known]


def row_lacks(item_id: Any, row: Optional[Dict[str, Any]] = None) -> List[str]:
    """What an items-table row of an item outside the emoji catalogue still needs for the asset prompt (name, kind,
    group; a saved pack can supply them); [] for catalogue items."""
    from src.gallery.visuals import emoji_catalogue as EC
    iid = _snake(item_id)
    if EC.find(iid):
        return []
    row = row if row is not None else item_row(iid)
    pack = _find(iid, any_state=True)[0] or {}
    return [k for k in ("name", "kind", "group") if not (row or {}).get(k) and not pack.get(
        "cldr" if k == "name" else k)]


def item_row(rig_or_id: Any) -> Dict[str, Any]:
    iid = rig_or_id if isinstance(rig_or_id, str) else ((rig_or_id or {}).get("asset") or {}).get("id")
    return item_rows().get(_snake(iid or ""), {})


def required_views(rig_or_id: Any, template: str = "") -> Tuple[str, Tuple[str, ...]]:
    """(drawn view, required views) of an item: its items-table row, else its kind template's; the same for every
    style."""
    tpl = TEMPLATES.get(template or (template_of(rig_or_id) if isinstance(rig_or_id, dict) else ""),
                        TEMPLATES["object_rigid"])
    row = item_row(rig_or_id)
    cat = _catalogue_views(rig_or_id)
    own = tpl.get("drawn", "side")
    swap = bool(cat) and not set(cat) & set(tpl["views"]) and own not in cat
    drawn = _snake(row.get("drawn") or "") or (cat[0] if swap else own)
    views = tuple(_snake(v) for v in row.get("views") or ()) or (
        tuple(cat) if swap else tuple(dict.fromkeys(tuple(tpl["views"]) + tuple(cat))))
    if drawn not in views:
        views = (drawn,) + views
    return drawn, views


def _catalogue_views(rig_or_id: Any) -> Tuple[str, ...]:
    """The views the emoji catalogue's ``view`` param asks for (the check's "catalogue views not drawn"), when none
    / not a catalogue item."""
    iid = rig_or_id if isinstance(rig_or_id, str) else ((rig_or_id or {}).get("asset") or {}).get("id")
    if not iid:
        return ()
    from src.gallery.visuals import emoji_catalogue as EC
    try:
        item = EC.find(iid)
    except Exception:
        return ()
    return tuple(_snake(v) for v in ((item or {}).get("params") or {}).get("view") or () if _snake(v) in VIEWS)


def is_water_craft(rig: Dict[str, Any]) -> bool:
    """A boat / ship / raft (asset subgroup transport-water or a water-craft tag; generic, not one item)."""
    meta = (rig or {}).get("asset") or {}
    if _snake(meta.get("subgroup") or "") == "transport_water":
        return True
    tags = {_snake(t) for t in meta.get("tags") or ()}
    return bool(tags & set(C.ASSET_WATER_TAGS))


NEUTRAL_HUES = ("neutral", "grey", "gray", "black", "white", "silver")


def item_hues(rig_or_id: Any) -> List[str]:
    """The hue families an item's main colour may come from (items table ``hues``); each style picks its own tone
    inside one."""
    return [_snake(h) for h in item_row(rig_or_id).get("hues") or () if _snake(h)]


def hue_family(col: str) -> str:
    """The family a colour belongs to: "neutral" (low saturation, near white / black) or the nearest colour word
    within ``ASSET_HUE_TOLERANCE`` degrees ("" when none is that close)."""
    import colorsys
    if not (isinstance(col, str) and _HEX.match(col) and len(col) == 7):
        return ""
    h, lt, sat = colorsys.rgb_to_hls(*[int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    if sat <= C.ASSET_NEUTRAL_SATURATION or lt >= 0.9 or lt <= 0.12:
        return "neutral"
    best, gap = "", 999.0
    for word, ref in C.ASSET_COLOUR_WORDS.items():
        rh, rl, rs = colorsys.rgb_to_hls(*[int(ref[i:i + 2], 16) / 255 for i in (1, 3, 5)])
        if rs <= C.ASSET_NEUTRAL_SATURATION:
            continue
        g = abs(h - rh) * 360
        g = min(g, 360 - g)
        if g < gap:
            best, gap = word, g
    return best if gap <= C.ASSET_HUE_TOLERANCE else ""


def _in_family(col: str, want: str) -> bool:
    import colorsys
    if want in NEUTRAL_HUES:
        return hue_family(col) == "neutral"
    ref = C.ASSET_COLOUR_WORDS.get(want)
    if not ref or hue_family(col) in ("", "neutral"):
        return False
    h = colorsys.rgb_to_hls(*[int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)])[0]
    rh = colorsys.rgb_to_hls(*[int(ref[i:i + 2], 16) / 255 for i in (1, 3, 5)])[0]
    gap = abs(h - rh) * 360
    return min(gap, 360 - gap) <= C.ASSET_HUE_TOLERANCE


def hue_issues(rig: Dict[str, Any]) -> List[str]:
    """The main colour against the item's hue families (items table ``hues``): within ``ASSET_HUE_TOLERANCE``
    degrees of one listed colour word, or a neutral (low saturation) for grey / black / white / silver /
    neutral. The style picks the tone; the table only bounds the family."""
    want = item_hues(rig)
    meta = rig.get("asset") or {}
    col = (rig.get("colours") or {}).get(meta.get("main") or "", "")
    if not want or not (isinstance(col, str) and _HEX.match(col) and len(col) == 7):
        return []
    if any(_in_family(col, w) for w in want):
        return []
    return [f"main colour {col} ({hue_family(col) or 'no family'}) is outside this item's hue families "
            f"{' / '.join(want)}; pick this style's tone inside one of them ({item_row(rig).get('colours') or ''})"
            " (items table)"]


def state_pair_issues(rig: Dict[str, Any]) -> List[str]:
    """Every state change a -> b (each ordered pair, in the drawn view and each view with its own state sets) must
    end where b drawn alone ends: same turn, drawing, squash and depth for every part. Names the first few
    that do not."""
    states = rig.get("states") or {}
    bases = [n for n in states if not _per_view_name(n, states)]
    if len(bases) < 2:
        return []
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import rigs as R
    tol = C.ASSET_STATE_PAIR_TOLERANCE

    def box(drawing, jx, jy, sx, sy):
        pts = [(jx + (x - jx) * sx, jy + (y - jy) * sy) for pp, _c in R._all_points(drawing) for x, y in pp]
        if not pts:
            return (0.0, 0.0, 0.0, 0.0)
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    bad: List[str] = []
    big: List[str] = []
    views = [""] + [v for v, ps in (rig.get("views") or {}).items() if any(f"{b}_{v}" in states for b in bases)
                    or any(isinstance(pp, dict) and ("scale_x" in pp or "scale_y" in pp)
                           for pp in (ps or {}).values())]
    for view in views:
        ends = {}
        for b in bases:
            got, errs, _n = prepare(rig, {"state": b, **({"view": view} if view else {})}, "check")
            if errs:
                return []
            ends[b] = got
        for a in bases:
            start = ends[a]
            for b in bases:
                if a == b:
                    continue
                clip = state_clip(start, b)
                if clip is None:
                    continue
                pose, _root = M.sample(M.retarget(clip, start), 1.0, clip["length"], M.param_env(clip, {}))
                want = {p["id"]: p for p in ends[b]["parts"]}
                par = {p["id"]: p.get("parent") for p in start["parts"]}
                unit = start.get("unit") or 1.0

                def moved(pid):
                    mx = my = 0.0
                    while pid:
                        mx += float((pose.get(pid) or {}).get("x", 0.0)) * unit
                        my += float((pose.get(pid) or {}).get("y", 0.0)) * unit
                        pid = par.get(pid)
                    return mx, my
                for p in start["parts"]:
                    q = want.get(p["id"])
                    if q is None:
                        continue
                    pr = pose.get(p["id"]) or {}
                    sw = pr.get("swap")
                    d = p["drawing"] if not sw else (p.get("swaps") or {}).get(sw, p["drawing"])
                    if sw == "plain":
                        d = (p.get("swaps") or {}).get("plain", p["drawing"])
                    jx, jy = p["joint"]
                    got_box = box(d, jx, jy, float(pr.get("scale_x", 1.0)), float(pr.get("scale_y", 1.0)))
                    mx, my = moved(p["id"])
                    if any(got_box):
                        got_box = (got_box[0] + mx, got_box[1] + my, got_box[2] + mx, got_box[3] + my)
                    want_box = box(q["drawing"], jx, jy, 1.0, 1.0)
                    why = []
                    if abs(p["rest"] + float(pr.get("rotate", 0.0)) - q["rest"]) > tol:
                        why.append(f"turn {p['rest'] + float(pr.get('rotate', 0.0)):g} vs {q['rest']:g}")
                    if any(abs(g - w) > tol for g, w in zip(got_box, want_box)):
                        why.append("drawing / squash")
                    for k in ("scale_x", "scale_y"):
                        if abs(float(pr.get(k, 1.0))) > C.ASSET_STATE_MAX_SCALE:
                            big.append(f"{a} -> {b}{f' ({view})' if view else ''}: {p['id']} {k} "
                                       f"{float(pr[k]):.3g}")
                    if float(pr.get("z", p.get("z", 0))) != float(q.get("z", 0)):
                        why.append("depth")
                    if why:
                        bad.append(f"{a} -> {b}{f' ({view})' if view else ''}: {p['id']} {', '.join(why)}")
                        break
    out = []
    if big:
        out.append(f"states: a change grows a part more than {C.ASSET_STATE_MAX_SCALE:g}x (the scene's limit): "
                   f"{'; '.join(dict.fromkeys(big[:4]))}; draw the part at its biggest and squash it in the other "
                   "state (scale_x 0.25), never stretch a thin drawing")
    if bad:
        out.append(f"states: a change does not end where the state drawn alone does: {'; '.join(bad[:4])} (every "
                   "state sets every part any state moves)")
    return out


def state_ground_issues(rig: Dict[str, Any]) -> List[str]:
    """An object held in each state still stands on the ground (a state that turns the root or the part it rests
    on, scissors closing, lifts it off or sinks it): names the states whose lowest point is off y 0 by more
    than ``ASSET_GROUND_TOLERANCE`` of the height. Floating items (asset ground) skip."""
    meta = rig.get("asset") or {}
    states = rig.get("states") or {}
    if meta.get("ground") or template_of(rig) not in ("object_rigid", "object_hinged") or not states:
        return []
    from src.gallery.visuals import rig_render as RR
    from src.gallery.visuals import rigs as R
    bad = []
    for st in [n for n in states if not _per_view_name(n, states)]:
        got, errs, _n = prepare(rig, {"state": st}, "check")
        if errs:
            return []
        T = R.pose_transforms(got, {})
        ys = [R.apply(T[p["id"]], x, y)[1] for p in got["parts"] if p["id"] in T and not p.get("emit")
              and not RR._unlined(p) for pp, _c in R._all_points(p["drawing"]) for x, y in pp]
        if not ys:
            continue
        h = max(1.0, max(ys) - min(ys))
        if max(ys) < -C.ASSET_GROUND_TOLERANCE * h or max(ys) > 2 * C.ASSET_GROUND_TOLERANCE * h:
            bad.append(f"{st} {'floats' if max(ys) < 0 else 'sinks'} {abs(max(ys)):.0f} px")
    if not bad:
        return []
    return [f"states off the ground: {'; '.join(bad[:4])} (a state that turns the root or the part it rests on "
            "also sets the root part's y, in rig units, so the lowest point stays on y 0)"]


def colour_slot_issues(rig: Dict[str, Any]) -> List[str]:
    """Shapes filled or stroked with a ``$slot`` the rig's colours lack (drawn in the text colour: black)."""
    cols = set(rig.get("colours") or {}) | {"ink"}
    lack: Dict[str, str] = {}
    for p in rig.get("parts") or []:
        for d in [p.get("drawing") or {}, *(p.get("swaps") or {}).values()]:
            for sh in d.get("shapes") or []:
                for c in (sh.get("fill"), sh.get("stroke")):
                    slot = c[1:].partition(".")[0] if isinstance(c, str) and c.startswith("$") else ""
                    if slot and slot not in cols:
                        lack.setdefault(slot, p["id"])
    if not lack:
        return []
    return ["no colour slot " + ", ".join(f"${s} (part {pid})" + _close(s, cols) for s, pid in sorted(lack.items()))
            + f": it would draw black; slots: {', '.join(sorted(cols - {'ink'})) or 'none'}"]


def _state_look(rig: Dict[str, Any]) -> Dict[str, Any]:
    return {p["id"]: (p["drawing"], round(p.get("rest") or 0.0, 3), p.get("z"), [round(x, 3) for x in p["joint"]])
            for p in rig["parts"]}


def state_look_issues(rig: Dict[str, Any]) -> List[str]:
    """States that change nothing or too much: two states drawn alike in every view (a short name beside its long
    one, open / open_flag_up, is an alias), a drawing (a swap, a glow) that no state, view or variant shows,
    a state that grows the drawing past ASSET_STATE_MAX_GROW."""
    from src.gallery.visuals import rigs as R
    out: List[str] = []
    states = rig.get("states") or {}
    bases = [n for n in states if not _per_view_name(n, states)]
    looks: Dict[str, List[Any]] = {}
    x0, y0, x1, y1 = fit_box(rig)
    big = []
    for b in bases:
        looks[b] = []
        for view in ["", *(rig.get("views") or {})]:
            got, errs, _n = prepare(rig, {"state": b, **({"view": view} if view else {})}, "check")
            if errs:
                return []
            looks[b].append(_state_look(got))
            if not view:
                a0, b0, a1, b1 = R.bounds(got)
                k = max((a1 - a0) / max(1.0, x1 - x0), (b1 - b0) / max(1.0, y1 - y0))
                if k > C.ASSET_STATE_MAX_GROW:
                    big.append(f"{b} {k:.1f}x")
    if big:
        out.append(f"states: {', '.join(big[:4])} the rest drawing's size: state x / y are rig units (1 = the rig's "
                   "unit, tens of px), a drawing-px offset is \"40px\" (in_px(40))")
    same = [f"{a} and {b}" for i, a in enumerate(bases) for b in bases[i + 1:]
            if looks[a] == looks[b] and not a.startswith(b + "_") and not b.startswith(a + "_")]
    if same:
        out.append(f"states: {'; '.join(same[:4])} draw the same in every view: one of them lost its swap, turn or "
                   "glow, or is not needed")
    shown: Dict[str, set] = {}
    for ps in [*states.values(), *(rig.get("views") or {}).values()]:
        for pid, props in _per_part(rig, ps).items():
            if props.get("swap"):
                shown.setdefault(pid, set()).add(_snake(props["swap"].replace("@", "_")))
    for vals in (rig.get("variants") or {}).values():
        for spec in vals.values():
            for pid, name in ((spec or {}).get("swaps") or {}).items() if isinstance(spec, dict) else ():
                shown.setdefault(pid, set()).add(name)
    for pid, names in _clip_swaps(rig).items():
        shown.setdefault(pid, set()).update(names)
    dead = []
    for p in rig.get("parts") or []:
        if _clip_drawn(p):
            continue
        names = shown.get(p["id"], set())
        dead += [f"{p['id']}:{n}" for n, d in (p.get("swaps") or {}).items() if n != "plain" and d.get("shapes")
                 and d["shapes"] != (p.get("drawing") or {}).get("shapes") and n not in names and not any(n.startswith(x + "_") for x in names)]
    if dead:
        out.append(f"drawings nothing shows: {', '.join(dead[:6])}: name each in a state, a view, a variant or a verb's clip (a glow: "
                   "r.glow(..., states=(\"on\",)) names its state), or drop it")
    return out


def state_picture_issues(views: List[Dict[str, Any]]) -> List[str]:
    """States whose pictures are the same in every view (one {state: picture} per view): their drawing lies hidden
    behind another part. A short name beside its long one is an alias."""
    import numpy as np

    def same(a, b) -> bool:
        if a.size != b.size:
            return False
        d = np.abs(np.asarray(a).astype(int) - np.asarray(b).astype(int)).max(axis=2) > 12
        return bool(d.mean() < C.ASSET_STATE_SAME_SHARE)

    names = list(views[0]) if views else []
    got = [f"{a} and {b}" for i, a in enumerate(names) for b in names[i + 1:]
           if not a.startswith(b + "_") and not b.startswith(a + "_")
           and all(a in v and b in v and same(v[a], v[b]) for v in views)]
    out = [f"states: {'; '.join(got[:4])} look the same in every view: the part that changes is hidden behind "
           "another (raise its z; r.glow(..., z=2) for a light inside a body)"] if got else []
    lit = next((n for n in names if n in C.ASSET_LIT_STATES), "")
    dark = next((n for n in names if n in C.ASSET_DARK_STATES), "")
    faint = []
    for i, v in enumerate(views if lit and dark else ()):
        if lit in v and dark in v and v[lit].size == v[dark].size:
            a, b = (np.asarray(v[n].convert("RGBA")).astype(int) for n in (lit, dark))
            share = (np.abs(a - b).max(axis=2) > 24).sum() / max(1, (b[..., 3] > 60).sum())
            if share < C.ASSET_LIT_MIN_SHARE:
                faint.append("the drawn view" if i == 0 else f"view {i + 1}")
    if faint and not got:
        out.append(f"states: {lit} hardly differs from {dark} in {', '.join(faint)}: its light does not show (a glow for "
                   "that view: r.glow(..., view=\"front\", z=3); a bigger radius; r.beam for a headlight)")
    return out


def _clip_swaps(rig: Dict[str, Any]) -> Dict[str, set]:
    """{part: drawings a saved verb's own clip shows on this kind of body}."""
    from src.gallery.visuals import verbs as VB
    idx, out = _index(rig), {}
    for entry in VB.table().values():
        clip = entry.get("clip") or {}
        for j, props in {**(clip.get("channels") or {}), **((clip.get("by_kind") or {}).get(rig.get("kind")) or {})}.items():
            keys = props.get("swap") if isinstance(props, dict) else None
            for k in keys if isinstance(keys, list) else ():
                if isinstance(k, (list, tuple)) and len(k) > 1 and k[1]:
                    for pid in idx.get(j, []):
                        out.setdefault(pid, set()).add(_snake(k[1]))
    return out


def _clip_drawn(p: Dict[str, Any]) -> bool:
    """Parts whose drawings the engine swaps by itself: faces, wings."""
    std = str(p.get("std") or p["id"])
    return std.startswith(("eye_", "brow_", "pupil_", "wing_")) or std in ("mouth", "jaw")


def view_gaps(rig: Dict[str, Any]) -> List[str]:
    """Variant / state drawings and state turns with no form for a declared view (the view would show the side
    drawing, or a side-view turn, on a front-view part)."""
    out: List[str] = []
    by_id = {p["id"]: p for p in rig.get("parts") or []}
    states = rig.get("states") or {}
    own = {}
    for param, vals in (rig.get("variants") or {}).items():
        for value, spec in vals.items():
            for pid, name in ((spec or {}).get("swaps") or {}).items() if isinstance(spec, dict) else ():
                if name and name != "plain":
                    own.setdefault(pid, {})[name] = f"variant {param} {value}"
    bases = [s for s in states if not _per_view_name(s, states)]
    for st in bases:
        for pid, props in _per_part(rig, states[st]).items():
            if props.get("swap") not in (None, "", "plain"):
                own.setdefault(pid, {})[props["swap"]] = f"state {st}"
    for view, ps in (rig.get("views") or {}).items():
        swapped = {pid: props["swap"] for pid, props in _per_part(rig, ps).items() if props.get("swap")}
        lack = [f"{pid}:{name} ({src})" for pid, names in own.items() if pid in swapped
                for name, src in names.items() if view_drawing(by_id[pid], name, view, swapped[pid]) == name]
        if lack:
            out.append(f"view {view}: no {view} drawing for {', '.join(lack[:6])} (draw \"<drawing>@{view}\"; "
                       "else the side drawing shows in that view)")
        turns = [st for st in bases if any(
            props.get("rotate") and pid in swapped for pid, props in _per_part(rig, states.get(f"{st}_{view}",
                                                                                            states[st])).items())]
        if turns:
            out.append(f"view {view}: state {', '.join(turns)} turns a part drawn for {view} (add state "
                       f"\"<state>@{view}\": swaps / scale for that view; or turn a drawing-less pivot part in "
                       "that view and hang the redrawn part off it)")
        squash = [f"{st} ({pid})" for st in bases if f"{st}_{view}" not in states
                  for pid, props in _per_part(rig, states[st]).items()
                  if pid in swapped and any(abs(float(props.get(k, 1.0)) - 1.0) > 1e-6
                                            for k in ("scale_x", "scale_y"))]
        if squash:
            out.append(f"view {view}: state {', '.join(squash[:4])} squashes a part drawn for {view} and has no "
                       f"\"<state>@{view}\" form (that view would squash its own drawing): add "
                       f"r.state(\"<state>@{view}\", {{...}}) with that view's swaps and scale 1")
    return out


# ── built-in packs ────────────────────────────────────────────────────────

_LOCK = threading.Lock()
_INDEX: Dict[str, Any] = {"sig": None, "items": {}}


def _sig(root: str) -> Tuple:
    out = []
    try:
        for s in sorted(os.listdir(root)):
            sp = os.path.join(root, s)
            if not os.path.isdir(sp):
                continue
            out.append((s, os.stat(sp).st_mtime_ns))
            for g in sorted(os.listdir(sp)):
                gp = os.path.join(sp, g)
                if os.path.isdir(gp):
                    out.append((s, g, os.stat(gp).st_mtime_ns))
    except OSError:
        return (root,)
    return (root, tuple(out))


def _read_meta(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def index() -> Dict[Tuple[str, str], Dict[str, Any]]:
    """{(style, item id): row {style, group, id, name, path, poster, kind, subgroup, aliases, description}}."""
    root = C.ASSET_PACKS_DIR
    sig = _sig(root)
    with _LOCK:
        if _INDEX["sig"] == sig:
            return _INDEX["items"]
    items: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for style in STYLES:
        sp = os.path.join(root, style)
        if not os.path.isdir(sp):
            continue
        for group in sorted(os.listdir(sp)):
            gp = os.path.join(sp, group)
            if not os.path.isdir(gp):
                continue
            for fn in sorted(os.listdir(gp)):
                if not fn.endswith(".json"):
                    continue
                data = _read_meta(os.path.join(gp, fn))
                if data is None:
                    continue
                meta = data.get("asset") or {}
                iid = _snake(meta.get("id") or fn[:-5])
                poster = os.path.join(gp, fn[:-5] + ".png")
                items[(style, iid)] = {"style": style, "group": group, "id": iid,
                                       "name": data.get("name") or meta.get("name") or iid,
                                       "cldr": meta.get("name") or "", "subgroup": meta.get("subgroup") or "",
                                       "kind": meta.get("kind") or "", "template": meta.get("template") or "",
                                       "aliases": [_snake(a) for a in meta.get("aliases") or []],
                                       "description": str(data.get("description") or "")[:240],
                                       "path": os.path.join(gp, fn), "poster": poster if os.path.isfile(poster) else ""}
    with _LOCK:
        _INDEX.update(sig=sig, items=items)
    return items


def split_name(name: Any) -> Tuple[str, str]:
    s = str(name or "").strip()
    if "/" in s:
        a, b = s.split("/", 1)
        return _style(a), _snake(b.split("/")[-1])
    return "", _snake(s)


OFF: contextvars.ContextVar = contextvars.ContextVar("asset_packs_off", default=None)


def _off(off: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    got = off if off is not None else OFF.get()
    return got if isinstance(got, dict) else {}


def is_on(style: Any, item_id: Any, off: Optional[Dict[str, Any]] = None) -> bool:
    """The pack style and the item in it are both turned on for this owner."""
    o = _off(off)
    st = _style(style)
    return st not in (o.get("styles") or ()) and f"{st}/{_snake(item_id)}" not in (o.get("items") or ())


def enabled_styles(off: Optional[Dict[str, Any]] = None) -> List[str]:
    o = _off(off)
    return [s for s in STYLES if s not in (o.get("styles") or ())]


def default_on(off: Optional[Dict[str, Any]] = None) -> str:
    """The default art style the owner can use: the setting, else (turned off) the first enabled style."""
    first = default_style()
    on = enabled_styles(off)
    return first if first in on or not on else on[0]


def _find(name: Any, style: Any = None, off: Optional[Dict[str, Any]] = None,
          any_state: bool = False) -> Tuple[Optional[Dict[str, Any]], str]:
    st, iid = split_name(name)
    st = st or (_style(style) if style else "")
    idx = index()

    def hit(s: str) -> Optional[Dict[str, Any]]:
        r = idx.get((s, iid)) or next((r for (rs, _i), r in idx.items()
                                       if rs == s and (iid in r["aliases"] or _snake(r["cldr"]) == iid)), None)
        return r if r is not None and (any_state or is_on(s, r["id"], off)) else None
    if st:
        got = hit(st)
        if got is None:
            alt = style_fallback(iid, st)
            if alt:
                got = hit(alt)
        if got is not None or any_state:
            return got, ""
        known = next((r for (rs, _i), r in idx.items() if rs == st and (
            r["id"] == iid or iid in r["aliases"] or _snake(r["cldr"]) == iid)), None)
        if known is None:
            return None, ""
        for s in enabled_styles(off):
            got = hit(s)
            if got is not None:
                return got, (f"{st}/{known['id']} is turned off (Studio > Animation library); drawn "
                             f"{got['style']}/{got['id']}")
        return None, (f"{st}/{known['id']} is turned off and no enabled pack has it; enabled packs: "
                      + (", ".join(enabled_styles(off)) or "none"))
    first = default_on(off)
    note = ""
    if first != default_style():
        note = f"the default art style {default_style()} is turned off; drawn in {first}"
    for s in (first,) + tuple(x for x in STYLES if x != first):
        r = hit(s)
        if r:
            if s != first and not note:
                note = f"{r['id']} is not in {first} (turned off or not drawn there); drawn {s}/{r['id']}"
            return r, note
    return None, ""


def find(name: Any, style: Any = None, off: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The pack row for a name (id, CLDR name, alias), in ``style`` (or the name's own style); with no style the
    default style, then any style that has it. Turned-off packs / items (``off`` / ``OFF``) are skipped: an asked
    one falls back to the same item in an enabled style (``find_note`` says so)."""
    return _find(name, style, off)[0]


def find_note(name: Any, style: Any = None, off: Optional[Dict[str, Any]] = None) -> str:
    """Why ``find`` drew another pack than asked ("" when it drew what was asked)."""
    return _find(name, style, off)[1]


def default_style() -> str:
    """The art style of a name given without one: the Visuals setting ``visual_art_style``, else
    ``ASSET_DEFAULT_STYLE``."""
    try:
        from src.settings.read import setting_choice
        got = setting_choice("visual_art_style", STYLES)
    except Exception:
        got = ""
    return got if got in STYLES else C.ASSET_DEFAULT_STYLE


_RIGS: Dict[Tuple[str, str], Tuple[float, Dict[str, Any]]] = {}


def pack_rig(name: Any, style: Any = None, off: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The clean (validated) rig of a pack item, or None: the one source of rig names (the hand-drawn built-ins are
    gone). ``style`` or the name's own style, else the default art style. Cached per file mtime; ValueError
    when the pack file does not validate."""
    row = find(name, style, off)
    if row is None:
        return None
    try:
        mt = os.stat(row["path"]).st_mtime_ns
    except OSError:
        return None
    key = (row["style"], row["id"])
    with _LOCK:
        hit = _RIGS.get(key)
    if hit is None or hit[0] != mt:
        from src.gallery.visuals.rigs import validate_rig
        data = load(f"{row['style']}/{row['id']}")
        if data is None:
            return None
        clean, errors = validate_rig(data)
        if errors:
            raise ValueError(f"pack asset {row['style']}/{row['id']}: " + "; ".join(errors[:3]))
        hit = (mt, clean)
        with _LOCK:
            _RIGS[key] = hit
    return copy.deepcopy(hit[1])


def item_ids(style: Any = None, off: Optional[Dict[str, Any]] = None) -> List[str]:
    """Pack item ids drawn in ``style`` (default: any style), living things first; turned-off packs / items left
    out."""
    st = _style(style) if style else ""
    rows_ = {i: r for (s, i), r in index().items() if (not st or s == st) and is_on(s, i, off)}
    living = ("character", "creature")
    return sorted(rows_, key=lambda i: (rows_[i]["kind"] not in living, i))


def allowed_styles(item_id: Any) -> List[str]:
    """The styles an item is drawn in (items.json ``styles``; [] = every style)."""
    row = item_row(_snake(item_id))
    return [_style(x) for x in row.get("styles") or () if _style(x) in STYLES]


def style_fallback(item_id: Any, style: Any) -> str:
    """The style to use when ``style`` is asked for an item that excludes it: the row's first allowed style
    ("" when the style is allowed or the item has no styles list)."""
    allowed = allowed_styles(item_id)
    st = _style(style or "")
    return allowed[0] if allowed and st and st not in allowed else ""


def style_note(name: Any, style: Any = None) -> str:
    """The note for a style fallback ("" when none): "outis_cow exists in rounded only; drawn rounded"."""
    st, iid = split_name(name)
    st = st or (_style(style) if style else "")
    alt = style_fallback(iid, st)
    if not alt:
        return ""
    allowed = allowed_styles(iid)
    return (f"{iid} exists in {' / '.join(allowed)} only (not {st}); drawn {alt}")


def load(name: Any, style: Any = None) -> Optional[Dict[str, Any]]:
    """Raw rig dict of a pack item (validate with rigs.validate_rig), or None."""
    row = find(name, style)
    if row is None:
        return None
    data = _read_meta(row["path"])
    if data is None:
        return None
    data.setdefault("asset", {}).setdefault("style", row["style"])
    return data


def pack_names(style: Any = None) -> List[str]:
    return [f"{s}/{i}" for (s, i) in index() if not style or s == _style(style)]


def unknown_note(name: Any, style: Any = None) -> str:
    """Error tail for a name no pack has: styles, counts, near names."""
    st, iid = split_name(name)
    st = st or (_style(style) if style else "")
    idx = index()
    if st and st not in STYLES:
        return f" Asset styles: {', '.join(STYLES)}" + _close(st, STYLES) + "."
    ids = sorted({i for (s, i) in idx if not st or s == st})
    if not idx:
        return ""
    styles = sorted({s for s, _i in idx})
    return (f" Asset packs: {len(idx)} items in {', '.join(styles)} (name them style/item, e.g. "
            f"{next(iter(sorted(pack_names())))})" + _close(iid, ids) + ".")


def styles_of(item_id: Any) -> List[str]:
    iid = _snake(item_id)
    return [s for (s, i) in index() if i == iid]


def rows(style: str = "", group: str = "") -> List[Dict[str, Any]]:
    out = [r for r in index().values() if (not style or r["style"] == style) and (not group or r["group"] == group)]
    return sorted(out, key=lambda r: (STYLES.index(r["style"]), r["group"], r["id"]))


def poster_file(style: Any, item_id: Any) -> Optional[str]:
    row = index().get((_style(style), _snake(item_id)))
    return row["poster"] if row and row["poster"] else None


def poster_png(rig: Dict[str, Any], px: int = C.ASSET_POSTER_PX) -> bytes:
    """A small square still of the rig as drawn (the real cutout renderer, so posters match scenes)."""
    import io
    from PIL import Image
    from src.gallery.visuals import render
    big = px * 4
    v = render("recipe", {"recipe": "cutout", "still": 0, "width": big, "height": big, "scenery": "none",
                          "background": "none", "captions": False,
                          "characters": [{"id": "asset", "rig": rig, "at": "centre", "scale": "huge", "shadow": False,
                                          "blink": False, "vary": False}], "beats": []}, fmt="png", scale=1.0)
    im = Image.open(io.BytesIO(v.png)).convert("RGBA")
    box = im.getchannel("A").getbbox() or (0, 0, big, big)
    inner = round(px * 0.88)
    from src.gallery.visuals import rig_render as RR
    if RR.options(rig)["mode"] == "pixel":
        im = _sprite(im, inner)
    else:
        im = im.crop(box)
        k = inner / max(im.width, im.height)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    out.paste(im, ((px - im.width) // 2, (px - im.height) // 2), im)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _sprite(im, inner: int):
    """A pixel-style render (cells of b output px aligned to the canvas origin) -> one px per cell, binary alpha,
    then a whole multiple of that up to ``inner`` with NEAREST (was LANCZOS: blurry pixel art with ~1000
    colours). b = the gcd of the x / y where colours change."""
    import math as _m
    import numpy as np
    from PIL import Image
    a = np.asarray(im.convert("RGBA")).astype(np.int16)
    b = 0
    for ax in (0, 1):
        d = np.abs(np.diff(a, axis=ax)).max(axis=2).max(axis=1 - ax)
        for pos in np.nonzero(d > 2)[0] + 1:
            b = _m.gcd(b, int(pos))
    b = max(1, b)
    sm = a[b // 2::b, b // 2::b].astype(np.uint8).copy()
    sm[..., 3] = np.where(sm[..., 3] >= 128, 255, 0)
    out = Image.fromarray(sm, "RGBA")
    box = out.getchannel("A").getbbox()
    if box:
        out = out.crop(box)
    m = max(1, inner // max(out.width, out.height))
    return out.resize((out.width * m, out.height * m), Image.NEAREST)


def save_item(raw: Dict[str, Any], *, root: Optional[str] = None, poster: bool = True) -> str:
    """Write a pack item (validated; needs asset id, style, group) + its poster. Returns the JSON path."""
    from src.gallery.visuals.rigs import validate_rig
    rig, errors = validate_rig(raw)
    if errors:
        raise ValueError("; ".join(errors[:6]))
    meta = rig.get("asset") or {}
    for k in ("id", "style", "group"):
        if not meta.get(k):
            raise ValueError(f"asset.{k} is needed to store a pack item")
    lack = colour_slot_issues(rig)
    if lack:
        raise ValueError(lack[0])
    folder = os.path.join(root or C.ASSET_PACKS_DIR, meta["style"], meta["group"])
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, meta["id"] + ".json")
    clean = {k: v for k, v in upgrade_rig_units(raw).items() if k not in ("_id", "_path", "page_id", "path", "builtin")}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, indent=1, ensure_ascii=True)
        fh.write("\n")
    if poster:
        with open(os.path.join(folder, meta["id"] + ".png"), "wb") as fh:
            fh.write(poster_png(raw))
    return path
