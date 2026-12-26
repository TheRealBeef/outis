import asyncio
import ast
import logging
import os
import re
import shlex
import secrets
import shutil
import subprocess
import sys
import time
from typing import Optional
from urllib.parse import urlparse, urlsplit, urlunsplit

import httpx

from src.sandbox import containment
from core.path_confinement import is_under
from src.tools.utils import invalid_args, tool_args, tool_text
from src.constants import (
    AGENT_ISOLATED_TMP_DIRNAME,
    LEGACY_TUI_BRIDGE_TOKEN_HEADER,
    TOOL_RESULT_MAX_CHARS,
    TOOL_OUTPUT_CAPTURE_CHARS,
    TUI_BRIDGE_TOKEN_HEADER,
    WORKSPACE_MOUNT,
)

logger = logging.getLogger(__name__)


def _pings_workspace(execute):
    """A launched shell / python call may have written files: open Files / Workspace views refetch (throttled per
    chat, src.workspace.files.shell_exited)."""
    import functools

    @functools.wraps(execute)
    async def wrapper(self, content, ctx):
        out = None
        try:
            out = await execute(self, content, ctx)
            return out
        finally:
            if not (isinstance(out, dict) and (out.get("not_launched") or out.get("blocked"))):
                try:
                    from src.workspace import files as workspace_files
                    workspace_files.shell_exited((ctx or {}).get("owner"), (ctx or {}).get("session_id"))
                except Exception:
                    logger.debug("shell exit ping skipped", exc_info=True)
    return wrapper


def _result_cap() -> int:
    """Turn per-result size (src/tools/budget.py)."""
    from src.tools.budget import current
    return current().result_chars

DEFAULT_BASH_TIMEOUT = 120
DEFAULT_PYTHON_TIMEOUT = 60 * 60

_HOST_SHELL_BRIDGE_HOSTS = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}
IS_WINDOWS = sys.platform.startswith("win")
_HOST_SHELL_CANCEL_TASKS: set[asyncio.Task] = set()


def _ffmpeg_unicode_drawtext_needs_fontfile(command: str) -> bool:
    """Require explicit font for non-ASCII ffmpeg text (fallback gives tofu)."""
    text = str(command or "")
    lowered = text.lower()
    return (
        bool(re.search(r"\bffmpeg\b", lowered))
        and "drawtext" in lowered
        and "fontfile" not in lowered
        and any(ord(char) > 127 for char in text)
    )


def _resolve_fontfile_for_text(text: str) -> str:
    """Host font covering first requested non-ASCII codepoint."""
    codepoint = next((ord(char) for char in str(text or "") if ord(char) > 127), None)
    matcher = shutil.which("fc-match")
    if codepoint is None or not matcher:
        return ""
    try:
        completed = subprocess.run(
            [matcher, "-f", "%{file}", f":charset={codepoint:04x}"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    candidate = str(completed.stdout or "").strip().splitlines()[0:1]
    if completed.returncode != 0 or not candidate:
        return ""
    path = candidate[0].strip()
    return path if os.path.isfile(path) else ""


async def _cancel_host_shell_bridge_request(
    url: str, token: str, request_id: str,
) -> None:
    if not token or not is_host_shell_bridge_url_allowed(url):
        return
    target = host_shell_bridge_endpoint_url(url, "/cancel")
    try:
        timeout = httpx.Timeout(5.0, connect=2.0, write=2.0, pool=2.0)
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            await client.post(
                target,
                json={"request_id": request_id},
                headers=tui_bridge_headers(token),
            )
    except Exception:
        pass


def find_bash() -> Optional[str]:
    """Real Bash for native Windows runs."""
    candidates = [
        shutil.which("bash"),
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files (x86)\Git\bin\bash.exe",
    ]
    return next((path for path in candidates if path and os.path.isfile(path)), None)


async def _create_bash_subprocess(
    command: str,
    *,
    cwd: Optional[str] = None,
    env: Optional[dict] = None,
):
    """Spawn Bash directly, avoiding cmd.exe and stray tmux."""
    if IS_WINDOWS:
        bash = find_bash()
        if not bash:
            raise RuntimeError(
                "Git Bash is required for the Bash tool on Windows; install Git for Windows."
            )
        return await asyncio.create_subprocess_exec(
            bash,
            "-c",
            str(command or ""),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            cwd=cwd,
        )
    kwargs = {"cwd": cwd} if cwd is not None else {}
    return await asyncio.create_subprocess_shell(command, **kwargs)


def _host_shell_requires_detach(command: str) -> bool:
    """Commands that must detach from interactive turn."""
    text = str(command or "").strip()
    if not text:
        return False
    first = next((line.strip().lower() for line in text.splitlines() if line.strip()), "")
    if first in {"#!bg", "#bg", "# bg", "#background", "# background", "@background", "# @background"}:
        return True
    match = re.search(r"\bsleep\s+(\d+(?:\.\d+)?)\b", text, re.IGNORECASE)
    if match:
        try:
            return float(match.group(1)) >= 20
        except ValueError:
            return False
    return False


def _host_shell_should_auto_poll(command: str) -> bool:
    """Poll implicit long-sleep jobs: no false completion."""
    text = str(command or "").lower()
    if not _host_shell_requires_detach(command):
        return False
    return not any(
        marker in text
        for marker in ("#!bg", "#bg", "# bg", "#background", "# background", "@background")
    )


def _docker_default_gateway_ips() -> set[str]:
    gateways: set[str] = set()
    try:
        with open("/proc/net/route", "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh.readlines()[1:]:
                parts = line.split()
                if len(parts) < 3 or parts[1] != "00000000":
                    continue
                raw = parts[2]
                if len(raw) != 8:
                    continue
                octets = [str(int(raw[i:i + 2], 16)) for i in range(6, -1, -2)]
                gateways.add(".".join(octets))
    except Exception:
        return set()
    return gateways


def _is_private_bridge_ip(host: str) -> bool:
    """LAN + CGNAT/Tailscale IPs a remote TUI may advertise; 172.16/12 excluded (containers)."""
    parts = host.split(".")
    if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        return False
    a, b = int(parts[0]), int(parts[1])
    if a == 10:
        return True
    if a == 192 and b == 168:
        return True
    if a == 100 and 64 <= b <= 127:
        return True
    return False


def is_host_shell_bridge_url_allowed(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if parsed.scheme != "http" or not parsed.netloc or parsed.username or parsed.password:
        return False
    if (
        host not in _HOST_SHELL_BRIDGE_HOSTS
        and host not in _docker_default_gateway_ips()
        and not _is_private_bridge_ip(host)
    ):
        return False
    if parsed.path not in ("", "/run"):
        return False
    if parsed.query or parsed.fragment:
        return False
    return True


def tui_bridge_headers(token: str) -> dict[str, str]:
    """TUI bridge auth headers. Plus legacy Odysseus name."""
    return {TUI_BRIDGE_TOKEN_HEADER: token, LEGACY_TUI_BRIDGE_TOKEN_HEADER: token}


def host_shell_bridge_endpoint_url(url: str, path: str) -> str:
    """Replace bridge URL path, keep authority."""
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def _replace_workspace_alias(content: str, cwd: str) -> str:
    """Map virtual /workspace paths, leave absolute host paths."""
    return re.sub(
        r"(^|[\s'\"=:(\[,])/workspace(?=$|[/\s'\"`),;\]])",
        lambda match: match.group(1) + cwd,
        str(content or ""),
    )


# : Roots argv mounts itself; never bind.
_NAMESPACE_MOUNTED_ROOTS = ("/usr", "/home", "/mnt")

# : Bind must never overlay these: would undo namespace.
_NAMESPACE_RESERVED_DESTS = frozenset({
    "/", "/tmp", "/var", "/opt", "/etc", WORKSPACE_MOUNT,
    "/root", "/run", "/proc", "/dev", "/sys", *_NAMESPACE_MOUNTED_ROOTS,
})


def _namespace_visible_without_bind(path: str) -> bool:
    """True when ``path`` reachable via argv-mounted root."""
    return any(is_under(root, path) for root in _NAMESPACE_MOUNTED_ROOTS)


def _namespace_dir_chain(path: str) -> list[str]:
    """``--dir`` args for ancestors argv must create."""
    if _namespace_visible_without_bind(path):
        return []
    parents: list[str] = []
    parent = os.path.dirname(path)
    while parent not in ("/", "", "/tmp", "/etc", WORKSPACE_MOUNT, *_NAMESPACE_MOUNTED_ROOTS):
        parents.append(parent)
        parent = os.path.dirname(parent)
    args: list[str] = []
    for directory in reversed(parents):
        args.extend(("--dir", directory))
    return args


def _isolated_tmp_dir(cwd: str) -> str:
    """Workspace-local stand-in for host ``/tmp``; best-effort."""
    path = os.path.join(cwd, AGENT_ISOLATED_TMP_DIRNAME)
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        pass
    return path


def _execution_boundary(
    cwd: str, *, wall_clock_s: int = DEFAULT_BASH_TIMEOUT,
) -> "containment.ContainmentProbe":
    """What host can enforce for agent command in ``cwd``. Network inherited (loopback services)."""
    try:
        return containment.probe(
            containment.agent_spec(
                workspace=cwd,
                env={},
                wall_clock_s=wall_clock_s,
                max_output_bytes=TOOL_RESULT_MAX_CHARS,
            )
        )
    except ValueError as exc:
        # Unusable workspace: fail closed with message, no traceback.
        logger.warning(
            "execution boundary: cannot probe containment for workspace %r (%s); "
            "treating every required dimension as unenforced",
            cwd, exc,
        )
        return containment.ContainmentProbe(
            mechanism="none",
            enforced=frozenset(),
            degraded=(),
            unenforced_required=tuple(sorted(containment.DEFAULT_REQUIRED)),
            mode=containment.CONTAINMENT_MODE,
        )


ALIAS_REWRITE_MECHANISM = "workspace_alias_rewrite"

_ALIAS_FALLBACK_LOGGED = False


def _filesystem_boundary_block(mechanism: str, mode: str, *, confined: bool) -> dict:
    """``containment`` block for self-built spawns: filesystem dimension only.

    These spawns set no process group / group kill, so claiming those would be false.
    """
    return {
        "mechanism": mechanism,
        "mode": mode,
        "enforced": [containment.FILESYSTEM] if confined else [],
        "unenforced_required": [] if confined else [containment.FILESYSTEM],
        "contained": confined,
        "executed": True,
        "reported_dimensions": [containment.FILESYSTEM],
    }


def _contained_command(
    content: str,
    cwd: str,
    *,
    chdir: str = WORKSPACE_MOUNT,
    interpreter_prefix: str | None = None,
) -> tuple[str, dict, bool]:
    """Resolve ``content`` into strongest runnable form.

    Returns ``(command, containment_block, confined)``.
    :raises containment.ContainmentUnavailable: enforcing, no filesystem containment.
    """
    probe = _execution_boundary(cwd)
    wrapped = _wrap_workspace_namespace(
        content, cwd, chdir=chdir, interpreter_prefix=interpreter_prefix,
    )
    if wrapped is not None:
        return wrapped, _filesystem_boundary_block(
            probe.mechanism, probe.mode, confined=True,
        ), True
    if probe.mode == containment.MODE_ENFORCING:
        raise containment.ContainmentUnavailable(
            frozenset({containment.FILESYSTEM}), ALIAS_REWRITE_MECHANISM,
        )
    global _ALIAS_FALLBACK_LOGGED
    if not _ALIAS_FALLBACK_LOGGED:
        _ALIAS_FALLBACK_LOGGED = True
        logger.warning(
            "execution boundary: no filesystem containment is available on this "
            "host (mechanism %r); agent commands fall back to the %s, which is "
            "a path rewrite and not a boundary. Reported per command in the "
            "result's containment block.",
            probe.mechanism, ALIAS_REWRITE_MECHANISM,
        )
    return (
        _replace_workspace_alias(content, cwd),
        _filesystem_boundary_block(
            ALIAS_REWRITE_MECHANISM, probe.mode, confined=False,
        ),
        False,
    )


def _wrap_workspace_namespace(
    content: str,
    cwd: str,
    *,
    chdir: str = WORKSPACE_MOUNT,
    interpreter_prefix: str | None = None,
) -> str | None:
    """Run shell command, workspace mounted at /workspace (bwrap)."""
    if IS_WINDOWS or not containment._bwrap_available():
        return None
    readonly = [path for path in ("/home", "/mnt") if os.path.isdir(path)]
    if interpreter_prefix:
        prefix = os.path.abspath(interpreter_prefix)
        resolved_prefix = os.path.realpath(prefix)
        already_visible = _namespace_visible_without_bind(prefix)
        # Only specific interpreter trees; never overlay root / tmpfs / workspace. Reject symlinked prefixes
        # (bwrap would bind elsewhere).
        has_environment_layout = (
            os.path.isfile(os.path.join(prefix, "pyvenv.cfg"))
            or (
                os.path.isfile(os.path.join(prefix, "bin", "python"))
                and os.path.isdir(os.path.join(
                    prefix, "lib", f"python{sys.version_info.major}.{sys.version_info.minor}",
                ))
            )
        )
        if (
            not already_visible
            and prefix == resolved_prefix
            and prefix not in _NAMESPACE_RESERVED_DESTS
            and len(prefix.split(os.sep)) >= 3
            and os.path.isdir(prefix)
            and has_environment_layout
        ):
            readonly.append(prefix)
    spec = containment.ContainmentSpec(
        workspace=cwd, env={}, wall_clock_s=DEFAULT_BASH_TIMEOUT,
        readonly_extra=tuple(readonly),
    )
    args = containment._bwrap_prefix(spec)
    args[-1] = chdir
    args.extend(("/bin/bash", "-lc", content))
    return shlex.join(args)


def _owned_spec(cwd: str, env: Optional[dict], timeout: int, readonly_extra: tuple = (),
                extra_env: Optional[dict] = None) -> containment.ContainmentSpec:
    """Server-defined boundary for native execution tools."""
    readonly = []
    for prefix in (sys.prefix, sys.base_prefix):
        prefix = os.path.realpath(prefix)
        visible = any(is_under(root, prefix) for root in ("/usr", "/etc"))
        if not visible and prefix not in _NAMESPACE_RESERVED_DESTS:
            readonly.append(prefix)
    from src.tools.execution import _agent_subprocess_env
    clean_env = _agent_subprocess_env() if env is None else dict(env)
    if extra_env:
        clean_env.update(extra_env)
    return containment.agent_spec(
        cwd, clean_env, timeout,
        readonly_extra=tuple(dict.fromkeys([*readonly, *readonly_extra])),
        max_output_bytes=TOOL_OUTPUT_CAPTURE_CHARS,
    )


async def _run_owned_command(command, ctx: dict, *, tool: str, timeout: int, argv: bool = False,
                             readonly_extra: tuple = (), bridge=None) -> dict:
    from src.tools.execution import agent_cwd, _truncate

    grant = None
    launch = None
    result = None
    try:
        from src.tools.runtime.process_resources import require_launch, publish_launch, validate_launch_spec
        from src.tools.runtime.authority import active_request_authority
        launch = require_launch(tool, cwd=agent_cwd())
        authority = active_request_authority()
        if (str(ctx.get("owner") or "").strip().casefold(), str(ctx.get("session_id") or "")) != (
                authority.owner, authority.session_id):
            raise ValueError("Native producer owner or session changed")
        # Bridge config via inherited pipe fd, never argv / env.
        bridge_fd = bridge.config_fd() if bridge is not None else None
        spec = _owned_spec(agent_cwd(), ctx.get("subproc_env"), timeout, readonly_extra,
                           extra_env={"ODY_TOOLS_FD": str(bridge_fd)} if bridge_fd is not None else None)
        validate_launch_spec(launch, spec)
        grant = containment.acquire(
            spec,
            owner=str(ctx.get("session_id") or ctx.get("owner") or tool),
        )
        containment._update_record(grant.id, launch_generation=launch.generation)
        publish_launch(launch, authority, grant.id)
        if containment.FILESYSTEM not in grant.enforced:
            if argv:
                command = [*command[:-1], _replace_workspace_alias(command[-1], grant.workspace)]
            else:
                command = _replace_workspace_alias(command, grant.workspace)
        result = await containment.run(
            grant, command, argv=argv, progress_cb=ctx.get("progress_cb"),
            **({"pass_fds": (bridge_fd,), "on_spawn": bridge.bind_process}
               if bridge_fd is not None else {}))
        from src.tools.runtime.process_resources import attach_containment_processes
        attach_containment_processes(launch, grant.id)
    except containment.ContainmentUnavailable as exc:
        return containment.unavailable_tool_result(exc, tool=tool)
    except (OSError, RuntimeError, ValueError) as exc:
        if grant is not None:
            record = containment._load_records().get(grant.id, {})
            if not record.get("pid") and not record.get("release"):
                containment.release(grant, grace_s=0)
        boundary = result.grant.to_dict() if result is not None else grant.to_dict() if grant else {}
        boundary["executed"] = result is not None or bool(getattr(exc, "containment_executed", False))
        if result is None and not getattr(exc, "containment_established", False):
            boundary.update(contained=False, enforced=[])
        return {"error": f"{tool}: execution failed: {exc}", "exit_code": 1,
                "containment": boundary,
                **({"failure_kind": "resource_linkage_unavailable",
                    "teardown": result.release.to_dict() if result.release else {"dead": False}}
                   if result is not None else {})}
    finally:
        if launch is not None and grant is not None:
            record = containment._load_records().get(grant.id, {})
            if (record.get("launch_generation") == launch.generation
                    and (record.get("release") or {}).get("dead") is True):
                from src.tools.runtime.process_resources import retire_launch
                try:
                    retire_launch(launch, grant.id)
                except (OSError, ValueError, TypeError):
                    logger.warning("Foreground launch publication retirement failed", exc_info=True)

    boundary = result.grant.to_dict()
    boundary["executed"] = True
    teardown = result.release.to_dict() if result.release else {"dead": False}
    output = result.stdout.rstrip()
    if result.stderr.rstrip():
        output = (output + "\nSTDERR: " + result.stderr.rstrip()).strip()
    truncated = result.output_truncated or len(output) > _result_cap()
    capture_note = " Captured output was truncated." if truncated else ""
    common = {"containment": boundary, "teardown": teardown, "output_truncated": truncated}
    if not teardown["dead"]:
        return {**common, "error": f"{tool}: process teardown could not verify death.{capture_note}",
                "failure_kind": "process_teardown_failed", "exit_code": 1,
                "stdout": _truncate(result.stdout),
                "stderr": _truncate(result.stderr)}
    if result.timed_out:
        return {**common, "error": f"{tool}: timed out after {timeout}s; process tree terminated.{capture_note}",
                "exit_code": 124, "timed_out": True, "stdout": _truncate(result.stdout),
                "stderr": _truncate(result.stderr)}
    if tool == "python":
        child_failure = _python_child_runtime_failure(result.stdout, result.stderr, result.exit_code)
        if child_failure:
            return {**common, "error": _truncate("python: a child operation failed despite a zero Python exit status:\n" + child_failure),
                    "exit_code": 1, "stderr": _truncate(result.stderr)}
    if result.output_truncated:
        output = output + "\n…[output truncated by containment capture limit]…"
    from src.constants import TOOL_QUIET_EXIT_KEY
    quiet = tool == "bash" and result.exit_code == 1 and not result.stderr.strip()
    return {**common, "output": _truncate(output, capture_cut=TOOL_OUTPUT_CAPTURE_CHARS if result.output_truncated
                                         else None) or "(no output)",
            "exit_code": result.exit_code if result.exit_code is not None else 1,
            **({TOOL_QUIET_EXIT_KEY: True} if quiet else {})}


SUDO_PATTERN = re.compile(r"(?:^|[;&|]\s*)sudo\b|^\s*sudo\b", re.IGNORECASE)


class BashTool:
    @_pings_workspace
    async def execute(self, content: str, ctx: dict) -> dict:
        from src.tools.execution import agent_cwd, _truncate
        if isinstance(content, dict):
            content = str(content.get("command") or content.get("cmd") or content.get("code") or "")
        content = str(content or "").strip()
        if not content:
            return invalid_args("bash: command is required; no command was executed")
        if SUDO_PATTERN.search(content):
            return {
                "error": "bash: sudo/privilege escalation is unavailable in agent execution",
                "exit_code": 1, "not_launched": True,
            }
        from src.trust.keyvault import bound_values
        if bound_values.active() is None and re.search(r"\b(?:curl|wget)\b[^\n]*https?://", content, re.IGNORECASE):
            return {
                "error": (
                    "bash: ad-hoc HTTP downloads are disabled when native web tools are "
                    "available. Use web_fetch (with query) for online PDFs or a concrete "
                    "page, or web_search for discovery. For PDF extraction "
                    "tasks, treat web_fetch as the download+scan step: extract the "
                    "requested values, then create the requested output artifacts directly "
                    "from that evidence instead of trying curl/wget again."
                ),
                "exit_code": 1, "not_launched": True,
            }
        from src.tools.runtime.process_resources import require_launch
        from src.tools.runtime.resources import ResourceIdentityError
        try:
            require_launch("bash", cwd=agent_cwd(), content=content)
        except ResourceIdentityError as error:
            return {"error": str(error), "exit_code": 1, "blocked": True, "failure_kind": "resource_identity_denied"}
        from src.sandbox.remote_shell import remote_target
        from src.sandbox.script_bridge import open_bridge
        from src.tools.runtime.authority import cause_sentence  # Refusals name their cause
        async with open_bridge("bash", {**ctx, "denial_note": cause_sentence}, remote=bool(remote_target()),
                               content=content) as bridge:
            result = await self._run(content, ctx, bridge)
            if bridge is None:
                return result
            await bridge.finish()
            return bridge.apply_to_result(result)

    async def _run(self, content: str, ctx: dict, bridge) -> dict:
        from src.tools.execution import agent_cwd
        from src.sandbox.remote_shell import remote_target, run_remote
        if remote_target():
            # Run in sandbox container, never app container.
            if bridge is not None:
                return await run_remote(bridge.prefix("bash", python_exe="python3") + content,
                                        tool="bash", timeout=DEFAULT_BASH_TIMEOUT,
                                        forward=(bridge.script_address, bridge.local_address),
                                        config=bridge.config_line(), on_spawn=bridge.bind_process)
            return await run_remote(content, tool="bash", timeout=DEFAULT_BASH_TIMEOUT)
        if _ffmpeg_unicode_drawtext_needs_fontfile(content):
            resolved_font = _resolve_fontfile_for_text(content)
            resolved_hint = (
                f" Host fontconfig resolved a covering font at `{resolved_font}`; "
                f"pass `fontfile={resolved_font}`."
                if resolved_font
                else ""
            )
            return {
                "error": (
                    "bash: ffmpeg drawtext with non-ASCII text requires an explicit "
                    "fontfile to avoid missing-glyph boxes."
                    + resolved_hint
                    + " If needed, resolve another suitable installed font with "
                    "`fc-match -f '%{file}' ':charset=<hex-codepoint>'`, then pass that "
                    "path as `drawtext=fontfile=...` and rerun the command."
                ),
                "exit_code": 1,
            }
        if "/tmp/" in content:
            isolated_tmp = _isolated_tmp_dir(agent_cwd())
            content = content.replace("/tmp/", isolated_tmp.rstrip("/") + "/")
        if bridge is not None:
            content = bridge.prefix("bash", python_exe=sys.executable or "python3") + content
        return await _run_owned_command(content, ctx, tool="bash", timeout=DEFAULT_BASH_TIMEOUT,
                                        bridge=bridge)

class HostShellTool:
    @_pings_workspace
    async def execute(self, content: str, ctx: dict) -> dict:
        from src.tools.execution import _truncate

        try:
            args = tool_args(content) if tool_text(content).startswith("{") else {}
        except ValueError:
            args = {}
        command = str(
            args.get("command")
            or args.get("cmd")
            or (tool_text(content) if not args else "")
            or ""
        ).strip()
        runtime = ctx.get("client_runtime_context")
        if not isinstance(runtime, dict):
            return {"error": "host_shell: no TUI host bridge advertised", "exit_code": 1}
        bridge = runtime.get("host_shell_bridge") or runtime.get("hostShellBridge")
        if not isinstance(bridge, dict):
            return {"error": "host_shell: no TUI host bridge advertised", "exit_code": 1}

        url = str(bridge.get("url") or "").strip()
        token = str(bridge.get("token") or "").strip()
        parsed = urlparse(url)
        if not is_host_shell_bridge_url_allowed(url):
            return {"error": "host_shell: invalid bridge URL", "exit_code": 1}
        if not token:
            return {"error": "host_shell: bridge token missing", "exit_code": 1}
        run_url = host_shell_bridge_endpoint_url(url, "/run")

        job_id = str(args.get("job_id") or "").strip()
        if not command and not job_id:
            return invalid_args("host_shell: command or job_id required")

        try:
            requested_timeout = int(args.get("timeout") or 30)
        except Exception:
            requested_timeout = 30
        timeout = max(1, min(requested_timeout, 120))

        from src.sandbox import containment
        from src.tools.execution import agent_cwd

        sanitized_endpoint = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" if parsed.scheme and parsed.netloc else "host_shell_bridge"
        owner = str(ctx.get("session_id") or ctx.get("owner") or "host_shell")
        spec = _owned_spec(agent_cwd(), ctx.get("subproc_env"), timeout)
        grant = containment.declare_external_bridge(spec, owner=owner, endpoint=sanitized_endpoint)
        boundary = grant.to_dict()
        boundary["executed"] = False

        request_body: dict[str, object] = {"timeout": timeout}
        request_id = ""
        if job_id:
            request_body["job_id"] = job_id
        else:
            request_body["command"] = command
            if bool(args.get("detach")) or _host_shell_requires_detach(command):
                request_body["detach"] = True
            else:
                request_id = secrets.token_urlsafe(18)
                request_body["request_id"] = request_id

        try:
            async with httpx.AsyncClient(timeout=timeout + 5, trust_env=False) as client:
                resp = await client.post(
                    run_url,
                    json=request_body,
                    headers=tui_bridge_headers(token),
                )
                if resp.status_code >= 400:
                    return {
                        "error": f"host_shell: bridge returned HTTP {resp.status_code}",
                        "exit_code": 1,
                        "host_bridge": "tui",
                        "containment": boundary,
                    }
                data = resp.json()

                if (
                    not job_id
                    and _host_shell_should_auto_poll(command)
                    and isinstance(data, dict)
                    and data.get("job_id")
                    and data.get("status") == "running"
                ):
                    auto_job_id = str(data["job_id"])
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline:
                        await asyncio.sleep(0.25)
                        poll = await client.post(
                            run_url,
                            json={"job_id": auto_job_id},
                            headers=tui_bridge_headers(token),
                        )
                        if poll.status_code >= 400:
                            return {
                                "error": f"host_shell: bridge returned HTTP {poll.status_code}",
                                "exit_code": 1,
                                "host_bridge": "tui",
                                "containment": boundary,
                            }
                        data = poll.json()
                        if not isinstance(data, dict):
                            continue
                        if data.get("status") in {"running", "unknown"}:
                            continue
                        if data.get("status") != "running":
                            break
                    if isinstance(data, dict) and data.get("status") in {"running", "unknown"}:
                        data = {
                            **data,
                            "status": "running",
                            "detached": True,
                            "job_id": auto_job_id,
                            "output": "host job still running; poll the returned job_id",
                            "exit_code": 0,
                        }
        except asyncio.CancelledError:
            if request_id:
                from core.off_loop import spawn
                spawn(_cancel_host_shell_bridge_request(url, token, request_id), keep=_HOST_SHELL_CANCEL_TASKS,
                      name=f"cancel-host-shell-{request_id[:24]}")
            raise
        except Exception as e:
            return {"error": f"host_shell: bridge call failed: {e}", "exit_code": 1, "containment": boundary}

        if not isinstance(data, dict):
            return {"error": "host_shell: bridge returned invalid payload", "exit_code": 1, "containment": boundary}
        if data.get("error"):
            return {
                "error": _truncate(str(data["error"])),
                "exit_code": 1,
                "host_bridge": "tui",
                "containment": boundary,
            }
        stdout = str(data.get("stdout") or data.get("output") or "")
        stderr = str(data.get("stderr") or "")
        raw_exit_code = data.get("exit_code")
        if raw_exit_code is None:
            raw_exit_code = data.get("returncode")
        no_exit = raw_exit_code is None
        if isinstance(raw_exit_code, bool) or not (no_exit or isinstance(raw_exit_code, int)):
            return {
                "error": "host_shell: bridge returned an invalid exit_code",
                "exit_code": 1,
                "host_bridge": "tui",
                "containment": boundary,
            }
        exit_code = raw_exit_code
        output = stdout.rstrip()
        if stderr.strip():
            output = (output + "\nSTDERR: " + stderr.strip()).strip() if output else "STDERR: " + stderr.strip()
        boundary["executed"] = True
        result = {
            "output": _truncate(output) or "(no output)",
            "exit_code": exit_code,
            "host_bridge": "tui",
            "containment": boundary,
        }
        for key in ("detached", "job_id", "status", "running", "finished", "cwd"):
            if key in data:
                result[key] = data[key]
        if no_exit and not (result.get("detached") or result.get("running") or result.get("status") == "running"):
            from src.tools import outcome as _outcome
            _outcome.set_outcome(result, "partial", "host gave no exit status; success unknown")
        return result

def _python_child_runtime_failure(stdout: str, stderr: str, returncode: int) -> str:
    """Nested-runtime failure hidden by Python exit 0."""
    if returncode != 0 or str(stdout or "").strip():
        return ""
    err = str(stderr or "").strip()
    if re.search(r"(?im)^xdg-open: no method available for opening\b", err):
        return err
    return ""


def _python_with_visible_final_expression(content: str) -> str:
    """REPL-like display of one final bare expression; script still runs once."""
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return content
    if not tree.body or not isinstance(tree.body[-1], ast.Expr):
        return content
    final = tree.body[-1]
    if (
        isinstance(final.value, ast.Call)
        and isinstance(final.value.func, ast.Name)
        and final.value.func.id == "print"
    ):
        return content
    result_name = "__outis_final_expression_value__"
    tree.body[-1:] = [
        ast.Assign(targets=[ast.Name(id=result_name, ctx=ast.Store())], value=final.value),
        ast.If(
            test=ast.Compare(
                left=ast.Name(id=result_name, ctx=ast.Load()),
                ops=[ast.IsNot()],
                comparators=[ast.Constant(value=None)],
            ),
            body=[ast.Expr(value=ast.Call(
                func=ast.Name(id="print", ctx=ast.Load()),
                args=[ast.Call(
                    func=ast.Name(id="repr", ctx=ast.Load()),
                    args=[ast.Name(id=result_name, ctx=ast.Load())],
                    keywords=[],
                )],
                keywords=[],
            ))],
            orelse=[],
        ),
    ]
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def _python_with_configured_import_paths(content: str, env: dict | None) -> str:
    """Expose configured package roots only under Python ``-I``."""
    raw = str((env or {}).get("OUTIS_PYTHON_TOOL_SITE_PACKAGES", ""))
    paths = [item for item in raw.split(os.pathsep) if item and os.path.isabs(item)]
    if not paths:
        return content
    return f"import site\n[site.addsitedir(path) for path in {paths!r}]\nexec(compile({content!r}, '<outis-python-tool>', 'exec'))"


class PythonTool:
    @_pings_workspace
    async def execute(self, content: str, ctx: dict) -> dict:
        from src.tools.execution import agent_cwd, _truncate
        from src.trust.keyvault import bound_values
        if bound_values.active() is None and (re.search(
            r"\b(?:requests\.(?:get|post|put|delete|request)|urllib\.request(?:\.\w+)?|httpx\.(?:get|post|request))\s*\(",
            content,
            re.IGNORECASE,
        ) and re.search(r"https?://", content, re.IGNORECASE) or (
            re.search(r"[\"'](?:curl|wget)[\"']", content, re.IGNORECASE)
            and re.search(r"https?://", content, re.IGNORECASE)
        )):
            return {
                "error": (
                    "python: ad-hoc HTTP access is disabled when native web tools are "
                    "available. Use web_fetch (with query) for online PDFs or a concrete "
                    "page, or web_search for discovery. For PDF extraction "
                    "tasks, treat web_fetch as the download+scan step: extract the "
                    "requested values, then create the requested output artifacts directly "
                    "from that evidence instead of trying requests/urllib again."
                ),
                "exit_code": 1, "not_launched": True,
            }
        from src.tools.runtime.process_resources import require_launch
        from src.tools.runtime.resources import ResourceIdentityError
        try:
            require_launch("python", cwd=agent_cwd(), content=content)
        except ResourceIdentityError as error:
            return {"error": str(error), "exit_code": 1, "blocked": True, "failure_kind": "resource_identity_denied"}
        from src.sandbox.remote_shell import remote_target
        from src.sandbox.script_bridge import open_bridge
        from src.tools.runtime.authority import cause_sentence  # Refusals name their cause
        async with open_bridge("python", {**ctx, "denial_note": cause_sentence}, remote=bool(remote_target()),
                               content=content) as bridge:
            result = await self._run(content, ctx, bridge)
            if bridge is None:
                return result
            await bridge.finish()
            return bridge.apply_to_result(result)

    async def _run(self, content: str, ctx: dict, bridge) -> dict:
        from src.tools.execution import agent_cwd
        from src.sandbox.remote_shell import remote_target, run_remote
        if remote_target():
            if bridge is not None:
                return await run_remote(bridge.prefix("python", python_exe="python3") + content,
                                        tool="python", timeout=DEFAULT_PYTHON_TIMEOUT,
                                        forward=(bridge.script_address, bridge.local_address),
                                        config=bridge.config_line(), on_spawn=bridge.bind_process)
            return await run_remote(content, tool="python", timeout=DEFAULT_PYTHON_TIMEOUT)
        if "/tmp/" in content:
            isolated_tmp = _isolated_tmp_dir(agent_cwd())
            content = content.replace("/tmp/", isolated_tmp.rstrip("/") + "/")
        if bridge is not None:
            content = bridge.prefix("python", python_exe=sys.executable or "python3") + content
        _subproc_env = ctx.get("subproc_env")
        content = _python_with_configured_import_paths(
            _python_with_visible_final_expression(content), _subproc_env
        )
        raw_paths = str((_subproc_env or {}).get("OUTIS_PYTHON_TOOL_SITE_PACKAGES", ""))
        roots = tuple(path for path in raw_paths.split(os.pathsep) if path and os.path.isabs(path))
        return await _run_owned_command(
            [sys.executable or "python", "-I", "-c", content], ctx,
            tool="python", timeout=DEFAULT_PYTHON_TIMEOUT, argv=True, readonly_extra=roots,
            bridge=bridge,
        )
