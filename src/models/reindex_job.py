"""Shared re-index job after embeddings role change. One at a time."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

STEPS = (
    ("memories", "Memories"),
    ("wiki", "Wiki sections"),
    ("tools", "Tool index"),
)

_lock = threading.Lock()
_job: Optional[Dict[str, Any]] = None
_status_key: Optional[str] = None
_thread: Optional[threading.Thread] = None
_memory_manager: Any = None
_memory_vector: Any = None


class Skip(Exception):
    """Step has nothing to do (store off/missing)."""


class Partial(Exception):
    """Step hit deadline with work left; ``count`` done."""

    def __init__(self, count: int, note: str):
        super().__init__(note)
        self.count = count


def configure(*, memory_manager: Any = None, memory_vector: Any = None) -> None:
    global _memory_manager, _memory_vector
    _memory_manager = memory_manager
    _memory_vector = memory_vector


# ── steps ─────────────────────────────────────────────────────────────────

def _memories() -> int:
    from src.models.vector_switches import memory_vectors_enabled
    store, manager = _memory_vector, _memory_manager
    if store is None or manager is None or not memory_vectors_enabled():
        raise Skip("memory vectors are off")
    if not store.healthy:
        raise RuntimeError("the memory vector store is not available")
    # strict read: unreadable store errors, never wipes vectors
    from src.memory.store import MEMORY_STORE_LOCK
    with MEMORY_STORE_LOCK:
        memories = manager.load_all_for_update() or []
        store.rebuild(memories)
        if not store.in_sync(memories):
            raise RuntimeError("the memory index does not match the saved memories after the rebuild")
    return len(memories)


def _wiki() -> int:
    from src.vault import search as vault_search, store as vault_store
    from src.constants import REINDEX_WIKI_MAX_SECONDS, VAULT_EMBED_BATCH
    if not vault_store.enabled() or not vault_search.vectors_on():
        raise Skip("wiki vectors are off")
    vault_search._EMBEDDER = None
    vault_search._EMBEDDER_FAILED_AT = 0.0
    done = 0
    deadline = time.monotonic() + REINDEX_WIKI_MAX_SECONDS
    more = True
    while time.monotonic() < deadline:
        errors: List[str] = []
        n = vault_search.embed_tick(VAULT_EMBED_BATCH, errors=errors)
        if errors:
            raise RuntimeError(f"{done + n} sections re-embedded, then failed: " + "; ".join(errors))
        if not n:
            more = False
            break
        done += n
        _progress("wiki", done)
    if more:
        raise Partial(done, f"partial after {REINDEX_WIKI_MAX_SECONDS}s; Re-index again, or searches embed the rest")
    return done


def _tools() -> int:
    from src.tools.index import get_tool_index, reset_tool_index
    from src.models.vector_switches import tool_vectors_enabled
    reset_tool_index()
    if not tool_vectors_enabled():
        raise Skip("semantic tool search is off")
    if get_tool_index() is None:
        raise RuntimeError("the tool index did not build")
    from src.tools.index import BUILTIN_TOOL_DESCRIPTIONS
    return len(BUILTIN_TOOL_DESCRIPTIONS)


_RUNNERS: Dict[str, Callable[[], int]] = {
    "memories": _memories, "wiki": _wiki, "tools": _tools,
}


# ── job ───────────────────────────────────────────────────────────────────

def _snapshot() -> Optional[Dict[str, Any]]:
    if _job is None:
        return None
    return {**_job, "steps": [dict(s) for s in _job["steps"]]}


def status() -> Dict[str, Any]:
    """{"job": {...} | None, "running": bool}."""
    with _lock:
        snap = _snapshot()
    return {"job": snap, "running": bool(snap and snap["state"] == "running")}


def _progress(step_id: str, count: int) -> None:
    label = ""
    with _lock:
        if _job is None:
            return
        for s in _job["steps"]:
            if s["id"] == step_id:
                s["count"] = count
                label = s["label"]
    if _status_key and label:
        _status("progress", f"{label} {count}")


def _set_step(step_id: str, **fields: Any) -> None:
    label = ""
    with _lock:
        if _job is None:
            return
        for s in _job["steps"]:
            if s["id"] == step_id:
                s.update(fields)
                label = s["label"]
    if fields.get("state") == "running" and _status_key:
        _status("step", label)


def _status(what: str, text: str = "", state: str = "done") -> None:
    """Running-list record of the job; never raises."""
    try:
        from src.app import status as status_records
        if what in ("step", "progress"):
            status_records.job_step(_status_key, text, count=what == "step")
        else:
            status_records.job_end(_status_key, state, text)
    except Exception:
        logger.debug("re-index status record not updated", exc_info=True)


def _run(step_ids: List[str]) -> None:
    errors = 0
    failed: List[str] = []
    for step_id in step_ids:
        _set_step(step_id, state="running", started_at=time.time())
        try:
            count = _RUNNERS[step_id]()
            _set_step(step_id, state="done", count=count, finished_at=time.time())
        except Skip as why:
            _set_step(step_id, state="skipped", note=str(why), finished_at=time.time())
        except Partial as part:
            _set_step(step_id, state="partial", count=part.count, note=str(part), finished_at=time.time())
        except Exception as exc:
            errors += 1
            logger.warning("Re-index step %s failed: %s", step_id, exc)
            _set_step(step_id, state="error", note=str(exc)[:300], finished_at=time.time())
    with _lock:
        if _job is not None:
            _job["state"] = "error" if errors else "done"
            _job["finished_at"] = time.time()
            failed = [s["label"] for s in _job["steps"] if s["state"] == "error"]
    if _status_key:
        _status("end", f"Failed: {', '.join(failed)}" if errors else "", "failed" if errors else "done")
    logger.info("Re-index job finished (%s)", "with errors" if errors else "ok")


def start(*, reason: str = "", steps: Optional[List[str]] = None, owner: Any = None,
          wait: bool = False) -> Dict[str, Any]:
    """Start job or return running one. ``steps`` subset of STEPS; ``owner`` sees it in Running;
    ``wait`` runs inline (tests, CLI)."""
    global _job, _thread, _status_key
    wanted = [s for s, _label in STEPS if steps is None or s in steps]
    if not wanted:
        raise ValueError(f"steps must be among {', '.join(s for s, _ in STEPS)}")
    labels = dict(STEPS)
    with _lock:
        if _job is not None and _job["state"] == "running":
            return {"started": False, **{"job": _snapshot(), "running": True}}
        _job = {
            "state": "running", "reason": str(reason or "")[:80],
            "started_at": time.time(), "finished_at": None,
            "steps": [{"id": s, "label": labels[s], "state": "waiting", "count": 0, "note": ""}
                      for s in wanted],
        }
    try:
        from src.app import status as status_records
        from src.constants import REINDEX_STATUS_LABEL
        _status_key = status_records.job_start("embed_reindex", int(_job["started_at"] * 1000), owner,
                                       title="Embeddings re-index", base=REINDEX_STATUS_LABEL,
                                       href="#open=settings&page=roles")
    except Exception:
        _status_key = None
        logger.debug("re-index status record not started", exc_info=True)
    if wait:
        _run(wanted)
    else:
        _thread = threading.Thread(target=_run, args=(wanted,), name="reindex-job", daemon=True)
        _thread.start()
    out = status()
    return {"started": True, **out}
