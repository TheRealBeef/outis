#!/usr/bin/env python3
"""Host-side control server for the Android end-to-end tests.

The tests reach it through `adb reverse` and use it for steps only the host can
do, such as cutting the test server off from the device to show the
"Can't reach" banner.

  GET  /health
  POST /reverse/off    adb reverse --remove tcp:<server port>, then freeze the test server
                       (SIGSTOP, with --server-pid): removing the reverse stops new connections
                       only, and the app's pooled keep-alive connection still reached the
                       server, so the health probe passed. A frozen server times out instead,
                       as a server behind a dead tailnet route does.
  POST /reverse/on     resume the server (SIGCONT), then adb reverse tcp:<server port> tcp:<server port>

  python control.py --port 7079 --server-port 7077 --adb /path/to/adb [--serial S] [--server-pid P]
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ARGS = None


def adb(*args: str) -> tuple[int, str]:
    cmd = [ARGS.adb] + (["-s", ARGS.serial] if ARGS.serial else []) + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return p.returncode, (p.stdout + p.stderr).strip()


def signal_server(sig: int) -> None:
    if ARGS.server_pid:
        try:
            os.kill(ARGS.server_pid, sig)
        except OSError as e:
            print(json.dumps({"t": time.time(), "event": "signal failed", "sig": int(sig), "error": str(e)}), flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, obj) -> None:
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"ok": True}) if self.path.startswith("/health") else self._send(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        port = str(ARGS.server_port)
        if self.path.startswith("/reverse/off"):
            rc, out = adb("reverse", "--remove", f"tcp:{port}")
            if rc == 0:
                signal_server(signal.SIGSTOP)
        elif self.path.startswith("/reverse/on"):
            signal_server(signal.SIGCONT)
            rc, out = adb("reverse", f"tcp:{port}", f"tcp:{port}")
        else:
            self._send(404, {"error": "not found"})
            return
        print(json.dumps({"t": time.time(), "path": self.path, "rc": rc, "out": out}), flush=True)
        self._send(200 if rc == 0 else 500, {"ok": rc == 0, "out": out})


def main() -> None:
    global ARGS
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7079)
    ap.add_argument("--server-port", type=int, required=True)
    ap.add_argument("--adb", default="adb")
    ap.add_argument("--serial", default="")
    ap.add_argument("--server-pid", type=int, default=0)
    ARGS = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), Handler)
    print(json.dumps({"event": "listening", "port": ARGS.port}), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
