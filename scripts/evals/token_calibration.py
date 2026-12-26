#!/usr/bin/env python3
"""Token estimate vs provider tokens, per model.

Ratio < 1: TOKEN_ESTIMATE_CHAR_FACTOR runs high; > 1: low (window overflows).

    docker exec -u 1000:1000 outis python scripts/evals/token_calibration.py   # on the host
    python scripts/evals/token_calibration.py [--db path/to/app.db]      # a checkout
"""
import argparse
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.constants import APP_DB, TOKEN_ESTIMATE_CHAR_FACTOR  # noqa: E402
from src.agent.prompt.usage import calibration  # noqa: E402


def _app_db_path() -> str:
    """App SQLite file: DATABASE_URL (relative to app root) or APP_DB."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return APP_DB
    try:
        from sqlalchemy.engine import make_url
        parsed = make_url(url)
    except Exception:
        return APP_DB
    if parsed.get_backend_name() != "sqlite" or not parsed.database or parsed.database == ":memory:":
        raise SystemExit(f"DATABASE_URL is not a SQLite file ({parsed.get_backend_name()}): pass --db")
    path = str(parsed.database)
    if path.startswith("file:"):
        path = path[5:].split("?", 1)[0]
    if not os.path.isabs(path):
        from src.constants import get_app_root
        path = os.path.join(get_app_root(), path)
    return os.path.normpath(path)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Provider input tokens / local estimate, per model.",
                                     epilog="Uses real data, read only: the app database (--db, else the "
                                            "data dir's, OUTIS_DATA_DIR / DATABASE_URL).")
    parser.add_argument("--db", help="app.db to read (default: the app's database)")
    args = parser.parse_args(argv)
    db = args.db or _app_db_path()
    if not os.path.isfile(db):
        print(f"No database at {db} (set OUTIS_DATA_DIR / DATABASE_URL or pass --db).", file=sys.stderr)
        return 2
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = [r[0] for r in conn.execute("SELECT last_prompt FROM sessions WHERE last_prompt IS NOT NULL")]
    except sqlite3.OperationalError as exc:
        print(f"{db}: {exc} (not an Outis database, or one from before last_prompt).", file=sys.stderr)
        return 2
    finally:
        conn.close()
    result = calibration(rows)
    print(json.dumps({"factor": TOKEN_ESTIMATE_CHAR_FACTOR, "models": result}, indent=2))
    if not result:
        print("No provider-counted records yet (chats on providers that report input tokens).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
