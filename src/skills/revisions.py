"""Pending skill revisions from post-use review; live only once promoted."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

JOB_PREFIX = "use-"


def _session_prefix() -> str:
    from src.automations.review_updates import SESSION_PREFIX
    return SESSION_PREFIX + JOB_PREFIX


def is_revision(row) -> bool:
    return row is not None and str(getattr(row, "session_id", "") or "").startswith(_session_prefix())


async def propose(owner: Optional[str], name: str, current_md: str, new_md: str, why: List[str], *,
                  turn: str, title: Optional[str] = None) -> Optional[str]:
    """Store pending revision of ``name`` (custom ``title``).

    Returns draft id; None when refused. Replaces older pending one.
    """
    from src.automations import review_updates as ru
    obj = ru.ReviewObject("skills", name, name, ru._digest(current_md), current_md,
                          {"name": name, "markdown": current_md}, [])
    made = await ru._propose_skill(obj, {"content": new_md})
    if made.get("status") != "proposed":
        logger.info("[skill-review] revision of %s not proposed: %s", name, made.get("error") or made.get("status"))
        return None
    made["preview"]["title"] = title or f"Update skill '{name}' (after use)"
    return ru._store_draft(owner or "", JOB_PREFIX + str(turn or "turn")[:60], obj, made,
                           [str(w) for w in why if str(w).strip()] or ["Found wrong or missing while using it."])


def _rows(owner: Optional[str], name: Optional[str] = None):
    from core.database import PendingDraft, SessionLocal
    from src.automations.review_updates import SOURCE
    with SessionLocal() as db:
        q = (db.query(PendingDraft)
             .filter(PendingDraft.owner == (owner or ""), PendingDraft.source == SOURCE,
                     PendingDraft.object_type == "skills", PendingDraft.status == "pending",
                     PendingDraft.session_id.like(_session_prefix() + "%")))
        if name is not None:
            q = q.filter(PendingDraft.target_id == name)
        return q.order_by(PendingDraft.created_at.desc()).all()


def _test_key(row) -> Dict[str, str]:
    return {"revision": str(row.args_digest or ""), "skill": str(row.base_digest or "")}


def was_tested(row) -> bool:
    try:
        got = loads_or(row.receipt_json, {}).get("audit_test")
    except (TypeError, ValueError, AttributeError):
        return False
    return isinstance(got, dict) and got == _test_key(row)


def _awaiting_audit(row) -> bool:
    """Untested, or tested but stale."""
    if not was_tested(row):
        return True
    try:
        return not is_current(row)
    except Exception:
        return False


def pending_for(owner: Optional[str], name: str):
    try:
        rows = _rows(owner, name)
    except Exception:
        logger.debug("pending skill revision lookup failed", exc_info=True)
        return None
    return rows[0] if rows and _awaiting_audit(rows[0]) else None


def pending_names(owner: Optional[str]) -> List[str]:
    """Skills of ``owner`` with untested pending revision."""
    try:
        newest: Dict[str, Any] = {}
        for r in _rows(owner):
            if r.target_id:
                newest.setdefault(str(r.target_id), r)
        return [n for n, r in newest.items() if _awaiting_audit(r)]
    except Exception:
        logger.debug("pending skill revisions unavailable", exc_info=True)
        return []


def revision_text(row) -> Optional[str]:
    try:
        content = loads_or(row.proposed_args, {}).get("content")
    except (TypeError, ValueError):
        return None
    return content if isinstance(content, str) and content.strip() else None


def is_current(row) -> bool:
    """Skill still has revision's base text."""
    from src.automations import review_updates
    return not review_updates.is_stale(row)


def _set(row, **values) -> None:
    from core.database import PendingDraft, SessionLocal
    with SessionLocal() as s:
        s.query(PendingDraft).filter(PendingDraft.draft_id == row.draft_id,
                                     PendingDraft.status == "pending").update(values, synchronize_session=False)
        s.commit()


def expire(row) -> None:
    """Drop stale revision."""
    from src.agent.draft_cards import cards as draft_cards
    _set(row, status="expired", resolved_at=draft_cards._now())


def mark_promoted(row, saved_digest: Optional[str] = None) -> None:
    from src.agent.draft_cards import cards as draft_cards
    _set(row, status="saved", result_ref=str(row.target_id), resolved_at=draft_cards._now(), reported=True,
         saved_digest=saved_digest, result_text="Tested by the skills audit and applied.",
         resolved_args=draft_cards._canon({"args": loads_or(row.proposed_args, {}), "changed": [],
                                           "via": "audit"}))


def note_failed_test(row, summary: str) -> None:
    from src.agent.draft_cards import cards as draft_cards
    _set(row, result_text=("The skills audit tested this revision and it did not pass: " + str(summary or ""))[:2000],
         receipt_json=draft_cards._canon({"audit_test": _test_key(row)}))
