"""Forgejo issues <-> project task list (src/integrations/forge_issues_sync.py) and the find_issues /
change_issue tools, against a fake Forgejo API (httpx MockTransport)."""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from tests.helpers.import_state import clear_fake_database_modules
from tests.projects._projects_helpers import db, settings  # noqa: F401

clear_fake_database_modules()

from src.integrations import forge_issues_sync as fis
from src.integrations.forge_issues import ForgeIssuesClient  # noqa: E402
from src.projects import code as project_code  # noqa: E402
from src.projects import store as projects  # noqa: E402
from src.tasks import write as w  # noqa: E402

FORGE = "https://forge.example"
REPO = "me/robot"


def _stamp(dt):
    return dt.replace(microsecond=0).isoformat() + "Z"


class FakeForgejo:
    """Issues of any repo; ``clock`` moves on each write so updated_at orders edits."""

    def __init__(self):
        self.issues = {}
        self.comments = {}
        self.labels = {1: "bug", 2: "ui"}
        self.calls = []
        self.down = False
        self.clock = datetime.now(timezone.utc).replace(tzinfo=None)

    def tick(self):
        self.clock = max(datetime.now(timezone.utc).replace(tzinfo=None), self.clock + timedelta(seconds=1))
        return _stamp(self.clock)

    def add(self, repo, title, *, state="open", body="", labels=(), due=None, number=None):
        number = number or (max([n for (r, n) in self.issues if r == repo] or [0]) + 1)
        self.issues[(repo, number)] = {
            "number": number, "title": title, "body": body, "state": state,
            "labels": [{"id": i, "name": n} for i, n in self.labels.items() if n in labels],
            "due_date": due, "milestone": None, "updated_at": self.tick(), "comments": 0,
            "html_url": f"{FORGE}/{repo}/issues/{number}", "user": {"login": "me"}, "pull_request": None}
        return self.issues[(repo, number)]

    def edit(self, repo, number, **fields):
        self.issues[(repo, number)].update(fields, updated_at=self.tick())

    def transport(self):
        return httpx.MockTransport(self._handle)

    def _handle(self, request):
        if self.down:
            raise httpx.ConnectError("down", request=request)
        path = request.url.path[len("/api/v1"):]
        self.calls.append((request.method, path))
        parts = path.strip("/").split("/")
        repo = f"{parts[1]}/{parts[2]}"
        if request.method == "GET" and parts[3:] == ["issues"]:
            q = request.url.params
            state, since = q.get("state", "open"), q.get("since")
            rows = [i for (r, _n), i in self.issues.items() if r == repo
                    and (state == "all" or i["state"] == state) and (not since or i["updated_at"] >= since)]
            page, limit = int(q.get("page", 1)), int(q.get("limit", 50))
            return httpx.Response(200, json=rows[(page - 1) * limit: page * limit])
        if request.method == "POST" and parts[3:] == ["issues"]:
            body = json.loads(request.content)
            names = [self.labels[i] for i in body.get("labels") or ()]
            return httpx.Response(201, json=self.add(repo, body["title"], body=body.get("body") or "", labels=names))
        if parts[3:4] == ["labels"]:
            return httpx.Response(200, json=[{"id": i, "name": n} for i, n in self.labels.items()])
        number = int(parts[4])
        key = (repo, number)
        if key not in self.issues:
            return httpx.Response(404, json={"message": "not found"})
        if parts[5:] == ["comments"]:
            if request.method == "POST":
                c = {"body": json.loads(request.content)["body"], "user": {"login": "me"},
                     "created_at": self.tick(), "html_url": f"{FORGE}/{repo}/issues/{number}#c"}
                self.comments.setdefault(key, []).append(c)
                return httpx.Response(201, json=c)
            return httpx.Response(200, json=self.comments.get(key, []))
        if parts[5:] == ["labels"] and request.method == "PUT":
            ids = json.loads(request.content)["labels"]
            self.edit(repo, number, labels=[{"id": i, "name": self.labels[i]} for i in ids])
            return httpx.Response(200, json=self.issues[key]["labels"])
        if request.method == "PATCH":
            self.edit(repo, number, **json.loads(request.content))
            return httpx.Response(201, json=self.issues[key])
        return httpx.Response(200, json=self.issues[key])


@pytest.fixture
def env(db, monkeypatch):
    from core import hooks
    from src.integrations import forge
    fake = FakeForgejo()
    monkeypatch.setattr(forge, "forge_url", lambda: FORGE)
    monkeypatch.setattr(project_code, "machine_names", lambda: [])
    monkeypatch.setattr("src.integrations.forge.client_for", lambda owner, **kw: ForgeIssuesClient(FORGE, "tok",
                                                                                    transport=fake.transport()))
    state = {}
    monkeypatch.setattr(fis, "load_state", lambda owner, pid: dict(state.get((owner, pid), {})))
    monkeypatch.setattr(fis, "_save_state",
                        lambda owner, pid, **kw: state.setdefault((owner, pid), {}).update(kw) or state[(owner, pid)])
    notices = []
    monkeypatch.setattr("src.notify.notifications.spawn", lambda *a, **kw: notices.append((a, kw)))
    activity = []
    monkeypatch.setattr("core.activity_log.record", lambda *a, **kw: activity.append((a, kw)))
    changed = []
    monkeypatch.setitem(hooks._HOOKS, "tasks.changed", [lambda owner: changed.append(owner),
                                                        fis.on_tasks_changed])
    fis._DIRTY.clear()
    db.fake, db.state, db.notices, db.activity, db.changed = fake, state, notices, activity, changed
    return db


def _project(owner="alice", name="Robot", repo=REPO):
    pid = projects.create(owner, name)["id"]
    project_code.set_code(owner, pid, {"repo": repo})
    fis.enable(owner, pid)
    return pid


def _sync(owner, pid):
    out = fis.sync_project(owner, pid)
    assert out.get("ok"), out
    return out


def _tasks(db, owner="alice", pid=None):
    list_id = project_code.get_code(owner, pid)["issues_sync"]["task_list_id"]
    with db.SessionLocal() as s:
        rows = s.query(db.TaskItem).filter_by(owner=owner, list_id=list_id).all()
        for r in rows:
            s.expunge(r)
    return {r.title: r for r in rows}


def _edit(db, fn):
    with db.SessionLocal() as s:
        out = fn(s)
        s.commit()
        return out


def test_new_task_in_the_list_opens_an_issue_once(env):
    pid = _project()
    _sync("alice", pid)
    list_id = project_code.get_code("alice", pid)["issues_sync"]["task_list_id"]
    _edit(env, lambda s: w.create_item(s, "alice", list_id=list_id, title="Add dark mode", content="Like the app"))
    out = _sync("alice", pid)
    assert out["issues_made"] == 1
    made = [i for i in env.fake.issues.values() if i["title"] == "Add dark mode"]
    assert len(made) == 1 and made[0]["body"] == "Like the app"
    _sync("alice", pid)
    assert len([i for i in env.fake.issues.values() if i["title"] == "Add dark mode"]) == 1
    # done tasks and subtasks don't open issues
    done = _edit(env, lambda s: w.create_item(s, "alice", list_id=list_id, title="Already done").id)
    _edit(env, lambda s: w.set_done(s, "alice", done, True))
    parent = _tasks(env, pid=pid)["Add dark mode"].id
    _edit(env, lambda s: w.create_item(s, "alice", list_id=list_id, title="Sub step", parent_id=parent))
    _sync("alice", pid)
    assert {i["title"] for i in env.fake.issues.values()} == {"Add dark mode"}


def test_ticktick_and_issue_sync_on_one_task_do_not_ping_pong(env):
    """TickTick's own stamps (sync_pending) follow our writes; a TickTick-side edit reaches the issue once."""
    env.fake.add(REPO, "Fix login")
    pid = _project()
    _sync("alice", pid)
    tid = _tasks(env, pid=pid)["Fix login"].id
    _edit(env, lambda s: (setattr(s.get(env.TaskItem, tid), "sync_pending", None),
                          setattr(s.get(env.TaskItem, tid), "remote_id", "tt1")))
    env.fake.edit(REPO, 1, title="From forge")
    _sync("alice", pid)
    assert _tasks(env, pid=pid)["From forge"].sync_pending == "update"
    _edit(env, lambda s: (setattr(s.get(env.TaskItem, tid), "title", "From TickTick"),
                          setattr(s.get(env.TaskItem, tid), "sync_pending", None)))
    _sync("alice", pid)
    assert env.fake.issues[(REPO, 1)]["title"] == "From TickTick"
    assert _tasks(env, pid=pid)["From TickTick"].sync_pending is None
    env.fake.calls.clear()
    _sync("alice", pid)
    assert [c for c in env.fake.calls if c[0] != "GET"] == []


# ── trust: issue text is outside content both ways (security review F2) ──
