"""TickTick delete sync both ways (Trash, safety, conflicts, no resurrection)."""
import json

import pytest

from src.tasks import write as w
from tests._infra.fake_ticktick import INBOX_ID, FakeTickTick
from tests.integrations._ticktick_pull_helpers import _pull, db, no_backoff, state_store  # noqa: F401
from tests.integrations._ticktick_push_helpers import _edit, _row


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


@pytest.mark.parametrize("failure", ["list_500", "list_403", "get_500", "get_404_with_failed_list",
                                     "get_empty_with_failed_list"])
def test_unsure_fetches_never_delete(synced, failure):
    fake, db = synced
    if failure.endswith("_with_failed_list"):
        fake.trash_get = False
        fake.empty_get = failure == "get_empty_with_failed_list"
        fake.tasks.pop("t1")
        fake.fail["/project/p2/data"] = 500
    else:
        fake.trash_task("t1")
        if failure == "list_500":
            fake.fail["/project/p1/data"] = 500
        elif failure == "list_403":
            fake.fail["/project/p1/data"] = 403  # list the account can't read now
        else:
            fake.fail["/project/p1/task/t1"] = 500
    result = _pull(fake)
    assert result["ok"] and result["tasks_removed"] == 0
    assert _live(db, "Report")


def test_whole_fetch_failure_or_offline_deletes_nothing(synced):
    fake, db = synced
    fake.trash_task("t1")
    fake.fail["/project"] = 500
    assert _pull(fake)["ok"] is False
    assert _live(db, "Report")


# ── Outis -> TickTick ─────────────────────────────────────────────────────


# ── conflicts ─────────────────────────────────────────────────────────────

def test_ticktick_change_after_a_local_delete_wins_and_is_flagged(synced):
    fake, db = synced
    _edit(db, lambda s: w.delete_item(s, "alice", _row(db, "Report").id))
    fake.touch("t1", title="Report (edited there)")
    _pull(fake)
    assert "t1" in fake.tasks
    row = _row(db, "Report (edited there)")
    assert row.deleted_at is None and row.sync_pending is None
    assert json.loads(row.conflict)["deleted"] == "local"
