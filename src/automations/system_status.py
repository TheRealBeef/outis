"""built-in ``system_status``: service probes, last backup, data-disk space, sandbox reachability.

Notifies (source ``system_status``) only when a check's status differs from the last run; state per owner in
``SYSTEM_STATUS_STATE_FILE``. No model.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import socket
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

ACTION = "system_status"
OK, DEGRADED, DOWN, DISABLED = "ok", "degraded", "down", "disabled"
_RANK = {OK: 0, DISABLED: 0, DEGRADED: 1, DOWN: 2}


def _check(name: str, status: str, detail: str) -> Dict[str, str]:
    return {"name": name, "status": status, "detail": detail}


async def _services() -> List[Dict[str, str]]:
    from src.app.service_health import collect_service_health
    try:
        out = await collect_service_health(None)
    except Exception:
        logger.debug("system status: service probes failed", exc_info=True)
        return [_check("services", DOWN, "service probes failed")]
    return [_check(s.get("name") or "?", s.get("status") or DOWN, s.get("detail") or "")
            for s in out.get("services") or [] if s.get("status") != DISABLED]


def _backup(owner: Optional[str], now: datetime) -> Dict[str, str]:
    from src.constants import SYSTEM_STATUS_BACKUP_STALE_HOURS
    from src.data import backup_schedule
    info = backup_schedule.automation_info(owner)
    if info is None or info.get("status") != "active":
        return _check("backup", DISABLED, "Data Backup automation off")
    last = info.get("last_run")
    if not last:
        return _check("backup", DEGRADED, "no backup run yet")
    status = str(last.get("status") or "")
    when = str(last.get("at") or "")
    age_h = None
    try:
        at = datetime.fromisoformat(when.replace("Z", "+00:00"))
        age_h = (now - (at if at.tzinfo else at.replace(tzinfo=timezone.utc))).total_seconds() / 3600
    except ValueError:
        pass
    if status in ("error", "failed"):
        err = str(last.get("error") or status or "failed")[:160]
        return _check("backup", DOWN, f"last backup {when[:16]} failed: {err}")
    if status == "aborted":
        return _check("backup", DEGRADED, f"last backup {when[:16]} was stopped before it finished")
    if age_h is not None and age_h > SYSTEM_STATUS_BACKUP_STALE_HOURS:
        return _check("backup", DEGRADED, f"last backup {age_h / 24:.1f} days ago")
    return _check("backup", OK, f"last backup {when[:16]} ok")


def _disk() -> Dict[str, str]:
    from src.constants import DATA_DIR, SYSTEM_STATUS_DISK_DEGRADED_PCT, SYSTEM_STATUS_DISK_DOWN_PCT
    try:
        du = shutil.disk_usage(DATA_DIR)
    except OSError:
        return _check("disk", DOWN, "data folder not readable")
    pct = du.free / du.total * 100 if du.total else 0.0
    gb = du.free / 1024 ** 3
    detail = f"{gb:.1f} GB free ({pct:.0f}%) for data"
    if pct < SYSTEM_STATUS_DISK_DOWN_PCT:
        return _check("disk", DOWN, detail)
    if pct < SYSTEM_STATUS_DISK_DEGRADED_PCT:
        return _check("disk", DEGRADED, detail)
    return _check("disk", OK, detail)


def _ssh_banner(host: str, port: int, timeout: float) -> bool:
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        return sock.recv(64).startswith(b"SSH-")


def _sandbox() -> Dict[str, str]:
    """TCP + SSH banner of the agent sandbox (no login, nothing run)."""
    from src.constants import SYSTEM_STATUS_PROBE_TIMEOUT_SECONDS
    from src.sandbox.remote_shell import remote_port, remote_target
    target = remote_target()
    if not target:
        return _check("sandbox", DISABLED, "no sandbox container configured")
    host = target.rsplit("@", 1)[-1]
    port_text = remote_port()
    if host.startswith("[") and "]" in host:
        host = host[1:host.index("]")]
    port = int(port_text) if port_text.isdigit() else 22
    try:
        ok = _ssh_banner(host, port, SYSTEM_STATUS_PROBE_TIMEOUT_SECONDS)
    except (OSError, socket.timeout):
        return _check("sandbox", DOWN, "sandbox SSH not reachable")
    return _check("sandbox", OK if ok else DEGRADED, "sandbox SSH reachable" if ok else "no SSH greeting")


async def collect(owner: Optional[str], now: Optional[datetime] = None) -> List[Dict[str, str]]:
    now = now or datetime.now(timezone.utc)
    checks = await _services()
    checks.append(await asyncio.to_thread(_backup, owner, now))
    checks.append(await asyncio.to_thread(_disk))
    checks.append(await asyncio.to_thread(_sandbox))
    return checks


def _key(owner: Optional[str]) -> str:
    return str(owner or "")


def load_state(owner: Optional[str]) -> Dict[str, str]:
    from src.constants import SYSTEM_STATUS_STATE_FILE
    try:
        with open(SYSTEM_STATUS_STATE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    row = data.get(_key(owner)) if isinstance(data, dict) else None
    return {str(k): str(v) for k, v in (row or {}).get("checks", {}).items()} if isinstance(row, dict) else {}


def save_state(owner: Optional[str], checks: List[Dict[str, str]], now: datetime) -> None:
    from core.atomic_io import atomic_write_json
    from src.constants import SYSTEM_STATUS_STATE_FILE
    try:
        with open(SYSTEM_STATUS_STATE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data[_key(owner)] = {"at": now.isoformat(), "checks": {c["name"]: c["status"] for c in checks}}
    try:
        os.makedirs(os.path.dirname(SYSTEM_STATUS_STATE_FILE), exist_ok=True)
        atomic_write_json(SYSTEM_STATUS_STATE_FILE, data, indent=1)
    except OSError:
        logger.warning("system status state not saved", exc_info=True)


def _norm(status: str) -> str:
    return OK if status in (OK, DISABLED, "") else status


def changes(before: Dict[str, str], checks: List[Dict[str, str]]) -> List[Tuple[Dict[str, str], str]]:
    """(check, previous status) where ok / degraded / down moved; unseen and disabled count as ok."""
    return [(c, before.get(c["name"], OK)) for c in checks
            if _norm(before.get(c["name"], OK)) != _norm(c["status"])]


def summary(checks: List[Dict[str, str]]) -> str:
    bad = [c for c in checks if _RANK.get(c["status"], 0)]
    return "All checks ok." if not bad else f"{len(bad)} problem{'s' if len(bad) != 1 else ''}: " + "; ".join(
        f"{c['name']} {c['status']} ({c['detail']})" for c in bad)


async def run(owner: Optional[str], now: Optional[datetime] = None) -> Tuple[str, bool, bool]:
    """(text, ok, changed); notifies when changed."""
    now = now or datetime.now(timezone.utc)
    checks = await collect(owner, now)
    before = await asyncio.to_thread(load_state, owner)
    moved = changes(before, checks)
    await asyncio.to_thread(save_state, owner, checks, now)
    text = summary(checks)
    ok = not any(_RANK.get(c["status"], 0) for c in checks)
    if moved:
        lines = [f"{c['name']}: {prev} -> {c['status']} ({c['detail']})" for c, prev in moved]
        worse = any(_RANK.get(c["status"], 0) > _RANK.get(prev, 0) for c, prev in moved)
        title = "System status: all ok again" if ok else f"System status: {summary(checks).split(':')[0]}"
        try:
            from src.notify import notifications
            await notifications.notify("system_status", title, "\n".join(lines + ["", text]), owner=owner or None,
                                       priority="high" if worse else "default", tags="warning" if worse else "",
                                       ref="system-status", open="#open=automations")
        except Exception:
            logger.debug("system status notification not sent", exc_info=True)
        text = "Changed: " + "; ".join(lines) + "\n" + text
    return text, ok, bool(moved)
