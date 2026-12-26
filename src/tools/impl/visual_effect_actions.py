"""visual-tool actions for saved effect stacks (level 4: build a stack once, use it by name).

    save_effects={name: "Dreamy", effects: [...], scope, description} on any make tool
    find_visual list / show / delete / restore kind=effects

Storage: ``visual_library`` kind ``effect`` (Templates/Effects). Any effects list (scene, element, group, layer,
edit_video clip) names a stack and ``effects.resolve_refs`` inlines it before validation.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from src.tools.utils import invalid_args, tool_err

ACTIONS = ("save_effects", "list_effects", "show_effects", "delete_effects", "restore_effects")


def _ok(text: str, **extra) -> Dict[str, Any]:
    return {"output": text, "exit_code": 0, **extra}


def _line(item: Dict[str, Any]) -> str:
    kinds = []
    for it in item.get("effects") or []:
        kinds.append(it if isinstance(it, str) else str(it.get("kind") or it.get("type") or "?"))
    desc = f" - {item['description']}" if item.get("description") else ""
    return f"{item['name']} ({item.get('scope') or 'frame'}): {', '.join(kinds)}{desc}"


def handle(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    name = str(args.get("name") or "").strip()
    try:
        if action == "list_effects":
            rows = VL.list_items(owner, "effect")
            if not rows:
                return _ok('No saved effect stacks. Save one on any make tool: save_effects={"name": "Dreamy", '
                           '"effects": ["bloom", {"kind": "grade", "preset": "pastel"}]}; built-in effects: about=effects.')
            return _ok('Saved effect stacks (use "effects": ["<name>"]):\n' + "\n".join("- " + _line(r) for r in rows))
        if action == "save_effects":
            raw = args.get("effects")
            if isinstance(raw, str) and raw.strip().startswith("["):
                try:
                    raw = json.loads(raw)
                except ValueError as exc:
                    return invalid_args(f"effects is not valid JSON ({exc.msg} at char {exc.pos}).")
            data = {"name": name, "effects": raw, "scope": args.get("scope") or "frame",
                    "description": args.get("description") or ""}
            saved = VL.save(owner, "effect", data, author="agent", session_id=session_id)
            return _ok(f"Saved effect stack {saved['name']!r} (wiki page {saved['path']}, versions kept). Use it with "
                       f"\"effects\": [\"{saved['name']}\"] on a scene, element, group, layer or edit_video clip.\n"
                       + _line(saved), effects=saved["name"])
        if not name:
            return invalid_args(f"{action}: name is required.")
        if action == "show_effects":
            item = VL.get(owner, "effect", name)
            if item is None:
                return tool_err(VL.unknown("effect", name, owner), trust="own")
            return _ok(json.dumps({k: v for k, v in item.items() if k != "page_id"}, ensure_ascii=False, indent=1))
        if action == "delete_effects":
            gone = VL.delete(owner, "effect", name)
            return _ok(f"Moved effect stack {gone['name']!r} to the Trash (restore with find_visual action=restore kind=effects "
                       f"name=\"{gone['name']}\" or from the Trash window).")
        if action == "restore_effects":
            back = VL.restore(owner, "effect", name)
            return _ok(f"Restored effect stack {back['name']!r} from the Trash.")
    except VL.LibraryError as exc:
        if exc.status == 400:
            return invalid_args(str(exc))
        return tool_err(str(exc), trust="own")
    except ValueError as exc:
        return invalid_args(str(exc))
    return invalid_args(f"action: one of {', '.join(ACTIONS)}")
