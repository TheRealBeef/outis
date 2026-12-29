"""The ask_user tool: one question card (src/questions/store.py), from any chat.

- a review run's card is project scope, any other chat's is chat scope (``scope`` changes it: project = a chat of a
  project asks on its page too)
- ``blocking`` (default true): the turn ends on the card and the answer resumes the chat; false: the card waits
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
    from src.projects import guided
    run = guided.of_chat(sid)
    if run and run["status"] != guided.ACTIVE:
        run = None
    project_id = store.chat_project(sid)
    scope = str(args.get("scope") or ("project" if run else "chat")).strip().lower()
    if scope not in C.QUESTION_SCOPES:
        return _err(f"scope: one of {', '.join(C.QUESTION_SCOPES)}.")
    if scope == "project" and not project_id:
        return _err("scope project: this chat belongs to no project; leave scope out.")
    blocking = _flag(args.get("blocking"), True)
    label, run_id, scoping = "", None, False
    if run:
        label, run_id = "The agent", run["id"]
        scoping = guided.phase(run) != guided.WORKING
    try:
        c = store.create(owner, session_id=sid, form=form, blocking=blocking, scope=scope,
                         project_id=project_id, run_id=run_id,
                         asker_label=label, scoping=scoping)
    except store.QuestionError as exc:
        return _err(str(exc))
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
            tail += " You wait for it: nothing continues the goal until the answer or the user's message."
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
