"""Entity questions. The extractor was unsure (model-set ``unsure``): the draft waits here for the user's
answer instead of being stored as a guess.

One pending row per name + question (more sources count up). Answer: a plain option click applies as is
(``direct_ops``); free text, an option with a note and follow-up answers go through the Tell / Ask round of
the ``entity_question`` adapter (src/items/adapters.py): the model reads the answer with the question's
context, the decision and field values are applied with the source's trust as one undoable job, an unclear
answer gets a follow-up question.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from src.constants import (
    ENTITY_CLEAN_SOURCE_PREFIX, ENTITY_EXTRACT_FACTS_PER_ENTITY, ENTITY_EXTRACT_TEXT_CHARS, ENTITY_KINDS,
    ENTITY_NOTIFY_MIN_SECONDS, ENTITY_QUESTION_ANSWER_CHARS, ENTITY_QUESTION_DIRECT, ENTITY_QUESTION_KEEP_DAYS,
    ENTITY_QUESTION_QUOTE_CHARS, ENTITY_QUESTION_SOURCES_MAX, ENTITY_QUESTIONS_MAX_PENDING,
)
from core.exceptions import StaleDecision
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

NOTIFY_SOURCE = "entity_questions"
NEEDS_YOU_SOURCE = "entity_questions"
NEEDS_YOU_PREFIX = "eq-"
ROLLUP_PREFIX = "eqe-"
GROUP_PREFIX = "eqg-"
ACTIVITY_ACTION = "organise_harvest"
_LOCK = threading.RLock()
TALK_TYPE = "entity_question"


class QuestionError(ValueError):
    """Refused answer (gone, answered, bad option); ``status`` for routes."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ── helpers ───────────────────────────────────────────────────────────────

def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner(owner: Any) -> str:
    from src.entities import store as es
    return es.norm_owner(owner)


def _norm(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def _key(name: str, about: str, target: Any = "") -> str:
    """Semantic key of an extraction question: who + what about (+ the known entity), never its wording."""
    from src.vault.ambiguity import name_key
    return f"q\n{name_key(name) or _norm(name)}\n{_norm(about)}\n{name_key(target) or _norm(target)}"[:500]


def semantic_key(item: Dict[str, Any]) -> str:
    """Dedupe / suppression key of a question about ``item`` (check card: entity + detail + value)."""
    if isinstance(item.get("check"), dict):
        from src.entities.provenance import check_key
        return check_key(item["check"])
    if isinstance(item.get("timeline"), dict):
        return f"timeline\n{item['timeline'].get('id') or ''}"[:500]
    unsure = item.get("unsure") or {}
    about = unsure.get("about") or "other"
    if about == "fact":
        first = next((f.get("text") if isinstance(f, dict) else f for f in item.get("facts") or []), "")
        about = f"fact\n{_norm(first)[:200]}"
    return _key(item.get("name") or "", about, unsure.get("target") or "")


def suppressed(db, owner: str, key: str, now: float) -> bool:
    """Asked before under ``key``: "Not sure" = never again; any other closed state (Skip, dropped, answered,
    an answer still being read) = not for QUESTION_SKIP_SUPPRESS_DAYS; a stale one (its subject changed) may be
    asked again."""
    from core.database import EntityQuestion
    from src.constants import ENTITY_QUESTION_STALE, QUESTION_SKIP_SUPPRESS_DAYS, QUESTION_UNSURE
    for status, at in db.query(EntityQuestion.status, EntityQuestion.updated_at).filter(
            EntityQuestion.owner == owner, EntityQuestion.key == key).all():
        if status == QUESTION_UNSURE:
            return True
        if status != ENTITY_QUESTION_STALE and (at or 0) > now - QUESTION_SKIP_SUPPRESS_DAYS * 86400:
            return True
    return False


def _bare_ref(ref: Any) -> str:
    return str(ref or "").removeprefix(ENTITY_CLEAN_SOURCE_PREFIX)[:300]


def link_for(ref: str) -> Optional[Dict[str, Any]]:
    """Source ref -> Needs-you link (static/js/notify/needsYou.js openItem kinds)."""
    kind, _, rest = _bare_ref(ref).partition(":")
    if not rest:
        return None
    if kind == "chat":
        return {"kind": "chat", "session_id": rest}
    if kind in ("wiki", "note") and rest.endswith(".md"):
        return {"kind": "vault_page", "path": rest}
    if kind == "task":
        return {"kind": "todo", "id": rest}
    if kind == "research":
        return {"kind": "research", "project_id": rest}
    return None


_KIND_WORDS = {"chat": "Chat", "wiki": "Wiki page", "note": "Note", "task": "Task", "email": "Email",
               "research": "Research", "doc": "Document", "organise": "Organise"}


def source_title(src: Dict[str, Any]) -> str:
    kind = _bare_ref(src.get("ref")).partition(":")[0]
    word = _KIND_WORDS.get(kind, kind or "source")
    title = " ".join(str(src.get("title") or "").split())[:80]
    return f"{word}: {title}" if title else word


def public(row, followup: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Card form; ``followup`` = the Tell / Ask round's open question (shown in the question's place)."""
    from src.items.talk import work_key as talk_work_key
    draft = loads_or(row.draft, {})
    sources = loads_or(row.sources, [])
    srcs = [{"ref": _bare_ref(s.get("ref")), "title": source_title(s), "quote": s.get("quote") or "",
             "link": link_for(s.get("ref"))} for s in sources if isinstance(s, dict)]
    first = srcs[0] if srcs else {}
    extra = {k: draft[k] for k in ("proposal", "group", "value", "timeline") if draft.get(k) is not None}
    return {"id": row.id, "status": row.status, "name": row.name, "kind": draft.get("kind") or "",
            "question": row.question, "about": row.about, "options": loads_or(row.options, []),
            "target": row.target or "", "summary": draft.get("summary") or "", "facts": draft.get("facts") or [],
            "quote": first.get("quote") or "", "source": first.get("title") or "", "link": first.get("link"),
            "sources": srcs, "count": int(row.count or 1), "trusted": bool(row.trusted),
            "created_at": row.created_at, "updated_at": row.updated_at,
            "answer": row.answer or "", "result": loads_or(row.result, {}),
            "work_key": talk_work_key(TALK_TYPE, row.id),
            "unsure": True, **extra,
            **({"check": draft["check"]} if isinstance(draft.get("check"), dict) else {}),
            **({"question": followup["text"], "asked": row.question, "options": list(followup.get("options") or []),
                "followup": followup} if followup and row.status == "pending" else {})}


def followups(owner: Any, ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Question id -> its first open Tell / Ask follow-up."""
    from src.items import talk
    out = {}
    for qid in ids:
        try:
            open_qs = talk.pending_questions(talk.load_thread(_owner(owner), TALK_TYPE, qid))
        except Exception:
            continue
        if open_qs:
            out[qid] = {k: open_qs[0].get(k) for k in ("id", "text", "options")}
    return out


def _prune(db, now: float) -> None:
    from src.constants import QUESTION_HELD, QUESTION_UNSURE
    cutoff = now - ENTITY_QUESTION_KEEP_DAYS * 86400
    from core.database import EntityQuestion
    db.query(EntityQuestion).filter(EntityQuestion.status.notin_(("pending", QUESTION_HELD, QUESTION_UNSURE)),
                                    EntityQuestion.updated_at < cutoff).delete(synchronize_session=False)


# ── ask ───────────────────────────────────────────────────────────────────

def ask(owner: Any, item: Dict[str, Any], *, source: str, trusted: bool = False,
        context: Optional[Dict[str, Any]] = None, hold: bool = False) -> Optional[Dict[str, Any]]:
    """Hold ``item`` (normalized, with ``unsure``) as a question; one open row per semantic key
    (``semantic_key``: who + about, never the wording). ``hold``: status ``held`` until the nightly homework
    (src/items/homework.py) settles, phrases or drops it; else pending at once.

    Returns the question (public form) or None (no question, suppressed by an earlier Skip / "Not sure" / answer,
    or the cap is full). Never raises.
    """
    from core.database import EntityQuestion
    from src.constants import QUESTION_HELD
    unsure = item.get("unsure") or {}
    if not unsure.get("question") or not item.get("name"):
        return None
    owner = _owner(owner)
    ctx = context or {}
    now = time.time()
    src = {"ref": _bare_ref(source), "trusted": bool(trusted), "at": now,
           "quote": (unsure.get("quote") or str(ctx.get("mention") or ""))[:ENTITY_QUESTION_QUOTE_CHARS]}
    for k in ("path", "mention", "title"):
        if ctx.get(k):
            src[k] = str(ctx[k])[:300]
    draft = {k: v for k, v in item.items() if k != "unsure"}
    key = semantic_key(item)
    created = False
    try:
        with _LOCK:
            db = _db()
            try:
                row = (db.query(EntityQuestion)
                       .filter(EntityQuestion.owner == owner, EntityQuestion.status.in_(("pending", QUESTION_HELD)),
                               EntityQuestion.key == key).first())
                if row is not None:
                    sources = loads_or(row.sources, [])
                    if not any(s.get("ref") == src["ref"] for s in sources if isinstance(s, dict)):
                        row.count = int(row.count or 1) + 1
                        if len(sources) < ENTITY_QUESTION_SOURCES_MAX:
                            sources.append(src)
                            row.sources = json.dumps(sources, ensure_ascii=False)
                    old = loads_or(row.draft, {})
                    facts = list(old.get("facts") or [])
                    for f in draft.get("facts") or []:
                        if _norm(f) not in {_norm(x) for x in facts}:
                            facts.append(f)
                    old["facts"] = facts[:ENTITY_EXTRACT_FACTS_PER_ENTITY * 2]
                    row.draft = json.dumps(old, ensure_ascii=False)
                    row.trusted = bool(row.trusted) and bool(trusted)
                    row.updated_at = now
                else:
                    if suppressed(db, owner, key, now):
                        logger.debug("Entity question about %r suppressed (asked before)", item["name"])
                        return None
                    _prune(db, now)
                    n = (db.query(EntityQuestion)
                         .filter(EntityQuestion.owner == owner,
                                 EntityQuestion.status.in_(("pending", QUESTION_HELD))).count())
                    if n >= ENTITY_QUESTIONS_MAX_PENDING:
                        logger.info("Entity question about %r dropped: %d already pending", item["name"], n)
                        return None
                    row = EntityQuestion(
                        id=uuid.uuid4().hex, owner=owner, status=QUESTION_HELD if hold else "pending", key=key,
                        name=item["name"],
                        question=unsure["question"], about=unsure.get("about") or "other",
                        options=json.dumps(unsure.get("options") or [], ensure_ascii=False),
                        target=unsure.get("target") or None, draft=json.dumps(draft, ensure_ascii=False),
                        sources=json.dumps([src], ensure_ascii=False), count=1, trusted=bool(trusted),
                        created_at=now, updated_at=now)
                    db.add(row)
                    created = True
                db.commit()
                out = public(row)
            finally:
                db.close()
    except Exception:
        logger.warning("Entity question about %r not stored", item.get("name"), exc_info=True)
        return None
    if created:
        logger.info("Entity extraction unsure about %r: %s %r", item["name"], "held" if hold else "asked",
                    unsure["question"])
        if not hold:
            notify_asked(owner, 1)
    return out


# ── notice ────────────────────────────────────────────────────────────────

_NOTICE: Dict[str, Dict[str, float]] = {}


def notify_asked(owner: Any, count: int, *, coalesce: bool = True) -> bool:
    """Batched "N entity questions" notice (source ``entity_questions``), throttled per owner."""
    key = _owner(owner)
    with _LOCK:
        entry = _NOTICE.setdefault(key, {"last": 0.0, "pending": 0})
        entry["pending"] += max(0, int(count or 0))
        now = time.time()
        if entry["pending"] <= 0 or (coalesce and now - entry["last"] < ENTITY_NOTIFY_MIN_SECONDS):
            return False
        count, entry["pending"], entry["last"] = int(entry["pending"]), 0, now
    from src.notify import notifications
    from src.entities import extraction as ex
    title = f"{count} entity question{'s' if count != 1 else ''}"

    def coro():
        return notifications.notify(NOTIFY_SOURCE, title, "Not sure who someone is: answer in Needs you.",
                                    owner=key or None, ref=NOTIFY_SOURCE)
    try:
        return ex._dispatch(coro, lambda _f=None: None)
    except Exception:
        logger.debug("Entity question notice not sent", exc_info=True)
        return False


# ── read ──────────────────────────────────────────────────────────────────

def _rows(owner: str, *, status: str = "pending"):
    from core.database import EntityQuestion
    db = _db()
    try:
        q = db.query(EntityQuestion).filter(EntityQuestion.owner == owner, EntityQuestion.status == status)
        return q.order_by(EntityQuestion.updated_at.desc()).all()
    finally:
        db.close()


def _gone_checks(rows) -> set:
    """Ids of check cards whose entity is in the Trash or gone (index row dropped on trash); hidden, so Undo
    brings them back."""
    from src.constants import ENTITY_CHECK_ABOUT
    targets = {r.target for r in rows if r.about == ENTITY_CHECK_ABOUT and r.target}
    if not targets:
        return set()
    from core.database import EntityIndex
    db = _db()
    try:
        live = {i for (i,) in db.query(EntityIndex.id).filter(EntityIndex.id.in_(list(targets))).all()}
    except Exception:
        logger.debug("entity check targets not checked", exc_info=True)
        return set()
    finally:
        db.close()
    return {r.id for r in rows if r.about == ENTITY_CHECK_ABOUT and r.target and r.target not in live}


def _live_rows(owner: str):
    rows = _rows(owner)
    gone = _gone_checks(rows)
    return [r for r in rows if r.id not in gone] if gone else rows


def _fact_lines(facts: Any) -> List[str]:
    from src.constants import ITEM_INFO_FACTS
    out = []
    for f in facts or []:
        t = f.get("text") if isinstance(f, dict) else f
        t = " ".join(str(t or "").split())
        if t:
            out.append(t[:200])
    return out[:ITEM_INFO_FACTS]


def _entity_info(e: Dict[str, Any], label: str) -> Dict[str, Any]:
    src = str(e.get("text_source") or e.get("origin") or "")
    return {"type": "entity", "id": e.get("id"), "label": label, "title": e.get("name") or "",
            "kind": e.get("kind") or "", "text": str(e.get("summary") or ""), "facts": _fact_lines(e.get("facts")),
            "source": "you" if src == "user" else (src or ""), "trusted": e.get("status") != "unconfirmed"}


def with_info(owner: Any, cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``info`` under each card: the checked entity (name, summary, facts, source), or the draft and the known
    entities of that name. Two reads for all cards (checked ids, draft names)."""
    from src.constants import ITEM_INFO_TEXT_CHARS
    from src.entities import store as es
    try:
        ents = es.get_entities(_owner(owner), [(q.get("check") or {}).get("entity_id") for q in cards])
        known = es.find_by_names(_owner(owner), [q.get("name") or "" for q in cards
                                                 if not (q.get("check") or {}).get("entity_id")])
    except Exception:
        logger.debug("entity question info not read", exc_info=True)
        ents, known = {}, {}
    for q in cards:
        info: List[Dict[str, Any]] = []
        check = q.get("check") or {}
        if check.get("entity_id"):
            ent = ents.get(str(check["entity_id"]))
            if ent:
                info.append({**_entity_info(ent, "Entity"),
                             "checked": f"{check.get('key') or ''} = {check.get('value')}".strip(" =")})
        else:
            info.append({"type": "draft", "label": "Draft", "title": q.get("name") or "", "kind": q.get("kind") or "",
                         "text": q.get("summary") or "", "facts": _fact_lines(q.get("facts")),
                         "source": q.get("source") or "", "trusted": bool(q.get("trusted"))})
            info += [_entity_info(e, "Known entity") for e in known.get(es.name_key(q.get("name") or ""), [])[:2]]
        for i in info:
            i["text"] = str(i.get("text") or "")[:ITEM_INFO_TEXT_CHARS]
        q["info"] = info
    return cards


def pending(owner: Any) -> List[Dict[str, Any]]:
    """Pending cards; ``later_until`` = when a Decide later (core/snooze.py) ends, else None. Check cards of a
    trashed entity are left out."""
    rows = _live_rows(_owner(owner))
    fus = followups(owner, [r.id for r in rows])
    out = with_info(owner, [public(r, fus.get(r.id)) for r in rows])
    _later_marks(owner, out)
    return out


def _later_marks(owner: Any, cards: List[Dict[str, Any]]) -> None:
    from core import snooze
    try:
        until = snooze.until_of(_owner(owner), NEEDS_YOU_SOURCE)
    except Exception:
        until = {}
    for q in cards:
        q["later_until"] = until.get(NEEDS_YOU_PREFIX + q["id"])


def get_pending(owner: Any, qid: str) -> Dict[str, Any]:
    """One pending question (follow-up included). Raises QuestionError."""
    owner = _owner(owner)
    db = _db()
    try:
        row = _get(db, owner, qid)
        return public(row, followups(owner, [row.id]).get(row.id))
    finally:
        db.close()


def get_any(owner: Any, qid: str) -> Optional[Dict[str, Any]]:
    from core.database import EntityQuestion
    owner = _owner(owner)
    db = _db()
    try:
        row = db.query(EntityQuestion).filter(EntityQuestion.id == str(qid or ""), EntityQuestion.owner == owner).first()
        return None if row is None else public(row, followups(owner, [row.id]).get(row.id))
    finally:
        db.close()


def reopen(owner: Any, qid: str) -> bool:
    """Undo of a model-read answer: the question is pending again."""
    from core.database import EntityQuestion
    with _LOCK:
        db = _db()
        try:
            row = db.query(EntityQuestion).filter(EntityQuestion.id == str(qid or ""),
                                                  EntityQuestion.owner == _owner(owner)).first()
            if row is None or row.status == "pending":
                return False
            row.status, row.answer, row.result, row.updated_at = "pending", None, None, time.time()
            db.commit()
            return True
        finally:
            db.close()


def _settle(owner: str) -> None:
    try:
        from src.notify import notifications
        notifications.settle(owner or None, NOTIFY_SOURCE)
    except Exception:
        logger.debug("entity question notice not settled", exc_info=True)


def pending_count(owner: Any) -> int:
    from core.database import EntityQuestion
    from src.constants import ENTITY_CHECK_ABOUT
    owner = _owner(owner)
    db = _db()
    try:
        base = db.query(EntityQuestion).filter(EntityQuestion.owner == owner, EntityQuestion.status == "pending")
        total = base.count()
        checks = base.filter(EntityQuestion.about == ENTITY_CHECK_ABOUT, EntityQuestion.target.isnot(None)).all()
    finally:
        db.close()
    return total - len(_gone_checks(checks))


def needs_you_items(owner: Any) -> Tuple[int, List[Dict[str, Any]]]:
    """Needs you ``entity_questions``: every pending card (Decide later is Needs you's); item ``question`` = the
    card's data."""
    from src.constants import ENTITY_CHECK_ABOUT, ENTITY_CHECK_ROLLUP_MIN
    rows = pending(owner)
    total = len(rows)
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for q in rows:
        gid = str((q.get("group") or {}).get("id") or "")
        if gid:
            groups.setdefault(gid, []).append(q)
    grouped = {gid: qs for gid, qs in groups.items() if len(qs) > 1}
    rows = [q for q in rows if str((q.get("group") or {}).get("id") or "") not in grouped]
    checks: Dict[str, List[Dict[str, Any]]] = {}
    for q in rows:
        if q["about"] == ENTITY_CHECK_ABOUT and q["target"]:
            checks.setdefault(q["target"], []).append(q)
    rolled = {eid for eid, qs in checks.items() if len(qs) >= ENTITY_CHECK_ROLLUP_MIN}
    items = [{"id": NEEDS_YOU_PREFIX + q["id"], "title": q["question"], "at": q["updated_at"],
              "detail": " · ".join(x for x in (q["name"], q["source"],
                                               f"{q['count']} sources" if q["count"] > 1 else "") if x),
              "link": q["link"] or {"kind": "entity_questions"}, "question": q}
             for q in rows if not (q["about"] == ENTITY_CHECK_ABOUT and q["target"] in rolled)]
    for gid, qs in grouped.items():
        title = (qs[0].get("group") or {}).get("title") or qs[0]["name"]
        eid = next((q["target"] for q in qs if q["about"] == ENTITY_CHECK_ABOUT and q["target"]), "")
        items.append({"id": f"{GROUP_PREFIX}{gid}", "title": f"{title}: {len(qs)} things to check",
                      "detail": "Outis checked your notes first", "weight": len(qs),
                      "at": max(q["updated_at"] for q in qs), "snap": {"title": title, "count": len(qs)},
                      "link": {"kind": "entity_questions", **({"entity_id": eid} if eid else {})},
                      "questions": qs})
    for eid in rolled:
        qs = checks[eid]
        items.append({"id": f"{ROLLUP_PREFIX}{eid}", "title": f"{qs[0]['name']}: {len(qs)} details to check",
                      "detail": "Is this right?", "weight": len(qs), "at": max(q["updated_at"] for q in qs),
                      "snap": {"title": qs[0]["name"], "count": len(qs)},
                      "link": {"kind": "entity_questions", "entity_id": eid}})
    items.sort(key=lambda i: i["at"] or 0, reverse=True)
    return total, items


def agent_listing(owner: Any) -> str:
    """``find_entities questions``: pending questions, dense."""
    rows = pending(owner)
    if not rows:
        return "No entity questions are waiting."
    lines = [f"{len(rows)} entity question{'s' if len(rows) != 1 else ''} waiting on the user (they answer in "
             "Needs you / Entities > Questions; you may ask them in chat, then save with add / merge / add_fact):"]
    for q in rows:
        opts = f" options: {', '.join(q['options'])}" if q["options"] else ""
        quote = f" quote: \"{q['quote']}\"" if q["quote"] else ""
        lines.append(f"- {q['id']} {q['name']} ({q['kind'] or 'kind?'}): {q['question']}{opts}{quote} "
                     f"[{q['source']}; {q['count']}x]")
    return "\n".join(lines)


def stale_ref(qid: str) -> str:
    """Needs-you item key of a question (StaleDecision ``ref``)."""
    return f"{NEEDS_YOU_SOURCE}:{NEEDS_YOU_PREFIX}{qid}"


def _get(db, owner: str, qid: str):
    """The pending row; gone or settled = StaleDecision (the card closes itself)."""
    from core.database import EntityQuestion
    row = db.query(EntityQuestion).filter(EntityQuestion.id == str(qid or ""), EntityQuestion.owner == owner).first()
    if row is None or row.status != "pending":
        raise StaleDecision(ref=stale_ref(qid))
    return row


def _close_stale(owner: str, qid: str) -> None:
    """Subject changed or went: the card closes (status ``stale``), never answered."""
    from core.database import EntityQuestion
    from src.constants import DECISION_STALE_TEXT, ENTITY_QUESTION_STALE
    db = _db()
    try:
        row = db.query(EntityQuestion).filter(EntityQuestion.id == str(qid or ""), EntityQuestion.owner == owner,
                                              EntityQuestion.status == "pending").first()
        if row is not None:
            row.status, row.answer, row.updated_at = ENTITY_QUESTION_STALE, DECISION_STALE_TEXT.lower(), time.time()
            db.commit()
    finally:
        db.close()


def _close(owner: str, qid: str, status: str, answer: str, result: Dict[str, Any]) -> Dict[str, Any]:
    db = _db()
    try:
        row = _get(db, owner, qid)
        row.status = status
        row.answer = answer[:ENTITY_QUESTION_ANSWER_CHARS]
        row.result = json.dumps(result, ensure_ascii=False)
        row.updated_at = time.time()
        db.commit()
        return public(row)
    finally:
        db.close()


def skip(owner: Any, qid: str) -> Dict[str, Any]:
    """Skip: nothing is created; the same question is not asked again for QUESTION_SKIP_SUPPRESS_DAYS."""
    with _LOCK:
        out = _close(_owner(owner), qid, "skipped", "skip", {"ops": [{"op": "skip"}]})
    _settle(_owner(owner))
    return out


def unsure(owner: Any, qid: str) -> Dict[str, Any]:
    """"Not sure": nothing changes and the same question is never asked again (any wording)."""
    from src.constants import QUESTION_UNSURE
    with _LOCK:
        out = _close(_owner(owner), qid, QUESTION_UNSURE, "not sure", {"ops": [{"op": "unsure"}]})
    _settle(_owner(owner))
    return out


# ── answer ────────────────────────────────────────────────────────────────

def direct_ops(q: Dict[str, Any], option: str) -> Optional[List[Dict[str, Any]]]:
    """Option words that map without a model call; None = needs the model."""
    from src.constants import QUESTION_NOT_SURE_OPTION, QUESTION_TIMELINE_ABOUT
    word = _norm(option)
    if word not in ENTITY_QUESTION_DIRECT:
        return None
    if word == _norm(QUESTION_NOT_SURE_OPTION):
        return [{"op": "unsure"}]
    if q.get("about") == QUESTION_TIMELINE_ABOUT:
        return [{"op": "confirm"}] if word == "yes" else [{"op": "reject"}] if word == "no" else \
            [{"op": "skip"}] if word == "skip" else None
    if q.get("check"):
        return [{"op": "confirm"}] if word == "yes" else [{"op": "reject"}] if word == "no" else \
            [{"op": "skip"}] if word == "skip" else None
    if word == "skip":
        return [{"op": "skip"}]
    if word in ENTITY_KINDS:
        return [{"op": "store", "kind": word}]
    if word == "same":
        return [{"op": "merge", "into": q["target"]}] if q.get("target") else None
    if word == "different":
        return [{"op": "create", "kind": q["kind"]}] if q.get("kind") in ENTITY_KINDS else None
    return None


def _clip(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit].strip()


def _strs(value: Any, limit: int) -> List[str]:
    out = []
    for v in value if isinstance(value, list) else []:
        text = _clip(v, ENTITY_EXTRACT_TEXT_CHARS) if isinstance(v, str) else ""
        if text and _norm(text) not in {_norm(x) for x in out}:
            out.append(text)
    return out[:limit]


def _target_hits(owner: str, into: str) -> List[Dict[str, Any]]:
    """Own entities ``into`` names: the one with that id, else those with that name."""
    from src.entities import extraction as ex, store as es
    try:
        ent = es.get_entity(owner, into)
        if ex._own(owner, [ent]):
            return [ent]
    except es.EntityError:
        pass
    return ex._own(owner, es.find_by_name(owner, into))


def _target(owner: str, into: str) -> Dict[str, Any]:
    hits = _target_hits(owner, into)
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise QuestionError(f"No entity named {into}.", 409)
    raise QuestionError(f"Several entities are named {into}; merge in the Entities window.", 409)


def _link_page(owner: Any, path: str, name: str, mention: str, job: str, level: str) -> bool:
    """The page the question came from: ``entities`` property + first verbatim mention linked."""
    from src.organise.harvest import place_link
    from src.vault import editor as vault_editor, history as vault_history, store as vs
    from src.vault.search import _norm_entity
    vo = owner or None
    raw = vs.confine(vs.owner_root(vo), path).read_bytes()
    fm_text, body = vs.split_frontmatter(raw.decode("utf-8", errors="replace"))
    cur = vs.parse_frontmatter(fm_text).get("entities")
    cur = [str(e) for e in cur if isinstance(e, (str, int))] if isinstance(cur, list) else \
        ([str(cur)] if isinstance(cur, str) and cur.strip() else [])
    props = None if name.casefold() in {_norm_entity(e) for e in cur} else {"entities": cur + [name]}
    new_body = place_link(body or "", name, mention) if mention else None
    if props is None and new_body is None:
        return False
    from src.vault import trust as vault_trust
    try:
        current = vault_trust.level_of_path(vo, path)
        level = vault_trust.AGENT if vault_trust.is_trusted(current) else current
    except Exception:
        pass
    with vault_history.actor("system", job=job, reason="entity question: link on page", trust=level):
        vault_editor.save_page(vo, path, body=body if new_body is None else new_body, base_hash=vs._hash(raw),
                               set_props=props)
    return True


def apply_ops(owner: Any, q: Dict[str, Any], ops: List[Dict[str, Any]], answer: str, *, job: Optional[str] = None,
              record: bool = True, after=None, correction: Any = None) -> Dict[str, Any]:
    """Ops through the store paths, source trust kept; one Activity run with Undo (``record``; else the caller
    records). ``after(entity) -> entity``: more field writes in the same job. -> {question, entities, run_id,
    undo: steps}. Raises QuestionError."""
    from src.data import housekeeping_runs as hr
    from src.entities import extraction as ex, store as es
    from src.vault import history as vault_history, trust as vault_trust
    raw_owner = owner
    owner = _owner(owner)
    if ops and ops[0]["op"] == "unsure":
        return {"question": unsure(owner, q["id"]), "entities": [], "run_id": None, "undo": []}
    if ops and ops[0]["op"] in ("confirm", "reject") and q.get("timeline"):
        out = _apply_timeline(owner, q, ops[0]["op"], answer)
        _settle(owner)
        return out
    if ops and ops[0]["op"] in ("confirm", "reject") and q.get("check"):
        out = _apply_check(owner, q, ops[0]["op"], answer, job=job, correction=correction)
        _settle(owner)
        return out
    if not ops or ops[0]["op"] == "skip":
        with _LOCK:
            out = {"question": _close(owner, q["id"], "skipped", answer, {"ops": [{"op": "skip"}]}),
                   "entities": [], "run_id": None, "undo": []}
        _settle(owner)
        return out
    trusted = bool(q.get("trusted"))
    clean = ENTITY_CLEAN_SOURCE_PREFIX if trusted else ""
    level = vault_trust.AGENT if trusted else vault_trust.AGENT_TAINTED
    sources = q.get("sources") or []
    ref = (sources[0]["ref"] if sources else "question")[:80 - len(ENTITY_CLEAN_SOURCE_PREFIX)]
    source = f"{clean}{ref}"
    job = job or f"entity-question-{uuid.uuid4().hex[:12]}"
    op = ops[0]
    base = {"kind": q.get("kind") or "", "name": q["name"], "aliases": [], "summary": q.get("summary") or "",
            "context_words": [], "facts": list(q.get("facts") or []), "relations": []}
    item = {**base, "kind": op.get("kind") or base["kind"], "name": op.get("name") or base["name"],
            "summary": op.get("summary") or base["summary"],
            "aliases": [a for a in op.get("aliases") or [] if _norm(a) != _norm(op.get("name") or base["name"])],
            "facts": op["facts"] if op.get("own_facts") else _strs(base["facts"] + list(op.get("facts") or []),
                                                                    ENTITY_EXTRACT_FACTS_PER_ENTITY)}
    created, merged = [], []
    with _LOCK:
        db = _db()
        try:
            _get(db, owner, q["id"])
        finally:
            db.close()
        if op["op"] == "merge" and q.get("target") and op.get("into") == q["target"] and not _target_hits(
                owner, q["target"]):
            _close_stale(owner, q["id"])
            raise StaleDecision(ref=stale_ref(q["id"]))
        from src.entities import provenance
        with vault_history.actor("system", job=job, reason=f"entity question: {q['question'][:120]}", trust=level), \
                provenance.source(ref, _plain_title(sources)):
            if op["op"] == "store":
                out = ex.store_items(owner, [item], source=ref, trusted=trusted)
                created, merged = list(out.get("created") or []), list(out.get("merged") or [])
                for i, ent in enumerate(created):
                    created[i] = es.update_entity(owner, ent["id"], {"status": "confirmed"}, source=f"{clean}extracted")
            elif op["op"] == "create":
                ent = es.create_entity(owner, {"kind": item["kind"], "name": item["name"], "aliases": item["aliases"],
                                               "summary": item["summary"], "status": "confirmed"},
                                       origin=f"{clean}extracted:{ref.split(':', 1)[0]}"[:40])
                for fact in item["facts"]:
                    ent = es.add_fact(owner, ent["id"], fact, source=source)
                created.append(ent)
            elif op["op"] == "merge":
                target = _target(owner, op["into"])
                aliases = [a for a in [q["name"], *item["aliases"]] if _norm(a) != _norm(target["name"])]
                ent = ex._merge_into(owner, target, {**item, "name": target["name"], "aliases": aliases,
                                                     "summary": ""}, source, f"{clean}extracted")
                for alias in aliases:
                    if _norm(alias) not in {_norm(x) for x in ent.get("aliases") or []}:
                        ent = es.add_alias(owner, target["id"], alias, source=f"{clean}extracted")
                merged.append(ent)
            if after is not None:
                created = [after(e) for e in created]
                merged = [after(e) for e in merged]
        ents = created + merged
        items, undo = [], []
        if ents:
            ent = ents[0]
            for s in sources:
                kind, _, sid = s["ref"].partition(":")
                if kind in ("task", "note") and sid and not sid.endswith(".md"):
                    try:
                        es.link(owner, ent["id"], kind, sid)
                    except es.EntityError:
                        pass
            for s in loads_or(_raw_sources(owner, q["id"]), []):
                if s.get("path") and _bare_ref(s.get("ref")).startswith("wiki:"):
                    try:
                        if _link_page(raw_owner, s["path"], ent["name"], s.get("mention") or s.get("quote") or "",
                                      f"{job}-link", level):
                            items.append(hr.item("linked", f"{s['path']}: [[{ent['name']}]]", kind="page"))
                            if not any(u.get("job") == f"{job}-link" for u in undo):
                                undo.append({"op": "vault_job", "owner": raw_owner or "", "job": f"{job}-link"})
                    except Exception:
                        logger.warning("Entity question: %s not linked on %s", ent["name"], s.get("path"),
                                       exc_info=True)
        for ent in created:
            items.insert(0, hr.item("entity", ent["name"], after=ent["kind"], kind="entity"))
            undo.append({"op": "entity_trash", "owner": owner, "id": ent["id"],
                         "now": es.undo_fingerprint(owner, ent["id"])})
        for ent in merged:
            items.insert(0, hr.item("entity updated", ent["name"], kind="entity"))
        if merged:
            undo.append({"op": "vault_job", "owner": owner, "job": job})
        run_id = None
        if items and record:
            try:
                run = hr.record_run(owner, ACTIVITY_ACTION, hr.new_record("entity", items, undo),
                                    result=f"Entity question answered: {q['question'][:200]} -> {answer[:200]}")
                run_id = (run or {}).get("id")
            except Exception:
                logger.warning("Entity question answered; Activity run not recorded", exc_info=True)
        summary = [{"id": e["id"], "name": e["name"], "kind": e["kind"]} for e in ents]
        closed = _close(owner, q["id"], "answered", answer, {"ops": ops, "run_id": run_id, "entities": summary})
    _settle(owner)
    return {"question": closed, "entities": summary, "run_id": run_id, "undo": undo}


def _plain_title(sources: List[Dict[str, Any]]) -> Optional[str]:
    """"Email: Re: flat" -> "Re: flat" (the source's own title)."""
    title = str((sources[0].get("title") if sources else "") or "")
    return title.split(": ", 1)[1] if ": " in title else None


def _apply_check(owner: str, q: Dict[str, Any], op: str, answer: str, *, job: Optional[str] = None,
                 correction: Any = None) -> Dict[str, Any]:
    """"Is this right?" answered: confirm the value, or take it off (page history); a corrected value (model-read
    answer) is written in its place."""
    from src.entities import provenance, store as es
    from src.vault import history as vault_history
    chk = q["check"]
    job = job or f"entity-question-{uuid.uuid4().hex[:12]}"
    with _LOCK:
        db = _db()
        try:
            _get(db, owner, q["id"])
        finally:
            db.close()
        live = provenance.resolve_check(owner, chk)
        if live is None:
            _close_stale(owner, q["id"])
            raise StaleDecision(ref=stale_ref(q["id"]))
        eid, key = live
        try:
            with vault_history.actor("user", job=job, reason=f"entity question: {q['question'][:120]}"):
                if op == "confirm":
                    provenance.confirm(owner, eid, key, chk.get("value"))
                else:
                    provenance.reject(owner, eid, key, chk.get("value"))
                    if correction and key.startswith("field:"):
                        _write_value(owner, eid, key[len("field:"):], correction)
        except es.EntityError as exc:
            raise QuestionError(str(exc), 409) from None
        try:
            closed = _close(owner, q["id"], "answered", answer, {"ops": [{"op": op}]})
        except StaleDecision:
            from core.database import EntityQuestion
            from src.constants import ENTITY_QUESTION_STALE
            db = _db()
            try:
                row = db.query(EntityQuestion).filter(EntityQuestion.id == q["id"]).first()
                if row.status == ENTITY_QUESTION_STALE:
                    row.status, row.answer = "answered", answer[:ENTITY_QUESTION_ANSWER_CHARS]
                    row.result = json.dumps({"ops": [{"op": op}]}, ensure_ascii=False)
                    db.commit()
                closed = public(row)
            finally:
                db.close()
    ent = {"id": eid, "name": q["name"], "kind": ""}
    undo = [] if op == "confirm" else [{"op": "vault_job", "owner": owner, "job": job}]
    return {"question": closed, "entities": [ent], "run_id": None, "undo": undo}


def _apply_timeline(owner: str, q: Dict[str, Any], op: str, answer: str) -> Dict[str, Any]:
    """An unconfirmed timeline entry answered: confirmed, or taken off its Timeline."""
    from src.timeline import store as tl
    tl_id = str((q.get("timeline") or {}).get("id") or "")
    with _LOCK:
        db = _db()
        try:
            _get(db, owner, q["id"])
        finally:
            db.close()
        try:
            if op == "confirm":
                tl.confirm(owner, tl_id)
            else:
                tl.remove(owner, tl_id)
        except tl.TimelineError as exc:
            if exc.status == 404:
                _close_stale(owner, q["id"])
                raise StaleDecision(ref=stale_ref(q["id"])) from None
            raise QuestionError(str(exc), 409) from None
        closed = _close(owner, q["id"], "answered", answer, {"ops": [{"op": op}]})
    return {"question": closed, "entities": [], "run_id": None, "undo": []}


def _write_value(owner: str, entity_id: str, field: str, value: Any) -> None:
    """The user's right value for ``field``: added to a list field, else set."""
    from src.entities import provenance, store as es
    value = _clip(value, ENTITY_EXTRACT_TEXT_CHARS)
    if not value:
        return
    current = provenance._current_value(es.get_entity(owner, entity_id), field)
    if isinstance(current, list):
        new = current + [value] if _norm(value) not in {_norm(v) for v in current} else current
        patch = {field: new} if field in provenance.LIST_CORE else {"fields": {field: new}}
    else:
        patch = {field: value} if field in provenance.SCALAR_CORE else {"fields": {field: value}}
    es.update_entity(owner, entity_id, patch)


def _raw_sources(owner: str, qid: str) -> Optional[str]:
    from core.database import EntityQuestion
    db = _db()
    try:
        row = db.query(EntityQuestion).filter(EntityQuestion.id == qid, EntityQuestion.owner == owner).first()
        return row.sources if row is not None else None
    finally:
        db.close()


async def answer(owner: Any, qid: str, *, option: Optional[str] = None, text: Optional[str] = None,
                 call=None) -> Dict[str, Any]:
    """Answer a pending question: a plain option click applies as is (cheap, exact); free text, an option with
    a note, or any answer to a follow-up runs the question's Tell / Ask round (model-read). Raises
    QuestionError (422: the round settled nothing and asked nothing back)."""
    from src.items import talk
    owner = _owner(owner)
    option = _clip(option, 200)
    text = _clip(text, ENTITY_QUESTION_ANSWER_CHARS)
    if not option and not text:
        raise QuestionError("Pick an option or write an answer.")
    q = get_pending(owner, qid)
    fu = q.get("followup")
    if option and not text and not fu and option.casefold() not in {o.casefold() for o in q["options"]} \
            and _norm(option) not in ENTITY_QUESTION_DIRECT:
        raise QuestionError("That is not one of the options.")
    ops = direct_ops(q, option) if option and not text and not fu else None
    if ops is not None:
        return await asyncio.to_thread(apply_ops, owner, q, ops, option)
    said = f"{option}. {text}" if option and text else (text or option)
    kw = {"answers": [{"id": fu["id"], "text": said}]} if fu else {"text": f"Answer to \"{q['question']}\": {said}"}
    try:
        out = await talk.talk(owner, TALK_TYPE, qid, call=call, answering=True, **kw)
    except talk.TalkError as exc:
        raise QuestionError(str(exc), exc.status) from None
    ex = out.get("exchange") or {}
    fresh = get_any(owner, qid) or q
    if fresh["status"] == "pending":
        with_info(owner, [fresh])
    if fresh["status"] == "pending" and not fresh.get("followup"):
        raise QuestionError(ex.get("error") or ex.get("note") or "The answer was not understood; say it again.", 422)
    res = {"question": fresh, "entities": (fresh.get("result") or {}).get("entities") or [],
           "run_id": ex.get("run"), "exchange": ex, "questions": out.get("questions") or [], "note": ex.get("note") or ""}
    if ex.get("can_undo"):
        res["undo"] = {"type": TALK_TYPE, "id": qid, "exchange": ex["id"]}
    return res
