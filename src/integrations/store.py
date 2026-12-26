import ipaddress
import json
import os
import uuid
import logging
import re
from typing import Dict, List, Optional, Any
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from fastapi import HTTPException

from core.json_store import JsonStore, StoreCorrupt
from core.secret_storage import SecretKeyUnavailable, decrypt, encrypt, is_encrypted
from src.constants import INTEGRATIONS_FILE
from core.pinned_http import PinnedAsyncTransport

log = logging.getLogger(__name__)

DATA_FILE = INTEGRATIONS_FILE


INTEGRATION_PRESETS: Dict[str, Dict[str, Any]] = {
    "miniflux": {
        "name": "Miniflux",
        "auth_type": "header",
        "auth_header": "X-Auth-Token",
        "description": (
            "Miniflux RSS reader (v1 API). Key endpoints:\n"
            "  GET /v1/feeds — list all feeds\n"
            "  GET /v1/feeds/{id} — get feed details\n"
            "  POST /v1/feeds — create feed {\"feed_url\": \"...\", \"category_id\": N}\n"
            "  PUT /v1/feeds/{id} — update feed\n"
            "  DELETE /v1/feeds/{id} — delete feed\n"
            "  GET /v1/feeds/{id}/entries — list entries for feed\n"
            "  GET /v1/entries — list all entries (params: status, limit, order, direction, category_id)\n"
            "  GET /v1/entries/{id} — get single entry\n"
            "  PUT /v1/entries — update entries {\"entry_ids\": [...], \"status\": \"read|unread\"}\n"
            "  GET /v1/categories — list categories\n"
            "  POST /v1/categories — create category {\"title\": \"...\"}\n"
            "  GET /v1/feeds/{id}/icon — get feed icon\n"
            "  PUT /v1/entries/{id}/bookmark — toggle bookmark"
        ),
    },
    "gitea": {
        "name": "Gitea",
        "auth_type": "header",
        "auth_header": "Authorization",
        "description": (
            "Gitea git forge API (v1). Auth header value format: 'token YOUR_TOKEN'. Key endpoints:\n"
            "  GET /api/v1/repos/search — search repositories\n"
            "  GET /api/v1/repos/{owner}/{repo} — get repo details\n"
            "  GET /api/v1/repos/{owner}/{repo}/issues — list issues\n"
            "  POST /api/v1/repos/{owner}/{repo}/issues — create issue {\"title\": \"...\"}\n"
            "  GET /api/v1/repos/{owner}/{repo}/pulls — list pull requests\n"
            "  GET /api/v1/repos/{owner}/{repo}/commits — list commits\n"
            "  GET /api/v1/user/repos — list your repos\n"
            "  GET /api/v1/orgs — list organizations\n"
            "  GET /api/v1/repos/{owner}/{repo}/contents/{filepath} — get file content"
        ),
    },
    "linkding": {
        "name": "Linkding",
        "auth_type": "header",
        "auth_header": "Authorization",
        "description": (
            "Linkding bookmark manager API. Auth header value format: 'Token YOUR_TOKEN'. Key endpoints:\n"
            "  GET /api/bookmarks/ — list bookmarks (params: q, limit, offset)\n"
            "  GET /api/bookmarks/{id}/ — get bookmark\n"
            "  POST /api/bookmarks/ — create bookmark {\"url\": \"...\", \"title\": \"...\", \"tag_names\": [...]}\n"
            "  PUT /api/bookmarks/{id}/ — update bookmark\n"
            "  DELETE /api/bookmarks/{id}/ — delete bookmark\n"
            "  GET /api/bookmarks/archived/ — list archived bookmarks\n"
            "  GET /api/tags/ — list tags"
        ),
    },
    "homeassistant": {
        "name": "Home Assistant",
        "auth_type": "bearer",
        "description": (
            "Home Assistant smart home API. Key endpoints:\n"
            "  GET /api/ — API status check\n"
            "  GET /api/states — list all entity states\n"
            "  GET /api/states/{entity_id} — get state of entity\n"
            "  POST /api/states/{entity_id} — update entity state\n"
            "  POST /api/services/{domain}/{service} — call service (e.g. light/turn_on)\n"
            "  GET /api/history/period/{timestamp} — get state history\n"
            "  GET /api/logbook/{timestamp} — get logbook entries\n"
            "  POST /api/events/{event_type} — fire event\n"
            "  GET /api/config — get configuration"
        ),
    },
    "discord_webhook": {
        "name": "Discord Webhook",
        "auth_type": "none",
        "description": (
            "Discord Incoming Webhook. Paste the full webhook URL (including the token) as the Base URL.\n"
            "To get a URL: Discord server -> Server Settings -> Integrations -> Webhooks -> New Webhook -> Copy Webhook URL.\n"
            "The secret is embedded in the URL — leave auth type as None.\n\n"
            "Use this integration as the target in Settings > Notifications (Webhook channel).\n"
            "Payload template examples:\n"
            "  Simple:  {\"content\": \"{{title}}: {{message}}\"}\n"
            "  Embed:   {\"embeds\": [{\"title\": \"{{title}}\", \"description\": \"{{message}}\", \"color\": 5793266}]}"
        ),
    },
    "freshrss": {
        "name": "FreshRSS",
        "auth_type": "header",
        "auth_header": "Authorization",
        "description": (
            "FreshRSS RSS reader (GReader API). Auth header value format: 'GoogleLogin auth=YOUR_TOKEN'. Key endpoints:\n"
            "  GET /api/greader.php/reader/api/0/subscription/list?output=json — list feeds\n"
            "  GET /api/greader.php/reader/api/0/stream/contents/feed/{feed_id}?output=json&n=20 — get entries\n"
            "  GET /api/greader.php/reader/api/0/tag/list?output=json — list tags/categories\n"
            "  POST /api/greader.php/reader/api/0/edit-tag — mark read/starred\n"
            "  GET /api/greader.php/reader/api/0/unread-count?output=json — unread counts"
        ),
    },
}


_STORE = JsonStore(lambda: DATA_FILE, default=list, on_corrupt="raise", indent=2, mode=0o600)


def _sealed(row: Dict[str, Any]) -> Dict[str, Any]:
    """Storage copy, API key encrypted. A key made unreadable by a lost key file stays as it is."""
    row = dict(row)
    api_key = str(row.get("api_key") or "")
    if api_key and not is_encrypted(api_key):
        row["api_key"] = encrypt(api_key)
    return row


def _seal_all(rows: List[Any]) -> None:
    rows[:] = [_sealed(r) if isinstance(r, dict) else r for r in rows]


def _opened(row: Dict[str, Any]) -> Dict[str, Any]:
    """Runtime copy, API key decrypted."""
    row = dict(row)
    if row.get("api_key"):
        row["api_key"] = decrypt(str(row["api_key"]))
    return row


def _change(fn) -> Any:
    """``fn(rows)`` edits the stored rows in place; refused while the file is damaged."""
    try:
        return _STORE.update(fn)
    except StoreCorrupt as exc:
        log.error("Integrations not changed: %s", exc)
        raise HTTPException(503, "The integrations file integrations.json in the data folder cannot be read. "
                                 "Repair it or restore it from a backup; nothing was changed.") from exc


def mask_integration_secret(integration: Dict[str, Any]) -> Dict[str, Any]:
    """Copy safe for API responses."""
    safe = dict(integration)
    api_key = safe.get("api_key", "")
    if api_key:
        safe["api_key"] = f"{str(api_key)[:4]}****"
    return safe


def _normalize_integration_base_url(base_url: Any) -> str:
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("Integration base URL is required")
    cleaned = base_url.strip().rstrip("/")
    if "?" in cleaned or "#" in cleaned:
        raise ValueError("Integration base URL must not include query or fragment")
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("Integration base URL must be an HTTP(S) URL")
    return urlunparse(parsed._replace(scheme=parsed.scheme.lower(), query="", fragment="")).rstrip("/")


def _join_integration_url(base_url: str, path: str) -> str:
    base = base_url.rstrip("/")
    rel = path.lstrip("/")
    if not rel:
        return base
    return urljoin(base + "/", rel)


def load_integrations() -> List[Dict[str, Any]]:
    """All integrations, secrets decrypted."""
    try:
        rows = [r for r in _STORE.read() if isinstance(r, dict)]
    except StoreCorrupt as exc:
        log.error("Failed to load integrations: %s", exc)
        return []
    if any(r.get("api_key") and not is_encrypted(str(r["api_key"])) for r in rows):
        try:
            _change(_seal_all)
        except (HTTPException, SecretKeyUnavailable, OSError) as exc:
            log.error("Plain integration keys not encrypted: %s", exc)
    return [_opened(r) for r in rows]


def api_integrations(owner: Optional[str] = None) -> List[Dict[str, Any]]:
    """api_call rows = Settings > Integrations plus ``owner``'s built-in ones (TickTick once connected).

    ``owner`` None: no owner context, stored rows only.
    """
    rows = load_integrations()
    if owner is None:
        return rows
    try:
        from src.integrations.ticktick import sync as ticktick_sync
        row = ticktick_sync.api_integration(owner)
    except Exception:
        log.debug("TickTick api_call row not built", exc_info=True)
        row = None
    if row and not any(r.get("id") == row["id"] for r in rows):
        rows.append(row)
    return rows


def get_integration(integration_id: str) -> Optional[Dict[str, Any]]:
    for item in load_integrations():
        if item.get("id") == integration_id:
            return item
    return None


def add_integration(data: Dict[str, Any]) -> Dict[str, Any]:
    """Add integration; merge 'preset' defaults first."""
    integration: Dict[str, Any] = {}

    preset_key = data.get("preset")
    if preset_key and preset_key in INTEGRATION_PRESETS:
        integration.update(INTEGRATION_PRESETS[preset_key])
        integration["preset"] = preset_key

    integration.update(data)
    integration.setdefault("id", uuid.uuid4().hex[:12])
    integration.setdefault("enabled", True)
    integration.setdefault("auth_type", "none")
    integration.setdefault("auth_header", "")
    integration.setdefault("auth_param", "")
    integration.setdefault("description", "")
    integration.setdefault("api_key", "")
    integration.setdefault("name", "")
    integration.setdefault("base_url", "")

    if not isinstance(integration.get("name"), str) or not integration["name"].strip():
        raise HTTPException(400, "Integration name is required")
    try:
        integration["base_url"] = _normalize_integration_base_url(integration.get("base_url"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    _change(lambda rows: rows.append(_sealed(integration)))
    return integration


def update_integration(integration_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Update fields; updated integration or None."""
    data = dict(data)
    if "name" in data and (not isinstance(data["name"], str) or not data["name"].strip()):
        raise HTTPException(400, "Integration name is required")
    if "base_url" in data:
        try:
            data["base_url"] = _normalize_integration_base_url(data["base_url"])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    data.pop("id", None)

    def apply(rows):
        for item in rows:
            if isinstance(item, dict) and item.get("id") == integration_id:
                item.update(_sealed(data))
                return _opened(item)
        return None
    return _change(apply)


def delete_integration(integration_id: str) -> bool:
    """Delete by id; True if found."""
    def apply(rows):
        kept = [r for r in rows if not (isinstance(r, dict) and r.get("id") == integration_id)]
        found = len(kept) < len(rows)
        rows[:] = kept
        return found
    return _change(apply)


def _strip_html_tags(html: str) -> str:
    """Rough HTML tag stripping."""
    text = re.sub(r"<[^>]+>", "", html)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _find_integration(identifier: str) -> Optional[Dict[str, Any]]:
    """By id or name (case-insensitive)."""
    integrations = load_integrations()
    for item in integrations:
        if item.get("id") == identifier:
            return item
    lower = identifier.lower()
    for item in integrations:
        if item.get("name", "").lower() == lower:
            return item
    return None


def _validated_ips(raw_ips: List[str]) -> List[ipaddress._BaseAddress]:
    """Guard-approved IPs, de-duplicated, order kept."""
    ips: List[ipaddress._BaseAddress] = []
    seen = set()
    for raw in raw_ips:
        if not isinstance(raw, str):
            continue
        try:
            ip = ipaddress.ip_address(raw.split("%")[0])
        except ValueError:
            continue
        if ip in seen:
            continue
        seen.add(ip)
        ips.append(ip)
    return ips


def integration_auth_header(integration: Dict[str, Any]) -> Optional[str]:
    """Header integration's own auth sets; None if none."""
    auth_type = integration.get("auth_type", "none")
    if not integration.get("api_key"):
        return None
    if auth_type in ("bearer", "basic"):
        return "Authorization"
    if auth_type != "header":
        return None
    header_name = integration.get("auth_header") or ""
    if not header_name:
        preset = (integration.get("preset") or integration.get("name", "")).lower()
        header_defaults = {
            "miniflux": "X-Auth-Token",
            "linkding": "Authorization",
            "gitea": "Authorization",
        }
        header_name = header_defaults.get(preset, "Authorization")
    return header_name


async def execute_api_call(
    integration_id: str,
    method: str,
    path: str,
    params: Optional[Dict[str, Any]] = None,
    body: Optional[Any] = None,
    extra_headers: Optional[Dict[str, str]] = None,
    *,
    integration: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """HTTP request against integration. ``integration`` = unsaved values."""

    integration = integration if integration is not None else _find_integration(integration_id)
    if not integration:
        return {"error": f"Integration not found: {integration_id}", "exit_code": 1}

    from src.tools.runtime.remote_resources import active_backend_operation, integration_resource
    bound = active_backend_operation()
    if bound is not None and bound.resource != integration_resource(integration):
        return {"error": "Integration resource identity changed", "exit_code": 1,
                "failure_kind": "resource_identity_denied"}

    if not integration.get("enabled", True):
        return {"error": f"Integration '{integration.get('name')}' is disabled", "exit_code": 1}

    try:
        base_url = _normalize_integration_base_url(integration.get("base_url", ""))
    except ValueError as exc:
        return {"error": str(exc), "exit_code": 1}

    preset = (integration.get("preset") or integration.get("name", "")).lower()
    strip_suffixes = {
        "miniflux": ["/v1"],
        "gitea": ["/api/v1", "/api"],
        "linkding": ["/api"],
        "homeassistant": ["/api"],
    }
    for suf in strip_suffixes.get(preset, []):
        if base_url.endswith(suf):
            base_url = base_url[: -len(suf)]
            break

    if not path.startswith("/"):
        return {"error": "Path must start with /", "exit_code": 1}
    if re.search(r"^https?://", path) or "://" in path:
        return {"error": "Path must not contain a protocol scheme", "exit_code": 1}

    if "#" in path:
        return {"error": "Path must not contain a fragment", "exit_code": 1}

    url = _join_integration_url(base_url, path)

    from src.trust.url_safety import check_outbound_url, _default_resolver
    block_private = os.getenv(
        "INTEGRATION_API_BLOCK_PRIVATE_IPS", "false"
    ).lower() == "true"
    resolved_ips: List[str] = []

    def _recording_resolver(host: str) -> List[str]:
        ips = _default_resolver(host)
        resolved_ips[:] = ips
        return ips

    ok, reason = check_outbound_url(
        url, block_private=block_private, resolver=_recording_resolver
    )
    if not ok:
        return {"error": f"URL rejected: {reason}", "exit_code": 1}
    pinned_ips = _validated_ips(resolved_ips)
    if not pinned_ips:
        return {"error": "URL rejected: host did not resolve to a usable address", "exit_code": 1}

    method = method.upper()

    headers: Dict[str, str] = {}
    if extra_headers:
        headers.update(extra_headers)

    api_key = integration.get("api_key", "")
    auth_type = integration.get("auth_type", "none")

    if auth_type == "header" and api_key:
        headers[integration_auth_header(integration)] = api_key
    elif auth_type == "bearer" and api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    elif auth_type == "query" and api_key:
        if params is None:
            params = {}
        param_name = integration.get("auth_param", "api_key")
        params[param_name] = api_key

    auth = None
    if auth_type == "basic" and api_key:
        parts = api_key.split(":", 1)
        if len(parts) == 2:
            auth = httpx.BasicAuth(parts[0], parts[1])

    try:
        async with httpx.AsyncClient(
            timeout=30.0, transport=PinnedAsyncTransport(pinned_ips)
        ) as client:
            response = await client.request(
                method,
                url,
                params=params,
                json=body if body is not None else None,
                headers=headers,
                auth=auth,
            )

        from src.tools.budget import current as _tool_budget
        _limit = _tool_budget().result_chars
        content_type = response.headers.get("content-type", "")
        status = response.status_code

        if "application/json" in content_type:
            try:
                data = response.json()
                full = json.dumps(data, indent=2, ensure_ascii=False)
                if len(full) > _limit:
                    if isinstance(data, list):
                        sentinel_placeholder = {
                            "_truncated": True,
                            "total_items": len(data),
                            "shown_items": 0,
                        }
                        sentinel_overhead = len(
                            json.dumps(sentinel_placeholder, indent=2, ensure_ascii=False)
                        ) + 6
                        budget = _limit - sentinel_overhead
                        lo, hi = 0, len(data)
                        while lo < hi:
                            mid = (lo + hi + 1) // 2
                            candidate = json.dumps(
                                data[:mid], indent=2, ensure_ascii=False
                            )
                            if len(candidate) < budget:
                                lo = mid
                            else:
                                hi = mid - 1
                        sentinel = {
                            "_truncated": True,
                            "total_items": len(data),
                            "shown_items": lo,
                        }
                        formatted = json.dumps(
                            data[:lo] + [sentinel], indent=2, ensure_ascii=False
                        )
                    elif isinstance(data, dict):
                        DICT_LIMIT = _limit
                        kept: dict = {}
                        for k, v in data.items():
                            candidate = json.dumps(
                                {**kept, k: v, "_truncated": True},
                                indent=2,
                                ensure_ascii=False,
                            )
                            if len(candidate) <= DICT_LIMIT:
                                kept[k] = v
                            else:
                                break
                        formatted = json.dumps(
                            {**kept, "_truncated": True}, indent=2, ensure_ascii=False
                        )
                    else:
                        total = len(full)
                        formatted = full[:_limit] + f"\n... (truncated, {total} chars total)"
                else:
                    formatted = full
            except (json.JSONDecodeError, ValueError):
                formatted = response.text
                if len(formatted) > _limit:
                    total = len(formatted)
                    formatted = formatted[:_limit] + f"\n... (truncated, {total} chars total)"
        elif "text/html" in content_type:
            formatted = _strip_html_tags(response.text)
            if len(formatted) > _limit:
                total = len(formatted)
                formatted = formatted[:_limit] + f"\n... (truncated, {total} chars total)"
        else:
            formatted = response.text
            if len(formatted) > _limit:
                total = len(formatted)
                formatted = formatted[:_limit] + f"\n... (truncated, {total} chars total)"

        output = f"HTTP {status}\n{formatted}"

        if status >= 400:
            return {
                "error": output,
                "exit_code": 1,
                # remote body: untrusted
                "untrusted_content": True,
            }

        return {"output": output, "exit_code": 0}

    except httpx.TimeoutException:
        return {"error": f"Request to {integration.get('name')} timed out", "exit_code": 1}
    except httpx.RequestError as exc:
        return {"error": f"Request failed: {exc}", "exit_code": 1}
    except Exception as exc:
        log.exception("Unexpected error in execute_api_call")
        return {"error": f"Unexpected error: {exc}", "exit_code": 1}


def get_integrations_prompt(owner: Optional[str] = None) -> str:
    """Enabled integrations text for system prompt; "" if none."""
    integrations = api_integrations(owner)
    enabled = [i for i in integrations if i.get("enabled", True)]
    if not enabled:
        return ""

    lines = ["You have access to the following API integrations via the api_call tool:\n"]
    for integ in enabled:
        name = integ.get("name", integ.get("id", "unknown"))
        lines.append(f"## {name} (id: {integ['id']})")
        desc = integ.get("description", "")
        if desc:
            lines.append(desc)
        lines.append("")

    return "\n".join(lines)
