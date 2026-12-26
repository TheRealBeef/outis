"""Seed app data for browser / live tests: through the API (``ApiSeeder``) or the DB (``DbSeeder``).

    seed = ApiSeeder(ctx, base, data)          # ctx: BrowserContext, APIRequestContext or App seed.login()
    ep = seed.endpoint(fake_server.url) sid = seed.chat("Trip", turns=[("user", "plan it"), ("assistant",
    "Done.", {"tool_events": [...]})], folder="Travel", important=True) seed.task

API first: every row goes through the route the UI uses. What the API does not
take (turn metadata such as ``tool_events``, back-dated timestamps) goes into the
server's ``app.db`` directly, so pass ``data`` (the ``app_server`` data dir).

``DbSeeder`` is the same surface over a SQLAlchemy session factory, for
in-process tests (``db_factory`` fixture). Not for tests of the seeding routes
themselves; assert on those with plain requests.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from tests.helpers.browser import ADMIN_PASSWORD, ADMIN_USER

FAKE_MODEL = "fake-model"


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _turn(spec) -> tuple[str, str, dict]:
    """``("user", text)`` / ``("assistant", text, meta)`` / ``{"role", "content", "metadata"}``."""
    if isinstance(spec, dict):
        return str(spec.get("role") or "user"), str(spec.get("content") or ""), dict(spec.get("metadata") or {})
    role, content, *rest = spec
    return str(role), str(content), dict(rest[0] or {}) if rest else {}


class ApiSeeder:
    """Seed over HTTP as the logged-in user; raw DB writes into ``data``/app.db when needed."""

    def __init__(self, ctx, base: str, data: Path | str | None = None):
        self.ctx = ctx
        self.request = getattr(ctx, "request", ctx)
        if hasattr(ctx, "ctx") and hasattr(ctx, "api"):
            self.request = ctx.ctx.request
        self.base = base.rstrip("/")
        self.data = Path(data) if data is not None else None
        self.endpoint_url = ""
        self.model = FAKE_MODEL

    def call(self, method: str, path: str, body: Any = None, *, form=None, ok=True):
        kwargs = {}
        if body is not None:
            kwargs["data"] = json.dumps(body)
            kwargs["headers"] = {"Content-Type": "application/json"}
        if form is not None:
            kwargs["form"] = form
        resp = getattr(self.request, method.lower())(self.base + path, **kwargs)
        if ok:
            assert resp.ok, (method, path, resp.status, resp.text()[:500])
        try:
            return resp.json()
        except Exception:
            return resp.text()

    def db(self) -> sqlite3.Connection:
        assert self.data is not None, "ApiSeeder needs the server data dir for DB rows"
        return sqlite3.connect(str(self.data / "app.db"))

    def login(self, user: str = ADMIN_USER, password: str = ADMIN_PASSWORD) -> "ApiSeeder":
        from tests.helpers.browser import _login
        _login(self.ctx if hasattr(self.ctx, "request") else self.request, self.base, user, password)
        return self

    def endpoint(self, url: str, model: str = FAKE_MODEL, name: str = "fake", **form) -> dict:
        """Model endpoint at ``url`` (no probe), pinned to ``model``; later chats use it."""
        out = self.call("post", "/api/model-endpoints", form={
            "name": name, "base_url": url, "skip_probe": "true", "pinned_models": model, **form})
        self.endpoint_url, self.model = url, model
        return out

    def chat(self, name: str = "Chat", turns: Iterable = (), *, folder: str | None = None,
             important: bool = False, archived: bool = False, project: str | None = None,
             endpoint_url: str | None = None, model: str | None = None) -> str:
        """New chat; returns its id. ``project`` = project id to join."""
        out = self.call("post", "/api/session", form={
            "name": name, "endpoint_url": endpoint_url or self.endpoint_url or "http://127.0.0.1:1/v1",
            "model": model or self.model, "skip_validation": "true"})
        sid = out.get("id") or out.get("session_id") or (out.get("session") or {}).get("id")
        assert sid, out
        for spec in turns:
            self.turn(sid, *_turn(spec))
        if folder:
            self.call("patch", f"/api/session/{sid}", form={"folder": folder})
        if important:
            self.call("post", f"/api/session/{sid}/important")
        if project:
            self.call("post", f"/api/projects/{project}/chats", {"session_id": sid})
        if archived:
            self.call("post", f"/api/session/{sid}/archive")
        return sid

    def turn(self, sid: str, role: str, content: str, metadata: dict | None = None, *,
             tool_events: list | None = None, at: datetime | None = None) -> str:
        """One message. Plain text goes through the API; metadata / ``tool_events`` / ``at`` go to the DB."""
        meta = dict(metadata or {})
        if tool_events is not None:
            meta["tool_events"] = tool_events
        if not meta and at is None:
            self.call("post", f"/api/session/{sid}/message", {"role": role, "content": content})
            return ""
        mid = uuid.uuid4().hex
        conn = self.db()
        try:
            last = conn.execute("SELECT MAX(timestamp) FROM chat_messages WHERE session_id = ?", (sid,)).fetchone()[0]
            when = at or (datetime.fromisoformat(str(last)) + timedelta(seconds=1) if last else _utcnow())
            conn.execute("INSERT INTO chat_messages (id, session_id, role, content, metadata, timestamp) "
                         "VALUES (?,?,?,?,?,?)", (mid, sid, role, content, json.dumps(meta) if meta else None,
                                                  when.isoformat(sep=" ")))
            conn.execute("UPDATE sessions SET message_count = "
                         "(SELECT COUNT(*) FROM chat_messages WHERE session_id = ?) WHERE id = ?", (sid, sid))
            conn.commit()
        finally:
            conn.close()
        return mid

    def project(self, name: str, goals: str = "", **fields) -> dict:
        return self.call("post", "/api/projects", {"name": name, "goals": goals, **fields})

    def wiki_page(self, title: str, body: str = "", folder: str = "Knowledge", props: dict | None = None) -> dict:
        return self.call("post", "/api/vault/page", {"folder": folder, "title": title, "body": body, "set": props or {}})

    def task(self, title: str, **fields) -> dict:
        """Task item; returns the stored item (looked up by title)."""
        self.call("post", "/api/todos/items", {"title": title, **fields})
        items = self.call("get", "/api/todos/items?view=all")["items"]
        return next(i for i in reversed(items) if i["title"] == title)

    def automation(self, name: str, prompt: str = "Summarize the news.", schedule_text: str = "every day 07:00",
                   output_target: str = "notification", **fields) -> dict:
        return self.call("post", "/api/automations", {"name": name, "prompt": prompt, "schedule_text": schedule_text,
                                                      "output_target": output_target, **fields})

    def document(self, title: str, content: str = "", language: str = "markdown", **fields) -> dict:
        return self.call("post", "/api/document", {"title": title, "content": content, "language": language, **fields})


class DbSeeder:
    """Same seeding surface over an in-process SQLAlchemy session factory (ORM rows, owner set)."""

    def __init__(self, factory, owner: str = "alice"):
        self.factory, self.owner = factory, owner
        self.endpoint_url, self.model = "http://127.0.0.1:1/v1", FAKE_MODEL

    def _add(self, row):
        with self.factory() as db:
            db.add(row)
            db.commit()
            db.refresh(row)
            db.expunge(row)
        return row

    def endpoint(self, url: str, model: str = FAKE_MODEL, name: str = "fake", **fields):
        from core.database import ModelEndpoint
        self.endpoint_url, self.model = url, model
        return self._add(ModelEndpoint(id=uuid.uuid4().hex, name=name, base_url=url, owner=self.owner,
                                       pinned_models=json.dumps([model]), **fields))

    def chat(self, name: str = "Chat", turns: Iterable = (), *, folder: str | None = None,
             important: bool = False, archived: bool = False, project: str | None = None,
             owner: str | None = None, **fields) -> str:
        from core.database import Session as DbSession
        sid = uuid.uuid4().hex
        self._add(DbSession(id=sid, name=name, endpoint_url=self.endpoint_url, model=self.model,
                            owner=self.owner if owner is None else owner, folder=folder, archived=archived,
                            is_important=important, **fields))
        for spec in turns:
            self.turn(sid, *_turn(spec))
        if project:
            from src.projects import store as projects
            projects.add_chat(self.owner, project, sid)
        return sid

    def turn(self, sid: str, role: str, content: str, metadata: dict | None = None, *,
             tool_events: list | None = None, at: datetime | None = None) -> str:
        from core.database import ChatMessage as DbChatMessage
        meta = dict(metadata or {})
        if tool_events is not None:
            meta["tool_events"] = tool_events
        self._ticks = getattr(self, "_ticks", 0) + 1
        row = DbChatMessage(id=uuid.uuid4().hex, session_id=sid, role=role, content=content,
                            meta_data=json.dumps(meta) if meta else None,
                            timestamp=at or _utcnow() + timedelta(milliseconds=self._ticks))
        return self._add(row).id

    def task(self, title: str, **fields):
        from src.tasks import write
        with self.factory() as db:
            list_id = fields.pop("list_id", None) or write.ensure_inbox_id(db, self.owner)
            item = write.create_item(db, self.owner, list_id=list_id, title=title, **fields)
            db.commit()
            return getattr(item, "id", item)

    def automation(self, name: str, prompt: str = "Summarize the news.", **fields):
        from core.database import Automation
        values = dict(id=uuid.uuid4().hex, owner=self.owner, name=name, prompt=prompt, automation_type="llm",
                      trigger_type="schedule", schedule="daily", scheduled_time="07:00", status="active",
                      output_target="notification", next_run=_utcnow() + timedelta(days=1))
        values.update(fields)
        return self._add(Automation(**values))

    def document(self, title: str, content: str = "", language: str = "markdown", **fields):
        from core.database import Document
        return self._add(Document(id=uuid.uuid4().hex, title=title, language=language, owner=self.owner,
                                  current_content=content, is_active=True, **fields))
