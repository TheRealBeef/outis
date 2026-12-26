"""Raises TickTickError. Retries 429 / 5xx; non-idempotent only if never sent."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Iterable

import httpx

from src.constants import (
    TICKTICK_API_BASE, TICKTICK_HTTP_RETRIES, TICKTICK_HTTP_TIMEOUT_SECONDS, TICKTICK_RETRY_BASE_SECONDS,
)

logger = logging.getLogger(__name__)

INBOX = "inbox"


class TickTickError(Exception):
    def __init__(self, status: int, message: str, *, ambiguous: bool = False, offline: bool = False):
        super().__init__(f"TickTick HTTP {status}: {message}")
        self.status = status
        # Never sent (DNS/connect)
        self.offline = offline
        self.ambiguous = ambiguous


class TickTickClient:
    def __init__(self, token: str, *, base_url: str = TICKTICK_API_BASE,
                 transport: httpx.AsyncBaseTransport | None = None):
        if not token:
            raise ValueError("TickTick token missing")
        self._base = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            timeout=TICKTICK_HTTP_TIMEOUT_SECONDS, transport=transport,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def _call(self, method: str, path: str, *, json: Any = None, params: dict | None = None,
                    idempotent: bool | None = None) -> Any:
        url = f"{self._base}{path}"
        if idempotent is None:
            idempotent = method != "POST"
        for attempt in range(TICKTICK_HTTP_RETRIES + 1):
            try:
                resp = await self._client.request(method, url, json=json, params=params)
            except httpx.TransportError as exc:
                unsent = isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout))
                if attempt >= TICKTICK_HTTP_RETRIES or not (idempotent or unsent):
                    raise TickTickError(0, f"{type(exc).__name__}: {exc}", ambiguous=not unsent,
                                       offline=unsent) from exc
            else:
                if resp.status_code < 400:
                    if not resp.content or not resp.content.strip():
                        return None
                    try:
                        return resp.json()
                    except ValueError:
                        return resp.text
                retryable = resp.status_code == 429 or (resp.status_code >= 500 and idempotent)
                if not retryable or attempt >= TICKTICK_HTTP_RETRIES:
                    raise TickTickError(resp.status_code, resp.text[:300], ambiguous=resp.status_code >= 500)
            await asyncio.sleep(TICKTICK_RETRY_BASE_SECONDS * (2 ** attempt))
        raise TickTickError(0, "unreachable")

    async def projects(self) -> list[dict]:
        return await self._call("GET", "/project") or []

    async def project_data(self, project_id: str) -> dict:
        """``{project, tasks (open), columns}``; ``inbox`` for inbox."""
        return await self._call("GET", f"/project/{project_id}/data") or {}

    async def create_project(self, project: dict) -> dict:
        return await self._call("POST", "/project", json=project)

    async def update_project(self, project_id: str, project: dict) -> dict:
        return await self._call("POST", f"/project/{project_id}", json=project, idempotent=True)

    async def delete_project(self, project_id: str) -> None:
        await self._call("DELETE", f"/project/{project_id}")

    async def project_groups(self) -> list[dict]:
        return await self._call("GET", "/project/group") or []

    async def create_project_group(self, name: str) -> dict:
        return await self._call("POST", "/project/group", json={"name": name})

    async def update_project_group(self, group_id: str, name: str) -> dict:
        return await self._call("POST", f"/project/group/{group_id}", json={"name": name}, idempotent=True)

    async def delete_project_group(self, group_id: str) -> None:
        await self._call("DELETE", f"/project/group/{group_id}")

    async def tags(self) -> list[dict]:
        return await self._call("GET", "/tag") or []

    async def create_tag(self, name: str, label: str | None = None, color: str | None = None) -> dict:
        body = {"name": name.strip().lower(), "label": (label or name).strip()}
        if color:
            body["color"] = color
        return await self._call("POST", "/tag", json=body)

    async def delete_comment(self, project_id: str, task_id: str, comment_id: str) -> None:
        await self._call("DELETE", f"/project/{project_id}/task/{task_id}/comment/{comment_id}")

    async def columns(self, project_id: str) -> list[dict]:
        return await self._call("GET", f"/project/{project_id}/column") or []

    async def create_column(self, project_id: str, name: str, sort_order: int | None = None) -> dict:
        body: dict = {"name": name}
        if sort_order is not None:
            body["sortOrder"] = int(sort_order)
        return await self._call("POST", f"/project/{project_id}/column", json=body)

    async def update_column(self, project_id: str, column_id: str, name: str,
                            sort_order: int | None = None) -> dict:
        body: dict = {"name": name}
        if sort_order is not None:
            body["sortOrder"] = int(sort_order)
        return await self._call("POST", f"/project/{project_id}/column/{column_id}", json=body, idempotent=True)

    # ── tasks ─────────────────────────────────────────────────────────────────
    async def get_task(self, project_id: str, task_id: str) -> dict:
        return await self._call("GET", f"/project/{project_id}/task/{task_id}")

    async def create_task(self, task: dict) -> dict:
        return await self._call("POST", "/task", json=task)

    async def update_task(self, task_id: str, task: dict) -> dict:
        return await self._call("POST", f"/task/{task_id}", json=task, idempotent=True)

    async def complete_task(self, project_id: str, task_id: str) -> None:
        await self._call("POST", f"/project/{project_id}/task/{task_id}/complete")

    async def delete_task(self, project_id: str, task_id: str) -> None:
        await self._call("DELETE", f"/project/{project_id}/task/{task_id}")

    async def move_tasks(self, moves: Iterable[dict]) -> list[dict]:
        """``moves``: ``{fromProjectId, toProjectId, taskId}`` each."""
        return await self._call("POST", "/task/move", json=list(moves), idempotent=True) or []

    async def completed_tasks(self, start: str, end: str, project_ids: list[str] | None = None) -> list[dict]:
        body: dict[str, Any] = {"startDate": start, "endDate": end}
        if project_ids:
            body["projectIds"] = project_ids
        return await self._call("POST", "/task/completed", json=body, idempotent=True) or []

    async def comments(self, project_id: str, task_id: str) -> list[dict]:
        return await self._call("GET", f"/project/{project_id}/task/{task_id}/comments") or []

    async def add_comment(self, project_id: str, task_id: str, text: str) -> dict:
        return await self._call("POST", f"/project/{project_id}/task/{task_id}/comment", json={"title": text})

    async def preferences(self) -> dict:
        return await self._call("POST", "/preference", idempotent=True) or {}
