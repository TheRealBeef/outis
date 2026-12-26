"""Built-in MCP server auto-registration. Stdio subprocesses under McpManager."""

import asyncio
import logging
import os
import sys

from core.runtime_paths import get_app_root

logger = logging.getLogger(__name__)


_BUILTIN_SERVERS = {
    "email":      ("src/mail/mcp_server.py",      "Built-in: Email"),
}

MCP_DISABLED = os.environ.get("OUTIS_DISABLE_MCP", "").lower() in ("1", "true", "yes")


_BG_TASKS: set[asyncio.Task] = set()


def _spawn_bg(coro) -> asyncio.Task:
    """Schedule background task; hold strong ref until done."""
    from core.off_loop import spawn
    return spawn(coro, keep=_BG_TASKS)


def builtin_python_env(base_dir: str) -> dict[str, str]:
    """Own vars of our MCP subprocesses: app root first on PYTHONPATH."""
    existing = os.environ.get("PYTHONPATH", "")
    parts = [base_dir]
    for item in existing.split(os.pathsep):
        if item and item not in parts:
            parts.append(item)
    return {"PYTHONPATH": os.pathsep.join(parts)}


async def register_builtin_servers(mcp_manager):
    """Connect all built-in MCP servers."""
    if MCP_DISABLED:
        logger.info("Built-in MCP servers disabled via OUTIS_DISABLE_MCP")
        return

    base_dir = get_app_root()
    python = sys.executable

    async def _connect_python_server(server_id: str, script_path: str, name: str):
        try:
            ok = await mcp_manager.connect_server(
                server_id=server_id,
                name=name,
                transport="stdio",
                command=python,
                args=[script_path],
                env=builtin_python_env(base_dir),
            )
            if ok:
                logger.info(f"Built-in MCP server registered: {name}")
                await mcp_manager.hold_owned_connection(server_id)
            else:
                logger.warning(f"Built-in MCP server failed to connect: {name}")
        except asyncio.CancelledError:
            logger.warning(f"Built-in MCP server {name} cancelled")
            raise
        except BaseException as e:
            logger.warning(f"Built-in MCP server {name} error: {type(e).__name__}: {e}")

    for server_id, (script, name) in _BUILTIN_SERVERS.items():
        script_path = os.path.join(base_dir, script)
        if not os.path.exists(script_path):
            logger.warning(f"Built-in MCP server script not found: {script_path}")
            continue
        _spawn_bg(_connect_python_server(server_id, script_path, name))

