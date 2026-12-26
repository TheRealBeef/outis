import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from core.exceptions import StaleDecision


def _route_endpoint(router, path: str, method: str):
    method = method.upper()
    for route in router.routes:
        if route.path == path and method in getattr(route, "methods", set()):
            return route.endpoint
    raise AssertionError(f"route not found: {method} {path}")


def _staged(hours_ago: float) -> str:
    """created_at of draft staged ``hours_ago`` ago, naive UTC ISO."""
    return (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours_ago)).isoformat()


def _browser_request():
    """Plain browser request, no tool-loopback header."""
    from starlette.requests import Request
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "query_string": b""})


@pytest.mark.asyncio
async def test_scheduled_email_routes_are_owner_scoped(tmp_path, monkeypatch):
    import src.mail.route_helpers as mail_helpers
    import src.mail.routes as mail_routes

    db_path = tmp_path / "scheduled_emails.db"
    monkeypatch.setattr(mail_helpers, "SCHEDULED_DB", db_path)
    monkeypatch.setattr(mail_routes, "SCHEDULED_DB", db_path)
    mail_helpers._init_scheduled_db()

    router = mail_routes.setup_email_routes()
    schedule_email = _route_endpoint(router, "/api/email/schedule", "POST")
    list_scheduled = _route_endpoint(router, "/api/email/scheduled", "GET")
    cancel_scheduled = _route_endpoint(router, "/api/email/scheduled/{sid}", "DELETE")

    send_at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    alice = await schedule_email(
        {"to": "a@example.com", "body": "alice body", "send_at": send_at},
        owner="alice",
    )
    bob = await schedule_email(
        {"to": "b@example.com", "body": "bob body", "send_at": send_at},
        owner="bob",
    )

    assert alice["success"] is True
    assert bob["success"] is True

    alice_rows = await list_scheduled(owner="alice")
    bob_rows = await list_scheduled(owner="bob")

    assert [row["id"] for row in alice_rows["scheduled"]] == [alice["id"]]
    assert [row["id"] for row in bob_rows["scheduled"]] == [bob["id"]]

    await cancel_scheduled(bob["id"], owner="alice")
    bob_rows = await list_scheduled(owner="bob")
    assert [row["id"] for row in bob_rows["scheduled"]] == [bob["id"]]

    await cancel_scheduled(alice["id"], owner="alice")
    alice_rows = await list_scheduled(owner="alice")
    assert alice_rows["scheduled"] == []


@pytest.mark.asyncio
async def test_pending_agent_draft_routes_block_cross_owner_actions(tmp_path, monkeypatch):
    import src.mail.route_helpers as mail_helpers
    import src.mail.routes as mail_routes

    db_path = tmp_path / "scheduled_emails.db"
    monkeypatch.setattr(mail_helpers, "SCHEDULED_DB", db_path)
    monkeypatch.setattr(mail_routes, "SCHEDULED_DB", db_path)
    mail_helpers._init_scheduled_db()

    conn = sqlite3.connect(db_path)
    conn.executemany(
        """
        INSERT INTO scheduled_emails
        (id, to_addr, subject, body, attachments, send_at, created_at, status, account_id, owner)
        VALUES (?, ?, ?, ?, '[]', '9999-12-31T00:00:00', ?, 'agent_draft', ?, ?)
        """,
        [
            ("draft-alice", "alice@example.com", "Alice", "alice body", _staged(2), "acct-a", "alice"),
            ("draft-bob", "bob@example.com", "Bob", "bob body", _staged(1), "acct-b", "bob"),
        ],
    )
    conn.commit()
    conn.close()

    router = mail_routes.setup_email_routes()
    list_pending = _route_endpoint(router, "/api/email/pending", "GET")
    approve_pending = _route_endpoint(router, "/api/email/pending/{sid}/approve", "POST")
    cancel_pending = _route_endpoint(router, "/api/email/pending/{sid}", "DELETE")

    alice_rows = await list_pending(owner="alice")
    assert [row["id"] for row in alice_rows["pending"]] == ["draft-alice"]

    with pytest.raises(StaleDecision):
        await approve_pending("draft-bob", request=_browser_request(), owner="alice")
    with pytest.raises(StaleDecision):
        await cancel_pending("draft-bob", owner="alice")

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, status, send_at FROM scheduled_emails ORDER BY id",
        ).fetchall()
    finally:
        conn.close()
    assert rows == [
        ("draft-alice", "agent_draft", "9999-12-31T00:00:00"),
        ("draft-bob", "agent_draft", "9999-12-31T00:00:00"),
    ]
