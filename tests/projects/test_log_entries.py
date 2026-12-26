"""A Log entry with indented rows is moved and put back whole (src/projects/log_book.py, spot.py)."""
import pytest

from src.projects import log_book, spot, store as projects
from tests.projects._projects_helpers import db, settings  # noqa: F401

ENTRY = "- 2026-01-05: Decision: pick oak\n  because it is stable\n\n  - sub detail"


@pytest.mark.usefixtures("db")
def test_a_multi_line_entry_moves_and_comes_back_whole():
    a, b = (projects.create("alice", n)["id"] for n in ("A", "B"))
    entries = lambda pid: spot.log_entries("alice", spot.spot_path("alice", pid))  # noqa: E731
    spot.append_lines("alice", a, ["- 2026-01-02: before", ENTRY, "- 2026-01-09: after"])
    spot.append_lines("alice", b, ["- 2026-01-07: theirs"])

    undo = log_book.change("alice", a, ENTRY, to=b)["undo"]
    assert entries(a) == ["- 2026-01-02: before", "- 2026-01-09: after"]
    assert entries(b) == [ENTRY, "- 2026-01-07: theirs"]

    for _ in range(2):
        log_book.undo_change("alice", **undo)
        assert entries(a) == ["- 2026-01-02: before", ENTRY, "- 2026-01-09: after"]
        assert entries(b) == ["- 2026-01-07: theirs"]
