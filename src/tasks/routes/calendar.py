"""Calendar routes: read-only subscribed calendars + Quick Add. Never writes events."""

from core.off_loop import off_loop
import asyncio
import logging
import json
import re
import uuid
from datetime import datetime, date, timedelta, timezone
from typing import List

from fastapi import APIRouter, HTTPException, Request, UploadFile, File
from sqlalchemy import or_, and_
from dateutil.rrule import rrulestr

from core.database import SessionLocal, CalendarCal, CalendarEvent
from core.deps import effective_user, require_user
from src.documents.upload_limits import read_upload_limited, ICS_MAX_BYTES
from core.upload_refs import reserve_upload_references
from core.request_body import json_object

logger = logging.getLogger(__name__)


def _ics_naive_dtstart(dt):
    """Naive dtstart as import_ics stores it; ICS dedup must match."""
    if isinstance(dt, datetime):
        if dt.tzinfo is not None:
            from datetime import timezone as _tz
            return dt.astimezone(_tz.utc).replace(tzinfo=None)
        return dt
    if isinstance(dt, date):
        return datetime(dt.year, dt.month, dt.day)
    return dt


def _ensure_positive_duration(start_dt, end_dt, all_day):
    """Clamp imported end to positive duration (zero-length rows dropped)."""
    if end_dt <= start_dt:
        return start_dt + (timedelta(days=1) if all_day else timedelta(hours=1))
    return end_dt


import os as _os
FALLBACK_OWNER = _os.environ.get("OUTIS_FALLBACK_OWNER", "owner@localhost")
_SINGLE_USER_MODE = _os.environ.get("OUTIS_SINGLE_USER", "1") != "0"


def _require_user(request: Request) -> str:
    """Authenticated user; "" (auth off) -> FALLBACK_OWNER. 401 only when auth on."""
    user = require_user(request)
    if user:
        return user
    return FALLBACK_OWNER


def _drop_account_calendars(owner: str, account_id: str) -> int:
    """A removed CalDAV account's calendars and their events go with it. Returns calendars removed."""
    with SessionLocal() as db:
        cals = db.query(CalendarCal).filter(CalendarCal.owner == owner, CalendarCal.account_id == account_id).all()
        ids = [c.id for c in cals]
        if ids:
            db.query(CalendarEvent).filter(CalendarEvent.calendar_id.in_(ids)).delete(synchronize_session=False)
            db.query(CalendarCal).filter(CalendarCal.id.in_(ids)).delete(synchronize_session=False)
            db.commit()
        return len(ids)


def _get_or_404_calendar(db, cal_id: str, owner: str) -> CalendarCal:
    cal = db.query(CalendarCal).filter(CalendarCal.id == cal_id).first()
    if not cal:
        raise HTTPException(404, "Calendar not found")
    if owner and (cal.owner is None or cal.owner != owner):
        raise HTTPException(404, "Calendar not found")
    return cal


def _get_or_404_event(db, uid: str, owner: str) -> CalendarEvent:
    ev = db.query(CalendarEvent).join(CalendarCal).filter(CalendarEvent.uid == uid).first()
    if not ev:
        raise HTTPException(404, "Event not found")
    cal = ev.calendar
    if owner and cal and (cal.owner is None or cal.owner != owner):
        raise HTTPException(404, "Event not found")
    return ev


def _ics_escape(text: str) -> str:
    """Escape iCalendar TEXT (RFC 5545 §3.3.11). Backslash first."""
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _safe_ics_filename(name: str) -> str:
    """Safe .ics filename for Content-Disposition."""
    stem = name if isinstance(name, str) else ""
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem).strip("._-")
    if not stem:
        stem = "calendar"
    return f"{stem[:128]}.ics"


def _resolve_base_uid(uid: str) -> str:
    """Base series UID from {base_uid}::{suffix}; plain UID unchanged."""
    if not uid:
        raise ValueError("empty uid")
    idx = uid.find("::")
    if idx == -1:
        return uid
    base = uid[:idx]
    if not base:
        raise ValueError("malformed compound UID: missing base before ::")
    return base


from src.constants import (  # noqa: E402
    QUICK_PARSE_LLM_TIMEOUT_SECONDS, QUICK_PARSE_MAX_TOKENS,
    QUICK_PARSE_REPAIR_MAX_TOKENS, QUICK_PARSE_REPAIR_PREVIOUS_CHARS, QUICK_PARSE_REPAIR_TIMEOUT_SECONDS,
)


QUICK_PARSE_REPAIR_INSTRUCTION = (
    "Your previous reply was not a usable item. Reply with ONLY the JSON "
    "object: no prose, Markdown or code fence."
)


def _decode_quick_parse_json(raw):
    """First event JSON object in messy reply. Returns (dict | None, cleaned)."""
    from src.models.text_helpers import strip_think

    from src.models.reply_json import reply_json
    cleaned = strip_think(raw or "", prose=False, prompt_echo=True)
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.MULTILINE).strip()

    def _has(key):
        return lambda v: v if str(v.get(key) or "").strip() else None
    found = reply_json(raw, accept=_has("dtstart")) or reply_json(raw, accept=_has("summary"))
    return found, cleaned


def _parse_dt_pair(s: str):
    """Parse date -> (naive datetime, is_utc); is_utc iff explicit tz."""
    from datetime import timezone as _tz
    s = (s or "").strip()
    if not s:
        raise ValueError("empty datetime string")
    try:
        if len(s) == 10:
            return datetime.fromisoformat(s), False
        _s2 = s.replace("Z", "+00:00") if s.endswith("Z") else s
        parsed = datetime.fromisoformat(_s2)
        if parsed.tzinfo is not None:
            return parsed.astimezone(_tz.utc).replace(tzinfo=None), True
        return parsed, False
    except ValueError:
        return _parse_dt(s), False


def _parse_dt(s: str) -> datetime:
    """Parse date string to naive datetime in the user's zone."""
    s = (s or "").strip()
    if not s:
        raise ValueError("empty datetime string")
    try:
        if len(s) == 10:
            return datetime.fromisoformat(s)
        _s2 = s.replace("Z", "+00:00") if s.endswith("Z") else s
        parsed = datetime.fromisoformat(_s2)
        if parsed.tzinfo is not None:
            from datetime import timezone as _tz
            return parsed.astimezone(_tz.utc).replace(tzinfo=None)
        return parsed
    except ValueError:
        pass

    from core.timefmt import user_zone
    from src.settings.when import WhenError, parse_moment
    zone = user_zone()
    try:
        moment = parse_moment(s, zone=zone)
    except WhenError:
        raise ValueError(f"could not parse datetime: {s!r}") from None
    if moment.tzinfo is not zone:
        return moment.astimezone(timezone.utc).replace(tzinfo=None)
    return moment.replace(tzinfo=None)


def _event_to_dict(ev: CalendarEvent, db=None, owner: str | None = None) -> dict:
    """Subscribed event as API dict (read-only)."""
    if ev.all_day:
        start_str = ev.dtstart.strftime("%Y-%m-%d")
        end_str = ev.dtend.strftime("%Y-%m-%d")
    else:
        suffix = "Z" if getattr(ev, "is_utc", False) else ""
        start_str = ev.dtstart.isoformat() + suffix
        end_str = ev.dtend.isoformat() + suffix
    return {
        "uid": ev.uid,
        "summary": ev.summary or "",
        "dtstart": start_str,
        "dtend": end_str,
        "all_day": ev.all_day,
        "is_utc": bool(getattr(ev, "is_utc", False)),
        "description": ev.description or "",
        "location": ev.location or "",
        "rrule": ev.rrule or "",
        "recurrence_exdates": _recurrence_exdates(ev),
        "calendar": ev.calendar.name if ev.calendar else "",
        "calendar_href": ev.calendar_id,
        "source": getattr(ev.calendar, "source", None) or "caldav",
        "color": ev.color or (ev.calendar.color if ev.calendar else ""),
        "read_only": True,
    }


_RRULE_EXPANSION_LIMIT = 1000


def _recurrence_exdates(ev: CalendarEvent) -> list[str]:
    raw = getattr(ev, "recurrence_exdates", "") or ""
    if not raw:
        return []
    try:
        values = json.loads(raw)
    except Exception:
        return []
    if not isinstance(values, list):
        return []
    return [str(v) for v in values if isinstance(v, str) and v.strip()]


def _expand_rrule(
    ev: CalendarEvent, start: datetime, end: datetime, db=None, owner: str | None = None
) -> List[dict]:
    """Expand recurring event to occurrence dicts ({base_uid}::{start})."""
    duration = ev.dtend - ev.dtstart

    if not ev.rrule or not ev.rrule.strip():
        d = _event_to_dict(ev, db=db, owner=owner)
        d["is_recurrence"] = False
        d["series_uid"] = ev.uid
        d["truncated"] = False
        return [d]

    rrule_str = ev.rrule
    if ev.dtstart is not None and getattr(ev.dtstart, "tzinfo", None) is None:
        # Drop UNTIL Z: dateutil refuses naive/aware mix.
        import re as _re
        rrule_str = _re.sub(
            r"(UNTIL=\d{8}(?:T\d{6})?)Z", r"\1", rrule_str, flags=_re.IGNORECASE
        )
    zone = None
    if getattr(ev, "is_utc", False) and getattr(ev, "tzid", None) and not ev.all_day:
        try:
            from zoneinfo import ZoneInfo
            zone = ZoneInfo(ev.tzid)
            rule = rrulestr(ev.rrule, dtstart=ev.dtstart.replace(tzinfo=timezone.utc).astimezone(zone))
        except Exception:
            zone = None
    try:
        if zone is None:
            rule = rrulestr(rrule_str, dtstart=ev.dtstart)
    except Exception as ex:
        logger.warning(
            "Failed to parse rrule=%r for event %s: %s", ev.rrule, ev.uid, ex
        )
        d = _event_to_dict(ev, db=db, owner=owner)
        d["is_recurrence"] = False
        d["series_uid"] = ev.uid
        d["truncated"] = False
        if ev.dtstart < end and ev.dtend > start:
            return [d]
        return []

    expand_start = start - duration
    results = []
    truncated = False
    base = _event_to_dict(ev, db=db, owner=owner)
    exdates = set(_recurrence_exdates(ev))

    after = expand_start.replace(tzinfo=timezone.utc) if zone is not None else expand_start
    for occ_start in rule.xafter(after, inc=True):
        if zone is not None:
            occ_start = occ_start.astimezone(timezone.utc).replace(tzinfo=None)
        if occ_start >= end:
            break

        occ_end = occ_start + duration

        if occ_end <= start:
            continue

        if len(results) >= _RRULE_EXPANSION_LIMIT:
            truncated = True
            break

        if ev.all_day:
            occ_uid = f"{ev.uid}::{occ_start.strftime('%Y-%m-%d')}"
            exdate_key = occ_start.strftime("%Y-%m-%d")
        else:
            occ_uid = f"{ev.uid}::{occ_start.strftime('%Y-%m-%dT%H:%M')}"
            exdate_key = occ_start.strftime("%Y-%m-%dT%H:%M")

        if exdate_key in exdates:
            continue

        d = dict(base)
        d["uid"] = occ_uid
        d["series_uid"] = ev.uid
        d["is_recurrence"] = True
        d["truncated"] = False

        if ev.all_day:
            d["dtstart"] = occ_start.strftime("%Y-%m-%d")
            d["dtend"] = occ_end.strftime("%Y-%m-%d")
        else:
            suffix = "Z" if getattr(ev, "is_utc", False) else ""
            d["dtstart"] = occ_start.isoformat() + suffix
            d["dtend"] = occ_end.isoformat() + suffix
            d["is_utc"] = bool(getattr(ev, "is_utc", False))

        results.append(d)

    if truncated:
        for d in results:
            d["truncated"] = True

    return results


def setup_calendar_routes(upload_handler=None) -> APIRouter:
    router = APIRouter(prefix="/api/calendar", tags=["calendar"])

    def _reserve_calendar_uploads(request: Request, *values) -> None:
        missing_id = reserve_upload_references(
            upload_handler,
            effective_user(request),
            *values,
        )
        if missing_id:
            raise HTTPException(409, f"Referenced upload is no longer available: {missing_id}")


    def _get_caldav_accounts(owner: str) -> list:
        from src.tasks.caldav_sync import _load_caldav_accounts
        return _load_caldav_accounts(owner)

    def _save_caldav_accounts(owner: str, accounts: list) -> None:
        from src.settings.routes.prefs import PREFS_LOCK, _load_for_user, _save_for_user
        with PREFS_LOCK:  # No lost prefs write (src.settings.routes.prefs)
            prefs = _load_for_user(owner) or {}
            prefs["caldav_accounts"] = accounts
            prefs.pop("caldav", None)
            _save_for_user(owner, prefs)


    @router.get("/config")
    async def get_config(request: Request):
        """Single-account API: first configured account."""
        owner = _require_user(request)
        accounts = _get_caldav_accounts(owner)
        if not accounts:
            return {"url": "", "username": "", "password": "", "has_password": False, "local": True}
        first = accounts[0]
        pw = first.get("password") or ""
        has_pw = False
        if pw:
            try:
                from core.secret_storage import decrypt
                has_pw = bool(decrypt(pw))
            except Exception:
                has_pw = bool(pw)
        return {
            "url": first.get("url", "") or "",
            "username": first.get("username", "") or "",
            "password": "",
            "has_password": has_pw,
            "local": not bool(first.get("url")),
        }

    @router.post("/config")
    async def save_config(request: Request):
        """Single-account API: upsert first account."""
        owner = _require_user(request)
        body = await json_object(request, required=False)
        accounts = _get_caldav_accounts(owner)
        if not (body.get("url") or "").strip():
            _save_caldav_accounts(owner, [])
            return {"ok": True, "cleared": True}
        from src.tasks.caldav_sync import validate_caldav_url
        try:
            validated_url = validate_caldav_url(body.get("url", ""))
        except ValueError as e:
            raise HTTPException(400, str(e))
        if accounts:
            acc = dict(accounts[0])
        else:
            import uuid as _uuid
            acc = {"id": str(_uuid.uuid4()), "label": "CalDAV"}
        acc["url"] = validated_url
        acc["username"] = (body.get("username") or "").strip()
        if body.get("password"):
            from core.secret_storage import encrypt
            acc["password"] = encrypt(body["password"])
        new_accounts = [acc] + (accounts[1:] if len(accounts) > 1 else [])
        _save_caldav_accounts(owner, new_accounts)
        return {"ok": True}


    @router.get("/config/accounts")
    async def list_caldav_accounts(request: Request):
        """Configured CalDAV accounts (no passwords)."""
        owner = _require_user(request)
        accounts = _get_caldav_accounts(owner)
        safe = []
        for acc in accounts:
            pw = acc.get("password") or ""
            has_pw = False
            if pw:
                try:
                    from core.secret_storage import decrypt
                    has_pw = bool(decrypt(pw))
                except Exception:
                    has_pw = bool(pw)
            safe.append({
                "id": acc.get("id", ""),
                "label": acc.get("label", "") or acc.get("url", ""),
                "url": acc.get("url", "") or "",
                "username": acc.get("username", "") or "",
                "has_password": has_pw,
            })
        return {"accounts": safe}

    @router.post("/config/accounts")
    async def add_caldav_account(request: Request):
        """Add CalDAV account."""
        import uuid as _uuid
        owner = _require_user(request)
        body = await json_object(request, required=False)
        from src.tasks.caldav_sync import validate_caldav_url
        try:
            url = validate_caldav_url(body.get("url", ""))
        except ValueError as e:
            raise HTTPException(400, str(e))
        if not body.get("password"):
            raise HTTPException(400, "Password is required")
        from core.secret_storage import encrypt
        new_acc = {
            "id": str(_uuid.uuid4()),
            "label": (body.get("label") or "").strip() or "CalDAV",
            "url": url,
            "username": (body.get("username") or "").strip(),
            "password": encrypt(body["password"]),
        }
        accounts = _get_caldav_accounts(owner)
        accounts.append(new_acc)
        _save_caldav_accounts(owner, accounts)
        return {"ok": True, "id": new_acc["id"]}

    @router.put("/config/accounts/{account_id}")
    async def update_caldav_account(account_id: str, request: Request):
        """Update CalDAV account by id."""
        owner = _require_user(request)
        body = await json_object(request, required=False)
        accounts = _get_caldav_accounts(owner)
        idx = next((i for i, a in enumerate(accounts) if a.get("id") == account_id), None)
        if idx is None:
            raise HTTPException(404, "Account not found")
        acc = dict(accounts[idx])
        if body.get("url"):
            from src.tasks.caldav_sync import validate_caldav_url
            try:
                acc["url"] = validate_caldav_url(body["url"])
            except ValueError as e:
                raise HTTPException(400, str(e))
        if body.get("label") is not None:
            acc["label"] = (body.get("label") or "").strip() or "CalDAV"
        if body.get("username") is not None:
            acc["username"] = (body.get("username") or "").strip()
        if body.get("password"):
            from core.secret_storage import encrypt
            acc["password"] = encrypt(body["password"])
        accounts[idx] = acc
        _save_caldav_accounts(owner, accounts)
        return {"ok": True}

    @router.delete("/config/accounts/{account_id}")
    async def delete_caldav_account(account_id: str, request: Request):
        """Remove CalDAV account by id."""
        owner = _require_user(request)
        accounts = _get_caldav_accounts(owner)
        new_accounts = [a for a in accounts if a.get("id") != account_id]
        if len(new_accounts) == len(accounts):
            raise HTTPException(404, "Account not found")
        _save_caldav_accounts(owner, new_accounts)
        removed = await asyncio.to_thread(_drop_account_calendars, owner, account_id)
        return {"ok": True, "calendars_removed": removed}

    @router.post("/test")
    async def test_connection(request: Request):
        """PROPFIND probe. Body {url, username, password} or {account_id}; else first saved."""
        owner = _require_user(request)
        body = await json_object(request, required=False)
        url = (body.get("url") or "").strip()
        user = (body.get("username") or "").strip()
        pw = body.get("password") or ""
        if not (url and user and pw):
            accounts = _get_caldav_accounts(owner)
            acc = None
            if body.get("account_id"):
                acc = next((a for a in accounts if a.get("id") == body["account_id"]), None)
            if acc is None and accounts:
                acc = accounts[0]
            if acc:
                url = url or (acc.get("url") or "")
                user = user or (acc.get("username") or "")
                if not pw:
                    pw = acc.get("password") or ""
                    if pw:
                        try:
                            from core.secret_storage import decrypt
                            pw = decrypt(pw)
                        except Exception:
                            pass
        if not (url and user and pw):
            return {"ok": False, "error": "Missing URL, username, or password"}
        from src.tasks.caldav_sync import validate_caldav_url
        try:
            url = validate_caldav_url(url)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        import httpx
        propfind_body = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/>'
            '</d:prop></d:propfind>'
        )
        try:
            import ssl as _ssl
            _ssl_ctx = _ssl.create_default_context()
            _ssl_ctx.verify_flags &= ~_ssl.VERIFY_X509_STRICT
            _ca_bundle = _os.environ.get("SSL_CERT_FILE") or _os.environ.get("REQUESTS_CA_BUNDLE")
            if _ca_bundle:
                if _os.path.isfile(_ca_bundle):
                    _ssl_ctx.load_verify_locations(_ca_bundle)
                else:
                    logger.warning("CalDAV test: CA bundle %s not found, using system CAs", _ca_bundle)
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=False, trust_env=False, verify=_ssl_ctx) as cx:
                r = await cx.request(
                    "PROPFIND", url,
                    auth=(user, pw),
                    headers={"Depth": "0", "Content-Type": "application/xml"},
                    content=propfind_body,
                )
                if r.status_code == 401 and "digest" in r.headers.get("www-authenticate", "").lower():
                    r = await cx.request(
                        "PROPFIND", url,
                        auth=httpx.DigestAuth(user, pw),
                        headers={"Depth": "0", "Content-Type": "application/xml"},
                        content=propfind_body,
                    )
            if r.status_code in (200, 207):
                return {"ok": True}
            if r.status_code == 401:
                return {"ok": False, "error": "Auth failed — check username/password"}
            if r.status_code == 403:
                return {"ok": False, "error": "Forbidden — user can't access that URL"}
            if r.status_code == 404:
                return {"ok": False, "error": "Not found — check the URL path"}
            if 300 <= r.status_code < 400:
                return {"ok": False, "error": "Redirects are not followed for CalDAV safety; use the final URL"}
            return {"ok": False, "error": f"HTTP {r.status_code}"}
        except httpx.ConnectError as e:
            return {"ok": False, "error": f"Connection refused: {e}"[:200]}
        except httpx.TimeoutException:
            return {"ok": False, "error": "Connection timed out"}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}

    @router.post("/sync")
    async def sync_caldav_endpoint(request: Request):
        """Pull CalDAV calendars (read-only). Returns counts + per-calendar errors."""
        owner = _require_user(request)
        from src.tasks.caldav_sync import sync_caldav
        return await sync_caldav(owner)


    @router.delete("/calendars/{cal_id}")
    @off_loop
    async def delete_calendar(request: Request, cal_id: str):
        owner = _require_user(request)
        with SessionLocal() as db:
            try:
                cal = _get_or_404_calendar(db, cal_id, owner)
                db.query(CalendarEvent).filter(CalendarEvent.calendar_id == cal_id).delete()
                db.delete(cal)
                db.commit()
                return {"ok": True}
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error("Failed to delete calendar %s: %s", cal_id, e)
                raise HTTPException(500, "Failed to delete calendar")


    @router.get("/calendars")
    @off_loop
    async def list_calendars(request: Request):
        """Subscribed calendars (read-only)."""
        owner = _require_user(request)
        with SessionLocal() as db:
            try:
                cals = db.query(CalendarCal).filter(CalendarCal.owner == owner).all()
                return {"calendars": [
                    {"name": c.name, "href": c.id, "color": c.color, "source": c.source or "caldav",
                     "read_only": True}
                    for c in cals
                ]}
            except Exception as e:
                logger.error("Failed to list calendars: %s", e)
                raise HTTPException(500, "Failed to list calendars")

    @router.get("/events")
    @off_loop
    async def list_events(request: Request, start: str, end: str, calendar: str = ""):
        owner = _require_user(request)
        try:
            start_dt = _parse_dt(start)
            end_dt = _parse_dt(end)
        except ValueError:
            logger.warning("list_events: unparseable range start=%r end=%r", start, end)
            return {"events": []}
        with SessionLocal() as db:
            try:
                q = db.query(CalendarEvent).join(CalendarCal).filter(
                    CalendarEvent.status != "cancelled",
                    CalendarCal.owner == owner,
                    or_(
                        and_(
                            or_(CalendarEvent.rrule == "", CalendarEvent.rrule.is_(None)),
                            CalendarEvent.dtstart < end_dt,
                            CalendarEvent.dtend > start_dt,
                        ),
                        and_(
                            CalendarEvent.rrule.isnot(None),
                            CalendarEvent.rrule != "",
                            CalendarEvent.dtstart < end_dt,
                        ),
                    ),
                )
                if calendar:
                    q = q.filter(
                        (CalendarEvent.calendar_id == calendar) |
                        (CalendarCal.name == calendar)
                    )
                events = q.order_by(CalendarEvent.dtstart).all()

                expanded = []
                for e in events:
                    expanded.extend(_expand_rrule(e, start_dt, end_dt, db=db, owner=owner))

                truncated = any(e.get("truncated") for e in expanded)
                expanded.sort(key=lambda d: d["dtstart"])
                response: dict = {"events": expanded}
                if truncated:
                    response["truncated"] = True
                return response
            except HTTPException:
                raise
            except Exception as e:
                logger.error("Failed to list events: %s", e)
                raise HTTPException(500, "Failed to list events")

    @router.get("/events/{uid}")
    @off_loop
    async def get_event(request: Request, uid: str):
        owner = _require_user(request)
        with SessionLocal() as db:
            base_uid = _resolve_base_uid(uid)
            ev = _get_or_404_event(db, base_uid, owner)
            return {"event": _event_to_dict(ev, db=db, owner=owner)}

    @router.put("/calendars/{cal_id}")
    @off_loop
    async def update_calendar(request: Request, cal_id: str, name: str = None, color: str = None):
        owner = _require_user(request)
        _reserve_calendar_uploads(request, color)
        with SessionLocal() as db:
            try:
                cal = _get_or_404_calendar(db, cal_id, owner)
                if name is not None:
                    cal.name = name
                if color is not None:
                    cal.color = color
                db.commit()
                return {"ok": True}
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error("Failed to update calendar: %s", e)
                raise HTTPException(500, "Failed to update calendar")


    @router.post("/import")
    async def import_ics(request: Request, file: UploadFile = File(...), calendar_name: str = ""):
        """Import .ics into caller's account."""
        from icalendar import Calendar as iCal

        owner = _require_user(request)
        with SessionLocal() as db:
            try:
                content = await read_upload_limited(file, ICS_MAX_BYTES, "ICS file")
                try:
                    cal_data = iCal.from_ical(content)
                except Exception as e:
                    raise HTTPException(400, f"Invalid ICS file: {e}")

                raw_name = calendar_name.strip() or re.sub(r"\.(?:calendar|ics|ical)$", "", file.filename or "", flags=re.IGNORECASE).replace("_", " ").strip() or "Imported"
                cal_display = "".join(c for c in raw_name if c.isprintable())[:120] or "Imported"

                target_cal = db.query(CalendarCal).filter(
                    CalendarCal.name == cal_display,
                    CalendarCal.owner == owner,
                ).first()
                if not target_cal:
                    target_cal = CalendarCal(
                        id=str(uuid.uuid4()),
                        owner=owner,
                        name=cal_display,
                        color="#7c4dff",
                        source="ics",
                    )
                    db.add(target_cal)
                    db.commit()
                    db.refresh(target_cal)

                from src.tasks.caldav_sync import exdate_keys, recurrence_key, tzid_of
                imported = skipped = repaired = 0
                event_uids = []
                override_keys: dict = {}
                masters: dict = {}
                for comp in cal_data.walk():
                    if comp.name != "VEVENT":
                        continue
                    vevent_uid = str(comp.get("uid", "")) or ""
                    rid_key = recurrence_key(comp)
                    if rid_key and vevent_uid:
                        override_keys.setdefault(vevent_uid, set()).add(rid_key)
                    # Fresh uid per row: file uid leaks across users.
                    uid_val = str(uuid.uuid4())
                    dtstart = comp.get("dtstart")
                    if not dtstart:
                        skipped += 1
                        continue

                    source_uid = str(comp.get("uid", "")) or None
                    if source_uid:
                        src_dtstart = dtstart.dt
                        naive_src = _ics_naive_dtstart(src_dtstart)
                        existing = (
                            db.query(CalendarEvent)
                            .filter(
                                CalendarEvent.calendar_id == target_cal.id,
                                CalendarEvent.dtstart == naive_src,
                                CalendarEvent.summary == str(comp.get("summary", "")),
                            )
                            .first()
                        )
                        if existing:
                            fixed_end = _ensure_positive_duration(
                                existing.dtstart, existing.dtend, bool(existing.all_day)
                            )
                            if fixed_end != existing.dtend:
                                existing.dtend = fixed_end
                                repaired += 1
                            event_uids.append(existing.uid)
                            if existing.rrule and not rid_key and vevent_uid:
                                masters[vevent_uid] = existing
                            skipped += 1
                            continue

                    dt_val = dtstart.dt
                    all_day = isinstance(dt_val, date) and not isinstance(dt_val, datetime)
                    from datetime import timezone as _tz
                    row_is_utc = False
                    if all_day:
                        start_dt = datetime(dt_val.year, dt_val.month, dt_val.day)
                        dtend = comp.get("dtend")
                        end_dt = datetime(dtend.dt.year, dtend.dt.month, dtend.dt.day) if dtend else start_dt + timedelta(days=1)
                    else:
                        if hasattr(dt_val, 'tzinfo') and dt_val.tzinfo is not None:
                            start_dt = dt_val.astimezone(_tz.utc).replace(tzinfo=None)
                            row_is_utc = True
                        else:
                            start_dt = dt_val
                        dtend = comp.get("dtend")
                        if dtend:
                            d_end = dtend.dt
                            if hasattr(d_end, 'tzinfo') and d_end.tzinfo is not None:
                                end_dt = d_end.astimezone(_tz.utc).replace(tzinfo=None)
                            else:
                                end_dt = d_end
                        else:
                            end_dt = start_dt + timedelta(hours=1)

                    end_dt = _ensure_positive_duration(start_dt, end_dt, all_day)

                    ev = CalendarEvent(
                        uid=uid_val,
                        calendar_id=target_cal.id,
                        summary=str(comp.get("summary", "")),
                        description=str(comp.get("description", "")),
                        location=str(comp.get("location", "")),
                        dtstart=start_dt,
                        dtend=end_dt,
                        all_day=all_day,
                        is_utc=row_is_utc,
                        rrule=(comp.get("rrule").to_ical().decode() if comp.get("rrule") and not rid_key else ""),
                        source_uid=(f"{vevent_uid}::{rid_key}" if rid_key else vevent_uid) or None,
                        tzid=tzid_of(dtstart) if row_is_utc else None,
                    )
                    if ev.rrule:
                        ev.recurrence_exdates = json.dumps(sorted(set(exdate_keys(comp))))
                        if vevent_uid:
                            masters[vevent_uid] = ev
                    db.add(ev)
                    event_uids.append(uid_val)
                    imported += 1

                for vevent_uid, keys in override_keys.items():
                    master = masters.get(vevent_uid)
                    if master is None:
                        continue
                    current = set(_recurrence_exdates(master))
                    master.recurrence_exdates = json.dumps(sorted(current | keys))
                db.commit()
                return {
                    "ok": True,
                    "imported": imported,
                    "skipped": skipped,
                    "repaired": repaired,
                    "calendar": cal_display,
                    "calendar_id": target_cal.id,
                    "event_uids": event_uids,
                }
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error("Failed to import ICS: %s", e)
                raise HTTPException(500, "Failed to import ICS")

    @router.get("/export/{cal_id}")
    @off_loop
    async def export_ics(request: Request, cal_id: str):
        """Export calendar as .ics."""
        from fastapi.responses import Response

        owner = _require_user(request)
        with SessionLocal() as db:
            try:
                cal = _get_or_404_calendar(db, cal_id, owner)
                events = db.query(CalendarEvent).filter(
                    CalendarEvent.calendar_id == cal_id,
                    CalendarEvent.status != "cancelled",
                ).all()

                lines = [
                    "BEGIN:VCALENDAR",
                    "VERSION:2.0",
                    "PRODID:-//Outis//Calendar//EN",
                    f"X-WR-CALNAME:{_ics_escape(cal.name)}",
                ]
                for ev in events:
                    lines.append("BEGIN:VEVENT")
                    lines.append(f"UID:{getattr(ev, 'source_uid', None) or ev.uid}")
                    lines.append(f"SUMMARY:{_ics_escape(ev.summary or '')}")
                    if ev.all_day:
                        lines.append(f"DTSTART;VALUE=DATE:{ev.dtstart.strftime('%Y%m%d')}")
                        lines.append(f"DTEND;VALUE=DATE:{ev.dtend.strftime('%Y%m%d')}")
                    else:
                        _dt_suffix = "Z" if getattr(ev, "is_utc", False) else ""
                        lines.append(f"DTSTART:{ev.dtstart.strftime('%Y%m%dT%H%M%S')}{_dt_suffix}")
                        lines.append(f"DTEND:{ev.dtend.strftime('%Y%m%dT%H%M%S')}{_dt_suffix}")
                    if ev.description:
                        lines.append(f"DESCRIPTION:{_ics_escape(ev.description)}")
                    if ev.location:
                        lines.append(f"LOCATION:{_ics_escape(ev.location)}")
                    if ev.rrule:
                        lines.append(f"RRULE:{ev.rrule}")
                        for key in _recurrence_exdates(ev):
                            digits = key.replace("-", "").replace(":", "")
                            if ev.all_day or "T" not in key:
                                lines.append(f"EXDATE;VALUE=DATE:{digits[:8]}")
                            else:
                                lines.append(f"EXDATE:{digits}00{'Z' if getattr(ev, 'is_utc', False) else ''}")
                    lines.append("END:VEVENT")
                lines.append("END:VCALENDAR")

                ics_data = "\r\n".join(lines)
                download_name = _safe_ics_filename(cal.name)
                return Response(
                    content=ics_data,
                    media_type="text/calendar",
                    headers={
                        "Content-Disposition": f'attachment; filename="{download_name}"',
                        "X-Content-Type-Options": "nosniff",
                    },
                )
            except HTTPException:
                raise
            except Exception as e:
                logger.error("Failed to export ICS: %s", e)
                raise HTTPException(500, "Failed to export ICS")

    @router.post("/quick-parse")
    async def quick_parse(request: Request):
        """one-line Quick Add -> task fields. Returns {"ok", "task", "confidence"}."""
        owner = _require_user(request)
        from src.models.endpoints import resolve_endpoint
        from src.models.llm_core import llm_call_async
        import re as _re

        body = await json_object(request)
        text = (body.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "text is required")
        from src.settings.user_time import (
            clear_user_time_context, current_datetime_prompt, now_user_local, set_user_tz_name,
            set_user_tz_offset,
        )

        clear_user_time_context()
        tz_hint = (body.get("tz") or "").strip()
        if body.get("tz_offset") is not None:
            set_user_tz_offset(body.get("tz_offset"))
        if tz_hint:
            set_user_tz_name(tz_hint)

        url, model, headers = resolve_endpoint("utility", owner=owner or None)
        if not url:
            url, model, headers = resolve_endpoint("default", owner=owner or None)
        if not url or not model:
            return {"ok": False, "error": "No LLM endpoint configured"}

        now = now_user_local()
        now_iso = now.strftime("%Y-%m-%dT%H:%M:%S")
        system_prompt = (
            current_datetime_prompt()
            + "You are a calendar item parser. Read the user's one-line "
            "description and emit STRICT JSON describing the item. "
            f"The current user-local timestamp is {now_iso}. "
            + "Resolve relative dates (\"tomorrow\", \"friday\", \"next monday\", "
              "\"in 30 minutes\") against today. Default duration is 60 minutes "
              "when no end time is given. If the text mentions a date with no "
              "time, treat it as an all-day item. If it mentions no date or "
              "time at all, leave dtstart and dtend empty.\n\n"
              "Output ONLY this JSON shape, nothing else:\n"
              "{\n"
              '  "summary": "<title, capitalized>",\n'
              '  "dtstart": "<YYYY-MM-DDTHH:MM:00 or empty>",\n'
              '  "dtend":   "<YYYY-MM-DDTHH:MM:00 or empty>",\n'
              '  "all_day": <true|false>,\n'
              '  "location": "<place or empty>",\n'
              '  "description": "",\n'
              '  "confidence": <0.0-1.0>\n'
              "}\n"
              "For all-day items use \"YYYY-MM-DD\" (no time) for both fields; "
              "dtend is the last day (the same as dtstart for one day)."
        )

        try:
            raw = await llm_call_async(
                url=url, model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text},
                ],
                headers=headers,
                temperature=0.0,
                max_tokens=QUICK_PARSE_MAX_TOKENS,
                timeout=QUICK_PARSE_LLM_TIMEOUT_SECONDS,
                reasoning_fallback=False,
            )
        except Exception as e:
            return {"ok": False, "error": f"LLM call failed: {e}"}

        parsed, cleaned = _decode_quick_parse_json(raw)
        if parsed is None:
            repair_messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ]
            previous = (cleaned or "").strip()[:QUICK_PARSE_REPAIR_PREVIOUS_CHARS]
            if previous:
                repair_messages.append({"role": "assistant", "content": previous})
            repair_messages.append({"role": "user", "content": QUICK_PARSE_REPAIR_INSTRUCTION})
            try:
                repair = await llm_call_async(
                    url=url, model=model,
                    messages=repair_messages,
                    headers=headers,
                    temperature=0.0,
                    max_tokens=QUICK_PARSE_REPAIR_MAX_TOKENS,
                    timeout=QUICK_PARSE_REPAIR_TIMEOUT_SECONDS,
                    thinking_mode="off",
                    reasoning_fallback=False,
                )
                repaired, repaired_clean = _decode_quick_parse_json(repair)
                if repaired is not None:
                    parsed, cleaned = repaired, repaired_clean
            except Exception as e:
                logger.info("Calendar quick-parse JSON repair failed: %s", e)
        if parsed is None:
            logger.warning("Calendar quick-parse got no usable JSON (chars=%d)", len(cleaned))
            return {"ok": False, "error": "Could not parse calendar details", "raw": cleaned[:400]}

        summary = (parsed.get("summary") or text)[:200]
        summary = _re.sub(r'\bin\s+\d+\s*(min|minute|hour|hr|day)s?\b', '', summary, flags=_re.IGNORECASE)
        summary = _re.sub(r'\(\s*\d{1,2}:\d{2}\s*\)', '', summary)
        summary = _re.sub(r'\b\d{1,2}(:\d{2})?\s*(am|pm)\b', '', summary, flags=_re.IGNORECASE)
        summary = _re.sub(r'\b(?:[01]?\d|2[0-3]):[0-5]\d\b', '', summary)
        summary = _re.sub(r'\s+@\s+(?=\d)', ' ', summary)
        summary = _re.sub(r'\s+', ' ', summary).strip(' -—,@')
        all_day = bool(parsed.get("all_day"))
        dtstart = (parsed.get("dtstart") or "").strip()
        dtend   = (parsed.get("dtend") or "").strip()
        def _strip_tz(s):
            if not s:
                return s
            s = s.strip()
            if s.endswith('Z') or s.endswith('z'):
                s = s[:-1]
            s = _re.sub(r'[+-]\d{2}:?\d{2}$', '', s)
            return s
        dtstart = _strip_tz(dtstart)
        dtend   = _strip_tz(dtend)
        if dtstart and not dtend:
            try:
                if all_day:
                    dtend = dtstart
                else:
                    dt = datetime.fromisoformat(dtstart)
                    dtend = (dt + timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:00")
            except Exception:
                dtend = dtstart
        location = (parsed.get("location") or "").strip()[:200]
        notes = (parsed.get("description") or "").strip()[:2000]
        content = "\n\n".join(x for x in (notes, f"Location: {location}" if location else "") if x)

        return {
            "ok": True,
            "task": {
                "title": summary,
                "start": dtstart or "",
                "due": dtend or "",
                "all_day": bool(all_day and dtstart),
                "content": content,
            },
            "confidence": float(parsed.get("confidence", 0.7) or 0.7),
        }

    return router
