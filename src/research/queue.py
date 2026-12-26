"""Research "Run queued one by one" on the server: one status record (kind research_queue, steps "n/N"), each
item launched after the one before ends; keeps going with no browser open. In memory only (a restart drops
the waiting items). Failed launches go in the record's end detail."""
from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from typing import Any, Awaitable, Callable, Dict, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_QUEUES: Dict[str, Dict[str, Any]] = {}


def _ping(owner: Any, qid: str) -> None:
    try:
        from src.app import live_events
        live_events.publish(owner or "", "research", [qid], "queue")
    except Exception:
        logger.debug("research queue ping not sent", exc_info=True)


def _clean_settings(raw: Any) -> Dict[str, Any]:
    return {str(k)[:60]: v for k, v in (raw or {}).items()
            if isinstance(v, (str, int, float, bool)) or v is None} if isinstance(raw, dict) else {}


def start(owner: Any, items: List[Dict[str, Any]], launch: Callable[[Dict[str, Any]], Awaitable[str]],
          is_live: Callable[[str], bool]) -> Dict[str, Any]:
    """Queue ``items`` ({query, settings, body}); ``launch(body)`` starts one and returns its run id,
    ``is_live(run_id)`` says whether it still runs. Returns the queue view."""
    from src.app import status
    qid = uuid.uuid4().hex[:12]
    q = {"id": qid, "owner": owner,
         "items": [{"query": str(it.get("query") or "")[:2000], "settings": _clean_settings(it.get("settings")),
                    "body": dict(it.get("body") or {}), "state": "waiting", "run_id": None, "error": ""}
                   for it in items]}
    n = len(q["items"])
    q["key"] = status.job_start("research_queue", qid, owner, title=f"Research queue ({n})",
                                base=C.RESEARCH_QUEUE_STATUS_LABEL, href="#open=research")
    with _LOCK:
        _QUEUES[qid] = q
    from core.off_loop import spawn
    spawn(_run(q, launch, is_live))
    return view(q)


async def _run(q: Dict[str, Any], launch, is_live) -> None:
    from src.app import status
    items, n = q["items"], len(q["items"])
    try:
        for i, it in enumerate(items, 1):
            if it["state"] != "waiting":
                continue
            it["state"] = "starting"
            status.job_step(q["key"], f"{i}/{n} · {it['query'][:80]}", count=False, force=True)
            try:
                it["run_id"] = await launch(it["body"])
                it["state"] = "started"
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                it["state"] = "failed"
                it["error"] = str(getattr(exc, "detail", None) or exc)[:200] or "could not start"
                logger.info("Queued research did not start: %s", it["error"])
            _ping(q["owner"], q["id"])
            while it["state"] == "started" and it["run_id"] and is_live(it["run_id"]):
                await asyncio.sleep(C.RESEARCH_QUEUE_WAIT_SECONDS)
        started = sum(1 for it in items if it["state"] == "started")
        failed = [it for it in items if it["state"] == "failed"]
        bits = [f"{started} of {n} started"]
        if failed:
            bits.append("not started: " + "; ".join(f"“{it['query'][:50]}” ({it['error']})" for it in failed))
        status.job_end(q["key"], "failed" if failed and not started else "done", " · ".join(bits))
    except asyncio.CancelledError:
        status.job_end(q["key"], "stopped")
        raise
    except Exception as exc:
        logger.warning("Research queue failed", exc_info=True)
        status.job_end(q["key"], "failed", str(exc)[:200])
    finally:
        with _LOCK:
            _QUEUES.pop(q["id"], None)
        _ping(q["owner"], q["id"])


def view(q: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": q["id"], "items": [{"index": i, "query": it["query"], "state": it["state"], "run_id": it["run_id"],
                                      "error": it["error"]} for i, it in enumerate(q["items"])]}


def waiting(owner: Any) -> List[Dict[str, Any]]:
    """The owner's items not started yet, queue order."""
    with _LOCK:
        qs = [q for q in _QUEUES.values() if q["owner"] == owner]
    return [{"id": f"rq-{q['id']}-{i}", "queue_id": q["id"], "index": i, "query": it["query"],
             "settings": it["settings"]}
            for q in qs for i, it in enumerate(q["items"]) if it["state"] == "waiting"]


def drop(owner: Any, qid: str, index: int) -> bool:
    """Take one waiting item out (started on its own, edited or removed)."""
    with _LOCK:
        q = _QUEUES.get(qid)
        if q is None or q["owner"] != owner or not 0 <= index < len(q["items"]):
            return False
        it = q["items"][index]
        if it["state"] != "waiting":
            return False
        it["state"] = "dropped"
    _ping(owner, qid)
    return True


def get(qid: str) -> Optional[Dict[str, Any]]:
    with _LOCK:
        q = _QUEUES.get(qid)
    return view(q) if q else None
