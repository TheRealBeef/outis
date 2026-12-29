"""Keep secrets out of logs: URL redaction; every log line redacted ."""
from __future__ import annotations

import logging
import os
import re
from contextvars import ContextVar
from typing import Any
from urllib.parse import urlparse, urlunparse

from core import hooks

HIDE_TEXT: ContextVar[bool] = ContextVar("hide_log_text", default=False)  # set in an incognito chat's work
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


def redaction_enabled() -> bool:
    return str(os.environ.get("OUTIS_LOG_REDACT", "")).strip().lower() not in {"0", "false", "no", "off"}


def _scrub_bound(text: str) -> str:
    """Hook ``log.scrub_bound`` (key vault bound values masked)."""
    try:
        for scrub in hooks.callbacks("log.scrub_bound"):
            text = scrub(text)
        return text
    except Exception:  # never block logging
        return text


_SECRET_PATTERNS = (
    (re.compile(r"(?i)\b(authorization|proxy-authorization)\s*[:=]"
                r"(?!\s*(?:(?:bearer|basic|token|digest|device)\s+)?\$\{?[A-Za-z_][A-Za-z0-9_]*\}?(?=[\s'\",;]|$))"
                r"\s*(bearer|basic|token|digest|device)?\s*[^\s'\",;]+"),
     lambda m: f"{m.group(1)}: {(m.group(2) + ' ') if m.group(2) else ''}[redacted]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=\-]{6,}"), lambda m: "Bearer [redacted]"),
    (re.compile(r"\bDevice\s+[A-Za-z0-9_\-]{32,}"), lambda m: "Device [redacted]"),
    (re.compile(r"(?i)(?<![a-z0-9+.\-])([a-z][a-z0-9+.\-]{0,30}://)[^/\s:@]{1,256}:[^/\s@]{1,512}@"),
     lambda m: f"{m.group(1)}[redacted]@"),
    (re.compile(r"(?i)(?!(?<=\{)secret:[A-Za-z0-9_.\-]{1,64}\})((?:api[-_]?key|apikey|access[-_]?token|"
                r"auth[-_]?token|token|secret|password|passwd|pwd|sig|signature|client[-_]?secret|"
                r"private[-_]?key|session[-_]?key|cookie))"
                r"(['\"]?\s*[=:]\s*|=)(['\"]?)([^\s&'\",;}]+)"),
     lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}[redacted]"),
    (re.compile(r"(/webhook/)[^/\s?#\"']+"), lambda m: f"{m.group(1)}[redacted]"),
    (re.compile(r"(/api/podcast/)[^/\s?#\"']+"), lambda m: f"{m.group(1)}[redacted]"),
    (re.compile(r"(/share/d/)[^/\s?#\"']+"), lambda m: f"{m.group(1)}[redacted]"),
    (re.compile(r"(?i)(?<![A-Za-z0-9])((?:pin|otp|totp|passcode|(?:otp|pin|mfa|2fa|totp|auth|verification|"
                r"security|sms|one[-_]?time)[-_]?code))(['\"]?\s*[=:]\s*)(['\"]?)([^\s&'\",;}]+)"),
     lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}[redacted]"),
    (re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_\-]{16,}"), lambda m: f"{m.group(1)}-[redacted]"),
    (re.compile(r"\b(ghp|gho|ghu|ghs|ghr|github_pat|glpat|xox[abprs])[-_][A-Za-z0-9_\-]{10,}"),
     lambda m: f"{m.group(1)}_[redacted]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), lambda m: "AKIA[redacted]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), lambda m: "AIza[redacted]"),
    (re.compile(r"(?i)([?&]key=)[^\s&#\"']+"), lambda m: f"{m.group(1)}[redacted]"),
    (re.compile(r"\b(ody|outis)_[A-Za-z0-9_\-]{16,}"), lambda m: f"{m.group(1)}_[redacted]"),
    (re.compile(r"(/callback\?)[^\s\"']+"), lambda m: f"{m.group(1)}[redacted]"),
    (re.compile(r"(?<![A-Za-z0-9_\-])eyJ[A-Za-z0-9_\-]{8,4096}\.[A-Za-z0-9_\-]{8,4096}\.[A-Za-z0-9_\-]{8,4096}"),
     lambda m: "[redacted-jwt]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
     lambda m: "[redacted-private-key]"),
)


def redact_text(text: Any) -> str:
    """Free-text secrets -> [redacted]. All patterns linear (runs per log line)."""
    out = str(text if text is not None else "")
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def scrub_secrets(text: Any) -> str:
    """Shown text (reviewer reasons): bound Keys values masked, then free-text secrets. Always on (not
    ``OUTIS_LOG_REDACT``)."""
    try:
        return redact_text(_scrub_bound(str(text if text is not None else "")))
    except Exception:
        return redact_text(text)


def _redact(text: str) -> str:
    if not redaction_enabled():
        return text
    try:
        return redact_text(text)
    except Exception:  # never block logging
        return text


def _without_text(record: logging.LogRecord) -> logging.LogRecord:
    """Where and how bad, not what: a line or an exception's message can quote the chat."""
    data = dict(record.__dict__)
    kind = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else ""
    data.update(msg=f"(incognito) {record.module}:{record.lineno}{' ' + kind if kind else ''}", args=None,
                exc_info=None, exc_text=None, stack_info=None)
    return logging.makeLogRecord(data)


class RedactingFormatter(logging.Formatter):
    """Format with ``inner``, then redact."""

    def __init__(self, inner: logging.Formatter | None = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.inner = inner

    def format(self, record: logging.LogRecord) -> str:
        if HIDE_TEXT.get():
            record = _without_text(record)
        text = self.inner.format(record) if self.inner is not None else super().format(record)
        text = _scrub_bound(text)
        from src.constants import LOG_REDACT_MAX_CHARS
        if len(text) > LOG_REDACT_MAX_CHARS and redaction_enabled():
            text = (text[:LOG_REDACT_MAX_CHARS]
                    + f" [... {len(text) - LOG_REDACT_MAX_CHARS} more characters not logged]")
        return _redact(text)


def wrap_handler(handler: logging.Handler) -> None:
    current = handler.formatter
    if isinstance(current, RedactingFormatter):
        return
    handler.setFormatter(RedactingFormatter(current or logging.Formatter()))


def _own_handler_loggers() -> list[str]:
    """non-propagating loggers with own handlers; root wrap misses them."""
    names = []
    for name, logger in list(logging.Logger.manager.loggerDict.items()):
        if isinstance(logger, logging.Logger) and logger.handlers and not logger.propagate:
            names.append(name)
    return names


def install(logger_names=None) -> int:
    """Wrap handler formatters (default root, uvicorn, own-handler loggers); returns count.

    Idempotent. Wraps even with redaction off: bound values always masked.
    """
    if logger_names is None:
        logger_names = ("",) + UVICORN_LOGGERS + tuple(_own_handler_loggers())
    count = 0
    for name in logger_names:
        for handler in logging.getLogger(name or None).handlers:
            if not isinstance(handler.formatter, RedactingFormatter):
                wrap_handler(handler)
                count += 1
    return count


def redact_url(url: str) -> str:
    """URL without userinfo / query / fragment; scheme, host, port, path kept."""
    try:
        parsed = urlparse(url or "")
        host = parsed.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return urlunparse((parsed.scheme, host, parsed.path, "", "", ""))
    except Exception:
        return "<endpoint>"
