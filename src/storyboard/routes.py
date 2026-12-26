"""/api/storyboard/* for the storyboard window and the project Storyboard tab. Owner-scoped like /api/video (a
chat must be the caller's, a project the caller's). Saves carry the version they started from (409 + the
current one on a conflict); every save keeps the replaced version in the board's history."""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of
from core.request_body import json_object
from src import constants as C

TOOL = "manage_storyboard"


def _scope(request: Request, chat: Optional[str], project: Optional[str]):
    from src.storyboard import store
    owner = owner_of(request)
    if chat:
        from src.chat.routes.sessions import verify_session_owner
        verify_session_owner(request, chat)
    try:
        return store.scope_for(owner, session_id=chat or None, project_id=project or None)
    except store.ScopeError as exc:
        raise HTTPException(exc.status, str(exc))


def _granted(chat: Optional[str]) -> bool:
    if not chat:
        return False
    try:
        from src.trust import chat_grants
        from src.trust.chat_grants import _history_of
        return any(e.get("name") == TOOL for e in chat_grants.effective(chat, _history_of(chat) or []))
    except Exception:
        return False


def _board(r: Optional[Dict[str, Any]], bid: str) -> Dict[str, Any]:
    if r is None:
        return {"id": bid, "doc": None, "hash": None}
    return {"id": r["id"], "doc": r["doc"], "hash": r["hash"], "error": r.get("error"),
            "notes": r.get("notes") or [], "updated_at": r.get("updated_at") or ""}


def _motion_catalogue() -> Dict[str, Any]:
    from src.storyboard.doc import motion_catalogue
    return motion_catalogue()


def state(scope, bid: Optional[str], *, chat: Optional[str]) -> Dict[str, Any]:
    from src.storyboard import store
    boards = store.list_boards(scope)
    pick = store.clean_id(bid) if bid else (boards[0]["id"] if boards else C.STORYBOARD_DEFAULT_ID)
    cur = store.read(scope, pick, who="ui")
    from src.storyboard import code_seed
    if cur is not None and not cur.get("error"):
        if code_seed.apply_preview(scope, pick):
            cur = store.read(scope, pick, who="ui")
    code = code_seed.preview_status(scope, cur["doc"]) if cur and not cur.get("error") else {"state": "none"}
    return {"scope": scope.public(), "granted": _granted(chat), "code": code, "deleted": store.deleted(scope),
            # available = a board exists here; a grant alone (request_tools "media" grants manage_storyboard
            # with every media tool) or a project chat must not offer an empty storyboard
            "available": bool(boards),
            "boards": boards, "board": _board(cur, pick), "kinds": list(C.STORYBOARD_BLOCK_KINDS),
            "motion": _motion_catalogue(),
            "limits": {"panels": C.STORYBOARD_MAX_PANELS, "blocks": C.STORYBOARD_MAX_BLOCKS,
                       "label": C.STORYBOARD_LABEL_MAX, "text": C.STORYBOARD_TEXT_MAX}}


def palette(scope, bid: str, panel_id: str) -> Dict[str, Any]:
    """The agent's elements for the palette: source elements of the panel not on it now (taken off, or never
    seeded), then pictures / animations / videos made in the scope's chats."""
    from src.storyboard import store
    from src.storyboard.seed import element_geometry
    out: List[Dict[str, Any]] = []
    r = store.read(scope, bid)
    doc = (r or {}).get("doc") or {}
    for p in doc.get("panels") or []:
        if panel_id and p.get("id") != panel_id:
            continue
        src = p.get("source") or {}
        if not isinstance(src.get("scene"), dict):
            continue
        on = {str(b.get("link") or "")[3:] for b in p.get("blocks") or [] if str(b.get("link") or "").startswith("el:")}
        try:
            geo = element_geometry(src["scene"])
        except Exception:
            continue
        kx, ky = doc["width"] / float(geo["width"]), doc["height"] / float(geo["height"])
        for e in geo["elements"]:
            if e["key"] in on:
                continue
            x, y, w, h = e["box"]
            out.append({"from": "element", "panel": p["id"], "kind": e["kind"], "label": e["label"] or e["type"],
                        "link": f"el:{e['key']}", "box": [round(x * kx, 1), round(y * ky, 1), round(w * kx, 1),
                                                         round(h * ky, 1)],
                        "rotate": round(e["rot"], 1), "shape": e["shape"], "colour": e["colour"]})
    try:
        from src.video.store import media_bin
        for m in media_bin(scope, limit=60):
            if m.get("from") != "gallery":
                continue
            out.append({"from": "media", "kind": "image", "label": m.get("name") or m["id"],
                        "link": m["src"], "url": m.get("url"), "media": m.get("kind"),
                        "description": "video clip" if m.get("kind") == "video" else ""})
    except Exception:
        pass
    return {"items": out[:200]}


def setup_storyboard_routes() -> APIRouter:
    router = APIRouter(prefix="/api/storyboard", tags=["storyboard"])

    def _save_err(exc):
        from src.storyboard import store
        from src.storyboard.doc import StoryboardError
        if isinstance(exc, store.Conflict):
            return HTTPException(409, {"message": str(exc).replace("manage_storyboard action=read, or ", ""),
                                       "current": exc.current})
        if isinstance(exc, StoryboardError):
            return HTTPException(400, "; ".join(exc.errors[:12]))
        if isinstance(exc, store.ScopeError):
            return HTTPException(exc.status, str(exc))
        return None

    @router.get("/state")
    async def sb_state(request: Request, chat: str = "", project: str = "", board: str = ""):
        scope = await asyncio.to_thread(_scope, request, chat, project)
        return await asyncio.to_thread(state, scope, board or None, chat=chat or None)

    @router.put("/doc")
    async def sb_save(request: Request, chat: str = "", project: str = "", board: str = ""):
        from src.storyboard import store
        body = await json_object(request)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        base = body.get("version")
        try:
            r = await asyncio.to_thread(store.save, scope, board or C.STORYBOARD_DEFAULT_ID, body.get("doc"),
                                        base="" if base is None else str(base), who="ui")
        except Exception as exc:  # noqa: BLE001
            err = _save_err(exc)
            if err is None:
                raise
            raise err
        return {"board": _board(r, r["id"])}

    @router.post("/new")
    async def sb_new(request: Request, chat: str = "", project: str = ""):
        from src.storyboard import store
        from src.storyboard.doc import empty
        body = await json_object(request, required=False)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        title = " ".join(str(body.get("title") or "").split())[:C.STORYBOARD_LABEL_MAX] or "Storyboard"
        taken = {b["id"] for b in await asyncio.to_thread(store.list_boards, scope)}
        base = store.clean_id(body.get("board") or ("main" if "main" not in taken else title))
        bid, n = base, 2
        while bid in taken:
            bid, n = f"{base}-{n}", n + 1
        r = await asyncio.to_thread(store.save, scope, bid, empty(title), base="", who="ui")
        return {"board": _board(r, r["id"])}

    @router.get("/rigs")
    async def sb_rigs(request: Request):
        from src.storyboard.rig_pose import catalogue
        return await asyncio.to_thread(catalogue, owner_of(request))

    @router.post("/rig-pose")
    async def sb_rig_pose(request: Request):
        from src.storyboard.rig_pose import pose_svg
        body = await json_object(request)
        pose = body.get("pose") if isinstance(body.get("pose"), dict) else {}
        try:
            return await asyncio.to_thread(pose_svg, owner_of(request), str(body.get("rig") or ""), pose,
                                           str(body.get("facing") or "right"), str(body.get("theme") or "dark"))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.get("/palette")
    async def sb_palette(request: Request, chat: str = "", project: str = "", board: str = "", panel: str = ""):
        from src.storyboard import store
        scope = await asyncio.to_thread(_scope, request, chat, project)
        return await asyncio.to_thread(palette, scope, store.clean_id(board or None), panel)

    @router.get("/history")
    async def sb_history(request: Request, chat: str = "", project: str = "", board: str = ""):
        from src.storyboard import store
        scope = await asyncio.to_thread(_scope, request, chat, project)
        return {"versions": await asyncio.to_thread(store.history, scope, store.clean_id(board or None))}

    @router.post("/restore")
    async def sb_restore(request: Request, chat: str = "", project: str = "", board: str = ""):
        from src.storyboard import store
        body = await json_object(request)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        base = body.get("version")
        try:
            r = await asyncio.to_thread(store.restore, scope, board or C.STORYBOARD_DEFAULT_ID, str(body.get("to") or ""),
                                        base="" if base is None else str(base), who="ui")
        except Exception as exc:  # noqa: BLE001
            err = _save_err(exc)
            if err is None:
                raise
            raise err
        return {"board": _board(r, r["id"])}

    @router.post("/save-as")
    async def sb_save_as(request: Request, chat: str = "", project: str = "", board: str = ""):
        from src.storyboard import store
        body = await json_object(request)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        target = None
        where = str(body.get("to") or "")
        if where == "project" and scope.kind == "chat" and chat:
            from src.projects import store as projects
            p = await asyncio.to_thread(projects.project_of_session, chat, owner_of(request))
            if not p:
                raise HTTPException(400, "This chat is not in a project.")
            target = await asyncio.to_thread(_scope, request, "", str(p["id"]))
        elif where == "chat" and scope.kind == "project" and chat:
            from src.video.store import Scope as _S
            from src.workspace.files import chat_home
            import os as _os
            home = await asyncio.to_thread(chat_home, owner_of(request), chat, create=True)
            if not home:
                raise HTTPException(409, "This chat has no workspace folder.")
            target = _S("chat", chat, owner_of(request), _os.path.realpath(home), chat)
        try:
            r = await asyncio.to_thread(store.save_as, scope, board or C.STORYBOARD_DEFAULT_ID, str(body.get("name") or ""),
                                        target=target, who="ui")
        except Exception as exc:  # noqa: BLE001
            err = _save_err(exc)
            if err is None:
                raise
            raise err
        return {"board": _board(r, r["id"]), "scope": (target or scope).public()}

    @router.post("/rename")
    async def sb_rename(request: Request, chat: str = "", project: str = "", board: str = ""):
        from src.storyboard import store
        body = await json_object(request)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        base = body.get("version")
        try:
            r = await asyncio.to_thread(store.rename, scope, board or C.STORYBOARD_DEFAULT_ID, str(body.get("name") or ""),
                                        base=None if base is None else str(base), who="ui")
        except Exception as exc:  # noqa: BLE001
            err = _save_err(exc)
            if err is None:
                raise
            raise err
        return {"board": _board(r, r["id"])}

    @router.post("/delete")
    async def sb_delete(request: Request, chat: str = "", project: str = "", board: str = ""):
        from src.storyboard import store
        scope = await asyncio.to_thread(_scope, request, chat, project)
        try:
            out = await asyncio.to_thread(store.delete, scope, board or C.STORYBOARD_DEFAULT_ID)
        except store.ScopeError as exc:
            raise HTTPException(exc.status, str(exc))
        return out

    @router.post("/undelete")
    async def sb_undelete(request: Request, chat: str = "", project: str = ""):
        from src.storyboard import store
        body = await json_object(request)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        try:
            r = await asyncio.to_thread(store.restore_deleted, scope, str(body.get("token") or ""), who="ui")
        except store.ScopeError as exc:
            raise HTTPException(exc.status, str(exc))
        return {"board": _board(r, r["id"])}

    @router.post("/refresh-preview")
    async def sb_refresh_preview(request: Request, chat: str = "", project: str = "", board: str = ""):
        """"Refresh preview": write the draft-preview script and mark it asked for; the text asks the agent to run
        it with its python tool (the run goes through the chat's gate like any python call)."""
        from src.tools.impl import storyboard as SB
        owner = owner_of(request)
        scope = await asyncio.to_thread(_scope, request, chat, project)
        args = {"storyboard": board or C.STORYBOARD_DEFAULT_ID, "project": scope.id if scope.kind == "project" else ""}
        try:
            out = await asyncio.to_thread(SB._run, "refresh_preview", args, owner, chat or scope.session_id or None)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, str(exc).split("\n")[0][:300])
        if out.get("exit_code", 0) != 0:
            raise HTTPException(400, str(out.get("error") or "Not seeded from a script"))
        line = str(out["output"]).split("python tool ", 1)[-1]
        return {"text": f"Refresh the storyboard's draft preview from the code: run {line} with the python tool, then "
                        f"read storyboard {args['storyboard']}.", "version": out.get("version")}

    @router.post("/visual/{image_id}/board")
    async def sb_visual_board(request: Request, image_id: str, chat: str = ""):
        from src.storyboard import visual as SV
        body = await json_object(request, required=False) or {}
        owner = owner_of(request)
        if chat:
            from src.chat.routes.sessions import verify_session_owner
            verify_session_owner(request, chat)
        try:
            scope, r, why = await asyncio.to_thread(SV.ensure, owner, chat or None, image_id,
                                                    refresh=bool(body.get("refresh")))
        except Exception as exc:  # noqa: BLE001
            return {"board": None, "reason": str(exc)[:200]}
        return {"board": r["id"] if r else None, "scope": scope.public(), "reason": why}

    async def _visual_args(request: Request, image_id: str, chat: str):
        from src.storyboard import store
        from src.storyboard import visual as SV
        data = await json_object(request)
        owner = owner_of(request)
        doc = None
        if chat:
            from src.chat.routes.sessions import verify_session_owner
            verify_session_owner(request, chat)
            try:
                scope = await asyncio.to_thread(store.scope_for, owner, session_id=chat)
                r = await asyncio.to_thread(store.read, scope, SV.board_id(image_id))
                doc = r["doc"] if r and not r.get("error") else None
            except Exception:  # noqa: BLE001
                doc = None
        fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        theme = str(data.get("theme") or fields.get("theme") or "") or None
        return owner, data, doc, fields, theme

    @router.post("/visual/{image_id}/preview")
    async def sb_visual_preview(request: Request, image_id: str, chat: str = ""):
        from fastapi.responses import Response
        from src.storyboard import visual as SV
        owner, data, doc, fields, theme = await _visual_args(request, image_id, chat)
        try:
            raw, media = await asyncio.to_thread(SV.preview_bytes, owner, chat or None, image_id, fields, theme, doc,
                                                 bool(data.get("motion")))
        except Exception as exc:  # noqa: BLE001  # not theirs (404) / a field the renderer refuses: say it
            raise HTTPException(getattr(exc, "status", 400), str(exc).split("\n\nExpected")[0][:600])
        return Response(raw, media_type=media, headers={"Cache-Control": "no-store"})

    @router.post("/visual/{image_id}/apply")
    async def sb_visual_apply(request: Request, image_id: str, chat: str = ""):
        from core.deps import is_delegated_credential
        from src.storyboard import visual as SV
        owner, data, doc, fields, theme = await _visual_args(request, image_id, chat)
        try:
            out = await asyncio.to_thread(SV.apply, owner, chat or None, image_id, fields, theme, doc,
                                          caption_source=None if is_delegated_credential(request) else "app")
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(getattr(exc, "status", 400), str(exc).split("\n\nExpected")[0][:600])
        if out.get("layout") and chat:
            await asyncio.to_thread(SV.ensure, owner, chat, image_id, refresh=True)
        return {"ok": True, **out}

    @router.post("/send")
    async def sb_send(request: Request, chat: str = "", project: str = "", board: str = ""):
        """Change summary since the agent last read the board (all of it the first time), for "Send to agent";
        the board counts as seen by the agent from here."""
        from src.storyboard import store
        from src.storyboard.doc import summary
        scope = await asyncio.to_thread(_scope, request, chat, project)
        bid = store.clean_id(board or None)

        def _make():
            r = store.read(scope, bid)
            if r is None or r.get("error"):
                raise HTTPException(404 if r is None else 409, "Nothing to send: the storyboard is missing or broken.")
            old = store.agent_seen(scope, bid)
            lines = summary(old, r["doc"])
            store.mark_agent_seen(scope, bid, r["doc"])
            return r, lines, old is None

        r, lines, first = await asyncio.to_thread(_make)
        title = r["doc"].get("title") or bid
        ref = bid if scope.kind == "chat" else f"{bid} (project {scope.id})"
        if not lines:
            text = (f"Storyboard \"{title}\" ({ref}, version {r['hash']}): no changes since you last read it. "
                    f"Read it with manage_storyboard action=read storyboard={bid} and carry on.")
        else:
            lead = "here is the board" if first else "my changes since you last read it"
            text = (f"Storyboard \"{title}\" ({ref}, version {r['hash']}), {lead}:\n"
                    + "\n".join(f"- {x}" for x in lines)
                    + f"\nRead it with manage_storyboard action=read storyboard={bid} (preview for the picture) and "
                      "refine from it; the boxes are rough intent, not exact.")
        return {"text": text, "changes": len(lines), "version": r["hash"]}

    return router
