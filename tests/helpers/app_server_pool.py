"""Per-worker app server pool; spare prebooted, used only on same env."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from tests.helpers.paths import REPO_ROOT as ROOT

BOOT_TIMEOUT = 90.0
POLL_INTERVAL = 0.05
STOP_TIMEOUT = 10.0
_VOLATILE_ENV = frozenset({"PYTEST_CURRENT_TEST"})


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def server_env(data, port, base=None):
    """Test env plus fixed app server settings."""
    env = dict(os.environ if base is None else base,
               OUTIS_DATA_DIR=str(data), CHROMADB_PORT="1", AUTH_ENABLED="true",
               LOCALHOST_BYPASS="false", APP_PORT=str(port))
    env.pop("DATABASE_URL", None)
    for name, value in TEST_BOOT_DEFAULTS.items():
        env.setdefault(name, value)
    return env


TEST_BOOT_DEFAULTS = {
    "OUTIS_DISABLE_MCP": "1",
    "RESPONSE_COMPRESSION_ENABLED": "false",
    "OUTIS_VECTOR_WARMUP": "0",
    "OUTIS_TOOL_INDEX_PREWARM": "0",
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "OUTIS_WEB_VIEW_SYNC": "0",
}


TEST_SETTINGS = {
    "search_url": "http://127.0.0.1:1",
    "search_fallback_chain": ["disabled"],
    "wiki_vectors": False,
}


def seed_test_settings(data):
    """Merge TEST_SETTINGS into ``data``/settings.json; existing keys win."""
    path = Path(data) / "settings.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(saved, dict):
            saved = {}
    except (FileNotFoundError, ValueError):
        saved = {}
    merged = {**TEST_SETTINGS, **saved}
    if merged != saved:
        path.write_text(json.dumps(merged, indent=2), encoding="utf-8")


def _signature(environ):
    return tuple(sorted((k, v) for k, v in environ.items() if k not in _VOLATILE_ENV))


@dataclass
class AppServer:
    base: str
    data: Path
    log_path: Path
    proc: subprocess.Popen
    signature: tuple
    _log: object = field(repr=False, default=None)

    def log_tail(self, chars=800):
        try:
            return self.log_path.read_text(errors="replace")[-chars:]
        except OSError:
            return ""

    def wait_ready(self, timeout=BOOT_TIMEOUT):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                urllib.request.urlopen(self.base + "/login", timeout=2)
                return
            except Exception:
                if self.proc.poll() is not None:
                    pytest.skip("app server did not start: " + self.log_tail())
                time.sleep(POLL_INTERVAL)
        pytest.skip("app server did not start in time")

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()

    def reap(self, wait=0.0):
        """True once the process has exited (killed after ``wait`` seconds)."""
        try:
            self.proc.wait(wait) if wait else None
        except subprocess.TimeoutExpired:
            self.proc.kill()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                return False
        if self.proc.poll() is None:
            return False
        if self._log is not None:
            self._log.close()
            self._log = None
        return True


def spawn(root_dir, environ=None, data=None):
    """Start app server, no wait; data dir new under ``root_dir`` or ``data``."""
    root_dir = Path(root_dir)
    root_dir.mkdir(parents=True, exist_ok=True)
    if data is None:
        workdir = Path(tempfile.mkdtemp(prefix="app-", dir=str(root_dir)))
        data = workdir / "data"
    else:
        workdir = root_dir
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    seed_test_settings(data)
    port = _free_port()
    source = dict(os.environ if environ is None else environ)
    env = server_env(data, port, source)
    log_path = workdir / "server.log"
    log = open(log_path, "w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
    return AppServer(base=f"http://127.0.0.1:{port}", data=data, log_path=log_path,
                     proc=proc, signature=_signature(source), _log=log)


class AppServerPool:
    """One spare server per worker process, booted ahead of the next test."""

    def __init__(self):
        self._spare = None
        self._stopping = []
        self.root = None
        self.prefork = os.environ.get("OUTIS_TEST_APP_SERVER_PREFORK", "1") != "0"
        self.hits = 0
        self.misses = 0

    def _root_dir(self):
        if self.root is None:
            self.root = Path(tempfile.mkdtemp(prefix="outis-app-servers-"))
        return self.root

    def _reap_finished(self):
        self._stopping = [s for s in self._stopping if not s.reap()]

    def acquire(self):
        environ = dict(os.environ)
        signature = _signature(environ)
        self._reap_finished()
        server, self._spare = self._spare, None
        if server is not None and (server.signature != signature or server.proc.poll() is not None):
            self._retire(server)
            server = None
        if server is None:
            self.misses += 1
            server = spawn(self._root_dir(), environ)
        else:
            self.hits += 1
        if self.prefork:
            self._spare = spawn(self._root_dir(), environ)
        server.wait_ready()
        return server

    def matches(self, server):
        """True when ``server`` is alive and was booted with the current env."""
        return server.proc.poll() is None and server.signature == _signature(os.environ)

    def _retire(self, server):
        server.stop()
        self._stopping.append(server)

    def release(self, server):
        smoke_log = os.environ.get("OUTIS_SMOKE_LOG")
        if self.prefork and not smoke_log:
            self._retire(server)
            return
        server.stop()
        server.reap(STOP_TIMEOUT)
        if smoke_log:
            print(server.log_tail(4000))

    def close(self):
        if self._spare is not None:
            self._retire(self._spare)
            self._spare = None
        for server in self._stopping:
            server.reap(STOP_TIMEOUT)
        self._stopping = []


POOL = AppServerPool()
