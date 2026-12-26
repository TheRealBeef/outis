#!/usr/bin/env python3
"""Seed a fresh Outis test server for the Android end-to-end tests.

HTTP API only (stdlib, no packages). Run against an empty data dir:

What it makes:
  - the admin account (POST /api/auth/setup), then a cookie session;
  - the fake model endpoint, which the server makes the default chat model;
  - settings: manual approvals (so "approve" shows a card), plan cards only for big tasks;
  - two chats (one real turn through the fake model, one with injected messages);
  - tasks: due today, overdue, one with a checklist, a timed one (shows on the calendar);
  - list "E2E Done list" with 55 completed tasks (one page + "Show more");
  - wiki pages "E2E Home" (links [[E2E Target]]) and "E2E Target";
  - a memory, an entity, a Library document, a project, a workspace file,
    a disabled automation, a Vault entry;
  - the fake host's control port (the fake model server also answers /control/profile,
    ) and a token, for Settings > Model settings.
Email is skipped: there is no offline fake mail server.

Writes the credentials and created ids to --out (JSON) and prints them.
Exit 1 when a required step (account, model) fails; optional items only warn.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import traceback

from outis_client import ApiError, Client

USERNAME = "e2e"
PASSWORD = "e2e-test-pass-123"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://127.0.0.1:7077")
    ap.add_argument("--llm", default="http://127.0.0.1:7078/v1")
    ap.add_argument("--out", default="")
    ap.add_argument("--username", default=USERNAME)
    ap.add_argument("--password", default=PASSWORD)
    a = ap.parse_args()

    c = Client(a.server)
    c.wait_health()
    result: dict = {"server": a.server, "username": a.username, "password": a.password,
                    "created": {}, "warnings": []}
    created = result["created"]

    # ── required ──────────────────────────────────────────────────────────────
    c.post("/api/auth/setup", json_body={"username": a.username, "password": a.password})
    c.post("/api/auth/login", json_body={"username": a.username, "password": a.password, "remember": True})
    ep = c.post("/api/model-endpoints", form={
        "name": "Fake E2E", "base_url": a.llm, "supports_tools": "true", "shared": "true",
        "require_models": "true"})
    created["endpoint"] = ep["id"]
    default = c.get("/api/default-chat")
    if default.get("endpoint_id") != ep["id"]:
        raise SystemExit(f"default chat model not set to the fake endpoint: {default}")
    created["default_chat"] = default
    c.post("/api/auth/settings", json_body={
        "agent_approval_mode": "manual",
        "plan_cards_mode": "big",
    })

    # ── optional: each step warns instead of failing the seed ─────────────────
    def step(name, fn):
        try:
            created[name] = fn()
            print(f"  ok   {name}")
        except Exception as e:  # noqa: BLE001
            msg = f"{name}: {e}"
            result["warnings"].append(msg)
            print(f"  WARN {msg}", file=sys.stderr)
            traceback.print_exc(limit=1, file=sys.stderr)

    today = dt.date.today()

    def chats():
        out = []
        s = c.post("/api/session", form={"endpoint_id": ep["id"], "model": "fake-e2e-kimi-k3"})
        events = c.stream("/api/chat_stream", {"message": "hello", "session": s["id"], "mode": "agent"})
        if not any(e.get("type") == "delta" for e in events):
            raise RuntimeError(f"no streamed reply: {[e.get('type') for e in events]}")
        for _ in range(40):
            row = next((r for r in c.get("/api/sessions") if r.get("id") == s["id"]), {})
            if row.get("name"):
                break
            time.sleep(0.25)
        c.patch(f"/api/session/{s['id']}", form={"name": "E2E Hello chat"})
        out.append({"id": s["id"], "name": "E2E Hello chat"})
        s2 = c.post("/api/session", form={"endpoint_id": ep["id"], "model": "fake-e2e-kimi-k3"})
        c.post(f"/api/session/{s2['id']}/inject_messages", json_body={"messages": [
            {"role": "user", "content": "What is on my list?"},
            {"role": "assistant", "content": "You have **three** seeded tasks."},
        ]})
        c.patch(f"/api/session/{s2['id']}", form={"name": "E2E Seeded chat"})
        out.append({"id": s2["id"], "name": "E2E Seeded chat"})
        return out

    def todos():
        items = [
            {"title": "E2E due today", "due": today.isoformat()},
            {"title": "E2E overdue", "due": (today - dt.timedelta(days=2)).isoformat()},
            {"title": "E2E checklist", "due": today.isoformat(),
             "checklist": ["First step", "Second step"]},
            {"title": "E2E swipe me", "due": today.isoformat()},
            {"title": "E2E edit me", "due": today.isoformat()},
            {"title": "E2E meeting", "start": f"{today.isoformat()}T15:00", "duration": "1h"},
        ]
        out = []
        for it in items:
            r = c.post("/api/todos/items", json_body=it)
            if not r.get("id"):
                raise RuntimeError(f"no id for {it['title']}: {r}")
            out.append({"id": r["id"], "title": it["title"]})
        return out

    def done_page():
        lst = c.post("/api/todos/lists", json_body={"name": "E2E Done list", "kind": "task"})
        if not lst or not lst.get("id"):
            raise RuntimeError(f"no list id: {lst}")
        for i in range(55):
            r = c.post("/api/todos/items", json_body={"title": f"E2E done {i:02d}", "list": lst["id"]})
            c.post(f"/api/todos/items/{r['id']}/complete", params={"done": "true"})
        return {"id": lst["id"], "name": "E2E Done list", "done": 55}

    def wiki():
        target = c.post("/api/vault/page", json_body={
            "folder": "", "title": "E2E Target", "body": "This is the target page.\n", "set": {}})
        home = c.post("/api/vault/page", json_body={
            "folder": "", "title": "E2E Home", "body": "[[E2E Target]]\n", "set": {}})
        review = c.post("/api/vault/page", json_body={
            "folder": "E2E Area", "title": "E2E Reviewed", "body": "- Model: VX\n",
            "set": {"reviewed": time.strftime("%Y-%m-%d"), "review_every": "month", "review": "needs_more",
                    "review_note": "no install date", "todo": ["find the manual", "check pressure"]}})
        return {"home": _page_ref(home), "target": _page_ref(target), "review": _page_ref(review)}

    def memory():
        return c.post("/api/memory/add", json_body={"text": "E2E memory: the user likes green tea.",
                                                     "category": "preference"})

    def entity():
        r = c.post("/api/entities", json_body={"name": "E2E Person", "kind": "person"})
        return {"id": (r or {}).get("id"), "name": "E2E Person"}

    def document():
        r = c.post("/api/document", json_body={"title": "E2E Document", "language": "markdown",
                                                "content": "# E2E Document\n\nSome text.\n", "imported": False})
        return {"id": (r or {}).get("id"), "title": "E2E Document"}

    def project():
        r = c.post("/api/projects", json_body={"name": "E2E Project", "goals": "Test the Android app."})
        return {"id": (r or {}).get("id") or ((r or {}).get("project") or {}).get("id"), "name": "E2E Project"}

    def workspace():
        r = c.post("/api/workspace/files/upload", form={"folder": "Shared"},
                   files={"files": ("e2e-readme.md", "# E2E file\n\nHello from the seed.\n", "text/markdown")})
        return {"path": "Shared/e2e-readme.md", "response": r}

    def automation():
        r = c.post("/api/automations", json_body={"name": "E2E Automation", "prompt": "Say hello.",
                                             "schedule": "daily", "scheduled_time": "09:00",
                                             "output_target": "app"})
        tid = (r or {}).get("id")
        c.post(f"/api/automations/{tid}/pause")
        return {"id": tid, "name": "E2E Automation", "enabled": False}

    def model_control():
        from urllib.parse import urlparse
        port = urlparse(a.llm).port or 80
        c.patch(f"/api/model-hosts/{ep['id']}/options", json_body={"control_port": port, "api_key": "e2e-control-token"})
        return {"control_port": port}

    def vault():
        c.post("/api/keyvault/entries", json_body={"name": "E2E_SEED_KEY", "value": "not-a-real-secret",
                                                    "description": "Seeded by the e2e suite"})
        return {"name": "E2E_SEED_KEY"}

    for name, fn in [("chats", chats), ("todos", todos), ("done_page", done_page), ("wiki", wiki),
                     ("memory", memory), ("entity", entity), ("document", document), ("project", project),
                     ("workspace", workspace), ("automation", automation), ("vault", vault),
                     ("model_control", model_control)]:
        step(name, fn)
    result["skipped"] = ["email: no offline fake mail server; the Email screen shows its no-account state"]

    time.sleep(1)
    text = json.dumps(result, indent=2, default=str)
    if a.out:
        with open(a.out, "w") as f:
            f.write(text)
    print(f"SEED_USERNAME={a.username}")
    print(f"SEED_PASSWORD={a.password}")
    print(f"SEED_WARNINGS={len(result['warnings'])}")
    return 0


def _page_ref(r):
    if not isinstance(r, dict):
        return r
    page = r.get("page") if isinstance(r.get("page"), dict) else r
    return {k: page.get(k) for k in ("id", "path", "title") if k in page}


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as e:
        print(f"seed failed: {e}", file=sys.stderr)
        sys.exit(1)
