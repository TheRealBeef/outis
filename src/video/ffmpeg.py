"""Ffmpeg command lines for edit_video, built by the app from a placed edit list (never agent text).

``build(placed, plan, preview=...)`` -> {"argv", "graph", "out"}. Paths in ``plan`` are relative to the job
folder (the remote command runs there); the filter graph goes to a file (``-/filter_complex``, ffmpeg 7+).
Every value put into the graph is a number the app formatted or a name it chose, so nothing from the edit list
reaches the shell or the filter syntax as text."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C
from src.video import placement as P
from src.video.spec import size_of, track_order

GRAPH_FILE = "graph.txt"
PROGRESS_FILE = "progress.txt"
LOG_FILE = "ffmpeg.log"


def _f(v: float) -> str:
    """Number for the graph: fixed point, no exponent, trimmed."""
    s = f"{float(v):.4f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def _atempo(speed: float) -> List[str]:
    """atempo chain for ``speed`` (each stage 0.5..2)."""
    out = []
    s = float(speed)
    while s > 2.0:
        out.append("atempo=2")
        s /= 2.0
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) > 1e-6:
        out.append(f"atempo={_f(s)}")
    return out


def volume_expr(keys: List[List[float]], base: float = 1.0) -> str:
    """Piecewise-linear volume over clip time from [[t, v], ...] (held before the first / after the last)."""
    if not keys:
        return _f(base)
    expr = _f(keys[-1][1] * base)
    for (t0, v0), (t1, v1) in reversed(list(zip(keys, keys[1:]))):
        span = max(t1 - t0, 1e-3)
        seg = f"{_f(v0 * base)}+({_f((v1 - v0) * base)})*(t-{_f(t0)})/{_f(span)}"
        expr = f"if(lt(t,{_f(t1)}),{seg},{expr})"
    return f"if(lt(t,{_f(keys[0][0])}),{_f(keys[0][1] * base)},{expr})"


def _fades(c: Dict[str, Any], dur: float, *, alpha: bool) -> List[str]:
    out = []
    fin = float(c.get("fade_in") or 0)
    tr = c.get("transition") or {}
    if tr.get("type") in ("fade", "crossfade"):
        fin = max(fin, float(tr.get("duration") or 0))
    fout = float(c.get("_fade_out") or c.get("fade_out") or 0)
    a = ":alpha=1" if alpha else ""
    if fin > 0:
        out.append(f"fade=t=in:st=0:d={_f(min(fin, dur))}{a}")
    if fout > 0:
        out.append(f"fade=t=out:st={_f(max(0.0, dur - fout))}:d={_f(min(fout, dur))}{a}")
    return out


def _fit(c: Dict[str, Any], W: int, H: int, src: Optional[Sequence[float]] = None,
         frame: Optional[Sequence[float]] = None) -> Tuple[List[str], str, str]:
    """(scale filters, overlay x, overlay y) for a visual clip. A placed clip (placement.PLACE_KEYS) is sized and
    put in the authoring frame, then scaled to the render (W / frame width)
    ``src`` = the picture's size after crop (its aspect; unknown = the frame's)."""
    if not P.has_place(c):
        if c.get("fit") == "cover":
            return [f"scale={W}:{H}:force_original_aspect_ratio=increase", f"crop={W}:{H}"], "0", "0"
        if c.get("fit") == "stretch":
            return [f"scale={W}:{H}", "setsar=1"], "0", "0"
        return ([f"scale={W}:{H}:force_original_aspect_ratio=decrease", "setsar=1"],
                "(main_w-overlay_w)/2", "(main_h-overlay_h)/2")
    frame = frame or P.frame_for_size(W, H)
    k = W / float(frame[0])
    b = P.clip_box(c, src or frame, frame)
    bw, bh = (max(1, int(round(v * k))) for v in (b["w"], b["h"]))
    if b["fit"] == "cover":
        f = [f"scale={bw}:{bh}:force_original_aspect_ratio=increase", f"crop={bw}:{bh}", "setsar=1"]
    elif b["fit"] == "contain":
        f = [f"scale={bw}:{bh}:force_original_aspect_ratio=decrease", "setsar=1", "format=yuva444p",
             f"pad={bw}:{bh}:(ow-iw)/2:(oh-ih)/2:color=black@0"]
    else:
        f = [f"scale={bw}:{bh}", "setsar=1"]
    if b["flip_x"]:
        f.append("hflip")
    if b["flip_y"]:
        f.append("vflip")
    if b["rotate"]:
        a = _f(math.radians(b["rotate"]))
        f += ["format=yuva444p", f"rotate=a={a}:ow=rotw({a}):oh=roth({a}):c=none"]
    return f, f"{_f(b['cx'] * k)}-overlay_w/2", f"{_f(b['cy'] * k)}-overlay_h/2"


def _src_size(kind: str, c: Dict[str, Any], plan: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """The clip's picture size (px of its frames; None = unknown)."""
    info = (plan.get("anims") or {}).get(c.get("id")) if kind == "animation" else \
        (plan.get("inputs") or {}).get(c.get("src") or "")
    try:
        w, h = float((info or {}).get("width") or 0), float((info or {}).get("height") or 0)
    except (TypeError, ValueError):
        return None
    return (w, h) if w > 0 and h > 0 else None


def _effects(c: Dict[str, Any], W: int, H: int, fps: int) -> List[str]:
    """A clip's ``effects`` (visuals/effects.py catalogue) as ffmpeg filters (numbers only; effects with no filter
    were named in the validation notes)."""
    if c.get("effects") in (None, "", []):
        return []
    from src.gallery.visuals import effects as FX
    from src.gallery.visuals import units as U
    stack, _layers, errs = FX.clean(c["effects"], "effects", "clip", frame=U.frame_for(portrait=H > W))
    if errs:
        return []
    return FX.ffmpeg_filters(stack, W, H, fps)[0]


def _crop(c: Dict[str, Any], src: Optional[Sequence[float]] = None, k: float = 1.0
          ) -> Tuple[List[str], Optional[Tuple[float, float]]]:
    """(crop filter, picture size after it). About the source, a number = source px, "NN%" = percent of the
    source; unknown source size: percent as iw / ih shares, px as given. ``k`` = frame px per source px (an
    engine scene's frames are drawn at the render scale; its source is the scene's own size)."""
    cr = c.get("crop")
    if not cr:
        return [], (tuple(src) if src else None)
    if src:
        x, y, w, h = P.crop_px(c, src)
        return [f"crop={_f(w * k)}:{_f(h * k)}:{_f(x * k)}:{_f(y * k)}"], (w, h)

    def part(k: str, side: str, default: str) -> str:
        v = cr.get(k)
        if v is None:
            return default
        p = P.U.percent(v)
        return f"{side}*{_f(p)}" if p is not None else _f(P.U.value(k, v, (1e6, 1e6)))
    x, y = part("x", "iw", "0"), part("y", "ih", "0")
    return [f"crop={part('w', 'iw', f'iw-{x}')}:{part('h', 'ih', f'ih-{y}')}:{x}:{y}"], None


def _ken_burns(kb: Dict[str, Any], W: int, H: int, fps: int, dur: float,
               src: Optional[Sequence[float]] = None) -> List[str]:
    """Slow zoom / pan; each end's x, y = the point looked at in the picture (source px or "NN%";  units 2). The
    picture is cover-fitted to 2W x 2H first; the view stays inside it."""
    n = max(1, int(round(dur * fps)) - 1)
    a, b = kb["from"], kb["to"]
    sw, sh = (float(src[0]), float(src[1])) if src else (2.0 * W, 2.0 * H)
    k2 = max(2.0 * W / sw, 2.0 * H / sh)
    ox, oy = (sw * k2 - 2.0 * W) / 2.0, (sh * k2 - 2.0 * H) / 2.0
    (ax, ay), (bx, by) = P.look_at(a, (sw, sh)), P.look_at(b, (sw, sh))
    ax, bx = ax * k2 - ox, bx * k2 - ox
    ay, by = ay * k2 - oy, by * k2 - oy
    z = f"{_f(a['zoom'])}+({_f(b['zoom'] - a['zoom'])})*on/{n}"
    px = f"({_f(ax)}+({_f(bx - ax)})*on/{n})"
    py = f"({_f(ay)}+({_f(by - ay)})*on/{n})"
    return [f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase", f"crop={W * 2}:{H * 2}",
            *_hold(dur), f"zoompan=z='{z}':x='max(0,min(iw-iw/zoom,{px}-iw/zoom/2))':"
                         f"y='max(0,min(ih-ih/zoom,{py}-ih/zoom/2))':d=1:s={W}x{H}:fps={fps}"]


def _still(path: str, fps: int) -> List[str]:
    """A still (image / text / caption PNG) as one decoded frame; ``_hold`` repeats it in the graph. Was ``-loop 1
    -t dur``: every frame decoded up front and queued until its overlay started (about 8 GB for 40 captions
    at 1080p, past the sandbox's 4 GB, so the render crawled or died)."""
    return ["-framerate", str(fps), "-i", path]


_MOVIE_SAFE = re.compile(r"^[A-Za-z0-9_./%-]+$")


def _movie(path: str, *, image2: bool = False, loop: bool = False, seek: float = 0.0) -> Optional[str]:
    """A picture source read inside the graph (``movie``), only when its overlay asks for frames. A plain ``-i``
    input is demuxed and decoded from the start, and its frames queue until the overlay starts (4 late
    full-frame animation clips: ~0.9 GB at 1080p). None when the path is not plain (then ``-i``)."""
    if not _MOVIE_SAFE.match(path or ""):
        return None
    opts = [f"filename={path}"]
    if image2:
        opts.append("f=image2")
    if loop:
        opts.append("loop=0")
    if seek > 0:
        opts.append(f"seek_point={_f(seek)}")
    return "movie=" + ":".join(opts)


def _hold(dur: float) -> List[str]:
    """Repeat the one frame for ``dur`` seconds, on demand (after the static scale, so that runs once)."""
    return [f"tpad=stop_mode=clone:stop_duration={_f(dur)}", f"trim=duration={_f(dur)}"]


class _Graph:
    def __init__(self):
        self.inputs: List[List[str]] = []
        self.lines: List[str] = []

    def add_input(self, args: List[str]) -> int:
        self.inputs.append(args)
        return len(self.inputs) - 1

    def line(self, s: str) -> None:
        self.lines.append(s)


def _seek_args(c: Dict[str, Any], src_seconds: Optional[float]) -> List[str]:
    args = []
    if float(c.get("in") or 0) > 0:
        args += ["-ss", _f(c["in"])]
    if src_seconds is not None:
        args += ["-t", _f(src_seconds)]
    return args


def _transition_fadeouts(placed: Dict[str, Any]) -> None:
    """A ``fade`` into a clip also fades the clip before it out (through the background). The sound follows:
    ``fade`` / ``crossfade`` fade the incoming clip's sound in and the outgoing one's out over the
    transition (``_afade_in`` / ``_afade_out``); a crossfade's two sounds overlap at falling / rising level
    instead of both at full (was: +6 dB across the overlap, a hard cut under a fade)."""
    for tr in placed["tracks"]:
        clips = tr["clips"]
        for prev, cur in zip(clips, clips[1:]):
            t = cur.get("transition") or {}
            if t.get("type") not in ("fade", "crossfade"):
                continue
            d = float(t["duration"])
            if t["type"] == "fade":
                prev["_fade_out"] = max(float(prev.get("fade_out") or 0), d)
            over = max(0.0, float(prev["end"]) - float(cur["start"]))
            prev["_afade_out"] = max(float(prev.get("fade_out") or 0), over if t["type"] == "crossfade" and over
                                     else d)
            cur["_afade_in"] = max(float(cur.get("fade_in") or 0), d)


def _audio_fades(c: Dict[str, Any], dur: float) -> List[str]:
    """afade filters of a clip's sound: its own fade_in / fade_out and its transitions' (``_transition_fadeouts``)."""
    fin = max(float(c.get("fade_in") or 0), float(c.get("_afade_in") or 0))
    fout = max(float(c.get("fade_out") or 0), float(c.get("_afade_out") or 0))
    out = []
    if fin > 0:
        out.append(f"afade=t=in:st=0:d={_f(min(fin, dur))}")
    if fout > 0:
        out.append(f"afade=t=out:st={_f(max(0.0, dur - fout))}:d={_f(min(fout, dur))}")
    return out


def _flatten(src: str, colour: str, n: int, g: "_Graph") -> str:
    """A scene's own solid background under its transparent frames (the engine draws video frames on a clear
    canvas); -> the new source label. Colour from the app, #rrggbb only."""
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(colour or "").strip())
    if not m:
        return src
    r, gg, b = (int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    g.line(f"{src}format=rgba,split[fl{n}a][fl{n}b]")
    g.line(f"[fl{n}a]lutrgb=r={r}:g={gg}:b={b}:a=255[fl{n}c]")
    g.line(f"[fl{n}c][fl{n}b]overlay=format=rgb[fl{n}]")
    return f"[fl{n}]"


def build(placed: Dict[str, Any], plan: Dict[str, Any], *, preview: bool = False,
          out_name: Optional[str] = None) -> Dict[str, Any]:
    """argv (``ffmpeg`` first) + filter graph text for ``placed`` (spec.place with real probes).

    ``plan``: inputs {src: {path, has_audio, has_video}}, texts {clip id: png}, anims {clip id: {pattern, fps}},
    narration {clip id: wav}, captions [{start, dur, path}], chapters (ffmetadata file or None)."""
    W, H, fps = size_of(placed, preview)
    frame = P.frame_of(placed)
    total = float(placed["duration"])
    fmt = placed.get("format") or "mp4"
    out_name = out_name or ("preview." if preview else "final.") + fmt
    _transition_fadeouts(placed)
    g = _Graph()
    g.line(f"color=c=0x{placed.get('background', '#000000').lstrip('#')}:s={W}x{H}:r={fps}:d={_f(total)},"
           f"format=yuva444p[base0]")
    layer = 0
    audio: List[Tuple[str, str]] = []
    inputs = plan.get("inputs") or {}
    n = 0

    def overlay(label: str, c: Dict[str, Any], x: str, y: str) -> None:
        nonlocal layer
        start, end = float(c["start"]), float(c["end"])
        tr = c.get("transition") or {}
        if tr.get("type") == "wipe":
            d = float(tr["duration"])
            base_x = x if x not in ("0",) else "0"
            x = f"if(lt(t,{_f(start + d)}),({base_x})-main_w*(1-(t-{_f(start)})/{_f(d)}),{base_x})"
        g.line(f"[base{layer}][{label}]overlay=x='{x}':y='{y}':eof_action=pass:format=yuv444:"
               f"enable='between(t,{_f(start)},{_f(end)})'[base{layer + 1}]")
        layer += 1

    def audio_chain(idx_label: str, c: Dict[str, Any], bus: str, *, speed: float = 1.0) -> None:
        nonlocal n
        n += 1
        dur = float(c["dur"])
        f = ["asetpts=PTS-STARTPTS", *_atempo(speed), f"atrim=duration={_f(dur)}"]
        if bus == "duck":
            f.append(f"loudnorm=I={_f(C.VIDEO_DUCK_BED_LUFS)}:TP=-2:LRA=11")
        vol = float(c.get("volume") if c.get("volume") is not None else 1.0)
        if c.get("volume_keys"):
            f.append(f"volume='{volume_expr(c['volume_keys'], vol)}':eval=frame")
        elif abs(vol - 1.0) > 1e-6:
            f.append(f"volume={_f(vol)}")
        f += _audio_fades(c, dur)
        ms = int(round(float(c["start"]) * 1000))
        f += ["aresample=48000", "aformat=channel_layouts=stereo", f"adelay={ms}|{ms}", "asetpts=N/SR/TB"]
        label = f"a{n}"
        g.line(f"[{idx_label}]{','.join(f)}[{label}]")
        audio.append((label, bus))

    anims = plan.get("anims") or {}

    def video_input(c: Dict[str, Any], info: Dict[str, Any], speed: float, wants_audio: bool, *, loop: bool = False
                    ) -> Tuple[str, Optional[int]]:
        """(picture source, sound input index or None) of a video file. A file whose timestamps start past 0 (TS, some
        MOV / MKV) goes through ``-i`` with ``-ss`` (relative to its start, and exact): ``movie``'s seek
        lands on the next keyframe there and ``trim`` compares absolute times, so the picture ran up to a
        GOP late against its sound.: so does a WebM (``movie`` read only the first frames of VP9 on ffmpeg
        8.0)."""
        pin = float(c.get("in") or 0)
        dur = float(c["dur"])
        plain = not str(info.get("path") or "").lower().endswith(".webm") \
            and abs(float(info.get("start_time") or 0.0)) < 1e-3
        mv = _movie(info["path"], seek=pin, loop=loop) if plain else None
        if mv:
            src = f"{mv},trim=start={_f(pin)}:duration={_f(dur * speed)}," if not loop else \
                f"{mv},trim=duration={_f(dur * speed)},"
            i = g.add_input([*_seek_args(c, dur * speed), "-vn", "-i", info["path"]]) if wants_audio else None
            return src, i
        looping = ["-stream_loop", "-1"] if loop else []
        if loop or pin <= 0:
            i = g.add_input([*looping, *_seek_args(c, dur * speed), "-i", info["path"]])
            return f"[{i}:v]", (i if wants_audio else None)
        seek = max(0.0, pin - C.VIDEO_SEEK_MARGIN_SECONDS)
        v = g.add_input(["-ss", _f(seek), "-t", _f(pin - seek + dur * speed), "-an", "-i", info["path"]])
        a = g.add_input([*_seek_args(c, dur * speed), "-vn", "-i", info["path"]]) if wants_audio else None
        return f"[{v}:v]trim=start={_f(pin - seek)}:duration={_f(dur * speed)},", a

    def picture(src: str, c: Dict[str, Any], chain: List[str], x: str, y: str) -> None:
        nonlocal n
        chain = [*chain, f"fps={fps}", *_effects(c, W, H, fps), "format=yuva444p"]
        if c.get("opacity") is not None and float(c["opacity"]) < 1:
            chain.append(f"colorchannelmixer=aa={_f(c['opacity'])}")
        chain += _fades(c, float(c["dur"]), alpha=True)
        chain.append(f"setpts=PTS+{_f(c['start'])}/TB")
        n += 1
        g.line(f"{src}{','.join(chain)}[v{n}]")
        overlay(f"v{n}", c, x, y)

    for tr in placed["tracks"]:
        kind = tr["kind"]
        muted = bool(tr.get("muted"))
        hidden = bool(tr.get("hidden")) and kind != "audio"
        order = track_order(tr["clips"])
        for _i, c in order:
            dur = float(c["dur"])
            route = kind
            if kind in ("image", "video") and c["id"] in anims:
                route = "animation"
            elif kind == "animation" and c["id"] not in anims and c.get("src") in inputs:
                route = "video"
                c = {**c, "mute": True}
            if hidden and kind != "video":
                continue
            if route == "video" and hidden:
                info = inputs[c["src"]]
                speed = float(c.get("speed") or 1.0)
                if info.get("has_audio") and not c.get("mute") and not muted and (c.get("volume") is None or c["volume"] > 0):
                    i = g.add_input([*_seek_args(c, dur * speed), "-vn", "-i", info["path"]])
                    audio_chain(f"{i}:a", c, "voice" if c.get("voice") else "main", speed=speed)
                continue
            if route == "video":
                info = inputs[c["src"]]
                speed = float(c.get("speed") or 1.0)
                wants_audio = bool(info.get("has_audio") and not c.get("mute") and not muted
                                   and (c.get("volume") is None or c["volume"] > 0))
                src, i = video_input(c, info, speed, wants_audio, loop=kind == "animation" and bool(c.get("loop")))
                crop, pic = _crop(c, _src_size("video", c, plan))
                scale, x, y = _fit(c, W, H, pic, frame)
                picture(src, c, [f"setpts=(PTS-STARTPTS)/{_f(speed)}", *crop, f"fps={fps}", *scale], x, y)
                if i is not None:
                    audio_chain(f"{i}:a", c, "voice" if c.get("voice") else "main", speed=speed)
            elif route in ("image", "animation", "text"):
                if route == "image":
                    i = g.add_input(_still(inputs[c["src"]]["path"], fps))
                    src = f"[{i}:v]"
                    crop, pic = _crop(c, _src_size(kind, c, plan))
                    if c.get("ken_burns"):
                        chain, x, y = [*crop, *_ken_burns(c["ken_burns"], W, H, fps, dur, pic)], "0", "0"
                        if P.has_place(c):
                            kw = W / float(frame[0])
                            bw, bh = P.clip_box(c, pic or frame, frame)["base"]
                            ow, oh = (max(2, 2 * int(round(v * kw / 2))) for v in (bw, bh))
                            chain = [*crop, *_ken_burns(c["ken_burns"], ow, oh, fps, dur, pic)]
                            sc, x, y = _fit(c, W, H, pic, frame)
                            chain += sc
                    else:
                        sc, x, y = _fit(c, W, H, pic, frame)
                        chain = [*crop, *sc, "format=yuva444p", *_hold(dur)]
                elif route == "animation":
                    a = anims[c["id"]]
                    mv = _movie(a["pattern"], image2=True, loop=bool(c.get("loop")))
                    if mv:
                        src = f"{mv},setpts=N/{_f(a['fps'])}/TB,trim=duration={_f(dur)},"
                    else:
                        loop = ["-stream_loop", "-1"] if c.get("loop") else []
                        i = g.add_input([*loop, "-framerate", _f(a["fps"]), "-t", _f(dur), "-i", a["pattern"]])
                        src = f"[{i}:v]"
                    if a.get("fill") and not c.get("_overlay"):
                        src = _flatten(src, a["fill"], len(g.lines), g)
                    size = _src_size("animation", c, plan)
                    own = a.get("scene_size")
                    if size and own:
                        crop, pic = _crop(c, own, size[0] / float(own[0]))
                    else:
                        crop, pic = _crop(c, size)
                    sc, x, y = _fit(c, W, H, pic, frame)
                    chain = [*crop, *sc]
                    short = dur - float(a.get("frames") or 0) / max(float(a["fps"]), 1e-3)
                    if not c.get("loop") and a.get("frames") and short > 1e-3:
                        chain.insert(0, f"tpad=stop_mode=clone:stop_duration={_f(short)}")
                    whole = a.get("ends_clear") and short > -1.0 / max(float(a["fps"]), 1e-3)
                    if c.get("_overlay") and c.get("fade_out") is None and not whole:
                        c = {**c, "fade_out": C.VIDEO_OVERLAY_FADE_SECONDS}
                else:
                    i = g.add_input(_still(plan["texts"][c["id"]], fps))
                    src = f"[{i}:v]"
                    chain, x, y = [f"scale={W}:{H}", "format=yuva444p", *_hold(dur)], "0", "0"
                    if c.get("fade_in") is None:
                        c = {**c, "fade_in": 0.3}
                    if c.get("fade_out") is None:
                        c = {**c, "fade_out": 0.3}
                picture(src, c, ["setpts=PTS-STARTPTS", *chain], x, y)
            elif kind == "audio":
                if muted or (c.get("volume") is not None and c["volume"] <= 0):
                    continue
                if c.get("narration"):
                    i = g.add_input(["-i", plan["narration"][c["id"]]])
                    bus = "voice"
                    spoken = float((plan.get("narration_secs") or {}).get(c["id"]) or 0.0)
                    if spoken > dur + 0.05 and c.get("fade_out") is None:
                        c = {**c, "fade_out": min(C.VIDEO_NARRATION_CUT_FADE_SECONDS, dur)}
                else:
                    speed = float(c.get("speed") or 1.0)
                    i = g.add_input([*_seek_args(c, dur * speed), "-i", inputs[c["src"]]["path"]])
                    bus = "duck" if c.get("duck") else ("voice" if c.get("voice") else "main")
                audio_chain(f"{i}:a", c, bus, speed=float(c.get("speed") or 1.0) if not c.get("narration") else 1.0)

    for cap in plan.get("captions") or []:
        i = g.add_input(_still(cap["path"], fps))
        n += 1
        cut = cap.get("x") is not None
        g.line(f"[{i}:v]setpts=PTS-STARTPTS,{'' if cut else f'scale={W}:{H},'}format=yuva444p,"
               f"{','.join(_hold(cap['dur']))},fps={fps},setpts=PTS+{_f(cap['start'])}/TB[v{n}]")
        overlay(f"v{n}", {"start": cap["start"], "end": cap["start"] + cap["dur"]},
                str(int(cap["x"])) if cut else "0", str(int(cap["y"])) if cut else "0")

    g.line(f"[base{layer}]trim=duration={_f(total)},format=yuv420p[vout]")
    _mix(g, audio, total, placed.get("loudness"))

    meta_args: List[str] = []
    if plan.get("chapters"):
        k = g.add_input(["-f", "ffmetadata", "-i", plan["chapters"]])
        meta_args = ["-map_metadata", str(k), "-map_chapters", str(k)]
    argv = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "warning"]
    for args in g.inputs:
        argv += args
    argv += ["-/filter_complex", GRAPH_FILE, "-map", "[vout]", "-map", "[aout]", *meta_args,
             "-r", str(fps), "-t", _f(total)]
    if fmt == "webm":
        argv += ["-c:v", "libvpx-vp9", "-crf", "36" if preview else "31", "-b:v", "0", "-row-mt", "1",
                 "-deadline", "good", "-cpu-used", "8" if preview else "4", "-c:a", "libopus", "-b:a", "160k"]
    else:
        argv += ["-c:v", "libx264", "-preset", "veryfast" if preview else "medium", "-crf", "28" if preview else "20",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k" if preview else "192k",
                 "-movflags", "+faststart"]
    argv += ["-fs", str(int(C.VIDEO_MAX_OUTPUT_BYTES)), "-progress", PROGRESS_FILE, "-nostats", out_name]
    return {"argv": argv, "graph": ";\n".join(g.lines) + "\n", "out": out_name, "size": [W, H], "fps": fps,
            "duration": total}


def _mix(g: _Graph, audio: List[Tuple[str, str]], total: float, loudness: Optional[Dict[str, Any]]) -> None:
    end = [f"apad=whole_dur={_f(total)}", f"atrim=duration={_f(total)}"]
    if loudness:
        end.append(f"loudnorm=I={_f(loudness['target'])}:TP=-1.5:LRA=11")
    end += ["aresample=48000", "aformat=channel_layouts=stereo"]
    if not audio:
        g.line(f"anullsrc=r=48000:cl=stereo,atrim=duration={_f(total)}[aout]")
        return
    voice = [a for a, b in audio if b == "voice"]
    duck = [a for a, b in audio if b == "duck"]
    rest = [a for a, b in audio if b == "main"]

    def mix(labels: List[str], out: str) -> None:
        ins = "".join(f"[{x}]" for x in labels)
        g.line(f"{ins}amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0[{out}]")

    finals: List[str] = []
    if duck and voice:
        mix(voice, "vox")
        g.line("[vox]asplit=2[vox_mix][vox_key]")
        mix(duck, "bed")
        g.line(f"[vox_key]apad=whole_dur={_f(total)}[vox_keyp]")
        g.line(f"[bed][vox_keyp]sidechaincompress=threshold=0.03:ratio={C.VIDEO_DUCK_RATIO}:attack=20:release=400[ducked]")
        finals = ["vox_mix", "ducked", *rest]
    else:
        finals = [*voice, *duck, *rest]
    if len(finals) == 1:
        g.line(f"[{finals[0]}]{','.join(end)}[aout]")
    else:
        mix(finals, "mixed")
        g.line(f"[mixed]{','.join(end)}[aout]")


def chapters_metadata(chapters: List[Dict[str, Any]], total: float) -> str:
    """ffmetadata text with chapters (titles escaped per the format)."""
    def esc(s: str) -> str:
        out = []
        for ch in str(s):
            if ch in "=;#\\\n":
                out.append("\\" + ch)
            else:
                out.append(ch)
        return "".join(out)
    lines = [";FFMETADATA1"]
    for i, ch in enumerate(chapters):
        start = float(ch["t"])
        stop = float(chapters[i + 1]["t"]) if i + 1 < len(chapters) else total
        if stop <= start:
            continue
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}", f"END={int(stop * 1000)}",
                  f"title={esc(ch['title'])}"]
    return "\n".join(lines) + "\n"


def probe_argv(path: str) -> List[str]:
    return ["ffprobe", "-v", "error", "-print_format", "json", "-show_entries",
            "format=duration,start_time:stream=codec_type,width,height,duration,r_frame_rate", path]


def helper_argv(action: str, path: str, *, threshold: float = 0.3, noise_db: float = -35.0,
                min_silence: float = 1.0, at: float = 0.0, out: str = "thumb.jpg") -> List[str]:
    """ffmpeg lines of the read helpers; output parsed from stderr / stdout."""
    base = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats"]
    if action == "scenes":
        return [*base, "-i", path, "-an", "-sn", "-vf", f"select='gt(scene,{_f(threshold)})',showinfo",
                "-f", "null", "-"]
    if action == "silences":
        return [*base, "-i", path, "-vn", "-sn", "-af", f"silencedetect=noise={_f(noise_db)}dB:d={_f(min_silence)}",
                "-f", "null", "-"]
    if action == "loudness":
        return [*base, "-i", path, "-vn", "-sn", "-af", "ebur128=peak=true", "-f", "null", "-"]
    if action == "thumbnail":
        return [*base, "-y", "-ss", _f(at), "-i", path, "-frames:v", "1", "-vf", "scale=1280:-2", "-q:v", "3", out]
    raise ValueError(action)
