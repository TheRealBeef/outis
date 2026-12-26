"""Knowledge shown / used per turn.

Shown: one row per item put in the turn's context (memory atoms, wiki sections, related pages, matched /
injected how-tos, entities, always-on rule lines), tagged on the context message as ``_shown`` and recorded
once the turn id exists. The per-turn skills index is a catalog: not shown.
Used: the agent opened the item (``find_wiki read``, ``find_entities get``, ``manage_skills view``,
``request_tools {"skills"}``) or its handle appears in the answer or a tool call argument: ``[m:<id8>]``,
``[[Page#Heading]]`` (the wiki's own link parse), ``#entity-<id>`` / ``entity:<id>`` and ``#skill-<name>``
links, a skill name in backticks in the answer, or an argument value equal to the id / name. Exact handles
only; bare words never count. One row per (turn, item, event): a re-read counts once per turn. Hidden
reasoning is never checked.

Always on; incognito turns are muted.
"""
from __future__ import annotations

import functools
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote

logger = logging.getLogger(__name__)

KINDS = ("atom", "section", "page", "howto", "entity", "rule")
SHOWN_VIAS = ("always", "recall", "pick", "related", "index", "injection")
USED_VIAS = ("read", "cite", "arg", "view", "view_ref", "request_tools", "invoke")
_SKILL_EVENT = {"howto": "shown", "injection": "shown", "view": "used", "view_ref": "used",
                "request_tools": "used", "invoke": "used"}
_ID8 = 8
_LOCK = threading.Lock()
_last_prune = 0.0
_MUTED: Dict[str, float] = {}
_MUTE_KEEP_S = 86400
_LISTED: "OrderedDict[tuple, List[str]]" = OrderedDict()
_LISTED_MAX = 256


def mute(turn: str) -> None:
    """No rows for ``turn`` (incognito)."""
    turn = str(turn or "")
    if not turn:
        return
    now = time.time()
    with _LOCK:
        for t, ts in list(_MUTED.items()):
            if now - ts > _MUTE_KEEP_S:
                _MUTED.pop(t, None)
        _MUTED[turn] = now


def muted(turn: str) -> bool:
    return str(turn or "") in _MUTED


# ── shown rows from context messages ──────────────────────────────────────

def tokens(text: Any) -> int:
    """~Tokens ``text`` takes in a prompt (chars / KNOWLEDGE_COST_CHARS_PER_TOKEN, rounded up)."""
    from src.constants import KNOWLEDGE_COST_CHARS_PER_TOKEN
    n = len(str(text or ""))
    return -(-n // KNOWLEDGE_COST_CHARS_PER_TOKEN) if n else 0


def _row(kind: str, item: Any, via: str, handle: Any = "", cost: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """One row; ``cost`` = ~tokens the item's text took (shown rows)."""
    item = str(item or "").strip()
    if not item or kind not in KINDS:
        return None
    out: Dict[str, Any] = {"kind": kind, "item": item, "via": via, "handle": str(handle or "")}
    if cost is not None:
        out["cost"] = int(cost)
    return out


def atom_rows(memories: Iterable[Dict[str, Any]], via: str) -> List[Dict[str, str]]:
    from src.memory.context import format_memory_line
    out = []
    for m in memories or ():
        mid = str((m or {}).get("id") or "")
        r = _row("atom", mid, via, f"m:{mid[:_ID8]}", tokens(format_memory_line(m)) if mid else None)
        if r:
            out.append(r)
    return out


def _citation_inner(citation: str) -> str:
    text = str(citation or "").strip()
    return text[2:-2] if text.startswith("[[") and text.endswith("]]") else text


def section_rows(hits: Iterable[Dict[str, Any]], via: str = "recall") -> List[Dict[str, str]]:
    from src.vault.recall import hit_line
    out = []
    for h in hits or ():
        pid = str((h or {}).get("id") or "")
        if not pid:
            continue
        r = _row("section", f"{pid}#{h.get('heading') or ''}", via, _citation_inner(h.get("citation") or ""),
                 tokens(hit_line(h)))
        if r:
            out.append(r)
    return out


def entity_rows(ids: Iterable[Any], via: str) -> List[Dict[str, str]]:
    return [r for r in (_row("entity", i, via, i) for i in ids or ()) if r]


def related_rows(items: Iterable[Dict[str, Any]]) -> List[Dict[str, str]]:
    out = []
    for i in items or ():
        kind = "entity" if i.get("kind") == "entity" else "page"
        r = _row(kind, i.get("id"), "related", i.get("handle") or (i.get("id") if kind == "entity" else ""))
        if r:
            out.append(r)
    return out


def tag(msg: Optional[Dict[str, Any]], rows: List[Dict[str, str]]) -> Optional[Dict[str, Any]]:
    """``msg`` with ``_shown`` rows (None stays None)."""
    if msg is not None and rows:
        msg["_shown"] = list(rows)
    return msg


def shown_in(messages: Iterable[Any]) -> List[Dict[str, str]]:
    """``_shown`` rows of ``messages``, first per (kind, item)."""
    out, seen = [], set()
    for m in messages or ():
        if not isinstance(m, dict):
            continue
        for r in m.get("_shown") or ():
            key = (r.get("kind"), r.get("item"))
            if key not in seen:
                seen.add(key)
                out.append(dict(r))
    return out


# ── storage ───────────────────────────────────────────────────────────────

def _session():
    from core import database
    sess = database.SessionLocal()
    try:
        database.ensure_tables(sess, database.KnowledgeUse)
    except Exception:
        sess.close()
        raise
    return sess


def _owner(owner: Any) -> str:
    return str(owner or "").strip()


def _insert(sess, values: Dict[str, Any]) -> bool:
    """Insert one row; False when the (turn, item, event) row exists."""
    from core.database import KnowledgeUse
    if sess.get_bind().dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
        res = sess.execute(insert(KnowledgeUse).values(**values).on_conflict_do_nothing())
        return bool(res.rowcount)
    from sqlalchemy.exc import IntegrityError
    try:
        with sess.begin_nested():
            sess.add(KnowledgeUse(**values))
        return True
    except IntegrityError:
        return False


def _insert_many(sess, rows: List[Dict[str, Any]]) -> int:
    """Insert rows, skipping existing (turn, item, event) ones; rows added."""
    from core.database import KnowledgeUse
    if sess.get_bind().dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
        res = sess.connection().execute(insert(KnowledgeUse.__table__).on_conflict_do_nothing(), rows)
        return max(0, int(res.rowcount or 0))
    return sum(1 for values in rows if _insert(sess, values))


def _prune(sess, now: float) -> None:
    global _last_prune
    if now - _last_prune < 3600:
        return
    from core.database import KnowledgeUse
    from src.constants import KNOWLEDGE_USES_KEEP_DAYS
    _last_prune = now
    sess.query(KnowledgeUse).filter(KnowledgeUse.ts < now - KNOWLEDGE_USES_KEEP_DAYS * 86400) \
        .delete(synchronize_session=False)


def _write(owner, session: str, turn: str, rows: Iterable[Dict[str, str]], event: str) -> int:
    session, turn = str(session or ""), str(turn or "")
    rows = [r for r in rows or () if r and r.get("kind") in KINDS and r.get("item")]
    if not turn or not rows or muted(turn):
        return 0
    now = time.time()
    new_atoms: List[str] = []
    howtos: List[Tuple[str, str]] = []
    n = 0
    try:
        sess = _session()
        try:
            db_key = str(getattr(sess.get_bind(), "url", ""))
            plain, tracked = [], []
            for r in rows:
                values = {"owner": _owner(owner), "session": session, "turn": turn, "kind": r["kind"],
                          "item": str(r["item"])[:300], "event": event, "via": str(r.get("via") or "")[:40],
                          "handle": str(r.get("handle") or "")[:300] or None, "ts": now,
                          "cost": int(r["cost"]) if event == "shown" and r.get("cost") is not None else None}
                needs_row = r["kind"] == "howto" or (event == "used" and r["kind"] == "atom")
                (tracked if needs_row else plain).append((r, values))
            if plain:
                n += _insert_many(sess, [v for _r, v in plain])
            for r, values in tracked:
                if _insert(sess, values):
                    n += 1
                    if event == "used" and r["kind"] == "atom":
                        new_atoms.append(r["item"])
                    if r["kind"] == "howto":
                        howtos.append((values["item"], values["via"]))
            _prune(sess, now)
            sess.commit()
        finally:
            sess.close()
    except Exception as exc:
        logger.warning("Knowledge uses: %s rows not recorded: %s", event, exc)
        return 0
    if howtos:
        _howto_note(db_key, _owner(owner), turn, event, howtos, now)
    if new_atoms:
        try:
            from src.vault import memories as vault_memories
            vault_memories.bump_used(new_atoms)
        except Exception as exc:
            logger.debug("memory used count not bumped: %s", exc)
    return n


def record_shown(owner, session: str, turn: str, rows: Iterable[Dict[str, str]]) -> int:
    """Shown rows for one turn. Never raises; returns rows added."""
    return _write(owner, session, turn, rows, "shown")


def record_used(owner, session: str, turn: str, rows: Iterable[Dict[str, str]]) -> int:
    """Used rows for one turn (first per item counts). Never raises; returns rows added."""
    return _write(owner, session, turn, rows, "used")


def turn_rows(owner, session: str, turn: str, event: Optional[str] = None) -> List[Dict[str, str]]:
    from core.database import KnowledgeUse
    try:
        sess = _session()
        try:
            q = sess.query(KnowledgeUse).filter(KnowledgeUse.owner == _owner(owner),
                                                KnowledgeUse.session == str(session or ""),
                                                KnowledgeUse.turn == str(turn or ""))
            if event:
                q = q.filter(KnowledgeUse.event == event)
            return [{"kind": r.kind, "item": r.item, "event": r.event, "via": r.via, "handle": r.handle or ""}
                    for r in q.order_by(KnowledgeUse.pk).all()]
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("knowledge uses not read: %s", exc)
        return []


def stats(owner, kind: str, items: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, int]]:
    """{item: {"shown": turns, "used": turns}} over the kept window."""
    from core.database import KnowledgeUse
    from sqlalchemy import func
    out: Dict[str, Dict[str, int]] = {}
    try:
        sess = _session()
        try:
            q = sess.query(KnowledgeUse.item, KnowledgeUse.event, func.count()).filter(
                KnowledgeUse.owner == _owner(owner), KnowledgeUse.kind == kind)
            if items is not None:
                q = q.filter(KnowledgeUse.item.in_([str(i) for i in items]))
            for item, event, n in q.group_by(KnowledgeUse.item, KnowledgeUse.event).all():
                out.setdefault(item, {"shown": 0, "used": 0})[event] = int(n)
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("knowledge use stats not read: %s", exc)
    return out


TURN_MARKS_HOOK = "knowledge.turn_marks"


def corrected(owner, kind: str, items: Optional[Iterable[str]] = None) -> Dict[str, int]:
    """{item: turns that showed or used it and then got a correction signal (deny / stop / regenerate / edit /
    tool failure, ``skill_turn_marks``)} over the marks' kept window; items with none left out."""
    from core.database import KnowledgeUse
    from src.constants import SKILL_REVIEW_SIGNALS, SKILL_TURN_MARKS_KEEP_DAYS
    from core import hooks
    got = hooks.run(TURN_MARKS_HOOK, owner, time.time() - SKILL_TURN_MARKS_KEEP_DAYS * 86400, SKILL_REVIEW_SIGNALS)
    marks = got[0] if got else []
    hit = {(m["session"], m["turn"]) for m in marks}
    if not hit:
        return {}
    turns = sorted({t for _s, t in hit})
    seen: Dict[str, set] = {}
    try:
        sess = _session()
        try:
            for i in range(0, len(turns), 500):
                q = sess.query(KnowledgeUse.item, KnowledgeUse.session, KnowledgeUse.turn).filter(
                    KnowledgeUse.owner == _owner(owner), KnowledgeUse.kind == kind,
                    KnowledgeUse.turn.in_(turns[i:i + 500]))
                if items is not None:
                    q = q.filter(KnowledgeUse.item.in_([str(x) for x in items]))
                for item, session, turn in q.all():
                    if (session, turn) in hit:
                        seen.setdefault(item, set()).add((session, turn))
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("knowledge use outcomes not read: %s", exc)
        return {}
    return {k: len(v) for k, v in seen.items()}


def costs(owner, kind: str, items: Optional[Iterable[str]] = None) -> Dict[str, int]:
    """{item: ~tokens per turn it was shown (mean of its shown rows' cost)} over the kept window; items never
    costed left out."""
    from core.database import KnowledgeUse
    from sqlalchemy import func
    out: Dict[str, int] = {}
    try:
        sess = _session()
        try:
            q = sess.query(KnowledgeUse.item, func.avg(KnowledgeUse.cost)).filter(
                KnowledgeUse.owner == _owner(owner), KnowledgeUse.kind == kind, KnowledgeUse.event == "shown",
                KnowledgeUse.cost.isnot(None))
            if items is not None:
                q = q.filter(KnowledgeUse.item.in_([str(i) for i in items]))
            for item, avg in q.group_by(KnowledgeUse.item).all():
                out[item] = int(round(float(avg or 0)))
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("knowledge use costs not read: %s", exc)
    return out


def outcomes(owner, kind: str, items: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, int]]:
    """{item: {"shown", "used", "corrected", "tokens"}}: :func:`stats` joined with :func:`corrected` and
    :func:`costs` (tokens = ~per shown turn)."""
    items = None if items is None else [str(i) for i in items]
    blank = {"shown": 0, "used": 0, "corrected": 0, "tokens": 0}
    out = {k: {**blank, **v} for k, v in stats(owner, kind, items).items()}
    for item, n in corrected(owner, kind, items).items():
        out.setdefault(item, dict(blank))["corrected"] = n
    for item, n in costs(owner, kind, items).items():
        out.setdefault(item, dict(blank))["tokens"] = n
    return out


def span(owner, kind: str, items: Iterable[str]) -> Dict[str, Dict[str, float]]:
    """{item: {"first_shown": ts, "last_used": ts or 0}} over the kept window (items never shown left out)."""
    from core.database import KnowledgeUse
    from sqlalchemy import func
    items = [str(i) for i in items or ()]
    out: Dict[str, Dict[str, float]] = {}
    if not items:
        return out
    try:
        sess = _session()
        try:
            q = sess.query(KnowledgeUse.item, KnowledgeUse.event, func.min(KnowledgeUse.ts), func.max(KnowledgeUse.ts)) \
                .filter(KnowledgeUse.owner == _owner(owner), KnowledgeUse.kind == kind, KnowledgeUse.item.in_(items)) \
                .group_by(KnowledgeUse.item, KnowledgeUse.event)
            for item, event, lo, hi in q.all():
                row = out.setdefault(item, {"first_shown": 0.0, "last_used": 0.0})
                if event == "shown":
                    row["first_shown"] = float(lo or 0)
                elif event == "used":
                    row["last_used"] = float(hi or 0)
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("knowledge use span not read: %s", exc)
    return {k: v for k, v in out.items() if v["first_shown"]}


def used_pages(owner) -> Optional[set]:
    """Wiki page ids a chat used (section or page) in the kept window; None when nothing was recorded yet."""
    from core.database import KnowledgeUse
    try:
        sess = _session()
        try:
            base = sess.query(KnowledgeUse.item).filter(KnowledgeUse.owner == _owner(owner),
                                                        KnowledgeUse.kind.in_(("section", "page")))
            if base.first() is None:
                return None
            rows = base.filter(KnowledgeUse.event == "used").distinct().all()
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("knowledge use not read: %s", exc)
        return None
    return {str(r[0]).split("#", 1)[0] for r in rows}


_HOWTO_CACHE: Dict[str, Any] = {}
_HOWTO_TTL_S = 30


def _howto_engaged(event: str, via: str) -> bool:
    """A skill counts as run in a turn: used (opened / cited / invoked) or its body activated."""
    return event == "used" or via == "injection"


def skill_usage() -> Dict[Tuple[str, str], Dict[str, Any]]:
    """{(owner, skill name): {shown, used, last_used, used_ts}} over the kept window (cached briefly).
    ``used`` counts turns that ran it (:func:`_howto_engaged`)."""
    now = time.time()
    from core.database import KnowledgeUse
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    try:
        sess = _session()
        try:
            db_key = str(getattr(sess.get_bind(), "url", ""))
            got = _HOWTO_CACHE.get(db_key)
            if got is not None and now - got[0] < _HOWTO_TTL_S:
                return got[1]
            rows = sess.query(KnowledgeUse.owner, KnowledgeUse.item, KnowledgeUse.turn, KnowledgeUse.event,
                              KnowledgeUse.via, KnowledgeUse.ts).filter(KnowledgeUse.kind == "howto").all()
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("skill usage not read: %s", exc)
        return out
    turns: Dict[Tuple[str, str], Dict[str, Dict[str, Any]]] = {}
    for owner, item, turn, event, via, ts in rows:
        _turn_add(turns, (owner or "", item), turn, event, via, ts)
    for key, by_turn in turns.items():
        out[key] = _usage_of(by_turn)
    with _LOCK:
        _HOWTO_CACHE[db_key] = (now, out, turns)
    return out


def _turn_add(turns, key: Tuple[str, str], turn: str, event: str, via: str, ts: Any) -> None:
    t = turns.setdefault(key, {}).setdefault(turn, {"shown": False, "used": False, "ts": 0.0})
    t["shown"] = True
    t["used"] = t["used"] or _howto_engaged(event, via)
    t["ts"] = max(t["ts"], float(ts or 0))


def _usage_of(by_turn: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    used_ts = sorted(t["ts"] for t in by_turn.values() if t["used"])
    return {"shown": len(by_turn), "used": len(used_ts), "last_used": int(used_ts[-1]) if used_ts else None,
            "used_ts": used_ts}


def _howto_note(db_key: str, owner: str, turn: str, event: str, rows: Iterable[Tuple[str, str]], ts: float) -> None:
    """New how-to rows into the cached :func:`skill_usage` (no rescan)."""
    with _LOCK:
        got = _HOWTO_CACHE.get(db_key)
        if got is None:
            return
        _at, out, turns = got
        for item, via in rows:
            key = (owner, item)
            _turn_add(turns, key, turn, event, via, ts)
            out[key] = _usage_of(turns[key])


def skills_in_turn(owner, session: str, turn: str) -> List[str]:
    """Skill names a turn ran (opened, cited, invoked or body activated), first first."""
    names: List[str] = []
    for r in turn_rows(owner, session, turn):
        if r["kind"] == "howto" and _howto_engaged(r["event"], r["via"]) and r["item"] not in names:
            names.append(r["item"])
    return names


def skills_between(owner, session: str, t0: float, t1: float) -> List[str]:
    """Skill names ``session`` ran with t0 <= ts < t1, first first."""
    from core.database import KnowledgeUse
    hi = t1 if t1 != float("inf") else 1e18
    try:
        sess = _session()
        try:
            rows = sess.query(KnowledgeUse.item, KnowledgeUse.event, KnowledgeUse.via).filter(
                KnowledgeUse.owner == _owner(owner), KnowledgeUse.session == str(session or ""),
                KnowledgeUse.kind == "howto", KnowledgeUse.ts >= float(t0), KnowledgeUse.ts < float(hi)
            ).order_by(KnowledgeUse.ts, KnowledgeUse.pk).all()
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("skill uses not read: %s", exc)
        return []
    out: List[str] = []
    for item, event, via in rows:
        if _howto_engaged(event, via) and item not in out:
            out.append(item)
    return out


def rename_skill(owner, old: str, new: str) -> int:
    """Skill rename keeps its counts."""
    from core.database import KnowledgeUse
    try:
        sess = _session()
        try:
            n = sess.query(KnowledgeUse).filter(KnowledgeUse.owner == _owner(owner), KnowledgeUse.kind == "howto",
                                                KnowledgeUse.item == str(old)).update(
                {KnowledgeUse.item: str(new), KnowledgeUse.handle: str(new)}, synchronize_session=False)
            sess.commit()
        finally:
            sess.close()
    except Exception as exc:
        logger.debug("skill uses not renamed: %s", exc)
        return 0
    _HOWTO_CACHE.clear()
    return int(n or 0)


def purge_owner(owner) -> int:
    from core.database import KnowledgeUse
    _HOWTO_CACHE.clear()
    owner = _owner(owner)
    if not owner:
        return 0
    sess = _session()
    try:
        n = sess.query(KnowledgeUse).filter(KnowledgeUse.owner == owner).delete(synchronize_session=False)
        sess.commit()
        return int(n or 0)
    finally:
        sess.close()


# ── used hooks (run under the turn's request authority) ───────────────────

def _turn() -> Optional[Tuple[str, str, str]]:
    from src.vault.history import request_turn
    return request_turn()


def _same_heading(shown: str, read: str) -> bool:
    """Shown section heading (path ``A > B`` or last part) vs the read ``heading``, case-insensitive."""
    shown, read = shown.strip().lower(), read.strip().lower()
    return bool(read) and (shown == read or shown.rsplit(">", 1)[-1].strip() == read)


def on_page_read(page_id: str, heading: str = "") -> int:
    """``find_wiki read``: the page or section, plus this turn's shown rows on it."""
    t = _turn()
    pid = str(page_id or "")
    if t is None or not pid:
        return 0
    heading = str(heading or "").strip().lstrip("#").strip()
    rows = [_row("section", f"{pid}#{heading}", "read")] if heading else [_row("page", pid, "read")]
    for r in turn_rows(*t, event="shown"):
        if r["kind"] == "page" and r["item"] == pid:
            rows.append(_row("page", pid, "read"))
        elif r["kind"] == "section" and r["item"].startswith(pid + "#") and (
                not heading or _same_heading(r["item"][len(pid) + 1:], heading)):
            rows.append(_row("section", r["item"], "read"))
    return record_used(*t, rows)


def on_entity_read(entity_id: str) -> int:
    """``find_entities get``."""
    t = _turn()
    if t is None or not entity_id:
        return 0
    return record_used(*t, [_row("entity", entity_id, "read")])


def on_skills(names: Iterable[str], via: str, *, owner=None, session: Optional[str] = None,
              turn: Optional[str] = None, costs: Optional[Dict[str, int]] = None) -> int:
    """Skill turn record (``record_used_in_turn``) as how-to shown / used rows; ``index`` only lists.
    ``costs``: {name: ~tokens its line / body took} for shown rows."""
    if via == "index":
        _listed(owner, session, turn, names)
        return 0
    event = _SKILL_EVENT.get(via)
    if event is None:
        return 0
    row_via = "recall" if via == "howto" else via  # how-to line = recall channel; activated body = injection
    rows = [r for r in (_row("howto", n, row_via, n, (costs or {}).get(n)) for n in names or ()) if r]
    return _write(owner, session or "", turn or "", rows, event)


def on_skills_soon(names: Iterable[str], via: str, *, owner=None, session=None, turn=None,
                   costs: Optional[Dict[str, int]] = None) -> None:
    """:func:`on_skills` off the event loop (prompt assembly runs on it); inline without one. Never raises."""
    try:
        names = [names] if isinstance(names, str) else list(names or [])
        from core.off_loop import fire
        fire(functools.partial(on_skills, names, via, owner=owner, session=session, turn=turn, costs=costs))
    except Exception:
        logger.debug("skill uses not recorded", exc_info=True)


def _strings(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return []


_LINK_PREFIXES = {"entity": ("#entity-", "entity:"), "howto": ("#skill-",)}


def _linked(kind: str, handle: str, text: str) -> bool:
    """``handle`` in a ``#entity-`` / ``entity:`` / ``#skill-`` link (raw or %-encoded)."""
    if not handle or not text:
        return False
    forms = {handle, quote(handle, safe=""), quote(handle, safe="-_.")}
    for prefix in _LINK_PREFIXES.get(kind, ()):
        for form in forms:
            if re.search(re.escape(prefix + form) + r"(?![\w.%-])", text) is not None:
                return True
    return False


def _backticked(handle: str, text: str) -> bool:
    """``handle`` alone in backticks (inline code) in ``text``."""
    return bool(handle and text) and re.search("`" + re.escape(handle) + "`", text) is not None


def _howto_candidates(owner, session: str, turn: str, shown: Iterable[Dict[str, str]]) -> List[Dict[str, str]]:
    """Skills listed to this turn (catalog, not shown) that a cite / argument may still use."""
    have = {r.get("item") for r in shown or () if r.get("kind") == "howto"}
    with _LOCK:
        names = list(_LISTED.get((_owner(owner), str(session or ""), str(turn or ""))) or ())
    return [r for r in (_row("howto", n, "index", n) for n in names if n not in have) if r]


def _listed(owner, session: Optional[str], turn: Optional[str], names: Iterable[str]) -> None:
    """Remember the turn's skills index (catalog) for cite / argument matching."""
    if not turn:
        return
    key = (_owner(owner), str(session or ""), str(turn))
    with _LOCK:
        got = _LISTED.setdefault(key, [])
        got.extend(str(n) for n in names or () if n and str(n) not in got)
        _LISTED.move_to_end(key)
        while len(_LISTED) > _LISTED_MAX:
            _LISTED.popitem(last=False)


def cited(shown: Iterable[Dict[str, str]], text: str = "", values: Iterable[str] = ()) -> List[Dict[str, str]]:
    """Shown rows whose handle ``text`` cites or ``values`` (tool argument strings) carry exactly.
    A skill also counts when ``text`` (the answer) holds its name in backticks."""
    from src.vault.store import parse_links
    values = [str(v) for v in values or () if isinstance(v, str)]
    exact = {v.strip() for v in values}
    blob = "\n".join([str(text or ""), *values])
    links = {(lk["target"].lower(), (lk.get("heading") or "").lower()) for lk in parse_links(blob)} if "[[" in blob else set()
    targets = {t for t, _h in links}
    out = []
    for r in shown or ():
        handle, kind = str(r.get("handle") or ""), r.get("kind")
        hit = False
        if kind == "atom":
            mid = str(r.get("item") or "")
            hit = bool(handle) and handle in blob or mid in exact or mid[:_ID8] in exact
        elif kind == "section" and handle:
            page, _, head = handle.partition("#")
            hit = (page.lower(), head.lower()) in links or (page.lower(), "") in links
        elif kind == "page" and handle:
            hit = handle.lower() in targets
        elif kind in ("entity", "howto") and handle:
            hit = handle in exact or _linked(kind, handle, blob) or (kind == "howto" and _backticked(handle, str(text or "")))
        if hit:
            out.append(r)
    return out


def on_rule_checked(items: Iterable[str]) -> int:
    """The rule-check gate judged a call against these rule lines (held or allowed): each is ``used`` (via
    ``arg``) in this turn."""
    t = _turn()
    if t is None:
        return 0
    return record_used(*t, [r for r in (_row("rule", i, "arg") for i in items or ()) if r])


def on_tool_call(tool: Any, content: Any) -> int:
    """A tool call's argument strings carrying a shown handle."""
    t = _turn()
    if t is None:
        return 0
    try:
        args = json.loads(content) if isinstance(content, str) else content
    except (TypeError, ValueError):
        args = content
    values = _strings(args)
    if not values:
        return 0
    shown = turn_rows(*t, event="shown")
    shown = shown + _howto_candidates(*t, shown)
    hits = cited(shown, values=values) if shown else []
    return record_used(*t, [_row(r["kind"], r["item"], "arg") for r in hits])


def on_answer(owner, session: str, turn: str, text: str) -> int:
    """The visible answer citing shown handles."""
    if not turn or not text:
        return 0
    shown = turn_rows(owner, session, turn, event="shown")
    shown = shown + _howto_candidates(owner, session, turn, shown)
    hits = cited(shown, text=text) if shown else []
    return record_used(owner, session, turn, [_row(r["kind"], r["item"], "cite") for r in hits])
