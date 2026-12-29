"""The one notification sender."""
from __future__ import annotations

import asyncio
from src.constants import MAIL_ORIGIN
import json
import logging
import os
import re
import uuid
from typing import Any, Iterable

from src.constants import NOTIFY_CHANNELS, NOTIFY_PRIVATE_DATA_KEYS, NOTIFY_SOURCES, NOTIFY_TEXT_MAX_CHARS

logger = logging.getLogger(__name__)

WEBHOOK_PRESET_TEMPLATES = {
    "discord_webhook": '{"embeds": [{"title": "{{title}}", "description": "{{message}}", "color": 5793266}]}',
}
_PENDING: set = set()
CHAT_WORK_SOURCES = ("waiting_for_you", "turn_done", "background_work", "goal")
CLIP_MARKER = "\n\n[... cut here: {n} more characters; the full text is in Outis]"


def clip_body(body: Any, limit: int = NOTIFY_TEXT_MAX_CHARS) -> str:
    """``body`` within ``limit`` chars, marked when cut."""
    text = str(body or "")
    if len(text) <= limit:
        return text
    marker = CLIP_MARKER.format(n=len(text))
    keep = max(0, limit - len(marker))
    return text[:keep].rstrip() + CLIP_MARKER.format(n=len(text) - keep)


def clip_title(text: Any, limit: int = 200) -> str:
    """One-line title within ``limit``: cut on a word boundary, ends with an ellipsis."""
    from core.text_clip import clip
    return clip(text or "", limit, word=True, flat=True)


_OPEN_LINK = re.compile(r"^#(open=|automation-|research-|email=)")
_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MD_MARK = re.compile(r"(\*\*|__|`+|~~)")
_MD_HEAD = re.compile(r"^\s{0,3}(#{1,6}\s+|>\s?)")
_MD_BULLET = re.compile(r"^\s*([-*+]|\d+[.)])\s+")
_MD_RULE = re.compile(r"^\s*([-*_]\s*){3,}$")


def summary_text(text: Any, limit: int | None = None, lines: int | None = None) -> str:
    """Short notification text, ``lines`` / ``limit`` capped."""
    from src.constants import NOTIFY_SUMMARY_CHARS, NOTIFY_SUMMARY_LINES
    limit = int(limit or NOTIFY_SUMMARY_CHARS)
    lines = int(lines or NOTIFY_SUMMARY_LINES)
    raw = str(text or "")
    try:
        from src.models.thinking_normalize import split
        raw = str(split(raw).get("content") or "")
    except Exception:
        pass
    rows = []
    for line in raw.replace("\r", "").split("\n"):
        if _MD_RULE.match(line):
            continue
        bullet = bool(_MD_BULLET.match(line))
        line = _MD_BULLET.sub("", _MD_HEAD.sub("", line))
        line = " ".join(_MD_MARK.sub("", _MD_LINK.sub(r"\1", line)).split())
        if line:
            rows.append(("- " if bullet else "") + line)
    out: list[str] = []
    used = 0
    more = False
    for i, line in enumerate(rows):
        room = limit - used - (1 if out else 0)
        if len(out) >= lines or room <= 0:
            more = True
            break
        if len(line) > room:
            cut = line[:room]
            if " " in cut[max(1, room // 2):]:
                cut = cut[:cut.rstrip().rfind(" ")]
            cut = cut.rstrip(" ,;:-")
            if cut:
                out.append(cut)
            more = True
            break
        out.append(line)
        used += len(line) + (1 if len(out) > 1 else 0)
    summary = "\n".join(out)
    if more:
        summary = summary.rstrip(" .") + "…" if summary else "…"
    return summary


def webhook_targets(integrations: list | None = None) -> list[dict]:
    """Webhook targets: enabled, base URL."""
    if integrations is None:
        from src.integrations.store import load_integrations
        integrations = load_integrations()
    return [i for i in integrations if i.get("base_url") and i.get("enabled", True) is not False]


def webhook_has_template(intg: dict, settings: dict) -> bool:
    """Payload for ``intg``: saved template, else preset's."""
    return bool(str(settings.get("notify_webhook_payload_template") or "").strip()
                or WEBHOOK_PRESET_TEMPLATES.get(intg.get("preset", "")))


def _settings(override: dict | None = None) -> dict:
    from src.settings.store import load_settings
    return {**load_settings(), **(override or {})}


def enabled_channels(settings: dict | None = None) -> list[str]:
    """Channels picked in Settings, fixed order."""
    raw = (settings if settings is not None else _settings()).get("notify_channels")
    picked = set(raw) if isinstance(raw, (list, tuple, set)) else set()
    return [c for c in NOTIFY_CHANNELS if c in picked]


def app_quiet(owner: str | None, settings: dict | None = None) -> bool:
    """App item ``quiet`` while owner's desktop focused."""
    if not owner:
        return False
    if bool((settings if settings is not None else _settings()).get("notify_phone_when_desktop_active", False)):
        return False
    try:
        from src.notify import desktop_presence
        return desktop_presence.is_present(owner)
    except Exception:
        return False


def web_shows(automation_id: str | None, kind: str | None = None) -> bool:
    """A focused web window shows every web entry (the inbox lists the feed, its Needs you section the waiting
    kinds and alerts), so desktop presence quiets the phone for all of them."""
    return True


def ticktick_connected(owner: str | None) -> bool:
    if not owner:
        return False
    try:
        from src.integrations.ticktick.sync import has_token
        return bool(has_token(owner))
    except Exception:
        return False


def source_default(source: str):
    """Unsaved switch: "auto" reminders, routine success pings off (NOTIFY_SOURCES_DEFAULT_OFF), else on."""
    from src.constants import NOTIFY_SOURCES_DEFAULT_OFF
    if source == "reminders":
        return "auto"
    return source not in NOTIFY_SOURCES_DEFAULT_OFF


def source_enabled(source: str, *, owner: str | None = None, settings: dict | None = None,
                   ticktick: bool | None = None) -> bool:
    """Whether ``source``'s box ticked; "auto" reminders = on unless TickTick connected."""
    sources = (settings if settings is not None else _settings()).get("notify_sources")
    default = source_default(source)
    value = sources.get(source, default) if isinstance(sources, dict) else default
    if value == "auto":
        connected = ticktick if ticktick is not None else ticktick_connected(owner)
        return not connected
    return bool(value)


def _shared_channels_ok(owner: str) -> bool:
    try:
        from src.automations.tool_families import owner_may_use_shared_channels
        return bool(owner_may_use_shared_channels(owner))
    except Exception:
        return False


def clean_channels(value) -> list[str]:
    """Settings check for ``notify_channels``. Raises ValueError."""
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise ValueError("notify_channels must be a list of channel names")
    unknown = [v for v in value if v not in NOTIFY_CHANNELS]
    if unknown:
        raise ValueError(f"Unknown notification channel {unknown[0]!r}; one of {', '.join(NOTIFY_CHANNELS)}")
    return [c for c in NOTIFY_CHANNELS if c in value]


def clean_sources(value) -> dict:
    """Settings check for ``notify_sources``. Raises ValueError."""
    if not isinstance(value, dict):
        raise ValueError("notify_sources must be an object of source: true/false")
    out = {}
    for key, flag in value.items():
        if key not in NOTIFY_SOURCES:
            raise ValueError(f"Unknown notification source {key!r}")
        if flag == "auto" and key == "reminders":
            out[key] = "auto"
        elif isinstance(flag, bool):
            out[key] = flag
        else:
            raise ValueError(f"notify_sources.{key} must be true or false")
    return out


def _outbound_ok(url: str) -> tuple[bool, str]:
    from src.trust.url_safety import check_outbound_url
    block_private = os.getenv("REMINDER_WEBHOOK_BLOCK_PRIVATE_IPS", "false").lower() == "true"
    return check_outbound_url(url, block_private=block_private)


def _email_config(owner: str, account_id: str | None) -> dict:
    """Sender account: picked one, else owner's first SMTP-ready."""
    from src.mail.routes import _get_email_config, _smtp_ready
    cfg = _get_email_config(account_id=account_id, owner=owner or "")
    if _smtp_ready(cfg):
        return cfg
    try:
        from core.database import SessionLocal, EmailAccount
        from sqlalchemy import and_, or_
        with SessionLocal() as db:
            q = db.query(EmailAccount).filter(EmailAccount.enabled == True)  # noqa: E712
            if owner:
                unowned = or_(EmailAccount.owner == None, EmailAccount.owner == "")  # noqa: E711
                same_mailbox = or_(EmailAccount.imap_user == owner, EmailAccount.from_address == owner)
                q = q.filter(or_(EmailAccount.owner == owner, and_(unowned, same_mailbox)))
            for row in q.order_by(EmailAccount.is_default.desc(), EmailAccount.created_at.asc()).all():
                trial = _get_email_config(account_id=row.id, owner=owner or "")
                if _smtp_ready(trial):
                    return trial
    except Exception:
        logger.debug("notification SMTP fallback lookup failed", exc_info=True)
    return cfg


async def _send_email(title: str, body: str, *, owner: str, source: str, ref: str, settings: dict,
                      pictures: list | None = None, **_kw) -> tuple[bool, str]:
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    from email.utils import formatdate
    from src.ui.branding import BRAND_NAME
    account_id = str(settings.get("notify_email_account_id") or "").strip() or None
    cfg = await asyncio.to_thread(_email_config, owner, account_id)
    from_addr = (cfg.get("from_address") or cfg.get("smtp_user") or "").strip()
    recipient = str(settings.get("notify_email_to") or "").strip() or from_addr
    missing = [label for label, ok in (
        ("SMTP host", cfg.get("smtp_host")), ("SMTP user", cfg.get("smtp_user")),
        ("SMTP credentials", cfg.get("smtp_password") or cfg.get("oauth_provider")),
        ("from address", from_addr), ("recipient", recipient)) if not ok]
    if missing:
        return False, "Missing " + ", ".join(missing)
    stills = await asyncio.to_thread(_email_stills, owner, pictures) if pictures else []
    msg = MIMEMultipart("mixed" if stills else "alternative")
    msg["From"] = from_addr
    msg["To"] = recipient
    msg["Subject"] = f"{title} ({BRAND_NAME})"
    msg["Date"] = formatdate(usegmt=True)
    msg["X-Outis-Origin"] = MAIL_ORIGIN
    msg["X-Outis-Kind"] = "reminder"
    msg["X-Outis-Source"] = source
    if ref:
        msg["X-Outis-Ref"] = str(ref)
    lines = _picture_lines(pictures, _kw.get("open_link") or "", skip=len(stills)) if pictures else ""
    msg.attach(MIMEText("\n\n".join(p for p in (title, body, lines) if p), "plain", "utf-8"))
    for data, mime, name in stills:
        from email.mime.image import MIMEImage
        part = MIMEImage(data, _subtype=mime.split("/", 1)[1])
        part.add_header("Content-Disposition", "inline", filename=name)
        msg.attach(part)

    def _smtp():
        from src.mail.route_helpers import _send_smtp_message
        _send_smtp_message(cfg, from_addr, [recipient], msg.as_string())
    await asyncio.to_thread(_smtp)
    return True, ""


async def _send_webhook(title: str, body: str, *, settings: dict, **_kw) -> tuple[bool, str]:
    import httpx
    from src.integrations.store import load_integrations
    intg_id = str(settings.get("notify_webhook_integration_id") or "").strip()
    if not intg_id:
        return False, "No webhook integration selected"
    intg = next((i for i in load_integrations() if i.get("id") == intg_id and i.get("base_url")), None)
    if not intg:
        return False, f"Integration {intg_id!r} not found or missing base URL"
    template = str(settings.get("notify_webhook_payload_template") or "").strip()
    template = template or WEBHOOK_PRESET_TEMPLATES.get(intg.get("preset", ""), "")
    if not template:
        return False, "No payload template configured"
    pictures = _kw.get("pictures")
    if pictures:
        body = "\n\n".join(p for p in (body, _picture_lines(pictures, _kw.get("open_link") or "")) if p)
    rendered = (template.replace("{{title}}", json.dumps(title or "")[1:-1])
                .replace("{{message}}", json.dumps(clip_body(body or title or ""))[1:-1]))
    headers = {"Content-Type": "application/json"}
    api_key = intg.get("api_key", "")
    auth_type = (intg.get("auth_type") or "none").lower()
    if api_key and auth_type == "bearer":
        headers["Authorization"] = f"Bearer {api_key}"
    elif api_key and auth_type == "header":
        headers[intg.get("auth_header") or "Authorization"] = api_key
    url = intg["base_url"].rstrip("/")
    ok, reason = _outbound_ok(url)
    if not ok:
        return False, f"Webhook URL rejected: {reason}"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(url, content=rendered.encode(), headers=headers)
    if not resp.is_success:
        return False, f"Webhook returned HTTP {resp.status_code}"
    return True, ""


def _email_stills(owner: str, pictures: list) -> list:
    from src.messages import attachments as msg_attach
    out = []
    for item in pictures:
        got = msg_attach.still_bytes(owner, item)
        if got is None:
            break
        out.append(got)
    return out


def _picture_lines(pictures: list, link: str, skip: int = 0) -> str:
    from src.messages import attachments as msg_attach
    return msg_attach.link_lines(list(pictures)[skip:], link)


_SENDERS = {"email": _send_email, "webhook": _send_webhook}


async def _run(channel: str, title: str, body: str, **kw) -> tuple[bool, str]:
    try:
        result = await _SENDERS[channel](title, body, **kw)
        if isinstance(result, tuple):
            return bool(result[0]), str(result[1] or "") if len(result) > 1 else ""
        return bool(result), ""
    except Exception as exc:
        logger.warning("Notification to %s failed: %s", channel, exc)
        return False, str(exc) or exc.__class__.__name__


def _delivery_line(sent: list[str], errors: dict) -> str:
    parts = []
    if sent:
        parts.append("Sent to " + ", ".join(sent) + ".")
    if errors:
        parts.append("Not sent: " + "; ".join(f"{c} ({e})" for c, e in errors.items()) + ".")
    return " ".join(parts)


def _log(*, owner, title: str, source: str, status: str, body: str) -> None:
    try:
        from core.database import SessionLocal, NotificationLog
        with SessionLocal() as db:
            db.add(NotificationLog(id=uuid.uuid4().hex, owner=owner or None, automation_name=clip_title(title) or "Outis",
                                   automation_id=f"notify:{source}", status=status, body=body[:2000]))
            db.commit()
    except Exception:
        logger.warning("Could not write the notification log", exc_info=True)


def prune_logs(days: int | None = None, now=None) -> int:
    """Delete notification_logs rows older than NOTIFICATION_LOG_KEEP_DAYS (all owners; housekeeping Trash step).
    Returns count."""
    from datetime import timedelta
    from core.database import NotificationLog, SessionLocal, utcnow_naive
    from src.constants import NOTIFICATION_LOG_KEEP_DAYS
    days = NOTIFICATION_LOG_KEEP_DAYS if days is None else int(days)
    if days <= 0:
        return 0
    cutoff = (now or utcnow_naive()) - timedelta(days=days)
    with SessionLocal() as db:
        n = db.query(NotificationLog).filter(NotificationLog.timestamp < cutoff).delete(synchronize_session=False)
        db.commit()
    return int(n or 0)


def _of_parked_chat(link: Any) -> bool:
    """The entry opens an archived / trashed chat, or a chat of such a project: its work is on hold."""
    from src.agent import autonomy
    from src.notify.feed import chat_of
    sid = chat_of(str(link or ""))
    return bool(sid) and autonomy.held(autonomy.chat_usable(sid))


PRIVATE_BODY = "Its text is not in this notice. Open the chat to see it."
_PRIVATE_TITLE = {"waiting_for_you": "waits for you", "approvals": "waits for you", "turn_done": "turn finished",
                  "plan_changes": "waits for you"}


def _of_private_chat(chat: Any, link: Any) -> bool:
    from core import private_chats
    from src.notify.feed import chat_of
    return private_chats.private_work(chat, chat_of(str(link or "")))


async def notify(source: str, title: str, body: str = "", *, owner: str | None = None,
                 priority: str = "default", tags: str = "", ref: str = "",
                 channels: Iterable[str] | None = None, exclude: Iterable[str] = (),
                 force: bool = False, settings_override: dict | None = None, open: str = "",
                 kind: str = "", feed_id: int | None = None, data: dict | None = None,
                 loud: bool = False, attachments: list | None = None, chat: str = "") -> dict[str, Any]:
    """Send one notification from ``source`` to picked channels. Never raises; returns {"source", "skipped",
    "sent", "errors", "delivered", "feed_id"}. ``loud`` = never quiet (a deadline waits on the user).
    ``attachments``: picture items (src/messages/attachments.py): email attaches stills, webhook gets link
    lines, browser / app entries carry them in ``data.attachments`` (the app shows the first as the
    notification's picture). ``chat``: the chat it is about, when ``open`` leads elsewhere."""
    if _of_private_chat(chat, open):
        title, body, attachments = f"Nobody chat: {_PRIVATE_TITLE.get(source, 'news')}", PRIVATE_BODY, None
        data = {k: v for k, v in (data or {}).items() if k in NOTIFY_PRIVATE_DATA_KEYS} or None
    if source in CHAT_WORK_SOURCES and await asyncio.to_thread(_of_parked_chat, open):
        return {"source": source, "skipped": True, "sent": [], "errors": {}, "delivered": False, "feed_id": feed_id}
    settings = _settings(settings_override)
    title = clip_title(title) or NOTIFY_SOURCES.get(source, "Notification")
    body = str(body or "").strip()
    out: dict[str, Any] = {"source": source, "skipped": False, "sent": [], "errors": {}, "delivered": False,
                           "feed_id": None}
    routine = False
    if not force and not source_enabled(source, owner=owner, settings=settings):
        from src.constants import NOTIFY_ROUTINE_SOURCES
        if source not in NOTIFY_ROUTINE_SOURCES or feed_id is not None:
            out["skipped"] = True
            return out
        routine = True
        out["routine"] = True
        data = {**(data or {}), "silent": True}
    picked = list(channels) if channels is not None else enabled_channels(settings)
    if routine:
        picked = ["browser"] if {"browser", "app"} & set(picked) else []
    skip = set(exclude)
    picked = [c for c in NOTIFY_CHANNELS if c in picked and c not in skip]
    push = [c for c in picked if c not in ("browser", "app")]
    if push and owner and not _shared_channels_ok(owner):
        push = []
    link = str(open or "") if _OPEN_LINK.match(str(open or "")) else ""
    want_app = "app" in picked
    quiet = want_app and not loud and app_quiet(owner, settings)
    scheduler = None
    in_feed = "browser" in picked or (want_app and feed_id is None)
    if in_feed:
        from src.automations.event_bus import get_automation_scheduler
        scheduler = get_automation_scheduler()
        if scheduler is None:
            if "browser" in picked:
                out["errors"]["browser"] = "The app is not running"
            if want_app:
                out["errors"]["app"] = "The app is not running"
    kw = dict(owner=owner or "", source=source, ref=ref, settings=settings, priority=priority, tags=tags)
    if attachments:
        from src.messages.attachments import card
        pictures = [a for a in attachments if isinstance(a, dict)]
        kw["pictures"] = pictures
        kw["open_link"] = link
        data = {**(data or {}), "attachments": card(pictures)}
    results = await asyncio.gather(*(_run(c, title, clip_body(body), **kw) for c in push))
    for channel, (ok, error) in zip(push, results):
        if ok:
            out["sent"].append(channel)
        else:
            out["errors"][channel] = error or "not sent"
    status = "error" if out["errors"] else "success"
    clients = [c for c in ("browser", "app") if c in picked and c not in out["errors"]]
    footer = _delivery_line(out["sent"] + clients, out["errors"])
    entry_id = None
    if scheduler is not None:
        try:
            extra = {"open": link} if link else {}
            if kind:
                extra["kind"] = kind
            entry_id = scheduler.add_notification(title, status, f"notify:{source}", owner=owner or None,
                                                  body=body or title, log_note=footer, source=source,
                                                  item_id=str(ref) if ref else None,
                                                  web="browser" in picked, app=want_app, data=data,
                                                  quiet=quiet and "browser" in picked
                                                  and web_shows(f"notify:{source}", kind), **extra)
            if "browser" in picked:
                out["sent"].append("browser")
        except Exception as exc:
            if "browser" in picked:
                out["errors"]["browser"] = str(exc) or exc.__class__.__name__
            if want_app:
                out["errors"]["app"] = str(exc) or exc.__class__.__name__
            scheduler = None
    if want_app and "app" not in out["errors"]:
        from src.notify import app_events, feed as notification_feed
        published = False
        if entry_id is not None:
            item = notification_feed.get(entry_id)
        else:
            item = notification_feed.get(feed_id)
            published = bool(item and item.get("app"))
            if item is not None and not published:
                item = notification_feed.mark_app(feed_id, kind=kind or None, data=data,
                                                  quiet=quiet and bool(item.get("web")) and web_shows(
                                                      item.get("automation_id"), kind or item.get("kind")))
        if item is not None:
            if not published:
                app_events.publish_item(item)
            out["sent"].append("app")
        else:
            out["errors"]["app"] = "No in-app entry to send"
            _log(owner=owner, title=title, source=source, status="error",
                 body=_delivery_line([], {"app": out["errors"]["app"]}))
    out["feed_id"] = entry_id if entry_id is not None else feed_id
    if scheduler is None and (push or clients):
        _log(owner=owner, title=title, source=source, status=status,
             body="\n\n".join(p for p in (body[:1500], footer) if p))
    out["delivered"] = bool(out["sent"])
    return out


def settle(owner: str | None, ref: str, *, chat: bool = False) -> list[int]:
    """What entries of ``ref`` (notify's ``ref`` = feed ``item_id``) asked is done (a question answered): they turn
    read, so no client toasts them late or on replay; phones drop theirs. ``chat``: ``ref`` is a chat put away, its
    work entries settle. Returns ids."""
    if not ref:
        return []
    from core.database import NotificationFeedItem, SessionLocal, utcnow_naive
    try:
        with SessionLocal() as db:
            rows = (db.query(NotificationFeedItem)
                    .filter(NotificationFeedItem.owner == (owner or None), NotificationFeedItem.read_at.is_(None),
                            *((NotificationFeedItem.chat_id == str(ref), NotificationFeedItem.source.in_(CHAT_WORK_SOURCES))
                              if chat else (NotificationFeedItem.item_id == str(ref)[:200],))).all())
            for r in rows:
                r.read_at = utcnow_naive()
            db.commit()
            ids = [int(r.id) for r in rows]
    except Exception:
        logger.debug("notifications of %s not settled", ref, exc_info=True)
        return []
    if ids:
        from src.notify import app_events
        app_events.publish(owner, "settled", {"ref": str(ref), "ids": [str(i) for i in ids]})
    return ids


def spawn(source: str, title: str, body: str = "", **kw) -> asyncio.Task | None:
    """:func:`notify` from sync code in app loop. No loop -> None."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        from core.off_loop import home_loop
        home = home_loop()
        if home is None:
            logger.debug("notification %s not sent: no event loop", source)
            return None
        asyncio.run_coroutine_threadsafe(notify(source, title, body, **kw), home)
        return None
    from core.off_loop import spawn
    return spawn(notify(source, title, body, **kw), keep=_PENDING, loop=loop)
