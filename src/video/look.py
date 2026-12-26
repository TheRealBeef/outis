"""Frames of a video file at chosen times for the model: ffmpeg in the app when it has one, else in the sandbox
container (the edit_video transport, ``jobs.run_remote``) on the shared workspace; neither = LookError
naming the shell route. Used by inspect_media (video in the app container) and edit_video's preview sheet.

A file the sandbox cannot see (a Gallery video in the vault) is staged for the look in
VIDEO_LOOK_STAGE_FOLDER at the workspace root (hard link, else a copy) and removed after; a time at or past
the end shows the last frame and is said (``notes``); a length ffprobe cannot read (N/A, e.g. a
MediaRecorder WebM) comes from the last video packet."""
from __future__ import annotations

import asyncio
import os
import shlex
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import List, Optional, Tuple

from src import constants as C

LAST_FRAME_BACK = 0.05


class LookError(Exception):
    """No way to draw the video's frames here (message = the exact alternative)."""


def shell_route(path: str, t: float = 1.0, remote: Optional[str] = None) -> str:
    """The bash route an agent can take instead (the sandbox shell has ffmpeg); only with a path the sandbox sees.
    the sandbox path, written under the workspace mount (was /workspace hardcoded)."""
    if remote is None:
        from src.sandbox.remote_shell import sandbox_path
        remote = sandbox_path(str(path))
    if not remote:
        return "copy the file into this chat's workspace folder first, then look at that copy"
    q = shlex.quote(str(remote))
    out = f"{C.WORKSPACE_MOUNT}/look_{t:g}.png"
    return (f"bash: ffmpeg -v error -ss {t:g} -i {q} -frames:v 1 {out} (one per time), then "
            f"inspect_media path={out}")


def _argv(src: str, t: float, out: str, width: int) -> List[str]:
    return ["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, float(t)):.3f}", "-i", src, "-frames:v", "1",
            "-vf", f"scale='min({int(width)},iw)':-2", out]


def _probe_argv(src: str) -> List[str]:
    return ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src]


def _last_packet_argv(src: str) -> List[str]:
    return ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of",
            "csv=p=0", src]


def _seconds(text: str) -> float:
    try:
        v = float(str(text).strip().splitlines()[-1].strip().rstrip(","))
    except (ValueError, IndexError):
        return 0.0
    return v if v > 0 else 0.0


def clamp_times(times: list, dur: float) -> Tuple[List[float], List[str]]:
    """(times to draw, notes): ("%", p) = p percent of ``dur``; a time at or past the end draws the last frame
    and is said."""
    out, notes = [], []
    for t in times:
        if isinstance(t, tuple):
            t = dur * float(t[1]) / 100.0
        if dur > 0 and t > dur - LAST_FRAME_BACK:
            shown = round(max(0.0, dur - LAST_FRAME_BACK), 3)
            if t >= dur:
                notes.append(f"{t:g}s is past the end ({dur:g}s): shown at {shown:g}s")
            out.append(shown)
        else:
            out.append(round(max(0.0, t), 3))
    return out, notes


def _stage(path: Path) -> Tuple[Path, Optional[Path]]:
    """(file the sandbox can read, folder to remove after or None)."""
    from src.sandbox.remote_shell import sandbox_path
    if sandbox_path(str(path)):
        return path, None
    from src.workspace.files import default_root_path
    root = default_root_path()
    if not root:
        raise LookError(f"{path.name} is outside the shared workspace and no workspace is set up; "
                        + shell_route(path, remote=""))
    d = Path(root) / C.VIDEO_LOOK_STAGE_FOLDER / uuid.uuid4().hex[:12]
    d.mkdir(parents=True, exist_ok=True)
    dest = d / ("in" + path.suffix.lower())
    try:
        os.link(path, dest)
    except OSError:
        shutil.copyfile(path, dest)
    from src.video import store
    store._share([str(d.parent), str(d), str(dest)])
    return dest, d


async def frames_at(path: Path, times: List[float], *, width: int = 0, count: int = 0,
                    notes: Optional[List[str]] = None) -> Tuple[float, List[Tuple[float, bytes]], str]:
    """(duration s, [(t, PNG bytes)], where it ran: "app" | "sandbox"). ``times``: seconds or ("%", p); empty:
    ``count`` frames spread over the clip. ``notes`` gets a line per time past the end. LookError when neither the app nor the sandbox can
    run ffmpeg on ``path``."""
    width = int(width or C.VIDEO_LOOK_WIDTH)
    notes = notes if notes is not None else []
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return await asyncio.to_thread(_local, path, times, width, count, notes)
    from src.video import jobs
    from src.sandbox.remote_shell import sandbox_path
    if not jobs.sandbox_ready():
        raise LookError("this server has no ffmpeg and no sandbox container to run it in; " + shell_route(path))
    seen, staged = await asyncio.to_thread(_stage, path)
    try:
        remote_file = sandbox_path(str(seen))
        tmp = seen.parent / f"{C.VIDEO_LOOK_STAGE_FOLDER}-{uuid.uuid4().hex[:10]}"
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            remote_tmp = sandbox_path(str(tmp)) or ""
            if not remote_file or not remote_tmp:
                raise LookError(shell_route(path))
            return await _remote(path, remote_file, remote_tmp, tmp, times, width, count, notes)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        if staged is not None:
            shutil.rmtree(staged, ignore_errors=True)


async def _remote(path: Path, remote_file: str, remote_tmp: str, tmp: Path, times: List[float], width: int,
                  count: int, notes: List[str]) -> Tuple[float, List[Tuple[float, bytes]], str]:
    from src.video import jobs
    mark = "@@outis-look@@"
    q = shlex.quote(remote_file)
    lines = ["umask 0002", f"cd {shlex.quote(remote_tmp)} || exit 1",
             f"d=$({shlex.join(_probe_argv(remote_file))})",
             f'case "$d" in ""|N/A) d=$({shlex.join(_last_packet_argv(remote_file))} | '
             "awk -F, 'NF && $1+0>m{m=$1+0} END{print m+0}');; esac",
             f'echo "{mark}$d"']
    back = f"{LAST_FRAME_BACK:g}"
    want = list(times) if times else [None] * max(1, int(count or C.VIDEO_LOOK_DEFAULT_FRAMES))
    n = len(want)
    for i, t in enumerate(want):
        expr = (f"t=d*({i}+0.5)/{n}" if t is None else f"t=d*{float(t[1]):g}/100" if isinstance(t, tuple)
                else f"t={float(t):.3f}")
        lines.append(f't=$(awk -v d="$d" "BEGIN{{d=d+0; {expr}; if (d>0 && t>d-{back}) t=d-{back}; '
                     f'if (t<0) t=0; print t}}"); echo "{mark}t{i} $t"; '
                     f'ffmpeg -v error -y -ss "$t" -i {q} -frames:v 1 '
                     f"-vf \"scale='min({width},iw)':-2\" f{i:03d}.png || true")
    res = await jobs.run_remote("\n".join(lines) + "\n", timeout=C.VIDEO_LOOK_TIMEOUT_SECONDS)
    text = str(res.get("output") or "")
    dur, got_t = 0.0, {}
    for ln in text.splitlines():
        if not ln.startswith(mark):
            continue
        body = ln[len(mark):].strip()
        if body.startswith("t") and " " in body:
            k, v = body[1:].split(" ", 1)
            try:
                got_t[int(k)] = float(v)
            except ValueError:
                pass
        else:
            dur = _seconds(body)
    if times:
        notes += clamp_times(list(times), dur)[1]
    out = []
    for i in range(n):
        f = tmp / f"f{i:03d}.png"
        if f.is_file() and f.stat().st_size:
            fallback = want[i] if isinstance(want[i], (int, float)) else 0.0
            out.append((float(got_t.get(i, fallback)), f.read_bytes()))
    if not out:
        raise LookError("ffmpeg in the sandbox drew no frames (" + (text.strip()[-300:] or "no output")
                        + "); " + shell_route(path))
    return dur, out, "sandbox"


def _local(path: Path, times: List[float], width: int, count: int, notes: List[str]
           ) -> Tuple[float, List[Tuple[float, bytes]], str]:
    probe = subprocess.run(_probe_argv(str(path)), capture_output=True, text=True,
                           timeout=C.VIDEO_LOOK_TIMEOUT_SECONDS, check=False)
    dur = _seconds(probe.stdout)
    if not dur:
        last = subprocess.run(_last_packet_argv(str(path)), capture_output=True, text=True,
                              timeout=C.VIDEO_LOOK_TIMEOUT_SECONDS, check=False)
        dur = max([_seconds(ln) for ln in last.stdout.splitlines() if ln.strip()] or [0.0])
    if not times:
        n = max(1, int(count or C.VIDEO_LOOK_DEFAULT_FRAMES))
        times = [dur * (i + 0.5) / n for i in range(n)]
    times, said = clamp_times(list(times), dur)
    notes += said
    out = []
    with tempfile.TemporaryDirectory() as td:
        for i, t in enumerate(times):
            dest = Path(td) / f"f{i:03d}.png"
            subprocess.run(_argv(str(path), t, str(dest), width), capture_output=True,
                           timeout=C.VIDEO_LOOK_TIMEOUT_SECONDS, check=False)
            if dest.is_file() and dest.stat().st_size:
                out.append((float(t), dest.read_bytes()))
    if not out:
        raise LookError("ffmpeg drew no frames from " + path.name)
    return dur, out, "app"


def sheet(frames: List[Tuple[float, bytes]], labels: Optional[List[str]] = None) -> bytes:
    """One labelled JPEG contact sheet of PNG frames (preview.contact_sheet)."""
    import io
    from PIL import Image
    from src.gallery.visuals.preview import contact_sheet, secs
    ims, starts = [], []
    for t, png in frames:
        with Image.open(io.BytesIO(png)) as im:
            ims.append(im.convert("RGBA"))
        starts.append(int(round(t * 1000)))
    texts = [f"{secs(ms)} {(labels[i] if labels and i < len(labels) else '')}".strip() for i, ms in enumerate(starts)]
    return contact_sheet(ims, starts, True, texts)
