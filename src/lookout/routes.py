"""Lookout side-reviewer routes. Owner only."""
import logging
import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from src.lookout import core as lookout
from src.vault import history as vault_history
from core import private_chats
from core.deps import effective_user, require_user
from core.request_body import json_object

logger = logging.getLogger(__name__)


def setup_lookout_routes(session_manager, memory_manager=None, skills_manager=None,
                         preset_manager=None, memory_vector=None) -> APIRouter:
    from src.chat.routes.sessions import get_owned_session_or_404
    lookout.bind(session_manager=session_manager, memory_manager=memory_manager,
                 skills_manager=skills_manager, preset_manager=preset_manager, memory_vector=memory_vector)
    from src.data.maintenance import refuse_writes_during
    router = APIRouter(prefix="/api/lookout", tags=["lookout"],
                       dependencies=[Depends(vault_history.as_user), Depends(refuse_writes_during)])

    def _session(request: Request, session_id: str):
        return get_owned_session_or_404(request, session_id, session_manager)

    def _owner(request: Request, sess) -> str:
        return effective_user(request) or getattr(sess, "owner", None) or ""


    def _pane_session(request: Request, data: Dict[str, Any]):
        """Owner-checked current chat (model fallback); None if not given."""
        sid = str(data.get("session_id") or "").strip()
        if not sid:
            return None
        return _session(request, sid)

    def _approval_guard(request: Request) -> str:
        from src.tools.runtime.authority import require_user_approval_request
        from core.deps import is_delegated_credential
        owner = require_user(request)
        require_user_approval_request(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot run Lookout actions.")
        return effective_user(request) or owner or ""

    async def _pane_look(request: Request, question: str = "") -> Dict[str, Any]:
        from src.lookout import pane as lookout_pane
        data = await json_object(request, required=False)
        sess = _pane_session(request, data)
        owner = effective_user(request) or ""
        pane = data.get("pane") if isinstance(data.get("pane"), dict) else {}
        return await lookout_pane.look(owner, pane, data.get("context"), question=question, sess=sess,
                                       incognito=bool(data.get("incognito")),
                                       auto=data.get("auto") is True)

    @router.post("/pane/review")
    async def pane_review(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        """Focused pane view: manual area guide, server-read data, opinion, cards."""
        return await _pane_look(request)

    @router.post("/pane/ask")
    async def pane_ask(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        data = await json_object(request, required=False)
        question = str(data.get("question") or "").strip()
        if not question:
            return {"ok": False, "error": "Ask Lookout a question."}
        return await _pane_look(request, question=question)

    @router.get("/pane/config")
    async def pane_config(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        """Pane config: review-on-open panes, pane -> area map, card names."""
        from src.lookout import config as lookout_config, pane as lookout_pane
        return {"enabled": lookout.enabled(), "pane_auto": lookout_config.pane_auto(),
                "area_by_pane": dict(lookout_pane.AREA_BY_PANE), "labels": lookout_config.labels()}

    @router.post("/pane/actions/{sug_id}/run")
    async def pane_run(request: Request, sug_id: str) -> Dict[str, Any]:
        """Run action card after user Confirm only."""
        from src.lookout import pane as lookout_pane
        owner = _approval_guard(request)
        data = await json_object(request, required=False)
        sess = _pane_session(request, data)
        try:
            return await lookout_pane.run_action(owner, sug_id, confirmed=data.get("confirm") is True,
                                                 session_id=str(getattr(sess, "id", "") or ""))
        except KeyError:
            raise HTTPException(404, "No such suggestion")
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/pane/actions/{sug_id}/undo")
    async def pane_undo(request: Request, sug_id: str) -> Dict[str, Any]:
        """Done action card Undo (inverse call, once)."""
        from src.lookout import pane as lookout_pane
        owner = _approval_guard(request)
        data = await json_object(request, required=False)
        sess = _pane_session(request, data)
        try:
            return await lookout_pane.undo_action(owner, sug_id, session_id=str(getattr(sess, "id", "") or ""))
        except KeyError:
            raise HTTPException(404, "No such suggestion")
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/pane/actions/{sug_id}/dismiss")
    async def pane_dismiss(request: Request, sug_id: str, user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.lookout import pane as lookout_pane
        if not lookout_pane.dismiss(effective_user(request) or "", sug_id):
            raise HTTPException(404, "No such suggestion")
        return {"ok": True}

    @router.post("/pane/actions/{sug_id}/restore")
    async def pane_restore(request: Request, sug_id: str, user: str = Depends(require_user)) -> Dict[str, Any]:
        """Dismiss toast Undo."""
        from src.lookout import pane as lookout_pane
        card = lookout_pane.restore(effective_user(request) or "", sug_id)
        if not card:
            raise HTTPException(404, "No such dismissed suggestion")
        return {"ok": True, "suggestion": card}

    @router.get("/pane/last")
    async def pane_last(request: Request, pane: str = "", user: str = Depends(require_user)) -> Dict[str, Any]:
        """Latest pane look; survives reload, dismissed cards stay gone."""
        from src.lookout import pane as lookout_pane
        out = lookout_pane.last_result(effective_user(request) or "", str(pane or "")[:120])
        return out or {"ok": False}


    @router.get("/review")
    async def review_status(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        """System review state: last review, report path, counts, running, cards."""
        import asyncio
        from src.lookout import review_entry
        return await asyncio.to_thread(review_entry.status, effective_user(request) or "")

    @router.post("/review/cards/dismiss-all")
    async def review_dismiss_all(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.lookout import review as lookout_review
        return {"ok": True, "dismissed": lookout_review.dismiss_open_cards(effective_user(request) or "")}

    @router.post("/review/cards/restore")
    async def review_restore_cards(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.lookout import review as lookout_review
        data = await json_object(request, required=False)
        ids = data.get("ids") if isinstance(data.get("ids"), list) else []
        return {"ok": True, "restored": lookout_review.restore_cards(effective_user(request) or "", ids)}

    @router.post("/review/issues/clear")
    async def review_clear_issues(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.lookout import review as lookout_review
        data = await json_object(request, required=False)
        ids = data.get("ids") if isinstance(data.get("ids"), list) else []
        return {"ok": True, "cleared": lookout_review.clear_issues(effective_user(request) or "", ids, by="user")}

    @router.post("/review/issues/restore")
    async def review_restore_issues(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.lookout import review as lookout_review
        data = await json_object(request, required=False)
        ids = data.get("ids") if isinstance(data.get("ids"), list) else []
        return {"ok": True, "restored": lookout_review.restore_issues(effective_user(request) or "", ids)}

    @router.post("/review/run")
    async def review_run(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        """Run caller's "Lookout: System Review"; admin's also covers system-wide data."""
        from src.lookout import review_entry
        from core.deps import is_delegated_credential
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot start a system review.")
        try:
            out = await review_entry.start(effective_user(request) or "")
        except review_entry.EntryError as exc:
            from src.data.housekeeping_runs import PrivilegeError
            msg = str(exc)
            if isinstance(exc.__cause__, PrivilegeError):
                raise HTTPException(403, msg)
            raise HTTPException(409 if "already running" in msg else 400, msg)
        return {"ok": True, **out}


    @router.get("/quality")
    async def quality_card(request: Request, live: int = 1, user: str = Depends(require_user)) -> Dict[str, Any]:
        """This week's quality signals per area vs stored weeks; notes on what went wrong."""
        import asyncio
        from src.lookout import quality
        return await asyncio.to_thread(quality.card, effective_user(request) or "", live=bool(live))

    @router.post("/quality/notes/{note_id}/dismiss")
    async def quality_note_dismiss(request: Request, note_id: str) -> Dict[str, Any]:
        """Drop a note (user only, never API tokens / agent turns)."""
        from src.lookout import quality_notes
        owner = _approval_guard(request)
        try:
            quality_notes.dismiss(owner, note_id[:40])
        except quality_notes.NoteError as exc:
            raise HTTPException(404, str(exc))
        return {"ok": True, "id": note_id[:40]}


    @router.get("/settings/meta")
    async def settings_meta(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        """Settings page data: feedback types, pane actions, modes, history, fixed frames."""
        from src.lookout import config as lookout_config
        return lookout_config.meta()

    @router.post("/settings/instructions")
    async def settings_instructions(request: Request) -> Dict[str, Any]:
        """Save or reset ("") one mode's instructions; old text to history. User click only, admin."""
        from core.middleware import require_admin
        from src.lookout import config as lookout_config
        _approval_guard(request)
        require_admin(request)
        data = await json_object(request, required=False)
        try:
            lookout_config.save_instructions(str(data.get("mode") or ""), data.get("text") or "")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True, **lookout_config.meta()}

    @router.get("/log")
    async def get_log(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        from src.lookout import log as lookout_log
        return lookout_log.view(effective_user(request) or "")

    @router.post("/log/clear")
    async def clear_log(request: Request) -> Dict[str, Any]:
        from src.lookout import log as lookout_log
        owner = _approval_guard(request)
        return {"ok": True, **lookout_log.clear_with_undo(owner)}

    @router.post("/log/restore")
    async def restore_log(request: Request) -> Dict[str, Any]:
        from src.lookout import log as lookout_log
        owner = _approval_guard(request)
        data = await json_object(request, required=False)
        try:
            restored = lookout_log.restore(owner, str(data.get("undo") or ""))
        except KeyError:
            raise HTTPException(410, "Too late to undo the Clear")
        return {"ok": True, "restored": restored}


    @router.get("/effects/trends")
    async def effects_trends(request: Request, user: str = Depends(require_user)) -> Dict[str, Any]:
        import asyncio
        from src.lookout import effects
        owner = effective_user(request) or ""
        try:
            await asyncio.to_thread(effects.settle_pending, owner)
        except Exception as exc:
            logger.debug("Lookout effects not settled: %s", exc)
        return await asyncio.to_thread(effects.trends, owner)

    def _export_guard(request: Request) -> str:
        from core.middleware import require_admin
        owner = _approval_guard(request)
        require_admin(request)
        return owner

    @router.post("/effects/export")
    async def effects_export_start(request: Request) -> Dict[str, Any]:
        from src.lookout import effects_export
        owner = _export_guard(request)
        data = await json_object(request, required=False)
        try:
            days = int(data.get("days") or 30)
        except (TypeError, ValueError):
            raise HTTPException(400, "days must be a number")
        auth = getattr(request.app.state, "auth_manager", None)
        try:
            users = [u["username"] for u in auth.list_users()] if auth is not None else []
        except Exception:
            users = []
        try:
            return {"ok": True, "job": effects_export.start(owner, days, usernames=users)}
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.get("/effects/export/{job_id}")
    async def effects_export_status(request: Request, job_id: str) -> Dict[str, Any]:
        from src.lookout import effects_export
        owner = _export_guard(request)
        j = effects_export.job(job_id, owner)
        if j is None:
            raise HTTPException(404, "No such export")
        return {"ok": True, "job": effects_export.public(j)}

    @router.get("/effects/export/{job_id}/download")
    async def effects_export_download(request: Request, job_id: str):
        from fastapi.responses import Response
        from src.lookout import effects_export
        owner = _export_guard(request)
        j = effects_export.job(job_id, owner)
        if j is None or not j.get("zip"):
            raise HTTPException(404, "No such export")
        name = f"lookout-effects-{j['days']}d-{time.strftime('%Y%m%d')}.zip"
        return Response(j["zip"], media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}"',
                                 "Cache-Control": "no-store"})


    def _chat_name(sess) -> str:
        return " ".join(str(getattr(sess, "name", "") or "").split())[:80] or "Untitled chat"

    def _folder_of(session_id: str) -> str:
        from core.database import Session as SessionRow, SessionLocal
        with SessionLocal() as db:
            try:
                row = db.query(SessionRow.folder).filter(SessionRow.id == session_id).first()
                return str((row[0] if row else "") or "")
            except Exception:
                return ""

    @router.post("/send")
    async def send_to_chat(request: Request) -> Dict[str, Any]:
        """Queue Lookout result as note for chosen chat. Text/untrusted flag from stored result, never browser."""
        owner = _approval_guard(request)
        data = await json_object(request, required=False)
        target = _session(request, str(data.get("target_session_id") or "").strip())
        if _folder_of(target.id).strip().lower() == "assistant":
            raise HTTPException(400, "Lookout notes do not go to the Assistant's chats.")
        src = data.get("source") if isinstance(data.get("source"), dict) else {}
        kind = str(src.get("kind") or "")
        sid = str(src.get("id") or "")
        if kind == "chat":
            from_sess = _session(request, str(src.get("session_id") or "").strip())
            if target.id != from_sess.id:
                raise HTTPException(400, "This chat's Lookout results go to this chat only.")
            card = lookout._find(lookout.load(from_sess.id), sid)
            if not card or card.get("status") not in ("new", "sent"):
                raise HTTPException(404, "No such suggestion")
            if card.get("sent_to_chat") or card.get("status") == "sent":
                raise HTTPException(409, "Already sent to this chat.")
            ckind = str(card.get("kind") or "")
            payload = card.get("payload") or {}
            text = lookout.sent_text(f"its review of the chat \"{_chat_name(from_sess)}\"",
                                     lookout.SEND_LABELS.get(ckind, "Suggestion"), str(card.get("text") or ""),
                                     reason=str(card.get("reason") or ""),
                                     question=str(payload.get("question") or "") if ckind == lookout.LOOKOUT_ANSWER_KIND else "")
            untrusted = bool(card.get("untrusted"))
            origin = _chat_name(from_sess)
            summary = str(card.get("text") or "")
        elif kind in ("pane", "pane_view"):
            from src.lookout import pane as lookout_pane
            if kind == "pane":
                card = lookout_pane.find(owner, sid)
                if not card or card.get("status") == "dismissed":
                    raise HTTPException(404, "No such suggestion")
                if card.get("sent_to"):
                    raise HTTPException(409, f"Already sent to {card['sent_to']}.")
                area = lookout_pane.AREA_LABELS.get(card.get("area") or "", "a window")
                text = lookout.sent_text(f"a look at {area}", lookout.SEND_LABELS.get(card.get("kind") or "", "Suggestion"),
                                         str(card.get("text") or ""), reason=str(card.get("reason") or ""),
                                         question=str(card.get("question") or ""))
                ckind = "pane_" + str(card.get("kind") or "")
                summary = str(card.get("text") or "")
            else:
                card = lookout_pane.find_view(owner, sid)
                if not card:
                    raise HTTPException(404, "No such result")
                if card.get("sent_to"):
                    raise HTTPException(409, f"Already sent to {card['sent_to']}.")
                area = card.get("label") or "a window"
                question = str(card.get("question") or "")
                text = lookout.sent_text(f"a look at {area}", "Answer" if question else "View",
                                         str(card.get("view") or ""), question=question)
                ckind = "pane_answer" if question else "pane_view"
                summary = str(card.get("view") or "")
            untrusted = bool(card.get("untrusted"))
            origin = str(area)
        else:
            raise HTTPException(400, "Unknown source")
        if private_chats.has(target.id):
            raise HTTPException(400, lookout.OFF_INCOGNITO)
        note = lookout.send_to_chat(target.id, text, untrusted=untrusted, kind=ckind, origin=origin,
                                    summary=summary, source={"kind": kind, "id": sid},
                                    where="" if kind == "chat" else str(card.get("area") or ""))
        if kind == "chat":
            lookout.mark_sent(target.id, sid)
        else:
            from src.lookout import pane as _lp
            _lp.mark_sent(owner, sid, _chat_name(target), view=kind == "pane_view")
        from src.lookout import log as lookout_log
        lookout_log.record(owner, "sent" if kind == "chat" else "sent_to_chat", card=sid,
                           kind=ckind.replace("pane_", ""),
                           where="chat" if kind == "chat" else str(card.get("area") or ""), chat=target.id)
        return {"ok": True, "note": note, "target": {"id": target.id, "name": _chat_name(target)}}

    @router.post("/{session_id}/notes/{note_id}/remove")
    async def remove_note(request: Request, session_id: str, note_id: str,
                          user: str = Depends(require_user)) -> Dict[str, Any]:
        """Composer chip x: drop queued note."""
        _session(request, session_id)
        note = lookout.queued_note(session_id, note_id) or {}
        if not lookout.remove_note(session_id, note_id):
            raise HTTPException(404, "No such note")
        src = note.get("source") or {}
        if src.get("kind") == "chat":
            lookout.mark_sent(session_id, src.get("id") or "", sent=False)
        elif src.get("kind") in ("pane", "pane_view"):
            from src.lookout import pane as lookout_pane
            lookout_pane.mark_sent(effective_user(request) or "", src.get("id") or "", "",
                                   view=src.get("kind") == "pane_view")
        return {"ok": True}

    @router.get("/{session_id}")
    async def get_state(request: Request, session_id: str, user: str = Depends(require_user)) -> Dict[str, Any]:
        _session(request, session_id)
        out = lookout.public(lookout.load(session_id))
        if lookout.first_pending(session_id):
            out.update({"running": True, "running_label": lookout.LOOKOUT_RUNNING_LABELS["first"]})
        return out

    @router.post("/{session_id}/tick")
    async def tick(request: Request, session_id: str, user: str = Depends(require_user)) -> Dict[str, Any]:
        sess = _session(request, session_id)
        data = await json_object(request, required=False)
        out = lookout.tick(sess, _owner(request, sess), incognito=bool(data.get("incognito")),
                           memory_manager=memory_manager, skills_manager=skills_manager,
                           preset_manager=preset_manager)
        out.pop("task", None)
        return out

    @router.post("/{session_id}/run")
    async def run_now(request: Request, session_id: str, user: str = Depends(require_user)) -> Dict[str, Any]:
        """Review now: skips every-N counter and mute."""
        sess = _session(request, session_id)
        data = await json_object(request, required=False)
        out = lookout.run_now(sess, _owner(request, sess), incognito=bool(data.get("incognito")),
                              memory_manager=memory_manager, skills_manager=skills_manager,
                              preset_manager=preset_manager)
        out.pop("task", None)
        return out

    @router.post("/{session_id}/ask")
    async def ask(request: Request, session_id: str, user: str = Depends(require_user)) -> Dict[str, Any]:
        """User question to Lookout; answer becomes card."""
        _approval_guard(request)
        sess = _session(request, session_id)
        data = await json_object(request, required=False)
        if data.get("incognito"):
            raise HTTPException(400, "Lookout is off in Nobody chats")
        out = await lookout.ask(sess, _owner(request, sess), str(data.get("question") or ""),
                                asker="user", memory_manager=memory_manager,
                                skills_manager=skills_manager, preset_manager=preset_manager)
        if not out.get("ok"):
            return {"ok": False, "error": out.get("error") or "Lookout could not answer"}
        return {"ok": True, "suggestion": lookout.record_answer(session_id, out, owner=_owner(request, sess))}

    @router.post("/{session_id}/suggestions/{sug_id}/accept")
    async def accept(request: Request, session_id: str, sug_id: str,
                     user: str = Depends(require_user)) -> Dict[str, Any]:
        _approval_guard(request)
        sess = _session(request, session_id)
        try:
            card = next((c for c in lookout.load(session_id).get("suggestions", []) if c.get("id") == sug_id), None)
            if card is not None and card.get("kind") == "lesson":
                return await lookout.accept_lesson(session_id, sug_id, owner=_owner(request, sess) or None,
                                                   memory_manager=memory_manager, memory_vector=memory_vector,
                                                   skills_manager=skills_manager)
            return lookout.accept(session_id, sug_id, owner=_owner(request, sess) or None,
                                  memory_manager=memory_manager, memory_vector=memory_vector)
        except KeyError:
            raise HTTPException(404, "No such suggestion")
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/{session_id}/suggestions/{sug_id}/undo")
    async def undo_lesson(request: Request, session_id: str, sug_id: str,
                          user: str = Depends(require_user)) -> Dict[str, Any]:
        """Undo saved entity / wiki lesson."""
        _approval_guard(request)
        sess = _session(request, session_id)
        try:
            return lookout.undo_lesson(session_id, sug_id, owner=_owner(request, sess) or None)
        except KeyError:
            raise HTTPException(404, "No such suggestion")
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/{session_id}/suggestions/{sug_id}/dismiss")
    async def dismiss(request: Request, session_id: str, sug_id: str,
                      user: str = Depends(require_user)) -> Dict[str, Any]:
        sess = _session(request, session_id)
        if not lookout.dismiss(session_id, sug_id, owner=_owner(request, sess)):
            raise HTTPException(404, "No such suggestion")
        return {"ok": True}

    @router.post("/{session_id}/suggestions/{sug_id}/restore")
    async def restore(request: Request, session_id: str, sug_id: str,
                      user: str = Depends(require_user)) -> Dict[str, Any]:
        """Dismiss toast Undo."""
        sess = _session(request, session_id)
        card = lookout.restore(session_id, sug_id, owner=_owner(request, sess))
        if not card:
            raise HTTPException(404, "No such dismissed suggestion")
        return {"ok": True, "suggestion": card}

    @router.post("/{session_id}/mute")
    async def mute(request: Request, session_id: str, user: str = Depends(require_user)) -> Dict[str, Any]:
        _session(request, session_id)
        data = await json_object(request, required=False)
        lookout.set_muted(session_id, bool(data.get("muted", True)))
        return {"ok": True, "muted": bool(data.get("muted", True))}

    return router
