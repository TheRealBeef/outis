"""edit_video render jobs. One background task per render: stage the sources into a job folder inside the scope
folder (shared workspace, so the sandbox sees it), probe them in the sandbox, build the ffmpeg line
(src/video/ffmpeg.py), run it in the sandbox container over the SSH transport (``remote_shell.run_remote``)
and follow ffmpeg's -progress file. ``preview`` renders small and fast and lands beside the edit list (the
timeline window plays it); ``final`` renders a preview first when the edit list has none yet, then full size
into the Gallery (Videos album) with the edit list kept as its source.

Running window record ``video_render:<job id>`` with progress and a Cancel action (status.job_start
``cancel``). Cancel kills the remote ffmpeg (its pid file) and the local ssh client.

``cancel`` only sets a flag (callable from any thread: the tool's worker thread had no event loop, "no
running event loop"); the job's own task polls it and kills. Each ffmpeg pass has a heartbeat (frame /
out_time from -progress: %, fps, speed, ETA), a stall watchdog (VIDEO_STALL_SECONDS without progress ->
killed, failed with ffmpeg's last log lines) and a time limit scaled to length x size. ``job.json`` in the
job folder keeps the state; one still "running" after a restart reads as ``interrupted``.

INFO / WARNING lifecycle lines (``video job <id> ...``: start, stage, each drawn clip, each ffmpeg pass,
stall, cancel, end with seconds taken), so a stuck render reads from the container log alone."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import math
import os
import re
import shlex
import shutil
import signal
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from src import constants as C
from src.video import ffmpeg as ff
from src.video import sources as srcs
from src.video import store
from src.video.freshness import render_key
from src.video.spec import VideoError, chapters_of, place

logger = logging.getLogger(__name__)

_JOBS: Dict[str, Dict[str, Any]] = {}
_BY_VIDEO: Dict[str, str] = {}
_TASKS: set = set()
_ORPHANS: Dict[str, Dict[str, Any]] = {}
_REAPING: Dict[str, concurrent.futures.Future] = {}
_REAP_LOCK = threading.Lock()
PID_FILE = "ffmpeg.pid"
JOB_FILE = "job.json"
MODES = ("preview", "final")
LIVE_KEYS = ("frame", "fps", "speed", "eta", "quiet", "limit", "step")


class NoSandbox(VideoError):
    def __init__(self):
        super().__init__(C.VIDEO_NO_SANDBOX)

    def text(self) -> str:
        return C.VIDEO_NO_SANDBOX


async def run_remote(script: str, *, timeout: int, on_spawn: Optional[Callable[[int], None]] = None) -> dict:
    """The sandbox transport (tests replace this)."""
    from src.sandbox import remote_shell
    return await remote_shell.run_remote(script, tool="bash", timeout=timeout, on_spawn=on_spawn, raw=True,
                                         pyenv=False)


def sandbox_ready() -> bool:
    from src.sandbox import remote_shell
    return bool(remote_shell.remote_target())


def sandbox_dir(path: Path) -> str:
    from src.sandbox.remote_shell import sandbox_path
    sp = sandbox_path(str(path))
    if not sp:
        raise VideoError("The job folder is not inside the shared workspace, so the sandbox can't see it.")
    return sp


def pass_seconds(built: Dict[str, Any]) -> int:
    """One pass's time limit: VIDEO_PASS_BASE_SECONDS + timeline x VIDEO_PASS_REALTIME_FACTOR x its pixel rate
    against 1080p30, never past the video_render_max_minutes setting."""
    W, H = built.get("size") or (1920, 1080)
    work = float(W) * float(H) * float(built.get("fps") or 30) / (1920 * 1080 * 30)
    want = C.VIDEO_PASS_BASE_SECONDS + float(built.get("duration") or 0) * C.VIDEO_PASS_REALTIME_FACTOR * work
    return int(min(render_seconds(), want))


def render_seconds() -> int:
    try:
        from src.settings.read import setting
        minutes = int(setting("video_render_max_minutes") or C.VIDEO_RENDER_MAX_MINUTES_DEFAULT)
    except Exception:
        minutes = C.VIDEO_RENDER_MAX_MINUTES_DEFAULT
    return max(1, min(minutes, C.VIDEO_RENDER_MAX_MINUTES_LIMIT)) * 60


def script_for(job_dir_remote: str, argv: List[str]) -> str:
    """Remote bash: into the job folder, pid file, then exec the app-built command (every word quoted)."""
    return (f"cd {shlex.quote(job_dir_remote)} || exit 1\numask 0002\necho $$ > {PID_FILE}\n"
            f"exec {shlex.join(argv)} 2> {ff.LOG_FILE}\n")


def _scope_tag(scope) -> str:
    """Scope kind + short id for log lines."""
    return f"{getattr(scope, 'kind', '?')}:{str(getattr(scope, 'id', ''))[:8]}"


def _took(j: Dict[str, Any]) -> float:
    return time.monotonic() - j.get("t0", time.monotonic())


def _tail_line(tail: str) -> str:
    """ffmpeg log tail on one log line, secrets scrubbed, bounded."""
    from core.log_safety import scrub_secrets
    return scrub_secrets(" | ".join(tail.splitlines()))[-1200:] or "(empty)"


def _vkey(scope, vid: str) -> str:
    return f"{scope.key}/{vid}"


def live_job(scope, vid: str) -> Optional[Dict[str, Any]]:
    jid = _BY_VIDEO.get(_vkey(scope, vid))
    j = _JOBS.get(jid or "")
    if j and j["state"] == "running" and _orphaned(j):
        _interrupt(j, "The render's task ended without finishing (the app stopped it)")
    return public(j) if j and j["state"] == "running" else None


def _orphaned(j: Dict[str, Any]) -> bool:
    """The job's task is gone (its loop closed / task finished) while the record still says running."""
    task = j.get("task")
    if task is None:
        return False
    try:
        return task.done() or task.get_loop().is_closed()
    except Exception:  # noqa: BLE001
        return False


def _interrupt(j: Dict[str, Any], why: str) -> None:
    j.update(state="interrupted", ended_at=j.get("ended_at") or time.time(),
             detail=f"{why}; action=render mode={j['mode']} runs it again from the saved edit list.")
    j["error"] = j["detail"]
    if j.get("status_key"):
        from src.app import status
        status.job_end(j["status_key"], "stopped", j["detail"][:300])
    if _BY_VIDEO.get(j.get("vkey")) == j["id"]:
        _BY_VIDEO.pop(j["vkey"], None)
    _save(j)


def _save(j: Dict[str, Any]) -> None:
    """The job's state in its folder (``job.json``), so a restart can tell a render was cut off."""
    d = Path(j["dir"])
    if not d.is_dir():
        return
    keep = {k: j.get(k) for k in ("id", "mode", "state", "phase", "progress", "detail", "error", "video_id",
                                  "owner", "session_id", "spec_hash", "started_at", "ended_at", "gallery_id",
                                  "gallery_url", "note", "final_looks")}
    try:
        (d / JOB_FILE).write_text(json.dumps(keep), encoding="utf-8")
    except OSError:
        logger.debug("video: job file not written", exc_info=True)


def _recover(scope, vid: str) -> None:
    """Job folders of ``vid`` whose job.json still says running but no live job has them (the app restarted
    mid-render) -> ``interrupted`` records (read by status / the timeline)."""
    base = scope.videos_dir() / C.VIDEO_JOBS_FOLDER
    if not base.is_dir():
        return
    for f in base.glob(f"*/{JOB_FILE}"):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or rec.get("video_id") != vid or rec.get("id") in _JOBS \
                or rec.get("id") != f.parent.name:
            continue
        j = {**{k: None for k in ("phase", "detail", "error", "gallery_id", "gallery_url", "preview", "note",
                                  "spec_hash", "session_id", "ended_at", "final_looks")},
             **rec, "scope": scope, "vkey": _vkey(scope, vid), "dir": f.parent, "cancelled": False,
             "progress": int(rec.get("progress") or 0), "started_at": float(rec.get("started_at") or 0),
             "mode": rec.get("mode") if rec.get("mode") in MODES else "preview"}
        _JOBS[j["id"]] = j
        if j.get("state") == "running":
            _interrupt(j, "The app restarted while this render ran")
            _ORPHANS[j["id"]] = j


async def reap(vkey: Optional[str] = None) -> None:
    """Kill the ffmpeg of renders cut off by an app restart (pid file, checked to be that job's ffmpeg in that
    folder), then tidy their folders as interrupted. ``vkey`` = one video's only. Returns only once every
    matching orphan is reaped, also one another caller (a status read) is already reaping: a render never
    starts beside it (was: the second caller found nothing and went ahead)."""
    for jid, j in list(_ORPHANS.items()):
        if vkey is not None and j.get("vkey") != vkey:
            continue
        with _REAP_LOCK:
            other = _REAPING.get(jid)
            mine = None if other is not None else _REAPING.setdefault(jid, concurrent.futures.Future())
        if other is not None:
            try:
                await asyncio.wait_for(asyncio.shield(asyncio.wrap_future(other)), 2 * C.VIDEO_ORPHAN_KILL_SECONDS)
            except asyncio.TimeoutError:
                logger.debug("video: orphan reap by another caller still running", exc_info=True)
            continue
        try:
            try:
                await asyncio.wait_for(_kill(j), C.VIDEO_ORPHAN_KILL_SECONDS)
            except Exception:  # noqa: BLE001
                logger.debug("video: orphan kill failed", exc_info=True)
            await asyncio.to_thread(_cleanup, j)
        finally:
            with _REAP_LOCK:
                _ORPHANS.pop(jid, None)
                _REAPING.pop(jid, None)
            if not mine.done():
                mine.set_result(None)


def _reap_soon(vkey: str) -> None:
    """Start ``reap`` from sync code (a route's worker thread or the loop)."""
    if not any(j.get("vkey") == vkey for j in _ORPHANS.values()):
        return
    from core.off_loop import home_loop, spawn
    try:
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is not None:
            spawn(reap(vkey), keep=_TASKS)
        elif home_loop() is not None:
            asyncio.run_coroutine_threadsafe(reap(vkey), home_loop())
        else:
            spawn(reap(vkey), thread_fallback=True)
    except Exception:  # noqa: BLE001
        logger.debug("video: orphan reap not started", exc_info=True)


def last_job(scope, vid: str) -> Optional[Dict[str, Any]]:
    try:
        _recover(scope, vid)
        _reap_soon(_vkey(scope, vid))
    except Exception:  # noqa: BLE001  # a lookup never fails on old job folders
        logger.debug("video: job recovery failed", exc_info=True)
    best = None
    for j in _JOBS.values():
        if j["vkey"] == _vkey(scope, vid) and (best is None or j["started_at"] > best["started_at"]):
            best = j
    return public(best) if best else None


def get(job_id: str, owner: Optional[str]) -> Optional[Dict[str, Any]]:
    j = _JOBS.get(str(job_id or ""))
    if not j or (j["owner"] or None) != (owner or None):
        return None
    return public(j)


def public(j: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: j.get(k) for k in ("id", "mode", "state", "phase", "progress", "detail", "error", "video_id",
                                 "gallery_id", "gallery_url", "preview", "started_at", "ended_at", "spec_hash",
                                 "note", "cancelled", "stalled", "final_looks", *LIVE_KEYS)}
    if j.get("state") == "running" and j.get("last_beat"):
        out["quiet"] = int(max(0.0, time.monotonic() - j["last_beat"]))
    out["cancelled"] = bool(j.get("cancelled"))
    return out


def start(scope, vid: str, *, mode: str = "preview", owner: Optional[str] = None,
          session_id: Optional[str] = None) -> Dict[str, Any]:
    """Start a render of the scope's video ``vid`` (current edit list on disk). Returns the job (``already``
    when one runs for this video)."""
    if mode not in MODES:
        raise VideoError(f"mode is preview or final, not {mode!r}", head="Render not started")
    if not sandbox_ready():
        raise NoSandbox()
    cur = store.read(scope, vid)
    if cur is None:
        raise VideoError(f"No edit list {vid!r} here yet; save one first (edit_video action=save).")
    if cur.get("error"):
        raise VideoError(cur["error"])
    live = live_job(scope, vid)
    if live:
        return {**live, "already": True}
    try:
        _recover(scope, vid)
    except Exception:  # noqa: BLE001
        logger.debug("video: job recovery failed", exc_info=True)
    jid = uuid.uuid4().hex[:12]
    job_dir = scope.videos_dir(create=True) / C.VIDEO_JOBS_FOLDER / jid
    job = {"id": jid, "mode": mode, "state": "running", "phase": "stage", "progress": 0, "detail": "",
           "error": None, "video_id": vid, "owner": owner or scope.owner, "scope": scope, "vkey": _vkey(scope, vid),
           "dir": job_dir, "spec": cur["spec"], "spec_hash": render_key(scope, cur),
           "session_id": session_id or scope.session_id,
           "started_at": time.time(), "ended_at": None, "cancelled": False, "ssh_pid": None, "stalled": None,
           "gallery_id": None, "gallery_url": None, "preview": None}
    from src.app import status
    title = (cur["spec"].get("title") or vid)[:80]
    href = (f"#open=video&project={scope.id}&video={vid}" if scope.kind == "project"
            else f"#open=video&chat={scope.id}&video={vid}")
    job["status_key"] = status.job_start(C.VIDEO_STATUS_KIND, jid, job["owner"], title=f"Video: {title}",
                                         base=C.VIDEO_STATUS_LABELS["stage"], href=href,
                                         session_id=job["session_id"] or None,
                                         cancel=lambda: cancel(jid, job["owner"], by="window"))
    _JOBS[jid] = job
    _BY_VIDEO[job["vkey"]] = jid
    try:
        job_dir.mkdir(parents=True, exist_ok=True)
        store._share([str(job_dir)])
    except OSError:
        pass
    _save(job)
    while len(_JOBS) > 100:
        old = next(iter(_JOBS))
        if _JOBS[old]["state"] == "running":
            break
        _JOBS.pop(old)
    from core.off_loop import spawn
    job["t0"] = time.monotonic()
    from collections import Counter
    from src.video.spec import size_of
    kinds = Counter()
    for tr in cur["spec"].get("tracks") or []:
        kinds[tr.get("kind") or "?"] += len(tr.get("clips") or [])
    W, H, fps = size_of(cur["spec"], mode == "preview")
    logger.info("video job %s start: mode=%s scope=%s video=%s %dx%d %s fps clips %s", jid, mode,
                _scope_tag(scope), vid, W, H, fps, " ".join(f"{k}={n}" for k, n in sorted(kinds.items())) or "none")
    job["task"] = spawn(_run(job), keep=_TASKS)
    _ping(job)
    return public(job)


def cancel(job_id: str, owner: Optional[str], *, by: str = "caller") -> Optional[Dict[str, Any]]:
    """Ask the job to stop (any thread, no event loop needed: its task polls the flag, kills ffmpeg and ends the
    job ``stopped``). The job as it is now; ``wait_end`` gives its end state. ``by``: who asked (tool, route,
    window), for the log."""
    j = _JOBS.get(str(job_id or ""))
    if not j or (j["owner"] or None) != (owner or None) or j["state"] != "running":
        return None
    if _orphaned(j):
        _interrupt(j, "The render's task ended without finishing (the app stopped it)")
        return public(j)
    if not j["cancelled"]:
        logger.info("video job %s cancel asked by %s: phase %s at %s%%, %.0f s in", j["id"], by, j.get("phase"),
                    j.get("progress"), _took(j))
    j["cancelled"] = True
    _ping(j)
    return public(j)


async def wait_end(job_id: str, owner: Optional[str], timeout: float) -> Optional[Dict[str, Any]]:
    loop = asyncio.get_running_loop()
    end = loop.time() + max(0.0, float(timeout))
    while True:
        j = get(job_id, owner)
        if j is None or j["state"] != "running" or loop.time() >= end:
            return j
        await asyncio.sleep(0.1)


async def wait_step(job_id: str, owner: Optional[str], timeout: float) -> Optional[Dict[str, Any]]:
    """The job once it ends or reaches its next phase (a milestone), or as it is after ``timeout`` s."""
    loop = asyncio.get_running_loop()
    end = loop.time() + max(0.0, float(timeout))
    first = get(job_id, owner)
    phase = (first or {}).get("phase")
    while True:
        j = get(job_id, owner)
        if j is None or j["state"] != "running" or j.get("phase") != phase or loop.time() >= end:
            return j
        await asyncio.sleep(C.JOB_STATUS_WAIT_POLL_SECONDS)


def kill_script(pid: int, remote_dir: Optional[str]) -> str:
    """Stop ffmpeg ``pid`` in the sandbox: only while it is that job's process (its working folder is the job
    folder, or, unreadable, its name is ffmpeg: a pid reused after a sandbox restart is left alone); TERM,
    then KILL if it is still there after ~3 s."""
    pid = int(pid)
    guard = ""
    if remote_dir:
        q = shlex.quote(remote_dir)
        guard = (f'w=$(readlink /proc/{pid}/cwd 2>/dev/null); d=$(cd {q} 2>/dev/null && pwd -P)\n'
                 f'if [ -n "$w" ]; then [ "$w" = "$d" ] || exit 0; '
                 f'else grep -qx ffmpeg /proc/{pid}/comm 2>/dev/null || exit 0; fi\n')
    else:
        guard = f"grep -qx ffmpeg /proc/{pid}/comm 2>/dev/null || exit 0\n"
    return (f"kill -0 {pid} 2>/dev/null || exit 0\n{guard}kill -TERM {pid} 2>/dev/null\n"
            f"for _ in $(seq 15); do kill -0 {pid} 2>/dev/null || exit 0; sleep 0.2; done\n"
            f"kill -KILL {pid} 2>/dev/null; exit 0\n")


async def _kill(j: Dict[str, Any]) -> None:
    pid_file = Path(j["dir"]) / PID_FILE
    try:
        pid = int(pid_file.read_text().strip()) if pid_file.is_file() else 0
    except (OSError, ValueError):
        pid = 0
    if pid > 1:
        try:
            remote = sandbox_dir(Path(j["dir"]))
        except Exception:  # noqa: BLE001
            remote = None
        try:
            await run_remote(kill_script(pid, remote), timeout=30)
        except Exception:
            logger.debug("video: remote kill failed", exc_info=True)
    if j.get("ssh_pid"):
        try:
            os.killpg(int(j["ssh_pid"]), signal.SIGTERM)
        except (OSError, ProcessLookupError):
            pass


def _ping(j: Dict[str, Any]) -> None:
    try:
        from src.app import live_events
        sc = j["scope"]
        live_events.publish(j["owner"] or "", C.VIDEO_PING_AREA, [sc.key, sc.id, j["video_id"], j["id"]], "job")
    except Exception:
        pass


def _step(j: Dict[str, Any], phase: str, pct: Optional[int] = None, *, force: bool = False) -> None:
    from src.app import status
    j["phase"] = phase
    if pct is not None:
        j["progress"] = max(0, min(100, int(pct)))
    words = C.VIDEO_STATUS_LABELS.get(phase, phase)
    status.job_step(j["status_key"], f"{words} {j['progress']}%" if phase != "stage" else words,
                    count=False, force=force)
    _ping(j)


def _check(j: Dict[str, Any]) -> None:
    if j["cancelled"]:
        raise _Cancelled()


def _say(j: Dict[str, Any], step: str) -> None:
    """What a phase without ffmpeg progress is doing (drawing frames, probing), for status."""
    j["step"] = step
    try:
        from src.app import status
        words = C.VIDEO_STATUS_LABELS.get(j["phase"], j["phase"])
        status.job_step(j["status_key"], f"{words}: {step}", count=False)
    except Exception:  # noqa: BLE001
        pass
    _ping(j)


class _Cancelled(Exception):
    pass


def parse_probe(text: str) -> Dict[str, Any]:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    dur = fmt.get("duration") or (v or {}).get("duration")
    try:
        dur = float(dur) if dur not in (None, "N/A") else None
    except (TypeError, ValueError):
        dur = None
    try:
        st = float(fmt.get("start_time")) if fmt.get("start_time") not in (None, "N/A") else 0.0
    except (TypeError, ValueError):
        st = 0.0
    return {"duration": dur, "has_audio": any(s.get("codec_type") == "audio" for s in streams),
            "has_video": v is not None, "width": (v or {}).get("width"), "height": (v or {}).get("height"),
            "start_time": st if math.isfinite(st) else 0.0}


async def probe_many(job_dir_remote: str, rel_paths: List[str]) -> Dict[str, Dict[str, Any]]:
    """ffprobe each staged file in one remote call; {rel path: probe}."""
    if not rel_paths:
        return {}
    mark = "@@outis-probe@@"
    lines = [f"cd {shlex.quote(job_dir_remote)} || exit 1"]
    for rel in rel_paths:
        lines.append(f"printf '%s\\n' {shlex.quote(mark + rel)}; {shlex.join(ff.probe_argv(rel))} 2>/dev/null || echo '{{}}'")
    res = await run_remote("\n".join(lines) + "\n", timeout=C.VIDEO_PROBE_TIMEOUT_SECONDS)
    if res.get("exit_code") and not res.get("output"):
        raise VideoError("Probing the sources failed: " + str(res.get("error") or res.get("output") or "")[:400])
    out: Dict[str, Dict[str, Any]] = {}
    cur, buf = None, []
    for line in str(res.get("output") or "").splitlines():
        if line.startswith(mark):
            if cur is not None:
                out[cur] = parse_probe("\n".join(buf))
            cur, buf = line[len(mark):], []
        else:
            buf.append(line)
    if cur is not None:
        out[cur] = parse_probe("\n".join(buf))
    return out


async def stage(j: Dict[str, Any]) -> Dict[str, Any]:
    """Job folder with inputs, assets, probes and the placed edit list. Returns {placed, plan}."""
    t0 = time.monotonic()
    logger.info("video job %s stage: start", j["id"])
    out = await _stage(j)
    logger.info("video job %s stage: done in %.1f s, timeline %.1f s, %d staged inputs, %d narration lines",
                j["id"], time.monotonic() - t0, out["placed"]["duration"], len(out["plan"]["inputs"]),
                len(out["plan"]["narration"]))
    return out


async def _stage(j: Dict[str, Any]) -> Dict[str, Any]:
    scope, spec, d = j["scope"], j["spec"], Path(j["dir"])
    (d / "in").mkdir(parents=True, exist_ok=True)
    (d / "assets").mkdir(parents=True, exist_ok=True)
    inputs: Dict[str, Dict[str, Any]] = {}
    # Animation clips read their length from the visual's scene spec or the image's frames (ffprobe gives none
    # for an animated WebP); their frames are drawn per pass (assets), never staged as inputs
    anim_probes = await asyncio.to_thread(srcs.anim_probes, scope, spec)
    anim_probes = {k: v for k, v in anim_probes.items() if not v.get("video")}
    for n, src in enumerate([s for s in _srcs(spec) if s not in anim_probes], 1):
        real = await asyncio.to_thread(srcs.resolve, scope, src)
        rel = f"in/{n:03d}{real.suffix.lower()}"
        await asyncio.to_thread(srcs.stage_file, real, d / rel)
        inputs[src] = {"path": rel}
        secs = await asyncio.to_thread(srcs.animated_seconds, d / rel)
        if secs is not None:
            inputs[src]["animated"] = secs
        _check(j)
    narration: Dict[str, str] = {}
    probes_extra: Dict[str, Dict[str, Any]] = {}
    lipsync: Dict[str, Dict[str, Any]] = {}
    words: Dict[str, Any] = {}
    wants_lips = srcs.uses_lipsync(spec)
    for tr in spec["tracks"]:
        for c in tr["clips"]:
            if tr["kind"] == "audio" and c.get("narration"):
                data, ext = await asyncio.to_thread(srcs.narration_audio, c)
                rel = f"assets/tts_{c['id']}.{ext}"
                (d / rel).write_bytes(data)
                narration[c["id"]] = rel
                secs = srcs.wav_seconds(data)
                if secs:
                    probes_extra["tts:" + c["id"]] = {"duration": secs}
                if c.get("captions", True):
                    words[c["id"]] = await asyncio.to_thread(srcs.narration_words, c)
                if wants_lips:
                    lipsync[c["id"]] = await asyncio.to_thread(srcs.narration_lipsync, c, data, secs)
            _check(j)
    _share_tree(d)
    remote = sandbox_dir(d)
    _say(j, "probing the sources")
    need = [v["path"] for v in inputs.values()] + [r for cid, r in narration.items()
                                                  if "tts:" + cid not in probes_extra]
    tp = time.monotonic()
    probed = await probe_many(remote, need)
    logger.info("video job %s stage: probed %d files in %.1f s", j["id"], len(need), time.monotonic() - tp)
    _check(j)
    probes: Dict[str, Dict[str, Any]] = {**probes_extra, **anim_probes}
    for src, info in inputs.items():
        p = probed.get(info["path"]) or {}
        if info.get("animated") is not None:
            p = {**p, "duration": info["animated"], "has_video": True, "has_audio": False}
        info.update(has_audio=bool(p.get("has_audio")), has_video=bool(p.get("has_video")),
                    width=p.get("width"), height=p.get("height"),
                    start_time=p.get("start_time") or 0.0)
        probes[src] = p
    for cid, rel in narration.items():
        if "tts:" + cid not in probes and probed.get(rel):
            probes["tts:" + cid] = probed[rel]
    for src, info in inputs.items():
        if not probes[src]:
            raise VideoError(f"src {src!r}: ffprobe could not read it (not a media file?)")
    spec, src_notes = source_ranges(spec, probes)
    placed = place(spec, probes)
    from src.video.spec import trimmed_note
    from src.video.spec import hold_note
    lines = [x for x in (*src_notes, *crop_notes(placed, inputs), trimmed_note(placed), hold_note(placed),
                         *cut_narration_notes(placed, probes)) if x]
    if lines:
        j["note"] = ". ".join(lines) + "."
    if placed.get("unknown"):
        raise VideoError(unknown_lengths(placed))
    if placed["duration"] > C.VIDEO_MAX_SECONDS:
        raise VideoError(f"The timeline runs {placed['duration'] / 60:.1f} min; at most {C.VIDEO_MAX_SECONDS // 60}.")
    if placed["duration"] < 0.04:
        raise VideoError("The timeline is empty (0 s): no clip has any length; check in / out against the sources.")
    secs = {cid: (probes.get("tts:" + cid) or {}).get("duration") for cid in narration}
    return {"placed": placed, "plan": {"inputs": inputs, "narration": narration, "lipsync": lipsync,
                                       "narration_secs": secs, "words": words},
            "remote": remote}


def source_ranges(spec: Dict[str, Any], probes: Dict[str, Dict[str, Any]]) -> tuple:
    """(edit list, notes) with each video / audio clip's in / out checked against its probed source: ``in`` at or
    past the end is an error (the clip would be 0 s, or black); ``out`` past the end is cut to the source's
    end, with a note."""
    import copy as _copy
    out = _copy.deepcopy(spec)
    errs: List[str] = []
    notes: List[str] = []
    for tr in out.get("tracks") or []:
        if tr["kind"] not in ("video", "audio"):
            continue
        for c in tr["clips"]:
            src_len = (probes.get(c.get("src") or "") or {}).get("duration")
            if c.get("narration") or src_len is None:
                continue
            pin = float(c.get("in") or 0.0)
            if pin >= float(src_len) - 0.04:
                errs.append(f"clip {c['id']}: in {pin:g} s is at or past the end of {c['src']} "
                            f"({float(src_len):.2f} s long)")
            elif c.get("out") is not None and float(c["out"]) > float(src_len) + 0.04:
                notes.append(f"clip {c['id']}: out {float(c['out']):g} s is past the end of {c['src']} "
                             f"({float(src_len):.2f} s); it ends there")
                c["out"] = round(float(src_len), 4)
    if errs:
        raise VideoError(errs)
    return out, notes


def crop_notes(placed: Dict[str, Any], inputs: Dict[str, Dict[str, Any]]) -> List[str]:
    """A crop box that reaches past its source is cut to it; say so."""
    from src.video import placement as P
    out = []
    for tr in placed.get("tracks") or []:
        for c in tr["clips"]:
            info = inputs.get(c.get("src") or "") or {}
            if not c.get("crop") or not info.get("width") or not info.get("height"):
                continue
            sw, sh = float(info["width"]), float(info["height"])
            cr, got = c["crop"], P.crop_px(c, (sw, sh))
            asked = {k: P.U.value(k, cr[k], (sw, sh)) for k in ("x", "y", "w", "h") if cr.get(k) is not None}
            if got and any(abs(asked[k] - v) > 0.5 for k, v in zip(("x", "y", "w", "h"), got) if k in asked):
                out.append(f"clip {c['id']}: crop reaches past its {int(sw)}x{int(sh)} source; cut to "
                           f"{int(got[2])}x{int(got[3])} at {int(got[0])},{int(got[1])}")
    return out


def cut_narration_notes(placed: Dict[str, Any], probes: Dict[str, Dict[str, Any]]) -> List[str]:
    """A narration line longer than its clip is cut there."""
    out = []
    for tr in placed.get("tracks") or []:
        for c in tr["clips"]:
            spoken = (probes.get("tts:" + c["id"]) or {}).get("duration") if c.get("narration") else None
            if spoken and float(spoken) > float(c["dur"]) + 0.05:
                out.append(f"narration {c['id']} speaks {float(spoken):.1f} s but its clip lasts {c['dur']:.1f} s; "
                           "it is cut there (leave duration out, or make it longer)")
    return out


def unknown_lengths(placed: Dict[str, Any]) -> str:
    """The error for clips whose length is not known, naming the field to set."""
    ids = placed.get("unknown") or []
    return ("No length for clip" + ("s " if len(ids) > 1 else " ") + ", ".join(ids) + "; "
            + "; ".join(f"set duration: {C.VIDEO_DEFAULT_IMAGE_SECONDS:g} on clip {i}" for i in ids)
            + " (seconds), or out (end time in the source, seconds) on a video / audio clip.")


def _srcs(spec: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for tr in spec["tracks"]:
        for c in tr["clips"]:
            s = c.get("src")
            if s and not (tr["kind"] == "animation" and c.get("visual")) and s not in out:
                out.append(s)
    return out


def _share_tree(d: Path) -> None:
    paths = [str(p) for p in d.rglob("*")]
    store._share([str(d), *paths])


def _title_avoid(scope, placed: Dict[str, Any], c: Dict[str, Any]) -> Dict[str, Any]:
    """An overlay title card (inline transparent title_card, no ``avoid`` of its own) gets the subject boxes of the
    animation clips under it while it shows, so its plate keeps clear of them; unknown subjects leave the
    clip as it is (the title keeps its default band)."""
    from src.video.placement import frame_of
    vis = c.get("visual")
    if not c.get("_overlay") or not isinstance(vis, dict) or vis.get("avoid") is not None \
            or str(vis.get("recipe") or "").lower() not in ("title_card", "title"):
        return c
    s0 = float(c.get("start") or 0.0)
    s1 = float(c.get("end") or (s0 + float(c.get("dur") or 5.0)))
    boxes: List[List[float]] = []
    for tr in placed.get("tracks") or []:
        if tr.get("kind") != "animation":
            continue
        for b in tr.get("clips") or []:
            if b is c or b.get("_overlay") or b.get("id") == c.get("id"):
                continue
            b0 = float(b.get("start") or 0.0)
            b1 = float(b.get("end") or b0)
            if b1 <= s0 or b0 >= s1:
                continue
            size: List[float] = []
            shares = srcs.subject_boxes(scope, b, max(0.0, s0 - b0), s1 - b0, size)
            boxes += _boxes_on_title(shares, b, size, c, frame_of(placed), vis)
    return {**c, "visual": {**vis, "avoid": boxes}} if boxes else c


def _boxes_on_title(shares: List[List[float]], under: Dict[str, Any], under_size: List[float],
                    title: Dict[str, Any], frame, vis: Dict[str, Any]) -> List[List[str]]:
    """Subject boxes (shares of the under clip's own picture) through that clip's placement into the authoring
    frame, then into the title clip's own picture, as "NN%" of it (the title card reads avoid in its own
    frame's px / "NN%")."""
    from src.video import placement as P
    if not shares or len(under_size) != 2:
        return []
    ub = P.clip_box(under, under_size, frame)
    tw = float(vis.get("width") or C.VISUAL_FRAME_DEFAULT[0])
    th = float(vis.get("height") or C.VISUAL_FRAME_DEFAULT[1])
    tb = P.clip_box(title, (tw, th), frame)
    out = []
    for x0, y0, x1, y1 in shares:
        fx0, fx1 = (ub["left"] + v * ub["w"] for v in (x0, x1))
        fy0, fy1 = (ub["top"] + v * ub["h"] for v in (y0, y1))
        px = [(v - tb["left"]) / max(1e-6, tb["w"]) * 100 for v in (fx0, fx1)]
        py = [(v - tb["top"]) / max(1e-6, tb["h"]) * 100 for v in (fy0, fy1)]
        out.append([f"{px[0]:.2f}%", f"{py[0]:.2f}%", f"{px[1]:.2f}%", f"{py[1]:.2f}%"])
    return out


async def assets(j: Dict[str, Any], placed: Dict[str, Any], plan: Dict[str, Any], *, preview: bool) -> None:
    """Text / caption PNGs and animation frames at this pass's size; chapters file."""
    from src.video.placement import frame_of
    from src.video.spec import size_of
    d = Path(j["dir"])
    W, H, _fps = size_of(placed, preview)
    tag = "p" if preview else "f"
    ta = time.monotonic()
    texts: Dict[str, str] = {}
    anims: Dict[str, Dict[str, Any]] = plan.get("anims") or {}
    captions: List[Dict[str, Any]] = []
    cues: List[Any] = []
    inputs = plan.get("inputs") or {}
    cap_boxes: List[tuple] = []
    for tr in placed["tracks"]:
        for c in tr["clips"]:
            if tr["kind"] == "text":
                rel = f"assets/text_{tag}_{c['id']}.png"
                cut: List[str] = []
                png = await asyncio.to_thread(srcs.text_png, c, W, H, j["owner"], frame_of(placed), cut)
                (d / rel).write_bytes(png)
                texts[c["id"]] = rel
                if c.get("style") == "caption" and not tr.get("hidden"):
                    box = await asyncio.to_thread(_alpha_box, png)
                    if box:
                        cap_boxes.append((c["start"], c["end"], c["id"], box))
                for line in cut:
                    if line not in (j.get("note") or ""):
                        j["note"] = ((j.get("note") or "") + " " + line + ".").strip()
            elif tr["kind"] in ("image", "video") and (inputs.get(c.get("src") or "") or {}).get("animated"):
                info = inputs[c["src"]]
                dest = d / "assets" / f"anim_{tag}_{c['id']}"
                data = await asyncio.to_thread((d / info["path"]).read_bytes)
                anims[c["id"]] = await _drawing(j, dest, srcs.image_frames, data, dest, c["id"], _fps,
                                                clip=c["id"], size=f"{W}x{H} {_fps} fps")
                anims[c["id"]].update(_frame_size(d, anims[c["id"]]["pattern"]))
                _note(j, anims[c["id"]].get("note"))
            elif tr["kind"] == "animation" and c.get("src") in inputs:
                pass
            elif tr["kind"] == "animation":
                _say(j, f"drawing animation clip {c['id']} at {W}x{H}")
                lines = srcs.lipsync_lines(placed, plan.get("lipsync") or {}, c)
                from src.gallery.visuals.soundsync import MARKERS
                from src.video.markers import for_clip
                mtok = MARKERS.set(for_clip(placed, c))
                c = await asyncio.to_thread(_title_avoid, j["scope"], placed, c)
                from src.gallery.visuals.blocks import PLACEMENT_NOTES
                placed_notes: List[str] = []
                ntok = PLACEMENT_NOTES.set(placed_notes)
                dest = d / "assets" / f"anim_{tag}_{c['id']}"
                try:
                    anims[c["id"]] = await _drawing(j, dest, srcs.animation_frames, j["scope"], c, dest, lines,
                                                    (W, H), _fps, lambda: bool(j["cancelled"]),
                                                    clip=c["id"], size=f"{W}x{H} {_fps} fps",
                                                    total=int(round(float(c.get("duration") or 0) * float(_fps))))
                finally:
                    MARKERS.reset(mtok)
                    PLACEMENT_NOTES.reset(ntok)
                anims[c["id"]].update(_frame_size(d, anims[c["id"]]["pattern"]))
                _note(j, anims[c["id"]].get("note"))
                for pn in dict.fromkeys(placed_notes):
                    line = f"{c['id']}: {pn}."
                    if line not in (j.get("note") or ""):
                        j["note"] = ((j.get("note") or "") + " " + line).strip()
            elif tr["kind"] == "audio" and c.get("narration") and c.get("captions", True) and not tr.get("muted"):
                cues += [(c, k, ch) for k, ch in enumerate(srcs.caption_chunks(
                    c["narration"], c["start"], c["dur"], spoken=(plan.get("narration_secs") or {}).get(c["id"]),
                    words=(plan.get("words") or {}).get(c["id"])), 1)]
            _check(j)
    over = [(c["start"], c["end"], c["id"], anims[c["id"]]["box"]) for tr in placed["tracks"]
            if tr["kind"] == "animation" for c in tr["clips"]
            if c.get("_overlay") and (anims.get(c["id"]) or {}).get("box")] + cap_boxes
    cap_ids = {b[2] for b in cap_boxes}
    moved: List[str] = []
    for c, k, ch in cues:
        rel = f"assets/cap_{tag}_{c['id']}_{k}.png"
        on = [o for o in over if o[0] < ch["start"] + ch["dur"] and o[1] > ch["start"]]
        png, where = await asyncio.to_thread(srcs.caption_png, {"text": ch["text"], "font": c.get("caption_font"),
                                                                "style": c.get("caption_style") or "caption"}, W, H,
                                             j["owner"], [o[3] for o in on], frame_of(placed))
        if where in ("top", "none"):
            what = ", ".join(o[2] for o in on)
            moved.append(f"Caption {ch['start']:.1f}-{ch['start'] + ch['dur']:.1f} s "
                         + ("moved to the top" if where == "top" else "overlaps")
                         + (f": caption clip {what} shows there" if cap_ids & {o[2] for o in on}
                            else f": {what} covers the bottom of the frame"))
        png, at = await asyncio.to_thread(_trim_png, png)
        (d / rel).write_bytes(png)
        captions.append({"start": ch["start"], "dur": ch["dur"], "path": rel, **at})
    line = ("; ".join(moved) + " (give that clip a duration that ends before the narration to keep captions "
            "at the bottom).") if moved else ""
    if line and line not in (j.get("note") or ""):
        j["note"] = ((j.get("note") or "") + " " + line).strip()
    plan.update(texts=texts, anims=anims, captions=captions)
    chs = chapters_of(placed)
    if chs and not preview:
        (d / "assets" / "chapters.txt").write_text(ff.chapters_metadata(chs, placed["duration"]), encoding="utf-8")
        plan["chapters"] = "assets/chapters.txt"
    else:
        plan["chapters"] = None
    _share_tree(d)
    logger.info("video job %s %s: assets ready in %.1f s (%d text, %d drawn clips, %d captions)", j["id"],
                j.get("phase"), time.monotonic() - ta, len(texts), len(anims), len(captions))


def _note(j: Dict[str, Any], line: Optional[str]) -> None:
    if line and line not in (j.get("note") or ""):
        j["note"] = ((j.get("note") or "") + " " + line.rstrip(".") + ".").strip()


def _alpha_box(png: bytes) -> Optional[List[int]]:
    import io
    from PIL import Image
    try:
        with Image.open(io.BytesIO(png)) as im:
            b = im.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox() if im.mode == "RGBA" else None
    except Exception:  # noqa: BLE001
        return None
    return list(b) if b else None


def _drawn(dest: Path) -> int:
    """Frames written so far to a drawing folder."""
    try:
        return sum(1 for e in os.scandir(dest) if e.name.endswith(".png"))
    except OSError:
        return 0


async def _drawing(j: Dict[str, Any], dest: Path, fn, *args, clip: str = "", size: str = "", total: int = 0):
    """Frame drawing on a thread that a cancel interrupts: the job stops at once and the frames folder goes; engine
    drawing also checks the job's cancel between frames (render_rgba_frames), other drawing fails at its
    next frame write (it holds no other resource). Start / end / cancel lines name the clip."""
    clip = clip or dest.name
    jid, phase = j.get("id", "?"), j.get("phase")
    t0 = time.monotonic()
    logger.info("video job %s %s: drawing clip %s%s", jid, phase, clip, f" at {size}" if size else "")
    j.update(frame=None, fps=None, speed=None, eta=None)
    fut = asyncio.ensure_future(asyncio.to_thread(fn, *args))
    while True:
        done, _p = await asyncio.wait({fut}, timeout=C.VIDEO_PROGRESS_POLL_SECONDS)
        if not done and not j["cancelled"]:
            _draw_beat(j, dest, clip, total, t0)
        if done and not j["cancelled"]:
            res = fut.result()
            logger.info("video job %s %s: drew clip %s, %s frames in %.1f s%s", jid, phase, clip,
                        (res or {}).get("frames"), time.monotonic() - t0,
                        f" ({res['drawn_by']})" if isinstance(res, dict) and res.get("drawn_by") else "")
            return res
        if j["cancelled"]:
            fut.add_done_callback(lambda f: f.cancelled() or f.exception())
            shutil.rmtree(dest, ignore_errors=True)
            logger.info("video job %s %s: drawing clip %s cancelled after %.1f s", jid, phase, clip,
                        time.monotonic() - t0)
            raise _Cancelled()


def _draw_beat(j: Dict[str, Any], dest: Path, clip: str, total: int, t0: float) -> None:
    """Frames drawn so far, rate and time left, as the job's heartbeat (a long full-size drawing read as stuck: the
    status kept the previous pass's frame count)."""
    n = _drawn(dest)
    took = time.monotonic() - t0
    rate = n / took if n and took > 0 else None
    left = int((total - n) / rate) if rate and total and n < total else None
    j["last_beat"] = time.monotonic()
    of = f" of {total}" if total else ""
    _say(j, f"drawing clip {clip}: frame {n}{of}" + (f", about {max(1, round(left / 60))} min left" if left else ""))


def _frame_size(d: Path, pattern: str) -> Dict[str, Any]:
    """{width, height} of an animation clip's first frame ({} when unreadable)."""
    from PIL import Image
    try:
        with Image.open(d / (pattern % 1)) as im:
            return {"width": im.width, "height": im.height}
    except Exception:  # noqa: BLE001
        return {}


def _trim_png(png: bytes) -> tuple:
    """A full-frame transparent caption PNG cut to its drawn box -> (png, {x, y}); the graph overlays it there. A
    frame the size of the text, not of the video: every caption's first frame is held from the start
    (overlay needs it), 40 of them at 1080p were ~1 GB."""
    import io
    from PIL import Image
    try:
        with Image.open(io.BytesIO(png)) as im:
            im.load()
            box = im.getchannel("A").getbbox() if im.mode == "RGBA" else None
            if not box:
                return png, {}
            x0, y0 = box[0] - box[0] % 2, box[1] - box[1] % 2
            x1, y1 = min(im.width, box[2] + box[2] % 2), min(im.height, box[3] + box[3] % 2)
            buf = io.BytesIO()
            im.crop((x0, y0, x1, y1)).save(buf, "PNG")
    except Exception:  # noqa: BLE001
        return png, {}
    return buf.getvalue(), {"x": x0, "y": y0}


def read_progress(path: Path) -> Dict[str, Any]:
    """The last block of ffmpeg's -progress file -> {frame, fps, out_time (s), speed, end}; {} before the first
    block."""
    try:
        text = path.read_text(errors="replace")[-4000:]
    except OSError:
        return {}
    out: Dict[str, Any] = {}
    for key, val in re.findall(r"^(frame|fps|out_time_us|out_time_ms|speed|progress)=(\S*)$", text, re.M):
        if key in ("out_time_us", "out_time_ms"):
            if re.fullmatch(r"\d+", val):
                out["out_time"] = int(val) / 1e6
        elif key == "frame" and val.isdigit():
            out["frame"] = int(val)
        elif key == "fps":
            try:
                out["fps"] = round(float(val), 1)
            except ValueError:
                pass
        elif key == "speed" and val.endswith("x"):
            try:
                out["speed"] = float(val[:-1])
            except ValueError:
                pass
        elif key == "progress":
            out["end"] = val == "end"
    return out


def log_tail(d: Path, lines: int = C.VIDEO_LOG_TAIL_LINES) -> str:
    """The last lines of the pass's ffmpeg log (stderr)."""
    try:
        text = (Path(d) / ff.LOG_FILE).read_text(errors="replace")[-8000:]
    except OSError:
        return ""
    return "\n".join([ln for ln in text.splitlines() if ln.strip()][-lines:])


def _beat(j: Dict[str, Any], p: Dict[str, Any], total: float, samples: List, now: float) -> int:
    """Heartbeat fields from one progress read; -> percent."""
    secs = float(p.get("out_time") or 0.0)
    samples.append((now, secs))
    while len(samples) > 2 and now - samples[1][0] >= 10.0:
        samples.pop(0)
    t0, s0 = samples[0]
    speed = (secs - s0) / (now - t0) if now - t0 >= 2.0 else p.get("speed")
    j.update(frame=p.get("frame"), fps=p.get("fps"), speed=round(speed, 2) if speed else None)
    j["eta"] = int((total - secs) / speed) if speed and speed > 0.001 and secs < total else None
    return int(min(99, secs * 100 / max(total, 0.01)))


async def run_pass(j: Dict[str, Any], built: Dict[str, Any], remote: str, phase: str) -> Path:
    """One ffmpeg pass in the sandbox. Heartbeat from -progress, stall watchdog, scaled time limit, cancel polled
    here (the kill runs on this task's loop)."""
    from core.off_loop import spawn
    d = Path(j["dir"])
    (d / ff.GRAPH_FILE).write_text(built["graph"], encoding="utf-8")
    prog = d / ff.PROGRESS_FILE
    for f in (prog, d / ff.LOG_FILE, d / built["out"]):
        f.unlink(missing_ok=True)
    _share_tree(d)
    limit = pass_seconds(built)
    total = float(built["duration"])
    j.update(step=None, frame=None, fps=None, speed=None, eta=None, limit=limit, last_beat=time.monotonic())
    _step(j, phase, 0, force=True)

    def spawned(pid: int) -> None:
        j["ssh_pid"] = pid

    logger.info("video job %s %s pass: ffmpeg start %dx%d %s fps, %.1f s timeline, limit %d s", j["id"], phase,
                built["size"][0], built["size"][1], built.get("fps"), total, limit)
    task = asyncio.ensure_future(run_remote(script_for(remote, built["argv"]), timeout=limit, on_spawn=spawned))
    t0 = j["last_beat"] = time.monotonic()
    mark, killed_at, why, samples = None, None, None, []
    p: Dict[str, Any] = {}
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=C.VIDEO_PROGRESS_POLL_SECONDS)
            now = time.monotonic()
            p = read_progress(prog) or p
            key = (p.get("frame"), p.get("out_time"))
            if p and key != mark:
                mark, j["last_beat"] = key, now
                pct = _beat(j, p, total, samples, now)
                if pct != j["progress"]:
                    _step(j, phase, pct)
            if killed_at is None:
                finishing = p.get("end") or float(p.get("out_time") or 0) >= total - 0.5
                if j["cancelled"]:
                    why = "cancel"
                    logger.info("video job %s %s pass: cancelled at %s%% (frame %s, %.0f s in); killing ffmpeg",
                                j["id"], phase, j["progress"], p.get("frame"), now - t0)
                elif not finishing and now - j["last_beat"] >= C.VIDEO_STALL_SECONDS:
                    why = "stall"
                    logger.warning("video job %s %s pass: stalled, no ffmpeg progress for %d s at %s%% (frame %s, "
                                   "%.1f of %.1f s, %.0f s in); killing. ffmpeg log: %s", j["id"], phase,
                                   C.VIDEO_STALL_SECONDS, j["progress"], p.get("frame"),
                                   float(p.get("out_time") or 0), total, now - t0, _tail_line(log_tail(d)))
                if why:
                    killed_at = now
                    spawn(_kill(j), keep=_TASKS)
            elif now - killed_at >= C.VIDEO_KILL_GRACE_SECONDS:
                logger.warning("video job %s %s pass: sandbox call still open %d s after the kill; dropped",
                               j["id"], phase, C.VIDEO_KILL_GRACE_SECONDS)
                task.cancel()
                break
    finally:
        if not task.done():
            task.cancel()
    res = {} if task.cancelled() else task.result()
    j["ssh_pid"] = None
    _check(j)
    out = d / built["out"]
    if why == "stall":
        tail = log_tail(d)
        j["stalled"] = {"after": C.VIDEO_STALL_SECONDS, "progress": j["progress"], "frame": p.get("frame"),
                        "at": p.get("out_time")}
        where = (f"at {j['progress']}% (frame {p.get('frame')}, {float(p.get('out_time') or 0):.1f} s of "
                 f"{total:.1f} s)" if p else "before the first frame")
        raise VideoError(f"Stalled: ffmpeg made no progress for {C.VIDEO_STALL_SECONDS} s {where} and was stopped. "
                         f"The {phase} pass is {built['size'][0]}x{built['size'][1]} at {built.get('fps')} fps; "
                         "a smaller preset or fewer overlapping clips is lighter on the sandbox."
                         + (f" ffmpeg's last lines:\n{tail}" if tail else " ffmpeg logged nothing."))
    if res.get("exit_code") or not out.is_file():
        tail = log_tail(d)
        logger.warning("video job %s %s pass: ffmpeg failed after %.1f s, exit %s at %s%%. ffmpeg log: %s", j["id"],
                       phase, time.monotonic() - t0, res.get("exit_code"), j["progress"], _tail_line(tail))
        err = tail or str(res.get("error") or res.get("output") or "").strip()
        if res.get("exit_code") == 124:
            err = (f"The {phase} pass ran past its time limit ({limit // 60} min for {total:.0f} s at "
                   f"{built['size'][0]}x{built['size'][1]}; the cap is Settings > Agent Tools > Long runs) at "
                   f"{j['progress']}%." + (f" ffmpeg's last lines:\n{tail}" if tail else ""))
        raise VideoError("ffmpeg failed: " + (err[-1200:] or f"exit {res.get('exit_code')}, no output file"))
    size = out.stat().st_size
    logger.info("video job %s %s pass: ffmpeg done in %.1f s, exit %s, frame %s, output %.1f MB", j["id"], phase,
                time.monotonic() - t0, res.get("exit_code"), p.get("frame"), size / 1024 ** 2)
    j["out_bytes"] = size
    if size >= C.VIDEO_MAX_OUTPUT_BYTES:
        raise VideoError(f"The render reached the {C.VIDEO_MAX_OUTPUT_BYTES // 1024 ** 3} GB limit and was cut; "
                         "shorten it, or pick a smaller preset.")
    return out


async def _run(j: Dict[str, Any]) -> None:
    from src.app import status
    scope, vid = j["scope"], j["video_id"]
    state, detail = "done", ""
    try:
        await reap(j["vkey"])  # Never beside an earlier render still running
        staged = await stage(j)
        placed, plan, remote = staged["placed"], staged["plan"], staged["remote"]
        passes = ["preview"]
        if j["mode"] == "final":
            have = store.preview_path(scope, vid)
            meta = _preview_meta(scope, vid)
            passes = ["final"] if have and meta.get("spec_hash") == j["spec_hash"] else ["preview", "final"]
        for phase in passes:
            preview = phase == "preview"
            _step(j, phase, 0, force=True)
            _save(j)
            await assets(j, placed, plan, preview=preview)
            built = ff.build(placed, plan, preview=preview)
            out = await run_pass(j, built, remote, phase)
            if preview:
                dest = scope.videos_dir() / C.VIDEO_PREVIEW_NAME.format(vid=vid, fmt=placed.get("format") or "mp4")
                for fmt in C.VIDEO_FORMATS:
                    (scope.videos_dir() / C.VIDEO_PREVIEW_NAME.format(vid=vid, fmt=fmt)).unlink(missing_ok=True)
                shutil.move(str(out), dest)
                (scope.videos_dir() / C.VIDEO_PREVIEW_META_NAME.format(vid=vid)).write_text(json.dumps(
                    {"spec_hash": j["spec_hash"], "duration": placed["duration"],
                     "looks": look_times(placed, built["fps"])}), encoding="utf-8")
                j["preview"] = f"/api/video/preview?{_scope_query(scope)}&video={vid}&v={j['spec_hash']}"
                detail = "Preview ready"
                _ping(j)
            else:
                W, H = built["size"]
                row = await asyncio.to_thread(
                    srcs.store_video, j["owner"], out, name=j["spec"].get("title") or vid, spec=j["spec"],
                    session_id=j["session_id"] or None,
                    meta={"scope": scope.public(), "video_id": vid, "width": W, "height": H,
                          "duration": placed["duration"], "spec_hash": j["spec_hash"]})
                from src.vault.gallery import stable_url
                j["gallery_id"], j["gallery_url"] = row.id, stable_url(row.id)
                _note_final(scope, vid, j)
                j["final_looks"] = look_times(placed, built["fps"])
                detail = f"In the Gallery (Videos): {row.vault_path}"
        j["progress"] = 100
    except _Cancelled:
        state, detail = "stopped", "Cancelled"
    except asyncio.CancelledError:
        state = "interrupted"
        detail = f"The render was cut off (the app stopped it); action=render mode={j['mode']} runs it again."
        j["error"] = detail
        try:
            await asyncio.wait_for(_kill(j), C.VIDEO_ORPHAN_KILL_SECONDS)
        except BaseException:  # noqa: BLE001
            _ORPHANS[j["id"]] = j
        raise
    except VideoError as exc:
        state, detail = "failed", "; ".join(exc.errors)
        j["error"] = detail
    except Exception as exc:  # noqa: BLE001  # the record must end
        logger.error("video render failed", exc_info=True)
        state, detail = "failed", f"{type(exc).__name__}: {exc}"
        j["error"] = detail
    finally:
        j.update(eta=None, last_beat=None)
        try:
            if state == "interrupted":
                _tidy(j, scope, state)
            else:
                await asyncio.to_thread(_tidy, j, scope, state)
        except Exception:  # noqa: BLE001
            logger.debug("video: job cleanup failed", exc_info=True)
        j["state"], j["detail"], j["ended_at"] = state, detail, time.time()
        _log_end(j, state, detail)
        status.job_end(j["status_key"], "stopped" if state == "interrupted" else state,
                       detail.splitlines()[0][:300] if detail else "")
        if _BY_VIDEO.get(j["vkey"]) == j["id"]:
            _BY_VIDEO.pop(j["vkey"], None)
        _save(j)
        _ping(j)


def _log_end(j: Dict[str, Any], state: str, detail: str) -> None:
    """The job's end line."""
    took, first = _took(j), (detail.splitlines()[0][:300] if detail else "")
    if state == "done":
        size = j.get("out_bytes")
        logger.info("video job %s done in %.1f s: mode=%s%s", j["id"], took, j["mode"],
                    f", output {size / 1024 ** 2:.1f} MB" if size else "")
    elif state == "stopped":
        logger.info("video job %s stopped (cancelled) in %.1f s during %s", j["id"], took, j.get("phase"))
    else:
        logger.warning("video job %s %s after %.1f s during %s at %s%%: %s", j["id"], state, took, j.get("phase"),
                       j.get("progress"), first)


def _tidy(j: Dict[str, Any], scope, state: Optional[str] = None) -> None:
    _cleanup(j, state)
    _prune(scope)


def _cleanup(j: Dict[str, Any], state: Optional[str] = None) -> None:
    """A cancelled job's folder goes (partial output, frames); a finished, failed or interrupted one keeps only its
    log, graph, progress and job.json. ``state`` = the one it is ending with (default its current one)."""
    d = Path(j["dir"])
    state = state or j["state"]
    if not d.is_dir():
        return
    if state == "stopped":
        shutil.rmtree(d, ignore_errors=True)
        return
    if state in ("done", "failed", "interrupted"):
        for p in d.iterdir():
            if p.name in (ff.LOG_FILE, JOB_FILE, ff.GRAPH_FILE, ff.PROGRESS_FILE):
                continue
            if p.is_dir() and not p.is_symlink():
                if p.name in ("in", "assets"):
                    shutil.rmtree(p, ignore_errors=True)
            elif p.name == PID_FILE or p.suffix.lower().lstrip(".") in C.VIDEO_FORMATS:
                p.unlink(missing_ok=True)


def _scope_query(scope) -> str:
    return f"project={scope.id}" if scope.kind == "project" else f"chat={scope.id}"


def look_times(placed: Dict[str, Any], fps: float = 30.0) -> List[Dict[str, Any]]:
    """[{"t", "label"}] worth a frame on the preview sheet: each picture clip's start (a cut) a moment in, chapter
    marks and the end; merged when closer than RENDER_REPORT_MIN_PICK_GAP, at most VIDEO_LOOK_MAX_FRAMES
    (spread)."""
    total = float(placed.get("duration") or 0.0)
    cands = []
    for tr in placed.get("tracks") or []:
        if tr.get("kind") == "audio" or tr.get("hidden"):
            continue
        for c in tr.get("clips") or []:
            t0 = float(c.get("start") or 0.0)
            dur = float(c.get("dur") or 0.0)
            cands.append((min(total, t0 + min(0.5, dur / 2)), f"cut {c.get('id') or ''}".strip()))
    for ch in placed.get("chapters") or []:
        if isinstance(ch, dict) and ch.get("t") is not None:
            cands.append((float(ch["t"]), f"chapter {ch.get('title') or ''}".strip()))
    cands.append((max(0.0, total - 1.5 / max(1.0, float(fps or 30))), "end"))
    out: List[Dict[str, Any]] = []
    for t, label in sorted(cands):
        if all(abs(t - o["t"]) >= C.RENDER_REPORT_MIN_PICK_GAP for o in out):
            out.append({"t": round(t, 3), "label": label})
    if len(out) > C.VIDEO_LOOK_MAX_FRAMES:
        step = (len(out) - 1) / (C.VIDEO_LOOK_MAX_FRAMES - 1)
        out = [out[round(i * step)] for i in range(C.VIDEO_LOOK_MAX_FRAMES)]
    return out


def _preview_meta(scope, vid: str) -> Dict[str, Any]:
    try:
        return json.loads((scope.videos_dir() / C.VIDEO_PREVIEW_META_NAME.format(vid=vid)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def preview_meta(scope, vid: str) -> Dict[str, Any]:
    return _preview_meta(scope, vid)


def _note_final(scope, vid: str, j: Dict[str, Any]) -> None:
    """A finished final in the preview meta (``final``: its render key and Gallery id); the next preview pass
    rewrites the meta without it, so the newer of the two is shown."""
    path = scope.videos_dir() / C.VIDEO_PREVIEW_META_NAME.format(vid=vid)
    meta = _preview_meta(scope, vid)
    meta["final"] = {"spec_hash": j["spec_hash"], "gallery_id": j["gallery_id"], "url": j["gallery_url"],
                     "at": time.time()}
    try:
        path.write_text(json.dumps(meta), encoding="utf-8")
    except OSError:
        logger.debug("video: final not noted", exc_info=True)


def shown_render(scope, vid: str, key: Optional[str]) -> Optional[Dict[str, Any]]:
    """What the Video window and chat card play: the final of the current render key when it is newer than the
    preview (and still in the Gallery), else the preview; ``stale`` = made from an older edit list or older
    sources. ``v=`` on the preview URL is its render key (a new render = a new URL)."""
    prev = store.preview_path(scope, vid)
    meta = _preview_meta(scope, vid) if prev else {}
    fin = meta.get("final") or {}
    if key and fin.get("spec_hash") == key and fin.get("url") and fin.get("gallery_id"):
        if srcs._gallery_row(scope.owner, str(fin["gallery_id"])) is not None:
            return {"url": fin["url"], "stale": False, "final": True, "gallery_id": fin["gallery_id"]}
    if not prev:
        return None
    return {"url": f"/api/video/preview?{_scope_query(scope)}&video={vid}&v={meta.get('spec_hash') or ''}",
            "stale": bool(key and meta.get("spec_hash") != key), "final": False}


def _prune(scope) -> None:
    """Keep the newest VIDEO_JOB_KEEP finished job folders of the scope; helper folders older than
    VIDEO_HELPER_MAX_AGE_SECONDS are left over from a stopped app (a newer one may be in use: kept)."""
    base = scope.videos_dir() / C.VIDEO_JOBS_FOLDER
    if not base.is_dir():
        return
    live = {jid for jid, j in _JOBS.items() if j["state"] == "running"} | set(_ORPHANS)
    now = time.time()
    dirs = []
    for p in base.iterdir():
        if not p.is_dir() or p.is_symlink() or p.name in live:
            continue
        try:
            age = now - p.stat().st_mtime
        except OSError:
            continue
        if p.name.startswith(C.VIDEO_HELPER_PREFIX):
            if age > C.VIDEO_HELPER_MAX_AGE_SECONDS:
                shutil.rmtree(p, ignore_errors=True)
            continue
        dirs.append((age, p))
    for _age, p in sorted(dirs, key=lambda x: x[0])[C.VIDEO_JOB_KEEP:]:
        shutil.rmtree(p, ignore_errors=True)


def forget_video(scope, vid: str) -> None:
    """A deleted edit list's preview, its meta and its finished job folders go."""
    d = scope.videos_dir()
    for fmt in C.VIDEO_FORMATS:
        (d / C.VIDEO_PREVIEW_NAME.format(vid=vid, fmt=fmt)).unlink(missing_ok=True)
    (d / C.VIDEO_PREVIEW_META_NAME.format(vid=vid)).unlink(missing_ok=True)
    base = d / C.VIDEO_JOBS_FOLDER
    if not base.is_dir():
        return
    live = {jid for jid, j in _JOBS.items() if j["state"] == "running"} | set(_ORPHANS)
    for f in base.glob(f"*/{JOB_FILE}"):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("video_id") == vid and f.parent.name not in live:
            shutil.rmtree(f.parent, ignore_errors=True)
