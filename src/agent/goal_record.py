"""What the server itself counts of a goal chat's work: open work refuses ``update_goal claim_met``, and the goal
check reads the whole record beside the agent's claim."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _named(items: List[str]) -> str:
    from src.constants import GOAL_RECORD_NAMED
    more = len(items) - GOAL_RECORD_NAMED
    return "; ".join(items[:GOAL_RECORD_NAMED]) + (f"; {more} more" if more > 0 else "")


def _table(session_id: str) -> Optional[Dict[str, Any]]:
    """{total, open: [...], dropped: [...]} of the started plan's wiki table, None without one."""
    from src.plans import brief, table_state
    cur = brief.current(session_id)
    if cur is None or cur["status"] == brief.WAITING:
        return None
    b = cur["brief"]
    table, gone = brief.table(b), brief.dropped_rows(b)
    if table is None and not gone:
        return None
    return {"total": brief.row_count(table or {}, []), "dropped": gone,
            "open": table_state.open_rows(table or {}, table_state.wiki_pages(cur["owner"]), b.get("sources"),
                                          table_state.ns(b.get("started_at")))}


def _walk(session_id: str) -> Optional[Dict[str, Any]]:
    """The run's walk: {total, checked, skipped, gone, open: [names], started, alone, closed}; None when the chat has
    none. Pages no longer in the wiki count as settled; ``started`` also when nothing is left to walk."""
    from src import constants as C
    from src.plans import table_state
    from src.projects import guided, review_lists, review_slice, review_walk
    from src.vault import review as vault_review
    run = guided.live(session_id)
    if run is None or run["kind"] not in C.REVIEW_PROJECT_KIND_SET:
        return None
    walk = review_walk.load(run["owner"], run["project_id"])
    pages = table_state.wiki_pages(run["owner"])
    todo = [p for p in walk["pages"] if p.get("status") in review_walk.OPEN]
    left = [p for p in todo if not review_lists.is_page_ref(p["path"]) or table_state.key(p["path"]) in pages]
    started = walk["index"] >= 0 or walk["done"]
    if not started and not left:
        sl = review_slice.slice_for_project(run["owner"], run["project_id"]) or {}
        started = not (vault_review.live_paths(run["owner"] or None, sl) if walk["list"] == "wiki"
                       else review_lists.refs(run["owner"], sl))
    return {"total": len(walk["pages"]), "checked": sum(1 for p in walk["pages"] if p.get("status") == "checked"),
            "skipped": sum(1 for p in walk["pages"] if p.get("status") == "skipped"), "gone": len(todo) - len(left),
            "open": [review_walk._name(p) for p in left], "started": started,
            "alone": review_lists.self_walk(walk["list"]), "closed": walk.get("closed") or ""}


def _plan(session_id: str, owner: Any) -> tuple:
    """(plan, its open steps no helper is at) of the chat's approved plan."""
    from src.agent import autonomy
    plan = autonomy._active_plan(session_id, owner)
    return plan, autonomy._open_steps(plan)


def _part(fn, *args, default=None):
    try:
        return fn(*args)
    except Exception:
        logger.warning("goal record: %s not read", fn.__name__, exc_info=True)
        return default


def open_work(session_id: str, owner: Any) -> str:
    """What is still open by the server's own count and how to settle it; '' = nothing."""
    from src import constants as C
    parts = []
    _p, steps = _part(_plan, session_id, owner, default=(None, []))
    if steps:
        parts.append("open plan steps: " + _named([f'{n} "{t[:80]}"' for n, t in steps])
                     + " (do them and tick each with its result; one the goal no longer needs: tick it with why)")
    walk = _part(_walk, session_id)
    if walk and walk["alone"] and (walk["open"] or not walk["started"]):
        parts.append(f"the walk: {len(walk['open'])} of {walk['total']} not reviewed. {C.REVIEW_SELF_WALK_REFUSED}")
    elif walk and not walk["started"]:
        parts.append("the walk with the user has not begun (manage_review walk go=start)")
    elif walk and walk["open"]:
        parts.append(f"the walk: {len(walk['open'])} of {walk['total']} not reviewed: {_named(walk['open'])} "
                     "(the user answers each; what they don't want to go through: manage_review walk go=skip with "
                     "paths, or paths [\"rest\"] for all of these)")
    table = _part(_table, session_id)
    if table and table["open"]:
        parts.append(f"the plan's table: {len(table['open'])} of {table['total']} rows not carried out: "
                     f"{_named(table['open'])} (carry them out; one no longer wanted: propose_plan with the table "
                     "without it, an empty one too; the row stays shown as taken out)")
    if walk and walk["closed"].startswith("failed"):
        parts.append(f"manage_review close {walk['closed']}")
    return " ".join(f"({i}) {p.rstrip('. ')}." for i, p in enumerate(parts, 1))


def _helper_lines(session_id: str, plan: Optional[Dict[str, Any]]) -> List[str]:
    """Plan steps given to a helper that ended without a change, a failed or stopped one, or no helper at all."""
    from src.agent import subagents
    if not plan:
        return []
    rows = [h for h in subagents.list_for_chat(session_id, live_only=False, limit=200) if h.get("plan_id") == plan["id"]]
    out = []
    for n, step in enumerate(plan.get("steps") or [], 1):
        if not step.get("delegate"):
            continue
        mine = [h for h in rows if n in (h.get("plan_steps") or [])]
        if not mine:
            out.append(f"Step {n} was marked for a helper; none ran for it.")
        for h in sorted(mine, key=lambda x: x["number"])[-1:]:
            full = subagents.get(h["id"]) or {}
            said = subagents._did(full.get("calls") or []).strip("; ")
            if said or h["status"] != "done":
                out.append(f"Step {n}: helper #{h['number']} ended {h['status']}" + (f"; {said}" if said else "") + ".")
    return out


def text(session_id: str, owner: Any) -> str:
    """The record for the goal check, '' for a chat without a plan or a run."""
    lines: List[str] = []
    from src.plans import store, verify
    plan = _part(store.note_target, owner, session_id)
    if plan and plan.get("steps"):
        steps = plan["steps"]
        still = [f'{i} "{str(s.get("text") or "")[:80]}"' for i, s in enumerate(steps, 1) if not s.get("done")]
        lines.append(f"Plan steps ticked: {len(steps) - len(still)} of {len(steps)}"
                     + (f"; open: {_named(still)}" if still else "") + ".")
        lines += _part(_helper_lines, session_id, plan, default=[])
        changed = _part(verify._results_text, owner, plan)
        lines.append("Recorded changes per step:\n" + changed if changed else "No recorded changes per step.")
        effects = _part(lambda: verify.gallery_effects(verify._chat_rows(session_id, verify._since(plan))), default=[])
        if effects:
            lines.append(verify._gallery_text(owner, effects))
    table = _part(_table, session_id)
    if table and table["dropped"]:
        from src.plans.brief import DROPPED_LABEL
        lines.append(f"{DROPPED_LABEL}: {_named(table['dropped'])}. The user pressed Start on these: right only when they "
                     "said since that they don't want them or the goal no longer needs them.")
    if table and table["total"]:
        lines.append(f"Table rows carried out: {table['total'] - len(table['open'])} of {table['total']}"
                     + (f"; not: {_named(table['open'])}" if table["open"] else "") + ".")
    walk = _part(_walk, session_id)
    if walk:
        lines.append(f"Walk with the user: {walk['checked']} reviewed, {walk['skipped']} skipped of {walk['total']}"
                     + (f"; {walk['gone']} no longer in the wiki" if walk["gone"] else "")
                     + (f"; not reached: {_named(walk['open'])}" if walk["open"] else "") + ".")
        lines.append("manage_review close: " + (walk["closed"] or "not run") + ".")
    stale = _part(lambda: [r for r in verify.acceptance_state(owner, session_id, plan) if not r["current"]], default=[]) \
        if plan and plan.get("acceptance") else []
    if stale:
        lines.append("Acceptance points without current evidence: "
                     + _named([f"{' '.join(r['text'].split())[:120]} ({r['why']})" for r in stale]) + ".")
    return "\n".join(lines)
