"""visual-tool's look-back for the agent: one JPEG contact sheet of the encoded file (frames picked by time,
labelled), plus a one-line text summary of size, timing and what moves. Reads the file as saved: the encoder
merges unchanged frames, so the file holds fewer frames than were drawn."""
from __future__ import annotations

import io
import math
from typing import Any, List, Optional, Tuple


def pick_count(duration_s: float) -> int:
    """Frames on the sheet: first / middle / last; more (odd, so a middle stays) for long animations."""
    from src.constants import VISUAL_PREVIEW_LONG_SECONDS, VISUAL_PREVIEW_MAX_FRAMES
    if duration_s <= VISUAL_PREVIEW_LONG_SECONDS:
        return 3
    extra = 2 * math.ceil((duration_s - VISUAL_PREVIEW_LONG_SECONDS) / VISUAL_PREVIEW_LONG_SECONDS)
    return min(VISUAL_PREVIEW_MAX_FRAMES, 3 + extra)


def _durations(im) -> List[int]:
    out = []
    for i in range(getattr(im, "n_frames", 1)):
        im.seek(i)
        im.load()
        out.append(max(0, int(im.info.get("duration") or 0)))
    return out


def total_ms(raster: bytes) -> int:
    from PIL import Image
    with Image.open(io.BytesIO(raster)) as im:
        return sum(_durations(im))


def frame_at(raster: bytes, at_ms: int) -> Tuple[list, List[int]]:
    """([the RGBA frame showing at ``at_ms``], [its start ms]); past the end = the last frame."""
    from PIL import Image
    with Image.open(io.BytesIO(raster)) as im:
        n, at = getattr(im, "n_frames", 1), 0
        for i in range(n):
            im.seek(i)
            im.load()
            dur = max(0, int(im.info.get("duration") or 0))
            if at_ms < at + dur or i == n - 1:
                return [im.convert("RGBA")], [at]
            at += dur
    return [], []


def sample(raster: bytes, count: int, span_ms: int = 0) -> Tuple[list, List[int], int]:
    """(RGBA frames, their start ms, file frame count) for ``count`` picks evenly over ``span_ms`` (the file's own
    sum when 0); one decode pass when the total is known."""
    from PIL import Image
    with Image.open(io.BytesIO(raster)) as im:
        n = getattr(im, "n_frames", 1)
        if n <= 1 or count <= 1:
            im.seek(0)
            return [im.convert("RGBA")], [0], n
        total = span_ms if span_ms > 0 else sum(_durations(im))
        targets = [round(k * max(0, total - 1) / (count - 1)) for k in range(count)]
        frames, starts, at, t = [], [], 0, 0
        for i in range(n):
            im.seek(i)
            im.load()
            dur = max(0, int(im.info.get("duration") or 0))
            took = False
            while t < len(targets) and (targets[t] < at + dur or i == n - 1):
                if not took:
                    frames.append(im.convert("RGBA"))
                    starts.append(at)
                    took = True
                t += 1
            if t >= len(targets):
                break
            at += dur
        return frames, starts, n


def _moves(frames, out_size=None, scan=None) -> str:
    """The change box in ``out_size`` px (the saved file's), not the sampled raster's. ``scan`` = (times, small
    grey frames) of the whole clip (``scan_frames``): motion between the sheet's frames widens the box and
    gives the time window of change."""
    from PIL import ImageChops
    rgb = [f.convert("RGB") for f in frames]
    box = None
    for f in rgb[1:]:
        b = ImageChops.difference(rgb[0], f).getbbox()
        if b:
            box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    w, h = rgb[0].size
    window = None
    if scan:
        sbox, window = _scan_box(*scan)
        if sbox is not None:
            sh, sw = scan[1][0].shape[:2]
            kx, ky = w / max(1, sw), h / max(1, sh)
            sbox = (int(sbox[0] * kx), int(sbox[1] * ky), min(w, math.ceil(sbox[2] * kx)), min(h, math.ceil(sbox[3] * ky)))
            box = sbox if box is None else (min(box[0], sbox[0]), min(box[1], sbox[1]), max(box[2], sbox[2]),
                                            max(box[3], sbox[3]))
    if box is None:
        if scan:
            return "; nothing visible moves (every scanned moment is identical)"
        return "; the sampled frames are identical (nothing visible moves at those times)"
    share = (box[2] - box[0]) * (box[3] - box[1]) * 100 / max(1, w * h)
    if out_size and (out_size[0], out_size[1]) != (w, h):
        kx, ky = out_size[0] / max(1, w), out_size[1] / max(1, h)
        box = (int(box[0] * kx), int(box[1] * ky), min(out_size[0], round(box[2] * kx)),
               min(out_size[1], round(box[3] * ky)))
    out = f"; changes within x {box[0]}-{box[2]}, y {box[1]}-{box[3]} ({share:.0f}% of the frame)"
    if window is not None:
        out += f", {secs(int(round(window[0] * 1000)))}-{secs(int(round(window[1] * 1000)))}"
    if ImageChops.difference(rgb[0], rgb[-1]).getbbox() is None:
        out += "; last frame = first (loops cleanly)"
    return out


# ── change scan: the whole clip, small, shared with inspect_media's default look ───

def flat_grey(im):
    """RGBA on mid grey -> L (transparent areas compare equal)."""
    from PIL import Image
    rgba = im.convert("RGBA")
    base = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
    return Image.alpha_composite(base, rgba).convert("L")


def scan_times(duration_s: float, frames: int, lo: float = 0.0, hi: Optional[float] = None) -> List[float]:
    """Moments to scan in [lo, hi]: every drawn frame up to VISUAL_SUMMARY_SCAN_MAX, at least
    VISUAL_LOOK_SCAN_FRAMES."""
    from src.constants import VISUAL_LOOK_SCAN_FRAMES, VISUAL_SUMMARY_SCAN_MAX
    end = max(0.0, duration_s - 0.001)
    hi = end if hi is None else max(0.0, min(hi, end))
    lo = max(0.0, min(lo, hi))
    n = max(VISUAL_LOOK_SCAN_FRAMES, min(VISUAL_SUMMARY_SCAN_MAX, int(frames or 0)))
    if hi <= lo:
        return [lo]
    return [round(lo + k * (hi - lo) / (n - 1), 3) for k in range(n)]


def scan_frames(data: bytes, fmt: str, times: List[float], inner=None) -> list:
    """Small greyscale arrays (VISUAL_LOOK_SCAN_WIDTH wide) of the delivered file at ``times``: an SVG frozen at
    each time and drawn by rsvg; a raster (or ``inner`` = the (raster, fmt) inside an SVG) in one decode pass."""
    import numpy as np
    from PIL import Image
    from src.constants import VISUAL_LOOK_SCAN_WIDTH
    fmt = str(fmt or "").lower().lstrip(".")
    if fmt == "svg" and inner is None:
        from src.gallery.visuals import svgfreeze as F
        inner = F.raster_inside(data)
        if inner is None:
            from src.gallery.visuals import svgraw
            fz = F.Frozen(data)
            out = []
            for t in times:
                png = svgraw.rasterise(fz.at(float(t)), width=VISUAL_LOOK_SCAN_WIDTH)
                with Image.open(io.BytesIO(png)) as im:
                    out.append(np.asarray(flat_grey(im)))
            return out
    raster = inner[0] if inner is not None else data
    want = sorted(range(len(times)), key=lambda i: times[i])
    out: List[Any] = [None] * len(times)
    with Image.open(io.BytesIO(raster)) as im:
        n, at, w = getattr(im, "n_frames", 1), 0, 0
        for i in range(n):
            im.seek(i)
            im.load()
            dur = max(0, int(im.info.get("duration") or 0))
            small = None
            while w < len(want) and (times[want[w]] * 1000 < at + dur or i == n - 1):
                if small is None:
                    fr = im.convert("RGBA")
                    fr.thumbnail((VISUAL_LOOK_SCAN_WIDTH, VISUAL_LOOK_SCAN_WIDTH))
                    small = np.asarray(flat_grey(fr))
                out[want[w]] = small
                w += 1
            if w >= len(want):
                break
            at += dur
    return out


def _scan_box(times: List[float], frames: list) -> Tuple[Optional[Tuple[int, int, int, int]], Optional[tuple]]:
    """(box in scan px of every change between consecutive scanned moments, (first, last) time of change)."""
    import numpy as np
    from src.constants import VISUAL_SCAN_CHANGE_LEVEL
    box, first, last = None, None, None
    for i in range(1, len(frames)):
        a, b = frames[i - 1], frames[i]
        if a is None or b is None or a is b:
            continue
        diff = np.abs(b.astype(np.int16) - a.astype(np.int16)) > VISUAL_SCAN_CHANGE_LEVEL
        if not diff.any():
            continue
        ys, xs = np.nonzero(diff)
        b_ = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        box = b_ if box is None else (min(box[0], b_[0]), min(box[1], b_[1]), max(box[2], b_[2]), max(box[3], b_[3]))
        first = times[i - 1] if first is None else first
        last = times[i]
    return box, ((first, last) if first is not None else None)


def change_picks(times: list, frames: list, count: int) -> tuple:
    """``count`` of the scanned ``times`` where the picture changes: the first, the last, and the rest at even
    steps of accumulated change (frames = small greyscale arrays). Returns (picks, (first, last) time of
    change, or None when nothing moves)."""
    import numpy as np
    if len(times) <= count:
        return list(times), None
    steps = [float(np.abs(b.astype(np.float32) - a.astype(np.float32)).mean()) for a, b in zip(frames, frames[1:])]
    total = sum(steps)
    if total <= 1e-3 * len(steps):
        return [times[round(k * (len(times) - 1) / (count - 1))] for k in range(count)], None
    moving = [i for i, d in enumerate(steps) if d > total / len(steps) * 0.05]
    window = (times[moving[0]], times[moving[-1] + 1]) if moving else None
    cum = [0.0]
    for d in steps:
        cum.append(cum[-1] + d)
    picks = {0, len(times) - 1}
    for k in range(1, count - 1):
        target = total * k / (count - 1)
        i = min(range(len(cum)), key=lambda j: abs(cum[j] - target))
        while i in picks and i + 1 < len(times) - 1:
            i += 1
        picks.add(i)
    return [times[i] for i in sorted(picks)][:count], window


def clip_scan(data: bytes, fmt: str, duration_s: float, frames: int):
    """(times, small grey frames) over the whole saved clip, or None when it cannot be scanned here."""
    try:
        times = scan_times(duration_s, frames)
        got = scan_frames(data, fmt, times)
        return (times, got) if got and all(g is not None for g in got) else None
    except Exception:  # noqa: BLE001
        return None


def secs(ms: int) -> str:
    return f"{ms / 1000:.1f}".rstrip("0").rstrip(".") + "s"


def contact_sheet(frames, starts, labelled: bool, labels=None) -> bytes:
    """``labels`` = a text per tile (time + what it shows) instead of the time alone."""
    from PIL import Image, ImageDraw, ImageFont
    from src.constants import VISUAL_PREVIEW_JPEG_QUALITY, VISUAL_PREVIEW_SHEET_WIDTH
    n = len(frames)
    rows = math.ceil(n / 4)
    cols = math.ceil(n / rows)
    rows = math.ceil(n / cols)
    gap = 8
    w, h = frames[0].size
    width = VISUAL_PREVIEW_SHEET_WIDTH * max(3, cols) / 3  # tiles never smaller than a 3-up row's
    k = min(1.0, (width - gap * (cols - 1)) / (w * cols))
    tw, th = max(1, int(w * k)), max(1, int(h * k))
    sheet = Image.new("RGB", (tw * cols + gap * (cols - 1), th * rows + gap * (rows - 1)), (40, 40, 40))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=14)
    except TypeError:
        font = ImageFont.load_default()
    for i, (f, ms) in enumerate(zip(frames, starts)):
        bg = Image.new("RGBA", f.size, (24, 24, 24, 255))
        bg.alpha_composite(f)
        x, y = (i % cols) * (tw + gap), (i // cols) * (th + gap)
        sheet.paste(bg.convert("RGB").resize((tw, th), Image.LANCZOS), (x, y))
        if labelled:
            label = labels[i] if labels and i < len(labels) and labels[i] else secs(ms)
            box = draw.textbbox((x + 4, y + 4), label, font=font)
            draw.rectangle((box[0] - 3, box[1] - 2, box[2] + 3, box[3] + 2), fill=(0, 0, 0))
            draw.text((x + 4, y + 4), label, fill=(255, 255, 255), font=font)
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=VISUAL_PREVIEW_JPEG_QUALITY)
    return buf.getvalue()


def summary_line(visual, frames, camera: bool = False) -> str:
    """"Summary: WxH FMT, n frame(s), s, fps" + what changes between ``frames`` (the saved file's); with a moving
    camera the change box is the whole frame, so it is left out."""
    n = max(1, int(visual.frames or 1))
    ms = int(visual.duration_ms or 0)
    what = f"Summary: {visual.width}x{visual.height} {str(visual.fmt or '').upper()}".rstrip() + f", {n} frame(s)"
    if n > 1 and ms:
        what += f", {ms / 1000:g}s, {n * 1000 / max(1, ms):.0f} fps"
    if n > 1 and len(frames) > 1 and not camera:
        sized = [f.resize((visual.width, visual.height)) if f.size != (visual.width, visual.height) else f
                 for f in frames]
        scan = clip_scan(visual.raster, visual.fmt, ms / 1000, n) if ms else None
        what += _moves(sized, (visual.width, visual.height), scan)
    return what + "."


def preview_of(visual, delivered=None, camera: bool = False) -> Tuple[bytes, str, str]:
    """(JPEG contact sheet, text summary line, what the sheet shows) for a rendered visual.
    ``delivered`` = the saved visual when the sheet samples another raster (SVG -> draft WebP, scaled stills):
    the summary reports the saved file's size / frames / fps and marks the sampled raster as "checked at"."""
    out = delivered if delivered is not None else visual
    drawn = max(1, int(visual.frames or 1))
    dur_ms = int(visual.duration_ms or 0)
    frames, starts, _n = sample(visual.raster, pick_count(dur_ms / 1000) if drawn > 1 else 1, dur_ms)
    w, h = frames[0].size
    ow, oh = int(getattr(out, "width", 0) or w), int(getattr(out, "height", 0) or h)
    n_out = max(1, int(out.frames or 1))
    out_ms = int(out.duration_ms or 0) or dur_ms
    what = f"Summary: {ow}x{oh} {str(getattr(out, 'fmt', '') or '').upper()}".rstrip() + f", {n_out} frame(s)"
    if n_out > 1:
        what += f", {out_ms / 1000:g}s, {n_out * 1000 / max(1, out_ms):.0f} fps"
    if w < ow or h < oh or drawn != n_out:
        what += f" (checked at {w}x{h}" + (f", {drawn} frames" if drawn > 1 and drawn != n_out else "") + ")"
    elif (w > ow or h > oh) and out is visual and str(getattr(out, "fmt", "")) != "svg":
        what += f" (file {w}x{h} px, {w / max(1, ow):.3g}x)"
    if drawn > 1 and not camera:
        scan = clip_scan(visual.raster, "webp", dur_ms / 1000, drawn) if dur_ms else None
        what += _moves(frames, (ow, oh), scan) if len(frames) > 1 else "; every frame is identical (nothing visible moves)"
    what += "."
    animated = len(frames) > 1
    at = ", ".join(secs(s) for s in starts)
    if not animated:
        shows = "the image."
    elif len(frames) == 3:
        shows = f"first, middle and last frames at {at}, left to right (time in each corner)."
    else:
        shows = (f"{len(frames)} frames at {at}, "
                 + ("left to right, top to bottom" if len(frames) > 4 else "left to right") + " (time in each corner).")
    return contact_sheet(frames, starts, animated), what, shows


# ── the delivered file at chosen times ────────────────────────────────────

class NoLook(Exception):
    """The delivered file cannot be drawn here (message = why and what to do instead)."""


def delivered_frames(data: bytes, fmt: str, times_s) -> Tuple[list, str]:
    """(full-size RGBA frames of the SAVED file at each time, what drew them). SVG: the file's own animation
    frozen at each time (svgfreeze) and drawn by rsvg with the file's embedded fonts; an SVG carrying a WebP /
    PNG: that picture's frames; WebP / PNG / GIF: the stored frame showing at that time. NoLook when it cannot be
    drawn here."""
    from PIL import Image
    fmt = str(fmt or "").lower().lstrip(".")
    drawn = f"the saved {fmt.upper()} file"
    if fmt == "svg":
        from src.gallery.visuals import svgfreeze as F
        inner = F.raster_inside(data)
        if inner is not None:
            data, fmt = inner
            drawn = f"the {fmt.upper()} inside the saved SVG file"
        else:
            from src.gallery.visuals import svgraw
            if not svgraw.available():
                raise NoLook("no SVG rasteriser (rsvg-convert) on this server")
            frozen = F.Frozen(data)
            out = []
            for t in times_s:
                png = svgraw.rasterise(frozen.at(float(t)))
                with Image.open(io.BytesIO(png)) as im:
                    out.append(im.convert("RGBA"))
            return out, frozen_how(frozen)
    out = []
    for t in times_s:
        got, _starts = frame_at(data, int(round(float(t) * 1000)))
        if got:
            out.append(got[0])
    if not out:
        raise NoLook("the file has no frames")
    return out, drawn


def frozen_how(frozen) -> str:
    """What drew a frozen SVG look, naming what is not exact."""
    how = "the SVG file, its animation evaluated at each time and drawn by rsvg with its own fonts"
    if not frozen.outis:
        how += " (a file Outis did not write: its CSS and SMIL read by Outis's evaluator)"
    if frozen.inexact:
        how += "; not exact: " + "; ".join(frozen.inexact[:6]) + (
            f"; {len(frozen.inexact) - 6} more" if len(frozen.inexact) > 6 else "")
    return how


def closeup_sheet(frames_by_t, crops) -> Optional[bytes]:
    """JPEG of crops (``[{"t", "box", "label"}]``, box in the frame's px) cut from the full-size frames, each
    scaled to VISUAL_CLOSEUP_TILE_PX high, three to a row, labelled."""
    from PIL import Image, ImageDraw, ImageFont
    from src.constants import VISUAL_CLOSEUP_TILE_PX, VISUAL_PREVIEW_JPEG_QUALITY, VISUAL_PREVIEW_SHEET_WIDTH
    tiles = []
    for c in crops:
        f = frames_by_t.get(round(float(c["t"]), 3))
        if f is None:
            continue
        x0, y0, x1, y1 = [int(round(v)) for v in c["box"]]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(f.size[0], max(x0 + 2, x1)), min(f.size[1], max(y0 + 2, y1))
        crop = f.crop((x0, y0, x1, y1))
        k = VISUAL_CLOSEUP_TILE_PX / max(1, crop.size[1])
        w = max(1, min(int(VISUAL_PREVIEW_SHEET_WIDTH / 1.5), int(crop.size[0] * k)))
        bg = Image.new("RGBA", crop.size, (24, 24, 24, 255))
        bg.alpha_composite(crop)
        tiles.append((bg.convert("RGB").resize((w, VISUAL_CLOSEUP_TILE_PX), Image.LANCZOS),
                      f"{c.get('label') or ''} {secs(int(round(float(c['t']) * 1000)))}".strip()))
    if not tiles:
        return None
    gap, per = 8, 3
    rows = [tiles[i:i + per] for i in range(0, len(tiles), per)]
    width = max(sum(t[0].size[0] for t in r) + gap * (len(r) - 1) for r in rows)
    height = len(rows) * VISUAL_CLOSEUP_TILE_PX + gap * (len(rows) - 1)
    sheet = Image.new("RGB", (width, height), (40, 40, 40))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=14)
    except TypeError:
        font = ImageFont.load_default()
    for ri, r in enumerate(rows):
        x = 0
        y = ri * (VISUAL_CLOSEUP_TILE_PX + gap)
        for im, label in r:
            sheet.paste(im, (x, y))
            box = draw.textbbox((x + 4, y + 4), label, font=font)
            draw.rectangle((box[0] - 3, box[1] - 2, box[2] + 3, box[3] + 2), fill=(0, 0, 0))
            draw.text((x + 4, y + 4), label, fill=(255, 255, 255), font=font)
            x += im.size[0] + gap
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=VISUAL_PREVIEW_JPEG_QUALITY)
    return buf.getvalue()


def delivered_look(data: bytes, fmt: str, picks, crops=()) -> dict:
    """Frames of the delivered file at ``picks`` ([{"t", "label"}]) as one labelled sheet, plus a close-up sheet of
    ``crops`` ([{"t", "box", "label"}]): {"frames", "sheet", "closeups", "drawn_from"}. NoLook as delivered_frames."""
    picks = list(picks or [{"t": 0.0, "label": ""}])
    crops = list(crops or [])
    want = sorted({round(float(p["t"]), 3) for p in picks} | {round(float(c["t"]), 3) for c in crops})
    frames, drawn = delivered_frames(data, fmt, want)
    by_t = dict(zip(want, frames))
    shown = [by_t[round(float(p["t"]), 3)] for p in picks if round(float(p["t"]), 3) in by_t]
    starts = [int(round(float(p["t"]) * 1000)) for p in picks]
    labels = [f"{secs(ms)} {p.get('label') or ''}".strip() for p, ms in zip(picks, starts)]
    sheet = contact_sheet(shown, starts, True, labels) if shown else None
    return {"frames": [{"t": float(p["t"]), "label": p.get("label") or ""} for p in picks], "sheet": sheet,
            "closeups": closeup_sheet(by_t, crops) if crops else None, "drawn_from": drawn,
            "size": list(frames[0].size) if frames else [], "images": shown}
