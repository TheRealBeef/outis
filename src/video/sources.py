"""Video render sources and staging. A clip ``src`` is a Gallery id (``gallery:<id>``, the owner's own rows
only) or a workspace file inside the scope folder (the chat's or the project's) or ``Shared/`` (checked on
the resolved path, so a link out of them is refused). Staging copies (hard-links when it can) every source
into the job folder, renders text and captions as transparent PNGs (Visuals font + theme,
src/gallery/visuals/defaults.py), animation clips as RGBA PNG frames, and narration through the server
text-to-speech, so the ffmpeg line only names files inside the job folder."""
from __future__ import annotations

import io
import json
import os
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from src import constants as C
from src.video.spec import VideoError


class SourceError(VideoError):
    def text(self) -> str:
        return "; ".join(self.errors)


def _gallery_row(owner: Optional[str], image_id: str):
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == image_id, GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is not None:
            db.expunge(row)
        return row


def _allowed_roots(scope) -> List[str]:
    roots = [os.path.realpath(scope.folder)]
    try:
        from src.workspace.files import default_root_path
        base = default_root_path()
        if base:
            roots.append(os.path.realpath(os.path.join(base, C.SHARED_WORKSPACE_FOLDER)))
    except Exception:
        pass
    return roots


def _inside(root: str, path: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _workspace_file(scope, raw: str) -> Path:
    real = _confined(scope, raw)
    if not os.path.isfile(real):
        raise SourceError(f"src {raw!r}: no such file")
    return Path(real)


def _confined(scope, raw: str) -> str:
    """Real path of a workspace src inside the scope folder or Shared/; SourceError when it leads out."""
    from src.workspace.files import default_root_path
    text = raw.strip()
    if text.startswith(C.WORKSPACE_MOUNT + "/") or text == C.WORKSPACE_MOUNT:
        base = default_root_path()
        if not base:
            raise SourceError(f"src {raw!r}: no workspace is set up")
        rel = text[len(C.WORKSPACE_MOUNT):].lstrip("/")
        cand = os.path.join(base, rel)
    elif os.path.isabs(text):
        cand = text
    else:
        cand = os.path.join(scope.folder, text)
    cand = os.path.normpath(cand)
    real = os.path.realpath(cand)  # a link leading out of the allowed folders is refused below
    if not any(_inside(r, real) for r in _allowed_roots(scope)):
        where = "this project's folder" if scope.kind == "project" else "this chat's folder"
        raise SourceError(f"src {raw!r} is outside {where} and Shared/; copy it there, or use its Gallery id")
    return real


def check_places(scope, spec: Dict[str, Any]) -> None:
    """Every workspace clip src inside the scope folder or Shared/, checked at save (was: only the render failed).
    Missing files are left to the render (they may still be made)."""
    errs = []
    for ti, tr in enumerate(spec.get("tracks") or []):
        for ci, c in enumerate(tr.get("clips") or []):
            s = str(c.get("src") or "").strip()
            if not s or s.startswith(("sfx:", "gallery:")):
                continue
            try:
                _confined(scope, s)
            except SourceError as exc:
                errs.append(f"tracks[{ti}].clips[{ci}].src: {exc.text()}")
    if errs:
        raise SourceError(errs)


def check_exists(scope, spec: Dict[str, Any]) -> None:
    """Every clip src is there at save / validate (was: found missing only by the background render). Gallery ids
    are looked up (an SVG visual is not drawn here)."""
    errs = []
    for ti, tr in enumerate(spec.get("tracks") or []):
        if tr.get("auto"):
            continue
        for ci, c in enumerate(tr.get("clips") or []):
            s = str(c.get("src") or "").strip()
            if not s:
                continue
            try:
                if s.startswith("gallery:"):
                    row = _gallery_row(scope.owner, s[len("gallery:"):])
                    if row is None or not row.vault_path:
                        raise SourceError(f"src {s!r}: no such Gallery item of yours (action media lists them)")
                else:
                    resolve(scope, s)
            except SourceError as exc:
                errs.append(f"tracks[{ti}].clips[{ci}].src: {exc.text()}")
    if errs:
        raise SourceError(errs)


def resolve(scope, src: str) -> Path:
    """Real path of a clip source for the scope's owner; SourceError otherwise."""
    s = str(src or "").strip()
    if s.startswith("sfx:"):
        from src.gallery import sfx
        try:
            return sfx.resolve(scope.owner, s)
        except sfx.SfxError as exc:
            raise SourceError(str(exc))
    if s.startswith("gallery:"):
        from src.vault import store as vs
        from src.vault.store import VaultError
        row = _gallery_row(scope.owner, s[len("gallery:"):])
        if row is None or not row.vault_path:
            raise SourceError(f"src {s!r}: no such Gallery item of yours (edit_video action=media lists them)")
        try:
            path = vs.confine(vs.owner_root(scope.owner or None), row.vault_path)
        except VaultError as exc:
            raise SourceError(f"src {s!r}: {exc}")
        if path.is_symlink() or not path.is_file():
            raise SourceError(f"src {s!r}: the Gallery file is gone")
        if path.suffix.lower() == ".svg":
            return svg_raster(scope.owner, row, s)
        return path
    return _workspace_file(scope, s)


def svg_raster(owner: Optional[str], row, label: str = "") -> Path:
    """An SVG visual-tool as an animated WebP (re-rendered from its spec at final quality; cached per file version,
    src/gallery/visual_raster.py)."""
    from src.vault import gallery as vg
    spec = vg.read_spec(row)
    if not isinstance(spec, dict) or not spec.get("template"):
        raise SourceError(f"src {label!r}: an SVG without its visual spec can't be used in a video; export it "
                          "as PNG or WebP first")
    from src.gallery import visual_raster
    from src.gallery.visuals import VisualError
    try:
        return visual_raster.webp(owner, spec, row.file_hash or row.id)
    except (ValueError, VisualError) as exc:
        raise SourceError(f"src {label!r}: rendering the SVG visual to frames failed: {exc}")


def stage_file(src_path: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src_path, dest)
    except OSError:
        shutil.copyfile(src_path, dest)


# ── text and captions ─────────────────────────────────────────────────────

def _font(weight: str, px: int, d, font=None):
    """Visuals font (settings + app theme; the clip's own ``font`` wins); titles use its heading cut."""
    from src.gallery.visuals import defaults
    return defaults.text_font(px, heading=weight == "title", font=font, defaults=d)


def _wrap(draw, text: str, fnt, width: int) -> List[str]:
    lines: List[str] = []
    for para in str(text).split("\n"):
        line = ""
        for word in para.split():
            trial = (line + " " + word).strip()
            if draw.textlength(trial, font=fnt) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines[:6]


def text_png(clip: Dict[str, Any], W: int, H: int, owner: Optional[str] = None,
             frame: Optional[Tuple[float, float]] = None, notes: Optional[List[str]] = None) -> bytes:
    """Full-frame transparent PNG with the clip's text in its style (title, lower third, caption).  x, y = the
    anchor point of the words' block (title: its lines and subtitle; lower_third: the plate; caption: its
    lines), in px of the authoring ``frame`` / "NN%" / words, the style's defaults filling the gaps
    (C.VIDEO_TEXT_PLACE); lines align to the anchor's side (as scene text); drawn at the render scale."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import defaults
    from src.gallery.visuals import units as U
    from src.gallery.visuals.theme import palette
    from src.video import placement as P
    dflt = defaults.resolve(owner)
    pal = palette(clip["theme"] if clip.get("theme") in ("dark", "light") else dflt.theme)
    cf = clip.get("font")
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    frame = frame or P.frame_for_size(W, H)
    k = W / float(frame[0])
    style = clip.get("style") or "title"
    size = int(round(float(clip.get("size") or C.VIDEO_TEXT_SIZE[style]) * k))
    fnt = _font("title" if style == "title" else "body", max(8, size), dflt, cf)
    pad = int(24 * k)
    word = P.text_anchor(clip)
    X, Y, y_given = P.text_point(clip, frame)
    X, Y = X * k, Y * k
    wrap = int(U.length(clip["w"], "x", frame) * k) if clip.get("w") not in (None, "") else \
        int(W * C.VIDEO_TEXT_WRAP.get(style, 0.8))

    def ascent(f) -> float:
        try:
            return float(f.getmetrics()[0])
        except Exception:  # noqa: BLE001
            return float(getattr(f, "size", size)) * 0.8
    if style == "title":
        lines = _wrap(d, clip["text"], fnt, wrap)
        sub = defaults.text_font(max(8, int(size * 0.55)), heading=False, font=cf, weight=600, defaults=dflt)
        sub_lines = _wrap(d, clip.get("subtitle") or "", sub, int(wrap * 0.95)) if clip.get("subtitle") else []
        lh, sh = int(size * 1.15), int(size * 0.55 * 1.3)
        block = lh * len(lines) + (sh * len(sub_lines) + pad if sub_lines else 0)
        bw = max([d.textlength(ln, font=fnt) for ln in lines] + [d.textlength(ln, font=sub) for ln in sub_lines])
        left, top, side = P.text_block(word, X, Y, bw, block, ascent(fnt))
        if not y_given:
            top = max(top, H * C.VIDEO_TITLE_TOP_MARGIN)
        box = (left, top, bw, block, ascent(fnt))
        y = int(top)
        for ln in lines:
            x = P.line_x(left, bw, d.textlength(ln, font=fnt), side)
            d.text((x + 3 * k, y + 3 * k), ln, font=fnt, fill=(0, 0, 0, 170))
            d.text((x, y), ln, font=fnt, fill="#ffffff")
            y += lh
        y += pad if sub_lines else 0
        for ln in sub_lines:
            x = P.line_x(left, bw, d.textlength(ln, font=sub), side)
            for r in (2, 1):
                d.text((x + r * k, y + r * k), ln, font=sub, fill=(0, 0, 0, 120 if r == 2 else 170))
            d.text((x, y), ln, font=sub, fill="#ffffff")
            y += sh
    elif style == "lower_third":
        sub = _font("body", max(8, int(size * 0.62)), dflt, cf)
        inner = wrap - 3 * pad if clip.get("w") not in (None, "") else 10 ** 6
        lines = _wrap(d, clip["text"], fnt, max(1, inner))
        sub_lines = _wrap(d, clip.get("subtitle") or "", sub, max(1, inner)) if clip.get("subtitle") else []
        tw = max([d.textlength(ln, font=fnt) for ln in lines] + [d.textlength(ln, font=sub) for ln in sub_lines])
        bw = int(tw) + 3 * pad
        lh, sh = int(size * 1.25), int(size * 0.62 * 1.35)
        bh = int(lh * (len(lines) - 1) + size * 1.4 + (sh * len(sub_lines) if sub_lines else 0) + pad)
        left, top, _side = P.text_block(word, X, Y, bw, bh, pad // 2 + ascent(fnt))
        box = (left, top, bw, bh, pad // 2 + ascent(fnt))
        x0, y0 = int(round(left)), int(round(top))
        d.rectangle((x0, y0, x0 + bw, y0 + bh), fill=(17, 20, 24, 210))
        d.rectangle((x0, y0, x0 + int(8 * k) + 1, y0 + bh), fill=pal.accent2)
        y = y0 + pad // 2
        for ln in lines:
            d.text((x0 + int(1.5 * pad), y), ln, font=fnt, fill="#ffffff")
            y += lh
        y += int(size * 1.25) - lh
        for ln in sub_lines:
            d.text((x0 + int(1.5 * pad), y), ln, font=sub, fill="#cfd3d8")
            y += sh
    else:
        lines = _wrap(d, clip["text"], fnt, wrap)
        if len(lines) > 2 and notes is not None:
            notes.append(f"{clip.get('id') or 'caption'}: caption text is {len(lines)} lines at this w; only the "
                         "first 2 show (shorten it, widen w or use style title)")
        lines = lines[:2]
        if len(lines) == 2:
            ws = " ".join(lines).split()
            cuts = [(max(d.textlength(" ".join(ws[:i]), font=fnt), d.textlength(" ".join(ws[i:]), font=fnt))
                     - (0.04 * W if ws[i - 1].endswith((",", ";", ":")) else 0), i) for i in range(1, len(ws))]
            i = min(cuts)[1]
            if max(d.textlength(" ".join(ws[:i]), font=fnt), d.textlength(" ".join(ws[i:]), font=fnt)) <= wrap:
                lines = [" ".join(ws[:i]), " ".join(ws[i:])]
        lh = int(size * 1.25)
        widths = [d.textlength(ln, font=fnt) for ln in lines]
        bw = max(widths) if widths else 0
        left, top, side = P.text_block(word, X, Y, bw, lh * len(lines), ascent(fnt))
        box = (left, top, bw, lh * len(lines), ascent(fnt))
        y = int(top)
        for ln, w in zip(lines, widths):
            x = P.line_x(left, bw, w, side)
            d.rectangle((x - pad // 2, y - pad // 4, x + w + pad // 2, y + lh - pad // 6), fill=(0, 0, 0, 170))
            d.text((x, y), ln, font=fnt, fill="#ffffff")
            y += lh
    img = _turned(img, clip, box, (X, Y), k, frame)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False, compress_level=3)
    return buf.getvalue()


def text_pivot(clip: Dict[str, Any], box: Tuple[float, ...], xy: Tuple[float, float], k: float,
               frame: Tuple[float, float]) -> Tuple[float, float]:
    """A text clip's pivot in render px: the words' block centre, or ``origin`` (an anchor word of the block,
    baseline words = the first line's baseline; "xy"; [x, y] of the frame; {anchor, dx, dy}). ``box`` =
    (left, top, w, h, ascent) of the block in render px."""
    from src.gallery.visuals import units as U
    from src.video import placement as P
    left, top, bw, bh, asc = box
    o = clip.get("origin")
    word = U.anchor(o.get("anchor"), default="centre") if isinstance(o, dict) else \
        (U.anchor(o) if isinstance(o, str) and U._snake(o) != "xy" else None)
    if word and word.startswith("baseline"):
        fx = U.anchor_frac(word)[0]
        px, py = left + fx * bw, top + asc
        if isinstance(o, dict):
            px += U.offset(o.get("dx") or 0, "x", frame) * k
            py += U.offset(o.get("dy") or 0, "y", frame) * k
        return px, py
    px, py = P.pivot(o, (left / k, top / k, bw / k, bh / k), (xy[0] / k, xy[1] / k), frame)
    return px * k, py * k


def _turned(img, clip: Dict[str, Any], box: Tuple[float, ...], xy: Tuple[float, float], k: float,
            frame: Tuple[float, float]):
    """``scale`` / ``scale_x`` / ``scale_y`` then ``rotate`` (+ = clockwise) of a text clip about its pivot, on the
    full-frame layer (negative scale mirrors)."""
    import math
    from PIL import Image
    from src.gallery.visuals import units as U
    s = U.scale(clip["scale"]) if clip.get("scale") not in (None, "") else 1.0
    sx = s * (U.scale(clip["scale_x"]) if clip.get("scale_x") not in (None, "") else 1.0)
    sy = s * (U.scale(clip["scale_y"]) if clip.get("scale_y") not in (None, "") else 1.0)
    rot = float(clip.get("rotate") or 0.0)
    if not rot and sx == 1.0 and sy == 1.0:
        return img
    px, py = text_pivot(clip, box, xy, k, frame)
    a = math.radians(rot)
    c, n = math.cos(a), math.sin(a)
    A, B = c / sx, n / sx
    D, E = -n / sy, c / sy
    data = (A, B, px - (A * px + B * py), D, E, py - (D * px + E * py))
    return img.transform(img.size, Image.AFFINE, data, resample=Image.BICUBIC)


def caption_png(clip: Dict[str, Any], W: int, H: int, owner: Optional[str] = None,
                boxes: Optional[List[List[int]]] = None,
                frame: Optional[Tuple[float, float]] = None) -> Tuple[bytes, str]:
    """(caption PNG, where it moved: "" | "up" | "top"). ``boxes`` = pixel boxes of overlay visuals on screen
    during the cue; a caption that would touch one sits just above it while that keeps it in the lower
    quarter, else in the top safe area (subtitle practice: never over on-screen text)."""
    from PIL import Image
    from src.video import placement as P
    frame = frame or P.frame_for_size(W, H)
    png = text_png(clip, W, H, owner, frame)
    if (clip.get("style") or "caption") != "caption" or clip.get("y") is not None or not boxes:
        return png, ""
    with Image.open(io.BytesIO(png)) as im:
        cap = im.getchannel("A").getbbox()
    if not cap:
        return png, ""
    gap = C.VIDEO_CAPTION_GAP * H

    def hits(b: List[int], dy: float) -> bool:
        return not (cap[2] + gap <= b[0] or b[2] + gap <= cap[0] or cap[3] + dy + gap <= b[1]
                    or b[3] + gap <= cap[1] + dy)
    hit = [b for b in boxes if hits(b, 0)]
    if not hit:
        return png, ""
    h = cap[3] - cap[1]
    k = W / float(frame[0])
    centre = P.text_point(clip, frame)[1] * k
    dy = min(b[1] for b in hit) - gap - cap[3]
    where = "up"
    if cap[1] + dy < 0.75 * H or any(hits(b, dy) for b in boxes):
        dy, where = 0.08 * H - cap[1], "top"
        if any(hits(b, dy) for b in boxes):
            return png, "none"
    return text_png({**clip, "y": round((centre + dy) / k, 2)}, W, H, owner, frame), where


def _cue_split(sent: str, chars: int, min_words: int) -> List[str]:
    """One sentence -> caption cues. A sentence that fits two lines stays one cue; a longer one breaks at clause
    marks (, ; : dashes) packed up to ``chars``, a clause still too long splits into even word runs; a cue
    under ``min_words`` joins (or borrows from) its neighbour, so no phrase is left orphaned."""
    import math
    import re
    if len(sent) <= chars:
        return [sent]
    clauses = [c for c in re.split(r"(?<=[,;:])\s+|\s+(?=[\u2013\u2014-]\s)", sent) if c]
    pieces: List[str] = []
    for cl in clauses:
        if len(cl) <= chars:
            pieces.append(cl)
            continue
        ws = cl.split()
        for k in range(math.ceil(len(cl) / chars), len(ws) + 1):
            runs: List[List[str]] = [[] for _ in range(k)]
            pos = 0
            for w in ws:
                runs[min(k - 1, int((pos + len(w) / 2) * k / len(cl)))].append(w)
                pos += len(w) + 1
            runs = [r for r in runs if r]
            if all(len(" ".join(r)) <= chars for r in runs):
                break
        pieces += [" ".join(r) for r in runs]
    cues: List[str] = []
    for pc in pieces:
        if cues and len(cues[-1]) + 1 + len(pc) <= chars:
            cues[-1] += " " + pc
        else:
            cues.append(pc)
    i = 0
    while len(cues) > 1 and i < len(cues):
        ws = cues[i].split()
        if len(ws) >= min_words:
            i += 1
            continue
        j = i - 1 if i > 0 else i + 1
        if j > 0 and i + 1 < len(cues) and len(cues[i + 1]) < len(cues[j]):
            j = i + 1
        lo, hi = min(i, j), max(i, j)
        joined = cues[lo] + " " + cues[hi]
        if len(joined) <= chars + chars // 6:
            cues[lo:hi + 1] = [joined]
            i = 0
            continue
        nb = cues[j].split()
        need = min_words - len(ws)
        if j < i:
            ws, nb = nb[-need:] + ws, nb[:-need]
        else:
            ws, nb = ws + nb[:need], nb[need:]
        cues[i], cues[j] = " ".join(ws), " ".join(nb)
        i += 1
    return [c for c in cues if c]


def caption_chunks(text: str, start: float, dur: float, chars: int = C.VIDEO_CAPTION_CHARS,
                   min_words: int = C.VIDEO_CAPTION_MIN_WORDS, *, spoken: Optional[float] = None,
                   words: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Narration split into caption cues (a sentence per cue when it fits two lines, else at clause marks, see
    ``_cue_split``). Timed over the speech, not the clip: TTS word times when the engine gives them (one
    per word of the text), else in proportion to their characters over ``spoken`` (the speech's length);
    either way cut at the clip's end ``dur`` (was: spread over the clip, so cues ran ahead of a voice cut
    short and lagged behind one in a long clip)."""
    import re
    parts: List[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", " ".join(str(text).split())):
        if sent:
            parts += _cue_split(sent, chars, min_words)
    parts = [p for p in parts if p]
    if not parts:
        return []
    end = float(dur)
    spans: List[Tuple[float, float]] = []
    timed = [w for w in words or [] if isinstance(w, dict) and w.get("start") is not None]
    if timed and len(timed) == sum(len(p.split()) for p in parts):
        k = 0
        for p in parts:
            n = len(p.split())
            spans.append((float(timed[k]["start"]), float(timed[k + n - 1].get("end") or timed[k + n - 1]["start"])))
            k += n
        spans = [(a, spans[i + 1][0] if i + 1 < len(spans) else max(b, a)) for i, (a, b) in enumerate(spans)]
    else:
        talk = float(spoken) if spoken else end
        total_chars = sum(len(p) + 1 for p in parts)
        t = 0.0
        for p in parts:
            d = talk * (len(p) + 1) / total_chars
            spans.append((t, t + d))
            t += d
    out = []
    for p, (a, b) in zip(parts, spans):
        if a >= end - 0.05:
            break
        b = min(b, end)
        out.append({"text": p, "start": round(float(start) + a, 3), "dur": round(max(0.2, b - a), 3)})
    return out


# ── animation frames ──────────────────────────────────────────────────────

def _frames_from_webp(data: bytes, dest: Path, max_frames: int, fps: Optional[float] = None
                      ) -> Tuple[int, float, bool]:
    """Write RGBA PNG frames of an (animated) image; returns (frames, fps, cut short). With ``fps`` (the pass's),
    frames are written at that rate from each stored frame's own duration (a frame shown 160 ms fills 160
    ms; was: one average rate, so uneven timings were flattened); ``cut short`` = frames past ``max_frames``
    were left out."""
    from PIL import Image, ImageSequence
    Image.MAX_IMAGE_PIXELS = C.IMAGE_WORKER_MAX_PIXELS
    dest.mkdir(parents=True, exist_ok=True)
    n, stored, total_ms, cut = 0, 0, 0, False
    with Image.open(io.BytesIO(data)) as im:
        for frame in ImageSequence.Iterator(im):
            frame.load()
            ms = int(frame.info.get("duration") or 100)
            if fps:
                want = int(round((total_ms + ms) * float(fps) / 1000.0)) - n
            else:
                want = 1
            total_ms += ms
            stored += 1
            if want <= 0:
                continue
            if n + want > max_frames:
                want, cut = max_frames - n, True
            if want <= 0:
                break
            rgba = frame.convert("RGBA")
            rgba.save(dest / f"{n + 1:05d}.png", compress_level=1)
            for k in range(2, want + 1):
                try:
                    os.link(dest / f"{n + 1:05d}.png", dest / f"{n + k:05d}.png")
                except OSError:
                    shutil.copyfile(dest / f"{n + 1:05d}.png", dest / f"{n + k:05d}.png")
            n += want
            if cut:
                break
    if fps:
        return n, float(fps), cut
    rate = (n * 1000.0 / total_ms) if total_ms else 10.0
    return n, max(1.0, min(60.0, rate)), cut


def gallery_scene(owner: Optional[str], src: str) -> Optional[Dict[str, Any]]:
    """Scene spec of a Gallery SVG visual (``gallery:<id>`` with its visual spec beside it; no pixels drawn), else
    None."""
    s = str(src or "").strip()
    if not s.startswith("gallery:"):
        return None
    row = _gallery_row(owner, s[len("gallery:"):])
    if row is None or not str(row.vault_path or "").lower().endswith(".svg"):
        return None
    from src.vault import gallery as vg
    spec = vg.read_spec(row)
    if not isinstance(spec, dict) or not spec.get("template"):
        return None
    from src.gallery.visual_sources import prepare
    from src.gallery.visuals import VisualError, scene_spec
    fields = dict(spec.get("fields") or {})
    fields.setdefault("theme", spec.get("theme") or "dark")
    fields.setdefault("style", spec.get("style") or "classic")
    try:
        fields, _stored, _note = prepare(spec["template"], fields, owner=owner)
        return scene_spec(spec["template"], fields)
    except (ValueError, VisualError) as exc:
        raise SourceError(f"src {s!r}: the visual's spec does not render: {exc}")


def _inline_scene(owner: Optional[str], clip: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Scene spec of an animation clip's inline ``visual`` (None: a still / non-engine visual)."""
    from src.gallery.visual_sources import prepare
    from src.gallery.visuals import VisualError, scene_spec
    from src.tools.impl.visual_tools import clip_visual_args
    from src.tools.impl.visuals import build_request
    vis = clip_visual_args(clip["visual"])
    if clip.get("_fit") and vis.get("recipe") and vis.get("duration") is None:
        vis["duration"] = clip["_fit"]
    try:
        kind, fields = build_request(vis)
        fields, _stored, _note = prepare(kind, fields, owner=owner)
        return scene_spec(kind, fields)
    except (ValueError, VisualError) as exc:
        raise VideoError(f"animation clip {clip['id']}: {exc}")


def animated_seconds(path: Path) -> Optional[float]:
    """Length of an animated image file (None: a still or not an image)."""
    return _image_seconds(path)


def is_video_file(path: Path) -> bool:
    """A video container (plays through ffmpeg's video path, wherever its clip is)."""
    return Path(path).suffix.lower() in C.VISUAL_IMPORT_VIDEO_EXT


def _image_seconds(path: Path) -> Optional[float]:
    """Length of an animated image (WebP / GIF / APNG) from its frame durations; None for a still."""
    from PIL import Image, ImageSequence
    try:
        with Image.open(path) as im:
            if int(getattr(im, "n_frames", 1) or 1) < 2:
                return None
            total = 0
            for f in ImageSequence.Iterator(im):
                f.load()
                total += int(f.info.get("duration") or 100)
    except Exception:
        return None
    return total / 1000.0 if total else None


def anim_probes(scope, spec: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Known lengths of the animation clips, as spec.place probes: Gallery SVG visuals and inline visuals from
    their scene spec (``anim:<clip id>``), other animated images from their frames (by src). A still gives
    no duration (place runs an overlay still to the picture's end)."""
    from src.gallery.visuals import lipsync as LS
    ids = {str(c["id"]): {"visemes": [], "start": 0.0, "end": 0.0, "how": "save"} for tr in spec.get("tracks", [])
           if tr.get("kind") == "audio" for c in tr.get("clips", []) if c.get("id") and c.get("narration")}
    token = LS.NARRATION.set(ids) if LS.NARRATION.get() is None else None
    try:
        return _anim_probes(scope, spec)
    finally:
        if token is not None:
            LS.NARRATION.reset(token)


def _anim_probes(scope, spec: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    owner = getattr(scope, "owner", None)
    out: Dict[str, Dict[str, Any]] = {}
    for tr in spec.get("tracks", []):
        if tr["kind"] != "animation":
            continue
        for c in tr["clips"]:
            if c.get("visual"):
                sc = _inline_scene(owner, c)
                out["anim:" + c["id"]] = {"duration": float(sc["duration"]) if sc and sc.get("duration") else None}
            elif c.get("src") and c["src"] not in out:
                sc = gallery_scene(owner, c["src"])
                if sc is not None:
                    out[c["src"]] = {"duration": float(sc.get("duration") or 0) or None, "scene": True}
                else:
                    real = resolve(scope, c["src"])
                    out[c["src"]] = {"duration": None, "video": True} if is_video_file(real) else \
                        {"duration": _image_seconds(real)}
    return out


def animation_frames(scope, clip: Dict[str, Any], dest: Path,
                     lipsync_lines: Optional[Dict[str, Dict[str, Any]]] = None,
                     size: Optional[Tuple[int, int]] = None, fps: Optional[float] = None,
                     cancel: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Stage an animation clip as PNG frames. A visual-tool request that renders through the scene engine (scene,
    recipe, Mermaid or a template with animate) -> transparent RGBA frames (scene.render_rgba_frames);
    anything else (frames / python output, svg, a Gallery file, image-model output) is decoded as it is.
    ``lipsync_lines`` : narration line id -> visemes in this clip's time (``lipsync_lines``). ``size`` /
    ``fps`` : the render pass's; engine visuals (inline or a Gallery SVG) are drawn at that size and rate as
    lossless PNG (was: the SVG's own 1280x720 / 15 fps as lossy WebP, then upscaled). ``cancel()`` true
    stops engine drawing between frames."""
    from src.gallery.visuals import lipsync as LS
    token = LS.NARRATION.set(lipsync_lines or {})
    try:
        return _animation_frames(scope, clip, dest, size, fps, cancel)
    finally:
        LS.NARRATION.reset(token)


def _animation_frames(scope, clip: Dict[str, Any], dest: Path, size=None, fps=None, cancel=None) -> Dict[str, Any]:
    owner = getattr(scope, "owner", None)
    if clip.get("visual"):
        from src.gallery.visual_sources import prepare
        from src.gallery.visuals import render
        from src.tools.impl.visual_tools import clip_visual_args
        from src.tools.impl.visuals import build_request
        spec = _inline_scene(owner, clip)
        if spec is not None:
            return scene_frames(_overlay_scene(spec, clip), dest, size, fps, cancel, clip=clip["id"])
        try:
            kind, fields = build_request(clip_visual_args(clip["visual"]))
            fields, _stored, _note = prepare(kind, fields, owner=owner)
            vis = render(kind, fields, fmt="webp")
        except ValueError as exc:
            raise VideoError(f"animation clip {clip['id']}: {exc}")
        data = vis.raster or vis.png
    else:
        spec = gallery_scene(owner, clip["src"])
        if spec is not None:
            return scene_frames(_overlay_scene(spec, clip), dest, size, fps, cancel, clip=clip["id"])
        data = resolve(scope, clip["src"]).read_bytes()
    return image_frames(data, dest, clip["id"], fps)


def image_frames(data: bytes, dest: Path, cid: str, fps: Optional[float] = None) -> Dict[str, Any]:
    """Frames of an animated image at the pass's rate (any track)."""
    n, rate, cut = _frames_from_webp(data, dest, C.VIDEO_ANIM_MAX_FRAMES, fps)
    if not n:
        raise VideoError(f"clip {cid}: no frames")
    out = {"pattern": f"{dest.parent.name}/{dest.name}/%05d.png", "fps": rate, "frames": n}
    if cut:
        out["note"] = (f"clip {cid}: only its first {C.VIDEO_ANIM_MAX_FRAMES} frames "
                       f"({C.VIDEO_ANIM_MAX_FRAMES / rate:.1f} s) play; the last one holds after that")
    return out


def _overlay_scene(spec: Dict[str, Any], clip: Dict[str, Any]) -> Dict[str, Any]:
    """An overlay clip (inline visual over picture on a lower track) shows that picture through its background
    colour (a picture background stays: it is drawn as an element)."""
    bg = spec.get("background", spec.get("bg"))
    if clip.get("_overlay") and (bg is None or isinstance(bg, str)):
        return {**{k: v for k, v in spec.items() if k != "bg"}, "background": "none"}
    return spec


def frame_renderer() -> str:
    """Who draws engine animation clips (VIDEO_FRAME_RENDERER_ENV): browser (default) | engine."""
    v = os.environ.get(C.VIDEO_FRAME_RENDERER_ENV, "").strip().lower()
    return v if v in C.VIDEO_FRAME_RENDERERS else C.VIDEO_FRAME_RENDERER_DEFAULT


class _NoBrowser(Exception):
    """The browser could not draw this clip; the message says why (the job note)."""


def scene_frames(spec: Dict[str, Any], dest: Path, size=None, fps=None, cancel=None, *,
                 clip: str = "") -> Dict[str, Any]:
    """Frames of an engine scene. Browser (default): the Gallery's animated SVG of the scene, drawn by
    WebExplorer's Chromium at the pass's size and rate (``_browser_frames``); when that cannot run the
    built-in engine draws it and the result's ``note`` says so (never silent).
    VIDEO_FRAME_RENDERER_ENV=engine: the engine only."""
    if frame_renderer() != "browser":
        return _engine_frames(spec, dest, size, fps, cancel)
    try:
        return _browser_frames(spec, dest, size, fps, cancel)
    except _NoBrowser as exc:
        if cancel is not None and cancel():
            from src.gallery.visuals.schema import VisualError
            raise VisualError("render cancelled")
        shutil.rmtree(dest, ignore_errors=True)
        res = _engine_frames(spec, dest, size, fps, cancel)
        import logging
        logging.getLogger(__name__).info("animation clip %s drawn by the engine: %s", clip or dest.name, exc)
        who = f"animation clip {clip}" if clip else "an animation clip"
        res["note"] = f"{who} drawn by the built-in engine: {exc}"
        return res


def _browser_frames(spec: Dict[str, Any], dest: Path, size=None, fps=None, cancel=None) -> Dict[str, Any]:
    """The scene's animated SVG (vector.to_svg: the file the Gallery plays, with this clip's overlay background and
    lipsync) drawn by WebExplorer's Chromium: frame k at k / fps, at the size the engine would draw
    (``size`` box, aspect kept), same contract as ``_engine_frames``. _NoBrowser with the reason when the
    scene is not all vector or WebExplorer cannot draw it."""
    from src.gallery.visuals import vector as V
    from src.gallery.visuals.schema import VisualError
    from src.search import webexplorer_client as wx
    spec = dict(spec)
    if spec.get("_images"):
        raise _NoBrowser("the scene has pictures, which only the engine draws")
    theme, style = spec.get("_theme"), spec.get("_style")
    svg_spec = spec
    if spec.get("background") in (None, ""):
        svg_spec = {**{k: v for k, v in spec.items() if k != "bg"}, "background": "none"}
    try:
        vec = V.to_svg(svg_spec)
    except V.NotVector as exc:
        raise _NoBrowser(f"the scene has parts only the engine draws ({exc})")
    except (VisualError, ValueError) as exc:
        raise _NoBrowser(f"the scene's SVG could not be written ({exc})")
    d = vec.d or {}
    W, H = float(d.get("width") or vec.width), float(d.get("height") or vec.height)
    k = min(size[0] / W, size[1] / H) if size else 1.0
    w, h = max(1, int(round(W * k))), max(1, int(round(H * k)))
    animated = int(d.get("frames") or vec.frames or 1) > 1
    rate = float(fps or d.get("fps") or vec.fps or 25)
    if animated:
        count = max(2, int(round(float(d.get("duration") or vec.duration_ms / 1000.0) * rate)))
    else:
        count = 1
    shutil.rmtree(dest, ignore_errors=True)
    try:
        n = wx.capture_frames(vec.data, dest, width=w, height=h, fps=rate, frames=count,
                              transparent=bool(d.get("transparent")), cancel=cancel)
    except wx.FramesUnavailable as exc:
        raise _NoBrowser(f"the browser renderer was unavailable ({exc})")
    scene_size = [float(spec.get("width") or C.VISUAL_FRAME_DEFAULT[0]),
                  float(spec.get("height") or C.VISUAL_FRAME_DEFAULT[1])]
    return {"pattern": f"{dest.parent.name}/{dest.name}/%05d.png", "fps": rate if animated else float(d.get("fps") or 25),
            "frames": n, "scene_size": scene_size, "fill": scene_fill(spec, theme, style), "drawn_by": "browser",
            **frames_extent(dest, n)}


def _engine_frames(spec: Dict[str, Any], dest: Path, size=None, fps=None, cancel=None) -> Dict[str, Any]:
    """Transparent RGBA PNG frames of a scene spec. ``fill`` = the scene's own solid background (#rrggbb; None for
    background none / transparent): the engine draws video frames on a clear canvas, so the graph lays them
    on that colour unless the clip is an overlay."""
    from src.gallery.visuals import scene as scene_mod
    spec = dict(spec)
    theme, style = spec.pop("_theme", None), spec.pop("_style", None)
    dest.mkdir(parents=True, exist_ok=True)
    from src.gallery.visuals import defaults as DF
    token = DF.CURRENT.set(spec.get("_defaults")) if isinstance(spec.get("_defaults"), DF.Defaults) else None
    try:
        res = scene_mod.render_rgba_frames(spec, str(dest), theme=theme, style=style or "classic", size=size, fps=fps,
                                           cancel=cancel)
    finally:
        if token is not None:
            DF.CURRENT.reset(token)
    if not res.get("frames"):
        raise VideoError("animation clip: no frames")
    scene_size = [float(spec.get("width") or C.VISUAL_FRAME_DEFAULT[0]),
                  float(spec.get("height") or C.VISUAL_FRAME_DEFAULT[1])]
    return {"pattern": f"{dest.parent.name}/{dest.name}/%05d.png", "fps": float(res.get("fps") or 25),
            "frames": int(res["frames"]), "scene_size": scene_size, "fill": scene_fill(spec, theme, style),
            "drawn_by": "engine", **frames_extent(dest, int(res["frames"]))}


def scene_fill(spec: Dict[str, Any], theme=None, style=None) -> Optional[str]:
    """The scene's solid background as #rrggbb, None when it is transparent or not a plain colour (a picture
    background is drawn as an element and stays in the frames)."""
    from src.gallery.visuals import scene as scene_mod
    try:
        d, dflt = scene_mod._with_defaults(spec, None)
        if d.get("transparent"):
            return None
        pal = scene_mod._palette(None, theme or dflt.theme, style or "classic")
        col = scene_mod.resolve_colour(pal, d.get("background")) or pal.bg
    except Exception:  # noqa: BLE001
        return None
    col = str(col or "").strip()
    return col.lower() if len(col) == 7 and col.startswith("#") else None


def subject_boxes(scope, clip: Dict[str, Any], t0: float, t1: float,
                  size: Optional[List[float]] = None) -> List[List[float]]:
    """Only the cast is drawn (scenery left out), small and at a few frames a second, so the camera and every pose
    count."""
    import shutil
    import tempfile
    from PIL import Image
    owner = getattr(scope, "owner", None)
    try:
        spec = _inline_scene(owner, clip) if clip.get("visual") else gallery_scene(owner, clip.get("src"))
    except (VideoError, SourceError):
        return []
    cast = [c for c in ((spec or {}).get("_cast") or []) if isinstance(c, str)]
    if not spec or not cast:
        return []
    keep = tuple(f"{c}-" for c in cast)
    els = [e if isinstance(e, dict) and str(e.get("id") or "").startswith(keep) else
           {**e, "opacity": 0, "animate": {k: x for k, x in (e.get("animate") or {}).items() if k != "opacity"}}
           for e in spec.get("elements") or [] if isinstance(e, dict)]
    if not any(str(e.get("id") or "").startswith(keep) for e in els):
        return []
    sub = {**spec, "elements": els, "background": "none"}
    W, H = float(spec.get("width") or 1920), float(spec.get("height") or 1080)
    if size is not None:
        size[:] = [W, H]
    d = Path(tempfile.mkdtemp(prefix="outis-subjects-"))
    out: List[List[float]] = []
    try:
        from src.gallery.visuals import scene as scene_mod
        theme, style = sub.pop("_theme", None), sub.pop("_style", None)
        fps = float(C.VIDEO_SUBJECT_FPS)
        res = scene_mod.render_rgba_frames(sub, str(d), theme=theme, style=style or "classic",
                                           size=(C.VIDEO_SUBJECT_WIDTH, round(C.VIDEO_SUBJECT_WIDTH * H / W)), fps=fps)
        for k in range(int(res.get("frames") or 0)):
            t = k / fps
            if t < t0 - 1e-6 or t > t1 + 1e-6:
                continue
            with Image.open(d / f"{k + 1:05d}.png") as im:
                a = im.getchannel("A").point(lambda a: 255 if a > 16 else 0)
                n = int(C.VIDEO_SUBJECT_BANDS)
                for i in range(n):
                    bx0, bx1 = round(i * im.width / n), round((i + 1) * im.width / n)
                    b = a.crop((bx0, 0, bx1, im.height)).getbbox()
                    if b:
                        out.append([round((bx0 + b[0]) / im.width, 4), round(b[1] / im.height, 4),
                                    round((bx0 + b[2]) / im.width, 4), round(b[3] / im.height, 4)])
    except Exception:  # noqa: BLE001
        return []
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return out


def frames_extent(dest: Path, n: int, samples: int = 9) -> Dict[str, Any]:
    from PIL import Image
    box, clear = None, False
    picks = sorted({int(round(k * (n - 1) / max(1, samples - 1))) for k in range(samples)}) if n else []
    for k in picks:
        try:
            with Image.open(dest / f"{k + 1:05d}.png") as im:
                if im.mode in ("RGB", "L", "P") and "transparency" not in im.info:
                    b = (0, 0, im.width, im.height)
                elif im.mode != "RGBA":
                    return {"ends_clear": False, "box": None}
                else:
                    a = im.getchannel("A").point(lambda v: 255 if v > 16 else 0)
                    b = a.getbbox()
        except OSError:
            continue
        if k == picks[-1]:
            clear = b is None
        if b:
            box = list(b) if box is None else [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])]
    return {"ends_clear": clear, "box": box}


# ── narration ─────────────────────────────────────────────────────────────

def narration_audio(clip: Dict[str, Any]) -> Tuple[bytes, str]:
    """(audio bytes, extension) from the server text-to-speech; VideoError when it is off."""
    from src.speech.tts.service import get_tts_service
    svc = get_tts_service()
    if not svc.available:
        raise VideoError(f"audio clip {clip['id']}: narration needs server text to speech "
                         "(Settings > Voice > Text to speech, a server engine).")
    data = svc.synthesize(clip["narration"], voice=clip.get("voice_name") or None)
    if not data:
        raise VideoError(f"audio clip {clip['id']}: text to speech made no audio")
    ext = "wav" if data[:4] == b"RIFF" else "mp3"
    return data, ext


def uses_lipsync(spec: Dict[str, Any]) -> bool:
    """An animation clip's visual lip-syncs (cheap scan for a ``lipsync`` key)."""
    def has(v: Any) -> bool:
        if isinstance(v, dict):
            return "lipsync" in v or any(has(x) for x in v.values())
        if isinstance(v, list):
            return any(has(x) for x in v)
        return False
    return any(tr.get("kind") == "animation" and has([c.get("visual") for c in tr.get("clips") or []])
               for tr in spec.get("tracks") or [])


def narration_lipsync(clip: Dict[str, Any], data: bytes, secs: Optional[float]) -> Dict[str, Any]:
    """Viseme keys (line time, from 0) for one narration clip: TTS word times when the engine gives them (Kokoro),
    else the text aligned to the audio's voiced stretches."""
    from src.gallery.visuals import lipsync as LS
    words = None
    try:
        from src.speech.tts.service import get_tts_service
        svc = get_tts_service()
        if svc.available:
            res = svc.synthesize_timed(clip["narration"], voice=clip.get("voice_name") or None)
            words = (res or {}).get("words")
    except Exception:
        words = None
    tr = LS.track({"text": clip["narration"], "audio": data, "words": words, "duration": secs,
                   "how": "tts" if words else None})
    return {"visemes": tr["visemes"], "how": tr["how"], "end": tr["end"]}


def lipsync_lines(placed: Dict[str, Any], lines: Dict[str, Dict[str, Any]], anim: Dict[str, Any]
                  ) -> Dict[str, Dict[str, Any]]:
    """Narration lines shifted into an animation clip's own time (its start = 0)."""
    out: Dict[str, Dict[str, Any]] = {}
    a0 = float(anim.get("start") or 0.0)
    for tr in placed.get("tracks") or []:
        for c in tr.get("clips") or []:
            hit = lines.get(c.get("id"))
            if tr.get("kind") != "audio" or hit is None:
                continue
            off = float(c.get("start") or 0.0) - a0
            keys = [[round(float(t) + off, 3), v] for t, v in hit["visemes"]]
            early = [k for k in keys if k[0] < 0]
            keys = ([[0.0, early[-1][1]]] if early else []) + [k for k in keys if k[0] >= 0]
            out[c["id"]] = {"visemes": keys, "how": hit.get("how"), "start": off}
    return out


def narration_words(clip: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """TTS word times of a narration line ([{word, start, end}] in the line's time), None when the engine gives
    none (the cues then follow the speech's length)."""
    try:
        from src.speech.tts.service import get_tts_service
        svc = get_tts_service()
        if not svc.available:
            return None
        res = svc.synthesize_timed(clip["narration"], voice=clip.get("voice_name") or None)
        words = (res or {}).get("words")
        return words if isinstance(words, list) and words else None
    except Exception:  # noqa: BLE001
        return None


def wav_seconds(data: bytes) -> Optional[float]:
    import wave
    try:
        with wave.open(io.BytesIO(data)) as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return None


# ── Gallery output ────────────────────────────────────────────────────────

def store_video(owner: Optional[str], path: Path, *, name: str, spec: Dict[str, Any], session_id: Optional[str],
                meta: Dict[str, Any]):
    """Move a finished render into the owner's media folder, index it (origin video = the Videos album) with
    the edit list beside it as ``<file>.visual.json`` {"kind": "video", "edit_list": ...}. Returns the row."""
    import hashlib
    import uuid
    from core.database import GalleryImage, Session, SessionLocal
    from src.vault import gallery as vg
    from src.vault import store as vs
    ext = path.suffix.lower()
    size = path.stat().st_size
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    root = vs.owner_root(owner or None, create=True)
    stem = vs.safe_filename((name or "Video").strip().splitlines()[0][:60])
    sidecar = {"kind": C.VIDEO_SPEC_KIND, "edit_list": spec, **meta}
    from src.vault import album_folders
    with vs._LOCK:
        folder = vs.confine(root, album_folders.folder_for_new(owner or None, None, C.GALLERY_ORIGIN_VIDEO, False))
        folder.mkdir(parents=True, exist_ok=True)
        dest = vs._unique(folder / f"{stem}{ext}")
        n = 2
        while (root / vg._spec_rel(vs.rel_path(root, dest))).exists():
            dest = vs._unique(folder / f"{stem} {n}{ext}")
            n += 1
        try:
            os.replace(path, dest)
        except OSError:
            shutil.copyfile(path, dest)
            path.unlink(missing_ok=True)
        rel = vs.rel_path(root, dest)
        vg._write_bytes(root / vg._spec_rel(rel), json.dumps(sidecar, ensure_ascii=False, indent=1).encode("utf-8"))
    row_id = str(uuid.uuid4())
    with SessionLocal() as db:
        if session_id and db.get(Session, session_id) is None:
            session_id = None
        row = GalleryImage(
            id=row_id, filename=f"wiki-{row_id}{ext}", prompt=name or stem, caption="", model="make_video:render",
            size=f"{meta.get('width')}x{meta.get('height')}", tags="video,edit_video", ai_tags="",
            session_id=session_id, owner=owner or None, is_active=True, favorite=False, file_hash=h.hexdigest(),
            file_size=size, width=meta.get("width"), height=meta.get("height"), vault_path=rel,
            source=vg.WIKI_SOURCE, origin=C.GALLERY_ORIGIN_VIDEO, animated=False)
        db.add(row)
        db.commit()
        db.refresh(row)
        db.expunge(row)
    return row


def read_video_spec(row) -> Optional[Dict[str, Any]]:
    """The edit list kept beside a Gallery video, or None."""
    from src.vault import gallery as vg
    from src.vault import store as vs
    from src.vault.store import VaultError
    if not (getattr(row, "source", None) == vg.WIKI_SOURCE and row.vault_path):
        return None
    try:
        p = vs.confine(vs.owner_root(row.owner or None), vg._spec_rel(row.vault_path))
        if p.is_symlink() or not p.is_file():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
    except (VaultError, OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("kind") == C.VIDEO_SPEC_KIND else None
