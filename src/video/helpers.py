"""Video helpers (find_cuts probe, scenes, silences, loudness; render_video thumbnail with ffmpeg in the
sandbox on a staged copy; render_video chapters and a title / description draft from the edit list, no model
call). Every command line is built here. Transcripts: transcribe_media."""
from __future__ import annotations

import io
import re
import shlex
import shutil
import uuid
from typing import Any, Dict, List, Optional

from src import constants as C
from src.video import ffmpeg as ff
from src.video import jobs, sources, store
from src.video.spec import VideoError, chapters_of, place, stamp


def _stage(scope, src: str) -> Dict[str, Any]:
    real = sources.resolve(scope, src)
    d = scope.videos_dir(create=True) / C.VIDEO_JOBS_FOLDER / f"{C.VIDEO_HELPER_PREFIX}{uuid.uuid4().hex[:10]}"
    rel = "in" + real.suffix.lower()
    try:
        sources.stage_file(real, d / rel)
        jobs._share_tree(d)
        return {"dir": d, "rel": rel, "remote": jobs.sandbox_dir(d), "real": real}
    except BaseException:
        shutil.rmtree(d, ignore_errors=True)
        raise


async def _remote(staged: Dict[str, Any], argv: List[str], *, both: bool = True) -> str:
    redirect = " 2>&1" if both else ""
    script = f"cd {shlex.quote(staged['remote'])} || exit 1\numask 0002\n{shlex.join(argv)}{redirect}\n"
    res = await jobs.run_remote(script, timeout=C.VIDEO_HELPER_TIMEOUT_SECONDS)
    out = str(res.get("output") or "")
    if res.get("exit_code") and not out.strip():
        raise VideoError(f"{argv[0]} failed: {str(res.get('error') or '')[:400]}")
    return out


def _cleanup(staged: Dict[str, Any]) -> None:
    shutil.rmtree(staged["dir"], ignore_errors=True)


async def run(action: str, scope, args: Dict[str, Any]) -> Dict[str, Any]:
    """Helper result {text, data}; VideoError on bad input."""
    if action in ("chapters", "draft"):
        return _from_edit_list(action, scope, args)
    src = str(args.get("src") or "").strip()
    if action == "thumbnail" and not src:
        if not str(args.get("text") or "").strip():
            raise VideoError("thumbnail: give src (+ at) for a frame, text for a title card, or both")
        return _store_thumbnail(scope, None, args, "title card")
    if not src:
        raise VideoError(f"{action}: give src (a /workspace/... file, gallery:<id> or an id from edit_video action=media)")
    if not jobs.sandbox_ready():
        raise jobs.NoSandbox()
    staged = _stage(scope, src)
    try:
        if action == "probe":
            text = await _remote(staged, ff.probe_argv(staged["rel"]), both=False)
            p = jobs.parse_probe(text)
            if not p:
                raise VideoError(f"probe: ffprobe could not read {src}")
            line = (f"{src}: {p['duration'] or 0:.2f} s" + (f", {p['width']}x{p['height']}" if p.get("width") else "")
                    + (", audio" if p["has_audio"] else ", no audio") + ("" if p["has_video"] else ", no video"))
            return {"text": line, "data": p}
        if action == "scenes":
            thr = _num(args.get("threshold"), 0.3, 0.05, 0.9)
            out = await _remote(staged, ff.helper_argv("scenes", staged["rel"], threshold=thr))
            times = [round(float(t), 2) for t in re.findall(r"pts_time:\s*([0-9.]+)", out)]
            return {"text": f"{len(times)} scene change(s) (threshold {thr:g}): " +
                            (", ".join(f"{t:g}" for t in times[:200]) or "none"), "data": {"times": times}}
        if action == "silences":
            noise = _num(args.get("noise_db"), -35.0, -90.0, -5.0)
            mind = _num(args.get("min_silence"), 1.0, 0.1, 60.0)
            out = await _remote(staged, ff.helper_argv("silences", staged["rel"], noise_db=noise, min_silence=mind))
            starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[0-9.]+)", out)]
            ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", out)]
            ranges = [[round(max(0.0, s), 2), round(e, 2)] for s, e in zip(starts, ends + [None] * len(starts)) if e]
            if len(starts) > len(ends):
                ranges.append([round(starts[-1], 2), None])
            txt = ", ".join(f"{a:g}-{b:g}" if b is not None else f"{a:g}-end" for a, b in ranges[:200]) or "none"
            return {"text": f"{len(ranges)} silent range(s) under {noise:g} dB for {mind:g}+ s: {txt}. Cut them "
                            "with in / out on the clips.", "data": {"ranges": ranges}}
        if action == "loudness":
            out = await _remote(staged, ff.helper_argv("loudness", staged["rel"]))
            summary = out[out.rfind("Summary:"):] if "Summary:" in out else out
            vals = {k: _first(rf"{k}:\s*(-?[0-9.]+)", summary) for k in ("I", "LRA", "Peak")}
            return {"text": f"Integrated {vals['I']} LUFS, range {vals['LRA']} LU, true peak {vals['Peak']} dBFS. "
                            f'Set "loudness": true on the edit list to normalise the render to '
                            f"{C.VIDEO_LOUDNESS_TARGET:g} LUFS.", "data": vals}
        if action == "thumbnail":
            at = _num(args.get("at"), 0.0, 0.0, 24 * 3600)
            await _remote(staged, ff.helper_argv("thumbnail", staged["rel"], at=at, out="thumb.jpg"))
            frame = staged["dir"] / "thumb.jpg"
            if not frame.is_file():
                raise VideoError(f"thumbnail: no frame at {at:g} s")
            return _store_thumbnail(scope, frame.read_bytes(), args, f"{src} at {at:g} s")
        raise VideoError(f"unknown helper {action}")
    finally:
        _cleanup(staged)


def _first(pat: str, text: str) -> Optional[float]:
    m = re.search(pat, text)
    return float(m.group(1)) if m else None


def _num(v: Any, default: float, lo: float, hi: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, f))


def _store_thumbnail(scope, frame: Optional[bytes], args: Dict[str, Any], what: str) -> Dict[str, Any]:
    """1280x720 thumbnail: the frame (or a dark card) with an optional title drawn on it; into the Gallery."""
    from PIL import Image
    from src.vault import gallery as vg
    W, H = 1280, 720
    if frame:
        with Image.open(io.BytesIO(frame)) as im:
            base = im.convert("RGBA")
            k = max(W / base.width, H / base.height)
            base = base.resize((max(W, int(base.width * k)), max(H, int(base.height * k))))
            left, top = (base.width - W) // 2, (base.height - H) // 2
            base = base.crop((left, top, left + W, top + H))
    else:
        base = Image.new("RGBA", (W, H), (17, 20, 24, 255))
    text = str(args.get("text") or "").strip()
    if text:
        layer = Image.open(io.BytesIO(sources.text_png({"text": text[:120], "style": "title",
                                                        "subtitle": str(args.get("subtitle") or "")[:120] or None},
                                                       W, H, scope.owner)))
        base = Image.alpha_composite(base, layer.convert("RGBA"))
    buf = io.BytesIO()
    base.convert("RGB").save(buf, format="JPEG", quality=90)
    row = vg.store_image(scope.owner, buf.getvalue(), "jpg", name=(text or "Thumbnail")[:60],
                         prompt=f"Video thumbnail: {what}", model="make_video:thumbnail",
                         origin=C.GALLERY_ORIGIN_GENERATED, tags="thumbnail,edit_video",
                         session_id=scope.session_id or None)
    url = vg.stable_url(row.id)
    return {"text": f"Thumbnail saved to the Gallery: {row.vault_path} (id {row.id}). ![thumbnail]({url})",
            "data": {"image_id": row.id, "url": url}}


def _from_edit_list(action: str, scope, args: Dict[str, Any]) -> Dict[str, Any]:
    vid = store.clean_id(args.get("video"))
    cur = store.read(scope, vid)
    if cur is None or cur.get("error"):
        raise VideoError(cur["error"] if cur else f"No edit list {vid!r} here yet.")
    placed = place(cur["spec"], {})
    meta = jobs.preview_meta(scope, vid)
    from src.video.freshness import render_key
    rendered = meta.get("duration") if meta.get("spec_hash") == render_key(scope, cur) else None
    guess = bool(placed.get("unknown")) and not rendered
    chs = chapters_of(placed)
    lines = [f"{stamp(c['t'])} {c['title']}" for c in chs]
    if action == "chapters":
        note = "" if len(chs) >= 3 else " (YouTube shows chapters from 3 entries, the first at 0:00)"
        if guess:
            note += " (times after clips of unknown length are estimates until a render)"
        return {"text": ("\n".join(lines) or "No chapters: add chapters or title text clips.") + note,
                "data": {"chapters": chs}}
    spec = cur["spec"]
    title = spec.get("title") or next((c["text"] for t in spec["tracks"] if t["kind"] == "text"
                                       for c in t["clips"] if c.get("style") == "title"), vid)
    spoken = " ".join(c["narration"] for t in spec["tracks"] if t["kind"] == "audio"
                      for c in t["clips"] if c.get("narration"))
    texts = [c["text"] for t in spec["tracks"] if t["kind"] == "text" for c in t["clips"]
             if c.get("style") != "caption"]
    first = re.split(r"(?<=[.!?])\s+", spoken)[:2] if spoken else texts[:2]
    desc = " ".join(first).strip()
    body = [f"Title: {title}", "", "Description:", desc or "(describe the video in one or two sentences)"]
    if lines:
        body += ["", "Chapters:", *lines]
    length = stamp(float(rendered or placed["duration"]))
    body += ["", ("Length about " + length + " (clip lengths from the sources at render)" if guess else
                  f"Length {length}") + f", preset {spec['preset']}. A draft from the edit list; "
                 "edit before you post (no upload happens here)."]
    return {"text": "\n".join(body), "data": {"title": title, "description": desc, "chapters": chs}}
