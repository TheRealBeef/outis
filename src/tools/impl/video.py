"""The video tools over src/video/: ``edit_video`` (edit lists: help, media, list, get, validate, save, open),
``render_video`` (render jobs and what is made from an edit list: render, status, cancel, chapters, draft,
thumbnail), ``find_cuts`` (reads of a source: probe, scenes, silences, loudness, beats, sfx). The app
renders with ffmpeg in the sandbox container and builds every ffmpeg command itself. In a project chat the
project's videos are the default (any chat of the project shares them); ``project`` / ``video`` pick
another. No upload. An action of a sibling tool gets a teaching error with the call to make
(``invalid_args``)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any, Dict, Optional

from src import constants as C
from src.tools.utils import invalid_args, tool_args, tool_err, tool_ok

logger = logging.getLogger(__name__)

from src.tools.video_actions import CUTS, EDIT, RENDER, infer_action
ACTIONS = {
    EDIT: frozenset({"help", "media", "list", "get", "validate", "save", "open"}),
    RENDER: frozenset({"render", "status", "cancel", "chapters", "draft", "thumbnail"}),
    CUTS: frozenset({"probe", "scenes", "silences", "loudness", "beats", "sfx"}),
}
_EXAMPLE = {
    "help": {"action": "help"}, "media": {"action": "media"}, "list": {"action": "list"},
    "get": {"action": "get"}, "validate": {"action": "validate", "spec": {"...": "..."}},
    "save": {"action": "save", "spec": {"...": "..."}, "version": "<version from get>"},
    "open": {"action": "open", "gallery_id": "<id>"},
    "render": {"action": "render", "mode": "preview"}, "status": {"action": "status", "wait": 60},
    "cancel": {"action": "cancel"}, "chapters": {"action": "chapters"}, "draft": {"action": "draft"},
    "thumbnail": {"action": "thumbnail", "src": "gallery:<id>", "at": 12},
    "probe": {"action": "probe", "src": "/workspace/talk.mp4"},
    "scenes": {"action": "scenes", "src": "/workspace/talk.mp4"},
    "silences": {"action": "silences", "src": "/workspace/talk.mp4"},
    "loudness": {"action": "loudness", "src": "/workspace/talk.mp4"},
    "beats": {"action": "beats"}, "sfx": {"action": "sfx", "query": "whoosh"},
}


class _Invalid(ValueError):
    """Argument error before anything ran (-> invalid_args)."""


def _flat(v: Any) -> str:
    return " ".join(str(v or "").split())


def _who(session_id: Optional[str]) -> str:
    return f"chat:{session_id}" if session_id else "agent"


def _spec_arg(args: Dict[str, Any], scope) -> Any:
    spec = args.get("spec")
    if spec in (None, "", {}) and args.get("spec_path"):
        from src.video import sources
        path = sources.resolve(scope, str(args["spec_path"]))
        if path.suffix.lower() != ".json":
            raise _Invalid("spec_path: a .json edit list file")
        return path.read_text(encoding="utf-8")
    if spec in (None, "", {}):
        raise _Invalid('save / validate: give spec (the edit list object) or spec_path. '
                       'edit_video action=help shows the fields.')
    return spec


def _effect_refs(spec: Any, owner: Optional[str]) -> Any:
    """Clip ``effects`` naming a saved effect stack -> its effects (the edit list keeps them inlined)."""
    from src.gallery.visuals import VisualError
    from src.gallery.visuals.effects import resolve_refs
    raw = spec
    if isinstance(spec, str):
        try:
            raw = json.loads(spec)
        except ValueError:
            return spec
    try:
        out, _notes = resolve_refs(raw, owner)
    except VisualError as exc:
        raise _Invalid(str(exc))
    return spec if out is raw else out


def _lengths(scope, raw: Any) -> Dict[str, Dict[str, Any]]:
    """Animation clip lengths known before render (scene spec / image frames), as place probes; VideoError at save
    when one cannot be known (was: the render failed at its stage step)."""
    from src.video import sources
    from src.video.jobs import unknown_lengths
    from src.video.spec import VideoError, place, validate
    spec, _notes = validate(raw)
    sources.check_places(scope, spec)  # A src outside the chat / project folder is refused at save
    sources.check_exists(scope, spec)
    probes = sources.anim_probes(scope, spec)
    placed = place(spec, probes)
    anim = [c["id"] for t in placed["tracks"] if t["kind"] == "animation" for c in t["clips"]
            if c["id"] in placed["unknown"] and not (probes.get(c.get("src") or "") or {}).get("video")]
    if anim:
        raise VideoError(unknown_lengths({"unknown": anim}))
    return probes


def _summary(r: Dict[str, Any], probes: Optional[Dict[str, Dict[str, Any]]] = None) -> str:
    from src.video.spec import place
    spec = r.get("spec") or {}
    placed = place(spec, probes or {}) if spec.get("tracks") is not None and not r.get("error") else None
    if placed:
        placed["trimmed"] = [t for t in placed.get("trimmed") or [] if t["id"] not in placed["unknown"]]
    head = f"Video {r['id']!r} version {r['hash']}"
    if placed:
        n = sum(len(t["clips"]) for t in placed["tracks"])
        head += (f": {len(placed['tracks'])} track(s), {n} clip(s), about {placed['duration']:.1f} s, "
                 f"{spec.get('preset')} {spec.get('format')}")
        if placed.get("unknown"):
            head += f" (lengths of {', '.join(placed['unknown'])} come from the sources at render)"
        from src.video.spec import trimmed_note
        audio_unknown = [c["id"] for t in placed["tracks"] if t["kind"] == "audio" for c in t["clips"]
                         if c["id"] in (placed.get("unknown") or [])]
        if trimmed_note(placed):
            head += ". " + trimmed_note(placed)
        elif audio_unknown and not spec.get("duration") and any(t["kind"] != "audio" for t in placed["tracks"]):
            head += (f". The video ends with the last picture clip; the length of {', '.join(audio_unknown)} is "
                     "unknown until render: if longer, it fades out at the end (set duration, in seconds, to make "
                     "the video longer)")
        from src.video.spec import hold_note
        if hold_note(placed):
            head += ". " + hold_note(placed)
    return head


def _scope_line(scope) -> str:
    return ("project " + scope.id + " (every chat of the project shares its videos)") if scope.kind == "project" \
        else "this chat"


def _mins(secs: Any) -> str:
    secs = int(secs or 0)
    return f"{secs // 60} min {secs % 60:02d} s" if secs >= 60 else f"{secs} s"


def _running_bits(j: Dict[str, Any]) -> list:
    """What a running job is doing, from its heartbeat (no guessing whether it stalled)."""
    bits = [f"{j.get('phase')} {j.get('progress')}%"]
    if j.get("cancelled"):
        bits.append("cancel asked, stopping")
    if j.get("step"):
        bits.append(str(j["step"]))
    live = [f"frame {j['frame']}" if j.get("frame") is not None else "",
            f"{j['fps']} fps" if j.get("fps") else "",
            f"{j['speed']}x real time" if j.get("speed") else "",
            f"about {_mins(j['eta'])} left" if j.get("eta") is not None else ""]
    if any(live):
        bits.append(", ".join(x for x in live if x))
    quiet = int(j.get("quiet") or 0)
    if j.get("phase") != "stage" and not j.get("step") and quiet >= C.VIDEO_STALL_WARN_SECONDS:
        bits.append(f"no progress for {_mins(quiet)} (stopped as stalled at {_mins(C.VIDEO_STALL_SECONDS)})")
    elif j.get("phase") != "stage" and not j.get("step"):
        bits.append("progressing")
    if j.get("limit"):
        bits.append(f"pass time limit {_mins(j['limit'])}")
    return bits


def _wait_seconds(raw: Any) -> int:
    """``wait`` arg as whole seconds in 0..JOB_STATUS_WAIT_MAX_SECONDS (bad value = 0)."""
    try:
        secs = int(float(raw or 0))
    except (TypeError, ValueError):
        return 0
    return max(0, min(secs, C.JOB_STATUS_WAIT_MAX_SECONDS))


def _job_line(j: Dict[str, Any]) -> str:
    bits = [f"job {j['id']} {j['mode']}: {j['state']}"]
    if j["state"] == "running":
        bits += _running_bits(j)
        bits.append(f"render_video action=status wait=<s> (up to {C.JOB_STATUS_WAIT_MAX_SECONDS}) returns when it "
                    "ends or its next phase starts; render_video action=cancel stops it")
    if j.get("gallery_id"):
        bits.append(f"Gallery id {j['gallery_id']} ({j['gallery_url']})")
    if j.get("preview"):
        bits.append("preview ready in the timeline window; render_video action=status shows its frames at the cuts")
    if j.get("error"):
        bits.append(j["error"][:600])
    if j.get("note"):
        bits.append(j["note"])
    return "; ".join(bits)


async def _preview_look(scope, vid: str, j: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{"images": [sheet], "output" suffix} of the preview video at its cut / chapter / end times
    (src/video/look.py: the app's ffmpeg or the sandbox's); a line saying why when it cannot be drawn.  a
    finished final job shows its own file (the Gallery video), not the preview."""
    from src.video import jobs, look, sources, store
    if j and j.get("mode") == "final" and j.get("gallery_id"):
        try:
            path = await asyncio.to_thread(sources.resolve, scope, f"gallery:{j['gallery_id']}")
        except sources.SourceError as exc:
            return {"preview_look_error": exc.text()}
        picks, what = j.get("final_looks") or [], f"the final file (Gallery {j['gallery_id']})"
    else:
        path = store.preview_path(scope, vid)
        if path is None:
            return {}
        picks, what = jobs.preview_meta(scope, vid).get("looks") or [], "the preview file"
    notes: list = []
    try:
        _dur, frames, _where = await look.frames_at(path, [p["t"] for p in picks], count=4 if not picks else 0,
                                                    notes=notes)
    except look.LookError as exc:
        return {"preview_look_error": str(exc)}
    labels = [next((p["label"] for p in picks if abs(p["t"] - t) < 1e-3), "") for t, _png in frames]
    drawn = [t for t, _p in frames]
    notes += [f"no frame at {p['t']:g}s ({p.get('label') or 'asked'})" for p in picks
              if not any(abs(p["t"] - t) < 1e-3 for t in drawn)]
    import base64
    sheet = await asyncio.to_thread(look.sheet, frames, labels)
    shown = ", ".join(f"{t:g}s" + (f" {lb}" if lb else "") for (t, _p), lb in zip(frames, labels))
    return {"images": [{"mimeType": "image/jpeg", "data": base64.b64encode(sheet).decode("ascii")}],
            "preview_frames": shown, "what": what, "notes": notes}


def _with_card(out: Dict[str, Any], scope, r: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The chat's timeline card (src/video/store.card) on the result."""
    from src.video import store
    c = store.card(scope, r)
    if c:
        out["video_card"] = c
    return out


def _run(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.video import store
    from src.video.spec import VideoError, reference, validate
    if action == "help":
        if str(args.get("about") or "").strip():
            return tool_ok(_guide(args["about"]), trust="own")
        return tool_ok(reference(), trust="own")
    scope = store.scope_for(owner, session_id=session_id, project_id=_flat(args.get("project")) or None)
    vid = store.clean_id(args.get("video"))
    who = _who(session_id)
    if action == "list":
        vids = store.list_videos(scope)
        lines = [f"{v['id']} | {v['title']} | {v['clips']} clips | version {v['hash']}"
                 + (" | does not validate" if v["error"] else "") for v in vids]
        return tool_ok(f"Videos of {_scope_line(scope)}:\n" + ("\n".join(lines) or "none yet (action=save makes one)"),
                       trust="own", videos=vids)
    if action == "media":
        items = store.media_bin(scope)
        lines = [f"{m['id']} | {m['kind']} | {m['name']}" + (f" | chat {m['chat']}" if m.get("chat") else "")
                 for m in items]
        return tool_ok(f"Media of {_scope_line(scope)} (use the id as a clip src):\n" + ("\n".join(lines) or "none"),
                       trust="own", count=len(items))
    if action == "get":
        r = store.read(scope, vid, who=who)
        if r is None:
            return tool_ok(f"No edit list {vid!r} in {_scope_line(scope)} yet; action=save with spec makes it.",
                           trust="own")
        text = _summary(r) + "\n" + json.dumps(r["spec"], ensure_ascii=False)
        if r.get("error"):
            text += "\nThe file does not validate: " + r["error"]
        return _with_card(tool_ok(text, trust="own", version=r["hash"]), scope, r)
    if action == "validate":
        raw = _spec_arg(args, scope)
        probes = _lengths(scope, raw)
        spec, notes = validate(raw)
        return tool_ok("Valid (nothing saved). " + _summary({"id": vid, "hash": "unsaved", "spec": spec}, probes)
                       + "." + ("\nNotes: " + "; ".join(notes) if notes else ""), trust="own")
    if action == "save":
        base = args.get("version")
        raw = _spec_arg(args, scope)
        probes = _lengths(scope, raw)
        r = store.save(scope, vid, raw, base=str(base) if base not in (None, "") else None,
                       who=who)
        notes = ("\nNotes: " + "; ".join(r["notes"])) if r.get("notes") else ""
        return _with_card(tool_ok(f"Saved in {_scope_line(scope)}. {_summary(r, probes)}. The user sees it on the "
                                  f"timeline card in the chat (Open timeline edits it). Next: render_video "
                                  f"action=render mode=preview.{notes}", trust="own", version=r["hash"]), scope, r)
    if action == "open":
        gid = _flat(args.get("gallery_id"))
        if not gid:
            raise _Invalid("open: give gallery_id of a video render (its edit list is kept beside it)")
        _sc, r = store.from_gallery(owner, gid, scope=scope, vid=args.get("video"), who=who)
        return _with_card(tool_ok(f"Edit list of Gallery video {gid.removeprefix('gallery:')} is on {r['id']!r}. "
                                  f"{_summary(r)}", trust="own", version=r["hash"]), _sc, r)
    raise VideoError(f"unknown action {action}")


def _guide(about: Any) -> str:
    """edit_video action=help about=<guide>: a video guide page (whole, or its first section + the section list
    when long)."""
    from src.gallery.visuals.agent_guides import GUIDE_FULL_CHARS
    from src.gallery.visuals.library_refs import section_line
    from src.vault import store as vs
    from src.vault.manual.map import parse_sections
    key = _flat(about).lower().replace("-", "_").replace(" ", "_")
    page = C.VIDEO_GUIDES.get(key)
    if not page:
        raise _Invalid(f"about: {' | '.join(C.VIDEO_GUIDES)} (step-by-step guides with calls to copy); "
                       "action=help alone gives the edit list reference.")
    try:
        with open(os.path.join(C.MANUAL_SOURCE_DIR, C.MANUAL_AGENT_FOLDER, page + ".md"), encoding="utf-8") as fh:
            fm_text, body = vs.split_frontmatter(fh.read())
    except OSError:
        raise _Invalid(f"about={key}: the guide page is missing from this install")
    head = f"{page.rsplit('/', 1)[-1]}: {vs.parse_frontmatter(fm_text).get('summary') or ''}".strip()
    body = body.strip()
    if len(body) <= GUIDE_FULL_CHARS:
        return head + "\n\n" + body
    secs = [s for s in parse_sections(body) if s["level"] == 2]
    out = [head]
    if secs:
        out += ["", f"## {secs[0]['heading']}", secs[0]["text"]]
    target = f"{C.VAULT_MANUAL_FOLDER}/{C.MANUAL_AGENT_FOLDER}/{page}"
    if len(secs) > 1:
        out += ["", f"More sections (find_wiki action=read target=\"{target}#<Section>\"):"]
        out += [f"- {s['heading']}: {section_line(s['text'])}" for s in secs[1:]]
    return "\n".join(out)


def _known(tool: str) -> set:
    from src.tools.schemas import function_schema
    return set(((function_schema(tool) or {}).get("parameters") or {}).get("properties") or {})


def _scalar(v: Any) -> bool:
    return isinstance(v, (str, int, float, bool))


def _elsewhere(tool: str, action: str, args: Dict[str, Any]) -> str:
    """Teaching text for an action this tool does not have: the tool that has it, with the call to make."""
    if action == "transcribe":
        ex = {"path": _flat(args.get("src")) or "/workspace/talk.mp4", "format": "srt"}
        return ("transcribe is transcribe_media now (format srt = subtitle cues, saved as a workspace file); "
                f"nothing ran. Call: transcribe_media {json.dumps(ex)}")
    other = next((t for t, acts in ACTIONS.items() if action in acts), None)
    if other is None:
        return (f"Unknown action {action!r}. {tool}: {', '.join(sorted(ACTIONS[tool]))}. Other video tools: "
                + "; ".join(f"{t}: {', '.join(sorted(a))}" for t, a in ACTIONS.items() if t != tool)
                + "; transcribe: transcribe_media.")
    return f"{action} is an action of {other}; nothing ran. Call: {_call(other, action, args)}"


def _call(tool: str, action: str, args: Dict[str, Any]) -> str:
    """Example call of ``tool`` for ``action``, with the caller's own scalar fields that tool takes."""
    ex = dict(_EXAMPLE[action])
    fits = _known(tool)
    ex.update({k: v for k, v in args.items() if k in fits and k != "action" and _scalar(v)})
    return f"{tool} {json.dumps(ex, ensure_ascii=False)}"


def _parse(tool: str, content: str):
    """(args, action, None) or (None, None, error result): bad JSON, unknown / sibling fields, wrong action."""
    try:
        args = tool_args(content)
    except ValueError as exc:
        return None, None, tool_err(str(exc), trust="own", prefix=f"{tool}: ")
    from src.video.spec import unknown_key
    known = _known(tool)
    action = infer_action(tool, args)
    if action and action not in ACTIONS[tool]:
        return None, None, invalid_args(_elsewhere(tool, action, args), prefix=f"{tool}: ")
    if not action:
        return None, None, invalid_args(
            "say which action: " + "; ".join(f"{json.dumps(_EXAMPLE[a])}" for a in sorted(ACTIONS[tool])),
            prefix=f"{tool}: ")
    extra = sorted(set(args) - known) if known else []
    if extra:
        lines = []
        for k in extra:
            other = next((t for t in ACTIONS if t != tool and k in _known(t)), None)
            if other:
                act = infer_action(other, {k: args[k]}) or sorted(ACTIONS[other])[0]
                lines.append(f"{k} is a field of {other}, not {tool}; nothing ran. Call: "
                             f"{_call(other, act, {kk: args[kk] for kk in args if kk != 'action'})}")
            else:
                lines.append(unknown_key(k, known, ""))
        return None, None, invalid_args("; ".join(lines), prefix=f"{tool}: ")
    return args, action, None


async def _with_effects(tool: str, args: Dict[str, Any], owner: Optional[str]):
    """Saved effect stacks named in clip effects inlined once, before any check."""
    if args.get("spec") in (None, "", {}):
        return args, None
    try:
        return {**args, "spec": await asyncio.to_thread(_effect_refs, args["spec"], owner)}, None
    except _Invalid as exc:
        return None, invalid_args(str(exc), prefix=f"{tool}: ")


def _failed(tool: str, exc: BaseException) -> Dict[str, Any]:
    from src.video import store
    from src.video.spec import VideoError
    if isinstance(exc, store.Conflict):
        return tool_err(str(exc), trust="own", prefix=f"{tool}: ", version=exc.current)
    if isinstance(exc, _Invalid):
        return invalid_args(str(exc), prefix=f"{tool}: ")
    if isinstance(exc, (store.ScopeError, VideoError, ValueError)):
        return tool_err(exc.text() if isinstance(exc, VideoError) else str(exc), trust="own", prefix=f"{tool}: ")
    logger.error("%s error: %s", tool, exc, exc_info=True)
    return tool_err(str(exc) or type(exc).__name__, trust="own", prefix=f"{tool}: ")


async def _scope(owner: Optional[str], session_id: Optional[str], args: Dict[str, Any]):
    from src.video import store
    return await asyncio.to_thread(store.scope_for, owner, session_id=session_id,
                                   project_id=_flat(args.get("project")) or None)


async def do_edit_video(content: str, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict[str, Any]:
    """edit_video: the edit list (help, media, list, get, validate, save, open)."""
    args, action, err = _parse(EDIT, content)
    if err:
        return err
    args, err = await _with_effects(EDIT, args, owner)
    if err:
        return err
    if args.get("storyboard") not in (None, "") and action in ("save", "validate"):
        from src.tools.impl.storyboard import card_of, video_from_storyboard
        sb_card = await asyncio.to_thread(card_of, owner, session_id, args["storyboard"], args.get("project"))
        try:
            args, sb_note = await asyncio.to_thread(video_from_storyboard, args, owner, session_id)
        except ValueError as exc:
            return invalid_args(exc.text() if hasattr(exc, "text") else str(exc), prefix=f"{EDIT}: ")
        out = await do_edit_video(json.dumps(args), owner=owner, session_id=session_id)
        if out.get("output"):
            out["output"] = sb_note + "\n" + out["output"]
            if sb_card:
                out["storyboard_card"] = sb_card
        return out
    try:
        return await asyncio.to_thread(_run, action, args, owner, session_id)
    except Exception as exc:  # noqa: BLE001
        return _failed(EDIT, exc)


async def _render(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.video import jobs, store
    mode = _flat(args.get("mode") or "preview").lower()
    if mode not in jobs.MODES:
        raise _Invalid(f"mode: preview or final, not {mode!r}")
    scope = await _scope(owner, session_id, args)
    vid = store.clean_id(args.get("video"))
    render_notes: list = []
    if args.get("spec") not in (None, "", {}):
        base = args.get("version")
        await asyncio.to_thread(_lengths, scope, args["spec"])
        saved = await asyncio.to_thread(store.save, scope, vid, args["spec"],
                                        base=str(base) if base not in (None, "") else None, who=_who(session_id))
        render_notes = list((saved or {}).get("notes") or [])
    j = jobs.start(scope, vid, mode=mode, owner=owner, session_id=session_id)
    lead = "Already rendering" if j.get("already") else "Render started"
    out = tool_ok(f"{lead} ({j['mode']}, job {j['id']}) in the sandbox; it shows in the Running window "
                  "with progress and Cancel. A preview lands in the timeline window; final goes to the "
                  "Gallery (Videos). action=status reports progress %, fps, time left and whether it is "
                  f"stalled (one with no progress for {C.VIDEO_STALL_SECONDS} s is stopped and reported "
                  f"failed); action=status wait=<s> (up to {C.JOB_STATUS_WAIT_MAX_SECONDS}) blocks until it "
                  "ends or its next phase starts (no sleep loops); action=cancel stops it and answers with "
                  "its end state." + ("\nNotes: " + "; ".join(render_notes) if render_notes else ""),
                  trust="own", job=j["id"])
    return _with_card(out, scope, await asyncio.to_thread(store.read, scope, vid))


async def _cancel(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.video import jobs, store
    scope = await _scope(owner, session_id, args)
    vid = store.clean_id(args.get("video"))
    j = jobs.live_job(scope, vid)
    if not j:
        last = await asyncio.to_thread(jobs.last_job, scope, vid)
        return tool_ok(f"Nothing renders for {vid!r}." + (f" Last: {_job_line(last)}" if last else ""), trust="own")
    jobs.cancel(j["id"], owner, by="tool")
    end = await jobs.wait_end(j["id"], owner, C.VIDEO_CANCEL_WAIT_SECONDS) or j
    if end["state"] == "running":
        return tool_ok(f"Cancel asked; job {j['id']} is still stopping after {C.VIDEO_CANCEL_WAIT_SECONDS} s "
                       f"({_job_line(end)}).", trust="own", job=j["id"])
    return tool_ok(f"Cancelled. {_job_line(end)}", trust="own", job=j["id"], state=end["state"])


async def _status(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    """A finished preview comes with a sheet of its cut frames."""
    from src.video import jobs, store
    scope = await _scope(owner, session_id, args)
    vid = store.clean_id(args.get("video"))
    j = await asyncio.to_thread(lambda: jobs.live_job(scope, vid) or jobs.last_job(scope, vid))
    if not j:
        return tool_ok(f"No render of {vid!r} yet.", trust="own")
    waited = ""
    wait = _wait_seconds(args.get("wait"))
    if wait and j.get("state") == "running":
        before = j.get("phase")
        t0 = asyncio.get_running_loop().time()
        j = await jobs.wait_step(j["id"], owner, wait) or j
        took = round(asyncio.get_running_loop().time() - t0)
        what = ("ended" if j.get("state") != "running" else
                "next phase started" if j.get("phase") != before else "still the same phase")
        waited = f"Waited {took} s ({what}). "
    out = tool_ok(waited + _job_line(j), trust="own")
    if j.get("state") == "done" and j.get("gallery_id"):
        out["gallery_id"] = str(j["gallery_id"])
    if j.get("state") == "done" and (j.get("preview") or j.get("gallery_id")):
        look = await _preview_look(scope, vid, j)
        if look.get("images"):
            out["images"] = look["images"]
            out["output"] += (f"\nFrames attached: {look['what']} at " + look["preview_frames"]
                              + " (time and what in each corner)."
                              + ("" if not look.get("notes") else " " + "; ".join(look["notes"]) + "."))
        elif look.get("preview_look_error"):
            out["output"] += "\nPreview frames: " + look["preview_look_error"]
    return out


async def _helper(tool: str, action: str, args: Dict[str, Any], owner: Optional[str],
                  session_id: Optional[str]) -> Dict[str, Any]:
    from src.video import helpers
    from src.video.spec import VideoError
    scope = await _scope(owner, session_id, args)
    try:
        res = await helpers.run(action, scope, args)
    except VideoError as exc:
        if exc.head == VideoError.head:
            exc = VideoError(exc.errors, head=f"{action} did not run")
        raise exc
    return tool_ok(res["text"], trust="own")


async def do_render_video(content: str, owner: Optional[str] = None,
                          session_id: Optional[str] = None) -> Dict[str, Any]:
    """render_video: render jobs and what is made from an edit list (render, status, cancel, chapters, draft,
    thumbnail)."""
    args, action, err = _parse(RENDER, content)
    if err:
        return err
    args, err = await _with_effects(RENDER, args, owner)
    if err:
        return err
    try:
        if action == "render":
            return await _render(args, owner, session_id)
        if action == "cancel":
            return await _cancel(args, owner, session_id)
        if action == "status":
            return await _status(args, owner, session_id)
        return await _helper(RENDER, action, args, owner, session_id)
    except Exception as exc:  # noqa: BLE001
        return _failed(RENDER, exc)


async def do_find_cuts(content: str, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict[str, Any]:
    """find_cuts: reads of a source for cutting and timing (probe, scenes, silences, loudness, beats, sfx)."""
    args, action, err = _parse(CUTS, content)
    if err:
        return err
    try:
        if action in ("sfx", "beats"):
            from src.tools.impl.cutout_extras import video_action
            return await asyncio.to_thread(video_action, action, args, owner, session_id)
        return await _helper(CUTS, action, args, owner, session_id)
    except Exception as exc:  # noqa: BLE001
        return _failed(CUTS, exc)


TOOLS = {EDIT: do_edit_video, RENDER: do_render_video, CUTS: do_find_cuts}
