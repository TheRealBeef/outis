"""Named layers and relative stacking for scenes (the storyboard shares ``order`` / ``rank``).

Scene keys (all optional; a scene without them is untouched):
- top-level element ``layer: "<name>"``: drawn in that layer. Built-ins (``LAYER_NAMES``) work undeclared;
  an element without ``layer`` is in ``LAYER_DEFAULT``.
- top-level element ``above: "<id>"`` / ``below: "<id>"`` (right over / under that element, in its layer)
  or ``front: true`` / ``back: true`` (top / bottom of its layer). ``z`` is absolute inside the layer (higher = in
  front whatever the list order; ties keep this order); a fixed z that contradicts above / below / front / back is
  an error naming both.
- group child ``above`` / ``below`` (a sibling's id) / ``front`` / ``back``: order inside the group
  (``restack_children``); ``layer`` on a child is an error naming the top-level group.
- the cutout recipe tags its pieces with ``layer`` and hands its ``layers`` here (``cutout._layered_scene``).
- ``layers: [{name, depth?, opacity?, blend?, blur?, effects?, hidden?, locked?, elements?}]``: order (back to
  front) and options (``locked``: an editor lock, a note); ``elements`` nested in a layer is the same as
  ``layer: <name>`` on them.

Order of the layers: the declared list; an undeclared ``background`` goes at the back, any other undeclared
built-in just under the next built-in present (else on top), so declaring ``top`` alone keeps it on top. ``expand`` runs before effects / staging and hands them plain scene fields: a flat
``elements`` list (layers as groups only where needed) or, with depth / layer effects, ``layers`` for the
camera pass.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.gallery.visuals.words import close as _close, snake as _snake

PLACE_KEYS = ("layer", "above", "below", "front", "back")
LAYER_KEYS = ("name", "depth", "elements", "effects", "fx", "opacity", "blend", "blur", "hidden", "locked")


def order(declared: Sequence[str]) -> List[str]:
    """Every layer name back to front for a declared list. Undeclared built-ins: background at the back, each
    other one just under the next built-in present (else on top)."""
    from src import constants as C
    out = list(declared)
    for n in reversed(C.LAYER_NAMES[1:]):
        if n in out:
            continue
        nxt = [out.index(b) for b in C.LAYER_NAMES[C.LAYER_NAMES.index(n) + 1:] if b in out]
        out.insert(nxt[0] if nxt else len(out), n)
    if C.LAYER_NAMES[0] not in out:
        out.insert(0, C.LAYER_NAMES[0])
    return out


def rank(declared: Sequence[str]) -> Dict[str, int]:
    return {n: i for i, n in enumerate(order(declared))}


def clean_name(raw: Any) -> str:
    from src import constants as C
    return _snake(raw)[:C.LAYER_NAME_MAX]


def unknown_layer(where: str, name: Any, names: Sequence[str]) -> str:
    return (f"{where}: no layer {str(name)!r}; layers: {', '.join(names)}" + _close(_snake(name), names)
            + " (declare new ones in layers)")


def _low(e: Dict[str, Any]) -> Dict[str, Any]:
    return {_snake(k): k for k in e}


def wants(fields: Any) -> bool:
    """True when a scene uses named layers or relative stacking (else the old path runs unchanged)."""
    if not isinstance(fields, dict) or fields.get("_layered") or fields.get("_staged"):
        return False
    f = fields["scene"] if isinstance(fields.get("scene"), dict) else fields
    els = f.get("elements")
    if isinstance(els, list) and any(isinstance(e, dict) and set(_low(e)) & set(PLACE_KEYS) for e in els):
        return True
    if isinstance(els, list) and any(_nested_place(e) for e in els):
        return True
    layers = f.get("layers")
    if isinstance(layers, list):
        for L in layers:
            if not isinstance(L, dict):
                continue
            keys = set(_low(L))
            if "elements" not in keys or keys & {"opacity", "blend", "blur", "hidden", "locked"}:
                return True
            if any(isinstance(e, dict) and set(_low(e)) & set(PLACE_KEYS) for e in L.get("elements") or []):
                return True
            if isinstance(L.get("elements"), list) and any(_nested_place(e) for e in L["elements"]):
                return True
    return False


def static_z(e: Any) -> Optional[float]:
    """A fixed numeric z of a raw element (None: none, animated, an expression or "ground")."""
    if not isinstance(e, dict):
        return None
    low = _low(e)
    k = next((low[x] for x in ("z", "z_index", "zindex") if x in low), None)
    if k is None:
        return None
    anim = e.get(low.get("animate", "animate"))
    if isinstance(anim, dict) and any(_snake(a) in ("z", "z_index", "zindex") for a in anim):
        return None
    v = e[k]
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _kids(e: Any) -> Optional[List[Any]]:
    if not isinstance(e, dict):
        return None
    k = _low(e).get("children")
    return e[k] if k is not None and isinstance(e[k], list) else None


def _nested_place(e: Any) -> bool:
    """A group child (any depth) with layer / above / below / front / back."""
    kids = _kids(e) or []
    return any(isinstance(c, dict) and (set(_low(c)) & set(PLACE_KEYS) or _nested_place(c)) for c in kids)


def restack_children(e: Any, where: str, errs: List[str]) -> Any:
    """A group's children reordered by their above / below (a sibling's id) / front / back (top / bottom of the
    group), keys removed; recursive. ``layer`` on a child is refused: a group draws as one piece, so its layer is
    the top-level group's."""
    kids = _kids(e)
    if kids is None:
        return e
    ck = _low(e)["children"]
    new = [restack_children(c, f"{where}.children[{j}]", errs) for j, c in enumerate(kids)]
    if not any(isinstance(c, dict) and set(_low(c)) & set(PLACE_KEYS) for c in new):
        return {**e, ck: new} if new != kids else e
    items: List[Dict[str, Any]] = []
    clean: List[Any] = []
    for j, c in enumerate(new):
        w = f"{where}.children[{j}]"
        if not isinstance(c, dict):
            items.append({"id": None, "layer": None, "default": "_group", "where": w})
            clean.append(c)
            continue
        cl = _low(c)
        if "layer" in cl:
            errs.append(f"{w}.layer: layer works on top-level elements only (a group draws as one piece); put "
                        f"layer on the top-level group (at {where}), or order children with above / below "
                        "(a sibling's id), front or back")
        items.append({"id": str(c.get("id")) if c.get("id") not in (None, "") else None, "layer": None,
                      "default": "_group", "where": w, "z": static_z(c),
                      **{k: c.get(cl[k]) for k in ("above", "below", "front", "back") if k in cl}})
        clean.append({k: v for k, v in c.items() if _snake(k) not in PLACE_KEYS})
    rows = stack(items, ["_group"], errs, what=f"child of the group at {where}")
    return {**e, ck: [clean[i] for i in rows.get("_group", [])]}


def stack(items: List[Dict[str, Any]], names: Sequence[str], errs: List[str],
          what: str = "top-level element") -> Dict[str, List[int]]:
    """Per layer, item indices bottom to top. Each item: {id, layer (explicit or None), default (layer), above,
    below, front, back, where}. Errors name the item's path and list the valid layer names / ids (``what``:
    what an id names, for the message)."""
    ids: Dict[str, int] = {}
    for i, it in enumerate(items):
        if it.get("id") and it["id"] not in ids:
            ids[it["id"]] = i
    id_list = ", ".join(list(ids)[:40]) or "(no element has an id)"
    target: Dict[int, Tuple[str, int]] = {}
    for i, it in enumerate(items):
        rel = [k for k in ("above", "below") if it.get(k) not in (None, "")]
        ends = [k for k in ("front", "back") if it.get(k) is True]
        if len(rel) + len(ends) > 1:
            errs.append(f"{it['where']}: one of above, below, front, back (got {', '.join(rel + ends)})")
            continue
        for k in ("front", "back"):
            if it.get(k) not in (None, True, False):
                errs.append(f"{it['where']}.{k}: true or false")
        if rel:
            tid = str(it[rel[0]])
            if tid not in ids:
                errs.append(f"{it['where']}.{rel[0]}: no {what} has id {tid!r}; ids: {id_list}"
                            + _close(tid, ids))
            elif ids[tid] == i:
                errs.append(f"{it['where']}.{rel[0]}: an element cannot be {rel[0]} itself")
            else:
                target[i] = (rel[0], ids[tid])
        if it.get("layer") is not None and it["layer"] not in names:
            errs.append(unknown_layer(it["where"] + ".layer", it["layer"], names))
            it["layer"] = None
    layer_of: Dict[int, str] = {}

    def resolve(i: int, seen: Tuple[int, ...] = ()) -> str:
        if i in layer_of:
            return layer_of[i]
        it = items[i]
        if it.get("layer"):
            got = it["layer"]
        elif i in target and target[i][1] not in seen:
            got = resolve(target[i][1], seen + (i,))
        else:
            got = it["default"]
        layer_of[i] = got
        return got
    for i in range(len(items)):
        resolve(i)
    for i, (how, t) in target.items():
        if items[i].get("layer") and layer_of[t] != items[i]["layer"]:
            errs.append(f"{items[i]['where']}: {how} {items[t]['id']!r} is in layer {layer_of[t]!r} but this says "
                        f"layer {items[i]['layer']!r}; drop one of them")
    _z_conflicts(items, target, layer_of, errs)
    out: Dict[str, List[int]] = {}
    for name in names:
        mine = [i for i in range(len(items)) if layer_of[i] == name]
        if not mine:
            continue
        base = [i for i in mine if i not in target and not items[i].get("front") and not items[i].get("back")]
        row = [i for i in mine if items[i].get("back") is True and i not in target] + base + \
              [i for i in mine if items[i].get("front") is True and i not in target]
        pending = [i for i in mine if i in target]
        above_n: Dict[int, int] = {}
        while pending:
            moved = False
            for i in list(pending):
                how, t = target[i]
                if t not in row:
                    continue
                at = row.index(t)
                if how == "above":
                    k = above_n.get(t, 0)
                    row.insert(at + 1 + k, i)
                    above_n[t] = k + 1
                else:
                    row.insert(at, i)
                pending.remove(i)
                moved = True
            if not moved:
                loop = " -> ".join(str(items[i].get("id") or items[i]["where"]) for i in pending[:6])
                errs.append(f"{items[pending[0]]['where']}: above / below go round in a loop ({loop}); "
                            "anchor one of them with front, back or plain list order")
                row += pending
                break
        out[name] = row
    return out


def _z_conflicts(items: List[Dict[str, Any]], target: Dict[int, Tuple[str, int]], layer_of: Dict[int, str],
                 errs: List[str]) -> None:
    """A fixed z wins over list order, so above / below / front / back that it contradicts would silently do
    nothing: refuse, naming both."""
    def nm(i: int) -> str:
        return repr(items[i]["id"]) if items[i].get("id") else items[i]["where"]
    for i, (how, t) in target.items():
        zi, zt = items[i].get("z"), items[t].get("z")
        zi_, zt_ = (0.0 if zi is None else zi), (0.0 if zt is None else zt)
        if zi is None and zt is None:
            continue
        if (how == "above" and zi_ < zt_) or (how == "below" and zi_ > zt_):
            errs.append(f"{items[i]['where']}: {how} {nm(t)} but z {zi_:g} puts it "
                        f"{'under' if how == 'above' else 'over'} {nm(t)} (z {zt_:g}); z is the absolute depth in "
                        "the layer (higher = in front) and wins over list order: drop the z or the " + how)
    for i, it in enumerate(items):
        for end in ("front", "back"):
            if it.get(end) is not True:
                continue
            mine = [j for j in range(len(items)) if j != i and layer_of.get(j) == layer_of.get(i)]
            zi = 0.0 if it.get("z") is None else it["z"]

            def zj(j: int) -> float:
                return 0.0 if items[j].get("z") is None else items[j]["z"]
            clash = [j for j in mine if (items[j].get("z") is not None or it.get("z") is not None) and
                     (zj(j) > zi if end == "front" else zj(j) < zi)]
            if clash:
                j = clash[0]
                errs.append(f"{it['where']}: {end} but {nm(j)} has z {zj(j):g}"
                            + ("" if items[j].get("z") is not None else " (no z = 0)")
                            + f" ({'higher' if end == 'front' else 'lower'} than this one's {zi:g}), so it stays "
                            f"{'in front' if end == 'front' else 'behind'}; z wins over front / back: give this one "
                            f"a z {'above' if end == 'front' else 'below'} {zj(j):g} instead of {end}")


def _dynamic_z(e: Any) -> bool:
    """z that changes over time or by position: animated, an expression or "ground"."""
    if not isinstance(e, dict):
        return False
    from src import constants as C
    low = _low(e)
    k = next((low[x] for x in ("z", "z_index", "zindex") if x in low), None)
    if k is not None and (_snake(e[k]) == C.VISUAL_Z_GROUND or isinstance(e[k], str)
                          and not _num_str(e[k])):
        return True
    anim = e.get(low.get("animate", "animate"))
    return isinstance(anim, dict) and any(_snake(a) in ("z", "z_index", "zindex") for a in anim)


def _num_str(v: str) -> bool:
    try:
        float(v)
        return True
    except ValueError:
        return False


def plane_order(members: List[Any], depth_of, where: str, errs: List[str]) -> List[Any]:
    """One layer's elements (already in above / below / list order) sorted by their fixed z across camera depth
    planes, ties in the given order. The camera pass draws each run of one depth as its own group, so
    without this a higher z on another depth could be drawn behind. z that moves (animated, an expression,
    "ground") only re-sorts inside one depth plane: refused when the layer has several planes."""
    depths = [depth_of(e) for e in members]
    if len({repr(d) for d in depths}) <= 1:
        return members
    moving = [i for i, e in enumerate(members) if _dynamic_z(e)]
    if moving:
        e = members[moving[0]]
        nm = repr(e.get("id")) if isinstance(e, dict) and e.get("id") else f"element {moving[0]}"
        errs.append(f"{where}: {nm} has a z that moves (animated, an expression or \"ground\") in a layer whose "
                    "elements sit at different camera depths; z re-sorts every frame only among elements of one "
                    "depth: give them the same depth (or none), put the parallax plane in its own layer, or use a "
                    "fixed z")
        return members
    order = sorted(range(len(members)), key=lambda i: (static_z(members[i]) or 0.0, i))
    return [members[i] for i in order]


def parse_layers(raw_layers: List[Any], errs: List[str], allow_elements: bool = True
                 ) -> Tuple[List[str], Dict[str, Dict[str, Any]], List[Tuple[int, List[Any]]]]:
    """(declared names back to front, options by name (+ ``_where``), nested (layer index, elements))."""
    declared: List[str] = []
    opts: Dict[str, Dict[str, Any]] = {}
    nested: List[Tuple[int, List[Any]]] = []
    keys = LAYER_KEYS if allow_elements else tuple(k for k in LAYER_KEYS if k != "elements")
    for i, L in enumerate(raw_layers):
        where = f"layers[{i}]"
        if not isinstance(L, dict):
            errs.append(f"{where}: {{name, depth?, opacity?, blend?, blur?, effects?, hidden?"
                        + (", elements?}" if allow_elements else "}"))
            continue
        lk = {_snake(k): v for k, v in L.items()}
        for k in lk:
            if k == "elements" and not allow_elements:
                errs.append(f"{where}.elements: put layer: \"<name>\" on the pieces instead (characters, scenery "
                            "layer, elements_back / elements_front)")
            elif k not in keys:
                errs.append(f"{where}.{k}: not a layer key; keys: {', '.join(keys)}" + _close(k, keys))
        name = clean_name(lk.get("name")) or f"layer{i}"
        if name in declared:
            errs.append(f"{where}.name: {name!r} is declared twice")
            continue
        declared.append(name)
        o = {k: lk[k] for k in ("depth", "opacity", "blend", "blur", "hidden", "locked") if lk.get(k) not in (None, "")}
        fx = lk.get("effects", lk.get("fx"))
        if fx not in (None, "", []):
            o["effects"] = fx
        for flag in ("hidden", "locked"):
            if flag in o and not isinstance(o[flag], bool):
                errs.append(f"{where}.{flag}: true or false")
        o["_where"] = where
        opts[name] = o
        if allow_elements and lk.get("elements") not in (None, ""):
            if not isinstance(lk["elements"], list):
                errs.append(f"{where}.elements: a list of elements")
            else:
                nested.append((len(declared) - 1, lk["elements"]))
    return declared, opts, nested


def _uses_z(e: Any) -> bool:
    if not isinstance(e, dict):
        return False
    low = _low(e)
    if low.keys() & {"z", "z_index", "zindex"}:
        return True
    anim = e.get(low.get("animate", "animate"))
    return isinstance(anim, dict) and any(_snake(k) in ("z", "z_index", "zindex") for k in anim)


def expand(fields: Any) -> Any:
    """Plain scene fields for effects / staging (see the module docstring); VisualError naming the fix."""
    if not wants(fields):
        return fields
    from src import constants as C
    from src.gallery.visuals.schema import VisualError
    inner_key = "scene" if isinstance(fields.get("scene"), dict) else None
    f = dict(fields["scene"] if inner_key else fields)
    low = _low(f)
    errs: List[str] = []
    notes: List[str] = []
    raw_layers = f.pop(low["layers"], None) if "layers" in low else None
    if raw_layers in (None, ""):
        raw_layers = []
    if not isinstance(raw_layers, list):
        errs.append('layers: [{"name": "sky", "depth": 8}, {"name": "hills"}] (back to front)')
        raw_layers = []
    if len(raw_layers) > C.LAYER_MAX:
        errs.append(f"layers: {len(raw_layers)} layers; at most {C.LAYER_MAX}")
        raw_layers = raw_layers[:C.LAYER_MAX]
    declared, opts, nested = parse_layers(raw_layers, errs)
    items: List[Dict[str, Any]] = []
    raws: List[Dict[str, Any]] = []
    names = order(declared)

    def add(e: Any, where: str, default: str):
        if not isinstance(e, dict):
            raws.append(e)
            items.append({"id": None, "layer": None, "default": default, "where": where})
            return
        el = _low(e)
        lay = e.get(el["layer"]) if "layer" in el else None
        items.append({"id": str(e.get("id")) if e.get("id") not in (None, "") else None,
                      "layer": clean_name(lay) if lay not in (None, "") else None,
                      "above": e.get(el["above"]) if "above" in el else None,
                      "below": e.get(el["below"]) if "below" in el else None,
                      "front": e.get(el["front"]) if "front" in el else None,
                      "back": e.get(el["back"]) if "back" in el else None,
                      "where": where, "default": default, "z": static_z(e)})
        clean = {k: v for k, v in e.items() if _snake(k) not in PLACE_KEYS}
        clean = restack_children(clean, where, errs)
        clean.setdefault("_path", where)
        raws.append(clean)
    for li, els in nested:
        lname = declared[li]
        for j, e in enumerate(els):
            add(e, f"{opts[lname]['_where']}.elements[{j}]", lname)
    els_raw = f.get(low["elements"]) if "elements" in low else None
    if els_raw not in (None, "") and not isinstance(els_raw, list):
        errs.append("elements: a list of elements")
        els_raw = []
    for j, e in enumerate(els_raw or []):
        add(e, f"elements[{j}]", C.LAYER_DEFAULT)
    rows = stack(items, names, errs)
    if errs:
        raise VisualError(f"Invalid {_label(f)}:\n- " + "\n- ".join(errs[:12]) + _reference(describe()))
    for n, row in rows.items():
        for i in row:
            if isinstance(raws[i], dict):
                raws[i]["_stack_layer"] = n
    hidden = [n for n in names if opts.get(n, {}).get("hidden") is True]
    if hidden:
        gone = sum(len(rows.get(n, [])) for n in hidden)
        notes.append(f"hidden layer(s) {', '.join(hidden)} not drawn ({gone} element(s))")
    locked = [n for n in names if opts.get(n, {}).get("locked") is True]
    if locked:
        notes.append(f"locked layer(s) {', '.join(locked)}: locked is an editor lock (storyboard blocks the user "
                     "cannot pick); the render draws them as usual")
    shown = [n for n in names if rows.get(n) and n not in hidden]
    kf = f.get(low["keyframes"]) if "keyframes" in low else None
    z_keys = isinstance(kf, list) and any(isinstance(k, dict) and any(_snake(x) in ("z", "z_index") for x in k)
                                          for k in kf)
    deep = any(isinstance(raws[i], dict) and "depth" in _low(raws[i]) for n in shown for i in rows[n]) or \
        any("depth" in opts.get(n, {}) or "effects" in opts.get(n, {}) for n in shown)

    def wrapper(n: str, members: List[Any], force: bool = False) -> List[Any]:
        o = opts.get(n, {})
        look = {k: o[k] for k in ("opacity", "blend", "blur") if k in o}
        needs_z = len(shown) > 1 and (z_keys or any(_uses_z(m) for m in members))
        if not (look or needs_z or force):
            return members
        return [{"type": "group", "id": f"_layer_{n}"[:60], "_path": o.get("_where") or f"layer {n}",
                 "children": members, **look}]
    if not deep:
        flat: List[Any] = []
        for n in shown:
            flat += wrapper(n, [raws[i] for i in rows[n]])
        if not flat and items:
            flat = [{"type": "rect", "x": 0, "y": 0, "w": 1, "h": 1, "opacity": 0}]
        f[low.get("elements", "elements")] = flat
    else:
        out_layers: List[Dict[str, Any]] = []
        for n in shown:
            o = opts.get(n, {})
            runs: List[Tuple[Any, List[Any]]] = []
            by_id = {id(raws[i]): i for i in rows[n]}
            row = [by_id[id(e)] for e in plane_order(
                [raws[i] for i in rows[n]], lambda e: e[_low(e)["depth"]] if isinstance(e, dict) and "depth" in
                _low(e) else o.get("depth", 0), f"layer {n}", errs)]
            for i in row:
                e = raws[i]
                d = o.get("depth", 0)
                if isinstance(e, dict) and "depth" in _low(e):
                    el = _low(e)
                    d = e[el["depth"]]
                    e = {k: v for k, v in e.items() if _snake(k) != "depth"}
                if runs and runs[-1][0] == d:
                    runs[-1][1].append(e)
                else:
                    runs.append((d, [e]))
            for k, (d, members) in enumerate(runs):
                L: Dict[str, Any] = {"name": n if len(runs) == 1 else f"{n}_{k}", "depth": d,
                                     "elements": wrapper(n, members)}
                if o.get("effects") not in (None, "", []):
                    L["effects"] = o["effects"]
                out_layers.append(L)
        if errs:
            raise VisualError(f"Invalid {_label(f)}:\n- " + "\n- ".join(errs[:12]) + _reference(describe()))
        f["layers"] = out_layers
        f[low.get("elements", "elements")] = []
    f["_layered"] = True
    if notes:
        f["_layer_notes"] = notes
    return {**{k: v for k, v in fields.items() if k != "scene"}, **f} if inner_key else f


def _label(fields: Any) -> str:
    from src.gallery.visuals.library_refs import route_label
    return route_label(fields)


def _reference(body: str) -> str:
    from src.gallery.visuals.library_refs import reference
    return reference("layers", body)


def describe() -> str:
    from src import constants as C
    from src.gallery.visuals import units as U
    return "\n".join([
        "Layers and stacking (scene keys; ids are the elements' \"id\"):",
        U.DRAW_ORDER_HELP,
        f"- layer: \"<name>\" on a top-level element. Built-ins {', '.join(C.LAYER_NAMES)} work undeclared; no layer = "
        f"{C.LAYER_DEFAULT}. Layers draw back to front.",
        "- z: the absolute depth inside the element's layer: a number (higher = in front, whatever the list order) "
        "or \"ground\"; equal z: above / below, then list order. " + U.GROUND_HELP + ". z never leaves the layer; depth is camera parallax, not order. The result's stacking line names "
        "the final order per layer.",
        "- above: \"<id>\" / below: \"<id>\": right over / under that element (it joins that element's layer); "
        "front: true / back: true: top / bottom of its layer.",
        "- In a group: above / below (a sibling's id) / front / back order its children; layer works on top-level "
        "elements only (a group draws as one piece: put layer on the top-level group).",
        "- layers: [{name, depth (parallax, camera), opacity, blend, blur, effects, hidden, elements?}] declares "
        "the order back to front and per-layer options (a built-in too). Undeclared built-ins keep their place: "
        "background at the back, the others over your layers unless you declared a later built-in. hidden: true "
        "leaves the layer out of the render; locked: true is an editor lock (storyboard), no render change (a note).",
        "Example: {\"layers\": [{\"name\": \"sky\", \"depth\": 8}, {\"name\": \"mist\", \"opacity\": 0.5}], "
        "\"elements\": [{\"type\": \"rect\", \"layer\": \"sky\", ...}, {\"type\": \"circle\", \"id\": \"sun\", "
        "\"layer\": \"sky\", ...}, {\"type\": \"text\", \"layer\": \"top\", ...}, {\"type\": \"rect\", "
        "\"below\": \"sun\", ...}]}",
        "Cutout recipe: the same keys on characters, props, scenery pieces and elements (animate_puppets "
        "about=cutout_layers). Axes, units and every surface's draw order in one place: about=coordinates.",
    ])
