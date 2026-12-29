"""Connect a saved MCP server (Settings and the manage_mcp tool)."""
import asyncio
import json
import logging

from src.mcp_host.manager import server_request_headers

logger = logging.getLogger(__name__)


async def connect_reporting_failure(manager, **kwargs) -> bool:
    """connect_server, escaped failure -> "not connected" instead of an error. Offline HTTP server makes MCP client
    cancel across tasks: CancelledError / exception group here though request not cancelled."""
    try:
        connected = await manager.connect_server_owned(**kwargs)
        if connected:
            from src.mcp_host import chat_servers
            await asyncio.to_thread(chat_servers.servers, manager)  # keeps what it offers for when it is away
        return connected
    except asyncio.CancelledError:
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise
        error = "Could not reach the server (connection failed)"
    except Exception as exc:
        logger.warning("MCP connect for %s failed: %s", kwargs.get("server_id"), exc)
        error = f"Could not connect: {type(exc).__name__}"
    try:
        conns = getattr(manager, "_connections", None)
        if isinstance(conns, dict):
            conns[kwargs["server_id"]] = {"status": "error", "error": error, "name": kwargs.get("name")}
    except Exception:
        pass
    return False


def saved_config(srv) -> dict:
    """connect_server arguments of a stored server row."""
    return {
        "server_id": srv.id, "name": srv.name, "transport": srv.transport, "command": srv.command,
        "args": json.loads(srv.args) if srv.args else [], "env": json.loads(srv.env) if srv.env else {},
        "url": srv.url, "headers": server_request_headers(srv),
    }


async def reconnect_saved(manager, config: dict) -> dict:
    """Drop the connection, connect again. {connected, tools: [enabled names], error, needs_auth}."""
    from src.agent.loop import _load_mcp_disabled_map
    sid = config["server_id"]
    await manager.disconnect_server(sid)
    connected = await connect_reporting_failure(manager, **config)
    status = manager.get_server_status(sid)
    prefix = f"mcp__{sid}__"
    tools = [s["function"]["name"] for s in manager.get_all_openai_schemas(_load_mcp_disabled_map())
             if s["function"]["name"].startswith(prefix)] if connected else []
    return {"connected": bool(connected), "tools": tools, "error": status.get("error"),
            "needs_auth": status.get("status") == "needs_auth"}
