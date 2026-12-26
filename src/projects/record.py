"""One thing that happened on a project: its Log line and, for kind ``Progress``, the card's progress mark.
Used by ``manage_project`` (log, update_card), the app's Mark progress, chat recaps and the harvest of
ordinary chats.

- ``note(...) -> {line, path, mark, undo}``: ``undo`` = the ``project_note`` step both Undo runners know
  (src/data/bulk_tidy.py, src/data/housekeeping_runs.py).
- ``undo_note``: that line and that mark go, nothing else.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from src import constants as C
from src.projects import log_book, marks, spot, store as projects


def is_progress(kind: Any) -> bool:
    return str(kind or "").strip().casefold() == C.PROJECT_LOG_PROGRESS.casefold()


def note(owner: Optional[str], pid: str, text: Any, *, kind: Any = None, by: str = "agent", on: Any = None,
         session_id: Optional[str] = None, trust: Optional[str] = None, mark: bool = True, whole: bool = False) -> Dict[str, Any]:
    """An agent's line is written at its chat's trust level unless the caller set an actor. ``on`` = an earlier day; ``mark`` False: a
    Progress line from outside text, not counted; ``whole``: a long text is not cut. Progress alone may have no text (then no line). The same
    Progress twice a day: one line (``known``)."""
    projects.active_row_for_write(owner, pid)
    day = marks.past_day(on).isoformat()
    done = marks.progress(text, day, by=by, session_id=session_id) if is_progress(kind) and mark else None
    if done is None and not str(text or "").strip():
        raise projects.ProjectError("Write the entry.")
    out: Dict[str, Any] = {"line": "", "path": "", "mark": done}
    line, add = "", done
    with projects._LOCK, spot._LOG_LOCK:
        if str(text or "").strip() and (done is None or spot._on()):
            known = log_book.progress_entry(owner, pid, day, done["note"]) if done else ""
            if known:
                out.update(line=known, path=spot.log_path(owner, pid), known=True)
                have = log_book.mark_of(owner, pid, known)
                out["mark"], add = have or done, None if have else done
            else:
                with log_book.actor(by, session_id):
                    out.update(spot.append_log(owner, pid, text, author="user" if by == "user" else "", kind=kind, when=day,
                                               trust=trust, chat=session_id, whole=whole))
                line = out["line"]
        if add:
            projects.update(owner, pid, marks={"progress": add})
    out["undo"] = {"project_id": pid, "line": line, "mark": add}
    return out


def undo_note(owner: Optional[str], *, project_id: str, line: str = "", mark: Optional[Dict[str, Any]] = None) -> None:
    if line and not spot.remove_line(owner, project_id, line):
        raise projects.ProjectError("changed since", 409)
    if mark:
        projects.update(owner, project_id, marks={"progress": {"drop": mark}})
