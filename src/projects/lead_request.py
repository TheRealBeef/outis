"""A project lead as asked for: whose project, goal, done when, limits. Checked here for the agent's start card
(src/agent/draft_cards/adapters.py ``LeadAdapter``) and the ``manage_project`` refusal; starting one is
``src/agent/lead/chats.hand_off``."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

from src.projects import store as projects
from src.settings.read import setting_int

LIMITS = {"hours": "hours", "turns": "turns", "workers": "chats"}


def limit_caps() -> Dict[str, int]:
    """Highest hours / turns / chats a run may have (also the settings' bounds)."""
    from src.constants import LEAD_MAX_CHATS_CAP, LEAD_MAX_HOURS_CAP, LEAD_MAX_TURNS_CAP
    return {"hours": LEAD_MAX_HOURS_CAP, "turns": LEAD_MAX_TURNS_CAP, "chats": LEAD_MAX_CHATS_CAP}


def default_limits() -> Dict[str, int]:
    """User's project limits (Settings > Library & Wiki > Projects (Advanced))."""
    cap = limit_caps()
    return {"hours": setting_int("lead_max_hours", 1, cap["hours"]),
            "turns": setting_int("lead_max_turns", 1, cap["turns"]),
            "chats": setting_int("lead_max_chats", 1, cap["chats"])}


def check(owner: str, args: Mapping[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    """-> {id, project (name), goal, done_when, hours, turns, workers}; ProjectError says what is wrong."""
    from src.constants import LEAD_TEXT_MAX_CHARS
    if projects.is_worker_chat(session_id):
        raise projects.ProjectError("a worker chat can't start a lead; tell your lead (lead_workers message_lead)")
    here = projects.project_of_session(session_id, owner) or {}
    pid = projects.resolve(owner, args["id"]) if str(args.get("id") or "").strip() else here.get("id")
    if not pid:
        raise projects.ProjectError("this chat is in no project; pass id (see action=list)")
    project = projects.get(owner, pid, detail=False)
    if project["status"] != projects.ACTIVE:
        raise projects.ProjectError("the project is archived; the user restores it first")
    out: Dict[str, Any] = {"id": pid, "project": project["name"]}
    for key in ("goal", "done_when"):
        out[key] = str(args.get(key) or "").strip()
        if len(out[key]) > LEAD_TEXT_MAX_CHARS:
            raise projects.ProjectError(f"{key} is over {LEAD_TEXT_MAX_CHARS} characters; put the detail in the "
                                        "project page")
    if not out["goal"]:
        raise projects.ProjectError("start_lead needs goal: what the lead should reach")
    defaults, caps = default_limits(), limit_caps()
    for key, limit in LIMITS.items():
        try:
            out[key] = int(args[key]) if args.get(key) not in (None, "") else defaults[limit]
        except (TypeError, ValueError):
            raise projects.ProjectError(f"{key} is a whole number")
        if not 1 <= out[key] <= caps[limit]:
            raise projects.ProjectError(f"{key} must be 1 to {caps[limit]}")
    return out
