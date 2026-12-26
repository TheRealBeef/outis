"""Reviewer raw call, log redaction, stale-write guard, SQLite health."""
import asyncio
import json
import logging
import os
import uuid

import pytest

from src.workspace import file_write_guard
from core import log_safety
from src.tools.impl import TOOL_HANDLERS
from src.tools.execution import _active_workspace


# ── reviewer sees exact raw call ──────────────────────────────────────────


# ── secrets redacted in log lines ─────────────────────────────────────────

class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


@pytest.fixture
def capture_logger(monkeypatch):
    monkeypatch.delenv("OUTIS_LOG_REDACT", raising=False)
    name = f"test.redact.{uuid.uuid4().hex}"
    log = logging.getLogger(name)
    log.propagate = False
    log.setLevel(logging.DEBUG)
    handler = _ListHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    log.addHandler(handler)
    yield name, log, handler
    log.removeHandler(handler)
    _unwrap_shared_handlers(log)


def _unwrap_shared_handlers(log):
    """conftest attaches pytest's capture handlers to non-propagating loggers;
    install() wraps them too, and they outlive the test: put them back."""
    for other in list(log.handlers) + list(logging.getLogger().handlers):
        if isinstance(other.formatter, log_safety.RedactingFormatter):
            other.setFormatter(other.formatter.inner)


def test_log_lines_lose_tokens_keys_and_passwords(capture_logger):
    name, log, handler = capture_logger
    assert log_safety.install((name,)) >= 1
    assert isinstance(handler.formatter, log_safety.RedactingFormatter)
    assert log_safety.install((name,)) == 0
    log.warning("calling %s with Authorization: Bearer abcdef123456789", "https://u:pw@host/x?api_key=SECRET1")
    log.info("password=hunter2 token: tok_live_99 sk-abcdefghijklmnopqrstuv")
    try:
        raise ValueError("ghp_abcdefghijklmnop0123")
    except ValueError:
        log.exception("failed")
    text = "\n".join(handler.lines)
    for secret in ("abcdef123456789", "pw@", "SECRET1", "hunter2", "tok_live_99",
                   "abcdefghijklmnopqrstuv", "ghp_abcdefghijklmnop0123"):
        assert secret not in text, secret
    assert handler.lines[0].startswith("WARNING calling https://")


# ── stale-write guard ─────────────────────────────────────────────────────

@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setattr(file_write_guard, "guard_enabled", lambda: True)
    root = tmp_path / "ws"
    root.mkdir()
    token = _active_workspace.set(str(root))
    ctx = {"session_id": f"s-{uuid.uuid4().hex}", "owner": "alice"}
    yield root, ctx
    file_write_guard.forget_session(ctx)
    _active_workspace.reset(token)


def _call(tool, args, ctx):
    return asyncio.run(TOOL_HANDLERS[tool](json.dumps(args), ctx))


def test_a_file_changed_since_it_was_read_is_refused_for_every_writer(ws):
    root, ctx = ws
    target = root / "a.py"
    target.write_text("x = 1\n")
    _call("read_file", {"path": str(target)}, ctx)
    target.write_text("x = 1\ny = 2\n")
    os.utime(target, ns=(1, 1))
    edit = _call("edit_file", {"path": str(target), "old_string": "x = 1", "new_string": "x = 3"}, ctx)
    assert edit["exit_code"] == 1 and "changed since" in edit["error"]
    patch = "*** Begin Patch\n*** Update File: a.py\n@@\n-x = 1\n+x = 4\n*** End Patch"
    assert "changed since" in _call("apply_patch", {"patch_text": patch}, ctx)["error"]
    assert "changed since" in _call("write_file", {"path": str(target), "content": "z"}, ctx)["error"]
    assert target.read_text() == "x = 1\ny = 2\n"
    _call("read_file", {"path": str(target)}, ctx)
    assert _call("edit_file", {"path": str(target), "old_string": "x = 1", "new_string": "x = 3"},
                 ctx)["exit_code"] == 0
    assert _call("edit_file", {"path": str(target), "old_string": "x = 3", "new_string": "x = 5"},
                 ctx)["exit_code"] == 0


# ── SQLite health check ───────────────────────────────────────────────────
