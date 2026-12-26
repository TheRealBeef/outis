"""Shared scaffolding for the `outis-*` CLIs.

Usage:

    from scripts.cli._lib.cli import quiet_logs, emit, fail, common_parser, run

    quiet_logs()
    try:
        from core.database import SessionLocal  # or whatever
        quiet_logs()
    except ModuleNotFoundError as e:
        fail(f"{e}\\nhint: run from repo root with venv active.", code=2)

    def cmd_list(args):
        ...

    def build_parser():
        p = common_parser("outis-foo", "Description.")
        sub = p.add_subparsers(dest="cmd", required=True)
        pl = sub.add_parser("list", parents=[p._common_parents[0]])
        pl.set_defaults(func=cmd_list)
        return p

    if __name__ == "__main__":
        sys.exit(run(build_parser()))
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.constants import APP_VERSION as VERSION  # noqa: E402


def quiet_logs() -> None:
    """Root logger to LOG_LEVEL (default WARNING).

    Call before and after app imports: some re-raise to INFO on import.
    """
    level_name = os.environ.get("LOG_LEVEL", "WARNING").upper()
    level = getattr(logging, level_name, logging.WARNING)
    root = logging.getLogger()
    root.setLevel(level)
    for handler in root.handlers:
        handler.setLevel(level)


def emit(obj, args) -> None:
    """JSON to stdout; pretty on `--pretty` or TTY."""
    pretty = getattr(args, "pretty", False) or sys.stdout.isatty()
    json.dump(
        obj, sys.stdout,
        indent=2 if pretty else None,
        default=str,
        ensure_ascii=False,
    )
    sys.stdout.write("\n")


def fail(msg: str, code: int = 1) -> "None":
    """Error to stderr, exit non-zero. Never returns."""
    sys.stderr.write(f"error: {msg}\n")
    sys.exit(code)


def common_parser(prog: str, description: str = "") -> argparse.ArgumentParser:
    """Top-level parser with `--pretty` / `--version`.

    Subcommands reuse `_common_parents` so flags work after the subcommand too.
    """
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--pretty", action="store_true",
                        help="Pretty-print JSON output")

    p = argparse.ArgumentParser(prog=prog, description=description, parents=[common])
    p.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    p._common_parents = [common]
    return p


def help_only(argv=None) -> bool:
    """True for help / version only, so no app import touches app.db."""
    raw = sys.argv[1:] if argv is None else list(argv)
    return any(a in ("-h", "--help", "--version", "-V") for a in raw)


REAL_DATA_NOTE = ("Works on this install's real data: the data dir is OUTIS_DATA_DIR "
                  "(default ./data in the checkout); point OUTIS_DATA_DIR at a copy to try it safely.")


def run(parser: argparse.ArgumentParser, argv=None, *, real_data: bool = True) -> int:
    """Dispatch to `args.func(args)`; exit code (130 interrupt, 1 error).

    `--version` handled before argparse's required-subcommand check. ``real_data`` adds REAL_DATA_NOTE to
    --help; isolated CLIs pass False.
    """
    if real_data and not parser.epilog:
        parser.epilog = REAL_DATA_NOTE
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    if any(a in ("--version", "-V") for a in raw_argv):
        sys.stdout.write(f"{parser.prog} {VERSION}\n")
        return 0

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except KeyboardInterrupt:
        sys.stderr.write("interrupted\n")
        return 130
    except SystemExit:
        raise
    except Exception as e:
        fail(str(e))
    return 0
