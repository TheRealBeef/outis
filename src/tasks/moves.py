"""Task moves between lists / sections -> ``task_moves`` rows (``todo_moved`` events, src/tasks/events.py).

One session ``before_flush`` listener sees every write path (Tasks window, agent, board drops, bulk edits,
TickTick pulls). New rows, Trash / restore and section deletes are not moves.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

_INSTALLED = [False]
QUIET = "_outis_quiet_move"


def quiet(row) -> None:
    """Mark ``row``'s pending list / section change as upkeep."""
    try:
        setattr(row, QUIET, True)
    except Exception:  # noqa: BLE001
        pass


def _old_new(state, attr: str):
    hist = state.attrs[attr].history
    if not hist.added or not hist.deleted:
        return None
    old, new = hist.deleted[0], hist.added[0]
    return None if old == new else (old, new)


def _before_flush(session, _ctx, _instances) -> None:
    try:
        from sqlalchemy import inspect as sa_inspect
        from core.database import TaskItem, TaskMove
    except Exception:  # pragma: no cover
        return
    try:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        for obj in list(session.dirty):
            if not isinstance(obj, TaskItem):
                continue
            if getattr(obj, QUIET, False):
                setattr(obj, QUIET, False)
                continue
            state = sa_inspect(obj)
            if state.attrs.deleted_at.history.has_changes() or obj.deleted_at is not None or obj.draft_at is not None:
                continue
            lst = _old_new(state, "list_id")
            col = _old_new(state, "column_id")
            if lst is None and col is None:
                continue
            cur_col = obj.column_id
            session.add(TaskMove(
                owner=obj.owner or "", item_id=obj.id,
                from_list=lst[0] if lst else obj.list_id, to_list=lst[1] if lst else obj.list_id,
                from_column=col[0] if col else cur_col,
                to_column=col[1] if col else cur_col, at=now))
            try:
                from src.tasks.events import note_origin
                with session.no_autoflush:
                    note_origin(session, obj, "todo_moved")
            except Exception:  # noqa: BLE001
                logger.debug("todo_moved origin not recorded", exc_info=True)
    except Exception:  # noqa: BLE001  # a move log never blocks a write
        logger.debug("task move not recorded", exc_info=True)


def install() -> None:
    """Listen on every SQLAlchemy session (idempotent)."""
    if _INSTALLED[0]:
        return
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    event.listen(Session, "before_flush", _before_flush)
    _INSTALLED[0] = True


def prune(db, now: datetime | None = None) -> int:
    """Drop move rows older than ``TASK_MOVES_KEEP_HOURS``. Caller commits."""
    from datetime import timedelta
    from core.database import TaskMove
    from src.constants import TASK_MOVES_KEEP_HOURS
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    return (db.query(TaskMove).filter(TaskMove.at < now - timedelta(hours=TASK_MOVES_KEEP_HOURS))
            .delete(synchronize_session=False))
