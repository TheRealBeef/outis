"""What may run while a plan waits for the user's Start, and what a helper may change (``tool.refusal`` hook).

Decided per call from the call's own effects, never from the prompt: closed gate or read-only helper = reads only;
a helper with a part of a plan's table = only the pages of its rows. Unclear calls count as changes.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Set, Tuple

from core.jsonutil import loads_or
from src.constants import PLAN_TOOLS

logger = logging.getLogger(__name__)

# the agent's own planning, asking and helper tools
OWN_TOOLS = PLAN_TOOLS | {"update_goal", "propose_plan", "ask_user", "delegate_task", "schedule_wakeup", "request_tools",
                          "use_tool", "ask_lookout", "ask_main", "suggest_persona"}
OWN_REVIEW_ACTIONS = frozenset({"checks", "walk", "queue", "pack", "issues", "table", "guide"})
PART_REVIEW_ACTIONS = frozenset({"mark", "move_section", "confirm", "correct"})
WAIT_TEXT = ("{tool}: refused. The plan waits for the user's Start; until then only reading runs, here and in helpers. "
             "Put the change in the plan (propose_plan revises it) and end the turn.")
SCOPING_TEXT = ("{tool}: refused. This review has no approved plan yet: read, ask the user, then propose_plan; changes "
                "run after their Start.")
READER_TEXT = ("{tool}: refused. You are a read-only helper: read and search only. Put what should change in your "
               "report.")
PART_TEXT = "{tool}: refused, {why}. You may change only the pages of your rows; report anything else to the main agent."


def reads_only(tool: str, content: Any) -> bool:
    if tool in OWN_TOOLS:
        return True
    try:
        from src.mcp_host import policy
        if policy.of_added_server(tool):
            return not policy.reads_only_refusal(tool)
        from src.trust.capabilities import undoes
        if tool == "manage_review" and _action(content) in OWN_REVIEW_ACTIONS and not undoes(content):
            return True
        if tool in ("bash", "python"):
            from src.trust.approvals.reviewer import read_only_shell
            return bool(read_only_shell(tool, content))
        from src.trust.capabilities import ToolEffect, capabilities_for_action
        caps = capabilities_for_action(tool, content)
    except Exception:
        return False
    reads = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
             ToolEffect.BROKERED_NETWORK_READ, ToolEffect.NETWORK_EGRESS}
    return bool(caps is not None and caps.known and caps.effects and not (set(caps.effects) - reads))


def _action(content: Any) -> str:
    from src.tools.wiki_actions import payload
    return str(payload(content).get("action") or "").strip().lower()


def _mcp_why(tool: str) -> str:
    """Why an MCP call is no read, with the tools that would do."""
    try:
        from src.mcp_host import policy
        why = policy.reads_only_refusal(tool) if policy.of_added_server(tool) else ""
    except Exception:
        return ""
    return f" ({why}.)" if why else ""


def closed(session_id: Optional[str]) -> str:
    """Text why changes wait in this chat; '' = open."""
    from src.plans import brief
    from src.projects import guided
    if not session_id:
        return ""
    if brief.waits(session_id):
        return WAIT_TEXT
    return SCOPING_TEXT if guided.scoping(session_id) else ""


def read_only_run(run: Dict[str, Any]) -> Dict[str, Any]:
    """The parent's run with every changing tool taken out (a helper started before Start)."""
    from src.trust.security import plan_mode_disabled_tools, plan_mode_markers
    names = plan_mode_disabled_tools()
    return {**run, "disabled": set(run.get("disabled") or ()) | (names - plan_mode_markers(names))}


def _helper_limits(helper_id: str) -> Tuple[bool, Optional[List[str]]]:
    """(read only, part) of a helper's row; part None = not bound to a plan's table."""
    from core.database import ChatHelper, SessionLocal
    from src.constants import HELPER_MODE_READ_ONLY
    with SessionLocal() as db:
        row = db.query(ChatHelper.mode, ChatHelper.part).filter(ChatHelper.id == helper_id).first()
    if row is None:
        return False, None
    from src.agent.subagents import kept_text
    part = loads_or(kept_text(helper_id, "part", row[1]), None)
    return row[0] == HELPER_MODE_READ_ONLY, part if isinstance(part, list) else None


def refusal(session_id: Optional[str], tool: Any, content: Any) -> str:
    """Refusal text of one call, '' = allowed. A failed lookup refuses a change."""
    if not session_id or not isinstance(tool, str):
        return ""
    if reads_only(tool, content):
        return ""
    from src.agent.subagents import current_helper
    helper = current_helper()
    try:
        part = None
        if helper is not None:
            read_only, part = _helper_limits(str(helper.get("id") or ""))
            if read_only:
                return READER_TEXT.format(tool=tool) + _mcp_why(tool)
        text = closed(session_id)
        if text:
            return text.format(tool=tool) + _mcp_why(tool)
        if part is not None:
            why = _outside_part(session_id, helper, tool, content, part)
            return PART_TEXT.format(tool=tool, why=why) if why else ""
        return ""
    except Exception:
        logger.warning("start gate not read for %s", session_id, exc_info=True)
        return f"{tool}: refused. Could not read whether the chat's plan has started; try again."


# ── a helper's part ───────────────────────────────────────────────────────

class _Rights:
    """Pages (lower case, no .md) and folder trees a part's rows name."""

    def __init__(self, rows: Dict[str, Any], own: List[str]):
        self.pages: Set[str] = set()
        self.trees: Set[str] = set()
        for m in rows["moves"]:
            src, to = _p(m.get("from")), _p(m.get("to"))
            if str(m.get("from") or "").lower().endswith(".md"):
                self.pages |= {src, to} if str(m.get("to") or "").lower().endswith(".md") else \
                    {src, f"{to}/{src.rsplit('/', 1)[-1]}".strip("/")}
            else:
                self.trees |= {src, to}
        for key in ("merges", "compacts", "removes"):
            for m in rows[key]:
                self.pages |= {_p(x) for x in [m.get("into"), *(m.get("also") or []), *(m.get("pages") or [])] if x}
        self.pages |= {_p(m.get("page")) for m in rows["rewrites"]}
        self.trees |= {_p(f) for f in rows["new_folders"]}
        for x in own:
            (self.pages if str(x).lower().endswith(".md") else self.trees).add(_p(x))
        self.pages.discard("")
        self.trees.discard("")

    def holds(self, path: str) -> bool:
        """``path`` with a trailing ``/`` = the whole folder."""
        p, tree = _p(path), str(path or "").endswith("/")
        if not p or ".." in p.split("/"):
            return False
        return any(p == t or p.startswith(t + "/") for t in self.trees) or not tree and (p in self.pages or self._moc(p))

    def _moc(self, p: str) -> bool:
        """The MOC of a folder the rows touch."""
        folder, _, name = p.rpartition("/")
        if not name.endswith(" moc") or not folder:
            return False
        touched = {x.rpartition("/")[0] for x in self.pages} | self.trees | {t.rpartition("/")[0] for t in self.trees}
        return folder in touched


def _p(value: Any) -> str:
    return str(value or "").strip().strip("/").lower().removesuffix(".md")


def _outside_part(session_id: str, helper: Dict[str, Any], tool: str, content: Any, part: List[str]) -> str:
    """Why a change is outside the helper's part; '' = inside."""
    from src.constants import WIKI_WRITE_TOOLS
    from src.plans import brief
    from src.tools import wiki_actions
    if tool not in WIKI_WRITE_TOOLS and tool != "manage_review":
        return "it changes something other than wiki pages"
    cur = brief.current(session_id)
    prop = brief.table((cur or {}).get("brief"))
    owner = helper.get("owner") or None
    own = [] if ((cur or {}).get("brief") or {}).get("proposal") else part or _slice_pages(session_id, owner)
    if prop is None and not own:
        return "the plan has no table any more"
    rights = _Rights(brief.part_of(prop or {}, part), own)
    args = wiki_actions.payload(content)
    calls = [(str(args.get("action") or "").lower(), args)]
    if tool != "manage_review":
        args = {**args, "action": wiki_actions.sent_action(tool, args)}
        action = wiki_actions.normalize(args["action"])
        from src.tools import list_forms
        form = list_forms.form_for(tool, action, args)
        calls = [(action, one) for _label, one in list_forms.split(args, form)] if form else [(action, args)]
    for action, one in calls:
        paths, why = _paths(tool, action, one, owner)
        if why:
            return why
        if not paths:
            return "its page can't be told"
        for p in paths:
            if not rights.holds(p):
                return f"{p} is not in your rows"
    return ""


def _slice_pages(session_id: str, owner: Any) -> List[str]:
    """Pages of the wiki slice this chat reviews; [] for any other chat."""
    from src.projects import review_lists, review_slice
    from src.vault import review as vault_review
    sl = review_slice.slice_for_chat(owner, session_id)
    if not sl or review_lists.list_of(sl) != "wiki":
        return []
    return list(vault_review.slice_paths(owner, sl))


_WIKI_PART_ACTIONS = {
    "write_wiki": frozenset({"write", "append", "set_props", "link", "rewrite", "propose_rewrite", "consolidate",
                             "compact", "merge"}),
    "organise_wiki": frozenset({"move", "delete", "bulk_move", "bulk_tag", "retarget", "rehome", "attach"}),
    "manage_review": PART_REVIEW_ACTIONS,
}


def _paths(tool: str, action: str, args: Dict[str, Any], owner: Any) -> Tuple[List[str], str]:
    """(every page or folder the call changes, why it can't run for a helper at all)."""
    from src.trust.capabilities import undoes
    from src.vault import targets
    if undoes(args) or action in ("undo", "restore"):
        return [], "undo and restore are the main agent's"
    if action not in _WIKI_PART_ACTIONS.get(tool, ()):
        return [], f"{tool} {action or 'without an action'} is the main agent's"
    if action == "append" and args.get("daily"):
        return [], "the daily note is not in your rows"
    try:
        return targets.of_call(owner, tool, action, args), ""
    except targets.VaultError as exc:
        return [], str(exc).rstrip(".")
