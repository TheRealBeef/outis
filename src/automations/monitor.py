"""monitor-mode automations. Model runs only on change."""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

from src.constants import (
    AUTOMATION_MONITOR_DIFF_MAX_CHARS, AUTOMATION_MONITOR_FETCH_TIMEOUT_SECONDS, AUTOMATION_MONITOR_MAX_BYTES,
    AUTOMATION_MONITOR_MAX_CONCURRENT, AUTOMATION_MONITOR_REGEX_INPUT_MAX_CHARS, AUTOMATION_MONITOR_REGEX_MAX_CHARS,
    AUTOMATION_MONITOR_REGEX_TIMEOUT_SECONDS, AUTOMATION_MONITOR_SCRIPT_LANGS, AUTOMATION_MONITOR_SCRIPT_MAX_CHARS,
    AUTOMATION_MONITOR_TOTAL_DEADLINE_SECONDS, AUTOMATION_MONITOR_VALUE_MAX_CHARS,
    AUTOMATION_MONITOR_MODES,
)

KINDS = ("url", "script")
_JSON_PATH_PART = re.compile(r"([^.\[\]]+)|\[(\d+)\]")
_NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*}](?:[^()\\]|\\.)*\)(?:[+*]|\{\d+,\d*\})")
_CHECK_SLOTS = threading.BoundedSemaphore(AUTOMATION_MONITOR_MAX_CONCURRENT)


class ChangeCheckFailed(Exception):
    """Check could not run (bad URL, fetch failed, nothing matched)."""


@dataclass
class CheckResult:
    value: str
    hash: str


def validate_config(raw: Any) -> Optional[dict]:
    """Clean monitor config, or None for no monitor.

    Raises ValueError with user-facing message on bad config.
    """
    if raw in (None, "", {}):
        return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise ValueError("The change check is not valid JSON.") from exc
    if not isinstance(raw, dict):
        raise ValueError("The change check must be an object.")
    kind = str(raw.get("kind") or ("script" if raw.get("script") else "url")).strip().lower()
    if kind not in KINDS:
        raise ValueError("A change check is a URL or a script.")
    mode = _validate_mode(raw.get("mode"))
    if kind == "script":
        cfg = _validate_script(raw)
        if cfg and mode != "model":
            cfg["mode"] = mode
        return cfg
    url = str(raw.get("url") or "").strip()
    if not url:
        return None
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("The change check URL must start with http:// or https://.")
    if len(url) > 2000:
        raise ValueError("The change check URL is too long.")
    cfg = {"kind": "url", "url": url}
    selector = str(raw.get("selector") or "").strip()
    if selector:
        if len(selector) > 300:
            raise ValueError("The CSS selector is too long.")
        try:
            from bs4 import BeautifulSoup
            BeautifulSoup("<p></p>", "html.parser").select(selector)
        except Exception as exc:
            raise ValueError(f"The CSS selector is not valid: {exc}") from exc
        cfg["selector"] = selector
    json_path = str(raw.get("json_path") or "").strip()
    if json_path:
        if len(json_path) > 300 or not _split_json_path(json_path):
            raise ValueError("The JSON path is not valid (use a.b[0].c).")
        cfg["json_path"] = json_path
    regex = str(raw.get("regex") or "")
    if regex:
        if len(regex) > AUTOMATION_MONITOR_REGEX_MAX_CHARS:
            raise ValueError("The regex is too long.")
        try:
            re.compile(regex)
        except re.error as exc:
            raise ValueError(f"The regex is not valid: {exc}") from exc
        if _NESTED_QUANTIFIER.search(regex):
            raise ValueError("The regex repeats a group that already repeats (like (a+)+); "
                             "that can take forever on some pages. Simplify it.")
        cfg["regex"] = regex
    if selector and json_path:
        raise ValueError("Use a CSS selector or a JSON path, not both.")
    if mode != "model":
        cfg["mode"] = mode
    return cfg


def _validate_mode(value) -> str:
    """On change "model" (default) / "output" / "diff"."""
    mode = str(value or "model").strip().lower()
    if mode not in AUTOMATION_MONITOR_MODES:
        raise ValueError("The change check mode is model, output or diff.")
    return mode


def raw_mode(cfg: Optional[dict]) -> str:
    """"output" / "diff" for model-free delivery, else ""."""
    mode = str((cfg or {}).get("mode") or "model")
    return mode if mode in ("output", "diff") else ""


def same_check(a: Optional[dict], b: Optional[dict]) -> bool:
    """Same check (what is fetched / run), any mode."""
    strip = lambda c: {k: v for k, v in (c or {}).items() if k != "mode"}  # noqa: E731
    return strip(a) == strip(b)


def _validate_script(raw: dict) -> Optional[dict]:
    """``{"kind": "script", "lang", "script"}``; client review fields dropped."""
    script = str(raw.get("script") or "")
    if not script.strip():
        return None
    lang = str(raw.get("lang") or "python").strip().lower()
    if lang not in AUTOMATION_MONITOR_SCRIPT_LANGS:
        raise ValueError("A check script is python or bash.")
    if len(script) > AUTOMATION_MONITOR_SCRIPT_MAX_CHARS:
        raise ValueError(f"The check script is too long (at most {AUTOMATION_MONITOR_SCRIPT_MAX_CHARS} characters).")
    if "\x00" in script:
        raise ValueError("The check script contains a NUL character.")
    return {"kind": "script", "lang": lang, "script": script.replace("\r\n", "\n")}


def config_of(automation) -> Optional[dict]:
    try:
        return validate_config(getattr(automation, "monitor_json", None))
    except ValueError:
        return None


def state_of(automation) -> dict:
    try:
        data = json.loads(getattr(automation, "monitor_state", None) or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def describe_mode(cfg: Optional[dict]) -> str:
    """Change handling, for replies and panel."""
    mode = raw_mode(cfg)
    if mode == "output":
        return "the new value is sent as-is (no model)"
    if mode == "diff":
        return "the diff is sent as-is (no model)"
    return "the model runs with the diff"


def describe(cfg: dict) -> str:
    if cfg.get("kind") == "script":
        lines = len([ln for ln in str(cfg.get("script") or "").splitlines() if ln.strip()])
        return f"{cfg.get('lang', 'python')} script ({lines} line{'s' if lines != 1 else ''})"
    parts = [cfg.get("url", "")]
    if cfg.get("selector"):
        parts.append(f"selector {cfg['selector']}")
    if cfg.get("json_path"):
        parts.append(f"JSON path {cfg['json_path']}")
    if cfg.get("regex"):
        parts.append(f"regex {cfg['regex']}")
    return ", ".join(p for p in parts if p)


def _split_json_path(path: str) -> list:
    parts, pos = [], 0
    path = path.lstrip("$").lstrip(".")
    while pos < len(path):
        if path[pos] == ".":
            pos += 1
            continue
        m = _JSON_PATH_PART.match(path, pos)
        if not m:
            return []
        parts.append(int(m.group(2)) if m.group(2) is not None else m.group(1))
        pos = m.end()
    return parts


def _normalise(text: str) -> str:
    lines = [" ".join(line.split()) for line in str(text).splitlines()]
    return "\n".join(line for line in lines if line).strip()


_REGEX_CHILD = (
    "import json, re, sys\n"
    "data = json.loads(sys.stdin.read())\n"
    "found = re.findall(data['regex'], data['text'])\n"
    "out = [list(g) if isinstance(g, tuple) else g for g in found]\n"
    "sys.stdout.write(json.dumps(out))\n"
)


def _findall_bounded(pattern: str, text: str) -> list:
    """``re.findall`` in killable child process (re holds GIL)."""
    payload = json.dumps({"regex": pattern, "text": text[:AUTOMATION_MONITOR_REGEX_INPUT_MAX_CHARS]})
    try:
        proc = subprocess.run([sys.executable, "-I", "-S", "-c", _REGEX_CHILD], input=payload,
                              capture_output=True, text=True,
                              timeout=AUTOMATION_MONITOR_REGEX_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ChangeCheckFailed(
            f"The regex took longer than {AUTOMATION_MONITOR_REGEX_TIMEOUT_SECONDS}s on this page; simplify it."
        ) from exc
    if proc.returncode != 0:
        raise ChangeCheckFailed("The regex could not run on this page.")
    try:
        found = json.loads(proc.stdout or "[]")
    except ValueError as exc:
        raise ChangeCheckFailed("The regex could not run on this page.") from exc
    return [tuple(g) if isinstance(g, list) else g for g in found]


def extract(body: str, content_type: str, cfg: dict) -> str:
    """Watched value from fetched body."""
    try:
        return _extract(body, content_type, cfg)
    except ChangeCheckFailed:
        raise
    except RecursionError as exc:
        raise ChangeCheckFailed("The page is nested too deeply to read.") from exc
    except Exception as exc:  # noqa: BLE001
        raise ChangeCheckFailed(f"The page could not be read: {type(exc).__name__}") from exc


def _extract(body: str, content_type: str, cfg: dict) -> str:
    text = body
    if cfg.get("json_path"):
        try:
            node: Any = json.loads(body)
        except ValueError as exc:
            raise ChangeCheckFailed("The page is not JSON, so the JSON path can't be used.") from exc
        for part in _split_json_path(cfg["json_path"]):
            try:
                node = node[part]
            except (KeyError, IndexError, TypeError) as exc:
                raise ChangeCheckFailed(f"The JSON path {cfg['json_path']} matched nothing.") from exc
        text = node if isinstance(node, str) else json.dumps(node, sort_keys=True, ensure_ascii=False)
    elif cfg.get("selector") or "html" in (content_type or "").lower():
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(body, "html.parser")
        for tag in soup(["script", "style", "noscript", "template"]):
            tag.decompose()
        if cfg.get("selector"):
            matches = soup.select(cfg["selector"])
            if not matches:
                raise ChangeCheckFailed(f"The selector {cfg['selector']} matched nothing on the page.")
            text = "\n".join(m.get_text("\n") for m in matches)
        else:
            text = soup.get_text("\n")
    text = _normalise(text)
    if cfg.get("regex"):
        found = _findall_bounded(cfg["regex"], text)
        if not found:
            raise ChangeCheckFailed("The regex matched nothing.")
        text = "\n".join(" ".join(g) if isinstance(g, tuple) else str(g) for g in found)
    return text[:AUTOMATION_MONITOR_VALUE_MAX_CHARS]


def _fetch(url: str) -> tuple[str, str]:
    from src.trust.outbound_fetch import BodyTooLargeError, _get_public_url
    try:
        resp = _get_public_url(url, {"User-Agent": "Outis-monitor/1.0"},
                               AUTOMATION_MONITOR_FETCH_TIMEOUT_SECONDS, max_bytes=AUTOMATION_MONITOR_MAX_BYTES,
                               deadline_seconds=AUTOMATION_MONITOR_TOTAL_DEADLINE_SECONDS)
    except BodyTooLargeError as exc:
        raise ChangeCheckFailed(f"The page is too large to check ({exc}).") from exc
    except Exception as exc:
        msg = str(exc)
        if "Blocked non-public" in msg:
            raise ChangeCheckFailed("The change check URL is not a public address.") from exc
        raise ChangeCheckFailed(f"The change check could not fetch the page: {msg[:200]}") from exc
    if resp.status_code >= 400:
        raise ChangeCheckFailed(f"The change check got HTTP {resp.status_code} from the page.")
    content_type = str((resp.headers or {}).get("content-type") or "")
    body = resp.content.decode(resp.encoding or "utf-8", errors="replace")
    return body, content_type


def result_of(value: str) -> CheckResult:
    value = _normalise(value)[:AUTOMATION_MONITOR_VALUE_MAX_CHARS]
    return CheckResult(value, hashlib.sha256(value.encode("utf-8")).hexdigest())


async def run_check(cfg: dict) -> CheckResult:
    """Run URL check off event loop; return value + hash."""
    if cfg.get("kind") == "script":
        raise ChangeCheckFailed("A script check runs only for its saved, reviewed automation.")
    def work() -> CheckResult:
        if not _CHECK_SLOTS.acquire(timeout=AUTOMATION_MONITOR_TOTAL_DEADLINE_SECONDS):
            raise ChangeCheckFailed("Too many change checks are running; try again shortly.")
        try:
            body, content_type = _fetch(cfg["url"])
            value = extract(body, content_type, cfg)
        finally:
            _CHECK_SLOTS.release()
        return CheckResult(value, hashlib.sha256(value.encode("utf-8")).hexdigest())
    limit = AUTOMATION_MONITOR_TOTAL_DEADLINE_SECONDS * 2 + AUTOMATION_MONITOR_REGEX_TIMEOUT_SECONDS + 5
    try:
        return await asyncio.wait_for(asyncio.to_thread(work), limit)
    except asyncio.TimeoutError as exc:
        raise ChangeCheckFailed("The change check timed out.") from exc


def changed(automation, result: CheckResult) -> bool:
    return state_of(automation).get("hash") != result.hash


def new_state(result: CheckResult) -> str:
    return json.dumps({"value": result.value, "hash": result.hash,
                       "checked_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat()},
                      ensure_ascii=False)


def diff_text(old: str, new: str) -> str:
    lines = list(difflib.unified_diff((old or "").splitlines(), (new or "").splitlines(),
                                      "before", "now", lineterm="", n=1))
    out = "\n".join(lines)
    if len(out) > AUTOMATION_MONITOR_DIFF_MAX_CHARS:
        out = out[:AUTOMATION_MONITOR_DIFF_MAX_CHARS] + "\n[... diff cut ...]"
    return out


def raw_result(info: Optional[dict]) -> tuple[str, dict]:
    """(no-model run text, its delivery). Empty / unchanged = quiet."""
    info = info or {}
    cfg = info.get("cfg") or {}
    mode = raw_mode(cfg) or "output"
    new, old = str(info.get("new") or ""), info.get("old")
    push = None
    if cfg.get("kind") == "script":
        push, new = _split_push_header(new)
        if old is not None:
            old = _split_push_header(str(old))[1]
    if not new.strip() or (old is not None and old == new):
        return "", {"mode": "quiet"}
    body = new if mode == "output" or old is None else diff_text(old, new)
    if push is not None:
        return body, dict(push, mode="push")
    return body, {"mode": "normal"}


_SCRIPT_PUSH_RE = re.compile(r'\s*\[\[push((?:\s(?:"[^"\n]*"|[^\]\n"])*)?)\]\]\s*$', re.IGNORECASE)
_SCRIPT_PUSH_ATTR_RE = re.compile(r'(\w+)\s*=\s*(?:"([^"\n]*)"|(\S+))')


def _split_push_header(text: str) -> tuple[Optional[dict], str]:
    """(script's ``[[push ...]]`` first line as push fields or None, rest)."""
    first, _, rest = str(text or "").partition("\n")
    m = _SCRIPT_PUSH_RE.fullmatch(first)
    if not m:
        return None, str(text or "")
    attrs = {k.lower(): (bare or quoted) for k, quoted, bare in _SCRIPT_PUSH_ATTR_RE.findall(m.group(1) or "")}
    from src.automations.scheduler import push_fields
    return push_fields(attrs.get("title"), attrs.get("priority")), rest


def context_message(info: Optional[dict]) -> Optional[dict]:
    """Check result for model, as untrusted context."""
    if not info:
        return None
    cfg, new, old = info.get("cfg") or {}, info.get("new") or "", info.get("old")
    cap = AUTOMATION_MONITOR_DIFF_MAX_CHARS
    shown_new = new if len(new) <= cap else new[:cap] + "\n[... value cut ...]"
    if old is None:
        body = (f"Change check: {describe(cfg)}\nThis is the first check (no earlier value).\n\n"
                f"Current value:\n{shown_new}")
    elif old == new:
        body = (f"Change check: {describe(cfg)}\nThe value has not changed since the last run "
                f"(this run was started by hand).\n\nCurrent value:\n{shown_new}")
    else:
        body = (f"Change check: {describe(cfg)}\nThe value changed since the last run.\n\n"
                f"Diff:\n{diff_text(old, new)}\n\nCurrent value:\n{shown_new}")
    from src.trust.prompt_security import untrusted_context_message
    return untrusted_context_message("automation change check", body)
