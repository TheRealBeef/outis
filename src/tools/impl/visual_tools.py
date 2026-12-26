"""The visual tools, split by kind of visual over one engine (``visuals.run_visual``): make_graphic (templates,
cards, codes, Mermaid, recipes, saved templates), draw_custom (scenes, storyboard states, raw SVG / frames,
workspace imports), animate_puppets (cutout characters, rigs, motions, faces) and find_visual (list / show /
search / organise / delete / restore saved items and Gallery visuals; never renders).

A call names its route by structured fields; a route or action of a sibling gets a teaching error naming that
tool (``invalid_args``: not a failed round). A spec file (from_workspace .json) or replace renders what it holds.
Each tool's ``about`` serves its own topics; a sibling's topic names the sibling. Make tools save looks and
effect stacks with ``save_look`` / ``save_effects``. edit_video clip visuals: ``{"tool": <make tool>, ...}``.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Dict, Optional

from src.constants import (VISUAL_FIND_ACTIONS, VISUAL_FIND_LIST_MAX, VISUAL_MAKE_TOOLS, VISUAL_SAVED_KINDS,
                           VISUAL_TOOL_ACTIONS)
from src.tools.utils import invalid_args, tool_args, tool_err

GRAPHIC, DRAW, PUPPETS, FIND = "make_graphic", "draw_custom", "animate_puppets", "find_visual"
VIDEO_HELP = "edit_video"

_ROUTE_EXAMPLE = {
    GRAPHIC: '{"template": "flowchart", "fields": {"edges": ["Start -> Check", "Check -> Done: ok"]}}',
    DRAW: '{"scene": {"width": 640, "height": 360, "elements": [{"type": "circle", "x": 80, "y": 180, "r": 20}]}}',
    PUPPETS: '{"recipe": "cutout", "scenery": "meadow", "characters": [{"id": "fox", "rig": "fox"}], '
             '"beats": [{"who": "fox", "do": "walk", "to": "right_edge"}]}',
}
_ACTION_EXAMPLE = {
    "save_template": '{"action": "save_template", "image_id": "<Gallery id>", "name": "Weekly KPI", "slots": ["title"]}',
    "save_card": '{"action": "save_card", "card": {"name": "KPI", "method": "figure"}}',
    "save_rig": '{"action": "save_rig", "rig": {"name": "Grey fox", "base": "fox", "colours": {"body": "#888888"}}}',
    "save_motion": '{"action": "save_motion", "motion": {"name": "skip", "kind": "cycle", "length": 1, '
                   '"channels": {...}}}',
    "save_expression": '{"action": "save_expression", "expression": {"name": "smirk", "mouth": "smile_side"}}',
    "save_face": '{"action": "save_face", "face": {"name": "Round eyes", ...}}',
    "split_image": '{"action": "split_image", "image_id": "<Gallery id>"}',
    "auto_rig": '{"action": "auto_rig", "image_id": "<Gallery id>", "name": "Fox"}',
    "motion_from_video": '{"action": "motion_from_video", "video": "walk.mp4", "name": "walk"}',
    "check_rig": '{"action": "check_rig", "name": "Grey fox"}',
}
_HELP_DEFAULT = {GRAPHIC: None, DRAW: "scene", PUPPETS: "cutout", FIND: "guide_studio"}

_PAGE_OWNER = {
    **dict.fromkeys(("Making cards", "Title cards and blocks", "Card methods of your own",
                     "Recipes and templates guide", "Recipe examples ready motions",
                     "Template examples charts and diagrams", "Card examples figures and comparisons",
                     "Card examples lists and words", "Card examples batches and saved cards",
                     "Title examples blocks and series"), GRAPHIC),
    **dict.fromkeys(("Code routes", "Manim route", "Scenes and layers guide", "Storyboard and Adjust guide",
                     "Storyboard blocks and ops guide", "Manim", "Manim graphs and 3D", "Manim objects",
                     "Manim examples basics", "Manim examples animations and timing",
                     "Manim examples updaters and graphs", "Manim examples maths and geometry",
                     "Manim examples tables charts and code", "Manim examples camera and 3D",
                     "Storyboard examples seed and render", "Storyboard examples blocks and ops",
                     "Code frames examples matplotlib and NumPy", "Code frames examples Pillow and helpers",
                     "SVG and Lottie examples", "Scene examples shapes and text", "Scene examples colour and light",
                     "Scene examples motion and keys", "Scene examples timing and order",
                     "Scene examples maths and paths", "Scene examples groups states and layers", "outis_anim helpers",
                     "Animated SVG", "Pillow", "Matplotlib animation", "NumPy simulation", "LaTeX",
                     "Lottie and SVG animation"), DRAW),
    **dict.fromkeys(("Making assets", "Making actions", "Making interiors", "Using library assets",
                     "Cutout animation guide", "Rigs and motion guide", "Building rigs and motions guide",
                     "Auto-rig and motion from video guide", "Cutout examples cast and places",
                     "Cutout examples beats and timing", "Rigs examples library and motions",
                     "Rigs examples props and other bodies", "Rigs examples looks and joints",
                     "Rigs examples building your own", "Rigs examples own motions",
                     "Rigs examples auto-rig and video", "Rigs examples physics and IK",
                     "Rigs examples attach and layers"), PUPPETS),
    "Organising the Studio library": FIND,
    **dict.fromkeys(("Editing videos", "Video sound and captions guide", "Storyboard to video guide",
                     "Video examples timeline", "Video examples helpers", "Video examples layers and delivery",
                     "Video examples sound and captions"), VIDEO_HELP),
}
_ROUTE_OWNER = {"template": GRAPHIC, "recipe": GRAPHIC, "mermaid": GRAPHIC, "scene": DRAW,
                "storyboard": DRAW, "svg": DRAW, "python": DRAW, "manim": DRAW, "cutout": PUPPETS}
_WORD_OWNER = {
    **dict.fromkeys(("parts", "look_parts", "look_catalogue", "card_layout", "card_layouts", "card_build",
                     "build_card", "card_method", "new_card_method", "save_card", "animate", "animate_modes",
                     "template_animate"), GRAPHIC),
    **dict.fromkeys(("outis_anim", "code_frames", "tex", "latex", "pillow", "matplotlib", "numpy", "lottie",
                     "animated_svg"), DRAW),
    **dict.fromkeys(("rig", "rigs", "motion", "motions", "clip", "clips", "autorig", "auto_rig", "mocap",
                     "motion_from_video", "rooms", "room", "interiors", "interior", "room_sets", "sets",
                     "asset_styles", "attach", "attaching", "detach", "riding", "carry", "cutout_layers"), PUPPETS),
}


def _key(word: Any) -> str:
    return str(word or "").strip().lower().replace("-", "_").replace(" ", "_")


def topic_owner(topic: Any) -> Optional[str]:
    """The tool whose about= serves ``topic`` (a sibling or edit_video), None when every visual tool serves it."""
    from src.gallery.visuals import TEMPLATES, agent_guides, library_refs
    from src.gallery.visuals.recipes import RECIPES
    from src.gallery.visuals.route_detail import TOPICS as ROUTE_TOPICS
    key = _key(topic)
    if not key or key in agent_guides.LIST_WORDS:
        return None
    page = agent_guides.page_for(key) or next((p for p, words in library_refs.TOPICS.items() if key in words), None)
    if page:
        return _PAGE_OWNER.get(page)
    if key in _WORD_OWNER:
        return _WORD_OWNER[key]
    if key.startswith(("style_", "prompt_", "rigs_examples")):
        return PUPPETS
    if key.startswith("manim"):
        return DRAW
    route = ROUTE_TOPICS.get(key)
    if route:
        return _ROUTE_OWNER.get(route)
    if key in RECIPES:
        return PUPPETS if key == "cutout" else GRAPHIC
    if key in TEMPLATES:
        return GRAPHIC
    return None


def _guide_kept(tool: str) -> Callable[[str], bool]:
    return lambda page: _PAGE_OWNER.get(page) in (None, tool)


def _about_call(tool: str, topic: str) -> str:
    if tool == VIDEO_HELP:
        return f'{VIDEO_HELP} {{"action": "help", "about": "{topic}"}}'
    return f'{tool} {{"about": "{topic}"}}'


def help_text(tool: str, about: Any) -> Dict[str, Any]:
    """about= / template=help result for ``tool``; a sibling's topic is a teaching error naming the sibling."""
    from src.gallery.visuals import VisualError, agent_guides, describe
    from src.gallery.visuals import route_stats as RS
    from src.tools.impl.visual_text import about_route
    topic = str(about or "").strip() or _HELP_DEFAULT[tool]
    owner = topic_owner(topic) if topic else None
    if owner and owner != tool:
        return invalid_args(f"about={topic} is {owner}'s topic, not {tool}'s: {_about_call(owner, topic)}")
    try:
        if topic and _key(topic) in agent_guides.LIST_WORDS:
            text = agent_guides.listing(tool, _guide_kept(tool))
        else:
            text = describe(topic) if topic else describe()
    except VisualError as exc:
        return invalid_args(str(exc))
    route = about_route(topic) if topic else ""
    lead = RS.hint(route, on_guide=bool(route)) if route is not None else ""
    return {"output": (lead + "\n\n" if lead else "") + text, "exit_code": 0}


def _args(content: Any) -> Any:
    if isinstance(content, dict):
        return dict(content)
    try:
        return tool_args(content)
    except ValueError as exc:
        return exc


def _given(v: Any) -> bool:
    return v not in (None, "", {}, [])


def inline_owner(args: Dict[str, Any]) -> Optional[str]:
    """The make tool whose route the call's own fields name; None when the call names none (or only a spec file /
    replace, whose content decides)."""
    from src.gallery.visuals import free_kind
    if _given(args.get("storyboard")):
        return DRAW
    if _given(args.get("saved")):
        return GRAPHIC
    recipe = args.get("recipe")
    if isinstance(recipe, str) and recipe.strip().startswith("{"):
        try:
            recipe = json.loads(recipe)
        except ValueError:
            pass
    if isinstance(recipe, dict):
        recipe = recipe.get("type") or recipe.get("recipe")
    if _given(recipe):
        return PUPPETS if _key(recipe) == "cutout" else GRAPHIC
    if _given(args.get("mermaid")):
        return GRAPHIC
    if any(_given(args.get(k)) for k in ("scene", "svg", "frames")):
        return DRAW
    spec = args.get("spec")
    kind = spec.get("type") or spec.get("template") if isinstance(spec, dict) else args.get("template")
    if _given(kind):
        free = free_kind(kind)
        if free == "recipe":
            return PUPPETS if _key(kind) == "cutout" else GRAPHIC
        return DRAW if free in ("scene", "svg", "frames", "svg_file") else GRAPHIC
    src = args.get("from_workspace")
    if isinstance(src, str) and src.strip() and not src.strip().lower().endswith(".json"):
        return DRAW
    return None


def _wrong_route(tool: str, owner: str) -> Dict[str, Any]:
    what = {GRAPHIC: "charts, diagrams, cards, codes, Mermaid, ready recipes and saved templates",
            DRAW: "own drawings and animations (scene, storyboard, raw SVG / frames, workspace frames / files)",
            PUPPETS: "characters acting (recipe cutout)"}[owner]
    return invalid_args(f"{tool} does not draw this; nothing ran. {owner} makes {what}: call {owner} with the same "
                        f"arguments, e.g. {owner} {_ROUTE_EXAMPLE[owner]}")


def _old_find_action(action: str) -> Optional[Dict[str, str]]:
    """An old list_* / show_* / delete_* / restore_* / list_library / organise_library name -> find_visual's."""
    if action == "list_library":
        return {"action": "list"}
    if action == "organise_library":
        return {"action": "organise"}
    if action == "set_default_look":
        return {"action": "set_default_look"}
    verb, _, rest = action.partition("_")
    if verb not in ("list", "show", "delete", "restore") or not rest:
        return None
    for kind, plural in VISUAL_SAVED_KINDS.items():
        if rest in (kind, plural):
            return {"action": verb, "kind": kind}
    return None


def _wrong_action(tool: str, action: str) -> Optional[Dict[str, Any]]:
    """Teaching error for an action that lives in a sibling; None when no visual tool has it."""
    for other, actions in VISUAL_TOOL_ACTIONS.items():
        if action in actions and other != tool:
            return invalid_args(f"action {action} belongs to {other}; nothing ran: {other} {_ACTION_EXAMPLE[action]}")
    found = _old_find_action(action)
    if found:
        call = json.dumps({**found, **({"name": "<name>"} if found["action"] in ("show", "delete", "restore",
                                                                              "set_default_look") else {})})
        return invalid_args(f"action {action}: saved items are listed, shown, organised, deleted and restored with "
                            f"find_visual; nothing ran: find_visual {call}")
    return None


async def _save_extra(tool: str, args: Dict[str, Any], owner, session_id) -> list:
    """save_look / save_effects fields (any make tool): saved before the render (the render may use the name)."""
    from src.tools.impl import visual_effect_actions as FXA
    from src.tools.impl import visual_saved as VSV
    out = []
    look = args.pop("save_look", None)
    if _given(look):
        look = VSV._obj(look, "save_look") if isinstance(look, str) else look
        if not isinstance(look, dict):
            return [invalid_args('save_look: the look as an object, e.g. {"name": "Brand", "parts": {"base": '
                                 '"minimal", "colour": {"kind": "duotone", "hue": 210}}, "font": "Figtree"}')]
        default = look.get("default") is True
        look = {k: v for k, v in look.items() if k != "default"}
        out.append(await VSV.handle_action({"action": "save_look", "look": look, **({"default": True} if default
                                                                                    else {})}, owner, session_id))
    fx = args.pop("save_effects", None)
    if _given(fx):
        if isinstance(fx, str) and fx.strip().startswith("{"):
            try:
                fx = json.loads(fx)
            except ValueError:
                pass
        if not isinstance(fx, dict):
            return out + [invalid_args('save_effects: {"name": "Dreamy", "effects": ["bloom", {"kind": "grade", '
                                       '"preset": "pastel"}], "scope": "frame"}')]
        out.append(await asyncio.to_thread(FXA.handle, "save_effects", {k: fx.get(k) for k in
                                           ("name", "effects", "scope", "description")}, owner, session_id))
    return out


def _lenient_saves(args: Dict[str, Any]) -> None:
    """Old action=save_look / save_effects (no render) -> the save_look / save_effects fields."""
    action = _key(args.get("action"))
    if action == "save_look" and not _given(args.get("save_look")):
        look = args.pop("look", None)
        if isinstance(look, dict):
            look = {**look, **({"name": args["name"]} if args.get("name") and not look.get("name") else {}),
                    **({"default": True} if args.get("default") is True else {})}
        args["save_look"] = look if look is not None else {}
        args.pop("action")
    elif action == "save_effects" and not _given(args.get("save_effects")):
        args["save_effects"] = {k: args.pop(k, None) for k in ("name", "effects", "scope", "description")}
        args.pop("action")


def _route_given(args: Dict[str, Any]) -> bool:
    from src.constants import VISUAL_BUILD_KEYS
    return any(_given(args.get(k)) for k in VISUAL_BUILD_KEYS + ("storyboard", "saved", "replace", "undo"))


async def make(tool: str, content: Any, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    """One make tool's call: help, its own actions, save_look / save_effects, else the render engine."""
    from src.tools.impl import cutout_extras as CX
    from src.tools.impl import visual_saved as VSV
    from src.tools.impl.visuals import is_help_call, run_visual
    args = _args(content)
    if isinstance(args, Exception):
        return invalid_args(f"{args}. Example: {tool} {_ROUTE_EXAMPLE[tool]}")
    if not isinstance(args, dict):
        return invalid_args("Arguments must be a JSON object.")
    args.pop("tool", None)
    _lenient_saves(args)
    action = _key(args.get("action"))
    if action:
        wrong = _wrong_action(tool, action)
        if wrong is not None:
            return wrong
        if action not in VISUAL_TOOL_ACTIONS[tool]:
            own = ", ".join(VISUAL_TOOL_ACTIONS[tool]) or "none (every call renders)"
            return invalid_args(f"action {action!r}: {tool} actions are {own}.")
        if _given(args.get("replace")):
            return invalid_args(f"replace applies to renders only; action {action} makes no Gallery image. Drop "
                                "replace, or render with it.")
        if action in CX.VISUAL_ACTIONS:
            return await CX.handle_visual(args, owner, session_id)
        return await VSV.handle_action(args, owner, session_id)
    if is_help_call(args):
        about = args.get("about") or (args["fields"].get("template") if isinstance(args.get("fields"), dict) else None)
        return help_text(tool, about)
    owner_tool = inline_owner(args)
    if owner_tool not in (None, tool):
        return _wrong_route(tool, owner_tool)
    saves = await _save_extra(tool, args, owner, session_id)
    bad = next((r for r in saves if r.get("exit_code") not in (None, 0)), None)
    if bad is not None:
        return bad
    lines = [r["output"] for r in saves]
    if not _route_given(args):
        if lines:
            return {"output": "\n".join(lines), "exit_code": 0}
        return invalid_args(f"{tool} needs what to draw; nothing ran. Example: {tool} {_ROUTE_EXAMPLE[tool]} "
                            f"(reference: {tool} {{\"about\": \"{_HELP_DEFAULT[tool] or 'template'}\"}}).")
    out = await run_visual(args, owner, session_id, tool=tool)
    if lines and out.get("exit_code") in (None, 0):
        out["output"] = "\n".join(lines) + "\n" + out.get("output", "")
    return out


async def do_make_graphic(content: Any, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    return await make(GRAPHIC, content, owner, session_id)


async def do_draw_custom(content: Any, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    return await make(DRAW, content, owner, session_id)


async def do_animate_puppets(content: Any, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    return await make(PUPPETS, content, owner, session_id)


# ── find_visual ───────────────────────────────────────────────────────────

_KIND_WORDS = {**{k: k for k in VISUAL_SAVED_KINDS}, **{p: k for k, p in VISUAL_SAVED_KINDS.items()},
               "effect": "effects", "visual": "visual", "visuals": "visual", "gallery": "visual", "image": "visual"}
_STUDIO_KEYS = ("ref", "refs", "folder", "tags", "add_tags", "remove_tags", "collection", "remove_collection")


def _studio(args: Dict[str, Any]) -> Dict[str, Any]:
    """Flat organise / filter fields; the old ``studio`` object is read too."""
    old = args.get("studio")
    if isinstance(old, str) and old.strip().startswith("{"):
        try:
            old = json.loads(old)
        except ValueError:
            old = None
    base = dict(old) if isinstance(old, dict) else {}
    base.update({k: args[k] for k in _STUDIO_KEYS + ("query", "tag") if k in args})
    return base


def _gallery_visuals(owner: Optional[str], query: str) -> Dict[str, Any]:
    from core.database import GalleryImage, SessionLocal, contains_words
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.is_active == True,  # noqa: E712
                                          GalleryImage.model.like("make_visual:%"))
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        if query:
            q = q.filter(contains_words(query, GalleryImage.prompt, GalleryImage.caption))
        total = q.count()
        rows = q.order_by(GalleryImage.created_at.desc()).limit(VISUAL_FIND_LIST_MAX).all()
        lines = [f"{r.id} | {r.prompt or r.caption or ''} | {str(r.model or '').split(':', 1)[-1]}"
                 f"{' | animated' if r.animated else ''} | {r.vault_path or ''}" for r in rows]
    if not lines:
        return {"output": "No Gallery visuals" + (f" match {query!r}." if query else " yet."), "exit_code": 0}
    head = f"{total} Gallery visual(s){' matching ' + repr(query) if query else ''}, newest first"
    head += f" ({len(lines)} shown)" if total > len(lines) else ""
    return {"output": head + " (id | title | kind | wiki path):\n" + "\n".join(lines), "exit_code": 0}


def _show_visual(owner: Optional[str], ref: str) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    try:
        spec = VL.spec_of_image(owner, ref.removeprefix("gallery:"))
    except VL.LibraryError as exc:
        return tool_err(str(exc), trust="own")
    return {"output": json.dumps(spec, ensure_ascii=False, indent=1), "exit_code": 0}


def _find(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.tools.impl import visual_saved as VSV
    from src.tools.impl import visual_studio as VST
    action = _key(args.get("action"))
    old = _old_find_action(action) if action not in VISUAL_FIND_ACTIONS else None
    if old:
        action = old["action"]
        args.setdefault("kind", old.get("kind"))
    raw_kind = _key(args.get("kind"))
    kind = _KIND_WORDS.get(raw_kind, raw_kind)
    name = str(args.get("name") or args.get("id") or args.get("image_id") or "").strip()
    if isinstance(args.get("ref"), str) and ":" in args["ref"] and not kind and action in ("show", "delete", "restore"):
        k, _, n = args["ref"].partition(":")
        kind, name = _KIND_WORDS.get(_key(k), _key(k)), name or n.strip()
    st = _studio(args)
    if not action:
        action = "organise" if any(_given(st.get(k)) for k in ("ref", "refs")) and any(
            _given(st.get(k)) for k in _STUDIO_KEYS[2:]) else "show" if name and kind else "list"
    if action not in VISUAL_FIND_ACTIONS:
        return invalid_args(f"action {action!r}: find_visual actions are {', '.join(VISUAL_FIND_ACTIONS)}.")
    query = str(st.get("query") or "").strip()
    if action in ("list", "search"):
        if action == "search" and not query:
            return invalid_args('search needs query, e.g. find_visual {"action": "search", "query": "fox"} (kind '
                                "narrows it: rig, motion, look, template, card, effects, face, expression, visual).")
        if kind == "visual":
            return _gallery_visuals(owner, query)
        if action == "list" and kind in VISUAL_SAVED_KINDS and not any(
                _given(st.get(k)) for k in ("query", "folder", "tag", "collection")):
            return VSV._handle({"action": f"list_{VISUAL_SAVED_KINDS[kind]}"}, owner, session_id)
        studio = {k: st[k] for k in ("query", "folder", "tag", "collection") if _given(st.get(k))}
        if kind:
            studio["kind"] = {"effects": "effect"}.get(kind, kind)
        return VST.handle("list_library", {"studio": studio}, owner, session_id)
    if action == "organise":
        return VST.handle("organise_library", {"studio": {k: st[k] for k in _STUDIO_KEYS if k in st}}, owner,
                          session_id)
    if action == "set_default_look":
        return VSV._handle({"action": "set_default_look", "name": name or args.get("look")}, owner, session_id)
    if kind == "visual":
        if action == "show":
            return _show_visual(owner, name)
        return invalid_args(f"{action} kind=visual: Gallery images go to the Trash with manage_gallery "
                            f'{{"action": "trash", "image_ids": ["{name or "<id>"}"]}} (restore from the Trash).')
    if kind not in VISUAL_SAVED_KINDS:
        return invalid_args(f"{action} needs kind ({', '.join(VISUAL_SAVED_KINDS)}, or visual for a Gallery item) "
                            f'and name, e.g. find_visual {{"action": "{action}", "kind": "rig", "name": "Grey fox"}}.')
    if not name:
        return invalid_args(f'{action} needs name, e.g. find_visual {{"action": "{action}", "kind": "{kind}", '
                            '"name": "<name>"} (find_visual {"action": "list", "kind": "' + kind + '"} lists them).')
    return VSV._handle({"action": f"{action}_{kind}", "name": name}, owner, session_id)


async def do_find_visual(content: Any, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    from src.tools.impl.visuals import is_help_call
    args = _args(content)
    if isinstance(args, Exception):
        return invalid_args(f'{args}. Example: find_visual {{"action": "list", "kind": "rig"}}')
    if not isinstance(args, dict):
        return invalid_args("Arguments must be a JSON object.")
    action = _key(args.get("action"))
    for other, actions in VISUAL_TOOL_ACTIONS.items():
        if action in actions:
            return invalid_args(f"action {action} saves or builds an item: {other} {_ACTION_EXAMPLE[action]}; "
                                "nothing ran.")
    if action in ("save_look", "save_effects"):
        field = action
        return invalid_args(f"find_visual saves nothing; nothing ran. Save from any make tool with {field}: "
                            f'make_graphic {{"{field}": {{"name": "Brand", ...}}}} (no route = save only).')
    if is_help_call(args) and not action:
        return help_text(FIND, args.get("about"))
    if inline_owner(args) is not None and not action:
        owner_tool = inline_owner(args)
        return invalid_args(f"find_visual renders nothing; nothing ran: {owner_tool} {_ROUTE_EXAMPLE[owner_tool]}")
    stray = sorted(k for k in args if k not in _find_keys())
    if stray:
        return invalid_args(f"{', '.join(stray)}: not a find_visual argument; nothing ran. It renders nothing: render, "
                            "replace or undo with the make tool that made the item.")
    from src.gallery import asset_packs as AP
    with AP.scope(owner):
        return await asyncio.to_thread(_find, args, owner, session_id)


def _find_keys() -> set:
    """find_visual's own arguments plus the old forms it still reads (studio wrapper, show by id, look name)."""
    from src.tools.schemas import function_schema
    return set(function_schema(FIND)["parameters"]["properties"]) | {"studio", "id", "image_id", "look", "template"}


# ── edit_video clip visuals ───────────────────────────────────────────────

def clip_visual_error(visual: Any) -> str:
    """'' when an animation clip's ``visual`` names its make tool and that tool draws its route, else the fix."""
    if not isinstance(visual, dict):
        return ('visual: a make tool call as an object, e.g. {"tool": "draw_custom", "scene": {...}} (tool: '
                "make_graphic | draw_custom | animate_puppets)")
    tool = visual.get("tool")
    owner = inline_owner({k: v for k, v in visual.items() if k != "tool"})
    if tool not in VISUAL_MAKE_TOOLS:
        hint = owner or DRAW
        return (f'visual.tool: which make tool draws it ({", ".join(sorted(VISUAL_MAKE_TOOLS))}), e.g. '
                f'{{"tool": "{hint}", ...{hint} args}}' + (f" (this one: {hint})" if owner else ""))
    if owner not in (None, tool):
        return f"visual.tool: {tool} does not draw this route; {owner} does: {{\"tool\": \"{owner}\", ...}}"
    return ""


def clip_visual_args(visual: Dict[str, Any]) -> Dict[str, Any]:
    """The engine args of a clip visual (its ``tool`` field dropped; checked at save by ``clip_visual_error``)."""
    return {k: v for k, v in dict(visual).items() if k != "tool"}


def make_tool_for(args: Dict[str, Any]) -> str:
    """The make tool for a call's own fields (storyboard seeds, help lines); draw_custom when none is named."""
    return inline_owner(args) or DRAW

