"""Automation messages ("Automation messages").

- ``send_user`` (``record``): the run's messages to the user, kept in the run's ``_RUN_INFO["messages"]``.
- ``settle_run``: at run end the messages become the run's result (``details.messages``); the model's own
  final text stays in ``details.answer`` (run log only). No call: ``details.no_message`` and the text stays
  the result (shown folded under "No message sent").
- ``history_message``: ``keep_runs`` = N -> the last N runs' messages and reply threads go into the next run.
- Replies: ``add_reply`` threads a user reply on the run (``details.thread``); ``answer_reply`` runs the
  automation's own agent turn (its model, tools and trust) and adds the answer to the thread.
"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core import private_chats

logger = logging.getLogger(__name__)

MESSAGE_JOIN = "\n\n"
NO_MESSAGE_WORDS = "No message sent"
_LOCK = threading.Lock()


class ReplyError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json_obj(raw) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _cut(text: str, limit: int) -> str:
    from src.constants import AUTOMATION_TEXT_CUT_MARKER
    text = str(text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + AUTOMATION_TEXT_CUT_MARKER


def record(args, ctx: Optional[dict] = None) -> Dict[str, Any]:
    """send_user: one message of the running automation (or reply turn), or of a chat turn (``ctx``: owner,
    session_id). Each one (not reply turns: those thread under the run) lands in Messages (src/messages/)."""
    from src.automations import scheduler as _sched
    from src.constants import AUTOMATION_MESSAGE_MAX_CHARS, AUTOMATION_MESSAGES_MAX_PER_RUN
    info = _sched._RUN_INFO.get() if _sched.current_automation_run() is not None else None
    args = args if isinstance(args, dict) else {}
    if not isinstance(info, dict):
        return _record_chat(args, ctx)
    text = str(args.get("text") or "").strip()
    if not text:
        return {"error": "text is empty: put the whole message in text.", "exit_code": 1}
    if len(text) > AUTOMATION_MESSAGE_MAX_CHARS:
        return {"error": f"text is {len(text)} characters; one message holds at most {AUTOMATION_MESSAGE_MAX_CHARS}. "
                         "Shorten it or split it over two calls.", "exit_code": 1}
    sent = info.setdefault("messages", [])
    if len(sent) >= AUTOMATION_MESSAGES_MAX_PER_RUN:
        return {"error": f"This run already sent {len(sent)} messages (the most one run sends).", "exit_code": 1}
    qs, error = _questions(args)
    if error:
        return error
    owner = _run_owner(info, ctx)
    pictures, error = _pictures(args, owner, ctx)
    if error:
        return error
    from src.automations import reported
    try:
        items = reported.normalise_items(args.get("items"))
    except reported.ItemsError as exc:
        return {"error": f"Not sent: {exc}", "exit_code": 1}
    entry = {"text": text, "at": _now_iso()}
    if pictures:
        entry["attach"] = pictures
    if qs:
        entry["questions"] = qs
    if items:
        entry["items"] = items
    if not info.get("reply") and not info.get("dry_run") and not info.get("hold_messages"):
        mid = _store_run_message(info, text, owner, pictures, qs)
        if mid:
            entry["message_id"] = mid
    sent.append(entry)
    from src.messages.attachments import model_note
    from src.messages.questions import model_note as questions_note
    return {"output": f"Message {len(sent)} sent to the user.{model_note(pictures)}{questions_note(qs)}",
            "exit_code": 0, "sent": len(sent)}


def _questions(args: dict):
    """send_user ``questions`` -> (clean list, None) or ([], error result)."""
    from src.messages import questions as msg_questions
    try:
        return msg_questions.normalize(args.get("questions")), None
    except msg_questions.QuestionError as exc:
        return [], {"error": f"Not sent: {exc}", "exit_code": 1}


def _pictures(args: dict, owner: str, ctx: Optional[dict]):
    """send_user ``attach`` -> (picture items, None) or ([], error result)."""
    from src.messages import attachments as msg_attach
    try:
        return msg_attach.resolve(args.get("attach"), owner=owner,
                                  session_id=str((ctx or {}).get("session_id") or "") or None), None
    except msg_attach.AttachError as exc:
        return [], {"error": f"Not sent: {exc}", "exit_code": 1}


def _run_owner(info: dict, ctx: Optional[dict]) -> str:
    try:
        from core.database import Automation, SessionLocal
        with SessionLocal() as db:
            auto = db.query(Automation).filter(Automation.id == info.get("automation_id")).first()
            if auto is not None:
                return auto.owner or ""
    except Exception:
        logger.debug("automation owner not read", exc_info=True)
    return str((ctx or {}).get("owner") or "")


def _store_run_message(info: dict, text: str, owner: str, pictures: Optional[List[dict]] = None,
                       questions: Optional[List[dict]] = None) -> Optional[str]:
    """Run message into Messages; the run's own end notification carries it (no second ping). Its id, or None."""
    try:
        from src.messages import store as message_store
        return message_store.create(owner, text, source_kind="automation", source_id=info.get("automation_id"),
                                    source_name=info.get("automation_name") or "", run_id=info.get("run_id"),
                                    notify=False, attachments=pictures or None, questions=questions or None)["id"]
    except Exception:
        logger.warning("Automation message not stored in Messages", exc_info=True)
        return None


def _record_chat(args: dict, ctx: Optional[dict]) -> Dict[str, Any]:
    from src.constants import AUTOMATION_MESSAGE_MAX_CHARS, MESSAGES_PER_CHAT_TURN_MAX
    ctx = ctx if isinstance(ctx, dict) else {}
    sid = str(ctx.get("session_id") or "")
    if not sid:
        return {"error": "send_user needs a chat or an automation run.", "exit_code": 1}
    text = str(args.get("text") or "").strip()
    if not text:
        return {"error": "text is empty: put the whole message in text.", "exit_code": 1}
    if len(text) > AUTOMATION_MESSAGE_MAX_CHARS:
        return {"error": f"text is {len(text)} characters; one message holds at most {AUTOMATION_MESSAGE_MAX_CHARS}. "
                         "Shorten it or split it over two calls.", "exit_code": 1}
    from src.tools.turn_contract import turn_counters
    turn = turn_counters("messages_sent")
    if turn is None:
        turn = ctx.setdefault("_messages_sent", {"n": 0})
    n = int(turn.get("n") or 0)
    if n >= MESSAGES_PER_CHAT_TURN_MAX:
        return {"error": f"This turn already sent {n} messages (the most one turn sends).", "exit_code": 1}
    qs, error = _questions(args)
    if error:
        return error
    owner = str(ctx.get("owner") or "")
    pictures, error = _pictures(args, owner, ctx)
    if error:
        return error
    if private_chats.private_work(sid):
        return {"error": private_chats.NO_MESSAGE, "exit_code": 1}
    from src.messages import store as message_store
    name = ""
    try:
        from core.database import Session, SessionLocal
        with SessionLocal() as db:
            row = db.query(Session).filter(Session.id == sid).first()
            name = (row.name if row else "") or ""
    except Exception:
        pass
    msg = message_store.create(owner, text, source_kind="chat", source_id=sid,
                               source_name=name or "Chat", attachments=pictures or None, questions=qs or None)
    turn["n"] = n + 1
    from src.messages.attachments import card, model_note
    from src.messages.questions import model_note as questions_note
    out = {"output": f"Message sent to the user's Messages.{model_note(pictures)}{questions_note(qs)}",
           "exit_code": 0, "message_id": msg["id"]}
    if pictures:
        out["message_card"] = {"message_id": msg["id"], "attachments": card(pictures)}
    return out


def messages_of(details) -> List[Dict[str, Any]]:
    out = []
    for m in _json_obj(details).get("messages") or []:
        if isinstance(m, dict) and str(m.get("text") or "").strip():
            out.append({"text": str(m["text"]), "at": m.get("at"),
                        "pictures": len([i for i in m.get("attach") or [] if isinstance(i, dict)])})
            if m.get("withheld"):  # Failed its output checks, never reached Messages
                out[-1]["withheld"] = True
    return out


def message_link(details) -> str:
    """The Messages link of the run's last stored message ("" when none): its notification opens it."""
    from urllib.parse import quote
    for m in reversed(_json_obj(details).get("messages") or []):
        mid = str(m.get("message_id") or "") if isinstance(m, dict) else ""
        if mid:
            return "#open=messages&id=" + quote(mid, safe="")
    return ""


def questions_count(details) -> int:
    """Questions the run's messages ask (notification text "N questions")."""
    return sum(len(m.get("questions") or []) for m in _json_obj(details).get("messages") or [] if isinstance(m, dict))


def mark_answered(run_id: str, message_id: str, rows: List[Dict[str, Any]]) -> None:
    """The run's copy of a message gets its answers (inbox shows them settled)."""
    from core.database import AutomationRun, SessionLocal
    with _LOCK, SessionLocal() as db:
        run = db.query(AutomationRun).filter(AutomationRun.id == str(run_id)).first()
        if run is None:
            return
        details = _json_obj(run.details)
        for m in details.get("messages") or []:
            if isinstance(m, dict) and m.get("message_id") == message_id:
                m.update(answers=rows, answered_at=_now_iso())
        run.details = json.dumps(details, ensure_ascii=False)
        db.commit()


def _pictures_note(m: Dict[str, Any]) -> str:
    n = int(m.get("pictures") or 0)
    return f" (+{n} picture{'s' if n != 1 else ''})" if n else ""


def run_pictures(details) -> List[Dict[str, Any]]:
    """Picture items of a run's sent messages, in order (notifications of the run)."""
    out: List[Dict[str, Any]] = []
    for m in _json_obj(details).get("messages") or []:
        if isinstance(m, dict):
            out += [i for i in m.get("attach") or [] if isinstance(i, dict)]
    return out


def joined(messages: List[Dict[str, Any]]) -> str:
    return MESSAGE_JOIN.join(str(m.get("text") or "").strip() for m in messages if str(m.get("text") or "").strip())


def settle_run(run, run_info, result, *, automation_type: str = "llm", outcome: str = "success",
               quiet: bool = False) -> str:
    """Run's shown text after the run: its messages, else ``result`` (marked no_message for model runs)."""
    text = str(result if result is not None else "")
    sent = [m for m in (run_info or {}).get("messages") or [] if isinstance(m, dict) and m.get("text")]
    details = _json_obj(getattr(run, "details", None))
    if sent:
        details["messages"] = sent
        if text.strip():
            details["answer"] = text.strip()
        run.details = json.dumps(details, ensure_ascii=False)
        return joined(sent)
    if (automation_type or "llm") == "llm" and text.strip() and not quiet and outcome in ("success", "partial"):
        details["no_message"] = True
        run.details = json.dumps(details, ensure_ascii=False)
    return text


def no_message(details) -> bool:
    return bool(_json_obj(details).get("no_message"))


def keep_runs(automation) -> int:
    from src.constants import AUTOMATION_KEEP_RUNS_MAX
    try:
        n = int(getattr(automation, "keep_runs", None) or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, min(n, AUTOMATION_KEEP_RUNS_MAX))


def normalise_keep_runs(value) -> int:
    """Form / tool value -> stored count (0 = off). True = default count."""
    from src.constants import AUTOMATION_KEEP_RUNS_DEFAULT, AUTOMATION_KEEP_RUNS_MAX
    if value is True:
        return AUTOMATION_KEEP_RUNS_DEFAULT
    if value in (None, False, ""):
        return 0
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError("keep_runs must be a number of runs (0 = off)")
    if n < 0 or n > AUTOMATION_KEEP_RUNS_MAX:
        raise ValueError(f"keep_runs must be 0-{AUTOMATION_KEEP_RUNS_MAX}")
    return n


def _when(iso_or_dt) -> str:
    if isinstance(iso_or_dt, datetime):
        return iso_or_dt.strftime("%Y-%m-%d %H:%M UTC")
    s = str(iso_or_dt or "")
    return (s[:16].replace("T", " ") + " UTC") if len(s) >= 16 else s


def _run_lines(details: Dict[str, Any], result: str = "") -> List[str]:
    from src.constants import AUTOMATION_HISTORY_ENTRY_CHARS
    lines = []
    sent = messages_of(details)
    if sent:
        lines += [f"- {'Withheld (failed its output checks)' if m.get('withheld') else 'You sent'}: "
                  f"{_cut(m['text'], AUTOMATION_HISTORY_ENTRY_CHARS)}{_pictures_note(m)}" for m in sent]
    elif details.get("no_message") and str(result or "").strip():
        lines.append(f"- No message sent; your final text: {_cut(result, AUTOMATION_HISTORY_ENTRY_CHARS)}")
    for e in details.get("thread") or []:
        if not isinstance(e, dict) or not str(e.get("text") or "").strip():
            continue
        who = "User replied" if e.get("role") == "user" else "You replied"
        lines.append(f"- {who}: {_cut(e['text'], AUTOMATION_HISTORY_ENTRY_CHARS)}")
    return lines


def history_text(automation_id: str, n: int, exclude_run_id: Optional[str] = None) -> str:
    """Last ``n`` finished runs with messages or replies, oldest first; "" when none."""
    if n <= 0 or not automation_id:
        return ""
    from sqlalchemy.orm import load_only
    from core.database import AutomationRun, SessionLocal
    blocks = []
    with SessionLocal() as db:
        q = (db.query(AutomationRun)
             .options(load_only(AutomationRun.id, AutomationRun.finished_at, AutomationRun.result, AutomationRun.details))
             .filter(AutomationRun.automation_id == automation_id, AutomationRun.finished_at.isnot(None),
                     AutomationRun.dry_run.isnot(True)))
        if exclude_run_id:
            q = q.filter(AutomationRun.id != exclude_run_id)
        for run in q.order_by(AutomationRun.finished_at.desc()).limit(n * 4).all():
            lines = _run_lines(_json_obj(run.details), run.result or "")
            if lines:
                blocks.append(f"Run {_when(run.finished_at)}:\n" + "\n".join(lines))
            if len(blocks) >= n:
                break
    if not blocks:
        return ""
    return ("Past runs of this automation (oldest first): what you sent the user and the replies. Use it to "
            "avoid repeating yourself and to follow up.\n\n" + "\n\n".join(reversed(blocks)))


def history_message(automation, exclude_run_id: Optional[str] = None) -> Optional[dict]:
    text = history_text(getattr(automation, "id", ""), keep_runs(automation), exclude_run_id)
    if not text:
        return None
    from src.trust.prompt_security import untrusted_context_message
    return untrusted_context_message("automation past runs", text, arm_tool_gate=False)


def thread_of(details) -> List[Dict[str, Any]]:
    return [e for e in _json_obj(details).get("thread") or [] if isinstance(e, dict)]


def _owned_run(db, owner: str, run_id: str):
    from core.database import Automation, AutomationRun
    q = (db.query(AutomationRun, Automation).join(Automation, AutomationRun.automation_id == Automation.id)
         .filter(AutomationRun.id == str(run_id)))
    if owner:
        q = q.filter(Automation.owner == owner)
    return q.first()


def add_reply(owner: str, run_id: str, text, *, kind: str = "reply", save_note: bool = True) -> Dict[str, Any]:
    """Thread the user's reply on the run plus a pending answer; {"automation_id", "entry_id", "thread"}. ``kind``
    "answers" = the answers to a message's questions (src/messages/questions.py)
    ``save_note``: append it to the automation's reply note (src/automations/reply_note.py) when one is set."""
    from src.constants import AUTOMATION_REPLY_MAX_CHARS, AUTOMATION_THREAD_MAX, MESSAGE_ANSWER_TEXT_MAX_CHARS
    from core.database import SessionLocal
    text = str(text or "").strip()
    if not text:
        raise ReplyError("Write a reply first.")
    cap = MESSAGE_ANSWER_TEXT_MAX_CHARS if kind == "answers" else AUTOMATION_REPLY_MAX_CHARS
    if len(text) > cap:
        raise ReplyError(f"A reply holds at most {cap} characters.")
    with _LOCK, SessionLocal() as db:
        row = _owned_run(db, owner, run_id)
        if row is None:
            raise ReplyError("Run not found", 404)
        run, automation = row
        if (automation.automation_type or "llm") != "llm":
            raise ReplyError("Only model automations answer replies.")
        if run.status in ("running", "queued") or run.finished_at is None:
            raise ReplyError("The run is still going; reply when it has finished.", 409)
        if getattr(run, "dry_run", None):
            raise ReplyError("A dry run takes no replies; run it again for real to reply.", 409)
        details = _json_obj(run.details)
        thread = thread_of(details)
        if any(e.get("status") == "pending" for e in thread):
            raise ReplyError("Still answering your last reply.", 409)
        entry_id = uuid.uuid4().hex[:12]
        now = _now_iso()
        user_entry = {"id": uuid.uuid4().hex[:12], "role": "user", "text": text, "at": now}
        if kind == "answers":
            user_entry["kind"] = "answers"
        thread += [user_entry,
                   {"id": entry_id, "role": "agent", "status": "pending", "text": "", "at": now}]
        details["thread"] = thread[-AUTOMATION_THREAD_MAX:]
        note = None
        if save_note and getattr(automation, "reply_note", None):
            from types import SimpleNamespace
            from src.automations import reply_note
            note = (SimpleNamespace(id=automation.id, name=automation.name, owner=automation.owner,
                                    reply_note=automation.reply_note),
                    reply_note.question_of(thread, messages_of(details)))
        run.details = json.dumps(details, ensure_ascii=False)
        db.commit()
        out = {"automation_id": automation.id, "entry_id": entry_id, "thread": details["thread"]}
    if note is not None:
        from src.automations import reply_note
        reply_note.save(note[0], text, note[1])  # model-free; a failed write never fails the reply
    return out


def retry_reply(owner: str, run_id: str) -> Optional[str]:
    """Newest answer on the run's thread back to pending (its held call was approved); its entry id, or None
    when the thread has no failed answer after the user's last reply."""
    from core.database import SessionLocal
    with _LOCK, SessionLocal() as db:
        row = _owned_run(db, owner, run_id)
        if row is None:
            return None
        run, _automation = row
        details = _json_obj(run.details)
        thread = thread_of(details)
        if not thread or thread[-1].get("role") != "agent" or thread[-1].get("status") != "failed":
            return None
        entry = thread[-1]
        entry.update(status="pending", text="", at=_now_iso())
        for k in ("messages", "answer", "no_message"):
            entry.pop(k, None)
        details["thread"] = thread
        run.details = json.dumps(details, ensure_ascii=False)
        db.commit()
        return str(entry.get("id") or "") or None


def finish_reply(run_id: str, entry_id: str, *, messages: Optional[List[dict]] = None, answer: str = "",
                 error: str = "") -> Optional[Dict[str, Any]]:
    """Fill the pending answer; returns the entry (None when the run or entry is gone)."""
    from core.database import AutomationRun, SessionLocal
    with _LOCK, SessionLocal() as db:
        run = db.query(AutomationRun).filter(AutomationRun.id == str(run_id)).first()
        if run is None:
            return None
        details = _json_obj(run.details)
        thread = thread_of(details)
        entry = next((e for e in thread if e.get("id") == entry_id), None)
        if entry is None:
            return None
        entry["at"] = _now_iso()
        if error:
            entry.update(status="failed", text=error)
        elif messages:
            entry.update(status="done", text=joined(messages), messages=messages)
            if answer.strip():
                entry["answer"] = answer.strip()
        else:
            entry.update(status="done", text=answer.strip() or "(no answer)", no_message=True)
        details["thread"] = thread
        run.details = json.dumps(details, ensure_ascii=False)
        db.commit()
        return dict(entry)


def reply_context(automation, run) -> dict:
    """This run as the reply turn sees it: prompt, what was sent, run notes, thread so far (untrusted)."""
    from src.constants import AUTOMATION_HISTORY_ENTRY_CHARS, AUTOMATION_MESSAGE_CONTEXT_CHARS
    from src.trust.prompt_security import untrusted_context_message
    details = _json_obj(run.details)
    parts = [f"Automation prompt:\n{_cut(automation.prompt or '', 4000)}",
             f"Run of {_when(run.finished_at or run.started_at)}."]
    sent = messages_of(details)
    if sent:
        parts.append("What you sent the user:\n" + "\n\n".join(_cut(m["text"], AUTOMATION_MESSAGE_CONTEXT_CHARS)
                                                              + _pictures_note(m) for m in sent))
        if details.get("answer"):
            parts.append("Your own notes from the run (not shown to the user):\n"
                         + _cut(details["answer"], AUTOMATION_HISTORY_ENTRY_CHARS))
    elif str(run.result or "").strip():
        parts.append("The run sent no message; its final text:\n"
                     + _cut(run.result, AUTOMATION_MESSAGE_CONTEXT_CHARS))
    earlier = [e for e in thread_of(details) if str(e.get("text") or "").strip()][:-1]
    if earlier:
        parts.append("Replies so far:\n" + "\n".join(
            f"- {'User' if e.get('role') == 'user' else 'You'}: {_cut(e['text'], AUTOMATION_HISTORY_ENTRY_CHARS)}"
            for e in earlier))
    return untrusted_context_message("automation run thread", "\n\n".join(parts), arm_tool_gate=False)


def reply_prompt(text: str, kind: str = "reply") -> str:
    if kind == "answers":
        return ("The user answered the questions in this automation's message (the run and its thread are above):"
                f"\n\n{text}")
    return ("The user replied to this automation's message (the run and its thread are above):\n\n"
            f"{text}\n\n"
            "Answer the reply. Use your tools when it asks for more detail. Put the whole answer in send_user.")


async def answer_reply(scheduler, run_id: str, entry_id: str) -> Optional[Dict[str, Any]]:
    """The automation's own agent turn answering the newest reply on ``run_id``."""
    import asyncio
    from core.database import Automation, AutomationRun, SessionLocal
    from src.automations import scheduler as _sched
    db = SessionLocal()
    token = None
    automation = None
    held = scheduler._attr("_held_runs", set)
    held_before = set(held)
    job = None
    entry = None
    try:
        run = db.query(AutomationRun).filter(AutomationRun.id == str(run_id)).first()
        automation = db.query(Automation).filter(Automation.id == run.automation_id).first() if run else None
        if run is None or automation is None:
            return None
        job = _job_start(automation, run)
        thread = thread_of(run.details)
        user_entry = next((e for e in reversed(thread) if e.get("role") == "user"), None)
        info = {"model": None, "automation_id": automation.id, "output_target": automation.output_target or "inbox",
                "changed": False, "run_id": None, "warnings": [], "messages": [],
                "automation_name": str(automation.name or ""),
                "reply": {"run_id": run.id, "prompt": reply_prompt((user_entry or {}).get("text") or "",
                                                                  (user_entry or {}).get("kind") or "reply"),
                          "context": reply_context(automation, run)}}
        token = _sched._RUN_INFO.set(info)
        from src.models.interactive_gate import started_automation_run
        from src.settings.user_time import owner_zone_scope
        with started_automation_run(model_wait="never"), \
                owner_zone_scope(owner=automation.owner, name=_sched.default_automation_timezone()):
            result = await scheduler._execute_llm_automation(automation, db, allow_plain_fallback=False)
        outcome = getattr(result, "outcome", "success")
        text = str(result or "")
        if outcome in ("error", "needs_approval") and not info["messages"]:
            entry = await asyncio.to_thread(finish_reply, run_id, entry_id, error=text or "The reply failed.")
        else:
            entry = await asyncio.to_thread(finish_reply, run_id, entry_id, messages=info["messages"], answer=text)
    except Exception as exc:
        logger.warning("Automation reply on run %s failed", run_id, exc_info=True)
        entry = await asyncio.to_thread(finish_reply, run_id, entry_id, error=f"The reply failed: {exc}"[:500])
    finally:
        if token is not None:
            _sched._RUN_INFO.reset(token)
        if automation is not None and automation.id not in held_before:
            held.discard(automation.id)  # a reply's held call never marks a run as held
        db.close()
        if job:
            from src.app import status as status_records
            status_records.job_end(job, "done" if entry and entry.get("status") == "done" else "failed",
                                   detail=(entry or {}).get("text") or "" if (entry or {}).get("status") == "failed" else "")
    if entry and automation is not None and getattr(automation, "notifications_enabled", True):
        try:
            scheduler.add_notification(f"{automation.name or 'Automation'}: reply",
                                       "error" if entry.get("status") == "failed" else "success",
                                       automation.id, owner=automation.owner, body=entry.get("text") or None,
                                       open=_sched.run_open_link(automation.id, run_id))
        except Exception:
            logger.debug("reply notification failed", exc_info=True)
    return entry


def _job_start(automation, run) -> Optional[str]:
    """The reply's answer is a Running record (src/app/status.py in-memory jobs) until it ends."""
    try:
        from src.app import status as status_records
        from src.constants import AUTOMATION_REPLY_STATUS_LABEL
        return status_records.job_start("automation_reply", run.id, automation.owner,
                                        title=str(automation.name or "Automation"),
                                        base=AUTOMATION_REPLY_STATUS_LABEL,
                                        href=f"#open=automation:{automation.id}")
    except Exception:
        logger.debug("automation reply status record not started", exc_info=True)
        return None
