"""Failure-drill harness: one injected failure at a time, loopback only."""
from __future__ import annotations

import builtins
import errno
import io
import os
import shutil
import socket
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator, Tuple


class SimulatedCrash(BaseException):
    """The process died here (a restart follows)."""


def closed_port() -> int:
    """A loopback port nothing listens on (bound, then released)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def stalled_host() -> Iterator[Tuple[str, int]]:
    """A listener that accepts and never replies; yields (host, port)."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    held = []
    stop = threading.Event()

    def accept() -> None:
        srv.settimeout(0.1)
        while not stop.is_set():
            try:
                conn, _addr = srv.accept()
                held.append(conn)
            except OSError:
                continue

    t = threading.Thread(target=accept, daemon=True)
    t.start()
    try:
        yield "127.0.0.1", srv.getsockname()[1]
    finally:
        stop.set()
        t.join(2)
        for c in held:
            c.close()
        srv.close()


class _Server:
    def __init__(self, status: int, body: str, content_type: str):
        self.status, self.body, self.content_type = status, body, content_type
        self.requests: list = []
        self.url = ""


@contextmanager
def http_server(status: int = 503, body: str = '{"error": "unavailable"}',
                content_type: str = "application/json") -> Iterator[_Server]:
    """Every request gets ``state.status`` / ``state.body``; yields the state."""
    state = _Server(status, body, content_type)

    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            length = int(self.headers.get("content-length") or 0)
            if length:
                self.rfile.read(length)
            state.requests.append((self.command, self.path))
            data = state.body.encode("utf-8")
            self.send_response(state.status)
            self.send_header("Content-Type", state.content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _answer

        def log_message(self, *_a) -> None:
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    state.url = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        yield state
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(2)


def _enospc(path) -> OSError:
    return OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(path))


class _FullFile:
    """A file opened for writing on a full disk: every write fails."""

    def __init__(self, fh, path):
        self._fh, self._path = fh, path

    def write(self, *_a, **_k):
        raise _enospc(self._path)

    writelines = write

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._fh.close()
        return False

    def __iter__(self):
        return iter(self._fh)

    def __getattr__(self, name):
        return getattr(self._fh, name)


@contextmanager
def disk_full(root) -> Iterator[None]:
    """Writes under ``root`` fail with ENOSPC inside the block."""
    root = os.path.realpath(str(root))
    real_open, real_os_open, real_os_write = builtins.open, os.open, os.write
    full_fds: set = set()

    def under(path) -> bool:
        if isinstance(path, int):
            return False
        try:
            p = os.path.realpath(os.fspath(path))
        except TypeError:
            return False
        return p == root or p.startswith(root + os.sep)

    def fake_open(file, mode="r", *a, **k):
        fh = real_open(file, mode, *a, **k)
        if under(file) and any(c in mode for c in "wax+"):
            return _FullFile(fh, file)
        return fh

    def fake_os_open(path, flags, *a, **k):
        fd = real_os_open(path, flags, *a, **k)
        if under(path) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
            full_fds.add(fd)
        return fd

    def fake_os_write(fd, data):
        if fd in full_fds:
            raise _enospc(f"fd {fd}")
        return real_os_write(fd, data)

    real_fdopen = os.fdopen

    def fake_fdopen(fd, *a, **k):
        fh = real_fdopen(fd, *a, **k)
        return _FullFile(fh, f"fd {fd}") if fd in full_fds else fh

    import pytest
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(builtins, "open", fake_open)
        mp.setattr(io, "open", fake_open)
        mp.setattr(os, "open", fake_os_open)
        mp.setattr(os, "write", fake_os_write)
        mp.setattr(os, "fdopen", fake_fdopen)
        yield


@contextmanager
def crash_at(obj, name: str, *, after: bool = False) -> Iterator[None]:
    """``obj.name(...)`` raises SimulatedCrash, before or ``after`` it runs."""
    import pytest
    real = getattr(obj, name)

    def dying(*a, **k):
        if after:
            real(*a, **k)
        raise SimulatedCrash(f"killed at {name}")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(obj, name, dying)
        yield


def truncated_copy(src, dst, *, keep: float = 0.5) -> Path:
    """``dst``: the first ``keep`` of ``src`` (an interrupted download)."""
    data = Path(src).read_bytes()
    Path(dst).write_bytes(data[:max(1, int(len(data) * keep))])
    return Path(dst)


def flip_byte(path, offset: int) -> None:
    """Change one byte in place (bit rot, a tampered file)."""
    p = Path(path)
    data = bytearray(p.read_bytes())
    data[offset] ^= 0xFF
    p.write_bytes(bytes(data))


def syncthing_conflict(path, *, stamp: str = "20261014-120000", device: str = "ABCDEFG") -> Path:
    """Where Syncthing puts the losing copy of ``path`` (a copy of it now)."""
    p = Path(path)
    dst = p.with_name(f"{p.stem}.sync-conflict-{stamp}-{device}{p.suffix}")
    shutil.copy2(p, dst)
    return dst
