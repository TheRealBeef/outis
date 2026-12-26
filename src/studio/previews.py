"""Studio > Animation library previews, one per item, rendered once and cached on disk.

``preview(owner, ref, style=, bones=, anim=, theme=) -> (bytes, media type)``:
- rigs: a library asset's poster PNG (``resources/assets/<style>/...``); a saved rig: a still of it drawn by the
  cutout engine; ``bones``: the rest drawing faded with its joints and bones on top (SVG).
- motion clips: the clip looping on a reference library rig of its kind (``STUDIO_PREVIEW_REF_RIGS`` /
  ``STUDIO_PREVIEW_CLIP_RIGS``) as an animated WebP; ``anim`` false (reduced motion): a still PNG mid-clip.
- expressions: the reference character's own face in that expression (still); face part sets: the face element.
- looks: a title card in the look; templates: their poster frame; card methods: the saved card drawn; effect
  stacks: a sample drawing through the stack; storyboards: the first panel; sound effects: a waveform (SVG).

Cache: ``STUDIO_PREVIEW_CACHE_DIR/<owner hash>/<item hash>/<variant>-<content hash>.<ext>``; the content hash covers
the item's data (pack file mtime, saved JSON, sound file), so a save makes a new file and the old one of that
variant goes; ``forget(owner, ref)`` drops an item's previews (save / delete in the library). LookupError = no
preview for that item (the card keeps its icon)."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import threading
from typing import Any, Dict, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)
_GATE = threading.BoundedSemaphore(C.STUDIO_PREVIEW_WORKERS)
MEDIA = {"png": "image/png", "webp": "image/webp", "svg": "image/svg+xml"}


def _h(text: str, n: int = 16) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def _item_dir(owner: Optional[str], ref: str) -> str:
    from src.studio import library as SL
    return os.path.join(C.STUDIO_PREVIEW_CACHE_DIR, _h(owner or "-", 12), _h(SL._key(ref)))


def forget(owner: Optional[str], ref: str) -> None:
    """Drop every cached preview of one item (it was saved, renamed or deleted)."""
    import shutil
    try:
        shutil.rmtree(_item_dir(owner, ref), ignore_errors=True)
    except Exception:  # noqa: BLE001
        pass


def _style(style: Any, owner: Optional[str] = None) -> str:
    """The asked art style when the owner has it on, else their default (an enabled one)."""
    from src.gallery import asset_packs as AP
    from src.gallery.visuals import assets as AS
    off = AP.state(owner)
    st = str(style or "").strip().lower()
    return st if st in AS.enabled_styles(off) else AS.default_on(off)


# ── sources: (content signature, builder) per kind ────────────────────────

def _vault_data(owner: Optional[str], kind: str, name: str) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    item = VL.get(owner, kind, name)
    if item is None:
        raise LookupError(f"{kind}:{name}: not found")
    return {k: v for k, v in item.items() if k not in ("page_id", "path")}


def _sig(obj: Any) -> str:
    return _h(json.dumps(obj, sort_keys=True, default=str, ensure_ascii=True), 20)


def preview(owner: Optional[str], ref: str, *, style: str = "", bones: bool = False, anim: bool = True,
            theme: str = "dark") -> Tuple[bytes, str]:
    """(bytes, media type) of an item's preview, from the cache when its content has not changed; reference rigs
    from the owner's enabled packs."""
    from src.gallery import asset_packs as AP
    with AP.scope(owner):
        return _preview(owner, ref, style=style, bones=bones, anim=anim, theme=theme)


def _preview(owner: Optional[str], ref: str, *, style: str = "", bones: bool = False, anim: bool = True,
             theme: str = "dark") -> Tuple[bytes, str]:
    from src.studio import library as SL
    p = SL.parse_ref(ref)
    kind, name = p["kind"], p["name"]
    theme = "light" if str(theme or "").lower() == "light" else "dark"
    st = _style(style, owner)
    if kind == "rig" and p["builtin"]:
        from src.gallery.visuals import assets as AS
        pst, iid = AS.split_name(name)
        row = AS.index().get((pst, iid))
        if row is None:
            raise LookupError(f"{ref}: no such library asset")
        if not bones:
            if not row["poster"]:
                raise LookupError(f"{ref}: no poster")
            with open(row["poster"], "rb") as fh:
                return fh.read(), MEDIA["png"]
        sig, build = _sig([row["path"], os.stat(row["path"]).st_mtime_ns]), lambda: _bones(owner, name, theme)
        variant = f"bones-{theme}"
    elif kind == "rig":
        data = _vault_data(owner, "rig", name)
        if bones:
            sig, build, variant = _sig(data), (lambda: _bones(owner, name, theme)), f"bones-{theme}"
        else:
            sig, build, variant = _sig(data), (lambda: _rig_still(owner, name)), "still"
    elif kind == "motion":
        data = _motion_data(owner, name, p["builtin"])
        rig = _clip_rig(name, data, st)
        sig = _sig([data, rig])
        variant = f"{'loop' if anim else 'still'}-{rig.replace('/', '_')}"
        build = (lambda: _motion(owner, name, data, rig, anim))
    elif kind == "expression":
        data = _vault_data(owner, "expression", name)
        rig = f"{st}/{C.STUDIO_PREVIEW_FACE_RIG}"
        sig, variant, build = _sig([data, rig]), f"face-{st}", (lambda: _expression(owner, name, rig))
    elif kind == "face":
        data = _vault_data(owner, "face", name)
        sig, variant, build = _sig(data), f"face-{theme}", (lambda: _face_parts(owner, name, theme))
    elif kind == "look":
        data = _vault_data(owner, "look", name)
        sig, variant, build = _sig(data), f"look-{theme}", (lambda: _look(owner, name, data, theme))
    elif kind == "template":
        data = _vault_data(owner, "template", name)
        sig, variant, build = _sig(data), f"tpl-{theme}", (lambda: _template(owner, name, theme))
    elif kind == "card":
        data = _vault_data(owner, "card", name)
        sig, variant, build = _sig(data), f"card-{theme}", (lambda: _card(owner, name, data, theme))
    elif kind == "effect":
        data = _vault_data(owner, "effect", name)
        sig, variant, build = _sig(data), f"fx-{theme}", (lambda: _effect(data, theme))
    elif kind == "storyboard":
        scope = SL.scope_of(owner, p["scope_kind"], p["scope_id"])
        from src.storyboard import store as SB
        r = SB.read(scope, name)
        if r is None:
            raise LookupError(f"{ref}: no such storyboard")
        sig, variant, build = r["hash"], f"board-{theme}", (lambda: _board(owner, r.get("doc") or {}, theme))
    elif kind == "sfx":
        from src.gallery import sfx as SFX
        path = SFX.resolve(owner, name)
        sig, variant, build = _sig([str(path), os.stat(path).st_mtime_ns]), f"wave-{theme}", (lambda: _wave(path, theme))
    else:
        raise LookupError(f"{kind} items have no preview")
    return _cached(owner, ref, variant, f"{C.STUDIO_PREVIEW_VERSION}:{sig}", build)


def _cached(owner: Optional[str], ref: str, variant: str, sig: str, build) -> Tuple[bytes, str]:
    folder = _item_dir(owner, ref)
    stem = f"{variant}-{_h(sig)}"
    for ext in MEDIA:
        path = os.path.join(folder, f"{stem}.{ext}")
        if os.path.isfile(path):
            try:
                with open(path, "rb") as fh:
                    return fh.read(), MEDIA[ext]
            except OSError:
                break
    with _GATE:
        try:
            data, ext = build()
        except LookupError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.info("studio preview %s (%s) failed: %s", ref, variant, exc)
            raise LookupError(f"no preview ({str(exc)[:200]})")
    try:
        os.makedirs(folder, exist_ok=True)
        for old in os.listdir(folder):
            if old.startswith(variant + "-") and not old.startswith(stem):
                try:
                    os.remove(os.path.join(folder, old))
                except OSError:
                    pass
        tmp = os.path.join(folder, f".{stem}.{os.getpid()}.tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, os.path.join(folder, f"{stem}.{ext}"))
        _prune()
    except OSError:
        logger.debug("studio preview cache write failed", exc_info=True)
    return data, MEDIA[ext]


_PRUNE = {"n": 0}


def _prune() -> None:
    """Keep at most STUDIO_PREVIEW_MAX_ITEMS files (oldest first out); checked every 50th write."""
    _PRUNE["n"] += 1
    if _PRUNE["n"] % 50:
        return
    files = []
    for dp, _dn, fns in os.walk(C.STUDIO_PREVIEW_CACHE_DIR):
        for fn in fns:
            fp = os.path.join(dp, fn)
            try:
                files.append((os.stat(fp).st_mtime, fp))
            except OSError:
                continue
    for _t, fp in sorted(files)[:max(0, len(files) - C.STUDIO_PREVIEW_MAX_ITEMS)]:
        try:
            os.remove(fp)
        except OSError:
            pass


# ── renders ───────────────────────────────────────────────────────────────

def _prepared(owner: Optional[str], template: str, fields: Dict[str, Any], **kw):
    from src.gallery.visuals import render
    from src.gallery.visual_sources import prepare
    from src.gallery.visuals.motion_fx import resolve_refs
    render_fields, _stored, _note = prepare(template, fields, owner=owner)
    render_fields, _notes = resolve_refs(render_fields, owner)
    return render(template, render_fields, **kw)


def _crop_png(png: bytes, px: int = C.STUDIO_PREVIEW_PX, pad: float = 0.88) -> bytes:
    """The drawn pixels (alpha box) centred on a transparent square."""
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    box = im.getchannel("A").getbbox()
    if box is None:
        raise LookupError("nothing drawn")
    im = im.crop(box)
    k = round(px * pad) / max(im.width, im.height)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    out.paste(im, ((px - im.width) // 2, (px - im.height) // 2), im)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _cutout(owner: Optional[str], chars, beats, *, px: int, still: Any = None, camera=None, fmt: str = "png"):
    fields: Dict[str, Any] = {"recipe": "cutout", "width": px, "height": px, "scenery": "none",
                              "background": "none", "captions": False, "characters": chars, "beats": beats,
                              "fps": C.STUDIO_PREVIEW_FPS}
    if still is not None:
        fields["still"] = still
    if camera:
        fields["camera"] = camera
    return _prepared(owner, "recipe", fields, fmt=fmt, scale=1.0, embed_fonts=False)


def _rig_still(owner: Optional[str], name: str) -> Tuple[bytes, str]:
    big = C.STUDIO_PREVIEW_PX * 3
    v = _cutout(owner, [{"id": "rig", "rig": name, "at": "centre", "scale": "huge", "shadow": False, "blink": False,
                         "vary": False}], [], px=big, still=0)
    return _crop_png(v.png or v.raster), "png"


def _bones(owner: Optional[str], name: str, theme: str) -> Tuple[bytes, str]:
    """The rest drawing faded, each part's bone (joint -> far end) and its joint dot on top."""
    from src.gallery.visuals.theme import palette
    from src.storyboard.rig_pose import pose_svg
    out = pose_svg(owner, name, theme=theme)
    x, y, w, h = out["view"]
    pal = palette(theme, "classic")
    accent, ink = pal.accent, pal.text
    r = max(w, h) / 90.0
    bones = "".join(f'<line x1="{j["x"]:.1f}" y1="{j["y"]:.1f}" x2="{j["hx"]:.1f}" y2="{j["hy"]:.1f}" '
                    f'stroke="{accent}" stroke-width="{r * 0.9:.2f}" stroke-linecap="round"/>' for j in out["joints"])
    dots = "".join(f'<circle cx="{j["x"]:.1f}" cy="{j["y"]:.1f}" r="{r * 1.3:.2f}" fill="{accent}" '
                   f'stroke="{ink}" stroke-width="{r * 0.35:.2f}"/>' for j in out["joints"])
    svg = out["svg"]
    i, j = svg.find(">", svg.find("<svg")) + 1, svg.rfind("</svg>")
    body = f'<g opacity="0.35">{svg[i:j]}</g><g>{bones}{dots}</g>'
    return (svg[:i] + body + svg[j:]).encode("utf-8"), "svg"


def _motion_data(owner: Optional[str], name: str, builtin: bool) -> Dict[str, Any]:
    from src.gallery.visuals import motions as MO
    if builtin:
        clip = MO.builtin(name)
        if clip is None:
            raise LookupError(f"motion {name}: no such built-in")
        return MO.raw_of(clip)
    return _vault_data(owner, "motion", name)


def _clip_rig(name: str, data: Dict[str, Any], style: str) -> str:
    """``<style>/<item>`` the clip plays on."""
    from src.gallery.visuals import assets as AS
    key = str(name or "").strip().lower()
    item = C.STUDIO_PREVIEW_CLIP_RIGS.get(key)
    if item is None:
        kinds = data.get("for") if isinstance(data.get("for"), list) else []
        item = C.STUDIO_PREVIEW_REF_RIGS.get(str(kinds[0]) if kinds else "", C.STUDIO_PREVIEW_REF_RIGS[""])
    row = AS.find(item, style)
    return f"{row['style']}/{row['id']}" if row else f"{style}/{item}"


def _motion(owner: Optional[str], name: str, data: Dict[str, Any], rig: str, anim: bool) -> Tuple[bytes, str]:
    length = float(data.get("length") or 1.0)
    once = str(data.get("kind") or "cycle") == "once"
    span = min(C.STUDIO_PREVIEW_MAX_SECONDS, length + 0.3 if once else max(length * 2, 1.0))
    if not once:
        span = max(length, round(span / length) * length)
    beat: Dict[str, Any] = {"who": "a", "do": name, "length": round(span, 3)}
    if not once:
        beat["times"] = max(1, round(span / length))
    chars = [{"id": "a", "rig": rig, "at": "centre", "scale": "large", "blink": False, "vary": False,
              "shadow": "fly" not in name}]
    camera = {"framing": "full", "subject": "a", "follow": "a", "lag": 0, "lead_room": 0, "bounds": "none"}
    if not anim:
        v = _cutout(owner, chars, [beat], px=C.STUDIO_PREVIEW_PX * 2, still=round(span * 0.5, 2), camera=camera)
        return _crop_png(v.png or v.raster), "png"
    v = _cutout(owner, chars, [beat], px=C.STUDIO_PREVIEW_PX, camera=camera, fmt="webp")
    return v.raster, "webp"


def _expression(owner: Optional[str], name: str, rig: str) -> Tuple[bytes, str]:
    big = C.STUDIO_PREVIEW_PX * 3
    v = _cutout(owner, [{"id": "a", "rig": rig, "at": "centre", "scale": "huge", "face": name, "blink": False,
                         "vary": False, "shadow": False}], [], px=big, still=0,
                camera={"framing": "close", "subject": "a"})
    return _crop_png(v.png or v.raster, pad=0.96), "png"


def _face_parts(owner: Optional[str], name: str, theme: str) -> Tuple[bytes, str]:
    px = C.STUDIO_PREVIEW_PX
    v = _prepared(owner, "scene", {"width": px, "height": px, "background": "none", "theme": theme,
                                   "elements": [{"type": "face", "x": px / 2, "y": px / 2, "size": px * 0.7,
                                                 "parts": name, "blink": False}]},
                  fmt="png", scale=1.0, embed_fonts=False)
    return v.png or v.raster, "png"


def _still(owner: Optional[str], template: str, fields: Dict[str, Any]) -> Tuple[bytes, str]:
    from src.gallery import visual_library as VL
    v = _prepared(owner, template, fields, fmt="webp", scale=1.0, embed_fonts=False)
    if v.frames > 1:
        return VL.still_png(v.raster, int(getattr(v, "poster_ms", 0) or 0)), "png"
    return v.raster, "webp"


def _look(owner: Optional[str], name: str, data: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    return _still(owner, "title_card", {"title": data.get("name") or name, "subtitle": "A subtitle in this look",
                                        "kicker": "Look", "look": name, "theme": theme, "width": 480,
                                        "height": 270})


def _template(owner: Optional[str], name: str, theme: str) -> Tuple[bytes, str]:
    from src.gallery import visual_library as VL
    tpl = VL.get(owner, "template", name)
    if tpl is None:
        raise LookupError(f"template {name}: not found")
    kind, fields = VL.fill(tpl, {})
    fields.setdefault("theme", theme)
    return _still(owner, kind, fields)


def _card(owner: Optional[str], name: str, data: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    method = str(data.get("method") or "").strip()
    if not method:
        raise LookupError(f"card {name}: no method")
    fields = {k: v for k, v in (data.get("params") or {}).items()} if isinstance(data.get("params"), dict) else {}
    fields.update({"variant": name, "theme": theme})
    return _still(owner, method, fields)


def _effect(data: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    """A sample drawing (sky, sun, hill, title) through the stack: on the whole frame or on the group."""
    px = C.STUDIO_PREVIEW_PX
    sample = [{"type": "rect", "x": 0, "y": 0, "w": px, "h": px, "fill": "#7fb7e6"},
              {"type": "circle", "anchor": "centre", "x": px * 0.7, "y": px * 0.3, "r": px * 0.12, "fill": "#ffd23f"},
              {"type": "circle", "anchor": "centre", "x": px * 0.3, "y": px * 1.05, "r": px * 0.55, "fill": "#5cc46a"},
              {"type": "text", "x": px / 2, "y": px * 0.62, "text": "Aa", "size": px * 0.22, "fill": "#ffffff",
               "anchor": "baseline"}]
    effects = data.get("effects") or []
    if str(data.get("scope") or "frame") == "frame":
        spec = {"width": px, "height": px, "theme": theme, "elements": sample, "effects": effects}
    else:
        spec = {"width": px, "height": px, "theme": theme,
                "elements": [{"type": "group", "children": sample, "effects": effects}]}
    return _still(None, "scene", spec)


def _board(owner: Optional[str], doc: Dict[str, Any], theme: str) -> Tuple[bytes, str]:
    from src.storyboard.render import panel_scene
    panels = doc.get("panels") or []
    if not panels:
        raise LookupError("empty storyboard")
    scene, _notes = panel_scene(doc, panels[0], skip_video=True)
    scene = {**scene, "theme": scene.get("theme") or theme}
    return _still(owner, "scene", scene)


def _wave(path, theme: str) -> Tuple[bytes, str]:
    """Waveform bars (peak per slice) of a WAV sound as SVG; LookupError for other formats."""
    import numpy as np
    from src.gallery.visuals.soundsync import SoundError, decode_wav
    from src.gallery.visuals.theme import palette
    try:
        with open(path, "rb") as fh:
            samples, _sr = decode_wav(fh.read(C.SOUND_ANALYSIS_MAX_BYTES))
    except (OSError, SoundError) as exc:
        raise LookupError(f"no waveform ({exc})")
    n = C.STUDIO_PREVIEW_WAVE_BARS
    if len(samples) < n:
        raise LookupError("too short for a waveform")
    peaks = np.array([float(np.abs(c).max()) for c in np.array_split(samples, n)])
    peaks = np.sqrt(peaks / max(1e-6, float(peaks.max())))
    pal = palette(theme, "classic")
    fill = pal.accent
    W, H = C.STUDIO_PREVIEW_PX, C.STUDIO_PREVIEW_PX // 2
    bw = W / n
    bars = "".join(f'<rect x="{i * bw + bw * 0.18:.1f}" y="{(H - max(2.0, p * H * 0.9)) / 2:.1f}" '
                   f'width="{bw * 0.64:.1f}" height="{max(2.0, p * H * 0.9):.1f}" rx="{bw * 0.3:.1f}"/>'
                   for i, p in enumerate(peaks))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
           f'<g fill="{fill}">{bars}</g></svg>')
    return svg.encode("utf-8"), "svg"
