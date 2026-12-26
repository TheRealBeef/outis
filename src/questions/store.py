"""Question cards (``user_questions``): create, list, answer, dismiss, close, deliver.

One row = one card (1-ASK_USER_MAX_QUESTIONS questions). ``scope`` chat: the asking chat and Needs you; project: also the project
Overview, the lead chat strip and the phone's project screen. ``blocking``: the asker's turn ended on it (its
answer resumes the chat); non-blocking: the asker carried on (the answer wakes it). An answer given outside
the asking chat is delivered as the user's message there (a running turn takes it at its next step); one
typed in the asking chat (composer, tied by the card's reply chip) is that message already.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from core.jsonutil import loads_or
from src import constants as C
from src.questions import form as qform

logger = logging.getLogger(__name__)

NOTIFY_SOURCE = "project_lead"
SKIP_TEXT = ("I skipped your questions: go ahead on your stated assumptions and write them into the brief "
             "(assumptions).")
DISMISS_TEXT = 'I dismissed your question "{title}": decide yourself and say what you assumed.'
CLOSED_RUN = "the run ended"


class QuestionError(ValueError):
    """Refused (gone, settled, empty answer); ``status`` for routes."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class StaleQuestion(QuestionError):
    """The card is gone or settled (answered, dismissed, closed with its run): routes answer StaleDecision (409
    ``{"code": "stale"}``) and the card closes itself."""

    def __init__(self, message: str, qid: str = ""):
        super().__init__(message, 409 if qid else 404)
        self.qid = qid


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner(owner: Any) -> str:
    return str(owner or "").strip()


def _now() -> datetime:
    from core.database import utcnow_naive
    return utcnow_naive()


def _iso(dt: Optional[datetime]) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(dt, z=True)


def _short(text: Any, n: int) -> str:
    return " ".join(str(text or "").split())[:n]


# ── card ──────────────────────────────────────────────────────────────────

def card(row) -> Dict[str, Any]:
    """The one card shape every surface reads (web questions/card.js, Android QuestionCard)."""
    form = loads_or(row.form, {}) or {}
    qs = [q for q in form.get("questions") or [] if isinstance(q, dict)]
    title = str(form.get("title") or (qs[0]["question"] if qs else ""))
    return {"id": row.id, "status": row.status, "blocking": bool(row.blocking), "scope": row.scope,
            "source": row.source, "session_id": row.session_id, "project_id": row.project_id,
            "run_id": row.run_id, "worker_id": row.worker_id, "asker": row.asker,
            "asker_label": row.asker_label or "", "title": title, "text": title,
            "layout": form.get("layout") or "stack", "questions": qs, "page": row.page or None,
            "scoping": bool(row.scoping), "round": row.round, "answer": loads_or(row.answer, None),
            "closed_reason": row.closed_reason or "", "created_at": _iso(row.created_at),
            "answered_at": _iso(row.answered_at), "read_at": _iso(row.read_at)}


def chat_project(session_id: Optional[str]) -> Optional[str]:
    """The project a chat belongs to (lead / worker / member chat), else None."""
    if not session_id:
        return None
    from core.database import LeadRun, LeadWorker, ProjectChat
    db = _db()
    try:
        pid = db.query(ProjectChat.project_id).filter(ProjectChat.session_id == str(session_id)).scalar()
        if pid:
            return str(pid)
        pid = (db.query(LeadRun.project_id).filter(LeadRun.session_id == str(session_id))
               .order_by(LeadRun.started_at.desc()).limit(1).scalar())
        if pid:
            return str(pid)
        pid = (db.query(LeadRun.project_id).join(LeadWorker, LeadWorker.lead_id == LeadRun.id)
               .filter(LeadWorker.session_id == str(session_id)).limit(1).scalar())
        return str(pid) if pid else None
    finally:
        db.close()


# ── create ────────────────────────────────────────────────────────────────

def create(owner: Any, *, session_id: Optional[str], form: Dict[str, Any], blocking: bool, scope: str = "chat",
           project_id: Optional[str] = None, run_id: Optional[str] = None, worker_id: Optional[str] = None,
           asker: str = "agent", asker_label: str = "", source: str = "ask_user", page: Optional[str] = None,
           scoping: bool = False, notify: bool = True) -> Dict[str, Any]:
    """New open card. Raises QuestionError when too many already wait in that chat / run."""
    from core.database import UserQuestion
    if scope not in C.QUESTION_SCOPES:
        raise QuestionError(f"scope: one of {', '.join(C.QUESTION_SCOPES)}.")
    if scope == "project" and not project_id:
        raise QuestionError("scope project: this chat belongs to no project; ask with scope chat.")
    db = _db()
    try:
        # per owner: chat-less cards (session_id None) of different owners never count together
        q = db.query(UserQuestion).filter(UserQuestion.status == "open", UserQuestion.owner == _owner(owner))
        q = q.filter(UserQuestion.run_id == run_id) if run_id else q.filter(UserQuestion.session_id == session_id)
        if q.count() >= C.QUESTION_OPEN_MAX:
            raise QuestionError(f"{C.QUESTION_OPEN_MAX} questions already wait on the user; work around them.")
        title = str(form.get("title") or "")
        for other in q.all():
            if (loads_or(other.form, {}) or {}).get("title") == title and other.source == source \
                    and (other.page or None) == (page or None):
                return {**card(other), "again": True, "owner_key": other.owner}
        rnd = None
        if scoping and run_id:
            rnd = 1 + max([int(r or 0) for (r,) in db.query(UserQuestion.round).filter(
                UserQuestion.run_id == run_id, UserQuestion.scoping.is_(True), UserQuestion.status != "open")]
                + [0])
        row = UserQuestion(id="uq-" + uuid.uuid4().hex[:10], owner=_owner(owner), session_id=session_id,
                           project_id=project_id, run_id=run_id, worker_id=worker_id, asker=asker,
                           asker_label=_short(asker_label, 120) or None, scope=scope, blocking=bool(blocking),
                           source=source, page=page, scoping=bool(scoping), round=rnd, status="open",
                           form=json.dumps(form, ensure_ascii=False))
        db.add(row)
        db.commit()
        out = card(row)
        out["owner_key"] = row.owner
    finally:
        db.close()
    _ping(out)
    if notify and scope == "project":
        _notify(out)
    return out


def _notify(c: Dict[str, Any]) -> None:
    """Project questions: one notification (settled with the card). Chat questions: the chat's own "waiting
    for you" notice (src/agent/autonomy.py) covers them."""
    try:
        from src.notify import notifications
        name = _project_name(c.get("project_id"))
        who = "the project lead" if c.get("asker") == "lead" else (c.get("asker_label") or "the project")
        title = f"{name}: {who} asks you" if name else f"{who[:1].upper()}{who[1:]} asks you"
        notifications.spawn(NOTIFY_SOURCE, title,
                            _short(c["title"], 300) + "\nAnswer it on the project's Overview or in Needs you.",
                            owner=_owner(c.get("owner_key")) or None, ref=ref(c["id"]),
                            open=f"#open=projects&id={c['project_id']}&tab=lead"
                            + (f"&run={c['run_id']}" if c.get("run_id") else ""))
    except Exception:
        logger.debug("question notice not sent", exc_info=True)


def ref(qid: str) -> str:
    """Notification ref of a card (settled with it)."""
    return f"question:{qid}"


def _project_name(pid: Optional[str]) -> str:
    if not pid:
        return ""
    try:
        from core.database import Project
        db = _db()
        try:
            return str(db.query(Project.name).filter(Project.id == pid).scalar() or "")
        finally:
            db.close()
    except Exception:
        return ""


def _ping(c: Dict[str, Any]) -> None:
    """Project pages refetch (the user_questions table pings "questions" / "needs_you" by itself)."""
    if not c.get("project_id"):
        return
    try:
        from src.projects import events as project_events
        owner = c["owner_key"] if "owner_key" in c else _row_owner(c["id"])
        project_events.publish(_owner(owner), c["project_id"], "question")
    except Exception:
        logger.debug("question ping skipped", exc_info=True)


def _row_owner(qid: str) -> str:
    from core.database import UserQuestion
    db = _db()
    try:
        return str(db.query(UserQuestion.owner).filter(UserQuestion.id == qid).scalar() or "")
    finally:
        db.close()


# ── read ──────────────────────────────────────────────────────────────────

def _query(db, owner: Any):
    from core.database import UserQuestion
    return db.query(UserQuestion).filter(UserQuestion.owner == _owner(owner))


def get(owner: Any, qid: str) -> Dict[str, Any]:
    from core.database import UserQuestion
    db = _db()
    try:
        row = _query(db, owner).filter(UserQuestion.id == str(qid)).first()
        if row is None:
            raise QuestionError("No such question.", 404)
        return card(row)
    finally:
        db.close()


def cards(owner: Any = None, *, session_id: Optional[str] = None, project_id: Optional[str] = None,
          run_id: Optional[str] = None, status: Optional[Iterable[str]] = None, scope: Optional[str] = None,
          limit: int = C.QUESTION_LIST_MAX, any_owner: bool = False) -> List[Dict[str, Any]]:
    """Cards, oldest first. ``any_owner`` for server callers keyed by run / chat."""
    from core.database import UserQuestion
    db = _db()
    try:
        q = db.query(UserQuestion) if any_owner else _query(db, owner)
        if session_id:
            q = q.filter(UserQuestion.session_id == str(session_id))
        if project_id:
            q = q.filter(UserQuestion.project_id == str(project_id))
        if run_id:
            q = q.filter(UserQuestion.run_id == str(run_id))
        if scope:
            q = q.filter(UserQuestion.scope == scope)
        if status:
            q = q.filter(UserQuestion.status.in_(list(status)))
        rows = q.order_by(UserQuestion.created_at.desc()).limit(max(1, min(int(limit), C.QUESTION_LIST_MAX))).all()
        return [card(r) for r in reversed(rows)]
    finally:
        db.close()


def open_cards(**kw) -> List[Dict[str, Any]]:
    return cards(status=("open",), **kw)


def mirrored(c: Dict[str, Any], walk_page: Optional[str] = None) -> bool:
    """Shown on the Overview / strip / Needs you: project cards (a walk card only while its page is the
    walk's current one, ``walk_page``); chat cards show in Needs you only (never on the project)."""
    if c.get("source") == "walk":
        return bool(walk_page) and (c.get("page") == walk_page
                                    or any(q.get("item") == walk_page for q in c.get("questions") or []))
    return True


def run_cards(run_id: str) -> List[Dict[str, Any]]:
    """A lead run's cards (the Overview's Waiting on you, earlier rounds)."""
    return cards(run_id=run_id, any_owner=True)


# ── settle ────────────────────────────────────────────────────────────────

def answer(owner: Any, qid: str, *, answers: Any = None, text: Any = "", via: str = "",
           deliver: bool = True) -> Dict[str, Any]:
    """Answer a card: ``answers`` {question id: {value, note}} (the card's form) or ``text`` (typed reply).
    ``deliver`` False = the answer is already the asker's message (typed in the asking chat)."""
    from core.database import UserQuestion
    typed = str(text or "").strip()[:C.QUESTION_ANSWER_CHARS]
    db = _db()
    try:
        row = _query(db, owner).filter(UserQuestion.id == str(qid)).first()
        if row is None:
            raise StaleQuestion("No such question.")
        if row.status != "open":
            raise StaleQuestion("That question is settled already.", str(qid))
        form = loads_or(row.form, {}) or {}
        given = answers if isinstance(answers, dict) and answers else (qform.text_answers(form, typed) if typed else {})
        body, rows = qform.format_answers(form, given)
        if not any(not qform._empty(r.get("value")) for r in rows):
            raise QuestionError("Write the answer, or dismiss the question.")
        if typed and not (isinstance(answers, dict) and answers) and len(form.get("questions") or []) > 1:
            body = typed
        row.status, row.answered_at = "answered", _now()
        row.answer = json.dumps({"text": typed if not deliver and typed else body, "answers": rows,
                                 "shown": qform.shown_rows(rows, form), "via": str(via or "")[:20]},
                                ensure_ascii=False)
        db.commit()
        out = card(row)
        out["owner_key"] = row.owner
    finally:
        db.close()
    _after(out, deliver=deliver, text=body, shown=out["answer"]["shown"])
    return out


def answer_in_chat(owner: Any, qid: str, session_id: str, message: str) -> Dict[str, Any]:
    """The asking chat's own message answers its open card (the card's form, or a typed reply tied to it by
    its reply chip): settled, nothing delivered (the message is the asker's next turn)."""
    c = get(owner, qid)
    if c.get("session_id") != session_id:
        raise QuestionError("That question was asked in another chat.", 409)
    fenced = qform.parse_fenced(message)
    if fenced:
        return answer(owner, qid, answers=fenced, via="chat", deliver=False)
    return answer(owner, qid, text=message, via="chat", deliver=False)


def dismiss(owner: Any, qid: str, *, via: str = "", skip: bool = False, deliver: bool = True) -> Dict[str, Any]:
    """Dismiss a card (``skip``: a lead's scoping round left to its assumptions). The asker hears it."""
    from core.database import UserQuestion
    db = _db()
    try:
        row = _query(db, owner).filter(UserQuestion.id == str(qid)).first()
        if row is None:
            raise StaleQuestion("No such question.")
        if row.status != "open":
            raise StaleQuestion("That question is settled already.", str(qid))
        row.status, row.answered_at = "dismissed", _now()
        row.answer = json.dumps({"text": "", "answers": [], "skip": bool(skip), "via": str(via or "")[:20]})
        db.commit()
        out = card(row)
        out["owner_key"] = row.owner
    finally:
        db.close()
    title = _short(out["title"], 200)
    round_skip = skip and out.get("scoping")
    text = SKIP_TEXT if round_skip else DISMISS_TEXT.format(title=title)
    shown = [{"id": q["id"], "question": _short(q.get("question"), 300), "answer": ""} for q in out["questions"]] \
        if round_skip else []
    _after(out, deliver=deliver, text=text, shown=shown, skip=True)
    return out


def close(qids: Iterable[str], reason: str) -> int:
    """Open cards closed without an answer (their run ended, the lead settled them): shown as closed."""
    from core.database import UserQuestion
    ids = [str(i) for i in qids if i]
    if not ids:
        return 0
    db = _db()
    try:
        rows = db.query(UserQuestion).filter(UserQuestion.id.in_(ids), UserQuestion.status == "open").all()
        for r in rows:
            r.status, r.closed_reason, r.answered_at = "closed", _short(reason, 300), _now()
        db.commit()
        done = [card(r) | {"owner_key": r.owner} for r in rows]
    finally:
        db.close()
    for c in done:
        _settle_note(c)
        _ping(c)
    return len(done)


def close_questions(qid: str, ids: Iterable[str], reason: str) -> Optional[Dict[str, Any]]:
    """Some questions of an open card settled elsewhere (a walk check the lead closed): they leave the card;
    the card closes when none is left."""
    from core.database import UserQuestion
    want = {str(i) for i in ids if i}
    if not want:
        return None
    db = _db()
    try:
        row = db.query(UserQuestion).filter(UserQuestion.id == str(qid), UserQuestion.status == "open").first()
        if row is None:
            return None
        form = loads_or(row.form, {}) or {}
        qs = [q for q in form.get("questions") or [] if isinstance(q, dict)]
        left = [q for q in qs if q.get("id") not in want]
        if len(left) == len(qs):
            return None
        if left:
            form["questions"] = left
            row.form = json.dumps(form, ensure_ascii=False)
        else:
            row.status, row.closed_reason, row.answered_at = "closed", _short(reason, 300), _now()
        db.commit()
        out = card(row) | {"owner_key": row.owner}
    finally:
        db.close()
    if out["status"] == "closed":
        _settle_note(out)
    _ping(out)
    return out


def close_run(run_id: str, reason: str = CLOSED_RUN) -> int:
    """A run ended: its open cards close (an ended run asks nothing)."""
    return close([c["id"] for c in cards(run_id=run_id, status=("open",), any_owner=True)], reason)


def close_chat(session_id: str, reason: str) -> int:
    return close([c["id"] for c in cards(session_id=session_id, status=("open",), any_owner=True)], reason)


def mark_read(*, run_id: Optional[str] = None, session_id: Optional[str] = None) -> int:
    """The asker's turn ended with the answer taken: answered cards read (they drop "sent")."""
    from core.database import UserQuestion
    db = _db()
    try:
        q = db.query(UserQuestion).filter(UserQuestion.status == "answered", UserQuestion.read_at.is_(None))
        if run_id:
            q = q.filter(UserQuestion.run_id == run_id)
        elif session_id:
            q = q.filter(UserQuestion.session_id == session_id)
        else:
            return 0
        rows = q.all()
        now = _now()
        for r in rows:
            r.read_at = now
        db.commit()
        pings = [card(r) | {"owner_key": r.owner} for r in rows[:1]]
    finally:
        db.close()
    for c in pings:
        _ping(c)
    return len(rows)


def _settle_note(c: Dict[str, Any]) -> None:
    try:
        from src.notify import notifications
        notifications.settle(_owner(c.get("owner_key")) or None, ref(c["id"]))
    except Exception:
        logger.debug("question notice not settled", exc_info=True)


def _after(c: Dict[str, Any], *, deliver: bool, text: str, shown: List[Dict[str, str]], skip: bool = False) -> None:
    """Settled: notices stop, the walk's checks close, the asker hears it, pages refetch."""
    _settle_note(c)
    if c.get("source") == "walk" and c.get("project_id"):
        try:
            from src.projects import review_walk
            review_walk.checks_answered(c["owner_key"], c["project_id"], c.get("page") or "",
                                        (c.get("answer") or {}).get("answers") or [], dismissed=skip,
                                        ids=[q["id"] for q in c.get("questions") or [] if q.get("id")])
        except Exception:
            logger.debug("walk checks not closed for %s", c["id"], exc_info=True)
    if c.get("source") == C.OPEN_ITEMS_QUESTION_SOURCE and not skip:
        try:
            from src.vault import open_items_links
            text = open_items_links.question_answered(c) or text
        except Exception:
            logger.warning("answer to %s not written to its page", c["id"], exc_info=True)
    if c.get("scoping") and c.get("run_id"):
        try:
            from src.agent import lead
            lead._mark_pending(c["run_id"], c["owner_key"], "answers")
        except Exception:
            logger.debug("brief pending not marked", exc_info=True)
    if c.get("source") == "rule_check":
        try:
            from src.vault import rule_checks
            rule_checks.question_settled(c)
        except Exception:
            logger.debug("rule check answer not kept for %s", c["id"], exc_info=True)
    if deliver:
        meta: Dict[str, Any] = {"question_answers": shown, "question_id": c["id"]}
        if skip:
            meta["question_skip"] = True
        elif chose_act(c):
            meta["question_act"] = True
        if c.get("source") == "walk" and not skip:
            text = _walk_answer_text(c, text)
        try:
            deliver_text(c, text, meta)
        except Exception:
            logger.warning("answer to %s not delivered", c["id"], exc_info=True)
    _ping(c)


def chose_act(c: Dict[str, Any]) -> bool:
    """An answered option the asker marked ``act`` (choosing it = go ahead)."""
    acts = {q.get("id"): {o["label"] for o in q.get("options") or [] if isinstance(o, dict) and o.get("act")}
            for q in c.get("questions") or []}
    for r in (c.get("answer") or {}).get("answers") or []:
        labels = acts.get(r.get("id")) if isinstance(r, dict) else None
        if not labels:
            continue
        value = r.get("value")
        if any(v in labels for v in (value if isinstance(value, list) else [value])):
            return True
    return False


def _walk_answer_text(c: Dict[str, Any], text: str) -> str:
    """A walk card's answer for the lead; a batched card names each question's item (from ``item``)."""
    qs = c.get("questions") or []
    items: Dict[str, List[str]] = {}
    for i, q in enumerate(qs, 1):
        if q.get("item"):
            items.setdefault(q["item"], []).append(f"Q{i}")
    if len(items) < 2:
        page = str(c.get("page") or "")
        if not page.endswith(".md"):
            from src.projects import review_lists
            how = ("Carry each answer into it with the normal tools; the user moves the walk."
                   if review_lists.item_alone(page) else
                   f"Fix it from each answer with the normal tools, then manage_review mark path={page}.")
            return (f'The user answered the questions on {page} "{review_lists.walk_label(c.get("owner_key"), page)}":'
                    f"\n{text}\n{how} Also record other facts the answers state (people, dates, relations, "
                    "memories) with the normal tools.")
        return (f"The user answered the checks on [[{page.removesuffix('.md')}]]:\n{text}\n"
                "Confirm or correct each claim from the answer (manage_review confirm / correct, edit the "
                "page), then manage_review mark. Also record other facts the answer states (people, dates, "
                "relations, memories) with the normal tools.")
    said = {str(r.get("id")) for r in (c.get("answer") or {}).get("answers") or []
            if isinstance(r, dict) and r.get("value") not in (None, "", [])}
    lines = []
    for ref, nums in items.items():
        ids = [q["id"] for q in qs if q.get("item") == ref]
        left = sum(1 for x in ids if x not in said)
        lines.append(f"- {ref}: {', '.join(nums)}" + (f" ({left} skipped: leave it pending)" if left else ""))
    return (f"The user answered one card about {len(items)} items:\n" + "\n".join(lines) + f"\n{text}\n"
            "Act per item: fix each from its own answers (confirm / correct, the normal tools), then manage_review "
            "mark path=<ref> for each item whose questions are all answered; an item with a skipped question stays "
            "pending (the walk asks it again). Also record other facts the answers state (people, dates, "
            "relations, memories) with the normal tools.")


# ── delivery ──────────────────────────────────────────────────────────────

def deliver_text(c: Dict[str, Any], text: str, meta: Dict[str, Any]) -> str:
    """The answer reaches the asking chat as the user's message: a running turn takes it at its next step,
    else it starts a turn there (blocking: the chat resumes; non-blocking: the asker wakes)."""
    owner, sid, rid = c.get("owner_key"), c.get("session_id"), c.get("run_id")
    if not sid:
        return ""
    from src.agent import lead
    if c.get("asker") in ("lead", "walk") and rid:
        try:
            lead.user_steer(owner, rid, text, meta=meta)
            return "lead"
        except lead.LeadError:
            pass
    if c.get("asker") == "worker" and rid and c.get("worker_id"):
        try:
            lead.user_steer_worker(owner, rid, c["worker_id"], text, meta=meta)
            lead.worker_question_settled(c)
            return "worker"
        except lead.LeadError:
            pass
    return deliver_to_chat(owner, sid, text, meta,
                           "The user answered your question (" + _short(c.get("title"), 120) + "): act on it.")


def deliver_to_chat(owner: Any, sid: str, text: str, meta: Dict[str, Any], note: str) -> str:
    """The user's answer into chat ``sid`` as their message: a running turn takes it at its next step
    ("next_step"), else it starts a turn there ("new_turn"); "" = the chat is gone. Shared with Messages
    questions (src/messages/routes.py)."""
    try:
        from src.agent import runs as agent_runs
        busy = agent_runs.is_active(sid)
    except Exception:
        busy = False
    if busy:
        from src.chat import steer
        steer.add(sid, text, meta=meta)
        return "next_step"
    try:
        from src.agent import autonomy
        autonomy.resume(sid, owner)
    except Exception:
        pass
    if not _save_message(sid, text, meta):
        return ""
    _wake(sid, owner, note)
    return "new_turn"


def _session_manager():
    from core.models import get_session_manager_instance
    return get_session_manager_instance()


def _save_message(session_id: str, text: str, meta: Dict[str, Any]) -> bool:
    try:
        from core.models import ChatMessage
        sm = _session_manager()
        if sm is None or sm.get_session(session_id) is None:
            return False
        sm.add_message(session_id, ChatMessage("user", text, metadata=meta or None))
        sm.save_sessions()
        return True
    except Exception:
        logger.debug("answer not saved in %s", session_id, exc_info=True)
        return False


def _wake(session_id: str, owner: Any, note: str) -> Optional[str]:
    from src.agent import autonomy, wakeups
    request, authority = autonomy._last_sealed(session_id)
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin=C.QUESTION_ORIGIN, note=note,
                             request=request, authority=authority)
    wakeups.fire_turn_end(session_id, turn_id=None)
    return wid


# ── Needs you ─────────────────────────────────────────────────────────────

def needs_you_items(owner: Any):
    """Needs you "Questions for you": every open card (chat and project), the card itself inline."""
    from src.agent.autonomy import chat_title
    items = []
    walk_pages: Dict[str, Optional[str]] = {}
    for c in open_cards(owner=owner):
        if c.get("source") == "walk":
            pid = c.get("project_id") or ""
            if pid not in walk_pages:
                walk_pages[pid] = _walk_page(owner, pid)
            if not mirrored(c, walk_pages[pid]):
                continue
        where = (_project_name(c.get("project_id")) if c.get("scope") == "project" else "") \
            or chat_title(c.get("session_id") or "")
        on_page = c.get("page") and (c.get("source") in ("rule_check", C.OPEN_ITEMS_QUESTION_SOURCE)
                                     or not c.get("session_id"))
        link = ({"kind": "project", "project_id": c["project_id"], "tab": "lead"} if c.get("scope") == "project"
                else {"kind": "vault_page", "path": c["page"]} if on_page
                else {"kind": "chat", "session_id": c.get("session_id")})
        items.append({"id": c["id"], "title": _short(c["title"], 120),
                      "detail": " · ".join(x for x in (c.get("asker_label"), where) if x),
                      "at": c.get("created_at"), "link": link, "question": public(c),
                      "scope": {k: c[k] for k in ("session_id", "project_id") if c.get(k)}})
    return len(items), items


def _walk_page(owner: Any, pid: str) -> Optional[str]:
    try:
        from src.projects import review_walk
        cur = review_walk.current(review_walk.load(owner, pid))
        return cur["path"] if cur else None
    except Exception:
        return None


def public(c: Dict[str, Any]) -> Dict[str, Any]:
    """A card for clients (server-only keys dropped)."""
    return {k: v for k, v in c.items() if k not in ("owner_key", "again")}
