"""visual-tool actions ``auto_rig`` (picture -> saved rig) and ``motion_from_video`` (reference clip -> saved
motion clip); find_cuts actions ``sfx`` (sound-effects library) and ``beats`` (beat markers of a music clip
on the timeline). Levels: L1 one call with names, L2 a few numbers, L3 the agent's own joints / pose file,
L4 python (outis_anim.pose_track, cut parts yourself) + save_rig / save_motion. Route memory counts them
like the cutout recipe (route_stats cutout_l<level>, record_escalation)."""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import os
from typing import Any, Dict, Optional

from src.constants import TOOL_INVALID_INPUT_KEY
from src.tools.utils import invalid_args, tool_err

logger = logging.getLogger(__name__)

VISUAL_ACTIONS = ("auto_rig", "motion_from_video")


def wants(args: Any) -> bool:
    return isinstance(args, dict) and str(args.get("action") or "").strip().lower() in VISUAL_ACTIONS


def _ok(text: str, **extra) -> Dict[str, Any]:
    return {"output": text, "exit_code": 0, **extra}


def _fail(route: str, msg: str, *, validation: bool = True) -> Dict[str, Any]:
    from src.gallery.visuals import route_stats as RS
    RS.record(RS.current_model(), route, "validation" if validation else "render")
    hint = RS.hint(route)
    out = tool_err("\n".join(x for x in (msg, hint) if x), trust="own")
    if validation:
        out[TOOL_INVALID_INPUT_KEY] = True
    return out


def _done(level: int, feature: str) -> None:
    from src.gallery.visuals import route_stats as RS
    model = RS.current_model()
    RS.record(model, f"cutout_l{level}", "ok")
    if level > 1:
        RS.record_escalation(model, {feature: level})


async def handle_visual(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    action = str(args.get("action") or "").strip().lower()
    if action == "auto_rig":
        return await _auto_rig(args, owner, session_id)
    return await asyncio.to_thread(_motion_from_video, args, owner, session_id)


# ── auto_rig ──────────────────────────────────────────────────────────────

def _level_rig(args: Dict[str, Any]) -> int:
    return 3 if args.get("joints") not in (None, "", []) else 2 if args.get("kind") not in (None, "") else 1


def _load_picture(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]):
    from src.gallery.visuals.schema import VisualError
    ref = str(args.get("image_id") or args.get("image") or "").strip()
    path = None
    if ref:
        from src.gallery.visual_sources import _image_file
        path = _image_file(ref.removeprefix("gallery:"), owner)
        if path is None:
            raise VisualError(f"image_id: {ref!r} is not a Gallery image (or wiki picture) of yours")
    elif args.get("from_workspace"):
        from src.gallery.visual_sources import _workspace_path
        path = _workspace_path({"source": str(args["from_workspace"])}, owner, session_id, label="from_workspace")
    else:
        raise VisualError('auto_rig: image_id (a Gallery picture of one character) or from_workspace (a picture '
                          'file). Example: {"action": "auto_rig", "image_id": "<id>", "name": "Fox"}')
    from src.gallery import image_worker
    from src.gallery.visual_sources import load_picture
    try:
        img = load_picture(path)[0]
    except image_worker.ImageFailed as exc:
        raise VisualError(f"{ref or 'from_workspace'}: the picture could not be read ({exc})")
    return img, ref or os.path.basename(str(path))


def _sam_segment():
    """The Gallery's SAM mask model as ``segment(img, box) -> bool mask`` when installed, else None."""
    try:
        from src.gallery.routes.gallery import sam_mask
        import transformers  # noqa: F401
        import torch  # noqa: F401
    except Exception:  # noqa: BLE001
        return None

    def segment(img, box):
        import numpy as np
        m = sam_mask(img.convert("RGB"), box=box)
        return None if m is None else np.asarray(m) > 127
    return segment


async def _auto_rig(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.gallery.visuals import autorig as A
    from src.gallery.visuals.schema import VisualError
    level = _level_rig(args)
    route = f"cutout_l{level}"
    name = str(args.get("name") or "").strip()
    try:
        img, ref = await asyncio.to_thread(_load_picture, args, owner, session_id)
        if not name:
            name = os.path.splitext(os.path.basename(ref))[0][:40] or "Auto rig"
        reply = None
        notes = []
        if args.get("joints") in (None, "", []) and args.get("vision", True) is not False:
            call = A.vision_caller(owner)
            if call is not None:
                try:
                    small = img.copy()
                    small.thumbnail((768, 768))
                    reply = await call(A.png(small.convert("RGB")), str(args.get("kind") or ""))
                except Exception as exc:  # noqa: BLE001
                    notes.append(f"vision model not used ({str(exc)[:100]})")
        seg = _sam_segment() if args.get("refine", True) is not False else None
        res = await asyncio.to_thread(A.auto_rig, img, name=name, kind=args.get("kind"), joints=args.get("joints"),
                                      vision_reply=reply, segment=seg, facing=args.get("facing"))
    except VisualError as exc:
        return _fail(route, str(exc) + ("\n\nStep down: " + _rig_ladder(level) if level > 1 else ""))
    save = args.get("save", True) is not False
    check = A.overlay(img, res)
    out_lines = [*notes, *res["notes"], A.joints_text(res)]
    extra: Dict[str, Any] = {}
    from src.gallery.visuals import route_stats as RS
    if RS.model_sees_images():
        buf = io.BytesIO()
        check.save(buf, format="JPEG", quality=85)
        extra["images"] = [{"mimeType": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode("ascii")}]
        out_lines.append("Check picture attached: bones and joints over the picture (green = body, red = near "
                         "side, blue = far side).")
    if not save:
        _done(level, "auto_rig")
        return _ok("\n".join(out_lines) + "\nNot saved (save: false). Call again with save true, or move joints with "
                   '"joints": [{"name", "x", "y"}] (picture px).', **extra)
    try:
        row = await asyncio.to_thread(_save_rig, owner, session_id, res, name, A.png(check))
    except Exception as exc:  # noqa: BLE001  # storage refused: say why
        return _fail(route, f"auto_rig: the rig could not be saved ({exc})", validation=False)
    _done(level, "auto_rig")
    out_lines.append(f"Saved rig {row['name']!r} ({len(res['rig']['parts'])} parts; part pictures in Gallery "
                     f"{row['atlas']}, check picture {row['check']}). Use it: "
                     f'{{"recipe": "cutout", "characters": [{{"id": "a", "rig": "{row["name"]}"}}], "beats": '
                     f'[{{"who": "a", "do": "{"gallop" if res["kind"] == "quadruped" else "walk"}", "to": "right"}}]}}. '
                     "Adjust: call again with joints (L3), or show_rig / save_rig to edit parts.")
    return _ok("\n".join(out_lines), rig=row["name"], gallery_id=row["atlas"], **extra)


def _save_rig(owner: Optional[str], session_id: Optional[str], res: Dict[str, Any], name: str,
              check_png: bytes) -> Dict[str, Any]:
    from src.gallery import visual_library as VL
    from src.gallery.visuals import autorig as A
    from src.vault import gallery as VG
    sid = _real_session(session_id)
    atlas = VG.store_image(owner, A.png(res["atlas"]), "png", name=f"{name} rig parts", prompt=f"{name} rig parts",
                           caption=f"Cut-out parts of the rig {name} (auto-rigged)", model="make_visual:auto_rig",
                           tags="rig,cutout,parts", session_id=sid)
    check = VG.store_image(owner, check_png, "png", name=f"{name} rig check", prompt=f"{name} rig check",
                           caption=f"Joints of the rig {name}", model="make_visual:auto_rig", tags="rig,cutout",
                           session_id=sid)
    rig = dict(res["rig"])
    rig["parts"] = [{**p, "image": {**p["image"], "ref": atlas.id}} for p in rig["parts"]]
    rig["name"] = name
    saved = VL.save(owner, "rig", rig, author="agent", session_id=session_id)
    return {"name": saved.get("name") or name, "atlas": atlas.id, "check": check.id}


def _real_session(session_id: Optional[str]) -> Optional[str]:
    if not session_id:
        return None
    try:
        from core.database import Session as _Session, SessionLocal
        with SessionLocal() as db:
            return session_id if db.get(_Session, session_id) is not None else None
    except Exception:  # noqa: BLE001
        return None


def _rig_ladder(level: int) -> str:
    if level >= 3:
        return 'leave "joints" out and let the picture decide: {"action": "auto_rig", "image_id": "<id>", "name": "..."}'
    return '{"action": "auto_rig", "image_id": "<id>", "name": "..."} (no kind)'


# ── motion_from_video ─────────────────────────────────────────────────────

def _num(args: Dict[str, Any], key: str, lo: float, hi: float, default: Optional[float]) -> Optional[float]:
    from src.gallery.visuals.schema import VisualError
    v = args.get(key)
    if v in (None, ""):
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise VisualError(f"{key}: a number from {lo:g} to {hi:g}")
    if not lo <= f <= hi:
        raise VisualError(f"{key}: {f:g} is out of range ({lo:g} to {hi:g})")
    return f


def _motion_from_video(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src import constants as C
    from src.gallery import visual_library as VL
    from src.gallery.visual_sources import _workspace_path
    from src.gallery.visuals import mocap as M
    from src.gallery.visuals.schema import VisualError
    pose_given = args.get("pose") not in (None, "")
    level = 3 if pose_given else 2 if any(args.get(k) not in (None, "") for k in ("subject", "start", "end", "fps",
                                                                                 "cycle")) else 1
    route = f"cutout_l{level}"
    try:
        subject = str(args.get("subject") or "biped").strip().lower()
        if subject not in M.SUBJECTS:
            raise VisualError(f"subject: one of {', '.join(M.SUBJECTS)} (animals: quadruped, best effort)")
        cycle = args.get("cycle", "auto")
        if isinstance(cycle, str) and cycle.strip().lower() in ("true", "false"):
            cycle = cycle.strip().lower() == "true"
        if cycle not in (True, False, "auto"):
            raise VisualError('cycle: true (loop one step), false (keep the whole clip) or "auto"')
        if pose_given:
            path = _workspace_path({"source": str(args["pose"])}, owner, session_id, label="pose")
            doc = M.load_pose(path)
            src_name = os.path.basename(path)
        else:
            if args.get("video") in (None, ""):
                raise VisualError('motion_from_video: video (a clip in the chat folder) or pose (a .pose.json). '
                                  'Example: {"action": "motion_from_video", "video": "walk.mp4", "name": "My walk"}')
            vpath = _workspace_path({"source": str(args["video"])}, owner, session_id, label="video")
            fps = _num(args, "fps", 4, 60, float(C.MOCAP_DEFAULT_FPS))
            start, end = _num(args, "start", 0, 36000, None), _num(args, "end", 0, 36000, None)
            if start is not None and end is not None and end <= start:
                raise VisualError(f"end ({end:g}) must be after start ({start:g})")
            path = M.run_pose(vpath, fps=fps, subject=subject, start=start, end=end)
            doc = M.load_pose(path)
            src_name = os.path.basename(vpath)
        if subject == "quadruped" and doc.get("subject") != "quadruped" and pose_given:
            subject = doc.get("subject") or subject
        name = str(args.get("name") or "").strip() or (os.path.splitext(src_name)[0].split(".")[0][:40] or "From video")
        clip, notes = M.clip_from_pose(doc, name=name, cycle=cycle)
    except VisualError as exc:
        down = ('\n\nStep down: {"action": "motion_from_video", "video": "<clip>.mp4", "name": "..."}'
                if level > 1 else "")
        return _fail(route, str(exc) + down)
    if args.get("save", True) is False:
        _done(level, "motion_from_video")
        return _ok("\n".join(notes) + f"\nClip (not saved): {len(clip['channels'])} joints, {clip['kind']}, "
                   f"{clip['length']:g}s.", clip=clip)
    try:
        saved = VL.save(owner, "motion", clip, author="agent", session_id=session_id)
    except Exception as exc:  # noqa: BLE001
        return _fail(route, f"motion_from_video: the clip could not be saved ({exc})", validation=False)
    _done(level, "motion_from_video")
    joints = ", ".join(sorted(clip["channels"]))
    return _ok("\n".join(notes) + f"\nSaved motion {saved.get('name') or name!r}: {clip['kind']}, {clip['length']:g}s, "
               f"travel {clip.get('travel', 0):g} per cycle; joints {joints}. Use it on any rig: "
               f'{{"recipe": "cutout", "characters": [{{"id": "a", "rig": "person"}}], "beats": [{{"who": "a", '
               f'"do": "{saved.get("name") or name}", "to": "right"}}]}}.' + (
                   f" Pose file: {os.path.basename(path)} (re-use with pose=...)." if not pose_given else ""),
               motion=saved.get("name") or name)


# ── find_cuts: sfx, beats ─────────────────────────────────────────────────

def video_action(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.tools.utils import tool_ok
    if action == "sfx":
        from src.gallery import sfx
        rows = sfx.list_sounds(owner, query=str(args.get("query") or args.get("q") or ""))
        lines = [f"sfx:{r['name']} | {r['label']} | {', '.join(r.get('tags') or [])}"
                 + (f" | {r['seconds']:g}s" if r.get("seconds") else "") + (" | yours" if r["source"] == "mine" else "")
                 for r in rows]
        return tool_ok("Sound effects (clip src on an audio track; bundled set CC0 1.0, yours marked; the user adds "
                       "more in the timeline window):\n" + ("\n".join(lines) or "none match"), trust="own",
                       count=len(rows))
    return _beats(args, owner, session_id)


def _beats(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.gallery.visuals import soundsync as S
    from src.tools.utils import tool_ok
    from src.video import sources, store
    from src.video.spec import place
    scope = store.scope_for(owner, session_id=session_id, project_id=str(args.get("project") or "").strip() or None)
    vid = store.clean_id(args.get("video"))
    cur = store.read(scope, vid, who=f"chat:{session_id}" if session_id else "agent")
    src = str(args.get("src") or "").strip()
    clip_id = ""
    if not src:
        if not cur or not cur.get("spec"):
            return invalid_args("beats: give src (a music file) or save a timeline with an audio clip first.",
                                prefix="find_cuts: ")
        for tr in cur["spec"].get("tracks", []):
            if tr["kind"] == "audio":
                for c in tr["clips"]:
                    if c.get("src") and not str(c["src"]).startswith("sfx:"):
                        src, clip_id = c["src"], c["id"]
                        break
            if src:
                break
        if not src:
            return invalid_args("beats: no music clip on the timeline; give src.", prefix="find_cuts: ")
    try:
        meter = int(args.get("meter") or 4)
    except (TypeError, ValueError):
        return invalid_args("beats: meter = beats per bar (a whole number, 1-12)", prefix="find_cuts: ")
    if not 1 <= meter <= 12:
        return invalid_args("beats: meter = beats per bar (1-12)", prefix="find_cuts: ")
    path = sources.resolve(scope, src)
    try:
        res = S.analyse_file(str(path), decode=S.sandbox_decoder, meter=meter)
    except S.SoundError as exc:
        return tool_err(f"beats: {exc}", trust="own", prefix="find_cuts: ")
    marks = S.markers_of(res, source=clip_id or src)
    offset = 0.0
    if clip_id and cur:
        placed = place(cur["spec"], {})
        for tr in placed["tracks"]:
            for c in tr["clips"]:
                if c["id"] == clip_id:
                    offset = float(c["start"]) - float(c.get("in") or 0)
    marks = [{**m, "t": round(m["t"] + offset, 4)} for m in marks if m["t"] + offset >= 0]
    text = (f"{res['tempo']:g} BPM, {len(marks)} beats ({sum(1 for m in marks if m['kind'] == 'downbeat')} "
            f"downbeats, {meter}/bar) in {os.path.basename(str(path))}.")
    if args.get("save", True) is not False and cur and cur.get("spec") is not None and not cur.get("error"):
        spec = dict(cur["spec"])
        keep = [m for m in spec.get("markers") or [] if m.get("source") != (clip_id or src)]
        spec["markers"] = sorted(keep + marks, key=lambda m: m["t"])
        spec["tracks"] = [t for t in spec.get("tracks", []) if not t.get("auto")]
        r = store.save(scope, vid, spec, base=cur["hash"], who=f"chat:{session_id}" if session_id else "agent")
        text += (f" Saved on timeline {vid!r} (version {r['hash']}). Clip starts and scene keys can now say "
                 '{"beat": 9} / {"downbeat": 3} / {"bar": 2, "beat": 3}; the timeline window snaps to them.')
        return tool_ok(text, trust="own", version=r["hash"], tempo=res["tempo"])
    first = ", ".join(f"{m['t']:g}" for m in marks[:16])
    return tool_ok(text + f" First beats (s): {first}. Not saved (no timeline yet, or save false).", trust="own",
                   tempo=res["tempo"])
