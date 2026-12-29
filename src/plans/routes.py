"""Chat plan routes (src/plans/store.py), owner-scoped."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from core.deps import get_current_user
from core.request_body import json_object


def setup_plan_routes():
    router = APIRouter(prefix="/api/plans", tags=["plans"])

    def _plan_or_404(owner, plan_id):
        from src.plans import store as plans_store
        plan = plans_store.get(owner, plan_id)
        if plan is None:
            raise HTTPException(404, "Plan not found")
        return plan

    @router.get("")
    async def chat_plans_of(request: Request, session_id: str = ""):
        """``{plans, current}``: chat's plans (newest first) + rail's one."""
        from src.plans import store as plans_store
        owner = get_current_user(request)
        plans = plans_store.for_chat(owner, session_id.strip())
        current = plans_store.current(owner, session_id.strip())
        return {"plans": plans, "current": current}

    @router.post("/watch")
    async def watch(request: Request):
        """Body ``{session_id}``; plan rail heartbeat from visible tab. No heartbeat for PLAN_WATCH_SECONDS on change
        -> away notice."""
        from src.plans import store as plans_store
        owner = _consent_owner(request)
        body = await json_object(request, required=False)
        plans_store.watch(owner, str(body.get("session_id") or "").strip()[:128])
        return {"ok": True}

    @router.get("/state")
    async def get_plan_state(request: Request, session_id: str = ""):
        from src.plans import chat_type
        sid = session_id.strip()[:128]
        return {"session_id": sid, **await asyncio.to_thread(chat_type.view, sid, get_current_user(request))}

    @router.put("/state")
    async def put_plan_state(request: Request):
        """Body ``{session_id, state, approval?}`` -> what the chat is on now (a running goal stays). Person's click
        only: never tool loopback or token."""
        from src.plans import state as plan_state
        owner = _consent_owner(request)
        body = await json_object(request, required=False)
        sid = str(body.get("session_id") or "").strip()[:128]
        if plan_state.clean(body.get("state")) is None:
            raise HTTPException(400, "state must be auto, ask, plan, goal or research")
        no = await asyncio.to_thread(plan_state.refused, sid, plan_state.clean(body.get("state")))
        if no:
            raise HTTPException(409, no)
        extra = {"approval": body.get("approval")} if "approval" in body else {}
        saved = await asyncio.to_thread(plan_state.set, sid, body.get("state"), owner, by="", **extra)
        if saved is None:
            raise HTTPException(404, "Chat not found")
        return {"session_id": sid, **await asyncio.to_thread(plan_state.view, sid, owner)}

    @router.post("/state/{sid}/lines/{marker_id}/{action}")
    async def answer_type_line(request: Request, sid: str, marker_id: str, action: str):
        """The user's Undo of the agent's switch, or their yes to its suggestion."""
        from src.chat.routes.sessions import verify_session_owner
        from src.plans import chat_type
        owner = _consent_owner(request)
        verify_session_owner(request, sid)
        try:
            if action == "undo":
                return await chat_type.undo(sid, owner, marker_id)
            if action == "accept":
                return await asyncio.to_thread(chat_type.accept, sid, owner, marker_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc.args[0]))
        except chat_type.NothingLeft as exc:
            return JSONResponse({"detail": str(exc), "line": exc.line}, status_code=409)
        except chat_type.ChangeError as exc:
            raise HTTPException(409, str(exc))
        raise HTTPException(404, "Unknown action")

    @router.get("/{plan_id}")
    async def get_plan(request: Request, plan_id: str):
        """Plan as card shows it: ``{id, kind, status, title, goal, steps, risks, current, ...}``."""
        return _plan_or_404(get_current_user(request), plan_id)

    @router.put("/{plan_id}")
    async def edit_plan(request: Request, plan_id: str):
        """Inline edit, body ``{title?, goal?, steps: [{text, done, tools?}], version?}``.
        ``version`` = editor's loaded one; newer or dropped stored plan -> 409 ``{detail, plan}``."""
        from src.plans import store as plans_store
        owner = get_current_user(request)
        body = await json_object(request, required=False)
        _plan_or_404(owner, plan_id)
        if body.get("steps") is not None and not isinstance(body.get("steps"), list):
            raise HTTPException(400, "steps must be a list")
        try:
            return plans_store.edit(owner, plan_id, title=body.get("title"), goal=body.get("goal"),
                                   steps=body.get("steps"), base_version=body.get("version"))
        except plans_store.PlanConflict as exc:
            return JSONResponse({"detail": str(exc), "plan": exc.plan}, status_code=409)
        except plans_store.PlanError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/{plan_id}/approve")
    async def approve(request: Request, plan_id: str):
        """Make plan chat's active plan for next turns."""
        from src.plans import store as plans_store
        from src.projects import guided
        owner = get_current_user(request)
        plan = _plan_or_404(owner, plan_id)
        if plan["status"] == "dropped":
            raise HTTPException(409, "This plan was dropped")
        if not plan.get("session_id"):
            raise HTTPException(409, "This plan has no chat")
        person = _person_click(request)
        if plan.get("brief") and not person:
            raise HTTPException(403, "This plan waits for the user's own Start.")
        try:
            if plan.get("brief"):
                await asyncio.to_thread(guided.reopen, plan["session_id"], owner or "")
            approved = await asyncio.to_thread(plans_store.approve, owner, plan_id)
        except (plans_store.PlanError, guided.RunError) as exc:
            raise HTTPException(409, str(exc))
        if person:
            _grant_plan_tools(approved or plan)
        out = {"plan": approved}
        event = await asyncio.to_thread(_plan_persona_switch, owner, approved or plan, person)
        if event:
            out["persona_event"] = event
        return out

    def _person_click(request: Request) -> bool:
        """The person's own click: never tool loopback or API token."""
        from src.tools.runtime.authority import require_user_approval_request
        from core.deps import is_delegated_credential
        try:
            require_user_approval_request(request)
        except HTTPException:
            return False
        return not is_delegated_credential(request)

    def _plan_persona_switch(owner, plan: dict, by_user: bool):
        """Approval switches the chat to the plan's persona (handoff.plan_switch)."""
        if not (plan or {}).get("persona"):
            return None
        from core.models import get_session_manager_instance
        from src.agent.personas import handoff as persona_handoff
        from src.data.owner_data import _preset_manager
        try:
            sm = get_session_manager_instance()
            sess = sm.get_session(plan["session_id"]) if sm else None
            return persona_handoff.plan_switch(sm, sess, owner, _preset_manager(), plan, by_user=by_user)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("plan persona switch skipped", exc_info=True)
            return None

    @router.post("/{plan_id}/persona")
    async def set_persona(request: Request, plan_id: str):
        """Body ``{persona}`` (id; "" = keep the chat's) -> plan; proposed plans only."""
        from src.agent.personas import handoff as persona_handoff
        from src.data.owner_data import _preset_manager
        from src.plans import store as plans_store
        owner = get_current_user(request)
        body = await json_object(request, required=False)
        _plan_or_404(owner, plan_id)
        if persona_handoff.auto_switch_mode() == "off":
            raise HTTPException(409, "Persona switching is off (Settings > Personas).")
        try:
            label = persona_handoff.plan_persona(body.get("persona"), _preset_manager(), owner)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        try:
            return {"plan": plans_store.set_persona(owner, plan_id, label)}
        except plans_store.PlanConflict as exc:
            return JSONResponse({"detail": str(exc), "plan": exc.plan}, status_code=409)

    def _grant_plan_tools(plan: dict) -> None:
        """Approved plan's step tools count as approved in its chat (src/trust/chat_grants.record_approval, per-tool
        effect class). Person's click only."""
        from src.trust import chat_grants
        from src.trust.capabilities import capabilities_for_tool
        names = {str(t).strip() for step in (plan.get("steps") or []) if isinstance(step, dict)
                 for t in (step.get("tools") or []) if isinstance(t, str) and t.strip()}
        for name in sorted(names):
            chat_grants.record_approval(plan["session_id"], name, capabilities_for_tool(name).effects)

    @router.post("/{plan_id}/drop")
    async def drop(request: Request, plan_id: str):
        """Drop plan as chat's active plan."""
        from src.plans import store as plans_store
        owner = get_current_user(request)
        was = _plan_or_404(owner, plan_id)
        plan = plans_store.set_status(owner, plan_id, "dropped")
        from src.agent import autonomy
        waits = was["status"] in ("proposed", "approved", "verifying") and autonomy.plan_dropped(
            was.get("session_id"), owner, was.get("title") or "")
        return {"plan": plan, "goal_paused": bool(waits)}

    @router.post("/{plan_id}/verify/stop")
    async def stop_verify(request: Request, plan_id: str):
        """Stop the plan check; plan done, marked stopped. Returns ``{plan}``."""
        import asyncio
        from src.plans import verify as plan_verify
        owner = get_current_user(request)
        plan = _plan_or_404(owner, plan_id)
        if plan["status"] != "verifying" or not plan.get("session_id"):
            return {"plan": plan}
        out = await asyncio.to_thread(plan_verify.stop, plan["session_id"], owner)
        return {"plan": out or _plan_or_404(owner, plan_id)}

    def _consent_owner(request: Request):
        """person's click = consent; loopback and API tokens can't answer."""
        from src.tools.runtime.authority import require_user_approval_request
        from core.deps import is_delegated_credential
        owner = get_current_user(request)
        require_user_approval_request(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot answer plan changes.")
        return owner

    @router.post("/{plan_id}/change")
    async def answer_change(request: Request, plan_id: str):
        """Body ``{change_id, decision: approve | reject, reason?, resume?}`` -> ``{plan}``. Approve applies step
        change (Undo kept); Reject keeps plan. Turn resumes (``resume_kind=plan_change``): client posts it
        on ``resume: "client"``, else server."""
        from src.agent.draft_cards import resume as card_resume
        from src.plans import store as plans_store
        owner = _consent_owner(request)
        body = await json_object(request, required=False)
        _plan_or_404(owner, plan_id)
        change_id = str(body.get("change_id") or "")
        try:
            plan = plans_store.resolve_change(owner, plan_id, change_id, str(body.get("decision") or ""),
                                             reason=body.get("reason") or "")
        except plans_store.PlanConflict as exc:
            from core.exceptions import StaleDecision, stale_body
            return JSONResponse({**stale_body(StaleDecision(ref=f"plan_changes:{change_id}")), "plan": exc.plan},
                                status_code=409)
        except plans_store.PlanError as exc:
            if "not found" in str(exc):
                from core.exceptions import StaleDecision
                raise StaleDecision(ref=f"plan_changes:{change_id}") from None
            raise HTTPException(400, str(exc))
        if str(body.get("resume") or "").strip().lower() != card_resume.CLIENT_RESUMES and plan.get("session_id"):
            card_resume.spawn_server_resume(request, plan["session_id"], "plan_change", change_id)
        return {"plan": plan}

    @router.post("/{plan_id}/seen")
    async def seen(request: Request, plan_id: str):
        """Plan rail opened; clears "changed since you last looked". Returns ``{plan}``."""
        from src.plans import store as plans_store
        owner = _consent_owner(request)
        _plan_or_404(owner, plan_id)
        return {"plan": plans_store.mark_user_seen(owner, plan_id)}

    @router.post("/{plan_id}/change/undo")
    async def undo_change(request: Request, plan_id: str):
        """Restore steps an approved change replaced."""
        from src.plans import store as plans_store
        owner = _consent_owner(request)
        _plan_or_404(owner, plan_id)
        try:
            return {"plan": plans_store.undo_change(owner, plan_id)}
        except plans_store.PlanConflict as exc:
            return JSONResponse({"detail": str(exc), "plan": exc.plan}, status_code=409)
        except plans_store.PlanError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/{plan_id}/notes/{note_id}")
    async def note_action(request: Request, plan_id: str, note_id: str):
        """Body ``{action: remove | restore | resolve | reopen}`` on agent-appended item -> ``{plan}``. Remove is soft
        (``restore`` = Undo). Person's click only (removing item appended after outside content disarms that
        mark)."""
        from src.plans import store as plans_store
        owner = _consent_owner(request)
        body = await json_object(request, required=False)
        _plan_or_404(owner, plan_id)
        action = str(body.get("action") or "")
        try:
            if action in ("remove", "restore"):
                plan = plans_store.remove_note(owner, plan_id, note_id, restore=action == "restore")
            elif action in ("resolve", "reopen"):
                plan = plans_store.resolve_note(owner, plan_id, note_id, done=action == "resolve", by="user")
            else:
                raise HTTPException(400, "action must be remove, restore, resolve or reopen")
        except plans_store.PlanError as exc:
            raise HTTPException(404 if "not found" in str(exc) else 400, str(exc))
        return {"plan": plan}

    @router.post("/{plan_id}/acceptance")
    async def acceptance_action(request: Request, plan_id: str):
        """The user's edit of acceptance points. Body ``{action: add | edit | remove | met | waive | open | keep,
        item?, text?}`` -> ``{plan}`` (keep / edit: a proposed point becomes the user's). Person's click
        only (a user tick is evidence by itself)."""
        from src.plans import acceptance, store as plans_store
        owner = _consent_owner(request)
        body = await json_object(request, required=False)
        plan = _plan_or_404(owner, plan_id)
        action, item = str(body.get("action") or ""), body.get("item")
        try:
            if action == "add":
                out, _ids = await asyncio.to_thread(acceptance.add, owner, plan.get("session_id"),
                                                    [body.get("text")], origin="user", by="user", plan_id=plan_id)
            elif action == "edit":
                out = await asyncio.to_thread(acceptance.edit, owner, plan_id, item, body.get("text"), by="user")
            elif action == "remove":
                out = await asyncio.to_thread(acceptance.remove, owner, plan_id, item, by="user")
            elif action == "met":
                out, _msg = await asyncio.to_thread(acceptance.set_state, owner, plan.get("session_id"), item,
                                                    met=True, by="user", plan_id=plan_id)
            elif action == "waive":
                out = await asyncio.to_thread(acceptance.waive, owner, plan.get("session_id"), item, by="user",
                                              plan_id=plan_id)
            elif action == "open":
                out = await asyncio.to_thread(acceptance.reopen, owner, plan_id, item, by="user")
            elif action == "keep":
                out = await asyncio.to_thread(acceptance.keep, owner, plan_id, item)
            else:
                raise HTTPException(400, "action must be add, edit, remove, met, waive, open or keep")
        except acceptance.AcceptanceError as exc:
            raise HTTPException(400, str(exc))
        except plans_store.PlanError as exc:
            raise HTTPException(400, str(exc))
        return {"plan": out}

    from src.vault import history as vault_history

    @router.post("/{plan_id}/note", dependencies=[Depends(vault_history.as_user)])
    async def plan_note(request: Request, plan_id: str):
        """plan's note, written if missing (src/plans/pages.py); ``{plan, page: {id, path}}``."""
        from src.plans import store as plans_store, pages as plan_pages
        from src.vault import store as vault_store
        owner = get_current_user(request)
        _plan_or_404(owner, plan_id)
        if not vault_store.enabled():
            raise HTTPException(400, "The wiki is off, so plans have no note.")
        page = plan_pages.sync(owner, plan_id)
        if page is None:
            raise HTTPException(500, "The plan's note could not be written.")
        return {"plan": plans_store.get(owner, plan_id), "page": page}

    @router.get("/{plan_id}/results")
    async def plan_results(request: Request, plan_id: str):
        """Per done step's turn changes (src/plans/results.py): ``{steps: {"<index>": {turn, steps, items, more}}}``."""
        from src.plans import results as pr
        owner = get_current_user(request)
        return pr.step_results(owner, _plan_or_404(owner, plan_id))

    return router
