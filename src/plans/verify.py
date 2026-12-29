"""One check turn after a plan's last tick (setting ``plan_verify``): reads until a verdict; a failed verdict
turns the same turn into work on the reopened step(s)."""
from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from typing import Any, List, Optional

logger = logging.getLogger(__name__)

ORIGIN = "verify"
NOTE = "Check that the finished plan met its goal."
from src.constants import EVIDENCE_RULE  # noqa: E402
FRAME = ("[Plan check] Every step of the approved plan is ticked. Before it counts as done, check that the goal "
         "was really met. Until your verdict, use read-only tools only (read files, list, search, run read-only "
         "checks, read pages and documents, inspect media) and change nothing; a failed verdict opens the tools "
         "for the reopened step(s) in this same turn. The data block below holds the plan (goal, steps, step "
         "results and notes, the acceptance points with their evidence state: the user's, and (proposed) ones you "
         "drafted), what each step's turn changed, the user's messages since the plan was approved, and any Gallery "
         "items made or replaced since then as read now (with each visual's render report). " + EVIDENCE_RULE[0].upper()
         + EVIDENCE_RULE[1:] + ". Check: (1) each acceptance point: met only with current evidence; a tool result "
         "that contradicts it fails it; for a point without current evidence, read or inspect the deliverable "
         "and tick it with that call's evidence id (update_acceptance {\"ticks\": [{\"item\": \"<id>\", \"met\": "
         "true, \"evidence\": [\"ev...\"]}]}) or fail it; a point waived by the user is settled (no evidence needed); a "
         "(proposed) point that misreads the request is a finding; (2) the goal and step text against the user's "
         "latest choices in those messages: a later choice wins, and plan text that drifted from it is a finding; "
         "(3) each step result or note against the state you read now (a note saying something was not done while "
         "it was, or the reverse, is a finding); (4) each claim the answers made (changed in place, saved, sent, "
         "passing, nothing overdue) against a live read or a recorded effect. Then report once with report_plan_check: "
         "{\"passed\": true, \"note\": \"what you checked, with evidence ids\"}, or {\"passed\": false, \"note\": "
         "\"each drift or gap\", \"redo_steps\": [3], \"reopen_points\": [\"a1b2c\"]} (the steps to redo, the "
         "points the evidence contradicts). Steps are fixed until the verdict. A pass is refused while a point lacks current evidence. Your answer to the user: one or "
         "two lines with the verdict; the earlier answer is already shown, never repeat it.")
NO_VERDICT_NOTE = "The check turn ended without a verdict."
REWORK_TURN: ContextVar[str] = ContextVar("outis_plan_check_rework", default="")
REWORK_NOTE = ("[Plan check failed] Step {steps} reopened. The check's read-only limits are lifted for the rest of "
               "this turn: do the reopened work now with the tools a plan step has, look at the result, then tick "
               "the step(s) again (update_steps {{\"step\": N, \"done\": true, \"result\": \"...\"}}). The plan check "
               "then runs again in its own turn after this one; do not call report_plan_check yourself.")
RECHECK_REFUSAL = ("The re-check runs in its own turn after this one. Finish the reopened step(s) and tick them "
                   "(update_steps {\"step\": N, \"done\": true, \"result\": \"...\"}); do not report the verdict here.")
NO_CHECK_REFUSAL = ("No plan check is running in this chat: the server starts one after the last step of an "
                    "approved plan is ticked. Tick steps with update_steps {\"step\": N, \"done\": true, "
                    "\"result\": \"...\"}.")
STOPPED_NOTE = "You stopped the check."


def _results_text(owner: Any, plan: dict) -> str:
    try:
        from src.plans import results
        steps = results.step_results(owner, plan).get("steps") or {}
    except Exception:
        logger.debug("plan check: step results not read", exc_info=True)
        return ""
    lines: List[str] = []
    for key in sorted(steps, key=lambda k: int(k)):
        entry = steps[key]
        nums = ", ".join(str(i + 1) for i in entry.get("steps") or [])
        items = [f"{it.get('kind')}: {it.get('path') or it.get('label')} ({it.get('change')}"
                 + (f", {it['detail']}" if it.get("detail") else "") + ")" for it in entry.get("items") or []]
        more = f" (+{entry['more']} more)" if entry.get("more") else ""
        lines.append(f"Step {nums} changed: " + "; ".join(items) + more)
    return "\n".join(lines)


def _since(plan: dict):
    """Naive UTC datetime of the plan's approval (None = unknown)."""
    from datetime import datetime, timezone
    raw = str(plan.get("started_at") or "").strip()
    if not raw:
        return None
    try:
        at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at


def _chat_rows(session_id: str, since) -> List[tuple]:
    """(role, content, metadata) of the chat's messages since ``since``, oldest first (live + compacted)."""
    from core.database import ChatMessage, ChatMessageArchive, SessionLocal
    rows: List[tuple] = []
    with SessionLocal() as db:
        for model in (ChatMessage, ChatMessageArchive):
            q = db.query(model.role, model.content, model.meta_data, model.timestamp).filter(
                model.session_id == session_id)
            if since is not None:
                q = q.filter(model.timestamp >= since)
            rows += [tuple(r) for r in q.all()]
    rows.sort(key=lambda r: (r[3] is None, r[3] or 0))
    return [(r[0], r[1], r[2]) for r in rows]


def _user_text(rows: List[tuple]) -> str:
    from src.constants import PLAN_VERIFY_USER_MSG_CHARS, PLAN_VERIFY_USER_MSGS
    users = [" ".join(str(c or "").split()) for role, c, _m in rows if role == "user" and str(c or "").strip()]
    shown = users[-PLAN_VERIFY_USER_MSGS:]
    lines = [f"- {u[:PLAN_VERIFY_USER_MSG_CHARS]}" + ("…" if len(u) > PLAN_VERIFY_USER_MSG_CHARS else "")
             for u in shown]
    head = f"(the last {len(shown)} of {len(users)})" if len(users) > len(shown) else "(oldest first; last = latest)"
    return f"User messages since the plan was approved {head}:\n" + "\n".join(lines) if lines else ""


def gallery_effects(rows: List[tuple]) -> List[dict]:
    """Gallery images the turns' tool calls made or replaced (structured effects: image_id + replaced), in order
    of first use: [{id, tool, created, replaced, calls}]."""
    from core.jsonutil import loads_or
    out: dict = {}
    for role, _c, meta in rows:
        if role != "assistant":
            continue
        for ev in (loads_or(meta, {}) or {}).get("tool_events") or []:
            if not isinstance(ev, dict) or not ev.get("image_id") or ev.get("exit_code") not in (None, 0):
                continue
            e = out.setdefault(str(ev["image_id"]), {"id": str(ev["image_id"]), "tool": ev.get("tool") or "",
                                                     "created": 0, "replaced": 0, "unknown": 0, "calls": 0})
            e["calls"] += 1
            key = "replaced" if ev.get("replaced") is True else "created" if ev.get("replaced") is False else "unknown"
            e[key] += 1
    return list(out.values())


def _gallery_text(owner: Any, effects: List[dict]) -> str:
    """Each item as read now (title, path, in the Gallery or not) with how the turns touched it."""
    from src.constants import PLAN_VERIFY_GALLERY_MAX
    if not effects:
        return ""
    rows = {}
    try:
        from core.database import GalleryImage, SessionLocal
        from src.gallery import albums as ga
        with SessionLocal() as db:
            q = ga._owner_filter(db.query(GalleryImage).filter(
                GalleryImage.id.in_([e["id"] for e in effects[:PLAN_VERIFY_GALLERY_MAX]])), owner)
            rows = {r.id: r for r in q.all()}
    except Exception:
        logger.debug("plan check: Gallery rows not read", exc_info=True)
    lines = []
    for e in effects[:PLAN_VERIFY_GALLERY_MAX]:
        r = rows.get(e["id"])
        state = ("not found" if r is None else ("in the Trash" if not r.is_active else "in the Gallery")
                 + (f", {r.prompt!r}" if r.prompt else "") + (f", {r.vault_path}" if r.vault_path else ""))
        how = ", ".join(f"{k} x{e[k]}" for k in ("created", "replaced", "unknown") if e[k])
        lines.append(f"- {e['id']} ({e['tool']}: {how}): {state}")
    more = f"\n(+{len(effects) - PLAN_VERIFY_GALLERY_MAX} more)" if len(effects) > PLAN_VERIFY_GALLERY_MAX else ""
    return ("Gallery items since the plan was approved (created = a new item; replaced = re-rendered in place; "
            "unknown = not recorded), as read now:\n" + "\n".join(lines) + more)


def acceptance_state(owner: Any, session_id: Optional[str], plan: dict) -> List[dict]:
    """Each acceptance point with ``current`` (met with evidence that still describes the current file) and ``why``
    when not."""
    from src.constants import ACCEPTANCE_USER_EVIDENCE
    from src.plans import acceptance
    out = []
    for it in acceptance.items(plan):
        row = dict(it)
        if it.get("state") == "waived":
            row.update(current=True, why="")
        elif it.get("state") != "met":
            row.update(current=False, why="not met" if it.get("state") == "failed" else "no evidence")
        elif it.get("evidence") == [ACCEPTANCE_USER_EVIDENCE]:
            row.update(current=True, why="")
        else:
            _good, bad = acceptance.check_evidence(owner, session_id, it.get("evidence") or [])
            row.update(current=not bad, why="; ".join(bad))
        out.append(row)
    return out


def _acceptance_text(owner: Any, session_id: Optional[str], plan: dict) -> str:
    from src import constants as C
    from src.plans import acceptance
    rows = acceptance_state(owner, session_id, plan)
    if not rows:
        return ""
    lines = []
    for r in rows:
        state = ((r.get("note") or C.ACCEPTANCE_WAIVED_LABEL) if r.get("state") == "waived"
                 else "met, evidence " + ", ".join(r.get("evidence") or []) if r["current"]
                 else f"OPEN ({r['why']})")
        whose = " (the user's)" if r.get("by") == "user" else " (proposed)" if acceptance.is_proposed(r) else ""
        lines.append(f"- {r['id']}: {r['text']} [{state}]{whose}")
    return "Acceptance points (tick with evidence ids or fail them):\n" + "\n".join(lines)


def _visual_ids(owner: Any, plan: dict, effects: List[dict]) -> List[str]:
    """Gallery visuals the check looks at: those the points' evidence saw, then those made since approval."""
    ids: List[str] = []
    for it in plan.get("acceptance") or []:
        for seen in it.get("seen") or []:
            sub = str(seen.get("subject") or "")
            if sub.startswith("gallery:"):
                ids.append(sub.removeprefix("gallery:"))
    from src.constants import VISUAL_MAKE_TOOLS
    ids += [e["id"] for e in effects if e.get("tool") in VISUAL_MAKE_TOOLS]
    return list(dict.fromkeys(ids))


def _reports_text(owner: Any, plan: dict, effects: List[dict]) -> str:
    """Render report (engine facts + contradiction notes) of each visual, as stored for its current file."""
    from src.constants import PLAN_VERIFY_REPORT_CHARS, PLAN_VERIFY_VISUALS
    from src.gallery.visuals import render_report as RR
    blocks = []
    for iid in _visual_ids(owner, plan, effects)[:PLAN_VERIFY_VISUALS]:
        try:
            ev = RR.evidence(owner, iid, images=False)
        except Exception:
            continue
        if not ev.get("text"):
            continue
        text = ev["text"][:PLAN_VERIFY_REPORT_CHARS]
        blocks.append(f"Render report of gallery:{iid} (file {str(ev.get('file_hash') or '')[:8]}; frames: "
                      f"inspect_media path=\"gallery:{iid}\" at_beats=true):\n{text}")
    return "\n\n".join(blocks)


def messages(owner: Any, session_id: Optional[str]) -> List[dict]:
    """Check turn's frame + plan data block; [] when no plan is verifying."""
    from src.plans import store as plans_store
    from src.trust.prompt_security import untrusted_context_message
    plan = plans_store.verifying_plan(owner, session_id)
    if plan is None:
        return []
    body = plans_store.plan_text(plan)
    changed = _results_text(owner, plan)
    data = body + ("\n\nWhat the step turns changed:\n" + changed if changed else "\n\nNo recorded changes per step.")
    try:
        rows = _chat_rows(session_id, _since(plan)) if session_id else []
    except Exception:
        logger.debug("plan check: chat since approval not read", exc_info=True)
        rows = []
    effects = gallery_effects(rows)
    extra = [t for t in (_user_text(rows), _gallery_text(owner, effects), _acceptance_text(owner, session_id, plan),
                         _reports_text(owner, plan, effects)) if t]
    if extra:
        data += "\n\n" + "\n\n".join(extra)
    return [{"role": "system", "content": FRAME, "metadata": {"plan_verify": plan["id"]}},
            untrusted_context_message("plan to check", data, arm_tool_gate=False)]


def disabled_tools() -> set:
    """Plan mode's set minus the planning tools (verdict, acceptance ticks); helpers allowed (they inherit
    this set). Step ticks are refused by update_steps itself while the plan is verifying."""
    from src.constants import PLAN_TOOLS
    from src.trust.security import plan_mode_disabled_tools
    return (set(plan_mode_disabled_tools()) | {"propose_plan", "schedule_wakeup", "update_goal"}) - PLAN_TOOLS


def arm(session_id: str, owner: Any, *, request: Any = None, authority: Any = None) -> Optional[str]:
    """Server wakeup for the check turn, fired now; None if one is armed."""
    from src.agent import wakeups
    if any(w.get("origin") == ORIGIN for w in wakeups.list_for_chat(session_id, pending_only=True)):
        return None
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin=ORIGIN, note=NOTE,
                             request=request, authority=authority, dedupe=False)
    wakeups.fire_turn_end(session_id, turn_id=None)
    return wid


def end_without_verdict(session_id: str, owner: Any) -> Optional[dict]:
    """Check turn ended, plan still verifying: marked unchecked, plan open with its last step reopened, paused."""
    from src.plans import store as plans_store
    plan = plans_store.verifying_plan(owner, session_id)
    if plan is None:
        return None
    return plans_store.finish_verify(owner, plan["id"], passed=None, note=NO_VERDICT_NOTE, by="server")


def stop(session_id: str, owner: Any, *, by: str = "user") -> Optional[dict]:
    """User Stop: cancel the check; marked stopped, plan open with its last step reopened, paused."""
    from src.agent import wakeups
    from src.plans import store as plans_store
    try:
        wakeups.cancel_where(session_id, origin=ORIGIN, reason="you stopped the plan check")
    except Exception:
        logger.debug("plan check wakeup not cancelled", exc_info=True)
    plan = plans_store.verifying_plan(owner, session_id)
    if plan is None:
        return None
    note = STOPPED_NOTE if by == "user" else "Background work in this chat was stopped."
    return plans_store.finish_verify(owner, plan["id"], passed=None, note=note, by=by)


def verdict(owner: Any, session_id: Optional[str], parsed: dict) -> tuple:
    """report_plan_check -> (desc, result). Old field names (steps, items, text) read as aliases."""
    from src.plans import store as plans_store
    from src.tools.execution import run_taint_seen
    from src.tools.utils import invalid_args
    plan = plans_store.verifying_plan(owner, session_id)
    if plan is None:
        return "report_plan_check: no check running", invalid_args(NO_CHECK_REFUSAL)
    if _reworking():
        return "report_plan_check: refused", invalid_args(RECHECK_REFUSAL)
    raw = parsed.get("passed")
    if isinstance(raw, str):
        raw = raw.strip().lower() in ("true", "yes", "1", "pass", "passed")
    if raw is None:
        return "report_plan_check: verdict missing", invalid_args(
            "Say the verdict: {\"passed\": true, \"note\": \"what you checked\"} or {\"passed\": false, "
            "\"note\": \"each gap\", \"redo_steps\": [3]}.")
    note = str(parsed.get("note") or parsed.get("text") or "").strip()
    open_points = [r for r in acceptance_state(owner, session_id, plan) if not r["current"]]
    if raw and open_points:
        return "report_plan_check: pass refused", {
            "error": ("Cannot pass: acceptance point(s) " + "; ".join(f"{r['id']} ({r['why']})" for r in open_points)
                      + " have no current evidence. Look (inspect_media path=\"gallery:<id>\" at=[...] or a read) "
                        "and tick them with that result's evidence id: update_acceptance {\"ticks\": [{\"item\": "
                        "\"<id>\", \"met\": true, \"evidence\": [\"ev...\"]}]}; a point the user accepted as it is "
                        "in an ask_user answer: {\"ticks\": [{\"item\": \"<id>\", \"waived\": true, \"evidence\": "
                        "[\"uq-...\"]}]}; else report {\"passed\": false, \"note\": \"...\", \"reopen_points\": "
                        "[...]}."),
            "exit_code": 1}
    items = parsed.get("reopen_points") if parsed.get("reopen_points") is not None else parsed.get("items")
    if isinstance(items, str):
        items = [x for x in items.replace(",", " ").split() if x]
    if not raw and items:
        from src.plans import acceptance
        acceptance.retract(owner, plan["id"], items, "the plan check: " + (note[:300] or "evidence contradicts it"),
                           by="agent")
    steps = parsed.get("redo_steps") if parsed.get("redo_steps") is not None else parsed.get("steps")
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except ValueError:
            steps = [s for s in steps.replace(",", " ").split() if s]
    if isinstance(steps, int) and not isinstance(steps, bool):
        steps = [steps]
    card = plans_store.finish_verify(owner, plan["id"], passed=bool(raw), note=note, steps=steps,
                                     mark="" if raw else progress_mark(owner, session_id, plan),
                                     outside=run_taint_seen())
    redo = ", ".join(str(n) for n in ((card or {}).get("verify") or {}).get("steps") or [])
    if raw:
        out = "Check passed; the plan is done."
    elif ((card or {}).get("verify") or {}).get("stalled"):
        out = (f"Check failed again with nothing changed since the last check (no new render or change), so the "
               f"plan pauses here, still open (step {redo} reopened, not done). In your answer, say plainly which "
               f"points are not met and what blocks them. Do not ask the user how to go on: they continue the plan "
               f"or waive points in the plan panel.")
    else:
        out = (f"Check failed; step {redo} reopened. Do it now in this turn: the check's read-only limits are "
               f"lifted. Then tick the step(s) again; the plan check runs again in its own turn after this one.")
    return f"report_plan_check: {'passed' if raw else 'failed'}", {
        "output": out, "exit_code": 0, "plan_update": {"plan_card": card}}


def progress_mark(owner: Any, session_id: Optional[str], plan: dict) -> str:
    """Fingerprint of the plan's work so far (Gallery makes / replaces and what each step's turn changed, as
    saved); equal marks at two failed checks = nothing changed between them."""
    import hashlib
    try:
        rows = _chat_rows(session_id, _since(plan)) if session_id else []
    except Exception:
        logger.debug("plan check: chat since approval not read", exc_info=True)
        rows = []
    body = json.dumps([gallery_effects(rows), _results_text(owner, plan)], sort_keys=True, default=str)
    return hashlib.sha1(body.encode()).hexdigest()[:16]


def stalled(session_id: Optional[str], owner: Any) -> bool:
    """The chat's plan failed its check again with nothing changed: the loop pauses."""
    from src.plans import store as plans_store
    plan = plans_store.current(owner, session_id) if session_id else None
    verify = (plan or {}).get("verify") or {}
    return bool(plan and plan.get("status") == "approved" and verify.get("state") == "failed"
                and verify.get("stalled"))


def _reworking() -> bool:
    """This turn already failed a check and works on the reopened step(s)."""
    turn = REWORK_TURN.get()
    if not turn:
        return False
    from src.tools.runtime.authority import active_request_authority
    return turn == str(getattr(active_request_authority(), "request_id", "") or "")


def to_work_turn(request_id: str, steps) -> str:
    """Mark this turn as working on a failed check's step(s); the late system row for the model."""
    REWORK_TURN.set(str(request_id or ""))
    return REWORK_NOTE.format(steps=", ".join(str(n) for n in steps or []) or "(the last)")
