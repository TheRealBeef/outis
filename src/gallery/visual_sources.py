"""owner-aware inputs for ``visual-tool``: ``data`` refs (workspace file / document table) and ``code`` vCards
from entities. Resolved before render, so the model never relays the numbers."""
from __future__ import annotations

import copy
import os
from typing import Any, Dict, Optional, Tuple

from src.gallery.visuals import VisualError
from src.gallery.visuals import data as D
from src.gallery.visuals.schema import resolve_template

_TEXT_EXT = {".csv": None, ".tsv": "\t", ".txt": None, ".tab": "\t"}
_XLSX_EXT = {".xlsx", ".xlsm"}


def _workspace_path(ref: Dict[str, Any], owner: Optional[str], session_id: Optional[str],
                    label: str = "data.source") -> str:
    """Absolute path of ``ref``'s file: turn resolver inside a turn, else the chat's workspace root. ``label`` =
    the field named in errors."""
    from src.tools.execution import _resolve_tool_read_path, get_active_workspace
    source = str(ref.get("source") or "").strip()
    if get_active_workspace():
        from src.trust.security import owner_is_admin_or_single_user
        if not owner_is_admin_or_single_user(owner):
            raise VisualError(f"{label}: workspace files are admin-only here"
                              + ("; use document_id." if label == "data.source" else "."))
        try:
            return _resolve_tool_read_path(source)
        except ValueError as exc:
            raise VisualError(f"{label}: {exc}")
    from src.constants import WORKSPACE_MOUNT
    from src.workspace import files as wf
    try:
        root = wf.resolve_root(owner, session_id=ref.get("session_id") or session_id or None)
        stored = str(ref.get("path") or "")
        if stored and os.path.isabs(stored):
            real = os.path.realpath(stored)
            from core.path_confinement import is_inside
            if not is_inside(root.path, real):
                from src.tools.execution import _own_chat_upload_file
                own = _own_chat_upload_file(real, owner or "")
                if own:
                    return own
                raise VisualError(f"{label} is outside this chat's workspace.")
            rel = os.path.relpath(real, root.path)
        else:
            rel = source[len(WORKSPACE_MOUNT) + 1:] if source.startswith(WORKSPACE_MOUNT + "/") else source.lstrip("/")
            if root.prefix and rel.startswith(root.prefix + "/"):
                rel = rel[len(root.prefix) + 1:]
        path, _rel = wf.resolve(root, rel)
    except wf.WorkspaceError as exc:
        raise VisualError(f"{label}: {exc}")
    if not path.is_file():
        raise VisualError(f"{label}: {source} is not a file.")
    return str(path)


def _read_file(path: str, sheet: Any) -> D.Table:
    from src.constants import VISUAL_DATA_MAX_BYTES
    ext = os.path.splitext(path)[1].lower()
    try:
        size = os.path.getsize(path)
    except OSError:
        raise VisualError(f"data.source: {os.path.basename(path)} not found.")
    if size > VISUAL_DATA_MAX_BYTES:
        raise VisualError(f"data.source is {size // 1024 ** 2} MB; the limit is {VISUAL_DATA_MAX_BYTES // 1024 ** 2} MB.")
    with open(path, "rb") as fh:
        blob = fh.read()
    if ext in _XLSX_EXT:
        return D.read_xlsx(blob, sheet)
    text = blob.decode("utf-8-sig", errors="replace")
    if ext == ".json":
        return D.read_json(text)
    if ext in (".md", ".markdown"):
        return _pick_table(D.markdown_tables(text), sheet, os.path.basename(path))
    if ext in _TEXT_EXT:
        return D.read_delimited(text, _TEXT_EXT[ext])
    raise VisualError("data.source must be .csv, .tsv, .txt, .xlsx, .json or .md (a pipe table).")


def _pick_table(tables, sheet: Any, name: str) -> D.Table:
    if not tables:
        raise VisualError(f"{name} has no table (a Markdown pipe table, or CSV text).")
    n = int(sheet) if str(sheet or "").isdigit() else 1
    if not 1 <= n <= len(tables):
        raise VisualError(f"{name} has {len(tables)} table(s); data.sheet picks one by number.")
    return tables[n - 1]


def _read_document(doc_id: str, owner: Optional[str], sheet: Any) -> Tuple[D.Table, str]:
    from core.database import Document, SessionLocal
    with SessionLocal() as db:
        q = db.query(Document).filter(Document.id == str(doc_id), Document.is_active == True)  # noqa: E712
        q = q.filter(Document.owner == owner) if owner else q.filter(Document.owner.is_(None))
        doc = q.first()
        if doc is None:
            raise VisualError(f"data.document_id {doc_id!r}: no such document.")
        title, lang, content = doc.title or "document", (doc.language or "").lower(), doc.current_content or ""
    if lang in ("csv", "tsv"):
        return D.read_delimited(content, "\t" if lang == "tsv" else None), title
    tables = D.markdown_tables(content)
    if not tables and content.count("\n") >= 1 and ("," in content or "\t" in content):
        tables = [D.read_delimited(content)]
    return _pick_table(tables, sheet, title), title


def _data_fields(template: str, fields: Dict[str, Any], owner, session_id) -> Tuple[Dict, Dict, str]:
    ref = D.parse_ref(fields.get("data"))
    stored = dict(ref)
    if ref.get("document_id"):
        table, name = _read_document(ref["document_id"], owner, ref.get("sheet"))
    else:
        path = _workspace_path(ref, owner, session_id)
        stored["path"] = path
        if session_id and not stored.get("session_id"):
            stored["session_id"] = session_id
        table, name = _read_file(path, ref.get("sheet")), os.path.basename(str(ref.get("source") or path))
    if ref.get("sheet") not in (None, ""):
        name += f", {ref['sheet']}"
    filled, summary = D.to_fields(template, table, ref, name)
    given = {k: v for k, v in fields.items() if k != "data"}
    if given.get("note"):
        filled.pop("note", None)
    if given.get("y_label"):
        filled.pop("y_label", None)
    return {**given, **filled}, {**fields, "data": stored}, f"Read {name}: {summary}."


def _field_source(kind: Any, fields: Dict[str, Any], owner, session_id) -> Tuple[Dict, Dict, str]:
    """Field recipe ``source``: a workspace .csv / .tsv / .json of frames read for the owner; the stored spec
    keeps the path (re-renders re-read the file), not the numbers."""
    from src import constants as c
    from src.gallery.visuals.recipes import parse_values_file, recipe_name
    try:
        if recipe_name(kind, fields) != "field":
            return fields, fields, ""
    except VisualError:
        return fields, fields, ""
    ref = {"source": fields.get("source"), "path": fields.get("path"), "session_id": fields.get("session_id")}
    path = _workspace_path(ref, owner, session_id, label="source")
    name = os.path.basename(path)
    if not os.path.isfile(path):
        raise VisualError(f"source: {fields.get('source')} is not a file in this chat's workspace.")
    if not name.lower().endswith(c.VISUAL_RECIPE_FIELD_SOURCE_EXT):
        raise VisualError(f"source {name}: the field reads {', '.join(c.VISUAL_RECIPE_FIELD_SOURCE_EXT)} files of "
                          "frames.")
    if os.path.getsize(path) > c.VISUAL_DATA_MAX_BYTES:
        raise VisualError(f"source {name} is over {c.VISUAL_DATA_MAX_BYTES // 1024 ** 2} MB.")
    with open(path, "rb") as fh:
        text = fh.read().decode("utf-8-sig", errors="replace")
    loaded = parse_values_file(name, text)
    stored = {**fields, "path": path}
    if session_id and not stored.get("session_id"):
        stored["session_id"] = session_id
    frames = loaded.get("values")
    count = len(frames) if isinstance(frames, list) and frames and isinstance(frames[0], list) else 1
    return {**fields, "_source_values": loaded}, stored, f"Read {name}: {count} frame(s)."


def _entity_fields(fields: Dict[str, Any], owner) -> Dict[str, Any]:
    from src.entities import store as es
    try:
        ent = es.get_entity(owner, str(fields["entity_id"]))
    except es.EntityError as exc:
        raise VisualError(f"entity_id: {exc}")
    card = {"name": ent.get("name"), "org": ent.get("org"), "job_title": ent.get("title"),
            "phones": ent.get("phones") or [], "emails": ent.get("emails") or [], "address": ent.get("address")}
    out = {"kind": "vcard", **{k: v for k, v in card.items() if v not in (None, "", [])}}
    # typed fields win over the entity
    out.update({k: v for k, v in fields.items() if v not in (None, "", []) and k != "entity_id"})
    return out


def _image_file(ref: str, owner):
    """Owner's Gallery image (id) or wiki image file (path) -> file path, else None."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery, store as vs
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.filter((GalleryImage.id == ref) | (GalleryImage.vault_path == ref.lstrip("/"))).first()
        if row is not None:
            db.expunge(row)
    if row is not None:
        return vault_gallery.row_file(row)
    try:
        path = vs.confine(vs.owner_root(owner or None), ref.lstrip("/"))
    except vs.VaultError:
        return None
    ok = path.is_file() and not path.is_symlink() and vault_gallery.is_media_name(path.name) \
        and not vault_gallery.is_video_name(path.name)
    return path if ok else None


def _picture_file(ref: str, owner):
    """``_image_file``, an SVG visual as its cached WebP render (an animated one animates)."""
    path = _image_file(ref, owner)
    if path is not None and str(path).lower().endswith(".svg"):
        from src.gallery import visual_raster
        path = visual_raster.for_file(path, quality="final") or path
    return path


def animated_size(ref: str, owner) -> Optional[Tuple[int, int]]:
    """(width, height) when ``ref`` (Gallery id / wiki path) is an animated picture (WebP / APNG / GIF / frames
    import / animated SVG visual), else None."""
    path = _picture_file(str(ref), owner)
    if path is None or str(path).lower().endswith(".svg"):
        return None
    from src.gallery import image_worker
    try:
        meta = image_worker.info(path)
    except image_worker.ImageFailed:
        return None
    if int(meta.get("frames") or 1) < 2:
        return None
    return int(meta.get("display_width") or meta["width"]), int(meta.get("display_height") or meta["height"])


def animated_layout(ref: str, owner) -> Optional[Dict[str, Any]]:
    """An animated picture as a sprite sheet: {cols, rows, count, fps, step, width, height, frames} (its own
    frames, every ``step``-th past VISUAL_SCENE_ANIM_FRAMES; fps keeps its length), else None."""
    import math
    import tempfile
    from src import constants as C
    from src.gallery import image_worker
    size = animated_size(ref, owner)
    if size is None:
        return None
    path = _picture_file(str(ref), owner)
    with tempfile.TemporaryDirectory() as tmp:
        got = image_worker.frames(tmp, path=path, max_side=8, max_frames=C.VISUAL_SCENE_ANIM_SOURCE_FRAMES)
    total = int(got.get("count") or 0)
    if total < 2:
        return None
    step = max(1, math.ceil(total / C.VISUAL_SCENE_ANIM_FRAMES))
    used = math.ceil(total / step)
    seconds = sum(int(d or 0) for d in got.get("durations") or []) / 1000.0 or total / C.VISUAL_SCENE_SPRITE_FPS
    cols = math.ceil(math.sqrt(used))
    return {"cols": cols, "rows": math.ceil(used / cols), "count": used, "fps": round(used / seconds, 4),
            "step": step, "frames": total, "width": size[0], "height": size[1]}


def _sheet_of(ref: str, owner, tmp: str):
    """An animated picture's frames tiled into the sprite sheet ``animated_layout`` describes (RGBA)."""
    import math
    from PIL import Image
    from src import constants as C
    from src.gallery import image_worker
    lay = animated_layout(ref, owner)
    if lay is None:
        raise VisualError(f"image {ref!r} is not an animated picture (or not found): a sprite of a still needs "
                          "cols / rows")
    w, h, cols, rows = lay["width"], lay["height"], lay["cols"], lay["rows"]
    k = min(1.0, C.VISUAL_SCENE_SPRITE_SIDE / (cols * w), C.VISUAL_SCENE_SPRITE_SIDE / (rows * h),
            C.VISUAL_SCENE_IMAGE_SIDE / max(w, h), math.sqrt(C.VISUAL_SCENE_ANIM_SHEET_PIXELS / (lay["count"] * w * h)))
    cw, ch = max(1, int(w * k)), max(1, int(h * k))
    out = os.path.join(tmp, "anim")
    os.makedirs(out, exist_ok=True)
    got = image_worker.frames(out, path=_picture_file(ref, owner), size=(cw, ch), max_frames=lay["frames"])
    sheet = Image.new("RGBA", (cols * cw, rows * ch), (0, 0, 0, 0))
    for i, n in enumerate(range(0, int(got.get("count") or 0), lay["step"])):
        with Image.open(os.path.join(out, f"f_{n:05d}.png")) as im:
            sheet.paste(im.convert("RGBA"), ((i % cols) * cw, (i // cols) * ch))
    return sheet


def _walk_elements(node: Any, fn) -> Any:
    """Copy of a scene (dict / list) with ``fn`` applied to every element dict (children / elements / element
    / template lists included)."""
    if isinstance(node, list):
        return [_walk_elements(x, fn) for x in node]
    if not isinstance(node, dict):
        return node
    out = {k: (_walk_elements(x, fn) if k in ("scene", "elements", "children", "element", "template") else x)
           for k, x in node.items()}
    return fn(out) if "type" in out else out


def _animated_sprites(fields: Dict[str, Any], owner) -> Dict[str, Any]:
    """A ``sprite`` with no slicing whose ref is an animated picture plays that picture's own frames (ref -> the
    tiled-frames ref; cols / rows / count / fps from ``animated_layout``)."""
    from src import constants as C
    from src.gallery.visuals.words import snake
    slicing = {"cols", "rows", "columns", "frame_w", "frame_h", "frame_width", "frame_height"}

    def fn(el):
        kind = snake(el.get("type"))
        ref = el.get("ref", el.get("src", el.get("sheet")))
        if kind not in ("sprite", "spritesheet", "sprite_sheet") or not isinstance(ref, str) or not ref.strip() \
                or slicing & {snake(k) for k in el}:
            return el
        base = ref[len(C.VISUAL_SCENE_ANIM_REF_PREFIX):] if ref.startswith(C.VISUAL_SCENE_ANIM_REF_PREFIX) else ref
        lay = animated_layout(base, owner)
        if lay is None:
            return el
        out = {k: x for k, x in el.items() if k not in ("src", "sheet")}
        out.update(ref=C.VISUAL_SCENE_ANIM_REF_PREFIX + base, cols=lay["cols"], rows=lay["rows"],
                   count=lay["count"])
        out.setdefault("fps", lay["fps"])
        return out
    return _walk_elements(fields, fn)


def _scene_images(fields: Dict[str, Any], owner) -> Dict[str, Any]:
    """Scene fields plus ``_images`` {ref: RGBA image}, decoded (first frame, bounded) in the image worker."""
    from src.gallery.visuals.scene import validate as validate_scene
    fields = _animated_sprites(fields, owner)
    checked = validate_scene(fields)
    refs, sheets = checked["refs"], set(checked["sprite_refs"])
    if not refs:
        return fields
    return {**fields, "_images": _decode_refs(refs, sheets, owner)}


def _decode_refs(refs, sheets, owner) -> Dict[str, Any]:
    """{ref: RGBA image} for Gallery ids / wiki image paths, decoded (first frame, bounded) in the image worker."""
    import tempfile
    from PIL import Image
    from src.constants import VISUAL_SCENE_IMAGE_SIDE, VISUAL_SCENE_SPRITE_SIDE
    from src.gallery import image_worker
    from src.constants import VISUAL_SCENE_ANIM_REF_PREFIX
    images = {}
    with tempfile.TemporaryDirectory() as tmp:
        for i, ref in enumerate(refs):
            if ref.startswith(VISUAL_SCENE_ANIM_REF_PREFIX):
                images[ref] = _sheet_of(ref[len(VISUAL_SCENE_ANIM_REF_PREFIX):], owner, tmp)
                continue
            path = _image_file(ref, owner)
            if path is None:
                raise VisualError(f"image {ref!r} not found: use a Gallery image id or a wiki image path "
                                  "(e.g. Attachments/photo.jpg)")
            if str(path).lower().endswith(".svg"):
                from src.gallery import visual_raster
                path = visual_raster.for_file(path, quality="final") or path
            out = os.path.join(tmp, f"{i}.img")
            try:
                image_worker.thumbnail(path, out, size=VISUAL_SCENE_SPRITE_SIDE if ref in sheets
                                       else VISUAL_SCENE_IMAGE_SIDE, quality=92, keep_alpha=True, first_frame=True)
            except image_worker.ImageFailed as exc:
                raise VisualError(f"image {ref!r} could not be read ({exc})")
            with Image.open(out) as im:
                images[ref] = im.convert("RGBA")
    return images


def load_picture(path, *, max_side: Optional[int] = None):
    """(RGBA image, source size as shown) for a wiki / workspace / Gallery picture, decoded in the image worker
    (first frame, longest side at most ``max_side``, lossless): untrusted files never hit Pillow in the app
    process. Raises ``image_worker.ImageFailed``."""
    import tempfile
    from PIL import Image
    from src.constants import VISUAL_SCENE_SPRITE_SIDE
    from src.gallery import image_worker
    meta = image_worker.info(path)
    src = (int(meta.get("display_width") or meta["width"]), int(meta.get("display_height") or meta["height"]))
    with tempfile.TemporaryDirectory() as tmp:
        image_worker.frames(tmp, paths=[os.fspath(path)], max_side=int(max_side or VISUAL_SCENE_SPRITE_SIDE),
                            max_frames=1)
        with Image.open(os.path.join(tmp, "f_00000.png")) as im:
            return im.convert("RGBA"), src


def _recipe_images(kind: Any, fields: Dict[str, Any], owner) -> Dict[str, Any]:
    """Annotate recipe: its ``image``; video blocks: logo + picture background; decoded into ``_images`` (other
    recipes unchanged)."""
    from src.gallery.visuals.blocks import BLOCKS, image_refs
    from src.gallery.visuals.recipes import recipe_name
    try:
        name = recipe_name(kind, fields)
    except VisualError:
        return fields
    if name in BLOCKS:
        refs = image_refs(fields)
        return {**fields, "_images": _decode_refs(refs, set(), owner)} if refs else fields
    if name == "cutout":
        return _cutout_fields(fields, owner)
    if name != "annotate":
        return fields
    ref = next((fields[k] for k in ("image", "picture", "src", "ref", "image_id") if fields.get(k)), None)
    if not isinstance(ref, str) or not ref.strip():
        return fields
    return {**fields, "_images": _decode_refs([ref], set(), owner)}


def _cutout_fields(fields: Dict[str, Any], owner) -> Dict[str, Any]:
    """Cutout render fields: ``_library`` (the owner's saved rigs / motions the spec names), ``_images`` +
    ``_image_sizes`` (part pictures, decoded with their source size for crops)."""
    from src.gallery.visual_library import cutout_library
    from src.gallery.visuals.cutout import image_refs, library_names
    rigs, motions = library_names(fields)
    out = {**fields, "_library": cutout_library(owner, rigs, motions)}
    refs = image_refs(out)
    if refs:
        from src.gallery import image_worker
        sizes = {}
        for ref in refs:
            path = _image_file(ref, owner)
            if path is not None:
                try:
                    meta = image_worker.info(path)
                    sizes[ref] = (int(meta.get("display_width") or meta["width"]),
                                  int(meta.get("display_height") or meta["height"]))
                except image_worker.ImageFailed:
                    pass
        out["_images"] = _decode_refs(refs, set(refs), owner)
        out["_image_sizes"] = sizes
    return out


def prepare(kind: Any, fields: Dict[str, Any], *, owner: Optional[str] = None,
            session_id: Optional[str] = None, strict: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any], str]:
    """(fields to render, fields to store in the spec, note for the tool result). Render fields carry
    ``_defaults`` (Visuals settings + the owner's app theme: font, light / dark, fps, format)."""
    from src.gallery.visuals.defaults import pin, with_defaults
    from src.gallery.visual_library import look_fields
    pinned = None
    if isinstance(fields, dict) and isinstance(fields.get("_resolved"), dict):
        fields = dict(fields)
        pinned = fields.pop("_resolved")
    orig = fields
    fields, added, look, look_note = look_fields(kind, fields, owner, strict)
    from src.gallery.visuals.motion_fx import resolve_refs
    resolved, fx_notes = resolve_refs(fields, owner)
    from src.gallery.visuals.effects import resolve_refs as effect_refs
    resolved, eff_notes = effect_refs(resolved, owner)
    fx_notes = list(fx_notes) + eff_notes
    from src.gallery.visuals.staging import resolve_sources
    staged, st_notes = resolve_sources(resolved, owner, session_id)
    if staged is not resolved:
        resolved = staged
    fx_notes = list(fx_notes) + st_notes
    render_fields, stored, note = _prepare(kind, resolved, owner=owner, session_id=session_id)
    if resolved is not fields and stored is resolved:
        stored = fields
    note = "\n".join(x for x in (note, *fx_notes) if x)
    if isinstance(stored, dict) and (added or look is not None or "look" in stored):
        stored = _stored_look(stored, orig, added, look)
    note = "\n".join(x for x in (note, look_note, _cutout_look_note(kind, orig, look)) if x)
    out = with_defaults(render_fields, owner, look)
    if pinned:
        pin(out["_defaults"], pinned)
    return out, stored, note


def _cutout_look_note(kind: Any, orig: Any, look: Optional[Dict[str, Any]]) -> str:
    """A look named on a cutout sets fonts only; say so (it used to pass in silence)."""
    if look is None or not isinstance(orig, dict) or not any(str(k).lower() == "look" for k in orig):
        return ""
    try:
        from src.gallery.visuals.recipes import recipe_name
        if recipe_name(kind, orig) != "cutout":
            return ""
    except Exception:  # noqa: BLE001
        return ""
    parts = [k for k, v in (look.get("parts") or {}).items() if k != "base" and v not in (None, "", [], {})]
    unused = f" ({', '.join(parts)} not used)" if parts else ""
    return (f'Look "{look.get("name") or "own look"}" on a cutout: its fonts set the captions; rigs and scenery keep '
            f"their own colours{unused}. Frame effects go in effects, art style in style.")


def _stored_look(stored: Dict[str, Any], orig: Dict[str, Any], added, look) -> Dict[str, Any]:
    """Spec fields without what the look filled in; ``look`` = the saved look's name (re-renders follow it)."""
    out = {k: v for k, v in stored.items() if k not in added}
    for k in ("palette", "colours", "colors"):
        if isinstance(orig, dict) and k in orig:
            out[k] = orig[k]
    if look is not None and look.get("name") and not isinstance(orig.get("look") if isinstance(orig, dict) else None,
                                                                 dict):
        out["look"] = look["name"]
    elif isinstance(orig, dict) and isinstance(orig.get("look"), dict):
        out["look"] = orig["look"]
    return out


def _prepare(kind: Any, fields: Dict[str, Any], *, owner: Optional[str] = None,
             session_id: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any], str]:
    from src.gallery.visuals import free_kind
    if free_kind(kind) == "scene":
        return _scene_images(fields, owner), fields, ""
    if free_kind(kind) == "frames":
        from src.gallery.visual_import import prepare_frames
        return prepare_frames(fields, owner=owner, session_id=session_id)
    if free_kind(kind) == "svg_file":
        from src.gallery.visual_import import prepare_svg
        return prepare_svg(fields, owner=owner, session_id=session_id)
    if free_kind(kind) == "recipe" and isinstance(fields, dict) and fields.get("source") not in (None, ""):
        return _field_source(kind, fields, owner, session_id)
    if free_kind(kind) == "recipe" and isinstance(fields, dict):
        return _recipe_images(kind, fields, owner), fields, ""
    try:
        template = resolve_template(kind).name
    except VisualError:
        return fields, fields, ""
    fields = copy.deepcopy(fields or {})
    ref = fields.get("data")
    if template in D.DATA_TEMPLATES and (isinstance(ref, dict) and ref
                                         or isinstance(ref, str) and ref.strip().startswith("{")):
        return _data_fields(template, fields, owner, session_id)
    if template == "code" and str(fields.get("entity_id") or "").strip():
        return _entity_fields(fields, owner), fields, ""
    return fields, fields, ""
