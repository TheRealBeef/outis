"""Opaque exact-action approvals with task and chat scopes.

Browser fields are display copies, never authority.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, TYPE_CHECKING

from core import private_chats
from src.constants import (
    APPROVAL_ANSWER_LABELS, REVIEW_STOP_ALLOW_LABEL, REVIEW_STOP_DENY_ONLY, REVIEW_STOP_NO_ALLOW,
)
from src.trust.approvals.scopes import (
    CHAT_SESSION_APPROVAL_DECISION, DENY_APPROVAL_DECISION, TASK_APPROVAL_DECISION, ToolApprovalScope,
    scope_for_decision,
)
from src.trust.capabilities import ToolCapabilities, capabilities_for_action
from src.tools.runtime.authority import RequestAuthority

if TYPE_CHECKING:
    from src.tools.runtime.resource_binding import BoundFilesystemOperation
    from src.tools.runtime.remote_resources import BoundBackendOperation
    from src.tools.runtime.owned_resources import BoundOwnedOperation
    from src.tools.runtime.process_resources import BoundProcessOperation


logger = logging.getLogger(__name__)

DEFAULT_APPROVAL_TTL_SECONDS = 10 * 60
DEFAULT_MAX_PENDING_APPROVALS = 2048


def _normalized_owner(owner: Any) -> str:
    return str(owner or "").strip().casefold()


def _normalized_workspace(workspace: Any) -> str:
    if not isinstance(workspace, str) or not workspace.strip():
        return ""
    return os.path.realpath(os.path.expanduser(workspace))


_MAX_APPROVAL_SELECTED_TOOLS = 512
_MAX_APPROVAL_TOOL_NAME_CHARS = 512
_MAX_APPROVAL_CONTINUATION_QUERY_CHARS = 4000


def _normalized_selected_tools(
    selected_tools: Any,
    *,
    required_tool: Any = None,
) -> tuple[str, ...]:
    # turn's tools[] order, deduped, never sorted (prompt cache).
    if isinstance(selected_tools, str):
        selected_tools = (selected_tools,)
    try:
        values = selected_tools or ()
        if isinstance(values, (set, frozenset)):
            values = sorted(v for v in values if isinstance(v, str))
        ordered = list(dict.fromkeys(
            name.strip()
            for name in values
            if (
                isinstance(name, str)
                and name.strip()
                and len(name.strip()) <= _MAX_APPROVAL_TOOL_NAME_CHARS
            )
        ))
        required_name = str(required_tool or "").strip()
        if (required_name and len(required_name) <= _MAX_APPROVAL_TOOL_NAME_CHARS
                and required_name not in ordered):
            ordered.append(required_name)
        if len(ordered) <= _MAX_APPROVAL_SELECTED_TOOLS:
            return tuple(ordered)
        kept = ordered[:_MAX_APPROVAL_SELECTED_TOOLS]
        if required_name and required_name in ordered and required_name not in kept:
            kept[-1] = required_name
        return tuple(kept)
    except TypeError:
        return ()


HELD_BEHIND_APPROVAL = ("Not run: this batch stopped at the call waiting for approval. "
                        "After the user answers, call it again if still needed.")


def held_back_events(calls: Any, round_num: int) -> list[dict[str, Any]]:
    """Tool events of calls ``(block, call_id)`` held back in ``round_num``."""
    events = []
    for block, call_id in calls or ():
        tool = str(getattr(block, "tool_type", "") or "tool")
        event = {"round": round_num, "tool": tool, "desc": f"{tool}: NOT RUN",
                 "command": str(getattr(block, "content", "") or "").strip()[:240],
                 "output": HELD_BEHIND_APPROVAL, "exit_code": None, "blocked": True,
                 "not_run": True, "armed": False}
        from src.tools.describe import describe
        described = describe(tool, getattr(block, "content", ""), with_result=False)
        if described:
            event["describe"] = described
        if call_id:
            event["call_id"] = call_id
        events.append(event)
    return events


def offered_tool_order(contract: Any, fallback: Any = (), extra: Any = (),
                       exclude: Any = ()) -> list[str]:
    """Tools held call's approval seals (sent order), then ``extra``, minus ``exclude``."""
    names: list[str] = []
    schema_json = getattr(contract, "schema_json", None) if contract is not None else None
    if schema_json:
        for raw in schema_json:
            try:
                names.append(str(json.loads(raw)["function"]["name"]))
            except (TypeError, ValueError, KeyError):
                continue
        offered = getattr(contract, "offered", None) or ()
        names.extend(sorted(n for n in offered if n not in names))
    else:
        names.extend(sorted(str(n) for n in fallback or () if n))
    names.extend(str(n) for n in extra or () if n)
    gone = {str(n) for n in exclude or ()}
    return [n for n in dict.fromkeys(names) if n not in gone]


def _normalized_continuation_query(value: Any) -> str:
    return str(value or "").strip()[:_MAX_APPROVAL_CONTINUATION_QUERY_CHARS]


def _canonical_digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def document_content_digest(content: Any) -> str:
    """Stable server-side document fingerprint for sealing."""
    return hashlib.sha256(str(content or "").encode("utf-8")).hexdigest()


def _binding_payload(
    *,
    owner: Any,
    session_id: Any,
    origin_run_id: Any,
    tool_name: Any,
    content: Any,
    workspace: Any,
    document_id: Any,
    document_version: Any,
    document_digest: Any,
    external_untrusted_context_seen: bool,
    selected_tools: Any,
    continuation_query: Any,
    effects: tuple[str, ...],
    result_integrity: str,
    request_authority: RequestAuthority | None = None,
    resource_operation=None,
    backend_operation=None,
    owned_operation=None,
    process_operation=None,
) -> dict[str, Any]:
    return {
        "owner": _normalized_owner(owner),
        "session_id": str(session_id or ""),
        "origin_run_id": str(origin_run_id or ""),
        "tool_name": str(tool_name or ""),
        "content": str(content or ""),
        "workspace": _normalized_workspace(workspace),
        "document_id": str(document_id or ""),
        "document_version": (
            int(document_version) if document_version is not None else None
        ),
        "document_digest": str(document_digest or "").strip().lower(),
        "external_untrusted_context_seen": bool(external_untrusted_context_seen),
        "selected_tools": list(
            _normalized_selected_tools(selected_tools, required_tool=tool_name)
        ),
        "continuation_query": _normalized_continuation_query(continuation_query),
        "effects": list(effects),
        "result_integrity": str(result_integrity),
        "request_authority": request_authority.to_dict() if request_authority is not None else None,
        "resource_operation": resource_operation.to_dict() if resource_operation is not None else None,
        "backend_operation": backend_operation.to_dict() if backend_operation is not None else None,
        "owned_operation": owned_operation.to_dict() if owned_operation is not None else None,
        "process_operation": process_operation.to_dict() if process_operation is not None else None,
    }


@dataclass(frozen=True)
class _Bindings:
    resource_operation: Any = None
    backend_operation: Any = None
    owned_operation: Any = None
    process_operation: Any = None
    document_id: Any = None
    document_version: Any = None
    document_digest: Any = None
    error: str = ""
    error_kind: str = ""


def _authority_origin() -> str:
    """Kind of run whose approval exceeded its authority (best effort, for logs). The agent registers the reader
    (core/hooks.py "agent.run_origin")."""
    from core import hooks
    found = next((o for o in hooks.run("agent.run_origin") if o), "")
    return found or "unknown (automation or background follow-up)"


def _log_exceeds(what, session_id, operation, authority, backend, *, permitted) -> None:
    """Say which check refused a child approval; names only, never content."""
    from src.tools.runtime.authority import refusal_condition
    condition = (refusal_condition(authority, operation) if not permitted
                 else f"backend not sealed ({type(backend).__name__}"
                      f" {getattr(backend, 'namespace', '')}:{getattr(backend, 'tool_id', '')})"
                 if what == "authority" else "record outside sealed owned scopes")
    logger.warning("Child approval exceeds originating %s: session=%s tool=%s condition=%s origin=%s",
                   what, session_id or "-", operation.tool, condition, _authority_origin())


def _resolve_bindings(*, owner, session_id, tool_name, content, workspace, document_id,
                      document_version, document_digest, request_authority,
                      client_runtime_context) -> _Bindings:
    """Server-resolved proposal targets; shared by create and restart restore (must match)."""
    from src.tools.runtime.authority import ExactOperation
    from src.tools.runtime.resource_binding import NATIVE_FILESYSTEM_TOOLS, resolve_filesystem_operation
    from src.tools.runtime.resources import FilesystemRoot
    resource_operation = None
    backend_operation = None
    owned_operation = None
    process_operation = None
    error = ""
    error_kind = ""
    from src.tools.runtime.remote_resources import (
        BoundBackendOperation, mcp_resource_supersedes, resolve_backend,
    )
    from src.tools.runtime.owned_resources import needs_owned_binding, resolve_owned_operation
    from src.tools.runtime.resources import NativeBackendResource
    try:
        operation = ExactOperation.normalize(tool_name, content)
        backend = resolve_backend(operation.transport_tool, context=client_runtime_context, content=operation.input, owner=_normalized_owner(owner))
        if request_authority is not None and request_authority.inherited:
            sealed_backend = any(mcp_resource_supersedes(sealed, backend)
                                 for sealed in request_authority.backend_resources)
            native = NativeBackendResource(operation.transport_tool)
            if not sealed_backend and native in request_authority.backend_resources:
                # Sealed native pin wins, as at execution (bind_backend_for_operation)
                backend, sealed_backend = native, True
            if not request_authority.permits(operation) or not sealed_backend:
                _log_exceeds("authority", session_id, operation, request_authority, backend,
                             permitted=request_authority.permits(operation))
                raise ValueError("Child approval exceeds originating authority")
        backend_operation = BoundBackendOperation(backend,
            request_authority.request_id if request_authority is not None else "",
            _normalized_owner(owner), str(session_id or ""), operation.transport_tool, operation.input)
        from src.tools.runtime.process_resources import needs_process_binding, resolve_process_operation
        if request_authority is not None and needs_process_binding(operation, backend):
            process_operation = resolve_process_operation(request_authority, operation, backend)
        if isinstance(backend, NativeBackendResource) and needs_owned_binding(operation):
            resolved_owned = resolve_owned_operation(operation, owner=_normalized_owner(owner),
                thread_id=str(session_id or ""), request_id=backend_operation.request_id,
                document_id=document_id)
            if request_authority is not None and request_authority.inherited:
                if not all(any(scope.permits(r) for scope in request_authority.owned_scopes) for r in resolved_owned.resources):
                    _log_exceeds("record scope", session_id, operation, request_authority, backend,
                                 permitted=True)
                    raise ValueError("Child approval exceeds originating record scope")
            owned_operation = resolved_owned
            if owned_operation.document_id:
                document_id = owned_operation.document_id
                document_version = owned_operation.document_version
                document_digest = owned_operation.document_digest
    except (ValueError, TypeError, OSError, RuntimeError, AttributeError) as exc:
        error = str(exc)  # unresolved proposals never rebuilt at execution
        from src.tools.runtime.resources import identity_fields
        error_kind = identity_fields(exc).get("identity_kind", "")
    if tool_name in NATIVE_FILESYSTEM_TOOLS and backend_operation is not None and isinstance(backend_operation.resource, NativeBackendResource):
        try:
            roots = request_authority.resource_roots if request_authority is not None else ()
            if not roots and workspace and (request_authority is None or not request_authority.inherited):
                roots = (FilesystemRoot.seal(workspace, owner=_normalized_owner(owner)),)
            from src.tools.execution import _authority_home
            resource_operation = resolve_filesystem_operation(
                ExactOperation.normalize(tool_name, content), roots=roots, workspace=workspace or "",
                request_id=request_authority.request_id if request_authority is not None else "",
                home=_authority_home(request_authority) if request_authority is not None
                and request_authority.workspace == (workspace or "") else None)
        except (ValueError, TypeError, OSError, RuntimeError) as exc:
            # Unresolved proposal never rebuilt at claim.
            error = error or str(exc)
    return _Bindings(resource_operation, backend_operation, owned_operation, process_operation,
                     document_id, document_version, document_digest, error, error_kind)


def _approval_summary(tool_name: str, content: str) -> str:
    """Tool row's plain sentence (src/tools/describe.py)."""
    try:
        from src.tools.describe import plain_ask
        return plain_ask(tool_name, content)
    except Exception:
        return ""


def _plain_reason(reason, chat_marked: bool | None = None) -> str:
    """Hold reason in user words (approval_reviewer.plain_hold_reason)."""
    if not reason:
        return ""
    try:
        from src.trust.approvals.reviewer import plain_hold_reason
        return plain_hold_reason(reason, chat_marked=chat_marked)
    except Exception:
        return str(reason)


def _effect_words(effects) -> list[str]:
    """Effect ids in words (approval_reviewer._EFFECT_WORDS)."""
    try:
        from src.trust.approvals.reviewer import _EFFECT_WORDS
    except Exception:
        _EFFECT_WORDS = {}
    return [_EFFECT_WORDS.get(e, str(e).replace("_", " ")) for e in effects or ()]


def _sealed_target_tool(tool_name) -> bool:
    """Shell / python / job / native file tools: sealed target must resolve at proposal."""
    from src.tools.runtime.process_resources import JOB_TOOL, LAUNCH_TOOLS
    from src.tools.runtime.resource_binding import NATIVE_FILESYSTEM_TOOLS
    return str(tool_name or "") in LAUNCH_TOOLS | {JOB_TOOL} | NATIVE_FILESYSTEM_TOOLS


def _tell() -> str:
    from src.agent.subagents import current_helper
    return "Tell the user" if current_helper() is None else "Say so in your report"


def _no_workspace(tool: str) -> str:
    return (f"Not run: {tool} needs a workspace and this chat has none; no approval "
            f"was asked. {_tell()}; don't retry until a workspace is set.")


def _authority_refusal(authority, tool_name, content) -> str:
    """The authority's own refusal of a call no approval could admit ("" = none). Same words as execution's refusal
    (authority.denial_reason), so the reason is the real one."""
    from src.tools.runtime.authority import ExactOperation, admission_refusal
    try:
        return admission_refusal(authority, ExactOperation.normalize(tool_name, content))
    except (ValueError, TypeError):
        return ""


def _unrunnable(tool_name, content, workspace, authority, backend_operation, process_operation,
                resource_operation, binding_error="") -> str:
    """Body of PendingToolApproval.unrunnable_reason."""
    if authority is None:
        return ""
    from src.tools.runtime.authority import ExactOperation
    from src.tools.runtime.process_resources import LAUNCH_TOOLS, needs_process_binding
    from src.tools.runtime.resource_binding import NATIVE_FILESYSTEM_TOOLS
    from src.tools.runtime.resources import ExternalResource
    tool = tool_name or "tool"
    refusal = _authority_refusal(authority, tool_name, content)
    if refusal:
        return refusal
    if not _sealed_target_tool(tool):
        return ""
    detail = f" ({binding_error})" if binding_error else ""
    try:
        operation = ExactOperation.normalize(tool_name, content)
    except (ValueError, TypeError) as exc:
        return f"Not run: {tool} arguments are not valid ({exc}); no approval was asked."
    if backend_operation is None:
        return f"Not run: {tool} has no backend this chat can reach{detail}; no approval was asked."
    resource = backend_operation.resource
    if isinstance(resource, ExternalResource):
        return ""
    if needs_process_binding(operation, resource) and process_operation is None:
        if operation.tool in LAUNCH_TOOLS and not authority.launch_scopes:
            return _no_workspace(tool)
        return f"Not run: {tool} process or job could not be resolved{detail}; no approval was asked."
    if operation.tool in NATIVE_FILESYSTEM_TOOLS and resource_operation is None:
        if not authority.resource_roots and not workspace:
            return _no_workspace(tool)
        return f"Not run: {tool} file target could not be resolved{detail}; no approval was asked."
    return ""


def proposal_unrunnable_reason(*, owner, session_id, tool_name, content, workspace,
                               request_authority, client_runtime_context=None) -> str:
    """``unrunnable_reason()`` of call's would-be approval; nothing stored."""
    if request_authority is None:
        return ""
    refusal = _authority_refusal(request_authority, tool_name, content)
    if refusal or not _sealed_target_tool(tool_name):
        return refusal
    try:
        bindings = _resolve_bindings(
            owner=owner, session_id=session_id, tool_name=tool_name, content=content,
            workspace=workspace, document_id=None, document_version=None, document_digest=None,
            request_authority=request_authority, client_runtime_context=client_runtime_context)
    except Exception:
        return ""
    return _unrunnable(tool_name, content, workspace, request_authority, bindings.backend_operation,
                       bindings.process_operation, bindings.resource_operation, bindings.error)


@dataclass(frozen=True)
class PendingToolApproval:
    approval_id: str
    owner: str
    session_id: str
    origin_run_id: str
    tool_name: str
    content: str
    workspace: str
    document_id: str
    document_version: int | None
    document_digest: str
    external_untrusted_context_seen: bool
    effects: tuple[str, ...]
    result_integrity: str
    digest: str
    created_at: float
    expires_at: float
    # Server-only continuation state; digest-bound, never in browser payload.
    selected_tools: tuple[str, ...] = ()
    continuation_query: str = ""
    # Internal context only; never shown, never authorization.
    request_text: str = ""
    request_authority: RequestAuthority | None = None
    # Server-resolved at proposal; never from approval UI.
    resource_operation: BoundFilesystemOperation | None = None
    backend_operation: BoundBackendOperation | None = None
    owned_operation: BoundOwnedOperation | None = None
    process_operation: BoundProcessOperation | None = None
    binding_error: str = field(default="", compare=False, repr=False)
    # Its OwnedIdentityError kind; run-time refusal keeps it (authority_messages wording)
    binding_identity_kind: str = field(default="", compare=False, repr=False)
    timed: bool = field(default=False, compare=False)
    resume_origin: str = field(default="", compare=False)
    timer_shift: float = field(default=0.0, compare=False)
    # Reviewer denial breaker card (src/trust/approvals/denials.py): "allow" | "deny_only" | ""; the denied
    # calls it lists (signed record; "deny_only" refuses approval in consume)
    review_stop: str = field(default="", compare=False)
    review_stop_calls: tuple = field(default=(), compare=False)

    @property
    def deny_at(self) -> float:
        """Epoch the card denies itself; 0 = waits (live setting)."""
        if not self.timed:
            return 0.0
        from src.settings.store import approval_card_timeout_seconds
        seconds = approval_card_timeout_seconds()
        return self.created_at + self.timer_shift + seconds if seconds else 0.0

    def unrunnable_reason(self) -> str:
        """Why sealed call can never run after approval ("" if it can). Mirrors tool_execution sealed-identity checks."""
        return _unrunnable(self.tool_name, self.content, self.workspace, self.request_authority,
                           self.backend_operation, self.process_operation, self.resource_operation,
                           self.binding_error)

    def public_payload(self, *, reason: str | None = None,
                       chat_marked: bool | None = None) -> dict[str, Any]:
        payload = self._public_payload(reason=reason, chat_marked=chat_marked)
        deny_at = self.deny_at
        if deny_at:
            payload["deny_at"] = deny_at
        from src.trust.keyvault.store import approval_card_items, split_use
        mapping, rest = split_use(self.tool_name, self.content)
        if mapping is not None:
            card = approval_card_items(self.owner, self.tool_name, self.content) or {}
            payload["vault"] = card.get("items") or [
                {"env": env, "entry": entry, "hosts": []} for env, entry in sorted(mapping.items())]
            payload["vault_hosts"] = card.get("named_hosts") or []
            payload["action"] = {**payload["action"], "content": rest}
            payload["options"] = [o for o in payload["options"]
                                  if o.get("value") != CHAT_SESSION_APPROVAL_DECISION]
        if self.review_stop:
            allow = self.review_stop != REVIEW_STOP_DENY_ONLY
            payload["review_stop"] = {"allow": allow, "calls": [dict(c) for c in self.review_stop_calls]}
            payload["options"] = [
                {**o, "label": REVIEW_STOP_ALLOW_LABEL,
                 "description": "Run this exact call once; the agent then carries on."}
                if o.get("value") == TASK_APPROVAL_DECISION else
                {**o, "description": "Do not run it; the agent stops and reads your reason, if any."}
                for o in payload["options"]
                if o.get("value") == DENY_APPROVAL_DECISION or (allow and o.get("value") == TASK_APPROVAL_DECISION)]
            return payload
        from src.sandbox.outside_run import card_fields
        outside = card_fields(self.tool_name, self.content)
        if outside is not None:
            payload["run_scope"] = outside["run_scope"]
            payload["run_scope_words"] = outside["run_scope_words"]
            payload["run_scope_note"] = outside["run_scope_note"]
            payload["action"] = {**payload["action"], "content": outside["content"]}
            payload["summary"] = _approval_summary(self.tool_name, outside["content"])
            payload["options"] = [
                {"label": outside["run_label"], "value": TASK_APPROVAL_DECISION,
                 "description": f"Run this exact call once, {outside['run_scope_words']}."}
                if o.get("value") == TASK_APPROVAL_DECISION else o
                for o in payload["options"] if o.get("value") != CHAT_SESSION_APPROVAL_DECISION]
        return payload

    def _public_payload(self, *, reason: str | None = None,
                        chat_marked: bool | None = None) -> dict[str, Any]:
        return {
            "kind": "tool_approval",
            "approval_id": self.approval_id,
            # Binds history-derived session grants to this chat; forks don't inherit.
            "session_id": self.session_id,
            "question": "Allow this request to continue?",
            "description": _plain_reason(reason, chat_marked) or (
                "Untrusted context influenced this run, so continuing with "
                "otherwise-gated actions needs your explicit approval."
            ),
            "options": [
                {
                    "label": APPROVAL_ANSWER_LABELS[TASK_APPROVAL_DECISION],
                    "value": TASK_APPROVAL_DECISION,
                    "description": "Run it and finish this request. A typed yes picks this.",
                },
                {
                    "label": APPROVAL_ANSWER_LABELS[CHAT_SESSION_APPROVAL_DECISION],
                    "value": CHAT_SESSION_APPROVAL_DECISION,
                    "description": "Run it and stop asking at this check in this chat.",
                },
                {
                    "label": APPROVAL_ANSWER_LABELS[DENY_APPROVAL_DECISION],
                    "value": DENY_APPROVAL_DECISION,
                    "description": "Do not run it.",
                },
            ],
            "summary": _approval_summary(self.tool_name, self.content),
            "effect_words": _effect_words(self.effects),
            "action": {
                "tool": self.tool_name,
                "content": self.content,
                "digest": self.digest[:16],
                "effects": list(self.effects),
                "workspace": self.workspace or None,
                "document_id": self.document_id or None,
                "document_version": self.document_version,
            },
        }


@dataclass
class ExactToolApproval:
    """Consumed exact first action plus explicit continuation scope."""

    pending: PendingToolApproval
    scope: ToolApprovalScope = ToolApprovalScope.TASK
    allow_remaining_actions: bool = True
    mode_only: frozenset = frozenset()  # refused only by the chat's Ask / Plan: the approved call passes, the rest not
    _claimed: bool = field(default=False, init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    @property
    def grants_chat_session(self) -> bool:
        return self.scope is ToolApprovalScope.CHAT_SESSION

    def _matches_unlocked(
        self,
        *,
        owner: Any,
        session_id: Any,
        tool_name: Any,
        content: Any,
        workspace: Any,
    ) -> bool:
        if self._claimed:
            return False
        capabilities = capabilities_for_action(tool_name, content)
        effects = tuple(sorted(effect.value for effect in capabilities.effects))
        result_integrity = capabilities.result_integrity.value
        if (
            effects != self.pending.effects
            or result_integrity != self.pending.result_integrity
        ):
            return False
        expected = _binding_payload(
            owner=owner,
            session_id=session_id,
            origin_run_id=self.pending.origin_run_id,
            tool_name=tool_name,
            content=content,
            workspace=workspace,
            document_id=self.pending.document_id,
            document_version=self.pending.document_version,
            document_digest=self.pending.document_digest,
            external_untrusted_context_seen=(
                self.pending.external_untrusted_context_seen
            ),
            selected_tools=self.pending.selected_tools,
            continuation_query=self.pending.continuation_query,
            effects=effects,
            result_integrity=result_integrity,
            request_authority=self.pending.request_authority,
            resource_operation=self.pending.resource_operation,
            backend_operation=self.pending.backend_operation,
            owned_operation=self.pending.owned_operation,
            process_operation=self.pending.process_operation,
        )
        return _canonical_digest(expected) == self.pending.digest

    def matches(
        self,
        *,
        owner: Any,
        session_id: Any,
        tool_name: Any,
        content: Any,
        workspace: Any,
    ) -> bool:
        with self._lock:
            return self._matches_unlocked(
                owner=owner,
                session_id=session_id,
                tool_name=tool_name,
                content=content,
                workspace=workspace,
            )

    def claim(
        self,
        *,
        owner: Any,
        session_id: Any,
        tool_name: Any,
        content: Any,
        workspace: Any,
    ) -> bool:
        with self._lock:
            if not self._matches_unlocked(
                owner=owner,
                session_id=session_id,
                tool_name=tool_name,
                content=content,
                workspace=workspace,
            ):
                return False
            self._claimed = True
            return True


# ── durable chat approvals ────────────────────────────────────────────────
# HMAC-sealed DB rows; restore must match sealed snapshot, else refused.

_DURABLE_RECORD_VERSION = 1
_DURABLE_KEY_CONTEXT = b"odysseus/durable-chat-tool-approval/v1"  # Legacy Odysseus name; crypto context, change breaks stored data
_PER_PROCESS_SNAPSHOT_KEYS = frozenset({"input_digest", "execution_input_digest", "generation", "ceiling_digest"})
_BOUND_OPERATION_FIELDS = ("resource_operation", "backend_operation", "owned_operation",
                           "process_operation")
APPROVAL_RESTORE_REFUSED = (
    "This approval was made before the server restarted and its action can't be "
    "restored safely ({reason}). Deny it and ask again."
)


class _RestoreRefused(Exception):
    pass


def _durable_key() -> bytes | None:
    from src.trust.approvals.scopes import _grant_key
    base = _grant_key()
    if not base:
        return None
    return hmac.new(base, _DURABLE_KEY_CONTEXT, hashlib.sha256).digest()


def _record_mac(key: bytes, record_json: str) -> str:
    return hmac.new(key, record_json.encode("utf-8"), hashlib.sha256).hexdigest()


def _stable_snapshot(value: Any) -> Any:
    """Resource snapshot without per-process parts."""
    if isinstance(value, dict):
        drop = set(_PER_PROCESS_SNAPSHOT_KEYS)
        if (value.get("kind") == "external" and value.get("namespace") in {"mcp", "integration"}
                and value.get("fingerprint")):
            drop.add("incarnation")
        return {k: _stable_snapshot(v) for k, v in value.items() if k not in drop}
    if isinstance(value, (list, tuple)):
        return [_stable_snapshot(v) for v in value]
    return value


def _restore_authority(snapshot: Any) -> RequestAuthority | None:
    if snapshot is None:
        return None
    from dataclasses import replace
    authority = RequestAuthority.from_dict(snapshot)
    if authority.to_dict() != snapshot:
        raise _RestoreRefused("its permissions did not restore exactly")
    from src.tools.runtime.remote_resources import refresh_automation_backends
    refreshed = []
    for resource in authority.backend_resources:
        current = resource
        try:
            # No tools: re-attach only, never add backend.
            fresh = refresh_automation_backends((resource,), (), owner=authority.owner)
            if fresh and getattr(resource, "fingerprint", ""):
                current = fresh[0]
        except Exception:
            current = resource
        refreshed.append(current)
    return replace(authority, backend_resources=tuple(dict.fromkeys(refreshed)))


def _restore_pending(pending: PendingToolApproval, record: dict) -> PendingToolApproval:
    """Rebuild restored approval's sealed state; raise _RestoreRefused."""
    payload = record["payload"]
    process = payload.get("process_operation") or {}
    if process.get("jobs") or process.get("processes"):
        raise _RestoreRefused("the process it acts on ended with the restart")
    backend = (payload.get("backend_operation") or {}).get("resource") or {}
    if backend.get("kind") == "external" and not (
            backend.get("namespace") in {"mcp", "integration"} and backend.get("fingerprint")):
        raise _RestoreRefused("its external bridge connection ended with the restart")
    try:
        authority = _restore_authority(payload.get("request_authority"))
    except _RestoreRefused:
        raise
    except Exception as exc:
        raise _RestoreRefused("its permissions did not restore") from exc
    capabilities = capabilities_for_action(payload["tool_name"], payload["content"])
    effects = tuple(sorted(effect.value for effect in capabilities.effects))
    result_integrity = capabilities.result_integrity.value
    if list(effects) != payload["effects"] or result_integrity != payload["result_integrity"]:
        raise _RestoreRefused("the tool's effects changed")
    bindings = _resolve_bindings(
        owner=payload["owner"], session_id=payload["session_id"], tool_name=payload["tool_name"],
        content=payload["content"], workspace=payload["workspace"] or None,
        document_id=payload["document_id"] or None, document_version=payload["document_version"],
        document_digest=payload["document_digest"] or None, request_authority=authority,
        client_runtime_context=None)
    fresh = _binding_payload(
        owner=payload["owner"], session_id=payload["session_id"], origin_run_id=payload["origin_run_id"],
        tool_name=payload["tool_name"], content=payload["content"], workspace=payload["workspace"],
        document_id=bindings.document_id, document_version=bindings.document_version,
        document_digest=bindings.document_digest,
        external_untrusted_context_seen=payload["external_untrusted_context_seen"],
        selected_tools=payload["selected_tools"], continuation_query=payload["continuation_query"],
        effects=effects, result_integrity=result_integrity, request_authority=authority,
        resource_operation=bindings.resource_operation, backend_operation=bindings.backend_operation,
        owned_operation=bindings.owned_operation, process_operation=bindings.process_operation)
    if set(fresh) != set(payload):
        raise _RestoreRefused("its record has an unknown shape")
    for name, sealed in payload.items():
        current = fresh[name]
        if name in _BOUND_OPERATION_FIELDS or name == "request_authority":
            same = _stable_snapshot(sealed) == _stable_snapshot(current)
        else:
            same = sealed == current
        if not same:
            label = name.replace("_", " ").replace(" operation", "")
            raise _RestoreRefused(f"its {label} changed since it was proposed")
    return PendingToolApproval(
        approval_id=pending.approval_id, owner=fresh["owner"], session_id=fresh["session_id"],
        origin_run_id=fresh["origin_run_id"], tool_name=fresh["tool_name"], content=fresh["content"],
        workspace=fresh["workspace"], document_id=fresh["document_id"],
        document_version=fresh["document_version"], document_digest=fresh["document_digest"],
        external_untrusted_context_seen=fresh["external_untrusted_context_seen"],
        effects=effects, result_integrity=result_integrity, digest=_canonical_digest(fresh),
        created_at=pending.created_at, expires_at=pending.expires_at,
        selected_tools=tuple(fresh["selected_tools"]), continuation_query=fresh["continuation_query"],
        request_text=str(record.get("request_text") or ""), request_authority=authority,
        resource_operation=bindings.resource_operation, backend_operation=bindings.backend_operation,
        owned_operation=bindings.owned_operation, process_operation=bindings.process_operation,
        binding_error=bindings.error, binding_identity_kind=bindings.error_kind,
        timed=pending.timed, resume_origin=pending.resume_origin, timer_shift=pending.timer_shift,
        review_stop=pending.review_stop, review_stop_calls=pending.review_stop_calls)


def _display_pending(record: dict, *, expires_at: float) -> PendingToolApproval:
    """Display copy of verified stored record; no authority or targets."""
    payload = record["payload"]
    return PendingToolApproval(
        approval_id=record["approval_id"], owner=payload["owner"], session_id=payload["session_id"],
        origin_run_id=payload["origin_run_id"], tool_name=payload["tool_name"], content=payload["content"],
        workspace=payload["workspace"], document_id=payload["document_id"],
        document_version=payload["document_version"], document_digest=payload["document_digest"],
        external_untrusted_context_seen=bool(payload["external_untrusted_context_seen"]),
        effects=tuple(payload["effects"]), result_integrity=str(payload["result_integrity"]),
        digest=_canonical_digest(payload), created_at=float(record["created_at"]), expires_at=expires_at,
        selected_tools=tuple(payload["selected_tools"]), continuation_query=payload["continuation_query"],
        request_text=str(record.get("request_text") or ""), timed=bool(record.get("timed")),
        resume_origin=str(record.get("resume_origin") or ""),
        timer_shift=max(0.0, float(record.get("timer_shift") or 0.0)),
        review_stop=str(record.get("review_stop") or ""),
        review_stop_calls=tuple(c for c in record.get("review_stop_calls") or () if isinstance(c, dict)))


def _helper_scope_creating() -> str:
    """Helper whose run creates card ('' = chat)."""
    try:
        from src.agent.subagents import creating_scope
        return creating_scope()
    except Exception:
        return ""


def _helper_scope_of(approval_id: str) -> str:
    try:
        from src.agent.subagents import approval_scope
        return approval_scope(approval_id)
    except Exception:
        return ""


def _note_helper_approval(approval_id: str, helper_id: str) -> None:
    try:
        from src.agent.subagents import note_approval
        note_approval(approval_id, helper_id)
    except Exception:
        pass


class ToolApprovalStore:
    """Thread-safe pending approval registry, destructive consumption."""

    def __init__(
        self,
        *,
        ttl_seconds: int | None = DEFAULT_APPROVAL_TTL_SECONDS,
        max_pending: int = DEFAULT_MAX_PENDING_APPROVALS,
        durable: bool = False,
    ):
        # ``None`` = ``pending_expiry_days`` setting (0 = never).
        self._ttl_seconds = None if ttl_seconds is None else max(1, int(ttl_seconds))
        self._max_pending = max(1, int(max_pending))
        self._pending: dict[str, PendingToolApproval] = {}
        self._lock = threading.RLock()
        self._durable = bool(durable)
        self._hydrated = not self._durable
        self._persisted: set[str] = set()
        self._restored: dict[str, dict] = {}
        self._refusals: dict[str, tuple[str, str, str]] = {}

    def _ttl(self) -> float:
        if self._ttl_seconds is not None:
            return self._ttl_seconds
        from src.settings.store import pending_expiry_seconds
        return pending_expiry_seconds() or float("inf")

    def _expired(self, pending: PendingToolApproval, now: float) -> bool:
        if self._ttl_seconds is None:
            return pending.created_at + self._ttl() <= now
        return pending.expires_at <= now

    # ── durable rows ──────────────────────────────────────────────────────────
    def _db(self):
        """Real ORM session with table present, or None."""
        try:
            import core.database as database
            from sqlalchemy.orm import Session as OrmSession
            db = database.SessionLocal()
            if not isinstance(db, OrmSession):
                close = getattr(db, "close", None)
                if callable(close):
                    close()
                return None
            database.PendingToolApprovalRow.__table__.create(bind=db.get_bind(), checkfirst=True)
            return db
        except Exception as exc:
            logger.warning("Durable tool approvals unavailable: %s", exc)
            return None

    def _delete_rows(self, *, ids=None, owner=None, session_id=None) -> None:
        if not self._durable:
            return
        db = self._db()
        if db is None:
            return
        try:
            from core.database import PendingToolApprovalRow as Row
            query = db.query(Row)
            if ids is not None:
                ids = [i for i in ids if i]
                if not ids:
                    return
                query = query.filter(Row.approval_id.in_(ids))
            if owner is not None:
                query = query.filter(Row.owner == owner)
            if session_id is not None:
                query = query.filter(Row.session_id == session_id)
            if ids is None and owner is None and session_id is None:
                return
            query.delete(synchronize_session=False)
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Could not delete stored tool approvals: %s", exc)
        finally:
            db.close()

    def _persist(self, pending: PendingToolApproval, payload: dict, review: Any) -> None:
        """Store chat approval (supersedes chat's older rows)."""
        if not self._durable or not pending.session_id:
            return
        key = _durable_key()
        if key is None:
            logger.warning("Tool approval key unavailable; approval %s is kept in memory only",
                           pending.approval_id[:8])
            return
        db = self._db()
        if db is None:
            return
        try:
            record = {"v": _DURABLE_RECORD_VERSION, "approval_id": pending.approval_id,
                      "created_at": pending.created_at, "payload": payload,
                      "request_text": pending.request_text,
                      "timed": pending.timed, "resume_origin": pending.resume_origin,
                      "timer_shift": pending.timer_shift,
                      "review_stop": pending.review_stop,
                      "review_stop_calls": list(pending.review_stop_calls),
                      "review": review if isinstance(review, (dict, list, str)) else None}
            record_json = json.dumps(record, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, default=str)
            from core.database import PendingToolApprovalRow as Row
            (db.query(Row).filter(Row.owner == pending.owner, Row.session_id == pending.session_id,
                                  ~Row.approval_id.in_(list(self._pending)))
             .delete(synchronize_session=False))
            db.add(Row(approval_id=pending.approval_id, owner=pending.owner, session_id=pending.session_id,
                       tool_name=pending.tool_name, record_json=record_json,
                       mac=_record_mac(key, record_json), status="pending", created_at=pending.created_at))
            db.commit()
            self._persisted.add(pending.approval_id)
        except Exception as exc:
            db.rollback()
            logger.warning("Could not store tool approval %s (kept in memory only): %s",
                           pending.approval_id[:8], exc)
        finally:
            db.close()

    def _claim_row(self, approval_id: str) -> bool | None:
        """Atomically take stored row: True = claimed, False = gone, None = DB error.
        Consumed tombstone kept: id never claimable twice.
        """
        db = self._db()
        if db is None:
            return None
        try:
            from core.database import PendingToolApprovalRow as Row
            count = (db.query(Row).filter(Row.approval_id == approval_id, Row.status == "pending")
                     .update({Row.status: "consumed", Row.record_json: "", Row.mac: ""},
                             synchronize_session=False))
            db.commit()
            return count == 1
        except Exception as exc:
            db.rollback()
            logger.warning("Could not claim stored tool approval %s: %s", approval_id[:8], exc)
            return None
        finally:
            db.close()

    def _verified_record(self, row, key: bytes) -> dict | None:
        if not hmac.compare_digest(str(row.mac or ""), _record_mac(key, str(row.record_json or ""))):
            return None
        try:
            record = json.loads(row.record_json)
            payload = record["payload"]
            if (record.get("v") != _DURABLE_RECORD_VERSION
                    or record.get("approval_id") != row.approval_id
                    or payload.get("owner") != row.owner or payload.get("session_id") != row.session_id
                    or not row.session_id or float(record["created_at"]) != float(row.created_at)
                    or not isinstance(payload.get("tool_name"), str)
                    or not isinstance(payload.get("content"), str)):
                return None
            return record
        except (TypeError, ValueError, KeyError, AttributeError):
            return None

    def _hydrate_locked(self) -> None:
        """First use after restart: load stored chat approvals whose HMAC verifies."""
        if self._hydrated:
            return
        self._hydrated = True
        key = _durable_key()
        if key is None:
            logger.warning("Tool approval key unavailable; stored approvals are not loaded")
            return
        db = self._db()
        if db is None:
            return
        try:
            from core.database import PendingToolApprovalRow as Row
            rejected = 0
            for row in db.query(Row).filter(Row.status == "pending").all():
                if row.approval_id in self._pending:
                    continue
                record = self._verified_record(row, key)
                if record is None:
                    row.status = "rejected"
                    rejected += 1
                    continue
                try:
                    created = float(record["created_at"])
                    expires = created + (self._ttl_seconds if self._ttl_seconds is not None else self._ttl())
                    pending = _display_pending(record, expires_at=expires)
                except (TypeError, ValueError, KeyError):
                    row.status = "rejected"
                    rejected += 1
                    continue
                self._pending[pending.approval_id] = pending
                self._restored[pending.approval_id] = record
                self._persisted.add(pending.approval_id)
            if rejected:
                logger.warning("Refused %d stored tool approval(s) that failed the integrity check", rejected)
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Could not load stored tool approvals: %s", exc)
        finally:
            db.close()

    def _forget_locked(self, approval_id: str) -> None:
        self._pending.pop(approval_id, None)
        self._restored.pop(approval_id, None)
        self._persisted.discard(approval_id)
        self._refusals.pop(approval_id, None)

    # ── public API ────────────────────────────────────────────────────────────
    def pending_for(self, owner: Any) -> list[PendingToolApproval]:
        """owner's unanswered chat-session cards, oldest first."""
        normalized_owner = _normalized_owner(owner)
        with self._lock:
            self._hydrate_locked()
            self._purge_expired_locked(time.time())
            items = [p for p in self._pending.values()
                     if p.owner == normalized_owner and p.session_id]
        return sorted(items, key=lambda p: p.created_at)

    def _purge_expired_locked(self, now: float) -> None:
        expired = [
            approval_id
            for approval_id, pending in self._pending.items()
            if self._expired(pending, now)
        ]
        stored = [approval_id for approval_id in expired if approval_id in self._persisted]
        for approval_id in expired:
            self._forget_locked(approval_id)
        if stored:
            self._delete_rows(ids=stored)
        if expired:
            try:
                from src.trust.approvals import decision_log as _adl
                for approval_id in expired:
                    _adl.record_human(None, "timeout", approval_id=approval_id, scan=False)
            except Exception:
                pass

    def create(
        self,
        *,
        owner: Any,
        session_id: Any,
        origin_run_id: Any,
        tool_name: Any,
        content: Any,
        workspace: Any,
        document_id: Any = None,
        document_version: Any = None,
        document_digest: Any = None,
        selected_tools: Any = None,
        continuation_query: Any = None,
        external_untrusted_context_seen: bool,
        capabilities: ToolCapabilities,
        request_text: Any = "",
        request_authority: RequestAuthority | None = None,
        client_runtime_context: dict | None = None,
        review: Any = None,
        refuse_unrunnable: bool = False,
        timed: bool = False,
        resume_origin: str = "",
        review_stop: str = "",
        review_stop_calls: Any = (),
    ) -> PendingToolApproval:
        if request_authority is not None and not isinstance(request_authority, RequestAuthority):
            raise TypeError("Approval authority must be server-owned RequestAuthority")
        now = time.time()
        bindings = _resolve_bindings(
            owner=owner, session_id=session_id, tool_name=tool_name, content=content,
            workspace=workspace, document_id=document_id, document_version=document_version,
            document_digest=document_digest, request_authority=request_authority,
            client_runtime_context=client_runtime_context)
        resource_operation = bindings.resource_operation
        backend_operation = bindings.backend_operation
        owned_operation = bindings.owned_operation
        process_operation = bindings.process_operation
        document_id = bindings.document_id
        document_version = bindings.document_version
        document_digest = bindings.document_digest
        effects = tuple(sorted(effect.value for effect in capabilities.effects))
        result_integrity = capabilities.result_integrity.value
        payload = _binding_payload(
            owner=owner,
            session_id=session_id,
            origin_run_id=origin_run_id,
            tool_name=tool_name,
            content=content,
            workspace=workspace,
            document_id=document_id,
            document_version=document_version,
            document_digest=document_digest,
            external_untrusted_context_seen=external_untrusted_context_seen,
            selected_tools=selected_tools,
            continuation_query=continuation_query,
            effects=effects,
            result_integrity=result_integrity,
            request_authority=request_authority,
            resource_operation=resource_operation,
            backend_operation=backend_operation,
            owned_operation=owned_operation,
            process_operation=process_operation,
        )
        pending = PendingToolApproval(
            approval_id=secrets.token_urlsafe(32),
            owner=payload["owner"],
            session_id=payload["session_id"],
            origin_run_id=payload["origin_run_id"],
            tool_name=payload["tool_name"],
            content=payload["content"],
            workspace=payload["workspace"],
            document_id=payload["document_id"],
            document_version=payload["document_version"],
            document_digest=payload["document_digest"],
            external_untrusted_context_seen=payload[
                "external_untrusted_context_seen"
            ],
            effects=effects,
            result_integrity=result_integrity,
            digest=_canonical_digest(payload),
            created_at=now,
            expires_at=now + self._ttl(),
            selected_tools=tuple(payload["selected_tools"]),
            continuation_query=payload["continuation_query"],
            request_text=str(request_text or ""),
            request_authority=request_authority,
            resource_operation=resource_operation,
            backend_operation=backend_operation,
            owned_operation=owned_operation,
            process_operation=process_operation,
            binding_error=bindings.error,
            binding_identity_kind=bindings.error_kind,
            timed=bool(timed),
            resume_origin=str(resume_origin or "")[:40],
            review_stop=str(review_stop or ""),
            review_stop_calls=tuple(dict(c) for c in review_stop_calls or () if isinstance(c, dict)),
        )
        if refuse_unrunnable and pending.unrunnable_reason():
            # never-runnable call not stored.
            return pending
        with self._lock:
            self._hydrate_locked()
            self._purge_expired_locked(now)
            _scope = _helper_scope_creating()
            if _scope:
                _note_helper_approval(pending.approval_id, _scope)
            superseded = [
                approval_id
                for approval_id, existing in self._pending.items()
                if (
                    existing.owner == pending.owner
                    and existing.session_id == pending.session_id
                    and (
                        bool(pending.session_id)
                        or existing.origin_run_id == pending.origin_run_id
                    )
                    and _helper_scope_of(approval_id) == _scope
                )
            ]
            for approval_id in superseded:
                self._forget_locked(approval_id)
            evicted = []
            while len(self._pending) >= self._max_pending:
                oldest_id = min(
                    self._pending,
                    key=lambda approval_id: self._pending[approval_id].created_at,
                )
                if oldest_id in self._persisted:
                    evicted.append(oldest_id)
                self._forget_locked(oldest_id)
            if evicted:
                self._delete_rows(ids=evicted)
            self._pending[pending.approval_id] = pending
            self._persist(pending, payload, review)
        return pending

    def consume(
        self,
        approval_id: Any,
        *,
        decision: Any,
        owner: Any,
        session_id: Any,
        allow_continuation: bool = True,
        record_decision: bool = True,
    ) -> ExactToolApproval | None:
        """Consume pending approval.
        ``allow_continuation=False`` without resumable chat: one-use grant.
        """
        now = time.time()
        approval_key = str(approval_id or "")
        normalized_decision = str(decision or "").strip().lower()
        scope = scope_for_decision(normalized_decision)
        with self._lock:
            self._hydrate_locked()
            self._purge_expired_locked(now)
            pending = self._pending.get(approval_key)
            if pending is None:
                return None
            if (
                pending.owner != _normalized_owner(owner)
                or pending.session_id != str(session_id or "")
            ):
                # Auth before destructive consume: leaked id can't kill another owner's action.
                return None
            if scope is not None and pending.review_stop == REVIEW_STOP_DENY_ONLY:
                self._refusals[approval_key] = (pending.owner, pending.session_id, REVIEW_STOP_NO_ALLOW)
                return None
            record = self._restored.get(approval_key)
        sealed = pending
        if record is not None and scope is not None:
            # Restored approval gets authority and targets back, or refused.
            try:
                sealed = _restore_pending(pending, record)
            except Exception as exc:
                reason = str(exc) if isinstance(exc, _RestoreRefused) else "it did not load"
                logger.warning("Restored tool approval %s refused: %s", approval_key[:8], reason)
                with self._lock:
                    self._refusals[approval_key] = (
                        pending.owner, pending.session_id, APPROVAL_RESTORE_REFUSED.format(reason=reason))
                return None
        with self._lock:
            if self._pending.get(approval_key) is not pending:
                return None
            if approval_key in self._persisted:
                claimed = self._claim_row(approval_key)
                if claimed is None:
                    return None
                if not claimed:
                    self._forget_locked(approval_key)
                    return None
            self._forget_locked(approval_key)
        if record_decision and not private_chats.has(pending.session_id):
            try:
                from src.trust.approvals.reviewer import record_user_decision
                record_user_decision(pending.tool_name, pending.content, normalized_decision,
                                     approval_id=pending.approval_id, owner=pending.owner,
                                     held_at=pending.created_at)
            except Exception:
                pass
        if normalized_decision == "deny":
            try:
                from src.trust.keyvault.store import record_denied
                record_denied(owner=pending.owner, tool=pending.tool_name, content=pending.content,
                              session_id=pending.session_id)
            except Exception as exc:
                logger.warning("Vault: denial not recorded (%s)", type(exc).__name__)
        if scope is None:
            return None
        if not allow_continuation:
            return ExactToolApproval(
                sealed,
                scope=ToolApprovalScope.SINGLE_ACTION,
                allow_remaining_actions=False,
            )
        from src.sandbox.outside_run import split_run_scope
        if split_run_scope(sealed.tool_name, sealed.content)[0] is not None:
            return ExactToolApproval(
                sealed,
                scope=ToolApprovalScope.TASK,
                allow_remaining_actions=False,
            )
        return ExactToolApproval(
            sealed,
            scope=scope,
            allow_remaining_actions=True,
        )

    def take_timed_out(self, now: float | None = None,
                       skip: Callable[[str], bool] | None = None) -> list[PendingToolApproval]:
        """Claim cards past ``deny_at`` (denied, logged "timeout"); oldest first. ``skip(session_id)`` True: card stays
        (archived chat: its timer waits for restore)."""
        now = time.time() if now is None else now
        taken: list[PendingToolApproval] = []
        with self._lock:
            if not self._hydrated and not self._stored_due(now):
                return taken
            self._hydrate_locked()
            self._purge_expired_locked(now)
            due = sorted((p for p in self._pending.values() if p.deny_at and p.deny_at <= now),
                         key=lambda p: p.created_at)
            if skip is not None and due:
                due = [p for p in due if not skip(str(p.session_id or ""))]
            for pending in due:
                if pending.approval_id in self._persisted:
                    claimed = self._claim_row(pending.approval_id)
                    if claimed is None:
                        continue
                    if not claimed:
                        self._forget_locked(pending.approval_id)
                        continue
                self._forget_locked(pending.approval_id)
                taken.append(pending)
        if taken:
            try:
                from src.trust.approvals import decision_log as _adl
                for pending in taken:
                    _adl.record_human(None, "timeout", approval_id=pending.approval_id, scan=False)
            except Exception:
                pass
        return taken

    def shift_timers(self, session_id: str, seconds: float) -> int:
        """Restore: the chat's timed cards skip ``seconds`` (archived time never counts)."""
        seconds = float(seconds or 0)
        if not session_id or seconds <= 0:
            return 0
        shifted = 0
        with self._lock:
            self._hydrate_locked()
            for approval_id, pending in list(self._pending.items()):
                if pending.timed and str(pending.session_id or "") == str(session_id):
                    self._pending[approval_id] = replace(pending, timer_shift=pending.timer_shift + seconds)
                    shifted += 1
                    if approval_id in self._persisted:
                        self._store_shift(approval_id, pending.timer_shift + seconds)
        return shifted

    def _store_shift(self, approval_id: str, shift: float) -> None:
        """re-sign the stored record with the new timer shift (survives restart)."""
        key = _durable_key()
        db = self._db() if key is not None else None
        if db is None:
            return
        try:
            from core.database import PendingToolApprovalRow as Row
            row = db.query(Row).filter(Row.approval_id == approval_id, Row.status == "pending").first()
            record = self._verified_record(row, key) if row is not None else None
            if record is None:
                return
            record["timer_shift"] = float(shift)
            record_json = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
            row.record_json, row.mac = record_json, _record_mac(key, record_json)
            if approval_id in self._restored:
                self._restored[approval_id] = record
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Could not store timer shift of tool approval %s: %s", approval_id[:8], exc)
        finally:
            db.close()

    def _stored_due(self, now: float) -> bool:
        """A stored pending card is old enough to have timed out."""
        from src.settings.store import approval_card_timeout_seconds
        seconds = approval_card_timeout_seconds()
        db = self._db() if seconds else None
        if db is None:
            return False
        try:
            from core.database import PendingToolApprovalRow as Row
            return db.query(Row.approval_id).filter(Row.status == "pending",
                                                    Row.created_at <= now - seconds).first() is not None
        except Exception:
            return False
        finally:
            db.close()

    def refusal_for(self, approval_id: Any, *, owner: Any, session_id: Any) -> str | None:
        """Why consume() refused restored approval (owner's chat only), or None."""
        with self._lock:
            entry = self._refusals.get(str(approval_id or ""))
        if entry and entry[:2] == (_normalized_owner(owner), str(session_id or "")):
            return entry[2]
        return None

    def peek(self, approval_id: Any) -> PendingToolApproval | None:
        now = time.time()
        with self._lock:
            self._hydrate_locked()
            self._purge_expired_locked(now)
            return self._pending.get(str(approval_id or ""))

    def discard(self, approval_ids, *, owner: Any) -> int:
        """Drop ``owner``'s specific pending actions (no card)."""
        normalized_owner = _normalized_owner(owner)
        dropped = 0
        stored = []
        with self._lock:
            self._hydrate_locked()
            for approval_id in approval_ids or ():
                key = str(approval_id or "")
                pending = self._pending.get(key)
                if pending is not None and pending.owner == normalized_owner:
                    if key in self._persisted:
                        stored.append(key)
                    self._forget_locked(key)
                    dropped += 1
            if stored:
                self._delete_rows(ids=stored)
        return dropped

    def retire_for_session(self, *, owner: Any, session_id: Any) -> bool:
        """Discard pending actions superseded by user turn.
        Returns whether any carried external provenance.
        """
        now = time.time()
        normalized_owner = _normalized_owner(owner)
        normalized_session = str(session_id or "")
        if not normalized_session:
            return False
        with self._lock:
            self._hydrate_locked()
            self._purge_expired_locked(now)
            retired_ids = [
                approval_id
                for approval_id, pending in self._pending.items()
                if (
                    pending.owner == normalized_owner
                    and pending.session_id == normalized_session
                    and not _helper_scope_of(approval_id)
                )
            ]
            carried_taint = any(
                self._pending[approval_id].external_untrusted_context_seen
                for approval_id in retired_ids
            )
            stored = [approval_id for approval_id in retired_ids if approval_id in self._persisted]
            for approval_id in retired_ids:
                self._forget_locked(approval_id)
            if stored:
                self._delete_rows(ids=stored)
        return carried_taint

    def drop_session(self, session_id: Any) -> int:
        """Deleted chat drops its pending approvals (memory and DB). Caller checked owner."""
        normalized_session = str(session_id or "")
        if not normalized_session:
            return 0
        with self._lock:
            self._hydrate_locked()
            ids = [approval_id for approval_id, pending in self._pending.items()
                   if pending.session_id == normalized_session]
            for approval_id in ids:
                self._forget_locked(approval_id)
            self._delete_rows(session_id=normalized_session)
        return len(ids)


tool_approval_store = ToolApprovalStore(ttl_seconds=None, durable=True)
