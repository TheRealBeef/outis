"""visual-tool card extras: saved cards (``action`` save_card / list_cards / show_card / delete_card /
restore_card), saved-card names as ``template`` / ``method``, and ``batch`` (one card per row or group, each
its own Gallery image). Method rules: src/gallery/visuals/cards.py."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from src.tools.utils import invalid_args, tool_err

ACTIONS = ("save_card", "list_cards", "show_card", "delete_card", "restore_card")


def _ok(text: str, **extra) -> Dict[str, Any]:
    return {"output": text, "exit_code": 0, **extra}


def _line(c: Dict[str, Any]) -> str:
    from src.gallery.visuals import card_build as CB
    if CB.is_spec(c):
        return CB.line(c)
    params = ", ".join(f"{k}={v}" for k, v in (c.get("params") or {}).items())
    fmap = ", ".join(f"{k}->{v}" for k, v in (c.get("map") or {}).items())
    lay = c.get("layout") or {}
    moved = len(lay.get("parts") or {}) + len(lay.get("drop") or []) + len(lay.get("added") or [])
    return (f"{c['name']}: {c['method']} variant {c.get('variant') or 'auto'}" + (f"; {params}" if params else "")
            + (f"; map {fmap}" if fmap else "") + (f"; layout ({moved} part change(s))" if lay else "")
            + (f" ({c['description']})" if c.get("description") else ""))


def _from_image(owner: Optional[str], image_id: str) -> Dict[str, Any]:
    """save_card from a card in the Gallery: its method, the variant it drew, its params and its Adjust layout
    (``fields.placement``) -> a new saved variant."""
    from src.gallery import visual_library as VL
    from src.gallery.visuals.cards import _PARAM_KEYS, is_method, variant_of
    from src.gallery.visuals.schema import validate
    spec = VL.spec_of_image(owner, image_id)
    from src.gallery.visuals import card_build as CB
    if CB.is_built(spec.get("fields")):
        raise ValueError(f"save_card image_id: {image_id} is a built card method ("
                         f"{spec['fields']['card_method'].get('name')}); change its layouts with save_card "
                         "card={name, data, layouts, example} (show_card name=... for the current spec)")
    method = str(spec.get("template") or "")
    if not is_method(method):
        raise ValueError(f"save_card image_id: {image_id} is a {method or 'non-card'} visual, not a card method")
    fields = dict(spec.get("fields") or {})
    data_fields = {k: v for k, v in fields.items() if k not in ("placement", "effects", "fx", "animate", "look")
                   and not str(k).startswith("_")}
    _t, d = validate(method, data_fields)
    out: Dict[str, Any] = {"method": method, "variant": variant_of(method, d),
                           "params": {k: fields[k] for k in _PARAM_KEYS if fields.get(k) not in (None, "")}}
    if isinstance(fields.get("placement"), dict):
        out["layout"] = fields["placement"]
    return out


def handle(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    name = str(args.get("name") or "").strip()
    try:
        if action == "list_cards":
            rows = VL.list_items(owner, "card")
            if not rows:
                return _ok('No saved cards. Save one: action=save_card card={"name": ..., "method": "profile", '
                           '"variant": "side", "params": {"density": "compact"}, "map": {"person": "name"}}.')
            return _ok("Saved cards (template=card method=\"<name>\" or template=\"<name>\"):\n"
                       + "\n".join("- " + _line(r) for r in rows))
        if action == "save_card":
            data = args.get("card")
            if isinstance(data, str) and data.strip().startswith("{"):
                data = json.loads(data)
            if not isinstance(data, dict):
                data = {k: args.get(k) for k in ("name", "method", "variant", "params", "map", "layout",
                                                 "description", "data", "layouts", "pick", "example")
                        if args.get(k) not in (None, "")}
            data = dict(data)
            if name and not data.get("name"):
                data["name"] = name
            src = str(data.pop("image_id", None) or args.get("image_id") or "").strip()
            if src:  # The card as drawn (variant, params, Adjust layout); given keys win
                data = {**_from_image(owner, src), **{k: v for k, v in data.items() if v not in (None, "", {})}}
            saved = VL.save(owner, "card", data, author="agent", session_id=session_id)
            from src.gallery.visuals import card_build as CB
            if CB.is_spec(saved):
                return _ok(f"Saved card method {saved['name']!r} (wiki page {saved['path']}, versions kept). Use "
                           f"it like a built-in method: template=\"{saved['name']}\" (or template=\"card\" "
                           f"method=\"{saved['name']}\") with its data; variant=<layout> or \"all\" (contact "
                           "sheet). Studio > Create lists it as its own form.\n" + _line(saved))
            return _ok(f"Saved card {saved['name']!r} (wiki page {saved['path']}, versions kept). Use it with "
                       f"template=\"card\" method=\"{saved['name']}\" and the data; Studio > Create lists it as a "
                       f"{saved['method']} variant.\n" + _line(saved))
        if not name:
            return invalid_args(f"{action}: name is required.")
        if action == "show_card":
            item = VL.get(owner, "card", name)
            if item is None:
                return tool_err(VL.unknown("card", name, owner), trust="own")
            return _ok(json.dumps({k: v for k, v in item.items() if k != "page_id"}, ensure_ascii=False, indent=1))
        if action == "delete_card":
            gone = VL.delete(owner, "card", name)
            return _ok(f"Moved card {gone['name']!r} to the Trash (restore with find_visual action=restore kind=card "
                       f"name=\"{gone['name']}\").")
        if action == "restore_card":
            back = VL.restore(owner, "card", name)
            return _ok(f"Restored card {back['name']!r} from the Trash.")
    except VL.LibraryError as exc:
        return invalid_args(str(exc)) if exc.status == 400 else tool_err(str(exc), trust="own")
    except ValueError as exc:
        return invalid_args(str(exc))
    return invalid_args(f"action: one of {', '.join(ACTIONS)}")


def expand(kind: Any, fields: Dict[str, Any], owner: Optional[str]) -> Tuple[Any, Dict[str, Any], str]:
    """Saved card name -> its method + fields; ``template=card`` -> the picked method. VisualError on unknowns."""
    from src.gallery.visuals.cards import apply_unit, expand_saved, fold_facts, route
    kind, fields, note = expand_saved(kind, fields, owner)
    from src.gallery.visuals import card_build as CB
    if CB.is_built(fields):
        return "card", fields, note
    if isinstance(fields, dict) and fields.get("batch") not in (None, "", []):
        if str(kind).strip().lower() in ("card", "cards") and not fields.get("method"):
            return "card", fields, note
        return route(kind, fields)[0], fields, note
    kind, fields = route(kind, fields)
    if isinstance(fields, dict) and fields.get("variant") == "all":
        from src.gallery.visuals.cards import is_method, saved_variants
        mine = saved_variants(owner, str(kind)) if is_method(kind) else []
        if mine:
            fields = {**fields, "_saved_cards": mine}
    hint = _unit_hint(kind, [fields], fields)
    fields = apply_unit(kind, fields)
    fields, folded = fold_facts(kind, fields)
    if folded:
        note = "\n".join(x for x in (note, _folded_line(folded)) if x)
    if hint:
        note = "\n".join(x for x in (note, hint) if x)
    return kind, fields, note


def _unit_hint(kind: Any, rows: List[Dict[str, Any]], given: Dict[str, Any]) -> str:
    """price-like numbers with no unit -> note (methods that take a unit / prefix)."""
    from src.gallery.visuals.cards import unit_hint
    kind = str(kind)
    if kind == "digest" and isinstance(given, dict) and isinstance(given.get("columns"), list):
        rows = [dict(zip(map(str, given["columns"]), r)) for r in given.get("rows") or [] if isinstance(r, list)]
    elif kind not in ("figure", "figures", "profile"):
        return ""
    return unit_hint(kind, rows, given if isinstance(given, dict) else {})


def _folded_line(keys: List[str]) -> str:
    one = len(keys) == 1
    return (f"Column{'' if one else 's'} {', '.join(map(str, keys))} {'is' if one else 'are'} not profile "
            f"field{'' if one else 's'}, so {'it' if one else 'they'} became facts (label{'' if one else 's'} "
            f"{', '.join(str(k).replace('_', ' ').title() for k in keys)}); a saved card map renames them.")


def batch_plan(kind: str, fields: Dict[str, Any], owner: Optional[str], session_id: Optional[str]
               ) -> Tuple[str, List[Dict[str, Any]], str]:
    """(method, per-card fields, note) for ``batch``: a saved card's map (and unit) on every row, template=card
    picks the method from the first row, profile columns fold into facts."""
    from src.gallery.visuals.cards import apply_map, apply_unit, fold_facts, pick_batch_method
    fields = dict(fields)
    fmap = fields.pop("_card_map", None) or {}
    rows = [apply_map(fmap, r) for r in _rows(fields, owner, session_id)]
    notes: List[str] = []
    from src.gallery.visuals import card_build as CB
    if CB.is_built(fields):
        from src.constants import VISUAL_CARD_BATCH_MAX
        from src.gallery.visuals import VisualError
        if fields.get("group_by") not in (None, ""):
            raise VisualError("group_by: a built card method takes one card per row (give rows already grouped "
                              "into its list fields)")
        if len(rows) > VISUAL_CARD_BATCH_MAX:
            raise VisualError(f"batch: {len(rows)} cards; at most {VISUAL_CARD_BATCH_MAX} per call")
        shared = {k: v for k, v in fields.items() if k not in ("batch", "group_by")}
        return "card", [{**shared, **r} for r in rows], ""
    if str(kind).strip().lower() in ("card", "cards"):
        kind = pick_batch_method(rows)
        notes.append(f"Method: {kind} (picked from the first row's keys: {', '.join(map(str, rows[0]))}; "
                     "name it with template=<method> to choose another).")
    from src.gallery.visuals.cards import batch_rows
    hint = _unit_hint(kind, rows, fields)
    if hint:
        notes.append(hint)
    cards, folded = [], []
    for c in batch_rows({k: v for k, v in fields.items() if k != "method"}, kind, rows):
        c, got = fold_facts(kind, apply_unit(kind, c))
        folded += [k for k in got if k not in folded]
        cards.append(c)
    if folded:
        notes.append(_folded_line(folded))
    return kind, cards, "\n".join(notes)


def _rows(fields: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> List[Dict[str, Any]]:
    from src.gallery.visuals.cards import rows_of, table_rows
    rows = rows_of(fields["batch"])
    if rows is None:
        from src.gallery import visual_sources as VS
        from src.gallery.visuals import data as D
        ref = D.parse_ref(fields["batch"])
        if ref.get("document_id"):
            table, _n = VS._read_document(ref["document_id"], owner, ref.get("sheet"))
        else:
            table = VS._read_file(VS._workspace_path(ref, owner, session_id, "batch.source"), ref.get("sheet"))
        rows = table_rows(*table)
    if not rows:
        from src.gallery.visuals import VisualError
        raise VisualError("batch: no rows")
    return rows


def row_name(f: Dict[str, Any], shared: Optional[Dict[str, Any]] = None) -> str:
    """A batch card's Gallery file name from its row (name / title / label), so files read "City Walker.svg", not
    "Profile 2.svg" (name, label, then title: the row keys before the shared title); "" keeps the default.
    with the batch's own fields (``shared``), its title leads: "Top regions - North" (a group_by card's
    title is its group value)."""
    shared = shared if isinstance(shared, dict) else {}
    head = str(shared.get("title") or "").strip() if not isinstance(shared.get("title"), (dict, list)) else ""

    def text(v):
        return str(v).strip() if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""
    own = ""
    for k in ("name", "label", "title", "heading"):
        v = text(f.get(k))
        if v and v != head:
            own = v
            break
    if not own and shared:
        own = next((text(v) for k, v in f.items() if not str(k).startswith("_") and text(v)
                    and k not in shared and k != "card_method"), "")
    name = f"{head} - {own}" if head and own else own or head
    return name[:80]


def _short_alt(alt: str, limit: int = 120) -> str:
    """Bullet alt text cut at an item boundary (", " / "; ") with an ellipsis, never mid-item."""
    alt = str(alt or "")
    if len(alt) <= limit:
        return alt
    cut = max(alt.rfind(", ", 0, limit), alt.rfind("; ", 0, limit), alt.rfind(". ", 0, limit))
    return (alt[:cut] if cut > limit // 3 else alt[:limit].rsplit(" ", 1)[0]).rstrip(",;. ") + " …"


def render_batch(kind: str, cards: List[Dict[str, Any]], render_one, grouped: bool = False) -> Dict[str, Any]:
    """Render every card (``render_one(fields) -> result``); first card's result carries the image, the output
    lists them all."""
    outs, errors = [], []
    for i, f in enumerate(cards):
        try:
            outs.append(render_one(f))
        except Exception as exc:  # noqa: BLE001  # one bad row does not lose the others
            errors.append(f"row {i + 1}: {str(exc).split(chr(10) + chr(10))[0][:300]}")
    if not outs:
        from src.gallery.visuals import VisualError
        raise VisualError("batch: no card rendered:\n- " + "\n- ".join(errors[:8]))
    first = dict(outs[0])
    lines = [f"Batch: {len(outs)} {kind} card(s) rendered and saved to the Gallery, one per "
             f"{'group' if grouped else 'row'}."]
    for o in outs:
        lines.append(f"- {_short_alt(o.get('alt', ''))} | Image ID {o['image_id']} | {o['markdown']}")
    if errors:
        lines.append("Not rendered: " + "; ".join(errors[:8]))
    first["output"] = "\n".join(lines)
    first["batch"] = [{"image_id": o["image_id"], "image_url": o["image_url"], "alt": o.get("alt", "")}
                      for o in outs]
    first.pop("images", None)
    return first
