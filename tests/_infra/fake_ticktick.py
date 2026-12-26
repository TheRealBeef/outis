from __future__ import annotations

import itertools
import json
from datetime import datetime, timedelta, timezone

import httpx

INBOX_ID = "inbox1234"


def _stamp() -> str:
    """``modifiedTime`` now, microseconds so same-second edits order."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+0000")


class FakeTickTick:
    def __init__(self):
        self.projects: dict[str, dict] = {}
        self.groups: list[dict] = []
        self.tag_rows: list[dict] = []
        self.tasks: dict[str, dict] = {}
        self.trashed: dict[str, dict] = {}
        self.trash_get = True
        self.delete_noop = False
        self.empty_get = False
        self.completed_cap = 0
        self.completed_by_date = False
        self.columns: dict[str, list[dict]] = {}
        self.comments: dict[str, list[dict]] = {}
        self.calls: list[tuple[str, str]] = []
        self.sent_tasks: list[dict] = []
        self.fail: dict[str, int] = {}
        self.fail_after: dict[str, int] = {}
        self.roll_repeats = False
        self._ids = itertools.count(1)

    def add_project(self, pid, name, **extra):
        self.projects[pid] = {"id": pid, "name": name, "kind": "TASK", "closed": False, **extra}
        return self.projects[pid]

    def add_task(self, tid, project_id, title, **extra):
        task = {"id": tid, "projectId": project_id, "title": title, "status": 0, "priority": 0,
                "kind": "TEXT", "etag": f"e{next(self._ids)}", **extra}
        self.tasks[tid] = task
        return task

    @staticmethod
    def _dated(body):
        """Task body as TickTick stores it: null date fields left out."""
        return {k: v for k, v in (body or {}).items() if not (k in ("startDate", "dueDate") and v is None)}

    @staticmethod
    def _in_range(task, body):
        """completedTime within startDate..endDate (no completedTime = always)."""
        done = (task.get("completedTime") or "")[:19]
        start, end = (body.get("startDate") or "")[:19], (body.get("endDate") or "")[:19]
        return not done or ((not start or done >= start) and (not end or done <= end))

    def trash_task(self, tid):
        """Delete in TickTick (to its Trash)."""
        self.trashed[tid] = self.tasks.pop(tid)

    def restore_task(self, tid):
        """Restore from TickTick's Trash (new etag)."""
        self.tasks[tid] = self.trashed.pop(tid)
        self.touch(tid)

    def touch(self, tid, **changes):
        self.tasks[tid].update(changes)
        self.tasks[tid]["etag"] = f"e{next(self._ids)}"
        if "modifiedTime" not in changes:
            self.tasks[tid]["modifiedTime"] = _stamp()

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _json(self, status, body=None):
        return httpx.Response(status, json=body) if body is not None else httpx.Response(status)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        response = self._handle_inner(request)
        path = request.url.path.removeprefix("/open/v1")
        if path in self.fail_after:
            return self._json(self.fail_after.pop(path), {"error": "late boom"})
        return response

    def _handle_inner(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/open/v1")
        self.calls.append((request.method, path))
        if path in self.fail:
            return self._json(self.fail[path], {"error": "boom"})
        body = json.loads(request.content) if request.content else None
        parts = [p for p in path.split("/") if p]
        method = request.method
        if method == "GET" and path == "/project":
            return self._json(200, list(self.projects.values()))
        if method == "POST" and path == "/project":
            pid = f"proj{next(self._ids)}"
            self.projects[pid] = {"closed": False, "kind": "TASK", **(body or {}), "id": pid}
            return self._json(200, self.projects[pid])
        if method == "POST" and len(parts) == 3 and parts[0] == "project" and parts[2] == "column":
            cid = f"col{next(self._ids)}"
            column = {"sortOrder": 0, **(body or {}), "id": cid, "projectId": parts[1]}
            self.columns.setdefault(parts[1], []).append(column)
            return self._json(200, column)
        if method == "POST" and len(parts) == 4 and parts[0] == "project" and parts[2] == "column":
            for column in self.columns.get(parts[1], []):
                if column["id"] == parts[3]:
                    column.update(body or {})
                    return self._json(200, column)
            return self._json(404)
        if method == "POST" and len(parts) == 2 and parts[0] == "project" and parts[1] in self.projects:
            self.projects[parts[1]].update(body or {})
            return self._json(200, self.projects[parts[1]])
        if method == "DELETE" and len(parts) == 2 and parts[0] == "project":
            if self.projects.pop(parts[1], None) is None:
                return self._json(404)
            for tid in [t for t, task in self.tasks.items() if task["projectId"] == parts[1]]:
                self.tasks.pop(tid)
            return self._json(200)
        if method == "POST" and path == "/project/group":
            gid = f"grp{next(self._ids)}"
            self.groups.append({"id": gid, **(body or {})})
            return self._json(200, self.groups[-1])
        if method == "POST" and len(parts) == 3 and parts[:2] == ["project", "group"]:
            for g in self.groups:
                if g["id"] == parts[2]:
                    g.update(body or {})
                    return self._json(200, g)
            return self._json(404)
        if method == "DELETE" and len(parts) == 3 and parts[:2] == ["project", "group"]:
            before = len(self.groups)
            self.groups = [g for g in self.groups if g["id"] != parts[2]]
            return self._json(200) if len(self.groups) < before else self._json(404)
        if method == "POST" and path == "/tag":
            self.tag_rows.append(dict(body or {}))
            return self._json(200, body)
        if method == "GET" and len(parts) == 5 and parts[4] == "comments":
            return self._json(200, self.comments.get(parts[3], []))
        if method == "POST" and len(parts) == 5 and parts[4] == "comment":
            self.comments.setdefault(parts[3], []).append({"id": f"c{next(self._ids)}", "title": (body or {}).get("title")})
            return self._json(200, {})
        if method == "GET" and path == "/project/group":
            return self._json(200, self.groups)
        if method == "GET" and path == "/tag":
            return self._json(200, self.tag_rows)
        if method == "GET" and len(parts) == 3 and parts[0] == "project" and parts[2] == "data":
            pid = INBOX_ID if parts[1] == "inbox" else parts[1]
            if pid != INBOX_ID and pid not in self.projects:
                return self._json(404)
            tasks = [t for t in self.tasks.values() if t["projectId"] == pid and t["status"] == 0]
            project = self.projects.get(pid, {"id": INBOX_ID, "name": "Inbox"})
            return self._json(200, {"project": project, "tasks": tasks, "columns": self.columns.get(pid, [])})
        if method == "GET" and len(parts) == 4 and parts[0] == "project" and parts[2] == "task":
            if self.empty_get:
                return self._json(200)
            task = self.tasks.get(parts[3]) or (self.trashed.get(parts[3]) if self.trash_get else None)
            return self._json(200, task) if task else self._json(404)
        if method == "POST" and path == "/task/completed":
            rows = [t for t in self.tasks.values()
                    if t["status"] == 2 and (not self.completed_by_date or self._in_range(t, body or {}))]
            return self._json(200, rows[:self.completed_cap] if self.completed_cap else rows)
        if method == "POST" and path == "/task":
            tid = f"new{next(self._ids)}"
            self.sent_tasks.append(dict(body or {}))
            task = {**self._dated(body), "id": tid, "status": body.get("status", 0), "etag": f"e{next(self._ids)}",
                    "modifiedTime": _stamp()}
            task.setdefault("projectId", INBOX_ID)
            self.tasks[tid] = task
            return self._json(200, task)
        if method == "POST" and path == "/task/move":
            out = []
            for move in body or []:
                task = self.tasks.get(move["taskId"])
                if task:
                    task["projectId"] = move["toProjectId"]
                    task["etag"] = f"e{next(self._ids)}"
                    out.append({"id": task["id"], "etag": task["etag"]})
            return self._json(200, out)
        if method == "POST" and len(parts) == 2 and parts[0] == "task":
            task = self.tasks.get(parts[1]) or (self.trashed.get(parts[1]) if self.trash_get else None)
            if task is None:
                return self._json(404)
            self.sent_tasks.append(dict(body or {}))
            task.update(self._dated(body))
            for key in ("startDate", "dueDate"):
                if (body or {}).get(key, "") is None:
                    task.pop(key, None)
            task["etag"] = f"e{next(self._ids)}"
            task["modifiedTime"] = _stamp()
            return self._json(200, task)
        if method == "POST" and len(parts) == 5 and parts[4] == "complete":
            task = self.tasks.get(parts[3])
            if task is None:
                return self._json(404)
            if self.roll_repeats and task.get("repeatFlag") and task.get("dueDate"):
                due = datetime.strptime(task["dueDate"][:19], "%Y-%m-%dT%H:%M:%S") + timedelta(days=1)
                task["dueDate"] = due.strftime("%Y-%m-%dT%H:%M:%S.000+0000")
            else:
                task.update(status=2, completedTime=datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S.000+0000"))
            task["etag"] = f"e{next(self._ids)}"
            return self._json(200)
        if method == "DELETE" and len(parts) == 4 and parts[2] == "task":
            if self.delete_noop and parts[3] in self.tasks:
                return self._json(200)
            if parts[3] in self.tasks:
                self.trash_task(parts[3])
                return self._json(200)
            return self._json(404)
        return self._json(404, {"error": f"unhandled {method} {path}"})
