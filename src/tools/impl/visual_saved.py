"""visual-tool's saved looks / saved templates (``action``, ``saved``, ``save_template``).

Storage and rules: src/gallery/visual_library.py. Called from ``visuals.do_visual-tool``: ``action`` calls never
render; ``saved`` expands to the template's request before the normal path; ``save_template`` (on a rendering
call) saves the visual just made.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, Optional

from src.tools.utils import invalid_args, tool_err

ACTIONS = ("save_look", "list_looks", "show_look", "delete_look", "restore_look", "set_default_look",
           "save_template", "list_templates", "show_template", "delete_template", "restore_template",
           "save_rig", "list_rigs", "show_rig", "delete_rig", "restore_rig",
           "save_motion", "list_motions", "show_motion", "delete_motion", "restore_motion", "split_image")
_RIG_ACTIONS = ACTIONS[11:]
_E_ACTIONS = ("auto_rig", "motion_from_video")
_OUTER = ("theme", "style", "format", "wiki_page", "page", "replace", "width", "font")


def _ok(text: str, **extra) -> Dict[str, Any]:
    return {"output": text, "exit_code": 0, **extra}


def _name(args: Dict[str, Any]) -> str:
    v = args.get("name")
    if v in (None, "") and isinstance(args.get("look"), str):
        v = args["look"]
    if v in (None, "") and isinstance(args.get("saved"), str):
        v = args["saved"]
    return str(v or "").strip()


def _obj(v: Any, what: str):
    if isinstance(v, str) and v.strip().startswith(("{", "[")):
        try:
            return json.loads(v)
        except ValueError as exc:
            raise ValueError(f"{what} is not valid JSON ({exc.msg} at char {exc.pos}).")
    return v


def wants_action(args: Dict[str, Any]) -> bool:
    return isinstance(args, dict) and args.get("action") not in (None, "")


async def handle_action(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    return await asyncio.to_thread(_handle, args, owner, session_id)


def _handle(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    action = str(args.get("action") or "").strip().lower()
    from src.tools.impl import visual_face_actions as VFA
    if action in VFA.ACTIONS:
        return VFA.handle(action, args, owner, session_id)
    from src.tools.impl import visual_effect_actions as FXA
    if action in FXA.ACTIONS:
        return FXA.handle(action, args, owner, session_id)
    from src.tools.impl import visual_studio as VST
    if action in VST.ACTIONS:
        return VST.handle(action, args, owner, session_id)
    from src.tools.impl import visual_cards as VCA
    if action in VCA.ACTIONS:
        return VCA.handle(action, args, owner, session_id)
    from src.tools.impl import visual_assets as VAS
    if action in VAS.ACTIONS:
        return VAS.handle(action, args, owner, session_id)
    if action not in ACTIONS:
        return invalid_args(f"action: one of {', '.join(ACTIONS + VFA.ACTIONS + VST.ACTIONS + FXA.ACTIONS + VCA.ACTIONS + VAS.ACTIONS)} "
                            "(no action = render a visual).")
    if action in _RIG_ACTIONS:
        from src.tools.impl.visual_rigs import handle as rig_handle
        return rig_handle(action, args, owner, session_id)
    kind = "look" if action.endswith(("_look", "_looks")) else "template"
    try:
        if action == "list_looks":
            rows = VL.list_items(owner, "look")
            if not rows:
                from src.gallery.visuals.looks import PRESETS
                return _ok(f"No saved looks. Presets by name: {', '.join(PRESETS)}. "
                           'Save one on any make tool with save_look={"name": "Brand", "parts": {"base": "minimal", '
                           '"colour": {...}}, "font": "Figtree"} (about=parts lists every slot).')
            return _ok("Saved looks (use look=\"<name>\"):\n" + "\n".join("- " + VL.describe_look(r) for r in rows))
        if action == "list_templates":
            rows = VL.list_items(owner, "template")
            if not rows:
                return _ok("No saved templates. Save one with save_template={name, slots} on a make_graphic call, "
                           "or action=save_template image_id=<Gallery id> name=...")
            return _ok("Saved templates (use saved=\"<name>\" fields={slot: value}):\n"
                       + "\n".join("- " + VL.describe_template(r) for r in rows))
        name = _name(args)
        if action == "save_look":
            data = _obj(args.get("look"), "look")
            if not isinstance(data, dict):
                return invalid_args('look: the look as an object, e.g. {"name": "Brand", "parts": {"base": "minimal", '
                                    '"colour": {"kind": "duotone", "hue": 210}}, "font": "Figtree"}')
            data = dict(data)
            if args.get("name") and not data.get("name"):
                data["name"] = args["name"]
            if args.get("default") is True:
                data["default"] = True
            saved = VL.save(owner, "look", data, author="agent", session_id=session_id)
            return _ok(f"Saved look {saved['name']!r} (wiki page {saved['path']}, versions kept). Use it with "
                       f"look=\"{saved['name']}\"." + (" It is now the default look." if saved.get("default") else "")
                       + "\n" + VL.describe_look(saved), look=saved["name"])
        if not name:
            return invalid_args(f"{action}: name is required.")
        if action == "set_default_look":
            off = name.strip().lower() in ("none", "off", "")
            got = VL.set_default_look(owner, None if off else name)
            return _ok(f"Default look: {got}." if got else "No default look now.")
        if action in ("show_look", "show_template"):
            item = VL.get(owner, kind, name)
            if item is None:
                return tool_err(VL.unknown(kind, name, owner), trust="own")
            item = {k: v for k, v in item.items() if k not in ("page_id",)}
            return _ok(json.dumps(item, ensure_ascii=False, indent=1))
        if action in ("delete_look", "delete_template"):
            gone = VL.delete(owner, kind, name)
            return _ok(f"Moved {kind} {gone['name']!r} to the Trash (restore with find_visual action=restore kind={kind} "
                       f"name=\"{gone['name']}\" or from the Trash window).")
        if action in ("restore_look", "restore_template"):
            back = VL.restore(owner, kind, name)
            return _ok(f"Restored {kind} {back['name']!r} from the Trash.")
        if action == "save_template":
            image_id = str(args.get("image_id") or args.get("from_image") or "").strip()
            if not image_id:
                return invalid_args("save_template: image_id (a Gallery visual of yours), or put save_template="
                                    "{name, slots} on the make_graphic call that renders it.")
            spec = VL.spec_of_image(owner, image_id)
            slots = _obj(args.get("slots"), "slots")
            tpl = VL.make_template(name, spec, slots, str(args.get("description") or ""))
            saved = VL.save(owner, "template", tpl, author="agent", session_id=session_id)
            return _ok(_saved_line(saved))
    except VL.LibraryError as exc:
        if exc.status == 400:
            return invalid_args(str(exc))
        return tool_err(str(exc), trust="own")
    except ValueError as exc:
        return invalid_args(str(exc))
    return invalid_args(f"action: one of {', '.join(ACTIONS + _E_ACTIONS)}")


def _saved_line(saved: Dict[str, Any]) -> str:
    from src.gallery import visual_library as VL
    return (f"Saved template {saved['name']!r} (wiki page {saved['path']}). Use it with saved=\"{saved['name']}\" "
            "fields={slot: value}.\n" + VL.describe_template(saved))


def expand_saved(args: Dict[str, Any], owner: Optional[str]) -> Dict[str, Any]:
    """``saved="<name>"`` call -> the template's request args (VisualError when unknown / bad slot values)."""
    from src.gallery import visual_library as VL
    from src.gallery.visuals import VisualError
    name = args.get("saved")
    if not isinstance(name, str) or not name.strip():
        raise VisualError('saved: the saved template\'s name, e.g. saved="Weekly KPI" fields={"title": "..."}')
    tpl = VL.get(owner, "template", name)
    if tpl is None:
        raise VisualError(VL.unknown("template", name, owner))
    values = _obj(args.get("fields"), "fields")
    if values is None:
        values = {k: v for k, v in args.items() if k not in ("saved", "fields", *_OUTER, "look", "action")}
    kind, fields = VL.fill(tpl, values)
    if args.get("look") not in (None, ""):
        fields["look"] = args["look"]
    out: Dict[str, Any] = {"template": kind, "fields": fields}
    if tpl.get("format") and not args.get("format"):
        out["format"] = tpl["format"]
    out.update({k: args[k] for k in _OUTER if args.get(k) not in (None, "")})
    return out


def save_after_render(opt: Any, out: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> str:
    """``save_template={name, slots, description}`` on a rendering call: save the visual just made. Line for
    the result (an error line when it could not be saved; the visual itself is kept)."""
    from src.gallery import visual_library as VL
    try:
        opt = _obj(opt, "save_template")
        if isinstance(opt, str):
            opt = {"name": opt}
        if not isinstance(opt, dict) or not str(opt.get("name") or "").strip():
            return 'Not saved as a template: save_template needs {"name": "...", "slots": [...]}.'
        spec = VL.spec_of_image(owner, out.get("image_id") or "")
        tpl = VL.make_template(opt["name"], spec, _obj(opt.get("slots"), "slots"), str(opt.get("description") or ""))
        return _saved_line(VL.save(owner, "template", tpl, author="agent", session_id=session_id))
    except (VL.LibraryError, ValueError) as exc:
        return f"Not saved as a template: {exc}"
