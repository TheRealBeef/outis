"""Agent shell in sandbox container over SSH.

Script via ssh stdin, run with stdin /dev/null under remote ``timeout``.
"""

from __future__ import annotations

import asyncio
import os
import re
import shlex
import time

from src.constants import TOOL_OUTPUT_CAPTURE_CHARS as MAX_REMOTE_OUTPUT  # noqa: E402
LOCAL_TIMEOUT_GRACE = 15

INTERPRETERS = {
    "bash": "bash -l",
    "python": '"${ody_py:-python3}" -I',
    "bash_clean": "env -u BASH_ENV -u ENV bash --noprofile --norc",
}
_KILLED = {124, 137, 143, 9, 15}


def remote_target() -> str:
    return os.environ.get("OUTIS_SHELL_SSH_TARGET", "").strip()


def remote_port() -> str:
    return os.environ.get("OUTIS_SHELL_SSH_PORT", "").strip()


def host_profile() -> dict | None:
    """SSH settings for "Run on host" (OUTIS_HOST_SHELL_SSH_*), or None."""
    from src.constants import (HOST_SHELL_SSH_KEY_DEFAULT, HOST_SHELL_SSH_KNOWN_HOSTS_DEFAULT,
                               HOST_SHELL_SSH_TARGET_ENV)
    target = os.environ.get(HOST_SHELL_SSH_TARGET_ENV, "").strip()
    if not target:
        return None
    return {
        "target": target,
        "key": os.environ.get("OUTIS_HOST_SHELL_SSH_KEY", HOST_SHELL_SSH_KEY_DEFAULT),
        "known": os.environ.get("OUTIS_HOST_SHELL_SSH_KNOWN_HOSTS", HOST_SHELL_SSH_KNOWN_HOSTS_DEFAULT),
        "port": os.environ.get("OUTIS_HOST_SHELL_SSH_PORT", "").strip(),
        "workdir": os.environ.get("OUTIS_HOST_SHELL_WORKDIR", "").strip(),
    }


def package_profile() -> dict | None:
    """Package user SSH settings (OUTIS_SHELL_PKG_SSH_*), or None (agent user)."""
    from src.constants import SANDBOX_PKG_SSH_KEY_DEFAULT
    target = os.environ.get("OUTIS_SHELL_PKG_SSH_TARGET", "").strip()
    if not target:
        return None
    return {
        "target": target,
        "key": os.environ.get("OUTIS_SHELL_PKG_SSH_KEY", SANDBOX_PKG_SSH_KEY_DEFAULT),
        "known": os.environ.get("OUTIS_SHELL_PKG_SSH_KNOWN_HOSTS", "").strip()
        or os.environ.get("OUTIS_SHELL_SSH_KNOWN_HOSTS", "/app/.ssh/known_hosts_sandbox"),
        "port": (os.environ.get("OUTIS_SHELL_PKG_SSH_PORT", "").strip()
                 or remote_port()),
        "workdir": "",
        "where": "in the sandbox (package user)",
        "label": "sandbox package user",
    }


def _ssh_conn(profile: dict | None) -> tuple[str, str, str, str]:
    """(target, port, key, known_hosts) for ``profile`` or the agent sandbox."""
    if profile is not None:
        return profile["target"], profile["port"], profile["key"], profile["known"]
    return (remote_target(), remote_port(),
            os.environ.get("OUTIS_SHELL_SSH_KEY", "/app/.ssh/sandbox_ed25519"),
            os.environ.get("OUTIS_SHELL_SSH_KNOWN_HOSTS", "/app/.ssh/known_hosts_sandbox"))


def _ssh_opts(key: str, known: str) -> list[str]:
    return [
        "-i", key,
        "-o", "BatchMode=yes",
        "-o", "IdentitiesOnly=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", f"UserKnownHostsFile={known}",
        "-o", "ConnectTimeout=10",
    ]


def ssh_argv(remote_command: str, forward: tuple[str, str] | None = None,
             profile: dict | None = None) -> list[str]:
    """Argv to run ``remote_command`` in sandbox. ``forward`` = ``-R`` unix forward of tool bridge; ``profile`` =
    other SSH target.
    """
    target, port, key, known = _ssh_conn(profile)
    forward_args: list[str] = []
    if forward:
        remote_sock, local_sock = forward
        forward_args = ["-R", f"{remote_sock}:{local_sock}",
                        "-o", "StreamLocalBindUnlink=yes",
                        "-o", "ExitOnForwardFailure=no"]
    return [
        "ssh", "-T",
        *(["-p", port] if port else []),
        *forward_args,
        *_ssh_opts(key, known),
        "-o", "ServerAliveInterval=30",
        target, "--",
        remote_command,
    ]


# ── SSH connection reuse ──────────────────────────────────────────────────
# One master per (target, port, key, known_hosts), our own child (no ControlPersist: it daemonizes to PID 1,
# which reaps nothing in the app container). Calls join with ControlMaster=no: missing socket = ssh connects
# directly. ``-R`` calls and bg jobs never join (muxed forwards outlive the call on the master).

_masters: dict[str, dict] = {}
_mux_unusable = False  # socket() refused / path too long: stays off for this process
_mux_starting: set[str] = set()
_mux_last_start: dict[str, float] = {}
_mux_tasks: set = set()


def mux_enabled() -> bool:
    raw = os.environ.get("OUTIS_SHELL_SSH_MUX", "").strip().lower()
    return raw not in {"0", "off", "false", "no"}


def mux_dir() -> str:
    from src.constants import SANDBOX_SSH_MUX_DIR
    return os.environ.get("OUTIS_SHELL_SSH_MUX_DIR", "").strip() or SANDBOX_SSH_MUX_DIR


def control_path(profile: dict | None = None) -> str | None:
    """Socket path for this connection, or None (off, no target, too long)."""
    from src.constants import SANDBOX_SSH_MUX_PATH_MAX
    if _mux_unusable or not mux_enabled():
        return None
    target, port, key, known = _ssh_conn(profile)
    if not target:
        return None
    import hashlib
    tag = hashlib.sha256("\0".join((target, port, key, known)).encode()).hexdigest()[:16]
    path = os.path.join(mux_dir(), tag)
    return path if len(path.encode()) <= SANDBOX_SSH_MUX_PATH_MAX else None


def _mux_dir_ready(path: str) -> bool:
    d = os.path.dirname(path)
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
        st = os.lstat(d)
    except OSError:
        return False
    import stat
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077


def master_argv(path: str, profile: dict | None = None) -> list[str]:
    from src.constants import SANDBOX_SSH_MUX_ALIVE_COUNT, SANDBOX_SSH_MUX_ALIVE_INTERVAL
    target, port, key, known = _ssh_conn(profile)
    return ["ssh", "-T", "-N", *(["-p", port] if port else []), *_ssh_opts(key, known),
            "-o", "ControlMaster=yes", "-o", f"ControlPath={path}", "-o", "ControlPersist=no",
            "-o", f"ServerAliveInterval={int(SANDBOX_SSH_MUX_ALIVE_INTERVAL)}",
            "-o", f"ServerAliveCountMax={int(SANDBOX_SSH_MUX_ALIVE_COUNT)}",
            target]


def _join_master(argv: list[str], path: str) -> list[str]:
    return [argv[0], "-o", "ControlMaster=no", "-o", f"ControlPath={path}", *argv[1:]]


def _master_alive(entry: dict | None) -> bool:
    return (bool(entry) and not entry.get("stale") and entry["proc"].returncode is None
            and os.path.exists(entry["path"]))


async def _exit_master(path: str) -> None:
    """``ssh -O exit`` on ``path``; best effort."""
    from src.constants import SANDBOX_SSH_MUX_EXIT_TIMEOUT
    try:
        proc = await asyncio.create_subprocess_exec(
            "ssh", "-o", f"ControlPath={path}", "-O", "exit", "outis-mux",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
        try:
            await asyncio.wait_for(proc.wait(), SANDBOX_SSH_MUX_EXIT_TIMEOUT)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
    except Exception:  # noqa: BLE001
        pass


async def _stop_master(path: str) -> None:
    entry = _masters.pop(path, None)
    if entry is None:
        return
    timer = entry.get("idle")
    if timer is not None:
        timer.cancel()
    proc = entry["proc"]
    if proc.returncode is None:
        await _exit_master(path)
        if proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), 5)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
    try:
        os.unlink(path)
    except OSError:
        pass


def _arm_idle(path: str) -> None:
    from src.constants import SANDBOX_SSH_MUX_PERSIST
    entry = _masters.get(path)
    if entry is None or entry["active"]:
        return
    if entry.get("idle") is not None:
        entry["idle"].cancel()
    loop = asyncio.get_running_loop()

    def expire():
        if _masters.get(path) is entry and not entry["active"]:
            from core.off_loop import spawn
            spawn(_stop_master(path), keep=_mux_tasks, loop=loop)

    entry["idle"] = loop.call_later(0 if entry.get("stale") else SANDBOX_SSH_MUX_PERSIST, expire)


async def _start_master(path: str, profile: dict | None) -> None:
    if not _mux_dir_ready(path):
        return
    if os.path.exists(path):
        await _exit_master(path)
        try:
            os.unlink(path)
        except OSError:
            pass
    try:
        proc = await asyncio.create_subprocess_exec(
            *master_argv(path, profile), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True)
    except Exception:  # noqa: BLE001
        return
    _masters[path] = {"proc": proc, "path": path, "active": 0, "idle": None,
                      "loop": asyncio.get_running_loop()}
    _arm_idle(path)


async def _mux_acquire(path: str | None, profile: dict | None) -> str | None:
    """Path to join when master is up; else start one for later calls, return None."""
    if path is None:
        return None
    entry = _masters.get(path)
    if entry is not None and entry["loop"] is not asyncio.get_running_loop():
        _masters.pop(path, None)  # other loop's master (tests): forget, can't await it
        entry = None
    if _master_alive(entry):
        entry["active"] += 1
        if entry.get("idle") is not None:
            entry["idle"].cancel()
            entry["idle"] = None
        return path
    if entry is not None:
        if entry["active"] and entry["proc"].returncode is None:
            return None
        await _stop_master(path)
    from src.constants import SANDBOX_SSH_MUX_RESTART_SECONDS
    if (path in _masters or path in _mux_starting
            or time.monotonic() - _mux_last_start.get(path, -1e9) < SANDBOX_SSH_MUX_RESTART_SECONDS):
        return None
    _mux_starting.add(path)
    _mux_last_start[path] = time.monotonic()
    try:
        await _start_master(path, profile)
    finally:
        _mux_starting.discard(path)
    return None


def _mux_release(path: str | None) -> None:
    entry = _masters.get(path) if path else None
    if entry is None:
        return
    entry["active"] = max(0, entry["active"] - 1)
    _arm_idle(path)


# ssh mux-layer failure lines: the command never started
_MUX_FAILURE_MARKERS = ("muxclient", "mux_client_hello_exchange", "mux_client_request_session",
                        "control socket", "controlpath too long", "master hello exchange failed")


def _mux_failed(rc: int | None, stdout: bytes, stderr: bytes) -> bool:
    if rc != 255 or stdout.strip():
        return False
    low = stderr.decode("utf-8", "replace").lower()
    return any(m in low for m in _MUX_FAILURE_MARKERS)


def _mux_broken(path: str, stderr: bytes) -> None:
    """After a mux failure: no mux at all when sockets can't work here; drop an unused master."""
    global _mux_unusable
    low = stderr.decode("utf-8", "replace").lower()
    if "socket():" in low or "too long" in low:
        _mux_unusable = True
    entry = _masters.get(path)
    if entry is not None and entry["active"] <= 1:
        entry["stale"] = True


async def close_masters() -> None:
    """App shutdown: ``-O exit`` every master this process started."""
    for path in list(_masters):
        await _stop_master(path)


def pyenv_python_prelude(venv: str | None) -> str:
    """Shell setting ``ody_py`` to venv python, else ``SANDBOX_PY_BASELINE_DIR``, else ``python3``."""
    from src.constants import SANDBOX_PY_BASELINE_DIR
    cands = " ".join(shlex.quote(f"{d}/bin/python3") for d in (venv, SANDBOX_PY_BASELINE_DIR) if d)
    return (f'ody_py=python3; for ody_c in {cands}; do if [ -x "$ody_c" ]; then ody_py=$ody_c; break; fi; done; '
            if cands else 'ody_py=python3; ')


def pyenv_bash_prefix(venv: str | None) -> str:
    """one-line PATH prefix for bash scripts; ends "; " so line numbers hold."""
    from src.constants import SANDBOX_PY_BASELINE_DIR
    dirs = " ".join(shlex.quote(d) for d in (SANDBOX_PY_BASELINE_DIR, venv) if d)
    return (f'for __ody_d in {dirs}; do if [ -x "$__ody_d/bin/python3" ]; then PATH="$__ody_d/bin:$PATH"; '
            f'if [ "$__ody_d" != {shlex.quote(SANDBOX_PY_BASELINE_DIR)} ]; then export VIRTUAL_ENV="$__ody_d"; fi; '
            'fi; done; unset __ody_d; export PATH; ')


def ws_fix_command(root: str, marker: str | None = None, *, ws_root: str | None = None) -> str:
    """Give workspace group (``SANDBOX_WS_GID``) rw on caller-owned entries under ``root``."""
    from src.constants import SANDBOX_WS_FIX_TIMEOUT, SANDBOX_WS_GID
    ws_root = (ws_root or root).rstrip("/") or "/"
    newer = f"-cnewer {marker} " if marker else ""
    gid = int(SANDBOX_WS_GID)
    return (f"timeout {int(SANDBOX_WS_FIX_TIMEOUT)} find {shlex.quote(root)} -xdev "
            f"-path {shlex.quote(ws_root + '/.outis')} -prune -o "
            f'-user "$(id -u)" ! -type l {newer}\\( '
            f"-type d \\( ! -group {gid} -o ! -perm -2070 \\) "
            f"-exec chgrp {gid} {{}} + -exec chmod g+rwxs {{}} + -o "
            f"! -type d \\( ! -group {gid} -o ! -perm -g+rw \\) "
            f"-exec chgrp {gid} {{}} + -exec chmod g+rwX {{}} + \\) >/dev/null 2>&1")


def _turn_venv() -> str | None:
    try:
        from src.sandbox.python_packages import turn_venv
        return turn_venv()
    except Exception:  # noqa: BLE001  # a broken state file must not stop the shell
        return None


_TZ_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+){0,2}$")


def sandbox_tz() -> str:
    """Sandbox TZ: request browser zone, else ``automation_timezone``, else "" (UTC). IANA only."""
    names = []
    try:
        from src.settings.user_time import get_user_tz_name
        names.append(get_user_tz_name())
    except Exception:
        pass
    try:
        from src.automations.scheduler import default_automation_timezone
        names.append(default_automation_timezone())
    except Exception:
        pass
    for name in names:
        name = str(name or "").strip()
        if not name or not _TZ_NAME_RE.match(name):
            continue
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(name)
        except Exception:
            continue
        return name
    return ""


def _tz_export() -> str:
    name = sandbox_tz()
    return (f"TZ={shlex.quote(name)}; export TZ; " if name else "") + _anim_export()


def _anim_export() -> str:
    """Visuals "Animation render quality" for outis_anim.manim_render (draft | final)."""
    from src.constants import VISUAL_ANIM_QUALITIES, VISUAL_ANIM_QUALITY_ENV
    try:
        from src.settings.read import setting
        value = str(setting("image_visual_anim_quality") or "").strip().lower()
    except Exception:  # noqa: BLE001
        return ""
    if value not in VISUAL_ANIM_QUALITIES:
        return ""
    return f"{VISUAL_ANIM_QUALITY_ENV}={value}; export {VISUAL_ANIM_QUALITY_ENV}; "


def sandbox_path(path: str) -> str | None:
    """Sandbox path for app ``path`` in default workspace, else None."""
    try:
        from src.workspace.files import _sandbox_path
        return _sandbox_path(path)
    except Exception:  # noqa: BLE001
        return None


def turn_workdir() -> str:
    """Turn shell start dir: chat / project folder, else OUTIS_SHELL_WORKDIR."""
    default = os.environ.get("OUTIS_SHELL_WORKDIR", "/workspace")
    try:
        from src.tools.execution import _active_workspace
        from src.chat.folders import home_base
        ws = _active_workspace.get()
        home = home_base(ws) if ws else None
        if home:
            return sandbox_path(home) or default
    except Exception:  # noqa: BLE001
        pass
    return default


def remote_command(tool: str, timeout: int, with_config: bool = False, bound=None,
                   workdir: str | None = None, venv: str | None = None, clean: bool = False,
                   ws_fix: bool = False, git_setup: str = "", safe_path: bool = False) -> str:
    """Remote line: stdin -> temp file, cd workdir, run under timeout with stdin /dev/null, rm. ``with_config``
    passes bridge token on fd 9, never file, argv or env. ``git_setup`` = forge commit-identity shell text
    (forge.sandbox_git_prelude). ``safe_path`` exports PYTHONSAFEPATH=1 (read-only probe: no cwd / script
    dir on sys.path).
    """
    interp = INTERPRETERS["bash_clean"] if clean and tool == "bash" else INTERPRETERS[tool]
    if workdir is None:
        workdir = turn_workdir()
    head = 'IFS= read -r ody_cfg || ody_cfg=; ' if with_config else ''
    run = f'timeout --preserve-status -k 5 {int(timeout)} {interp} "$ody_f" < /dev/null'
    if with_config:
        from src.sandbox.script_bridge import REMOTE_CONFIG_FD as fd
        run = (f'printf "%s\\n" "$ody_cfg" | {{ unset ody_cfg; ODY_TOOLS_FD={fd} '
               f'timeout --preserve-status -k 5 {int(timeout)} {interp} "$ody_f" '
               f'{fd}<&0 < /dev/null; }}')
    from src.trust.keyvault.bound_values import remote_prelude
    prelude, _ = remote_prelude(bound)
    py = pyenv_python_prelude(venv) if tool == "python" else ""
    if ws_fix and workdir:
        ws_root = os.environ.get("OUTIS_SHELL_WORKDIR", "/workspace")
        fix = ws_fix_command(workdir, chr(34) + "$ody_f" + chr(34), ws_root=ws_root)
        run = f'umask 0002; {run}; ody_rc=$?; {fix}; exit $ody_rc'
    tz = _tz_export() if workdir != "" else ""
    if safe_path:
        from src.constants import PY_PROBE_SAFE_PATH_ENV
        tz += f"{PY_PROBE_SAFE_PATH_ENV}=1; export {PY_PROBE_SAFE_PATH_ENV}; "
    return (tz + 'ody_f=$(mktemp 2>/dev/null || mktemp -p "$HOME") || exit 1; ody_k=; '
            'trap \'rm -f "$ody_f" $ody_k\' EXIT; trap \'exit 129\' HUP; trap \'exit 130\' INT; '
            'trap \'exit 143\' TERM; ' + prelude + git_setup + head + py + 'cat > "$ody_f"; '
            + (f"cd {shlex.quote(workdir)} || exit 1; " if workdir else "") + run)


# host-key refusals named with fix
_HOST_KEY_MARKERS = ("host key verification failed", "remote host identification has changed")
_UNREACHABLE_MARKERS = ("timed out", "could not resolve", "connection refused", "no route", "network is unreachable",
                        "name or service not known")


def ssh_failure_kind(stderr: str, rc: int = 0) -> str:
    """The one ssh stderr classifier: host_key | auth | unreachable | no_command | ""."""
    low = (stderr or "").lower()
    if rc == 127 or "command not found" in low:
        return "no_command"
    if any(m in low for m in _HOST_KEY_MARKERS):
        return "host_key"
    if "permission denied" in low:
        return "auth"
    if any(m in low for m in _UNREACHABLE_MARKERS):
        return "unreachable"
    return ""


def explain_ssh_failure(stderr: str, *, known_hosts: str | None = None, label: str = "sandbox") -> str | None:
    """Clear line for ssh host-key refusal in ``stderr``, else None."""
    low = (stderr or "").lower()
    if ssh_failure_kind(stderr) != "host_key":
        return None
    known = known_hosts or os.environ.get("OUTIS_SHELL_SSH_KNOWN_HOSTS", "/app/.ssh/known_hosts_sandbox")
    changed = "identification has changed" in low
    return (f"{label} host key {'changed' if changed else 'not trusted'} (SSH refused it). "
            f"Fix on the host: run update.sh again after Update the stack (it pins the sandbox's key), "
            f"or once by hand: ssh-keygen -R '[sandbox]:2222' -f <data>/ssh/{os.path.basename(known)} "
            f"(the app relearns the key on the next connect).")


async def _read_capped(stream, cap: int) -> tuple[bytes, bool]:
    """Read ``stream`` to EOF, keep at most ``cap`` bytes."""
    kept = bytearray()
    truncated = False
    while True:
        chunk = await stream.read(65536)
        if not chunk:
            return bytes(kept), truncated
        room = cap - len(kept)
        if room > 0:
            kept += chunk[:room]
        if len(chunk) > room:
            truncated = True


async def _forge_git_setup(bound) -> str:
    """Commit identity for calls carrying the forge token; "" otherwise or on any error."""
    from src.constants import FORGE_TOKEN_ENV
    token = (getattr(bound, "env", None) or {}).get(FORGE_TOKEN_ENV) if bound is not None else None
    if not token:
        return ""
    try:
        from src.integrations import forge
        return await asyncio.to_thread(forge.sandbox_git_prelude, token)
    except Exception:  # noqa: BLE001
        return ""


def probe_run(tool: str, script) -> bool:
    """``script`` is a read-only probe the gate runs without review (same deterministic check, so exactly those
    calls): it runs with PYTHONSAFEPATH so a planted ``json.py`` in the cwd can't shadow stdlib."""
    if tool not in ("bash", "python"):
        return False
    try:
        from src.trust.approvals.reviewer import read_only_shell
        return read_only_shell(tool, script)
    except Exception:  # noqa: BLE001
        return False


async def run_remote(script: str, *, tool: str, timeout: int,
                     forward: tuple[str, str] | None = None, config: str | None = None,
                     on_spawn=None, profile: dict | None = None, pyenv: bool = True,
                     raw: bool = False) -> dict:
    """Run ``script`` with ``tool`` interpreter in sandbox; tool result dict."""
    from src.tools.utils import _truncate

    from src.trust.keyvault.bound_values import active as _bound_active, remote_prelude
    bound = _bound_active() if profile is None else None
    _, bound_lines = remote_prelude(bound)
    where = "in the sandbox" if profile is None else profile.get("where", "on the host")
    venv = _turn_venv() if pyenv and profile is None else None
    git_setup = await _forge_git_setup(bound)
    safe_path = profile is None and not raw and probe_run(tool, script)
    if venv and tool == "bash":
        script = pyenv_bash_prefix(venv) + str(script or "")
    if profile is not None:
        forward = None
        argv = ssh_argv(remote_command(tool, timeout, workdir=profile.get("workdir") or "", clean=raw),
                        profile=profile)
    elif forward is None:
        argv = ssh_argv(remote_command(tool, timeout, bound=bound, venv=venv, clean=raw, ws_fix=not raw,
                                       git_setup=git_setup, safe_path=safe_path))
    else:
        argv = ssh_argv(remote_command(tool, timeout, with_config=config is not None, bound=bound, venv=venv,
                                       ws_fix=True, git_setup=git_setup), forward)
    path = control_path(profile) if forward is None and os.path.basename(argv[0]) == "ssh" else None
    joined = await _mux_acquire(path, profile)

    async def attempt(cmd: list[str]):
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )

        if on_spawn is not None:
            try:
                on_spawn(proc.pid)
            except Exception:  # noqa: BLE001
                pass

        async def feed():
            try:
                for line in bound_lines:
                    proc.stdin.write(line.encode("ascii") + b"\n")
                if forward is not None and config is not None:
                    proc.stdin.write(config.rstrip("\n").encode("utf-8") + b"\n")
                proc.stdin.write(str(script or "").encode("utf-8"))
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                proc.stdin.close()

        try:
            _, (out, out_cut), (err, err_cut), _ = await asyncio.wait_for(asyncio.gather(
                feed(),
                _read_capped(proc.stdout, MAX_REMOTE_OUTPUT),
                _read_capped(proc.stderr, MAX_REMOTE_OUTPUT),
                proc.wait(),
            ), timeout=timeout + LOCAL_TIMEOUT_GRACE)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return None
        except asyncio.CancelledError:
            # A cancelled call ends its ssh client too (was left running); the remote side gets the hang-up,
            # callers that need the remote process gone kill it by pid (video renders)
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            raise
        return proc.returncode, out, out_cut, err, err_cut

    started = time.monotonic()
    try:
        res = await attempt(_join_master(argv, joined) if joined else argv)
        if res is not None and joined and _mux_failed(res[0], res[1], res[3]):
            # mux layer refused before the command started: once more, direct
            _mux_broken(joined, res[3])
            res = await attempt(argv)
    finally:
        _mux_release(joined)
    from core.tool_errors import transient
    if res is None:
        return transient({"error": f"{tool}: timed out after {timeout}s {where}", "exit_code": 124})
    rc, out, out_cut, err, err_cut = res
    timed_out = rc in _KILLED and time.monotonic() - started >= timeout
    stdout = out.decode("utf-8", "replace").rstrip()
    stderr = err.decode("utf-8", "replace").rstrip()
    if rc == 255 and not stdout:
        host_key = explain_ssh_failure(stderr, label="sandbox" if profile is None else profile.get("label", "host"),
                                       known_hosts=profile.get("known") if profile is not None else None)
        if host_key:
            return {"error": f"{tool}: {host_key}", "exit_code": 1}
    if rc == 255 and not stdout and ("ssh:" in stderr or "Permission denied" in stderr):
        return transient({"error": f"{tool}: {'sandbox' if profile is None else profile.get('label', 'host')} "
                                   f"unreachable: {stderr[-500:]}",
                          "exit_code": 1})
    if out_cut:
        stdout += "\n[output truncated]"
    if err_cut:
        stderr += "\n[stderr truncated]"
    output = stdout
    if stderr:
        output = (output + "\nSTDERR: " + stderr).strip() if output else "STDERR: " + stderr
    _cap = MAX_REMOTE_OUTPUT if (out_cut or err_cut) else None
    cut = (lambda text: text) if raw else (lambda text: _truncate(text, capture_cut=_cap))
    if timed_out:
        return transient({"error": f"{tool}: timed out after {timeout}s {where}",
                          "output": cut(output), "exit_code": 124})
    from src.constants import TOOL_QUIET_EXIT_KEY
    return {
        "output": cut(output) or "(no output)",
        "exit_code": rc or 0,
        **({"sandbox": remote_target()} if profile is None else {}),
        **({TOOL_QUIET_EXIT_KEY: True} if tool == "bash" and rc == 1 and not stderr.strip() else {}),
    }


# ── Background jobs (#!bg) ────────────────────────────────────────────────
# sandbox watchdog kills job group when input closes: job never outlives supervisor


def background_remote_command(timeout: int) -> str:
    """Background job remote line; group killed when stdin closes."""
    workdir = turn_workdir()
    ws_root = os.environ.get("OUTIS_SHELL_WORKDIR", "/workspace")
    return (
        _tz_export() +
        'd=$(mktemp -d 2>/dev/null || mktemp -d -p "$HOME") || exit 1; '
        'trap \'rm -rf "$d"\' EXIT; '
        'IFS= read -r n || exit 1; head -c "$n" > "$d/s"; '
        'exec 3<&0; '
        f"cd {shlex.quote(workdir)} || exit 1; "
        "umask 0002; "
        f'setsid -w timeout --preserve-status -k 5 {int(timeout)} {INTERPRETERS["bash"]} "$d/s" < /dev/null & '
        "job=$!; "
        '( cat <&3 > /dev/null; kill -TERM -- -"$job" 2>/dev/null; sleep 5; kill -KILL -- -"$job" 2>/dev/null ) & '
        "watch=$!; "
        'wait "$job"; rc=$?; '
        'kill "$watch" 2>/dev/null; '
        + ws_fix_command(workdir, '"$d/s"', ws_root=ws_root) + '; exit "$rc"'
    )


def background_wrapper(script: str, *, job_dir, job_id: str, timeout: int) -> str:
    """Write local wrapper for sandbox bg job into ``job_dir``; return supervisor command."""
    from pathlib import Path
    import base64

    job_dir = Path(job_dir)
    venv = _turn_venv()
    payload = ((pyenv_bash_prefix(venv) if venv else "") + str(script or "")).encode("utf-8")
    fifo = job_dir / f"{job_id}.remote-in"
    ssh = " ".join(shlex.quote(part) for part in ssh_argv(background_remote_command(timeout)))
    wrapper = job_dir / f"{job_id}.remote.sh"
    wrapper.write_text(
        "# Sandbox background job wrapper (src/sandbox/remote_shell.py).\n"
        f"fifo={shlex.quote(str(fifo))}\n"
        'rm -f "$fifo"; mkfifo -m 600 "$fifo" || exit 1\n'
        f'{ssh} < "$fifo" &\n'
        "ssh_pid=$!\n"
        'exec 3> "$fifo"\n'
        f"printf '%s\\n' {len(payload)} >&3\n"
        "base64 -d >&3 <<'ODY_SCRIPT'\n"
        + base64.b64encode(payload).decode("ascii") + "\n"
        "ODY_SCRIPT\n"
        'wait "$ssh_pid"; rc=$?\n'
        'exec 3>&-; rm -f "$fifo"\n'
        'exit "$rc"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o600)
    return "bash " + shlex.quote(str(wrapper))
