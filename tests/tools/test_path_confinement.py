"""read_file / write_file path confinement."""

import os

import pytest
from tests.helpers.runtime_evidence import server_authorized_executor


@pytest.fixture(autouse=True)
def standalone_dispatch_authority(monkeypatch):
    from src.tools import execution as tool_execution
    monkeypatch.setattr(tool_execution, "execute_tool_block",
                        server_authorized_executor(tool_execution.execute_tool_block))


# ── Unit tests on _resolve_tool_path ──────────────────────────────────────


def test_blocks_symlink_into_ssh(tmp_path):
    """Symlink into ~/.ssh caught after realpath."""
    from src.tools.execution import _resolve_tool_path
    ssh_dir = os.path.join(os.path.expanduser("~"), ".ssh")
    os.makedirs(ssh_dir, exist_ok=True)
    link = tmp_path / "ssh_link"
    try:
        link.symlink_to(ssh_dir)
    except OSError:
        pytest.skip("cannot create symlink")
    with pytest.raises(ValueError, match="sensitive directory"):
        _resolve_tool_path(str(link))


def test_blocks_traversal_outside_roots():
    """~/../../etc/passwd lands outside roots."""
    from src.tools.execution import _resolve_tool_path
    with pytest.raises(ValueError):
        _resolve_tool_path("~/../../etc/passwd")


def test_blocks_env_file():
    from src.tools.execution import _resolve_tool_path
    with pytest.raises(ValueError, match="sensitive directory"):
        _resolve_tool_path("~/.env")


# ── Integration: dispatch-level tests ─────────────────────────────────────
