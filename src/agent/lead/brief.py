"""Project lead: question rounds, proposals, scope tree, review briefs and the lead's brief."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional
from core.jsonutil import loads_or
from src.constants import PLAN_TOOLS
from src.agent import lead as _lead
from .state import (
    AWAITING,
    BRIEF_LISTS,
    LIVE,
    RESCOPING,
    SCOPING,
    WORKING,
    _forget_members,
    _iso,
    _owner,
    _ping,
    _run_row,
    _short,
    _utcnow,
)

logger = logging.getLogger(__name__)


ROUND_DONE = ("answered", "dismissed")


def _scoping_cards(run_id: str) -> List[Dict[str, Any]]:
    from src.questions import store as questions
    return [c for c in questions.run_cards(run_id) if c.get("scoping")]


def mark_answers_read(run_id: str) -> int:
    """A lead turn ended with no answer left unread in its steer box: sent answers are read (cards drop "sent")."""
    from src.questions import store as questions
    return questions.mark_read(run_id=run_id)


def rounds_answered(row) -> int:
    """Scoping cards the user answered or skipped (a start kind's brief needs one)."""
    return sum(1 for c in _scoping_cards(row.id) if c.get("status") in ROUND_DONE)


def current_round(row) -> int:
    return max((int(c.get("round") or 1) for c in _scoping_cards(row.id)), default=0)


def start_state(row) -> Dict[str, Any]:
    """Start on the brief: ready, or why not (``questions`` open | the lead ``revising`` after a change or
    answers); ``pending`` = what the user sent, ``kept`` = the lead's turn ended without a new revision."""
    if _phase(row) != AWAITING:
        return {"ready": False, "block": ""}
    brief = loads_or(row.brief, {})
    if any(c.get("status") == "open" for c in _scoping_cards(row.id)):
        return {"ready": False, "block": "questions"}
    pending = brief.get("pending")
    if isinstance(pending, dict):
        return {"ready": False, "block": "revising", "pending": pending}
    out: Dict[str, Any] = {"ready": True, "block": ""}
    if isinstance(brief.get("kept"), dict):
        out["kept"] = brief["kept"]
    return out


def _mark_pending(run_id: str, owner: Any, kind: str, text: str = "") -> None:
    """The user sent a change / answers on a waiting brief: Start waits for the lead's revision (or its turn end)."""
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is None or row.status != "active" or _phase(row) != AWAITING:
            return
        brief = loads_or(row.brief, {})
        brief.pop("kept", None)
        brief["pending"] = {"kind": kind, "at": _iso(_utcnow()), "text": _short(text, 300)}
        row.brief = json.dumps(brief)
        db.commit()
    finally:
        db.close()


def _settle_pending(run_id: str) -> None:
    """Lead turn ended with no new revision: the brief stands; Start is offered again."""
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is None or _phase(row) != AWAITING:
            return
        brief = loads_or(row.brief, {})
        pending = brief.get("pending")
        if not isinstance(pending, dict):
            return
        brief.pop("pending", None)
        brief["kept"] = {"kind": pending.get("kind"), "at": _iso(_utcnow())}
        row.brief = json.dumps(brief)
        db.commit()
        pid, owner = row.project_id, row.owner
    finally:
        db.close()
    _ping(owner, pid, "lead")


def _brief_items(value: Any) -> List[str]:
    from src.constants import LEAD_BRIEF_ITEM_CHARS, LEAD_BRIEF_LIST_MAX
    return [_short(v, LEAD_BRIEF_ITEM_CHARS) for v in _text_list(value, LEAD_BRIEF_LIST_MAX)]


def proposal(value: Any, owner: Any = None) -> Optional[Dict[str, Any]]:
    """Clean brief ``proposal`` (``proposal_tree.clean``: moves, merges, new_folders, keep, why); None when
    empty. With an owner: ``tree`` = the resulting tree's counts and issues over the wiki now."""
    from src.vault import proposal_tree
    out = proposal_tree.clean(value)
    if out is None:
        return None
    if owner is not None:
        out["tree"] = _tree_summary(owner, out)
    return out


def _tree_summary(owner: Any, prop: Dict[str, Any], *, unplaced: bool = True) -> Optional[Dict[str, Any]]:
    from src.vault import proposal_tree, structure as vault_structure
    try:
        return proposal_tree.summary(vault_structure.proposal_tree(_owner(owner) or None, prop, unplaced=unplaced))
    except Exception:
        logger.debug("proposal: wiki tree failed", exc_info=True)
        return None


def _blocking_text(summary: Optional[Dict[str, Any]]) -> str:
    if not summary or not summary.get("blocking"):
        return ""
    return "\n".join(f"- {i['kind']}: {i['text']}" + (f" ({', '.join(i['paths'][:8])})" if i.get("paths") else "")
                     for i in summary.get("issues") or [] if i.get("blocking"))


def tree_view(owner: Any, run_id: str) -> Dict[str, Any]:
    """Resulting tree of the run's proposal (or a review brief's moves) over the wiki now; ``{}`` when the
    brief has none."""
    from src.vault import structure as vault_structure
    run = _user_run(owner, run_id)
    b = run.get("brief") or {}
    prop = b.get("proposal") or None
    review = False
    kinds = ("moves", "merges", "compacts", "removes", "rewrites", "new_folders", "keep")
    if prop is None and isinstance(b.get("slice"), dict) and any(b["slice"].get(k) for k in kinds[:5]):
        prop, review = {k: b["slice"].get(k) or [] for k in kinds}, True
    if not prop:
        return {}
    tree = vault_structure.proposal_tree(_owner(owner) or None, prop, unplaced=not review)
    tree.update(revision=int(b.get("revision") or 1), review=review, why=str((prop or {}).get("why") or ""))
    return tree


def _layout(value: Any) -> str:
    """Slice ``should``: the target layout, one "Folder/: what it holds" line each (a list or text)."""
    from src.constants import LEAD_BRIEF_ITEM_CHARS, LEAD_TEXT_MAX_CHARS, WIKI_REVIEW_BRIEF_ITEMS
    if isinstance(value, list):
        lines = [_short(x, LEAD_BRIEF_ITEM_CHARS) for x in _text_list(value, WIKI_REVIEW_BRIEF_ITEMS)]
        return "\n".join(x for x in lines if x)[:LEAD_TEXT_MAX_CHARS]
    return str(value or "").strip()[:LEAD_TEXT_MAX_CHARS]


def review_brief(value: Any) -> Optional[Dict[str, Any]]:
    """Clean wiki_review brief ``slice`` {topic, goal, must, must_not: [{what, where}], now, should, gaps};
    None when it says nothing."""
    from src.constants import LEAD_BRIEF_ITEM_CHARS, LEAD_TEXT_MAX_CHARS, WIKI_REVIEW_BRIEF_ITEMS
    if not isinstance(value, dict):
        return None

    def items(v: Any) -> List[str]:
        return [_short(x, LEAD_BRIEF_ITEM_CHARS) for x in _text_list(v, WIKI_REVIEW_BRIEF_ITEMS)]

    must_not = []
    raw = value.get("must_not") or []
    for m in raw if isinstance(raw, list) else [raw]:
        if isinstance(m, dict):
            what = _short(m.get("what") or m.get("item"), LEAD_BRIEF_ITEM_CHARS)
            where = _short(m.get("where") or m.get("to"), LEAD_BRIEF_ITEM_CHARS)
        else:
            what, where = _short(m, LEAD_BRIEF_ITEM_CHARS), ""
        if what:
            must_not.append({"what": what, "where": where})
    out = {"topic": _short(value.get("topic"), LEAD_BRIEF_ITEM_CHARS),
           "goal": str(value.get("goal") or "").strip()[:LEAD_TEXT_MAX_CHARS],
           "must": items(value.get("must")), "must_not": must_not[:WIKI_REVIEW_BRIEF_ITEMS],
           "now": str(value.get("now") or "").strip()[:LEAD_TEXT_MAX_CHARS],
           "should": _layout(value.get("should")),
           "gaps": items(value.get("gaps"))}
    from src.vault import proposal_tree
    moved = proposal_tree.clean({k: value.get(k) for k in ("moves", "merges", "compacts", "removes", "rewrites", "new_folders", "keep")})
    if moved:
        out.update({k: moved[k] for k in ("moves", "merges", "compacts", "removes", "rewrites", "new_folders", "keep") if moved.get(k)})
        if moved.get("clipped"):
            out["clipped"] = moved["clipped"]
    return out if out["topic"] or out["must"] or out["should"] else None


def _review_run(run: Dict[str, Any]) -> bool:
    from src.constants import REVIEW_PROJECT_KIND_SET
    return run.get("project_kind") in REVIEW_PROJECT_KIND_SET


def _truthy(value: Any) -> bool:
    return value is True or str(value or "").strip().lower() in ("1", "true", "yes", "on")


def read_only_refusal(session_id: Optional[str], tool: Any, content: Any) -> str:
    """Refusal text when a read-only research worker of a wiki review (or any worker of one still scoping) calls a
    tool that writes; "" = allowed. Reads, web reads and the chat's own plan / goal pass."""
    if not session_id or not isinstance(tool, str) or not _lead.in_run(session_id):
        return ""
    try:
        db = _lead._db()
        try:
            w = _lead._worker_for_chat(db, session_id)
            if w is None or w.status not in LIVE:
                return ""
            row = _run_row(db, w.lead_id)
            if row is None or row.status != "active" or not _is_review(db, row):
                return ""
            if not (w.read_only or _phase(row) != WORKING):
                return ""
        finally:
            db.close()
    except Exception:
        # fail closed for a chat known to be in a run; unknown membership = the Start gate holds writes
        try:
            known = str(session_id) in _lead._member_ids()
        except Exception:
            known = False
        if not known:
            logger.debug("read-only worker check failed", exc_info=True)
            return ""
        logger.warning("read-only worker check failed; treating %s as read-only", session_id, exc_info=True)
    from src.trust.capabilities import ToolEffect, capabilities_for_action
    if tool in _READ_ONLY_OWN_TOOLS:
        return ""
    try:
        caps = capabilities_for_action(tool, content)
    except Exception:
        caps = None
    reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
             ToolEffect.BROKERED_NETWORK_READ, ToolEffect.NETWORK_EGRESS}
    if caps is not None and caps.known and caps.effects and not (set(caps.effects) - reads):
        return ""
    return (f"{tool}: refused. You are a read-only research worker of a review (scoping): read and search "
            "only. Put what should change in your report to the lead.")


_READ_ONLY_OWN_TOOLS = frozenset({"update_goal",
                                  "lead_workers"}) | PLAN_TOOLS


async def _brief(run: Dict[str, Any], owner: Any, args: dict) -> dict:
    """Shared understanding written: scoping ends, workers may start (or, for a START_KINDS project, wait for
    the user's Start); a later one is a revision."""
    from src.constants import LEAD_TEXT_MAX_CHARS
    goal = str(args.get("goal") or "").strip()[:LEAD_TEXT_MAX_CHARS] or run["goal"]
    done_when = str(args.get("done_when") or "").strip()[:LEAD_TEXT_MAX_CHARS] or run["done_when"]
    brief: Dict[str, Any] = {"goal": goal, "done_when": done_when}
    for key in BRIEF_LISTS:
        brief[key] = _brief_items(args.get(key))
    db = _lead._db()
    try:
        row = _run_row(db, run["id"])
        gated = needs_start(db, row)
        review = gated and _is_review(db, row)
        if gated and not rounds_answered(row):
            return _err(ROUND_FIRST_TEXT)
        if review:
            sb = review_brief(args.get("slice"))
            if sb is None:
                return _err("This review's brief needs slice: {topic, goal, must: [what the area must contain], "
                            "must_not: [{what, where}], now (structure now), should: [one line per folder of the "
                            "target layout: 'Path/: what it holds'], gaps: [questions], and the concrete changes: "
                            "moves?: [{from, to}], merges?: [{pages, into, also?, why}], compacts?, removes?, "
                            "rewrites?, new_folders?} with real paths only (reasons go in why); the user reads it "
                            "and presses Start.")
            if any(sb.get(k) for k in ("moves", "merges", "compacts", "removes", "rewrites")):
                summ = await asyncio.to_thread(_tree_summary, owner, sb, unplaced=False)
                if _blocking_text(summ):
                    return _err("The moves can't be carried out; fix these and write the brief again:\n"
                                + _blocking_text(summ))
                sb["tree"] = summ
            brief["slice"] = sb
        elif gated:
            prop = await asyncio.to_thread(proposal, args.get("proposal"), owner)
            if prop is None:
                return _err(PROPOSAL_SHAPE_TEXT)
            if _blocking_text(prop.get("tree")):
                return _err("The proposal can't be carried out; fix these and write the brief again:\n"
                            + _blocking_text(prop.get("tree")))
            brief["proposal"] = prop
        old = loads_or(row.brief, {})
        was = _phase(row)
        if old:
            for k in ("previous", "rescoping", "pending", "kept"):
                old.pop(k, None)
        brief.update(at=_iso(_utcnow()), revision=int(old.get("revision") or 0) + 1, previous=old or None)
        losing = _new_losses(old, brief) if gated and was == WORKING else []
        adjusted = gated and was == WORKING and not losing
        if adjusted:
            brief["adjusted"] = True
        if losing:
            brief["held_for"] = losing[:20]
        row.brief = json.dumps(brief)
        row.phase = WORKING if adjusted or not gated else AWAITING
        db.commit()
        pid, sid = row.project_id, row.session_id
    finally:
        db.close()
    from src.questions import store as questions
    questions.close([c["id"] for c in _scoping_cards(run["id"]) if c.get("status") == "open"], "settled by the brief")
    _forget_members()
    _ping(owner, pid, "lead")
    _log(sid, owner, "lead_brief", ref=run["id"], detail=f"revision {brief['revision']}: {goal}"[:300])
    await asyncio.to_thread(_brief_to_page, owner, pid, sid, goal, done_when)
    head = "Brief written" if brief["revision"] == 1 else f"Brief revised (revision {brief['revision']})"
    if brief.get("adjusted"):
        return _ok(f"{head}; the draft changed while the work goes on (no new Start needed).",
                   "tell the workers whose part changed (lead_workers steer), adjust the plan if needed, and say what "
                   "changed and why in your next report.")
    if brief.get("held_for"):
        _notify(owner, pid, "Project lead: new removals to approve", "The lead adds pages to remove or compact; "
                "read them and press Start on the project's Overview.")
        return _ok(f"{head}; it adds removals / compactions ({', '.join(brief['held_for'][:5])}), so the user "
                   "presses Start again before workers go on.",
                   "end the turn; workers already running finish their current step.")
    if review:
        _notify(owner, pid, "Project lead: review brief ready", "Read the slice brief and press Start "
                "(or ask for changes) on the project's Overview.")
        return _ok(f"{head}; the user sees your slice brief on the project's Overview.",
                   "end the turn: implementation workers wait for the user's Start (research workers may go "
                   "on); a change request wakes you to revise it.")
    if gated:
        _notify(owner, pid, "Project lead: proposal ready", "Read the proposed structure and press Start "
                "(or ask for changes) on the project's Overview.")
        left = int((((brief.get("proposal") or {}).get("tree") or {}).get("counts") or {}).get("unplaced") or 0)
        return _ok(f"{head}; the user sees your proposal on the project's Overview."
                   + (f" {left} page(s) have no destination (top level, Inbox or a folder the rest of which "
                      "moves): place them or list them in keep." if left else ""),
                   "end the turn: workers wait for the user's Start; a change request wakes you to revise it.")
    if was == RESCOPING:
        await schedule(run["id"])
    missing = "" if done_when else (" It has no done-when: draft a checkable one from the goal (lead_workers brief "
                                    "done_when=...); ask only what has no sensible default.")
    return _ok(f"{head}; the project page's Goals show its goal and done-when.{missing}",
               "plan it (propose_plan, a done-check per step), then start the workers." if was == SCOPING
               else "adjust the plan if needed and carry on; say what changed in your next report.")


def _new_losses(old: Dict[str, Any], new: Dict[str, Any]) -> List[str]:
    """Pages a revision newly removes or compacts (the user approves those again)."""
    def gone(b: Dict[str, Any]) -> set:
        src = b.get("proposal") or b.get("slice") or {}
        return {str(p).lower() for k in ("removes", "compacts") for g in src.get(k) or [] if isinstance(g, dict)
                for p in g.get("pages") or []}
    return sorted(gone(new) - gone(old or {}))


def _brief_to_page(owner: Any, pid: Optional[str], sid: str, goal: str, done_when: str) -> None:
    """The project page's Goals: this brief plus the briefs of the project's other active runs."""
    if not pid:
        return
    try:
        from core.database import LeadRun
        from src.projects import store as projects
        db = _lead._db()
        try:
            rows = (db.query(LeadRun).filter(LeadRun.project_id == pid, LeadRun.status == "active",
                                             LeadRun.session_id != sid).order_by(LeadRun.started_at.asc()).all())
            others = [(b.get("goal"), b.get("done_when") or "") for b in (loads_or(r.brief, {}) for r in rows)
                      if b.get("goal")]
        finally:
            db.close()
        projects.note_goal(_owner(owner) or None, pid, others + [(goal, done_when)], session_id=sid)
    except Exception:
        logger.debug("brief not written to the project page", exc_info=True)


def _rescope(run: Dict[str, Any], owner: Any, args: dict) -> dict:
    if run.get("phase") == SCOPING:
        return _err("Still getting on the same page: write the brief first (lead_workers brief).")
    why = _short(args.get("message") or args.get("why") or "", 300)
    db = _lead._db()
    try:
        row = _run_row(db, run["id"])
        brief = loads_or(row.brief, {})
        if why:
            brief["rescoping"] = why
            row.brief = json.dumps(brief)
        row.phase = RESCOPING
        db.commit()
        pid, sid = row.project_id, row.session_id
    finally:
        db.close()
    _ping(owner, pid, "lead")
    _log(sid, owner, "lead_rescope", ref=run["id"], detail=why)
    return _ok("Re-scoping: new workers wait (running ones go on).",
               "ask the user what you need (ask_user), end the turn; then a revised lead_workers brief.")


def _project_name(project_id: Optional[str]) -> str:
    try:
        from core.database import Project
        db = _lead._db()
        try:
            row = db.query(Project.name).filter(Project.id == project_id).first()
        finally:
            db.close()
        return str(row[0] or "") if row else ""
    except Exception:
        return ""


def _notify(owner: Any, project_id: Optional[str], title: str, body: str = "", *, ref: str = "",
            run_id: str = "") -> None:
    """``run_id``: the Overview opens that run (a project may run several)."""
    try:
        from src.notify import notifications
        link = (f"#open=projects&id={project_id}&tab=lead" + (f"&run={run_id}" if run_id else "")) \
            if project_id else "#open=projects"
        notifications.spawn("project_lead", title, body, owner=_owner(owner) or None, ref=ref, open=link)
    except Exception:
        logger.debug("lead notice not sent", exc_info=True)


from .views import _is_review, _phase, latest_for_project, needs_start
from .chats import _log
from .tool import _err, _ok, _text_list, schedule
from .user import PROPOSAL_SHAPE_TEXT, ROUND_FIRST_TEXT, _user_run
