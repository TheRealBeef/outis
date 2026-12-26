"""server-side visuals (cards, diagrams, charts), pure Python."""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.gallery.visuals.schema import TEMPLATES, VisualError, resolve_template, validate
from src.gallery.visuals.schema import describe as _describe_templates
from src.gallery.visuals.catalog import catalog
from src.gallery.visuals.theme import palette

__all__ = ["Visual", "VisualError", "render", "render_spec", "describe", "catalog", "TEMPLATES", "alt_text",
           "FREE_KINDS", "free_kind", "validate_any"]

FREE_KINDS = ("scene", "svg", "mermaid", "recipe", "frames", "svg_file")
_FREE_ALIASES = {"scene": "scene", "animation": "scene", "illustration": "scene", "svg": "svg", "raw_svg": "svg",
                 "mermaid": "mermaid", "recipe": "recipe", "transfer": "recipe", "cycle": "recipe",
                 "before_after": "recipe", "counter": "recipe", "progress": "recipe", "field": "recipe", "particles": "recipe", "annotate": "recipe",
                 "frames": "frames", "from_workspace": "frames",
                 "svg_file": "svg_file",
                 "title_card": "recipe", "lower_third": "recipe", "end_card": "recipe", "bumper": "recipe",
                 "intro": "recipe", "outro": "recipe", "lowerthird": "recipe", "chyron": "recipe",
                 "end_screen": "recipe", "intro_card": "recipe",
                 "cutout": "recipe"}

from src.constants import VISUAL_MAX_WIDTH as MAX_WIDTH, VISUAL_MIN_WIDTH as MIN_WIDTH  # noqa: E402


@dataclass
class Visual:
    template: str
    width: int
    height: int
    alt: str
    theme: str
    style: str = "classic"
    svg: str = ""
    png: bytes = b""
    raster: bytes = b""
    fmt: str = ""
    frames: int = 1
    duration_ms: int = 0
    poster_ms: int = 0
    draft: bool = False
    title: str = ""
    notes: List[str] = field(default_factory=list)
    ignored: List[str] = field(default_factory=list)


def free_kind(name: Any) -> str:
    """``scene`` / ``svg`` for a free-form kind name, else ""."""
    import re
    key = re.sub(r"[^a-z0-9]+", "_", str(name or "").strip().lower()).strip("_")
    return _FREE_ALIASES.get(key, "")


def describe(name: Optional[str] = None) -> str:
    """Template / kind reference; overview lists scene and svg too. A reference topic with a step-by-step guide
    ends with one line naming it (library_refs.guide_pointer)."""
    from src.gallery.visuals.library_refs import guide_pointer, hub_line
    from src.gallery.visuals.route_detail import for_topic
    shapes = for_topic(name) if name else ""
    try:
        out = _describe(name)
    except VisualError as exc:
        if not shapes:
            near = _topic_near(name)
            if near:
                raise VisualError(f"Unknown topic {str(name)!r}{near} {hub_line()}") from None
            raise VisualError(f"{exc} {hub_line()}") from None
        out = ""
    if shapes and shapes not in out:
        out = f"{out}\n\n{shapes}" if out else shapes
    if not name:
        out += "\n" + hub_line()
    line = guide_pointer(name) if name else ""
    return f"{out}\n{line}" if line and line not in out else out


_TOPIC_WORDS = ("parts", "card_layout", "face", "physics", "ik", "manim", "python", "outis_anim", "effects", "attach",
                "layers", "animate", "rig", "rigs", "motion", "motions", "cutout", "cutout_layers", "looks", "scene",
                "svg", "mermaid", "frames", "recipe", "template", "card", "cards", "code", "coordinates", "placement",
                "placement_details", "asset_styles", "storyboard", "guides", "rooms")


def _topic_near(name: Any) -> str:
    """"; did you mean 'x'?" over every about= word (topics, guides, recipes, templates), else ""."""
    from src.gallery.visuals.words import close
    from src.gallery.visuals import agent_guides, library_refs, staging
    from src.gallery.visuals.recipes import RECIPES
    words = set(_TOPIC_WORDS) | set(TEMPLATES) | set(RECIPES)
    for table in (library_refs.TOPICS, agent_guides.GUIDES, staging.TOPICS):
        for v in table.values():
            words.update(v)
    words.add(library_refs.HUB)
    key = str(name or "").strip().lower().replace("-", "_").replace(" ", "_")
    return close(key, sorted(words), 0.75)


def _describe(name: Optional[str] = None) -> str:
    if str(name or "").strip().lower() in ("parts", "look_parts", "look_catalogue"):
        from src.gallery.visuals.looks import describe_looks
        return describe_looks()
    topic = str(name or "").strip().lower().replace("-", "_").replace(" ", "_")
    if topic in ("card_layout", "card_layouts", "card_build", "build_card", "card_method", "new_card_method",
                 "save_card"):
        from src.gallery.visuals.card_build import describe as d
        return d()
    if topic in ("face", "faces", "expression", "expressions", "lipsync", "lip_sync", "visemes"):
        from src.gallery.visuals.face_rig import describe as d
        from src.gallery.visuals.rig_face import describe as e
        return d() + "\n\n" + e()
    if topic in ("physics", "jump", "land", "ik", "look_at", "touches", "fx", "motion_fx", "bounce", "settle"):
        from src.gallery.visuals.motion_fx import describe as d
        return d()
    from src.gallery.visuals import manim_guide
    if manim_guide.wants(topic):
        return manim_guide.describe()
    if topic in ("python", "outis_anim", "code_frames"):
        from src.gallery.visual_import import describe as d
        return d()
    from src.gallery.visuals import effects as FX
    if FX.wants_topic(topic):
        return FX.describe(topic)
    if topic in ("attach", "attaching", "detach", "connect", "attach_to", "riding", "carry"):
        from src.gallery.visuals.attach import describe as d
        return (d() + "\nPart names: find_visual action=show kind=rig name=<rig> (an unknown part is an error listing "
                "them). A face on a thing without face parts: a scene face element attached to it (about=face).")
    if topic in ("rooms", "room", "interiors", "interior", "room_sets", "sets"):
        from src.gallery.visuals.interiors import describe as d
        return d()
    if topic in ("layers", "layer", "stacking", "z_order", "draw_order", "above", "below"):
        from src.gallery.visuals.layering import describe as d
        return d()
    if topic in ("animate", "animate_modes", "template_animate"):
        from src.gallery.visuals.animate import describe_line
        return describe_line()
    from src.gallery.visuals.staging import describe_topic
    extra = describe_topic(topic)
    if extra:
        return extra
    if topic in ("rig", "rigs", "motion", "motions", "clip", "clips", "cutout", "cutout_animation",
                 "cutout_layers", "cutout_layer"):
        from src.gallery.visuals.cutout import describe as d
        return d(topic)
    if str(name or "").strip().lower() in ("looks", "look", "saved", "templates_saved", "my_templates"):
        from src.gallery.visuals.saved_looks import describe as d
        return d()
    from src.gallery.visuals.library_refs import describe as library_ref
    ref = library_ref(topic)
    if ref:
        return ref
    from src.gallery.visuals.agent_guides import describe as guide
    ref = guide(topic)
    if ref:
        return ref
    from src.gallery.visuals.asset_styles import describe as asset_style
    ref = asset_style(topic)
    if ref:
        return ref
    kind = free_kind(name) if name else ""
    if kind == "scene":
        from src.gallery.visuals.scene import describe as d
        return d()
    if kind == "svg":
        from src.gallery.visuals.svgraw import describe as d
        return d()
    if kind == "mermaid":
        from src.gallery.visuals.mermaid import describe as d
        return d()
    if kind == "frames":
        from src.gallery.visual_import import describe as d
        return d()
    if kind == "recipe":
        from src.gallery.visuals.recipes import describe as d
        return d(name)
    from src.gallery.visuals.animate import describe_line
    out = _describe_templates(name)
    if name and topic in ("card", "cards"):
        return out
    if name:
        out += "\n" + describe_line(resolve_template(name).name)
    else:
        out += ("\nFree-form: scene (your own drawing from shapes, text, icons, images; still or animated "
                "with keyframes) and svg (raw SVG, frames -> animation). about=scene / about=svg for the fields.")
        out += ("\n" + describe_line() + "\nmermaid: Mermaid source (flowchart/graph, sequenceDiagram, timeline, "
                "mindmap, pie, stateDiagram) drawn as the matching template; animate works too. about=mermaid."
                "\nRecipes (ready animations, one call): transfer, cycle, before_after, counter, progress, field "
                "(1-D / 2-D values over time from data, a formula or a workspace file; colour scales), particles, "
                "annotate (a picture with hotspots and callout cards), "
                "title_card, lower_third, end_card, bumper (titles in a look: look=\"<name>\" or a mix, about=look), "
                "cutout (rigged characters act out beats, about=cutout). "
                "about=recipe."
                "\nMaths on screen (equation steps, LaTeX, morphs, function plots, 3D surfaces): the Manim route "
                "(python tool, then from_workspace). about=manim.")
    return out


def validate_any(kind: Any, fields: Dict[str, Any]) -> None:
    """Raise VisualError when ``fields`` do not validate for template or free kind ``kind``."""
    free = free_kind(kind)
    if free == "scene":
        from src.gallery.visuals.scene import validate as v
        v(fields)
    elif free == "svg":
        from src.gallery.visuals.svgraw import validate as v
        v(fields)
    elif free in ("frames", "svg_file"):
        if not str((fields or {}).get("from_workspace") or (fields or {}).get("path") or "").strip() \
                and not (free == "svg_file" and (fields or {}).get("svg")):
            raise VisualError("from_workspace: give a workspace path.")
    elif free == "mermaid":
        from src.gallery.visuals.mermaid import to_template
        validate_any(*to_template(fields))
    elif free == "recipe":
        from src.gallery.visuals.recipes import to_scene
        from src.gallery.visuals.scene import validate as v
        sc = to_scene(kind, fields)[0]
        sc.pop("_images", None)
        v(sc)
    else:
        from src.gallery.visuals import card_build as _CB
        if _CB.is_built(fields):
            _CB.check(fields)
            return
        from src.gallery.visuals.cards import route as _card_route
        kind, fields = _card_route(kind, dict(fields or {}))
        anim = fields.pop("animate", None)
        tpl, _d = validate(kind, fields)
        from src.gallery.visuals import animate as A
        if A.wanted(anim):
            A.options(anim, tpl.name)


from contextvars import ContextVar  # noqa: E402
_SCENE_SINK: ContextVar = ContextVar("visual_scene_sink", default=None)
_STILL_CARDS: ContextVar = ContextVar("visual_still_cards", default=False)


def scene_spec(template: Any, fields: Dict[str, Any], *, theme: Optional[str] = None,
               style: Optional[str] = None, still_cards: bool = False) -> Optional[Dict[str, Any]]:
    """The scene spec a request renders through (scene, recipe, Mermaid / template with ``animate``), with the
    theme it resolved; None for a still template, svg or frames. No pixels drawn. ``still_cards``: a still
    card method compiles to its still scene too."""
    sink: List[Dict[str, Any]] = []
    token = _SCENE_SINK.set(sink)
    still = _STILL_CARDS.set(bool(still_cards))
    try:
        render(template, fields, theme=theme, fmt="webp", style=style)
    finally:
        _STILL_CARDS.reset(still)
        _SCENE_SINK.reset(token)
    return sink[-1] if sink else None


def _render_free(kind: str, fields: Dict[str, Any], theme: Optional[str], fmt: str, style: Optional[str]) -> Visual:
    sink = _SCENE_SINK.get()
    if kind == "scene" and sink is not None:
        from src.gallery.visuals.defaults import current as _current
        sink.append({**dict(fields or {}), "_theme": theme, "_style": style, "_defaults": _current()})
        return Visual(template="scene", width=0, height=0, alt="", theme=theme or "")
    if kind == "frames":
        from src.gallery.visual_import import render_frames_kind
        return render_frames_kind(fields, fmt)
    if kind == "svg_file":
        from src.gallery.visual_import import render_svg_kind
        return render_svg_kind(fields, fmt)
    from src.gallery.visuals.encode import norm_format
    from src.gallery.visuals.theme import style as _style
    fields = dict(fields or {})
    images = fields.pop("_images", None) or {}
    style_name = _style(style or fields.get("style") or "classic").name
    from src.gallery.visuals.defaults import current
    dflt = current()
    pal = palette(theme or fields.get("theme") or dflt.theme, style_name)
    out_fmt = "webp" if fmt in ("svg", "both") else norm_format(fmt)
    if kind == "scene":
        from src.gallery.visuals import vector as VEC
        vec = VEC.scene_for_request(fields, palette=pal, defaults=dflt)
        if vec is not None:
            out = Visual(template="scene", width=vec.width, height=vec.height, alt=vec.alt, theme=pal.name,
                         style=style_name, raster=vec.data, fmt="svg", frames=vec.frames, duration_ms=vec.duration_ms,
                         notes=vec.notes, ignored=vec.d.get("_ignored", []))
            out.title = vec.title
            out.poster_ms = VEC.pick_poster(vec)
            out.raster = VEC.poster_still(vec.data, out.poster_ms)
            return out
    if kind == "scene":
        from src.gallery.visuals import scene as S
        try:
            res = S.render_scene(fields, fmt=out_fmt, palette=pal, images=images, defaults=dflt)
        except VisualError as exc:  # The SVG was refused for size first
            over = (VEC.WANT.get() or {}).get("svg_over")
            if not over:
                raise
            raise VisualError(f"{exc} (The SVG of this scene, tried first, would be {S.size_text(over[0])}, over "
                              f"its {S.size_text(over[1])} cap.)") from exc
        d = res.d
        data, frames, w, h, duration_ms = res.data, res.frames, res.width, res.height, res.duration_ms
        from src.gallery.visuals import render_report
        alt, notes, title = render_report.realised_alt(d, S.alt_text(d)), list(res.notes), d["title"]
        poster_ms = res.poster_ms
        draft = res.draft
    else:
        from src.gallery.visuals import svgraw as R
        from src.gallery.visuals.encode import encode_capped
        d = R.validate(fields)
        frame_list, durations = R.render_frames(d, pal)
        data, notes = encode_capped(frame_list, out_fmt, durations, d["loop"])
        frames, (w, h) = len(frame_list), frame_list[0].size
        duration_ms = sum(durations) if frames > 1 else 0
        alt, title = R.alt_text(d), d["title"]
        poster_ms = 0
        draft = False
    out = Visual(template=kind, width=w, height=h, alt=alt, theme=pal.name, style=style_name, raster=data,
                 fmt=out_fmt, frames=frames, duration_ms=duration_ms, notes=notes, ignored=d.get("_ignored", []))
    if out_fmt == "png":
        out.png = data
    out.title = title or ""
    out.poster_ms = poster_ms if frames > 1 else 0
    out.draft = draft
    return out


def _renderer(path: str):
    mod, fn = path.split(":")
    return getattr(importlib.import_module(mod), fn)


def _items_text(values: List[str], limit: int = 6) -> str:
    shown = [v for v in values if v][:limit]
    more = len([v for v in values if v]) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def alt_text(template: str, d: Dict[str, Any]) -> str:
    """Short description for alt attributes."""
    t = TEMPLATES[template]
    title = d.get("title") or ""
    if t.group == "card" and template != "code":
        from src.gallery.visuals.cards import alt_of
        return alt_of(template, d)
    kind = {"flowchart": "Flowchart", "sequence": "Sequence diagram", "mindmap": "Mind map", "tree": "Hierarchy chart",
            "network": "Network graph", "bar": "Bar chart", "line": "Line chart", "pie": "Donut chart",
            "scatter": "Scatter plot", "table": "Table"}.get(template, t.summary)
    if template == "pie" and d.get("donut") is False:
        kind = "Pie chart"
    detail = ""
    if template in ("flowchart", "network"):
        detail = f"{len(d['nodes'])} nodes, {len(d['edges'])} connections: " + _items_text([n["label"] for n in d["nodes"]])
    elif template == "sequence":
        detail = f"{_items_text(d['participants'])}; {len([m for m in d['messages'] if not m.get('note')])} messages"
    elif template in ("mindmap", "tree"):
        root = d["root"]
        detail = f"{root['label']}: " + _items_text([k["label"] for k in root.get("children") or []])
    elif template == "bar":
        detail = f"{_items_text([s['name'] for s in d['series']], 4)} across {_items_text(d['categories'])}"
    elif template == "line":
        detail = f"{_items_text([s['name'] for s in d['series']], 4)} from {d['x'][0]} to {d['x'][-1]}"
    elif template == "pie":
        total = sum(s["value"] for s in d["slices"]) or 1
        detail = _items_text([f"{s['label']} {s['value'] / total * 100:.0f}%" for s in d["slices"]])
    elif template == "scatter":
        detail = f"{len(d['points'])} points" + (f", {d.get('x_label')} vs {d.get('y_label')}" if d.get("x_label") and d.get("y_label") else "")
    elif template == "table":
        detail = (f"{len(d['rows'])} rows" + (f"; columns {_items_text([str(c) for c in d['columns']], 8)}"
                                             if d.get("columns") else ""))
    elif template == "code":
        from src.gallery.visuals.codes import describe as code_describe, kind_name
        kind, detail = kind_name(d), code_describe(d)
    head = f"{kind}: {title}" if title else kind
    text = f"{head}. {detail}".strip() if detail else head
    return " ".join(text.split())[:400]


def _theme_styles():
    from src.gallery.visuals.theme import STYLES
    return list(STYLES)


def render(template: Any, fields: Dict[str, Any], *, theme: Optional[str] = None, fmt: str = "png",
           scale: float = 2.0, embed_fonts: bool = True, style: Optional[str] = None) -> Visual:
    """``fields["_defaults"]`` (``defaults.with_defaults``: Visuals settings + the user's app theme) fill font /
    theme / fps / format the call leaves out; held in ``defaults.CURRENT`` for nested renders."""
    from src.gallery.visuals import defaults as DF
    dflt = DF.of_fields(fields)
    if isinstance(fields, dict) and "_defaults" in fields:
        fields = {k: v for k, v in fields.items() if k != "_defaults"}
    outer = DF.CURRENT.get() is not None
    token = DF.CURRENT.set(dflt)
    from src.gallery.visuals import text as _T
    head_token = _T.HEADING_OVER.set(DF.heading_override(dflt))
    from src.gallery import render_gate
    try:
        with render_gate.slot():
            v = _render(template, fields, theme=theme, fmt=fmt, scale=scale, embed_fonts=embed_fonts, style=style)
        from src.constants import ASSET_STYLES
        art = style or (fields.get("style") if isinstance(fields, dict) else None)
        if not outer and isinstance(art, str) and art.strip().lower() in ASSET_STYLES \
                and getattr(v, "template", "") != "cutout":
            v.notes = list(v.notes or []) + [f"style {art!r} is a character-animation art style (recipe cutout); "
                                             "this visual uses the classic look (palette styles: "
                                             + ", ".join(_theme_styles()) + ")"]
        return v
    finally:
        _T.HEADING_OVER.reset(head_token)
        DF.CURRENT.reset(token)


def _render(template: Any, fields: Dict[str, Any], *, theme: Optional[str] = None, fmt: str = "png",
            scale: float = 2.0, embed_fonts: bool = True, style: Optional[str] = None) -> Visual:
    """Validate ``fields`` for ``template`` and render.
    ``fmt``: "png", "webp", "svg" or "both" (svg + png). Raises ``VisualError`` (model-facing). Free kinds
    (scene, svg) render rasters only (``raster`` / ``fmt``).
    """
    from src.gallery.visuals import card_build as _CB
    if _CB.is_built(fields):
        return _CB.render(fields, theme=theme, fmt=fmt, scale=scale, embed_fonts=embed_fonts, style=style)
    from src.gallery.visuals.cards import route as _card_route
    template, fields = _card_route(template, fields)
    kind = free_kind(template)
    if kind in ("mermaid", "recipe"):
        return _render_composed(kind, template, fields, theme=theme, fmt=fmt, scale=scale, embed_fonts=embed_fonts,
                                style=style)
    if kind:
        return _render_free(kind, fields, theme, fmt, style)
    from src.gallery.visuals import animate as A
    anim = None
    if isinstance(fields, dict) and any(k.lower() == "animate" for k in fields):
        key = next(k for k in fields if k.lower() == "animate")
        raw_anim = fields[key]
        fields = {k: v for k, v in fields.items() if k != key}
        if A.wanted(raw_anim):
            anim = A.options(raw_anim, resolve_template(template).name)
    passes: Dict[str, Any] = {}
    try:
        _group = resolve_template(template).group
    except VisualError:
        _group = ""
    if _group == "card":
        from src.gallery.visuals.cards import scene_keys
        fields, passes = scene_keys(fields)
    tpl, d = validate(template, fields)
    if tpl.group == "card" and d.get("variant") == "all":
        from src.gallery.visuals.cards import render_sheet
        return render_sheet(tpl, fields, d, theme=theme, fmt=fmt, scale=scale, embed_fonts=embed_fonts, style=style,
                            saved=passes.get("saved") or ())
    from src.gallery.visuals.base import footer, header, join_notes, new_ctx
    style_name = style or d.get("style") or "classic"
    from src.gallery.visuals.defaults import current, font_family, heading_of
    dflt = current()
    pal = palette(theme or d.get("theme") or dflt.theme, style_name)
    width = int(min(MAX_WIDTH, max(MIN_WIDTH, d.get("width") or tpl.width)))
    family = dflt.app_font if d.get("font") == "theme" else (font_family(d.get("font")) or dflt.font)
    ctx = new_ctx(pal, width, family, style_name)
    ctx.head = heading_of(family)
    if "title" not in tpl.own_header:
        header(ctx, d.get("title", ""), d.get("subtitle", ""), d.get("kicker", ""))
    head_bottom = ctx.y if (d.get("title") or d.get("subtitle")) else None
    body_at, body_top = len(ctx.canvas.shapes), ctx.y
    extra = _renderer(tpl.render)(ctx, d) or ""
    body = ctx.canvas.shapes[body_at:]
    footer(ctx, join_notes(d.get("note", ""), extra))
    look_note = ""
    if tpl.group == "card" and tpl.name != "code":
        from src.gallery.visuals.cards import dress, fit_height
        extra = join_notes(extra, fit_height(ctx.canvas, body_at, body_top, d.get("height")))
        look_note = dress(ctx, head_bottom)
    if tpl.group == "diagram":
        from src.gallery.visuals import fit as F
        from src.gallery.visuals.base import PAD
        F.apply(ctx.canvas, F.check(d), body, PAD, d.get("canvas_height"))
    alt = alt_text(tpl.name, d)
    canvas = ctx.canvas
    if tpl.group == "card" and tpl.name != "code":
        from src.gallery.visuals.cards import title_of
        canvas.title = title_of(tpl.name, d)
    else:
        canvas.title = d.get("title") or tpl.name
    canvas.desc = alt
    if tpl.group == "card" and tpl.name != "code" and (passes.get("effects") or passes.get("placement") or (
            _SCENE_SINK.get() is not None and _STILL_CARDS.get())):
        from src.gallery.visuals.cards import scene_render
        moving = anim if fmt not in ("svg", "both") else None
        v_alt = f"{alt.rstrip('.')}. Animated ({anim['mode']})."[:400] if moving else alt
        v = scene_render(canvas, tpl.name, pal, anim=moving, passes=passes, fmt=fmt, theme=pal.name,
                         style=ctx.style.name, title=canvas.title or "", alt=v_alt,
                         notes=[n for n in (extra, look_note) if n], embed_fonts=embed_fonts)
        v.ignored = d.get("_ignored", [])
        return v
    if anim and fmt not in ("svg", "both"):
        moving = f"{alt.rstrip('.')}. Animated ({anim['mode']})."[:400]
        v = A.render_canvas(canvas, anim, tpl.name, pal, theme=pal.name, style=ctx.style.name,
                            fmt="webp" if fmt not in ("png", "webp") else fmt, title=d.get("title") or "",
                            alt=moving)
        v.alt = moving
        v.notes = ([extra] if extra else []) + v.notes
        v.ignored = d.get("_ignored", [])
        return v
    out = Visual(template=tpl.name, width=int(round(canvas.width)), height=int(round(canvas.height)), alt=alt,
                 theme=pal.name, style=ctx.style.name, notes=[n for n in (extra, look_note) if n],
                 ignored=d.get("_ignored", []))
    if fmt in ("svg", "both"):
        out.svg = canvas.to_svg(embed_fonts=embed_fonts)
    if fmt in ("png", "both"):
        out.png = canvas.to_png(scale=scale)
        out.raster, out.fmt = out.png, "png"
    elif fmt == "webp":
        out.raster, out.fmt = canvas.to_raster("webp", scale=scale), "webp"
    return out


def _render_composed(kind: str, name: Any, fields: Dict[str, Any], **kw) -> Visual:
    """Mermaid source -> template, recipe -> scene; ``template`` = mermaid / the recipe name, so Edit / export
    re-render from the same spec."""
    fields = dict(fields or {})
    if kind == "mermaid":
        from src.gallery.visuals.mermaid import to_template
        notes: List[str] = []
        template, tfields = to_template(fields, notes)
        v = render(template, tfields, **kw)
        v.notes = notes + v.notes
    else:
        from src.gallery.visuals.recipes import recipe_name, to_scene
        kind = recipe_name(name, fields)
        from src.gallery.visuals.defaults import current
        theme = kw.get("theme") or fields.get("theme") or current().theme
        style = kw.get("style") or fields.get("style") or "classic"
        placement = fields.pop("placement", None)
        scene, notes = to_scene(name, fields, theme, style)
        if placement:
            from core import hooks
            placed = [s for s in hooks.run("visual.apply_placement", scene, placement, notes) if s]
            scene = placed[0] if placed else scene
        v = render("scene", scene, theme=theme, fmt="webp" if kw.get("fmt") in (None, "svg", "both") else kw["fmt"],
                   style=style)
        v.notes = notes + v.notes
        v.ignored = []
    v.template = kind
    return v


def render_spec(spec: Dict[str, Any], **kw) -> Visual:
    """Render JSON DSL spec: ``{"type": "<template>", ...fields}``."""
    if not isinstance(spec, dict):
        raise VisualError('spec must be a JSON object like {"type": "flowchart", "edges": ["A -> B"]}.')
    kind = spec.get("type") or spec.get("template") or spec.get("kind")
    if not kind:
        raise VisualError('spec needs a "type" (one of: ' + ", ".join(TEMPLATES) + ").")
    fields = {k: v for k, v in spec.items() if k not in ("type", "template", "kind")}
    if isinstance(spec.get("fields"), dict):
        fields = {**{k: v for k, v in fields.items() if k != "fields"}, **spec["fields"]}
    return render(kind, fields, **kw)
