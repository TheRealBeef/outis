"""Outis tools callable from agent scripts.

Security: config only via inherited pipe fd; peer process tree + token checked;
calls use turn's offered tools and approval gate; results untrusted; never cancelled.
"""
from __future__ import annotations

import asyncio
from src.constants import LEGACY_TOOLS_MODULE
from src.constants import PLAN_TOOLS
import contextvars
import dataclasses
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import socket
import struct
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from src.constants import (
    SCRIPT_TOOL_CALL_TIMEOUT_SECONDS,
    SCRIPT_TOOL_FINISH_WAIT_SECONDS,
    SCRIPT_TOOL_HANDSHAKE_SECONDS,
    SCRIPT_TOOL_MAX_CALLS,
    SCRIPT_TOOL_MAX_CONNECTIONS,
    SCRIPT_TOOL_MAX_PER_MINUTE,
    SCRIPT_TOOL_REMOTE_SOCKET_DIR,
    SCRIPT_TOOL_REQUEST_MAX_BYTES,
    SCRIPT_TOOL_RESULT_MAX_CHARS,
)

logger = logging.getLogger(__name__)

# Never from scripts: exec / sub-agents / ask_user (would skip script review).  request_tools / plan tools
# change turn contract or plan.
DENIED_TOOLS = frozenset({"bash", "python", "host_shell", "delegate_task", "ask_user",
                          "schedule_wakeup", "ask_main",
                          "request_tools", *PLAN_TOOLS, "set_delivery", "send_user", "continue_later",
                          "update_goal"})
_CLIENT_SOURCE_PATH = Path(__file__).with_name("tools_client.py")
REMOTE_CONFIG_FD = 9
_BASH_CLIENT_FD = 197
_FALSE = {"0", "false", "no", "off"}
_TRUE = {"1", "true", "yes", "on"}

_PY_IMPORT = re.compile(r"^[ \t]*(?:from[ \t]+(?:outis|odysseus)_tools[ \t]+import\b|import[ \t]+(?:outis|odysseus)_tools\b)",
                        re.MULTILINE)
_SH_ODY = re.compile(r"""(?:^|[\s;&|(`$])ody\s+\S""", re.MULTILINE)


def script_uses_tools(tool_name: str, content: Any) -> bool:
    text = str(content or "")
    if tool_name == "python":
        return bool(_PY_IMPORT.search(text))
    if tool_name == "bash":
        return bool(_SH_ODY.search(text))
    return False


def _multi_user() -> bool:
    """Auth on, >1 account: scripts would share remote sandbox uid."""
    try:
        from core.owner_identity import multi_user
        return multi_user()
    except Exception:  # noqa: BLE001
        return False


def bridge_enabled(remote: bool = False) -> bool:
    """``OUTIS_SCRIPT_TOOLS`` if set; else on, except shared remote sandbox."""
    raw = str(os.environ.get("OUTIS_SCRIPT_TOOLS", "") or "").strip().lower()
    if raw in _FALSE:
        return False
    if raw in _TRUE:
        return True
    return not (remote and _multi_user())


def remote_socket_dir() -> str:
    raw = str(os.environ.get("OUTIS_SHELL_TOOL_SOCKET_DIR", "") or "").strip()
    return raw if raw.startswith("/") else SCRIPT_TOOL_REMOTE_SOCKET_DIR


def client_source() -> str:
    return _CLIENT_SOURCE_PATH.read_text(encoding="utf-8")


def _current_run() -> Optional[dict]:
    try:
        from src.tools.impl.delegate import DELEGATE_RUN
        run = DELEGATE_RUN.get()
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(run, dict) or run.get("run_security") is None:
        return None
    return run


def _parent_pid(pid: int) -> Optional[int]:
    try:
        with open(f"/proc/{pid}/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("PPid:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def _descends_from(pid: int, root: int) -> bool:
    current = pid
    for _ in range(64):
        if current == root:
            return True
        if current <= 1:
            return False
        parent = _parent_pid(current)
        if parent is None:
            return False
        current = parent
    return False


def _peer_pid(writer: asyncio.StreamWriter) -> Optional[int]:
    sock = writer.get_extra_info("socket")
    opt = getattr(socket, "SO_PEERCRED", None)
    if sock is None or opt is None:
        return None
    try:
        raw = sock.getsockopt(socket.SOL_SOCKET, opt, struct.calcsize("3i"))
        pid, _uid, _gid = struct.unpack("3i", raw)
        return pid
    except OSError:
        return None


class ScriptToolBridge:
    """One script run's bridge (server + token + call log)."""

    def __init__(self, *, tool: str, owner, session_id, disabled_tools, tool_policy,
                 workspace, run: dict, remote: bool, denial_note=None):
        self.tool = tool
        self.owner = owner
        self.session_id = session_id
        self.disabled = frozenset(disabled_tools or ()) | frozenset(run.get("disabled") or ())
        self.tool_policy = tool_policy if tool_policy is not None else run.get("tool_policy")
        self.workspace = workspace
        self.run = run
        self.remote = remote
        self._denial_note = denial_note
        self.token = secrets.token_urlsafe(32)
        self.calls: list[dict] = []
        self.untrusted = False
        # Untrusted result taints script output.
        self.outside_read = False
        self.closed = False
        self._times: list[float] = []
        self._lock = asyncio.Lock()
        self._server: Optional[asyncio.AbstractServer] = None
        self._dir: Optional[str] = None
        self._connections = 0
        self._pending: set[asyncio.Task] = set()
        self._root_pid: Optional[int] = None
        self._root_bound = asyncio.Event()
        self._config_fds: list[int] = []
        self._logged_bad_peer = False
        self.local_address = ""
        self.script_address = ""
        self._context = contextvars.copy_context()

    # ── lifecycle ─────────────────────────────────────────────────────────────
    async def start(self) -> None:
        limit = SCRIPT_TOOL_REQUEST_MAX_BYTES + 1
        if self.remote:
            self._dir = tempfile.mkdtemp(prefix="ody-st-")
            os.chmod(self._dir, 0o700)
            path = os.path.join(self._dir, "s.sock")
            self._server = await asyncio.start_unix_server(self._accept, path=path, limit=limit)
            os.chmod(path, 0o600)
            self.local_address = path
            self.script_address = os.path.join(
                remote_socket_dir(), f"ody-{secrets.token_hex(8)}.sock")
            return
        if sys.platform.startswith("linux"):
            name = f"ody-tools-{secrets.token_hex(12)}"
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind("\0" + name)
            self._server = await asyncio.start_unix_server(self._accept, sock=sock, limit=limit)
            self.local_address = self.script_address = "@" + name
            return
        self._dir = tempfile.mkdtemp(prefix="ody-st-")
        os.chmod(self._dir, 0o700)
        path = os.path.join(self._dir, "s.sock")
        self._server = await asyncio.start_unix_server(self._accept, path=path, limit=limit)
        os.chmod(path, 0o600)
        self.local_address = self.script_address = path

    def bind_process(self, pid: Optional[int]) -> None:
        """Launched process; only it and descendants may connect (SO_PEERCRED)."""
        if pid:
            self._root_pid = int(pid)
        self._root_bound.set()

    async def finish(self) -> None:
        """Refuse new requests, wait for running calls (never cancelled)."""
        self.closed = True
        pending = [t for t in self._pending if not t.done()]
        if pending:
            done, still = await asyncio.wait(pending, timeout=SCRIPT_TOOL_FINISH_WAIT_SECONDS)
            for record in self.calls:
                if record.get("running"):
                    record["outcome_unknown"] = True

    async def close(self) -> None:
        if not self.closed or any(not t.done() for t in self._pending):
            await self.finish()
        self.token = ""
        if self._server is not None:
            self._server.close()
            try:
                await asyncio.wait_for(self._server.wait_closed(), 5)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                pass
            self._server = None
        for fd in self._config_fds:
            try:
                os.close(fd)
            except OSError:
                pass
        self._config_fds = []
        if self._dir:
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = None

    # ── handing the config to the child ───────────────────────────────────────
    def config_line(self) -> str:
        """JSON line: socket address + token. Pipe only, never argv / file / env."""
        return json.dumps({"sock": self.script_address, "token": self.token}) + "\n"

    def config_fd(self) -> int:
        """Pipe read end holding :meth:`config_line` for ``pass_fds``."""
        read_fd, write_fd = os.pipe()
        try:
            os.write(write_fd, self.config_line().encode("utf-8"))
        finally:
            os.close(write_fd)
        os.set_inheritable(read_fd, True)
        self._config_fds.append(read_fd)
        return read_fd

    # ── script prefix ─────────────────────────────────────────────────────────
    def prefix(self, language: str, *, python_exe: str) -> str:
        """Client code before reviewed script; reads config from ``ODY_TOOLS_FD``."""
        source = client_source()
        if language == "python":
            return (
                "import sys as _ody_s, types as _ody_t; "
                "_ody_m = _ody_t.ModuleType('outis_tools'); "
                f"exec({source!r}, _ody_m.__dict__); "
                f"_ody_m._configure_from_fd(timeout={SCRIPT_TOOL_CALL_TIMEOUT_SECONDS + 30}); "
                f"_ody_s.modules['outis_tools'] = _ody_s.modules[{LEGACY_TOOLS_MODULE!r}] = _ody_m; "
                "del _ody_s, _ody_t, _ody_m\n")
        quoted = _sh_quote(source)
        fd = _BASH_CLIENT_FD
        return (
            "__ody_cfg=; if [ -n \"${ODY_TOOLS_FD:-}\" ]; then "
            "__ody_cfg=$(cat <&\"$ODY_TOOLS_FD\" 2>/dev/null); "
            "eval \"exec ${ODY_TOOLS_FD}<&-\" 2>/dev/null; fi; unset ODY_TOOLS_FD; "
            f"__ody_client={quoted}; "
            f"ody() {{ ODY_TOOLS_FD={fd} {_sh_quote(python_exe)} -c \"$__ody_client\" \"$@\" "
            f"{fd}<<<\"$__ody_cfg\"; }}\n")

    # ── summary for the tool result ───────────────────────────────────────────
    def summary(self) -> dict:
        held = [c for c in self.calls if c.get("held")]
        return {"calls": [{k: v for k, v in c.items() if k != "running"} for c in self.calls],
                "held": [c["tool"] for c in held]}

    def apply_to_result(self, result: dict) -> dict:
        if not self.calls or not isinstance(result, dict):
            return result
        result = dict(result)
        result["script_tool_calls"] = self.summary()["calls"]
        if self.untrusted:
            result["untrusted_content"] = True
        if self.outside_read:
            result["trust_source"] = "unknown"  # Always untrusted
        notes = []
        held = [c for c in self.calls if c.get("held")]
        if held:
            names = ", ".join(sorted({c["tool"] for c in held}))
            notes.append(f"[Tool calls held for approval inside the script, not run: {names}. "
                         "Make these calls directly as tool calls so the user can approve them.]")
        unknown = [c for c in self.calls if c.get("outcome_unknown")]
        if unknown:
            names = ", ".join(sorted({c["tool"] for c in unknown}))
            notes.append(f"[Tool calls from the script still running when it ended, outcome unknown: "
                         f"{names}. Check their effect before trying again; do not simply retry.]")
        if notes:
            note = "\n" + "\n".join(notes)
            if result.get("output"):
                result["output"] = str(result["output"]) + note
            else:
                result["output"] = note.strip()
        return result

    # ── server ────────────────────────────────────────────────────────────────
    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._connections >= SCRIPT_TOOL_MAX_CONNECTIONS or self.closed:
            writer.close()
            return
        self._connections += 1
        try:
            if not await self._peer_allowed(writer):
                if not self._logged_bad_peer:
                    self._logged_bad_peer = True
                    logger.warning("script tool bridge: refused a connection from outside the script")
                writer.close()
                return
            await self._handle(reader, writer)
        finally:
            self._connections -= 1

    async def _peer_allowed(self, writer) -> bool:
        if self.remote:
            if self._root_pid is None:
                return True
            pid = _peer_pid(writer)
            return pid is None or _descends_from(pid, self._root_pid)
        pid = _peer_pid(writer)
        if pid is None or not os.path.exists("/proc/self/status"):
            return True
        if not self._root_bound.is_set():
            try:
                await asyncio.wait_for(self._root_bound.wait(), 2)
            except asyncio.TimeoutError:
                return False
        if self._root_pid is None:
            return True
        return _descends_from(pid, self._root_pid)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            try:
                line = await asyncio.wait_for(
                    reader.readuntil(b"\n"), SCRIPT_TOOL_HANDSHAKE_SECONDS)
            except (asyncio.LimitOverrunError, ValueError):
                await self._reply(writer, {"ok": False, "error": "request too large"})
                return
            except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError):
                return
            if len(line) > SCRIPT_TOOL_REQUEST_MAX_BYTES:
                await self._reply(writer, {"ok": False, "error": "request too large"})
                return
            try:
                request = json.loads(line.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                await self._reply(writer, {"ok": False, "error": "request is not JSON"})
                return
            reply = await self.handle_request(request)
            await self._reply(writer, reply)
        except Exception:  # noqa: BLE001  # never crash the server
            logger.warning("script tool bridge: request failed", exc_info=True)
            try:
                await self._reply(writer, {"ok": False, "error": "internal error"})
            except Exception:  # noqa: BLE001
                pass
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass

    async def _reply(self, writer, payload: dict) -> None:
        writer.write((json.dumps(payload, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
        await writer.drain()

    def _token_ok(self, token: Any) -> bool:
        if not isinstance(token, str) or not self.token or len(token) > 256:
            return False
        try:
            return hmac.compare_digest(token.encode("utf-8"), self.token.encode("utf-8"))
        except (UnicodeEncodeError, TypeError):
            return False

    async def handle_request(self, request: Any) -> dict:
        """Check and run one script request. Public for tests."""
        if not isinstance(request, dict):
            return {"ok": False, "error": "bad request"}
        if self.closed:
            return {"ok": False, "error": "invalid or expired token (the script has ended)"}
        if not self._token_ok(request.get("token")):
            return {"ok": False, "error": "invalid or expired token"}
        tool = str(request.get("tool") or "").strip()
        args = request.get("args")
        if not isinstance(args, dict):
            return {"ok": False, "error": "args must be an object"}
        async with self._lock:
            if self.closed:
                return {"ok": False, "error": "the script has ended"}
            if len(self.calls) >= SCRIPT_TOOL_MAX_CALLS:
                return {"ok": False, "error": f"call limit reached ({SCRIPT_TOOL_MAX_CALLS} per script)"}
            now = time.monotonic()
            self._times = [t for t in self._times if now - t < 60]
            if len(self._times) >= SCRIPT_TOOL_MAX_PER_MINUTE:
                return {"ok": False, "error": f"rate limit ({SCRIPT_TOOL_MAX_PER_MINUTE} calls per minute)"}
            self._times.append(now)
            record = {"tool": tool, "args": _short(json.dumps(args, ensure_ascii=False)), "running": True}
            self.calls.append(record)
            from core.off_loop import spawn
            task = spawn(self._dispatch(tool, args, record), keep=self._pending, context=self._context.copy())
            task.add_done_callback(lambda _t, r=record: r.pop("running", None))
            try:
                # Never cancel mid-flight: past timeout script hears unknown.
                return await asyncio.wait_for(asyncio.shield(task), SCRIPT_TOOL_CALL_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                record["outcome_unknown"] = True
                return {"ok": False, "outcome_unknown": True,
                        "error": (f"{tool}: still running after {SCRIPT_TOOL_CALL_TIMEOUT_SECONDS}s; "
                                  "outcome unknown, do not retry")}

    async def _dispatch(self, tool: str, args: dict, record: dict) -> dict:
        refusal = self._refusal(tool)
        if refusal:
            record["refused"] = True
            return {"ok": False, "error": refusal}
        from src.tools.types import ToolBlock
        content = json.dumps(args, ensure_ascii=False)
        block = ToolBlock(tool, content)
        run_security = self.run["run_security"]

        gate_security = dataclasses.replace(
            run_security, external_untrusted_context_seen=True,
            external_sources=[*run_security.external_sources, "script"])
        from src.trust.approvals import reviewer
        decision = gate_security.decision_for(tool, content)
        decision, block_reason, _review = await reviewer.gate(
            gate_security, decision, tool, content,
            list(self.run.get("parent_messages") or []),
            self.run.get("endpoint_url"), self.run.get("model"),
            self.run.get("headers"), owner=self.owner,
        )
        if gate_security.current_decision_id:
            run_security.current_decision_id = gate_security.current_decision_id
        if block_reason:
            record["refused"] = True
            return {"ok": False, "error": f"{tool}: blocked: {block_reason}"}
        if not decision.allowed:
            record["held"] = True
            return {"ok": False, "held": True,
                    "error": (f"{tool}: held for approval ({decision.reason or 'approval required'}). "
                              "It was not run; the agent has to make this call directly.")}

        from src.tools.runtime.journal import execute_action, propose_action
        from src.tools.execution import execute_tool_block
        action = propose_action(block)
        _desc, result = await execute_action(
            execute_tool_block, action, block,
            session_id=self.session_id,
            disabled_tools=set(self.disabled),
            owner=self.owner,
            workspace=self.workspace,
            tool_policy=self.tool_policy,
            security_context=run_security,
            client_runtime_context=self.run.get("client_runtime_context"),
        )
        if not isinstance(result, dict):
            result = {"output": str(result)}
        failed = bool(result.get("error")) or result.get("exit_code") not in (0, None)
        record["failed"] = failed
        from src.trust.capabilities import tool_result_should_arm_gate
        if tool_result_should_arm_gate(tool, result, content):
            run_security.external_untrusted_context_seen = True
            if "script tool result" not in run_security.external_sources:
                run_security.external_sources.append("script tool result")
            run_security.persist_chat_taint()
            self.outside_read = True
        self.untrusted = True
        payload = _cap_result(result)
        if failed:
            return {"ok": False, "error": str(result.get("error") or "tool call failed"),
                    "result": payload, "untrusted": True}
        return {"ok": True, "result": payload, "untrusted": True}

    def _refusal(self, tool: str) -> Optional[str]:
        from src.constants import TOOL_RETIRED
        if tool in TOOL_RETIRED:
            return TOOL_RETIRED[tool]
        if not tool:
            return "tool name is required"
        if tool in DENIED_TOOLS:
            return f"{tool} cannot be called from a script"
        if tool in self.disabled:
            return self._noted(tool) or f"{tool} is off for this turn"
        policy = self.tool_policy
        try:
            if policy is not None and policy.blocks(tool):
                return f"{tool} is blocked by the tool policy"
        except Exception:  # noqa: BLE001
            return f"{tool} is blocked by the tool policy"
        try:
            from src.tools.turn_contract import active_turn_contract
            contract = self._context.run(active_turn_contract)
        except Exception:  # noqa: BLE001
            contract = None
        if contract is not None:
            if not self._context.run(contract.admit, tool):
                return self._context.run(contract.mcp_refusal, tool) or self._noted(tool) or f"{tool} is not available in this turn (not offered to it)"
            return None
        try:
            from src.tools.execution import _offered_tool_names
            offered = self._context.run(_offered_tool_names)
        except Exception:  # noqa: BLE001
            offered = None
        if offered is not None and tool not in offered:
            return self._noted(tool) or f"{tool} is not available in this turn (not offered to it)"
        return None

    def _noted(self, tool: str) -> str:
        """The turn's noted refusal cause ("" = none)."""
        if not callable(self._denial_note):
            return ""
        try:
            return self._context.run(self._denial_note, tool)
        except Exception:  # noqa: BLE001
            return ""


def _short(text: str, limit: int = 300) -> str:
    from core.text_clip import clip
    return clip(text or "", limit)


def _cap_result(result: dict) -> dict:
    encoded = json.dumps(result, ensure_ascii=False, default=str)
    if len(encoded) <= SCRIPT_TOOL_RESULT_MAX_CHARS:
        return json.loads(encoded)
    return {"output": encoded[:SCRIPT_TOOL_RESULT_MAX_CHARS],
            "truncated": True, "exit_code": result.get("exit_code")}


def _sh_quote(value: str) -> str:
    return "'" + str(value).replace("'", "'\"'\"'") + "'"


@asynccontextmanager
async def open_bridge(tool: str, ctx: dict, *, remote: bool, content: Any = None):
    """Started bridge, or None (script runs without tools)."""
    if content is not None and not script_uses_tools(tool, content):
        yield None
        return
    run = _current_run() if bridge_enabled(remote) else None
    if run is None or tool not in ("bash", "python"):
        yield None
        return
    try:
        from src.tools.execution import get_active_workspace
        workspace = get_active_workspace() or run.get("workspace")
    except Exception:  # noqa: BLE001
        workspace = run.get("workspace")
    bridge = ScriptToolBridge(
        tool=tool, owner=ctx.get("owner"), session_id=ctx.get("session_id"),
        disabled_tools=ctx.get("disabled_tools"), tool_policy=ctx.get("tool_policy"),
        workspace=workspace, run=run, remote=remote, denial_note=ctx.get("denial_note"))
    try:
        await bridge.start()
    except OSError:
        logger.warning("script tool bridge: could not start", exc_info=True)
        await bridge.close()
        yield None
        return
    try:
        yield bridge
    finally:
        await bridge.close()
