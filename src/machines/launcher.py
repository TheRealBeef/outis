"""Claude Code sessions on a machine over SSH, through its PC-side guard.

Button only: called from admin routes (src/machines/routes.py), never from an agent tool.
The SSH command line carries only ``<verb> [<name>]`` (the guard parses it; nothing is
evaluated). ``put`` sends the session JSON on stdin. Host keys: only ones the admin trusted
under Settings > Integrations > Machines (``MACHINES_KNOWN_HOSTS_FILE``); never accept-new.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from src.constants import (CC_COMMAND_MAX_CHARS, CC_COMMANDS_MAX, CC_PUSH_MAX_BYTES, MACHINE_ACTION_MODES,
                           MACHINE_ACTION_NAME_RE, MACHINE_ACTION_TIMEOUT_MAX, MACHINES_DIR,
                           MACHINES_RUN_CALL_TIMEOUT_SECONDS,
                           MACHINES_GUARD_REPLY_MAX_BYTES, MACHINES_HOST_SCAN_TTL_SECONDS, MACHINES_KEY_TMP_DIR,
                           MACHINES_KEYSCAN_TIMEOUT_SECONDS, MACHINES_KNOWN_HOSTS_FILE,
                           MACHINES_SSH_CALL_TIMEOUT_SECONDS, MACHINES_SSH_CONNECT_TIMEOUT_SECONDS,
                           MACHINES_SSH_STDERR_MAX_CHARS)
from src.machines import store

VERBS = ("list", "status", "start", "stop", "put", "git-state", "run", "stop-run", "put-action")
_NO_ARG = ("list", "git-state")
_ACTION_VERBS = ("run", "stop-run", "put-action")
_ACTION = re.compile(MACHINE_ACTION_NAME_RE)
KEY_TYPES = ("ssh-ed25519", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521", "ssh-rsa")
_SCANS: Dict[str, Tuple[float, str, List[Tuple[str, str]]]] = {}
_KNOWN_LOCK = threading.Lock()


class MachineError(Exception):
    def __init__(self, status: int, message: str, **extra: Any):
        super().__init__(message)
        self.status = status
        self.extra = extra


def _machine(name: str) -> Dict[str, Any]:
    m = store.get(name)
    if m is None:
        raise MachineError(404, f"No machine named {name} (Settings > Integrations > Machines).")
    if not m["ssh_target"]:
        raise MachineError(400, f"{m['name']} has no SSH target (Settings > Integrations > Machines).")
    return m


def _host(m: Dict[str, Any]) -> str:
    return m["ssh_target"].rsplit("@", 1)[1]


def host_field(m: Dict[str, Any]) -> str:
    """known_hosts name: ``host`` or ``[host]:port``."""
    host = _host(m)
    return f"[{host}]:{m['port']}" if m["port"] and m["port"] != 22 else host


def fingerprint(b64: str) -> str:
    raw = base64.b64decode(b64.encode("ascii"), validate=True)
    return "SHA256:" + base64.b64encode(hashlib.sha256(raw).digest()).decode("ascii").rstrip("=")


def _key_ok(ktype: str, b64: str) -> bool:
    """Blob decodes and names its own type."""
    try:
        raw = base64.b64decode(b64.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError):
        return False
    if len(raw) < 4:
        return False
    n = int.from_bytes(raw[:4], "big")
    return raw[4:4 + n] == ktype.encode("ascii")


def _known_lines() -> List[str]:
    try:
        with open(MACHINES_KNOWN_HOSTS_FILE, encoding="utf-8") as fh:
            return [ln.rstrip("\n") for ln in fh if ln.strip()]
    except FileNotFoundError:
        return []


def _write_known(lines: List[str]) -> None:
    os.makedirs(MACHINES_DIR, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".known_hosts.", dir=MACHINES_DIR)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("".join(ln + "\n" for ln in lines))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, MACHINES_KNOWN_HOSTS_FILE)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _lines_for(field: str, lines: List[str]) -> List[str]:
    return [ln for ln in lines if field in ln.split(" ", 1)[0].split(",")]


def trusted_keys(m: Dict[str, Any]) -> List[Dict[str, str]]:
    out = []
    for ln in _lines_for(host_field(m), _known_lines()):
        parts = ln.split()
        if len(parts) >= 3:
            try:
                out.append({"type": parts[1], "fingerprint": fingerprint(parts[2])})
            except ValueError:
                continue
    return out


async def _run(argv: List[str], *, timeout: float, stdin: Optional[bytes] = None) -> Tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        await proc.wait()
        raise MachineError(504, "The machine did not answer in time.") from None
    return proc.returncode, out[:MACHINES_GUARD_REPLY_MAX_BYTES], err[:MACHINES_SSH_STDERR_MAX_CHARS]


async def scan_host_key(name: str) -> Dict[str, Any]:
    """ssh-keyscan the machine; keys + fingerprints for the admin to compare. Nothing is saved."""
    m = _machine(name)
    exe = shutil.which("ssh-keyscan")
    if not exe:
        raise MachineError(500, "ssh-keyscan is not installed in the Outis container.")
    argv = [exe, "-T", str(MACHINES_KEYSCAN_TIMEOUT_SECONDS), "-t", "ed25519,ecdsa,rsa",
            *(["-p", str(m["port"])] if m["port"] else []), "--", _host(m)]
    _rc, out, _err = await _run(argv, timeout=MACHINES_KEYSCAN_TIMEOUT_SECONDS + 5)
    keys: List[Tuple[str, str]] = []
    for ln in out.decode("utf-8", "replace").splitlines():
        parts = ln.split()
        if ln.startswith("#") or len(parts) < 3 or parts[1] not in KEY_TYPES or not _key_ok(parts[1], parts[2]):
            continue
        if (parts[1], parts[2]) not in keys:
            keys.append((parts[1], parts[2]))
    if not keys:
        raise MachineError(502, f"No host key came back from {_host(m)} (is SSH running there and reachable?).")
    field = host_field(m)
    _SCANS[m["name"]] = (time.monotonic(), field, keys)
    trusted = {k["fingerprint"] for k in trusted_keys(m)}
    return {"machine": m["name"], "host": field,
            "keys": [{"type": t, "fingerprint": fingerprint(b), "trusted": fingerprint(b) in trusted} for t, b in keys]}


def trust_host_key(name: str, fingerprints: List[str]) -> Dict[str, Any]:
    """Save the keys of the last scan the admin saw whose fingerprints they confirmed (replaces old ones)."""
    m = _machine(name)
    scan = _SCANS.get(m["name"])
    field = host_field(m)
    if not scan or time.monotonic() - scan[0] > MACHINES_HOST_SCAN_TTL_SECONDS or scan[1] != field:
        raise MachineError(409, "Check the host key again first: the shown fingerprint is too old or for another address.")
    wanted = {str(f).strip() for f in fingerprints or [] if str(f).strip()}
    picked = [(t, b) for t, b in scan[2] if fingerprint(b) in wanted]
    if not wanted or len(picked) != len(wanted):
        raise MachineError(400, "Pick the fingerprint(s) shown by the last check.")
    with _KNOWN_LOCK:
        old = _known_lines()
        drop = set(_lines_for(field, old))
        lines = [ln for ln in old if ln not in drop] + [f"{field} {t} {b}" for t, b in picked]
        _write_known(lines)
    _SCANS.pop(m["name"], None)
    return {"machine": m["name"], "host": field, "trusted": trusted_keys(m)}


def forget_host_key(name: str) -> Dict[str, Any]:
    m = store.get(name)
    if m is None:
        raise MachineError(404, f"No machine named {name}.")
    if not m["ssh_target"]:
        return {"machine": m["name"], "trusted": []}
    field = host_field(m)
    with _KNOWN_LOCK:
        lines = _known_lines()
        kept = [ln for ln in lines if ln not in _lines_for(field, lines)]
        if kept != lines:
            _write_known(kept)
    return {"machine": m["name"], "trusted": []}


def _private_key(owner: str, entry: str) -> bytes:
    """OpenSSH private key bytes, passphrase removed in memory (BatchMode never prompts)."""
    from src.trust.keyvault import store as keyvault
    try:
        info = keyvault.get_entry(owner, entry)
    except keyvault.VaultError as exc:
        raise MachineError(400, f"Keys entry {entry}: {exc}") from None
    if info.get("kind") != "ssh":
        raise MachineError(400, f"Keys entry {entry} is not an SSH key (kind ssh).")
    try:
        value = keyvault.reveal(owner, entry, by="machines")
        phrase = keyvault.reveal(owner, entry, by="machines", field="passphrase") if info.get("has_passphrase") else ""
    except keyvault.VaultError as exc:
        raise MachineError(400, f"Keys entry {entry}: {exc}") from None
    data = value.strip().encode("utf-8") + b"\n"
    if not phrase:
        return data
    from cryptography.hazmat.primitives import serialization
    try:
        key = serialization.load_ssh_private_key(data, password=phrase.encode("utf-8"))
    except (ValueError, TypeError):
        raise MachineError(400, f"Keys entry {entry}: the passphrase does not open this key.") from None
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                             serialization.NoEncryption())


def ssh_argv(m: Dict[str, Any], key_file: str, remote: str) -> List[str]:
    """argv; ``remote`` = guard verb (+ session / action name) only."""
    return [
        "ssh", "-T", "-F", "/dev/null", "-i", key_file,
        "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
        "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={MACHINES_KNOWN_HOSTS_FILE}",
        "-o", "GlobalKnownHostsFile=/dev/null", "-o", "UpdateHostKeys=no",
        "-o", f"ConnectTimeout={MACHINES_SSH_CONNECT_TIMEOUT_SECONDS}",
        "-o", "ControlMaster=no", "-o", "ControlPath=none", "-o", "ForwardAgent=no", "-o", "ForwardX11=no",
        "-o", "ClearAllForwardings=yes", "-o", "PermitLocalCommand=no", "-o", "RequestTTY=no",
        "-o", "LogLevel=ERROR",
        *(["-p", str(m["port"])] if m["port"] else []),
        m["ssh_target"], "--", remote,
    ]


def _explain(rc: int, err: str, m: Dict[str, Any]) -> MachineError:
    from src.sandbox.remote_shell import ssh_failure_kind
    kind = ssh_failure_kind(err, rc)
    if kind == "no_command":
        return MachineError(502, f"{m['name']} ran the verb as a shell command: its authorized_keys line must "
                                 "force outis-cc-guard (scripts/machines/README.md).", code="no_guard")
    if kind == "host_key":
        return MachineError(409, f"{m['name']}'s host key is not trusted or has changed: check it under "
                                 "Settings > Integrations > Machines (Trust host key).", code="host_key")
    if kind == "auth":
        return MachineError(502, f"{m['name']} refused Outis' key: add the guard line to authorized_keys "
                                 "(scripts/machines/README.md).", code="auth")
    if kind == "unreachable":
        return MachineError(502, f"Cannot reach {m['name']} ({_host(m)}).", code="unreachable")
    line = next((ln for ln in err.splitlines() if ln.strip()), "")[:200]
    return MachineError(502, f"SSH to {m['name']} failed (exit {rc}){': ' + line if line else ''}.", code="ssh")


def key_tmp_dir() -> str:
    """private (0700) home for the per-call key file, off shared /tmp."""
    os.makedirs(MACHINES_KEY_TMP_DIR, mode=0o700, exist_ok=True)
    os.chmod(MACHINES_KEY_TMP_DIR, 0o700)
    return MACHINES_KEY_TMP_DIR


def clear_key_tmp() -> None:
    """Startup: key files left by a crash mid-call."""
    shutil.rmtree(MACHINES_KEY_TMP_DIR, ignore_errors=True)


async def call(owner: Any, name: str, verb: str, session: str = "", body: Optional[Dict[str, Any]] = None
               ) -> Dict[str, Any]:
    """One guard call; the guard's reply dict, or MachineError."""
    if verb not in VERBS:
        raise MachineError(400, "Unknown verb.")
    if verb in _ACTION_VERBS:
        if not isinstance(session, str) or not _ACTION.fullmatch(session):
            raise MachineError(400, "Action names are 1-48 letters, digits, _ or - (no leading -).")
    elif verb == "list":
        session = ""
    elif not (verb in _NO_ARG and not session) and not store.valid_session(session):
        raise MachineError(400, "Session names are 1-64 letters, digits, _ or - (no leading -).")
    m = _machine(name)
    if not m["key"]:
        raise MachineError(400, f"{m['name']} has no Keys entry (Settings > Integrations > Machines).")
    if not trusted_keys(m):
        raise MachineError(409, f"Trust {m['name']}'s host key first (Settings > Integrations > Machines).", code="host_key")
    stdin = None
    if verb == "put":
        stdin = json.dumps(clean_push(body or {})).encode("utf-8")
    elif verb == "put-action":
        stdin = json.dumps(clean_action(body or {})).encode("utf-8")
    key = await asyncio.to_thread(_private_key, str(owner or ""), m["key"])
    tmpdir = tempfile.mkdtemp(prefix="call-", dir=key_tmp_dir())
    try:
        path = os.path.join(tmpdir, "id")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(key)
        remote = f"{verb} {session}" if session else verb
        wait = MACHINES_RUN_CALL_TIMEOUT_SECONDS if verb == "run" else MACHINES_SSH_CALL_TIMEOUT_SECONDS
        rc, out, err = await _run(ssh_argv(m, path, remote), timeout=wait, stdin=stdin)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    text = err.decode("utf-8", "replace")
    try:
        reply = json.loads(out.decode("utf-8", "replace").strip().splitlines()[-1] if out.strip() else "")
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        if rc == 255 or text.strip():
            raise _explain(rc, text, m)
        raise MachineError(502, f"{m['name']} did not answer like the Outis guard: is the authorized_keys line "
                                "forcing outis-cc-guard?", code="no_guard")
    if not reply.get("ok"):
        raise MachineError(409 if rc == 2 else 502, str(reply.get("error") or "The guard refused."),
                           code="refused" if rc == 2 else "failed")
    reply["machine"] = m["name"]
    return reply


def clean_push(body: Dict[str, Any]) -> Dict[str, Any]:
    """Session JSON for ``put``: {cwd, commands} (same rule as the guard)."""
    cwd = body.get("cwd")
    commands = body.get("commands")

    def plain(text: Any, limit: int) -> bool:
        return isinstance(text, str) and 0 < len(text) <= limit and not any(c in text for c in "\x00\r\n")

    if not plain(cwd, 4096) or not cwd.startswith("/"):
        raise MachineError(400, "The folder must be an absolute path on the machine.")
    if (not isinstance(commands, list) or not 1 <= len(commands) <= CC_COMMANDS_MAX
            or not all(plain(c, CC_COMMAND_MAX_CHARS) for c in commands)):
        raise MachineError(400, f"Commands: 1-{CC_COMMANDS_MAX} one-line commands of at most "
                                f"{CC_COMMAND_MAX_CHARS} characters.")
    out = {"cwd": cwd, "commands": list(commands)}
    if len(json.dumps(out).encode("utf-8")) > CC_PUSH_MAX_BYTES:
        raise MachineError(400, "Those commands are too long to push.")
    return out


def clean_action(body: Dict[str, Any]) -> Dict[str, Any]:
    """Action JSON for ``put-action``: {cwd, commands, mode, timeout} (same rule as the guard)."""
    if not isinstance(body, dict):
        raise MachineError(400, "An action is {cwd, commands, mode, timeout}.")
    out = clean_push({"cwd": body.get("cwd"), "commands": body.get("commands")})
    mode = body.get("mode") or "capture"
    if mode not in MACHINE_ACTION_MODES:
        raise MachineError(400, "Mode must be capture or tmux.")
    timeout = body.get("timeout", 60)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= MACHINE_ACTION_TIMEOUT_MAX:
        raise MachineError(400, f"Timeout must be 1-{MACHINE_ACTION_TIMEOUT_MAX} seconds.")
    out.update(mode=mode, timeout=timeout)
    if len(json.dumps(out).encode("utf-8")) > CC_PUSH_MAX_BYTES:
        raise MachineError(400, "That action is too long to push.")
    return out
