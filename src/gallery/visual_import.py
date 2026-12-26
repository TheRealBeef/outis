"""``visual-tool`` ``from_workspace``: a frames folder (outis_anim ``frames.json`` or plain image files), an
animated / still image file, a video (ffmpeg in the sandbox container; the app image has none), or a ``.py``
script's frames (the script runs only through the python tool; this collects what it wrote). Free kind
``frames``: ``prepare_frames`` loads for the owner, ``render_frames_kind`` encodes."""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals.schema import VisualError


def kind_of(path: str) -> str:
    """dir | spec | script | video | image, from the path (folder or extension)."""
    from src import constants as c
    if os.path.isdir(path):
        return "dir"
    ext = os.path.splitext(path)[1].lower()
    if ext in c.VISUAL_IMPORT_SPEC_EXT:
        return "spec"
    if ext in c.VISUAL_IMPORT_SCRIPT_EXT:
        return "script"
    if ext in c.VISUAL_IMPORT_SVG_EXT:
        return "svg"
    if ext in c.VISUAL_IMPORT_VIDEO_EXT:
        return "video"
    if ext in c.VISUAL_IMPORT_ANIM_EXT or ext in c.VISUAL_IMPORT_IMAGE_EXT:
        return "image"
    return ""


def accepted() -> str:
    from src import constants as c
    return ("a frames folder, a scene / storyboard / recipe .json, a .py script's frames, an .svg file, an image "
            f"({', '.join(sorted(set(c.VISUAL_IMPORT_ANIM_EXT + c.VISUAL_IMPORT_IMAGE_EXT)))}) or a video "
            f"({', '.join(c.VISUAL_IMPORT_VIDEO_EXT)})")


def resolve(source: Any, owner: Optional[str], session_id: Optional[str], *, stored: str = "",
            stored_session: Optional[str] = None) -> str:
    """Absolute path of a workspace file or folder: the turn's read resolver inside a turn, else the chat's
    workspace root (a re-render reuses the stored absolute path when it is still inside)."""
    from src.tools.execution import _resolve_tool_read_path, get_active_workspace
    source = str(source or "").strip()
    if not source and not stored:
        raise VisualError("from_workspace: give a workspace path, e.g. \"walk.frames\" or \"clip.gif\".")
    if get_active_workspace():
        from src.trust.security import owner_is_admin_or_single_user
        if not owner_is_admin_or_single_user(owner):
            raise VisualError("from_workspace: workspace files are admin-only here.")
        try:
            path = _resolve_tool_read_path(source)
        except ValueError as exc:
            raise VisualError(f"from_workspace: {exc}")
    else:
        from src.constants import WORKSPACE_MOUNT
        from src.workspace import files as wf
        from core.path_confinement import is_inside
        try:
            root = wf.resolve_root(owner, session_id=stored_session or session_id or None)
            if stored and os.path.isabs(stored):
                real = os.path.realpath(stored)
                if not is_inside(root.path, real):
                    raise VisualError("from_workspace is outside this chat's workspace.")
                rel = os.path.relpath(real, root.path)
            else:
                rel = source[len(WORKSPACE_MOUNT) + 1:] if source.startswith(WORKSPACE_MOUNT + "/") \
                    else source.lstrip("/")
                if root.prefix and rel.startswith(root.prefix + "/"):
                    rel = rel[len(root.prefix) + 1:]
            path = str(wf.resolve(root, rel, allow_root=False)[0])
        except wf.WorkspaceError as exc:
            raise VisualError(f"from_workspace: {exc}")
    if not os.path.exists(path):
        raise VisualError(f"from_workspace: {source or stored} not found.")
    return path


def read_spec_file(path: str) -> Dict[str, Any]:
    """A .json spec file -> tool args ({scene}, {recipe}, {template, fields}, {spec}, ...)."""
    from src.constants import VISUAL_DATA_MAX_BYTES
    if os.path.getsize(path) > VISUAL_DATA_MAX_BYTES:
        raise VisualError(f"from_workspace: {os.path.basename(path)} is over "
                          f"{VISUAL_DATA_MAX_BYTES // 1024 ** 2} MB.")
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except ValueError as exc:
        raise VisualError(f"from_workspace: {os.path.basename(path)} is not valid JSON ({exc}).")
    if not isinstance(data, dict):
        raise VisualError("from_workspace: the .json must be an object: {\"scene\": {...}}, {\"recipe\": {...}}, "
                          "a scene ({\"elements\": [...]} / {\"states\": [...]}) or {\"type\": <template>, ...}.")
    if any(k in data for k in ("scene", "recipe", "mermaid", "svg", "frames", "template", "spec")):
        return data
    if "elements" in data or "states" in data:
        return {"scene": data}
    if "type" in data:
        return {"spec": data}
    raise VisualError("from_workspace: the .json has none of scene, recipe, mermaid, template, spec, "
                      "elements or states.")


# ── frames folders and the .py route ──────────────────────────────────────

def _manifest(folder: str) -> Optional[Dict[str, Any]]:
    from src.constants import VISUAL_IMPORT_MANIFEST
    path = os.path.join(folder, VISUAL_IMPORT_MANIFEST)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def made_with(path: str) -> str:
    """The tool a frames folder (or a .py's newest frames) came from ("manim", ...), "" unknown."""
    try:
        folder = path if os.path.isdir(path) else frames_for_script(path)
    except (OSError, VisualError):
        return ""
    m = _manifest(folder) or {}
    return str(m.get("made_with") or "")


def frames_for_script(script: str) -> str:
    """The newest frames folder near ``script`` whose frames.json names it; VisualError with the next step."""
    from src.constants import VISUAL_IMPORT_FIND_DEPTH
    base = os.path.dirname(script)
    real = os.path.realpath(script)
    best: Tuple[float, str] = (-1.0, "")
    for top, dirs, _files in os.walk(base):
        depth = os.path.relpath(top, base).count(os.sep) + (0 if top == base else 1)
        if depth >= VISUAL_IMPORT_FIND_DEPTH:
            dirs[:] = []
        for name in dirs:
            folder = os.path.join(top, name)
            m = _manifest(folder)
            if not m or not isinstance(m.get("script"), str):
                continue
            if os.path.realpath(os.path.join(folder, m["script"])) == real:
                at = float(m.get("written_at") or os.path.getmtime(folder))
                if at > best[0]:
                    best = (at, folder)
    name = os.path.basename(script)
    run = (f"Run it with the python tool first: import runpy; runpy.run_path({name!r}, run_name=\"__main__\") "
           f"(in its folder; outis_anim.Frames / manim_render write <name>.frames/), then draw_custom from_workspace={name!r} "
           "again, or from_workspace=<the .frames folder>.")
    if not best[1]:
        raise VisualError(f"from_workspace: no frames from {name} yet (draw_custom never runs code). {run}")
    if os.path.getmtime(script) > best[0] + 1:
        raise VisualError(f"from_workspace: {name} changed after its frames were written. {run}")
    return best[1]


def _frame_files(folder: str, manifest: Optional[Dict[str, Any]]) -> List[str]:
    from src.constants import VISUAL_IMPORT_IMAGE_EXT
    if manifest and isinstance(manifest.get("files"), list):
        files = [os.path.join(folder, os.path.basename(str(f))) for f in manifest["files"]]
        missing = [os.path.basename(f) for f in files if not os.path.isfile(f)]
        if missing:
            raise VisualError(f"from_workspace: frames.json lists missing frames ({', '.join(missing[:3])}).")
        return files
    return sorted(os.path.join(folder, n) for n in os.listdir(folder)
                  if os.path.splitext(n)[1].lower() in VISUAL_IMPORT_IMAGE_EXT
                  and os.path.isfile(os.path.join(folder, n)) and not n.startswith("."))


def _script_text(folder: str, manifest: Optional[Dict[str, Any]]) -> str:
    from src.constants import VISUAL_IMPORT_SCRIPT_COPY, VISUAL_IMPORT_SCRIPT_KEEP_CHARS
    path = os.path.join(folder, VISUAL_IMPORT_SCRIPT_COPY)
    if not manifest or not os.path.isfile(path):
        return ""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read(VISUAL_IMPORT_SCRIPT_KEEP_CHARS)


# ── decoding (image worker) ───────────────────────────────────────────────

def _side_for(count: int, w: int, h: int, max_side: Optional[int] = None) -> int:
    """Longest side so count x w x h fits the work cap."""
    from src.constants import VISUAL_IMPORT_MAX_SIDE, VISUAL_IMPORT_MAX_WORK_PIXELS, VISUAL_SCENE_MIN_SIDE
    top = int(max_side or VISUAL_IMPORT_MAX_SIDE)
    side = min(top, max(w, h) or top)
    if count and w and h:
        k = (VISUAL_IMPORT_MAX_WORK_PIXELS / (count * w * h)) ** 0.5
        if k < 1:
            side = min(side, int(max(w, h) * k))
            if side < VISUAL_SCENE_MIN_SIDE:
                raise VisualError(f"from_workspace: {count} frames at {w}x{h} are too many to encode; use fewer "
                                  "frames (lower fps) or a shorter clip.")
    return side


def _decode_threads() -> int:
    from src.constants import VISUAL_IMPORT_THREADS
    try:
        cpus = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cpus = os.cpu_count() or 1
    return max(1, min(int(VISUAL_IMPORT_THREADS), cpus))


def _decode_files(files: List[str], tmp: str, max_side: Optional[int] = None, first=None,
                  progress=None) -> Dict[str, Any]:
    """Decode ``files`` into ``tmp`` in batches; ``progress(done)`` after each batch (background decode)."""
    from src.constants import VISUAL_IMPORT_BATCH
    from src.gallery import image_worker
    first = first or image_worker.info(files[0])
    side = _side_for(len(files), int(first.get("width") or 0), int(first.get("height") or 0), max_side)
    size, done, alpha = None, 0, False
    batch = VISUAL_IMPORT_BATCH if progress is None else max(8, min(VISUAL_IMPORT_BATCH, 24))
    from src.constants import VISUAL_IMPORT_RAW_STAGE_BYTES
    w0, h0 = int(first.get("width") or 0), int(first.get("height") or 0)
    k = min(1.0, side / max(1, w0, h0))
    raw = len(files) * (w0 * k) * (h0 * k) * 4 <= VISUAL_IMPORT_RAW_STAGE_BYTES
    for i in range(0, len(files), batch):
        res = image_worker.frames(tmp, paths=files[i:i + batch], max_side=side, raw=raw,
                                  max_frames=batch, start=done, size=size, threads=_decode_threads())
        size = size or (res["width"], res["height"])
        done += int(res["count"])
        alpha = alpha or bool(res.get("alpha"))
        if progress is not None:
            progress(done)
    return {"count": done, "durations": [], "loop": 0, "alpha": alpha,
            "width": size[0] if size else 0, "height": size[1] if size else 0,
            "src_width": int(first.get("width") or 0), "src_height": int(first.get("height") or 0)}


def durations_for(rate: float, n: int) -> List[int]:
    step = 1000.0 / max(1e-6, float(rate))
    return [max(1, int(round((i + 1) * step)) - int(round(i * step))) for i in range(n)]


def _scaled_ms(ms: List[int], k: float) -> List[int]:
    """Frame times scaled by ``k`` (visual-tool fps= on a folder with holds), rounded on the total."""
    out, done = [], 0.0
    for v in ms:
        out.append(max(1, int(round((done + v) * k)) - int(round(done * k))))
        done += v
    return out


def thin_by_time(files: List[str], ms: List[int], max_fps: float) -> Tuple[List[str], List[int]]:
    """Frames sampled at ``max_fps`` by time: the frame showing at each sample is kept (a hold of any length stays,
    a 60 fps run keeps every 2nd frame), its time runs to the next kept frame; the total is kept.
    outis_anim._thin_count mirrors the count."""
    starts, t = [], 0
    for d in ms:
        starts.append(t)
        t += d
    step = 1000.0 / float(max_fps)
    kept: List[int] = []
    first: List[int] = []
    i, k, late = 0, 0, step / 4  # a quarter slot in: rounded ms starts never decide the pick
    while k * step + late < t:
        at = k * step + late
        while i + 1 < len(starts) and starts[i + 1] <= at:
            i += 1
        if not kept or kept[-1] != i:
            kept.append(i)
            first.append(k)
        k += 1
    begins = [int(round(f * step)) for f in first] + [t]
    return [files[j] for j in kept], [max(1, begins[j + 1] - begins[j]) for j in range(len(kept))]


def _decode_animated(path: str, tmp: str, max_frames: int) -> Dict[str, Any]:
    from src.gallery import image_worker
    info = image_worker.info(path)
    count = min(int(info.get("frames") or 1), max_frames)
    side = _side_for(count, int(info.get("width") or 0), int(info.get("height") or 0))
    return image_worker.frames(tmp, path=path, max_side=side, max_frames=max_frames)


def _run_coro(coro):
    """Run ``coro`` to the end on its own loop (callers may sit on a running loop's thread)."""
    out: Dict[str, Any] = {}

    def target():
        try:
            out["v"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001
            out["e"] = exc
    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join()
    if "e" in out:
        raise out["e"]
    return out["v"]


def video_command(src: str, out_dir: str, fps: float, side: int, max_frames: int) -> str:
    """App-built ffmpeg line (never agent text): frames as PNG into ``out_dir``."""
    import shlex
    vf = f"fps={fps:g},scale='min({side},iw)':'min({side},ih)':force_original_aspect_ratio=decrease"
    return (f"mkdir -p {shlex.quote(out_dir)} && ffmpeg -nostdin -hide_banner -loglevel error -i {shlex.quote(src)} "
            f"-vf {shlex.quote(vf)} -frames:v {int(max_frames)} {shlex.quote(out_dir + '/f_%05d.png')}")


def _video_frames(path: str, tmp: str, fps: float, max_frames: int) -> Dict[str, Any]:
    from src import constants as c
    from src.sandbox.remote_shell import remote_target, run_remote, sandbox_path
    name = os.path.basename(path)
    if not remote_target():
        raise VisualError(f"from_workspace: {name} is a video; videos convert with ffmpeg in the sandbox container "
                          "(the app image has none) and no sandbox is set up here. Give an animated .gif / .webp "
                          "or a frames folder instead.")
    stage = os.path.join(os.path.dirname(path), f".outis-frames-{secrets.token_hex(4)}")
    remote_src, remote_out = sandbox_path(path), sandbox_path(os.path.dirname(path))
    if not remote_src or not remote_out:
        raise VisualError(f"from_workspace: {name} is outside the shared workspace, so the sandbox cannot read it.")
    remote_out = f"{remote_out}/{os.path.basename(stage)}"
    try:
        res = _run_coro(run_remote(video_command(remote_src, remote_out, fps, c.VISUAL_IMPORT_MAX_SIDE, max_frames),
                                   tool="bash", timeout=c.VISUAL_IMPORT_VIDEO_TIMEOUT_SECONDS, pyenv=False))
        if int(res.get("exit_code") or 0) != 0 or not os.path.isdir(stage):
            detail = str(res.get("error") or res.get("output") or "")[-300:]
            raise VisualError(f"from_workspace: ffmpeg could not read {name} in the sandbox ({detail}).")
        files = sorted(os.path.join(stage, n) for n in os.listdir(stage) if n.endswith(".png"))
        if not files:
            raise VisualError(f"from_workspace: {name} gave no frames.")
        out = _decode_files(files, tmp)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    out["durations"] = [int(round(1000 / fps))] * out["count"]
    return out


def _blank(img) -> bool:
    """One flat colour (or fully clear)."""
    ex = img.getextrema()
    if img.mode == "RGBA" and ex[3][1] == 0:
        return True
    return all(hi - lo <= 2 for lo, hi in ex[:3])


class FrameDir:
    """Decoded frames on disk (``f_<n>.png``) until encoded; the folder goes with the object."""

    def __init__(self, count: int = 0):
        self.path = tempfile.mkdtemp(prefix="outis-visual-")
        self.count = count
        self.alpha = True
        self._kept: Dict[int, Any] = {}
        self._bg: Optional[Dict[str, Any]] = None
        self.offset = 0

    def decode_behind(self, run) -> None:
        """Run ``run(progress)`` (the decode) on a thread; ``frame(i)`` waits for frame i. ``run`` returns the
        decode result (its ``alpha`` decides whether an encode that guessed opaque has to run again)."""
        cond = threading.Condition()
        bg: Dict[str, Any] = {"done": 0, "finished": False, "error": None, "result": None, "cond": cond}

        def progress(done):
            with cond:
                bg["done"] = done
                cond.notify_all()

        def target():
            try:
                bg["result"] = run(progress)
            except BaseException as exc:  # noqa: BLE001
                bg["error"] = exc
            finally:
                with cond:
                    bg["finished"] = True
                    cond.notify_all()
        self._bg = bg
        threading.Thread(target=target, daemon=True, name="visual-import-decode").start()

    def wait(self, i: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """Block until frame ``i`` (None = all) is decoded; the decode result when finished."""
        bg = self._bg
        if bg is None:
            return None
        with bg["cond"]:
            while not bg["finished"] and (i is None or bg["done"] <= i):
                bg["cond"].wait(1.0)
        if bg["error"] is not None:
            raise bg["error"]
        return bg["result"]

    def frame(self, i: int):
        """Frame ``i`` (RGBA, or RGB when every frame is opaque); the first few stay decoded for the next
        encode pass."""
        from PIL import Image
        from src.constants import VISUAL_SCENE_PROJECT_AFTER
        hit = self._kept.get(i)
        if hit is not None:
            return hit
        self.wait(i + self.offset)
        out = self.load(i + self.offset).convert("RGBA" if self.alpha else "RGB")
        if i <= VISUAL_SCENE_PROJECT_AFTER + 2:
            self._kept[i] = out
        return out

    def load(self, j: int):
        """File ``j`` as stored: PNG, or raw .rgb / .rgba."""
        import struct
        from PIL import Image
        base = os.path.join(self.path, f"f_{j:05d}")
        for ext, mode in (("rgb", "RGB"), ("rgba", "RGBA")):
            if os.path.exists(f"{base}.{ext}"):
                with open(f"{base}.{ext}", "rb") as fh:
                    w, h = struct.unpack("<II", fh.read(8))
                    return Image.frombytes(mode, (w, h), fh.read())
        with Image.open(base + ".png") as im:
            return im.convert(im.mode if im.mode in ("RGB", "RGBA") else "RGBA")

    def size(self) -> Tuple[int, int]:
        self.wait(self.offset)
        return self.load(self.offset).size

    def drop_lead(self, k: int) -> None:
        if k > 0:
            self._kept.clear()
            self.offset += k
            self.count -= k

    def close(self) -> None:
        self._kept.clear()
        if self._bg is not None and not self._bg["finished"]:
            try:
                self.wait()
            except BaseException:  # noqa: BLE001
                pass
        shutil.rmtree(self.path, ignore_errors=True)

    def __del__(self):
        self.close()


def prepare_frames(fields: Dict[str, Any], *, owner: Optional[str], session_id: Optional[str]
                   ) -> Tuple[Dict[str, Any], Dict[str, Any], str]:
    """(render fields with ``_frames`` / ``_durations``, stored fields, note)."""
    from src import constants as c
    fields = dict(fields or {})
    source = str(fields.get("from_workspace") or fields.get("source") or "").strip()
    path = resolve(source, owner, session_id, stored=str(fields.get("path") or ""),
                   stored_session=fields.get("session_id"))
    kind = kind_of(path)
    try:
        fps = float(fields["fps"]) if fields.get("fps") not in (None, "") else None
    except (TypeError, ValueError):
        raise VisualError("fps must be a number.")
    if fps is not None and not 0 < fps <= c.VISUAL_SCENE_MAX_FPS:
        raise VisualError(f"fps must be above 0 and at most {c.VISUAL_SCENE_MAX_FPS}.")
    max_frames = int(c.VISUAL_SCENE_MAX_FRAMES)
    note, script = "", ""
    notes: List[str] = []
    rate_override = None
    script_path = ""
    if kind == "script":
        script_path = path
        path = frames_for_script(path)
        kind = "dir"
    manifest = _manifest(path) if kind == "dir" else None
    store = FrameDir()
    tmp = store.path
    try:
        if kind == "dir":
            files = _frame_files(path, manifest)
            if not files:
                raise VisualError(f"from_workspace: {os.path.basename(path)} has no frame images "
                                  f"({', '.join(c.VISUAL_IMPORT_IMAGE_EXT)}).")
            from src.gallery import image_worker
            manim = (manifest or {}).get("made_with") == "manim"
            src_rate = float((manifest or {}).get("fps") or 0)
            ms = (manifest or {}).get("durations_ms")
            ms = [max(1, int(v)) for v in ms] if isinstance(ms, list) and len(ms) == len(files) else None
            if ms and fps is not None and src_rate > 0:
                ms = _scaled_ms(ms, src_rate / fps)
            elif fps is not None:
                ms = None
            if manim and fps is None and src_rate > c.VISUAL_IMPORT_MANIM_MAX_FPS:
                total = len(files)
                files, ms = thin_by_time(files, ms or durations_for(src_rate, total), c.VISUAL_IMPORT_MANIM_MAX_FPS)
                rate_override = float(c.VISUAL_IMPORT_MANIM_MAX_FPS)
                if 1 < len(files) < total:
                    notes.append(f"{src_rate:g} fps Manim frames kept at {rate_override:g} fps ({len(files)} of "
                                 f"{total} frames; the .mp4 keeps them all)")
            if len(files) > max_frames:
                way = ("render with fps=30 or a shorter scene, or use the .mp4 in edit_video" if manim else
                       "fewer frames or a lower fps, or make it a video")
                raise VisualError(f"from_workspace: {len(files)} frames; the limit is {max_frames} ({way}).")
            first = image_worker.info(files[0])
            side_max = c.VISUAL_IMPORT_MANIM_MAX_SIDE if manim else None
            fw, fh = int(first.get("width") or 0), int(first.get("height") or 0)
            side = _side_for(len(files), fw, fh, side_max)
            if fw and fh and side < max(fw, fh):
                k = side / max(fw, fh)
                notes.append(f"frames scaled from {fw}x{fh} to {max(1, round(fw * k))}x{max(1, round(fh * k))}")
            store.decode_behind(lambda progress: _decode_files(files, tmp, side_max, first, progress))
            store.wait(0)
            guess = store.load(0).mode in ("RGBA", "LA")
            got = {"count": len(files), "durations": ms or [], "loop": 0, "alpha": guess}
            script = _script_text(path, manifest)
        elif kind == "image":
            got = _decode_animated(path, tmp, max_frames)
            if got.get("total", 1) > max_frames:
                note = f"Kept the first {max_frames} of {got['total']} frames."
        elif kind == "video":
            got = _video_frames(path, tmp, fps or float(c.VISUAL_IMPORT_DEFAULT_FPS), max_frames)
        elif kind == "spec":
            raise VisualError("from_workspace: a .json spec is read as a spec (any make tool), not as frames.")
        else:
            raise VisualError(f"from_workspace: {os.path.basename(path)} is not {accepted()}.")
    except BaseException:
        store.close()
        raise
    store.count = int(got["count"])
    store.alpha = bool(got.get("alpha", True))
    if not store.count:
        store.close()
        raise VisualError(f"from_workspace: {os.path.basename(path)} gave no frames.")
    n = store.count
    rate = fps or rate_override or float((manifest or {}).get("fps") or c.VISUAL_IMPORT_DEFAULT_FPS)
    durations = got.get("durations") or []
    if len(durations) != n or not all(durations) or (fps is not None and kind != "dir"):
        durations = durations_for(rate, n)
    if (manifest or {}).get("made_with") == "manim" and n > 1:
        lead = 0
        try:
            while lead < min(n - 1, int(rate * 2)) and _blank(store.frame(lead)):
                lead += 1
        except Exception:  # noqa: BLE001
            lead = 0
        if lead:
            store.drop_lead(lead)
            durations = [sum(durations[:lead + 1])] + durations[lead + 1:]
            n = store.count
            what = "frame" if lead == 1 else f"{lead} frames"
            notes.append(f"the blank first {what} of the Manim scene became a hold on its first drawing")
    if kind == "dir" and n > 1:
        try:
            from PIL import Image
            from src.gallery import frame_checks
            picks = sorted({n // 4, n // 2, (3 * n) // 4, n - 1} - {0})
            samples = []
            for i in picks:
                with Image.open(files[i + store.offset]) as im:
                    samples.append(im.convert("RGBA"))
            notes += frame_checks.notes(store.frame(0), samples, (manifest or {}).get("made_with") == "manim")
        except Exception:  # noqa: BLE001
            pass
    if notes:
        joined = "; ".join(notes)
        note = (note + " " + joined[:1].upper() + joined[1:] + ".").strip()
    loop = fields.get("loop", (manifest or {}).get("loop", True))
    title = str(fields.get("title") or (manifest or {}).get("title") or "")
    alt = str(fields.get("alt") or (manifest or {}).get("alt") or "")
    is_manim = (manifest or {}).get("made_with") == "manim"
    if not alt and n > 1:
        notes_alt = ("no alt text given: call again with alt describing what happens (e.g. \"(x+1)^2 expands, "
                     "then a parabola flattens\"), or pass alt= to manim_render / Frames")
        note = (note + " " + notes_alt[:1].upper() + notes_alt[1:] + ".").strip()
    render = {**{k: v for k, v in fields.items() if not k.startswith("_")},
              "_frames": store, "_durations": durations, "loop": loop, "title": title, "alt": alt,
              "_name": os.path.basename(script_path or path), "_lossy": kind == "video" or is_manim,
              "_scene": str((manifest or {}).get("scene") or "") if is_manim else ""}
    if is_manim:
        render["_qualities"] = c.VISUAL_IMPORT_MANIM_QUALITIES
        mp4 = path[:-len(".frames")] + ".mp4" if path.endswith(".frames") else ""
        if mp4 and os.path.isfile(mp4):
            render["_mp4_bytes"] = os.path.getsize(mp4)
            render["_mp4"] = os.path.basename(mp4)
    stored = {k: v for k, v in fields.items() if not k.startswith("_") and k != "script"}
    stored.update({"from_workspace": source or stored.get("from_workspace") or "", "path": path})
    if session_id and not stored.get("session_id"):
        stored["session_id"] = session_id
    if script_path:
        stored["script_path"] = script_path
    if script:
        stored["script"] = script
    summary = f"Read {os.path.basename(script_path or path)}: {n} frame(s)"
    if n > 1:
        summary += f", {sum(durations) / 1000:g}s"
    return render, stored, (summary + ". " + note).strip()


def _encode(store: "FrameDir", fmt: str, durations: List[int], loop, lossy_first: bool, pick=None,
            qualities=None) -> bytes:
    """Stream the frames from disk (decoded a few ahead, encoded in parallel): lossless up to
    VISUAL_SCENE_LOSSY_ABOVE (given up once the size projection passes it), then lossy WebP qualities,
    VisualError over the cap (setting image_visual_max_mb, scene.output_cap)."""
    import io
    from src.constants import VISUAL_SCENE_LOSSY_ABOVE, VISUAL_SCENE_LOSSY_QUALITIES, VISUAL_SCENE_PROJECT_AFTER
    from src.constants import VISUAL_WEBP_ANIM_FAST_WORK
    from src.gallery.visuals.encode import FrameWriter, TooBig, encode_still, prefetch
    from src.gallery.visuals.scene import _mb, output_cap
    cap = output_cap()
    first = store.frame(0)
    passes = [] if lossy_first and fmt == "webp" else [(True, 85, cap if fmt == "png" else min(cap, VISUAL_SCENE_LOSSY_ABOVE))]
    if fmt == "webp":
        passes += [(False, q, cap) for q in (qualities or VISUAL_SCENE_LOSSY_QUALITIES)]
    method = 4 if store.count * first.width * first.height <= VISUAL_WEBP_ANIM_FAST_WORK else 0
    reached = 0
    for k, (lossless, quality, limit) in enumerate(passes):
        last = k == len(passes) - 1
        if store.count == 1:
            data = encode_still(first, fmt, lossless=lossless, quality=quality)
            if len(data) <= limit:
                return data
            reached = len(data)
            continue
        buf = io.BytesIO()
        w = FrameWriter(buf, fmt, first.size, alpha=store.alpha, loop=loop, lossless=lossless, quality=quality,
                        method=method, max_bytes=limit)
        try:
            at = 0
            for i, frame in enumerate(prefetch(store.frame, store.count)):
                if pick is not None:
                    pick.see(i, frame, at, durations[i])
                at += durations[i]
                w.add(frame, durations[i])
                if not last and w.flushed > VISUAL_SCENE_PROJECT_AFTER:
                    guess = w.projected(store.count)
                    if guess is not None and guess > limit * 1.25:
                        w._cancel()
                        raise TooBig(guess)
            w.close()
            return buf.getvalue()
        except TooBig as big:
            reached = big.written
    raise VisualError(f"The {'animation' if store.count > 1 else 'image'} is over {_mb(cap)} MB (reached "
                      f"{_mb(reached)} MB): fewer frames, lower fps or smaller frames. Cap: Settings > Roles > Image > Options > Advanced > "
                      f"Max visual size ({_mb(cap)} MB).")


def render_frames_kind(fields: Dict[str, Any], fmt: str):
    """Free kind ``frames`` -> Visual (fields from ``prepare_frames``)."""
    from src.gallery.visuals import Visual
    from src.gallery.visuals.encode import norm_format
    store = fields.get("_frames")
    if not isinstance(store, FrameDir) or not store.count:
        raise VisualError("from_workspace: no frames loaded (the source was not read for this owner).")
    n = store.count
    durations = list(fields.get("_durations") or [])[:n]
    out_fmt = "webp" if fmt in ("svg", "both") else norm_format(fmt)
    from src.gallery.visuals.scene import _PosterPick
    pick = _PosterPick({"poster": fields.get("poster")}, store.alpha) if n > 1 else None
    try:
        w, h = store.size()
        data = _encode(store, out_fmt, durations, fields.get("loop", True), bool(fields.get("_lossy")), pick,
                           fields.get("_qualities"))
        done = store.wait()
        if done and done.get("alpha") and not store.alpha:
            store.alpha = True
            store._kept.clear()
            pick = _PosterPick({"poster": fields.get("poster")}, True) if n > 1 else None
            data = _encode(store, out_fmt, durations, fields.get("loop", True), bool(fields.get("_lossy")), pick,
                           fields.get("_qualities"))
    finally:
        store.close()
    name = str(fields.get("_name") or "workspace")
    scene_name = str(fields.get("_scene") or "")
    alt = str(fields.get("alt") or "") or (
        (f"Manim animation ({scene_name}), {sum(durations) / 1000:g}s" if scene_name else
         f"Animation from {name}: {n} frames, {sum(durations) / 1000:g}s") if n > 1 else f"Image from {name}")
    notes: List[str] = []
    src_mp4 = int(fields.get("_mp4_bytes") or 0)
    if src_mp4 and n > 1 and len(data) > 5 * src_mp4:
        notes.append(f"the Gallery {out_fmt.upper()} is {len(data) / 1024 ** 2:.1f} MB, {len(data) / src_mp4:.0f}x "
                     f"{fields.get('_mp4')} ({src_mp4 / 1024:.0f} KB): for a video use the .mp4 as an edit_video "
                     "clip; here lower fps or size (fps: 15) for a smaller loop")
    out = Visual(template="frames", width=w, height=h, alt=alt[:400], theme=str(fields.get("theme") or "dark"),
                 style="classic", raster=data, fmt=out_fmt, frames=n, duration_ms=sum(durations) if n > 1 else 0,
                 notes=notes)
    if out_fmt == "png":
        out.png = data
    out.title = str(fields.get("title") or "") or _source_title(scene_name, name)
    if pick is not None:
        out.poster_ms = pick.ms()
    return out


def _source_title(scene_name: str, name: str) -> str:
    """An untitled import's Gallery name: the Manim scene ("Pendulum Scene"), else the script / folder / file stem
    ("wave.frames" -> "Wave"); was "Frames", "Frames 2" ..."""
    import re
    if scene_name:
        return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", scene_name).strip()
    stem = os.path.basename(str(name or "").rstrip("/"))
    for ext in (".frames", ".py", ".gif", ".webp", ".apng", ".png", ".mp4", ".webm", ".mov", ".json", ".svg"):
        if stem.lower().endswith(ext):
            stem = stem[: -len(ext)]
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    return stem[:1].upper() + stem[1:] if stem and stem != "workspace" else ""


# ── an .svg file served as itself (free kind svg_file) ────────────────────

_SMIL_DUR = re.compile(r"\bdur\s*=\s*[\"']\s*([\d.]+)\s*(ms|s|min)?\s*[\"']", re.I)
_CSS_DUR = re.compile(r"animation(?:-duration)?\s*:[^;}\"]*?([\d.]+)(ms|s)\b", re.I)
_UNIT_MS = {"ms": 1.0, "s": 1000.0, "min": 60000.0, None: 1000.0, "": 1000.0}


def svg_facts(text: str) -> Dict[str, Any]:
    """{width, height, animated, duration_ms} of checked SVG text (longest SMIL dur / CSS duration; 0 unknown)."""
    import xml.etree.ElementTree as ET
    from src.gallery.visuals.svgraw import SMIL, _local
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", text).strip()
    root = ET.fromstring(body)
    smil = any(isinstance(el.tag, str) and _local(el.tag)[1] in SMIL for el in root.iter())
    animated = smil or "@keyframes" in text
    durs = [float(n) * _UNIT_MS[(u or "").lower() or None] for n, u in _SMIL_DUR.findall(text) if n.strip(".")]
    durs += [float(n) * _UNIT_MS[u.lower()] for n, u in _CSS_DUR.findall(text) if n.strip(".")]

    def num(v):
        m = re.match(r"^\s*([\d.]+)\s*(px)?\s*$", str(v or ""))
        return float(m.group(1)) if m and m.group(1).strip(".") else 0.0
    w, h = num(root.get("width")), num(root.get("height"))
    box = [float(x) for x in re.split(r"[\s,]+", str(root.get("viewBox") or "").strip()) if x][:4] \
        if root.get("viewBox") else []
    if (not w or not h) and len(box) == 4 and box[2] > 0 and box[3] > 0:
        w, h = (w or (h * box[2] / box[3] if h else box[2])), (h or (w * box[3] / box[2] if w else box[3]))
    ms = int(max(durs)) if animated and durs else 0
    if animated:
        try:
            from src.gallery.visuals.svgfreeze import Frozen
            ms = int(round(Frozen(text).duration * 1000)) or ms
        except Exception:  # noqa: BLE001  # a file the evaluator cannot read keeps the plain longest duration
            pass
    return {"width": int(round(w or 300)), "height": int(round(h or 150)), "animated": bool(animated),
            "duration_ms": ms}


def prepare_svg(fields: Dict[str, Any], *, owner: Optional[str], session_id: Optional[str]
                ) -> Tuple[Dict[str, Any], Dict[str, Any], str]:
    """(render fields, stored fields, note) of free kind ``svg_file``: the workspace .svg checked (no script,
    on*, foreignObject or outside refs; SMIL and CSS animation kept), its text stored with the spec so the
    Gallery poster and exports never read the workspace again."""
    from src import constants as c
    from src.gallery.visuals.svgraw import sanitise
    fields = dict(fields or {})
    source = str(fields.get("from_workspace") or "").strip()
    text = fields.get("svg") if isinstance(fields.get("svg"), str) and fields.get("svg").strip() else None
    name = os.path.basename(str(fields.get("path") or source) or "drawing.svg")
    if text is None:
        path = resolve(source, owner, session_id, stored=str(fields.get("path") or ""),
                       stored_session=fields.get("session_id"))
        if os.path.getsize(path) > c.VISUAL_IMPORT_SVG_MAX_BYTES:
            raise VisualError(f"from_workspace: {os.path.basename(path)} is over "
                              f"{c.VISUAL_IMPORT_SVG_MAX_BYTES // 1024 ** 2} MB; simplify it.")
        with open(path, "rb") as fh:
            raw = fh.read()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise VisualError(f"from_workspace: {os.path.basename(path)} is not UTF-8 text.")
        fields["path"] = path
        name = os.path.basename(path)
    sanitise(text, f"from_workspace {name}", animated=True, max_bytes=c.VISUAL_IMPORT_SVG_MAX_BYTES)
    facts = svg_facts(text)
    stored = {k: v for k, v in fields.items() if not str(k).startswith("_") and k != "svg"}
    stored.update({"from_workspace": source or stored.get("from_workspace") or "", "svg": text})
    if session_id and not stored.get("session_id"):
        stored["session_id"] = session_id
    render = {**{k: v for k, v in fields.items() if not str(k).startswith("_")}, "svg": text, "_name": name,
              "_facts": facts}
    what = (f"animated ({facts['duration_ms'] / 1000:g}s)" if facts["duration_ms"] else "animated") \
        if facts["animated"] else "still"
    return render, stored, f"Read {name}: {facts['width']}x{facts['height']} SVG, {what}, served as the file itself."


def render_svg_kind(fields: Dict[str, Any], fmt: str):
    """Free kind ``svg_file`` -> Visual: the checked SVG text itself (fmt svg / auto), or its still poster
    (rsvg-convert draws the file without its animation: the state at 0 s when the file writes that state as plain
    attributes, as Outis's own animated SVGs do; fmt webp / png: Gallery thumbnail, vision, video clip)."""
    from src.gallery.visuals import Visual
    from src.gallery.visuals.encode import norm_format
    text = str(fields.get("svg") or "")
    if not text.strip():
        raise VisualError("from_workspace: no SVG loaded (the file was not read for this owner).")
    facts = fields.get("_facts") or svg_facts(text)
    name = str(fields.get("_name") or "drawing.svg")
    alt = str(fields.get("alt") or "") or (f"Animated SVG from {name}" if facts["animated"] else f"SVG from {name}")
    title = str(fields.get("title") or "") or _source_title("", name)
    w, h = facts["width"], facts["height"]
    if fmt in ("svg", "auto", "both"):
        out = Visual(template="svg_file", width=w, height=h, alt=alt[:400], theme=str(fields.get("theme") or "dark"),
                     style="classic", raster=text.encode("utf-8"), fmt="svg",
                     frames=2 if facts["animated"] else 1, duration_ms=facts["duration_ms"])
        out.svg = text
    else:
        import io
        from PIL import Image
        from src.gallery.visuals.svgraw import rasterise
        from src.gallery.visuals.encode import encode_still
        out_fmt = norm_format(fmt)
        with Image.open(io.BytesIO(rasterise(text))) as im:
            still = im.convert("RGBA")
        data = encode_still(still, out_fmt, lossless=True, quality=90)
        out = Visual(template="svg_file", width=still.width, height=still.height, alt=alt[:400],
                     theme=str(fields.get("theme") or "dark"), style="classic", raster=data, fmt=out_fmt,
                     frames=1, duration_ms=0)
        if out_fmt == "png":
            out.png = data
    out.title = title
    return out


def describe() -> str:
    from src import constants as c
    return (
        "from_workspace=<path in the workspace>: the make tool reads it itself (never copy data or JSON into the call).\n"
        "- .svg: shown as the file itself (no script, on* handlers, foreignObject or outside links; CSS keyframes "
        f"and SMIL play), up to {c.VISUAL_IMPORT_SVG_MAX_BYTES // 1024 ** 2} MB; the Gallery keeps a still poster.\n"
        "- .json: a saved spec ({scene}, {recipe}, {template, fields}, {spec}, or a bare scene with elements / states); "
        "a field values file (outis_anim export_field, or any .json / .csv / .tsv of frames with recipe=field) is read "
        "by the field recipe as its source.\n"
        "- frames folder: PNG / WebP / JPEG frames in name order, or outis_anim's <name>.frames/ (frames.json gives "
        f"fps, per-frame holds, title, alt). fps re-times (holds scale with it); default {c.VISUAL_IMPORT_DEFAULT_FPS}.\n"
        "- .gif / .webp / .apng / .png: converted to WebP (every frame, timings kept).\n"
        f"- {' / '.join(c.VISUAL_IMPORT_VIDEO_EXT)}: frames extracted by ffmpeg in the sandbox at fps "
        f"(default {c.VISUAL_IMPORT_DEFAULT_FPS}); refused when no sandbox is set up. For edited videos use edit_video.\n"
        "- .py: the frames its last run wrote (outis_anim.Frames records the script). draw_custom never runs code: "
        "run the script with the python tool first.\n"
        f"Limits: {c.VISUAL_SCENE_MAX_FRAMES} frames, {c.VISUAL_SCENE_MAX_FPS} fps, frames scaled to "
        f"{c.VISUAL_IMPORT_MAX_SIDE}px longest side, output cap from Settings (lossy WebP above it).\n"
        "Sandbox helper outis_anim (python tool): Frames(name, fps=12, loop=True, title, alt) as out: out.add(img, "
        "hold=1) (PIL image, numpy array, matplotlib figure) -> <name>.frames/ + frames.json + script.py; "
        "SpriteSheet(path, cols=, rows= | frame_w=, frame_h=)[i] / .frame(i) wraps; ease(t, kind) (linear, in, out, "
        "in_out, sine, step, back, bounce, expo), lerp(a, b, t), tween(a, b, t, kind); colour_scale(palette|[colours], lo, "
        "hi, mode fixed|log|symmetric, centre)(v) -> RGBA, scale_bounds(values, mode, ...) -> (lo, hi), "
        "colourise(array, palette, ...) -> RGBA array (palettes = the visual tools': viridis, magma, inferno, plasma, "
        "cividis, turbo, blues, greens, greys, coolwarm, rdbu, brbg, piyg, spectral); new_canvas(w, h, bg); "
        "to_image(obj); Frames(..., count=N, preview=[0, 2.5, 299] | True) draws only those frames (loop over "
        "out.indices() / out.render(draw)) and writes <name>.preview.png, one sheet for one inspect_media look; "
        "contact_sheet(images | \"x.frames\", pick=, cols=) builds that grid from any frames.\n"
        "Values over time: rec = simulate(state, step_fn, steps, every=1) runs state = step_fn(state, k) (None = "
        "changed in place) and records copies (rec.frames, rec.steps); rec.export(name, dt=seconds per step, **field "
        "options) / export_field(name, frames, times=simulation times, frame_labels, ...) writes <name>.field.json "
        "(times become frame labels, playback spreads frames over duration; up to 241 frames, 256x256 cells) -> "
        "from_workspace draws it as a field recipe. A .csv / .tsv of frames works too (with recipe field). "
        "outis_anim.help() prints the whole API. Library references with checked examples: about=pillow, "
        "about=matplotlib, about=numpy (simulations, fields), about=lottie (vector formats), about=outis_anim_reference "
        "(this helper); which code route by level, storyboard from a script, into a video: about=guide_code.\n"
        "Manim (ManimCE + LaTeX in the sandbox): manim_render(script=None (this file), scene=None (the only Scene "
        "class), quality=None (draft 640x360 8 fps | final 1080p 60 fps; default the Visuals setting), fps=None, "
        "transparent=False, out=None (scene name), frames=True, video=True, title, alt, loop=True, timeout=None) -> <out>.frames/ (RGBA PNG + "
        "frames.json; a self.wait() hold is one frame with its time, for from_workspace; the .py collects them too) and <out>.mov (ProRes 4444 with alpha) or "
        "<out>.mp4 (for an edit_video video clip). Call it under if __name__ == \"__main__\": (manim imports the file)."
    )
