"""Adapters: admitted bindings -> effect records. Never admits or broadens."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import hashlib
import io
import json
import logging
import os
import stat
from typing import Any

from src.tools.runtime.effects import (
    CleanupState, Coverage, EffectClaim, ExecutionOutcome, Impact, ObservationMechanism, OperationRef,
    Postcondition, Predicate, ProducerFacts, ResourceKind, ResourceRef, producer_facts, resource_ref,
)
from core.jsonutil import loads_or
from core.tool_outcome import succeeded


_FILESYSTEM_READS = frozenset({"read_file", "ls", "glob", "grep"})
_JOB_READS = frozenset({"list", "ls", "jobs", "output", "get", "read", "tail", "status", "show"})
_OWNED_READS = frozenset({"list_sessions", "search_chats", "read_chat"})
_JOB_SETTLED = {"done", "failed"}
_PRE_STATE_LIMIT = 10 * 1024 * 1024
logger = logging.getLogger(__name__)


@dataclass
class DispatchCapture:
    """Admitted bindings live at backend invocation."""

    filesystem: Any = None
    owned: Any = None
    process: Any = None
    backend: Any = None
    claim: EffectClaim | None = None
    read_only: bool = False
    paths: tuple[str, ...] = field(default_factory=tuple)


def capture_dispatch() -> DispatchCapture:
    from src.tools.runtime.owned_resources import active_owned_operation
    from src.tools.runtime.process_resources import active_process_operation
    from src.tools.runtime.remote_resources import active_backend_operation
    from src.tools.runtime.resource_binding import active_resource_operation
    return DispatchCapture(active_resource_operation(), active_owned_operation(), active_process_operation(),
                           active_backend_operation())


def _exact_operation(capture: DispatchCapture):
    for bound in (capture.filesystem, capture.owned, capture.process):
        if bound is not None:
            return bound.operation, getattr(bound, "execution_input", None), getattr(bound, "request_id", "")
    return None, None, ""


def _operation(capture: DispatchCapture, action: Any) -> OperationRef:
    operation, execution_input, request_id = _exact_operation(capture)
    if operation is not None:
        return OperationRef.from_exact(operation, execution_input, request_id)
    backend = capture.backend
    digest = hashlib.sha256(str(action.arguments).encode("utf-8", errors="replace")).hexdigest()
    return OperationRef(str(action.tool) or "unknown", "", digest,
                        getattr(backend, "request_id", "") if backend is not None else "")


def _write_file_digest(execution_input: str, path: str) -> str:
    """Exact bytes WriteFileTool commits for this input, or ''."""
    from src.tools.impl.filesystem_tools import _unwrap_fenced_source_body
    try:
        args = json.loads(execution_input)
    except (TypeError, ValueError):
        return ""
    body = args.get("content") if isinstance(args, dict) else None
    if not isinstance(body, str) or os.linesep != "\n":
        return ""
    return hashlib.sha256(_unwrap_fenced_source_body(body, path).encode("utf-8")).hexdigest()


def _pre_state_text(resource: Any, *, newline: str | None) -> str | None:
    """Bound file decoded as producer decodes it, or None (never truncated)."""
    data = _read_whole(resource, _PRE_STATE_LIMIT).data
    if data is None or len(data) > _PRE_STATE_LIMIT:
        return None
    try:
        return io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", newline=newline).read()
    except (UnicodeDecodeError, ValueError):
        return None


def _edit_file_digest(execution_input: str, resource: Any) -> str:
    """SHA-256 of bytes edit_file writes for this input, or ''."""
    from src.tools.impl.filesystem_tools import _edit_file_text
    try:
        args = json.loads(execution_input)
    except (TypeError, ValueError):
        return ""
    if not isinstance(args, dict):
        return ""
    old, new, replace_all = args.get("old_string"), args.get("new_string"), args.get("replace_all", False)
    if not isinstance(old, str) or not old or not isinstance(new, str) or type(replace_all) is not bool or old == new:
        return ""
    original = _pre_state_text(resource, newline="")
    if original is None:
        return ""
    updated, _ = _edit_file_text(original, old, new, replace_all)
    return "" if updated is None else hashlib.sha256(updated.encode("utf-8")).hexdigest()


def _patch_update_digest(op: dict, resource: Any) -> str:
    """SHA-256 of bytes apply_patch writes for one update, or ''."""
    from src.tools.impl.filesystem_tools import _apply_patch_hunks
    original = _pre_state_text(resource, newline=None)
    if original is None:
        return ""
    try:
        updated = _apply_patch_hunks(original, op["hunks"], op["path"])
    except ValueError:
        return ""
    return hashlib.sha256(updated.encode("utf-8")).hexdigest()


def _filesystem_scope(bound: Any) -> tuple[tuple[ResourceRef, ...], tuple[Postcondition, ...]]:
    """Bindings and requested post-state per mutation target.

    Any target underivable -> no postcondition, UNVERIFIED.
    """
    from src.tools.impl.filesystem_tools import _parse_agent_patch
    tool = bound.operation.tool
    refs = tuple(resource_ref(b.resource, b.role) for b in bound.bindings)
    obligations: list[Postcondition] = []
    if tool == "write_file":
        expected = _write_file_digest(bound.execution_input, bound.bindings[0].resource.path)
        intent = bound.write_intent
        if intent is not None:
            from src.tools.impl.filesystem_tools import _unwrap_fenced_source_body
            resource = bound.bindings[0].resource
            body = _unwrap_fenced_source_body(intent[1], resource.path)
            if not body.strip() and not intent[3] and resource.identity is not None:
                pre_state = _pre_state_text(resource, newline=None)
                expected = hashlib.sha256(b"").hexdigest() if pre_state == "" else ""

        if not expected:
            return refs, ()
        obligations.append(Postcondition(refs[0], Predicate.CONTENT_SHA256, expected))
    elif tool == "edit_file":
        expected = _edit_file_digest(bound.execution_input, bound.bindings[0].resource)
        if not expected:
            return refs, ()
        obligations.append(Postcondition(refs[0], Predicate.CONTENT_SHA256, expected))
    elif tool == "apply_patch":
        ops = _parse_agent_patch(json.loads(bound.execution_input)["patch_text"])
        if len(ops) != len(bound.bindings):
            return refs, ()
        for op, binding, ref in zip(ops, bound.bindings, refs):
            if op["kind"] == "add":
                obligations.append(Postcondition(ref, Predicate.CONTENT_SHA256,
                                                 hashlib.sha256(op["content"].encode("utf-8")).hexdigest()))
            elif op["kind"] == "delete":
                obligations.append(Postcondition(ref, Predicate.ABSENT))
            else:
                expected = _patch_update_digest(op, binding.resource)
                if not expected:
                    return refs, ()
                obligations.append(Postcondition(ref, Predicate.CONTENT_SHA256, expected))
    return refs, tuple(obligations)


def _mcp_read_only(resource: Any) -> bool:
    """Bound MCP tool classified read-only (fail closed)."""
    if getattr(resource, "namespace", "") != "mcp":
        return False
    try:
        from src.tools.execution import get_mcp_manager
        manager = get_mcp_manager()
        check = getattr(manager, "tool_is_readonly", None) if manager is not None else None
        return bool(check(resource.tool_id)) if callable(check) else False
    except Exception:  # noqa: BLE001
        logger.debug("MCP read-only classification failed", exc_info=True)
        return False


def classify(capture: DispatchCapture) -> dict[str, Any] | None:
    """Claim scope for captured bindings; None = admitted read."""
    impact: tuple[ResourceRef, ...] = ()
    dependencies: tuple[ResourceRef, ...] = ()
    obligations: tuple[Postcondition, ...] = ()
    external = False
    if capture.filesystem is not None:
        if capture.filesystem.operation.tool in _FILESYSTEM_READS:
            return None
        impact, obligations = _filesystem_scope(capture.filesystem)
    elif capture.process is not None:
        bound = capture.process
        if bound.launch is not None:
            dependencies = (resource_ref(bound.launch, "launch"),)
        else:
            action = str(loads_or(bound.operation.input, {}).get("action", "list")).strip().lower()
            if action in _JOB_READS:
                return None
            impact = tuple(resource_ref(job, "job") for job in bound.jobs) + tuple(
                resource_ref(process, "process") for job in bound.jobs for process in job.processes) + tuple(
                resource_ref(process, "process") for process in bound.processes)
    elif capture.owned is not None:
        if capture.owned.operation.tool in _OWNED_READS:
            return None
        impact = tuple(resource_ref(r, "record") for r in capture.owned.resources)
        dependencies = tuple(resource_ref(a.file, "attachment") for a in capture.owned.attachments)
    if capture.backend is not None:
        from src.tools.runtime.resources import ExternalResource
        if isinstance(capture.backend.resource, ExternalResource):
            if (all(bound is None for bound in (capture.filesystem, capture.owned, capture.process))
                    and _mcp_read_only(capture.backend.resource)):
                return None
            external = True
            impact = (*impact, resource_ref(capture.backend.resource, "backend"))
    return {"impact_scope": impact, "dependencies": dependencies, "obligations": obligations, "external": external}


_LOCAL_READS = frozenset({"read_public", "read_workspace", "read_private"})


def _unbound_read(capture: DispatchCapture, action: Any) -> bool:
    """No file / process bound (owned records, an in-app backend at most) and the action's known effects are
    local reads only. Owned reads stay unobserved (as before: only _OWNED_READS observe)."""
    if capture.filesystem is not None or capture.process is not None:
        return False
    if capture.backend is not None:
        from src.tools.runtime.resources import ExternalResource
        if isinstance(getattr(capture.backend, "resource", None), ExternalResource):
            return False
    try:
        from src.trust.capabilities import capabilities_for_action
        caps = capabilities_for_action(str(action.tool), action.arguments)
    except Exception:
        return False
    effects = {getattr(e, "value", e) for e in caps.effects}
    return bool(caps.known and effects and effects <= _LOCAL_READS)


def begin_effect(journal: Any, action: Any) -> DispatchCapture:
    """Capture bindings, durably claim possible effect before invocation."""
    capture = capture_dispatch()
    log = journal.effects
    try:
        scope = None if _unbound_read(capture, action) else classify(capture)
    except Exception:  # noqa: BLE001  # classification never blocks dispatch
        logger.warning("Effect scope classification failed; claiming unknown scope", exc_info=True)
        scope = {"impact_scope": (), "dependencies": (), "obligations": (), "external": False}
    if scope is None:
        capture.read_only = True
    else:
        capture.claim = log.claim(effect_id=action.action_id + ":effect", run_id=journal.run_id,
                                  action_id=action.action_id, operation=_operation(capture, action),
                                  parent_run_id=journal.parent_run_id or "", **scope)
        capture.paths = tuple(ref.location[-1] for ref in capture.claim.impact_scope
                              if ref.kind is ResourceKind.FILESYSTEM)
        for ref in capture.claim.dependencies:
            if ref.kind is ResourceKind.PROCESS_LAUNCH:
                try:
                    log.index_launch(ref.incarnation, capture.claim.effect_id)
                except (OSError, ValueError):
                    # No index: launch stays running/unknown, never successful.
                    logger.warning("Background launch lineage was not indexed", exc_info=True)
    return capture


def _server_producer(capture: DispatchCapture) -> bool:
    """Backend was server-owned producer bound at admission."""
    return any(bound is not None for bound in (capture.filesystem, capture.owned, capture.process))


def _facts(result: Any, capture: DispatchCapture) -> ProducerFacts:
    """Typed producer facts, scoped to what producer can attest."""
    facts = producer_facts(result)
    if not _server_producer(capture):
        # Untrusted result: success/failure only.
        facts = ProducerFacts(exit_code=facts.exit_code)
    if capture.backend is not None and capture.claim is not None and capture.claim.external:
        facts = ProducerFacts(**{**facts.to_dict(), "external": True, "remote_acknowledged": facts.exit_code == 0})
    return facts


def _execution(result: Any, facts: ProducerFacts, capture: DispatchCapture) -> ExecutionOutcome:
    if not isinstance(result, dict):
        return ExecutionOutcome.INTERRUPTED
    if facts.timed_out:
        return ExecutionOutcome.TIMED_OUT
    process = capture.process
    if process is not None:
        if process.launch is not None and isinstance(result.get("bg_job_id"), str) and facts.exit_code == 0:
            return ExecutionOutcome.RUNNING
        if result.get("detached") is True:
            return ExecutionOutcome.RUNNING
    if facts.failure_kind.endswith("_denied"):
        return ExecutionOutcome.FAILED
    return ExecutionOutcome.REPORTED_SUCCESS if succeeded(result) else ExecutionOutcome.FAILED


def _cleanup(result: Any, facts: ProducerFacts, capture: DispatchCapture) -> CleanupState:
    if not isinstance(result, dict):
        return CleanupState.UNKNOWN
    if facts.external:
        return CleanupState.UNKNOWN
    if capture.process is None:
        return CleanupState.NOT_APPLICABLE
    if facts.failure_kind == "process_teardown_failed":
        return CleanupState.FAILED
    teardown = result.get("teardown")
    if isinstance(teardown, dict) and type(teardown.get("dead")) is bool:
        return CleanupState.VERIFIED if teardown["dead"] else CleanupState.FAILED
    return CleanupState.NOT_APPLICABLE


def settle_effect(journal: Any, action: Any, capture: DispatchCapture | None, *,
                  result: Any = None, error: BaseException | None = None) -> None:
    """Append outcome and admitted-read observations for one action."""
    if capture is None:
        return
    log = journal.effects
    if capture.claim is not None:
        if error is not None:
            execution = (ExecutionOutcome.CANCELLED if isinstance(error, asyncio.CancelledError)
                         else ExecutionOutcome.INTERRUPTED)
            facts, cleanup = ProducerFacts(), CleanupState.UNKNOWN
        else:
            facts = _facts(result, capture)
            execution, cleanup = _execution(result, facts, capture), _cleanup(result, facts, capture)
        log.outcome(effect_id=capture.claim.effect_id, execution=execution, impact=Impact.POSSIBLE,
                    facts=facts, cleanup=cleanup, execution_id=action.execution_id or "")
        if (execution is ExecutionOutcome.REPORTED_SUCCESS and capture.process is not None
                and capture.process.launch is None):
            _settle_background(log, capture, result)
        return
    if error is not None or not isinstance(result, dict):
        return
    successful = result.get("exit_code") == 0 and not result.get("error")
    absent_read = (capture.filesystem is not None and capture.filesystem.operation.tool == "read_file"
                   and capture.filesystem.bindings[0].resource.identity is None)
    if not successful and not absent_read:
        return
    for fields in _observations(capture, action, result):
        if successful or fields.get("exists") is False:
            log.observe(**fields)
    if capture.process is not None and capture.process.launch is None:
        _settle_background(log, capture, result)


@dataclass(frozen=True)
class _WholeFileRead:
    data: bytes | None = None
    known_absent: bool = False


def _read_whole(resource: Any, limit: int) -> _WholeFileRead:
    """Read stable binding; only admitted-absent binding proves ENOENT."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        resource.validate()
        if resource.identity is None:
            try:
                os.lstat(resource.path)
            except FileNotFoundError:
                resource.validate()
                return _WholeFileRead(known_absent=True)
            return _WholeFileRead()
        descriptor = os.open(resource.path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            identity = resource.identity
            if (not stat.S_ISREG(info.st_mode) or identity is None
                    or (info.st_dev, info.st_ino) != (identity.device, identity.inode)):
                return _WholeFileRead()
            data = stream.read(limit + 1)
        resource.validate()
    except (OSError, ValueError, RuntimeError):
        return _WholeFileRead()
    return _WholeFileRead(data=data)


def _file_observation(capture: DispatchCapture, action: Any, index: int = 0) -> dict[str, Any] | None:
    from src.tools.impl import filesystem_tools as producer
    bound = capture.filesystem
    binding = bound.bindings[index]
    resource = binding.resource
    args = json.loads(bound.execution_input)
    partial = bool(args.get("offset") or args.get("limit")) or (
        os.path.splitext(resource.path)[1].lower() in producer._STRUCTURED_DOCUMENT_SUFFIXES) or (
        len(bound.bindings) > 1)
    budget = producer.read_budget()
    read = _read_whole(resource, budget * 4)
    data = read.data
    if data is None and not read.known_absent:
        return None
    if read.known_absent:
        partial = False
    elif len(data) > budget * 4 or len(data.decode("utf-8", errors="replace")) > budget:
        partial = True
    complete = not partial
    suffix = f":{index}" if index else ""
    return dict(observation_id=action.action_id + ":observation" + suffix, resource=resource_ref(resource, binding.role),
                mechanism=ObservationMechanism.FILESYSTEM_READ,
                coverage=Coverage.COMPLETE if complete else Coverage.PARTIAL,
                source_action_id=action.action_id, source_execution_id=action.execution_id or "",
                exists=not read.known_absent,
                content_sha256=hashlib.sha256(data).hexdigest() if complete and data is not None else "")


def _observations(capture: DispatchCapture, action: Any, result: dict) -> list[dict[str, Any]]:
    base = dict(source_action_id=action.action_id, source_execution_id=action.execution_id or "")
    if capture.filesystem is not None:
        tool = capture.filesystem.operation.tool
        if tool == "read_file":
            found = [_file_observation(capture, action, i) for i in range(len(capture.filesystem.bindings))]
            return [o for o in found if o]
        if tool in _FILESYSTEM_READS:
            # Listings/searches partial: can't decide content.
            return [dict(observation_id=f"{action.action_id}:observation:{i}", resource=resource_ref(b.resource, b.role),
                         mechanism=ObservationMechanism.FILESYSTEM_READ, coverage=Coverage.PARTIAL, exists=True, **base)
                    for i, b in enumerate(capture.filesystem.bindings)]
    if capture.owned is not None and capture.owned.operation.tool in _OWNED_READS:
        return [dict(observation_id=f"{action.action_id}:observation:{i}", resource=resource_ref(r, "record"),
                     mechanism=ObservationMechanism.OWNED_RECORD_READ, coverage=Coverage.PARTIAL, exists=True, **base)
                for i, r in enumerate(capture.owned.resources) if r.record_id != "*"]
    if capture.process is not None and capture.process.launch is None:
        from src.tools.runtime.process_resources import JOB_TOOL
        job = result.get("job")
        if isinstance(job, dict) and len(capture.process.jobs) == 1 and capture.process.operation.tool == JOB_TOOL:
            return [dict(observation_id=action.action_id + ":observation",
                         resource=resource_ref(capture.process.jobs[0], "job"),
                         mechanism=ObservationMechanism.JOB_STATE, coverage=Coverage.PARTIAL, exists=True, **base)]
    return []


def _settle_background(log: Any, capture: DispatchCapture, result: dict) -> None:
    """Settle RUNNING launch claim from admitted read of its exact job."""
    from src.tools.runtime.process_resources import JOB_TOOL
    job_facts = result.get("job")
    if (not isinstance(job_facts, dict) or len(capture.process.jobs) != 1
            or capture.process.operation.tool != JOB_TOOL):
        return
    settle_background_job(capture.process.jobs[0], job_facts, log=log)


def settle_background_job(job: Any, job_facts: Any, *, log: Any = None) -> None:
    """Settle RUNNING launch claim of one exact validated job."""
    from src.tools.runtime.effect_log import EffectLog, EffectPersistenceError, effects_dir
    from src.tools.runtime.resources import BackgroundJobResource
    if not isinstance(job, BackgroundJobResource) or not isinstance(job_facts, dict):
        return
    status = job_facts.get("status")
    if status not in _JOB_SETTLED:
        return
    lineage = ("process_launch", "native:containment", job.owner, job.request_id, job.thread_id, job.generation)
    owner = log if log is not None and any(any(ref.kind is ResourceKind.PROCESS_LAUNCH and ref.location == lineage
                                               for ref in c.dependencies) for c in log.history().claims) else None
    if owner is None:
        directory = log.path.parent if log is not None and log.path is not None else effects_dir()
        indexed = EffectLog.launch_owner(job.generation, directory=directory)
        if indexed is not None:
            try:
                owner = EffectLog.open(indexed[0], directory=directory)
            except (EffectPersistenceError, ValueError):
                owner = None
    if owner is None:
        return
    history = owner.history()
    for claim in history.claims:
        if not any(ref.kind is ResourceKind.PROCESS_LAUNCH and ref.location == lineage for ref in claim.dependencies):
            continue
        latest = history.latest_outcome(claim.effect_id)
        if latest is None or latest.execution is not ExecutionOutcome.RUNNING:
            continue
        code = job_facts.get("exit_code")
        code = code if type(code) is int else None
        if job_facts.get("timed_out") is True:
            execution = ExecutionOutcome.TIMED_OUT
        elif job_facts.get("killed") is True:
            execution = ExecutionOutcome.CANCELLED
        elif status == "done" and code == 0 and job_facts.get("died") is not True:
            execution = ExecutionOutcome.REPORTED_SUCCESS
        else:
            execution = ExecutionOutcome.FAILED
        facts = ProducerFacts(exit_code=code, timed_out=job_facts.get("timed_out") is True, job_state=status)
        owner.outcome(effect_id=claim.effect_id, execution=execution, impact=Impact.POSSIBLE, facts=facts,
                      cleanup=CleanupState.UNKNOWN, execution_id=latest.execution_id)
