"""Memory conflict cards (knowledge.md "Memory conflicts").

Two memories that disagree, or a memory that contradicts the wiki page it was folded into, shown with what each
side says, who wrote it, when and how trusted it is. Settled by a button (keep one / both true / page right ...,
one vault job, Undo) or in the user's own words: the answer runs the item question round (src/items/questions.py
-> Tell / Ask with read-only tools), whose changes (rewrite one or both, merge, neither) are one undoable job.
"""
from __future__ import annotations

import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

_JOB = re.compile(r"^(?:%s|fold-user-)[\w-]{4,80}$" % re.escape(C.MEMORY_CONFLICT_UNDO_PREFIX))


def side(m: Dict[str, Any], label: str) -> Dict[str, Any]:
    """One memory as a card side (also the item info under question cards)."""
    from src.memory.context import memory_is_untrusted, source_words
    try:
        at = int(float(m.get("timestamp") or 0)) or None
    except (TypeError, ValueError):
        at = None
    return {"type": "memory", "id": m.get("id"), "label": label, "text": str(m.get("text") or ""),
            "kind": str(m.get("kind") or "fact"), "subject": str(m.get("subject") or ""),
            "source": source_words(m), "at": at, "trusted": not memory_is_untrusted(m),
            "session_id": str(m.get("session_id") or "")}


def page_side(fold: Dict[str, Any], owner: Optional[str] = None) -> Dict[str, Any]:
    """The page section a fold conflict is about."""
    path = str(fold.get("path") or "")
    title = path.rsplit("/", 1)[-1].removesuffix(".md") + (f" # {fold['heading']}" if fold.get("heading") else "")
    trusted = None
    try:
        from src.vault import trust as vault_trust
        trusted = bool(vault_trust.is_trusted(vault_trust.level_of_path(owner or None, path)))
    except Exception:
        trusted = None
    return {"type": "wiki", "id": path, "label": "Wiki page", "title": title, "path": path,
            "text": str(fold.get("section") or "")[:C.ITEM_INFO_TEXT_CHARS], "trusted": trusted}


def _pending_rows(owner: Optional[str]) -> Dict[tuple, Dict[str, Any]]:
    """(memory id, key) -> pending item question card."""
    from src.items import questions as iq
    try:
        rows = iq._rows(iq._owner(owner), item_type="memory")
    except Exception:
        logger.debug("memory conflict questions not read", exc_info=True)
        return {}
    return {(r.item_id, r.key): iq.public(r) for r in rows if r.kind in C.MEMORY_CONFLICT_ANSWER_KINDS}


def cards(owner: Optional[str], entries: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """``{"conflicts": [{a, b, question?}], "fold": [{id, text, path, heading, why, section, memory, page,
    question?}]}``: ``a`` = the newer memory."""
    from src.items import talk
    from src.memory import dedupe
    from src.organise import fold as organise_fold
    by_id = {e.get("id"): e for e in entries if isinstance(e, dict)}
    open_q = _pending_rows(owner)
    pairs = []
    for p in dedupe.conflicts(entries, owner):
        a, b = by_id.get(p["a"]["id"]), by_id.get(p["b"]["id"])
        if a is None or b is None:
            continue
        newer, older = (a, b) if int(a.get("timestamp") or 0) >= int(b.get("timestamp") or 0) else (b, a)
        card = {"a": side(a, "Newer" if a is newer else "Older"), "b": side(b, "Newer" if b is newer else "Older"),
                "work_key": talk.work_key("memory", a["id"])}
        q = open_q.get((a["id"], f"conflict:{b['id']}"))
        if q:
            card["question"] = q
        pairs.append(card)
    folds = []
    for f in organise_fold.conflicts(owner, entries):
        m = by_id.get(f["id"])
        card = {**f, "memory": side(m, "Memory") if m else None, "page": page_side(f, owner),
                "work_key": talk.work_key("memory", f["id"])}
        q = open_q.get((f["id"], f"fold:{f['path']}"))
        if q:
            card["question"] = q
        folds.append(card)
    return {"conflicts": pairs, "fold": folds}


# ── buttons ───────────────────────────────────────────────────────────────

def settle_pair(manager, owner: Optional[str], a_id: str, b_id: str, keep: str, *, vector=None) -> Dict[str, Any]:
    """``keep`` a / b / both as one vault job -> resolve_conflict's result + ``undo`` {jobs}."""
    from src.memory import dedupe
    from src.vault import history as vault_history
    job = f"{C.MEMORY_CONFLICT_UNDO_PREFIX}{uuid.uuid4().hex[:12]}"
    with vault_history.actor("user", job=job, reason="settle memory conflict"):
        out = dedupe.resolve_conflict(manager, owner, a_id, b_id, keep, vector=vector)
    _close_questions(owner, [(a_id, f"conflict:{b_id}"), (b_id, f"conflict:{a_id}")])
    return {**out, "undo": {"jobs": [job], "pair": {"a": a_id, "b": b_id}}}


def settle_fold(manager, owner: Optional[str], memory_id: str, keep: str, *, vector=None) -> Dict[str, Any]:
    """Fold card button. ``page``: memory to the Trash (Undo = Trash restore); ``memory`` / ``later``: vault
    jobs (the page write and the memory change) -> ``undo`` {jobs} or {trash}."""
    from src.organise import fold as organise_fold
    from src.vault import history as vault_history
    job = f"{C.MEMORY_CONFLICT_UNDO_PREFIX}{uuid.uuid4().hex[:12]}"
    path = ""
    for e in manager.load(owner=owner):
        if e.get("id") == memory_id and isinstance(e.get(organise_fold.CONFLICT_KEY), dict):
            path = str(e[organise_fold.CONFLICT_KEY].get("path") or "")
    with vault_history.actor("user", job=job, reason="settle fold conflict"):
        out = organise_fold.resolve_conflict(owner, memory_id, keep, manager=manager, vector=vector)
    _close_questions(owner, [(memory_id, f"fold:{path}")])
    if keep == "page":
        return {**out, "undo": {"trash": {"source": "memories", "id": memory_id}}}
    return {**out, "undo": {"jobs": [j for j in (out.get("job"), job) if j]}}


def undo(owner: Optional[str], jobs: List[str], *, manager=None, pair: Optional[Dict[str, Any]] = None
         ) -> Dict[str, int]:
    """Undo button jobs (newest first). Only jobs this module names. ``pair`` {a, b}: flagged as a conflict again
    when both are back (the flag lives on the index row, outside the page history)."""
    from src.data import housekeeping_runs as hr
    from src.vault import memories as vault_memories
    total = {"undone": 0, "conflicts": 0}
    for job in reversed([str(j) for j in jobs or []]):
        if not _JOB.match(job):
            raise ValueError("Unknown change.")
        got = hr._undo_step(owner, {"op": "vault_job", "owner": vault_memories._owner_key(owner) or "", "job": job,
                                    "reindex": "memory"})
        total["undone"] += int(got.get("undone") or 0)
        total["conflicts"] += int(got.get("conflicts") or 0)
    if manager is not None and isinstance(pair, dict) and _reflag(manager, owner, str(pair.get("a") or ""),
                                                                 str(pair.get("b") or "")):
        total["undone"] = max(total["undone"], 1)
    return total


def _reflag(manager, owner: Optional[str], a_id: str, b_id: str) -> bool:
    from src.memory import dedupe
    from src.memory.store import MEMORY_STORE_LOCK
    with MEMORY_STORE_LOCK:
        entries = manager.load_all_for_update()
        mine = {e.get("id"): e for e in dedupe._live(entries, owner)}
        a, b = mine.get(a_id), mine.get(b_id)
        if a is None or b is None:
            return False
        for x, y in ((a, b), (b, a)):
            ok = [i for i in x.get(dedupe.CONFLICT_OK_KEY) or [] if i != y.get("id")]
            if ok:
                x[dedupe.CONFLICT_OK_KEY] = ok
            else:
                x.pop(dedupe.CONFLICT_OK_KEY, None)
        if b_id not in (a.get(dedupe.CONFLICT_KEY) or []) and a_id not in (b.get(dedupe.CONFLICT_KEY) or []):
            a.setdefault(dedupe.CONFLICT_KEY, []).append(b_id)
        manager.save(entries)
    return True


def _close_questions(owner: Optional[str], keys) -> None:
    """Pending item questions about a pair / fold settled by a button."""
    import time
    from core.database import ItemQuestion
    from src.items import questions as iq
    try:
        with iq._LOCK:
            db = iq._db()
            try:
                n = 0
                for item_id, key in keys:
                    for r in db.query(ItemQuestion).filter(ItemQuestion.owner == iq._owner(owner),
                                                           ItemQuestion.item_type == "memory",
                                                           ItemQuestion.item_id == str(item_id),
                                                           ItemQuestion.key == key,
                                                           ItemQuestion.status == "pending").all():
                        r.status, r.answer, r.updated_at = "answered", "settled in Memory", time.time()
                        n += 1
                if n:
                    db.commit()
            finally:
                db.close()
        iq._settle(iq._owner(owner))
    except Exception:
        logger.debug("conflict questions not closed", exc_info=True)


# ── in the user's words ───────────────────────────────────────────────────

async def answer(manager, owner: Optional[str], *, a: str = "", b: str = "", fold: str = "",
                 option: Optional[str] = None, text: Optional[str] = None, call=None) -> Dict[str, Any]:
    """One answer round about a pair (``a``, ``b``) or a fold card (``fold`` = memory id): the item question of
    that conflict (made now when the scan has not asked it) answered through Tell / Ask. -> items.questions.answer
    result (``question`` pending with ``followup`` = asked back). KeyError = conflict gone."""
    from src.items import questions as iq
    from src.memory import dedupe
    from src.organise import fold as organise_fold
    entries = manager.load(owner=owner)
    by_id = {e.get("id"): e for e in entries if isinstance(e, dict)}
    if fold:
        m = by_id.get(fold)
        f = next((c for c in organise_fold.conflicts(owner, entries) if c["id"] == fold), None)
        if m is None or f is None:
            raise KeyError("no such conflict")
        cand = iq.fold_candidate(m, f)
    else:
        pair = next((p for p in dedupe.conflicts(entries, owner)
                     if {p["a"]["id"], p["b"]["id"]} == {a, b}), None)
        if pair is None:
            raise KeyError("no such conflict")
        cand = iq.conflict_candidate(by_id[pair["a"]["id"]], by_id[pair["b"]["id"]])
    q = iq.ensure(owner, cand)
    return await iq.answer(owner, q["id"], option=option, text=text, call=call)
