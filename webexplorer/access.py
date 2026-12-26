"""bot-wall and JS-shell detection. No CAPTCHA solving."""

from __future__ import annotations

import re

CHALLENGE_MARKERS = [
    ("Cloudflare challenge", r"<title>\s*just a moment\.\.\.\s*</title>|"
                             r"/cdn-cgi/challenge-platform/h/[a-z]/orchestrate/|"
                             r"cf-browser-verification|window\._cf_chl_opt"),
    ("Cloudflare block", r"attention required!\s*\|\s*cloudflare|sorry, you have been blocked"),
    ("DataDome", r"geo\.captcha-delivery\.com|ct\.captcha-delivery\.com"),
    ("PerimeterX/HUMAN", r"id=[\"']?px-captcha|captcha\.px-cdn\.net|/px/captcha/"),
    ("Akamai", r"<title>\s*access denied\s*</title>[\s\S]{0,800}"
               r"errors(?:\.|&#46;|&#x2e;)edgesuite(?:\.|&#46;|&#x2e;)net"),
    ("Imperva/Incapsula", r"_incapsula_resource|incapsula incident id"),
    ("AWS WAF", r"window\.gokuprops|awswafintegration"),
    ("Sucuri", r"sucuri website firewall"),
    ("DDoS-Guard", r"<title>\s*ddos-guard\s*</title>|check\.ddos-guard\.net"),
]
_CHALLENGE_RE = [(n, re.compile(p, re.I)) for n, p in CHALLENGE_MARKERS]
_CAPTCHA_WIDGET = re.compile(r"g-recaptcha|hcaptcha\.com/1/api|h-captcha|challenges\.cloudflare\.com/turnstile", re.I)
_CAPTCHA_WORDS = re.compile(r"verify (?:that )?you are (?:a )?human|are you a robot\?|"
                            r"unusual traffic from your|press\s*&(?:amp;)?\s*hold to confirm", re.I)

CHALLENGE_MAX_BYTES = 150_000

_JS_REQUIRED = re.compile(
    r"(?:you need to|please|must)\s+enable\s+javascript|javascript\s+is\s+(?:required|disabled)|"
    r"requires?\s+javascript|turn\s+on\s+javascript|doesn'?t\s+work\s+properly\s+without\s+javascript|"
    r"enable\s+javascript\s+(?:and\s+cookies\s+)?to\s+continue",
    re.I,
)
_SPA_ROOT = re.compile(
    r"<div[^>]+id=[\"']?(?:root|app|__next|__nuxt|___gatsby|svelte|main-app|react-root)[\"']?[^>]*>\s*</div>|"
    r"<(app-root|ng-app)[^>]*>\s*</\1>|data-reactroot|__NEXT_DATA__|window\.__NUXT__|ng-version=",
    re.I,
)
_SCRIPT = re.compile(rb"<script\b", re.I)


def detect_challenge(body: bytes, status: int = 200, headers: dict | None = None,
                     text: str | None = None) -> str | None:
    """Bot-wall name or None. ``text`` (extracted, if known) avoids false alarms."""
    h = {k.lower(): v for k, v in (headers or {}).items()}
    if (h.get("cf-mitigated") or "").lower() == "challenge":
        return "Cloudflare challenge"
    blocked = status >= 400
    if blocked and h.get("x-datadome"):
        return "DataDome"
    if not blocked and (len(body) > CHALLENGE_MAX_BYTES or (text and len(text.strip()) > 1500)):
        return None
    head = body[:CHALLENGE_MAX_BYTES].decode("utf-8", "replace")
    for name, rx in _CHALLENGE_RE:
        if rx.search(head):
            return name
    if blocked and _CAPTCHA_WIDGET.search(head):
        return "CAPTCHA"
    if (blocked or (text is not None and len(text.strip()) < 300)) and _CAPTCHA_WORDS.search(head):
        return "CAPTCHA"
    return None


def shell_reason(raw_html: bytes, text: str, min_chars: int = 400) -> str | None:
    """Why static HTML likely needs browser, or None."""
    n = len(text.strip())
    if n >= min_chars * 3:
        return None
    head = raw_html[:400_000].decode("utf-8", "replace")
    if _JS_REQUIRED.search(head) and n < min_chars:
        return "page says JavaScript is required"
    if n < min_chars:
        if _SPA_ROOT.search(head):
            return f"JavaScript app shell ({n} chars of text)"
        if len(_SCRIPT.findall(raw_html[:400_000])) >= 3:
            return f"thin page with scripts ({n} chars of text)"
        if n < min_chars // 4:
            return f"almost no text ({n} chars)"
    return None


BLOCK_STATUSES = {401, 403, 406, 429, 451, 503, 999}
