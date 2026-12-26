"""Overnight queue morning card. Once per morning (``overnight_morning_time`` in the user's zone) one info
entry (notification source ``overnight``, never Needs you) per owner: what finished since the last card
(done, failed, cancelled), and what is still queued (carried over to the next window). Nothing happened and
nothing waits = no card. The day is marked before sending, so a restart never sends it twice.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from src import constants as C
from src.overnight import store

logger = logging.getLogger(__name__)

QUEUE_LINK = "#open=automations&tab=queue"


def _morning_time():
    from src.overnight.worker import _clock, _setting
    return _clock(_setting("overnight_morning_time", "07:00"))


def _parse(iso: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def compose(jobs: List[Dict[str, Any]], since: datetime) -> Optional[Dict[str, Any]]:
    """{"title", "body", "counts"} for one owner's jobs; None when there is nothing to say."""
    finished = [j for j in jobs if j.get("state") in ("done", "failed", "cancelled")
                and (_parse(j.get("finished_at")) or since) > since]
    waiting = sorted((j for j in jobs if j.get("state") in C.OVERNIGHT_OPEN_STATES),
                     key=lambda j: j.get("position", 0))
    if not finished and not waiting:
        return None
    done = [j for j in finished if j["state"] == "done"]
    failed = [j for j in finished if j["state"] == "failed"]
    cancelled = [j for j in finished if j["state"] == "cancelled"]
    parts = [f"{len(done)} done"]
    if failed:
        parts.append(f"{len(failed)} failed")
    if waiting:
        parts.append(f"{len(waiting)} carried over")
    lines: List[str] = []
    for j in done:
        note = (j.get("progress") or {}).get("note") or ""
        lines.append(f"Done: {j.get('title')}" + (f": {note}" if note else ""))
    for j in failed:
        lines.append(f"Failed: {j.get('title')}: {j.get('error') or 'no reason given'}")
    for j in cancelled:
        lines.append(f"Cancelled: {j.get('title')}")
    for j in waiting:
        lines.append(f"Still queued: {j.get('title')}" + (f" ({j['note']})" if j.get("note") else ""))
    return {"title": "Overnight queue: " + ", ".join(parts), "body": "\n".join(lines),
            "counts": {"done": len(done), "failed": len(failed), "cancelled": len(cancelled),
                       "waiting": len(waiting)}}


def due_cards(now_utc: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Cards to send now; marks each owner's day (call once, then send)."""
    from core.timefmt import user_now
    now = now_utc or datetime.now(timezone.utc)
    local = user_now(now)
    at = _morning_time()
    if at is None or local.time() < at:
        return []
    today = local.date().isoformat()

    def go(data):
        owners = {store.owner_key(j.get("owner")) for j in data["jobs"]} | set(data["owners"])
        out = []
        for key in sorted(owners):
            st = store.owner_state(data, key or None)
            if st.get("morning_date") == today:
                continue
            since = _parse(st.get("morning_since")) or (now - timedelta(days=1))
            card = compose([j for j in data["jobs"] if store.owner_key(j.get("owner")) == key], since)
            st["morning_date"] = today
            st["morning_since"] = now.replace(microsecond=0).isoformat()
            if card:
                out.append({**card, "owner": key or None, "date": today})
        return out
    return store.update(go)


async def maybe_send(now_utc: Optional[datetime] = None) -> int:
    import asyncio
    cards = await asyncio.to_thread(due_cards, now_utc)
    from src.notify import notifications
    for card in cards:
        await notifications.notify("overnight", card["title"], card["body"], owner=card["owner"],
                                   ref=f"overnight-{card['date']}", open=QUEUE_LINK,
                                   data={"overnight": card["counts"]})
    return len(cards)
