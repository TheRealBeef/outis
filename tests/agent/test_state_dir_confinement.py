"""Agent file tools cannot reach app state files."""

import os

import pytest

from src.constants import DATA_DIR
from src.tools.execution import _resolve_tool_path


# ── The default roots ─────────────────────────────────────────────────────


def test_blocks_app_state_reached_by_relative_path(monkeypatch):
    monkeypatch.chdir(os.path.dirname(DATA_DIR))
    with pytest.raises(ValueError, match="application state"):
        _resolve_tool_path(os.path.join(os.path.basename(DATA_DIR), "sessions.json"))


def test_blocks_app_state_reached_through_a_symlink(tmp_path):
    link = tmp_path / "shortcut"
    try:
        link.symlink_to(DATA_DIR)
    except OSError:
        pytest.skip("cannot create symlink")
    with pytest.raises(ValueError, match="application state"):
        _resolve_tool_path(str(link / "sessions.json"))


# ── An active workspace ───────────────────────────────────────────────────


# ── An opt-in extra root ──────────────────────────────────────────────────


# ── What the agent keeps ──────────────────────────────────────────────────


# ── Misconfigured carve-outs and recursive traversal ──────────────────────
