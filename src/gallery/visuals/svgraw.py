"""Raw SVG for ``visual-tool`` (``svg`` / ``frames``): checked against an allowlist, refused (never silently
stripped) when unsafe, rasterised by ``rsvg-convert``, frames joined into an animated raster."""
from __future__ import annotations

import io
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Tuple

from src.gallery.visuals.schema import VisualError

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"

ELEMENTS = frozenset("""
svg g defs symbol use title desc metadata style path rect circle ellipse line polyline polygon text tspan textPath
linearGradient radialGradient stop pattern clipPath mask marker filter switch image
feBlend feColorMatrix feComponentTransfer feComposite feConvolveMatrix feDiffuseLighting feDisplacementMap
feDistantLight feDropShadow feFlood feFuncA feFuncB feFuncG feFuncR feGaussianBlur feMerge feMergeNode
feMorphology feOffset fePointLight feSpecularLighting feSpotLight feTile feTurbulence
""".split())
_RASTER_DATA = re.compile(r"^\s*data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=\s]+$", re.I)
_URL = re.compile(r"url\(\s*(['\"]?)([^)'\"]*)\1\s*\)", re.I)
_EXAMPLE = ('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200" viewBox="0 0 400 200">'
            '<rect width="400" height="200" fill="#1e2228"/><circle cx="200" cy="100" r="60" fill="#9cdef2"/></svg>')

ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)


def _local(name: str) -> Tuple[str, str]:
    if name.startswith("{"):
        ns, _, local = name[1:].partition("}")
        return ns, local
    return "", name


_FONT_DATA = re.compile(r"^data:font/(?:woff2?|ttf|otf);base64,[A-Za-z0-9+/=]+$")


def _check_urls(value: str, where: str, fonts: bool = False):
    """``fonts``: a <style> may embed font files (inert; served with ``font-src data:``), as Outis's own SVGs do."""
    for m in _URL.finditer(value):
        ref = m.group(2).strip()
        if fonts and _FONT_DATA.match(ref):
            continue
        if not ref.startswith("#"):
            raise VisualError(f"{where}: url({m.group(2)[:60]}) is refused; only references inside the SVG "
                              "(url(#id)) are allowed")
    if re.search(r"@import|expression\s*\(|javascript:", value, re.I):
        raise VisualError(f"{where}: @import, expression() and javascript: are refused")


SMIL = frozenset({"animate", "animateTransform", "animateMotion", "set", "mpath"})
_SMIL_REFUSED_TARGETS = ("href", "xlink:href")


def sanitise(svg: Any, where: str = "svg", *, animated: bool = False, max_bytes: int = 0) -> str:
    """Checked SVG text (re-serialised from the parsed tree) or VisualError naming what was refused. ``animated``
    (an SVG file served as itself, visual-tool from_workspace) also allows SMIL; its targets and values get
    the same checks as any attribute."""
    from src.constants import VISUAL_SVG_MAX_BYTES
    cap = int(max_bytes or VISUAL_SVG_MAX_BYTES)
    text = str(svg or "").strip()
    if not text:
        raise VisualError(f"{where}: empty. Example: {_EXAMPLE}")
    if len(text.encode("utf-8")) > cap:
        from src.gallery.visuals.scene import size_text
        raise VisualError(f"{where}: over {size_text(cap)}; simplify it")
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text).strip()
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        raise VisualError(f"{where}: DOCTYPE / ENTITY declarations are refused; start with <svg ...>")
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text).strip()
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        hint = " (declare xmlns:xlink or use plain href)" if "unbound prefix" in str(exc) else ""
        raise VisualError(f"{where}: not well-formed XML ({exc}){hint}. Example: {_EXAMPLE}")
    ns, local = _local(root.tag)
    if local != "svg" or ns not in ("", SVG_NS):
        raise VisualError(f"{where}: the root element must be <svg>")
    for el in root.iter():
        ens, name = _local(el.tag) if isinstance(el.tag, str) else ("", "")
        if not isinstance(el.tag, str):
            continue
        if name in SMIL and not animated:
            raise VisualError(f"{where}: <{name}> (SMIL animation) does not play here; draw each frame and pass "
                              "them as frames, or write the .svg file and pass it as from_workspace (served as "
                              "the file itself, so SMIL and CSS animation play)")
        if name in SMIL and ens in ("", SVG_NS):
            target = str(el.get("attributeName") or "").strip().lower()
            if target.startswith("on") or target in _SMIL_REFUSED_TARGETS:
                raise VisualError(f"{where}: <{name} attributeName=\"{target}\"> is refused (SMIL may not change "
                                  "links or event handlers)")
        elif ens not in ("", SVG_NS) or name not in ELEMENTS:
            raise VisualError(f"{where}: <{name}> is refused (scripts, foreignObject, HTML and media elements "
                              "are not allowed). Draw with shapes, paths and text.")
        for attr, value in el.attrib.items():
            ans, aname = _local(attr)
            low = aname.lower()
            if low.startswith("on"):
                raise VisualError(f"{where}: event attribute {aname} on <{name}> is refused")
            if ans not in ("", XLINK_NS, XML_NS, SVG_NS):
                raise VisualError(f"{where}: attribute {aname} in namespace {ans} is refused")
            if low == "href":
                v = value.strip()
                if name == "image":
                    if not _RASTER_DATA.match(v):
                        raise VisualError(f"{where}: <image> may only embed data:image/png|jpeg|webp;base64; "
                                          "external files and URLs are refused")
                elif not v.startswith("#"):
                    raise VisualError(f"{where}: href {v[:60]!r} on <{name}> is refused; only #id references "
                                      "inside the SVG are allowed")
            elif low not in ("d", "points", "viewbox"):
                _check_urls(value, f"{where} <{name} {aname}>")
        if name == "style":
            _check_urls(el.text or "", f"{where} <style>", fonts=True)
    if not root.get("xmlns") and not root.tag.startswith("{"):
        root.set("xmlns", SVG_NS)
    return ET.tostring(root, encoding="unicode")


def available() -> bool:
    return shutil.which("rsvg-convert") is not None


def rasterise(svg: str, width: int = 0, background: str = "") -> bytes:
    """Checked SVG -> PNG bytes (``width`` px wide when set, aspect kept). Fonts the file embeds (@font-face data:
    URLs) are handed to rsvg through fontconfig, so text draws in the face a browser draws (rsvg itself
    ignores @font-face)."""
    import os
    from src.constants import VISUAL_SVG_TIMEOUT_SECONDS
    exe = shutil.which("rsvg-convert")
    if not exe:
        raise VisualError("Raw SVG needs rsvg-convert (librsvg2-bin) on the server; use a scene instead.")
    cmd = [exe, "--format", "png"]
    if width:
        cmd += ["--width", str(int(width)), "--keep-aspect-ratio"]
    if background:
        cmd += ["--background-color", background]
    env = None
    conf = font_config(svg)
    if conf:
        env = {**os.environ, "FONTCONFIG_FILE": conf}
    try:
        proc = subprocess.run(cmd, input=svg.encode("utf-8"), capture_output=True,
                              timeout=VISUAL_SVG_TIMEOUT_SECONDS, check=False, env=env)
    except subprocess.TimeoutExpired:
        raise VisualError("Rasterising the SVG timed out; simplify it (fewer filters / paths).")
    if proc.returncode != 0 or not proc.stdout.startswith(b"\x89PNG"):
        raise VisualError("Could not rasterise the SVG: " + proc.stderr.decode("utf-8", "replace")[:300].strip())
    return proc.stdout


# ── embedded fonts for rsvg ───────────────────────────────────────────────
_FACE = re.compile(r"@font-face\s*\{([^{}]*)\}", re.I)
_FACE_SRC = re.compile(r"url\(\s*['\"]?data:[^;,]*(?:;[^;,]*)*;base64,([A-Za-z0-9+/=\s]+)['\"]?\s*\)", re.I)
_FONT_DIRS: "Dict[str, str]" = {}


def faces(svg: str) -> List[Tuple[str, int, str, bytes]]:
    """(CSS family, weight, style, font bytes) of every @font-face with a data: URL in ``svg``."""
    import base64
    out = []
    for m in _FACE.finditer(svg or ""):
        body = m.group(1)
        fam = re.search(r"font-family\s*:\s*(['\"]?)([^;'\"]+)\1", body, re.I)
        src = _FACE_SRC.search(body)
        if not fam or not src:
            continue
        wt = re.search(r"font-weight\s*:\s*(\d+|bold|normal)", body, re.I)
        weight = {"bold": 700, "normal": 400}.get((wt.group(1) if wt else "400").lower()) or int(wt.group(1))
        st = re.search(r"font-style\s*:\s*(italic|oblique|normal)", body, re.I)
        try:
            raw = base64.b64decode(re.sub(r"\s+", "", src.group(1)))
        except ValueError:
            continue
        out.append((fam.group(2).strip(), weight, (st.group(1).lower() if st else "normal"), raw))
    return out


def _named_face(raw: bytes, family: str, weight: int, style: str) -> Tuple[bytes, str]:
    """(font file bytes, extension) of ``raw`` renamed to ``family`` at ``weight`` (fontconfig matches the CSS
    name); the bytes as they are when fontTools cannot read them (WOFF2 without brotli)."""
    import io
    try:
        from fontTools.ttLib import TTFont
        font = TTFont(io.BytesIO(raw))
        names = font["name"] if "name" in font else None
        if names is None:
            from fontTools.ttLib import newTable
            names = newTable("name")
            names.names = []
            font["name"] = names
        sub = "Italic" if style != "normal" else "Regular"
        for nid in (1, 4, 16):
            names.setName(family, nid, 3, 1, 0x409)
        names.setName(sub, 2, 3, 1, 0x409)
        names.setName(re.sub(r"[^A-Za-z0-9-]", "", family) or "Face", 6, 3, 1, 0x409)
        if "OS/2" in font:
            font["OS/2"].usWeightClass = int(weight)
        font.flavor = None
        buf = io.BytesIO()
        font.save(buf)
        return buf.getvalue(), (".otf" if "CFF " in font else ".ttf")
    except Exception:  # noqa: BLE001  # a face fontTools cannot read: fontconfig may still
        ext = ".woff2" if raw[:4] == b"wOF2" else ".woff" if raw[:4] == b"wOFF" else ".ttf"
        return raw, ext


def font_config(svg: str) -> str:
    """Path of a fontconfig file listing the fonts ``svg`` embeds (plus the system's), "" when it embeds none."""
    import hashlib
    import os
    import tempfile
    found = faces(svg)
    if not found:
        return ""
    key = hashlib.sha1(b"".join(f"{f}|{w}|{s}|".encode() + hashlib.sha1(r).digest()
                                for f, w, s, r in found)).hexdigest()
    conf = _FONT_DIRS.get(key)
    if conf and os.path.isfile(conf):
        return conf
    home = tempfile.mkdtemp(prefix="outis-svgfonts-")
    for i, (family, weight, style, raw) in enumerate(found):
        data, ext = _named_face(raw, family, weight, style)
        with open(os.path.join(home, f"f{i}{ext}"), "wb") as fh:
            fh.write(data)
    conf = os.path.join(home, "fonts.conf")
    system = os.environ.get("FONTCONFIG_FILE") or "/etc/fonts/fonts.conf"
    with open(conf, "w", encoding="utf-8") as fh:
        fh.write('<?xml version="1.0"?><fontconfig>'
                 f'<include ignore_missing="yes">{system}</include>'
                 f"<dir>{home}</dir><cachedir>{home}/cache</cachedir>"
                 '<match target="font"><edit name="hinting" mode="assign"><bool>false</bool></edit>'
                 '<edit name="hintstyle" mode="assign"><const>hintnone</const></edit></match></fontconfig>')
    if len(_FONT_DIRS) >= 16:
        old = _FONT_DIRS.pop(next(iter(_FONT_DIRS)))
        shutil.rmtree(os.path.dirname(old), ignore_errors=True)
    _FONT_DIRS[key] = conf
    return conf


def validate(fields: Any) -> Dict[str, Any]:
    """{svgs: [checked], fps, loop, width, background, title, alt} or VisualError."""
    from src import constants as c
    if not isinstance(fields, dict):
        raise VisualError("svg fields must be an object: {\"svg\": \"<svg ...>\"} or {\"frames\": [\"<svg>\", ...]}")
    frames = fields.get("frames")
    one = fields.get("svg")
    if frames in (None, "", []):
        if not one:
            raise VisualError("Give svg (one SVG document) or frames (a list of SVG documents, one per frame).\n"
                              + describe())
        frames = [one]
    if isinstance(frames, str):
        frames = [frames]
    if not isinstance(frames, list):
        raise VisualError("frames must be a list of SVG documents")
    if len(frames) > c.VISUAL_SVG_MAX_FRAMES:
        raise VisualError(f"{len(frames)} frames; max {c.VISUAL_SVG_MAX_FRAMES}")
    svgs = [sanitise(s, f"frames[{i}]" if len(frames) > 1 else "svg") for i, s in enumerate(frames)]
    try:
        fps = float(fields.get("fps") or c.VISUAL_SVG_DEFAULT_FPS)
    except (TypeError, ValueError):
        raise VisualError("fps must be a number")
    if not 0.1 <= fps <= c.VISUAL_SCENE_MAX_FPS:
        raise VisualError(f"fps must be 0.1 to {c.VISUAL_SCENE_MAX_FPS}")
    width = fields.get("width") or 0
    try:
        width = int(float(width))
    except (TypeError, ValueError):
        raise VisualError("width must be a number of pixels")
    if width and not c.VISUAL_SCENE_MIN_SIDE <= width <= c.VISUAL_SCENE_MAX_SIDE:
        raise VisualError(f"width must be {c.VISUAL_SCENE_MIN_SIDE} to {c.VISUAL_SCENE_MAX_SIDE}")
    loop = fields.get("loop", True)
    if not isinstance(loop, bool):
        try:
            loop = max(0, int(loop))
        except (TypeError, ValueError):
            raise VisualError("loop must be true, false or a play count")
    bg = str(fields.get("background") or "").strip()
    from src.gallery.visuals.scene import _HEX, TOKENS
    if bg and bg.lower() not in TOKENS + ("transparent", "none") and not _HEX.match(bg):
        raise VisualError("background: a theme token (bg, surface, ...), #rrggbb or transparent")
    from src.gallery.visuals import text as T
    known = {"svg", "frames", "fps", "loop", "width", "background", "title", "alt", "theme", "style", "format",
             "note"}
    return {"svgs": svgs, "fps": fps, "loop": loop, "width": width, "background": bg.lower(),
            "title": T.clean(fields.get("title") or "", 200), "alt": T.clean(fields.get("alt") or "", 400),
            "_ignored": [k for k in fields if k not in known]}


def render_frames(d: Dict[str, Any], p) -> Tuple[List[Any], List[int]]:
    """[PIL frames] (all the first frame's size), [durations ms]."""
    from PIL import Image
    from src import constants as c
    from src.gallery.visuals.scene import resolve_colour
    bg = d["background"]
    fill = None if bg in ("transparent", "none") else (resolve_colour(p, bg or "bg") if not bg.startswith("#")
                                                       else bg)
    frames = []
    size = None
    for svg in d["svgs"]:
        png = rasterise(svg, d["width"])
        with Image.open(io.BytesIO(png)) as im:
            im = im.convert("RGBA")
        if size is None:
            if im.width * im.height > c.VISUAL_SCENE_MAX_PIXELS:
                raise VisualError(f"SVG renders at {im.width}x{im.height}, over {c.VISUAL_SCENE_MAX_PIXELS} "
                                  "pixels; set a smaller width / viewBox")
            size = im.size
        elif im.size != size:
            im = im.resize(size, Image.Resampling.LANCZOS)
        if fill:
            base = Image.new("RGBA", size, fill)
            im = Image.alpha_composite(base, im).convert("RGB")
        frames.append(im)
    step = 1000.0 / d["fps"]
    n = len(frames)
    return frames, [int(round((i + 1) * step)) - int(round(i * step)) for i in range(n)]


def alt_text(d: Dict[str, Any]) -> str:
    if d.get("alt"):
        return d["alt"]
    kind = "Animation" if len(d["svgs"]) > 1 else "Drawing"
    return f"{kind}: {d['title']}" if d.get("title") else kind


def describe() -> str:
    from src import constants as c
    return "\n".join([
        "svg: raw SVG you write yourself (strong models; small models: use scene). Rasterised server-side.",
        "  svg: one complete <svg> document (set width/height or viewBox); or frames: list of <svg> documents, "
        f"one per frame (max {c.VISUAL_SVG_MAX_FRAMES}), joined into an animation",
        f"  fps (default {c.VISUAL_SVG_DEFAULT_FPS}), loop (true | false | play count), width (output px), "
        "background (theme token, #rrggbb or transparent; default bg), title, alt",
        "  Refused, not stripped: <script>, <foreignObject>, HTML / media elements, on* attributes, href or url() "
        "outside the SVG (#id only; <image> only data:image/png|jpeg|webp), DOCTYPE / ENTITY, SMIL (<animate>, "
        "<animateTransform>, <animateMotion>, <set>). In this svg / frames input, CSS @keyframes do not play (it is "
        "drawn as pictures): draw each frame. Outis's own animated SVG output (scene / cutout with format svg) and "
        "an animated SVG file you wrote (SMIL or CSS, shown with from_workspace=\"<file>.svg\") do play "
        "(about=animated_svg).",
    ])
