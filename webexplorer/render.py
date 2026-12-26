"""WebExplorer JS rendering (headless Chromium, child process).

Chromium has no network: every request goes through ``fetcher.open_pinned`` checks.
Read-only steps only: no typing, forms, logins, downloads.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import importlib.util
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

from . import config
from .figures import LAZY_SRC, MAX_PICTURES

logger = logging.getLogger(__name__)

ACTIONS = ("open", "more", "next", "dismiss", "scroll")
# resource types Chromium never gets
BLOCKED_TYPES = frozenset({"image", "media", "font", "websocket", "eventsource", "manifest",
                           "texttrack", "ping", "beacon", "cspviolationreport", "prefetch", "other"})
_HOP_HEADERS = frozenset({"connection", "keep-alive", "transfer-encoding", "content-encoding",
                          "content-length", "proxy-connection", "upgrade", "alt-svc", "host"})
_REQ_DROP = frozenset({"host", "connection", "content-length", "accept-encoding", "proxy-authorization",
                       "proxy-connection", "upgrade", "te", "trailer", "transfer-encoding"})
_PAGE_CTYPES = ("text/html", "application/xhtml+xml", "text/plain")
_CHROMIUM_ARGS = [
    "--host-resolver-rules=MAP * ~NOTFOUND",
    "--disable-background-networking", "--disable-component-update", "--disable-sync",
    "--disable-domain-reliability", "--disable-breakpad", "--disable-crash-reporter",
    "--no-first-run", "--no-default-browser-check", "--metrics-recording-only",
    "--disable-dev-shm-usage", "--mute-audio", "--disable-extensions",
    "--disable-features=Translate,OptimizationHints,MediaRouter,DialMediaRouteProvider,"
    "AutofillServerCommunication,InterestFeedContentSuggestions,PrivacySandboxSettings4",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--js-flags=--max-old-space-size=384",
    "--renderer-process-limit=2",
]
_DEAD_PROXY = "http://127.0.0.1:9"

_INIT_JS = r"""
(() => {
  try { window.open = function () { return null; }; } catch (e) {}
  const stop = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
  try { window.addEventListener('submit', stop, true); } catch (e) {}
  try {
    HTMLFormElement.prototype.submit = function () {};
    HTMLFormElement.prototype.requestSubmit = function () {};
  } catch (e) {}
  try { window.RTCPeerConnection = undefined; window.webkitRTCPeerConnection = undefined; } catch (e) {}
  try {
    if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.reject(new Error('blocked'));
  } catch (e) {}
  try { window.print = function () {}; } catch (e) {}
})();
"""

_COMMON_JS = r"""
const CS = new Map();
const cs = (el) => { let s = CS.get(el); if (!s) { s = getComputedStyle(el); CS.set(el, s); } return s; };
const alpha = (c) => {
  if (!c || c === 'transparent') return 0;
  const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return 1;
  const p = m[1].split(/[\s,\/]+/).filter(Boolean);
  return p.length >= 4 ? parseFloat(p[3]) : 1;
};
const rgb = (c) => {
  const m = c && c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
  return m[1].split(/[\s,\/]+/).filter(Boolean).slice(0, 3).map(parseFloat);
};
const up = (e) => e.parentElement || (e.getRootNode && e.getRootNode().host) || null;
const bgOf = (el) => {
  for (let e = el; e && e.nodeType === 1; e = up(e)) {
    const s = cs(e);
    if (s.backgroundImage && s.backgroundImage !== 'none') return null;
    if (alpha(s.backgroundColor) > 0.9) return rgb(s.backgroundColor);
  }
  return [255, 255, 255];
};
const label = (el) => ((el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '')
  .trim().replace(/\s+/g, ' ').slice(0, 80));
const BAD = /\b(log ?in|log ?out|sign ?(in|up|out)|register|subscribe|unsubscribe|check ?out|buy|purchase|add to (cart|bag|basket)|order now|pay|donate|delete|remove|download|install|upload|print|password)\b/i;
const MORE = /^(load|show|see|view|read|display)\s+(\d+\s+)?(more|all|older)\b|\bmore\s+(results|comments|reviews|items|posts|answers|replies|products|stories|articles|entries)\b|^more$|^show\s+\d+\s+more\b/i;
const NEXT = /^(next|next page|next ›|next »|next >|older|older posts|older entries|›|»|→|>|>>)$/i;
const COOKIE = '[id*=cookie i],[class*=cookie i],[id*=consent i],[class*=consent i],[id*=gdpr i],[class*=gdpr i],' +
  '[id^=onetrust i],[id*=didomi i],[class*=didomi i],[id*=usercentrics i],[aria-label*=cookie i],[aria-label*=consent i]';
const DISMISS = [/reject|decline|deny|refuse|disagree|ablehnen|odrzu/i, /necessary|essential|required only|only required/i,
  /^(close|dismiss|no,? thanks|not now|later|×|✕|x)$/i, /accept|agree|allow|^ok$|okay|got it|continue|understand|akzept|zgadzam/i];
const boxVisible = (el) => {
  if (el.checkVisibility && !el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return false;
  const r = el.getBoundingClientRect();
  return r.width >= 4 && r.height >= 4;
};
const forbidden = (el) => {
  const t = el.localName;
  if (t === 'input' || t === 'textarea' || t === 'select' || t === 'option' || el.isContentEditable) return true;
  if (t === 'button' && (el.getAttribute('type') || 'submit').toLowerCase() === 'submit' && el.form) return true;
  if (t === 'a') {
    if (el.hasAttribute('download')) return true;
    if (/^\s*(mailto|tel|sms|data|blob|file|ftp):/i.test(el.getAttribute('href') || '')) return true;
  }
  if (el.disabled || el.getAttribute('aria-disabled') === 'true') return true;
  if (el.closest && el.closest('form') && t !== 'a' && el.getAttribute('role') !== 'tab'
      && el.getAttribute('aria-expanded') === null) return true;
  return BAD.test(label(el));
};
const deepAll = (sel) => {
  const res = [];
  const visit = (root) => {
    root.querySelectorAll(sel).forEach((e) => res.push(e));
    root.querySelectorAll('*').forEach((e) => { if (e.shadowRoot) visit(e.shadowRoot); });
  };
  visit(document);
  return res;
};
const candidates = (max) => {
  const out = [];
  const all = deepAll('a,button,summary,[role=tab],[role=button],[aria-expanded],[data-toggle],[data-bs-toggle]');
  for (const el of all) {
    if (out.length >= max) break;
    if (!boxVisible(el) || forbidden(el)) continue;
    const lab = label(el);
    let kind = null, rank = 9;
    const role = el.getAttribute('role') || '';
    const toggle = el.getAttribute('data-toggle') || el.getAttribute('data-bs-toggle') || '';
    const cookie = el.closest && el.closest(COOKIE);
    if (cookie && (el.localName === 'button' || role === 'button' || el.localName === 'a')) {
      rank = DISMISS.findIndex((rx) => rx.test(lab));
      if (rank >= 0) kind = 'dismiss';
    }
    if (!kind) {
      if ((el.localName === 'a' && /\bnext\b/i.test(el.getAttribute('rel') || '')) || NEXT.test(lab)
          || /^next\b/i.test(el.getAttribute('aria-label') || '')) kind = 'next';
      else if (MORE.test(lab)) kind = 'more';
      else if (role === 'tab' && el.getAttribute('aria-selected') !== 'true') kind = 'open';
      else if (el.getAttribute('aria-expanded') === 'false') kind = 'open';
      else if (el.localName === 'summary' && el.parentElement && el.parentElement.localName === 'details'
               && !el.parentElement.open) kind = 'open';
      else if (/^(tab|pill|collapse)$/i.test(toggle)) kind = 'open';
    }
    if (!kind) continue;
    if (out.some((o) => (o.el.contains(el) || el.contains(o.el)) && o.label === lab)) continue;
    out.push({el, kind, label: lab, rank});
  }
  return out;
};
"""

_SNAPSHOT_JS = "(opts) => {\n" + _COMMON_JS + r"""
const KEEP = new Set(['p','h1','h2','h3','h4','h5','h6','ul','ol','li','dl','dt','dd','table','thead','tbody',
  'tfoot','tr','td','th','caption','pre','code','blockquote','a','article','main','section','header','footer',
  'nav','aside','figure','figcaption','br','hr','strong','em','b','i','summary','details','time','sup','sub',
  'small','mark','q','cite','abbr']);
const SKIP = new Set(['script','style','noscript','template','iframe','frame','frameset','object','embed',
  'applet','svg','canvas','input','select','textarea','button','video','audio','head','meta','link','base',
  'title','map','img','picture','source','track','math']);
const BLOCK = /^(block|flex|grid|list-item|table|table-row|table-cell|table-caption|flow-root)/;
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const escA = (s) => esc(s).replace(/"/g, '&quot;');
const OWN = new Map();
const ownTextVisible = (el) => {
  if (OWN.has(el)) return OWN.get(el);
  const s = cs(el);
  let ok = s.visibility === 'visible' && parseFloat(s.fontSize) >= 3 && parseFloat(s.textIndent || '0') > -500;
  if (ok) {
    const fill = s.webkitTextFillColor || s.color;
    const clipText = s.backgroundClip === 'text' || s.webkitBackgroundClip === 'text';
    if (alpha(fill) < 0.1) ok = clipText;
    else if (!clipText) {
      const c = rgb(fill), b = bgOf(el);
      if (c && b && Math.abs(c[0] - b[0]) + Math.abs(c[1] - b[1]) + Math.abs(c[2] - b[2]) < 24) ok = false;
    }
  }
  OWN.set(el, ok);
  return ok;
};
let hidden = 0;
const subtreeHidden = (el, s) => {
  if (s.display === 'contents') return false;
  if (s.display === 'none') return true;
  if (el.checkVisibility && !el.checkVisibility({checkOpacity: true})) return true;
  if (parseFloat(s.opacity) < 0.1) return true;
  const r = el.getBoundingClientRect();
  if ((s.overflowX !== 'visible' || s.overflowY !== 'visible') && (r.width <= 1 || r.height <= 1)) return true;
  if ((s.position === 'absolute' || s.position === 'fixed')) {
    if (/rect\(\s*0(px)?[,\s]+0(px)?[,\s]+0(px)?[,\s]+0(px)?\s*\)/.test(s.clip || '')) return true;
    if (r.right + scrollX < -100 || r.bottom + scrollY < -100) return true;
    if (r.left + scrollX > document.documentElement.scrollWidth + 2000) return true;
  }
  if (/inset\(\s*(50|100)%|circle\(\s*0(px|%)?\s*[ )]/.test(s.clipPath || '')) return true;
  if (/^matrix\(\s*0(\.0+)?,\s*0(\.0+)?,\s*0(\.0+)?,\s*0(\.0+)?,/.test(s.transform || '')) return true;
  return false;
};
const kids = (el) => {
  if (el.shadowRoot) return el.shadowRoot.childNodes;
  if (el.localName === 'slot') { const a = el.assignedNodes({flatten: true}); return a.length ? a : el.childNodes; }
  return el.childNodes;
};
const out = [];
let size = 0;
const lines = [];
let line = '';
const flush = () => { const t = line.replace(/\s+/g, ' ').trim(); if (t) lines.push(t); line = ''; };
const links = [];
const seenLinks = new Set();
const push = (s) => { out.push(s); size += s.length; };
const pictures = [];
const picture = (el, s) => {
  if (pictures.length >= opts.maxPictures) return;
  if (el.localName === 'img') {
    const real = (u) => { try { const full = u ? new URL(u, document.baseURI).href : ''; return full.startsWith('data:') ? '' : full; } catch (e) { return ''; } };
    const url = opts.lazySrc.map(a => real(el.getAttribute(a))).find(Boolean) || real(el.currentSrc || el.src);
    if (url) pictures.push({url, alt: (el.alt || el.title || '').slice(0, 300), kind: 'image',
      w: el.getAttribute('width') || '', h: el.getAttribute('height') || ''});
    return;
  }
  const m = /url\("?(https:[^")]+)"?\)/.exec(s.backgroundImage || '');
  if (m) pictures.push({url: m[1], alt: (el.getAttribute('aria-label') || '').slice(0, 300), kind: 'background'});
};
const walk = (node) => {
  for (const ch of kids(node)) {
    if (size > opts.maxHtml) return;
    if (ch.nodeType === 3) {
      const p = ch.parentElement || (ch.parentNode && ch.parentNode.host);
      if (p && ownTextVisible(p)) { push(esc(ch.data)); line += ch.data; }
      continue;
    }
    if (ch.nodeType !== 1) continue;
    const tag = ch.localName;
    if (tag === 'picture') { walk(ch); continue; }
    if (tag === 'img') { if (cs(ch).display !== 'none') picture(ch); continue; }   // never loaded here: size and fade-in say nothing
    if (SKIP.has(tag)) continue;
    const s = cs(ch);
    if (subtreeHidden(ch, s)) { hidden++; continue; }
    picture(ch, s);
    const block = BLOCK.test(s.display) || tag === 'br' || tag === 'li';
    const name = KEEP.has(tag) ? tag : (block ? 'div' : 'span');
    if (block) flush();
    if (tag === 'br' || tag === 'hr') { push('<' + tag + '>'); continue; }
    if (tag === 'a' && ch.href && /^https?:/i.test(ch.href) && links.length < opts.maxLinks) {
      const url = ch.href.split('#')[0];
      if (!seenLinks.has(url) && ownTextVisible(ch)) {
        seenLinks.add(url);
        links.push({url, text: label(ch)});
      }
    }
    push('<' + name + '>');
    walk(ch);
    push('</' + name + '>');
    if (block) flush();
  }
};
const root = document.body || document.documentElement;
if (root) walk(root);
flush();
const els = candidates(opts.maxElements).map((c, i) => ({ref: 'E' + (i + 1), kind: c.kind, label: c.label, rank: c.rank}));
return {html: '<html><body>' + out.join('') + '</body></html>', lines, links, elements: els, hidden, pictures,
        title: (document.title || '').slice(0, 200), url: location.href};
}"""

_ELEMENT_JS = "(opts) => {\n" + _COMMON_JS + r"""
const c = candidates(opts.maxElements);
const hit = c[opts.index];
return hit ? hit.el : null;
}"""


class RenderError(Exception):
    """Render error with app-written, page-free message."""


def available() -> bool:
    """Rendering on and Playwright installed."""
    return config.RENDER_ENABLED and importlib.util.find_spec("playwright") is not None


def limits() -> dict:
    """Render caps for child (it reads no env)."""
    return {
        "timeout": config.RENDER_TIMEOUT, "nav_timeout": config.RENDER_NAV_TIMEOUT,
        "step_timeout": config.RENDER_STEP_TIMEOUT, "idle_ms": config.RENDER_IDLE_MS,
        "settle_max_ms": config.RENDER_SETTLE_MAX_MS, "max_requests": config.RENDER_MAX_REQUESTS,
        "max_bytes": config.RENDER_MAX_BYTES, "response_max_bytes": config.RENDER_RESPONSE_MAX_BYTES,
        "post_max_bytes": config.RENDER_POST_MAX_BYTES, "max_steps": config.RENDER_MAX_STEPS,
        "max_redirects": config.RENDER_MAX_REDIRECTS, "max_links": config.RENDER_MAX_LINKS,
        "max_elements": config.RENDER_MAX_ELEMENTS, "html_max_chars": config.RENDER_HTML_MAX_CHARS,
        "fetch_threads": config.RENDER_FETCH_THREADS, "sandbox": config.RENDER_SANDBOX,
    }


def related_hosts(a: str, b: str) -> bool:
    """Same site for ``follow``: equal hosts (www. ignored) or subdomain."""
    from .fetcher import norm_host
    ha = norm_host(urlparse(a).hostname or "").removeprefix("www.")
    hb = norm_host(urlparse(b).hostname or "").removeprefix("www.")
    if not ha or not hb:
        return False
    return ha == hb or ha.endswith("." + hb) or hb.endswith("." + ha)


def validate_steps(steps) -> list[dict]:
    """Normalised steps or RenderError."""
    if not steps:
        return []
    if not isinstance(steps, list):
        raise RenderError("steps must be a list")
    if len(steps) > config.RENDER_MAX_STEPS:
        raise RenderError(f"at most {config.RENDER_MAX_STEPS} steps per call")
    out = []
    for i, st in enumerate(steps, 1):
        if not isinstance(st, dict):
            raise RenderError(f"step {i} must be an object")
        follow, action, ref = st.get("follow"), st.get("action"), st.get("ref")
        if bool(follow) == bool(action):
            raise RenderError(f"step {i}: give either follow or action")
        if follow:
            follow = str(follow).strip()
            if not (_is_ref(follow, "L") or follow.lower().startswith(("http://", "https://"))):
                raise RenderError(f"step {i}: follow takes a link ref (L3) or an http(s) URL")
            out.append({"follow": follow})
            continue
        action = str(action).strip().lower()
        if action not in ACTIONS:
            raise RenderError(f"step {i}: action must be one of {', '.join(ACTIONS)}")
        if ref is not None and ref != "":
            ref = str(ref).strip()
            if not _is_ref(ref, "E"):
                raise RenderError(f"step {i}: ref must be an element ref like E2")
        else:
            ref = ""
        if action == "open" and not ref:
            raise RenderError(f"step {i}: action open needs the ref of the tab or section")
        out.append({"action": action, "ref": ref})
    return out


def _is_ref(value: str, prefix: str) -> bool:
    return len(value) >= 2 and value[0].upper() == prefix and value[1:].isdigit() and len(value) <= 5


def _block_reason(msg: str) -> str:
    m = msg.lower()
    if "denylisted" in m:
        return "denylisted"
    if "non-public" in m:
        return "private"
    if "scheme" in m or "unsupported url" in m:
        return "scheme"
    if "dns" in m:
        return "dns"
    return "failed"


# ── browser session (child) ───────────────────────────────────────────────


class _Session:
    """One render: browser, context, page, request firewall, steps."""

    def __init__(self, job: dict, client_factory=None):
        from .fetcher import make_client
        self.job = job
        self.lim = dict(limits(), **(job.get("limits") or {}))
        self.deny = set(job.get("deny") or ())
        st = job.get("settings") or {}
        self.pin = bool(st.get("pin", True))
        self.offsite = bool(job.get("offsite"))
        self.client_factory = client_factory or (lambda: make_client(
            self.pin, timeout=15, navigate=False, impersonate=st.get("impersonate") or None,
            user_agent=st.get("user_agent") or None))
        self.user_agent = st.get("user_agent") or ""
        self.deadline = time.monotonic() + float(self.lim["timeout"])
        self._local = threading.local()
        self._clients: list = []
        self._clients_lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=int(self.lim["fetch_threads"]))
        self.requests = 0
        self.bytes = 0
        self.inflight = 0
        self.last_activity = time.monotonic()
        self.blocked: dict[str, int] = {}
        self.allowed_nav = ""
        self.pending_redirect = ""
        self.nav_error = ""
        self.nav_status = 0
        self.navigations = 0
        self.stopped = ""
        self.page = None

    # ── network ───────────────────────────────────────────────────────────────

    def _client(self):
        c = getattr(self._local, "client", None)
        if c is None:
            c = self.client_factory()
            self._local.client = c
            with self._clients_lock:
                self._clients.append(c)
        return c

    def _count(self, why: str) -> None:
        self.blocked[why] = self.blocked.get(why, 0) + 1

    def _sub_fetch(self, method: str, url: str, headers: dict, body: bytes | None, is_nav: bool):
        """Blocking fetch of one browser request via checked, pinned path.
        Document redirect returns to browser as new navigation."""
        from .fetcher import FetchError, _read, canonical_url, open_pinned
        client = self._client()
        deadline = min(self.deadline, time.monotonic() + float(self.lim["nav_timeout"]))
        for _hop in range(int(self.lim["max_redirects"]) + 1):
            url = canonical_url(urldefrag(url)[0])
            with open_pinned(client, method, url, self.deny, self.pin, headers=headers, content=body) as r:
                if r.is_redirect and not is_nav:
                    loc = r.headers.get("location")
                    if not loc:
                        raise FetchError("redirect without location")
                    url = urljoin(url, loc)
                    if r.status_code in (301, 302, 303) and method not in ("GET", "HEAD"):
                        method, body = "GET", None
                    continue
                room = max(0, int(self.lim["max_bytes"]) - self.bytes)
                limit = min(int(self.lim["response_max_bytes"]), room)
                buf, over = _read(r, limit, deadline)
                if over:
                    raise FetchError("over the byte cap")
                return r.status_code, list(r.headers.multi_items()), bytes(buf), url
        raise FetchError("too many redirects")

    async def _route(self, route) -> None:
        from .fetcher import FetchError, canonical_url, is_denied, media_type
        req = route.request
        self.inflight += 1
        self.last_activity = time.monotonic()
        try:
            rtype = req.resource_type
            is_nav = req.is_navigation_request()
            main = False
            if is_nav:
                with contextlib.suppress(Exception):
                    main = self.page is not None and req.frame == self.page.main_frame
            if self.stopped or time.monotonic() > self.deadline:
                self._count("time")
                return await route.abort("blockedbyclient")
            if is_nav and not main:
                self._count("frame")
                return await route.abort("blockedbyclient")
            if rtype in BLOCKED_TYPES and not is_nav:
                self._count("type")
                return await route.abort("blockedbyclient")
            try:
                url = canonical_url(urldefrag(req.url)[0])
            except FetchError:
                self._count("scheme")
                if main:
                    self.nav_error = "unsupported URL"
                return await route.abort("blockedbyclient")
            if is_denied(url, self.deny):
                self._count("denylisted")
                if main:
                    self.nav_error = "denylisted domain"
                return await route.abort("blockedbyclient")
            if main:
                if req.method != "GET":
                    self._count("form_post")
                    self.nav_error = "form submission refused"
                    return await route.abort("blockedbyclient")
                if url != self.allowed_nav:
                    here = self.page.url if self.page is not None else ""
                    if not self.offsite and here.startswith("http") and not related_hosts(url, here):
                        self._count("offsite")
                        return await route.abort("blockedbyclient")
                self.navigations += 1
                if self.navigations > 3 * (int(self.lim["max_steps"]) + 1) + int(self.lim["max_redirects"]):
                    self._count("cap")
                    return await route.abort("blockedbyclient")
            if self.requests >= int(self.lim["max_requests"]) or self.bytes >= int(self.lim["max_bytes"]):
                self._count("cap")
                return await route.abort("blockedbyclient")
            self.requests += 1
            body = None
            if req.method not in ("GET", "HEAD"):
                body = req.post_data_buffer or b""
                if len(body) > int(self.lim["post_max_bytes"]):
                    self._count("cap")
                    return await route.abort("blockedbyclient")
            headers = {}
            with contextlib.suppress(Exception):
                headers = await req.all_headers()
            headers = {k: v for k, v in headers.items() if k.lower() not in _REQ_DROP and not k.startswith(":")}
            loop = asyncio.get_running_loop()
            try:
                status, rh, data, final = await loop.run_in_executor(
                    self.pool, self._sub_fetch, req.method, url, headers, body, main)
            except FetchError as e:
                why = _block_reason(str(e))
                self._count(why)
                if main:
                    from .fetcher import safe_error
                    self.nav_error = safe_error(e)
                return await route.abort("blockedbyclient" if why != "failed" else "failed")
            except Exception as e:  # noqa: BLE001  # network trouble is a failed request, never a crash
                self._count("failed")
                if main:
                    self.nav_error = f"could not load the page ({type(e).__name__})"
                return await route.abort("failed")
            self.bytes += len(data)
            hdrs = {}
            for k, v in rh:
                lk = k.lower()
                if lk in _HOP_HEADERS:
                    continue
                hdrs[lk] = (hdrs[lk] + "\n" + v) if lk in hdrs and lk == "set-cookie" else v
            if main:
                if 300 <= status < 400 and hdrs.get("location"):
                    self.pending_redirect = urljoin(url, hdrs["location"])
                    return await route.abort("aborted")
                ctype = media_type(hdrs.get("content-type", ""))
                if "attachment" in hdrs.get("content-disposition", "").lower():
                    self._count("download")
                    self.nav_error = "the link is a download"
                    return await route.abort("blockedbyclient")
                if ctype and ctype not in _PAGE_CTYPES:
                    self._count("download")
                    self.nav_error = ("the link is a PDF (read it with web_fetch url)" if ctype == "application/pdf"
                                      else "the link is not a web page")
                    return await route.abort("blockedbyclient")
                self.nav_status = status
            await route.fulfill(status=status, headers=hdrs, body=data)
        finally:
            self.inflight -= 1
            self.last_activity = time.monotonic()

    # ── page lifecycle ────────────────────────────────────────────────────────

    def remaining(self, cap: float) -> float:
        return max(0.5, min(cap, self.deadline - time.monotonic()))

    async def settle(self, max_ms: float | None = None) -> None:
        """Wait for load, then network quiet (bounded)."""
        max_s = (max_ms if max_ms is not None else float(self.lim["settle_max_ms"])) / 1000
        start = time.monotonic()
        with contextlib.suppress(Exception):
            await self.page.wait_for_load_state("load", timeout=self.remaining(max_s) * 1000)
        idle = float(self.lim["idle_ms"]) / 1000
        while time.monotonic() - start < max_s and time.monotonic() < self.deadline:
            if self.inflight == 0 and time.monotonic() - self.last_activity >= idle:
                break
            await asyncio.sleep(0.05)

    async def navigate(self, url: str) -> None:
        """Open ``url``; redirects are re-checked navigations."""
        from .fetcher import FetchError, canonical_url
        from playwright.async_api import Error as PWError
        for _ in range(int(self.lim["max_redirects"]) + 1):
            try:
                url = canonical_url(urldefrag(url)[0])
            except FetchError as e:
                raise RenderError("unsupported URL") from e
            self.allowed_nav, self.pending_redirect, self.nav_error, self.nav_status = url, "", "", 0
            try:
                await self.page.goto(url, wait_until="domcontentloaded",
                                     timeout=self.remaining(float(self.lim["nav_timeout"])) * 1000)
            except PWError:
                if self.pending_redirect:
                    url = self.pending_redirect
                    continue
                raise RenderError(self.nav_error or "the page did not load") from None
            if self.nav_status >= 400:
                raise RenderError(f"HTTP {self.nav_status}")
            await self.settle()
            await self._after_page_navigation()
            return
        raise RenderError("too many redirects")

    async def _after_page_navigation(self) -> None:
        """Server-redirected navigation: continue as checked navigation."""
        if self.pending_redirect:
            target, self.pending_redirect = self.pending_redirect, ""
            here = self.page.url
            if not self.offsite and here.startswith("http") and not related_hosts(target, here):
                self._count("offsite")
                return
            await self.navigate(target)

    async def snapshot(self) -> dict:
        opts = {"maxHtml": int(self.lim["html_max_chars"]), "maxLinks": int(self.lim["max_links"]),
                "maxElements": int(self.lim["max_elements"]), "maxPictures": MAX_PICTURES * 3,
                "lazySrc": list(LAZY_SRC)}
        try:
            return await asyncio.wait_for(self.page.evaluate(_SNAPSHOT_JS, opts), self.remaining(15))
        except asyncio.TimeoutError as e:
            raise RenderError("reading the rendered page took too long") from e

    async def element(self, index: int):
        opts = {"maxElements": int(self.lim["max_elements"]), "index": index}
        handle = await asyncio.wait_for(self.page.evaluate_handle(_ELEMENT_JS, opts), self.remaining(10))
        el = handle.as_element()
        if el is None:
            await handle.dispose()
        return el

    async def click(self, el) -> None:
        from playwright.async_api import Error as PWError
        t = self.remaining(float(self.lim["step_timeout"])) * 1000
        with contextlib.suppress(PWError):
            await el.scroll_into_view_if_needed(timeout=min(t, 2000))
        try:
            await el.click(timeout=min(t, 3000), no_wait_after=True)
        except PWError:
            await el.evaluate("e => e.click()")

    async def scroll(self) -> None:
        for _ in range(8):
            if time.monotonic() > self.deadline:
                break
            at_end = await self.page.evaluate(
                "() => { const b = document.scrollingElement || document.documentElement;"
                " const before = b.scrollTop; window.scrollBy(0, Math.max(400, innerHeight * 0.9));"
                " return b.scrollTop === before; }")
            await self.settle(1500)
            if at_end:
                break


# ── text of a state ───────────────────────────────────────────────────────


def _clean_page(snap: dict, max_chars: int) -> tuple[str, dict]:
    from .sanitize import html_to_clean_text
    text, stats = html_to_clean_text(snap["html"].encode("utf-8"), "utf-8", max_chars, "text/html",
                                     sheets=[], sheets_missing=0)
    stats.dropped_hidden += int(snap.get("hidden") or 0)
    return text, dataclasses.asdict(stats)


def _clean_delta(before: dict | None, after: dict, max_chars: int) -> tuple[str, dict]:
    """Visible lines that appeared with this action (in page order)."""
    from .sanitize import CleanStats, clean_text, flag_suspicious
    from .fetcher import _cap
    old = set((before or {}).get("lines") or ())
    seen, new = set(), []
    for ln in after.get("lines") or ():
        if ln not in old and ln not in seen and len(ln) > 1:
            seen.add(ln)
            new.append(ln)
    stats = CleanStats()
    text = _cap(clean_text("\n".join(new), stats), max_chars)
    flag_suspicious(text, stats)
    return text, dataclasses.asdict(stats)


def _links(snap: dict, page_url: str) -> list[dict]:
    out = []
    for i, ln in enumerate(snap.get("links") or (), 1):
        url = str(ln.get("url") or "")
        out.append({"ref": f"L{i}", "url": url[:2048], "text": str(ln.get("text") or "")[:100],
                    "same_site": related_hosts(url, page_url)})
    return out


def _elements(snap: dict) -> list[dict]:
    return [{"ref": e["ref"], "kind": e["kind"], "label": str(e.get("label") or "")[:80]}
            for e in snap.get("elements") or ()]


# ── one job (child side) ──────────────────────────────────────────────────


async def run_job(job: dict, client_factory=None) -> dict:
    """Render ``job["url"]``, apply steps. Never raises: errors app-written."""
    sess = _Session(job, client_factory)
    try:
        return await asyncio.wait_for(_run(sess, job), max(1.0, sess.deadline - time.monotonic() + 2))
    except asyncio.TimeoutError:
        return {"ok": False, "error": "render time limit reached", "sections": [], "net": _net(sess)}
    except RenderError as e:
        return {"ok": False, "error": str(e), "sections": [], "net": _net(sess)}
    except Exception as e:  # noqa: BLE001  # never a traceback with page data
        logger.warning("webexplorer render: internal error (%s)", type(e).__name__)
        return {"ok": False, "error": f"internal render error ({type(e).__name__})", "sections": [],
                "net": _net(sess)}
    finally:
        sess.pool.shutdown(wait=False, cancel_futures=True)
        for c in sess._clients:
            with contextlib.suppress(Exception):
                c.close()


def _net(sess: _Session) -> dict:
    return {"requests": sess.requests, "bytes": sess.bytes, "blocked": dict(sess.blocked)}


async def _run(sess: _Session, job: dict) -> dict:
    from playwright.async_api import async_playwright
    steps = validate_steps(job.get("steps"))
    max_chars = int(job.get("max_chars") or config.MAX_CHARS_DEFAULT)
    share = max(1500, max_chars // (1 + len(steps))) if steps else max_chars
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch(
                headless=True, chromium_sandbox=bool(sess.lim["sandbox"]),
                proxy={"server": _DEAD_PROXY}, args=_CHROMIUM_ARGS)
        except Exception as e:  # noqa: BLE001
            raise RenderError(f"the browser could not start ({type(e).__name__})") from e
        try:
            ua = sess.user_agent or (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                f"Chrome/{browser.version.split('.')[0]}.0.0.0 Safari/537.36")
            ctx = await browser.new_context(
                user_agent=ua, locale="en-US", viewport={"width": 1280, "height": 900},
                service_workers="block", accept_downloads=False, permissions=[],
                java_script_enabled=True, bypass_csp=False)
            await ctx.add_init_script(_INIT_JS)
            await ctx.route("**/*", sess._route)
            with contextlib.suppress(Exception):
                await ctx.route_web_socket("**/*", lambda ws: ws.close())
            sess.page = page = await ctx.new_page()
            ctx.on("page", lambda p: asyncio.ensure_future(p.close()) if p != sess.page else None)
            page.on("dialog", lambda d: asyncio.ensure_future(d.dismiss()))
            page.on("filechooser", lambda fc: None)
            page.on("download", lambda dl: asyncio.ensure_future(dl.cancel()))
            await sess.navigate(job["url"])
            snap = await sess.snapshot()
            sections = []
            text, stats = _clean_page(snap, share)
            sections.append({"kind": "load", "step": 0, "what": "load", "label": "", "url": snap.get("url", ""),
                             "ok": True, "error": "", "text": text, "stats": stats})
            for n, st in enumerate(steps, 1):
                sec = await _apply_step(sess, n, st, snap, share)
                new_snap = sec.pop("snap", None)
                if new_snap is not None:
                    snap = new_snap
                sections.append(sec)
            final_url = snap.get("url", "")
            return {"ok": True, "error": "", "final_url": final_url, "title": snap.get("title", ""),
                    "sections": sections, "links": _links(snap, final_url), "elements": _elements(snap),
                    "pictures": list(snap.get("pictures") or ()),
                    "net": _net(sess), "stopped": sess.stopped}
        finally:
            with contextlib.suppress(Exception):
                await browser.close()


async def _apply_step(sess: _Session, n: int, st: dict, snap: dict, share: int) -> dict:
    """One follow/action. Failure reported, page unchanged."""
    from .fetcher import FetchError, canonical_url
    base = {"kind": "follow" if "follow" in st else "action", "step": n, "label": "", "url": "",
            "ok": False, "error": "", "text": "", "stats": None, "snap": None}
    if time.monotonic() > sess.deadline - 1:
        sess.stopped = "time limit"
        return dict(base, what=_what(st), error="skipped: render time limit reached")
    try:
        if "follow" in st:
            target = st["follow"]
            what = f"follow {target}"
            if target[0].upper() == "L" and target[1:].isdigit():
                links = snap.get("links") or []
                i = int(target[1:]) - 1
                if not 0 <= i < len(links):
                    raise RenderError(f"no link {target.upper()} on the page now (it has L1-L{len(links)})"
                                      if links else f"no link {target.upper()}: the page has no links")
                base["label"] = str(links[i].get("text") or "")[:80]
                target = str(links[i].get("url") or "")
            try:
                target = canonical_url(urldefrag(target)[0])
            except FetchError as e:
                raise RenderError("unsupported link URL") from e
            here = sess.page.url
            if not sess.offsite and not related_hosts(target, here):
                raise RenderError("the link leaves the site (pass offsite=true to follow it)")
            await sess.navigate(target)
            new = await sess.snapshot()
            text, stats = _clean_page(new, share)
            return dict(base, what=what, url=new.get("url", ""), ok=True, text=text, stats=stats, snap=new)
        action, ref = st["action"], st.get("ref") or ""
        what = f"{action} {ref}".strip()
        before_url = sess.page.url
        if action == "scroll":
            await sess.scroll()
        else:
            elements = snap.get("elements") or []
            if ref:
                i = int(ref[1:]) - 1
                if not 0 <= i < len(elements):
                    raise RenderError(f"no element {ref.upper()} on the page now"
                                      + (f" (it has E1-E{len(elements)})" if elements else ""))
            else:
                pick = [e for e in elements if e.get("kind") == action]
                if action == "dismiss":
                    pick.sort(key=lambda e: e.get("rank", 9))
                if not pick:
                    raise RenderError(f"no {action} element on the page")
                i = int(pick[0]["ref"][1:]) - 1
                what = f"{action} {pick[0]['ref']}"
            base["label"] = str(elements[i].get("label") or "")[:80]
            el = await sess.element(i)
            if el is None:
                raise RenderError("that element is no longer on the page")
            sess.pending_redirect = sess.nav_error = ""
            await sess.click(el)
            await sess.settle()
            await sess._after_page_navigation()
            if sess.nav_error and sess.page.url == before_url:
                raise RenderError(sess.nav_error)
        new = await sess.snapshot()
        a, b = urlparse(new.get("url", "")), urlparse(before_url)
        moved = (a.hostname, a.path) != (b.hostname, b.path)
        if moved:
            text, stats = _clean_page(new, share)
        else:
            text, stats = _clean_delta(snap, new, share)
        return dict(base, what=what, url=new.get("url", ""), ok=True, text=text, stats=stats, snap=new,
                    navigated=moved)
    except RenderError as e:
        return dict(base, what=_what(st), error=str(e))
    except Exception as e:  # noqa: BLE001  # one bad step must not lose the rest
        return dict(base, what=_what(st), error=f"step failed ({type(e).__name__})")


def _what(st: dict) -> str:
    if "follow" in st:
        return f"follow {st['follow']}"[:120] if st["follow"][:1].upper() == "L" else "follow URL"
    return f"{st.get('action')} {st.get('ref') or ''}".strip()


# ── supervisor (service side) ─────────────────────────────────────────────


def _tree(root: int) -> list[int]:
    """``root`` + descendants via /proc."""
    kids: dict[int, list[int]] = {}
    if not os.path.isdir("/proc"):
        return [root]
    try:
        names = os.listdir("/proc")
    except OSError:
        return [root]
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", "rb") as f:
                data = f.read()
            ppid = int(data[data.rfind(b")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        kids.setdefault(ppid, []).append(int(name))
    out, todo = [], [root]
    while todo:
        pid = todo.pop()
        out.append(pid)
        todo.extend(kids.get(pid, ()))
    return out


def _mem_bytes(pids: list[int]) -> int:
    """Tree PSS (shared pages counted once)."""
    total = 0
    page = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    for pid in pids:
        try:
            with open(f"/proc/{pid}/smaps_rollup") as f:
                for ln in f:
                    if ln.startswith("Pss:"):
                        total += int(ln.split()[1]) * 1024
                        break
        except OSError:
            try:
                with open(f"/proc/{pid}/statm") as f:
                    total += int(f.read().split()[1]) * page
            except (OSError, ValueError, IndexError):
                continue
    return total


def _kill_tree(pids: list[int]) -> None:
    for pid in pids:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


_PKG_ROOT = Path(__file__).resolve().parents[1]


def run_render(job: dict, timeout: float | None = None, memory_mb: int | None = None) -> dict:
    """One render in child, hard time + memory cap -> result dict."""
    job = dict(job)
    job.setdefault("limits", limits())
    timeout = float(timeout if timeout is not None else config.RENDER_TIMEOUT) + 10
    cap = int(memory_mb if memory_mb is not None else config.RENDER_MEMORY_MB) * 1_000_000
    home = tempfile.mkdtemp(prefix="wx-render-")
    env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": home, "TMPDIR": home,
           "XDG_CONFIG_HOME": home, "XDG_CACHE_HOME": home, "XDG_DATA_HOME": home, "LANG": "C.UTF-8",
           "PYTHONDONTWRITEBYTECODE": "1"}
    if os.environ.get("PYTHONPATH"):
        env["PYTHONPATH"] = os.environ["PYTHONPATH"]
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        env["PLAYWRIGHT_BROWSERS_PATH"] = os.environ["PLAYWRIGHT_BROWSERS_PATH"]
    else:
        env["PLAYWRIGHT_BROWSERS_PATH"] = str(Path.home() / ".cache" / "ms-playwright")
    out, err = bytearray(), bytearray()
    killed = ""
    proc = None
    try:
        proc = subprocess.Popen([sys.executable, "-m", "webexplorer.render"], cwd=str(_PKG_ROOT),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=env, start_new_session=True)

        def pump(stream, buf, limit):
            for chunk in iter(lambda: stream.read(65536), b""):
                if len(buf) < limit:
                    buf += chunk[: limit - len(buf)]
        readers = [threading.Thread(target=pump, args=(proc.stdout, out, 16_000_000), daemon=True),
                   threading.Thread(target=pump, args=(proc.stderr, err, 20_000), daemon=True)]
        for t in readers:
            t.start()
        with contextlib.suppress(OSError):
            proc.stdin.write(json.dumps(job).encode())
            proc.stdin.close()
        end = time.monotonic() + timeout
        while proc.poll() is None:
            if time.monotonic() > end:
                killed = "render time limit reached"
            elif cap > 0 and _mem_bytes(_tree(proc.pid)) > cap:
                killed = f"render memory limit reached ({cap // 1_000_000} MB)"
            if killed:
                _kill_tree(_tree(proc.pid))
                break
            time.sleep(0.2)
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=5)
        for t in readers:
            t.join(timeout=2)
    except OSError as e:
        return {"ok": False, "error": f"the renderer could not start ({type(e).__name__})", "sections": []}
    finally:
        if proc is not None:
            leftovers = [p for p in _tree(proc.pid) if p != proc.pid]
            _kill_tree(leftovers)
            if proc.poll() is None:
                _kill_tree([proc.pid])
        shutil.rmtree(home, ignore_errors=True)
    if killed:
        return {"ok": False, "error": killed, "sections": []}
    try:
        res = json.loads(bytes(out).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        tail = bytes(err[-400:]).decode("utf-8", "replace").strip().splitlines()
        logger.warning("webexplorer render: child failed (exit %s): %s", proc.returncode if proc else "?",
                       tail[-1][:200] if tail else "")
        return {"ok": False, "error": "the renderer crashed", "sections": []}
    return res if isinstance(res, dict) else {"ok": False, "error": "the renderer crashed", "sections": []}


def _main() -> int:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    try:
        job = json.loads(sys.stdin.buffer.read(64_000_000) or b"{}")
    except ValueError:
        job = {}
    if not isinstance(job, dict) or not job.get("url"):
        res = {"ok": False, "error": "bad render job", "sections": []}
    else:
        res = asyncio.run(run_job(job))
    sys.stdout.write(json.dumps(res, ensure_ascii=False))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(_main())
