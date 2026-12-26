"""The visual render engine (``run_visual``) under make_graphic / draw_custom / animate_puppets
(src/tools/impl/visual_tools.py): server-rendered card / diagram / chart / scene saved to Gallery. Gallery
rows it makes carry model ``make_visual:<template>`` (stored marker, kept).

Input: ``template`` + ``fields`` (+ ``animate``), ``spec`` DSL, ``recipe``, ``mermaid``, ``scene`` (own
drawing / storyboard), ``svg`` / ``frames`` or ``from_workspace`` (spec .json, frames folder, image / video
file, a .py script's frames); ``template="help"`` = reference. Output WebP (``format`` png kept).  route
memory per model, error ladder, preview contact sheet / text summary (src/gallery/visuals/route_stats.py).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import re
import os
import time
from typing import Any, Dict, FrozenSet, List, Optional, Tuple, Union

from src.constants import TOOL_INVALID_INPUT_KEY, VISUAL_MAKE_TOOLS
from src.tools.impl import visual_text as VT
from src.tools.utils import invalid_args, tool_args, tool_err

logger = logging.getLogger(__name__)

_RESERVED = {"template", "fields", "spec", "theme", "width", "wiki_page", "about", "font", "style", "format",
             "scene", "svg", "frames", "recipe", "mermaid", "animate", "from_workspace", "fps", "loop", "replace",
             "undo", "saved", "save_template", "action", "quality", "save_copy", "storyboard", "storyboard_exact",
             "project"}
_SVG_KEYS = ("svg", "frames", "fps", "loop", "width", "height", "background", "title", "alt")
# Every engine argument the entry and its routes read (= the make tools' properties, test-checked); on a route
# whose fields come in one object (fields, scene, spec, recipe object, mermaid) any other top-level key is an
# error with a did-you-mean, never dropped
TOOL_ARGS = frozenset({
    "about", "action", "alt", "animate", "background", "card", "cycle", "description", "end", "expression", "face",
    "facing", "fields", "font", "format", "fps", "frames", "from_workspace", "height", "image_id", "joints", "kind",
    "look", "loop", "mermaid", "motion", "name", "pose", "project", "quality", "recipe", "refine", "replace", "rig",
    "save", "save_copy", "save_effects", "save_look", "save_template", "saved", "scene", "segment", "slots", "spec",
    "start", "storyboard", "storyboard_exact", "style", "subject", "svg", "template", "theme", "title", "undo",
    "video", "vision", "width", "wiki_page"})
_OUTER = ("theme", "style", "width", "height", "font", "look", "fps", "loop", "title", "alt", "background")
_ROUTE_KEYS = ("recipe", "mermaid", "scene", "spec", "svg")


def is_help_call(args) -> bool:
    """template=help (or list / templates / ?), or ``about`` with nothing to render: reference text only (the
    same test classifies the call as a read for the reviewer)."""
    from src.trust.capabilities import _visual_help_call
    return isinstance(args, dict) and _visual_help_call(args)


def _err(msg: str) -> Dict[str, Any]:
    return tool_err(msg, trust="own")


def _spec_from(args: Dict[str, Any]):
    spec = args.get("spec")
    if isinstance(spec, str):
        text = spec.strip()
        if not text:
            return None
        try:
            spec = json.loads(text)
        except ValueError as exc:
            raise ValueError(f"spec is not valid JSON ({exc.msg} at char {exc.pos}). "
                             'Example: {"type": "flowchart", "edges": ["Start -> Check", "Check -> Done: ok"]}')
    return spec


def _stray_args(args: Dict[str, Any], where: str) -> None:
    """A top-level key that is no visual-tool argument, on a route whose fields come in one object: an error naming
    where the field goes."""
    from src.gallery.visuals import VisualError
    from src.gallery.visuals.words import close
    stray = [k for k in args if not str(k).startswith("_") and k not in TOOL_ARGS]
    if stray:
        raise VisualError("\n".join(f"{k}: not a {VT.TOOL.get()} argument; {where}" + close(k, TOOL_ARGS, 0.72)
                                     for k in stray[:8]))


def _one_route(args: Dict[str, Any]) -> None:
    """Two routes in one call is an error (one was dropped in silence)."""
    from src.gallery.visuals import VisualError, free_kind
    given = [k for k in _ROUTE_KEYS if args.get(k) not in (None, "", {}, [])]
    if args.get("frames") not in (None, "", []) and "svg" not in given:
        given.append("frames")
    tpl = args.get("template")
    kinds = {"spec" if g == "spec" else free_kind("svg" if g == "frames" else g) for g in given}
    if tpl not in (None, "") and given and "spec" not in kinds and free_kind(tpl) not in kinds:
        given.insert(0, "template")
    if len(given) > 1:
        raise VisualError(f"{' and '.join(given)}: give one route per call (each draws a different visual); "
                          "keep the one you meant and drop the other.")


def _merge_outer(args: Dict[str, Any], fields: Dict[str, Any], kind: Any) -> None:
    """The shared top-level keys (``_OUTER``, ``animate``) into the route's fields; the fields' own value wins. fps
    / loop on a template ride in animate (a still template: an error); animate on a scene / recipe is an
    error (they move by their own keys)."""
    from src.gallery.visuals import VisualError, free_kind
    free = free_kind(kind)
    anim = args.get("animate")
    if anim not in (None, "", False) and free in ("scene", "recipe", "svg", "frames", "svg_file"):
        raise VisualError(f"animate: animates a template or mermaid diagram; a {free} moves by its own keys "
                          "(drop animate).")
    for key in _OUTER + ("animate",):
        val = args.get(key)
        if val in (None, "") or key in fields:
            continue
        if key in ("fps", "loop") and not free:
            from src.gallery.visuals.animate import wanted
            have = fields.get("animate", anim)
            if not wanted(have):
                raise VisualError(f"{key}: a still {kind} has no frames; add animate (build | flow | highlight | "
                                  f"grow) to animate it, or drop {key}.")
            opts = dict(have) if isinstance(have, dict) else {"mode": have} if isinstance(have, str) else {}
            opts.setdefault(key, val)
            fields["animate"] = opts
            continue
        fields[key] = val


def build_request(args: Dict[str, Any]):
    """(template, fields) from tool args; raises ValueError / VisualError. One route per call; the shared
    top-level keys (``_OUTER``) reach every route's fields; on a route whose fields come in one object a key
    that is no visual-tool argument is an error."""
    from src.gallery.visuals import VisualError, free_kind
    _one_route(args)
    spec = _spec_from(args)
    template = args.get("template")
    scene = args.get("scene")
    recipe = _json_arg(args.get("recipe"), "recipe")
    mermaid = args.get("mermaid")
    if recipe not in (None, "", {}):
        if isinstance(recipe, str):
            if isinstance(args.get("fields"), dict):
                _stray_args(args, "recipe fields go at the top level or inside fields")
                fields = args["fields"]
            else:
                fields = {k: v for k, v in args.items() if k not in _RESERVED}
            kind = recipe
            from src.gallery.visuals.recipes import recipe_name
            recipe_name(kind, fields)
        elif isinstance(recipe, dict):
            _stray_args(args, "recipe fields go inside the recipe object")
            kind = str(recipe.get("type") or recipe.get("recipe") or "recipe")
            fields = {k: v for k, v in recipe.items() if k not in ("type", "recipe")}
        else:
            raise VisualError('recipe: a recipe name with its fields, e.g. {"recipe": "field", "initial": {...}}; '
                              "template=help about=recipe.")
        fields = dict(fields)
    elif mermaid not in (None, "", {}):
        _stray_args(args, "Mermaid options go inside mermaid")
        fields = dict(mermaid) if isinstance(mermaid, dict) else {"source": str(mermaid)}
        kind = "mermaid"
    elif scene not in (None, "", {}):
        if isinstance(scene, str):
            try:
                scene = json.loads(scene)
            except ValueError as exc:
                raise VisualError(f"scene is not valid JSON ({exc.msg} at char {exc.pos}).")
        if not isinstance(scene, dict):
            raise VisualError('scene must be an object like {"width": 640, "height": 360, "elements": [...]}.')
        _stray_args(args, "scene keys go inside scene")
        kind, fields = "scene", dict(scene)
    elif spec is None and (args.get("svg") or args.get("frames") or free_kind(template) == "svg"):
        _stray_args(args, "raw svg takes svg / frames, fps, loop, width, height, background, title, alt")
        kind = "svg"
        fields = args.get("fields") if isinstance(args.get("fields"), dict) else {}
        fields = {**{k: args[k] for k in _SVG_KEYS if args.get(k) not in (None, "")}, **fields}
    elif spec is not None:
        if not isinstance(spec, dict):
            raise VisualError('spec must be a JSON object like {"type": "bar", "categories": [...], "values": [...]}.')
        _stray_args(args, "template fields go inside spec")
        kind = spec.get("type") or spec.get("template") or template
        if not kind:
            raise VisualError('spec needs a "type" naming the template.')
        fields = {k: v for k, v in spec.items() if k not in ("type", "template")}
        if isinstance(spec.get("fields"), dict):
            fields = {**{k: v for k, v in fields.items() if k != "fields"}, **spec["fields"]}
    else:
        if not template:
            raise VisualError('Give template (with fields) or spec. Call make_graphic with template="help" '
                              "to list the templates.")
        kind = template
        fields = args.get("fields")
        if isinstance(fields, str):
            try:
                fields = json.loads(fields)
            except ValueError:
                raise VisualError("fields must be a JSON object.")
        if fields is None:
            fields = {k: v for k, v in args.items() if k not in _RESERVED}
        elif isinstance(fields, dict):
            _stray_args(args, "template fields go inside fields")
        if not isinstance(fields, dict):
            raise VisualError("fields must be a JSON object.")
        fields = dict(fields)
    if kind != "svg":
        _merge_outer(args, fields, kind)
    return kind, fields


def _json_arg(value, name: str):
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            return json.loads(value)
        except ValueError as exc:
            from src.gallery.visuals import VisualError
            raise VisualError(f"{name} is not valid JSON ({exc.msg} at char {exc.pos}).")
    return value


def route_of(kind: Any, fields: Dict[str, Any]) -> str:
    """Route name for memory / ladder (route_stats.ROUTES), from the built request."""
    from src.gallery.visuals import free_kind
    free = free_kind(kind)
    if free == "scene":
        return "storyboard" if (fields or {}).get("states") else "scene"
    if free == "recipe" and _is_cutout(kind, fields):
        from src.gallery.visuals.cutout import level_of
        return f"cutout_l{level_of(fields)}"
    if free in ("svg", "mermaid", "recipe", "frames"):
        return free
    anim = (fields or {}).get("animate")
    return "animate" if anim not in (None, False, "", "none", "off", {}) else "template"


def _is_cutout(kind: Any, fields: Dict[str, Any]) -> bool:
    from src.gallery.visuals import VisualError
    from src.gallery.visuals.recipes import recipe_name
    try:
        return recipe_name(kind, fields) == "cutout"
    except VisualError:
        return False


def _guess_route(args: Dict[str, Any]) -> str:
    """Route from the arg names alone (for errors raised before the request is built)."""
    from src.gallery import visual_import as VI
    src = args.get("from_workspace")
    if isinstance(src, str) and src.strip():
        found = VI.kind_of(src) if not src.endswith((".frames", "/")) else "dir"
        return {"script": "python", "dir": "frames", "spec": "scene"}.get(found, "file")
    for key, route in (("recipe", "recipe"), ("mermaid", "mermaid"), ("svg", "svg"), ("frames", "svg")):
        if args.get(key) not in (None, "", {}, []):
            return route
    scene = args.get("scene")
    if scene not in (None, "", {}):
        return "storyboard" if isinstance(scene, dict) and scene.get("states") else "scene"
    return "animate" if args.get("animate") not in (None, "", False) else "template"


_KEEP_OUTER = ("theme", "style", "format", "wiki_page", "width", "font", "animate")


def expand_workspace(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]):
    """``from_workspace`` -> (args, route or "", note, spec file read or ""). A .json is read here; other paths
    become kind frames."""
    from src.gallery.visuals import VisualError
    from src.gallery import visual_import as VI
    source = args.get("from_workspace")
    if source in (None, ""):
        return args, "", "", ""
    if not isinstance(source, str):
        raise VisualError("from_workspace must be a workspace path string.")
    # A missing file is named (with how .frames folders are made), never a route problem
    frames = (" A Manim / outis_anim script writes <out>.frames when it runs: run it with the python tool first "
              "(its last line names the folder)." if source.strip().rstrip("/").endswith(".frames") else "")
    try:
        path = VI.resolve(source, owner, session_id)
    except VisualError as exc:
        raise VisualError(str(exc).rstrip(".") + "." + frames)
    if not os.path.exists(path):
        raise VisualError(f"from_workspace: {source} not found in this chat's workspace.{frames} List the folder "
                          "with ls to see what is there.")
    found = VI.kind_of(path)
    made = _made_item(path, owner) if found in ("svg", "image") else None
    if made is not None:
        raise VisualError(made)
    field = _field_file(args, path)
    if field is not None:
        return field, "recipe", "", ""
    if found == "spec":
        inner = VI.read_spec_file(path)
        outer = {k: v for k, v in args.items() if k in _KEEP_OUTER and v not in (None, "")}
        return {**inner, **outer}, "", f"Read {os.path.basename(path)}.", path
    if not found:
        raise VisualError(f"from_workspace: {os.path.basename(path)} is not {VI.accepted()}.")
    if found == "svg":
        fields = {"from_workspace": source, "path": path}
        fields.update({k: args[k] for k in ("title", "alt") if args.get(k) not in (None, "")})
        out = {"template": "svg_file", "fields": fields}
        out.update({k: v for k, v in args.items() if k == "wiki_page" and v not in (None, "")})
        return out, "file", "", ""
    fields = {"from_workspace": source, "path": path}
    fields.update({k: args[k] for k in ("fps", "loop", "title", "alt") if args.get(k) not in (None, "")})
    out = {"template": "frames", "fields": fields}
    out.update({k: v for k, v in args.items() if k in ("theme", "format", "wiki_page") and v not in (None, "")})
    route = {"script": "python", "dir": "frames"}.get(found, "file")
    if route != "file" and VI.made_with(path) == "manim":
        route = "manim"
    return out, route, "", ""


def _made_item(path: str, owner: Optional[str]) -> Optional[str]:
    """The refusal line when ``path`` holds the same bytes as one of this owner's rendered Gallery items (a
    save_copy), else None."""
    from core.database import GalleryImage, SessionLocal
    from src.vault.extras import file_url
    if os.path.isdir(path):
        return None
    try:
        with open(path, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.is_active == True, GalleryImage.file_hash == digest)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.filter(GalleryImage.model.like("make_visual:%")).first()
        if row is None or not row.vault_path:
            return None
        rid, alt, url = row.id, row.caption or row.prompt or "", file_url(row.vault_path) + "&v=" + digest[:10]
    from src.tools.impl.visual_text import TOOL
    return (f"from_workspace: {os.path.basename(path)} is already Gallery item {rid} (a render of yours, same "
            f"bytes): post its Markdown ![{md_alt(alt)}]({url}); to change it, call {TOOL.get()} with "
            f'replace="{rid}" and its whole spec (its .spec.json: from_workspace) (save_copy then overwrites this '
            "copy).")


def _field_file(args: Dict[str, Any], path: str) -> Optional[Dict[str, Any]]:
    """from_workspace values file -> field recipe reading it (``source``): a .csv / .tsv, a .json asked for with
    recipe field, or a .json naming recipe field with inline values (outis_anim export_field). The call's
    other args are the field's options; the file's own options fill the rest at render."""
    from src import constants as c
    from src.gallery.visuals.recipes import recipe_name
    from src.gallery.visuals import VisualError
    low = path.lower()
    if not low.endswith(c.VISUAL_RECIPE_FIELD_SOURCE_EXT) or os.path.isdir(path):
        return None
    asked = args.get("recipe") if isinstance(args.get("recipe"), str) else args.get("template")
    try:
        wants = bool(asked) and recipe_name(asked, args) == "field"
    except VisualError:
        wants = False
    if low.endswith(".json") and not wants:
        try:
            if os.path.getsize(path) > c.VISUAL_DATA_MAX_BYTES:
                return None
            with open(path, "r", encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return None
        if not (isinstance(data, dict) and str(data.get("recipe") or "").lower() == "field"
                and data.get("values") is not None):
            return None
    opts = args.get("fields") if isinstance(args.get("fields"), dict) else \
        {k: v for k, v in args.items() if k not in _RESERVED or k in ("width", "theme", "font", "style", "fps", "loop")}
    opts = {k: v for k, v in opts.items() if k not in ("from_workspace", "recipe", "template", "values",
                                                         "formula")}
    out = {"recipe": "field", **opts, "source": args["from_workspace"], "path": path}
    out.update({k: v for k, v in args.items() if k in ("format", "wiki_page") and v not in (None, "")})
    return out


def output_format(args: Dict[str, Any]) -> str:
    """``format`` arg -> auto | webp | png | svg (missing = the Visuals setting); VisualError otherwise."""
    from src.gallery.visuals.encode import norm_choice
    return norm_choice(args.get("format"))


def spec_of(kind: str, fields: Dict[str, Any], visual, made_by: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Spec file so Edit reopens and export re-renders; ``made_by`` = agent model + route."""
    clean = {k: v for k, v in (fields or {}).items() if k not in ("theme", "style")
             and (not str(k).startswith("_") or k == "_resolved")}
    out = {"template": visual.template, "fields": clean, "theme": visual.theme, "style": visual.style,
           "format": visual.fmt}
    if getattr(visual, "draft", False):
        out["quality"] = "draft"
    if getattr(visual, "poster_ms", 0):
        out["poster_ms"] = int(visual.poster_ms)
    if made_by:
        out["made_by"] = {**made_by, "at": int(time.time())}
    return out


def _draft_tag(visual) -> str:
    """Gallery tag of a draft render (tile badge + Render final)."""
    from src.constants import VISUAL_DRAFT_TAG
    return "," + VISUAL_DRAFT_TAG if getattr(visual, "draft", False) else ""


def _title(spec: Dict[str, Any], visual) -> str:
    return str((spec.get("fields") or {}).get("title") or visual.title
               or visual.template.replace("_", " ").capitalize())


def _save(visual, *, spec: Dict[str, Any], owner: Optional[str], session_id: Optional[str],
              name: str = "", album_id: Optional[str] = None, caption_source: Optional[str] = None):
    """Store image in owner's wiki (``Attachments/``) as Gallery image with spec file."""
    from core.database import Session as _Session, SessionLocal
    from src.vault import gallery as vault_gallery
    sid = None
    if session_id:
        with SessionLocal() as db:
            sid = session_id if db.get(_Session, session_id) is not None else None
    title = name or _title(spec, visual)
    tags = f"visual,{visual.template}" + (",animation" if visual.frames > 1 else "") + _draft_tag(visual)
    return vault_gallery.store_image(
        owner, visual.raster, visual.fmt, name=str(title), prompt=str(title), caption=visual.alt,
        model=f"make_visual:{visual.template}", size=f"{visual.width}x{visual.height}",
        tags=tags, session_id=sid, album_id=album_id,
        meta={"width": visual.width, "height": visual.height, "animated": visual.frames > 1}, spec=spec,
        caption_source=caption_source)


def _row_format(row_id: str, owner: Optional[str]) -> str:
    """Replace target's file format (from its path); LookupError when not this owner's visual."""
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage.vault_path).filter(GalleryImage.id == row_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        hit = q.first()
    if hit is None or not hit[0]:
        raise LookupError("Visual not found")
    ext = hit[0].rsplit(".", 1)[-1].lower()
    if ext not in ("png", "webp", "svg"):
        raise LookupError("Visual not found")
    return ext


def replace_ref(raw: Any, owner: Optional[str]) -> str:
    """The Gallery id a ``replace`` value names: an id, ``gallery:<id>`` (the form every result's next-look line
    uses), ``wiki:<path>``, the item's wiki path or its Link."""
    from urllib.parse import parse_qs, unquote, urlparse
    ref = str(raw or "").strip()
    low = ref.lower()
    if low.startswith("gallery:"):
        return ref.split(":", 1)[1].strip()
    path = ""
    if low.startswith("wiki:"):
        path = ref.split(":", 1)[1].strip()
    elif "path=" in ref and ("?" in ref or ref.startswith("/")):
        path = unquote((parse_qs(urlparse(ref).query).get("path") or [""])[0])
    elif "/" in ref or "." in ref:
        path = ref
    if not path:
        return ref
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage.id).filter(GalleryImage.vault_path == path.lstrip("/"),
                                             GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        hit = q.first()
    return hit[0] if hit else ref


def replace_target(row_id: str, owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    """Stored spec of ``row_id``; LookupError unless it is this owner's rendered image made in this chat
    (``replace`` arg)."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == row_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        spec = vault_gallery.read_spec(row) if row is not None else None
        same_chat = row is not None and (not session_id or row.session_id in (None, session_id))
    if row is None or not isinstance(spec, dict) or not str(row.model or "").startswith("make_visual:"):
        raise LookupError(f"replace: {row_id} is not a rendered visual of yours (give its image id, gallery:<id> "
                          "or its wiki path); drop replace to make a new one.")
    if not same_chat:
        raise LookupError(f"replace: {row_id} was made in another chat; drop replace to make a new one.")
    return spec


_AS_STORED = ("replace", "quality", "format", "save_copy", "wiki_page", "theme", "style")


def _canon_kind(kind: Any, fields: Any) -> str:
    """One name per visual kind (recipe aliases, template aliases)."""
    from src.gallery.visuals import free_kind, resolve_template
    free = free_kind(kind)
    if free == "recipe" or str(kind) == "recipe":
        from src.gallery.visuals.recipes import recipe_name
        try:
            return recipe_name(kind, fields if isinstance(fields, dict) else None)
        except Exception:  # noqa: BLE001
            return str(kind)
    if free:
        return free
    try:
        return resolve_template(kind).name
    except Exception:  # noqa: BLE001
        return str(kind)


def replace_kind_error(kind: Any, fields: Any, spec: Optional[Dict[str, Any]]) -> str:
    """"" or the error when a replace asks for another kind of visual than the stored one (a cutout item that
    would become a bar chart in silence)."""
    if not isinstance(spec, dict) or not spec.get("template"):
        return ""
    stored = _canon_kind(spec["template"], spec.get("fields"))
    asked = _canon_kind(kind, fields)
    if "card" in (stored, asked) or stored == asked:
        return ""
    return (f"replace re-renders the same visual: this item is a {stored}, the call asks for a {asked}. Drop "
            f"replace to make the {asked} as a new item, or send {stored} changes.")


def replace_route(args: Dict[str, Any], spec: Dict[str, Any], owner: Optional[str] = None,
                  session_id: Optional[str] = None) -> Dict[str, Any]:
    """A replace renders exactly what it is sent. With a route (or from_workspace): that. With none: the item
    again, read from its spec file when it records one (missing = an error naming it), else its stored spec
    whole; only call-level keys (``_AS_STORED``) may come with it. VisualError for fields sent without a
    route and for drawings that must be sent again (raw svg, imported files)."""
    from src.gallery.visuals import VisualError, free_kind
    from src.tools.impl import visual_spec_file as SF
    routes = ("template", "recipe", "scene", "spec", "mermaid", "svg", "frames", "from_workspace", "saved",
              "storyboard")
    if any(args.get(k) not in (None, "", {}, []) for k in routes):
        return args
    extra = [k for k, v in args.items() if k not in _AS_STORED and v not in (None, "")]
    rec = SF.recorded(spec)
    if extra:
        how = (f'edit {rec["path"]} and call from_workspace="{rec["path"]}" with replace' if rec
               else "send the whole spec (route + every field) with replace")
        raise VisualError(f"replace renders exactly what it is sent, never a merge: {', '.join(extra[:8])} "
                          f"without a route is not a visual. To change it, {how}.")
    if rec:
        try:
            SF.locate(rec, owner, session_id)
        except VisualError:
            raise VisualError(SF.missing_error(rec))
        return {**args, "from_workspace": rec["path"]}
    tpl = str(spec.get("template") or "")
    stored = spec.get("fields") if isinstance(spec.get("fields"), dict) else {}
    stored = {k: v for k, v in stored.items() if not str(k).startswith("_")}
    free = free_kind(tpl)
    out = dict(args)
    if spec.get("theme") and not out.get("theme"):
        out["theme"] = spec["theme"]
    if free == "recipe":
        out.update(recipe=tpl, fields=stored)
    elif free == "scene":
        out["scene"] = stored
    elif free == "mermaid":
        out["mermaid"] = stored
    elif free or not tpl:
        raise VisualError(f"replace: this item is a {free or 'visual'} drawing; send it again ({'svg / frames' if free == 'svg' else 'from_workspace'}) with replace.")
    else:
        out.update(template=tpl, fields=stored)
    return out


_ROW_KEEP = ("file_hash", "file_size", "width", "height", "size", "tags", "model", "prompt", "caption", "animated")


def _stash_previous(row_id: str, owner: Optional[str]) -> Dict[str, Any]:
    """Copy the visual's current file + spec into the Trash (restorable on its own) and keep the row fields the
    Undo puts back."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == row_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is None or not row.vault_path:
            raise LookupError("Visual not found")
        fields = {k: getattr(row, k) for k in _ROW_KEEP if hasattr(row, k)}
        rel = row.vault_path
    name, token = vault_gallery.trash_copy(owner, rel)
    return {"trash_name": name, "token": token, "row": fields}


def undo_replace(owner, *, image_id: str, token: str, trash_name: str, new_hash: str, row: Dict[str, Any]) -> None:
    """Undo of a visual-tool replace (src/data/bulk_tidy._INTERNAL_UNDO): the previous file + spec back in place
    from the Trash copy (which then leaves the Trash); replaced again since, or the copy gone = left as it is."""
    from core.database import GalleryImage, SessionLocal
    from src.constants import VISUAL_SPEC_SUFFIX
    from src.vault import gallery as vault_gallery, store as vs, trash as vault_trash
    owner = owner or None
    old_file = vault_trash._trash_child(owner, trash_name)
    old_spec = vault_trash._spec_sidecar(owner, trash_name)
    if old_file is None or not old_file.is_file():
        raise ValueError("previous render no longer in the Trash")
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == image_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        img = q.first()
        if img is None:
            raise ValueError("visual not found")
        if (img.file_hash or "") != (new_hash or ""):
            raise ValueError("visual changed again since")
        vault_gallery.replace_file(img, old_file.read_bytes())
        restored = None
        if old_spec is not None:
            spec_path = vs.confine(vs.owner_root(owner), img.vault_path + VISUAL_SPEC_SUFFIX)
            restored = old_spec.read_bytes()
            vault_gallery._write_bytes(spec_path, restored)
        for k, v in (row or {}).items():
            if k in _ROW_KEEP and hasattr(img, k):
                setattr(img, k, v)
        db.commit()
        chat = img.session_id
    if restored is not None:
        _restore_spec_file(owner, restored, chat)
    vault_trash.purge_file(owner, token)
    vault_gallery.forget_thumbs(old_file)


def _restore_spec_file(owner: Optional[str], raw: bytes, session_id: Optional[str]) -> None:
    from src.tools.impl import visual_spec_file as SF
    try:
        spec = json.loads(raw)
    except ValueError:
        return
    rec = SF.recorded(spec)
    args = SF.from_stored(spec) if rec else None
    if args is not None:
        SF.write(args, "", owner=owner, session_id=session_id, existing=rec)


def _rerender_in_place(row_id: str, owner: Optional[str], visual, spec: Dict[str, Any],
                       caption_source: Optional[str] = None):
    """Edit: overwrite visual's image and spec in place."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == row_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        old_spec = vault_gallery.read_spec(row) if row is not None else None
        if row is None or old_spec is None:
            raise LookupError("Visual not found")
        vault_gallery.replace_file(row, visual.raster)
        vault_gallery.write_spec(row, spec)
        row.file_hash = hashlib.sha256(visual.raster).hexdigest()
        row.file_size = len(visual.raster)
        if hasattr(row, "animated"):
            row.animated = visual.frames > 1
        row.tags = f"visual,{visual.template}" + (",animation" if visual.frames > 1 else "") + _draft_tag(visual)
        row.width, row.height = visual.width, visual.height
        row.size = f"{visual.width}x{visual.height}"
        row.model = f"make_visual:{visual.template}"
        title = _title(spec, visual)
        old_title = ((old_spec.get("fields") or {}).get("title") if isinstance(old_spec, dict) else None) \
            or visual.template.replace("_", " ").capitalize()
        if not row.prompt or row.prompt in (row.caption, old_title):
            row.prompt = str(title)
        from src.gallery import trust as gallery_trust
        gallery_trust.set_caption(row, visual.alt, caption_source or gallery_trust.default_source())
        db.commit()
        db.refresh(row)
        db.expunge(row)
        return row


def _render_wanted(kind: str, render_fields: Dict[str, Any], want: str, fmt: str, *, replace: bool = False,
                   pinned: bool = False):
    """(visual, note). ``want`` auto / svg: scene-engine renders come out as animated SVG when every part is vector
    (src/gallery/visuals/vector.py), else ``fmt`` (WebP); svg on a still template = its canvas SVG.
    ``pinned``: ``want`` is the replaced item's own raster format (its cause says so). A raster draft that
    is raster only because it is a draft gets ``draft_raster`` (its final can be SVG)."""
    from src.constants import VISUAL_PNG_SCALE
    from src.gallery.visuals import free_kind, render
    from src.gallery.visuals import vector as VEC
    if free_kind(kind) == "svg_file":
        note = "" if want in ("auto", "svg") else (f"Kept as SVG (format {want} ignored): the file is served as "
                                                    "itself so its animation plays.")
        return render(kind, render_fields, fmt="svg"), note
    if want not in ("auto", "svg"):
        visual = render(kind, render_fields, fmt=fmt, scale=VISUAL_PNG_SCALE)
        if pinned:
            visual.raster_why = (f"kept {want.upper()}: this item's file format (a replace keeps its file; a new item "
                                 "without replace can be vector SVG)")
        return visual, ""
    with VEC.wanting(want) as state:
        visual = render(kind, render_fields, fmt=fmt, scale=VISUAL_PNG_SCALE)
    visual.draft_raster = bool(state.get("draft_raster"))
    if visual.fmt == "svg":
        return visual, ""
    if want == "auto" and not state["why"] and visual.frames <= 1 and _vector_card(visual.template):
        still = render(kind, render_fields, fmt="svg", embed_fonts=True)
        if still.svg:
            still.raster, still.fmt = still.svg.encode("utf-8"), "svg"
            return still, ""
    why = "; ".join(state["why"])
    if want == "svg" and not state["why"]:
        still = render(kind, render_fields, fmt="svg", embed_fonts=True)
        if still.svg:
            still.raster, still.fmt = still.svg.encode("utf-8"), "svg"
            return still, ""
        why = "imported frames or raw svg drawings are pictures"
    visual.raster_why = why or "not all vector"
    if replace:
        inner = visual.fmt.upper()
        visual.raster = VEC.wrap_raster(visual.raster, visual.fmt, visual.width, visual.height, title=visual.title,
                                        alt=visual.alt, animated=visual.frames > 1)
        visual.fmt = "svg"
        visual.wrapped = True
        return visual, (f"Output: raster-in-SVG because {visual.raster_why}: the SVG file (same path and links) "
                        f"holds the animation as {inner}; it plays the same, but is no longer sharp at any size.")
    if want == "svg":
        return visual, (f"Output: raster {visual.fmt.upper()}, not the SVG asked, because {visual.raster_why}. SVG "
                        "needs every part drawn from shapes and text (no images or sprites; effects only the SVG ones, "
                        "about=effects).")
    if why:
        return visual, f"Output: raster {visual.fmt.upper()} because {why}."
    return visual, ""


def _vector_card(template: str) -> bool:
    """A card method (drawn on the vector canvas only: no photos, no frame effects)."""
    from src.gallery.visuals import resolve_template
    if str(template) == "card":
        return True
    try:
        tpl = resolve_template(template)
    except Exception:  # noqa: BLE001
        return False
    return getattr(tpl, "group", "") == "card"


def _file_px(visual) -> str:
    if visual.fmt == "svg" or not visual.raster:
        return ""
    try:
        from PIL import Image
        import io as _io
        with Image.open(_io.BytesIO(visual.raster)) as im:
            fw, fh = im.size
    except Exception:  # noqa: BLE001
        return ""
    if (fw, fh) == (visual.width, visual.height) or not visual.width:
        return ""
    return f" (file {fw}x{fh} px, {fw / visual.width:.3g}x)"


def _preview_raster(kind: str, render_fields: Dict[str, Any], visual):
    """The visual the preview sheet samples: an SVG visual is drawn once more as a draft WebP (frames to look at)."""
    if visual.fmt != "svg":
        return visual
    from src.gallery.visuals import render
    dflt = render_fields.get("_defaults")
    old = getattr(dflt, "quality", None)
    if dflt is not None:
        dflt.quality = "check"
    try:
        return render(kind, render_fields, fmt="webp")
    finally:
        if dflt is not None:
            dflt.quality = old


def _style_label(fields: Dict[str, Any], visual, kind: str = "") -> str:
    """What the result says the visual looks like: the applied look's name, else the scenery (it sets the
    background), else theme + card style (cards only: an import keeps its own pixels, so none; other drawn
    routes: the theme)."""
    low = {str(k).lower(): v for k, v in (fields or {}).items()} if isinstance(fields, dict) else {}
    look = low.get("look")
    if isinstance(look, str) and look.strip():
        return f'look "{look.strip()}"'
    if isinstance(look, dict):
        return f'look "{look["name"]}"' if look.get("name") else "own look"
    scenery = low.get("scenery")
    if isinstance(scenery, str) and scenery.strip():
        return f"scenery {scenery.strip()}"
    if scenery:
        return "own scenery"
    from src.constants import ASSET_STYLES
    if str(low.get("style") or "").lower() in ASSET_STYLES:
        return f"{str(low['style']).lower()} art style"
    from src.gallery.visuals import free_kind
    free = free_kind(kind)
    if free in ("frames", "svg_file"):
        return ""
    if free:
        return f"{visual.theme} theme"
    return f"{visual.theme}, {visual.style} style"


def md_alt(alt: str) -> str:
    """Alt text safe inside ``![...](url)``: brackets become parentheses (balanced, so the image syntax never
    closes early), line breaks become spaces."""
    return " ".join(str(alt or "").replace("[", "(").replace("]", ")").split())


def _strict_unknown(ignored, strict_keys) -> List[str]:
    """Unknown keys that fail the call. ``strict_keys`` True = all; a set of names = only those (a batch: the
    call's shared fields; data columns of the rows stay notes)."""
    if not strict_keys or not ignored:
        return []
    rows = [str(k) for k in ignored]
    if not isinstance(strict_keys, bool):
        rows = [k for k in rows if re.match(r"[^\s;.(\[]*", k).group(0) in strict_keys]
    return rows[:10]


def render_compute(kind: str, render_fields: Dict[str, Any], want: str, fmt: str, *, replace: bool = False,
                   strict_keys: Union[bool, FrozenSet[str]] = False, preview: bool = False):
    """The render alone, no store (a render process runs it; ``render_jobs``): (visual, vector note, render report,
    look of the file or None, defaults as the render left them)."""
    from src.gallery.visuals import render_report as RR
    with RR.collecting() as col:
        visual, vector_note = _render_wanted(kind, render_fields, want, fmt, replace=replace, pinned=replace)
    rows = _strict_unknown(visual.ignored, strict_keys)
    if rows:
        from src.gallery.visuals import VisualError
        raise VisualError("Invalid " + (str(kind) if kind else "visual") + ":\n- " + "\n- ".join(
            f"{k.split(';')[0]}: unknown key{k[len(k.split(';')[0]):]}" for k in rows)
            + "\nNothing was saved; fix the name (or drop the key) and call again.")
    rep = col.report if visual.template != "svg_file" else None
    if rep is not None:
        RR.set_output(rep, *_output_kind(visual))
    look = _look(kind, render_fields, visual, rep) if preview else None
    return visual, vector_note, rep, look, render_fields.get("_defaults")


def render_and_save(kind: str, fields: Dict[str, Any], *, owner: Optional[str] = None,
                    session_id: Optional[str] = None, wiki_page: str = "", replace_id: str = "",
                    name: str = "", album_id: Optional[str] = None,
                    caption_source: Optional[str] = None, fmt: Optional[str] = None,
                    made_by: Optional[Dict[str, Any]] = None, preview: str = "",
                    keep_previous: bool = False, quality: str = "final", save_copy: str = "",
                    strict_keys: Union[bool, FrozenSet[str]] = False, quality_given: bool = True,
                    spec_source: str = "", spec_file: bool = False) -> Dict[str, Any]:
    """Render, store in Gallery, optionally insert into wiki page. ``fmt`` webp (default) | png; a replace keeps
    the file's own format (its path and links stay). ``preview`` "image" adds a contact sheet (``images``),
    "text" a motion summary line. ``strict_keys`` (visual-tool): an unknown field is an error (nothing
    saved); ``quality_given``: the call named quality (the vector-draft line only then). ``spec_source`` =
    the spec file this call read (recorded); ``spec_file`` = write a new one when the item has none; a
    replace always writes the item's recorded file (visual_spec_file)."""
    from src.vault.extras import file_url
    from src.gallery.visual_sources import prepare
    from src.gallery.visuals.encode import norm_choice
    want = _row_format(replace_id, owner) if replace_id else norm_choice(fmt)
    fmt = want if want in ("webp", "png") else "webp"
    render_fields, store_fields, data_note = prepare(kind, fields, owner=owner, session_id=session_id,
                                                     strict=bool(strict_keys))
    if render_fields.get("_defaults") is not None:
        render_fields["_defaults"].quality = quality
    from src.gallery import render_gate, render_jobs
    from src.gallery.visuals import render_report as RR
    with render_gate.slot():
        visual, vector_note, rep, look, dflt = render_jobs.run(
            render_compute, kind, render_fields, want, fmt, replace=bool(replace_id), strict_keys=strict_keys,
            preview=bool(preview))
    if dflt is not None:
        render_fields["_defaults"] = dflt
    if isinstance(store_fields, dict) and render_fields.get("_defaults") is not None:
        from src.gallery.visuals.defaults import resolved_of
        store_fields = {**store_fields, "_resolved": resolved_of(render_fields["_defaults"])}
    spec = spec_of(kind, store_fields, visual, made_by)
    if rep is not None:
        spec["render_report"] = rep
    file_rec, file_problem = _spec_file(kind, fields, spec, visual, owner=owner, session_id=session_id,
                                        replace_id=replace_id, spec_source=spec_source, allow_new=spec_file)
    if file_rec:
        spec["made_by"] = {**(spec.get("made_by") or {}), "spec_file": file_rec}
    previous = None
    if replace_id and keep_previous:
        previous = _stash_previous(replace_id, owner)
    if replace_id:
        row = _rerender_in_place(replace_id, owner, visual, spec, caption_source=caption_source)
    else:
        row = _save(visual, spec=spec, owner=owner, session_id=session_id, name=name, album_id=album_id,
                        caption_source=caption_source)
    url = file_url(row.vault_path) + "&v=" + (row.file_hash or "")[:10]
    out: Dict[str, Any] = {
        "exit_code": 0,
        "image_id": row.id,
        "image_url": url,
        "vault_path": row.vault_path,
        "image_prompt": visual.alt,
        "image_model": f"make_visual:{visual.template}",
        "image_size": f"{visual.width}x{visual.height}" + _file_px(visual),
        "image_quality": "",
        "format": visual.fmt,
        "frames": visual.frames,
        "animated": visual.frames > 1,
        "visual_draft": bool(getattr(visual, "draft", False)),
        "alt": visual.alt,
        "template": visual.template,
        "theme": visual.theme,
        "style": visual.style,
        "markdown": f"![{md_alt(visual.alt)}]({url})",
        "replaced": bool(replace_id),
    }
    if replace_id:
        out["replaced_id"] = row.id
    what = (f"{visual.frames}-frame animation, {visual.duration_ms / 1000:g}s" if visual.frames > 1 else "still")
    if visual.template == "svg_file":
        what = ("animation" + (f", {visual.duration_ms / 1000:g}s" if visual.duration_ms else "")
                if visual.frames > 1 else "still")
    saved = (f"replaced Gallery image {row.id} in place (same file, links and embeds)" if replace_id
             else "saved it to the Gallery")
    label = _style_label(fields, visual, kind)
    lines = [f"Rendered {visual.template} ({visual.width}x{visual.height} {visual.fmt.upper()} {what}"
             f"{', ' + label if label else ''}) and {saved} (wiki file {row.vault_path}). Image ID: {row.id}",
             f"Link: {url}",
             f"Alt text: {visual.alt}",
             f"Markdown for a document: {out['markdown']}"]
    if file_rec:
        out["spec_file"] = file_rec["path"]
        lines.append(f"Spec file: {file_rec['path']} (the whole spec; to change this visual edit the file, then "
                     f'{VT.TOOL.get()} from_workspace="{file_rec["path"]}" replace="{row.id}").')
    if file_problem:
        lines.append(file_problem)
    if re.fullmatch(r"(Animation|Illustration)(\. [\d.]+s)?", str(visual.alt or "").strip()):
        lines.append('Alt text says nothing about the picture: add "alt" (what it shows, one sentence) to the '
                     f'{"spec file" if file_rec else "spec"} and render again with replace="{row.id}" so readers '
                     "and search get it.")
    if data_note:
        lines.append(data_note)
    if visual.template == "svg_file":
        lines.append("Served as the SVG file itself: its CSS / SMIL animation plays in the Gallery, chat and wiki "
                     "pages; the Gallery keeps a still poster (first state) for thumbnails.")
    elif visual.fmt == "svg" and visual.frames > 1 and not getattr(visual, "wrapped", False):
        what_svg = ("plays in the Gallery, chat and wiki pages (Lottie export in the Gallery); render_video renders it "
                    "to frames when used as a clip")
        lines.append("Output: vector SVG (CSS animation, sharp at any size)"
                     + ("; " + what_svg if VT.once(session_id, what_svg) else "") + ".")
    elif visual.fmt == "svg" and not getattr(visual, "wrapped", False):
        lines.append("Output: vector SVG still (sharp at any size); shows in the Gallery, chat and wiki pages.")
    if vector_note and not (rep is not None and vector_note.startswith("Output: raster ")
                            and ", not the SVG asked" not in vector_note):
        lines.append(vector_note)
    bad = RR.not_met(rep) if rep is not None else []
    if bad:
        from src.tools import outcome as OC
        OC.set_outcome(out, OC.PARTIAL, f"not met: {len(bad)} render report point{'s' if len(bad) > 1 else ''}")
    if rep is not None:
        intended = RR.intended(store_fields)
        if intended:
            lines.append(intended)
        lines.append(RR.text(rep))
        file_line = _file_line(visual, rep)
        if file_line:
            lines.append(file_line)
    if preview:
        sheet, closeups, summary, shows = look
        if summary:
            lines.append(summary)
        if preview == "image" and sheet:
            out["images"] = [{"mimeType": "image/jpeg", "data": base64.b64encode(sheet).decode("ascii")}]
            if closeups:
                out["images"].append({"mimeType": "image/jpeg", "data": base64.b64encode(closeups).decode("ascii")})
            lines.append(f"Preview attached: {shows}")
    if previous is not None:
        from src.tools import list_forms
        undo = list_forms.single_undo(VT.TOOL.get(), "replace", row.vault_path, [{
            "op": "internal", "name": "visual_replace", "label": row.vault_path,
            "args": {"image_id": row.id, "token": previous["token"], "trash_name": previous["trash_name"],
                     "new_hash": row.file_hash or "", "row": previous["row"]}}], owner=owner)
        if undo:
            undo.pop("undo_hint", None)
            lines.append(f'The previous render is in the Trash. Undo: {VT.TOOL.get()} undo="{undo["undo"]}" (or the '
                         "user's Undo on this call / in Activity).")
            out.update(undo)
    if visual.fmt == "svg" and visual.frames > 1 and quality == "draft":
        out["visual_draft"] = False
        if quality_given:
            lines.append("quality draft does not apply to vector SVG: this file is already the final one (full "
                         "size, the fps asked); no quality \"final\" call needed.")
    elif getattr(visual, "draft", False) and getattr(visual, "draft_raster", False) and not replace_id:
        out["visual_draft_vector"] = True
        again = (f'{VT.TOOL.get()} from_workspace="{file_rec["path"]}"' if file_rec else "call again")
        lines.append(f"Draft render (raster only because drafts with effects are raster): check motion and timing "
                     f"on it; when it is right, {again} with quality \"final\" WITHOUT replace for the vector SVG "
                     f"to keep (a replace keeps this {visual.fmt.upper()} file), then trash this draft: manage_gallery "
                     f"action=trash image_ids=[\"{row.id}\"].")
    elif getattr(visual, "draft", False):
        lines.append(f"Draft render: check motion and timing on it; when it is right, call again with quality "
                     f"\"final\" and replace=\"{row.id}\" (full size and fps) for the version to keep.")
    if visual.notes:
        from src.gallery.visuals.words import Explain
        uniq = [n for n in dict.fromkeys(visual.notes) if str(n).strip()]
        shown, again = VT.fresh(session_id, [str(n).strip().rstrip(".") for n in uniq if isinstance(n, Explain)])
        shown = set(shown)
        notes = [str(n).strip().rstrip(".") for n in uniq
                 if not isinstance(n, Explain) or str(n).strip().rstrip(".") in shown]
        if notes:
            lines.append("Note: " + notes[0] + "." if len(notes) == 1
                         else "Notes:\n" + "\n".join(f"- {n}." for n in notes))
        if again:
            lines.append(f"({again} explanation{'s' if again > 1 else ''} shown earlier in this chat still "
                         f"appl{'y' if again > 1 else 'ies'}; not repeated.)")
    if visual.ignored:
        near = [k for k in visual.ignored[:10] if "did you mean" in k]
        if near:
            lines.insert(0, "Not applied: " + "; ".join(f"{k.split(';')[0]} is not a field{k[len(k.split(';')[0]):]}"
                                                       for k in near) + " Fix the name and call again if it mattered.")
        rest = [k for k in visual.ignored[:10] if k not in near]
        if rest:
            lines.append("Ignored unknown fields: " + ", ".join(rest))
    if save_copy:
        try:
            old_hash = str(((previous or {}).get("row") or {}).get("file_hash") or "")
            where, overwrote, swapped = workspace_copy(save_copy, visual, _title(spec, visual), owner=owner,
                                                       replaces=old_hash)
            out["workspace_copy"] = where
            lines.append(f"Copy in the workspace: {where} (same file as the Gallery item"
                         + ("; it replaced the earlier copy of this item" if overwrote else "")
                         + (f"; {swapped}" if swapped else "") + ").")
        except (OSError, ValueError) as exc:
            out["workspace_copy_error"] = str(exc)
            lines.append(f"Saved to the Gallery, but the workspace copy failed: {exc}")
    if wiki_page:
        from src.vault import gallery as vault_gallery, store as vault_store
        try:
            placed = vault_gallery.embed_for(owner, row)
            page = vault_gallery.insert_into_page(owner, wiki_page, placed["embed"])
            out["wiki"] = {"path": placed["path"], "embed": placed["embed"],
                           "page": (page or {}).get("path") or wiki_page}
            lines.append(f"Inserted into wiki page {out['wiki']['page']} as ![[{placed['embed']}]].")
        except vault_store.VaultError as exc:
            out["wiki_error"] = str(exc)
            lines.append(f"Saved to the Gallery, but the wiki insert failed: {exc}")
    out["next_look"] = next_look(row.id, visual, rep)
    lines.append(out["next_look"])
    out["output"] = "\n".join(lines)
    return out


def _stored_spec(row_id: str, owner: Optional[str]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """(stored spec, chat id) of a Gallery visual; (None, None) when not found."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == row_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is None:
            return None, None
        return vault_gallery.read_spec(row), row.session_id


def _spec_file(kind: str, fields: Dict[str, Any], spec: Dict[str, Any], visual, *, owner: Optional[str],
               session_id: Optional[str], replace_id: str, spec_source: str,
               allow_new: bool) -> Tuple[Optional[Dict[str, str]], str]:
    """(the item's spec file record, problem line). Read by this call = recorded as is; else the replaced item's
    file is written with this render's spec (Adjust, Render final and inline replaces keep it whole), or a
    new one when ``allow_new``."""
    from src.tools.impl import visual_spec_file as SF
    if spec_source:
        return SF.record_of(spec_source), ""
    existing, sid = None, session_id
    if replace_id:
        stored, row_sid = _stored_spec(replace_id, owner)
        existing, sid = SF.recorded(stored), row_sid or session_id
    if not existing and not allow_new:
        return None, ""
    args = SF.file_args(kind, fields)
    if args is None:
        return None, ""
    return SF.write(args, _title(spec, visual), owner=owner, session_id=sid, existing=existing, allow_new=allow_new)


def next_look(image_id: str, visual, rep) -> str:
    """The exact call for a later look at the saved file."""
    if visual.frames > 1 and visual.template != "svg_file" and rep and rep.get("beats"):
        return (f'Next look: inspect_media path="gallery:{image_id}" at_beats=true (frames of this saved file at '
                "its beat times, with the report); at=[seconds, ...] for other times.")
    if visual.frames > 1:
        return (f'Next look: inspect_media path="gallery:{image_id}" at=[seconds, ...] (frames of this saved '
                "file at those times).")
    return f'Next look: inspect_media path="gallery:{image_id}".'


def _file_line(visual, rep: Dict[str, Any]) -> str:
    """The saved file's own size / fps when they differ from the design frame the Measured line speaks in (a draft
    is smaller and slower)."""
    try:
        W, H = rep["size"]
    except (KeyError, TypeError, ValueError):
        return ""
    fw, fh = int(visual.width or 0), int(visual.height or 0)
    dur = (visual.duration_ms or 0) / 1000
    ffps = round(visual.frames / dur, 2) if visual.frames > 1 and dur > 0 else 0
    dfps = float(rep.get("fps") or 0)
    same_size = (fw, fh) == (int(W), int(H))
    same_fps = not ffps or not dfps or abs(ffps - dfps) < 0.6
    if same_size and same_fps or not fw:
        return ""
    draft = " (draft)" if getattr(visual, "draft", False) else ""
    return (f"This file: {fw}x{fh}" + (f" @{ffps:g} fps" if ffps else "") + f"{draft}; Measured px and times are in "
            f"the {int(W)}x{int(H)}" + (f" @{dfps:g} fps" if dfps else "") + " design frame.")


def _output_kind(visual) -> Tuple[str, str]:
    """(vector | raster-in-SVG | raster, the input that made it raster)."""
    if getattr(visual, "wrapped", False):
        return "raster-in-SVG", getattr(visual, "raster_why", "")
    if visual.fmt == "svg":
        return "vector", ""
    return "raster", getattr(visual, "raster_why", "") or f"format {visual.fmt} asked"


def _look(kind: str, render_fields: Dict[str, Any], visual, rep):
    """(sheet JPEG, close-up JPEG, summary line, what the sheet shows): frames of the SAVED file at the report's
    picks (beat key moments, camera changes, start, end) or spread over the clip; a re-render for checking only
    when the saved file cannot be drawn here (said so)."""
    from src.gallery.visuals import preview as P
    animated = visual.frames > 1
    dur = (visual.duration_ms or 0) / 1000
    if rep and rep.get("picks"):
        picks, crops = rep["picks"], rep.get("closeups") or []
    else:
        n = P.pick_count(dur) if animated else 1
        last = max(0.0, dur - 0.001)
        picks = [{"t": round(k * last / max(1, n - 1), 3), "label": ""} for k in range(n)]
        crops = []
    try:
        look = P.delivered_look(visual.raster, visual.fmt, picks, crops)
    except Exception as exc:  # noqa: BLE001
        why = str(exc) or type(exc).__name__
        try:
            sheet, summary, shows = P.preview_of(_preview_raster(kind, render_fields, visual), delivered=visual,
                                                 camera=bool((rep or {}).get("camera")))
        except Exception:  # noqa: BLE001
            logger.warning("visual preview failed", exc_info=True)
            return None, None, "", ""
        return sheet, None, summary, f"a re-render for checking, NOT the saved file ({why}): {shows}"
    summary = P.summary_line(visual, look["images"], camera=bool((rep or {}).get("camera")))
    shows = (f"frames of the saved file (drawn from {look['drawn_from']}) at "
             + ", ".join(f"{p['t']:g}s" + (f" {p['label']}" if p.get("label") else "") for p in look["frames"])
             + ", left to right" + (", top to bottom" if len(look["frames"]) > 4 else "")
             + " (time and what in each corner).")
    if look.get("closeups"):
        shows += " Second image: full-size close-ups of each acting character at its beats' key moments."
    if rep and rep.get("beats"):
        shows += " Position, depth, timing and expression are answered by the Measured lines; the frames confirm them."
    return look["sheet"], look.get("closeups"), summary, shows


def workspace_copy(raw: str, visual, title: str, *, owner: Optional[str], replaces: str = "") -> Tuple[str, bool]:
    """Write the visual's file into the chat's workspace (``save_copy``): a file path (its extension must match the
    format; none = added) or a folder (ends in "/", or exists: <title>.<ext> inside). A taken name gets -1,
    -2 ..., except the copy of the item this render replaces (its bytes hash to ``replaces``, the item's
    file hash before the replace): that file is overwritten. Returns (the /workspace path, overwritten)."""
    from src.tools.execution import _resolve_tool_path, get_active_workspace
    from src.tools.impl.document_export import ExportError, _same_file, save_to_workspace
    from src.trust.security import owner_is_admin_or_single_user
    if not get_active_workspace():
        raise ValueError("save_copy needs this chat's workspace folder (none is open)")
    if not owner_is_admin_or_single_user(owner):
        raise ValueError("save_copy: workspace files are admin-only here")
    raw = str(raw or "").strip()
    ext = "." + str(visual.fmt or "webp").lower()
    folder = raw.endswith("/") or os.path.isdir(_resolve_tool_path(raw))
    if folder:
        stem = re.sub(r"[^A-Za-z0-9._ -]+", "", str(title or "visual")).strip().replace(" ", "_") or "visual"
        raw = raw.rstrip("/") + "/" + stem + ext
    have = os.path.splitext(raw)[1].lower()
    swapped = ""
    if not have:
        raw += ext
    elif have != ext:
        swapped = raw
        raw = raw[:-len(have)] + ext
    overwrote = _same_file(_resolve_tool_path(raw), replaces)
    try:
        where = save_to_workspace(raw, "", visual.raster, owner=owner, outside=False, label=VT.TOOL.get(),
                                  replace_sha256=replaces)
    except ExportError as exc:
        raise ValueError(str(exc))
    return where, overwrote, (f"asked {swapped}; the output is {ext[1:].upper()}, so the copy is {where}"
                              if swapped else "")


def check_save_copy(raw: str, fixed_ext: str, *, owner: Optional[str]) -> None:
    """``save_copy`` checked BEFORE the render (nothing saved on a bad path): a chat workspace, admin, a path
    inside it, and the extension when the format is fixed (asked, or a replaced item's file). ValueError
    names the problem."""
    from src.tools.execution import _resolve_tool_path, get_active_workspace
    from src.trust.security import owner_is_admin_or_single_user
    if not get_active_workspace():
        raise ValueError("save_copy needs this chat's workspace folder (none is open)")
    if not owner_is_admin_or_single_user(owner):
        raise ValueError("save_copy: workspace files are admin-only here")
    raw = str(raw or "").strip()
    try:
        _resolve_tool_path(raw.rstrip("/") or ".")
    except ValueError as exc:
        raise ValueError(f"save_copy {raw}: {exc}")
    have = os.path.splitext(raw)[1].lower() if not raw.endswith("/") else ""
    if fixed_ext and have and have not in (fixed_ext, ".") and not os.path.isdir(_resolve_tool_path(raw)):
        raise ValueError(f"save_copy {raw}: the output is {fixed_ext[1:].upper()}; give a path ending in "
                         f"{fixed_ext} (or a folder)")


def draft_reminder(tool_events) -> str:
    """System note when this turn's visual renders of some visual are all drafts (no final render of the same
    Gallery item followed); "" otherwise. A raster draft whose final is a new vector item
    (``visual_draft_vector``) counts as done once any final render followed it."""
    drafts, finals, vector, made_by = [], set(), set(), {}
    last_final = -1
    for n, ev in enumerate(tool_events or []):
        if not isinstance(ev, dict) or ev.get("tool") not in VISUAL_MAKE_TOOLS or not ev.get("image_id"):
            continue
        if ev.get("exit_code") not in (None, 0):
            continue
        iid = str(ev["image_id"])
        made_by[iid] = ev["tool"]
        if ev.get("visual_draft"):
            if iid not in drafts:
                drafts.append(iid)
            finals.discard(iid)
            if ev.get("visual_draft_vector"):
                vector.add((iid, n))
        else:
            finals.add(iid)
            last_final = n
    done_vector = {i for i, n in vector if last_final > n}
    left = [i for i in drafts if i not in finals and i not in done_vector]
    if not left:
        return ""
    ids = ", ".join(f'"{i}"' for i in left[:4])
    tool = made_by[left[-1]]
    from src.constants import VISUAL_SCENE_DRAFT_FPS, VISUAL_SCENE_DRAFT_SIDE
    size = f"{VISUAL_SCENE_DRAFT_SIDE}p, {VISUAL_SCENE_DRAFT_FPS} fps"
    if all(i in {v for v, _n in vector} for i in left):
        return (f"Only draft renders ({size}; raster because drafts with effects are raster) of the visual "
                "exist so far. If the motion and timing are right, call " + tool + " once more with the same request "
                "and quality \"final\" WITHOUT replace (the final is a vector SVG, a new item), then trash the "
                f"draft(s) {ids} with manage_gallery action=trash, then answer. If you still want the user to review "
                "the draft first, say so in your answer.")
    return (f"Only draft renders ({size}) of the visual exist so far. If the motion and timing are right, "
            "call " + tool + " once more with the same request, quality \"final\" and replace set to the draft's "
            f"image id ({ids}) so the user gets the full-size version, then answer. If you still want the user to "
            "review the draft first, say so in your answer (the card has a Render final button).")


def duplicate_reminder(tool_events) -> str:
    """System note when this turn's visual calls made several NEW Gallery items from one workspace source
    (structured: from_workspace arg + replaced false), "" otherwise."""
    made: Dict[str, list] = {}
    for ev in tool_events or []:
        if not isinstance(ev, dict) or ev.get("tool") not in VISUAL_MAKE_TOOLS or not ev.get("image_id"):
            continue
        if ev.get("exit_code") not in (None, 0) or ev.get("replaced") is not False:
            continue
        try:
            args = json.loads(ev.get("command") or "{}")
        except (TypeError, ValueError):
            continue
        src = args.get("from_workspace") if isinstance(args, dict) else None
        if isinstance(src, str) and src.strip():
            ids = made.setdefault(src.strip(), [])
            if ev["image_id"] not in ids:
                ids.append(str(ev["image_id"]))
    dup = {k: v for k, v in made.items() if len(v) > 1}
    if not dup:
        return ""
    parts = "; ".join(f"{k}: {len(v)} new items ({', '.join(v[:6])})" for k, v in list(dup.items())[:3])
    return ("This turn's visual calls made several NEW Gallery items from one source (" + parts + "); none "
            "replaced another (replaced: false). Before answering: if they were meant as one item, move the extras "
            "to the Trash with manage_gallery action=trash image_ids=[...] (Undo restores) and keep one; never "
            "describe them as replaced in place. Next time pass replace=<id> to re-render one item.")


def turn_end_reminder(tool_events) -> str:
    """The one end-of-turn visuals note (drafts only, else duplicates)."""
    return draft_reminder(tool_events) or duplicate_reminder(tool_events)


def _failed(route: str, outcome: str, msg: str, plain: bool = False, fields: Any = None) -> Dict[str, Any]:
    """Error result: the error (field + fix), then one ladder line where it helps, then this model's hint (once
    per turn). Validation = nothing rendered or saved: flagged invalid input (not a failed round in the loop).
    ``plain`` (storyboard renders): recorded, but no route advice (the board, not the route, needs the fix)."""
    from src.gallery.visuals import route_stats as RS
    fx_only = outcome == "validation" and _effect_fields_only(msg)
    if fx_only:
        plain = True
        msg += "\nFix the listed value and call again; the rest of the call is fine."
    else:
        RS.record(RS.current_model(), route, outcome)
    ladder = ""
    if outcome == "validation" and not plain:
        if route.startswith("cutout_l"):
            from src.gallery.visuals.cutout import above_l1, step_down
            ladder = step_down(above_l1(fields, msg)) if route != "cutout_l1" else ""
        else:
            ladder = RS.note_failure(route)
    hint = "" if plain else RS.hint(route)
    out = _err("\n".join(x for x in (msg, ladder, hint) if x))
    if outcome == "validation":
        out[TOOL_INVALID_INPUT_KEY] = True
    return out


_FX_PATH = re.compile(r"^- (?:effects|finish|fx|camera|(?:characters|elements|layers)\[\d+\]\.effects)\b")


def _effect_fields_only(msg: str) -> bool:
    """Every listed error ("- <path>: ..." block, before any reference text) sits inside an effects value."""
    rows: list = []
    for ln in str(msg or "").splitlines():
        if ln.startswith("- "):
            rows.append(ln)
        elif rows:
            break
    return bool(rows) and all(_FX_PATH.match(ln) for ln in rows)


def _invalid(msg: str) -> Dict[str, Any]:
    return invalid_args(msg)


async def run_visual(content, owner: Optional[str] = None, session_id: Optional[str] = None, *,
                     tool: str = "draw_custom") -> Dict:
    """The render engine under make_graphic / draw_custom / animate_puppets (src/tools/impl/visual_tools.py checks
    the route belongs to ``tool``; ``tool`` names the calls in hints). The owner's turned-off asset packs
    apply to the whole call (names, listings, about= text)."""
    from src.gallery import asset_packs as AP
    token = VT.TOOL.set(tool)
    try:
        with AP.scope(owner):
            return await _run_visual(content, owner, session_id, tool)
    finally:
        VT.TOOL.reset(token)


async def _run_visual(content, owner: Optional[str], session_id: Optional[str], tool: str) -> Dict:
    from src.gallery.visuals import VisualError
    from src.gallery.visuals import route_stats as RS
    if isinstance(content, dict):
        args = dict(content)
    else:
        try:
            args = tool_args(content)
        except ValueError as e:
            return _invalid(f"{e}. Pass {{\"template\": \"...\", \"fields\": {{...}}}} or {{\"spec\": {{...}}}}.")
    if not isinstance(args, dict):
        return _invalid("Arguments must be a JSON object.")
    from src.tools import list_forms
    if list_forms.undo_requested(args):
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
    replace_id = str(args.get("replace") or "").strip()
    quality_arg = args.get("quality")
    save_copy_arg = args.get("save_copy")
    from src.tools.impl import visual_saved as VSV
    if args.get("undo") not in (None, ""):
        return _invalid(f"undo {args['undo']!r}: undo takes the bulk-<12 hex> id from a replace result "
                        f'({tool} undo="bulk-...").')
    if replace_id:
        replace_id = await asyncio.to_thread(replace_ref, replace_id, owner)
    save_tpl = args.pop("save_template", None)
    saved_from = str(args.get("saved") or "").strip()
    if args.get("saved") not in (None, ""):
        try:
            args = await asyncio.to_thread(VSV.expand_saved, args, owner)
        except VisualError as exc:
            return _failed("template", "validation", str(exc))
    sb_notes, sb_card = [], None
    sb_ref = (args.get("storyboard"), args.get("project")) if args.get("storyboard") not in (None, "") else None
    if args.get("storyboard") not in (None, ""):
        from src.tools.impl.storyboard import card_of, visual_from_storyboard
        try:
            sb_card = await asyncio.to_thread(card_of, owner, session_id, args["storyboard"], args.get("project"))
            args, sb_notes = await asyncio.to_thread(visual_from_storyboard, args, owner, session_id)
        except ValueError as exc:
            return _failed("scene", "validation", exc.text() if hasattr(exc, "text") else str(exc))
    stored_spec = None
    if replace_id:
        try:
            stored_spec = await asyncio.to_thread(replace_target, replace_id, owner, session_id)
            args = await asyncio.to_thread(replace_route, args, stored_spec, owner, session_id)
        except LookupError as exc:
            return _err(str(exc))
        except VisualError as exc:
            return _invalid(str(exc))
    route = _guess_route(args)
    fields = None
    try:
        args, found, read_note, spec_source = await asyncio.to_thread(expand_workspace, args, owner, session_id)
    except (ValueError, VisualError) as exc:
        out = _err(str(exc))
        out[TOOL_INVALID_INPUT_KEY] = True
        return out
    try:
        kind, fields = build_request(args)
        from src.tools.impl import visual_cards as VCA
        kind, fields, card_note = await asyncio.to_thread(VCA.expand, kind, fields, owner)
        route = found or route_of(kind, fields)
        if isinstance(fields, dict):
            from src.gallery.visuals.staging import check_sounds
            inner = fields.get("scene") if isinstance(fields.get("scene"), dict) else fields
            await asyncio.to_thread(check_sounds, inner.get("sounds"), owner)
        fmt = output_format(args)
        cards = None
        if isinstance(fields, dict) and fields.get("batch") not in (None, "", []):
            kind, cards, batch_note = await asyncio.to_thread(VCA.batch_plan, kind, fields, owner, session_id)
            card_note = "\n".join(x for x in (card_note, batch_note) if x)
            route = found or route_of(kind, fields)
    except (ValueError, VisualError) as exc:
        return _failed(route, "validation", str(exc), fields=fields)
    gen_notes = []
    from src.gallery import visual_generate as VG
    if VG.wants(fields):
        try:
            fields, gen_notes = await VG.resolve(fields, owner=owner, session_id=session_id,
                                                 width=_num_or(fields.get("width"), 16),
                                                 height=_num_or(fields.get("height"), 9))
        except VisualError as exc:
            return _err(str(exc))
    wiki_page = str(args.get("wiki_page") or "").strip()
    save_copy = str(save_copy_arg or "").strip() if isinstance(save_copy_arg, str) else ""
    if save_copy_arg not in (None, "") and not save_copy:
        return _invalid('save_copy must be a workspace path string, e.g. "fox.svg" or "out/".')
    if save_copy and not replace_id:
        try:
            check_save_copy(save_copy, "" if fmt == "auto" else "." + fmt, owner=owner)
        except ValueError as exc:
            return _invalid(str(exc))
    if replace_id:
        wrong = replace_kind_error(kind, fields, stored_spec) if cards is None else ""
        if wrong:
            return _invalid(wrong)
        kept_fmt = await asyncio.to_thread(_row_format, replace_id, owner)
        asked_fmt = str(args.get("format") or "").strip().lower()
        if asked_fmt not in ("", "auto", kept_fmt):  # An asked format a replace cannot give
            return _invalid(f"format {asked_fmt}: a replace keeps the item's {kept_fmt.upper()} file; drop format "
                            "(or drop replace for a new item in that format)")
        if save_copy:
            try:
                check_save_copy(save_copy, "." + kept_fmt, owner=owner)
            except ValueError as exc:
                return _invalid(str(exc))
    model = RS.current_model()
    preview = "image" if RS.model_sees_images() else "text"
    quality = _quality_arg(quality_arg)
    if quality is None:
        return _invalid('quality must be "draft" (fast, while iterating) or "final" (once, for the version to keep).')
    made_by = {**({"model": model} if model else {}), "route": route, **({"saved": saved_from} if saved_from else {})}
    try:
        if cards is not None:
            if replace_id:
                return _failed(route, "validation", "batch makes new images; drop replace (or render one card)")
            if save_copy:
                return _invalid("save_copy takes one render; drop it for a batch (or render one card).")

            shared = frozenset(str(k) for k in fields if k not in ("batch", "group_by", "method", "_card_map"))

            def _one(f):
                return render_and_save(kind, f, owner=owner, session_id=session_id, wiki_page=wiki_page, fmt=fmt,
                                       quality=quality, made_by=made_by,
                                       strict_keys=shared,
                                       quality_given=quality_arg not in (None, ""),
                                       name=VCA.row_name(f, fields))
            out = await asyncio.to_thread(VCA.render_batch, kind, cards, _one, bool(fields.get("group_by")))
        else:
            out = await asyncio.to_thread(render_and_save, kind, fields, owner=owner, session_id=session_id,
                                          wiki_page=wiki_page, fmt=fmt, preview=preview, replace_id=replace_id,
                                          keep_previous=bool(replace_id), quality=quality, made_by=made_by,
                                          save_copy=save_copy, strict_keys=True,
                                          quality_given=quality_arg not in (None, ""),
                                          spec_source=spec_source, spec_file=sb_ref is None)
        if card_note:
            out["output"] = card_note + "\n" + out["output"]
        if replace_id and out.get("image_id") != replace_id:  # never a silent new item for a replace
            return _err(f"replace: {replace_id} was not re-rendered in place (got {out.get('image_id')}); "
                        "report this, and do not claim the item was replaced.")
    except VisualError as exc:
        if sb_ref:
            from src.tools.impl.storyboard import explain_render_error
            text = await asyncio.to_thread(explain_render_error, str(exc), owner, session_id, sb_ref[0], sb_ref[1],
                                           args.get("scene"))
            return _failed(route, "validation", text, plain=True)
        return _failed(route, "validation", str(exc), fields=fields)
    except Exception as exc:  # renderer bug: report, don't crash turn
        logger.exception("%s failed", tool)
        return _failed(route, "render", f"Rendering failed: {exc}")
    RS.record(model, route, "ok")
    out["route"] = route
    if route.startswith("cutout_l"):
        from src.gallery.visuals.cutout import NEXT_ADDS, level_of, level_note, needs
        out["output"] += "\n" + level_note(fields, adds=VT.once(session_id, NEXT_ADDS[level_of(fields)]))
        if route != "cutout_l1":
            RS.record_escalation(model, needs(fields))
    elif route in ("scene", "storyboard"):
        from src.gallery.visuals import motion_fx as FX
        fx = FX.needs(fields)
        if fx:
            out["output"] += "\n" + FX.level_note(fields)
            if max(fx.values()) > 1:
                RS.record_escalation(model, {f"scene_{k}": v for k, v in fx.items() if v > 1})
    if read_note:
        out["output"] = read_note + "\n" + out["output"]
    if gen_notes:
        out["output"] = "\n".join(gen_notes) + "\n" + out["output"]
    if sb_notes:
        out["output"] = "\n".join(sb_notes) + "\n" + out["output"]
        if sb_card:
            out["storyboard_card"] = sb_card
    if save_tpl not in (None, "", {}):
        out["output"] += "\n" + await asyncio.to_thread(VSV.save_after_render, save_tpl, out, owner, session_id)
    look = out.get("next_look")
    if look and look in out["output"]:
        out["output"] = "\n".join(ln for ln in out["output"].split("\n") if ln != look) + "\n" + look
    return out


def _quality_arg(value) -> Optional[str]:
    """Draft | final; missing = the Visuals setting image_visual_anim_quality; None = bad."""
    from src.constants import VISUAL_ANIM_QUALITY_DEFAULT, VISUAL_SCENE_QUALITIES
    if value in (None, ""):
        try:
            from src.settings.read import setting
            value = setting("image_visual_anim_quality")
        except Exception:
            value = VISUAL_ANIM_QUALITY_DEFAULT
        value = str(value or VISUAL_ANIM_QUALITY_DEFAULT).strip().lower()
        return value if value in VISUAL_SCENE_QUALITIES else VISUAL_ANIM_QUALITY_DEFAULT
    value = str(value).strip().lower()
    return value if value in VISUAL_SCENE_QUALITIES else None


def _num_or(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)
