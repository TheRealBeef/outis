"""Where agent wall time goes, from the agent time ledger (data/agent_time.db).

    python scripts/dev/perf/agent_time.py --db /tmp/agent_time.db [--hours 24] [--run ID] [--chat ID] [--json]
    python scripts/dev/perf/agent_time.py --copy-from /app/data/agent_time.db [--hours 72]

Reads a copy: ``--copy-from`` snapshots a live ledger with SQLite's backup API (WAL included)
into a temp file first; ``--db`` opens a file read only. Report: src/agent/time_report.py.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def snapshot(live: str, dest: str) -> str:
    """Consistent copy of a (possibly busy, WAL) ledger DB."""
    src = sqlite3.connect(f"file:{live}?mode=ro", uri=True, timeout=30)
    try:
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return dest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--db", help="ledger DB file (a copy; opened read only)")
    where.add_argument("--copy-from", help="live ledger DB; copied to a temp file first")
    ap.add_argument("--hours", type=float, default=None, help="window ending now (default 24)")
    ap.add_argument("--since", type=float, default=None, help="window start, epoch seconds")
    ap.add_argument("--until", type=float, default=None, help="window end, epoch seconds")
    ap.add_argument("--run", default=None, help="one run id")
    ap.add_argument("--chat", default=None, help="one chat id")
    ap.add_argument("--runs", type=int, default=5, help="runs printed one by one")
    ap.add_argument("--json", action="store_true", help="full report as JSON")
    args = ap.parse_args(argv)

    from src.agent.time_report import build_report, format_text

    tmp = None
    path = args.db
    if args.copy_from:
        if not os.path.exists(args.copy_from):
            print(f"no ledger at {args.copy_from}", file=sys.stderr)
            return 2
        fd, tmp = tempfile.mkstemp(prefix="agent_time_", suffix=".db")
        os.close(fd)
        path = snapshot(args.copy_from, tmp)
    if not path or not os.path.exists(path):
        print(f"no ledger at {path}", file=sys.stderr)
        return 2
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        try:
            rep = build_report(conn, hours=args.hours, since=args.since, until=args.until,
                               run_id=args.run, chat_id=args.chat, runs_limit=max(args.runs, 20))
        finally:
            conn.close()
    finally:
        if tmp:
            os.unlink(tmp)
    if args.json:
        print(json.dumps(rep, indent=2, default=str))
    else:
        print(format_text(rep, runs=args.runs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
