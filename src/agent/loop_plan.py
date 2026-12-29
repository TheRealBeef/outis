"""Agent loop plan-mode directives and the end-of-turn plan check."""

from typing import Optional
from src.settings.read import setting, setting_bool
from src.agent.loop_common import _INVISIBLE_RESPONSE_CHARS
from src.constants import ACCEPTANCE_DRAFT_RULE, ANSWER_STAYS, PLAN_TOOLS


ACCEPTANCE_RULE = (
    "Acceptance (`acceptance` = the user's, `proposed_acceptance` = your drafts; without a plan: "
    "update_acceptance {\"acceptance\": [...]} / {\"proposed_acceptance\": [...]}): " + ACCEPTANCE_DRAFT_RULE + ". Ask (ask_user, one card, every "
    "question) only what changes the result and has no sensible default."
)

PLAN_MODE_DIRECTIVE = (
    "## PLAN MODE — OVERRIDES EVERYTHING ELSE IN THIS PROMPT\n"
    "Investigate, then PROPOSE a plan. Nothing has been done yet: never claim you "
    "created, wrote, ran, sent or changed anything.\n"
    "Reads only: every read action of the enabled tools works (files, web_search, "
    "web_fetch, wiki, notes, tasks, calendar, email, memory, entities, documents, "
    "research, chats, read-only tools of trusted MCP servers; request_tools for more). Writes, sends and code (bash/python) are "
    "refused: put them in the plan as steps.\n"
    "Questions for the user (a choice or detail that changes the result and has no sensible default): "
    "all on one ask_user card, then stop; plan after the answers. Never put questions in the plan.\n"
    "OUTPUT: finish with `propose_plan`: short title, goal, steps in order (each one "
    "concrete action: object or file it changes, command, side effect, tools it uses; independent "
    "steps that need many calls: `delegate` true, next to each other, so helpers run them side by side), "
    "risks if any, and the points the user will check the result against (`acceptance` = "
    "the user's, `proposed_acceptance` = your drafts): " + ACCEPTANCE_DRAFT_RULE + ". "
    "With a persona list in your prompt: `persona` = the one whose area "
    "fits the work (omit to keep yours). The card is where the user approves, edits or drops it; your turn "
    "ends there. At most two sentences around it. Only if `propose_plan` is unavailable, "
    "end with a checklist (`- [ ] step`, one action per line)."
)


ASK_DIRECTIVE = (
    "## ASK: OVERRIDES EVERYTHING ELSE IN THIS PROMPT\n"
    "The user set this chat to Ask: look and answer, change nothing. Every read action works, also read-only tools "
    "of trusted MCP servers (request_tools for more); writes, sends, plans and shell commands that change anything are refused, for helpers too. Asked for a "
    "change: say what it would be, and that the user can pick another type (Auto, Plan, Goal) beside the persona."
)


PLAN_CARDS_DIRECTIVES = {
    "big": (
        "## PLAN CARDS\n"
        "If the request needs 3 or more steps that change things (create, edit, delete, "
        "send, run) or touches many objects, first look up what you need with read "
        "tools, then call `propose_plan` and stop; carry it out only after it is "
        "approved. Small or read-only requests: just do them. " + ACCEPTANCE_RULE
    ),
    "first": (
        "## PLAN FIRST\n"
        "This is the first message of the chat. Changes are held until you decide; reads "
        "never are (read tools, list / search / read actions, and bash made only of plain "
        "inspection like ls, cat, find, rg, git status / log). "
        "Look up what you need first, then either call `propose_plan` with a "
        "short plan and stop (carry it out only after it is approved), or, when the "
        "request is short or obvious (a question, a single lookup, one or two small changes, "
        "chit-chat), call `propose_plan` with `not_needed: true` and do it in the same response. "
        "Questions and lookups need neither: just answer. A call that only shows a "
        "draft card (nothing saved before the user's Save) is not held. Big requests later in the "
        "chat: plan the same way. " + ACCEPTANCE_RULE
    ),
    "always": (
        "## PLAN CARDS\n"
        "Before any change (create, edit, delete, send, run), look up what you need "
        "with read tools, then call `propose_plan` and stop; carry it out only after "
        "it is approved. Read-only requests: just answer. " + ACCEPTANCE_RULE
    ),
}

LONG_OUTPUT_DIRECTIVE = (
    "## LONG OUTPUT\n"
    "Material the user will keep, share or export (code, reports, drafts, specs, lists) over about 15 lines goes "
    "in a Library document, not the chat; knowledge kept for later (research notes, facts, decisions) goes on a "
    "wiki page (write_wiki write). Reply with a short summary and the link."
)


PLAN_FIRST_SMALL_CHANGES = 2


def plan_cards_mode() -> str:
    """plan_cards_mode setting (off | big | first_and_big | always)."""
    from src.constants import PLAN_CARDS_DEFAULT, PLAN_CARDS_MODES
    try:
        value = str(setting("plan_cards_mode") or PLAN_CARDS_DEFAULT).strip().lower()
    except Exception:
        value = PLAN_CARDS_DEFAULT
    return value if value in PLAN_CARDS_MODES else PLAN_CARDS_DEFAULT


def is_first_user_turn(messages) -> bool:
    """Chat has one real user message and no real reply."""
    from src.trust.prompt_security import GUARD_OPEN
    users = 0
    for m in messages or []:
        get = m.get if isinstance(m, dict) else (lambda k, d=None, _m=m: getattr(_m, k, d))
        role = get("role") or ""
        content = get("content")
        text = content if isinstance(content, str) else (
            " ".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
            if isinstance(content, list) else "")
        if role == "assistant":
            if get("tool_calls") or text.strip(_INVISIBLE_RESPONSE_CHARS + " \n\t"):
                return False
            continue
        if role == "user":
            meta = get("metadata") or {}
            if (isinstance(meta, dict) and meta.get("trusted") is False) or GUARD_OPEN in text:
                continue
            users += 1
    return users == 1


def plan_cards_directive_key(mode: str, messages) -> str:
    """PLAN_CARDS_DIRECTIVES key for turn ("" = none)."""
    if mode == "first_and_big":
        return "first" if is_first_user_turn(messages) else "big"
    return mode if mode in PLAN_CARDS_DIRECTIVES else ""


def long_output_to_page() -> bool:
    return setting_bool("long_output_to_page")


def has_steps_to_do(st) -> bool:
    """The chat already has a plan or checklist with steps (bare acceptance points are none)."""
    if not (st.approved_plan and st.approved_plan.strip()):
        return False
    plan = getattr(st, "_pinned_plan", None)
    return plan is None or bool(plan.get("steps"))


_LOG_RULE = (
    "Hit a problem, took a workaround, left something over: `log_plan_item` {\"kind\": \"issue\" | \"workaround\" | "
    "\"todo\", \"text\": \"...\", \"step\": N} (no card) before you go on or stop; a finding about the whole plan: "
    "{\"kind\": \"note\", \"text\": \"...\"}; fix your own earlier note or result: {\"id\": \"...\", \"text\": \"...\"}."
)
_POINTS_RULE = (
    "Acceptance points are what the result is checked against: tick one when a tool result proves it "
    "(`update_acceptance`); none yet, or the user states a requirement or corrects you: record it there first; reword "
    "or drop a (proposed) one when the work shows a better bar."
)
_PLAN_HEAD = (
    "## ACTIVE PLAN (approved by the user: carry it out)\n"
    "The whole plan is below, pinned every turn (kept by the chat, not in tasks, notes, memory or files). The user may "
    "have edited it: follow it as it stands. Do its open steps in order. Open neighbouring steps marked (helper) run "
    "side by side: start them together, one delegate_task plan_step=[n] each. A step with a working helper is that "
    "helper's: leave it, go on with the next open one. After each step: `update_steps` {\"step\": N, \"done\": true, "
    "\"result\": \"<its result>\"}. The plan must change: `update_steps` {\"steps\": [the whole list]}. Never skip or invent "
    "a step; one that can't be done: say why and stop. "
)
_CHECKLIST_HEAD = (
    "## YOUR CHECKLIST\n"
    "The steps you set yourself in this chat, pinned every turn; the user may have edited them. Tick each when done: "
    "`update_steps` {\"step\": N, \"done\": true, \"result\": \"<its result>\"}; changed work: send the whole new list in "
    "`steps`. "
)
_POINTS_HEAD = (
    "## ACCEPTANCE POINTS\n"
    "What this chat's result is checked against; it has no plan or steps. "
)


_RULES_AGAIN = "Same rules as sent with it before; the current state is below."


def plan_note_pieces() -> list:
    """The note's fixed rules, for a continued turn whose context already holds them."""
    from src.agent.context.said_once import Piece
    return [Piece(head.split("\n", 1)[1] + _LOG_RULE + " " + _POINTS_RULE, _RULES_AGAIN)
            for head in (_PLAN_HEAD, _CHECKLIST_HEAD)]


def build_active_plan_note(approved_plan: str, plan: Optional[dict] = None) -> str:
    """Turn note with the chat's plan, own checklist or bare acceptance points (``plan`` = its row); "" for none."""
    text = (approved_plan or "").strip()
    if not text:
        return ""
    if plan is not None and not plan.get("steps"):
        return _POINTS_HEAD + _POINTS_RULE + "\n\n" + text
    own = plan is not None and plan.get("kind") == "checklist"
    return (_CHECKLIST_HEAD if own else _PLAN_HEAD) + _LOG_RULE + " " + _POINTS_RULE + "\n\n" + text


_PLAN_CHECK_SKIP_TOOLS = frozenset({"request_tools", "propose_plan", "ask_user"}) | PLAN_TOOLS


def _did_work(tool_events) -> bool:
    """A successful tool call other than plan / tool-surface / question bookkeeping."""
    for e in tool_events or ():
        if not isinstance(e, dict):
            continue
        name = str(e.get("tool") or "")
        if not name or name in _PLAN_CHECK_SKIP_TOOLS:
            continue
        if e.get("exit_code") not in (None, 0) or e.get("held") or e.get("unrunnable") or e.get("card_turn_end"):
            continue
        return True
    return False


def _continues(session_id: Optional[str], owner) -> bool:
    """Something already armed carries the work on after this turn: a loop hop k<n, a pending
    turn_end wakeup, or an active goal with no claim (the server continues goal chats)."""
    try:
        from src.agent import autonomy
        cont = autonomy.CONTINUATION.get() or {}
        k, n = int(cont.get("loop_k") or 0), int(cont.get("loop_n") or 0)
        if k and n and k < n:
            return True
        last_hop = cont.get("origin") == "plan" and k and k == n
        if not last_hop and autonomy.plan_flow(session_id, owner) == autonomy.GOES_ON:
            return True
    except Exception:
        pass
    if not session_id:
        return False
    try:
        from src.agent import wakeups
        if any(w.get("kind") == "turn_end" and w.get("status") in ("pending", "due")
               for w in wakeups.list_for_chat(str(session_id))):
            return True
    except Exception:
        pass
    goal = _goal(session_id, owner)
    return goal is not None and not goal.get("claim")


def _goal(session_id: Optional[str], owner) -> Optional[dict]:
    try:
        from src.agent import goals
        return goals.active(session_id, owner)
    except Exception:
        return None


def stored_plan(session_id: Optional[str], owner) -> Optional[dict]:
    """The chat's plan or checklist as it is now (ticks made this turn included); None when the store has none."""
    if not session_id:
        return None
    try:
        from src.plans import store as plans_store
        return plans_store.active_plan(owner, session_id) or plans_store.verifying_plan(owner, session_id)
    except Exception:
        return None


def _plan_steps(approved_plan: str, session_id: Optional[str], owner) -> list:
    """Live steps; the pinned text's only when the store has no plan."""
    plan = stored_plan(session_id, owner)
    if plan is not None:
        return list(plan.get("steps") or [])
    from src.plans.store import parse_steps
    return parse_steps(approved_plan)


def _helper_steps(session_id: Optional[str], owner) -> set:
    """Steps a helper works on now."""
    plan = stored_plan(session_id, owner)
    if plan is None:
        return set()
    try:
        from src.agent import subagents
        return set(subagents.step_helpers(str(session_id), plan.get("id")))
    except Exception:
        return set()


def plan_check_note(approved_plan: Optional[str], tool_events: list, offered, *,
                    session_id: Optional[str] = None, owner=None) -> str:
    """Note naming the plan's open steps before the model ends ("" = no check).

    Structured signals only: approved plan with open steps, ``update_steps`` offered, a successful
    working tool call this turn, and nothing armed to continue (or a goal claim)."""
    if not approved_plan or not approved_plan.strip() or "update_steps" not in (offered or ()):
        return ""
    if not _did_work(tool_events):
        return ""
    if _continues(session_id, owner):
        return ""
    steps = _plan_steps(approved_plan, session_id, owner)
    busy = _helper_steps(session_id, owner)
    open_steps = [i for i, s in enumerate(steps, 1) if not s.get("done") and i not in busy]
    if not open_steps:
        return ""
    return (f"Before you finish: the approved plan is not met yet; open steps: {', '.join(map(str, open_steps))} "
            f"(of {len(steps)}). Do them now, or say what blocks each (log_plan_item {{\"kind\": \"issue\", "
            "\"text\": \"...\", \"step\": N}); a step already done: tick it with its result (update_steps "
            "{\"step\": N, \"done\": true, \"result\": \"...\"}). " + ANSWER_STAYS)


def plan_check_for(st) -> str:
    """Final-answer round's plan check: once per turn, never on a forced answer, a guide-only
    turn or a Lookout review."""
    if (st._plan_check_sent or st._force_answer or st.guide_only
            or getattr(st, "review_source", None) == "lookout"):
        return ""
    offered = (set(st.turn_contract.offered) if st.turn_contract is not None
               else (set(st._tool_names_sent) | set(st._relevant_tools or ())) - set(st.disabled_tools or ()))
    return plan_check_note(st.approved_plan, st.tool_events, offered,
                           session_id=st.session_id, owner=st.owner)


PLAN_RETRY_NOTE = "Fix that and call propose_plan again now; do not answer without the plan. Attempt {n} of {cap}."
PLAN_RETRY_ANSWER_NOTE = ("The plan was not proposed: the last propose_plan call failed. Call propose_plan "
                          "again now with a valid title and steps. Attempt {n} of {cap}.")
PLAN_RETRY_GAVE_UP_NOTE = ("propose_plan failed {cap} times; stop retrying. Tell the user in one or two "
                           "sentences that the plan could not be proposed and why.")


def plan_retry_after_call(st) -> None:
    """After a propose_plan call: a failure (not a policy hold / ask-first redirect) sets ``plan_retry``
    on the result with a note and arms one retry round; success clears it."""
    from src.constants import PLAN_PROPOSE_RETRY_MAX
    from src.trust.capabilities import tool_result_is_successful
    result = st.result if isinstance(st.result, dict) else {}
    if tool_result_is_successful(result) or result.get("plan_not_needed"):
        st._plan_retry_due = False
        return
    if result.get("policy") or result.get("ask_first") or not st._interactive_chat_turn:
        return
    st._plan_retry_count = int(getattr(st, "_plan_retry_count", 0) or 0) + 1
    error = str(result.get("error") or result.get("output") or "Invalid call.").strip()
    result["plan_retry"] = True
    if st._plan_retry_count > PLAN_PROPOSE_RETRY_MAX:
        st._plan_retry_due = False
        note = PLAN_RETRY_GAVE_UP_NOTE.format(cap=PLAN_PROPOSE_RETRY_MAX)
    else:
        st._plan_retry_due = True
        note = PLAN_RETRY_NOTE.format(n=st._plan_retry_count, cap=PLAN_PROPOSE_RETRY_MAX)
    result["error"] = f"{error}\n{note}"
    result["output"] = result["error"]


def plan_retry_answer_note(st) -> str:
    """Text-only round while a failed proposal waits: note that asks for the plan again ("" = none)."""
    from src.constants import PLAN_PROPOSE_RETRY_MAX
    if not getattr(st, "_plan_retry_due", False) or st._force_answer or st._awaiting_user:
        return ""
    st._plan_retry_due = False
    if int(getattr(st, "_plan_retry_count", 0) or 0) > PLAN_PROPOSE_RETRY_MAX:
        return ""
    return PLAN_RETRY_ANSWER_NOTE.format(n=st._plan_retry_count, cap=PLAN_PROPOSE_RETRY_MAX)


def failed_check_to_work(st, card) -> bool:
    """A failed plan check turns this check turn into work on the reopened step(s). Server-driven (the verdict's
    card), never the model's choice: the check's own denials lifted (= what the next plan hop gets, no
    wider), its action markers and round cap dropped; tools[] unchanged (prompt cache); a late system row
    tells the model."""
    from dataclasses import replace
    from src.constants import DENIAL_PLAN_CHECK
    from src.plans import verify as plan_verify
    from src.tools.runtime.authority import active_request_authority, replace_active_authority
    from src.trust.security import plan_mode_markers
    info = getattr(st, "plan_check_turn", None)
    verify = (card or {}).get("verify") if isinstance(card, dict) else None
    if (not isinstance(info, dict) or info.get("lifted") or not isinstance(verify, dict)
            or verify.get("state") != "failed" or verify.get("stalled")):
        return False
    current = active_request_authority()
    if current is None:
        return False
    lifted, names = current.lift(DENIAL_PLAN_CHECK)
    replace_active_authority(lifted)
    info["lifted"] = True
    markers = plan_mode_markers(names)
    if markers:
        st.disabled_tools = set(st.disabled_tools or ()) - markers
        for attr in ("_caller_disabled_tools", "_hard_blocked_tools", "_model_runtime_denials"):
            if isinstance(getattr(st, attr, None), set):
                getattr(st, attr).difference_update(markers)
        if isinstance(getattr(st, "_caller_hard_denials", None), frozenset):
            st._caller_hard_denials = st._caller_hard_denials - markers
        if getattr(st, "tool_policy", None) is not None:
            st.tool_policy = replace(st.tool_policy, disabled_tools=frozenset(
                set(st.tool_policy.disabled_tools) - markers))
    if getattr(st, "run_security", None) is not None:
        st.run_security.plan_mode = bool(st.plan_mode or plan_mode_markers(st.disabled_tools))
    rounds = info.get("rounds")
    if rounds is None:
        st._round_limit = None
    elif st._round_limit is not None:
        st._round_limit = max(int(rounds), st._round_limit)
    st._plan_rework_note = plan_verify.to_work_turn(lifted.request_id, verify.get("steps"))
    return True
