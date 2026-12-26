"""Sandboxed LibreOffice conversions of uploads."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from src.constants import (
    OFFICE_CONVERT_CPU_SECONDS, OFFICE_CONVERT_FILE_BYTES, OFFICE_CONVERT_MAX_PARALLEL,
    OFFICE_CONVERT_MAX_WAITING, OFFICE_CONVERT_MEMORY_BYTES, OFFICE_CONVERT_TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)


class OfficeConvertError(Exception):
    """Conversion failed; ``status`` = HTTP status to answer."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class OfficeUnavailable(OfficeConvertError):
    def __init__(self, message: str = "LibreOffice (soffice) is not installed on the app host"):
        super().__init__(message, 503)


class OfficeBusy(OfficeConvertError):
    def __init__(self):
        super().__init__("Too many document conversions are running; try again in a moment", 503)


class OfficeTimeout(OfficeConvertError):
    def __init__(self):
        super().__init__("Document conversion timed out", 504)


# Profile: no macros, active content, link updates. Dead proxy so no network even without bubblewrap. Writer
# Content/Update/Link: 0 always, 1 on request, 2 never. Calc Content/Update/Link: 0 always, 1 never, 2 on
# request.
_PROFILE_XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableActiveContent" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>1</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Misc"><prop oor:name="UseLocking" oor:op="fuse"><value>false</value></prop></item>
<item oor:path="/org.openoffice.Inet/Settings"><prop oor:name="ooInetProxyType" oor:op="fuse"><value>1</value></prop></item>
<item oor:path="/org.openoffice.Inet/Settings"><prop oor:name="ooInetHTTPProxyName" oor:op="fuse"><value>127.0.0.1</value></prop></item>
<item oor:path="/org.openoffice.Inet/Settings"><prop oor:name="ooInetHTTPProxyPort" oor:op="fuse"><value>9</value></prop></item>
<item oor:path="/org.openoffice.Inet/Settings"><prop oor:name="ooInetHTTPSProxyName" oor:op="fuse"><value>127.0.0.1</value></prop></item>
<item oor:path="/org.openoffice.Inet/Settings"><prop oor:name="ooInetHTTPSProxyPort" oor:op="fuse"><value>9</value></prop></item>
<item oor:path="/org.openoffice.Inet/Settings"><prop oor:name="ooInetFTPProxyName" oor:op="fuse"><value>127.0.0.1</value></prop></item>
<item oor:path="/org.openoffice.Inet/Settings"><prop oor:name="ooInetFTPProxyPort" oor:op="fuse"><value>9</value></prop></item>
<item oor:path="/org.openoffice.Inet/Settings"><prop oor:name="ooInetNoProxy" oor:op="fuse"><value></value></prop></item>
</oor:items>
"""

_state = {"running": 0, "waiting": 0}
_semaphores: dict = {}


def find_soffice() -> Optional[str]:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _get_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _semaphores.get(id(loop))
    if sem is None:
        _semaphores.clear()
        sem = _semaphores[id(loop)] = asyncio.Semaphore(max(1, int(OFFICE_CONVERT_MAX_PARALLEL)))
    return sem


def write_profile(profile_dir: Path) -> Path:
    """Fresh LibreOffice profile with hardened settings."""
    user_dir = profile_dir / "user"
    user_dir.mkdir(parents=True, exist_ok=True)
    xcu = user_dir / "registrymodifications.xcu"
    xcu.write_text(_PROFILE_XCU, encoding="utf-8")
    return xcu


_DEAD_PROXY = "http://127.0.0.1:9"


def minimal_env(tmp_dir: Path) -> dict:
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(tmp_dir),
        "TMPDIR": str(tmp_dir),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "SAL_USE_VCLPLUGIN": "svp",
        "http_proxy": _DEAD_PROXY, "https_proxy": _DEAD_PROXY, "ftp_proxy": _DEAD_PROXY,
        "all_proxy": _DEAD_PROXY, "HTTP_PROXY": _DEAD_PROXY, "HTTPS_PROXY": _DEAD_PROXY,
        "ALL_PROXY": _DEAD_PROXY, "no_proxy": "", "NO_PROXY": "",
    }


def _rlimit_preexec():
    def apply():
        try:
            import resource
            for name, value in (
                ("RLIMIT_AS", OFFICE_CONVERT_MEMORY_BYTES),
                ("RLIMIT_CPU", OFFICE_CONVERT_CPU_SECONDS),
                ("RLIMIT_FSIZE", OFFICE_CONVERT_FILE_BYTES),
            ):
                limit = getattr(resource, name, None)
                if limit is None:
                    continue
                soft, hard = resource.getrlimit(limit)
                cap = value if hard == resource.RLIM_INFINITY else min(value, hard)
                resource.setrlimit(limit, (cap, hard))
        except Exception:
            pass
    return apply


_BWRAP_OK: dict = {}
_WARNED_NO_SANDBOX: list = []


def _bwrap_works() -> bool:
    """Probe once whether bubblewrap runs with conversion's flags (incl. ``--unshare-net``)."""
    if "ok" not in _BWRAP_OK:
        _BWRAP_OK["ok"] = False
        try:
            from src.sandbox.containment import _bwrap_available
            if _bwrap_available():
                with tempfile.TemporaryDirectory(prefix="outis-office-probe-") as probe:
                    argv = _bwrap_args(Path(probe)) + ["/bin/true"]
                    result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, timeout=5, check=False)
                    _BWRAP_OK["ok"] = result.returncode == 0
                    if result.returncode != 0:
                        logger.warning("bubblewrap can't sandbox LibreOffice here (%s); "
                                       "conversions run without it",
                                       (result.stderr or b"").decode("utf-8", "replace").strip()[:200])
        except Exception:
            _BWRAP_OK["ok"] = False
    return _BWRAP_OK["ok"]


def _bwrap_failed(proc: subprocess.CompletedProcess) -> bool:
    """True when run died in bubblewrap setup, not soffice."""
    return proc.returncode != 0 and (proc.stderr or "").lstrip().startswith("bwrap:")


def _bwrap_prefix(tmp_dir: Path) -> list:
    """bubblewrap argv: no network, only ``tmp_dir`` writable. [] when unavailable."""
    if not shutil.which("bwrap") or not _bwrap_works():
        return []
    return _bwrap_args(tmp_dir)


def _bwrap_args(tmp_dir: Path) -> list:
    bwrap = shutil.which("bwrap")
    if not bwrap:
        return []
    tmp = str(tmp_dir)
    args = [
        os.path.abspath(bwrap), "--die-with-parent", "--unshare-pid", "--unshare-net",
        "--unshare-ipc", "--tmpfs", "/",
        "--dir", "/usr", "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/bin", "/bin",
        "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64",
        "--symlink", "usr/bin", "/sbin",
        "--dir", "/etc", "--ro-bind", "/etc", "/etc",
        "--dir", "/tmp", "--tmpfs", "/tmp",
        "--dev", "/dev", "--proc", "/proc",
    ]
    if os.path.isdir("/opt"):
        args.extend(["--dir", "/opt", "--ro-bind", "/opt", "/opt"])
    parent = os.path.dirname(tmp)
    parts = [p for p in parent.split(os.sep) if p]
    built = ""
    for part in parts:
        built += os.sep + part
        if built not in ("/usr", "/etc", "/tmp", "/opt", "/dev", "/proc"):
            args.extend(["--dir", built])
    args.extend(["--bind", tmp, tmp, "--chdir", tmp])
    return args


def build_argv(soffice: str, tmp_dir: Path, source: Path, target: str,
               infilter: Optional[str] = None, *, sandbox: bool = True) -> list:
    profile = tmp_dir / "profile"
    argv = [
        soffice, f"-env:UserInstallation={profile.as_uri()}",
        "--headless", "--invisible", "--norestore", "--nolockcheck", "--nodefault", "--nologo",
    ]
    if infilter:
        argv.append(f"--infilter={infilter}")
    argv.extend(["--convert-to", target, "--outdir", str(tmp_dir), str(source)])
    prefix = _bwrap_prefix(tmp_dir) if sandbox else []
    return prefix + argv


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=10)
    except Exception:
        pass


def _prlimit_prefix() -> list:
    """Rlimits via ``prlimit`` (``preexec_fn`` unsafe with threads)."""
    tool = shutil.which("prlimit")
    if not tool:
        return []
    return [tool, f"--as={int(OFFICE_CONVERT_MEMORY_BYTES)}", f"--cpu={int(OFFICE_CONVERT_CPU_SECONDS)}",
            f"--fsize={int(OFFICE_CONVERT_FILE_BYTES)}", "--"]


def run_soffice(argv: list, tmp_dir: Path, timeout: float) -> subprocess.CompletedProcess:
    """One conversion: own process group, minimal env, rlimits."""
    limit = _prlimit_prefix()
    proc = subprocess.Popen(
        [*limit, *argv],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=minimal_env(tmp_dir), cwd=str(tmp_dir),
        start_new_session=True, preexec_fn=None if limit else _rlimit_preexec(),
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        raise OfficeTimeout()
    except BaseException:
        _kill_group(proc)
        raise
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    return subprocess.CompletedProcess(
        argv, proc.returncode,
        (out or b"").decode("utf-8", errors="replace"),
        (err or b"").decode("utf-8", errors="replace"),
    )


def convert_bytes_sync(data: bytes, ext: str, target: str, *, stem: str = "document",
                       infilter: Optional[str] = None,
                       timeout: float = OFFICE_CONVERT_TIMEOUT_SECONDS,
                       soffice: Optional[str] = None) -> bytes:
    soffice = soffice or find_soffice()
    if not soffice:
        raise OfficeUnavailable()
    ext = ext if ext.startswith(".") else f".{ext}"
    with tempfile.TemporaryDirectory(prefix="outis-office-") as temp:
        tmp_dir = Path(temp)
        write_profile(tmp_dir / "profile")
        safe_stem = re.sub(r"[^\w\-. ]+", "_", stem or "document").lstrip(".-")[:80] or "document"
        source = tmp_dir / f"{safe_stem}{ext.lower()}"
        source.write_bytes(data)
        argv = build_argv(soffice, tmp_dir, source, target, infilter)
        if argv and argv[0] == soffice and not _WARNED_NO_SANDBOX:
            _WARNED_NO_SANDBOX.append(True)
            logger.warning("LibreOffice runs without bubblewrap here (no user namespaces); "
                           "relying on the input sanitizer, a dead proxy and the hardened profile")
        proc = run_soffice(argv, tmp_dir, timeout)
        if argv and argv[0] != soffice and _bwrap_failed(proc):
            logger.warning("bubblewrap failed for LibreOffice (%s); retrying without it",
                           (proc.stderr or "").strip()[:200])
            _BWRAP_OK["ok"] = False
            argv = build_argv(soffice, tmp_dir, source, target, infilter, sandbox=False)
            proc = run_soffice(argv, tmp_dir, timeout)
        output = tmp_dir / f"{safe_stem}.{target.split(':', 1)[0]}"
        if proc.returncode != 0 or not output.exists() or output.stat().st_size == 0:
            logger.warning("LibreOffice conversion to %s failed (rc=%s): %s",
                           target, proc.returncode, (proc.stderr or "")[-300:])
            raise OfficeConvertError(f"LibreOffice could not convert this {ext} file", 422)
        return output.read_bytes()


async def convert_bytes(data: bytes, ext: str, target: str, *, stem: str = "document",
                        infilter: Optional[str] = None,
                        timeout: float = OFFICE_CONVERT_TIMEOUT_SECONDS) -> bytes:
    """Convert ``data`` to ``target`` off loop, bounded parallel."""
    soffice = find_soffice()
    if not soffice:
        raise OfficeUnavailable()
    if _state["waiting"] >= OFFICE_CONVERT_MAX_WAITING:
        raise OfficeBusy()
    sem = _get_semaphore()
    _state["waiting"] += 1
    try:
        await sem.acquire()
    finally:
        _state["waiting"] -= 1
    _state["running"] += 1

    async def _run_holding_slot():
        try:
            return await asyncio.to_thread(
                convert_bytes_sync, data, ext, target,
                stem=stem, infilter=infilter, timeout=timeout, soffice=soffice,
            )
        finally:
            _state["running"] -= 1
            sem.release()

    task = asyncio.ensure_future(_run_holding_slot())
    task.add_done_callback(lambda t: t.cancelled() or t.exception())
    return await asyncio.shield(task)


# ── Running records (status kind doc_import) ──────────────────────────────

class status_job:
    """``with status_job(owner, name, base=DOC_JOB_LABELS[...], href=...) as key:`` = a ``doc_import`` status record live while
    the block runs (Running window); ends done, failed (error as detail) or stopped (cancelled). Never raises."""

    def __init__(self, owner, title: str, *, base: str = "", href: Optional[str] = None,
                 rid: Optional[str] = None):
        import uuid
        from src.constants import DOC_JOB_LABELS
        self.owner, self.title, self.href = owner, str(title or "document")[:120], href
        self.base = base or DOC_JOB_LABELS["convert"]
        self.rid = rid or uuid.uuid4().hex[:12]
        self.key: Optional[str] = None

    def __enter__(self) -> Optional[str]:
        try:
            from src.app import status as status_records
            self.key = status_records.job_start("doc_import", self.rid, self.owner, title=self.title,
                                                base=self.base, href=self.href)
        except Exception:
            logger.debug("doc_import record not started", exc_info=True)
        return self.key

    def __exit__(self, exc_type, exc, tb) -> bool:
        if not self.key:
            return False
        if exc_type is None:
            state, detail = "done", ""
        elif issubclass(exc_type, asyncio.CancelledError):
            state, detail = "stopped", ""
        else:
            state, detail = "failed", str(getattr(exc, "detail", None) or exc or exc_type.__name__)
        try:
            from src.app import status as status_records
            status_records.job_end(self.key, state, detail)
        except Exception:
            logger.debug("doc_import record not ended", exc_info=True)
        return False
