"""Meter / counter facts on entities.

A meter is a number with a unit that changes over time (car mileage, filter runtime hours, salt level, printer
page count): tables ``entity_meters`` (current value + service rule) and ``entity_meter_readings`` (history:
readings and services). Values come from the user (Entities window, app), the agent (``entity_facts`` action
``meter``) and a per-meter webhook (``POST /api/meters/{id}/webhook/{token}``, token in the path as for automation
webhooks, encrypted at rest). Readings never rewrite the entity page (no "Changed" churn); services show on the
entity's Timeline (derived).

Service rule: due every ``every`` units since the baseline ``serviced_value`` (set by Mark serviced; a new rule
starts at the current value). State: ``due`` at baseline + every, ``soon`` within ``margin`` before it, else
``ok``. Reaching soon / due fires the automation event ``meter_due`` once per period (``due_fired_for`` = the
baseline it fired for); Mark serviced starts a new period.
"""
from __future__ import annotations

import hmac
import logging
import math
import secrets
import time
from typing import Any, Dict, List, Optional

from src.constants import (ENTITY_METER_HISTORY_MAX, ENTITY_METER_NAME_CHARS, ENTITY_METER_NOTE_CHARS,
                           ENTITY_METER_SOURCES, ENTITY_METER_UNIT_CHARS, ENTITY_METERS_MAX)
from src.entities import store as es

logger = logging.getLogger(__name__)

EVENT = "meter_due"
_KEEP = object()


class MeterError(es.EntityError):
    """Bad meter call; message is user / model ready ("not found" in it = 404)."""


def _now() -> float:
    return time.time()


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _number(value: Any, what: str, *, allow_none: bool = False) -> Optional[float]:
    if value is None or (isinstance(value, str) and not value.strip()):
        if allow_none:
            return None
        raise MeterError(f"{what} is required")
    if isinstance(value, bool):
        raise MeterError(f"{what} must be a number")
    try:
        out = float(str(value).strip().replace(",", "")) if isinstance(value, str) else float(value)
    except (TypeError, ValueError):
        raise MeterError(f"{what} must be a number")
    if not math.isfinite(out):
        raise MeterError(f"{what} must be a number")
    return out


def _positive(value: Any, what: str) -> Optional[float]:
    out = _number(value, what, allow_none=True)
    if out is not None and out <= 0:
        raise MeterError(f"{what} must be more than 0")
    return out


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def fmt(value: Optional[float]) -> str:
    """Number for people and the model: whole numbers without decimals, else up to 2."""
    if value is None:
        return ""
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _iso(epoch: Optional[float]) -> Optional[str]:
    if epoch is None:
        return None
    from datetime import datetime, timezone
    from core.timefmt import iso_utc
    return iso_utc(datetime.fromtimestamp(float(epoch), tz=timezone.utc))


def due(meter) -> Dict[str, Any]:
    """{state: none | ok | soon | due, next, left}: none = no rule or no baseline yet."""
    every = getattr(meter, "every", None)
    base = getattr(meter, "serviced_value", None)
    value = getattr(meter, "value", None)
    if not every or base is None:
        return {"state": "none", "next": None, "left": None}
    nxt = float(base) + float(every)
    if value is None:
        return {"state": "ok", "next": nxt, "left": None}
    left = nxt - float(value)
    margin = float(getattr(meter, "margin", None) or 0.0)
    state = "due" if left <= 0 else ("soon" if left <= margin else "ok")
    return {"state": state, "next": nxt, "left": left}


def as_dict(meter, *, token: bool = False) -> Dict[str, Any]:
    d = due(meter)
    out = {"id": meter.id, "entity_id": meter.entity_id, "name": meter.name, "unit": meter.unit or "",
           "value": meter.value, "value_at": _iso(meter.value_at), "every": meter.every, "margin": meter.margin,
           "serviced_value": meter.serviced_value, "serviced_at": _iso(meter.serviced_at),
           "due": d["state"], "due_at": d["next"], "left": d["left"], "webhook": bool(meter.token)}
    if token:
        out["token"] = meter.token or None
    return out


def line(m: Dict[str, Any]) -> str:
    """One line for the model: value, rule and due state."""
    unit = f" {m['unit']}" if m.get("unit") else ""
    text = f"Meter {m['name']}: " + (f"{fmt(m['value'])}{unit}" if m.get("value") is not None else "no reading yet")
    if m.get("value_at"):
        text += f" (as of {str(m['value_at'])[:10]})"
    if m.get("every"):
        text += f"; service every {fmt(m['every'])}{unit}"
        if m.get("serviced_value") is not None:
            text += f", last at {fmt(m['serviced_value'])}{unit}"
        if m.get("due") == "due":
            text += f"; DUE (since {fmt(m['due_at'])}{unit})"
        elif m.get("due") == "soon":
            text += f"; due soon at {fmt(m['due_at'])}{unit} ({fmt(m['left'])}{unit} left)"
        elif m.get("due_at") is not None:
            text += f"; next at {fmt(m['due_at'])}{unit}"
    return text + f"  [meter={m['id']}]"


def _entity_row(owner: Any, entity_id: str, *, write: bool):
    with es._session() as db:
        row = es._get_row(db, es.norm_owner(owner), entity_id, write=write)
        return {"id": row.id, "name": row.name or "", "kind": row.kind or "", "owner": row.owner or ""}


def _meter(db, owner: Any, meter_id: str, *, write: bool):
    from core.database import EntityMeter
    row = db.get(EntityMeter, str(meter_id or ""))
    if row is None:
        raise MeterError("meter not found")
    try:
        _entity_row(owner, row.entity_id, write=write)
    except es.EntityError:
        raise MeterError("meter not found")
    return row


def list_meters(owner: Any, entity_id: str) -> List[Dict[str, Any]]:
    from core.database import EntityMeter
    _entity_row(owner, entity_id, write=False)
    with _db() as db:
        rows = db.query(EntityMeter).filter(EntityMeter.entity_id == entity_id).order_by(
            EntityMeter.created_at).all()
        return [as_dict(r) for r in rows]


def get_meter(owner: Any, meter_id: str, *, token: bool = False) -> Dict[str, Any]:
    with _db() as db:
        return as_dict(_meter(db, owner, meter_id, write=token), token=token)


def history(owner: Any, meter_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Readings and services, newest first."""
    from core.database import EntityMeterReading
    limit = ENTITY_METER_HISTORY_MAX if limit is None else max(1, min(int(limit), ENTITY_METER_HISTORY_MAX))
    with _db() as db:
        _meter(db, owner, meter_id, write=False)
        rows = db.query(EntityMeterReading).filter(EntityMeterReading.meter_id == meter_id).order_by(
            EntityMeterReading.at.desc(), EntityMeterReading.id.desc()).limit(limit).all()
        return [{"id": r.id, "kind": r.kind, "value": r.value, "at": _iso(r.at), "source": r.source,
                 "note": r.note or ""} for r in rows]


def find(owner: Any, entity_id: str, ref: Any) -> Optional[Dict[str, Any]]:
    """The entity's meter named ``ref`` (its id or name, case folded), or None."""
    raw = _text(ref, ENTITY_METER_NAME_CHARS)
    bare = raw[6:] if raw.lower().startswith("meter=") else raw
    for m in list_meters(owner, entity_id):
        if m["id"] == bare or m["name"].casefold() == raw.casefold():
            return m
    return None


def services(entity_id: str) -> List[Dict[str, Any]]:
    """Services of the entity's meters (Timeline): [{meter, unit, value, at}]."""
    from core.database import EntityMeter, EntityMeterReading
    with _db() as db:
        meters = {m.id: m for m in db.query(EntityMeter).filter(EntityMeter.entity_id == entity_id).all()}
        if not meters:
            return []
        rows = db.query(EntityMeterReading).filter(EntityMeterReading.meter_id.in_(list(meters)),
                                                   EntityMeterReading.kind == "service").all()
        return [{"meter": meters[r.meter_id].name, "unit": meters[r.meter_id].unit or "", "value": r.value,
                 "at": r.at} for r in rows]


def _source(source: Any) -> str:
    src = str(source or "user")
    return src if src in ENTITY_METER_SOURCES else "agent"


def _add_reading(db, meter, kind: str, value: Optional[float], source: str, note: str, at: float) -> None:
    from core.database import EntityMeterReading
    db.add(EntityMeterReading(meter_id=meter.id, kind=kind, value=value, at=at, source=_source(source),
                              note=_text(note, ENTITY_METER_NOTE_CHARS) or None))


def _due_event(meter) -> Optional[Dict[str, Any]]:
    """Payload when the meter entered soon / due for a period it has not fired for (marks it fired)."""
    d = due(meter)
    if d["state"] not in ("soon", "due") or meter.due_fired_for == meter.serviced_value:
        return None
    meter.due_fired_for = meter.serviced_value
    return {"meter_id": meter.id, "meter": meter.name, "unit": meter.unit or "", "value": meter.value,
            "due_at": d["next"], "left": d["left"], "state": d["state"], "every": meter.every,
            "serviced_value": meter.serviced_value}


def _fire(owner: str, payload: Optional[Dict[str, Any]], entity: Dict[str, Any]) -> None:
    if not payload:
        return
    payload = dict(payload, entity=entity["name"], entity_id=entity["id"], kind=entity["kind"])
    try:
        from src.automations.event_bus import fire_event
        fire_event(EVENT, owner or None, data=payload)
    except Exception:
        logger.warning("meter_due event for %s not fired", payload.get("meter_id"), exc_info=True)


def _settle(db, meter, owner: str) -> None:
    entity = _entity_row(owner, meter.entity_id, write=False)
    meter.updated_at = _now()
    payload = _due_event(meter)
    db.commit()
    _fire(meter.owner or owner, payload, entity)


def create_meter(owner: Any, entity_id: str, *, name: Any, unit: Any = "", value: Any = None,
                 every: Any = None, margin: Any = None, serviced_value: Any = None, source: str = "user",
                 note: Any = "") -> Dict[str, Any]:
    from core.database import EntityMeter
    owner = es.norm_owner(owner)
    entity = _entity_row(owner, entity_id, write=True)
    name = _text(name, ENTITY_METER_NAME_CHARS)
    if not name:
        raise MeterError("meter name is required (e.g. Mileage)")
    value = _number(value, "value", allow_none=True)
    every, margin = _positive(every, "every"), _number(margin, "margin", allow_none=True)
    base = _number(serviced_value, "serviced_value", allow_none=True)
    if margin is not None and margin < 0:
        raise MeterError("margin must be 0 or more")
    with _db() as db:
        current = db.query(EntityMeter).filter(EntityMeter.entity_id == entity["id"]).all()
        if any(m.name.casefold() == name.casefold() for m in current):
            raise MeterError(f"{entity['name']} already has a meter {name}")
        if len(current) >= ENTITY_METERS_MAX:
            raise MeterError(f"at most {ENTITY_METERS_MAX} meters per entity")
        now = _now()
        meter = EntityMeter(id="m" + secrets.token_hex(6), owner=owner, entity_id=entity["id"], name=name,
                            unit=_text(unit, ENTITY_METER_UNIT_CHARS), every=every, margin=margin,
                            created_at=now, updated_at=now)
        if value is not None:
            meter.value, meter.value_at = value, now
        meter.serviced_value = base if base is not None else (value if every else None)
        db.add(meter)
        db.flush()
        if value is not None:
            _add_reading(db, meter, "reading", value, source, note, now)
        _settle(db, meter, owner)
        return as_dict(meter)


def update_meter(owner: Any, meter_id: str, *, name: Any = _KEEP, unit: Any = _KEEP, every: Any = _KEEP,
                 margin: Any = _KEEP) -> Dict[str, Any]:
    """Rename / change the rule (``every`` / ``margin`` None = off). A new rule starts at the current value."""
    owner = es.norm_owner(owner)
    with _db() as db:
        meter = _meter(db, owner, meter_id, write=True)
        if name is not _KEEP:
            text = _text(name, ENTITY_METER_NAME_CHARS)
            if not text:
                raise MeterError("meter name is required")
            meter.name = text
        if unit is not _KEEP:
            meter.unit = _text(unit, ENTITY_METER_UNIT_CHARS)
        if every is not _KEEP:
            meter.every = _positive(every, "every")
            if meter.every and meter.serviced_value is None:
                meter.serviced_value = meter.value
        if margin is not _KEEP:
            value = _number(margin, "margin", allow_none=True)
            if value is not None and value < 0:
                raise MeterError("margin must be 0 or more")
            meter.margin = value
        _settle(db, meter, owner)
        return as_dict(meter)


def record(owner: Any, meter_id: str, value: Any, *, source: str = "user", note: Any = "") -> Dict[str, Any]:
    """New reading; fires ``meter_due`` when it enters soon / due."""
    owner = es.norm_owner(owner)
    value = _number(value, "value")
    with _db() as db:
        meter = _meter(db, owner, meter_id, write=True)
        now = _now()
        meter.value, meter.value_at = value, now
        if meter.every and meter.serviced_value is None:
            meter.serviced_value = value
        _add_reading(db, meter, "reading", value, source, note, now)
        _settle(db, meter, owner)
        return as_dict(meter)


def serviced(owner: Any, meter_id: str, *, value: Any = None, source: str = "user",
             note: Any = "") -> Dict[str, Any]:
    """Mark serviced at ``value`` (default the current reading): the baseline of a new period."""
    owner = es.norm_owner(owner)
    at_value = _number(value, "value", allow_none=True)
    with _db() as db:
        meter = _meter(db, owner, meter_id, write=True)
        if at_value is None:
            at_value = meter.value
        if at_value is None:
            raise MeterError("no reading yet: give the value it was serviced at")
        now = _now()
        if meter.value is None or at_value > meter.value:
            meter.value, meter.value_at = at_value, now
        meter.serviced_value, meter.serviced_at = at_value, now
        _add_reading(db, meter, "service", at_value, source, note, now)
        _settle(db, meter, owner)
        return as_dict(meter)


def delete_meter(owner: Any, meter_id: str) -> None:
    from core.database import EntityMeterReading
    with _db() as db:
        meter = _meter(db, owner, meter_id, write=True)
        db.query(EntityMeterReading).filter(EntityMeterReading.meter_id == meter.id).delete(
            synchronize_session=False)
        db.delete(meter)
        db.commit()


def set_token(owner: Any, meter_id: str, *, on: bool = True) -> Dict[str, Any]:
    """New webhook token (old one stops working) or none (``on=False``)."""
    with _db() as db:
        meter = _meter(db, owner, meter_id, write=True)
        meter.token = secrets.token_urlsafe(32) if on else None
        meter.updated_at = _now()
        db.commit()
        return as_dict(meter, token=True)


def webhook_record(meter_id: str, token: str, value: Any, note: Any = "") -> Dict[str, Any]:
    """Webhook reading: the token is the credential (constant-time compare); a wrong one = not found."""
    from core.database import EntityMeter
    with _db() as db:
        meter = db.get(EntityMeter, str(meter_id or ""))
        if (meter is None or not meter.token or not token
                or not hmac.compare_digest(str(meter.token).encode(), str(token).encode())):
            raise MeterError("meter not found")
        owner = meter.owner or ""
    return record(owner, meter_id, _number(value, "value"), source="webhook", note=note)


def forget_entities(sess, entity_ids: List[str]) -> int:
    """Purge: the meters of these entities and their history (caller commits)."""
    from core.database import EntityMeter, EntityMeterReading
    ids = [str(i) for i in entity_ids if i]
    if not ids:
        return 0
    meters = [m for (m,) in sess.query(EntityMeter.id).filter(EntityMeter.entity_id.in_(ids)).all()]
    if meters:
        sess.query(EntityMeterReading).filter(EntityMeterReading.meter_id.in_(meters)).delete(
            synchronize_session=False)
        sess.query(EntityMeter).filter(EntityMeter.id.in_(meters)).delete(synchronize_session=False)
    return len(meters)
