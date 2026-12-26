"""Shared stand-ins for per-area collaborators: auth manager, IMAP connection, skills manager,
DB session protocol.

Each records what was asked of it and keeps only the surface the app calls.
A test that needs another method or failure adds a keyword (or subclasses);
it does not grow its own copy. Limits: no real IMAP grammar (one-command
parsing, fixed responses), no skill-file IO.
"""

from __future__ import annotations

import re
from typing import Any, Iterable
from unittest.mock import MagicMock


class FakeAuthManager:
    """``auth_manager`` stand-in: configured; ``users`` known, ``admins`` get every privilege.

    ``sessions`` maps cookie token -> user or ``(user, device_id)``.
    """

    def __init__(self, users: Iterable[str] = ("alice", "bob"), admins: Iterable[str] = ("alice",),
                 privileges: dict | None = None, sessions: dict | None = None, configured: bool = True):
        users = list(users)
        self.admins = set(admins)
        self.users = {u: {"role": "admin" if u in self.admins else "user"} for u in users}
        self.privileges = dict(privileges or {})
        self.sessions = {t: (v if isinstance(v, tuple) else (v, None)) for t, v in (sessions or {}).items()}
        self.is_configured = configured

    def is_admin(self, user):
        return user in self.admins

    def get_privileges(self, user):
        return {} if user in self.admins else dict(self.privileges.get(user, {}))

    def validate_token(self, token):
        return token in self.sessions

    def get_username_for_token(self, token):
        return (self.sessions.get(token) or (None, None))[0]

    def session_device_id(self, token):
        return (self.sessions.get(token) or (None, None))[1]


class FakeImap:
    """IMAP connection over ``boxes``: ``{folder: [{"uid", "raw", "flags"}]}``; ``log`` = commands.

    ``read_only=True`` fails any write (STORE / COPY / MOVE / EXPUNGE / APPEND).
    ``fail`` = exception raised by every command (unreachable account).
    """

    WRITES = ("STORE", "COPY", "MOVE", "EXPUNGE", "APPEND", "DELETE")

    def __init__(self, boxes: dict | None = None, *, read_only: bool = False, fail: BaseException | None = None,
                 folders: Iterable[str] | None = None):
        self.boxes = {k: [dict(m) for m in v] for k, v in (boxes or {"INBOX": []}).items()}
        for msgs in self.boxes.values():
            for m in msgs:
                m["uid"] = int(m.get("uid") or 0)
                m["flags"] = set(m.get("flags") or ())
                raw = m.get("raw") or b""
                m["raw"] = raw.encode() if isinstance(raw, str) else raw
        self.folders = list(folders or self.boxes)
        self.read_only, self.fail = read_only, fail
        self.folder, self.selected_readonly = None, None
        self.log: list[tuple] = []
        self.logged_out = 0

    def _check(self, cmd):
        self.log.append(cmd if isinstance(cmd, tuple) else (cmd,))
        if self.fail is not None:
            raise self.fail

    def login(self, user, password):
        self._check(("LOGIN", user))
        return "OK", [b"logged in"]

    def logout(self):
        self.logged_out += 1
        self.log.append(("LOGOUT",))
        return "BYE", [b""]

    def noop(self):
        self._check(("NOOP",))
        return "OK", [b""]

    def list(self, *args):
        self._check(("LIST",))
        return "OK", [f'(\\HasNoChildren) "/" "{f}"'.encode() for f in self.folders]

    def select(self, mailbox="INBOX", readonly=False):
        self._check(("SELECT", mailbox, readonly))
        name = str(mailbox).strip('"')
        if name not in self.boxes:
            return "NO", [b"no such mailbox"]
        self.folder, self.selected_readonly = name, readonly
        return "OK", [str(len(self.boxes[name])).encode()]

    def _msgs(self):
        return self.boxes.get(self.folder or "INBOX", [])

    def _by_uid(self, uid_set) -> list[dict]:
        text = uid_set.decode() if isinstance(uid_set, bytes) else str(uid_set)
        want = set()
        for part in text.split(","):
            if ":" in part:
                lo, hi = part.split(":", 1)
                hi_n = max([m["uid"] for m in self._msgs()] or [0]) if hi == "*" else int(hi)
                want.update(range(int(lo), hi_n + 1))
            elif part.strip():
                want.add(int(part))
        return [m for m in self._msgs() if m["uid"] in want]

    def _search(self, criteria: str) -> list[dict]:
        msgs = self._msgs()
        if "UNSEEN" in criteria:
            msgs = [m for m in msgs if "\\Seen" not in m["flags"]]
        elif re.search(r"\bSEEN\b", criteria):
            msgs = [m for m in msgs if "\\Seen" in m["flags"]]
        mid = re.search(r'HEADER Message-ID "([^"]*)"', criteria)
        if mid:
            msgs = [m for m in msgs if mid.group(1).encode() in m["raw"]]
        return msgs

    def uid(self, command, *args):
        cmd = str(command).upper()
        self._check((cmd, *args))
        if cmd in self.WRITES and (self.read_only or self.selected_readonly):
            raise AssertionError(f"mailbox write {cmd} on a read-only connection")
        if cmd == "SEARCH":
            hits = self._search(" ".join(str(a) for a in args if a))
            return "OK", [" ".join(str(m["uid"]) for m in hits).encode()]
        if cmd == "FETCH":
            uid_set, query = args[0], str(args[-1]).upper()
            out = []
            for m in self._by_uid(uid_set):
                flags = " ".join(sorted(m["flags"]))
                if "FLAGS" in query and "RFC822" not in query and "BODY" not in query:
                    out.append(f"{m['uid']} (UID {m['uid']} FLAGS ({flags}))".encode())
                    continue
                body = m["raw"]
                if "HEADER" in query:
                    body = body.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
                out.append((f"{m['uid']} (UID {m['uid']} FLAGS ({flags}) RFC822 {{{len(body)}}}".encode(), body))
                out.append(b")")
            return "OK", out or [None]
        if cmd == "STORE":
            uid_set, op, flags = args[0], str(args[1]), str(args[2]).strip("()").split()
            for m in self._by_uid(uid_set):
                (m["flags"].update if op.startswith("+") else m["flags"].difference_update)(flags)
            return "OK", [b""]
        if cmd in ("COPY", "MOVE"):
            uid_set, target = args[0], str(args[1]).strip('"')
            moved = self._by_uid(uid_set)
            self.boxes.setdefault(target, []).extend(dict(m, flags=set(m["flags"])) for m in moved)
            if cmd == "MOVE":
                self.boxes[self.folder] = [m for m in self._msgs() if m not in moved]
            return "OK", [b""]
        if cmd == "EXPUNGE":
            self.boxes[self.folder] = [m for m in self._msgs() if "\\Deleted" not in m["flags"]]
            return "OK", [b""]
        return "BAD", [f"unsupported {cmd}".encode()]

    def expunge(self):
        return self.uid("EXPUNGE")


class FakeSkills:
    """Skills manager over ``rows`` (dicts with ``name``); records ``updated`` / ``audits`` / ``necessity``."""

    def __init__(self, rows: Iterable[dict] = (), bodies: dict | None = None):
        self.rows = [dict(r) for r in rows]
        self.bodies = dict(bodies or {})
        self.updated: list[tuple] = []
        self.audits: list[tuple] = []
        self.necessity: list[tuple] = []

    def _row(self, name) -> dict | None:
        return next((r for r in self.rows if r.get("name") == name), None)

    def load(self, owner=None):
        return [dict(r) for r in self.rows]

    def index_for(self, owner=None, **_kw):
        return [{k: r.get(k) for k in ("name", "description", "category", "status") if k in r} for r in self.rows]

    def read_skill_md(self, name, owner=None):
        return self.bodies.get(name, "")

    def update_skill(self, name, fields, owner=None):
        self.updated.append((name, dict(fields), owner))
        row = self._row(name)
        if row is not None:
            row.update(fields)
        return row is not None

    def set_audit(self, name, verdict=None, **kw):
        self.audits.append((name, verdict, kw))
        row = self._row(name)
        if row is not None:
            row["audit_verdict"] = verdict
            row.update({k: v for k, v in kw.items() if v is not None and k not in ("owner", "by_teacher")})

    def set_necessity(self, name, necessary, redundant_with=None, reason="", owner=None, kind=None):
        self.necessity.append((name, necessary, redundant_with, reason, owner))
        row = self._row(name)
        if row is not None:
            row["necessity"] = {"necessary": bool(necessary), "redundant_with": list(redundant_with or []),
                                "reason": str(reason or ""), **({"kind": kind} if kind else {})}


def message(uid: int, subject: str = "Hello", sender: str = "a@example.com", body: str = "Hi",
            message_id: str | None = None, flags: Iterable[str] = (), **headers: Any) -> dict:
    """``FakeImap`` box entry with an RFC 822 ``raw``."""
    lines = [f"From: {sender}", f"Subject: {subject}", f"Message-ID: {message_id or f'<m{uid}@example.com>'}"]
    lines += [f"{k.replace('_', '-')}: {v}" for k, v in headers.items()]
    raw = ("\r\n".join(lines) + "\r\n\r\n" + body).encode()
    return {"uid": uid, "raw": raw, "flags": set(flags)}


class SessionCM:
    """Mixin: fake DB session usable as ``with SessionLocal() as db:`` (enter = self, exit = close())."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        close = getattr(self, "close", None)
        if close is not None:
            close()
        return False


def session_magic(**kwargs):
    """MagicMock DB session for ``with SessionLocal() as db:`` (enter = itself, exit = close())."""
    db = MagicMock(**kwargs)
    db.__enter__.return_value = db
    db.__exit__.side_effect = lambda *exc: (db.close(), False)[1]
    return db
