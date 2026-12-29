"""Server-owned request admission, independent of model tool availability."""
from __future__ import annotations

from contextlib import aclosing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import wraps
import hashlib
from inspect import signature
import json
from pathlib import Path
import re
from uuid import uuid4

from core import private_chats
from src.tools.runtime.resources import (
    FilesystemRoot, ExternalResource, NativeBackendResource, OwnedScope, ProcessLaunchScope, ProcessResource,
    BackgroundJobResource, backend_from_dict, intersect_roots, seal_owned_scopes,
)
from src.trust.policy import ToolPolicy, build_effective_tool_policy
from src.tools.turn_contract import canonical_tool


def _owner(value):
    return str(value or "").strip().casefold()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate operation argument")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError("Non-finite operation argument")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class ExactOperation:
    tool: str
    input: str
    action: str | None = None
    transport_tool: str = ""

    @classmethod
    def normalize(cls, tool, content):
        if not isinstance(tool, str) or not tool.strip() or not isinstance(content, str):
            raise ValueError("Operation requires a tool name and string input")
        transport_tool = tool.strip()
        tool = canonical_tool(transport_tool)
        normalized = content
        payload = None
        raw_input = tool in {"bash", "python"} or tool.startswith("scheduled__")
        if not raw_input and content.lstrip().startswith("{"):
            payload = json.loads(content, object_pairs_hook=_pairs, parse_constant=_invalid_constant)
            if not isinstance(payload, dict):
                raise ValueError("Structured tool input must be an object")
            normalized = _json(payload)
        # Reuse runtime action normalization; classifies only, never grants.
        from src.trust.capabilities import _action_from_content
        action = _action_from_content(tool, content)
        return cls(tool, normalized, action, transport_tool)


def _hashed(text: str) -> str:
    """An exact input as an incognito chat's snapshot names it: matches, says nothing."""
    return text if text.startswith("sha256:") else "sha256:" + hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


@dataclass(frozen=True)
class OperationGrant:
    tool: str
    actions: frozenset[str] | None = None
    inputs: frozenset[str] | None = None

    def __post_init__(self):
        if not isinstance(self.tool, str) or not self.tool or canonical_tool(self.tool) != self.tool:
            raise ValueError("Grant requires a canonical tool identity")
        for values in (self.actions, self.inputs):
            if values is not None and (not isinstance(values, frozenset)
                                      or any(not isinstance(v, str) for v in values)):
                raise TypeError("Grant limits must be immutable string sets")

    def permits(self, operation):
        return (self.tool == operation.tool
                and (self.actions is None or operation.action in self.actions)
                and (self.inputs is None or operation.input in self.inputs or _hashed(operation.input) in self.inputs))

    def intersect(self, other):
        if self.tool != other.tool:
            raise ValueError("Cannot intersect different operation classes")
        def limits(left, right):
            return right if left is None else left if right is None else left & right
        return OperationGrant(self.tool, limits(self.actions, other.actions),
                              limits(self.inputs, other.inputs))


@dataclass(frozen=True)
class RequestAuthority:
    request_id: str
    owner: str
    session_id: str
    workspace: str
    grants: tuple[OperationGrant, ...] = ()
    denied: frozenset[str] = frozenset()
    block_all: bool = False
    disable_mcp: bool = False
    inherited: bool = False
    resource_roots: tuple[FilesystemRoot, ...] | None = None
    backend_resources: tuple[ExternalResource | NativeBackendResource, ...] | None = None
    owned_scopes: tuple[OwnedScope, ...] | None = None
    launch_scopes: tuple[ProcessLaunchScope, ...] | None = None
    process_resources: tuple[ProcessResource, ...] = ()
    job_resources: tuple[BackgroundJobResource, ...] | None = None
    review_tools: frozenset[str] = frozenset()
    # (tool, DENIAL_CAUSES key) why a name is refused; notes only, admits nothing.
    denial_causes: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if (not isinstance(self.request_id, str) or not self.request_id
                or any(not isinstance(v, str) for v in (self.owner, self.session_id, self.workspace))
                or not isinstance(self.grants, tuple)
                or any(not isinstance(g, OperationGrant) for g in self.grants)
                or len({g.tool for g in self.grants}) != len(self.grants)
                or not isinstance(self.denied, frozenset)
                or any(not isinstance(n, str) or canonical_tool(n) != n for n in self.denied)
                or any(type(v) is not bool for v in (self.block_all, self.disable_mcp, self.inherited))):
            raise ValueError("Malformed request authority")
        if (not isinstance(self.review_tools, frozenset)
                or any(not isinstance(n, str) or not n for n in self.review_tools)):
            raise ValueError("Malformed request authority review tier")
        if (not isinstance(self.denial_causes, tuple)
                or any(not isinstance(p, tuple) or len(p) != 2 or not all(isinstance(v, str) and v for v in p)
                       for p in self.denial_causes)):
            raise ValueError("Malformed request authority denial causes")
        if self.resource_roots is None:
            roots = ()
            if self.workspace:
                try:
                    roots = (FilesystemRoot.seal(self.workspace, owner=self.owner),)
                except (OSError, ValueError, RuntimeError):
                    pass
            object.__setattr__(self, "resource_roots", roots)
        if (not isinstance(self.resource_roots, tuple)
                or any(not isinstance(r, FilesystemRoot) or (r.owner and r.owner != self.owner)
                       for r in self.resource_roots)):
            raise ValueError("Malformed request resource roots")
        if self.backend_resources is None:
            from src.tools.runtime.remote_resources import seal_backends
            object.__setattr__(self, "backend_resources", seal_backends((g.tool for g in self.grants), owner=self.owner))
        if self.owned_scopes is None:
            object.__setattr__(self, "owned_scopes", seal_owned_scopes(
                self.owner, self.session_id, (g.tool for g in self.grants)))
        if (not isinstance(self.backend_resources, tuple)
                or any(not isinstance(r, (ExternalResource, NativeBackendResource))
                       or (isinstance(r, ExternalResource) and r.owner and r.owner != self.owner) for r in self.backend_resources)
                or not isinstance(self.owned_scopes, tuple)
                or any(not isinstance(s, OwnedScope) or (s.owner, s.thread_id) != (self.owner, self.session_id)
                       for s in self.owned_scopes)):
            raise ValueError("Malformed backend or owned resource scope")
        from src.tools.runtime.process_resources import seal_launch_scopes, seal_jobs
        if self.launch_scopes is None:
            object.__setattr__(self, "launch_scopes", seal_launch_scopes(self))
        if self.job_resources is None:
            object.__setattr__(self, "job_resources", seal_jobs(self))
        for field, kind in (("launch_scopes", ProcessLaunchScope), ("process_resources", ProcessResource),
                            ("job_resources", BackgroundJobResource)):
            values = getattr(self, field)
            if not isinstance(values, tuple) or any(not isinstance(r, kind) for r in values):
                raise ValueError("Malformed process resource scope")
        if any(r.owner != self.owner for r in (*self.process_resources, *self.job_resources)):
            raise ValueError("Process resource owner changed")
        if any(s.root.owner and s.root.owner != self.owner for s in self.launch_scopes):
            raise ValueError("Launch resource owner changed")
        if any(r.thread_id != self.session_id for r in self.job_resources):
            raise ValueError("Job resource thread changed")
        if any(r.thread_id != (self.session_id or "request:" + self.request_id) for r in self.process_resources):
            raise ValueError("Process resource thread changed")

    @classmethod
    def empty(cls, *, owner=None, session_id=None, workspace=None):
        return cls(uuid4().hex, _owner(owner), str(session_id or ""), str(workspace or ""),
                   resource_roots=(), backend_resources=(), owned_scopes=(), launch_scopes=(), job_resources=())

    def bound_to(self, *, owner=None, session_id=None, workspace=None):
        return (self.owner == _owner(owner) and self.session_id == str(session_id or "")
                and self.workspace == str(workspace or ""))

    def restricted(self, operation):
        return (self.block_all or operation.tool in self.denied
                or (self.disable_mcp and (operation.tool.startswith("mcp__")
                                         or operation.transport_tool.startswith("mcp__"))))

    def permits(self, operation):
        return not self.restricted(operation) and any(g.permits(operation) for g in self.grants)

    def restrict(self, policy=None, disabled_tools=(), cause=""):
        policy = policy or ToolPolicy()
        out = replace(self, denied=self.denied | frozenset(
            canonical_tool(n) for n in set(disabled_tools or ()) | policy.all_disabled_names()),
            block_all=self.block_all or policy.block_all_tool_calls,
            disable_mcp=self.disable_mcp or policy.disable_mcp)
        return out.with_causes({n: cause for n in disabled_tools or ()}) if cause else out

    def with_causes(self, causes):
        """Note why names are refused (name -> DENIAL_CAUSES key); admits / denies nothing."""
        have = set(self.denial_causes)
        new = tuple(dict.fromkeys(p for p in ((canonical_tool(n), str(c)) for n, c in dict(causes or {}).items()
                                              if n and c) if p not in have))
        return replace(self, denial_causes=self.denial_causes + new) if new else self

    def cause_of(self, tool) -> str:
        """First noted cause of ``tool``'s refusal ("" = none noted)."""
        name = canonical_tool(tool)
        return next((c for n, c in self.denial_causes if n == name), "")

    def lift(self, cause):
        """Drop denials noted only with ``cause`` -> (authority, names lifted). Grants unchanged."""
        tagged = {n for n, c in self.denial_causes if c == cause}
        names = frozenset(tagged - {n for n, c in self.denial_causes if c != cause})
        if not names:
            return self, names
        return replace(self, denied=self.denied - names,
                       denial_causes=tuple(p for p in self.denial_causes if p[0] not in names)), names

    def intersect(self, child):
        if not isinstance(child, RequestAuthority):
            raise TypeError("Child authority must be server-owned RequestAuthority")
        grants = []
        roots = ()
        backends = ()
        owned = ()
        launches = processes = jobs = ()
        if (self.owner, self.session_id, self.workspace) == (child.owner, child.session_id, child.workspace):
            theirs = {g.tool: g for g in child.grants}
            grants = [g.intersect(theirs[g.tool]) for g in self.grants if g.tool in theirs]
            roots = intersect_roots(self.resource_roots, child.resource_roots)
            backends = tuple(r for r in self.backend_resources if r in child.backend_resources)
            owned = tuple(s for left in self.owned_scopes for right in child.owned_scopes
                          if (s := left.intersect(right)) is not None)
            from src.tools.runtime.process_resources import (
                intersect_observed, intersect_launch_scopes, validate_job,
            )
            launches = intersect_launch_scopes(self.launch_scopes, child.launch_scopes)
            processes = intersect_observed(self.process_resources, child.process_resources, lambda r: r.validate())
            jobs = intersect_observed(self.job_resources, child.job_resources, validate_job)
        return replace(self, grants=tuple(grants), denied=self.denied | child.denied,
                       block_all=self.block_all or child.block_all,
                       disable_mcp=self.disable_mcp or child.disable_mcp, inherited=True,
                       resource_roots=roots, backend_resources=backends, owned_scopes=owned,
                       launch_scopes=launches, process_resources=processes, job_resources=jobs,
                       review_tools=self.review_tools | child.review_tools,
                       denial_causes=self.denial_causes + tuple(
                           p for p in child.denial_causes if p not in self.denial_causes))

    def continuation(self, *, owner=None, session_id=None):
        """Server continuation may rebind session, never owner/grants."""
        if self.owner != _owner(owner):
            return RequestAuthority.empty(owner=owner, session_id=session_id)
        rebound = str(session_id or "")
        return replace(self, session_id=rebound, inherited=True,
                       owned_scopes=tuple(replace(s, thread_id=rebound) for s in self.owned_scopes) if rebound else (),
                       process_resources=tuple(r for r in self.process_resources if r.thread_id == rebound),
                       job_resources=tuple(r for r in self.job_resources if r.thread_id == rebound))

    def to_dict(self):
        kept = _hashed if private_chats.has(self.session_id) else str
        return {"version": 5, "request_id": self.request_id, "owner": self.owner,
                "session_id": self.session_id, "workspace": self.workspace,
                "grants": [{"tool": g.tool,
                            "actions": None if g.actions is None else sorted(g.actions),
                            "inputs": None if g.inputs is None else sorted(map(kept, g.inputs))} for g in self.grants],
                "denied": sorted(self.denied), "block_all": self.block_all,
                "disable_mcp": self.disable_mcp, "inherited": self.inherited,
                "resource_roots": [r.to_dict() for r in self.resource_roots],
                "backend_resources": [r.to_dict() for r in self.backend_resources],
                "owned_scopes": [s.to_dict() for s in self.owned_scopes],
                "launch_scopes": [s.to_dict() for s in self.launch_scopes],
                "process_resources": [r.to_dict() for r in self.process_resources],
                "job_resources": [r.to_dict() for r in self.job_resources],
                **({"review_tools": sorted(self.review_tools)} if self.review_tools else {}),
                **({"denial_causes": [list(p) for p in self.denial_causes]} if self.denial_causes else {})}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, dict) or type(value.get("version")) is not int
                or value["version"] not in {1, 2, 3, 4, 5}):
            raise ValueError("Unsupported authority snapshot")
        def limits(value):
            if value is None:
                return None
            if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
                raise ValueError("Malformed authority limits")
            return frozenset(value)
        roots = value["resource_roots"] if value["version"] >= 2 else []
        if not isinstance(roots, list):
            raise ValueError("Malformed request resource snapshot")
        backends = value["backend_resources"] if value["version"] >= 3 else []
        owned = value["owned_scopes"] if value["version"] >= 3 else []
        process_fields = {name: value[name] if value["version"] >= 4 else []
                          for name in ("launch_scopes", "process_resources", "job_resources")}
        if any(not isinstance(v, list) for v in process_fields.values()):
            raise ValueError("Malformed process resource snapshot")
        if not isinstance(backends, list) or not isinstance(owned, list):
            raise ValueError("Malformed request resource scope snapshot")
        return cls(value["request_id"], value["owner"], value["session_id"], value["workspace"],
                   tuple(OperationGrant(g["tool"], limits(g["actions"]), limits(g["inputs"]))
                         for g in value["grants"]), limits(value["denied"]),
                   value["block_all"], value["disable_mcp"], value["inherited"],
                   tuple(FilesystemRoot.from_dict(r) for r in roots),
                   tuple(backend_from_dict(r) for r in backends), tuple(OwnedScope.from_dict(s) for s in owned),
                   tuple(ProcessLaunchScope.from_dict(s) for s in process_fields["launch_scopes"]),
                   tuple(ProcessResource.from_dict(r) for r in process_fields["process_resources"]),
                   tuple(BackgroundJobResource.from_dict(r) for r in process_fields["job_resources"]),
                   review_tools=limits(value.get("review_tools")) or frozenset(),
                   denial_causes=tuple(tuple(p) for p in value.get("denial_causes") or ()))


# Authority from effect class, never message wording.

from src.constants import BASE_TURN_TOOLS, PLAN_TOOLS  # noqa: E402

# Chat review tier marker; never sealed into automation.
TURN_REVIEW_MARKER = "turn_review@turn"
_ACTION_WIDENED_TOOLS = frozenset({"inspect_media"})


def effect_review_class(name, *, trusted=frozenset()) -> str:
    """Run mode of granted tool, from effect class.

    "direct": reads, user interaction, plain egress. "write": writes/sends/deletes,
    ":write" tier. "review": code exec or unknown effects (most MCP).
    """
    from src.trust.capabilities import AGENT_NOTEBOOK_TOOLS, ToolEffect, capabilities_for_tool
    name = canonical_tool(name)
    if name in AGENT_NOTEBOOK_TOOLS or name in trusted:
        return "direct"
    if name in ("delegate_task", "schedule_wakeup"):
        return "direct"
    if name in _ACTION_WIDENED_TOOLS:
        return "write"
    direct = {ToolEffect.READ_PUBLIC, ToolEffect.READ_WORKSPACE, ToolEffect.READ_PRIVATE,
              ToolEffect.BROKERED_NETWORK_READ, ToolEffect.USER_INTERACTION, ToolEffect.NETWORK_EGRESS}
    caps = capabilities_for_tool(name)
    if not caps.known or ToolEffect.EXECUTE_CODE in caps.effects:
        return "review"
    if not (set(caps.effects) - direct):
        return "direct"
    return "write"


def turn_tool_inventory() -> set:
    """All tools turn could be offered: schemas, MCP, base, operator-trusted."""
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    names = {s["function"]["name"] for s in FUNCTION_TOOL_SCHEMAS}
    try:
        from src.tools.utils import get_mcp_manager
        manager = get_mcp_manager()
        if manager:
            from src.agent.loop import _load_mcp_disabled_map
            names |= {s["function"]["name"] for s in manager.get_all_openai_schemas(_load_mcp_disabled_map())
                      if isinstance(s.get("function"), dict) and s["function"].get("name")}
    except Exception:
        pass
    return {canonical_tool(n) for n in names} | set(BASE_TURN_TOOLS) | trusted_tool_names()


def create_request_authority(*, tools=None, owner=None, session_id=None, workspace=None,
                             policy=None, client_runtime_context=None, chat=True):
    """Fresh turn's authority from effect classes; never reads message text."""
    trusted = trusted_tool_names()
    if tools is None:
        names = {n for n in turn_tool_inventory() | set(BASE_TURN_TOOLS) | trusted if n}
    else:
        names = {canonical_tool(str(n)) for n in tools if n}
    review = set()
    for name in names:
        kind = effect_review_class(name, trusted=trusted)
        if kind == "write":
            review.add(f"{name}:write")
        elif kind == "review":
            review.add(name)
    if review and chat:
        review.add(TURN_REVIEW_MARKER)
    authority = RequestAuthority(uuid4().hex, _owner(owner), str(session_id or ""), str(workspace or ""),
                                 tuple(OperationGrant(n) for n in sorted(names)),
                                 review_tools=frozenset(review))
    if client_runtime_context is not None:
        from src.tools.runtime.remote_resources import seal_backends
        authority = replace(authority, backend_resources=seal_backends(
            (g.tool for g in authority.grants), context=client_runtime_context, owner=authority.owner))
    return authority.restrict(policy or ToolPolicy())


def grants_tool(authority, tool) -> bool:
    """Granted at all (review tier included) and not denied."""
    if authority is None or getattr(authority, "block_all", False):
        return False
    name = canonical_tool(tool)
    if name in set(getattr(authority, "denied", ()) or ()):
        return False
    return any(g.tool == name for g in authority.grants)


from src.constants import DENIAL_AFTER, DENIAL_SWITCH_AFTER  # noqa: E402,F401


def cause_text(tool, authority=None) -> str:
    """The noted reason ``tool`` is refused this turn ("" = none noted)."""
    from src.constants import DENIAL_CAUSES
    if authority is None:
        authority = active_request_authority()
    cause = authority.cause_of(tool) if isinstance(authority, RequestAuthority) else ""
    return DENIAL_CAUSES.get(cause, "")


def cause_sentence(tool, authority=None) -> str:
    """Full refusal for a noted cause, with what to do ("" = none noted). Only a user switch mentions asking:
    turning it on is the user's call."""
    from src.constants import DENIAL_SWITCH_CAUSES
    if authority is None:
        authority = active_request_authority()
    why = cause_text(tool, authority)
    if not why:
        return ""
    cause = authority.cause_of(tool)
    head = f"{tool} is not available in this turn: {why}."
    if cause in DENIAL_SWITCH_CAUSES:
        return head + DENIAL_SWITCH_AFTER
    return head + DENIAL_AFTER


def denial_reason(authority, operation) -> str:
    """model-facing refusal: what's blocked and why, what to do instead."""
    tool = operation.tool
    from src.constants import TOOL_RETIRED
    if tool in TOOL_RETIRED:
        return TOOL_RETIRED[tool]
    grant = next((g for g in getattr(authority, "grants", ()) or () if g.tool == tool), None)
    after = DENIAL_AFTER
    known = cause_sentence(tool, authority) if isinstance(authority, RequestAuthority) else ""
    if known:
        return known
    if authority is not None and authority.restricted(operation):
        if authority.block_all:
            return "Tool calls are off for this turn (tool policy)." + after
        if tool not in authority.denied:
            return f"{tool} is an MCP tool and MCP tools are off for this turn." + after
        if authority.inherited:
            return f"{tool} was off in the turn this run continues, so it stays off here." + after
        return f"{tool} is off for this turn." + after
    if grant is None:
        if getattr(authority, "inherited", False):
            return f"{tool} is outside the scope this run was given." + after
        return f"{tool} is not available in this turn." + after
    if grant.actions is not None and operation.action not in grant.actions:
        action = f"action '{operation.action}'" if operation.action else "a call without an action"
        allowed = ", ".join(sorted(grant.actions)) or "none"
        return (f"{tool} {action} is not allowed in this turn. Allowed actions: {allowed}. "
                f"Call {tool} with one of them (set \"action\" explicitly).") + after
    if grant.inputs is not None:
        return (f"{tool} is limited in this run to the exact call it was approved or sealed for; "
                "call it with those arguments only.") + after
    return f"This {tool} call is outside this turn's request authority." + after


def admission_refusal(authority, operation) -> str:
    """Why ``operation`` can never run under ``authority``, approved or not ("" = it can).

    Mirrors execution: inherited authority admits only its grants; a fresh one also an exact
    approval of a call it does not restrict. A call refused here is never held for approval.
    """
    if not isinstance(authority, RequestAuthority) or authority.permits(operation):
        return ""
    if not authority.inherited and not authority.restricted(operation):
        return ""
    return denial_reason(authority, operation)


def refusal_condition(authority, operation) -> str:
    """Which admission check failed, for logs (no content)."""
    if not isinstance(authority, RequestAuthority):
        return "no authority"
    if authority.block_all:
        return "blocked (tool calls off)"
    if operation.tool in authority.denied:
        return f"denied ({authority.cause_of(operation.tool) or 'no cause noted'})"
    if authority.restricted(operation):
        return "denied (MCP off)"
    grant = next((g for g in authority.grants if g.tool == operation.tool), None)
    if grant is None:
        return "no grant"
    if not grant.permits(operation):
        return "grant limited to other actions/inputs"
    return "permitted"


def trusted_tool_names() -> set:
    """operator-trusted tools (OUTIS_TRUSTED_INTEGRATIONS / _MCP_SERVERS)."""
    from src.tools.runtime.remote_resources import trusted_integration_names, trusted_mcp_tool_names
    names = set(trusted_mcp_tool_names())
    if trusted_integration_names():
        names.add("api_call")
    return names


_ACTIVE: ContextVar[RequestAuthority | None] = ContextVar("request_authority", default=None)
MISSING_AUTHORITY = object()


def active_request_authority():
    return _ACTIVE.get()


def replace_active_authority(authority) -> None:
    """server-driven mid-turn swap (failed plan check); the binding's exit restores its parent."""
    if not isinstance(authority, RequestAuthority):
        raise TypeError("Authority must be server-owned RequestAuthority")
    _ACTIVE.set(authority)


from core.deps import is_internal_tool_request  # noqa: E402,F401


def require_user_approval_request(request):
    if is_internal_tool_request(request):
        from fastapi import HTTPException
        raise HTTPException(403, "Tool requests cannot submit user approval decisions.")


def request_authority_for_http(request, **context):
    """Known tool loopback = continuation, never fresh grant source."""
    if is_internal_tool_request(request):
        return RequestAuthority.empty(owner=context.get("owner"),
            session_id=context.get("session_id"), workspace=context.get("workspace")).restrict(context.get("policy"))
    return create_request_authority(**context)


@contextmanager
def bind_request_authority(authority):
    if not isinstance(authority, RequestAuthority):
        raise TypeError("Authority must be server-owned RequestAuthority")
    parent = _ACTIVE.get()
    authority = parent.intersect(authority) if parent is not None else authority
    token = _ACTIVE.set(authority)
    try:
        yield authority
    finally:
        _ACTIVE.reset(token)


def with_request_authority(func):
    """Bind once per invocation; model rounds/fallbacks never recreate grants."""
    call_signature = signature(func)
    @wraps(func)
    async def wrapped(*args, **kwargs):
        bound = call_signature.bind(*args, **kwargs)
        bound.apply_defaults()
        parameters = bound.arguments
        parent = active_request_authority()
        authority = parameters.get("request_authority", MISSING_AUTHORITY)
        if authority is MISSING_AUTHORITY:
            approval = parameters.get("exact_approval")
            if parent is not None:
                authority = parent
            elif approval is not None:
                authority = approval.pending.request_authority or RequestAuthority.empty(
                    owner=parameters.get("owner"), session_id=parameters.get("session_id"),
                    workspace=parameters.get("workspace"))
            elif (parameters.get("_parent_run_id") or parameters.get("_is_teacher_run")
                  or parameters.get("workload") == "background"):
                authority = RequestAuthority.empty(owner=parameters.get("owner"),
                    session_id=parameters.get("session_id"), workspace=parameters.get("workspace"))
            else:
                # Effect classes, not wording; headless can't lift review tier.
                authority = create_request_authority(
                    owner=parameters.get("owner"), session_id=parameters.get("session_id"),
                    workspace=parameters.get("workspace"), chat=False,
                    policy=parameters.get("tool_policy"),
                    client_runtime_context=parameters.get("client_runtime_context"))
        if not isinstance(authority, RequestAuthority):
            raise TypeError("Missing or malformed server request authority")
        if parent is None and parameters.get("exact_approval") is not None:
            authority = replace(authority, inherited=False)
        authority = authority.restrict(parameters.get("tool_policy"), parameters.get("disabled_tools"))
        with bind_request_authority(authority) as effective:
            if "request_authority" in parameters:
                parameters["request_authority"] = effective
            async with aclosing(func(*bound.args, **bound.kwargs)) as stream:
                async for chunk in stream:
                    yield chunk
    return wrapped


def automation_operation(automation_type, action, prompt):
    if automation_type == "action":
        tool = ("bash" if action in {"run_local", "run_script", "ssh_command"}
                else "scheduled__" + str(action))
        return ExactOperation.normalize(tool, str(prompt or ""))
    if automation_type == "research":
        return ExactOperation.normalize("trigger_research", str(prompt or ""))
    return None


def _seal_family_authority(prompt, families, *, owner=None, parent_authority=MISSING_AUTHORITY,
                           tool_names=None, outside_tools=None):
    """Llm automation authority from picked tool families, not prompt.

    Model-created automation (``parent`` set) capped by parent grants.
    """
    from src.automations.tool_families import REFUSE_MARKER, seal_plan
    granted, review = seal_plan(families, owner, tool_names)
    review = set(review)
    parent = active_request_authority() if parent_authority is MISSING_AUTHORITY else parent_authority
    if parent_authority is None:
        parent = RequestAuthority.empty(owner=owner)
    parent = drop_turn_local(parent)
    granted = {canonical_tool(t) for t in granted}

    def marker(name):
        return ":" in name or "@" in name

    markers = {r for r in review if marker(r)}
    review = {canonical_tool(r) for r in review if not marker(r)}
    parent_grants = {}
    if parent is not None:
        parent_grants = {g.tool: g for g in parent.grants
                         if not parent.block_all and g.tool not in parent.denied}
        parent_review = {canonical_tool(r) for r in parent.review_tools if not marker(r)}
        full = set(parent_grants) - parent_review
        review = (review & set(parent_grants)) | (granted & parent_review)
        granted &= full
        review -= granted
        markers |= {r for r in parent.review_tools
                    if marker(r) and r != TURN_REVIEW_MARKER}
    if str(outside_tools or "").strip().lower() == "refuse":
        markers.add(REFUSE_MARKER)
    tools = (granted | review | PLAN_TOOLS) - {"ask_user"}
    grants = []
    for name in sorted(tools):
        grant = OperationGrant(name, None, None)
        if name in parent_grants:
            grant = grant.intersect(parent_grants[name])
        grants.append(grant)
    review = frozenset((review - {"ask_user"}) | markers)
    if parent is not None:
        authority = RequestAuthority(uuid4().hex, _owner(owner), parent.session_id, parent.workspace,
                                     tuple(grants), denied=parent.denied, block_all=parent.block_all,
                                     disable_mcp=parent.disable_mcp, inherited=True,
                                     resource_roots=parent.resource_roots, review_tools=review)
    else:
        authority = RequestAuthority(uuid4().hex, _owner(owner), "", "", tuple(grants), review_tools=review)
    return authority.restrict(build_effective_tool_policy())


def seal_automation_authority(prompt, automation_type, action, *, owner=None, parent_authority=MISSING_AUTHORITY,
                        tool_families=None, tool_names=None, outside_tools=None):
    """Only direct ingress grants; model-created automation capped by parent.

    Reseal when ``tool_families``/``tool_names``/``outside_tools`` change.
    """
    if tool_families is not None and (automation_type or "llm") == "llm":
        authority = _seal_family_authority(prompt, list(tool_families), owner=owner,
                                           parent_authority=parent_authority,
                                           tool_names=None if tool_names is None else list(tool_names),
                                           outside_tools=outside_tools)
        return _json({"automation_input": [prompt, automation_type, action], "authority": authority.to_dict()})
    operation = automation_operation(automation_type, action, prompt)
    policy = build_effective_tool_policy()
    if operation is not None:
        authority = replace(create_request_authority(tools=(), owner=owner, chat=False, policy=policy),
                            grants=(OperationGrant(operation.tool, inputs=frozenset({operation.input})),),
                            review_tools=frozenset())
    else:
        authority = create_request_authority(owner=owner, chat=False, policy=policy)
    parent = active_request_authority() if parent_authority is MISSING_AUTHORITY else parent_authority
    if parent_authority is None:
        parent = RequestAuthority.empty(owner=owner)
    parent = drop_turn_local(parent)
    if parent is not None:
        authority = parent.intersect(replace(authority, session_id=parent.session_id,
                                            workspace=parent.workspace,
                                            resource_roots=parent.resource_roots,
                                            backend_resources=parent.backend_resources,
                                            owned_scopes=parent.owned_scopes,
                                            launch_scopes=parent.launch_scopes,
                                            process_resources=parent.process_resources,
                                            job_resources=parent.job_resources))
        # Action automation script reviewed at create; never parent's review tier.
        pinned = ({operation.tool, f"{operation.tool}:write"} if operation is not None else set())
        authority = replace(authority, review_tools=authority.review_tools - {TURN_REVIEW_MARKER} - pinned)
    return _json({"automation_input": [prompt, automation_type, action], "authority": authority.to_dict()})


def restore_automation_authority(snapshot, prompt, automation_type, action, *, owner=None, session_id=None, quiet=False):
    try:
        value = json.loads(snapshot)
        if value["automation_input"] != [prompt, automation_type, action]:
            raise ValueError("Scheduled request changed")
        authority = RequestAuthority.from_dict(value["authority"])
        try:
            from src.tools.runtime.remote_resources import refresh_automation_backends
            authority = replace(authority, backend_resources=refresh_automation_backends(
                authority.backend_resources, {g.tool for g in authority.grants}, owner=authority.owner))
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning(
                "Automation backends not refreshed (%s: %s); using the stored identities.",
                type(exc).__name__, exc)
        restored = authority.continuation(owner=owner, session_id=session_id)
        if (restored.session_id and not authority.session_id and not authority.owned_scopes
                and restored.owner == authority.owner and not restored.block_all):
            restored = replace(restored, owned_scopes=seal_owned_scopes(
                restored.owner, restored.session_id,
                (g.tool for g in restored.grants if g.tool not in restored.denied)))
        return restored
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        # Report lost permissions, don't run empty silently.
        if snapshot and not quiet:
            import logging
            logging.getLogger(__name__).warning(
                "Automation authority not restored (%s: %s); the run gets no tool grants. "
                "Re-save the automation to reseal it.", type(exc).__name__, exc)
        return RequestAuthority.empty(owner=owner, session_id=session_id)


def runnable_tools(authority) -> frozenset:
    """Granted, non-denied tool names (review tier included)."""
    if not isinstance(authority, RequestAuthority) or authority.block_all:
        return frozenset()
    return frozenset(g.tool for g in authority.grants if g.tool not in authority.denied)


def mode_refused(authority) -> frozenset:
    """Granted tools refused only because the chat was set to Ask or Plan."""
    if not isinstance(authority, RequestAuthority):
        return frozenset()
    why: dict = {}
    for name, cause in authority.denial_causes:
        why.setdefault(name, set()).add(cause)
    return frozenset(g.tool for g in authority.grants
                     if g.tool in authority.denied and why.get(g.tool) and why[g.tool] <= {"ask", "plan_mode"})


def reattach(sealed):
    """``sealed`` with its MCP servers and integrations as connected now (app restart, reconnect). Only the same server
    with the same configuration; nothing is added."""
    from src.tools.runtime.remote_resources import refresh_automation_backends
    if not isinstance(sealed, RequestAuthority) or not sealed.backend_resources:
        return sealed
    return replace(sealed, backend_resources=refresh_automation_backends(sealed.backend_resources, (),
                                                                         owner=sealed.owner))


def drop_turn_local(sealed, fresh=None):
    """``sealed`` as ceiling of derived run, minus turn-local denials."""
    from src.constants import TURN_LOCAL_TOOLS
    if not isinstance(sealed, RequestAuthority):
        return sealed
    denied = sealed.denied - TURN_LOCAL_TOOLS
    grants, backends = sealed.grants, sealed.backend_resources
    if isinstance(fresh, RequestAuthority) and fresh.owner == sealed.owner and not sealed.block_all:
        have = {g.tool for g in grants}
        extra = tuple(g for g in fresh.grants
                      if g.tool in TURN_LOCAL_TOOLS and g.tool not in have and g.tool not in fresh.denied)
        if extra:
            names = {g.tool for g in extra}
            grants = grants + extra
            backends = tuple(backends or ()) + tuple(
                r for r in fresh.backend_resources or ()
                if isinstance(r, NativeBackendResource) and r.tool_id in names and r not in (backends or ()))
    if denied == sealed.denied and grants is sealed.grants:
        return sealed
    return replace(sealed, denied=denied, grants=grants, backend_resources=backends)


def with_run_tool(authority, tool):
    """Add full grant of run-owned bookkeeping ``tool`` (set_delivery)."""
    if not isinstance(authority, RequestAuthority) or authority.block_all:
        return authority
    if tool in authority.denied:
        authority = replace(authority, denied=authority.denied - {tool})
    native = NativeBackendResource(tool)
    if any(g.tool == tool for g in authority.grants):
        if native in authority.backend_resources:
            return authority
        return replace(authority, backend_resources=authority.backend_resources + (native,))
    backends = authority.backend_resources
    if native not in backends:
        backends = backends + (native,)
    return replace(authority, grants=authority.grants + (OperationGrant(tool, None, None),),
                   backend_resources=backends)


def _background_path(job_id):
    if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", job_id):
        raise ValueError("Invalid background authority identity")
    from src.sandbox.bg_jobs import _JOBS_DIR
    return Path(_JOBS_DIR) / (job_id + ".authority.json")


def save_background_authority(job_id, authority, *, resource=None):
    from core.atomic_io import atomic_write_json
    if resource is None or resource.job_id != job_id:
        raise ValueError("Background authority requires exact job linkage")
    atomic_write_json(_background_path(job_id), {"authority": authority.to_dict(), "job": resource.to_dict()})


def restore_background_authority(job_id, *, owner=None, session_id=None):
    try:
        value = json.loads(_background_path(job_id).read_text())
        resource = BackgroundJobResource.from_dict(value["job"])
        from src.tools.runtime.process_resources import validate_job
        validate_job(resource)
        authority = RequestAuthority.from_dict(value["authority"])
        if (resource.job_id, resource.owner, resource.thread_id, resource.request_id) != (
                job_id, authority.owner, authority.session_id, authority.request_id):
            raise ValueError("Background authority linkage changed")
        if authority.session_id != str(session_id or ""):
            raise ValueError("Background session changed")
        authority = replace(authority, review_tools=authority.review_tools - {TURN_REVIEW_MARKER})
        authority = drop_turn_local(authority)
        return authority.continuation(owner=owner, session_id=session_id)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return RequestAuthority.empty(owner=owner, session_id=session_id)
