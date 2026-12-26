import asyncio


from src.tools.types import ToolBlock
from src.tools.execution import NO_TOOL_SECURITY_CONTEXT, execute_tool_block
from src.trust.policy import guide_only_tool_policy
from tests.helpers.runtime_evidence import server_authorized_executor


execute_tool_block = server_authorized_executor(execute_tool_block)


def test_executor_policy_backstop_blocks_tools():
    policy = guide_only_tool_policy()
    desc, result = asyncio.run(
        execute_tool_block(
            ToolBlock("bash", "echo should-not-run"),
            tool_policy=policy,
            security_context=NO_TOOL_SECURITY_CONTEXT,
        )
    )
    assert desc == "bash: BLOCKED"
    assert result["exit_code"] == 1
    assert "forbade" in result["error"]
