"""execute_api_call SSRF guard; metadata always blocked."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.integrations import store as integrations


def _integration(base_url):
    return {
        "id": "test_integ",
        "name": "TestInteg",
        "enabled": True,
        "base_url": base_url,
        "auth_type": "bearer",
        "api_key": "secret-token",
        "auth_header": "",
        "auth_param": "",
        "description": "",
        "preset": "",
    }


async def _call(base_url, path="/items"):
    resp = MagicMock()
    resp.status_code = 200
    resp.headers = {"content-type": "application/json"}
    resp.json.return_value = {"ok": True}
    resp.text = '{"ok": true}'

    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.request = AsyncMock(return_value=resp)

    with (
        patch.object(integrations, "_find_integration",
                     return_value=_integration(base_url)),
        patch("httpx.AsyncClient", return_value=client),
    ):
        result = await integrations.execute_api_call("test_integ", "GET", path)
    return result, client


@pytest.mark.asyncio
async def test_hostname_resolving_to_metadata_ip_is_rejected(monkeypatch):
    """Hostname resolving to link-local caught."""
    monkeypatch.setattr("src.trust.url_safety._default_resolver",
                        lambda host: ["169.254.169.254"])
    result, client = await _call("http://internal.attacker.example")

    assert result["exit_code"] == 1
    assert "rejected" in result["error"].lower()
    client.request.assert_not_called()


async def _call_capturing_transport(base_url, path="/items"):
    """Run execute_api_call; return (result, transport)."""
    resp = MagicMock()
    resp.status_code = 200
    resp.headers = {"content-type": "application/json"}
    resp.json.return_value = {"ok": True}
    resp.text = '{"ok": true}'

    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.request = AsyncMock(return_value=resp)

    captured = {}

    def _fake_async_client(*args, **kwargs):
        captured.update(kwargs)
        return client

    with (
        patch.object(integrations, "_find_integration",
                     return_value=_integration(base_url)),
        patch("httpx.AsyncClient", side_effect=_fake_async_client),
    ):
        result = await integrations.execute_api_call("test_integ", "GET", path)
    return result, captured.get("transport"), client


@pytest.mark.asyncio
async def test_connection_is_pinned_to_the_validated_ip(monkeypatch):
    """Request pinned to guard-resolved IP (DNS rebinding)."""
    monkeypatch.setattr("src.trust.url_safety._default_resolver",
                        lambda host: ["93.184.216.34"])
    result, transport, client = await _call_capturing_transport(
        "http://rebinding.attacker.example")

    assert result.get("exit_code") == 0
    client.request.assert_called_once()
    assert isinstance(transport, integrations.PinnedAsyncTransport)
    assert [str(ip) for ip in transport._pinned_ips] == ["93.184.216.34"]
