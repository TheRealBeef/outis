"""Fill an empty Outis with the demo content of ``content.py`` through its API (own data folder)."""
from __future__ import annotations

import datetime as dt
import http.cookiejar
import json
import secrets
import urllib.error
import urllib.request

from scripts.dev.demo import content as D


class Api:
    def __init__(self, base: str):
        self.base, self.jar = base, http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def sign_in(self, user: str) -> list[dict]:
        """First account of an empty Outis; returns the cookies for a browser."""
        creds = {"username": user, "password": secrets.token_urlsafe(18)}
        self("POST", "/api/auth/setup", creds)
        self("POST", "/api/auth/login", creds)
        return [{"name": c.name, "value": c.value, "url": self.base} for c in self.jar]

    def upload(self, name: str, data: bytes) -> dict:
        """One Gallery picture: {id, vault_path, ...}."""
        edge = secrets.token_hex(12)
        body = (f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="{name}.webp"\r\n'
                "Content-Type: image/webp\r\n\r\n").encode() + data + f"\r\n--{edge}--\r\n".encode()
        return self("POST", "/api/gallery/upload", raw=(body, f"multipart/form-data; boundary={edge}"))

    def ask(self, sid: str, text: str) -> None:
        """One agent turn, read to its end."""
        self("POST", "/api/chat_stream", form={"session": sid, "message": text, "mode": "agent"}, stream=True)

    def __call__(self, method: str, path: str, body=None, form: dict | None = None, raw: tuple[bytes, str] | None = None, stream: bool = False):
        head, data = {"Origin": self.base}, None
        if raw is not None:
            data, head["Content-Type"] = raw
        elif form is not None:
            from urllib.parse import urlencode
            data, head["Content-Type"] = urlencode(form).encode(), "application/x-www-form-urlencoded"
        elif body is not None:
            data, head["Content-Type"] = json.dumps(body).encode(), "application/json"
        req = urllib.request.Request(self.base + path, method=method, data=data, headers=head)
        try:
            with self.opener.open(req, timeout=60) as r:
                got = r.read()
                return got if stream else json.loads(got or b"{}")
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{method} {path}: {exc.code} {exc.read()[:400]!r}")


def day(offset: int) -> str:
    return (dt.date.today() + dt.timedelta(days=offset)).isoformat()


def seed(api: Api, pictures: dict[str, bytes]) -> dict[str, str]:
    """Everything in ``content``; returns project name -> id."""
    ids: dict[str, str] = {}
    made = {name: api.upload(name.rstrip("?").replace(".", ""), data) for name, data in pictures.items()}
    for cat in dict.fromkeys(p[1] for p in D.PROJECTS):
        api("POST", "/api/projects/categories", {"name": cat})
    for name, cat, stage, prio, target, waiting, goal, log, steps in D.PROJECTS:
        out = api("POST", "/api/projects", {"name": name, "category": cat, "goals": goal + "\n\nSee " + ", ".join(f"[[{t}]]" for t in D.related(name)) + "."})
        pid = ids[name] = (out.get("project") or out)["id"]
        for ago, kind, text in log:
            api("POST", f"/api/projects/{pid}/log", {"text": text, "kind": kind, "when": day(-ago)})
        patch = {"priority": prio, "picture": made[name]["id"]}
        if target is not None:
            patch["target"] = day(target)
        if waiting:
            patch["waiting"] = {"text": waiting, "since": day(-12)}
        if stage != "active":
            patch["stage"] = stage
        api("PATCH", f"/api/projects/{pid}", patch)
        api("PUT", f"/api/projects/{pid}/card/summary", {"summary": {"tldr": goal, "by": "user", "updated_at": f"{day(0)}T08:00:00Z"}})
        for step in steps:
            api("POST", "/api/todos/items", {"title": step, "project": pid})
        for text in D.DONE.get(name, []):
            task = api("POST", "/api/todos/items", {"title": text, "project": pid})
            api("POST", f"/api/todos/items/{task['id']}/complete", {})
    for folder, title, body in D.PAGES:
        api("POST", "/api/vault/page", {"folder": folder, "title": title,
                                       "body": body + "\n\nSee also " + ", ".join(f"[[{t}]]" for t in D.related(title)) + "."})
    for name, kind, title, note in D.PEOPLE:
        api("POST", "/api/entities", {"name": name, "kind": kind, "summary": note, **({"title": title} if title else {})})
    for title, off, at, prio, project in D.TASKS:
        api("POST", "/api/todos/items", {"title": title, "due": day(off) + (f"T{at}" if at else ""), "priority": prio,
                                         **({"project": ids[project]} if project else {})})
    for project, off, kind, text in D.MILESTONES:
        api("POST", f"/api/timeline/project/{ids[project]}", {"kind": kind, "when": day(off), "text": text})
    for project, ago, kind, text in D.HISTORY:
        api("POST", f"/api/projects/{ids[project]}/log", {"text": text, "kind": kind, "when": day(-ago)})
    for project, section, table, rows in D.TABLES:
        api("PATCH", f"/api/projects/{ids[project]}/sections/{section}", {"table": table, "rows": rows})
    return ids
