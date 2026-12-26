"""The ask_user tool: one question card (src/questions/store.py), from any chat.

- a live worker's question goes to its lead first (message_lead) unless ``escalate`` (only the user knows)
- a lead chat's (and an escalated worker's) card is project scope, a plain chat's is chat scope (``scope``
  changes it: project = a chat of a project asks on its page too)
- ``blocking`` (default true): the turn ends on the card and the answer resumes the chat (a project lead waits:
  nothing continues it until the answer, the user's message or Resume, lead/wait.py); false: the card waits
  while the turn goes on and the answer wakes the asker
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Tuple

from src import constants as C
from src.questions import form as qform, store

logger = logging.getLogger(__name__)


def _truthy(value: Any) -> bool:
    return value is True or str(value or "").strip().lower() in ("true", "1", "yes")


def _flag(value: Any, default: bool) -> bool:
    if value is None or value == "":
        return default
    return _truthy(value)


def _err(text: str) -> Tuple[str, Dict[str, Any]]:
    return "ask_user: invalid", {"error": text, "exit_code": 1}


def to_lead_text(form: Dict[str, Any]) -> str:
    """A worker's card as its message to the lead."""
    lines = []
    for i, q in enumerate(form.get("questions") or [], 1):
        opts = " / ".join(o["label"] for o in q.get("options") or [])
        lines.append(f"Q{i} {q['question']}" + (f" (options: {opts})" if opts else "")
                     + (f" [about {q['about']['label']}]" if q.get("about") else ""))
    return "Question for you: " + "\n".join(lines)


def ask_user(args: Dict[str, Any], ctx: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """ask_user -> (desc, result). Result ``ask_user`` = the card payload the chat renders."""
    owner, sid = (ctx or {}).get("owner"), (ctx or {}).get("session_id")
    try:
        form = qform.clean_form(args)
    except qform.FormError as exc:
        return _err(f"ask_user: {exc}")
    if not sid:
        return f"ask_user: {form['title'][:80]}", {
            "ask_user": {"question": form["title"], "questions": form["questions"], "layout": form["layout"],
                         "options": [], "multi": False, "blocking": True, "scope": "chat"},
            "output": f"Asked the user:\n{qform.summary(form)}\nYour turn ends here; the answer arrives as the "
                      "user's next message.", "exit_code": 0}
    from src.agent import lead
    worker = lead.worker_of(sid) if sid else None
    live_worker = bool(worker) and worker.get("status") in ("queued", "running", "blocked", "checking")
    run = lead.run_for_chat(sid) if sid and not live_worker else None
    escalate = _truthy(args.get("escalate"))
    if live_worker and not escalate:
        res = lead._worker_action(sid, "message_lead", {"message": to_lead_text(form),
                                                       "wait": _flag(args.get("blocking"), True)})
        if res.get("exit_code") == 0:
            res["output"] = ("Workers ask their lead first: sent to the lead as message_lead. "
                             + res["output"] + " (escalate=true only when only the user can answer.)")
        return "ask_user: to the lead", res
    project_id = store.chat_project(sid)
    in_project = bool(run) or live_worker
    scope = str(args.get("scope") or ("project" if in_project else "chat")).strip().lower()
    if scope not in C.QUESTION_SCOPES:
        return _err(f"scope: one of {', '.join(C.QUESTION_SCOPES)}.")
    if scope == "project" and not project_id:
        return _err("scope project: this chat belongs to no project; leave scope out.")
    blocking = _flag(args.get("blocking"), True)
    asker, label, run_id, worker_id, scoping = "agent", "", None, None, False
    if run:
        asker, label, run_id = "lead", "The lead", run["id"]
        scoping = run.get("phase") != "working"
    elif live_worker:
        asker, run_id, worker_id = "worker", worker.get("lead_id"), worker.get("id")
        label = f'W{worker.get("number")} {worker.get("name") or ""}'.strip()
    try:
        c = store.create(owner, session_id=sid, form=form, blocking=blocking, scope=scope,
                         project_id=project_id, run_id=run_id,
                         worker_id=worker_id, asker=asker, asker_label=label, scoping=scoping)
    except store.QuestionError as exc:
        return _err(str(exc))
    if live_worker:
        lead.worker_escalated(worker, c)
    if run and blocking:
        lead.wait_for_question(run["id"], c)
    payload: Dict[str, Any] = {"question": c["title"], "questions": c["questions"], "layout": c["layout"],
                               "options": [], "multi": False, "question_id": c["id"], "blocking": blocking,
                               "scope": scope}
    if label:
        payload["asker_label"] = label
    _wizard_step(args, ctx, payload)
    where = "the project's Overview, Needs you and" if scope == "project" else "Needs you and"
    if c.get("again"):
        head = f"Already asked ({c['id']}): the same card is still open."
    else:
        head = f"Asked the user ({c['id']}, {len(c['questions'])} question(s), on {where} this chat):"
    if blocking:
        tail = ("Your turn ends here; the answer arrives as the user's next message (one line per question "
                "plus JSON).")
        if run:
            tail += " You wait for it: nothing continues the goal until the answer, the user's message or Resume."
        if not c.get("again"):
            from src.agent import autonomy
            if autonomy.pause_plan_for_question(sid):
                tail += " The plan's loop is paused until then."
    else:
        tail = ("It doesn't block: carry on with what doesn't need the answer, or end the turn; the answer "
                "arrives as the user's message and wakes you.")
    logger.info("Tool executed: ask_user (%s, %s, %d questions)", scope, "blocking" if blocking else "open",
                len(c["questions"]))
    return f"ask_user: {c['title'][:80]}", {"ask_user": payload,
                                             "output": f"{head}\n{qform.summary(c)}\n{tail}", "exit_code": 0}


def _wizard_step(args: Dict[str, Any], ctx: Dict[str, Any], payload: Dict[str, Any]) -> None:
    """``wizard_step`` moves the wizard progress strip."""
    try:
        from src.settings import wizards
        st = wizards.set_step(ctx.get("owner"), ctx.get("session_id"), args.get("wizard_step") or "") \
            if isinstance(ctx, dict) else None
        if st is not None:
            payload["wizard"] = wizards.public_state(st)
    except Exception:
        logger.debug("wizard step not recorded", exc_info=True)
