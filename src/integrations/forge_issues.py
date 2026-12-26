"""Forgejo issues API client (issues, comments, labels, state) for the project issue sync and the find_issues /
change_issue tools.

The one app-side forge HTTP client: through the egress proxy, redirects never followed (the token stays on the
forge). Token + client: ``forge.client_for`` (Keys entry, sent only when scoped to the forge host). Settings never
widen egress.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import quote

import httpx

from src.constants import (EGRESS_PROXY_URL, FORGE_API_REPLY_MAX_BYTES, FORGE_API_TIMEOUT_SECONDS,
                           FORGE_ISSUES_MAX_PAGES, FORGE_ISSUES_PAGE_SIZE)

REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


class ForgeIssuesError(Exception):
    """``offline``: forge not reached (retry later, not the request's fault); ``status``: HTTP code or 0."""

    def __init__(self, message: str, *, status: int = 0, offline: bool = False):
        super().__init__(message)
        self.message, self.status, self.offline = message, status, offline


def clean_repo(value: Any) -> str:
    text = str(value or "").strip().strip("/")
    if text.endswith(".git"):
        text = text[:-4]
    if not REPO_RE.fullmatch(text):
        raise ForgeIssuesError(f"repo must be owner/name, got {text[:80]!r}")
    return text


def _no_redirect(resp: httpx.Response) -> None:
    if resp.is_redirect:
        raise ForgeIssuesError(f"forge answered a redirect ({resp.status_code}); not followed (check the forge URL)",
                               status=resp.status_code)


class ForgeIssuesClient:
    """Blocking client (sync runs off the loop; tools call it through ``asyncio.to_thread``). ``token`` "" =
    anonymous (public repos)."""

    def __init__(self, base_url: str, token: str, *, transport: Optional[httpx.BaseTransport] = None):
        if not base_url:
            raise ForgeIssuesError("no forge URL (Settings > Integrations > Git forge)")
        self._web = base_url.rstrip("/")
        self._base = self._web + "/api/v1"
        kw: Dict[str, Any] = {"transport": transport} if transport is not None else {"proxy": EGRESS_PROXY_URL}
        headers = {"Accept": "application/json", "User-Agent": "outis-forge"}
        if token:
            headers["Authorization"] = f"token {token}"
        self._http = httpx.Client(timeout=FORGE_API_TIMEOUT_SECONDS, headers=headers, follow_redirects=False, **kw)

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _call(self, method: str, path: str, *, json: Any = None, params: Optional[dict] = None) -> Any:
        try:
            resp = self._http.request(method, self._base + path, json=json, params=params)
        except httpx.TransportError as exc:
            raise ForgeIssuesError(f"forge not reachable ({type(exc).__name__})", offline=True) from exc
        _no_redirect(resp)
        if resp.status_code >= 400:
            why = {401: "token refused", 403: "not allowed", 404: "not found"}.get(resp.status_code, "forge error")
            if resp.status_code in (502, 503, 504):
                raise ForgeIssuesError(f"forge not reachable ({resp.status_code})", status=resp.status_code,
                                       offline=True)
            detail = ""
            try:
                body = resp.json()
                detail = str(body.get("message") or "")[:200] if isinstance(body, dict) else ""
            except ValueError:
                pass
            raise ForgeIssuesError(f"{why} ({resp.status_code} {method} {path})" + (f": {detail}" if detail else ""),
                                   status=resp.status_code)
        if len(resp.content) > FORGE_API_REPLY_MAX_BYTES:
            raise ForgeIssuesError("forge answer too large")
        if not resp.content.strip():
            return None
        try:
            return resp.json()
        except ValueError as exc:
            raise ForgeIssuesError("forge answer is not JSON") from exc

    def list_issues(self, repo: str, *, state: str = "open", since: str = "", labels: Iterable[str] = (),
                    query: str = "", limit: int = 0) -> List[dict]:
        """Issues only (no pull requests), newest change first; all pages up to FORGE_ISSUES_MAX_PAGES or ``limit``."""
        repo = clean_repo(repo)
        out: List[dict] = []
        params: Dict[str, Any] = {"state": state, "type": "issues", "limit": FORGE_ISSUES_PAGE_SIZE,
                                  "sort": "recentupdate"}
        if since:
            params["since"] = since
        if labels:
            params["labels"] = ",".join(labels)
        if query:
            params["q"] = query
        for page in range(1, FORGE_ISSUES_MAX_PAGES + 1):
            rows = self._call("GET", f"/repos/{repo}/issues", params={**params, "page": page}) or []
            if not isinstance(rows, list):
                raise ForgeIssuesError("issue list: not a list")
            out.extend(r for r in rows if isinstance(r, dict) and not r.get("pull_request"))
            if len(rows) < FORGE_ISSUES_PAGE_SIZE or (limit and len(out) >= limit):
                break
        return out[:limit] if limit else out

    def get_issue(self, repo: str, number: int) -> dict:
        return self._call("GET", f"/repos/{clean_repo(repo)}/issues/{int(number)}") or {}

    def create_issue(self, repo: str, title: str, body: str = "", *, labels: Iterable[int] = ()) -> dict:
        data: Dict[str, Any] = {"title": title, "body": body}
        if labels:
            data["labels"] = list(labels)
        return self._call("POST", f"/repos/{clean_repo(repo)}/issues", json=data) or {}

    def edit_issue(self, repo: str, number: int, **fields: Any) -> dict:
        """PATCH title / body / state ("open" | "closed")."""
        return self._call("PATCH", f"/repos/{clean_repo(repo)}/issues/{int(number)}", json=fields) or {}

    def commits(self, repo: str, *, since: str = "", limit: int = 50) -> List[dict]:
        params: Dict[str, Any] = {"limit": max(1, min(int(limit), FORGE_ISSUES_PAGE_SIZE)), "stat": "false",
                                  "verification": "false", "files": "false"}
        if since:
            params["since"] = since
        rows = self._call("GET", f"/repos/{clean_repo(repo)}/commits", params=params) or []
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    def comments(self, repo: str, number: int) -> List[dict]:
        rows = self._call("GET", f"/repos/{clean_repo(repo)}/issues/{int(number)}/comments") or []
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    def add_comment(self, repo: str, number: int, body: str) -> dict:
        return self._call("POST", f"/repos/{clean_repo(repo)}/issues/{int(number)}/comments", json={"body": body}) or {}

    def repo_labels(self, repo: str) -> List[dict]:
        rows = self._call("GET", f"/repos/{clean_repo(repo)}/labels", params={"limit": FORGE_ISSUES_PAGE_SIZE}) or []
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    def set_labels(self, repo: str, number: int, label_ids: Iterable[int]) -> List[dict]:
        """Replace the issue's labels."""
        rows = self._call("PUT", f"/repos/{clean_repo(repo)}/issues/{int(number)}/labels",
                          json={"labels": [int(i) for i in label_ids]}) or []
        return rows if isinstance(rows, list) else []


    def list_repos(self, *, limit: int = 0) -> List[dict]:
        """Repos the token's account can see (own, org, collaborator), newest change first."""
        out: List[dict] = []
        for page in range(1, FORGE_ISSUES_MAX_PAGES + 1):
            rows = self._call("GET", "/user/repos", params={"limit": FORGE_ISSUES_PAGE_SIZE, "page": page}) or []
            if not isinstance(rows, list):
                raise ForgeIssuesError("repo list: not a list")
            out.extend(r for r in rows if isinstance(r, dict) and r.get("full_name"))
            if len(rows) < FORGE_ISSUES_PAGE_SIZE or (limit and len(out) >= limit):
                break
        out.sort(key=lambda r: str(r.get("updated_at") or ""), reverse=True)
        return out[:limit] if limit else out

    def get_repo(self, repo: str) -> dict:
        return self._call("GET", f"/repos/{clean_repo(repo)}") or {}

    def create_repo(self, name: str, *, private: bool = True, description: str = "") -> dict:
        """New repo in the token's account (project purge keeps a repo without a remote)."""
        return self._call("POST", "/user/repos", json={"name": name, "private": private,
                                                        "description": description[:255]}) or {}

    def action_tasks(self, repo: str, *, limit: int) -> Optional[List[dict]]:
        """Forgejo Actions tasks (one per job run), newest first; None when the forge has no such API."""
        try:
            body = self._call("GET", f"/repos/{clean_repo(repo)}/actions/tasks", params={"limit": limit, "page": 1})
        except ForgeIssuesError as exc:
            if exc.status in (404, 405):
                return None
            raise
        rows = (body or {}).get("workflow_runs") if isinstance(body, dict) else body
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    def commit_status(self, repo: str, ref: str) -> dict:
        """Combined commit status of ``ref`` (Actions post one per job)."""
        return self._call("GET", f"/repos/{clean_repo(repo)}/commits/{quote(ref, safe='')}/status") or {}

    def milestones(self, repo: str, *, state: str = "open") -> List[dict]:
        rows = self._call("GET", f"/repos/{clean_repo(repo)}/milestones",
                          params={"state": state, "limit": FORGE_ISSUES_PAGE_SIZE}) or []
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    def contents(self, repo: str, path: str = "", *, ref: str = "") -> Any:
        """Directory listing (list) or file entry (dict) at ``path``."""
        sub = "/" + quote(path.strip("/")) if path.strip("/") else ""
        return self._call("GET", f"/repos/{clean_repo(repo)}/contents{sub}", params={"ref": ref} if ref else None)

    def _text(self, url: str, *, max_bytes: int) -> Optional[str]:
        """GET text; None on 404 / an HTML page (sign-in wall) / too large."""
        try:
            resp = self._http.get(url, headers={"Accept": "text/plain, */*"})
        except httpx.TransportError as exc:
            raise ForgeIssuesError(f"forge not reachable ({type(exc).__name__})", offline=True) from exc
        _no_redirect(resp)
        if resp.status_code in (404, 410):
            return None
        if resp.status_code >= 400:
            raise ForgeIssuesError(f"forge error ({resp.status_code} GET)", status=resp.status_code,
                                   offline=resp.status_code in (502, 503, 504))
        if "html" in resp.headers.get("content-type", "") or len(resp.content) > max_bytes:
            return None
        return resp.content.decode("utf-8", errors="replace")

    def raw_file(self, repo: str, path: str, *, ref: str = "", max_bytes: int = FORGE_API_REPLY_MAX_BYTES
                 ) -> Optional[str]:
        url = f"{self._base}/repos/{clean_repo(repo)}/raw/{quote(path.strip('/'))}"
        return self._text(url + (f"?ref={quote(ref, safe='')}" if ref else ""), max_bytes=max_bytes)

    def job_log(self, repo: str, run: int, job: int) -> Optional[str]:
        """Plain log of job ``job`` (0-based) of run ``run``: the web log route (Forgejo has no API one);
        None when the forge does not hand it to the token."""
        return self._text(f"{self._web}/{clean_repo(repo)}/actions/runs/{int(run)}/jobs/{int(job)}/logs",
                          max_bytes=FORGE_API_REPLY_MAX_BYTES)


def issue_url(issue: dict) -> str:
    return str(issue.get("html_url") or "")


def label_names(issue: dict) -> List[str]:
    return sorted({str(l.get("name") or "").strip() for l in issue.get("labels") or () if isinstance(l, dict)} - {""})


def due_of(issue: dict) -> str:
    """Issue due date, else its milestone's; ISO text or ""."""
    due = issue.get("due_date") or ((issue.get("milestone") or {}).get("due_on") if isinstance(
        issue.get("milestone"), dict) else None)
    return str(due or "")
