"""Event bus: events trigger automation automations."""

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

_automation_scheduler = None


def _event_automation_enabled_for_owner(owner: Optional[str]) -> bool:
    """Synthetic fixture activity must not auto-fire durable user automations."""
    return not str(owner or "").strip().casefold().startswith("sft_")


def set_automation_scheduler(scheduler):
    """Scheduler ref, set at startup."""
    global _automation_scheduler
    _automation_scheduler = scheduler


def get_automation_scheduler():
    return _automation_scheduler


def fire_event(event_name: str, owner: Optional[str] = None, data: Optional[dict] = None, *,
               origin_automation_id: Optional[str] = None, hop: int = 0):
    """Fire event, trigger automations at threshold. Sync or async safe."""
    origin = origin_automation_id or _origin_automation_id()
    if not hop and origin_automation_id is None:
        hop = _origin_hop()
    try:
        loop = asyncio.get_running_loop()
        from core.off_loop import spawn
        loop.call_later(1.0, lambda: spawn(
            _handle_event(event_name, owner, data, origin_automation_id=origin, hop=hop), loop=loop,
            name="automation-event"))
    except RuntimeError:
        asyncio.run(_handle_event(event_name, owner, data, origin_automation_id=origin, hop=hop))


def _origin_automation_id() -> Optional[str]:
    """Automation whose run fired this event."""
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run()
    except Exception:
        return None
    return (run or {}).get("automation_id")


def _origin_hop() -> int:
    """in-run event hop (run hop + 1), else 0."""
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run()
    except Exception:
        return 0
    return int((run or {}).get("hop") or 0) + 1 if run else 0


def event_matches_filter(event_name: str, event_filter, data: Optional[dict]) -> bool:
    """Event passes automation's structured event_filter? No filter = match."""
    from src.automations.triggers import matches
    return matches(event_filter, data)


def _offset_matches(automation, event_name: str, data: Optional[dict]) -> bool:
    """Calendar events fire per offset; only automations with that offset take one. event_missing goes only to the
    automation whose expectation was missed."""
    from src.automations.triggers import CALENDAR_EVENTS, EXPECT_EVENT, FILE_EVENTS
    if event_name == EXPECT_EVENT or event_name in FILE_EVENTS:
        return str((data or {}).get("automation_id") or "") == str(automation.id)
    if event_name not in CALENDAR_EVENTS:
        return True
    try:
        return int(getattr(automation, "trigger_offset", None) or 0) == int((data or {}).get("offset_minutes"))
    except (TypeError, ValueError):
        return False


def _resolve_event_owner(owner: Optional[str]) -> Optional[str]:
    """Ownerless events -> first admin, not every owner."""
    owner = (owner or "").strip()
    if owner:
        return owner
    from core.owner_identity import first_admin
    return first_admin()


async def _handle_event(event_name: str, owner: Optional[str] = None, data: Optional[dict] = None,
                        origin_automation_id: Optional[str] = None, hop: int = 0):
    from core.database import SessionLocal, Automation
    try:
        from src.agent import wakeups
        wakeups.on_bus_event(event_name, owner, data)
    except Exception:
        logger.debug("wakeup event hook failed", exc_info=True)
    if hop:
        from src.constants import AUTOMATION_CHAIN_MAX_HOPS
        if hop > AUTOMATION_CHAIN_MAX_HOPS:
            logger.info("Event '%s' from an automation chain at its hop limit: no automation started", event_name)
            return

    resolved_owner = _resolve_event_owner(owner)
    if not _event_automation_enabled_for_owner(resolved_owner):
        return
    from src.automations import expectations
    expectations.observe(event_name, resolved_owner, data)
    with SessionLocal() as db:
        try:
            filters = [
                Automation.trigger_type == "event",
                Automation.trigger_event == event_name,
                Automation.status == "active",
            ]
            if resolved_owner:
                filters.append(Automation.owner == resolved_owner)
            else:
                filters.append(Automation.owner == None)  # noqa: E711

            automations = db.query(Automation).filter(*filters).all()
            if not automations:
                return

            for automation in automations:
                # Own run never triggers
                if origin_automation_id and automation.id == origin_automation_id:
                    continue
                if not _offset_matches(automation, event_name, data):
                    continue
                if event_name != "event_missing" and not event_matches_filter(
                        event_name, getattr(automation, "event_filter", None), data):
                    continue
                from src.automations import run_modes
                if await run_modes.on_arrival(db, automation, _automation_scheduler, event_name, data) == "drop":
                    continue
                threshold = run_modes.threshold(automation)
                automation.trigger_counter = (automation.trigger_counter or 0) + 1
                if data:
                    try:
                        from src.automations import trigger_payload
                        trigger_payload.append(automation, event_name, data)
                    except Exception:
                        logger.debug("could not queue event data for automation %s", automation.id, exc_info=True)

                if automation.trigger_counter >= threshold:
                    automation.trigger_counter = 0
                    from src.automations.triggers import window_opens
                    opens = window_opens(automation)
                    if opens is not None:
                        if automation.next_run is None or automation.next_run > opens:
                            automation.next_run = opens
                        db.commit()
                        logger.info("Event '%s' for automation '%s' deferred to its window (%s UTC)",
                                    event_name, automation.name, opens.isoformat(timespec="minutes"))
                        continue
                    automation.next_run = datetime.utcnow()
                    db.commit()
                    if _automation_scheduler:
                        logger.info(f"Event '{event_name}' triggered automation '{automation.name}' (every {threshold})")
                        if hop:
                            await _automation_scheduler.run_automation_now(automation.id, source="event", hop=hop)
                        else:
                            await _automation_scheduler.run_automation_now(automation.id, source="event")
                    else:
                        logger.warning(f"Event triggered automation '{automation.name}' but no scheduler available")
                else:
                    held = run_modes.hold(automation)
                    db.commit()
                    if held is not None:
                        logger.info("Event '%s' for automation '%s' held until %s UTC", event_name, automation.name,
                                    held.isoformat(timespec="seconds"))
                    logger.debug(f"Event '{event_name}': automation '{automation.name}' counter {automation.trigger_counter}/{threshold}")

        except Exception:
            logger.exception(f"Error handling event '{event_name}'")
