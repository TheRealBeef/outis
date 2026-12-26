"""``route_client``: a TestClient over a few routers, with request state set as app.py's auth middleware does.

    client = route_client(setup_trash_routes(), user="alice")
    client.as_user("bob")                      # later requests as bob
    client.as_user("bob", kind="api_token", scopes=["chat"])

Kinds (``KINDS``): ``cookie`` (browser session), ``device`` (Android device session), ``api_token`` (bearer
token: ``current_user="api"``, owner and scopes on state), ``internal`` (agent loopback: internal-tool
header + user), ``anon`` (no user). ``user=None`` = anon.

Limits: state only; it does not run the real middleware (token checks, the
API-token route gate ``core.api_token_gate``, 401 redirects) - test those
against ``app`` itself. The client host is ``testclient`` (not loopback).
"""

from __future__ import annotations

import hashlib

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.helpers.fakes import FakeAuthManager  # noqa: F401

_INTERNAL_USER = "internal-tool"
TEST_USER_HEADER = "x-test-user"


def _cookie(user, scopes):
    return {"current_user": user, "api_token": False,
            "session_key": hashlib.sha256(("outis-session:test-" + str(user)).encode()).hexdigest()}


def _device(user, scopes):
    from core import device_sessions
    return {"current_user": user, "api_token": False, "auth_kind": device_sessions.AUTH_KIND,
            "device_id": "test-device"}


def _api_token(user, scopes):
    return {"current_user": "api", "api_token": True, "api_token_id": "test-token",
            "api_token_owner": user, "api_token_scopes": list(scopes or [])}


def _internal(user, scopes):
    return {"current_user": user or _INTERNAL_USER, "api_token": False}


def _anon(user, scopes):
    return {}


KINDS = {"cookie": _cookie, "device": _device, "api_token": _api_token, "internal": _internal, "anon": _anon}


class RouteClient(TestClient):
    """TestClient whose identity ``who`` the state middleware reads per request."""

    def as_user(self, user, kind="cookie", scopes=()):
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {sorted(KINDS)}")
        self.who.update(user=user, kind=kind if user is not None or kind == "internal" else "anon",
                        scopes=list(scopes))
        from core.middleware import INTERNAL_TOOL_HEADER, INTERNAL_TOOL_TOKEN
        if kind == "internal":
            self.headers[INTERNAL_TOOL_HEADER] = INTERNAL_TOOL_TOKEN
        else:
            self.headers.pop(INTERNAL_TOOL_HEADER, None)
        return self


def route_app(*routers, overrides=None, auth_manager=None, who=None) -> FastAPI:
    """FastAPI app with ``routers`` and the state middleware reading ``who``."""
    app = FastAPI()
    app.state.auth_manager = auth_manager if auth_manager is not None else FakeAuthManager()
    who = who if who is not None else {"user": None, "kind": "anon", "scopes": []}
    app.state.route_who = who

    @app.middleware("http")
    async def _state(request, call_next):
        header_user = request.headers.get(TEST_USER_HEADER)
        kind, user = ("cookie", header_user) if header_user else (who["kind"], who["user"])
        for key, value in KINDS[kind](user, who["scopes"]).items():
            setattr(request.state, key, value)
        return await call_next(request)

    for router in routers:
        app.include_router(router)
    app.dependency_overrides.update(overrides or {})
    return app


def route_client(*routers, user="alice", kind="cookie", scopes=(), overrides=None, auth_manager=None,
                 raise_server_exceptions=True, follow_redirects=True) -> RouteClient:
    """RouteClient over ``routers`` as ``user`` (``kind`` per ``KINDS``); ``client.app`` is the app."""
    who = {"user": None, "kind": "anon", "scopes": []}
    app = route_app(*routers, overrides=overrides, auth_manager=auth_manager, who=who)
    client = RouteClient(app, raise_server_exceptions=raise_server_exceptions, follow_redirects=follow_redirects)
    client.who = who
    return client.as_user(user, kind=kind, scopes=scopes)
