"""Item questions (knowledge.md "Item questions"). Outis asks about one memory or wiki page (conflicting /
unconfirmed / stale memories, ``{?claim?}`` markers, review-due pages); the answer runs that item's Tell /
Ask round (src/items/talk.py): the model reads it, changes go through the item's adapter as one undoable
job, a still-unclear answer gets a follow-up.

Found by the scan the nightly homework runs (src/items/homework.py; structured data only: markers, dates,
conflict flags, sources), stored ``held`` until the homework settles, phrases or drops them; ``scan`` without
``hold`` (tests, direct use) phrases trusted claim / review questions in one idle-slot read-only run
(src/agent/read_loop.py); yes / no kinds keep the server's words. One row per item + key; an answered / dismissed one is asked again only when the item changed;
a "Not sure" one never (``unsure``). Caps per source per day (``ITEM_QUESTIONS_PER_DAY``; lifting proposals, keys with
``ITEM_QUESTION_UNCAPPED_PREFIX``, are outside it) and in all.
Skills / tasks / automations get none: no trigger the adapters can act on (failing automations already sit in
Needs you; their fix is the prompt, which Tell / Ask does not edit).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
import time
import uuid
from typing import Any, Dict, Iterable, List, Optional

from core.exceptions import StaleDecision
from core.jsonutil import loads_or
from core.text_clip import clip, one_line
from src.constants import (
    ITEM_QUESTION_ASK_QUOTE_CHARS, ITEM_QUESTION_KEEP_DAYS, ITEM_QUESTION_KINDS,
    ITEM_QUESTION_NOTIFY_MIN_SECONDS, ITEM_QUESTION_PHRASE_TOKENS, ITEM_QUESTION_QUOTE_CHARS,
    ITEM_QUESTION_REVIEW_CLAIMS, ITEM_QUESTION_SCAN_PAGES, ITEM_QUESTION_SOURCES,
    ITEM_QUESTION_STALE_DAYS, ITEM_QUESTION_TEXT_CHARS, ITEM_QUESTION_TITLE_CHARS, ITEM_QUESTION_UNCAPPED_PREFIX,
    ITEM_QUESTIONS_MAX_PENDING,
    ITEM_QUESTIONS_PER_DAY, ITEM_TALK_ANSWER_CHARS, ITEM_TALK_OPTIONS_MAX,
    ITEM_QUESTION_YES_NO_KINDS, ITEM_READ_PHRASE_ROUNDS, ITEM_READ_PHRASE_TIMEOUT, ITEM_READ_PHRASE_TOOL_CALLS,
    ITEM_READ_TOOLS,
)

logger = logging.getLogger(__name__)

NOTIFY_SOURCE = "item_questions"
API = "/api/items/questions"
PURPOSE = "item_questions"
PREFIX = "iq-"
GROUP_PREFIX = "iqg-"
_LOCK = threading.RLock()

PHRASE_PROMPT = (
    "Outis checks items in the user's memory and wiki by asking short questions. For each numbered item write "
    "one short question the user can answer without opening anything (<= 200 characters, plain words, the "
    "item's language). Keep the draft's question type: a yes/no draft stays a yes/no question with the same "
    "number of options (reword them only). Keep every fact exactly as given; never add or guess facts. "
    "Read-only tools (wiki, notes, memory, entities) may check what the item refers to so the question is "
    "clear; never write. Return ONLY {\"questions\": [{\"n\", \"question\", \"options\"}]}."
)
UNSURE_KINDS = ITEM_QUESTION_YES_NO_KINDS + ("claim",)


NO_PROJECT = "None of these"


class ItemQuestionError(ValueError):
    """Refused (gone, answered, unreadable answer); ``status`` for routes."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ── helpers ───────────────────────────────────────────────────────────────

def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner(owner: Any) -> str:
    return str(owner or "")


def _hash(*parts: Any) -> str:
    raw = "\n".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _clip(text: Any, limit: int) -> str:
    """One line, hard cut (no marker)."""
    return clip(text, limit, ellipsis="", flat=True)


def _source_word(item_type: str, ctx: Dict[str, Any]) -> str:
    title = _clip(ctx.get("title"), ITEM_QUESTION_TITLE_CHARS)
    if item_type == "wiki":
        return f"Wiki page: {title}" if title else "Wiki page"
    if item_type == "project":
        return f"Chat: {title}" if title else "Chat"
    return "Memory"


def _link(row, ctx: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if row.item_type == "wiki":
        return {"kind": "vault_page", "path": row.item_id}
    if row.item_type == "project":
        return {"kind": "chat", "session_id": row.item_id}
    if row.kind in ("conflict", "fold"):
        return {"kind": "memory_conflicts"}
    return {"kind": "memory", "id": row.item_id}


def public(row) -> Dict[str, Any]:
    """Card form (entity question shape + ``api``, ``item``, ``followup``; homework's ``proposal`` / ``group`` /
    ``value``, QUESTIONS_QUALITY.md PAYLOAD)."""
    ctx = loads_or(row.context, {})
    fu = loads_or(row.followup, {}) or None
    extra = {k: ctx[k] for k in ("proposal", "group", "value") if ctx.get(k) is not None}
    return {"id": row.id, "status": row.status, "about": row.kind, "kind": "",
            "item": {"type": row.item_type, "id": row.item_id},
            "name": _clip(ctx.get("title"), ITEM_QUESTION_TITLE_CHARS), "question": (fu or {}).get("text") or row.question,
            "asked": row.question if fu else "", "followup": fu,
            "options": list((fu or {}).get("options") or []) if fu else loads_or(row.options, []),
            "quote": _clip(ctx.get("quote"), ITEM_QUESTION_QUOTE_CHARS), "source": _source_word(row.item_type, ctx),
            "link": _link(row, ctx), "count": 1, "trusted": bool(row.trusted),
            "created_at": row.asked_at, "updated_at": row.updated_at, "answer": row.answer or "",
            "result": loads_or(row.result, {}), "api": API, "unsure": row.kind in UNSURE_KINDS,
            "work_key": _work_key(row.item_type, row.item_id), **extra}


def _work_key(item_type: str, item_id: str) -> str:
    """Running record key of the answer's Tell / Ask round (src/items/talk.py work_key)."""
    from src.items import talk
    return talk.work_key(item_type, item_id)


# ── ask ───────────────────────────────────────────────────────────────────

def _today_count(db, owner: str, item_type: str, now: float) -> int:
    from core.database import ItemQuestion
    from src.constants import QUESTION_DROPPED, QUESTION_HELD
    return (db.query(ItemQuestion).filter(ItemQuestion.owner == owner, ItemQuestion.item_type == item_type,
                                          ItemQuestion.asked_at > now - 86400,
                                          ItemQuestion.status.notin_((QUESTION_HELD, QUESTION_DROPPED)),
                                          ~ItemQuestion.key.startswith(ITEM_QUESTION_UNCAPPED_PREFIX)).count())


def _prune(db, now: float) -> None:
    from core.database import ItemQuestion
    db.query(ItemQuestion).filter(ItemQuestion.status.notin_(("pending", "unsure", "held")),
                                  ItemQuestion.updated_at < now - ITEM_QUESTION_KEEP_DAYS * 86400
                                  ).delete(synchronize_session=False)


def _known(db, owner: str, c: Dict[str, Any]):
    """The row of ``c``'s item + key, or None."""
    from core.database import ItemQuestion
    return (db.query(ItemQuestion).filter(ItemQuestion.owner == owner, ItemQuestion.item_type == c["item_type"],
                                          ItemQuestion.item_id == c["item_id"], ItemQuestion.key == c["key"]).first())


def wanted(owner: Any, c: Dict[str, Any]) -> bool:
    """Not asked yet, or answered / dismissed about an older version of the item. "Not sure": never again."""
    db = _db()
    try:
        row = _known(db, _owner(owner), c)
        return row is None or (row.status not in ("pending", "unsure", "held")
                               and (row.item_hash or "") != (c.get("item_hash") or ""))
    finally:
        db.close()


def ask(owner: Any, c: Dict[str, Any], *, now: Optional[float] = None, hold: bool = False) -> Optional[Dict[str, Any]]:
    """Store candidate ``c`` {item_type, item_id, kind, key, question, options?, context?, item_hash?, trusted?}
    as a pending question; ``hold``: status ``held`` until the nightly homework (src/items/homework.py), outside
    the per-day cap (homework's budget applies). None = known (open, held, or settled on this version) or a cap
    is full."""
    from core.database import ItemQuestion
    owner = _owner(owner)
    now = time.time() if now is None else now
    if c.get("item_type") not in ITEM_QUESTION_SOURCES or c.get("kind") not in ITEM_QUESTION_KINDS \
            or not c.get("question"):
        return None
    with _LOCK:
        db = _db()
        try:
            row = _known(db, owner, c)
            if row is not None and (row.status in ("pending", "unsure", "held")
                                    or (row.item_hash or "") == (c.get("item_hash") or "")):
                return None
            from src.constants import QUESTION_HELD
            pending = db.query(ItemQuestion).filter(ItemQuestion.owner == owner,
                                                    ItemQuestion.status == "pending").count()
            cap = int(ITEM_QUESTIONS_PER_DAY.get(c["item_type"], 0))
            capped = not hold and not str(c.get("key") or "").startswith(ITEM_QUESTION_UNCAPPED_PREFIX)
            if capped and (pending >= ITEM_QUESTIONS_MAX_PENDING
                           or _today_count(db, owner, c["item_type"], now) >= cap):
                return None
            if row is None:
                _prune(db, now)
                row = ItemQuestion(id=uuid.uuid4().hex, owner=owner, item_type=c["item_type"],
                                   item_id=str(c["item_id"])[:500], kind=c["kind"], key=str(c["key"])[:500])
                db.add(row)
            row.status, row.question = QUESTION_HELD if hold else "pending", _clip(c["question"], ITEM_QUESTION_TEXT_CHARS)
            row.options = json.dumps([_clip(o, 60) for o in c.get("options") or [] if _clip(o, 60)]
                                     [:ITEM_TALK_OPTIONS_MAX], ensure_ascii=False)
            row.context = json.dumps(c.get("context") or {}, ensure_ascii=False)
            row.item_hash, row.trusted = c.get("item_hash") or "", bool(c.get("trusted", True))
            row.followup = row.answer = row.result = None
            row.asked_at = row.updated_at = now
            db.commit()
            return public(row)
        finally:
            db.close()


# ── read ──────────────────────────────────────────────────────────────────

def _rows(owner: str, *, item_type: Optional[str] = None, item_id: Optional[str] = None,
          ids: Optional[Iterable[str]] = None, status: Optional[str] = "pending"):
    from core.database import ItemQuestion
    db = _db()
    try:
        q = db.query(ItemQuestion).filter(ItemQuestion.owner == owner)
        if status:
            q = q.filter(ItemQuestion.status == status)
        if item_type:
            q = q.filter(ItemQuestion.item_type == item_type)
        if item_id is not None:
            q = q.filter(ItemQuestion.item_id == str(item_id))
        if ids is not None:
            q = q.filter(ItemQuestion.id.in_(list(ids)))
        return q.order_by(ItemQuestion.asked_at.desc()).all()
    finally:
        db.close()


def item_info(owner: Any, rows) -> Dict[str, List[Dict[str, Any]]]:
    """Row id -> ``info``: what the card asks about, shown under it (memory: text, kind, writer, date, trust;
    conflict: both memories; fold: the memory and the page section; wiki: page title and quote)."""
    from src.constants import ITEM_INFO_TEXT_CHARS
    out: Dict[str, List[Dict[str, Any]]] = {}
    mems = [r for r in rows if r.item_type == "memory"]
    by_id: Dict[str, Dict[str, Any]] = {}
    if mems:
        mm = _memory_manager()
        try:
            by_id = {m.get("id"): m for m in (mm.load(owner=_owner(owner) or None) if mm is not None else [])
                     if isinstance(m, dict)}
        except Exception:
            logger.debug("question item info not read", exc_info=True)
    from src.memory import conflict_cards
    for r in rows:
        ctx = loads_or(r.context, {})
        if r.item_type == "memory":
            m = by_id.get(r.item_id)
            info = [conflict_cards.side(m, "First memory" if r.kind == "conflict" else "Memory")] if m else []
            other = by_id.get((ctx.get("other") or {}).get("id")) if r.kind == "conflict" else None
            if other:
                info.append(conflict_cards.side(other, "Second memory"))
            if r.kind == "fold" and isinstance(ctx.get("fold"), dict):
                info.append(conflict_cards.page_side(ctx["fold"], owner))
        elif r.item_type == "project":
            info = []
        else:
            info = [{"type": "wiki", "id": r.item_id, "label": "Wiki page", "title": _clip(ctx.get("title"), 120),
                     "path": r.item_id, "text": _clip(ctx.get("quote"), ITEM_INFO_TEXT_CHARS),
                     "trusted": bool(r.trusted)}]
        for i in info:
            i["text"] = str(i.get("text") or "")[:ITEM_INFO_TEXT_CHARS]
        out[r.id] = info
    return out


def pending(owner: Any, *, shown: bool = False) -> List[Dict[str, Any]]:
    """Pending cards (``shown``: not those of items in the Trash); ``later_until`` = when a Decide later (core/snooze.py) ends, else None."""
    from core import snooze
    rows = _rows(_owner(owner))
    if shown:
        gone = _gone_items(_owner(owner), rows)
        rows = [r for r in rows if r.id not in gone]
    info = item_info(owner, rows)
    out = [{**public(r), "info": info.get(r.id) or []} for r in rows]
    try:
        until = snooze.until_of(_owner(owner), NOTIFY_SOURCE)
    except Exception:
        until = {}
    for q in out:
        q["later_until"] = until.get(PREFIX + q["id"])
    return out


def open_for(owner: Any, item_type: str, item_id: str, thread_open: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Pending rows of one item as Tell / Ask open questions (``iq-<id>``); a row whose follow-up is open in the
    thread is shown by that follow-up."""
    if item_type not in ITEM_QUESTION_SOURCES:
        return []
    try:
        rows = _rows(_owner(owner), item_type=item_type, item_id=item_id)
    except Exception:
        logger.debug("item questions not read", exc_info=True)
        return []
    shown = set(thread_open)
    out = []
    for r in reversed(rows):
        fu = loads_or(r.followup, {})
        if fu.get("id") and fu["id"] in shown:
            continue
        out.append({"id": PREFIX + r.id, "text": r.question, "options": loads_or(r.options, []),
                    "unsure": r.kind in UNSURE_KINDS})
    return out


def asked_contexts(owner: Any, item_type: str, item_id: str, answered: Iterable[str]) -> List[Dict[str, Any]]:
    """Rows answered in this round (``iq-`` ids, or a follow-up id) -> [{row, kind, question, ...context}]."""
    answered = set(answered)
    if not answered or item_type not in ITEM_QUESTION_SOURCES:
        return []
    out = []
    for r in _rows(_owner(owner), item_type=item_type, item_id=item_id):
        fu = loads_or(r.followup, {})
        if PREFIX + r.id in answered or (fu.get("id") and fu["id"] in answered):
            out.append({**loads_or(r.context, {}), "row": r.id, "kind": r.kind, "question": r.question})
    return out


def _gone_items(owner: str, rows) -> set:
    """Ids of pending rows whose memory (either side of a conflict) or wiki page is in the Trash or gone (as
    ``_subject_live``, content not compared); hidden, not closed, so Undo brings them back. Unsure = live."""
    gone: set = set()

    def mem_ids(r):
        ids = [r.item_id]
        if r.kind == "conflict":
            other = (loads_or(r.context, {}).get("other") or {}).get("id")
            if other:
                ids.append(str(other))
        return ids

    mems = [r for r in rows if r.item_type == "memory"]
    mm = _memory_manager() if mems else None
    if mm is not None:
        try:
            live = {m.get("id") for m in mm.load(owner=owner or None) if isinstance(m, dict)}
            gone |= {r.id for r in mems if any(i not in live for i in mem_ids(r))}
        except Exception:
            logger.debug("memory question subjects not checked", exc_info=True)
    pages = {r.item_id for r in rows if r.item_type == "wiki"}
    if pages:
        try:
            from src.vault import store as vs
            root = vs.owner_root(owner or None)
            missing = {p for p in pages if not vs.confine(root, p).is_file()}
            gone |= {r.id for r in rows if r.item_type == "wiki" and r.item_id in missing}
        except Exception:
            logger.debug("wiki question subjects not checked", exc_info=True)
    return gone


def needs_you_items(owner: Any):
    """Needs you ``item_questions``: every pending card (Decide later is Needs you's); homework's cards on one
    subject (``group``) are one row. Cards whose memory or page is in the Trash are left out. The scan runs in
    the nightly homework (src/items/homework.py), never from here."""
    rows = pending(owner, shown=True)
    if any(q["item"]["type"] == "wiki" for q in rows):
        reviewing = _in_review(owner)
        rows = [q for q in rows if not (q["item"]["type"] == "wiki" and q["item"]["id"] in reviewing)]
    total = len(rows)
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for q in rows:
        gid = str((q.get("group") or {}).get("id") or "")
        if gid:
            groups.setdefault(gid, []).append(q)
    grouped = {gid: qs for gid, qs in groups.items() if len(qs) > 1}
    items = [{"id": PREFIX + q["id"], "title": q["question"], "at": q["updated_at"],
              "detail": " · ".join(x for x in (q["name"], q["source"]) if x),
              "link": q["link"], "question": q}
             for q in rows if str((q.get("group") or {}).get("id") or "") not in grouped]
    for gid, qs in grouped.items():
        title = (qs[0].get("group") or {}).get("title") or qs[0]["name"]
        items.append({"id": f"{GROUP_PREFIX}{gid}", "title": f"{title}: {len(qs)} things to check",
                      "detail": (qs[0].get("group") or {}).get("detail") or "Outis checked your notes first", "weight": len(qs),
                      "at": max(q["updated_at"] for q in qs), "snap": {"title": title, "count": len(qs)},
                      "link": qs[0]["link"], "questions": qs})
    items.sort(key=lambda i: i["at"] or 0, reverse=True)
    return total, items


# ── settle ────────────────────────────────────────────────────────────────

def _settle(owner: str) -> None:
    try:
        from src.notify import notifications
        notifications.settle(owner or None, NOTIFY_SOURCE)
    except Exception:
        logger.debug("item question notice not settled", exc_info=True)


def _get(db, owner: str, qid: str):
    """The pending row; gone or settled = StaleDecision (the card closes itself)."""
    from core.database import ItemQuestion
    row = db.query(ItemQuestion).filter(ItemQuestion.id == str(qid or ""), ItemQuestion.owner == owner).first()
    if row is None or row.status != "pending":
        raise StaleDecision(ref=f"{NOTIFY_SOURCE}:{PREFIX}{qid}")
    return row


def _subject_live(owner: str, row) -> bool:
    """The item the card asks about is still there as asked (memory text, page claim); unsure = live."""
    try:
        if row.item_type == "memory":
            mm = _memory_manager()
            if mm is None:
                return True
            by_id = {m.get("id"): m for m in mm.load(owner=owner or None) if isinstance(m, dict)}
            m = by_id.get(row.item_id)
            if m is None:
                return False
            if row.kind == "conflict":
                other = (loads_or(row.context, {}).get("other") or {}).get("id")
                return not other or other in by_id
            if row.kind == "fold":
                from src.organise.fold import CONFLICT_KEY as FOLD_KEY
                return isinstance(m.get(FOLD_KEY), dict)
            text = _clip(m.get("text"), ITEM_QUESTION_QUOTE_CHARS)
            if row.kind == "unconfirmed" and row.item_hash:
                return _hash(text) == row.item_hash
            if row.kind == "stale" and row.item_hash:
                return _hash(text, int(float(m.get("timestamp") or 0))) == row.item_hash
            return True
        if row.item_type == "wiki":
            from src.vault import knowledge as vault_knowledge, store as vs, unconfirmed
            if not vs.confine(vs.owner_root(owner or None), row.item_id).is_file():
                return False
            _text, _fm, body = vault_knowledge._read_text(owner or None, row.item_id)
            if row.kind == "claim" and row.item_hash:
                return any(_hash(_clip(m["claim"], ITEM_QUESTION_QUOTE_CHARS)) == row.item_hash
                           for m in unconfirmed.find(body))
    except Exception:
        logger.debug("item question subject not checked", exc_info=True)
    return True


def _close_stale(owner: str, qid: str) -> None:
    from core.database import ItemQuestion
    from src.constants import DECISION_STALE_TEXT, ENTITY_QUESTION_STALE
    db = _db()
    try:
        row = db.query(ItemQuestion).filter(ItemQuestion.id == str(qid or ""), ItemQuestion.owner == owner,
                                            ItemQuestion.status == "pending").first()
        if row is not None:
            row.status, row.answer, row.updated_at = ENTITY_QUESTION_STALE, DECISION_STALE_TEXT.lower(), time.time()
            db.commit()
    finally:
        db.close()


def skip(owner: Any, qid: str) -> Dict[str, Any]:
    """Dismissed: not asked again while the item stays as it is."""
    owner = _owner(owner)
    with _LOCK:
        db = _db()
        try:
            row = _get(db, owner, qid)
            row.status, row.answer, row.updated_at = "dismissed", "skip", time.time()
            db.commit()
            out = public(row)
        finally:
            db.close()
    _settle(owner)
    return {**out, "can_undo": True}


def unskip(owner: Any, qid: str) -> Dict[str, Any]:
    """Undo of ``skip``: the question is open again."""
    from core.database import ItemQuestion
    owner = _owner(owner)
    with _LOCK:
        db = _db()
        try:
            row = db.query(ItemQuestion).filter(ItemQuestion.id == str(qid or ""), ItemQuestion.owner == owner,
                                                ItemQuestion.status == "dismissed", ItemQuestion.answer == "skip").first()
            if row is None:
                raise ItemQuestionError("Nothing to undo.", 404)
            row.status, row.answer, row.updated_at = "pending", None, time.time()
            db.commit()
            out = public(row)
        finally:
            db.close()
    _settle(owner)
    return out


def unsure(owner: Any, qid: str) -> Dict[str, Any]:
    """"Not sure": not asked again about this item + key, whatever changes; the item stays as it is (unconfirmed).
    No model call."""
    owner = _owner(owner)
    with _LOCK:
        db = _db()
        try:
            row = _get(db, owner, qid)
            if row.kind not in UNSURE_KINDS:
                raise ItemQuestionError("Not sure is for yes / no questions; use Skip.")
            row.status, row.answer, row.updated_at, row.followup = "unsure", "unsure", time.time(), None
            db.commit()
            out = public(row)
        finally:
            db.close()
    _settle(owner)
    return out


def _clear_unsure(db, owner: str, item_type: str, item_ids: Iterable[str]) -> int:
    """Unsure rows of settled / removed items go."""
    from core.database import ItemQuestion
    ids = [str(i) for i in item_ids]
    if not ids:
        return 0
    return (db.query(ItemQuestion).filter(ItemQuestion.owner == owner, ItemQuestion.item_type == item_type,
                                          ItemQuestion.item_id.in_(ids), ItemQuestion.status == "unsure")
            .delete(synchronize_session=False))


def _drop_gone_unsure(owner: Any, item_type: str, live: set) -> None:
    """Unsure rows whose item is gone."""
    from core.database import ItemQuestion
    owner = _owner(owner)
    try:
        with _LOCK:
            db = _db()
            try:
                ids = [r[0] for r in db.query(ItemQuestion.item_id).filter(
                    ItemQuestion.owner == owner, ItemQuestion.item_type == item_type,
                    ItemQuestion.status == "unsure").all() if r[0] not in live]
                if ids and _clear_unsure(db, owner, item_type, ids):
                    db.commit()
            finally:
                db.close()
    except Exception:
        logger.debug("unsure rows not tidied", exc_info=True)


def close_trim_cards(owner: Any) -> int:
    """Pending "Merge / shorten / move this line?" cards close: Tidy does that itself now."""
    rows = [r for r in _rows(_owner(owner), item_type="wiki") if r.kind == "proposal" and "trim" in loads_or(r.context, {})]
    for r in rows:
        _close_stale(_owner(owner), r.id)
    return len(rows)


def on_round(owner: Any, item_type: str, item_id: str, *, answered: Iterable[str] = (),
             skipped: Iterable[str] = (), ex: Optional[Dict[str, Any]] = None,
             unsure: Iterable[str] = ()) -> List[str]:
    """After a Tell / Ask round: ``skipped`` (``iq-`` ids) dismissed, ``unsure`` ones marked "Not sure"; rows
    answered (``iq-`` id or their follow-up id in ``answered``) close, or keep the round's first new question
    as their follow-up when it changed nothing and asked back. An unread reply (``ex.unread``) leaves them
    open. A round that confirmed or settled the item clears its "Not sure" rows. -> closed row ids."""
    owner = _owner(owner)
    answered, skipped, unsure = set(answered), set(skipped), set(unsure)
    settled_item = any(c.get("field") in ("confirmed", "reviewed", "conflict", "claims", "fold")
                       for c in (ex or {}).get("changes") or [])
    if item_type not in ITEM_QUESTION_SOURCES or not (answered or skipped or unsure or settled_item):
        return []
    closed: List[str] = []
    now = time.time()
    with _LOCK:
        db = _db()
        try:
            from core.database import ItemQuestion
            rows = (db.query(ItemQuestion).filter(ItemQuestion.owner == owner, ItemQuestion.item_type == item_type,
                                                  ItemQuestion.item_id == str(item_id),
                                                  ItemQuestion.status == "pending").all())
            if settled_item:
                _clear_unsure(db, owner, item_type, [item_id])
            for r in rows:
                fu = loads_or(r.followup, {})
                if PREFIX + r.id in unsure and r.kind in UNSURE_KINDS:
                    r.status, r.answer, r.updated_at, r.followup = "unsure", "unsure", now, None
                    closed.append(r.id)
                    continue
                if PREFIX + r.id in skipped:
                    r.status, r.answer, r.updated_at = "dismissed", "skip", now
                    closed.append(r.id)
                    continue
                if not (PREFIX + r.id in answered or (fu.get("id") and fu["id"] in answered)):
                    continue
                if ex is None or ex.get("unread") or ex.get("error"):
                    continue
                said = "; ".join(a.get("a", "") for a in ex.get("answers") or [])[:ITEM_TALK_ANSWER_CHARS]
                if ex.get("questions") and not ex.get("changes"):
                    q = ex["questions"][0]
                    r.followup = json.dumps({"id": q["id"], "text": q["text"], "options": q.get("options") or []},
                                            ensure_ascii=False)
                    r.answer, r.updated_at = said, now
                    continue
                r.status, r.answer, r.updated_at, r.followup = "answered", said, now, None
                r.result = json.dumps({"exchange": ex.get("id"), "changes": [
                    {"field": c.get("field"), "label": c.get("label")} for c in ex.get("changes") or []]},
                    ensure_ascii=False)
                closed.append(r.id)
            db.commit()
        finally:
            db.close()
    if closed:
        _settle(owner)
    return closed


def reopen(owner: Any, row_ids: Iterable[str]) -> int:
    """Undo of the answering round: the question is open again."""
    ids = [str(i) for i in row_ids or []]
    if not ids:
        return 0
    with _LOCK:
        db = _db()
        try:
            from core.database import ItemQuestion
            rows = db.query(ItemQuestion).filter(ItemQuestion.owner == _owner(owner), ItemQuestion.id.in_(ids),
                                                 ItemQuestion.status == "answered").all()
            for r in rows:
                r.status, r.result, r.followup, r.updated_at = "pending", None, None, time.time()
            db.commit()
            return len(rows)
        finally:
            db.close()


# ── answer ────────────────────────────────────────────────────────────────

async def answer(owner: Any, qid: str, *, option: Optional[str] = None, text: Optional[str] = None,
                 call=None) -> Dict[str, Any]:
    """One Tell / Ask round on the question's item with this answer. -> {question, exchange, questions,
    run_id, undo?}. A reply the model could not read keeps the question (422)."""
    from src.items import talk
    owner = _owner(owner)
    option, text = _clip(option, 200), _clip(text, ITEM_TALK_ANSWER_CHARS)
    if not option and not text:
        raise ItemQuestionError("Pick an option or write an answer.")
    said = f"{option}. {text}" if option and text else (text or option)
    db = _db()
    try:
        row = _get(db, owner, qid)
        item_type, item_id, fu = row.item_type, row.item_id, loads_or(row.followup, {})
        live = await asyncio.to_thread(_subject_live, owner, row)
    finally:
        db.close()
    if not live:
        _close_stale(owner, qid)
        raise StaleDecision(ref=f"{NOTIFY_SOURCE}:{PREFIX}{qid}")
    thread = await asyncio.to_thread(talk.load_thread, owner, item_type, item_id)
    open_ids = {q.get("id") for q in talk.pending_questions(thread)}
    target = fu["id"] if fu.get("id") in open_ids else PREFIX + qid
    try:
        out = await talk.talk(owner, item_type, item_id, answers=[{"id": target, "text": said}], call=call)
    except talk.TalkError as exc:
        raise ItemQuestionError(str(exc), exc.status) from None
    ex = out.get("exchange") or {}
    db = _db()
    try:
        from core.database import ItemQuestion
        row = db.query(ItemQuestion).filter(ItemQuestion.id == qid).first()
        fresh = {**public(row), "info": item_info(owner, [row]).get(row.id) or []}
    finally:
        db.close()
    if fresh["status"] == "pending" and not fresh["followup"]:
        raise ItemQuestionError(ex.get("error") or ex.get("note") or "The answer was not understood; say it again.",
                                422)
    res = {"question": fresh, "exchange": ex, "questions": out.get("questions") or [], "run_id": ex.get("run"),
           "note": ex.get("note") or ""}
    if ex.get("can_undo"):
        res["undo"] = {"type": item_type, "id": item_id, "exchange": ex["id"]}
    return res


# ── scan ──────────────────────────────────────────────────────────────────

def _memory_manager():
    try:
        from src.items import adapters
        mm = adapters._MANAGERS.get("memory")
        if mm is not None:
            return mm
    except Exception:
        pass
    try:
        from src.organise.harvest import _memory_manager as mm_of
        return mm_of()[0]
    except Exception:
        return None


def _memory_candidate(m: Dict[str, Any], kind: str, key: str, question: str, options: List[str],
                      ctx: Dict[str, Any], item_hash: str) -> Dict[str, Any]:
    from src.memory.context import memory_is_untrusted
    return {"item_type": "memory", "item_id": m["id"], "kind": kind, "key": key, "question": question,
            "options": options, "item_hash": item_hash, "trusted": not memory_is_untrusted(m),
            "context": {"title": _clip(m.get("text"), ITEM_QUESTION_TITLE_CHARS),
                        "quote": _clip(m.get("text"), ITEM_QUESTION_QUOTE_CHARS),
                        "session": str(m.get("session_id") or ""), "subject": str(m.get("subject") or ""), **ctx}}


def conflict_candidate(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Question about memory ``a`` (the one flagged) disagreeing with ``b``."""
    from src.memory.context import memory_is_untrusted
    other = _clip(b.get("text"), ITEM_QUESTION_QUOTE_CHARS)
    c = _memory_candidate(
        a, "conflict", f"conflict:{b['id']}",
        f"These two memories disagree: “{_clip(a.get('text'), 100)}” and “{_clip(other, 100)}”. Which is right?",
        ["The first", "The second", "Both are true", "Merge into one"],
        {"other": {"id": b["id"], "text": other}, "why": "two memories contradict each other"},
        _hash(a.get("text"), other))
    c["trusted"] = c["trusted"] and not memory_is_untrusted(b)
    return c


def fold_candidate(m: Dict[str, Any], f: Dict[str, Any]) -> Dict[str, Any]:
    """Question about memory ``m`` contradicting the page section of fold conflict ``f``."""
    page = str(f.get("path") or "")
    name = page.rsplit("/", 1)[-1].removesuffix(".md") + (f" # {f['heading']}" if f.get("heading") else "")
    section = _clip(f.get("section"), ITEM_QUESTION_QUOTE_CHARS)
    why = (f"the memory contradicts the wiki page {name}" + (f" ({f['why']})" if f.get("why") else "")
           + (f"; the page section says: {section}" if section else ""))
    return _memory_candidate(
        m, "fold", f"fold:{page}",
        f"This memory disagrees with the page “{_clip(name, 80)}”: “{_clip(m.get('text'), 100)}”. Which is right?",
        ["The page", "The memory"],
        {"fold": {"id": m["id"], "path": page, "heading": f.get("heading") or "", "section": section},
         "why": why}, _hash(m.get("text"), page, section))


def project_candidate(owner: Any, session_id: str, title: str, pids: List[str], entry: Dict[str, Any], *,
                      trusted: bool) -> Dict[str, Any]:
    """Whose Log does this line from an ordinary chat go in (src/organise/harvest.py)? ``item_id`` = the chat."""
    from src.projects import store as projects
    names = {projects.get(owner, p, detail=False)["name"]: p for p in pids}
    return {"item_type": "project", "item_id": session_id, "kind": "project_log", "key": f"project_log:{_hash(entry['text'])}",
            "question": "Which project is this about?", "options": [_clip(n, 60) for n in names] + [NO_PROJECT],
            "context": {"title": title, "quote": entry["text"], "entry": entry,
                        "projects": {_clip(n, 60): p for n, p in names.items()}},
            "item_hash": _hash(entry["text"]), "trusted": trusted}


def _project_named(projects: Any, owner: Any, said: str) -> str:
    hits = projects.named(owner, said)
    if projects.valid_id(said) or len(hits) == 1:
        return said if projects.valid_id(said) else hits[0]["id"]
    raise ItemQuestionError(f"{'Several projects are' if hits else 'No project is'} called \"{said}\". "
                            "Pick one of the answers, or type a project's exact name.")


def answer_project(owner: Any, qid: str, said: str) -> Dict[str, Any]:
    """Applied at once, no model: an option, or a project's exact name -> {question, label, undo steps}."""
    from src.projects import record, spot, store as projects
    from src.vault import trust as vault_trust
    owner = _owner(owner)
    with _LOCK:
        db = _db()
        try:
            row = _get(db, owner, qid)
            ctx = loads_or(row.context, {})
            entry, undo, label = ctx.get("entry") or {}, [], "Not logged"
            if said.casefold() != NO_PROJECT.casefold():
                known = {k.casefold(): v for k, v in (ctx.get("projects") or {}).items()}
                try:
                    pid = known.get(said.casefold()) or _project_named(projects, owner, said)
                    out = record.note(owner, pid, entry.get("text"), kind=entry.get("kind"), on=entry.get("on"),
                                      session_id=row.item_id, mark=bool(entry.get("mark")),
                                      trust=vault_trust.AGENT if row.trusted else vault_trust.AGENT_TAINTED)
                    label = f"{projects.get(owner, pid, detail=False)['name']}: logged"
                except projects.ProjectError as exc:
                    gone = exc.status == 404
                    raise ItemQuestionError("That project is gone. Pick another one, or type a project's exact name." if gone
                                            else str(exc), exc.status)
                except spot.SpotError as exc:
                    raise ItemQuestionError(str(exc), exc.status)
                undo = [{"op": "project_note", "args": out["undo"]}]
            row.status, row.answer, row.updated_at = "answered", said, time.time()
            db.commit()
            shown = public(row)
        finally:
            db.close()
    _settle(owner)
    return {"question": shown, "label": label, "undo": undo}


def ensure(owner: Any, c: Dict[str, Any]) -> Dict[str, Any]:
    """The pending question of candidate ``c`` the user opened (Memory window), made now when the scan has not
    asked it: no daily or pending cap."""
    from core.database import ItemQuestion
    owner = _owner(owner)
    now = time.time()
    with _LOCK:
        db = _db()
        try:
            row = _known(db, owner, c)
            if row is not None and row.status == "pending":
                return public(row)
            if row is None:
                row = ItemQuestion(id=uuid.uuid4().hex, owner=owner, item_type=c["item_type"],
                                   item_id=str(c["item_id"])[:500], kind=c["kind"], key=str(c["key"])[:500])
                db.add(row)
            row.status, row.question = "pending", _clip(c["question"], ITEM_QUESTION_TEXT_CHARS)
            row.options = json.dumps(list(c.get("options") or [])[:ITEM_TALK_OPTIONS_MAX], ensure_ascii=False)
            row.context = json.dumps(c.get("context") or {}, ensure_ascii=False)
            row.item_hash, row.trusted = c.get("item_hash") or "", bool(c.get("trusted", True))
            row.followup = row.answer = row.result = None
            row.asked_at = row.updated_at = now
            db.commit()
            return public(row)
        finally:
            db.close()


def memory_candidates(owner: Any, now: float, manager=None) -> List[Dict[str, Any]]:
    """Conflicting pairs, outside / extractor-written memories, memories not written for STALE_DAYS."""
    from src.memory import dedupe
    from src.memory.context import AUTO_SOURCES, USER_ONLY_SOURCES, memory_is_untrusted
    mm = manager or _memory_manager()
    if mm is None:
        return []
    entries = [m for m in mm.load(owner=owner or None) if isinstance(m, dict) and m.get("id")]
    _drop_gone_unsure(owner, "memory", {m["id"] for m in entries})
    out: List[Dict[str, Any]] = []

    def cand(*a):
        out.append(_memory_candidate(*a))
    by_id = {m["id"]: m for m in entries}
    for pair in dedupe.conflicts(entries, owner or None):
        a, b = by_id.get(pair["a"]["id"]), by_id.get(pair["b"]["id"])
        if a is None or b is None:
            continue
        out.append(conflict_candidate(a, b))
    cutoff = now - ITEM_QUESTION_STALE_DAYS * 86400
    for m in entries:
        text = _clip(m.get("text"), ITEM_QUESTION_QUOTE_CHARS)
        if not text:
            continue
        source = str(m.get("source") or "").strip().lower()
        checked = float((m.get("checked") or {}).get("at") or 0) if isinstance(m.get("checked"), dict) else 0.0
        if checked > cutoff:
            continue
        if source not in USER_ONLY_SOURCES and (memory_is_untrusted(m) or source in AUTO_SOURCES):
            why = "it came from outside content" if memory_is_untrusted(m) else "the chat extractor wrote it"
            cand(m, "unconfirmed", "unconfirmed", f"Is this right: “{_clip(text, ITEM_QUESTION_ASK_QUOTE_CHARS)}”?",
                 ["Yes", "No"], {"why": why}, _hash(text))
            continue
        ts = float(m.get("timestamp") or 0)
        if ts and ts < cutoff:
            cand(m, "stale", "stale", f"Is this still true: “{_clip(text, ITEM_QUESTION_ASK_QUOTE_CHARS)}”?", ["Yes", "No"],
                 {"why": f"not written or confirmed since {time.strftime('%Y-%m-%d', time.gmtime(ts))}"},
                 _hash(text, int(ts)))
    return out


def _line_of(body: str, mark: Dict[str, Any]) -> str:
    lines = body.splitlines()
    i = max(0, int(mark.get("line") or 1) - 1)
    return _clip(lines[i] if i < len(lines) else "", ITEM_QUESTION_QUOTE_CHARS)


def wiki_candidates(owner: Any, now: float) -> List[Dict[str, Any]]:
    """Each ``{?claim?}`` marker; each review-due page (its open claims listed). App-kept folders skipped."""
    from core.database import VaultPage
    from src.vault import knowledge as vault_knowledge, stale, store as vs, trust as vault_trust, unconfirmed
    from src.vault.page_review import _internal_top
    if not vs.enabled():
        return []
    kept = _internal_top()
    sess = vs._default_session()
    try:
        marked = [(p.path, p.title or "") for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner,
                                                                       owner or None)
                  .filter(VaultPage.unconfirmed > 0).order_by(VaultPage.unconfirmed.desc())
                  .limit(ITEM_QUESTION_SCAN_PAGES).all()]
    finally:
        sess.close()
    out: List[Dict[str, Any]] = []

    def body_of(path):
        _text, fm_text, body = vault_knowledge._read_text(owner or None, path)
        return vs.parse_frontmatter(fm_text), body

    def trusted(path):
        try:
            return vault_trust.is_trusted(vault_trust.level_of_path(owner or None, path))
        except Exception:
            return False
    for path, title in marked:
        if path.split("/", 1)[0] in kept:
            continue
        try:
            fm, body = body_of(path)
        except Exception:
            continue
        name = str(fm.get("title") or title or path.rsplit("/", 1)[-1].removesuffix(".md"))
        ok = trusted(path)
        for mark in unconfirmed.find(body):
            claim = _clip(mark["claim"], ITEM_QUESTION_QUOTE_CHARS)
            out.append({"item_type": "wiki", "item_id": path, "kind": "claim",
                        "key": f"claim:{one_line(claim).casefold()[:ITEM_QUESTION_QUOTE_CHARS]}",
                        "question": f"Is this right: “{_clip(claim, ITEM_QUESTION_ASK_QUOTE_CHARS)}”?", "options": ["Yes", "No"],
                        "item_hash": _hash(claim), "trusted": ok,
                        "context": {"title": name, "quote": _line_of(body, mark), "claim": claim,
                                    "why": "an unconfirmed claim on the page"}})
    for page in stale.stale_pages(owner or None, now):
        path = page["path"]
        if path.split("/", 1)[0] in kept:
            continue
        try:
            fm, body = body_of(path)
        except Exception:
            continue
        name = str(fm.get("title") or page.get("title") or path)
        claims = [_clip(c, 120) for c in unconfirmed.claims(body)][:ITEM_QUESTION_REVIEW_CLAIMS]
        q = f"Is “{_clip(name, ITEM_QUESTION_TITLE_CHARS)}” still right?"
        if claims:
            q += " Open claims: " + "; ".join(claims)
        out.append({"item_type": "wiki", "item_id": path, "kind": "review", "key": f"review:{page['since']}",
                    "question": q, "options": ["Yes, still right", "Needs changes"],
                    "item_hash": stale.body_hash(body), "trusted": not page.get("outside") and trusted(path),
                    "context": {"title": name, "quote": _clip(body, ITEM_QUESTION_QUOTE_CHARS), "claims": claims,
                                "why": f"review due since {page['since']}"}})
    return out


def _in_review(owner: Any) -> set:
    """Pages of slices under review: their walk asks about them (src/projects/review_slice.py)."""
    try:
        from src.projects import review_slice
        return review_slice.active_paths(owner)
    except Exception:
        logger.debug("review slices not read", exc_info=True)
        return set()


def pick(owner: Any, cands: List[Dict[str, Any]], now: float) -> List[Dict[str, Any]]:
    """Wanted candidates within the per-day and pending caps; kind order of ITEM_QUESTION_KINDS per source.
    Pages in a slice under review are skipped (the walk asks about them)."""
    from core.database import ItemQuestion
    reviewing = _in_review(owner) if any(c.get("item_type") == "wiki" for c in cands) else set()
    cands = [c for c in cands if not (c.get("item_type") == "wiki" and c.get("item_id") in reviewing)]
    owner = _owner(owner)
    db = _db()
    try:
        room = ITEM_QUESTIONS_MAX_PENDING - db.query(ItemQuestion).filter(
            ItemQuestion.owner == owner, ItemQuestion.status == "pending").count()
        left = {t: int(ITEM_QUESTIONS_PER_DAY.get(t, 0)) - _today_count(db, owner, t, now)
                for t in ITEM_QUESTION_SOURCES}
    finally:
        db.close()
    order = {k: i for i, k in enumerate(ITEM_QUESTION_KINDS)}
    out, seen = [], set()
    for c in sorted(cands, key=lambda c: order.get(c["kind"], 99)):
        if room <= 0:
            break
        key = (c["item_type"], c["item_id"], c["key"])
        if key in seen or left.get(c["item_type"], 0) <= 0 or not wanted(owner, c):
            continue
        seen.add(key)
        left[c["item_type"]] -= 1
        room -= 1
        out.append(c)
    return out


def _phrase_call(owner):
    from src.models.side_call import role_call
    return role_call("utility", owner, background=True, timeout=180)


def phrased_options(c: Dict[str, Any], q: Dict[str, Any]) -> Optional[List[str]]:
    """Options of a phrased question, or None = reject it (the template stays). A candidate with options
    keeps their number: dropped or extra options turn a yes / no question into an open one."""
    raw = q.get("options")
    opts = [_clip(o, 60) for o in raw if isinstance(o, str) and _clip(o, 60)] if isinstance(raw, list) else []
    offered = list(c.get("options") or [])
    if offered and len(opts) != len(offered):
        return None
    return opts[:3]


async def phrase(owner: Any, cands: List[Dict[str, Any]], call=None, reader=None) -> int:
    """One background idle-slot read-only run rewords trusted ``claim`` / ``review`` candidates; templates stay
    on any failure. Yes / no kinds (ITEM_QUESTION_YES_NO_KINDS) keep the server's words and options. Untrusted
    items keep their template, and so does every candidate when the run read outside content (fail closed).
    ``call`` = one plain call instead of the run (tests); ``reader`` = the run (src/agent/read_loop.py)."""
    from src.models import llm_core, time_ledger
    from src.organise.cards import parse_json
    mine = [(i, c) for i, c in enumerate(cands)
            if c.get("trusted", True) and c.get("kind") not in ITEM_QUESTION_YES_NO_KINDS]
    if not mine:
        return 0
    items = [{"n": n + 1, "kind": c["kind"], "draft": c["question"], "options": list(c.get("options") or []),
              "context": {k: v for k, v in (c.get("context") or {}).items() if k in ("title", "quote", "why")}}
             for n, (_i, c) in enumerate(mine)]
    msgs = [{"role": "system", "content": PHRASE_PROMPT},
            {"role": "user", "content": json.dumps(items, ensure_ascii=False) + "\nReturn the JSON object now."}]
    try:
        with time_ledger.purpose(PURPOSE), llm_core.idle_slot_only():
            if call is not None:
                raw = await call(msgs, ITEM_QUESTION_PHRASE_TOKENS)
            else:
                from src.agent import read_loop
                out = await (reader or read_loop.run_read_only)(
                    owner, msgs, tools=ITEM_READ_TOOLS, workspace=None, role="utility",
                    max_rounds=ITEM_READ_PHRASE_ROUNDS, max_tool_calls=ITEM_READ_PHRASE_TOOL_CALLS,
                    timeout=ITEM_READ_PHRASE_TIMEOUT, untrusted=False, model_wait="slots", background=True,
                    max_tokens=ITEM_QUESTION_PHRASE_TOKENS)
                if (out or {}).get("untrusted"):
                    logger.info("item questions: phrasing read outside content; templates kept")
                    return 0
                raw = str((out or {}).get("text") or "")
    except Exception as exc:
        logger.info("item questions: phrasing skipped (%s)", type(exc).__name__)
        return 0
    parsed = parse_json(raw) or {}
    done = 0
    for q in parsed.get("questions") or [] if isinstance(parsed.get("questions"), list) else []:
        if not isinstance(q, dict):
            continue
        try:
            n = int(q.get("n")) - 1
        except (TypeError, ValueError):
            continue
        text = _clip(q.get("question"), ITEM_QUESTION_TEXT_CHARS)
        if not (0 <= n < len(mine)) or not text:
            continue
        c = mine[n][1]
        opts = phrased_options(c, q)
        if opts is None:
            continue
        c["question"] = text
        if opts:
            c["options"] = opts
        done += 1
    return done


_NOTICE: Dict[str, float] = {}


async def _notify(owner: str, count: int) -> None:
    now = time.time()
    with _LOCK:
        if count <= 0 or now - _NOTICE.get(owner, 0.0) < ITEM_QUESTION_NOTIFY_MIN_SECONDS:
            return
        _NOTICE[owner] = now
    try:
        from src.notify import notifications
        await notifications.notify(NOTIFY_SOURCE, f"{count} question{'s' if count != 1 else ''} about your notes",
                                   "Is this still right? Answer in Needs you.", owner=owner or None, ref=NOTIFY_SOURCE)
    except Exception:
        logger.debug("item question notice not sent", exc_info=True)


async def scan(owner: Any, *, call=None, phrase_them: bool = True, now: Optional[float] = None,
               manager=None, reader=None, hold: bool = False) -> List[Dict[str, Any]]:
    """Find, pick, phrase and store new questions -> the asked ones. ``hold`` (the nightly homework): every
    wanted candidate stored ``held``, no caps, no phrasing (homework phrases what it asks)."""
    owner = _owner(owner)
    now = time.time() if now is None else now
    cands: List[Dict[str, Any]] = []
    for name, fn in (("memory", lambda: memory_candidates(owner, now, manager)),
                     ("wiki", lambda: wiki_candidates(owner, now))):
        try:
            cands += await asyncio.to_thread(fn)
        except Exception:
            logger.warning("item questions: %s scan failed", name, exc_info=True)
    if hold:
        reviewing = _in_review(owner) if any(c.get("item_type") == "wiki" for c in cands) else set()
        return [q for q in await asyncio.to_thread(lambda: [
            ask(owner, c, now=now, hold=True) for c in cands
            if not (c.get("item_type") == "wiki" and c.get("item_id") in reviewing) and wanted(owner, c)]) if q]
    picked = await asyncio.to_thread(pick, owner, cands, now)
    if phrase_them and picked:
        await phrase(owner, picked, call, reader)
    asked = [q for q in await asyncio.to_thread(lambda: [ask(owner, c, now=now) for c in picked]) if q]
    if asked:
        logger.info("item questions: %d asked", len(asked))
        await _notify(owner, len(asked))
    return asked
