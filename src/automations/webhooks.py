"""Outgoing webhooks: HTTP POST on events."""

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import ssl
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

import httpx

from core import private_chats
from core.database import SessionLocal, Webhook
from src.trust.net_class import is_blocked_ip, ssrf_blocked
from core.pinned_http import PinnedAsyncTransport

logger = logging.getLogger(__name__)

ALLOWED_EVENTS = frozenset({
    "session.created",
    "chat.completed",
    "chat.message",
    "webhook.test",
})

def _utcnow() -> datetime:
    """Naive UTC for existing DB columns, without utcnow()."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _resolve_hostname_ips(hostname: str) -> list:
    """All A/AAAA records; empty on failure."""
    import socket
    try:
        infos = socket.getaddrinfo(hostname, None)
    except Exception:
        return []
    out = []
    for info in infos:
        sockaddr = info[4]
        try:
            out.append(ipaddress.ip_address(sockaddr[0]))
        except ValueError:
            continue
    return out


def _is_private_url(url: str) -> bool:
    """True if URL points at private/internal address.
    Resolves DNS (unresolvable fails closed); rechecked at delivery vs rebinding.
    """
    try:
        return ssrf_blocked(urlparse(url).hostname, _resolve_hostname_ips)
    except ValueError:
        return True


def validate_webhook_url(url: str) -> str:
    """Validate + normalize webhook URL. ValueError if invalid."""
    url = url.strip()
    if len(url) > 2048:
        raise ValueError("URL too long (max 2048 characters)")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("URL must use http or https")
    if not parsed.hostname:
        raise ValueError("URL must have a hostname")
    if _is_private_url(url):
        raise ValueError("URL must not point to private/internal addresses")
    return url


def _validated_public_ips(url: str) -> list:
    """Host IPs for *url*; ValueError if any private. Callers pin connect (no rebinding)."""
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").strip()
    if not hostname:
        raise ValueError("URL must have a hostname")
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        if is_blocked_ip(literal):
            raise ValueError("URL must not point to private/internal addresses")
        return [literal]
    addrs = _resolve_hostname_ips(hostname)
    if not addrs or any(is_blocked_ip(a) for a in addrs):
        raise ValueError("URL must not point to private/internal addresses")
    return addrs


def validate_events(events_str: str) -> str:
    """Validate comma-separated event names. Returns cleaned string."""
    events = [e.strip() for e in events_str.split(",") if e.strip()]
    if not events:
        raise ValueError("At least one event is required")
    invalid = set(events) - ALLOWED_EVENTS
    if invalid:
        raise ValueError(f"Invalid events: {', '.join(sorted(invalid))}. Allowed: {', '.join(sorted(ALLOWED_EVENTS - {'webhook.test'}))}")
    return ",".join(events)


_IP_CANDIDATE = re.compile(
    r'\[[^\[\]\s]*\](?::\d+)?'
    r'|(?<![\w.:%])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,}'
    r'(?:(?:\.[0-9]{1,3}){3})?(?:%[0-9A-Za-z._-]+)?'
)


def _redact_ip_candidate(match: re.Match) -> str:
    """Redact candidate stdlib confirms is an IP."""
    token = match.group(0)
    bracketed = token.startswith('[')
    candidate = token
    if bracketed:
        candidate = candidate[1:candidate.index(']')]
    candidate = candidate.split('%', 1)[0]
    if candidate.endswith(':') and not candidate.endswith('::'):
        candidate = candidate[:-1]
    try:
        addr = ipaddress.ip_address(candidate)
    except ValueError:
        return token
    if bracketed or isinstance(addr, ipaddress.IPv6Address):
        return '[redacted]'
    return token


def sanitize_error(error: str, max_len: int = 200) -> str:
    """Strip sensitive details from error messages."""
    cleaned = _IP_CANDIDATE.sub(_redact_ip_candidate, error)
    cleaned = re.sub(r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(:\d+)?', '[redacted]', cleaned)
    cleaned = re.sub(r'https?://[^\s/]+', '[redacted-url]', cleaned)
    return cleaned[:max_len]


class WebhookManager:
    def __init__(self):
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._bg_tasks: set = set()

    def _spawn_tracked(self, coro):
        """Schedule coro, held until done so GC can't drop it."""
        from core.off_loop import spawn
        return spawn(coro, keep=self._bg_tasks)

    def set_loop(self, loop: asyncio.AbstractEventLoop):
        self._loop = loop

    def fire_and_forget(self, event: str, payload: dict):
        """Schedule fire from sync or async context. Never blocks."""
        if event not in ALLOWED_EVENTS or private_chats.private_work(payload.get("session_id")):
            return
        try:
            asyncio.get_running_loop()
            self._spawn_tracked(self.fire(event, payload))
        except RuntimeError:
            if self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(self.fire(event, payload), self._loop)

    async def fire(self, event: str, payload: dict):
        """Fire webhooks matching event."""
        if event not in ALLOWED_EVENTS:
            return
        with SessionLocal() as db:
            webhooks = db.query(Webhook).filter(Webhook.is_active == True).all()
            matching = [w for w in webhooks if event in w.events.split(",")]

        for wh in matching:
            self._spawn_tracked(self._deliver(wh.id, wh.url, wh.secret or None, event, payload))

    async def deliver_test(self, webhook_id: str, url: str, secret: Optional[str]):
        """Test-webhook route entry."""
        await self._deliver(webhook_id, url, secret or None, "webhook.test", {"message": "Test ping from Outis"})

    async def _send_request(self, url: str, body: str, headers: dict,
                            ip: ipaddress._BaseAddress) -> httpx.Response:
        """POST *body* to *url*, connect pinned to *ip*; redirects off. Test seam."""
        transport = PinnedAsyncTransport([ip], ssl_context=ssl.create_default_context())
        async with httpx.AsyncClient(
            timeout=10, follow_redirects=False, transport=transport,
        ) as client:
            return await client.post(url, content=body, headers=headers)

    async def _deliver(self, webhook_id: str, url: str, secret: Optional[str], event: str, payload: dict):
        """Internal delivery; outside callers use deliver_test."""
        try:
            validate_webhook_url(url)
            pinned_ips = _validated_public_ips(url)
        except ValueError as e:
            logger.warning(f"Webhook {webhook_id} has invalid URL, skipping: {e}")
            return

        body = json.dumps({"event": event, "timestamp": _utcnow().isoformat(), "data": payload})
        headers = {
            "Content-Type": "application/json",
            "X-Outis-Event": event,
            "User-Agent": "Outis-Webhook/1.0",
        }
        if secret:
            sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
            headers["X-Outis-Signature"] = sig
        from src.constants import LEGACY_WEBHOOK_HEADERS
        for _new, _old in LEGACY_WEBHOOK_HEADERS.items():
            if _new in headers:
                headers[_old] = headers[_new]

        with SessionLocal() as db:
            try:
                resp = await self._send_request(url, body, headers, pinned_ips[0])
                db.query(Webhook).filter(Webhook.id == webhook_id).update({
                    "last_triggered_at": _utcnow(),
                    "last_status_code": resp.status_code,
                    "last_error": None,
                })
                db.commit()
            except Exception as e:
                logger.warning(f"Webhook delivery failed for {webhook_id}")
                try:
                    db.query(Webhook).filter(Webhook.id == webhook_id).update({
                        "last_triggered_at": _utcnow(),
                        "last_status_code": None,
                        "last_error": sanitize_error(str(e)),
                    })
                    db.commit()
                except Exception:
                    db.rollback()

    async def close(self):
        return None
