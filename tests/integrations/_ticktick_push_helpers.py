"""Helpers of test_ticktick_push.py shared with other tests."""


def _row(database, title):
    with database.SessionLocal() as s:
        return s.query(database.TaskItem).filter_by(owner="alice", title=title).one()


def _edit(database, fn):
    with database.SessionLocal() as s:
        result = fn(s)
        s.commit()
        return result


def _list_id(database, name):
    with database.SessionLocal() as s:
        return s.query(database.TaskList).filter_by(owner="alice", name=name).one().id
