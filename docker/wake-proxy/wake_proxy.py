#!/usr/bin/env python3
"""Wake-on-connect TCP proxy (docker/wake-on-lan.yml, docker/portainer-stack.yml).

Each route is a listen port on LISTEN_HOST forwarded to a port on TARGET_HOST. For each connection:
  1. Try to connect to the route's target port.
  2. If that fails, send a Wake-on-LAN magic packet and keep retrying,
     resending the packet every RESEND_S, until WAKE_TIMEOUT_S.
  3. Once connected, pipe bytes both ways until either side closes.

One wake runs at a time for the machine; connections on every route wait on
the same wake. Deterministic, no LLM involved. Stdlib only.

"""

import asyncio
import functools
import logging
import os
import socket
import sys
import time

LISTEN_HOST = os.environ.get("LISTEN_HOST", "172.17.0.1")
TARGET_HOST = os.environ.get("TARGET_HOST", "")
ROUTES = os.environ.get("ROUTES", "11236:1236,11238:1238")
WOL_MAC = os.environ.get("WOL_MAC", "")
WOL_BROADCAST = os.environ.get("WOL_BROADCAST", "255.255.255.255")
WOL_PORT = int(os.environ.get("WOL_PORT", "9"))
WAKE_TIMEOUT_S = float(os.environ.get("WAKE_TIMEOUT_S", "300"))
RESEND_S = float(os.environ.get("RESEND_S", "30"))
CONNECT_TIMEOUT_S = float(os.environ.get("CONNECT_TIMEOUT_S", "2"))

log = logging.getLogger("wake-proxy")

_wake_task: "asyncio.Task | None" = None


def parse_routes(text: str) -> "list[tuple[int, int]]":
    routes = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        listen, _, target = part.partition(":")
        routes.append((int(listen), int(target or listen)))
    if not routes or len({r[0] for r in routes}) != len(routes):
        raise ValueError(f"bad ROUTES: {text!r}")
    return routes


def magic_packet(mac: str) -> bytes:
    raw = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    if len(raw) != 6:
        raise ValueError(f"bad MAC: {mac!r}")
    return b"\xff" * 6 + raw * 16


def send_wol() -> None:
    pkt = magic_packet(WOL_MAC)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(pkt, (WOL_BROADCAST, WOL_PORT))
    log.info("magic packet sent to %s via %s:%d", WOL_MAC, WOL_BROADCAST, WOL_PORT)


async def try_connect(port: int):
    """One connection attempt. Returns (reader, writer) or None."""
    try:
        return await asyncio.wait_for(asyncio.open_connection(TARGET_HOST, port), CONNECT_TIMEOUT_S)
    except (OSError, asyncio.TimeoutError):
        return None


async def wake_until_reachable(port: int) -> bool:
    """Send WoL and poll until the target port accepts a connection or we time out."""
    start = time.monotonic()
    last_sent = 0.0
    while True:
        elapsed = time.monotonic() - start
        if elapsed >= WAKE_TIMEOUT_S:
            log.error("wake timed out after %.0fs", elapsed)
            return False
        if time.monotonic() - last_sent >= RESEND_S or last_sent == 0.0:
            try:
                send_wol()
            except OSError as e:
                log.error("sending magic packet failed: %s", e)
            last_sent = time.monotonic()
        conn = await try_connect(port)
        if conn:
            conn[1].close()
            log.info("target reachable after %.1fs", time.monotonic() - start)
            return True
        await asyncio.sleep(2)


async def ensure_awake(port: int) -> bool:
    """Join the in-flight wake, or start one (polling this route's port)."""
    global _wake_task
    if _wake_task is None or _wake_task.done():
        _wake_task = asyncio.create_task(wake_until_reachable(port))
    if await asyncio.shield(_wake_task):
        return True
    deadline = time.monotonic() + WAKE_TIMEOUT_S
    while time.monotonic() < deadline:
        conn = await try_connect(port)
        if conn:
            conn[1].close()
            return True
        await asyncio.sleep(2)
    return False


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:
            if writer.can_write_eof():
                writer.write_eof()
        except (OSError, RuntimeError):
            pass


async def handle(port: int, client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
    peer = client_w.get_extra_info("peername")
    conn = await try_connect(port)
    if conn is None:
        log.info("target :%d down, waking (client %s)", port, peer)
        if not await ensure_awake(port):
            client_w.close()
            return
        conn = await try_connect(port)
        if conn is None:
            log.error("target :%d reachable during wake but connect failed now", port)
            client_w.close()
            return
    target_r, target_w = conn
    try:
        await asyncio.gather(pipe(client_r, target_w), pipe(target_r, client_w))
    finally:
        for w in (target_w, client_w):
            try:
                w.close()
            except OSError:
                pass


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    if not TARGET_HOST or not WOL_MAC:
        log.error("TARGET_HOST and WOL_MAC are required")
        sys.exit(2)
    magic_packet(WOL_MAC)
    routes = parse_routes(ROUTES)
    servers = []
    for listen, target in routes:
        servers.append(await asyncio.start_server(functools.partial(handle, target), LISTEN_HOST, listen))
        log.info("listening on %s:%d -> %s:%d", LISTEN_HOST, listen, TARGET_HOST, target)
    log.info("wake timeout %.0fs", WAKE_TIMEOUT_S)
    await asyncio.gather(*(s.serve_forever() for s in servers))


if __name__ == "__main__":
    asyncio.run(main())
