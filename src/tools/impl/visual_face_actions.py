"""visual-tool actions for saved face expressions and face part sets (level 4: build + save).

    action=save_expression expression={name, eyes, brows, mouth, look} (or those keys top-level)
    action=save_face face={name, size, eyes: {state: [elements]}, brows: {...}, mouth: {...}}
    list_* / show_* / delete_* / restore_*  (deletes go to the Trash)

Storage: ``visual_library`` kinds ``expression`` (Templates/Expressions) and ``face`` (Templates/Faces).
Scenes use them by name: face ``expression: "<name>"`` / ``parts: "<name>"`` (``motion_fx.resolve_refs``).
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from src.tools.utils import invalid_args, tool_err

ACTIONS = ("save_expression", "list_expressions", "show_expression", "delete_expression", "restore_expression",
           "save_face", "list_faces", "show_face", "delete_face", "restore_face")


def _ok(text: str, **extra) -> Dict[str, Any]:
    return {"output": text, "exit_code": 0, **extra}


def _kind(action: str) -> str:
    return "expression" if "expression" in action else "face"


def _payload(args: Dict[str, Any], kind: str) -> Any:
    v = args.get(kind)
    if isinstance(v, str) and v.strip().startswith("{"):
        try:
            v = json.loads(v)
        except ValueError as exc:
            raise ValueError(f"{kind} is not valid JSON ({exc.msg} at char {exc.pos}).")
    if v is None:
        keys = ("eyes", "brows", "mouth", "look") if kind == "expression" else ("size", "eyes", "brows", "mouth")
        v = {k: args[k] for k in keys if k in args}
    if isinstance(v, dict):
        v = dict(v)
        for k in ("name", "description"):
            if args.get(k) and not v.get(k):
                v[k] = args[k]
    return v


def validate_expression(raw: Any) -> Dict[str, Any]:
    from src.gallery.visuals import rig_face as RF
    if not isinstance(raw, dict):
        raise ValueError('expression: {"name": "cheeky", "eyes": "wink_l", "brows": "raised", "mouth": "grin"}')
    name = str(raw.get("name") or "").strip()
    if not name:
        raise ValueError("expression: name is required")
    if RF._key(name) in RF.EXPRESSIONS:
        raise ValueError(f"expression {name!r} is built in; pick another name (built-in: "
                         f"{', '.join(RF.EXPRESSIONS)})")
    clean, _ = RF.clean_expression(raw, "expression")
    if not any(clean.get(s) for s in RF.SLOTS):
        raise ValueError("expression: give at least one of eyes, brows, mouth; states: eyes "
                         f"{'|'.join(RF.EYE_STATES)}; brows {'|'.join(RF.BROW_STATES)}; mouth "
                         f"{'|'.join(RF.MOUTH_STATES)}")
    clean["name"] = name[:80]
    return clean


def validate_face(raw: Any) -> Dict[str, Any]:
    """Part set checked by drawing it: every state's elements must validate as scene elements."""
    from src.gallery.visuals import rig_face as RF
    from src.gallery.visuals import scene
    if not isinstance(raw, dict):
        raise ValueError('face: {"name": "fox", "size": 80, "eyes": {"open": [elements], "closed": [...]}, '
                         '"mouth": {"rest": [...], "A": [...]}} (drawn around 0, 0)')
    name = str(raw.get("name") or "").strip()
    if not name:
        raise ValueError("face: name is required")
    clean = RF.clean_parts(raw, "face")
    if not any(clean.get(s) for s in RF.SLOTS):
        raise ValueError("face: give at least one slot (eyes, brows, mouth) of {state: [elements]}")
    for slot in RF.SLOTS:
        for state, els in (clean.get(slot) or {}).items():
            try:
                scene.validate({"width": 200, "height": 200, "elements": [
                    {"type": "group", "x": 100, "y": 100, "children": els}]})
            except Exception as exc:
                msg = str(exc).split("\n\nExpected")[0]
                raise ValueError(f"face.{slot}.{state}: {msg}")
    clean["name"] = name[:80]
    return clean


def handle(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    kind = _kind(action)
    try:
        if action.startswith("list_"):
            rows = VL.list_items(owner, kind)
            if not rows:
                return _ok(f"No saved {kind}s. Save one with action=save_{kind} {kind}={{name, ...}} "
                           f"(about=face lists the states).")
            lines = [f"- {r.get('name')}: " + (", ".join(f"{s} {r[s]}" for s in ("eyes", "brows", "mouth") if
                                                         r.get(s)) if kind == "expression" else
                                               ", ".join(f"{s} [{', '.join(r[s])}]" for s in ("eyes", "brows", "mouth")
                                                         if isinstance(r.get(s), dict)))
                     for r in rows]
            use = 'expression: "<name>"' if kind == "expression" else 'parts: "<name>"'
            return _ok(f"Saved {kind}s (a face element takes {use}):\n" + "\n".join(lines))
        if action.startswith("save_"):
            data = _payload(args, kind)
            data = validate_expression(data) if kind == "expression" else validate_face(data)
            saved = VL.save(owner, kind, data, author="agent", session_id=session_id)
            use = (f'"expression": "{saved["name"]}"' if kind == "expression" else f'"parts": "{saved["name"]}"')
            return _ok(f"Saved {kind} {saved['name']!r} (wiki page {saved.get('path', '')}, versions kept). "
                       f"Use it in any face element: {use}.", **{kind: saved["name"]})
        name = str(args.get("name") or args.get(kind) or "").strip()
        if not name:
            return invalid_args(f"{action}: name is required.")
        if action.startswith("show_"):
            item = VL.get(owner, kind, name)
            if item is None:
                return tool_err(VL.unknown(kind, name, owner), trust="own")
            return _ok(json.dumps({k: v for k, v in item.items() if k != "page_id"}, ensure_ascii=False, indent=1))
        if action.startswith("delete_"):
            gone = VL.delete(owner, kind, name)
            return _ok(f"Moved {kind} {gone['name']!r} to the Trash (restore with find_visual action=restore kind={kind} "
                       f"name=\"{gone['name']}\" or from the Trash window).")
        if action.startswith("restore_"):
            back = VL.restore(owner, kind, name)
            return _ok(f"Restored {kind} {back['name']!r} from the Trash.")
    except VL.LibraryError as exc:
        if exc.status == 400:
            return invalid_args(str(exc))
        return tool_err(str(exc), trust="own")
    except ValueError as exc:
        return invalid_args(str(exc))
    return invalid_args(f"action: one of {', '.join(ACTIONS)}")
