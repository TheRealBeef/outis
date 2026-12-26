"""Overnight queue job kinds: payload checks and runners.

- ``automation_run`` {automation_id}: an overnight automation's due run (src/overnight/automations.py).
- ``podcast`` {}: reading list -> audio episodes (src/overnight/podcast.py).
- ``transcribe`` {folder} | {files: [...]}: audio files in the default workspace -> ``<name>.transcript.md``
  next to each (Settings > Voice speech to text). A file that already has its transcript is skipped, so a
  stopped job resumes without a cursor and a folder can be queued again for new files.
- ``reembed`` {steps?}: the embeddings re-index (src/models/reindex_job.py), one step at a time.
Photo captions / text and the second pass are built-in automations in the window (src/overnight/photos.py,
second_pass.py), not job kinds: they recur nightly and get history, pause and failure alerts that way.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)


class JobError(Exception):
    """Final failure: retrying will not help (no engine, bad path, gone automation)."""


def _rel(value: Any) -> str:
    text = str(value or "").strip().strip("/")
    if not text or ".." in text.split("/") or len(text) > 500:
        raise ValueError("A path must be a workspace path like Shared/voice memos.")
    return text


def clean_payload(kind: str, payload: Dict[str, Any], owner: Optional[str]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("The job's details must be an object.")
    if kind == "automation_run":
        aid = str(payload.get("automation_id") or "").strip()
        if not aid:
            raise ValueError("automation_run needs automation_id.")
        return {"automation_id": aid}
    if kind == "podcast":
        return {}
    if kind == "transcribe":
        if not payload.get("files") and not payload.get("folder"):
            raise ValueError('transcribe needs job.folder (a workspace folder) or job.files (paths), e.g. '
                             'job={"folder": "Shared/voice memos"}'
                             + ("; job.path is not read." if payload.get("path") else "."))
        if payload.get("files"):
            files = payload["files"]
            if not isinstance(files, list) or len(files) > C.OVERNIGHT_TRANSCRIBE_MAX_FILES:
                raise ValueError(f"files must be a list of at most {C.OVERNIGHT_TRANSCRIBE_MAX_FILES} paths.")
            return {"files": sorted({_rel(f) for f in files})}
        return {"folder": _rel(payload.get("folder"))}
    if kind == "reembed":
        from src.models.reindex_job import STEPS
        known = [s for s, _ in STEPS]
        steps = payload.get("steps")
        if steps is None:
            return {}
        if not isinstance(steps, list) or not steps or any(s not in known for s in steps):
            raise ValueError(f"steps must be among {', '.join(known)}.")
        return {"steps": [s for s in known if s in steps]}
    raise ValueError(f"Unknown job kind {kind!r}")


def default_title(kind: str, payload: Dict[str, Any]) -> str:
    label = C.OVERNIGHT_JOB_KINDS[kind][0]
    if kind == "transcribe":
        where = payload.get("folder") or (f"{len(payload.get('files') or [])} file(s)")
        return f"{label}: {where}"
    return label


async def run(kind: str, ctx) -> str:
    if kind == "automation_run":
        from src.overnight import automations
        return await automations.run(ctx)
    if kind == "podcast":
        from src.overnight import podcast
        return await podcast.run(ctx)
    if kind == "transcribe":
        return await _transcribe(ctx)
    if kind == "reembed":
        return await _reembed(ctx)
    raise JobError(f"Unknown job kind {kind!r}")


def _audio_files(root, payload: Dict[str, Any]) -> List[str]:
    from src.workspace import files as ws
    out: List[str] = []
    if payload.get("files"):
        for rel in payload["files"]:
            try:
                path, rel = ws.resolve(root, rel)
            except ws.WorkspaceError:
                continue
            if path.is_file() and path.suffix.lower() in C.OVERNIGHT_AUDIO_EXTS:
                out.append(rel)
        return out
    try:
        base, folder = ws.resolve(root, payload.get("folder"))
    except ws.WorkspaceError as exc:
        raise JobError(f"Folder {payload.get('folder')!r}: {exc}")
    if not base.is_dir():
        raise JobError(f"{folder} is not a folder.")
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if name.startswith(".") or os.path.splitext(name)[1].lower() not in C.OVERNIGHT_AUDIO_EXTS:
                continue
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                continue
            out.append(os.path.relpath(full, root.path).replace(os.sep, "/"))
            if len(out) >= C.OVERNIGHT_TRANSCRIBE_MAX_FILES:
                return out
    return out


def transcript_rel(rel: str) -> str:
    return os.path.splitext(rel)[0] + C.OVERNIGHT_TRANSCRIPT_SUFFIX


async def _transcribe(ctx) -> str:
    from src.speech.stt.service import get_stt_service
    from src.workspace import files as ws
    stt = get_stt_service()
    why = stt.unavailable_reason()
    if why:
        raise JobError(f"Speech to text is not available: {why}")
    try:
        root = ws.resolve_root(ctx.owner)
    except ws.WorkspaceError as exc:
        raise JobError(f"Workspace: {exc}")
    rels = await ctx.thread(_audio_files, root, ctx.payload)
    todo = [r for r in rels if not os.path.exists(os.path.join(root.path, transcript_rel(r)))]
    if not todo:
        return "No audio file without a transcript."
    done = skipped = 0
    ctx.progress(done=0, total=len(todo))
    for n, rel in enumerate(todo):
        path = os.path.join(root.path, rel)
        try:
            size = os.path.getsize(path)
        except OSError:
            size = -1
        if size < 0 or size > C.OVERNIGHT_AUDIO_MAX_BYTES:
            skipped += 1
        else:
            with open(path, "rb") as f:
                data = f.read()
            text = await ctx.thread(stt.transcribe, data, filename=os.path.basename(rel))
            name = os.path.basename(rel)
            body = f"# Transcript: {name}\n\nSource: {rel}\n\n{(text or '(no speech heard)').strip()}\n"
            try:
                await ctx.thread(ws.write_text, ctx.owner, root, transcript_rel(rel), body, create=True)
                ctx.result(f"Transcript: {transcript_rel(rel)}", "#open=workspace")
                done += 1
            except ws.WorkspaceError as exc:
                if exc.status != 409:
                    raise
        ctx.checkpoint(done=n + 1, total=len(todo), note=rel)
    return f"{done} transcript(s) written" + (f", {skipped} file(s) too large or gone" if skipped else "") + "."


async def _reembed(ctx) -> str:
    from src.models import reindex_job
    steps = ctx.payload.get("steps") or [s for s, _ in reindex_job.STEPS]
    done: List[str] = list((ctx.cursor or {}).get("done") or [])
    notes: List[str] = []
    for n, step in enumerate(steps):
        if step in done:
            continue
        while True:
            if reindex_job.status().get("running"):
                from src.overnight.worker import Pause
                raise Pause("Waits: another re-index is running")
            out = await ctx.thread(reindex_job.start, reason="Overnight queue", steps=[step], owner=ctx.owner,
                                   wait=True)
            row = ((out.get("job") or {}).get("steps") or [{}])[0]
            state = row.get("state")
            if state == "partial":
                ctx.checkpoint(note=f"{row.get('label') or step}: {row.get('count') or 0} so far")
                continue
            break
        if state == "error":
            raise RuntimeError(f"{row.get('label') or step}: {row.get('note') or 'failed'}")
        notes.append(f"{row.get('label') or step}: {state}" + (f" ({row.get('count')})" if row.get("count") else ""))
        done.append(step)
        ctx.checkpoint(cursor={"done": done}, done=len(done), total=len(steps))
    return "; ".join(notes) or "Nothing to re-embed."
