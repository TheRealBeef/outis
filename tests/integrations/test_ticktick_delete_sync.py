"""TickTick delete sync both ways (Trash, safety, conflicts, no resurrection)."""

import pytest

from tests._infra.fake_ticktick import INBOX_ID, FakeTickTick
from tests.integrations._ticktick_pull_helpers import _pull, db, no_backoff, state_store  # noqa: F401


@pytest.fixture
def synced(db, state_store):
    fake = FakeTickTick()
    fake.add_project("p1", "Work")
    fake.add_project("p2", "Home")
    fake.add_task("t1", "p1", "Report")
    fake.add_task("t2", "p2", "Water plants")
    fake.add_task("i1", INBOX_ID, "Buy milk")
    _pull(fake)
    return fake, db


def _live(db, title):
    with db.SessionLocal() as s:
        return s.query(db.TaskItem).filter_by(owner="alice", title=title, deleted_at=None).all()


# ── TickTick -> Outis ─────────────────────────────────────────────────────


def test_whole_fetch_failure_or_offline_deletes_nothing(synced):
    fake, db = synced
    fake.trash_task("t1")
    fake.fail["/project"] = 500
    assert _pull(fake)["ok"] is False
    assert _live(db, "Report")


# ── Outis -> TickTick ─────────────────────────────────────────────────────


# ── conflicts ─────────────────────────────────────────────────────────────
