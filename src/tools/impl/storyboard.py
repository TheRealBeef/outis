"""``manage_storyboard`` tool: rough storyboards the user and the agent arrange together (src/storyboard/).
Read the board as compact JSON (+ a wireframe image for vision models), seed panels from what the agent made
(visual / scene / recipe / block / video edit list), edit with ops (incl. z-order), restore earlier
versions. visual-tool / edit_video take ``storyboard=<id>[#panel]`` as layout intent. In a project chat the
project's boards are the default (its chats share them)."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.tools.utils import invalid_args, tool_args, tool_err, tool_ok

logger = logging.getLogger(__name__)

TOOL = "manage_storyboard"
READ_ACTIONS = frozenset({"help", "list", "read", "history", "changes"})
WRITE_ACTIONS = frozenset({"new", "seed", "update", "save", "restore", "save_as", "duplicate", "rename", "delete",
                           "undelete", "refresh_preview"})
ACTIONS = READ_ACTIONS | WRITE_ACTIONS


class _Invalid(ValueError):
    """Argument error before anything ran (-> invalid_args)."""


def _flat(v: Any) -> str:
    return " ".join(str(v or "").split())


def _who(session_id: Optional[str]) -> str:
    return f"chat:{session_id}" if session_id else "agent"


def split_ref(ref: Any, panel: Any = None) -> Tuple[str, Optional[str]]:
    """``"<id>#<panel>"`` -> (id, panel ref or None); ``panel`` arg wins."""
    s = _flat(ref)
    bid, _, p = s.partition("#")
    pick = _flat(panel) or p.strip() or None
    return bid or C.STORYBOARD_DEFAULT_ID, pick


def _scope_line(scope) -> str:
    return (f"project {scope.id} (its chats share these storyboards)" if scope.kind == "project" else "this chat")


def _version(args: Dict[str, Any]) -> Optional[str]:
    v = args.get("version")
    return str(v) if v not in (None, "") else None


def help_text() -> str:
    from src.storyboard.doc import reference
    return ("manage_storyboard: rough panels (slides) of blocks the user arranges in the storyboard window to show "
            "the gist; you read them as layout intent and refine. " + reference()
            + " Seed from what you made: gallery_id (a visual or edit_video item; default the newest of this "
            "chat), visual (draw_custom / make_graphic / animate_puppets args: scene / recipe / block / template+animate) or video (an edit list "
            "id): one block per element, boxes from the render, link el:<key> back to it. Render: draw_custom "
            "storyboard=\"<id>#<panel>\" (alone: the panel drawn, seeded elements moved / reordered as on the "
            "board; with your scene: elements whose id is a block id follow its order, missing positions filled, "
            "storyboard_exact=true puts them on the boxes); edit_video storyboard=\"<id>\" (no spec) saves a draft "
            "edit list, one clip per panel. The board is a sketch: refine spacing, type and motion yourself; "
            "pixel-exact only when the user asks. Step by step (seed, read changes, ops, character poses, render, "
            "after an Adjust): draw_custom about=guide_storyboard; every key and op: about=guide_board_ops; board -> "
            "render -> timeline -> final video: edit_video action=help about=guide_board_to_video; axes, units, rotation "
            "sign and how boxes map to scene and video: draw_custom about=coordinates.")


def _read_text(r: Dict[str, Any], scope, panel_ref: Optional[str]) -> Tuple[str, Optional[Dict[str, Any]]]:
    from src.storyboard.doc import compact, find_panel, stats
    doc = r["doc"]
    head = (f"Storyboard {r['id']!r} version {r['hash']} in {_scope_line(scope)}: {doc.get('title')!r}, "
            f"{stats(doc)}. Blocks bottom to top; box = [x, y, w, h] px.")
    if r.get("error"):
        return head + "\nThe file does not validate: " + r["error"], None
    panel = None
    if panel_ref:
        _i, panel = find_panel(doc, panel_ref)
    return head + "\n" + compact(doc, panel), panel


def _attach_preview(out: Dict[str, Any], doc: Dict[str, Any], panel: Dict[str, Any], scope=None) -> None:
    from src.gallery.visuals import route_stats as RS
    from src.storyboard.render import preview_jpeg
    if not RS.model_sees_images():
        out["output"] += "\n(Preview images go to vision models; the JSON above has the whole layout.)"
        return
    try:
        jpg = preview_jpeg(doc, panel)
    except Exception:  # noqa: BLE001
        logger.warning("storyboard preview failed", exc_info=True)
        return
    out["images"] = [{"mimeType": "image/jpeg", "data": base64.b64encode(jpg).decode("ascii")}]
    out["output"] += (f"\nPreview attached: wireframe of panel {panel['id']} (labelled boxes, bottom to top; dashed "
                      "ghosts + arrows = moves from the panel before, dotted lines = motion paths, the strip under "
                      "it = timing: enter, hold, exit).")
    refs = [x for x in [panel.get("ref")] + [b.get("ref") for b in panel["blocks"]] if x][:3]
    if scope is not None and refs:
        from src.storyboard.render import ref_frames
        for ref in refs:
            frames, note = ref_frames(scope, ref)
            out["images"] += [{"mimeType": "image/jpeg", "data": base64.b64encode(f).decode("ascii")} for f in frames]
            out["output"] += f"\n{note} (move like this)."


def _seed_panels(args: Dict[str, Any], doc: Dict[str, Any], owner, session_id, scope
                 ) -> Tuple[List[Dict[str, Any]], List[str], str]:
    """(panels, notes, what) from gallery_id / visual / video args (default the chat's newest visual)."""
    from src.storyboard import seed
    from src.storyboard.doc import StoryboardError
    W, H = doc["width"], doc["height"]
    if isinstance(args.get("_panels"), list):
        return args["_panels"], list(args.get("_notes") or []), str(args.get("_what") or "script")
    visual = args.get("visual")
    if isinstance(visual, str) and visual.strip().startswith("{"):
        try:
            visual = json.loads(visual)
        except ValueError as exc:
            raise _Invalid(f"visual is not valid JSON ({exc})")
    if visual not in (None, "", {}):
        scene, label, theme, style = seed.scene_from_args(visual, owner, session_id)
        from src.storyboard.rig_pose import cutout_fields, swap_in_characters
        p, notes = seed.panel_from_scene(scene, width=W, height=H, label=label, theme=theme, style=style,
                                         keep_scene=cutout_fields(visual) is None)
        notes += swap_in_characters(p, visual, W, H, owner)
        return [p], notes, label
    if _flat(args.get("video")):
        from src.video import store as vstore
        vid = vstore.clean_id(args.get("video"))
        r = vstore.read(scope, vid)
        if r is None or r.get("error"):
            raise StoryboardError(f"video {vid}: no valid edit list in {_scope_line(scope)}")
        panels, notes = seed.panels_from_video(r["spec"], width=W, height=H, video_id=vid)
        return panels, notes, f"video {vid}"
    gid = _flat(args.get("gallery_id")) or seed.latest_visual(owner, session_id)
    if not gid:
        raise _Invalid("seed: give gallery_id, visual (make tool args) or video (edit list id); this chat has "
                       "no visual or edit_video item yet")
    src = seed.gallery_source(owner, gid)
    if src["kind"] == "video":
        panels, notes = seed.panels_from_video(src["spec"], width=W, height=H, video_id=src.get("video") or "")
        return panels, notes, f"Gallery video {gid}"
    try:
        scene, label, theme, style = seed.scene_from_args(src["args"], owner, session_id) \
            if src["kind"] != "picture" else (None, "", None, None)
    except StoryboardError as exc:
        if "has no elements to lay out" not in str(exc):
            raise
        scene = None
    if scene is None:
        p, notes = seed.picture_panel(owner, src["gallery_id"], src.get("title") or "", W, H)
        return [p], notes, f"Gallery {src['gallery_id']}"
    from src.storyboard.rig_pose import cutout_fields, swap_in_characters
    p, notes = seed.panel_from_scene(scene, width=W, height=H, label=src.get("title") or label,
                                     gallery_id=src["gallery_id"], theme=theme, style=style,
                                     keep_scene=cutout_fields(src["args"]) is None)
    notes += swap_in_characters(p, src["args"], W, H, owner)
    return [p], notes, f"Gallery {src['gallery_id']}"


def _run(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.storyboard import doc as D
    from src.storyboard import store
    if action == "help":
        return tool_ok(help_text(), trust="own")
    scope = store.scope_for(owner, session_id=session_id, project_id=_flat(args.get("project")) or None)
    bid, panel_ref = split_ref(args.get("storyboard") or args.get("id"), args.get("panel"))
    bid = store.clean_id(bid)
    who = _who(session_id)
    if action == "list":
        boards = store.list_boards(scope)
        lines = [f"{b['id']} | {b['title']} | {b['panels']} panel(s) | edited {b['updated_at']} | version {b['hash']}"
                 + (f" | based on {b['based_on'].get('board')}" if b.get("based_on") else "")
                 + (" | does not validate" if b["error"] else "") for b in boards]
        gone = store.deleted(scope)
        if gone:
            lines.append("deleted (action=undelete token=...): " + ", ".join(f"{g['token']} {g['title']!r}" for g in gone[:10]))
        return tool_ok(f"Storyboards of {_scope_line(scope)}:\n" + ("\n".join(lines) or "none yet (action=new or "
                       "seed makes one)"), trust="own", storyboards=boards)
    if action == "history":
        rows = store.history(scope, bid)
        lines = [f"{h['version']} | {h['at']} | {h['panels']} panel(s), {h['blocks']} block(s)" for h in rows]
        return tool_ok(f"Earlier versions of {bid!r} (newest first; action=restore to=<one of these> "
                       "version=<the current one>):\n"
                       + ("\n".join(lines) or "none"), trust="own")
    if action in ("read", "changes"):
        from src.storyboard import code_seed
        code_seed.apply_preview(scope, bid)
    cur = store.read(scope, bid, who=who if action in ("read", "changes") else "")
    if action in ("read", "changes"):
        if cur is None:
            return tool_ok(f"No storyboard {bid!r} in {_scope_line(scope)} yet; action=new or seed makes it.",
                           trust="own")
        if action == "changes":
            if cur.get("error"):
                return tool_ok("The file does not validate: " + cur["error"], trust="own", version=cur["hash"])
            lines = D.summary(store.agent_seen(scope, bid), cur["doc"])
            store.mark_agent_seen(scope, bid, cur["doc"])
            return tool_ok(f"Changes to {bid!r} since you last read it (version {cur['hash']}):\n"
                           + ("\n".join(f"- {x}" for x in lines) or "none"), trust="own", version=cur["hash"])
        text, panel = _read_text(cur, scope, panel_ref)
        if not cur.get("error"):
            from src.storyboard import code_seed
            st = code_seed.preview_status(scope, cur["doc"])
            if st["state"] in ("pending", "stale"):
                text += (f"\nDraft preview from {os.path.basename(cur['doc']['code']['script'])} is "
                         f"{'asked for' if st['state'] == 'pending' else 'out of date (the script changed)'}: run with "
                         f"the python tool {code_seed.run_line(scope, bid)}")
        out = tool_ok(text, trust="own", version=cur["hash"])
        _with_card(out, scope, cur)
        if not cur.get("error"):
            store.mark_agent_seen(scope, bid, cur["doc"])
            if args.get("preview") not in (None, False, "", "false"):
                pick = panel or (cur["doc"]["panels"][0] if cur["doc"]["panels"] else None)
                if pick is not None:
                    _attach_preview(out, cur["doc"], pick, scope)
        return out
    base = _version(args)
    if action in ("save_as", "duplicate"):
        if cur is None:
            raise _Invalid(f"no storyboard {bid!r} to copy")
        target = None
        where = _flat(args.get("to_scope")).lower()
        if where == "chat" and scope.kind == "project":
            from src.video.store import Scope as _S
            from src.workspace.files import chat_home
            home = chat_home(owner, session_id, create=True)
            target = _S("chat", session_id, owner, os.path.realpath(home), session_id) if home else None
        elif where == "project" and scope.kind == "chat":
            from src.projects import store as projects
            p = projects.project_of_session(session_id, owner)
            if not p:
                raise _Invalid("to_scope=project: this chat is not in a project")
            target = store.scope_for(owner, project_id=str(p["id"]))
        name = _flat(args.get("name")) or (f"{cur['doc'].get('title') or bid} copy" if action == "duplicate" else "")
        if not name:
            raise _Invalid("save_as: name = the new board's name")
        r = store.save_as(scope, bid, name, target=target, who=who)
        dest = target or scope
        store.mark_agent_seen(dest, r["id"], r["doc"])
        text, _p = _read_text(r, dest, None)
        out = tool_ok(f"Saved as {r['id']!r} (based on {bid!r}). {text}", trust="own", version=r["hash"])
        return _with_card(out, dest, r)
    if action == "rename":
        if cur is None:
            raise _Invalid(f"no storyboard {bid!r}")
        r = store.rename(scope, bid, _flat(args.get("name")), base=base, who=who)
        store.mark_agent_seen(scope, r["id"], r["doc"])
        out = tool_ok(f"Renamed {bid!r} to {r['id']!r} ({r['doc'].get('title')!r}); its history moved along.",
                      trust="own", version=r["hash"])
        return _with_card(out, scope, r)
    if action == "delete":
        gone = store.delete(scope, bid, base=base)
        return tool_ok(f"Deleted storyboard {bid!r}; action=undelete token={gone['token']} brings it back.",
                       trust="own")
    if action == "undelete":
        r = store.restore_deleted(scope, _flat(args.get("token")), who=who)
        out = tool_ok(f"Storyboard back as {r['id']!r}.", trust="own", version=r["hash"])
        return _with_card(out, scope, r)
    if action == "refresh_preview":
        from src.storyboard import code_seed
        if cur is None or not (cur["doc"].get("code") or {}).get("script"):
            raise _Invalid(f"storyboard {bid!r} was not seeded from a script")
        doc = json.loads(json.dumps(cur["doc"]))
        code = doc["code"]
        code_seed.write_runner(scope, bid, code["script"], code.get("scene") or "")
        code["requested"] = code_seed.script_hash(code_seed.script_path(scope, code["script"]) or "")
        r = store.save(scope, bid, doc, base=cur["hash"], who=who)
        return tool_ok(f"Draft preview asked for: run with the python tool {code_seed.run_line(scope, bid)}",
                       trust="own", version=r["hash"])
    if action == "new":
        if cur is not None:
            raise _Invalid(f"storyboard {bid!r} exists (version {cur['hash']}); pick another storyboard id or "
                           "read / update it")
        doc = D.empty(_flat(args.get("title"))[:C.STORYBOARD_LABEL_MAX] or "Storyboard",
                      args.get("width"), args.get("height"))
        if isinstance(args.get("panels"), list):
            doc, _ = D.validate({**{k: v for k, v in doc.items() if k != "units"}, "panels": args["panels"]})
        r = store.save(scope, bid, doc, base="", who=who)
    elif action == "save":
        raw = args.get("doc")
        if raw in (None, "", {}):
            raise _Invalid("save: give doc (the whole board object); for small changes use update with ops")
        r = store.save(scope, bid, raw, base=base, who=who)
    elif action == "update":
        if cur is None:
            raise _Invalid(f"no storyboard {bid!r} yet (storyboard defaults to \"main\"); make it first with "
                           "action=seed {visual: <draw_custom args>} or action=new, then update with the version "
                           "it returns")
        if cur.get("error"):
            raise D.StoryboardError(f"the stored file does not validate ({cur['error']}); save a whole doc")
        expect = base if base is not None else store.seen(who, store.path_of(scope, bid))
        if expect is not None and expect != cur["hash"]:
            raise store.Conflict(cur["hash"])
        doc, done = D.apply_ops(cur["doc"], args.get("ops"))
        r = store.save(scope, bid, doc, base=base, who=who)
        r["notes"] = done + (r.get("notes") or [])
    elif action == "seed":
        doc = cur["doc"] if cur is not None and not cur.get("error") else D.empty(
            _flat(args.get("title")) or "Storyboard", args.get("width"), args.get("height"))
        panels, notes, what = _seed_panels(args, doc, owner, session_id, scope)
        doc = json.loads(json.dumps(doc))
        if cur is None and len(doc["panels"]) == 1 and not doc["panels"][0]["blocks"]:
            doc["panels"] = []
            if panels and panels[0].get("source", {}).get("scene"):
                from src.storyboard.seed import element_geometry
                geo = element_geometry(panels[0]["source"]["scene"])
                if (geo["width"], geo["height"]) != (doc["width"], doc["height"]):
                    panels, notes, what = _seed_panels(args, {**doc, "width": geo["width"],
                                                              "height": geo["height"]}, owner, session_id, scope)
                    doc["width"], doc["height"] = geo["width"], geo["height"]
        if args.get("_code"):
            doc["code"] = {**args["_code"], "requested": args["_code"]["hash"]}
        if panel_ref and cur is not None:
            i, old = D.find_panel(doc, panel_ref)
            panels[0]["id"] = old["id"]
            D.fill_block_ids(panels, [p for p in doc["panels"] if p is not old])
            doc["panels"][i:i + 1] = panels[:1] + panels[1:]
        else:
            D.fill_block_ids(panels, doc["panels"])
            doc["panels"] += panels
        r = store.save(scope, bid, doc, base=base if cur is not None else "", who=who)
        r["notes"] = [f"seeded from {what}: {len(panels)} panel(s)"] + notes + (r.get("notes") or [])
        if args.get("_code"):
            from src.storyboard import code_seed
            code_seed.write_runner(scope, bid, args["_code"]["script"], args["_code"].get("scene") or "")
            r["notes"].append("draft preview pending (the user sees panels refreshing): run with the python tool "
                              f"{code_seed.run_line(scope, bid)} (Manim dry run, nothing rendered); the next read "
                              "takes the measured positions")
    elif action == "restore":
        ver = _flat(args.get("to"))
        if not ver:
            raise _Invalid("restore: to = the earlier version (action=history lists them); version = the current "
                           "one you read")
        r = store.restore(scope, bid, ver, base=base, who=who)
    else:
        raise _Invalid(f"unknown action {action}")
    store.mark_agent_seen(scope, bid, r["doc"])
    text, _p = _read_text(r, scope, None)
    notes = ("\nNotes: " + "; ".join(r["notes"])) if r.get("notes") else ""
    out = tool_ok(f"Saved. {text}{notes}\nThe user sees it on the storyboard card in the chat (Open edits it).",
                  trust="own", version=r["hash"])
    return _with_card(out, scope, r)


def _with_card(out: Dict[str, Any], scope, r: Dict[str, Any]) -> Dict[str, Any]:
    """The chat's storyboard card (src/storyboard/store.card) on the result."""
    from src.storyboard import store
    c = store.card(scope, r)
    if c:
        out["storyboard_card"] = c
    return out


async def do_manage_storyboard(content: str, owner: Optional[str] = None,
                               session_id: Optional[str] = None) -> Dict[str, Any]:
    from src.storyboard import store
    from src.storyboard.doc import StoryboardError
    try:
        args = tool_args(content)
    except ValueError as exc:
        return tool_err(str(exc), trust="own", prefix=f"{TOOL}: ")
    action = _flat(args.get("action") or ("update" if args.get("ops") else "read" if args.get("storyboard")
                                          else "help")).lower()
    if action not in ACTIONS:
        return invalid_args(f"Unknown action {action}. Actions: {', '.join(sorted(ACTIONS))}.", prefix=f"{TOOL}: ")
    try:
        if action == "seed" and _flat(args.get("from")):
            args = await _script_panels(args, owner, session_id)
        return await asyncio.to_thread(_run, action, args, owner, session_id)
    except store.Conflict as exc:
        return tool_err(str(exc), trust="own", prefix=f"{TOOL}: ", version=exc.current)
    except _Invalid as exc:
        return invalid_args(str(exc), prefix=f"{TOOL}: ")
    except StoryboardError as exc:
        return invalid_args(exc.text(), prefix=f"{TOOL}: ")
    except (store.ScopeError, ValueError) as exc:
        return tool_err(str(exc), trust="own", prefix=f"{TOOL}: ")
    except Exception as exc:  # noqa: BLE001
        logger.error("%s error: %s", TOOL, exc, exc_info=True)
        return tool_err(str(exc) or type(exc).__name__, trust="own", prefix=f"{TOOL}: ")


async def _script_panels(args: Dict[str, Any], owner, session_id) -> Dict[str, Any]:
    """seed from=<script.py>: panels from a Manim / outis_anim script (src/storyboard/code_seed.py)."""
    from src.storyboard import code_seed, store
    from src.video import sources
    src = _flat(args.get("from"))
    if not src.lower().endswith(".py"):
        raise _Invalid("from: a .py script in this chat's / project's folder (Manim scene or outis_anim frames)")
    scope = await asyncio.to_thread(store.scope_for, owner, session_id=session_id,
                                    project_id=_flat(args.get("project")) or None)
    try:
        path = await asyncio.to_thread(sources.resolve, scope, src)
    except sources.SourceError as exc:
        raise _Invalid(f"from: {exc}")
    bid, _p = split_ref(args.get("storyboard") or args.get("id"))
    cur = await asyncio.to_thread(store.read, scope, store.clean_id(bid))
    doc = (cur or {}).get("doc") or {}
    W = int(doc.get("width") or C.STORYBOARD_DEFAULT_SIZE[0])
    H = int(doc.get("height") or C.STORYBOARD_DEFAULT_SIZE[1])
    panels, notes = await code_seed.seed_from_script(str(path), scene=_flat(args.get("scene")), width=W, height=H,
                                                     owner=owner)
    used = {p["id"] for p in doc.get("panels") or []}
    beats = []
    for i, p in enumerate(panels, 1):
        pid, n = f"s{i}", i
        while pid in used:
            n += 100
            pid = f"s{n}"
        used.add(pid)
        p["id"] = pid
        if p.pop("_beat", False):
            beats.append(pid)
    code = None
    if beats:
        code = {"script": str(path), "scene": _flat(args.get("scene")), "hash": code_seed.script_hash(str(path)),
                "beats": beats}
    return {**args, "_panels": panels, "_notes": notes, "_what": os.path.basename(str(path)), "_code": code}


# ── visual-tool / edit_video: storyboard=<id>[#panel] ─────────────────────

def _load(owner, session_id, ref, project=None):
    from src.storyboard import store
    from src.storyboard.doc import StoryboardError, find_panel
    bid, panel_ref = split_ref(ref)
    scope = store.scope_for(owner, session_id=session_id, project_id=_flat(project) or None)
    r = store.read(scope, store.clean_id(bid))
    if r is None:
        raise StoryboardError(f"storyboard {bid!r}: none in {_scope_line(scope)} (manage_storyboard action=list)")
    if r.get("error"):
        raise StoryboardError(f"storyboard {bid!r} does not validate: {r['error']}")
    doc = r["doc"]
    if not doc["panels"]:
        raise StoryboardError(f"storyboard {bid!r} has no panels")
    panel = find_panel(doc, panel_ref)[1] if panel_ref else None
    return r, doc, panel


def card_of(owner: Optional[str], session_id: Optional[str], ref: Any, project: Any = None) -> Optional[Dict[str, Any]]:
    """Card payload of the board ``ref`` names (visual-tool / edit_video results carry it); None on any error."""
    try:
        from src.storyboard import store
        bid, _p = split_ref(ref)
        scope = store.scope_for(owner, session_id=session_id, project_id=_flat(project) or None)
        r = store.read(scope, store.clean_id(bid))
        return store.card(scope, r) if r else None
    except Exception:  # noqa: BLE001
        return None


def explain_render_error(msg: str, owner: Optional[str], session_id: Optional[str], ref: Any, project: Any,
                         scene: Any) -> str:
    """A render error of a storyboard-made scene in board terms: ``elements[N]`` -> the panel / block (and its
    motion pick) that made element N; the scene reference and route advice dropped for a short storyboard
    motion line."""
    import re
    lines = []
    for ln in str(msg or "").split("\n"):
        if not ln.strip() and lines:
            break
        lines.append(ln)
    try:
        _r, doc, panel = _load(owner, session_id, ref, project)
        panels = [panel] if panel is not None and split_ref(ref)[1] else doc["panels"]
    except Exception:  # noqa: BLE001
        panels = []
    blocks = {b["id"]: (p, b) for p in panels for b in p.get("blocks") or []}
    links = {str(b.get("link") or ""): (p, b) for p in panels for b in p.get("blocks") or []}
    sc = scene if isinstance(scene, dict) else {}

    def element(path_states: Optional[str], n: int):
        els = sc.get("elements") or []
        if path_states is not None:
            st = sc.get("states") or []
            k = int(path_states)
            els = st[k].get("elements") or [] if 0 <= k < len(st) else []
        return els[n] if 0 <= n < len(els) and isinstance(els[n], dict) else {}

    def name(m) -> str:
        n = int(m.group(2))
        el = element(m.group(1), n)
        eid = str(el.get("id") or "")
        hit = blocks.get(eid) or blocks.get(re.sub(r"-\d+$", "", eid)) or links.get(f"el:{n}")
        if hit is None:
            return m.group(0)
        p, b = hit
        picks = [f"{ph} {(b.get('motion') or {})[ph].get('effect') or ph}" for ph in ("enter", "emphasis", "exit")
                 if isinstance((b.get("motion") or {}).get(ph), dict)]
        what = f"panel {p['id']} block {b['id']}" + (f" ({b['label']})" if b.get("label") else "")
        return what + (f" [motion {', '.join(picks)}]" if picks else "")

    out = [re.sub(r"(?:states\[(\d+)\]\.)?elements\[(\d+)\]", name, ln) for ln in lines]
    out.append("Storyboard: fix that block on the board (manage_storyboard op edit {panel, block, motion: {enter | "
               "emphasis | exit: {effect, duration, delay}}} with that pick changed or left out, or its box), then "
               f"render again with storyboard=\"{ref}\".")
    return "\n".join(out)


def visual_from_storyboard(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]
                           ) -> Tuple[Dict[str, Any], List[str]]:
    """visual-tool args with ``storyboard`` -> (args to render, notes). Alone: the panel as a scene (a seeded
    panel's own elements moved as on the board). With ``scene``: the board applied to it. Other routes: the
    board's intent as a note only. Raises StoryboardError / ScopeError."""
    from src.storyboard import render
    args = dict(args)
    ref = args.pop("storyboard")
    exact = args.pop("storyboard_exact", False) in (True, "true", "1", 1)
    r, doc, panel = _load(owner, session_id, ref, args.get("project"))
    panel = panel or doc["panels"][0]
    head = f"Layout from storyboard {r['id']}#{panel['id']} (version {r['hash']})"
    scene = args.get("scene")
    if isinstance(scene, str) and scene.strip().startswith("{"):
        try:
            scene = json.loads(scene)
        except ValueError:
            scene = None
    if isinstance(scene, dict) and scene:
        args["scene"], notes = render.apply_to_scene(scene, doc, panel, exact=exact)
        return args, [head + ": " + "; ".join(notes)]
    routes = ("recipe", "template", "spec", "mermaid", "svg", "frames", "from_workspace", "saved")
    from src.storyboard import rig_pose
    if not any(args.get(k) not in (None, "", {}) for k in routes) and rig_pose.has_characters(doc):
        panels = [panel] if split_ref(ref)[1] else doc["panels"]
        seeded = rig_pose.seeded_cutout(doc, panels, owner)
        if seeded is not None:
            fields, notes = seeded
            for k, v in fields.items():  # the call's own keys win (scenery, fps, ...)
                args.setdefault(k, v)
            for k in ("width", "height"):
                args[k] = fields[k]
            n = len(fields.get("beats") or [])
            return args, [f"Cutout from storyboard {r['id']}#{panels[0]['id']} (version {r['hash']}): the seeded "
                          f"cutout's {n} beat(s), camera and timing replayed, with the board's edits; refine with "
                          "beats or replace=<id>."] + notes
        cut = [p["id"] for p in panels if isinstance((p.get("source") or {}).get("cutout"), dict)]
        fields, notes = rig_pose.board_cutout(doc, panels, owner)
        if cut:  # Never a silent idle film
            notes = notes + [f"panel(s) {', '.join(cut)} came from a cutout: their beats replay only when a panel is "
                             f"rendered alone (storyboard=\"{r['id']}#{cut[0]}\"); here each panel is a keyframe"]
        # Places are board px, so the board's frame wins over the call's (a smaller width / height used to put
        # every character off the frame)
        size = [fields.get(k) for k in ("width", "height")]
        if any(args.get(k) not in (None, "") and args.get(k) != fields.get(k) for k in ("width", "height")):
            notes = notes + [f"rendered at the board's frame {size[0]}x{size[1]} (character places are board px; "
                             "edit_board width / height changes the frame)"]
        for k in ("width", "height"):
            if fields.get(k):
                args[k] = fields[k]
        for k, v in fields.items():  # the call's own scenery / fps / title win
            args.setdefault(k, v)
        return args, [f"Cutout from storyboard {r['id']} (version {r['hash']}): characters, their poses and places "
                      f"per panel as keyframes ({len(panels)} panel(s), L3); refine with beats or replace=<id>."] + notes
    if any(args.get(k) not in (None, "", {}) for k in routes):
        return args, [head + " (applies to scenes; this route kept as given). Board, bottom to top: "
                      + "; ".join(render.intent_lines(doc, panel))]
    if not split_ref(ref)[1] and len(doc["panels"]) > 1 and render.has_moves(doc) \
            and not any((p.get("source") or {}).get("scene") for p in doc["panels"]):
        args["scene"] = render.states_scene(doc, doc["panels"])
        return args, [f"Layout from storyboard {r['id']} (version {r['hash']}): its {len(doc['panels'])} panels as "
                      "one animation; blocks kept across panels move as drawn (keyframes). Refine it: draw_custom "
                      "with your own scene + storyboard, or replace=<image id>."]
    whole = not split_ref(ref)[1] and len(doc["panels"]) > 1
    if whole:
        scene, notes = render.board_scene(doc, doc["panels"])
        if scene is not None:
            args["scene"] = _play_animated(scene, owner)
            secs = " + ".join(f"{float(p['duration']):g}" for p in doc["panels"])
            return args, [f"Layout from storyboard {r['id']} (version {r['hash']}): its {len(doc['panels'])} "
                          f"panels one after another ({secs} s, a cut between panels; each panel's own animation "
                          "plays from the start of its turn). A rough draft of the board: refine it with your own "
                          "scene + storyboard, or replace=<image id>."] + notes
        why = notes
    scene, notes = render.panel_scene(doc, panel)
    src = panel.get("source") or {}
    for k in ("theme", "style"):
        if src.get(k) and not args.get(k):
            args[k] = src[k]
    args["scene"] = _play_animated(scene, owner)
    lead = head + ": a rough draft of the board (placement and order as drawn). Refine it: draw_custom with "
    lead += "your own scene + storyboard, or replace=<image id>."
    if whole:
        lead += (f" Panel 1 of {len(doc['panels'])} only ({'; '.join(why)}, which one scene cannot play per "
                 f"panel): render each panel (storyboard=\"{r['id']}#2\" ...) and join them in edit_video, or "
                 f"edit_video storyboard=\"{r['id']}\" for a draft edit list of all panels.")
    return args, [lead] + notes


def _play_animated(scene: Dict[str, Any], owner: Optional[str]) -> Dict[str, Any]:
    """Image elements of an animated Gallery item (WebP / APNG / GIF / frames import / animated SVG) become sprites
    of its own frames, so a board render plays them (was: their poster). ``fit`` kept: cover clips to the
    box, contain centres in it."""
    from src.gallery.visual_sources import animated_size

    def one(el: Dict[str, Any]) -> Dict[str, Any]:
        kind = str(el.get("type") or "").lower()
        if kind == "group":
            return dict(el, children=[one(c) if isinstance(c, dict) else c for c in el.get("children") or []])
        ref = el.get("ref")
        if kind != "image" or not isinstance(ref, str) or not ref.strip():
            return el
        try:
            size = animated_size(ref, owner)
        except Exception:  # noqa: BLE001  # a picture that cannot be probed stays a picture
            size = None
        if size is None:
            return el
        x, y, w, h = (float(el.get(k) or 0) for k in ("x", "y", "w", "h"))
        fit = str(el.get("fit") or "cover").lower()
        out = {k: v for k, v in el.items() if k not in ("type", "fit", "r")}
        out["type"] = "sprite"
        if fit != "stretch" and w > 0 and h > 0:
            k = (max if fit == "cover" else min)(w / size[0], h / size[1])
            sw, sh = size[0] * k, size[1] * k
            out.update(x=round(x + (w - sw) / 2, 2), y=round(y + (h - sh) / 2, 2), w=round(sw, 2), h=round(sh, 2))
            if fit == "cover" and (sw > w + 0.5 or sh > h + 0.5):
                out["clip"] = [x, y, w, h]
        return out
    return dict(scene, elements=[one(e) if isinstance(e, dict) else e for e in scene.get("elements") or []])


def video_from_storyboard(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]
                          ) -> Tuple[Dict[str, Any], str]:
    """edit_video args with ``storyboard`` (and no spec) -> (args with the draft edit list as spec, note)."""
    from src.storyboard import render
    from src.storyboard.doc import StoryboardError
    args = dict(args)
    ref = args.pop("storyboard")
    if args.get("spec") not in (None, "", {}):
        raise StoryboardError("give spec or storyboard, not both: storyboard makes a draft edit list; then get + "
                              "save your refined one")
    r, doc, panel = _load(owner, session_id, ref, args.get("project"))
    panels = [panel] if panel else doc["panels"]
    spec, notes = render.edit_list(doc, panels, owner)
    args["spec"] = _draft_placement(spec, doc, panels)
    note = (f"Draft edit list from storyboard {r['id']} (version {r['hash']}): {len(panels)} panel(s) as clips "
            "in order, layout as drawn. Refine with get + save." + (" " + "; ".join(notes) if notes else ""))
    return args, note


def _draft_placement(spec: Dict[str, Any], doc: Dict[str, Any], panels: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The draft's video clips placed like their blocks: the block's box (board px) as the clip's x, y (top-left),
    w, h in the video's authoring frame (scaled when the board's frame differs), its rotation as rotate; a
    block covering the board fills the frame. Clips follow the blocks in draft order."""
    from src.storyboard import render
    from src.storyboard.doc import hidden_layers, layer_of
    from src.video.placement import PLACE_KEYS, board_clip, frame_of
    vids = next((t.get("clips") or [] for t in spec.get("tracks") or [] if t.get("kind") == "video"), [])
    if not vids:
        return spec
    hid = hidden_layers(doc)
    blocks = [b for p in panels for b in p["blocks"]
              if layer_of(b) not in hid and render._video_link(b, p.get("source") or {})]
    board = (float(doc["width"]), float(doc["height"]))
    frame = frame_of(spec)
    for clip, b in zip(vids, blocks):
        for k in (*PLACE_KEYS, "fit"):
            clip.pop(k, None)
        clip.update(board_clip(b, board, frame))
    return spec
