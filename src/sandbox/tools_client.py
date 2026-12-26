"""Outis tool client for agent scripts. Stdlib only.

Held call raises ``OutisToolError(held=True)``; token only via fd ``ODY_TOOLS_FD``.
"""
import json
import os
import socket
import sys

_SOCK = ""
_TOKEN = ""
_TIMEOUT = 180


class OutisToolError(Exception):
    def __init__(self, message, held=False, result=None):
        super().__init__(message)
        self.held = bool(held)
        self.result = result


OdysseusToolError = OutisToolError


def _configure(sock, token, timeout=None):
    global _SOCK, _TOKEN, _TIMEOUT
    _SOCK, _TOKEN = str(sock or ""), str(token or "")
    if timeout:
        _TIMEOUT = int(timeout)


def _configure_from_fd(timeout=None):
    """Read {sock, token} once from ODY_TOOLS_FD fd, close it, drop var. No fd: no bridge."""
    raw = os.environ.pop("ODY_TOOLS_FD", "")
    try:
        fd = int(raw)
    except ValueError:
        return
    try:
        with os.fdopen(fd, "rb", closefd=True) as fh:
            data = fh.read(65536)
        config = json.loads(data.decode("utf-8") or "{}")
    except (OSError, ValueError):
        return
    _configure(config.get("sock"), config.get("token"), timeout)


def _address(path):
    return "\0" + path[1:] if path.startswith("@") else path


def call(tool, args=None, **kwargs):
    """Call Outis tool; returns result dict.
    Raises OutisToolError when refused, held or failed."""
    if not _SOCK or not _TOKEN:
        raise OutisToolError("The Outis tool bridge is not available in this run.")
    payload = dict(args or {})
    payload.update(kwargs)
    request = json.dumps({"token": _TOKEN, "tool": str(tool), "args": payload}) + "\n"
    try:
        conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.settimeout(_TIMEOUT)
        conn.connect(_address(_SOCK))
    except OSError as exc:
        raise OutisToolError(f"The Outis tool bridge is not reachable: {exc}") from None
    try:
        conn.sendall(request.encode("utf-8"))
        data = bytearray()
        while not data.endswith(b"\n"):
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
    finally:
        conn.close()
    try:
        response = json.loads(data.decode("utf-8") or "{}")
    except ValueError:
        raise OutisToolError("The Outis tool bridge sent an unreadable reply.") from None
    if not response.get("ok"):
        raise OutisToolError(str(response.get("error") or "tool call failed"),
                                held=response.get("held"), result=response.get("result"))
    return response.get("result")


def _cli_args(argv):
    if len(argv) == 1 and argv[0].lstrip().startswith("{"):
        return json.loads(argv[0])
    out = {}
    for item in argv:
        key, sep, value = item.partition("=")
        if not sep:
            raise OutisToolError(f"expected key=value, got {item!r}")
        try:
            out[key] = json.loads(value)
        except ValueError:
            out[key] = value
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: ody TOOL [key=value ... | JSON]", file=sys.stderr)
        return 2
    try:
        result = call(argv[0], _cli_args(argv[1:]))
    except OutisToolError as exc:
        print(("held for approval: " if exc.held else "error: ") + str(exc), file=sys.stderr)
        return 3 if exc.held else 1
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    _configure_from_fd()
    sys.exit(main())
