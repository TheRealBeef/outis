"""Automatic Trust triage. Two outcomes: trusted automatically or flagged.

Trusted = the user's Mark trusted path (each store's own trust record), tagged ``by = auto``. Rows are
TrustMark store "triage": ``trusted`` (prev.by = "auto", mark_id = store mark), ``flagged``, ``tried``
(unreadable answers), ``passed`` (scan mode: clean, left for the user), ``kept`` (chats: scan clean, outside
mark kept).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from core.jsonutil import loads_or
from src.trust import review as R
from src.settings.read import setting, setting_bool

logger = logging.getLogger(__name__)

FLAGGED = "flagged"
TRIED = "tried"
TRUSTED = "trusted"
PASSED = "passed"
KEPT = "kept"
AUTO = R.AUTO_BY
FLAG_VERSION = 2
_SUMMARY: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_RUNNING: Dict[str, bool] = {}


def mode() -> str:
    from src.constants import TRUST_TRIAGE_DEFAULT_MODE, TRUST_TRIAGE_MODES
    try:
        value = str(setting("trust_triage") or "").strip().lower()
    except Exception:
        value = TRUST_TRIAGE_DEFAULT_MODE
    return value if value in TRUST_TRIAGE_MODES else TRUST_TRIAGE_DEFAULT_MODE


def strip_on() -> bool:
    from src.constants import TRUST_TRIAGE_DEFAULT_STRIP
    return setting_bool("trust_triage_strip")


def _rows(owner: Any) -> List[Any]:
    sess = R._db()
    try:
        rows = (sess.query(R.TrustMark).filter(R.TrustMark.owner == str(owner or ""), R.TrustMark.store == "triage")
                .order_by(R.TrustMark.at.asc()).all())
        for r in rows:
            sess.expunge(r)
        return rows
    finally:
        sess.close()


def _prev(row) -> Dict[str, Any]:
    return loads_or(row.prev, {})


def _auto(row) -> bool:
    return _prev(row).get("by") == AUTO


def _history(owner: Any) -> Dict[str, Dict[str, Any]]:
    """Per "store:id": user-touched fps, undone auto fps, live flag, tries per fp, passed fps."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in _rows(owner):
        h = out.setdefault(r.item_id, {"user": set(), "undone_auto": set(), "flag": None, "tries": {},
                                       "passed": set()})
        auto = _auto(r)
        if r.action in R.QUEUE_ACTIONS and not auto:
            h["user"].add(r.fp or "")
        elif r.action in (KEPT, TRUSTED) and auto and r.undone_at is not None and r.ref != "v2":
            h["undone_auto"].add(r.fp or "")
        elif r.action == FLAGGED and r.undone_at is None and _prev(r).get("v") == FLAG_VERSION:
            h["flag"] = r
        elif r.action == TRIED and r.undone_at is None:
            h["tries"][r.fp or ""] = int(_prev(r).get("n") or 0)
        elif r.action == PASSED and r.undone_at is None:
            h["passed"].add(r.fp or "")
    return out


def _skip(item: Dict[str, Any], hist: Dict[str, Any], state: Dict[str, Any], scan_mode: bool) -> bool:
    if not R._queue_open(item, state):
        return True
    h = hist.get(R._key_of(item))
    if not h:
        return False
    fp = item.get("fp") or ""
    flag = h["flag"]
    return (fp in h["user"] or fp in h["undone_auto"] or (flag is not None and (flag.fp or "") == fp)
            or (scan_mode and fp in h["passed"]))


def _conflict_reason(owner: Any, item: Dict[str, Any]) -> Optional[str]:
    manager = R._MANAGERS.get("memory_manager")
    if item["store"] != "memory" or manager is None:
        return None
    for p in manager.open_conflicts(R._memory_owner(owner)):
        for me, other in ((p["a"], p["b"]), (p["b"], p["a"])):
            if str(me.get("id")) == item["id"]:
                return f"contradicts a memory: {' '.join(str(other.get('text') or '').split())[:120]}"
    return None


def _change_reason(owner: Any, item: Dict[str, Any], text: str) -> Optional[str]:
    try:
        diff = R._diff_since_trusted(owner, item, text, user_only=True)
    except Exception:
        logger.debug("triage: diff not built", exc_info=True)
        return None
    if diff and (diff.get("added") or diff.get("removed")):
        return f"changes text you trusted (+{diff.get('added', 0)} / -{diff.get('removed', 0)} lines)"
    return None


def _record(owner: Any, item: Dict[str, Any], action: str, prev: Dict[str, Any]) -> Dict[str, Any]:
    return R._record_mark(owner, "triage", R._key_of(item), item.get("title") or "", item.get("fp") or "",
                          action=action, prev=prev)


def _end(owner: Any, item_key: str, action: str) -> None:
    sess = R._db()
    try:
        (sess.query(R.TrustMark).filter(R.TrustMark.owner == str(owner or ""), R.TrustMark.store == "triage",
                                        R.TrustMark.item_id == item_key, R.TrustMark.action == action,
                                        R.TrustMark.undone_at.is_(None))
         .update({R.TrustMark.undone_at: R._now()}, synchronize_session=False))
        sess.commit()
    finally:
        sess.close()


def _end_legacy_keeps(owner: Any) -> None:
    sess = R._db()
    try:
        rows = (sess.query(R.TrustMark).filter(R.TrustMark.owner == str(owner or ""), R.TrustMark.store == "triage",
                                               R.TrustMark.action == KEPT, R.TrustMark.undone_at.is_(None),
                                               ~R.TrustMark.item_id.like("chat:%")).all())
        rows = [r for r in rows if _auto(r) and not _prev(r).get("chat")]
        for r in rows:
            r.undone_at = R._now()
            r.ref = "v2"
        if rows:
            sess.commit()
    finally:
        sess.close()


def _keep_chat(owner: Any, item: Dict[str, Any], reason: str) -> Dict[str, Any]:
    _end(owner, R._key_of(item), TRIED)
    return _record(owner, item, KEPT, {"by": AUTO, "reason": reason[:300], "model": "", "chat": True})


def _trust(owner: Any, item: Dict[str, Any], reason: str, model: str) -> Optional[Dict[str, Any]]:
    """Trust via the store's own mark; None when the store refused (changed since, already trusted)."""
    stores = {"memory_manager": R._MANAGERS.get("memory_manager"), "skills_manager": R._MANAGERS.get("skills_manager")}
    try:
        with R.auto_marking(reason, model):
            mark = R.mark(owner, item["store"], item["id"], item.get("fp") or "", **stores)
    except R.TrustError as exc:
        logger.debug("triage: %s not trusted: %s", R._key_of(item), exc)
        return None
    for action in (TRIED, PASSED, FLAGGED):
        _end(owner, R._key_of(item), action)
    return _record(owner, item, TRUSTED, {"by": AUTO, "reason": reason[:300], "model": model,
                                          "mark_id": mark["mark_id"]})


def _flag(owner: Any, item: Dict[str, Any], reasons: List[str]) -> Dict[str, Any]:
    key = R._key_of(item)
    for action in (FLAGGED, TRIED, PASSED):
        _end(owner, key, action)
    return _record(owner, item, FLAGGED, {"by": AUTO, "v": FLAG_VERSION, "reasons": [r[:300] for r in reasons][:5]})


def _finding_reason(res: Dict[str, Any]) -> str:
    stated = [f for f in res.get("findings") or [] if f.get("quote", "").strip() and f.get("why", "").strip()]
    f = stated[0]
    quote = " ".join(f["quote"].split())[:100]
    return f"reviewer ({f['kind']}): {' '.join(f['why'].split())[:160]} — “{quote}”"


async def _verdict(owner: Any, item: Dict[str, Any], text: str, use_model: bool,
                   tries: int) -> Tuple[str, List[str], str]:
    """("trust" | "keep" | "pass" | "flag" | "retry" | "nomodel", reasons, model)."""
    from src.constants import TRUST_TRIAGE_MAX_TRIES, TRUST_TRIAGE_SCAN_ONLY_STORES, TRUST_TRIAGE_USER_ONLY_STORES
    from src.trust.scan import flag_reasons, risk, scan
    R._risk_put(owner, item, risk(scan(text)))
    reasons = flag_reasons(text)
    for check in (_conflict_reason(owner, item), _change_reason(owner, item, text)):
        if check:
            reasons.append(check)
    if reasons:
        return "flag", reasons, ""
    if item["store"] in TRUST_TRIAGE_SCAN_ONLY_STORES:
        return "keep", ["scan clean (chats keep their outside mark)"], ""
    if item["store"] in TRUST_TRIAGE_USER_ONLY_STORES:
        return "flag", ["a skill from outside runs as instructions: only you can trust it"], ""
    if not use_model:
        return "pass", ["scan clean"], ""
    try:
        res = await R.model_check(owner, item["store"], item["id"], memory_manager=R._MANAGERS.get("memory_manager"),
                                  skills_manager=R._MANAGERS.get("skills_manager"), workload="background")
    except R.TrustError as exc:
        if exc.status == 503:
            return "nomodel", [], ""
        res = {"unreadable": True, "summary": str(exc)}
    model = res.get("model") or ""
    if res.get("fp") and res["fp"] != (item.get("fp") or ""):
        return "retry", [], model
    verdict = res.get("verdict")
    if verdict == "flag":
        return "flag", [_finding_reason(res)], model
    if verdict != "clean" or res.get("unreadable"):
        if tries + 1 >= TRUST_TRIAGE_MAX_TRIES:
            return "flag", ["could not be checked: the reviewer's answer was unreadable"], model
        return "retry", [], model
    summary = " ".join(str(res.get("summary") or "").split())[:160]
    return "trust", ["scan clean, reviewer: " + (summary or "nothing aimed at an agent")], model


async def _strip(owner: Any, item: Dict[str, Any], text: str) -> Tuple[Dict[str, Any], str, int]:
    """Hidden carriers removed in the store (setting on); re-read item."""
    if not strip_on():
        return item, text, 0
    mm, sm = R._MANAGERS.get("memory_manager"), R._MANAGERS.get("skills_manager")
    try:
        n = await asyncio.to_thread(R.strip_hidden, owner, item, text, memory_manager=mm)
        if not n:
            return item, text, 0
        fresh, text = await asyncio.to_thread(R._detail_pair, owner, item["store"], item["id"], mm, sm)
    except R.TrustError as exc:
        logger.debug("triage: %s not stripped: %s", R._key_of(item), exc)
        return item, text, 0
    except Exception:
        logger.warning("triage: %s not stripped", R._key_of(item), exc_info=True)
        return item, text, 0
    return {**item, **fresh}, text, n


async def run_pass(owner: Any, *, limit: Optional[int] = None) -> Dict[str, Any]:
    """One triage pass for ``owner``; returns counts."""
    from src.constants import TRUST_TRIAGE_PER_PASS
    out = {"trusted": 0, "flagged": 0, "kept": 0, "passed": 0, "retry": 0, "left": 0, "stripped": 0,
           "mode": mode()}
    if out["mode"] == "off":
        return out
    key = str(owner or "")
    if _RUNNING.get(key):
        return out
    _RUNNING[key] = True
    try:
        stores = {"memory_manager": R._MANAGERS.get("memory_manager"),
                  "skills_manager": R._MANAGERS.get("skills_manager")}
        await asyncio.to_thread(_end_legacy_keeps, owner)
        items = await asyncio.to_thread(R.list_items, owner, **stores)
        state = await asyncio.to_thread(R._triage_state, owner)
        hist = await asyncio.to_thread(_history, owner)
        use_model = out["mode"] == "model"
        todo = [i for i in items if not _skip(i, hist, state, not use_model)]
        todo.sort(key=lambda i: i.get("at") or "")
        budget = TRUST_TRIAGE_PER_PASS if limit is None else limit
        flagged: List[Dict[str, Any]] = []
        for it in todo:
            if budget <= 0:
                out["left"] += 1
                continue
            budget -= 1
            try:
                item, text = await asyncio.to_thread(R._detail_pair, owner, it["store"], it["id"],
                                                      stores["memory_manager"], stores["skills_manager"])
            except R.TrustError:
                continue
            if item.get("trusted") or (item.get("fp") or "") != (it.get("fp") or ""):
                continue
            item, text, stripped = await _strip(owner, {**it, **item}, text)
            if stripped:
                out["stripped"] += 1
                if item.get("trusted"):
                    continue
            h = hist.get(R._key_of(item)) or {}
            if stripped and (item.get("fp") or "") in h.get("undone_auto", set()):
                continue
            tries = h.get("tries", {}).get(item.get("fp") or "", 0)
            verdict, reasons, model = await _verdict(owner, item, text, use_model, tries)
            if stripped and verdict == "trust":
                reasons = [f"{stripped} hidden character{'s' if stripped != 1 else ''} removed; " + reasons[0]]
            if verdict == "nomodel" or (verdict == "pass" and out["mode"] == "model"):
                use_model = False
                out["left"] += 1
                continue
            if verdict == "retry":
                _end(owner, R._key_of(item), TRIED)
                await asyncio.to_thread(_record, owner, item, TRIED, {"by": AUTO, "n": tries + 1})
                out["retry"] += 1
            elif verdict == "flag":
                await asyncio.to_thread(_flag, owner, item, reasons)
                flagged.append({**item, "reasons": reasons})
                out["flagged"] += 1
            elif verdict == "keep":
                await asyncio.to_thread(_keep_chat, owner, item, "; ".join(reasons))
                out["kept"] += 1
            elif verdict == "pass":
                await asyncio.to_thread(_end, owner, R._key_of(item), FLAGGED)
                await asyncio.to_thread(_record, owner, item, PASSED, {"by": AUTO, "reason": reasons[0]})
                out["passed"] += 1
            elif await asyncio.to_thread(_trust, owner, item, "; ".join(reasons), model):
                out["trusted"] += 1
        if out["trusted"] or out["flagged"] or out["kept"] or out["stripped"]:
            R.forget_count(owner)
            forget(owner)
            logger.info("trust triage %r: trusted %d, flagged %d, kept %d, retry %d, left %d",
                        key or "(single user)", out["trusted"], out["flagged"], out["kept"], out["retry"], out["left"])
        if flagged:
            await _notify(owner, flagged)
        return out
    finally:
        _RUNNING.pop(key, None)


async def _notify(owner: Any, flagged: List[Dict[str, Any]]) -> None:
    """One notification per pass that flagged something."""
    from src.notify import notifications
    n = len(flagged)
    lines = [f"- {R.STORE_LABELS.get(i['store'], i['store'])}: {i.get('title') or ''} ({(i.get('reasons') or [''])[0]})"[:180]
             for i in flagged[:5]]
    if n > 5:
        lines.append(f"... and {n - 5} more")
    try:
        await notifications.notify("trust_review", f"Trust: {n} item{'s' if n != 1 else ''} flagged",
                                   "\n".join(lines), owner=str(owner or "") or None, ref="trust-flagged",
                                   open="#open=trust")
    except Exception:
        logger.debug("trust triage notification failed", exc_info=True)


def _triage_row(owner: Any, mark_id: str):
    sess = R._db()
    try:
        row = sess.query(R.TrustMark).filter(R.TrustMark.id == str(mark_id or ""),
                                             R.TrustMark.owner == str(owner or "")).first()
        if row is not None:
            sess.expunge(row)
        return row
    finally:
        sess.close()


def after_auto_undo(owner: Any, store_mark) -> None:
    """Store mark triage made was undone: end its row, flag the text (never trusted again)."""
    sess = R._db()
    try:
        rows = (sess.query(R.TrustMark).filter(R.TrustMark.owner == str(owner or ""), R.TrustMark.store == "triage",
                                               R.TrustMark.action == TRUSTED, R.TrustMark.undone_at.is_(None)).all())
        row = next((r for r in rows if _prev(r).get("mark_id") == store_mark.id), None)
        if row is None:
            return
        store, _, item_id = (row.item_id or "").partition(":")
        item = {"store": store, "id": item_id, "title": row.title or "", "fp": row.fp or ""}
        row.undone_at = R._now()
        sess.commit()
    finally:
        sess.close()
    _flag(owner, item, ["you undid its automatic trust"])
    R.forget_count(owner)
    forget(owner)


def undo_auto(owner: Any, mark_id: str) -> Dict[str, Any]:
    """Undo an automatic trust (back to untrusted + flagged) or a chat's automatic keep."""
    row = _triage_row(owner, mark_id)
    if row is None or row.store != "triage" or row.action not in (TRUSTED, KEPT) or not _auto(row):
        raise R.TrustError(404, "No such automatic trust")
    if row.undone_at is not None:
        raise R.TrustError(400, "Already undone")
    stores = {"memory_manager": R._MANAGERS.get("memory_manager"), "skills_manager": R._MANAGERS.get("skills_manager")}
    if row.action == TRUSTED:
        out = R.undo(owner, _prev(row).get("mark_id") or "", **stores)
    else:
        out = R.undo(owner, mark_id)
    R.forget_count(owner)
    forget(owner)
    return out


def auto_results(owner: Any, limit: int = 300) -> List[Dict[str, Any]]:
    """Automatic trusts (and chat keeps), newest first."""
    out = []
    for r in reversed(_rows(owner)):
        if r.action not in (TRUSTED, KEPT) or not _auto(r) or r.ref == "v2":
            continue
        store, _, item_id = (r.item_id or "").partition(":")
        p = _prev(r)
        out.append({"mark_id": r.id, "store": store, "id": item_id, "title": r.title or "", "fp": r.fp or "",
                    "action": r.action, "reason": p.get("reason") or "", "model": p.get("model") or "",
                    "at": R._iso(r.at), "undone_at": R._iso(r.undone_at)})
        if len(out) >= limit:
            break
    return out


def forget(owner: Any) -> None:
    _SUMMARY.pop(str(owner or ""), None)


def summary(owner: Any, *, cached: bool = True) -> Dict[str, Any]:
    """{"flagged": [item + reasons], "open": unflagged open n, "new": new memories n}."""
    from src.constants import TRUST_REVIEW_NEEDS_YOU_TTL
    key = str(owner or "")
    hit = _SUMMARY.get(key)
    if cached and hit is not None and time.monotonic() - hit[0] < TRUST_REVIEW_NEEDS_YOU_TTL:
        return hit[1]
    items = R.list_items(owner, memory_manager=R._MANAGERS.get("memory_manager"),
                         skills_manager=R._MANAGERS.get("skills_manager"), cap=False)
    state = R._triage_state(owner)
    hist = _history(owner)
    flagged, open_n, open_keys = [], 0, set()
    for it in items:
        if not R._queue_open(it, state):
            continue
        k = R._key_of(it)
        open_keys.add(k)
        flag = (hist.get(k) or {}).get("flag")
        if flag is not None and (flag.fp or "") == (it.get("fp") or ""):
            flagged.append({**it, "reasons": _prev(flag).get("reasons") or [], "flagged_at": R._iso(flag.at)})
        else:
            open_n += 1
    try:
        new = [m for m in R.new_memories(owner) if f"memory:{m['id']}" not in open_keys]
    except Exception:
        new = []
    flagged.sort(key=lambda i: i.get("flagged_at") or "", reverse=True)
    data = {"flagged": flagged, "open": open_n, "new": len(new)}
    _SUMMARY[key] = (time.monotonic(), data)
    return data


def _owners() -> List[str]:
    from core.database import Session as ChatRow
    sess = R._db()
    try:
        return sorted({str(o or "") for (o,) in sess.query(ChatRow.owner).distinct().all()})
    finally:
        sess.close()


_LAST_PASS: Dict[str, Tuple[Tuple, float]] = {}


def _mtime(path: str) -> int:
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return 0


def _stamp(owner: Any) -> Tuple:
    """What a pass reads: the Trust item-read generation (listed-area writes, marks, Gallery rows), the
    upload index and workspace provenance ledger files, and the settings."""
    from src.constants import WORKSPACE_PROVENANCE_FILE
    try:
        upload_dir = R._upload_trust()._handler().upload_dir
        uploads = _mtime(os.path.join(upload_dir, "uploads.json"))
    except Exception:
        uploads = -1
    return (R.list_generation(owner), uploads, _mtime(WORKSPACE_PROVENANCE_FILE), mode(), strip_on())


async def _loop_pass(owner: Any) -> None:
    """Skip a pass when nothing it reads changed since a complete one. Daily pass regardless
    (TRUST_TRIAGE_FORCE_SECONDS): a file edited in place on disk (shell, outside tools) moves no stamp."""
    from src.constants import TRUST_TRIAGE_FORCE_SECONDS
    from src.models.interactive_gate import side_model_work
    key = str(owner or "")
    if _RUNNING.get(key):
        return
    stamp = _stamp(owner)
    last = _LAST_PASS.get(key)
    if last is not None and last[0] == stamp and time.monotonic() - last[1] < TRUST_TRIAGE_FORCE_SECONDS:
        return
    with side_model_work():
        out = await run_pass(owner)
    if out["mode"] != "off" and not out["left"] and not out["retry"]:
        _LAST_PASS[key] = (stamp, time.monotonic())
    else:
        _LAST_PASS.pop(key, None)


async def loop() -> None:
    """Background passes every TRUST_TRIAGE_INTERVAL_SECONDS."""
    from src.constants import TRUST_TRIAGE_FIRST_DELAY_SECONDS, TRUST_TRIAGE_INTERVAL_SECONDS
    await asyncio.sleep(TRUST_TRIAGE_FIRST_DELAY_SECONDS)
    while True:
        try:
            if mode() != "off":
                for owner in await asyncio.to_thread(_owners):
                    await _loop_pass(owner)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("trust triage pass failed", exc_info=True)
        await asyncio.sleep(TRUST_TRIAGE_INTERVAL_SECONDS)
