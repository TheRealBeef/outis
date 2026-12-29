"""Refused tool call code -> actionable sentence."""
from __future__ import annotations

from typing import Any, Dict, Optional

EXPLAINED_KINDS = frozenset({"request_authority_denied", "turn_contract_denied", "resource_identity_denied",
                             "policy_denied"})
# Already-explained marker; never rewrite twice.
EXPLAINED_KEY = "refusal_explained"

AUTOMATION_TOOLS_PLACE = "Automations > {name} > Edit > What it can use"
CHAT_TOOLS_PLACE = ("the composer's Web search / Shell access buttons, the persona's tools, "
                    "or Settings > Agent Tools")


def _automation() -> Optional[Dict[str, Any]]:
    """{"automation_id", "name"} of the automation run this call belongs to, else None."""
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run()
    except Exception:
        return None
    if not run:
        return None
    name = str(run.get("automation_name") or "").strip()
    if not name:
        try:
            from core.database import Automation, SessionLocal
            with SessionLocal() as db:
                row = db.query(Automation.name).filter(Automation.id == run["automation_id"]).first()
                name = str(row[0] if row else "") or ""
        except Exception:
            name = ""
    return {"automation_id": run.get("automation_id"), "name": name or "this automation"}


def family_of(tool: str) -> str:
    """Label of tool family containing ``tool`` ('' when none)."""
    try:
        from src.automations.tool_families import family_catalog
        for fam in family_catalog():
            if tool in (fam.get("tools") or ()):
                return str(fam.get("label") or fam.get("id") or "")
    except Exception:
        pass
    return ""


# Owned selector refusals (OwnedIdentityError.kind); never "outside this run's scope".
_IDENTITY_HEADS = {
    "not_found": "{what} could not find what it was asked to work on: {detail} Nothing was changed.",
    "ambiguous": "{what} matched several items: {detail} Nothing was changed.",
    "trashed": "{what} was asked to work on an item in the Trash: {detail}",
    "changed": "{what} was not run because its item changed after it was checked: {detail}",
    "unavailable": "{what} could not reach its store: {detail} Nothing was changed.",
    "unknown_action": "{what} was not run: {detail}",
    "missing_arg": "{what} was not run: {detail}",
}


def _say() -> str:
    from src.agent.subagents import current_helper
    return "tell the user" if current_helper() is None else "say so in your report"


def _scope_kind(detail: str, identity: Optional[str] = None) -> str:
    if identity in _IDENTITY_HEADS:
        return "identity"
    low = detail.lower()
    if "backend" in low or "bridge" in low or "integration" in low or "mcp" in low:
        return "backend"
    if "owned resource" in low or "document" in low or "attachment" in low:
        return "data"
    if "filesystem" in low or "path" in low or "root" in low:
        return "files"
    return "other"


def _cause_sentence(what: str, cause: str) -> str:
    """Model-facing sentence for a noted denial cause ("" = unknown cause)."""
    from src.constants import DENIAL_AFTER, DENIAL_CAUSES, DENIAL_SWITCH_AFTER, DENIAL_SWITCH_CAUSES
    why = DENIAL_CAUSES.get(cause or "", "")
    if not why:
        return ""
    return f"{what} is not available in this turn: {why}." + (
        DENIAL_SWITCH_AFTER if cause in DENIAL_SWITCH_CAUSES else DENIAL_AFTER)


def fault_sentence(cause: str, **fmt: Any) -> str:
    """"<why>. Next: <choices>." for a FAULT_CAUSES key ("" = unknown)."""
    from src.constants import FAULT_CAUSES
    why, choices = FAULT_CAUSES.get(cause or "", ("", ""))
    return f"{why.format(**fmt)}. Next: {choices}." if why else ""


def _run_only_sentence(what: str) -> str:
    return (f"{what} works only inside an automation's own scheduled run (it picks how that run's answer is "
            "delivered). This turn is not one, so nothing is delivered from here and there is nothing to "
            "set: skip the call. It is not a Settings switch.")


def sentence(tool: str, failure_kind: str, detail: str, *, automation: Optional[Dict[str, Any]] = None,
             switched_off: Optional[bool] = None, inherited: bool = False, identity: Optional[str] = None,
             restricted: bool = False, cause: str = "", fault: str = "") -> str:
    """Readable refusal for ``tool``.

    ``switched_off``: True = user switch, False = sealed permissions (never point to Settings), None = unknown.
    ``identity``: OwnedIdentityError kind of a resource_identity_denied refusal (what was asked for, not scope).
    ``restricted``: refused by a denial (not a missing grant); ``cause``: its DENIAL_CAUSES key when noted.
    ``fault``: FAULT_CAUSES key of a refusal that is an outage, not a policy.
    """
    from src.constants import AUTOMATION_RUN_ONLY_TOOLS
    tool = str(tool or "this tool")
    detail = " ".join(str(detail or "").split())
    fam = family_of(tool)
    what = f"{tool} ({fam})" if fam else tool

    def _with(head):
        return f"{head} (detail: {detail})" if detail else head

    if fault and fault_sentence(fault):
        return f"{what}: not run: {fault_sentence(fault)}"
    if tool in AUTOMATION_RUN_ONLY_TOOLS and automation is None and not switched_off:
        return _with(_run_only_sentence(what))
    if failure_kind == "resource_identity_denied" and _scope_kind(detail, identity) == "identity":
        return _IDENTITY_HEADS[identity].format(what=what, detail=detail or "(no detail)")
    if automation is None and cause and failure_kind in ("policy_denied", "request_authority_denied"):
        known = _cause_sentence(what, cause)
        if known:
            return known
    if failure_kind == "policy_denied":
        who = f"automation \"{automation['name']}\"" if automation is not None else "this run"
        if switched_off is False:
            if automation is None:
                head = (f"{what} is not available in this kind of turn (the app turns it off here, not an Agent "
                        "Tools switch). Carry on without it.")
            elif tool == "ask_user":
                head = ("Nobody is watching an automation run, so ask_user is off in it. Decide from the automation "
                        "prompt, or stop and say in the answer what is missing.")
            else:
                head = (f"Automation \"{automation['name']}\" was not given {what}, so this call was refused. "
                        f"The user can add it in {AUTOMATION_TOOLS_PLACE.format(name=automation['name'])}; "
                        f"until then, skip this step and say in the answer that it needs {tool}.")
            return _with(head)
        from src.constants import TOOL_OFF_NEXT
        head = (f"{what} is switched off for this account or server (Settings > Agent Tools, tool policy or "
                f"the user's privileges), so {who} cannot use it. " + (
                    TOOL_OFF_NEXT if automation is None else
                    "Skip this step and say in the answer that it needs it; the user can turn it back on in "
                    "Settings > Agent Tools."))
        return _with(head)
    if automation is not None:
        place = AUTOMATION_TOOLS_PLACE.format(name=automation["name"])
        if failure_kind in ("request_authority_denied", "turn_contract_denied"):
            if "Allowed actions:" in detail or "limited in this run to the exact call" in detail:
                head = f"{detail} What automation \"{automation['name']}\" may do is set in {place}."
                return head
            if restricted and switched_off is False:
                head = (f"{what} was off in the chat turn that created automation \"{automation['name']}\", so "
                        f"its saved permissions exclude it. Re-saving it in {place} renews them; until then, "
                        f"skip this step and say in the answer that it needs {tool}.")
            elif restricted:
                head = (f"{what} is switched off for this account or server (Agent Tools, tool policy or "
                        f"privileges), so automation \"{automation['name']}\" cannot use it. The user can turn "
                        "it back on in Settings > Agent Tools.")
            else:
                head = (f"Automation \"{automation['name']}\" was not given {what}, so this call was refused. "
                        f"The user can add it in {place}; until then, skip this step and say in the answer "
                        f"that it needs {tool}.")
        else:
            kind = _scope_kind(detail)
            if kind == "backend":
                head = (f"{what} could not reach the service it was set up with for automation "
                        f"\"{automation['name']}\" (the server or integration changed, reconnected, or was "
                        f"not part of this automation when it was saved). Re-saving it in {place} sets its "
                        "tools up again; skip this step and say so in the answer.")
            elif kind == "data":
                head = (f"{what} tried to reach data outside what automation \"{automation['name']}\" may "
                        "touch (another chat's or project's items). Use the automation's own items, or the "
                        "user changes it in " + place + ".")
            else:
                head = (f"{what} was refused for automation \"{automation['name']}\": its saved permissions "
                        f"no longer match this call. Re-saving it in {place} renews them.")
        return f"{head} (detail: {detail})" if detail else head
    if failure_kind == "request_authority_denied":
        if restricted and switched_off is False and inherited:
            head = (f"{what} is not available in this run: the turn it continues (or started it) had it off "
                    "(not an Agent Tools switch). Carry on without it, or say plainly in the answer what could "
                    "not be done.")
            return _with(head)
        if detail and not detail.startswith("The exact operation is outside server request authority"):
            return f"{detail} Where to allow it: {CHAT_TOOLS_PLACE}."
        head = (f"{what} is not allowed in this run (it was not part of the tools this run was given). "
                f"Carry on without it or {_say()}; it is allowed in {CHAT_TOOLS_PLACE}.")
    elif failure_kind == "turn_contract_denied":
        head = (f"{what} was not offered in this turn. Ask for it with request_tools if it is listed there; "
                f"otherwise it is switched off in {CHAT_TOOLS_PLACE}.")
    else:
        kind = _scope_kind(detail)
        if kind == "backend":
            head = (f"{what} could not reach its service: the server or integration this turn was set up with "
                    "changed or reconnected, or is not one this run may use. Try again in a new turn; if it "
                    "keeps failing, check the server in Settings > Integrations / MCP.")
        elif kind == "data":
            head = (f"{what} tried to reach data outside what this run may touch (another chat's or "
                    "project's items).")
        elif kind == "files":
            head = f"{what} tried to reach a file outside this run's folders."
        else:
            head = f"{what} was refused: what it works on changed or is outside this run's scope."
    return f"{head} (detail: {detail})" if detail else head


def explain(tool: Any, result: Any) -> Any:
    """``result`` with readable ``error`` for authority/scope refusals; else unchanged."""
    if not isinstance(result, dict) or result.get(EXPLAINED_KEY):
        return result
    kind = str(result.get("failure_kind") or "")
    if kind not in EXPLAINED_KINDS:
        return result
    detail = str(result.get("error") or "")
    out = dict(result)
    switched = result.get("switched_off")
    identity = result.get("identity_kind")
    out["error"] = sentence(str(tool or ""), kind, detail, automation=_automation(),
                            switched_off=switched if isinstance(switched, bool) else None,
                            inherited=result.get("inherited_scope") is True,
                            identity=identity if isinstance(identity, str) else None,
                            restricted=result.get("policy_restricted") is True,
                            cause=str(result.get("denial_cause") or ""),
                            fault=str(result.get("fault") or ""))
    out[EXPLAINED_KEY] = True
    return out


def run_error_text(code: str, exc: BaseException) -> str:
    """Run record error for failure code, raw detail at end."""
    detail = f"{type(exc).__name__}: {exc}"
    if code == "commit_failed":
        head = ("The run finished but its result could not be saved (database error), so it was stopped here. "
                "The automation tries again in 5 minutes; if this repeats, check the server log and disk space.")
    else:
        head = f"The run stopped on an internal error ({code})."
    return f"{head} (detail: {detail})"
