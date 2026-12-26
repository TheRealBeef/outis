"""CalDAV -> local SQLite one-way pull. Datetimes stored naive UTC."""

import asyncio
import hashlib
import ipaddress
import json
import logging
import os
import socket
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, urlunparse
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_LOOKBACK_DAYS = 90
_LOOKAHEAD_DAYS = 365
_BLOCKED_HOSTS = {
    "localhost",
    "localhost.",
    "ip6-localhost",
    "metadata.google.internal",
}


def _private_caldav_allowed() -> bool:
    return os.environ.get("OUTIS_ALLOW_PRIVATE_CALDAV", "0").lower() in {"1", "true", "yes"}


def _validate_caldav_address(addr: ipaddress._BaseAddress) -> None:
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if (
        addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_unspecified
        or addr.is_reserved
    ):
        raise ValueError("CalDAV URL host is not allowed")
    if addr.is_private and not _private_caldav_allowed():
        raise ValueError("Private CalDAV IPs require OUTIS_ALLOW_PRIVATE_CALDAV=1")


def _validate_caldav_ip(host: str) -> None:
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return
    _validate_caldav_address(ip)


def _resolve_caldav_host_ips(host: str) -> list[ipaddress._BaseAddress]:
    addrs: list[ipaddress._BaseAddress] = []
    for family, _, _, _, sockaddr in socket.getaddrinfo(host, None):
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        try:
            addrs.append(ipaddress.ip_address(sockaddr[0].split("%", 1)[0]))
        except ValueError:
            continue
    return addrs


def _validate_caldav_hostname(host: str) -> None:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return
    except ValueError:
        pass
    try:
        addrs = _resolve_caldav_host_ips(host)
    except OSError:
        raise ValueError("CalDAV URL host does not resolve")
    if not addrs:
        raise ValueError("CalDAV URL host does not resolve")
    for addr in addrs:
        _validate_caldav_address(addr)


def validate_caldav_url(raw_url: str) -> str:
    """Validate + normalize user CalDAV URL before server-side use."""
    url = (raw_url if isinstance(raw_url, str) else "").strip()
    if not url:
        raise ValueError("CalDAV URL is required")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("CalDAV URL must start with http:// or https://")
    if not parsed.hostname:
        raise ValueError("CalDAV URL must include a host")
    if parsed.username or parsed.password:
        raise ValueError("Put CalDAV credentials in the username/password fields, not the URL")
    if parsed.fragment:
        raise ValueError("CalDAV URL fragments are not allowed")
    try:
        parsed.port
    except ValueError:
        raise ValueError("CalDAV URL has an invalid port")
    host = (parsed.hostname or "").lower()
    if host in _BLOCKED_HOSTS or host.endswith(".localhost"):
        raise ValueError("CalDAV URL host is not allowed")
    _validate_caldav_ip(host)
    _validate_caldav_hostname(host)
    return urlunparse(parsed._replace(fragment="")).rstrip("/")


def _event_etag(obj) -> str:
    """Best-effort ETag from python-caldav resource."""
    try:
        etag = getattr(obj, "etag", None)
        if callable(etag):
            etag = etag()
        return str(etag or "")
    except Exception:
        return ""


def _stable_cal_id(remote_url: str, owner: str = "", account_id: str = "") -> str:
    """Stable local calendar id, scoped to owner + account (no PK collision)."""
    key = f"{owner}\n{account_id}\n{remote_url}"
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return f"caldav-{h}"


def _to_utc_naive(dt):
    """To naive UTC (row flagged is_utc). All-day dates widened to datetime."""
    if isinstance(dt, datetime):
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).replace(tzinfo=None), False
        return dt, False
    return datetime(dt.year, dt.month, dt.day), True


def local_event_uid(calendar_id: str, source_uid: str) -> str:
    """VEVENT row id, scoped to calendar (no PK collision)."""
    return hashlib.sha256(f"{calendar_id}\n{source_uid}".encode("utf-8")).hexdigest()[:32]


def occurrence_key(value) -> str:
    """Occurrence key matching ``_expand_rrule`` exdate keys."""
    if isinstance(value, datetime):
        naive, _ = _to_utc_naive(value)
        return naive.strftime("%Y-%m-%dT%H:%M")
    return value.strftime("%Y-%m-%d")


def exdate_keys(comp) -> list[str]:
    """VEVENT EXDATEs as occurrence keys."""
    raw = comp.get("exdate")
    if raw is None:
        return []
    keys = []
    for item in raw if isinstance(raw, list) else [raw]:
        for entry in getattr(item, "dts", None) or []:
            try:
                keys.append(occurrence_key(entry.dt))
            except Exception:
                continue
    return keys


def recurrence_key(comp) -> str | None:
    """Overridden instance's original start (RECURRENCE-ID), or None."""
    rid = comp.get("recurrence-id")
    if rid is None:
        return None
    try:
        return occurrence_key(rid.dt)
    except Exception:
        return None


def tzid_of(prop) -> str | None:
    """IANA zone of zoned DTSTART (repeats expand in it), else None."""
    from zoneinfo import ZoneInfo
    dt = getattr(prop, "dt", None)
    if not isinstance(dt, datetime) or dt.tzinfo is None:
        return None
    params = getattr(prop, "params", None) or {}
    for name in (getattr(dt.tzinfo, "key", None), getattr(dt.tzinfo, "zone", None), params.get("TZID")):
        if not name or str(name).upper() in {"UTC", "Z", "ETC/UTC"}:
            continue
        try:
            ZoneInfo(str(name))
            return str(name)
        except Exception:
            continue
    return None


def _find_existing_event(db, pending, source_uid, calendar_id, known=None):
    """Event to update in THIS calendar, by ``source_uid``. ``known`` = the calendar's rows by ``source_uid``,
    loaded once per pass (was one query per VEVENT)."""
    from core.database import CalendarEvent
    if known is not None:
        return pending.get(source_uid) or known.get(source_uid)
    return pending.get(source_uid) or db.query(CalendarEvent).filter(
        CalendarEvent.source_uid == source_uid,
        CalendarEvent.calendar_id == calendar_id,
    ).first()


def _events_by_source_uid(db, calendar_id) -> dict:
    """``{source_uid: event}`` of one calendar (first row wins, as ``.first()``)."""
    from core.database import CalendarEvent
    known: dict = {}
    for ev in db.query(CalendarEvent).filter(CalendarEvent.calendar_id == calendar_id):
        known.setdefault(ev.source_uid, ev)
    return known


def _google_caldav_events_url(url: str) -> str | None:
    """Google CalDAV principal URL -> event-collection URL, else None."""
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    path = parts.path.rstrip("/")
    if not path.endswith("/user"):
        return None
    is_google = (
        host.endswith("googleusercontent.com")
        or (host in ("www.google.com", "google.com") and "/calendar/dav/" in path)
    )
    if not is_google:
        return None
    new_path = path[: -len("/user")] + "/events"
    return urlunparse(parts._replace(path=new_path))


def _open_url_as_calendar(client, url: str):
    """Open ``url`` as single calendar (Google principal mapped to events URL)."""
    target = _google_caldav_events_url(url) or url
    return client.calendar(url=target)


def _build_dav_client(url: str, username: str, password: str):
    """CalDAV client with redirects disabled.

    SSRF: URL check vets initial host only; a 3xx could reach private space.
    """
    import caldav

    client = caldav.DAVClient(url=url, username=username, password=password)
    client.session.max_redirects = 0
    return client


def _should_prune_window(seen_uids: set, parse_failed: bool) -> bool:
    """Prune only on clean read; parse failure = incomplete ``seen_uids``."""
    return not parse_failed


_PARSED: dict = {}


class _ParseFailed(Exception):
    """Calendar object data not iCalendar (other errors fail the whole calendar, as before)."""


def _data_digest(data) -> str:
    raw = data if isinstance(data, (bytes, bytearray)) else str(data or "").encode("utf-8", "surrogateescape")
    return hashlib.sha256(raw).hexdigest()


def _parse_vevents(data) -> tuple:
    """One calendar object's VEVENTs -> ([(vevent uid, recurrence key, source uid, fields or None without
    DTSTART)], cacheable). Pure function of ``data``; not cacheable when a VEVENT has no UID (a fresh one is
    made per pass). ``_ParseFailed`` on unparsable data."""
    from icalendar import Calendar as iCal
    from src.tasks.routes.calendar import _ensure_positive_duration
    try:
        ical = iCal.from_ical(data)
    except Exception as e:
        raise _ParseFailed(e) from e
    entries = []
    cacheable = True
    for comp in ical.walk():
        if comp.name != "VEVENT":
            continue
        vevent_uid = str(comp.get("uid", ""))
        if not vevent_uid:
            vevent_uid, cacheable = str(uuid.uuid4()), False
        rid_key = recurrence_key(comp)
        source_uid = f"{vevent_uid}::{rid_key}" if rid_key else vevent_uid
        dtstart_p = comp.get("dtstart")
        if not dtstart_p:
            entries.append((vevent_uid, rid_key, source_uid, None))
            continue
        start_dt, all_day = _to_utc_naive(dtstart_p.dt)
        dtend_p = comp.get("dtend")
        if dtend_p:
            end_dt, _ = _to_utc_naive(dtend_p.dt)
        elif all_day:
            end_dt = start_dt + timedelta(days=1)
        else:
            end_dt = start_dt + timedelta(hours=1)
        end_dt = _ensure_positive_duration(start_dt, end_dt, all_day)
        row_is_utc = not all_day and isinstance(dtstart_p.dt, datetime) and dtstart_p.dt.tzinfo is not None
        rrule = comp.get("rrule").to_ical().decode() if comp.get("rrule") and not rid_key else ""
        entries.append((vevent_uid, rid_key, source_uid, dict(
            summary=str(comp.get("summary", "")), description=str(comp.get("description", "")),
            location=str(comp.get("location", "")),
            dtstart=start_dt, dtend=end_dt, all_day=all_day, is_utc=row_is_utc,
            rrule=rrule, tzid=tzid_of(dtstart_p) if row_is_utc else None,
            recurrence_exdates=json.dumps(sorted(set(exdate_keys(comp)))) if rrule else "",
        )))
    return entries, cacheable


def _sync_blocking(owner: str, url: str, username: str, password: str, account_id: str = "") -> dict:
    """Blocking sync for threadpool. Returns {calendars, events, deleted, errors}."""
    from caldav.lib.error import AuthorizationError, NotFoundError
    from core.database import CalendarCal, CalendarEvent, SessionLocal
    from sqlalchemy import and_, or_

    result = {"calendars": 0, "events": 0, "deleted": 0, "errors": []}

    client = _build_dav_client(url, username, password)
    try:
        calendars = []
        try:
            principal = client.principal()
            calendars = principal.calendars()
        except (AuthorizationError, NotFoundError) as e:
            result["errors"].append(f"Discovery failed: {e}")
            return result
        except Exception as e:
            logger.info(f"CalDAV principal discovery failed, trying URL as calendar: {e}")
            try:
                calendars = [_open_url_as_calendar(client, url)]
            except Exception as e2:
                result["errors"].append(f"Could not open URL as calendar: {e2}")
                return result

        if not calendars:
            try:
                calendars = [_open_url_as_calendar(client, url)]
            except Exception as e:
                result["errors"].append(f"No calendars and URL fallback failed: {e}")
                return result

        start = datetime.utcnow() - timedelta(days=_LOOKBACK_DAYS)
        end = datetime.utcnow() + timedelta(days=_LOOKAHEAD_DAYS)

        with SessionLocal() as db:
            for remote_cal in calendars:
                try:
                    remote_url = str(remote_cal.url)
                    cal_id = _stable_cal_id(remote_url, owner=owner, account_id=account_id)
                    display_name = (remote_cal.name or "").strip() or "CalDAV"

                    local_cal = db.query(CalendarCal).filter(
                        CalendarCal.id == cal_id,
                        CalendarCal.owner == owner,
                    ).first()
                    if not local_cal:
                        local_cal = CalendarCal(
                            id=cal_id,
                            owner=owner,
                            name=display_name,
                            color="#5b8abf",
                            source="caldav",
                            account_id=account_id or None,
                            caldav_base_url=remote_url,
                        )
                        db.add(local_cal)
                        db.commit()
                    else:
                        changed = False
                        if local_cal.name != display_name:
                            local_cal.name = display_name
                            changed = True
                        if account_id and not local_cal.account_id:
                            local_cal.account_id = account_id
                            changed = True
                        if local_cal.caldav_base_url != remote_url:
                            local_cal.caldav_base_url = remote_url
                            changed = True
                        if changed:
                            db.commit()
                    result["calendars"] += 1

                    seen_uids = set()
                    pending: dict = {}
                    override_keys: dict = {}
                    parse_failed = False
                    try:
                        objs = remote_cal.date_search(start=start, end=end, expand=False)
                    except Exception as e:
                        result["errors"].append(f"{display_name}: date_search failed ({e})")
                        continue

                    known = _events_by_source_uid(db, local_cal.id)
                    parsed_before = _PARSED.get(local_cal.id) or {}
                    parsed_now: dict = {}
                    for obj in objs:
                        digest = _data_digest(obj.data)
                        entries = parsed_before.get(digest)
                        if entries is None:
                            try:
                                entries, cacheable = _parse_vevents(obj.data)
                            except _ParseFailed as e:
                                result["errors"].append(f"{display_name}: parse failed ({e})")
                                parse_failed = True
                                continue
                            if cacheable:
                                parsed_now[digest] = entries
                        else:
                            parsed_now[digest] = entries
                        href = str(getattr(obj, "url", "") or "") or None
                        etag = _event_etag(obj) or None

                        for vevent_uid, rid_key, source_uid, parsed in entries:
                            if rid_key:
                                override_keys.setdefault(vevent_uid, set()).add(rid_key)
                            if parsed is None:
                                existing = _find_existing_event(db, pending, source_uid, local_cal.id, known)
                                if existing is not None:
                                    seen_uids.add(existing.uid)
                                continue
                            fields = dict(parsed, remote_href=href, remote_etag=etag)

                            existing = _find_existing_event(db, pending, source_uid, local_cal.id, known)
                            if existing:
                                for key, value in fields.items():
                                    setattr(existing, key, value)
                                row = existing
                            else:
                                row = CalendarEvent(
                                    uid=local_event_uid(local_cal.id, source_uid),
                                    calendar_id=local_cal.id,
                                    source_uid=source_uid,
                                    **fields,
                                )
                                db.add(row)
                            pending[source_uid] = row
                            seen_uids.add(row.uid)
                            result["events"] += 1
                    _PARSED[local_cal.id] = parsed_now
                    for vevent_uid, keys in override_keys.items():
                        master = pending.get(vevent_uid)
                        if master is None or not master.rrule:
                            continue
                        try:
                            current = set(loads_or(master.recurrence_exdates, []))
                        except Exception:
                            current = set()
                        master.recurrence_exdates = json.dumps(sorted(current | keys))
                    db.commit()

                    if _should_prune_window(seen_uids, parse_failed):
                        stale = db.query(CalendarEvent).filter(
                            CalendarEvent.calendar_id == local_cal.id,
                            or_(
                                and_(CalendarEvent.dtstart >= start, CalendarEvent.dtstart <= end),
                                and_(CalendarEvent.rrule.isnot(None), CalendarEvent.rrule != ""),
                            ),
                            CalendarEvent.remote_href.isnot(None),
                            ~CalendarEvent.uid.in_(seen_uids) if seen_uids else CalendarEvent.uid.isnot(None),
                        ).all()
                        for ev in stale:
                            db.delete(ev)
                        result["deleted"] += len(stale)
                        db.commit()
                except Exception as e:
                    logger.exception("CalDAV sync failed for one calendar")
                    result["errors"].append(str(e)[:200])
                    db.rollback()

        return result
    finally:
        client.close()


def _load_caldav_accounts(owner: str) -> list:
    """Owner's CalDAV accounts; migrates legacy ``caldav`` key."""
    import uuid as _uuid
    from src.settings.routes.prefs import _load_for_user

    prefs = _load_for_user(owner) or {}
    if "caldav_accounts" in prefs:
        return list(prefs["caldav_accounts"] or [])
    legacy = prefs.get("caldav", {}) or {}
    if legacy.get("url"):
        accounts = [{
            "id": str(_uuid.uuid4()),
            "label": "CalDAV",
            "url": legacy["url"],
            "username": legacy.get("username", ""),
            "password": legacy.get("password", ""),
        }]
        prefs["caldav_accounts"] = accounts
        prefs.pop("caldav", None)
        try:
            import contextlib
            import src.settings.routes.prefs as _prefs_routes
            from src.settings.routes.prefs import _load_for_user, _save_for_user
            with getattr(_prefs_routes, "PREFS_LOCK", None) or contextlib.nullcontext():
                fresh = _load_for_user(owner) or {}
                fresh["caldav_accounts"] = accounts
                fresh.pop("caldav", None)
                _save_for_user(owner, fresh)
        except (ImportError, AttributeError):
            pass
        return accounts
    return []


async def sync_caldav(owner: str) -> dict:
    """Pull all ``owner`` CalDAV accounts. Returns counts + per-account errors."""
    from core.secret_storage import decrypt

    accounts = _load_caldav_accounts(owner)
    if not accounts:
        return {
            "calendars": 0, "events": 0, "deleted": 0,
            "errors": ["CalDAV is not configured"],
        }

    totals: dict = {"calendars": 0, "events": 0, "deleted": 0, "errors": []}
    for acc in accounts:
        url = (acc.get("url") or "").strip()
        user = (acc.get("username") or "").strip()
        pw = acc.get("password") or ""
        account_id = acc.get("id") or ""
        label = acc.get("label") or url or account_id
        try:
            pw = decrypt(pw)
        except Exception:
            pass
        if not (url and user and pw):
            totals["errors"].append(f"{label}: missing URL, username, or password")
            continue
        try:
            url = validate_caldav_url(url)
            result = await asyncio.to_thread(_sync_blocking, owner, url, user, pw, account_id)
        except ValueError as e:
            result = {"calendars": 0, "events": 0, "deleted": 0, "errors": [str(e)]}
        except Exception as e:
            logger.exception("CalDAV sync raised for account %s", label)
            result = {"calendars": 0, "events": 0, "deleted": 0, "errors": [str(e)[:200]]}
        totals["calendars"] += result.get("calendars", 0)
        totals["events"] += result.get("events", 0)
        totals["deleted"] += result.get("deleted", 0)
        for err in result.get("errors", []):
            totals["errors"].append(f"{label}: {err}")
    return totals


def caldav_owners() -> list[str]:
    """Owners with a synced CalDAV calendar."""
    from core.database import CalendarCal, SessionLocal
    with SessionLocal() as db:
        rows = db.query(CalendarCal.owner).filter(CalendarCal.source == "caldav").distinct().all()
    return sorted({r[0] for r in rows if r[0] is not None})


async def caldav_pull_loop(interval: float | None = None) -> None:
    """Periodic pull of all subscribed calendars. Never raises."""
    from src.constants import CALDAV_PULL_INTERVAL_SECONDS
    wait = interval or CALDAV_PULL_INTERVAL_SECONDS
    while True:
        try:
            for owner in await asyncio.to_thread(caldav_owners):
                try:
                    result = await sync_caldav(owner)
                    if result.get("errors"):
                        logger.info("CalDAV pull for %s: %s", owner, "; ".join(result["errors"])[:300])
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.warning("CalDAV pull failed for %s", owner, exc_info=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("CalDAV pull loop error", exc_info=True)
        await asyncio.sleep(wait)
