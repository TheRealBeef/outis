"""Email routes: outgoing message headers, recipients, Markdown to HTML, HTML sanitizer."""

import email.header
import email.utils
import re
import html
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html.parser import HTMLParser as _HTMLParser
from src.constants import MAIL_ORIGIN as OUTIS_MAIL_ORIGIN
from src.mail.route_helpers import _attach_compose_uploads


def _apply_outis_headers(msg, kind: str | None = None, ref_id: str | None = None):
    msg["X-Outis-Origin"] = OUTIS_MAIL_ORIGIN
    if kind:
        msg["X-Outis-Kind"] = re.sub(r"[^A-Za-z0-9_.-]", "-", kind)[:64]
    if ref_id:
        msg["X-Outis-Ref"] = re.sub(r"[^A-Za-z0-9_.:-]", "-", ref_id)[:128]


def build_outgoing_message(cfg: dict, *, to: str, cc: str = "", bcc: str = "", subject: str = "",
                           body: str = "", body_html: str | None = None, in_reply_to: str | None = None,
                           references: str | None = None, attachments=None, outis_kind: str | None = None,
                           outis_ref: str | None = None):
    """One MIME build for /send and scheduled sends: (message, envelope recipients)."""
    if attachments:
        outer = MIMEMultipart("mixed")
        body_container = MIMEMultipart("alternative")
    else:
        outer = MIMEMultipart("alternative")
        body_container = outer
    to = _normalize_addr_field(to or "")
    cc = _normalize_addr_field(cc or "")
    bcc = _normalize_addr_field(bcc or "")
    outer["From"] = email.utils.formataddr((cfg.get("display_name") or "", cfg["from_address"]))
    outer["To"] = to
    if cc:
        outer["Cc"] = cc
    outer["Subject"] = subject or ""
    outer["Date"] = datetime.utcnow().strftime("%a, %d %b %Y %H:%M:%S +0000")
    from_domain = (cfg.get("from_address") or "").rsplit("@", 1)[-1].strip()
    outer["Message-ID"] = email.utils.make_msgid(domain=from_domain or None)
    if in_reply_to:
        outer["In-Reply-To"] = in_reply_to
    if references:
        outer["References"] = references
    if outis_kind:
        _apply_outis_headers(outer, outis_kind, outis_ref)
    body_container.attach(MIMEText(body or "", "plain", "utf-8"))
    html_part = (_sanitize_email_html(body_html) if body_html else None) or _md_to_email_html(body or "")
    body_container.attach(MIMEText(html_part, "html", "utf-8"))
    if attachments:
        outer.attach(body_container)
        _attach_compose_uploads(outer, attachments)
    return outer, _envelope_recipients(to, cc, bcc)


def _normalize_addr_field(field: str) -> str:
    """Strip stray commas/whitespace from To/Cc/Bcc; MTAs reject trailing comma."""
    if not field:
        return field
    parts = [p.strip() for p in field.split(",")]
    parts = [p for p in parts if p]
    return ", ".join(parts)


def _envelope_recipients(*fields: str) -> list:
    """Bare envelope addresses from To/Cc/Bcc; getaddresses keeps "Smith, John" intact."""
    out = []
    for _name, addr in email.utils.getaddresses([f for f in fields if f]):
        addr = (addr or "").strip()
        if addr:
            out.append(addr)
    return out


_MD_LINK_URL_RE = re.compile(r"\((https?://)[^)\s]*")


def _md_links_to_html(s: str) -> str:
    """Linear-time `[text](http url)` -> <a>; `[[[` floods stay O(n)."""
    out: list[str] = []
    emitted = scan = 0
    while True:
        open_at = s.find("[", scan)
        if open_at < 0:
            break
        close_at = s.find("]", open_at + 1)
        if close_at < 0:
            break
        scan = close_at + 1
        if close_at == open_at + 1:
            continue
        url = _MD_LINK_URL_RE.match(s, close_at + 1)
        if url is None:
            continue
        end = url.end()
        if end < len(s) and s[end] == ")" and end > url.end(1):
            out.append(s[emitted:open_at])
            out.append(f'<a href="{s[url.start(1):end]}">{s[open_at + 1:close_at]}</a>')
            emitted = scan = end + 1
        elif end > url.end(1):
            scan = max(scan, s.rfind("]", scan, end) + 1)
    out.append(s[emitted:])
    return "".join(out)


def _md_to_email_html(text: str) -> str:
    """Compose markdown -> safe HTML. Escape first; no live HTML."""
    def _inline(s: str) -> str:
        s = html.escape(s)  # escape BEFORE formatting
        s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)
        s = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        # http(s) only; quotes already escaped
        s = _md_links_to_html(s)
        return s

    parts: list[str] = []
    in_ul = in_ol = False
    for ln in (text or "").split("\n"):
        m_h = re.match(r"^(#{1,3})\s+(.*)$", ln)
        m_ul = re.match(r"^\s*[-*]\s+(.*)$", ln)
        m_ol = re.match(r"^\s*\d+\.\s+(.*)$", ln)
        if m_h:
            if in_ul: parts.append("</ul>"); in_ul = False
            if in_ol: parts.append("</ol>"); in_ol = False
            lvl = len(m_h.group(1))
            parts.append(f"<h{lvl}>{_inline(m_h.group(2))}</h{lvl}>")
        elif m_ul:
            if in_ol: parts.append("</ol>"); in_ol = False
            if not in_ul: parts.append("<ul>"); in_ul = True
            parts.append(f"<li>{_inline(m_ul.group(1))}</li>")
        elif m_ol:
            if in_ul: parts.append("</ul>"); in_ul = False
            if not in_ol: parts.append("<ol>"); in_ol = True
            parts.append(f"<li>{_inline(m_ol.group(1))}</li>")
        else:
            if in_ul: parts.append("</ul>"); in_ul = False
            if in_ol: parts.append("</ol>"); in_ol = False
            parts.append(_inline(ln) + "<br>")
    if in_ul: parts.append("</ul>")
    if in_ol: parts.append("</ol>")
    return "<html><body>" + "\n".join(parts) + "</body></html>"


_EMAIL_ALLOWED_TAGS = {
    "b", "strong", "i", "em", "u", "s", "strike", "del", "a", "br", "p", "div",
    "ul", "ol", "li", "blockquote", "span", "h1", "h2", "h3", "code", "pre",
}


class _EmailHtmlSanitizer(_HTMLParser):
    """Allowlist sanitizer for composer HTML: known tags, safe <a href> only."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
            return
        if tag == "br":
            self.out.append("<br>")
            return
        if tag not in _EMAIL_ALLOWED_TAGS:
            return
        if tag == "a":
            href = ""
            for k, v in attrs:
                if k.lower() == "href" and v and re.match(r"^(https?:|mailto:)", v.strip(), re.I):
                    href = v.strip()
            self.out.append(
                f'<a href="{html.escape(href, quote=True)}" target="_blank" rel="noopener noreferrer">'
                if href else "<a>")
        else:
            self.out.append(f"<{tag}>")

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.out.append("<br>")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            if self._skip:
                self._skip -= 1
            return
        if tag == "br" or tag not in _EMAIL_ALLOWED_TAGS:
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if self._skip:
            return
        self.out.append(html.escape(data))


def _sanitize_email_html(raw: str) -> str:
    """Safe <html><body> from client compose HTML; None if unparseable."""
    p = _EmailHtmlSanitizer()
    try:
        p.feed(raw or "")
        p.close()
    except Exception:
        return None
    inner = "".join(p.out).strip()
    if not inner:
        return None
    return f"<html><body>{inner}</body></html>"
