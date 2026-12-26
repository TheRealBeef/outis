"""Auth-gate regressions: research, automation actions, notifications."""

import os
import sys
import types
import asyncio
import pytest
from types import SimpleNamespace
from unittest.mock import MagicMock
from tests.helpers.paths import REPO_ROOT

def _ensure_stub(monkeypatch, name: str, **attrs):
    """Create or augment stub module; also stubs parent package."""
    if "." in name:
        parent_name, _, child_name = name.rpartition(".")
        if parent_name not in sys.modules:
            parent = types.ModuleType(parent_name)
            real_path = os.path.join(
                str(REPO_ROOT),
                *parent_name.split("."),
            )
            parent.__path__ = [real_path] if os.path.isdir(real_path) else []
            monkeypatch.setitem(sys.modules, parent_name, parent)
        else:
            parent = sys.modules[parent_name]
    else:
        parent = None
        child_name = None

    mod = sys.modules.get(name)
    if mod is None:
        mod = types.ModuleType(name)
        monkeypatch.setitem(sys.modules, name, mod)
    for k, v in attrs.items():
        if not hasattr(mod, k):
            monkeypatch.setattr(mod, k, v, raising=False)
    if parent is not None and not hasattr(parent, child_name):
        monkeypatch.setattr(parent, child_name, mod, raising=False)
    return mod

@pytest.fixture(autouse=True)
def _auth_regressions_stubs(monkeypatch):
    import core.auth  # noqa: F401
    import core.database  # noqa: F401
    db = _ensure_stub(monkeypatch, "core.database",
        SessionLocal=MagicMock(), Automation=MagicMock(), AutomationRun=MagicMock(),
        ModelEndpoint=MagicMock(), Session=MagicMock(), ChatMessage=MagicMock(),
        CalendarCal=MagicMock(), CalendarEvent=MagicMock(),
        Document=MagicMock(), DocumentVersion=MagicMock(),
        GalleryImage=MagicMock(), GalleryAlbum=MagicMock(), Note=MagicMock(),
        McpServer=MagicMock(),
    )
    auth = _ensure_stub(monkeypatch, "core.auth", AuthManager=MagicMock())
    ep = _ensure_stub(monkeypatch, "src.models.endpoints",
        resolve_endpoint=MagicMock(return_value=("", "", {})),
        normalize_base=MagicMock(),
        build_chat_url=MagicMock(),
        build_models_url=MagicMock(),
        build_headers=MagicMock(),
        resolve_owner_registered_endpoint_url=MagicMock(return_value=""),
    )
    assert db and auth and ep

from fastapi import HTTPException


def _auth_route_endpoint(path: str, method: str):
    from src.app.routes.auth import setup_auth_routes

    auth_manager = MagicMock()
    router = setup_auth_routes(auth_manager)
    for route in router.routes:
        if getattr(route, "path", "") == path and method in getattr(route, "methods", set()):
            return auth_manager, route.endpoint
    raise AssertionError(f"{method} {path} route not registered")


def _fake_auth_request(token="session-token"):
    from src.app.routes.auth import SESSION_COOKIE

    req = SimpleNamespace()
    req.cookies = {SESSION_COOKIE: token}
    req.client = SimpleNamespace(host="127.0.0.1")
    return req


def test_set_signup_enabled_requires_admin():
    from src.app.routes.auth import SetOpenRegistrationRequest

    auth, target = _auth_route_endpoint("/api/auth/open-signup", "PUT")
    auth.get_username_for_token.return_value = "bob"
    auth.is_admin.return_value = False
    auth.signup_enabled = False

    with pytest.raises(HTTPException) as exc:
        asyncio.run(target(body=SetOpenRegistrationRequest(enabled=True), request=_fake_auth_request()))

    assert exc.value.status_code == 403
    assert auth.signup_enabled is False


def _fake_request(user=None):
    """fastapi.Request stand-in: only state.current_user."""
    req = SimpleNamespace()
    req.state = SimpleNamespace(current_user=user)
    req.client = SimpleNamespace(host="127.0.0.1")
    return req


def test_research_status_rejects_wrong_owner():
    from src.research.routes import setup_research_routes
    rh = MagicMock()
    rh._active_tasks = {"x": {"owner": "alice", "status": "running"}}
    rh.get_status.return_value = {"status": "running", "progress": {}}
    router = setup_research_routes(rh)
    target = next(r.endpoint for r in router.routes if getattr(r, "path", "") == "/api/research/status/{session_id}")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(target(session_id="x", request=_fake_request(user="bob")))
    assert exc.value.status_code == 404


