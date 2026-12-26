"""Project lead: the lead's lead_workers tool (start, steer, read, schedule) and a worker's view of its run."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any, Dict, List, Optional, Tuple
from core.jsonutil import loads_or
from src.agent import lead as _lead
from .state import (
    AWAITING,
    BRIEF_LISTS,
    LIVE,
    LeadError,
    RESCOPING,
    SCOPING,
    WORKER_ORIGIN,
    WORKING,
    _LOCK,
    _chats_used,
    _clip,
    _forget_members,
    _iso,
    _numbers,
    _owner,
    _ping,
    _ping_run,
    _plan_order,
    _run_row,
    _short,
    _utcnow,
    _where,
    _where_of,
    _workers,
)

logger = logging.getLogger(__name__)


# ── the lead's tool ───────────────────────────────────────────────────────

from src.tools.utils import invalid_args  # noqa: E402


def _err(message: str) -> dict:
    return {"error": message, "exit_code": 1}


def _ok(text: str, next_step: str, **extra) -> dict:
    return {"output": f"{text}\nNext: {next_step}", "exit_code": 0, **extra}


ACTIONS = ("start", "steer", "reply", "read", "stop", "list", "brief", "rescope", "link", "proposal",
           "wait", "message_lead")


async def tool(args: dict, *, owner: Any, session_id: Optional[str]) -> Tuple[str, dict]:
    """``lead_workers`` -> (desc, result)."""
    try:
        from src.agent.subagents import current_helper
        if current_helper() is not None:
            return "lead_workers: helper", _err("Helpers don't lead workers; report to the main agent.")
    except Exception:
        pass
    action = str(args.get("action") or "list").strip().lower()
    if action not in ACTIONS:
        hint = " A question for the user: ask_user (options as labels or {label, description})." if action == "ask" else ""
        return "lead_workers: bad action", invalid_args(f"Unknown action {action!r}; use one of {', '.join(ACTIONS)}.{hint}")
    run = run_for_chat(session_id)
    if run is None:
        if worker_of(session_id) is not None:
            from src.constants import LEAD_WORKER_ACTIONS
            if action in LEAD_WORKER_ACTIONS:
                return f"lead_workers: {action}", await asyncio.to_thread(_worker_action, session_id, action, args)
            return "lead_workers: worker", _err("Workers don't start or steer workers: lead_workers brief / "
                                                "proposal read your run's brief and moves, message_lead "
                                                "writes to the lead; report to the lead in your final answer.")
        ended = _ended_note(session_id)
        if ended:
            return "lead_workers: run ended", _err(ended)
        return "lead_workers: not a lead", _err("Only a project's lead chat has workers (Hand off on the project "
                                                "page makes one).")
    try:
        if action == "start":
            res = await _start(run, owner, args)
        elif action in ("steer", "reply"):
            res = await _steer(run, owner, args)
        elif action == "read":
            res = _read(run, args)
        elif action == "stop":
            res = await _stop(run, owner, args)
        elif action == "brief":
            res = await _brief(run, owner, args)
        elif action == "rescope":
            res = _rescope(run, owner, args)
        elif action == "link":
            res = _link(run, owner, args)
        elif action == "wait":
            res = _wait(run, args)
        elif action == "proposal":
            res = _ok(_proposal_read(run.get("brief") or {}, _scope_list(args.get("folder"))),
                      "act on it; workers get their part with start scope.")
        elif action == "message_lead":
            res = _err("message_lead is a worker's message to you; reply to one with lead_workers reply, ask the "
                       "user with ask_user.")
        else:
            res = _list(run)
    except LeadError as exc:
        res = _err(str(exc))
    ctl = run.get("control") or {}
    if ctl.get("state") == "paused":
        key = "output" if res.get("exit_code") == 0 else "error"
        res[key] = (str(res.get(key) or "") + f"\nRun state: {ctl['label']}. Nothing new starts until the user "
                    "resumes it: finish this step and end your turn.").strip()
    return f"lead_workers: {action}", res


def _wait(run: Dict[str, Any], args: dict) -> dict:
    """The lead waits for the user (lead/wait.py): nothing continues it until the user ends the wait."""
    from src.questions import store as questions
    until = str(args.get("until") or "user").strip().lower()
    qid = None
    if until == "answer":
        mine = [c for c in questions.cards(run_id=run["id"], status=("open",), any_owner=True)
                if c.get("asker") == "lead"]
        want = str(args.get("question") or "").strip()
        hit = next((c for c in mine if c["id"] == want), None) if want else (mine[-1] if mine else None)
        if hit is None:
            return _err("No open question of yours" + (f" with id {want}" if want else "")
                        + ": ask_user first (blocking waits by itself), or wait until=user.")
        qid = hit["id"]
    workers = _truthy(args.get("workers"))
    w = _lead.start_wait(run["id"], until=until, note=args.get("note") or args.get("message") or "",
                         minutes=args.get("minutes"), workers=workers, question=qid)
    ends = {"answer": f"the answer to {qid}", "user": "the user's next message",
            "time": f"{w.get('at')} (or the user's message)"}[until]
    return _ok(f'Waiting for you: "{w["note"]}" (until {ends}; Resume on the Overview ends it too). Nothing '
               "continues the goal meanwhile"
               + ("; worker results still wake you." if workers else
                  "; worker results and queued workers wait until it ends."),
               "end your turn now: no more work toward the goal in it.")


def _ended_note(session_id: Optional[str]) -> str:
    """The chat led a run that has ended: what the running turn should do now ('' = it never led one)."""
    from core.database import LeadRun
    if not session_id:
        return ""
    db = _lead._db()
    try:
        last = (db.query(LeadRun).filter(LeadRun.session_id == str(session_id))
                .order_by(LeadRun.started_at.desc()).first())
        if last is None or last.status == "active":
            return ""
        what = "reached its goal" if last.status == "done" else "was stopped by the user"
    finally:
        db.close()
    return (f"This project run {what}: no workers or questions any more. Stop here and end your turn with a "
            "short summary of what was done and what is left; don't call lead_workers again.")


def _find_worker(run: Dict[str, Any], ref: Any):
    text = str(ref or "").strip().lower().lstrip("#")
    if text.startswith("w") and text[1:].isdigit():
        text = text[1:]
    db = _lead._db()
    try:
        ws = _workers(db, run["id"])
        hit = None
        for w in ws:
            if text and (text == str(w.number) or text == w.id or text == (w.name or "").strip().lower()
                         or text == w.session_id):
                hit = w
                break
        if hit is None:
            roster = ", ".join(f"W{w.number} {w.name} ({w.status})" for w in ws) or "none yet"
            raise LeadError(f'No worker "{ref}" here; workers: {roster}.')
        return hit.id
    finally:
        db.close()


def _plan_steps(owner: Any, lead_sid: str, step: Any) -> Tuple[Optional[dict], List[Tuple[int, dict]]]:
    """(approved plan, [(1-based number, step)] in plan order); ``step`` = none, one or several numbers."""
    from src.plans import store as plans_store
    plan = plans_store.active_plan(owner, lead_sid)
    if not plan or plan.get("kind") != "plan":
        plan = None
    raw = step if isinstance(step, list) else ([] if step in (None, "", 0, "0") else str(step).replace(",", " ").split())
    try:
        wanted = sorted({int(str(x).strip().lstrip("#")) for x in raw if str(x).strip() not in ("", "0")})
    except (TypeError, ValueError):
        raise LeadError("step must be plan step numbers (1, 2, ... or [2, 3]).")
    if not wanted:
        return plan, []
    if plan is None:
        raise LeadError("There is no approved plan yet: propose one first (propose_plan), or start without step "
                        "(with reason).")
    if not all(x.get("id") for x in plan.get("steps") or []):
        plan = plans_store.ensure_step_ids(owner, plan["id"]) or plan
    steps = plan.get("steps") or []
    bad = [n for n in wanted if not 1 <= n <= len(steps)]
    if bad:
        raise LeadError(f"The plan has steps 1-{len(steps)}.")
    return plan, [(n, steps[n - 1]) for n in wanted]


def _text_list(value: Any, limit: int = 12) -> List[str]:
    if isinstance(value, str):
        value = [v for v in value.split("\n")]
    if not isinstance(value, list):
        return []
    out = [" ".join(str(v or "").lstrip("-*0123456789.) []x").split()) for v in value]
    return [v for v in out if v][:limit]


async def _start(run: Dict[str, Any], owner: Any, args: dict) -> dict:
    from core.database import LeadWorker
    from src.constants import LEAD_TEXT_MAX_CHARS
    from src.agent import autonomy
    from src.agent.subagents import helper_name
    from src.constants import INHERITED_MODE_PLAN
    from src.tools.impl.delegate import parent_mode
    research = _truthy(args.get("research")) and _review_run(run)
    if run.get("phase") == SCOPING and not research:
        return _err("Not on the same page yet: no worker starts before the brief. Write it (lead_workers brief "
                    "goal=... done_when=...), or ask the user what is unclear (ask_user)."
                    + (" Read-only research workers may start now: research=true." if _review_run(run) else ""))
    if run.get("phase") == RESCOPING and not research:
        return _err("Re-scoping: new workers wait for the revised brief (lead_workers brief). Running workers "
                    "go on; steer or stop them meanwhile.")
    if run.get("phase") == AWAITING and not research:
        return _err("The user hasn't pressed Start on your brief yet: no worker starts before it. End the turn; "
                    "Start or the user's change request wakes you.")
    plan, picked = _plan_steps(owner, run["session_id"], args.get("step")) if not research or run.get(
        "phase") == WORKING else (None, [])
    step = picked[0][1] if picked else None
    reason = _short(args.get("reason") or ("Scoping research (read-only)" if research else ""), 300)
    if not picked and not reason:
        return _err("A worker with no plan step needs reason: one short line on why this work sits outside the "
                    "plan (shown under Other work). Or give step (one or several numbers).")
    goal = str(args.get("goal") or "").strip()[:LEAD_TEXT_MAX_CHARS] or (str(step.get("text") or "") if step else "")
    if not goal:
        return _err("start needs a goal (what the worker should reach), or a plan step.")
    check = str(args.get("check") or "").strip()[:LEAD_TEXT_MAX_CHARS] or (str(step.get("check") or "") if step else "")
    ids = [str(x.get("id") or "") for _, x in picked]
    nums = [k for k, _ in picked]
    brief = str(args.get("brief") or "").strip()[:LEAD_TEXT_MAX_CHARS * 2]
    name = _short(args.get("name") or helper_name(goal) or goal, 60)
    persona = _persona_id(args.get("persona")) if args.get("persona") else ""
    steps = _text_list(args.get("steps"))
    scope = _scope_list(args.get("scope"))
    db = _lead._db()
    try:
        ws = _workers(db, run["id"])
        used = _chats_used(_run_row(db, run["id"]), ws)
        if used >= run["limits"]["chats"]:
            limit_hit = used
        else:
            limit_hit = None
        number = max([w.number for w in ws] or [0]) + 1
    finally:
        db.close()
    if limit_hit is not None:
        _lead.pause_run(run["id"], "limit", "chats")
        return _err(f"This run started {limit_hit} of {run['limits']['chats']} worker chats (the user's Max chats): "
                    "the run is paused until the user raises the limit and resumes. Meanwhile steer a finished "
                    "worker to more work after Resume; now end your turn.")
    project_id = run.get("project_id")
    if not project_id:
        return _err("This lead has no project.")
    sid = await asyncio.to_thread(_new_chat, owner, f"W{number} {name}", project_id=project_id,
                                  source_sid=run["session_id"])
    request = dict(autonomy.TURN_REQUEST.get() or {})
    request.pop("preset_id", None)
    request["mode"] = "agent"
    if persona:
        request["preset_id"] = persona
    from src.agent import wakeups
    wid = "wk-" + uuid.uuid4().hex[:10]
    db = _lead._db()
    try:
        db.add(LeadWorker(id=wid, lead_id=run["id"], session_id=sid, owner=_owner(owner) or None, number=number,
                          name=name, step=None, step_ids=json.dumps(ids), reason=None if ids else reason,
                          goal=goal, check=check or None, brief=brief or None,
                          persona=persona or None, status="queued", messages="[]",
                          outside=_lead.lead_outside(run["session_id"]), read_only=bool(research),
                          mode=parent_mode() or None,
                          scope=json.dumps(scope) if scope else None,
                          request_json=wakeups._request_json(request), authority_json=wakeups._authority_json(None)))
        db.commit()
    finally:
        db.close()
    _forget_members()
    _ping_run(run["id"], "worker")
    where = _where(nums).strip(" ()").replace("step", "plan step")
    lines = [f"**Brief from the project lead** · W{number}" + (f" · {where}" if where else ""), "",
             f"**Goal:** {goal}"]
    if check:
        lines += ["", f"**Done-check (the lead judges):** {check}"]
    if brief:
        lines += ["", brief]
    run_part = worker_brief_text(run.get("brief") or {}, scope)
    if run_part:
        lines += ["", run_part]
    await asyncio.to_thread(_save_message, sid, "assistant", "\n".join(lines),
                            {"lead_brief": {"lead_id": run["id"], "worker": wid}})
    if steps:
        try:
            from src.plans import store as plans_store
            await asyncio.to_thread(plans_store.create, _owner(owner) or None, sid, title=name, goal=goal,
                                    steps=steps, kind="checklist", status="approved")
        except Exception:
            logger.debug("worker checklist not made", exc_info=True)
    _touch_plan(run["id"])
    _log(run["session_id"], owner, "lead_worker_added", ref=wid, detail=f"W{number} {name}"[:300])
    started = await schedule(run["id"])
    sl = await _lead.slots(run)
    state = ("running" if wid in started else "queued until the user resumes the run" if run.get("paused_at")
             else "waiting for a free slot")
    table = run_moves(run.get("brief") or {})
    unmatched = [p for p in scope if table and not _part_count(proposal_part(table, [p]))]
    mode = parent_mode()
    return _ok(f'Started W{number} "{name}"' + (" (read-only research)" if research else "")
               + (" (Plan mode limits, as this turn)" if mode == INHERITED_MODE_PLAN else "")
               + (f" for {where}" if where else " (Other work)")
               + f" (chat {sid}; {state}; {sl['parallel']} at once)."
               + (f" Scope with no moves in the table: {', '.join(unmatched)}." if unmatched else ""),
               "start the other steps you can, then end the turn; its result wakes you (don't poll).",
               worker={"id": wid, "number": number, "session_id": sid, "status": "running" if wid in started else "queued"})


# ── a worker's view of its run ────────────────────────────────────────────

def _scope_list(value: Any) -> List[str]:
    """Folder / page paths (start scope, proposal folder)."""
    from src.constants import LEAD_BRIEF_ITEM_CHARS, LEAD_WORKER_SCOPE_MAX
    from src.vault import proposal_tree
    raw = value if isinstance(value, list) else ([value] if isinstance(value, str) else [])
    out: List[str] = []
    for v in raw:
        p = proposal_tree._path(v, LEAD_BRIEF_ITEM_CHARS)
        if p and p.lower() not in {o.lower() for o in out}:
            out.append(p)
    return out[:LEAD_WORKER_SCOPE_MAX]


def _under(path: Any, scope: List[str]) -> bool:
    low = str(path or "").strip("/").lower()
    bare = low[:-3] if low.endswith(".md") else low
    for s in scope:
        s = s.lower()
        s = s[:-3] if s.endswith(".md") else s
        if bare == s or low.startswith(s + "/"):
            return True
    return False


def run_moves(brief: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Run's move table: a structure brief's proposal or a review slice's moves; None without one."""
    prop = brief.get("proposal")
    if isinstance(prop, dict) and any(prop.get(k) for k in ("moves", "merges", "new_folders", "compacts", "removes",
                                                               "rewrites")):
        return prop
    sl = brief.get("slice")
    if isinstance(sl, dict) and any(sl.get(k) for k in ("moves", "merges", "compacts", "removes", "rewrites",
                                                          "new_folders")):
        return {k: sl.get(k) or [] for k in ("moves", "merges", "compacts", "removes", "rewrites", "new_folders",
                                             "keep", "clipped", "tree")}
    return None


def proposal_part(prop: Dict[str, Any], scope: List[str]) -> Dict[str, Any]:
    """Moves / merges / compacts / removes / rewrites / new folders / keep whose source or destination is under
    ``scope`` (all without)."""
    def items(key: str) -> List[Dict[str, Any]]:
        return [m for m in prop.get(key) or [] if isinstance(m, dict)]
    moves, merges, compacts, removes, rewrites = (items(k) for k in ("moves", "merges", "compacts", "removes",
                                                                     "rewrites"))
    folders, keep = list(prop.get("new_folders") or []), list(prop.get("keep") or [])
    if scope:
        moves = [m for m in moves if _under(m.get("from"), scope) or _under(m.get("to"), scope)]
        merges = [m for m in merges if _under(m.get("into"), scope)
                  or any(_under(x, scope) for x in m.get("pages") or [])]
        compacts = [m for m in compacts if _under(m.get("into"), scope)
                    or any(_under(x, scope) for x in m.get("pages") or [])]
        removes = [{**m, "pages": [x for x in m.get("pages") or [] if _under(x, scope)]} for m in removes]
        removes = [m for m in removes if m["pages"]]
        rewrites = [m for m in rewrites if _under(m.get("page"), scope)]
        folders = [f for f in folders if _under(f, scope)]
        keep = [k for k in keep if _under(k, scope)]
    steps = [x for x in ((prop.get("tree") or {}).get("instructions") or []) if isinstance(x, dict)]
    if scope:
        steps = [x for x in steps if _under(x.get("from"), scope) or _under(x.get("to"), scope)
                 or any(_under(p, scope) for p in x.get("pages") or [])]
    return {"moves": moves, "merges": merges, "compacts": compacts, "removes": removes, "rewrites": rewrites,
            "new_folders": folders, "keep": keep, "instructions": steps}


def _part_count(part: Dict[str, Any]) -> int:
    return sum(len(part.get(k) or []) for k in ("moves", "merges", "compacts", "removes", "rewrites", "new_folders"))


def _table_lines(part: Dict[str, Any]) -> List[str]:
    def why(m: Dict[str, Any]) -> str:
        return f" ({m['why']})" if m.get("why") else ""
    lines = [f"- move {m.get('from')} -> {m.get('to')}" for m in part["moves"]]
    lines += [f"- consolidate {', '.join(m.get('pages') or [])} -> {m.get('into')}{why(m)}" for m in part["merges"]]
    lines += [f"- compact {', '.join(m.get('pages') or [])} -> {m.get('into')}{why(m)}" for m in part.get("compacts") or []]
    lines += [f"- remove (to Trash) {', '.join(m.get('pages') or [])}{why(m)}" for m in part.get("removes") or []]
    lines += [f"- rewrite {m.get('page')}{why(m)}" for m in part.get("rewrites") or []]
    if part["new_folders"]:
        lines.append("- new folders: " + ", ".join(part["new_folders"]))
    if part["keep"]:
        lines.append("- stay where they are (keep): " + ", ".join(part["keep"]))
    if part.get("instructions"):
        lines.append("Execution instructions (follow exactly):")
        lines += [f"- {x.get('text')}" for x in part["instructions"]]
    return lines


def _brief_lines(brief: Dict[str, Any]) -> List[str]:
    lines = [f"Project goal: {_short(brief.get('goal'), 600)}"]
    if brief.get("done_when"):
        lines.append(f"Done when: {_short(brief.get('done_when'), 400)}")
    for key in BRIEF_LISTS:
        if brief.get(key):
            lines.append(key.replace("_", " ").capitalize() + ": " + "; ".join(brief[key]))
    sl = brief.get("slice") if isinstance(brief.get("slice"), dict) else {}
    if sl:
        lines.append(f"Slice: {sl.get('topic') or ''}" + (f"; must: {'; '.join(sl['must'])}" if sl.get("must") else ""))
        for m in sl.get("must_not") or []:
            lines.append(f"Must not: {m.get('what')}" + (f" (belongs in {m['where']})" if m.get("where") else ""))
        if sl.get("should"):
            lines.append(f"Structure it should have: {_short(sl['should'], 800)}")
    why = (brief.get("proposal") or {}).get("why") if isinstance(brief.get("proposal"), dict) else ""
    if why:
        lines.append(f"Why (the proposal): {_short(why, 800)}")
    return lines


def _table_text(brief: Dict[str, Any], scope: List[str]) -> List[str]:
    prop = run_moves(brief)
    if prop is None:
        return []
    part, total = proposal_part(prop, scope), _part_count(proposal_part(prop, []))
    if scope:
        head = f"Moves under {', '.join(scope)} ({_part_count(part)} of {total} in the table):"
    else:
        head = f"Move table ({total} items):"
    body = _table_lines(part) or ["- nothing listed there: those pages stay where they are"]
    tail = ["Pages the table doesn't list stay where they are."]
    if prop.get("clipped"):
        tail.append(f"The table was cut at {total} items ({prop['clipped']} more): message_lead for the rest.")
    return [head] + body + tail


def _capped(lines: List[str], cap: int, pointer: str) -> str:
    text = "\n".join(lines)
    if len(text) <= cap:
        return text
    cut = text[:cap].rsplit("\n", 1)[0]
    return cut + "\n" + pointer


def worker_brief_text(brief: Dict[str, Any], scope: List[str]) -> str:
    """Run part of a worker's first message: project brief and its part of the table, whole up to the tool
    result size (beyond that the reads below spill like any tool result)."""
    from src.constants import TOOL_RESULT_MAX_CHARS
    if not brief:
        return ""
    lines = ["**Project brief** (lead_workers brief reads it again):"] + _brief_lines(brief)
    table = _table_text(brief, scope)
    if table:
        lines += [""] + table
    return _capped(lines, TOOL_RESULT_MAX_CHARS, "[the rest: lead_workers proposal folder=<path>]")


def _proposal_read(brief: Dict[str, Any], scope: List[str]) -> str:
    table = _table_text(brief, scope)
    if not table:
        return "This run's brief has no move table."
    why = (brief.get("proposal") or {}).get("why") if isinstance(brief.get("proposal"), dict) else ""
    lines = ([f"Why: {_short(why, 800)}"] if why else []) + table
    return "\n".join(lines)


def _worker_action(session_id: str, action: str, args: dict) -> dict:
    """A live worker's read of its own run (brief, proposal) or its message to the lead (message_lead)."""
    db = _lead._db()
    try:
        w = _lead._worker_for_chat(db, session_id)
        row = _run_row(db, w.lead_id) if w is not None else None
        if w is not None and row is not None and (row.status != "active" or w.status not in LIVE):
            return _err(("This project run has ended" if row.status != "active" else f"Your work in this run has "
                         f"ended ({w.status})") + ": stop here and end your turn with a short report of what you "
                        "did and what is left.")
        if w is None or row is None:
            return _err("This chat is not a live worker of an active run: there is no run brief to read.")
        brief, scope = loads_or(row.brief, {}), loads_or(w.scope, [])
        me = {"id": w.id, "number": w.number, "name": w.name, "lead_id": w.lead_id, "goal": w.goal or "",
              "check": w.check or "", "brief": w.brief or "", "where": _where_of(w), "outside": bool(w.outside)}
    finally:
        db.close()
    if action == "message_lead":
        return _message_lead(me, args)
    if action == "brief":
        lines = [f"Run brief (revision {int(brief.get('revision') or 1)}):"] + (_brief_lines(brief) if brief else [])
        lines += ["", f'You: W{me["number"]} "{me["name"]}"{me["where"]}. Goal: {me["goal"]}']
        if me["check"]:
            lines.append(f"Done-check: {me['check']}")
        if me["brief"]:
            lines += ["The lead's brief to you:", me["brief"]]
        table = _table_text(brief, scope)
        if table:
            lines += [""] + table
            if scope:
                lines.append("Whole table: lead_workers proposal (folder= narrows it).")
        text = "\n".join(lines)
    else:
        text = _proposal_read(brief, _scope_list(args.get("folder")))
    res = {"output": text, "exit_code": 0}
    if me["outside"]:
        res["untrusted_content"] = True
    return res


def _talk_add(w, by: str, text: str, *, wait: bool = False) -> None:
    """One worker <-> lead message on the worker row (caller commits)."""
    from src.constants import LEAD_TALK_KEEP
    items = [i for i in loads_or(getattr(w, "talk", None), []) if isinstance(i, dict)]
    item = {"by": by, "text": text, "at": _iso(_utcnow())}
    if wait:
        item["wait"] = True
    items.append(item)
    w.talk = json.dumps(items[-LEAD_TALK_KEEP:])


def talk_of(w, limit: int = 0) -> List[Dict[str, Any]]:
    items = [i for i in loads_or(getattr(w, "talk", None), []) if isinstance(i, dict) and i.get("text")]
    return items[-limit:] if limit else items


def _message_lead(me: Dict[str, Any], args: dict) -> dict:
    """Worker's message to its lead (info, question, heads-up): a lead event that wakes it; wait=true pauses
    the worker (blocked, waiting for the lead) until the reply."""
    from core.database import LeadEvent, LeadWorker
    from src.constants import LEAD_MESSAGE_OPEN_MAX, LEAD_TEXT_MAX_CHARS
    text = str(args.get("message") or args.get("text") or "").strip()[:LEAD_TEXT_MAX_CHARS]
    if not text:
        return _err("message_lead needs message: what you tell or ask the lead (a question: name the missing "
                    "item and step).")
    wait = _truthy(args.get("wait"))
    with _LOCK:
        db = _lead._db()
        try:
            unread = (db.query(LeadEvent).filter(LeadEvent.lead_id == me["lead_id"], LeadEvent.worker_id == me["id"],
                                                 LeadEvent.kind == "message", LeadEvent.delivered.is_(False)).count())
            if unread >= LEAD_MESSAGE_OPEN_MAX:
                return _err("The lead hasn't read your earlier messages yet: carry on with what doesn't depend on "
                            "them, or end the turn.")
            w = db.query(LeadWorker).filter(LeadWorker.id == me["id"]).first()
            if w is None or w.status not in LIVE:
                return _err("This worker is no longer live.")
            _talk_add(w, "worker", text, wait=wait)
            if wait:
                w.waiting_lead, w.status = _utcnow(), "blocked"
            db.commit()
        finally:
            db.close()
    label = f'W{me["number"]} "{me["name"]}"{me["where"]}'
    _event(me["lead_id"], "message", f'{label} to you' + (" (waiting for your reply)" if wait else "")
           + f': "{text}" Reply with lead_workers reply worker=W{me["number"]} message=...', worker_id=me["id"])
    _ping_run(me["lead_id"], "worker")
    _touch_plan(me["lead_id"])
    _wake_run(me["lead_id"], f"{label} wrote to you.")
    if wait:
        return _ok("Sent to the lead; you wait for its reply (blocked: waiting for the lead).",
                   "end the turn now: the lead's reply wakes you; don't guess the missing part.")
    return _ok("Sent to the lead; a reply comes as a [Lead] message at a later step.",
               "carry on with what doesn't depend on it.")


def worker_escalated(worker: Dict[str, Any], card: Dict[str, Any]) -> None:
    """A worker asked the user itself (ask_user escalate): the lead hears of it, the card is on the project."""
    label = f'W{worker.get("number")} "{worker.get("name") or ""}"'
    _event(worker["lead_id"], "message", f'{label} asked the user directly ({card["id"]}): "'
           + _short(card.get("title"), 300) + '". Its answer goes to the worker.', worker_id=worker.get("id"))
    _ping_run(worker["lead_id"], "worker")


def worker_question_settled(card: Dict[str, Any]) -> None:
    """The user answered a worker's own question: the lead's event list says so."""
    if not card.get("run_id"):
        return
    who = card.get("asker_label") or "A worker"
    _event(card["run_id"], "message", f'The user answered {who}\'s question ({card["id"]}): "'
           + _short(card.get("title"), 200) + '".', worker_id=card.get("worker_id"))


def _touch_plan(run_id: str) -> None:
    """A worker's link or state changed: the lead plan's note and pings follow (no plan version bump)."""
    try:
        from src.plans import store as plans_store
        db = _lead._db()
        try:
            row = _run_row(db, run_id)
            owner, lead_sid = (row.owner, row.session_id) if row is not None else (None, None)
        finally:
            db.close()
        plan = plans_store.current(owner, lead_sid) if lead_sid else None
        if plan and plan.get("kind") == "plan":
            plans_store.touch(owner, plan["id"])
    except Exception:
        logger.debug("lead plan not touched", exc_info=True)


async def schedule(run_id: str) -> List[str]:
    """Start queued workers up to the free slots (shared fairly with the project's other runs on the same model
    host); then the other runs' queued workers get any slot left. Returns this run's started worker ids."""
    picked = await _schedule_one(run_id)
    for other in _sibling_ids(run_id, queued_only=True):
        await _schedule_one(other)
    return picked


def _sibling_ids(run_id: str, *, queued_only: bool = False) -> List[str]:
    """Other active, unpaused runs of the run's project on the same model host (lead chat endpoint)."""
    from core.database import LeadRun, LeadWorker, Session as DbSession
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is None or not row.project_id:
            return []
        url = lambda sid: db.query(DbSession.endpoint_url).filter(DbSession.id == sid).scalar() or ""  # noqa: E731
        mine = url(row.session_id)
        out = []
        for r in db.query(LeadRun).filter(LeadRun.project_id == row.project_id, LeadRun.status == "active",
                                          LeadRun.id != run_id, LeadRun.paused_at.is_(None)).all():
            if url(r.session_id) != mine:
                continue
            if queued_only and db.query(LeadWorker.id).filter(LeadWorker.lead_id == r.id,
                                                              LeadWorker.status == "queued").first() is None:
                continue
            out.append(r.id)
        return out
    finally:
        db.close()


def _host_share(db, run_id: str, host: int) -> Tuple[int, int]:
    """(running in the project's other runs on the host, this run's fair share of ``host`` slots while one of
    them waits for its share; else ``host``)."""
    from core.database import LeadWorker
    others = _sibling_ids(run_id)
    if not others:
        return 0, host
    load = {}
    for lid, status in db.query(LeadWorker.lead_id, LeadWorker.status).filter(
            LeadWorker.lead_id.in_(others), LeadWorker.status.in_(("running", "queued"))).all():
        r, q = load.get(lid, (0, 0))
        load[lid] = (r + (status == "running"), q + (status == "queued"))
    share = max(1, host // (1 + len(others)))
    wanting = any(q and r < share for r, q in load.values())
    return sum(r for r, _q in load.values()), (share if wanting else host)


async def _schedule_one(run_id: str) -> List[str]:
    db = _lead._db()
    try:
        row = _run_row(db, run_id)
        if row is None or row.status != "active" or getattr(row, "paused_at", None):
            return []
        if _lead.holds_events(row):
            return []
        only_read = _phase(row) != WORKING
        if only_read and not _is_review(db, row):
            return []
        run = _run_view(db, row, workers=False)
        lead_wants = not _lead._turn_active(row.session_id) and _lead_pending(db, row)
    finally:
        db.close()
    sl = await _lead.slots(run)
    parallel = sl["parallel"]
    host = int(sl.get("host_parallel") or parallel)
    if lead_wants and sl.get("total") is not None and parallel >= int(sl["total"]):
        parallel -= 1
    picked = []
    with _LOCK:
        db = _lead._db()
        try:
            other_running, share = _host_share(db, run_id, host)
            parallel = max(0, min(parallel, share, host - other_running))
            ws = _workers(db, run_id)
            running = sum(1 for w in ws if w.status == "running")
            for w in ws:
                if w.status != "queued" or running >= parallel or (only_read and not w.read_only):
                    continue
                w.status, w.started_at = "running", _utcnow()
                running += 1
                picked.append(w.id)
            db.commit()
        finally:
            db.close()
    if picked:
        _ping_run(run_id, "worker")
    for wid in picked:
        await asyncio.to_thread(_begin, wid)
    return picked


def _begin(worker_id: str) -> None:
    """Worker's goal starts and its first turn fires."""
    from core.database import LeadWorker
    from src.agent import goals, wakeups
    db = _lead._db()
    try:
        w = db.query(LeadWorker).filter(LeadWorker.id == worker_id).first()
        if w is None:
            return
        sid, owner, goal, check, lead_id = w.session_id, w.owner, w.goal, w.check, w.lead_id
        request, authority = wakeups._request_of(w.request_json), w.authority_json
    finally:
        db.close()
    from src.agent import autonomy
    autonomy.resume(sid, owner)
    goals.start(sid, owner, _goal_text(goal, check or ""))
    _touch_plan(lead_id)
    wakeups.add_server(sid, owner, kind="turn_end", origin=WORKER_ORIGIN, note=FIRST_NOTE,
                       request=request, authority=authority)
    wakeups.fire_turn_end(sid, turn_id=None)
    _log(sid, owner, "lead_worker_started", ref=worker_id)


async def _steer(run: Dict[str, Any], owner: Any, args: dict) -> dict:
    from core.database import LeadWorker
    from src.agent import goals, wakeups
    from src.constants import LEAD_TEXT_MAX_CHARS
    message = str(args.get("message") or "").strip()[:LEAD_TEXT_MAX_CHARS]
    if not message:
        return _err("steer needs a message: what the worker should change or do next.")
    wid = _find_worker(run, args.get("worker"))
    reopen = False
    db = _lead._db()
    try:
        w = db.query(LeadWorker).filter(LeadWorker.id == wid).first()
        if w.status in ("checking", "done", "failed", "stopped"):
            reopen = True
            w.status, w.ended_at, w.started_at = "queued", None, w.started_at or _utcnow()
        items = loads_or(w.messages, [])
        items.append({"text": message, "at": _iso(_utcnow())})
        w.messages = json.dumps(items[-10:])
        _talk_add(w, "lead", message)
        w.waiting_lead = None
        w.outside = bool(w.outside) or _lead.lead_outside(run["session_id"])
        db.commit()
        sid, number, name, status = w.session_id, w.number, w.name, w.status
        request, authority = wakeups._request_of(w.request_json), w.authority_json
        goal, check = w.goal, w.check
    finally:
        db.close()
    _ping_run(run["id"], "worker")
    if reopen:
        started = await schedule(run["id"])
        if wid in started:
            return _ok(f'W{number} "{name}" got its goal back with your message and runs again.',
                       "end the turn; its result wakes you.")
        return _ok(f'W{number} "{name}" got your message; it runs again when a slot frees.',
                   "end the turn; its result wakes you.")
    if status == "running" or status == "blocked":
        from src.agent import autonomy
        autonomy.resume(sid, owner)
        if goals.active(sid) is None:
            goals.start(sid, owner, _goal_text(goal, check or ""))
        try:
            from src.agent import runs as agent_runs
            busy = agent_runs.is_active(sid)
        except Exception:
            busy = False
        if not busy:
            wakeups.add_server(sid, owner, kind="turn_end", origin=WORKER_ORIGIN, note="Message from the lead.",
                               request=request, authority=authority)
            wakeups.fire_turn_end(sid, turn_id=None)
    return _ok(f'Message for W{number} "{name}" saved; it reads it at its next step.',
               "end the turn unless other steps can start; its result wakes you.")


def _numbers_of_view(run: Dict[str, Any], view: Dict[str, Any]) -> List[int]:
    return _numbers(_plan_order(run.get("owner") or None, run["session_id"]), view.get("step_ids") or [])


def _read(run: Dict[str, Any], args: dict) -> dict:
    from core.database import LeadWorker
    from src.constants import LEAD_RESULT_MAX_CHARS
    from src.plans import store as plans_store
    from src.agent import goals
    wid = _find_worker(run, args.get("worker"))
    db = _lead._db()
    try:
        w = db.query(LeadWorker).filter(LeadWorker.id == wid).first()
        view = _worker_view(w, full=True)
        owner = w.owner
    finally:
        db.close()
    lines = [f'W{view["number"]} "{view["name"]}" · {view["status"]}'
             + _where(_numbers_of_view(run, view)).replace(" (", " · ").rstrip(")") + f" · chat {view['session_id']}",
             f"Goal: {view['goal']}"]
    if view["check"]:
        lines.append(f"Done-check: {view['check']}")
    g = goals.latest(view["session_id"])
    if g:
        lines.append(f"Its goal: {g['status']} · {g['turns']} turns"
                     + (f" · {g['progress_text']}" if g.get("progress_text") else "")
                     + (f" · {g['reason']}" if g.get("reason") else ""))
    plan = plans_store.active_plan(owner, view["session_id"])
    if plan:
        steps = plan.get("steps") or []
        lines.append(f"Its checklist {sum(1 for s in steps if s.get('done'))}/{len(steps)}: "
                     + "; ".join(("[x] " if s.get("done") else "[ ] ") + str(s.get("text") or "")[:80] for s in steps))
    if view["last_line"]:
        lines.append(f"Last line: {view['last_line']}")
    lines.append("Result:\n" + (_clip(view["result"], LEAD_RESULT_MAX_CHARS) if view["result"]
                                else "(none yet: it is still working)"))
    return _ok("\n".join(lines), "judge the result against the done-check; tick the step with update_steps "
               "{\"step\": N, \"done\": true, \"result\": \"...\"} or steer the worker.")


def _link(run: Dict[str, Any], owner: Any, args: dict) -> dict:
    """Re-link a worker to zero, one or several plan steps (it shows under the first)."""
    from core.database import LeadWorker
    wid = _find_worker(run, args.get("worker"))
    plan, picked = _plan_steps(owner, run["session_id"], args.get("step"))
    reason = _short(args.get("reason") or "", 300)
    db = _lead._db()
    try:
        w = db.query(LeadWorker).filter(LeadWorker.id == wid).first()
        if not picked and not (reason or w.reason):
            return _err("Unlinking needs reason: why this work sits outside the plan (shown under Other work).")
        w.step_ids = json.dumps([str(x.get("id") or "") for _, x in picked])
        if reason or not picked:
            w.reason = reason or w.reason
        number, name = w.number, w.name
        db.commit()
    finally:
        db.close()
    _ping_run(run["id"], "worker")
    _touch_plan(run["id"])
    where = _where([k for k, _ in picked])
    return _ok(f'W{number} "{name}" now' + (f" covers{where.replace('(', '').replace(')', '')}" if where
                                            else " sits under Other work") + ".",
               "carry on; its result wakes you.")


def _list(run: Dict[str, Any]) -> dict:
    full = get(run.get("owner") or None, run["id"]) or run
    ws = full.get("workers") or []
    if not ws:
        return _ok("No workers yet.", "start one per plan step: lead_workers start step=N goal=... brief=...")
    lines = [f'W{w["number"]} "{w["name"]}"' + (_where(w.get("steps") or []) or " (other work)") + f" {w['status']}"
             + (f" · {w['last_line']}" if w["last_line"] else "") for w in ws]
    return _ok("\n".join(lines), "end the turn while workers run; their results wake you.")


async def _stop(run: Dict[str, Any], owner: Any, args: dict) -> dict:
    wid = _find_worker(run, args.get("worker"))
    view = await asyncio.to_thread(stop_worker, wid, by="lead", reason="the lead stopped it")
    return _ok(f'W{view["number"]} "{view["name"]}" stopped (what it did stays in its chat).',
               "start another worker for the step or do it yourself.")


from .views import _is_review, _phase, _run_view, _worker_view, run_for_chat, worker_of
from .chats import _event, _goal_text, _log, _new_chat, _persona_id, _save_message, _wake_run, get
from .rounds import FIRST_NOTE
from .brief import _brief, _notify, _project_name, _rescope, _review_run, _truthy
from .workers import stop_worker
from .reports import _lead_pending
