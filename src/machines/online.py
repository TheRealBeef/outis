"""Machine online status (TCP connect to the SSH port, cached) and Wake-on-LAN.

Online: one connect per machine per ``MACHINES_ONLINE_TTL_SECONDS``, never more often, whoever asks; the
address is the machine's SSH target (the Run on host machine without one uses the Run on host target). A
check never wakes anything (sshd is not socket-activated; no magic packet).

Wake: button only (admin, human; src/machines/routes.py). The magic packet goes out from the app container
(``outis``: needs host networking to reach the LAN broadcast) or from the Run on host machine over its SSH
(``host``: fixed python3 one-liner, MAC and broadcast validated and quoted). ``auto`` = outis when the
container runs on host networking (``OUTIS_CONTAINER_NETWORK_MODE=host``), else host when Run on host is set,
else outis. Agent sandbox egress is never touched.
"""
from __future__ import annotations

import asyncio
import os
import shlex
import socket
import time
from typing import Any, Dict, Optional, Tuple

from core.timefmt import now_iso
from src.constants import (CONTAINER_NETWORK_MODE_ENV, MACHINE_WOL_BROADCAST_DEFAULT, MACHINE_WOL_PORT,
                           MACHINES_ONLINE_PROBE_TIMEOUT_SECONDS, MACHINES_ONLINE_TTL_SECONDS)
from src.machines import store

_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_LOCK: Optional[asyncio.Lock] = None


def _split_target(target: str, port: Any) -> Tuple[str, int]:
    host = target.rsplit("@", 1)[-1]
    try:
        p = int(port or 0)
    except (TypeError, ValueError):
        p = 0
    return host, p or 22


def address(m: Dict[str, Any]) -> Optional[Tuple[str, int]]:
    """(host, port) the check connects to, or None (nothing to check)."""
    if m.get("ssh_target"):
        return _split_target(m["ssh_target"], m.get("port"))
    if m.get("run_on_host"):
        from src.sandbox.remote_shell import host_profile
        prof = host_profile()
        if prof:
            return _split_target(prof["target"], prof.get("port"))
    return None


async def _probe(host: str, port: int) -> bool:
    try:
        _r, w = await asyncio.wait_for(asyncio.open_connection(host, port),
                                       timeout=MACHINES_ONLINE_PROBE_TIMEOUT_SECONDS)
    except (OSError, asyncio.TimeoutError, ValueError):
        return False
    w.close()
    try:
        await asyncio.wait_for(w.wait_closed(), timeout=1)
    except (OSError, asyncio.TimeoutError):
        pass
    return True


async def _one(m: Dict[str, Any]) -> Dict[str, Any]:
    addr = address(m)
    wake = bool(m.get("mac"))
    if addr is None:
        return {"state": "unknown", "checked_at": now_iso(), "address": "", "can_wake": wake}
    up = await _probe(*addr)
    return {"state": "online" if up else "offline", "checked_at": now_iso(), "address": f"{addr[0]}:{addr[1]}",
            "can_wake": wake}


def cached() -> Dict[str, Dict[str, Any]]:
    """Last known status per machine (no network)."""
    names = set(store.names())
    return {n: dict(v[1]) for n, v in _CACHE.items() if n in names}


async def statuses(force: bool = False) -> Dict[str, Dict[str, Any]]:
    """Status of every machine; stale ones (older than the TTL) checked again, all at once."""
    global _LOCK
    if _LOCK is None:
        _LOCK = asyncio.Lock()
    rows = await asyncio.to_thread(store.all_machines)
    async with _LOCK:
        now = time.monotonic()
        due = [m for m in rows if force or m["name"] not in _CACHE
               or now - _CACHE[m["name"]][0] >= MACHINES_ONLINE_TTL_SECONDS]
        if due:
            results = await asyncio.gather(*(_one(m) for m in due))
            for m, res in zip(due, results):
                _CACHE[m["name"]] = (time.monotonic(), res)
    return {m["name"]: dict(_CACHE[m["name"]][1]) for m in rows if m["name"] in _CACHE}


async def status(name: str) -> Optional[Dict[str, Any]]:
    return (await statuses()).get(str(name or "").lower())


def forget(name: str = "") -> None:
    if name:
        _CACHE.pop(name, None)
    else:
        _CACHE.clear()


class WakeError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def magic_packet(mac: str) -> bytes:
    raw = bytes.fromhex(store.clean_mac(mac).replace(":", ""))
    return b"\xff" * 6 + raw * 16


def sender(m: Dict[str, Any]) -> str:
    """``outis`` or ``host`` for this machine's packet."""
    via = m.get("wol_via") or "auto"
    if via != "auto":
        return via
    if os.environ.get(CONTAINER_NETWORK_MODE_ENV, "").strip().lower() == "host":
        return "outis"
    from src.sandbox.remote_shell import host_profile
    return "host" if host_profile() else "outis"


def _send_local(packet: bytes, bcast: str) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(packet, (bcast, MACHINE_WOL_PORT))


_HOST_SENDER = ("import socket,sys;m=bytes.fromhex(sys.argv[1]);s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);"
                "s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1);"
                "s.sendto(b'\\xff'*6+m*16,(sys.argv[2],int(sys.argv[3])));print('sent')")


def host_wake_script(mac: str, bcast: str) -> str:
    hexmac = store.clean_mac(mac).replace(":", "")
    bcast = store.clean_broadcast(bcast) or MACHINE_WOL_BROADCAST_DEFAULT
    return " ".join(["python3", "-I", "-c", shlex.quote(_HOST_SENDER), shlex.quote(hexmac), shlex.quote(bcast),
                     str(MACHINE_WOL_PORT)]) + "\n"


async def wake(name: str) -> Dict[str, Any]:
    m = store.get(name)
    if m is None:
        raise WakeError(404, f"No machine named {name}.")
    if not m["mac"]:
        raise WakeError(400, f"{m['name']} has no MAC address (Settings > Integrations > Machines).")
    bcast = m["wol_broadcast"] or MACHINE_WOL_BROADCAST_DEFAULT
    via = sender(m)
    if via == "host":
        from src.sandbox.remote_shell import host_profile, run_remote
        prof = host_profile()
        if not prof:
            raise WakeError(400, "Run on host is not set up (OUTIS_HOST_SHELL_SSH_TARGET); pick 'Outis' as the "
                                 "wake sender or set it up.")
        res = await run_remote(host_wake_script(m["mac"], bcast), tool="bash", timeout=15,
                               profile={**prof, "workdir": "", "label": "host"}, raw=True)
        if res.get("exit_code") or "sent" not in str(res.get("output") or ""):
            raise WakeError(502, "The Run on host machine could not send the packet: "
                                 + str(res.get("error") or res.get("output") or "no answer")[:300])
    else:
        try:
            await asyncio.to_thread(_send_local, magic_packet(m["mac"]), bcast)
        except OSError as exc:
            raise WakeError(502, f"Could not send the packet from the Outis container: {exc.strerror or exc}") from None
    forget(m["name"])
    return {"machine": m["name"], "sent": True, "via": via, "broadcast": bcast}
