"""Forgejo issue tools, split read / write.

find_issues (list / show with comments; ci: Actions state, a failed run's job logs; milestones) and change_issue (create / comment / close / reopen / label). Repo
defaults to the chat's project repo (``code.repo``). Writes run under the normal approval rules; a change in a
project's synced repo starts that project's issue sync so its task follows.
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional, Tuple

from src.constants import (FORGE_ISSUES_TOOL_COMMENTS_MAX, FORGE_ISSUES_TOOL_LIST_MAX, FORGE_ISSUES_TOOL_TEXT_CHARS,
                           ISSUE_TOOL_ACTIONS)
from src.tools.utils import invalid_args, tool_args, tool_ok


def _clip(text: Any, n: int = FORGE_ISSUES_TOOL_TEXT_CHARS) -> str:
    text = str(text or "").strip()
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def _project(ctx: dict) -> Optional[dict]:
    from src.projects import store as projects
    return projects.project_of_session(ctx.get("session_id"), ctx.get("owner"))


def _repo(args: dict, ctx: dict) -> Tuple[str, Optional[str]]:
    """(owner/name, project id when it is the chat project's repo). ValueError with a model-ready message."""
    from src.integrations.forge_issues import ForgeIssuesError, clean_repo
    proj = _project(ctx)
    pid, linked = None, ""
    if proj:
        try:
            from src.projects import code as project_code
            linked = ((project_code.get_code(proj["owner"], proj["id"]).get("repo") or {}).get("full_name")) or ""
            pid = proj["id"]
        except Exception:
            linked = ""
    raw = args.get("repo") or linked
    if not raw:
        raise ValueError("no repo: pass repo (owner/name), or link one to this chat's project (project Code)")
    try:
        repo = clean_repo(raw)
    except ForgeIssuesError as exc:
        raise ValueError(exc.message) from None
    return repo, (pid if linked and linked.lower() == repo.lower() else None)


def _number(args: dict) -> int:
    try:
        n = int(args.get("number") or 0)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        raise ValueError("number (the issue number, e.g. 12) is required")
    return n


def _row(issue: dict) -> str:
    labels = ", ".join(l.get("name", "") for l in issue.get("labels") or () if isinstance(l, dict))
    due = str(issue.get("due_date") or "")[:10]
    bits = [f"#{issue.get('number')} [{issue.get('state')}] {issue.get('title') or ''}".rstrip()]
    if labels:
        bits.append(f"labels: {labels}")
    if due:
        bits.append(f"due {due}")
    if issue.get("comments"):
        bits.append(f"{issue['comments']} comments")
    bits.append(f"updated {str(issue.get('updated_at') or '')[:16]}")
    return " · ".join(bits)


def _client(ctx: dict):
    from src.integrations import forge
    return forge.client_for(ctx.get("owner") or "", by="forge-issues")


def _find(args: dict, ctx: dict) -> str:
    repo, _pid = _repo(args, ctx)
    action = str(args.get("action") or ("show" if args.get("number") else "list"))
    if action not in ISSUE_TOOL_ACTIONS["find_issues"]:
        raise ValueError(f"action is one of {', '.join(ISSUE_TOOL_ACTIONS['find_issues'])}")
    with _client(ctx) as client:
        if action in ("ci", "milestones"):
            from src.integrations import forge_watch
            if action == "milestones":
                return forge_watch.milestones_text(client, repo)
            try:
                run = int(args.get("run") or 0)
            except (TypeError, ValueError):
                raise ValueError("run is a run number, e.g. 7") from None
            return forge_watch.ci_text(client, repo, run=max(0, run))
        if action == "show":
            n = _number(args)
            issue = client.get_issue(repo, n)
            comments = client.comments(repo, n)[-FORGE_ISSUES_TOOL_COMMENTS_MAX:]
            lines = [f"{repo} {_row(issue)}", f"by {((issue.get('user') or {}).get('login')) or '?'} · "
                     f"{issue.get('html_url') or ''}", "", _clip(issue.get("body")) or "(no description)"]
            for c in comments:
                lines += ["", f"— {((c.get('user') or {}).get('login')) or '?'} "
                              f"{str(c.get('created_at') or '')[:16]}:", _clip(c.get("body"))]
            return "\n".join(lines)
        state = str(args.get("state") or "open")
        if state not in ("open", "closed", "all"):
            raise ValueError("state is open, closed or all")
        labels = [str(x) for x in args.get("labels") or () if str(x).strip()]
        limit = max(1, min(int(args.get("limit") or FORGE_ISSUES_TOOL_LIST_MAX), FORGE_ISSUES_TOOL_LIST_MAX))
        rows = client.list_issues(repo, state=state, labels=labels, query=str(args.get("query") or ""), limit=limit)
    head = f"{repo}: {len(rows)} {state} issue(s)" + (" (first {limit})".format(limit=limit) if len(rows) >= limit else "")
    return "\n".join([head] + [_row(r) for r in rows]) if rows else f"{repo}: no {state} issues"


def _label_ids(client, repo: str, names: List[str]) -> List[int]:
    known = {str(l.get("name") or "").lower(): int(l["id"]) for l in client.repo_labels(repo) if l.get("id")}
    missing = [n for n in names if n.lower() not in known]
    if missing:
        raise ValueError(f"no such label(s) in {repo}: {', '.join(missing)}; known: "
                         f"{', '.join(sorted(known)) or 'none'}")
    return [known[n.lower()] for n in names]


def _change(args: dict, ctx: dict) -> Tuple[str, Optional[str]]:
    repo, pid = _repo(args, ctx)
    action = str(args.get("action") or "")
    if action not in ISSUE_TOOL_ACTIONS["change_issue"]:
        raise ValueError(f"action is one of {', '.join(ISSUE_TOOL_ACTIONS['change_issue'])}")
    with _client(ctx) as client:
        if action == "create":
            title = str(args.get("title") or "").strip()
            if not title:
                raise ValueError("title is required to create an issue")
            names = [str(x).strip() for x in args.get("labels") or () if str(x).strip()]
            ids = _label_ids(client, repo, names) if names else []
            issue = client.create_issue(repo, title, str(args.get("body") or ""), labels=ids)
            return f"Created {repo}#{issue.get('number')}: {issue.get('title')} {issue.get('html_url') or ''}", pid
        n = _number(args)
        if action == "comment":
            body = str(args.get("body") or "").strip()
            if not body:
                raise ValueError("body (the comment text) is required")
            c = client.add_comment(repo, n, body)
            return f"Commented on {repo}#{n} {c.get('html_url') or ''}".rstrip(), pid
        if action in ("close", "reopen"):
            issue = client.edit_issue(repo, n, state="closed" if action == "close" else "open")
            return f"{repo}#{n} is {issue.get('state') or ('closed' if action == 'close' else 'open')}", pid
        names = [str(x).strip() for x in args.get("labels") or () if str(x).strip()]
        rows = client.set_labels(repo, n, _label_ids(client, repo, names))
        return f"{repo}#{n} labels: {', '.join(r.get('name', '') for r in rows) or 'none'}", pid


def _follow(ctx: dict, pid: Optional[str]) -> None:
    """The project's synced task follows the change now."""
    if not pid:
        return
    try:
        from core import off_loop
        from src.integrations import forge_issues_sync
        proj = _project(ctx) or {}
        off_loop.fire(forge_issues_sync.sync_project, proj.get("owner") or "", pid)
    except Exception:
        pass


class FindIssuesTool:
    async def execute(self, content: str, ctx: dict) -> dict:
        from src.integrations.forge_issues import ForgeIssuesError
        try:
            args = tool_args(content)
        except ValueError as exc:
            return invalid_args(f"find_issues expects a JSON object ({exc})")
        try:
            out = await asyncio.to_thread(_find, args, ctx)
        except ValueError as exc:
            return invalid_args(f"find_issues: {exc}; nothing ran")
        except ForgeIssuesError as exc:
            return {"error": f"find_issues: {exc.message}", "exit_code": 1}
        return tool_ok(out, trust="untrusted")


class ChangeIssueTool:
    async def execute(self, content: str, ctx: dict) -> dict:
        from src.integrations.forge_issues import ForgeIssuesError
        try:
            args = tool_args(content)
        except ValueError as exc:
            return invalid_args(f"change_issue expects a JSON object ({exc})")
        try:
            out, pid = await asyncio.to_thread(_change, args, ctx)
        except ValueError as exc:
            return invalid_args(f"change_issue: {exc}; nothing ran")
        except ForgeIssuesError as exc:
            return {"error": f"change_issue: {exc.message}", "exit_code": 1}
        _follow(ctx, pid)
        return tool_ok(out, trust="own")

