"""Answer queue (QUESTIONS_QUALITY.md F). An answer to an entity / item question is stored at once (the POST
returns 202; the question leaves the open lists as ``answered_pending``) and taken in here by intake
(src/items/intake.py), oldest first. Queued answers about one subject run together (one run, one job, one
Undo); many may wait at once. The first answer of a burst runs now, the rest on the idle slot (background
workload: model sharing waits, swap_defer); nothing starts while the app is paused.

Each answer is a ``knowledge_answers`` row (Needs you > Answered) and, while worked on, a Running record
``answer_intake:<id>``. Model error / timeout / swap: retried after KNOWLEDGE_ANSWER_RETRY_SECONDS, then failed.
Bad JSON: intake's repair ask + structured retry, then failed. The question is never asked again: a failed answer
keeps Retry / Edit answer; only real ambiguity comes back, as a clarification on the row (status ``needs_you``).
Every valid change applies at once (adds, edits, removes alike) in one job that the row's Undo reverts whole.
Failed / needs-you answers send one batched notice.

Closed (``closed``): a needs-you / failed answer leaves Needs you without a new reply: Dismiss (Undo =
Reopen), or the items a clarification waits on changed or went since (field hash of each watched item,
checked when Needs you is read), or the question went before a run (``gone``). The notice settles with it.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from core.jsonutil import loads_or
from src.constants import (
    KNOWLEDGE_ANSWER_ATTENTION, KNOWLEDGE_ANSWER_BURST_SECONDS, KNOWLEDGE_ANSWER_CLOSED_WHY,
    KNOWLEDGE_ANSWER_CHARS, KNOWLEDGE_ANSWER_HELD, KNOWLEDGE_ANSWER_KEEP_DAYS, KNOWLEDGE_ANSWER_LIST_MAX,
    KNOWLEDGE_ANSWER_NOTIFY_SECONDS, KNOWLEDGE_ANSWER_OPEN, KNOWLEDGE_ANSWER_POLL_SECONDS,
    KNOWLEDGE_ANSWER_RETRY_SECONDS, KNOWLEDGE_ANSWER_SOURCE, KNOWLEDGE_ANSWER_STATUS_KIND,
    KNOWLEDGE_ANSWER_STATUS_LABEL,
)

logger = logging.getLogger(__name__)

KINDS = ("entity", "item")
GROUP_MAX = 6
ACTIVITY_ACTION = "bulk_tidy"
UNDO_OP = "knowledge_answer"
HREF = "#open=needs-you&view=answered"
NEEDS_PREFIX = "ka-"

_LOCK = threading.RLock()
_KICK: Optional[asyncio.Event] = None
_LOOP: Optional[asyncio.AbstractEventLoop] = None
_RUNNER: Optional[asyncio.Task] = None
_LAST_RUN = [0.0]
_NOTICE: Dict[str, Dict[str, Any]] = {}
HOOKS: Dict[str, Any] = {}


class AnswerError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner(owner: Any) -> str:
    return str(owner or "")


def _text(value: Any) -> str:
    """The user's words: newlines kept, ends trimmed, capped."""
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return text[:KNOWLEDGE_ANSWER_CHARS]


# ── question rows ─────────────────────────────────────────────────────────

def _qmodel(kind: str):
    from core.database import EntityQuestion, ItemQuestion
    return EntityQuestion if kind == "entity" else ItemQuestion


def _set_question(kind: str, owner: str, qid: str, status: str, *, only: tuple = (), answer: Optional[str] = None,
                  result: Optional[Dict[str, Any]] = None) -> bool:
    model = _qmodel(kind)
    db = _db()
    try:
        row = db.query(model).filter(model.id == str(qid), model.owner == owner).first()
        if row is None or (only and row.status not in only):
            return False
        row.status, row.updated_at = status, time.time()
        if answer is not None:
            row.answer = answer[:KNOWLEDGE_ANSWER_CHARS]
        if result is not None:
            row.result = json.dumps(result, ensure_ascii=False, default=str)
        if kind == "item":
            row.followup = None
        db.commit()
        return True
    finally:
        db.close()


def release(kind: str, owner: str, qids: List[str]) -> List[str]:
    """Held questions -> ``pending`` for the question code's own load / apply paths (kept short); -> the ids
    flipped (give them to :func:`rehold`)."""
    return [q for q in qids if _set_question(kind, owner, q, "pending", only=(KNOWLEDGE_ANSWER_HELD,))]


def rehold(kind: str, owner: str, qids: List[str]) -> None:
    """Held again unless that code closed them."""
    for q in qids:
        _set_question(kind, owner, q, KNOWLEDGE_ANSWER_HELD, only=("pending",))


@contextmanager
def released(kind: str, owner: str, qids: List[str]):
    flipped = release(kind, owner, qids)
    try:
        yield
    finally:
        rehold(kind, owner, flipped)


def _settle_question(kind: str, owner: str, qid: str, answer: str, result: Dict[str, Any]) -> None:
    """Still held / pending after the run: answered (never asked again)."""
    _set_question(kind, owner, qid, "answered", only=(KNOWLEDGE_ANSWER_HELD, "pending"), answer=answer,
                  result=result)


def _notify_settle(kind: str, owner: str) -> None:
    try:
        from src.notify import notifications
        notifications.settle(owner or None, "entity_questions" if kind == "entity" else "item_questions")
    except Exception:
        logger.debug("question notice not settled", exc_info=True)


# ── rows ──────────────────────────────────────────────────────────────────

def public(row) -> Dict[str, Any]:
    res = loads_or(row.result, {}) or {}
    closed = res.get("closed") if isinstance(res.get("closed"), dict) else {}
    return {"id": row.id, "kind": row.kind, "question_id": row.question_id, "question": row.question,
            "title": row.title or "", "answer": row.answer, "option": row.option or "",
            "adjust": loads_or(row.adjust, []) or [], "status": row.status, "attempts": int(row.attempts or 0),
            "next_at": row.next_at or None, "error": row.error or "", "changes": res.get("changes") or [],
            "clarify": res.get("clarify"),
            "refused": res.get("refused") or [], "note": res.get("note") or "",
            "can_undo": bool(res.get("runs")) and row.status != "undone", "group": row.group_id or "",
            "can_dismiss": row.status in KNOWLEDGE_ANSWER_ATTENTION,
            "can_reopen": row.status == "closed" and closed.get("from") in KNOWLEDGE_ANSWER_ATTENTION,
            "closed": KNOWLEDGE_ANSWER_CLOSED_WHY.get(str(closed.get("why") or ""), "") if row.status == "closed" else "",
            "work_key": f"{KNOWLEDGE_ANSWER_STATUS_KIND}:{row.id}",
            "created_at": row.created_at, "updated_at": row.updated_at}


def _get(db, owner: str, aid: str):
    from core.database import KnowledgeAnswer
    row = db.query(KnowledgeAnswer).filter(KnowledgeAnswer.id == str(aid or ""),
                                           KnowledgeAnswer.owner == owner).first()
    if row is None:
        raise AnswerError("That answer is gone.", 404)
    return row


def get(owner: Any, aid: str) -> Dict[str, Any]:
    db = _db()
    try:
        return public(_get(db, _owner(owner), aid))
    finally:
        db.close()


def listing(owner: Any) -> Dict[str, Any]:
    from core.database import KnowledgeAnswer
    owner = _owner(owner)
    needs_you_items(owner)
    db = _db()
    try:
        _prune(db)
        rows = (db.query(KnowledgeAnswer).filter(KnowledgeAnswer.owner == owner)
                .order_by(KnowledgeAnswer.created_at.desc()).limit(KNOWLEDGE_ANSWER_LIST_MAX).all())
        out = [public(r) for r in rows]
    finally:
        db.close()
    return {"answers": out, "attention": sum(1 for a in out if a["status"] in KNOWLEDGE_ANSWER_ATTENTION),
            "working": sum(1 for a in out if a["status"] in KNOWLEDGE_ANSWER_OPEN)}


def _prune(db) -> None:
    from core.database import KnowledgeAnswer
    cut = time.time() - KNOWLEDGE_ANSWER_KEEP_DAYS * 86400
    db.query(KnowledgeAnswer).filter(KnowledgeAnswer.updated_at < cut,
                                     KnowledgeAnswer.status.notin_(KNOWLEDGE_ANSWER_OPEN)
                                     ).delete(synchronize_session=False)
    db.commit()


def needs_you_items(owner: Any):
    """Needs you ``knowledge_answers``: answers that failed or need you (never queued ones). A clarification
    whose watched items changed or went since (``_stale``), or a failed answer whose question went
    (``_question_gone``), closes here instead of waiting forever."""
    from core.database import KnowledgeAnswer
    owner = _owner(owner)
    db = _db()
    try:
        rows = (db.query(KnowledgeAnswer).filter(KnowledgeAnswer.owner == owner,
                                                 KnowledgeAnswer.status.in_(KNOWLEDGE_ANSWER_ATTENTION))
                .order_by(KnowledgeAnswer.updated_at.desc()).all())
        live, stale = [], []
        for r in rows:
            why = _stale(owner, r) if r.status == "needs_you" else _question_gone(r.kind, owner, r.question_id)
            (stale.append((r.id, why)) if why else live.append(r))
        items = [{"id": NEEDS_PREFIX + r.id, "title": r.question, "at": r.updated_at,
                  "detail": _attention_word(r), "link": {"kind": KNOWLEDGE_ANSWER_SOURCE, "id": r.id},
                  "answer": public(r)} for r in live]
    finally:
        db.close()
    for aid, why in stale:
        try:
            close(owner, aid, why)
        except AnswerError:
            pass
    return len(items), items


# ── closed ────────────────────────────────────────────────────────────────

def _sig(owner: str, item_type: str, item_id: str) -> Optional[str]:
    """Field hash of an item as Tell / Ask reads it; None = gone. Other read errors raise (= unknown)."""
    import hashlib
    from src.items import talk
    try:
        item = talk.adapter_for(item_type).load(owner, item_id)
    except talk.TalkError as exc:
        if getattr(exc, "status", 404) in (404, 409, 410):
            return None
        raise
    raw = json.dumps([item.get("fields") or {}, item.get("text") or ""], sort_keys=True, ensure_ascii=False,
                     default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _watch(owner: str, subjects: List[Dict[str, Any]], rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Items a clarification waits on (its subjects + what the answer changed), each with its hash now."""
    from src.constants import ITEM_TALK_TYPES
    refs: List[tuple] = []
    for it in [_subject_item(s) for s in subjects] + [x for r in rows for x in (r.get("item"), r.get("also"))]:
        if isinstance(it, dict) and it.get("id") and it.get("type") in ITEM_TALK_TYPES \
                and it["type"] != "entity_question":
            refs.append((it["type"], str(it["id"])))
    out = []
    for t, i in dict.fromkeys(refs):
        try:
            sig = _sig(owner, t, i)
        except Exception:
            continue
        if sig:
            out.append({"type": t, "id": i, "sig": sig})
    return out


def _question_gone(kind: str, owner: str, qid: str) -> Optional[str]:
    model = _qmodel(kind)
    db = _db()
    try:
        row = db.query(model.status).filter(model.id == str(qid), model.owner == owner).first()
    finally:
        db.close()
    return "gone" if row is None or row[0] not in (KNOWLEDGE_ANSWER_HELD, "pending") else None


def _rewatch(owner: str, watch: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Watched items' hashes now (gone ones dropped; unreadable ones kept as they were)."""
    out = []
    for w in watch:
        if not isinstance(w, dict) or not w.get("type") or not w.get("id"):
            continue
        try:
            sig = _sig(owner, str(w["type"]), str(w["id"]))
        except Exception:
            out.append(w)
            continue
        if sig:
            out.append({**w, "sig": sig})
    return out


def _stale(owner: str, row) -> Optional[str]:
    """``gone`` / ``changed`` when a watched item went or changed since the clarification came back."""
    watch = (loads_or(row.result, {}) or {}).get("watch") or []
    changed = False
    for w in watch:
        if not isinstance(w, dict) or not w.get("type") or not w.get("id"):
            continue
        try:
            sig = _sig(owner, str(w["type"]), str(w["id"]))
        except Exception:
            logger.debug("answer watch not read", exc_info=True)
            continue
        if sig is None:
            return "gone"
        changed = changed or sig != w.get("sig")
    return "changed" if changed else None


def close(owner: Any, aid: str, why: str) -> Dict[str, Any]:
    """Needs-you / failed answer -> ``closed`` (``why`` in KNOWLEDGE_ANSWER_CLOSED_WHY); changes kept (Undo stays)."""
    owner = _owner(owner)
    if why not in KNOWLEDGE_ANSWER_CLOSED_WHY:
        raise AnswerError("Unknown reason.")
    with _LOCK:
        db = _db()
        try:
            row = _get(db, owner, aid)
            if row.status not in KNOWLEDGE_ANSWER_ATTENTION:
                raise AnswerError("This answer does not wait on you.", 409)
            res = loads_or(row.result, {}) or {}
            res["closed"] = {"why": why, "from": row.status, "at": time.time()}
            row.status, row.result, row.updated_at = "closed", json.dumps(res, ensure_ascii=False, default=str), \
                time.time()
            db.commit()
            out = public(row)
        finally:
            db.close()
    _settle_notice(owner)
    return out


def dismiss(owner: Any, aid: str) -> Dict[str, Any]:
    """Dismiss: off Needs you, nothing undone (Reopen brings it back)."""
    return close(owner, aid, "dismissed")


def reopen(owner: Any, aid: str) -> Dict[str, Any]:
    """Undo of a close: back to what it was (needs you / failed); a stale one closes again on the next read."""
    owner = _owner(owner)
    with _LOCK:
        db = _db()
        try:
            row = _get(db, owner, aid)
            res = loads_or(row.result, {}) or {}
            back = (res.get("closed") or {}).get("from") if isinstance(res.get("closed"), dict) else None
            if row.status != "closed" or back not in KNOWLEDGE_ANSWER_ATTENTION:
                raise AnswerError("Only a closed answer is reopened.", 409)
            res.pop("closed", None)
            if back == "needs_you" and res.get("watch"):
                res["watch"] = _rewatch(owner, res["watch"])
            row.status, row.result, row.updated_at = back, json.dumps(res, ensure_ascii=False, default=str), time.time()
            db.commit()
            out = public(row)
        finally:
            db.close()
    return out


def _needs_id(item_id: str) -> str:
    return str(item_id or "").removeprefix(NEEDS_PREFIX)


def needs_dismiss(owner: Any, item_id: str) -> bool:
    """Needs-you registry Dismiss (item id ``ka-<id>``)."""
    return dismiss(owner, _needs_id(item_id))["status"] == "closed"


def needs_restore(owner: Any, item_id: str) -> bool:
    """Needs-you registry Undo of Dismiss."""
    try:
        return reopen(owner, _needs_id(item_id))["status"] in KNOWLEDGE_ANSWER_ATTENTION
    except AnswerError:
        return False


def _settle_notice(owner: str) -> None:
    """No answer waits any more: the batched notice turns read (phones drop it)."""
    from core.database import KnowledgeAnswer
    db = _db()
    try:
        left = db.query(KnowledgeAnswer.id).filter(KnowledgeAnswer.owner == owner,
                                                   KnowledgeAnswer.status.in_(KNOWLEDGE_ANSWER_ATTENTION)).first()
    finally:
        db.close()
    if left is not None:
        return
    try:
        from src.notify import notifications
        notifications.settle(owner or None, KNOWLEDGE_ANSWER_SOURCE)
    except Exception:
        logger.debug("answer notice not settled", exc_info=True)


def _attention_word(row) -> str:
    if row.status == "failed":
        return "Your answer could not be taken in"
    return "Outis needs one more detail"


# ── submit ────────────────────────────────────────────────────────────────

def _question(kind: str, owner: str, qid: str) -> Dict[str, Any]:
    """The pending question (public form). Gone / settled: StaleDecision (the card closes itself)."""
    if kind == "entity":
        from src.entities import questions as eq
        return eq.get_pending(owner, qid)
    from src.items import questions as iq
    db = _db()
    try:
        return iq.public(iq._get(db, owner, qid))
    finally:
        db.close()


def _subject_key(kind: str, q: Dict[str, Any]) -> str:
    from src.items import intake
    return intake.subject_key(kind, q)


def submit(owner: Any, kind: str, qid: str, *, option: Optional[str] = None, text: Optional[str] = None,
           kick_runner: bool = True) -> Dict[str, Any]:
    """Store the answer -> {answer_id, status, answer}. A plain option an entity question maps without a model
    (``direct_ops``) applies here and is recorded as applied; anything else is queued for intake."""
    if kind not in KINDS:
        raise AnswerError("Unknown question kind.", 404)
    owner = _owner(owner)
    option = " ".join(str(option or "").split())[:200]
    text = _text(text)
    if not option and not text:
        raise AnswerError("Pick an option or write an answer.")
    q = _question(kind, owner, qid)
    if option and not text and option.casefold() not in {str(o).casefold() for o in q.get("options") or []}:
        from src.constants import ENTITY_QUESTION_DIRECT
        if kind != "entity" or (option.casefold() not in ENTITY_QUESTION_DIRECT
                                and option.casefold() != "not sure"):
            raise AnswerError("That is not one of the options.")
    if kind == "entity" and option and not text:
        from src.entities import questions as eq
        ops = eq.direct_ops(q, option)
        if ops is not None:
            return _direct(owner, q, ops, option)
    if (q.get("item") or {}).get("type") == "project":
        from src.items import questions as iq
        try:
            out = iq.answer_project(owner, qid, text or option)
        except iq.ItemQuestionError as exc:
            raise AnswerError(str(exc), exc.status)
        rows = [{"op": "question", "label": out["label"], "detail": q.get("quote") or "", "item": {}, "href": None,
                 "state": "applied"}]
        return _applied(owner, "item", q, text or option, rows, out)
    said = f"{option}. {text}" if option and text else (text or option)
    now = time.time()
    from core.database import KnowledgeAnswer
    with _LOCK:
        db = _db()
        try:
            row = KnowledgeAnswer(id=uuid.uuid4().hex[:16], owner=owner, kind=kind, question_id=str(qid),
                                  subject=_subject_key(kind, q)[:300], question=str(q.get("question") or "")[:1000],
                                  title=str(q.get("name") or "")[:200], answer=said, option=option or None,
                                  status="queued", attempts=0, next_at=0.0, created_at=now, updated_at=now)
            db.add(row)
            db.commit()
            out = public(row)
        finally:
            db.close()
        _set_question(kind, owner, qid, KNOWLEDGE_ANSWER_HELD, only=("pending",), answer=said)
    _notify_settle(kind, owner)
    if kick_runner:
        kick()
    return {"answer_id": out["id"], "status": out["status"], "answer": out}


def _direct(owner: str, q: Dict[str, Any], ops: List[Dict[str, Any]], option: str) -> Dict[str, Any]:
    """Plain option: applied now (no model); the answer row records what it did."""
    from src.entities import questions as eq
    from src.items import talk
    out = eq.apply_ops(owner, q, ops, option)
    changes = []
    for e in out.get("entities") or []:
        changes.append({"op": "question", "label": f"{e.get('name') or q.get('name')}: {option}", "detail": "",
                        "item": {"type": "entity", "id": e.get("id") or "", "title": e.get("name") or ""},
                        "href": talk.item_href("entity", e["id"]) if e.get("id") else None, "state": "applied"})
    if not changes:
        changes.append({"op": "question", "label": f"{q.get('name') or ''}: {option}".strip(": "), "detail": "",
                        "item": {}, "href": None, "state": "applied"})
    return _applied(owner, "entity", q, option, changes, out)


def _applied(owner: str, kind: str, q: Dict[str, Any], option: str, changes: List[Dict[str, Any]],
             out: Dict[str, Any]) -> Dict[str, Any]:
    """The answer row of something applied already (``out``: run_id or undo steps, question)."""
    from core.database import KnowledgeAnswer
    aid = uuid.uuid4().hex[:16]
    runs = [out["run_id"]] if out.get("run_id") else []
    if not runs and out.get("undo"):
        rid = _record(owner, [aid], changes, list(out["undo"]), str(q.get("question") or ""))
        runs = [rid] if rid else []
    now = time.time()
    db = _db()
    try:
        row = KnowledgeAnswer(id=aid, owner=owner, kind=kind, question_id=q["id"],
                              subject=_subject_key(kind, q)[:300], question=str(q.get("question") or "")[:1000],
                              title=str(q.get("name") or "")[:200], answer=option, option=option,
                              status="applied", attempts=0, next_at=0.0, created_at=now, updated_at=now,
                              result=json.dumps({"changes": changes, "runs": runs, "direct": True,
                                                 "undo": out.get("undo") or []}, ensure_ascii=False, default=str))
        db.add(row)
        db.commit()
        res = public(row)
    finally:
        db.close()
    return {"answer_id": res["id"], "status": res["status"], "answer": res, "question": out.get("question")}


# ── row actions ───────────────────────────────────────────────────────────

def adjust(owner: Any, aid: str, text: str) -> Dict[str, Any]:
    """Reply again on the row: intake runs on top of the earlier result (it sees that change list)."""
    owner, text = _owner(owner), _text(text)
    if not text:
        raise AnswerError("Say what to change.")
    with _LOCK:
        db = _db()
        try:
            row = _get(db, owner, aid)
            if row.status in KNOWLEDGE_ANSWER_OPEN:
                raise AnswerError("Still working on this answer.", 409)
            res = loads_or(row.result, {}) or {}
            if res.get("direct") and row.kind == "entity":
                res["direct"] = False
            row.adjust = json.dumps((loads_or(row.adjust, []) or []) + [text], ensure_ascii=False)
            row.status, row.attempts, row.next_at, row.error = "queued", 0, 0.0, None
            row.result = json.dumps(res, ensure_ascii=False, default=str)
            row.updated_at = time.time()
            db.commit()
            out = public(row)
        finally:
            db.close()
    kick()
    return out


def retry(owner: Any, aid: str, text: Optional[str] = None) -> Dict[str, Any]:
    """Failed answer: try again (``text``: the answer edited first)."""
    owner = _owner(owner)
    with _LOCK:
        db = _db()
        try:
            row = _get(db, owner, aid)
            if row.status != "failed":
                raise AnswerError("Only a failed answer is tried again.", 409)
            if text is not None and _text(text):
                row.answer = _text(text)
            row.status, row.attempts, row.next_at, row.error = "queued", 0, 0.0, None
            row.updated_at = time.time()
            db.commit()
            out = public(row)
        finally:
            db.close()
    kick()
    return out


def undo(owner: Any, aid: str) -> Dict[str, Any]:
    """One Undo for the whole answer (every job it ran; the group's rows with it)."""
    from src.data import housekeeping_runs as hr
    owner = _owner(owner)
    db = _db()
    try:
        row = _get(db, owner, aid)
        res = loads_or(row.result, {}) or {}
        runs = list(res.get("runs") or [])
        status = row.status
    finally:
        db.close()
    if status == "undone":
        raise AnswerError("Undone already.", 409)
    if status in KNOWLEDGE_ANSWER_OPEN:
        raise AnswerError("Still working on this answer.", 409)
    if not runs:
        raise AnswerError("Nothing to undo.", 409)
    undone = conflicts = 0
    for rid in reversed(runs):
        try:
            got = hr.undo_run(owner, rid)
            rec = (got or {}).get("record") or {}
            undone += int((rec.get("undone") or {}).get("undone") or 0)
            conflicts += int((rec.get("undone") or {}).get("conflicts") or 0)
        except hr.RunError:
            continue
    out = get(owner, aid)
    if out["status"] != "undone":
        _mark_undone(owner, [aid])
        out = get(owner, aid)
    return {**out, "undone": undone, "conflicts": conflicts}


def undo_step(owner: Any, step: Dict[str, Any]) -> Dict[str, int]:
    """Activity Undo step: the answer rows turn undone and their questions are open again."""
    ids = [str(i) for i in step.get("answers") or []]
    return {"undone": _mark_undone(_owner(step.get("owner") or owner), ids), "conflicts": 0}


def _mark_undone(owner: str, ids: List[str]) -> int:
    from core.database import KnowledgeAnswer
    n = 0
    reopen: List[tuple] = []
    with _LOCK:
        db = _db()
        try:
            for r in db.query(KnowledgeAnswer).filter(KnowledgeAnswer.owner == owner,
                                                      KnowledgeAnswer.id.in_(ids)).all():
                if r.status == "undone":
                    continue
                r.status, r.updated_at = "undone", time.time()
                n += 1
                reopen.append((r.kind, r.question_id))
            db.commit()
        finally:
            db.close()
    for kind, qid in reopen:
        _set_question(kind, owner, qid, "pending", only=("answered", KNOWLEDGE_ANSWER_HELD))
    return n


# ── activity ──────────────────────────────────────────────────────────────

def _record(owner: str, ids: List[str], rows: List[Dict[str, Any]], steps: List[Dict[str, Any]],
            question: str) -> Optional[str]:
    """One Activity run (Undo there = the answer's Undo); None when nothing changed."""
    applied = [r for r in rows if r.get("state") == "applied"]
    if not applied:
        return None
    try:
        from src.data import housekeeping_runs as hr
        items = [hr.item("changed", r["label"], after=r.get("detail") or None, kind=(r.get("item") or {}).get("type") or "")
                 for r in applied]
        undo = list(steps) + [{"op": UNDO_OP, "owner": owner, "answers": list(ids)}]
        run = hr.record_run(owner, ACTIVITY_ACTION, hr.new_record("knowledge", items, undo),
                            result=f"Answer taken in: {question[:160]}: " + "; ".join(r["label"] for r in applied)[:300])
        return (run or {}).get("id")
    except Exception:
        logger.warning("answer intake: Activity run not recorded", exc_info=True)
        return None


# ── runner ────────────────────────────────────────────────────────────────

def kick() -> None:
    """Runner pass now (started on first use when the app did not start it)."""
    if HOOKS.get("manual"):
        return
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if _KICK is None or _RUNNER is None or _RUNNER.done():
        if running is not None:
            start()
            return
        if _LOOP is not None and not _LOOP.is_closed():
            _LOOP.call_soon_threadsafe(start)
        return
    if _LOOP is not None and running is not _LOOP and not _LOOP.is_closed():
        _LOOP.call_soon_threadsafe(_KICK.set)
    else:
        _KICK.set()


def start() -> Optional[asyncio.Task]:
    """Start the runner (app startup); answers cut off by a restart are queued again."""
    global _RUNNER, _KICK, _LOOP
    loop = asyncio.get_running_loop()
    if _RUNNER is not None and not _RUNNER.done() and _LOOP is loop:
        _KICK.set()
        return _RUNNER
    _KICK = asyncio.Event()
    _LOOP = loop
    try:
        recover()
    except Exception:
        logger.warning("answer queue recovery failed", exc_info=True)
    _RUNNER = loop.create_task(_loop(), context=contextvars.Context())
    return _RUNNER


async def stop_runner() -> None:
    global _RUNNER
    if _RUNNER is not None:
        _RUNNER.cancel()
        try:
            await _RUNNER
        except (asyncio.CancelledError, Exception):
            pass
    _RUNNER = None


def recover() -> List[str]:
    """After a restart: ``working`` rows are queued again (their questions stay held)."""
    from core.database import KnowledgeAnswer
    db = _db()
    try:
        rows = db.query(KnowledgeAnswer).filter(KnowledgeAnswer.status == "working").all()
        for r in rows:
            r.status, r.updated_at = "queued", time.time()
        db.commit()
        return [r.id for r in rows]
    finally:
        db.close()


async def _loop() -> None:
    while True:
        try:
            while await tick():
                pass
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("answer queue tick failed", exc_info=True)
        try:
            await asyncio.wait_for(_KICK.wait(), timeout=KNOWLEDGE_ANSWER_POLL_SECONDS)
        except asyncio.TimeoutError:
            pass
        _KICK.clear()


def _paused() -> bool:
    try:
        from core import app_pause
        return bool(app_pause.blocks())
    except Exception:
        return False


def _next_group() -> List[str]:
    """Ids of the oldest due answer and the other due answers about its subject (one owner)."""
    from core.database import KnowledgeAnswer
    now = time.time()
    db = _db()
    try:
        first = (db.query(KnowledgeAnswer).filter(KnowledgeAnswer.status == "queued", KnowledgeAnswer.next_at <= now)
                 .order_by(KnowledgeAnswer.created_at).first())
        if first is None:
            return []
        rows = (db.query(KnowledgeAnswer).filter(KnowledgeAnswer.status == "queued", KnowledgeAnswer.next_at <= now,
                                                 KnowledgeAnswer.owner == first.owner,
                                                 KnowledgeAnswer.kind == first.kind,
                                                 KnowledgeAnswer.subject == first.subject)
                .order_by(KnowledgeAnswer.created_at).limit(GROUP_MAX).all())
        ids = [r.id for r in rows]
        gid = uuid.uuid4().hex[:12]
        for r in rows:
            r.status, r.group_id, r.updated_at, r.error = "working", gid, now, None
        db.commit()
        return ids
    finally:
        db.close()


async def tick() -> bool:
    """One group taken in; False when nothing is due (or the app is paused)."""
    if _paused():
        return False
    ids = await asyncio.to_thread(_next_group)
    if not ids:
        return False
    now = time.time()
    background = now - _LAST_RUN[0] < KNOWLEDGE_ANSWER_BURST_SECONDS
    _LAST_RUN[0] = now
    await process(ids, background=background)
    return True


def _group_rows(db, row) -> list:
    from core.database import KnowledgeAnswer
    if not row.group_id:
        return [row]
    return db.query(KnowledgeAnswer).filter(KnowledgeAnswer.group_id == row.group_id,
                                            KnowledgeAnswer.owner == row.owner).all() or [row]


def _load_rows(ids: List[str]) -> List[Dict[str, Any]]:
    from core.database import KnowledgeAnswer
    db = _db()
    try:
        rows = db.query(KnowledgeAnswer).filter(KnowledgeAnswer.id.in_(ids)).order_by(KnowledgeAnswer.created_at).all()
        return [{"id": r.id, "owner": r.owner, "kind": r.kind, "qid": r.question_id, "question": r.question,
                 "title": r.title, "answer": r.answer, "adjust": loads_or(r.adjust, []) or [],
                 "result": loads_or(r.result, {}) or {}, "attempts": int(r.attempts or 0)} for r in rows]
    finally:
        db.close()


def _save(ids: List[str], **fields) -> None:
    from core.database import KnowledgeAnswer
    with _LOCK:
        db = _db()
        try:
            for r in db.query(KnowledgeAnswer).filter(KnowledgeAnswer.id.in_(ids)).all():
                for k, v in fields.items():
                    setattr(r, k, json.dumps(v, ensure_ascii=False, default=str) if k == "result" else v)
                r.updated_at = time.time()
            db.commit()
        finally:
            db.close()


def _jobs_start(rows: List[Dict[str, Any]]) -> List[str]:
    keys = []
    try:
        from src.app import status as status_records
        for r in rows:
            keys.append(status_records.job_start(KNOWLEDGE_ANSWER_STATUS_KIND, r["id"], r["owner"],
                                                 title=(r["title"] or r["question"])[:120],
                                                 base=KNOWLEDGE_ANSWER_STATUS_LABEL, href=HREF))
    except Exception:
        logger.debug("answer status record not started", exc_info=True)
    return keys


def _jobs_step(keys: List[str], label: str) -> None:
    try:
        from src.app import status as status_records
        for k in keys:
            status_records.job_step(k, label)
    except Exception:
        pass


def _jobs_end(keys: List[str], state: str) -> None:
    try:
        from src.app import status as status_records
        for k in keys:
            status_records.job_end(k, state)
    except Exception:
        pass


async def process(ids: List[str], *, background: bool) -> None:
    """Take in one group of answers (same owner, kind, subject); rows end applied / needs_you / failed, or
    queued again for a retry."""
    from src.items import intake, sources
    rows = await asyncio.to_thread(_load_rows, ids)
    if not rows:
        return
    owner, kind = rows[0]["owner"], rows[0]["kind"]
    qids = list(dict.fromkeys(r["qid"] for r in rows))
    keys = _jobs_start(rows)
    end = "failed"
    try:
        adjusting = any(r["adjust"] for r in rows)
        subjects: List[Dict[str, Any]] = []
        if not adjusting:
            def load():
                with released(kind, owner, qids):
                    out = []
                    for qid in qids:
                        try:
                            out.append(intake.load_subject(owner, kind, qid))
                        except intake.IntakeError:
                            if len(qids) == 1:
                                raise
                    return out
            subjects = await asyncio.to_thread(load)
        else:
            subjects = []
        pairs = []
        for s in subjects:
            for r in rows:
                if r["qid"] == s["qid"]:
                    pairs.append((s, {"q": r["question"], "a": r["answer"]}))
        prior: List[Dict[str, Any]] = []
        adjust_texts: List[str] = []
        if adjusting:
            pairs = [(_bare_subject(r), {"q": r["question"], "a": r["answer"]}) for r in rows]
            for r in rows:
                prior += [{k: c.get(k) for k in ("label", "detail", "state")} for c in r["result"].get("changes") or []]
                adjust_texts += r["adjust"]
        source = ""
        if subjects:
            s0 = subjects[0]
            source = await asyncio.to_thread(sources.source_excerpt, owner, s0["type"], s0["item"]) \
                if sources.session_of(s0["type"], s0["item"]) else ""
        msgs = intake.messages(pairs, adjust=adjust_texts, prior=prior, source=source)
        _jobs_step(keys, "Thinking")
        thought = await intake.think(owner, msgs, subject=pairs[0][0], background=background,
                                     reader=HOOKS.get("reader"), call=HOOKS.get("call"), repair=HOOKS.get("repair"),
                                     on_step=lambda label: _jobs_step(keys, label))
        planned = await asyncio.to_thread(intake.plan, owner, thought["parsed"], [p[0] for p in pairs
                                                                                  if not p[0].get("bare")])
        trusted = all(s["item"].get("trusted", True) for s in subjects) and not thought["untrusted"]
        ops = planned["ops"]
        job = f"answer-{uuid.uuid4().hex[:12]}"
        reason = f"Answer: {rows[0]['question']}"[:200]
        _jobs_step(keys, "Updating")
        q_rows: List[Dict[str, Any]] = []
        steps: List[Dict[str, Any]] = []
        for s in subjects:
            changes = planned["questions"].get(s["qid"]) or []
            said = "\n".join(r["answer"] for r in rows if r["qid"] == s["qid"])
            if changes:
                flipped = await asyncio.to_thread(release, kind, owner, [s["qid"]])
                try:
                    got = await intake.apply_question(owner, s, changes, job=job, reason=f"Tell: {said[:120]}",
                                                      trusted=trusted)
                finally:
                    await asyncio.to_thread(rehold, kind, owner, flipped)
                for c in got["changed"]:
                    item = _subject_item(s)
                    q_rows.append({"op": "question", "label": f"{item['title'] or s['ad'].noun}: {c['label']}",
                                   "detail": _show(c.get("old"), c.get("new")), "item": item,
                                   "href": intake._href(item), "state": "applied"})
                if got["error"]:
                    q_rows.append({"op": "question", "label": _subject_item(s)["title"] or "Question",
                                   "detail": "", "item": _subject_item(s), "href": None, "state": "error",
                                   "error": got["error"][:200]})
                undo = got.get("undo") or {}
                steps += [st for st in (undo.get("steps") or []) if isinstance(st, dict)]
                steps += [{"op": "vault_job", "owner": owner, "job": j} for j in undo.get("jobs") or []]
                if kind == "item":
                    await asyncio.to_thread(_item_round, owner, s, said, got)
            await asyncio.to_thread(_settle_question, kind, owner, s["qid"], said,
                                    {"intake": True, "changes": [c.get("field") for c in changes]})
        known = await asyncio.to_thread(_made_by_questions, owner, subjects, planned)
        out = await asyncio.to_thread(intake.apply_ops, owner, ops, job=job, reason=reason, trusted=trusted,
                                      known=known) if ops else {"rows": [], "created": [], "memory": False}
        all_rows = q_rows + out["rows"]
        if any(r["state"] == "applied" for r in all_rows):
            steps = intake.undo_steps(owner, out["created"], memory=out["memory"] or kind == "item", job=job) + \
                [st for st in steps if not (st.get("op") == "vault_job" and st.get("job") == job)]
        run_id = await asyncio.to_thread(_record, owner, ids, all_rows, steps, rows[0]["question"])
        prior_res = rows[0]["result"]
        result = {"changes": (list(prior_res.get("changes") or []) if adjusting else []) + all_rows,
                  "clarify": planned["clarify"], "refused": planned["refused"],
                  "note": planned["note"], "trusted": trusted,
                  "runs": (list(prior_res.get("runs") or []) if adjusting else []) + ([run_id] if run_id else [])}
        status = "needs_you" if planned["clarify"] else "applied"
        if status == "needs_you":
            result["watch"] = await asyncio.to_thread(_watch, owner, subjects, all_rows)
        await asyncio.to_thread(_save, ids, status=status, result=result, error=None)
        end = "done"
        if status == "needs_you":
            _notice(owner)
        _notify_settle(kind, owner)
    except intake.IntakeError as exc:
        await _failed(rows, exc)
    except Exception as exc:
        logger.warning("answer intake failed", exc_info=True)
        await _failed(rows, exc)
    finally:
        _jobs_end(keys, end)


def _made_by_questions(owner: str, subjects: List[Dict[str, Any]], planned: Dict[str, Any]) -> Dict[str, str]:
    """Name key -> id of the entity an entity question's own create made (ops may name it)."""
    from src.entities import store as es
    out: Dict[str, str] = {}
    for s in subjects:
        q = (s.get("item") or {}).get("q") or {}
        vals = {c["field"]: c["value"] for c in (planned.get("questions") or {}).get(s["qid"]) or []}
        if s.get("type") != "entity_question" or q.get("check") or vals.get("decision") != "create":
            continue
        name = str(vals.get("name") or q.get("name") or "")
        hits = es.find_by_name(owner, name)
        if len(hits) == 1:
            out[es.name_key(name)] = hits[0]["id"]
    return out


def _bare_subject(r: Dict[str, Any]) -> Dict[str, Any]:
    """An Adjust: no question fields (the question is settled); the earlier change list is the context."""
    from src.items.talk import Adapter

    class _Bare(Adapter):
        type = "answer"
        noun = "answered question"
    return {"kind": r["kind"], "qid": r["qid"], "type": "answer", "item_id": r["qid"], "ad": _Bare(),
            "item": {"title": r["title"] or r["question"], "fields": {}, "trusted": True}, "schema": [],
            "asked": [], "bare": True}


def _subject_item(s: Dict[str, Any]) -> Dict[str, Any]:
    if s["type"] == "entity_question":
        chk = (s["item"].get("q") or {}).get("check") or {}
        if chk.get("entity_id"):
            return {"type": "entity", "id": chk["entity_id"], "title": s["item"].get("title") or ""}
        return {"type": "entity_question", "id": s["qid"], "title": s["item"].get("title") or ""}
    return {"type": s["type"], "id": s["item_id"], "title": s["item"].get("title") or ""}


def _show(old: Any, new: Any) -> str:
    from src.items.talk import show
    return show(new) if old in (None, "", []) else f"{show(old)} -> {show(new)}"


def _item_round(owner: str, s: Dict[str, Any], said: str, got: Dict[str, Any]) -> None:
    """Item question: its own close path."""
    from src.items import questions as item_questions
    ex = {"answers": [{"q": "", "a": said[:KNOWLEDGE_ANSWER_CHARS]}], "changes": got["changed"], "questions": [],
          "id": uuid.uuid4().hex[:12]}
    with released("item", owner, [s["qid"]]):
        item_questions.on_round(owner, s["type"], s["item_id"], answered={item_questions.PREFIX + s["qid"]}, ex=ex)


async def _failed(rows: List[Dict[str, Any]], exc: Exception) -> None:
    from core.exceptions import StaleDecision
    from src.items.intake import IntakeError
    ids = [r["id"] for r in rows]
    kind = getattr(exc, "kind", "") if isinstance(exc, IntakeError) else "error"
    if isinstance(exc, StaleDecision):  # The question / its subject went: "gone", never "failed"
        kind = "gone"
    attempts = max(r["attempts"] for r in rows) + 1
    if kind == "model" and attempts <= len(KNOWLEDGE_ANSWER_RETRY_SECONDS):
        wait = KNOWLEDGE_ANSWER_RETRY_SECONDS[attempts - 1]
        await asyncio.to_thread(_save, ids, status="queued", attempts=attempts, next_at=time.time() + wait,
                                error=f"{exc}"[:300])
        _later_kick(wait)
        return
    word = {"gone": "The question went away before your answer was taken in.",
            "unreadable": "The model's reply could not be read."}.get(kind) or str(exc)[:300] or "Could not take it in."
    await asyncio.to_thread(_save, ids, status="failed", attempts=attempts, error=word)
    if kind == "gone":
        for aid in ids:
            try:
                await asyncio.to_thread(close, rows[0]["owner"], aid, "gone")
            except AnswerError:
                pass
        return
    _notice(rows[0]["owner"])


def _later_kick(wait: float) -> None:
    try:
        loop = asyncio.get_running_loop()
        loop.call_later(float(wait) + 0.5, kick)
    except RuntimeError:
        pass


# ── notices ───────────────────────────────────────────────────────────────

def _notice(owner: str) -> None:
    """Failed / needs-you answers: one notice per KNOWLEDGE_ANSWER_NOTIFY_SECONDS (counts collected)."""
    with _LOCK:
        entry = _NOTICE.setdefault(owner, {"n": 0, "armed": False})
        entry["n"] += 1
        if entry["armed"]:
            return
        entry["armed"] = True
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        with _LOCK:
            entry["armed"] = False
        return
    loop.call_later(KNOWLEDGE_ANSWER_NOTIFY_SECONDS, lambda: asyncio.ensure_future(_send(owner)))


async def _send(owner: str) -> None:
    with _LOCK:
        entry = _NOTICE.setdefault(owner, {"n": 0, "armed": False})
        n, entry["n"], entry["armed"] = entry["n"], 0, False
    if n <= 0:
        return
    try:
        from src.notify import notifications
        await notifications.notify(KNOWLEDGE_ANSWER_SOURCE, f"{n} answer{'s' if n != 1 else ''} need{'s' if n == 1 else ''} you",
                                   "Open Needs you > Answered.", owner=owner or None, ref=KNOWLEDGE_ANSWER_SOURCE)
    except Exception:
        logger.debug("answer notice not sent", exc_info=True)
