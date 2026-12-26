"""Request grants are independent of tool offerings and model proposals."""
from unittest.mock import AsyncMock

import pytest

from src.constants import PLAN_TOOLS
from src.tools.runtime.authority import MISSING_AUTHORITY, ExactOperation, create_request_authority
from src.trust.policy import ToolPolicy
from src.tools.types import ToolBlock


def test_explicit_tools_bound_the_grant_and_denials_still_win():
    grant = create_request_authority(tools={"web_search", "change_task", "bash"}, owner="alice",
                                     policy=ToolPolicy(disabled_tools=frozenset({"bash"})))
    names = {g.tool for g in grant.grants}
    assert {"web_search", "change_task"} <= names
    assert not ({"ask_user", "send_email"} | PLAN_TOOLS) & names
    assert grant.permits(ExactOperation.normalize("change_task", '{"action":"delete","id":"x"}'))
    assert not grant.permits(ExactOperation.normalize("bash", "pwd"))


@pytest.mark.asyncio
@pytest.mark.parametrize("state", [MISSING_AUTHORITY, None, {}, "authorized"])
async def test_missing_and_malformed_dispatch_authority_fail_closed(monkeypatch, state):
    from src.tools import execution
    implementation = AsyncMock()
    monkeypatch.setattr(execution, "_execute_tool_block_impl", implementation)
    _, result = await execution.execute_tool_block(ToolBlock("bash", "pwd"),
        security_context=execution.NO_TOOL_SECURITY_CONTEXT, request_authority=state)
    assert result["blocked"] is True
    implementation.assert_not_awaited()
