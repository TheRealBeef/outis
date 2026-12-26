"""Overnight GPU queue. Heavy batch jobs that run only while Outis is idle (and, when set, inside the overnight
window), one at a time, pausing at a safe checkpoint when the user comes back.

Public API for other features (call lazily, inside functions):

    from src.overnight import enqueue
    job = enqueue(kind, payload, owner, priority=5, created_by="system", title="")

``kind`` one of ``src.constants.OVERNIGHT_JOB_KINDS`` (``transcribe`` takes ``{"files": [workspace paths]}`` or
``{"folder": path}``); returns the job dict (``id``, ``state`` ...); raises ``ValueError`` for a bad kind / payload
/ full queue. ``owner`` = the user name (None = single-user). ``created_by`` one of
``OVERNIGHT_CREATORS``. An identical open job (same kind, owner and payload) is returned instead of a second one.
"""
from src.overnight.store import enqueue  # noqa: F401
