"""Git forge settings. Admin only, agent-protected.

Settings never widen egress (stack env only).
"""
from __future__ import annotations

import re
import socket
import ssl
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from core.lru import LRU
from src.constants import (APP_SOURCE_COMMIT, EGRESS_PROXY_URL, FORGE_AGENT_NAME_DEFAULT, FORGE_CACHE_MAX,
                           FORGE_IDENTITY_CACHE_SECONDS, FORGE_IDENTITY_FAIL_CACHE_SECONDS,
                           FORGE_PROBE_TIMEOUT_SECONDS, FORGE_SANDBOX_GIT_DIR, FORGE_STATUS_CACHE_SECONDS,
                           FORGE_TOKEN_ENV, FORGE_VAULT_ENTRY_DEFAULT)

SETTING_KEYS = ("forge_url", "forge_vault_entry", "outis_source_repo")
IDENTITY_KEYS = ("forge_commit_name", "forge_commit_email", "forge_agent_name", "forge_agent_email")

_URL_RE = re.compile(r"https?://[A-Za-z0-9.-]+(?::\d{1,5})?(?:/[A-Za-z0-9._~/-]*)?")
_EXPLICIT_PORT_RE = re.compile(r"https?://[^/:]+:(\d+)")
HTTP_NOTE = "plain HTTP (same-host only)"
_REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_NAME_RE = re.compile(r"[^\x00-\x1f\x7f\"\\<>]{1,100}")
_EMAIL_RE = re.compile(r"[^\s\x00-\x1f\x7f\"\\<>@]{1,64}@[^\s\x00-\x1f\x7f\"\\<>@]{1,190}")
_ENTRY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_MAX = 500


def _label(key: str) -> str:
    try:
        from src.settings.sections import label_of
        return label_of(key)
    except Exception:
        return key


def _fail(key: str, what: str) -> ValueError:
    return ValueError(f"{_label(key)} must be {what} ({key})")


def _port_ok(url: str) -> bool:
    m = _EXPLICIT_PORT_RE.match(url)
    return not m or 1 <= int(m.group(1)) <= 65535


def clean_setting(key: str, value: Any) -> str:
    """Value to store; ValueError with user message."""
    if value is None:
        value = ""
    if not isinstance(value, str) or len(value) > _MAX:
        raise _fail(key, f"text of at most {_MAX} characters")
    text = value.strip()
    if key == "forge_vault_entry":
        if not text:
            return FORGE_VAULT_ENTRY_DEFAULT
        if not _ENTRY_RE.fullmatch(text):
            raise _fail(key, "a Keys entry name (letters, digits, _ . -)")
        return text
    if not text:
        return ""
    if key in ("forge_commit_name", "forge_agent_name"):
        if not _NAME_RE.fullmatch(text):
            raise _fail(key, "empty or a name of at most 100 characters without quotes, backslashes or < >")
        return text
    if key in ("forge_commit_email", "forge_agent_email"):
        if not _EMAIL_RE.fullmatch(text):
            raise _fail(key, "empty or an email address (name@host)")
        return text
    if key == "forge_url":
        text = text.rstrip("/")
        if not _URL_RE.fullmatch(text) or not _port_ok(text):
            raise _fail(key, "empty or an https:// (or same-host http://) address without a password (https://host[:port])")
        return text
    if key == "outis_source_repo":
        text = text.rstrip("/")
        if _REPO_RE.fullmatch(text) or (_URL_RE.fullmatch(text) and _port_ok(text) and text.count("/") >= 4):
            return text
        raise _fail(key, "empty, owner/repo on the forge, or an http(s):// repository address")
    raise _fail(key, "a git forge setting")


def _setting(key: str) -> str:
    """Text setting, stripped."""
    from src.settings.read import setting as read_setting
    return str(read_setting(key) or "").strip()


def forge_url() -> str:
    """Forge base URL: setting, else env OUTIS_FORGE_URL; "" = none."""
    saved = _setting("forge_url")
    if not saved:
        from src.settings.env import env_fallback
        saved = env_fallback("forge_url")
    try:
        return clean_setting("forge_url", saved)
    except ValueError:
        return ""


def vault_entry() -> str:
    try:
        return clean_setting("forge_vault_entry", _setting("forge_vault_entry"))
    except ValueError:
        return FORGE_VAULT_ENTRY_DEFAULT


def source_repo_url() -> str:
    """Clone URL of Outis source; "" when unset or no forge."""
    repo = _setting("outis_source_repo")
    try:
        repo = clean_setting("outis_source_repo", repo)
    except ValueError:
        return ""
    if not repo:
        return ""
    if repo.startswith(("https://", "http://")):
        return repo
    base = forge_url()
    if not base:
        return ""
    return f"{base}/{repo}" + ("" if repo.endswith(".git") else ".git")


def prompt_lines() -> list[str]:
    """Agent prompt facts about forge; empty when unset."""
    base = forge_url()
    lines = []
    if base:
        lines.append(
            f"- Git forge (Forgejo): {base}. Git calls that talk to it run with "
            f'secrets={{"{FORGE_TOKEN_ENV}": "{vault_entry()}"}}; skill forgejo-projects.')
    source = source_repo_url()
    if source:
        commit = APP_SOURCE_COMMIT if APP_SOURCE_COMMIT and APP_SOURCE_COMMIT != "unknown" else ""
        at = f" at commit {commit} (the running build)" if commit else " (running commit unknown: use the default branch)"
        lines.append(f"- Outis' own source: {source}{at}; skill outis-source to investigate Outis issues.")
    if base:
        agent = agent_identity()[0]
        trailer = f", Co-authored-by {agent}" if coauthor_on() else ""
        lines.append(f"- Commit identity in forge repos: set by Outis (Settings author or the token account{trailer}; "
                     f"Outis' own source: {agent}). Don't set user.name / user.email or --author.")
    return lines


# ── commit identity in forge repos ────────────────────────────────────────

_ACCOUNT_CACHE = LRU(FORGE_CACHE_MAX)
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f\"\\<>]")
_HOOKS = ("applypatch-msg", "pre-applypatch", "post-applypatch", "pre-commit", "pre-merge-commit",
          "prepare-commit-msg", "commit-msg", "post-commit", "pre-rebase", "post-checkout", "post-merge",
          "pre-push", "post-rewrite", "pre-auto-gc")
_HOOK_RUN = """#!/bin/sh
# Outis forge hooks: Co-authored-by on commit-msg, then the repo's own hook.
hook=${0##*/}
if [ "$hook" = commit-msg ] && [ -n "${1:-}" ]; then
  who=$(git config --get outis.coauthor 2>/dev/null || true)
  if [ -n "$who" ]; then
    git interpret-trailers --in-place --if-exists addIfDifferent --trailer "Co-authored-by: $who" "$1" || exit 1
  fi
fi
own="$(git rev-parse --git-common-dir 2>/dev/null)/hooks/$hook"
if [ -x "$own" ]; then exec "$own" "$@"; fi
exit 0
"""


def _identity_setting(key: str) -> str:
    try:
        return clean_setting(key, _setting(key))
    except ValueError:
        return ""


def coauthor_on() -> bool:
    from src.settings.read import setting_bool
    return setting_bool("forge_coauthor")


def _forge_host() -> str:
    ep = endpoint(forge_url())
    return ep[0] if ep else ""


def agent_identity() -> tuple:
    """(name, email) for Co-authored-by and Outis' own source."""
    host = _forge_host() or "outis.invalid"
    return (_identity_setting("forge_agent_name") or FORGE_AGENT_NAME_DEFAULT,
            _identity_setting("forge_agent_email") or f"agent@noreply.{host}")


def _plain(text: Any, limit: int) -> str:
    return _CTRL_RE.sub("", str(text or "")).strip()[:limit]


def _fetch_account(base: str, token: str) -> dict:
    from src.integrations.forge_issues import ForgeIssuesClient, ForgeIssuesError
    try:
        with ForgeIssuesClient(base, token) as client:
            data = client._call("GET", "/user")
    except ForgeIssuesError as exc:
        if exc.offline:
            return {"ok": False, "error": exc.message}
        why = "token refused" if exc.status in (401, 403) else "forge error"
        return {"ok": False, "error": f"{why} ({exc.status or exc.message}) on {base}/api/v1/user"}
    if not isinstance(data, dict):
        return {"ok": False, "error": "account lookup: not a user object"}
    login = _plain(data.get("login"), 100)
    if not login:
        return {"ok": False, "error": "account lookup: no login in the answer"}
    email = _plain(data.get("email"), 254)
    if not _EMAIL_RE.fullmatch(email):
        email = f"{login}@noreply.{endpoint(base)[0]}" if endpoint(base) else ""
    return {"ok": True, "login": login, "name": _plain(data.get("full_name"), 100) or login,
            "email": email, "error": ""}


def account(token: str, *, fresh: bool = False) -> dict:
    """Token account, cached per forge + token hash."""
    import hashlib
    base = forge_url()
    if not base:
        return {"ok": False, "error": "no forge URL"}
    if not token:
        return {"ok": False, "error": "no token"}
    key = (EGRESS_PROXY_URL, base, hashlib.sha256(token.encode("utf-8")).hexdigest())
    hit = None if fresh else _ACCOUNT_CACHE.get(key)
    if hit is not None:
        return dict(hit)
    result = _fetch_account(base, token)
    keep = FORGE_IDENTITY_CACHE_SECONDS if result.get("ok") else FORGE_IDENTITY_FAIL_CACHE_SECONDS
    _ACCOUNT_CACHE.put(key, result, ttl=keep)
    return dict(result)


def commit_identity(token: str = "", *, fresh: bool = False) -> dict:
    """Author for forge repos: settings, gaps filled from token account.
    {"name", "email", "complete", "from", "login", "error", "coauthor", "agent"}."""
    name, email = _identity_setting("forge_commit_name"), _identity_setting("forge_commit_email")
    src = {"name": "setting" if name else "", "email": "setting" if email else ""}
    login, error = "", ""
    if not (name and email):
        acct = account(token, fresh=fresh)
        if acct.get("ok"):
            login = acct["login"]
            if not name:
                name, src["name"] = acct["name"], "account"
            if not email and acct.get("email"):
                email, src["email"] = acct["email"], "account"
        else:
            error = acct.get("error") or "account lookup failed"
    agent = agent_identity()
    return {"name": name, "email": email, "complete": bool(name and email), "from": src, "login": login,
            "error": error, "coauthor": f"{agent[0]} <{agent[1]}>" if coauthor_on() else "", "agent": agent}


def _url_forms(url: str) -> list:
    """url plus default-port-free form, no trailing slash."""
    url = (url or "").rstrip("/")
    forms = [url] if url else []
    ep = endpoint(url)
    if ep:
        default = 443 if ep[3] == "https" else 80
        short = f"{ep[3]}://{ep[0]}" + ("" if ep[1] == default else f":{ep[1]}") + ep[2]
        if short not in forms:
            forms.append(short)
    return forms


def _ssh_forms(host: str, path: str) -> list:
    """ssh:// and scp-style patterns for host, any user / port (ssh port unknown).
    host and path from cleaned settings: no glob chars. scp "**" not after "/" = "*": owner/** instead."""
    scp = "*/**" if path == "**" else path
    return [f"ssh://{host}/{path}", f"ssh://{host}:*/{path}", f"ssh://*@{host}/{path}",
            f"ssh://*@{host}:*/{path}", f"{host}:{scp}", f"*@{host}:{scp}"]


def _include_if(pattern: str, path: str) -> str:
    return f'[includeIf "hasconfig:remote.*.url:{pattern}"]\n\tpath = {path}\n'


def git_identity_files(identity: dict) -> dict:
    """Relative path -> text under FORGE_SANDBOX_GIT_DIR. No user file when identity incomplete."""
    files = {}
    head = "# Written by Outis (Settings > Integrations > Git forge); rewritten on forge git calls.\n"
    conf = head
    for base in _url_forms(forge_url()):
        conf += _include_if(f"{base}/**", "user.gitconfig")
    host = _forge_host()
    if host:
        for form in _ssh_forms(host, "**"):
            conf += _include_if(form, "user.gitconfig")
    # source after forge: later include wins
    source = source_repo_url()
    if source:
        stem = source[:-4] if source.endswith(".git") else source
        for form in _url_forms(stem):
            conf += _include_if(form, "source.gitconfig") + _include_if(f"{form}.git", "source.gitconfig")
        ep = endpoint(stem)
        repo = "/".join(ep[2].split("/")[-2:]) if ep else ""
        if ep and _REPO_RE.fullmatch(repo):
            for form in _ssh_forms(ep[0], repo):
                conf += _include_if(form, "source.gitconfig") + _include_if(f"{form}.git", "source.gitconfig")
    files["forge.gitconfig"] = conf
    agent = identity.get("agent") or agent_identity()
    if identity.get("complete"):
        user = head + f'[user]\n\tname = "{identity["name"]}"\n\temail = "{identity["email"]}"\n'
        if identity.get("coauthor"):
            user += (f'[outis]\n\tcoauthor = "{identity["coauthor"]}"\n'
                     f'[core]\n\thooksPath = "{FORGE_SANDBOX_GIT_DIR}/hooks"\n')
        files["user.gitconfig"] = user
    files["source.gitconfig"] = head + f'[user]\n\tname = "{agent[0]}"\n\temail = "{agent[1]}"\n[outis]\n\tcoauthor =\n'
    files["hooks/_run"] = _HOOK_RUN
    return files


def sandbox_git_prelude(token: str) -> str:
    """Shell text for a sandbox call that carries the forge token: writes the
    identity includes when changed, adds one include line to ~/.gitconfig. Silent; never fails the call."""
    import hashlib
    import shlex
    if not forge_url():
        return ""
    files = git_identity_files(commit_identity(token))
    version = hashlib.sha256("\0".join(f"{k}\0{v}" for k, v in sorted(files.items())).encode()).hexdigest()[:16]
    gd = '"$ody_gd"'
    writes = "".join(f"printf %s {shlex.quote(text)} > {gd}/{rel} && " for rel, text in files.items())
    include = f"{FORGE_SANDBOX_GIT_DIR}/forge.gitconfig"
    hooks = " ".join(h for h in _HOOKS)
    home_dir = FORGE_SANDBOX_GIT_DIR.replace("~", "$HOME", 1)
    return ("{ if command -v git >/dev/null; then "
            f'ody_gd="{home_dir}"; '
            f'if [ "$(cat {gd}/.v 2>/dev/null)" != {version} ]; then '
            f"mkdir -p {gd}/hooks && {writes}chmod 755 {gd}/hooks/_run && "
            f'for ody_h in {hooks}; do ln -sf _run {gd}/hooks/$ody_h; done && '
            f"printf %s {version} > {gd}/.v; fi; "
            f"git config --global --get-all include.path | grep -qxF {shlex.quote(include)} || "
            f"git config --global --add include.path {shlex.quote(include)}; "
            "unset ody_gd ody_h; fi; } </dev/null >/dev/null 2>&1; ")


def identity_status(owner: Any, *, fresh: bool = False) -> dict:
    """Card lines for the identity in effect. Token read only when Keys entry is scoped to the forge."""
    token, why = "", ""
    need = not (_identity_setting("forge_commit_name") and _identity_setting("forge_commit_email"))
    if need and forge_url():
        try:
            token = token_for(owner, by="forge-identity")
        except ForgeTokenError as exc:
            why = str(exc)
    ident = commit_identity(token, fresh=fresh) if (token or not need) else {
        **commit_identity(""), "error": why or "no forge URL"}
    src = ident["from"]
    if ident["complete"]:
        origin = ("from the token account" + (f" {ident['login']}" if ident["login"] else "")
                  if "account" in src.values() else "from Settings")
        message = f"Commits in forge repos: {ident['name']} <{ident['email']}> ({origin})"
    else:
        message = (f"Commit author unknown ({ident['error'] or 'set name and email'}): "
                   f"commits keep the sandbox's git identity")
    agent = ident["agent"]
    return {"ok": ident["complete"], "name": ident["name"], "email": ident["email"], "from": src,
            "login": ident["login"], "error": ident["error"], "coauthor": ident["coauthor"],
            "message": message,
            "coauthor_message": (f"Trailer: Co-authored-by: {ident['coauthor']}" if ident["coauthor"]
                                 else "No Co-authored-by trailer"),
            "source_message": f"Outis source commits as {agent[0]} <{agent[1]}>" if source_repo_url() else ""}


# ── card status block ─────────────────────────────────────────────────────

_STACK_FIX = ("set FORGEJO_URL (and FORGEJO_HOST / FORGEJO_HOST_IP) in the outis stack, "
              "then Update the stack")
_HEALTH_PATH = "/api/healthz"
_REPLY_MAX = 16384


def _clean_or_empty(value: str) -> str:
    try:
        return clean_setting("forge_url", value)
    except ValueError:
        return ""


def endpoint(url: str) -> Optional[tuple]:
    """(host, port, path, scheme), host lowercased, default 443/80; None otherwise."""
    try:
        parts = urlsplit(url or "")
        scheme = parts.scheme.lower()
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError:
        return None
    if scheme not in ("https", "http") or not parts.hostname:
        return None
    return parts.hostname.lower(), port, parts.path.rstrip("/"), scheme


def _hp(ep: Optional[tuple]) -> str:
    return f"{ep[0]}:{ep[1]}" if ep else ""


def _shown(ep: Optional[tuple]) -> str:
    """host:port; http:// prefix for plain-HTTP forge."""
    return ("http://" if ep and ep[3] == "http" else "") + _hp(ep)


def _read_head(sock: socket.socket) -> bytes:
    data = b""
    while b"\r\n\r\n" not in data and len(data) < _REPLY_MAX:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


def _status_of(head: bytes) -> tuple:
    line = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
    m = re.match(r"HTTP/\d(?:\.\d)?\s+(\d{3})\s*(.*)", line)
    return (int(m.group(1)), m.group(2).strip()) if m else (None, line[:80])


def _proxy_refusal(code: Optional[int], reason: str, target: str) -> str:
    if code == 403:
        return f"refused by proxy (not allowlisted / port): {reason or 'Forbidden'}"
    if code is not None and code >= 500:
        return f"the proxy can't connect to {target} ({code} {reason}; FORGEJO_HOST_IP?)"
    return f"proxy answered {code or reason or 'nothing'}"


def _from_proxy(head: bytes) -> bool:
    """True when tinyproxy itself answered (``Server: tinyproxy/``), not forge."""
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"server":
            return value.strip().lower().startswith(b"tinyproxy")
    return False


def probe(host: str, port: int, path: str = "", *, proxy: str = "", timeout: float = 0.0,
          tls: bool = True, scheme: str = "https") -> dict:
    """GET ``<path>/api/healthz`` via egress proxy, no creds.
    Returns {"ok", "status", "error"}.
    """
    proxy = proxy or EGRESS_PROXY_URL
    timeout = timeout or FORGE_PROBE_TIMEOUT_SECONDS
    target = f"{host}:{port}"
    plain = scheme == "http"
    try:
        pparts = urlsplit(proxy)
        paddr = (pparts.hostname or "", pparts.port or 8888)
    except ValueError:
        return {"ok": False, "status": None, "error": f"proxy address {proxy} is not host:port (OUTIS_EGRESS_PROXY)"}
    shown = f"{paddr[0]}:{paddr[1]}"
    try:
        sock = socket.create_connection(paddr, timeout=timeout)
    except socket.timeout:
        return {"ok": False, "status": None,
                "error": f"proxy {shown} did not answer (timeout; is the app on sandbox-net?)"}
    except OSError as exc:
        return {"ok": False, "status": None,
                "error": f"proxy {shown} not reachable ({exc.strerror or exc}; OUTIS_EGRESS_PROXY, egress-proxy running?)"}
    try:
        sock.settimeout(timeout)
        default_port = 80 if plain else 443
        host_header = host if port == default_port else target
        if plain:
            return _probe_plain(sock, f"http://{host_header}{path}{_HEALTH_PATH}", host_header, target)
        try:
            sock.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode("ascii"))
            code, reason = _status_of(_read_head(sock))
        except socket.timeout:
            return {"ok": False, "status": None,
                    "error": f"timeout: the proxy got no connection to {target} (FORGEJO_HOST_IP?)"}
        except OSError as exc:
            return {"ok": False, "status": None, "error": f"proxy connection failed ({exc})"}
        if code != 200:
            return {"ok": False, "status": None, "error": _proxy_refusal(code, reason, target)}
        conn: Any = sock
        if tls:
            try:
                conn = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            except ssl.SSLCertVerificationError as exc:
                return {"ok": False, "status": None,
                        "error": f"TLS certificate not valid for {host} ({exc.verify_message or exc})"}
            except socket.timeout:
                return {"ok": False, "status": None, "error": "TLS handshake timeout"}
            except (ssl.SSLError, OSError) as exc:
                return {"ok": False, "status": None, "error": f"TLS failed ({exc})"}
        request = _request(f"{path}{_HEALTH_PATH}", host_header)
        try:
            conn.sendall(request.encode("ascii"))
            code, reason = _status_of(_read_head(conn))
        except socket.timeout:
            return {"ok": False, "status": None, "error": f"timeout waiting for {target}{path}{_HEALTH_PATH}"}
        except (ssl.SSLError, OSError) as exc:
            return {"ok": False, "status": None, "error": f"connection to {target} failed ({exc})"}
        if code is None:
            return {"ok": False, "status": None, "error": f"{target} did not answer HTTP"}
        ok = 200 <= code < 300
        return {"ok": ok, "status": code,
                "error": "" if ok else f"{target}{path}{_HEALTH_PATH} answered {code} {reason}".rstrip()}
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _request(target: str, host_header: str) -> str:
    return (f"GET {target} HTTP/1.1\r\nHost: {host_header}\r\n"
            "User-Agent: outis-forge-check\r\nAccept: application/json\r\n"
            "Connection: close\r\n\r\n")


def _probe_plain(sock: socket.socket, url: str, host_header: str, target: str) -> dict:
    """Plain HTTP via proxy: absolute URI in request line, like git/curl."""
    shown = url[len("http://"):]
    try:
        sock.sendall(_request(url, host_header).encode("ascii"))
        head = _read_head(sock)
    except socket.timeout:
        return {"ok": False, "status": None,
                "error": f"timeout waiting for {shown} (FORGEJO_HOST_IP? published on that address?)"}
    except OSError as exc:
        return {"ok": False, "status": None, "error": f"proxy connection failed ({exc})"}
    code, reason = _status_of(head)
    if code is None:
        return {"ok": False, "status": None, "error": f"{target} did not answer HTTP"}
    if _from_proxy(head) and not 200 <= code < 300:
        return {"ok": False, "status": None, "error": _proxy_refusal(code, reason, target)}
    ok = 200 <= code < 300
    return {"ok": ok, "status": code, "error": "" if ok else f"{shown} answered {code} {reason}".rstrip()}


_CACHE = LRU(FORGE_CACHE_MAX, ttl=FORGE_STATUS_CACHE_SECONDS)


def _cached_probe(ep: tuple, fresh: bool) -> dict:
    key = (EGRESS_PROXY_URL, ep)
    hit = None if fresh else _CACHE.get(key)
    if hit is not None:
        return dict(hit)
    result = probe(ep[0], ep[1], ep[2], scheme=ep[3])
    _CACHE.put(key, result)
    return dict(result)


def _vault_check(owner: Any, name: str, ep: Optional[tuple], explicit_port: Optional[str]) -> dict:
    out = {"name": name, "exists": False, "shell": False, "hosts": [], "scoped": False, "ok": False, "message": ""}
    hp = _hp(ep) or "the forge host:port"
    try:
        from src.trust.keyvault import store as keyvault
        entry = keyvault.get_entry(owner, name)
    except Exception as exc:
        missing = type(exc).__name__ == "VaultError" and "No Keys entry" in str(exc)
        out["message"] = (f"Keys entry {name} is missing: add it in the Keys window (the forge token, "
                          f"scope shell, hosts {hp})." if missing else f"The key vault could not be read ({exc}).")
        return out
    hosts = [str(h) for h in entry.get("hosts") or ()]
    out.update(exists=True, hosts=hosts, shell=bool({"shell", "ssh"} & set(entry.get("tools") or ())))
    if ep:
        from src.trust.keyvault.store import host_allowed
        out["scoped"] = bool(hosts) and host_allowed(ep[0], explicit_port, hosts)
    if not out["shell"]:
        out["message"] = f"Keys entry {name} is not scoped to shell: add shell to its scope in the Keys window."
    elif not ep:
        out["message"] = f"Keys entry {name} is present."
        out["ok"] = True
    elif not hosts:
        out["message"] = f"Keys entry {name} may go to any host: set its hosts to {hp} in the Keys window."
    elif not out["scoped"]:
        out["message"] = (f"Keys entry {name} hosts ({', '.join(hosts)}) leave out {hp}: "
                          f"add {hp} in the Keys window.")
    else:
        out["ok"] = True
        out["message"] = f"Keys entry {name} present, scoped to {hp}."
    return out


class ForgeTokenError(Exception):
    """No usable forge token: no forge URL, Keys entry missing / unscoped / unreadable."""


def token_for(owner: Any, *, by: str) -> str:
    """Forge token from the Keys entry, only when it is scoped to the forge host."""
    base = forge_url()
    if not base:
        raise ForgeTokenError("no forge URL (Settings > Integrations > Git forge)")
    ep = endpoint(base)
    m = _EXPLICIT_PORT_RE.match(base)
    check = _vault_check(owner, vault_entry(), ep, m.group(1) if m else None)
    if not check.get("ok") or (ep and not check.get("scoped")):
        raise ForgeTokenError(check.get("message") or "forge token not usable")
    from src.trust.keyvault import store as keyvault
    try:
        token = keyvault.reveal(owner, vault_entry(), by=by)
    except Exception as exc:
        raise ForgeTokenError(f"forge token not readable ({type(exc).__name__})") from exc
    if not token:
        raise ForgeTokenError("forge token is empty")
    return token


def client_for(owner: Any, *, by: str = "forge", anonymous_ok: bool = False):
    """``ForgeIssuesClient`` on the forge URL with the owner's token (``token_for``). ``anonymous_ok``: no usable
    token -> a client without one (public repos still answer). ForgeIssuesError otherwise. Tests replace this."""
    from src.integrations.forge_issues import ForgeIssuesClient, ForgeIssuesError
    base = forge_url()
    if not base:
        raise ForgeIssuesError("no forge URL (Settings > Integrations > Git forge)")
    try:
        token = token_for(owner, by=by)
    except ForgeTokenError as exc:
        if not anonymous_ok:
            raise ForgeIssuesError(str(exc)) from None
        token = ""
    return ForgeIssuesClient(base, token)


def status(owner: Any = "", *, fresh: bool = False,
           probe_fn: Optional[Callable[[tuple, bool], dict]] = None) -> dict:
    """Card status: settings, live probe, Keys entry, commit identity (token read only for the account lookup)."""
    setting = _clean_or_empty(_setting("forge_url"))
    from src.settings.env import env_fallback
    stack_raw = env_fallback("forge_url")
    stack = _clean_or_empty(stack_raw)
    effective = forge_url()
    s_ep, k_ep, e_ep = endpoint(setting), endpoint(stack), endpoint(effective)
    if not stack:
        mismatch = ("FORGEJO_URL is not set in the stack: the sandbox can't reach any forge"
                    if not stack_raw else f"FORGEJO_URL in the stack ({stack_raw}) is not an http(s)://host[:port] address")
        mismatch += f" — {_STACK_FIX}."
    elif s_ep and (s_ep[3], *s_ep[:2]) != (k_ep[3], *k_ep[:2]):
        mismatch = (f"Settings point at {_shown(s_ep)} but the stack (FORGEJO_URL) allows {_shown(k_ep)} — "
                    f"{_STACK_FIX}.")
    else:
        mismatch = ""
    if e_ep:
        proxy = (probe_fn or _cached_probe)(e_ep, fresh)
    else:
        proxy = {"ok": False, "status": None, "error": "no forge URL (Settings or the stack's FORGEJO_URL)"}
    proxy = {**proxy, "target": _hp(e_ep), "proxy": EGRESS_PROXY_URL}
    m = _EXPLICIT_PORT_RE.match(effective or "")
    repo_value = _setting("outis_source_repo")
    source = source_repo_url()
    vault = _vault_check(owner, vault_entry(), e_ep, m.group(1) if m else None)
    return {
        "configured": bool(effective),
        "setting_url": setting,
        "stack_url": stack or stack_raw,
        "effective_url": effective,
        "target": _hp(e_ep),
        "scheme": e_ep[3] if e_ep else "",
        "transport": (HTTP_NOTE if e_ep[3] == "http" else "HTTPS") if e_ep else "",
        "mismatch": mismatch,
        "proxy": proxy,
        "vault_entry": vault,
        "identity": identity_status(owner, fresh=fresh) if effective else {},
        "source_repo": {"value": repo_value, "url": source,
                        "message": (f"Outis source: {source}" if source else
                                    "Outis source: needs a forge URL for owner/repo" if repo_value else
                                    "Outis source: not set")},
    }
