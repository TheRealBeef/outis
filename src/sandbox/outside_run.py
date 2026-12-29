"""One approved bash / python call outside agent sandbox.

Security: held for user card before every bypass; runs only when this exact
call's approval or gate cleared it. Refused: API-token / non-live-chat runs, ``#!bg``, Keys secrets.
"""
from __future__ import annotations

import asyncio
import os
import re
import signal
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional, Tuple

from core import private_chats, private_files
from src.constants import (RUN_SCOPE_HEADER, RUN_SCOPE_HOST, RUN_SCOPE_OUTIS,
                           RUN_SCOPE_SANDBOX, TOOL_OUTPUT_CAPTURE_CHARS)

SCOPE_TOOLS = frozenset({"bash", "python"})
OUTSIDE_SCOPES = (RUN_SCOPE_OUTIS, RUN_SCOPE_HOST)
SETTING_KEY = "outside_sandbox_runs"
SETTING_ON, SETTING_OUTIS_ONLY, SETTING_OFF = "on", "outis", "off"
SETTING_VALUES = (SETTING_ON, SETTING_OUTIS_ONLY, SETTING_OFF)
RUN_LABELS = {RUN_SCOPE_OUTIS: "Run in Outis container", RUN_SCOPE_HOST: "Run on host"}
HELD_ACTION = "held_outside"
_KILL_GRACE_S = 5
APPROVAL_SETTING_KEY = "outside_sandbox_approval"
APPROVAL_MANUAL, APPROVAL_AUTO, APPROVAL_CHAT = "manual", "auto_review", "chat"
APPROVAL_VALUES = (APPROVAL_MANUAL, APPROVAL_AUTO, APPROVAL_CHAT)
CHAT_APPROVAL_PREFIX = "outside:"
_SENSITIVE_PATH = re.compile(
    r"(?:^|[\s'\"=:(/])(?:config/|\.env\b|\.ssh\b|data/auth|auth\.json\b|data/secrets\b|keyvault\.key\b)"
    r"|\.(?:key|pem)\b|~/\.ssh")


def run_scope_header(scope: Any) -> str:
    """First content line for ``scope`` ("" for sandbox)."""
    value = str(scope or "").strip().lower()
    if not value or value == RUN_SCOPE_SANDBOX:
        return ""
    return RUN_SCOPE_HEADER + value + "\n"


def split_run_scope(tool: Any, content: Any) -> Tuple[Optional[str], Any]:
    """(scope, content minus scope line); (None, content) for sandbox.
    Unknown scope returned as given (gate refuses)."""
    if tool not in SCOPE_TOOLS or not isinstance(content, str) or not content.startswith(RUN_SCOPE_HEADER):
        return None, content
    line, _, rest = content.partition("\n")
    scope = line[len(RUN_SCOPE_HEADER):].strip().lower()
    if scope == RUN_SCOPE_SANDBOX:
        return None, rest
    return scope or "?", rest


def setting_mode() -> str:
    try:
        from src.settings.store import get_setting
        value = str(get_setting(SETTING_KEY, SETTING_ON) or "").strip().lower()
    except Exception:
        return SETTING_OFF
    return value if value in SETTING_VALUES else SETTING_OFF


def host_target() -> str:
    from src.sandbox.remote_shell import host_profile
    profile = host_profile()
    return profile["target"] if profile else ""


def available_scopes() -> tuple:
    """Scopes askable now (setting + host target)."""
    mode = setting_mode()
    if mode == SETTING_OFF:
        return ()
    if mode == SETTING_ON and host_target():
        return OUTSIDE_SCOPES
    return (RUN_SCOPE_OUTIS,)


def scope_words(scope: Any) -> str:
    """Where call runs, in words."""
    if scope == RUN_SCOPE_OUTIS:
        return "in the Outis app container (it sees app data, uploads, every workspace and the app files)"
    if scope == RUN_SCOPE_HOST:
        target = host_target()
        return f"on the host over SSH ({target})" if target else "on the host over SSH"
    return "in the sandbox"


def _not_live_chat(run_security: Any) -> bool:
    source = str(getattr(run_security, "review_source", "chat") or "chat")
    return source != "chat"


def refusal(run_security: Any, tool: Any, scope: str, rest: Any) -> Optional[str]:
    """Why call cannot be asked for (None = ask user)."""
    if scope not in OUTSIDE_SCOPES:
        return f"run_scope must be one of sandbox, outis, host (got '{scope}')."
    if scope not in available_scopes():
        if setting_mode() == SETTING_OFF:
            return ("runs outside the sandbox are turned off (Settings > Agent Tools > Tool approvals > "
                    "Outside-sandbox runs). Run it in the sandbox or tell the user.")
        if scope == RUN_SCOPE_HOST and not host_target():
            return "run_scope host is not set up here (no host target). Use outis or the sandbox."
        return "run_scope host is turned off in Settings (only outis is allowed). Use outis or the sandbox."
    if getattr(run_security, "delegated_credential", False):
        return "runs outside the sandbox are not available to API-token runs."
    if run_security is not None and _not_live_chat(run_security):
        return "runs outside the sandbox need the user's card in a live chat; not available here."
    from src.trust.keyvault.bound_values import SECRETS_HEADER
    text = str(rest or "")
    if text.startswith(SECRETS_HEADER):
        return "Keys secrets can't be used outside the sandbox; drop secrets or run_scope."
    if tool == "bash" and text.lstrip().startswith("#!bg"):
        return "#!bg jobs run only in the sandbox; run it in the foreground."
    if not text.strip():
        return f"{tool}: nothing to run."
    return None


def approval_mode() -> str:
    """outside_sandbox_approval setting."""
    try:
        from src.settings.store import get_setting
        value = str(get_setting(APPROVAL_SETTING_KEY, APPROVAL_MANUAL) or "").strip().lower()
    except Exception:
        return APPROVAL_MANUAL
    return value if value in APPROVAL_VALUES else APPROVAL_MANUAL


def effective_approval_mode() -> str:
    """Effective outside mode; ``manual`` unless main mode is auto_review."""
    try:
        from src.trust.approvals.reviewer import review_enabled
        if not review_enabled():
            return APPROVAL_MANUAL
    except Exception:
        return APPROVAL_MANUAL
    return approval_mode()


def chat_key(scope: Any) -> str:
    return CHAT_APPROVAL_PREFIX + str(scope or "")


def names_sensitive_path(text: Any) -> bool:
    """Names app config / secrets, keys, SSH, auth or Vault files."""
    value = str(text or "")
    if _SENSITIVE_PATH.search(value):
        return True
    from src.constants import AUTH_FILE, KEYVAULT_DIR, KEYVAULT_KEY_FILE
    return any(p and p in value for p in (AUTH_FILE, KEYVAULT_DIR, KEYVAULT_KEY_FILE))


def chat_approved(run_security: Any, scope: Any) -> bool:
    """Scope approved in this chat (mode ``chat``)."""
    approvals = getattr(run_security, "chat_approvals", None) or {}
    return chat_key(scope) in approvals


def auto_path(run_security: Any, tool: Any, content: Any) -> Optional[str]:
    """No-card answer: ``"read_only"`` (runs), ``"review"`` (reviewer) or None (card)."""
    scope, rest = split_run_scope(tool, content)
    if scope not in OUTSIDE_SCOPES or run_security is None:
        return None
    mode = effective_approval_mode()
    if mode == APPROVAL_MANUAL or (mode == APPROVAL_CHAT and not chat_approved(run_security, scope)):
        return None
    from src.trust.approvals.reviewer import matched_trigger, read_only_shell
    if (tool == "bash" and read_only_shell("bash", rest, outside=True) and not names_sensitive_path(rest)
            and matched_trigger("bash", rest, any_mode=True) is None):
        return "read_only"
    return "review"


def approve_call(run_security: Any, tool: Any, content: Any) -> None:
    """Gate cleared this exact call."""
    approved = getattr(run_security, "outside_approved", None)
    if isinstance(approved, set):
        approved.add((str(tool or ""), str(content or "").strip()))


def call_approved(run_security: Any, tool: Any, content: Any) -> bool:
    approved = getattr(run_security, "outside_approved", None) or ()
    return (str(tool or ""), str(content or "").strip()) in approved


def hold_reason(scope: str) -> str:
    mode = effective_approval_mode()
    tail = {APPROVAL_AUTO: "Asked because the reviewer did not clear it.",
            APPROVAL_CHAT: "Approving lets later calls of this kind in this chat go through auto-review."
            }.get(mode, "Asked every time.")
    return f"Runs outside the sandbox, {scope_words(scope)}. {tail}"


def gate_decision(run_security: Any, tool: Any, content: Any):
    """Gate answer for outside call: refused or held (None = sandbox)."""
    scope, rest = split_run_scope(tool, content)
    if scope is None:
        return None
    from src.trust.capabilities import ToolGateDecision
    why = refusal(run_security, tool, scope, rest)
    if why:
        return ToolGateDecision(False, why, refused=True)
    if call_approved(run_security, tool, content):
        return ToolGateDecision(True)
    return ToolGateDecision(False, hold_reason(scope))


def card_fields(tool: Any, content: Any) -> Optional[dict]:
    """Extra card fields for outside call."""
    scope, rest = split_run_scope(tool, content)
    if scope is None or scope not in OUTSIDE_SCOPES:
        return None
    mode = effective_approval_mode()
    note = {APPROVAL_AUTO: "The reviewer did not clear it; read-only commands run without a card.",
            APPROVAL_CHAT: "Approving lets later calls here in this chat run without a card "
                           "(the reviewer still checks anything not read-only)."}.get(mode, "Asked for every call.")
    return {"run_scope": scope, "run_scope_words": scope_words(scope),
            "run_label": RUN_LABELS[scope], "content": rest, "run_scope_note": note}


def approved_tool() -> Optional[str]:
    from src.tools.execution import exact_approved_tool
    return exact_approved_tool()


async def _read_capped(stream, cap: int):
    from src.sandbox.remote_shell import _read_capped as read
    return await read(stream, cap)


async def _run_local(tool: str, script: str, *, cwd: str, env: dict, timeout: int) -> dict:
    """Run in Outis container: trimmed env (no app secrets), own process group."""
    from src.tools.utils import _truncate
    tmp = tempfile.mkdtemp(prefix="outis-outside-", dir=(
        private_files.folder("run", "script") if private_chats.text_hidden() else None))
    path = os.path.join(tmp, "script.py" if tool == "python" else "script.sh")
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(script)
        os.chmod(path, 0o600)
        argv = [sys.executable or "python3", "-I", path] if tool == "python" else ["bash", path]
        proc = await asyncio.create_subprocess_exec(
            *argv, cwd=cwd if cwd and os.path.isdir(cwd) else None, env=env,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, start_new_session=True)
        started = time.monotonic()
        timed_out = False
        try:
            (out, out_cut), (err, err_cut), _ = await asyncio.wait_for(asyncio.gather(
                _read_capped(proc.stdout, TOOL_OUTPUT_CAPTURE_CHARS),
                _read_capped(proc.stderr, TOOL_OUTPUT_CAPTURE_CHARS),
                proc.wait()), timeout=timeout)
        except asyncio.TimeoutError:
            timed_out = True
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                except (ProcessLookupError, PermissionError):
                    break
                try:
                    await asyncio.wait_for(proc.wait(), timeout=_KILL_GRACE_S)
                    break
                except asyncio.TimeoutError:
                    continue
            out, out_cut, err, err_cut = b"", False, b"", False
        rc = proc.returncode
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass
    if timed_out:
        return {"error": f"{tool}: timed out after {timeout}s in the Outis container; process group killed.",
                "exit_code": 124, "timed_out": True,
                "elapsed_s": round(time.monotonic() - started, 1)}
    stdout = out.decode("utf-8", "replace").rstrip() + ("\n[output truncated]" if out_cut else "")
    stderr = err.decode("utf-8", "replace").rstrip() + ("\n[stderr truncated]" if err_cut else "")
    output = stdout
    if stderr:
        output = (output + "\nSTDERR: " + stderr).strip() if output else "STDERR: " + stderr
    _cut = TOOL_OUTPUT_CAPTURE_CHARS if (out_cut or err_cut) else None
    return {"output": _truncate(output, capture_cut=_cut) or "(no output)", "exit_code": rc or 0}


async def execute(tool: str, scope: str, script: str, *, cwd: str, env: dict) -> dict:
    """Run one approved outside call; caller checked approval."""
    from src.tools.impl.subprocess_tools import DEFAULT_BASH_TIMEOUT, DEFAULT_PYTHON_TIMEOUT, SUDO_PATTERN
    timeout = DEFAULT_PYTHON_TIMEOUT if tool == "python" else DEFAULT_BASH_TIMEOUT
    if tool == "bash" and SUDO_PATTERN.search(script):
        return {"error": "bash: sudo/privilege escalation is unavailable in agent execution",
                "exit_code": 1, "not_launched": True}
    from src.tools.runtime.journal import mark_operation_started
    if scope == RUN_SCOPE_HOST:
        from src.sandbox.remote_shell import host_profile, run_remote
        profile = host_profile()
        if profile is None:
            return {"error": f"{tool}: host target is not set; not run", "exit_code": 1, "not_launched": True}
        from src.projects.code import host_workdir
        start_in = host_workdir(cwd)
        if start_in:
            profile = {**profile, "workdir": start_in}
        mark_operation_started("outside_sandbox", run_scope=scope, target=profile["target"])
        result = await run_remote(script, tool=tool, timeout=timeout, profile=profile)
        result["host"] = profile["target"]
    else:
        mark_operation_started("outside_sandbox", run_scope=scope, target="outis-container")
        result = await _run_local(tool, script, cwd=cwd, env=env, timeout=timeout)
    result["run_scope"] = scope
    return result


def blocked_result(tool: str, reason: str) -> Tuple[str, dict]:
    return f"{tool}: BLOCKED", {"error": f"{tool}: {reason}", "exit_code": 1, "blocked": True,
                                "policy": "outside_sandbox_run"}


# ── Hint after sandbox call failed on outside path ────────────────────────

_ABS_PATH_RE = re.compile(r"(?<![\w.~-])(/(?:[\w.@+-]+/)*[\w.@+ -]*[\w.@+-])")
_MISSING_RE = re.compile(r"No such file or directory|cannot access|FileNotFoundError|not found",
                         re.IGNORECASE)


def _outside_paths(text: str, workspace: str) -> list:
    """Absolute paths existing in container but not agent workspace."""
    from src.constants import DATA_DIR
    found = []
    root = Path(workspace).resolve() if workspace else None
    data = Path(DATA_DIR).resolve()
    for match in _ABS_PATH_RE.finditer(text or ""):
        candidate = match.group(1).strip()
        if len(candidate) < 2:
            continue
        try:
            path = Path(candidate).resolve()
            if not path.exists():
                continue
            if candidate.startswith(("/workspace", "/tmp", "/dev", "/proc")) and data not in path.parents:
                continue
            if root is not None and (path == root or root in path.parents):
                continue
        except (OSError, ValueError):
            continue
        if candidate not in found:
            found.append(candidate)
        if len(found) >= 3:
            break
    return found


def outside_path_hint(tool: Any, content: Any, result: Any, *, workspace: str = "") -> Optional[str]:
    """Hint to retry with run_scope="outis" after sandbox failed on container-only path."""
    if tool not in SCOPE_TOOLS or not isinstance(result, dict):
        return None
    scope, rest = split_run_scope(tool, content)
    if scope is not None or RUN_SCOPE_OUTIS not in available_scopes():
        return None
    code = result.get("exit_code")
    text = " ".join(str(result.get(k) or "") for k in ("error", "output", "stderr"))
    if code in (0, None) or not _MISSING_RE.search(text):
        return None
    paths = _outside_paths(str(rest or ""), workspace)
    if not paths:
        return None
    return (f"{', '.join(paths)} is outside the sandbox (it exists in the Outis container). If the user "
            f"agrees, re-run the same call with run_scope=\"outis\"; the user approves it on a card.")
