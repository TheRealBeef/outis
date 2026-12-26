"""Durable HMAC-sealed tool approvals survive restart."""

import json
from collections import namedtuple

import pytest

from src.tools.runtime.authority import OperationGrant, RequestAuthority
from src.tools.approvals import ToolApprovalStore
from src.trust.capabilities import ToolRunSecurityContext, capabilities_for_action

ToolBlock = namedtuple("ToolBlock", ["tool_type", "content"])

OWNER = "alice"
SESSION = "chat-1"


@pytest.fixture
def database(tmp_path):
    from tests.helpers.database import isolated_session_database
    with isolated_session_database(tmp_path) as (manager, db_module):
        yield manager, db_module


@pytest.fixture
def no_expiry(monkeypatch):
    import src.settings.store as settings_mod
    values = {"pending_expiry_days": 0}
    monkeypatch.setattr(settings_mod, "pending_expiry_seconds", lambda: values["pending_expiry_days"] * 86400)
    return values


@pytest.fixture(autouse=True)
def native_admin(monkeypatch):
    from src.tools import execution as tool_execution
    monkeypatch.setattr(tool_execution, "owner_is_admin_or_single_user", lambda owner: True)


def _store():
    return ToolApprovalStore(ttl_seconds=None, durable=True)


def _authority(workspace, *tools, session=SESSION):
    return RequestAuthority("durable-test-request", OWNER, session, str(workspace),
                            tuple(OperationGrant(t) for t in tools))


def _propose(store, grant, tool, content, *, session=SESSION):
    return store.create(owner=OWNER, session_id=session, origin_run_id="run-1", tool_name=tool,
                        content=content, workspace=grant.workspace, external_untrusted_context_seen=True,
                        capabilities=capabilities_for_action(tool, content), request_authority=grant,
                        continuation_query="write the file", review={"verdict": "ask", "reason": "outside content"})


async def _dispatch(grant, tool, content, exact):
    from src.tools import execution as tool_execution
    security = ToolRunSecurityContext()
    security.external_untrusted_context_seen = True
    return await tool_execution.execute_tool_block(
        ToolBlock(tool, content), owner=grant.owner, session_id=grant.session_id,
        workspace=grant.workspace or None, request_authority=grant, security_context=security,
        exact_approval=exact)


def _rows(db_module):
    with db_module.SessionLocal() as s:
        return s.query(db_module.PendingToolApprovalRow).all()


@pytest.mark.asyncio
async def test_approval_survives_restart_and_runs_the_bound_call_once(database, no_expiry, tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    grant = _authority(workspace, "write_file")
    content = "new/file.txt\napproved"
    pending = _propose(_store(), grant, "write_file", content)

    restarted = _store()
    shown = restarted.peek(pending.approval_id)
    assert shown is not None and shown.tool_name == "write_file" and shown.content == content
    assert [p.approval_id for p in restarted.pending_for(OWNER)] == [pending.approval_id]

    exact = restarted.consume(pending.approval_id, decision="approve_task", owner=OWNER, session_id=SESSION)
    assert exact is not None
    assert exact.pending.request_authority.to_dict() == grant.to_dict()
    assert exact.pending.resource_operation is not None

    _, result = await _dispatch(grant, "write_file", content, exact)
    assert result["exit_code"] == 0, result
    assert (workspace / "new/file.txt").read_text() == "approved"

    _, replay = await _dispatch(grant, "write_file", content, exact)
    assert replay["exit_code"] == 1
    assert restarted.consume(pending.approval_id, decision="approve", owner=OWNER, session_id=SESSION) is None
    assert _store().peek(pending.approval_id) is None


@pytest.mark.parametrize("edit", ["content", "owner", "mac"])
def test_tampered_row_is_refused(database, no_expiry, tmp_path, edit):
    _, db_module = database
    grant = _authority(tmp_path, "write_file")
    pending = _propose(_store(), grant, "write_file", "a.txt\nsafe")
    with db_module.SessionLocal() as s:
        row = s.get(db_module.PendingToolApprovalRow, pending.approval_id)
        if edit == "content":
            row.record_json = row.record_json.replace("a.txt\\nsafe", "../../etc/passwd\\nowned")
        elif edit == "owner":
            record = json.loads(row.record_json)
            record["payload"]["owner"] = "mallory"
            row.record_json = json.dumps(record)
            row.owner = "mallory"
        else:
            row.mac = "0" * 64
        s.commit()

    restarted = _store()
    assert restarted.peek(pending.approval_id) is None
    for owner in (OWNER, "mallory"):
        assert restarted.consume(pending.approval_id, decision="approve", owner=owner, session_id=SESSION) is None
    assert [r.status for r in _rows(db_module)] == ["rejected"]


