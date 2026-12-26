"""OSV malware check for npx / uvx / pipx MCP servers. MAL- advisory blocks launch."""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from urllib.parse import quote

import httpx

from src.constants import (
    MCP_OSV_CACHE_TTL_SECONDS,
    MCP_OSV_TIMEOUT_SECONDS,
    NPM_REGISTRY_URL,
    OSV_QUERY_URL,
    PYPI_JSON_URL,
)

logger = logging.getLogger(__name__)

_NPX_VALUE_FLAGS = {"-c", "--call", "--cache", "--registry", "--userconfig", "-w", "--workspace"}
_UVX_VALUE_FLAGS = {"--with", "--with-editable", "--with-requirements", "--python", "-p",
                    "--index", "--index-url", "--extra-index-url", "--default-index",
                    "--find-links", "-f", "--cache-dir", "--directory", "--project", "--env-file"}
_PIPX_VALUE_FLAGS = {"--python", "--pip-args", "--index-url", "-i"}
_EXACT_VERSION = re.compile(r"^\d+(?:\.\d+)*(?:[-+._]?[0-9A-Za-z.]+)?$")
_NPM_TAG = re.compile(r"^[A-Za-z][\w.-]*$")

_cache: dict[Tuple[str, str, str], Tuple[float, "Verdict"]] = {}


@dataclass
class Verdict:
    ecosystem: str
    name: str
    version: str = ""
    malicious: List[str] = field(default_factory=list)
    vulnerabilities: List[str] = field(default_factory=list)
    error: str = ""

    @property
    def label(self) -> str:
        return f"{self.name}@{self.version}" if self.version else self.name


def enabled() -> bool:
    return os.getenv("OUTIS_MCP_OSV_CHECK", "1").strip().lower() not in {"0", "false", "no", "off"}


def fail_closed() -> bool:
    return os.getenv("OUTIS_MCP_OSV_FAIL_CLOSED", "0").strip().lower() in {"1", "true", "yes", "on"}


def _first_positional(args: List[str], value_flags: set) -> Optional[str]:
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg == "--":
            continue
        if arg.startswith("-"):
            if "=" not in arg and arg in value_flags:
                skip = True
            continue
        return arg
    return None


def _flag_value(args: List[str], names: Tuple[str, ...]) -> Optional[str]:
    for i, arg in enumerate(args):
        for name in names:
            if arg == name and i + 1 < len(args):
                return args[i + 1]
            if arg.startswith(name + "="):
                return arg.split("=", 1)[1]
    return None


def _split_npm(spec: str) -> Tuple[str, str]:
    """``@scope/pkg@1.2.3`` -> (``@scope/pkg``, ``1.2.3``); no version -> ''."""
    at = spec.rfind("@")
    if at > 0:
        return spec[:at], spec[at + 1:]
    return spec, ""


def _split_pypi(spec: str) -> Tuple[str, str]:
    """``pkg==1.2``, ``pkg@1.2``, ``pkg[extra]>=1`` -> (name, exact version or '')."""
    m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(.*)$", spec)
    if not m:
        return spec, ""
    name, rest = m.group(1), m.group(2).strip()
    exact = re.match(r"^(?:==|@)\s*([^\s,;]+)$", rest)
    return name, exact.group(1) if exact else ""


def package_from_command(command: str, args: Optional[List[str]]) -> Optional[Tuple[str, str, str]]:
    """(ecosystem, name, version-or-tag) for npx / uvx / pipx run, else None."""
    exe = os.path.basename(str(command or "")).lower()
    for suffix in (".cmd", ".exe"):
        if exe.endswith(suffix):
            exe = exe[: -len(suffix)]
    args = [str(a) for a in (args or [])]
    if exe == "npx":
        spec = _flag_value(args, ("--package", "-p")) or _first_positional(args, _NPX_VALUE_FLAGS | {"-p", "--package"})
        eco, (name, version) = "npm", _split_npm(spec or "")
    elif exe == "uvx" or (exe == "uv" and args[:2] == ["tool", "run"]):
        rest = args[2:] if exe == "uv" else args
        spec = _flag_value(rest, ("--from",)) or _first_positional(rest, _UVX_VALUE_FLAGS | {"--from"})
        eco, (name, version) = "PyPI", _split_pypi(spec or "")
    elif exe == "pipx" and args[:1] == ["run"]:
        spec = _flag_value(args[1:], ("--spec",)) or _first_positional(args[1:], _PIPX_VALUE_FLAGS | {"--spec"})
        eco, (name, version) = "PyPI", _split_pypi(spec or "")
    else:
        return None
    if not name or any(c in name for c in ":\\") or name.startswith((".", "/", "~", "git+", "http")):
        return None
    if eco == "npm" and name.count("/") > (1 if name.startswith("@") else 0):
        return None
    return eco, name, version


async def _resolve_version(client: httpx.AsyncClient, eco: str, name: str, version: str) -> str:
    """Exact version runner will fetch; '' when unknown."""
    if version and _EXACT_VERSION.match(version):
        return version
    try:
        if eco == "npm":
            tag = version or "latest"
            if not _NPM_TAG.match(tag):
                return ""
            r = await client.get(f"{NPM_REGISTRY_URL}/{quote(name, safe='@')}/{quote(tag)}")
        else:
            if version:
                return ""
            r = await client.get(f"{PYPI_JSON_URL}/{quote(name)}/json")
        if r.status_code != 200:
            return ""
        data = r.json()
        return str((data.get("info") or {}).get("version") if eco == "PyPI" else data.get("version") or "")
    except Exception:
        return ""


async def check_package(eco: str, name: str, version: str = "") -> Verdict:
    key = (eco, name.lower(), version)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < MCP_OSV_CACHE_TTL_SECONDS:
        return hit[1]
    verdict = Verdict(eco, name, version)
    try:
        async with httpx.AsyncClient(timeout=MCP_OSV_TIMEOUT_SECONDS, follow_redirects=True) as client:
            resolved = await _resolve_version(client, eco, name, version)
            verdict.version = resolved or version
            query = {"package": {"name": name, "ecosystem": eco}}
            if resolved:
                query["version"] = resolved
            r = await client.post(OSV_QUERY_URL, json=query)
            r.raise_for_status()
            vulns = (r.json() or {}).get("vulns") or []
    except Exception as exc:
        verdict.error = f"{type(exc).__name__}: {exc}"[:200]
        return verdict
    for v in vulns:
        vid = str(v.get("id") or "")
        aliases = [str(a) for a in v.get("aliases") or []]
        if vid.startswith("MAL-") or any(a.startswith("MAL-") for a in aliases):
            verdict.malicious.append(vid)
        elif resolved:
            verdict.vulnerabilities.append(vid)
    _cache[key] = (time.monotonic(), verdict)
    return verdict


def clear_cache() -> None:
    _cache.clear()


async def launch_refusal(server_name: str, command: str, args: Optional[List[str]]) -> Optional[str]:
    """None when server may start, else refusal reason."""
    if not enabled():
        return None
    pkg = package_from_command(command, args)
    if pkg is None:
        return None
    verdict = await check_package(*pkg)
    if verdict.malicious:
        logger.error("MCP server %s not started: %s %s is flagged malicious by OSV (%s)",
                     server_name, verdict.ecosystem, verdict.label, ", ".join(verdict.malicious))
        return (f"Not started: the {verdict.ecosystem} package {verdict.label} is flagged as malicious "
                f"by OSV ({', '.join(verdict.malicious[:5])}). Remove it or pin a clean version.")
    if verdict.error:
        if fail_closed():
            logger.error("MCP server %s not started: OSV check failed (%s)", server_name, verdict.error)
            return (f"Not started: the malware check for {verdict.label} could not reach OSV "
                    f"({verdict.error}); OUTIS_MCP_OSV_FAIL_CLOSED=1 is set.")
        logger.warning("MCP server %s: OSV check for %s failed (%s); starting anyway",
                       server_name, verdict.label, verdict.error)
        return None
    if verdict.vulnerabilities:
        logger.warning("MCP server %s: %s %s has known vulnerabilities in OSV: %s",
                       server_name, verdict.ecosystem, verdict.label, ", ".join(verdict.vulnerabilities[:10]))
    return None
