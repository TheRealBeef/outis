"""A small stdlib HTTP client for an Outis server (cookie session), used by seed.py.

No third-party packages, so it runs with any Python 3.9+.
"""
from __future__ import annotations

import http.cookiejar
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class ApiError(RuntimeError):
    def __init__(self, method: str, path: str, status: int, body: str):
        super().__init__(f"{method} {path} -> {status}: {body[:400]}")
        self.status = status
        self.body = body


class Client:
    def __init__(self, base: str, timeout: float = 60.0):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(self.jar))

    # ── low level ─────────────────────────────────────────────────────────────
    def request(self, method: str, path: str, *, params=None, json_body=None, form=None, files=None,
                headers=None, raw: bool = False, timeout: float | None = None):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = None
        hdrs = {"Accept": "application/json"}
        if json_body is not None:
            data = json.dumps(json_body).encode()
            hdrs["Content-Type"] = "application/json"
        elif files:
            boundary = "----outis" + uuid.uuid4().hex
            data = _multipart(boundary, form or {}, files)
            hdrs["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif form is not None:
            data = urllib.parse.urlencode(form).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        hdrs.update(headers or {})
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with self.opener.open(req, timeout=timeout or self.timeout) as resp:
                body = resp.read()
        except urllib.error.HTTPError as e:
            raise ApiError(method, path, e.code, e.read().decode(errors="replace")) from None
        if raw:
            return body
        text = body.decode(errors="replace")
        try:
            return json.loads(text) if text else None
        except ValueError:
            return text

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)

    def put(self, path, **kw):
        return self.request("PUT", path, **kw)

    def patch(self, path, **kw):
        return self.request("PATCH", path, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)

    def wait_health(self, seconds: float = 90.0) -> None:
        end = time.time() + seconds
        while True:
            try:
                self.get("/api/health", timeout=3)
                return
            except Exception:
                if time.time() > end:
                    raise
                time.sleep(0.5)

    def stream(self, path: str, form: dict, timeout: float = 120.0) -> list[dict]:
        """POST a form to an SSE route and collect the JSON events."""
        boundary = "----outis" + uuid.uuid4().hex
        data = _multipart(boundary, form, {})
        req = urllib.request.Request(self.base + path, data=data, method="POST", headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}", "Accept": "text/event-stream"})
        events = []
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                for line in resp:
                    line = line.decode(errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        events.append(json.loads(payload))
                    except ValueError:
                        events.append({"raw": payload})
        except urllib.error.HTTPError as e:
            raise ApiError("POST", path, e.code, e.read().decode(errors="replace")) from None
        return events


def _multipart(boundary: str, form: dict, files: dict) -> bytes:
    out = bytearray()
    for k, v in form.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n".encode()
        out += str(v).encode() + b"\r\n"
    for k, (name, content, ctype) in files.items():
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\n"
                f"Content-Type: {ctype}\r\n\r\n").encode()
        out += (content if isinstance(content, bytes) else content.encode()) + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out)
