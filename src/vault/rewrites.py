"""whole-page rewrite cards (knowledge.md "Page review chat").

``write_wiki propose_rewrite {path, content, reason}`` never writes by itself: the proposal is stored (table
``wiki_rewrites``) with the page hash it was made on and the no-loss check's list (``keep_facts``). Then the
approval mode decides: auto-review (default) sends it to the reviewer with that list; approved = applied at once
as one history job (card "Applied", Undo, a "Put it back" per dropped fact); held or manual = the card waits for
Apply / Edit / Discard, with keep / Earlier / drop per dropped fact. Needs-you lists waiting cards; the notice is
settled on decision (ref ``wiki-rewrite:<id>``). The model reads outcomes in the turn's late block.
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

CHOICES = ("keep", "earlier", "drop")
WAITING = "waiting"
DECIDED = ("applied", "discarded", "edited", "undone", "replaced", "gone")
_FRONT = re.compile(r"\A---\n[\s\S]*?\n---\n?")


class RewriteError(Exception):
    def __init__(self, message: str, status: int = 400, **extra: Any):
        super().__init__(message)
        self.status = status
        self.extra = extra


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner(owner: Any) -> str:
    return str(owner or "")


def ref(rid: str) -> str:
    return f"wiki-rewrite:{rid}"


def _row(db, owner: Any, rid: str):
    from core.database import WikiRewrite
    row = db.get(WikiRewrite, str(rid or ""))
    if row is None or (row.owner or "") != _owner(owner):
        raise RewriteError("Rewrite card not found.", 404)
    return row


def _current(owner: Any, row) -> Optional[Dict[str, Any]]:
    """The page now (by id), or None when gone."""
    from src.vault import page_review
    try:
        return page_review.page_of(owner, page_id=row.page_id)
    except page_review.PageReviewError:
        return None


def _page_gone(owner: Any, page_id: str) -> bool:
    """Cheap check (Needs-you reads): no index row for the page id, or its file went."""
    from core.database import VaultPage
    from src.vault import store as vs
    db = _db()
    try:
        row = db.get(VaultPage, str(page_id or ""))
        if row is None or (row.owner or "") != _owner(owner):
            return True
        path = row.path
    finally:
        db.close()
    try:
        return not vs.confine(vs.owner_root(owner or None), path).is_file()
    except Exception:
        return False


def final_body(new_body: str, missing: List[str], choices: Dict[str, str]) -> str:
    """New text plus the facts the user kept: ``keep`` at the end, ``earlier`` under the Earlier heading."""
    from src.vault import knowledge as vault_knowledge
    body = new_body
    keep = [m for i, m in enumerate(missing) if choices.get(str(i)) == "keep"]
    earlier = [m for i, m in enumerate(missing) if choices.get(str(i)) == "earlier"]
    if keep:
        body = vault_knowledge.append_text(body, "\n".join(f"- {m}" for m in keep))
    if earlier:
        body = vault_knowledge.append_text(body, "\n".join(f"- {m}" for m in earlier),
                                           heading=C.WIKI_REWRITE_EARLIER_HEADING)
    return body


def view(owner: Any, rid: str) -> Dict[str, Any]:
    """Card state: texts, dropped facts with choices, review, stale base."""
    db = _db()
    try:
        row = _row(db, owner, rid)
        out = _view(row)
    finally:
        db.close()
    if out["status"] == WAITING:
        cur = _current(owner, row)
        out["stale"] = cur is None or str(cur.get("hash") or "") != row.base_hash
        out["gone"] = cur is None
        if cur is not None:
            out["path"], out["title"] = cur["path"], cur.get("title") or out["title"]
    return out


def _view(row) -> Dict[str, Any]:
    missing = loads_or(row.missing, [])
    choices = loads_or(row.choices, {})
    review = loads_or(row.review, {})
    return {"id": row.id, "session_id": row.session_id, "page_id": row.page_id, "path": row.page_path,
            "title": row.title, "status": row.status, "reason": row.reason or "",
            "old": row.old_body, "new": row.new_body,
            "missing": [{"i": i, "text": m, "choice": choices.get(str(i)) or "",
                         "put_back": choices.get(f"put:{i}") or ""} for i, m in enumerate(missing)],
            "review": review, "job": row.job or "", "can_undo": row.status == "applied" and bool(row.job),
            "untrusted": bool(row.untrusted), "created_at": row.created_at, "decided_at": row.decided_at,
            "stale": False, "gone": False}


# ── proposing ─────────────────────────────────────────────────────────────

def _strip_front(text: str) -> str:
    return _FRONT.sub("", str(text or ""), count=1)


def _locate(owner: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    from src.vault import knowledge as vault_knowledge, page_review, store as vs
    try:
        found = vault_knowledge.locate(owner or None, args, required=True)
    except vs.VaultError as exc:
        raise RewriteError(str(exc)) from None
    if not found:
        raise RewriteError("propose_rewrite needs the page: path (or target / id).")
    rel = found[0]
    try:
        vault_knowledge._refuse_internal(rel)
        vault_knowledge._guard(owner or None, rel)
    except vs.VaultError as exc:
        raise RewriteError(str(exc)) from None
    try:
        return page_review.page_of(owner, path=rel)
    except page_review.PageReviewError as exc:
        raise RewriteError(str(exc), exc.status) from None


def _purge_old(db, owner: str) -> None:
    from core.database import WikiRewrite
    cut = time.time() - C.WIKI_REWRITE_KEEP_DAYS * 86400
    db.query(WikiRewrite).filter(WikiRewrite.owner == owner, WikiRewrite.status.in_(DECIDED),
                                 WikiRewrite.decided_at < cut).delete(synchronize_session=False)


async def propose(owner: Any, session_id: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    """write_wiki propose_rewrite: store the card, run the no-loss check, then auto-review or wait."""
    import asyncio
    from core.database import WikiRewrite
    from src.vault import keep_facts, knowledge as vault_knowledge
    if not session_id:
        return {"error": "propose_rewrite needs a chat (the card is shown there).", "exit_code": 1}
    content = _strip_front(args.get("content") if args.get("content") is not None else args.get("text") or "")
    if not content.strip():
        return {"error": "propose_rewrite needs `content`: the whole new page text.", "exit_code": 1}
    if len(content) > C.WIKI_REWRITE_MAX_CHARS:
        return {"error": f"content is longer than {C.WIKI_REWRITE_MAX_CHARS} characters.", "exit_code": 1}
    try:
        page = await asyncio.to_thread(_locate, owner, args)
    except RewriteError as exc:
        return {"error": str(exc), "exit_code": 1}
    old = str(page.get("body") or "")
    if content.strip() == old.strip():
        return {"error": "The proposed text is the page as it is; nothing to rewrite.", "exit_code": 1}
    stem = page["path"].rsplit("/", 1)[-1][:-3]
    got = await keep_facts.check(owner or None, [old], content, ignore_links=[stem], confirmed_ok=True)
    missing = [_user_words(m) for m in got.get("missing") or []]
    reason = " ".join(str(args.get("reason") or "").split())[:C.WIKI_REWRITE_REASON_CHARS]
    rid = "rw-" + uuid.uuid4().hex[:12]
    db = _db()
    try:
        _purge_old(db, _owner(owner))
        replaced: List[str] = []
        same = db.query(WikiRewrite).filter(WikiRewrite.owner == _owner(owner), WikiRewrite.session_id == session_id,
                                            WikiRewrite.page_id == page["id"], WikiRewrite.status == WAITING).all()
        for r in same:
            if r.new_body == content and r.base_hash == str(page.get("hash") or ""):
                return _tool_result(_view(r), again=True)
            r.status, r.decided_at = "replaced", time.time()  # newer proposal wins
            replaced.append(r.id)
        db.add(WikiRewrite(id=rid, owner=_owner(owner), session_id=session_id, page_id=page["id"],
                           page_path=page["path"], title=page.get("title") or stem,
                           base_hash=str(page.get("hash") or ""), old_body=old, new_body=content, reason=reason,
                           missing=json.dumps(missing, ensure_ascii=False), status=WAITING,
                           untrusted=bool(vault_knowledge.outside_content_seen()), created_at=time.time()))
        db.commit()
    finally:
        db.close()
    for old_id in replaced:
        _settle(owner, old_id)
    from src.trust.approvals import reviewer
    if reviewer.approval_mode() == "auto_review":
        action, why = await _auto_review(owner, session_id, rid)
        if action == "run":
            try:
                await asyncio.to_thread(apply, owner, rid, by="auto-review", review={"mode": "auto", "action":
                                                                                     "applied", "why": why})
            except RewriteError as exc:
                _set_review(rid, {"mode": "auto", "action": "held", "why": f"Not applied: {exc}"})
        else:
            _set_review(rid, {"mode": "auto", "action": "held", "why": why})
    else:
        _set_review(rid, {"mode": "manual", "action": "waiting", "why": ""})
    out = view(owner, rid)
    if out["status"] == WAITING:
        _notify(owner, out)
    return _tool_result(out)


def _user_words(line: str) -> str:
    """No-loss line as the card shows it (the claim label speaks to the agent)."""
    from src.vault import keep_facts
    tail = keep_facts._LABEL["claims"].format("\0").split("\0?}", 1)[1]
    return line[:-len(tail)] + " (marked unconfirmed)" if tail and line.endswith(tail) else line


def _set_review(rid: str, review: Dict[str, Any]) -> None:
    from core.database import WikiRewrite
    db = _db()
    try:
        row = db.get(WikiRewrite, rid)
        if row is not None:
            row.review = json.dumps(review, ensure_ascii=False)
            db.commit()
    finally:
        db.close()


def _tool_result(v: Dict[str, Any], again: bool = False) -> Dict[str, Any]:
    card = {"id": v["id"], "path": v["path"], "title": v["title"], "status": v["status"]}
    lost = [m["text"] for m in v["missing"]]
    lost_text = ("; the no-loss check lists facts the new text no longer holds: " + "; ".join(lost[:8])
                 + (f" (+{len(lost) - 8} more)" if len(lost) > 8 else "")) if lost else ""
    if v["status"] == "applied":
        text = (f"Applied the rewrite of [[{v['title']}]] (auto-review: {v['review'].get('why') or 'approved'}); "
                f"the user sees the diff with Undo{lost_text}. Tell the user what changed.")
    else:
        held = v["review"].get("why") if v["review"].get("action") == "held" else ""
        text = ((f"Same proposal as before; still " if again else "Shown ")
                + f"to the user as a rewrite card for [[{v['title']}]] (Apply / Edit / Discard)"
                + (f"; auto-review held it: {held}" if held else "") + lost_text
                + ". Nothing is written until they decide; their decision reaches you next turn. Stop here.")
    return {"response": text, "exit_code": 0, "wiki_rewrite": card, "own_data_result": True}


def _recent_messages(session_id: str, limit: int = 24) -> List[Dict[str, str]]:
    from core.database import ChatMessage
    db = _db()
    try:
        rows = (db.query(ChatMessage.role, ChatMessage.content).filter(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.timestamp.desc()).limit(limit).all())
    finally:
        db.close()
    return [{"role": r, "content": c or ""} for r, c in reversed(rows)]


REVIEW_NOTE = ("Whole-page rewrite of the user's wiki page (one history job, Undo on the card). No-loss check: {lost} "
               "Rate risk high when facts are dropped and neither the user nor the stated reason explains why "
               "(outdated values belong under an 'Earlier' note, not deleted).")


async def _auto_review(owner: Any, session_id: str, rid: str) -> Tuple[str, str]:
    """("run" | "ask", one-line reason) from the approval reviewer; failures ask."""
    from core.database import Session as DbSession
    from src.trust.approvals import reviewer
    db = _db()
    try:
        row = _row(db, owner, rid)
        sess = db.get(DbSession, session_id)
        from core.models import row_headers
        url, model, headers = (sess.endpoint_url, sess.model, row_headers(sess)) if sess else ("", "", {})
        missing = loads_or(row.missing, [])
        page_path = row.page_path
        call = json.dumps({"action": "propose_rewrite", "path": row.page_path, "reason": row.reason or "",
                           "content": row.new_body}, ensure_ascii=False)
    finally:
        db.close()
    lost = ("these statements of the old text are no longer in the new one: " + "; ".join(missing) + "."
            if missing else "nothing lost.")
    started = time.monotonic()
    try:
        url, model, headers, timeout = reviewer.reviewer_target(url, model, headers, owner=owner or None)
        import asyncio
        msgs = await asyncio.to_thread(_recent_messages, session_id)
        result = await reviewer.review("write_wiki", call, msgs, url, model, headers,
                                       held_reason=REVIEW_NOTE.format(lost=lost), timeout=timeout)
    except Exception:
        logger.warning("rewrite auto-review failed", exc_info=True)
        result = None
    action, why = reviewer.decide(result, outward=True)
    if action == "run" and missing and (result or {}).get("risk") != "low":
        out = ("ask", (result or {}).get("risky_reason") or "Facts dropped without an explanation.")
    elif action == "run":
        out = ("run", "The user asked for it." if (result or {}).get("authorization") == "explicitly_yes"
               else "Low risk; undoable.")
    else:
        out = ("ask", why if action != "block" else f"Refused: {why}")
    _log_review(reviewer, call, out, result, model, started, held=f"page rewrite of {page_path}: {lost}")
    return out


def _log_review(reviewer, call: str, out: Tuple[str, str], result: Optional[Dict[str, Any]], model: Any,
                started: float, held: str) -> None:
    """Settings > Security > Approval log: one line per rewrite verdict, like a held call's."""
    info: Dict[str, Any] = {"action": "run" if out[0] == "run" else "ask", "reason": out[1], "held": held[:500],
                            "model": str(model or ""), "seconds": round(time.monotonic() - started, 1)}
    if result is None:
        info["failed"] = True
    else:
        info["risk"], info["authorization"] = result.get("risk"), result.get("authorization")
    try:
        reviewer.record({"kind": "review", "tool": "write_wiki", "command": call[:500], **info}, "chat")
    except Exception:
        logger.debug("rewrite review not logged", exc_info=True)


# ── deciding ──────────────────────────────────────────────────────────────

def _settle(owner: Any, rid: str) -> None:
    from core import hooks
    hooks.run("notify.settle", owner, ref(rid))


def _notify(owner: Any, v: Dict[str, Any]) -> None:
    from core import hooks
    held = v["review"].get("why") if v["review"].get("action") == "held" else ""
    hooks.run("notify.waiting", v["session_id"], owner, f"Page rewrite waiting: {v['title']}",
              "Apply, edit or discard it in the chat." + (f" Auto-review: {held}" if held else ""), ref(v["id"]))


def _waiting_row(db, owner: Any, rid: str):
    row = _row(db, owner, rid)
    if row.status != WAITING:
        raise RewriteError(f"This rewrite is {row.status} already.", 409, status_now=row.status)
    return row


def set_choice(owner: Any, rid: str, index: int, choice: str) -> Dict[str, Any]:
    """keep | earlier | drop for one dropped fact of a waiting card."""
    if choice not in CHOICES:
        raise RewriteError("choice is keep, earlier or drop.")
    db = _db()
    try:
        row = _waiting_row(db, owner, rid)
        missing = loads_or(row.missing, [])
        if not 0 <= int(index) < len(missing):
            raise RewriteError("No such fact on this card.", 404)
        choices = loads_or(row.choices, {})
        choices[str(int(index))] = choice
        row.choices = json.dumps(choices)
        db.commit()
    finally:
        db.close()
    return view(owner, rid)


def apply(owner: Any, rid: str, *, by: str = "user", review: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Write the proposal (+ kept facts) as one history job; RewriteError 409 ``conflict`` when the page changed."""
    from src.vault import history as vault_history, knowledge as vault_knowledge, trust as vault_trust
    db = _db()
    try:
        row = _waiting_row(db, owner, rid)
        missing = loads_or(row.missing, [])
        choices = loads_or(row.choices, {})
        if by == "user":
            open_ = [i for i in range(len(missing)) if choices.get(str(i)) not in CHOICES]
            if open_:
                raise RewriteError("Choose keep, Earlier or drop for each fact the new text no longer holds.", 409,
                                   open=open_)
        cur = _current(owner, row)
        if cur is None:
            raise RewriteError("The page is gone.", 409, conflict=True)
        if str(cur.get("hash") or "") != row.base_hash:
            raise RewriteError("The page changed since; re-propose.", 409, conflict=True)
        body = final_body(row.new_body, missing, choices)
        job = f"{rid}-apply"
        trust = vault_trust.AGENT_TAINTED if row.untrusted else None
        why = f"page rewrite ({'auto-review' if by == 'auto-review' else 'approved by the user'})"
        with vault_history.actor("agent", session=row.session_id or None, job=job, reason=why, trust=trust):
            out = vault_knowledge.run("write", {"action": "write", "path": cur["path"], "content": body},
                                      owner or None, row.session_id or None)
        if not isinstance(out, dict) or out.get("error"):
            raise RewriteError(str((out or {}).get("error") or "The page could not be saved.")[:300], 409)
        row.status, row.job, row.decided_at, row.page_path = "applied", job, time.time(), cur["path"]
        if review is not None:
            row.review = json.dumps(review, ensure_ascii=False)
        elif by == "user":
            rv = loads_or(row.review, {})
            row.review = json.dumps({**rv, "by": "user"}, ensure_ascii=False)
        row.reported = False
        db.commit()
    finally:
        db.close()
    _settle(owner, rid)
    _files_changed(owner)
    return view(owner, rid)


def _files_changed(owner: Any) -> None:
    try:
        from src.vault import store as vs
        vs.files_changed(owner or None)
    except Exception:
        pass


def discard(owner: Any, rid: str) -> Dict[str, Any]:
    return _close(owner, rid, "discarded")


def edit(owner: Any, rid: str) -> Dict[str, Any]:
    """The user takes the text into the wiki editor (a draft there; nothing written here)."""
    db = _db()
    try:
        row = _waiting_row(db, owner, rid)
        body = final_body(row.new_body, loads_or(row.missing, []), loads_or(row.choices, {}))
    finally:
        db.close()
    out = _close(owner, rid, "edited")
    out["draft"] = body
    return out


def reopen(owner: Any, rid: str) -> bool:
    """Undo of a Needs-you Dismiss: a discarded card waits again (stale or not: the card says)."""
    db = _db()
    try:
        row = _row(db, owner, rid)
        if row.status != "discarded":
            return False
        row.status, row.decided_at, row.reported = WAITING, None, False
        db.commit()
    finally:
        db.close()
    return True


def _close(owner: Any, rid: str, status: str) -> Dict[str, Any]:
    db = _db()
    try:
        row = _waiting_row(db, owner, rid)
        row.status, row.decided_at, row.reported = status, time.time(), False
        db.commit()
    finally:
        db.close()
    _settle(owner, rid)
    return view(owner, rid)


def undo(owner: Any, rid: str) -> Dict[str, Any]:
    """Revert the applied job; pages changed since are conflicts (kept)."""
    from src.vault import history as vault_history
    db = _db()
    try:
        row = _row(db, owner, rid)
        if row.status != "applied" or not row.job:
            raise RewriteError("Only an applied rewrite can be undone.", 409)
        try:
            with vault_history.actor("user", session=row.session_id or None, reason="page rewrite undone"):
                res = vault_history.undo(owner or None, job=row.job)
        except vault_history.HistoryError as exc:
            raise RewriteError(str(exc), 409) from None
        row.status, row.decided_at, row.reported = "undone", time.time(), False
        db.commit()
    finally:
        db.close()
    _files_changed(owner)
    out = view(owner, rid)
    out["conflicts"] = int((res or {}).get("conflicts") or 0)
    return out


def put_back(owner: Any, rid: str, index: int, where: str = "keep") -> Dict[str, Any]:
    """Applied card: one dropped fact back into the page (end of text, or under Earlier); own Undo job."""
    from src.vault import history as vault_history, knowledge as vault_knowledge
    if where not in ("keep", "earlier"):
        raise RewriteError("where is keep or earlier.")
    db = _db()
    try:
        row = _row(db, owner, rid)
        if row.status != "applied":
            raise RewriteError("Put it back works on an applied rewrite.", 409)
        missing = loads_or(row.missing, [])
        if not 0 <= int(index) < len(missing):
            raise RewriteError("No such fact on this card.", 404)
        cur = _current(owner, row)
        if cur is None:
            raise RewriteError("The page is gone.", 409)
        job = f"{rid}-put-{int(index)}-{uuid.uuid4().hex[:6]}"
        args = {"action": "append", "path": cur["path"], "content": f"- {missing[int(index)]}"}
        if where == "earlier":
            args["heading"] = C.WIKI_REWRITE_EARLIER_HEADING
        with vault_history.actor("user", session=row.session_id or None, job=job, reason="fact put back"):
            out = vault_knowledge.run("append", args, owner or None, row.session_id or None)
        if not isinstance(out, dict) or out.get("error"):
            raise RewriteError(str((out or {}).get("error") or "The page could not be saved.")[:300], 409)
        choices = loads_or(row.choices, {})
        choices[f"put:{int(index)}"] = job
        choices[str(int(index))] = where
        row.choices, row.reported = json.dumps(choices), False
        db.commit()
    finally:
        db.close()
    _files_changed(owner)
    out = view(owner, rid)
    out["put_job"] = job
    return out


def undo_put(owner: Any, rid: str, index: int) -> Dict[str, Any]:
    from src.vault import history as vault_history
    db = _db()
    try:
        row = _row(db, owner, rid)
        choices = loads_or(row.choices, {})
        job = choices.get(f"put:{int(index)}")
        if not job:
            raise RewriteError("Nothing to undo for that fact.", 409)
        try:
            with vault_history.actor("user", session=row.session_id or None, reason="fact put back, undone"):
                vault_history.undo(owner or None, job=job)
        except vault_history.HistoryError as exc:
            raise RewriteError(str(exc), 409) from None
        choices.pop(f"put:{int(index)}", None)
        choices[str(int(index))] = "drop"
        row.choices, row.reported = json.dumps(choices), False
        db.commit()
    finally:
        db.close()
    _files_changed(owner)
    return view(owner, rid)


# ── model + Needs-you ─────────────────────────────────────────────────────

_SAID = {"waiting": "waiting for the user's decision on the card",
         "discarded": "discarded by the user",
         "edited": "the user took the text into the wiki editor to edit it themselves",
         "undone": "applied, then undone by the user (the page is back as it was)",
         "replaced": "replaced by a newer proposal",
         "gone": "closed: the page was deleted before the user decided"}


def outcome_lines(owner: Any, session_id: Optional[str]) -> List[str]:
    """Latest proposals of this chat, newest last, one line each."""
    if not session_id:
        return []
    from core.database import WikiRewrite
    db = _db()
    try:
        rows = (db.query(WikiRewrite).filter(WikiRewrite.owner == _owner(owner), WikiRewrite.session_id == session_id)
                .order_by(WikiRewrite.created_at.desc()).limit(C.WIKI_REWRITE_OUTCOMES_MAX).all())
        out = []
        for r in reversed(rows):
            out.append(_line(owner, r))
    finally:
        db.close()
    return out


def _line(owner: Any, r) -> str:
    missing = loads_or(r.missing, [])
    choices = loads_or(r.choices, {})
    review = loads_or(r.review, {})
    if r.status == "applied":
        said = ("applied by auto-review" + (f" ({review.get('why')})" if review.get("why") else "")
                if review.get("action") == "applied" and review.get("by") != "user" else "approved and applied by the user")
    else:
        said = _SAID.get(r.status, r.status)
        if r.status == WAITING and review.get("action") == "held":
            said += f"; auto-review held it: {review.get('why')}"
        if r.status == WAITING:
            cur = _current(owner, r)
            if cur is None or str(cur.get("hash") or "") != r.base_hash:
                said += "; the page changed since, so it can't apply: read it again and propose again"
    facts = []
    for word, key in (("kept", "keep"), ("moved under Earlier", "earlier"), ("dropped", "drop")):
        got = [m for i, m in enumerate(missing) if choices.get(str(i)) == key]
        if got and r.status in ("applied", "edited"):
            facts.append(f"{word}: " + "; ".join(got))
    if r.status == "applied" and missing and not facts:
        facts.append("not in the new text: " + "; ".join(missing))
    return f"- {r.id} [[{r.title}]] ({r.page_path}): {said}" + (" | facts " + " | ".join(facts) if facts else "")


def needs_you(owner: Any) -> Tuple[int, List[Dict[str, Any]]]:
    """Waiting cards in live chats (auto-applied ones never wait)."""
    from core.database import Session as DbSession, WikiRewrite
    db = _db()
    try:
        rows = (db.query(WikiRewrite, DbSession.name).join(DbSession, DbSession.id == WikiRewrite.session_id)
                .filter(WikiRewrite.owner == _owner(owner), WikiRewrite.status == WAITING,
                        DbSession.trashed_at.is_(None)).order_by(WikiRewrite.created_at.desc()).all())
    finally:
        db.close()
    items = []
    for r, chat in rows:
        if _page_gone(owner, r.page_id):
            try:
                _close(owner, r.id, "gone")
            except RewriteError:
                pass
            continue
        review = loads_or(r.review, {})
        held = f" · auto-review: {review.get('why')}" if review.get("action") == "held" and review.get("why") else ""
        items.append({"id": r.id, "title": f"Page rewrite: {r.title}", "detail": (chat or "Chat") + held,
                      "at": r.created_at, "link": {"kind": "chat", "session_id": r.session_id}})
    return len(items), items
