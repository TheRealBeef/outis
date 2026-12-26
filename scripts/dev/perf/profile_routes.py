"""in-process sampling profile of key routes.

    python scripts/dev/perf/seed.py --data /tmp/outis-perf/data
    python scripts/dev/perf/profile_routes.py --data /tmp/outis-perf/data [--route "chat list"] [--top 25]

App writes to the data dir; use a copy. Sampler, not cProfile: sees threadpool.
"""
from __future__ import annotations

import argparse
import collections
import os
import threading
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


class Sampler:
    """Counts, per function, the samples it was on any thread's stack."""

    _SKIP = ("threading.py", "selectors.py", "queue.py", "concurrent/futures/thread.py")

    def __init__(self, interval: float):
        self.interval = interval
        self.inclusive = collections.Counter()
        self.self_time = collections.Counter()
        self.leaf_owner = collections.Counter()
        self.samples = 0
        self._stop = threading.Event()

    def _run(self):
        me = threading.get_ident()
        self._root = str(REPO_ROOT) + os.sep
        while not self._stop.is_set():
            busy = False
            for tid, frame in sys._current_frames().items():
                if tid == me:
                    continue
                top = frame
                code = top.f_code
                if code.co_filename.endswith(self._SKIP) and code.co_name in ("wait", "select", "get", "_worker"):
                    continue
                busy = True
                seen = set()
                self.self_time[(code.co_filename, code.co_name, top.f_lineno)] += 1
                app = frame
                while app is not None and not app.f_code.co_filename.startswith(self._root):
                    app = app.f_back
                if app is not None and app is not frame:
                    self.leaf_owner[(code.co_name, app.f_code.co_filename, app.f_code.co_name, app.f_lineno)] += 1
                while frame is not None:
                    key = (frame.f_code.co_filename, frame.f_code.co_name)
                    if key not in seen:
                        seen.add(key)
                        self.inclusive[key] += 1
                    frame = frame.f_back
            self.samples += busy
            time.sleep(self.interval)

    def __enter__(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()

    def report(self, top: int) -> str:
        root = str(REPO_ROOT) + os.sep

        def short(fn):
            return fn[len(root):] if fn.startswith(root) else "/".join(fn.split(os.sep)[-2:])
        lines = ["  inclusive (app code):"]
        app = [(k, n) for k, n in self.inclusive.most_common() if k[0].startswith(root)]
        for (fn, name), n in app[:top]:
            lines.append(f"    {n:6d}  {short(fn)}:{name}")
        lines.append("  self (top of stack):")
        for (fn, name, line), n in self.self_time.most_common(top):
            lines.append(f"    {n:6d}  {short(fn)}:{line} {name}")
        lines.append("  library time by the app line that called it:")
        for (leaf, fn, name, line), n in self.leaf_owner.most_common(top):
            lines.append(f"    {n:6d}  {leaf} <- {short(fn)}:{line} {name}")
        return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--route", action="append", help="route label(s) from measure.key_routes; default all")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--interval", type=float, default=0.001, help="sampling interval, seconds")
    ap.add_argument("--max-seconds", type=float, default=20.0,
                    help="report after this long even if the call has not returned")
    ap.add_argument("--no-warmup", action="store_true")
    ap.add_argument("--idle", type=float, default=0.0,
                    help="instead of routes: sample this many seconds of an idle server after login")
    args = ap.parse_args(argv)
    os.environ["OUTIS_DATA_DIR"] = str(Path(args.data).resolve())
    sys.path.insert(0, str(REPO_ROOT))
    from scripts.dev.perf import measure
    for k, v in measure.BOOT_ENV.items():
        os.environ.setdefault(k, v)
    os.environ.pop("DATABASE_URL", None)
    from fastapi.testclient import TestClient
    import app as app_module
    from scripts.dev.perf.seed import LONG_CHAT_ID

    with TestClient(app_module.app) as client:
        client.post("/api/auth/setup", json={"username": measure.USER, "password": measure.PASSWORD})
        client.post("/api/auth/login", json={"username": measure.USER, "password": measure.PASSWORD})
        if args.idle:
            time.sleep(5)
            with Sampler(0.005) as prof:
                time.sleep(args.idle)
            print(f"==== idle {args.idle:.0f} s, {prof.samples} busy samples (5 ms apart)")
            print(prof.report(args.top))
            return 0
        for label, path in measure.key_routes(LONG_CHAT_ID):
            if args.route and label not in args.route:
                continue
            if not args.no_warmup:
                client.get(path)
            box = {}
            with Sampler(args.interval) as prof:
                t0 = time.perf_counter()
                call = threading.Thread(target=lambda: box.update(r=client.get(path)), daemon=True)
                call.start()
                call.join(args.max_seconds)
                ms = (time.perf_counter() - t0) * 1000
            r = box.get("r")
            status = f"{r.status_code} {len(r.content)} B" if r is not None else "(still running)"
            print(f"==== {label} {path} -> {status} in {ms:.1f} ms, {prof.samples} samples")
            if r is None:
                print(prof.report(args.top))
                return 1
            print(prof.report(args.top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
