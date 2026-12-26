"""List-Unsubscribe parsing for email MCP server and routes.

One-click POST only with From-aligned DKIM pass signing both headers:
else spoofed mail could make Outis POST anywhere.
"""
from __future__ import annotations

import email.utils
import os
import re
from urllib.parse import parse_qs, unquote, urlparse


def _aligned(signing: str, author: str) -> bool:
    """Relaxed alignment: same domain or subdomain."""
    signing, author = signing.strip(".").lower(), author.strip(".").lower()
    if not signing or not author or "." not in signing:
        return False
    return signing == author or author.endswith("." + signing) or signing.endswith("." + author)


def _tags(value: str) -> dict:
    out = {}
    for part in re.sub(r"\s+", "", str(value or "")).split(";"):
        if "=" in part:
            key, _, val = part.partition("=")
            out[key.lower()] = val
    return out


def one_click_authenticated(msg) -> bool:
    """Server vouches DKIM pass, From-aligned, signing both unsubscribe headers."""
    try:
        results = msg.get_all("Authentication-Results") or []
        signatures = msg.get_all("DKIM-Signature") or []
        from_addr = email.utils.parseaddr(str(msg.get("From") or ""))[1]
    except Exception:
        return False
    if not results or "@" not in from_addr:
        return False
    author = from_addr.rsplit("@", 1)[1]
    top = str(results[0])
    authserv = os.environ.get("OUTIS_EMAIL_AUTHSERV_ID", "").strip().lower()
    if authserv and top.split(";", 1)[0].strip().split()[0:1] != [authserv]:
        return False
    passed = set()
    for clause in top.split(";")[1:]:
        found = re.search(r"\bdkim\s*=\s*pass\b", clause, re.IGNORECASE)
        if not found:
            continue
        domain = re.search(r"\bheader\.d\s*=\s*([A-Za-z0-9.-]+)", clause, re.IGNORECASE)
        ident = re.search(r"\bheader\.i\s*=\s*\S*@([A-Za-z0-9.-]+)", clause, re.IGNORECASE)
        for match in (domain, ident):
            if match:
                passed.add(match.group(1).lower())
    for signature in signatures:
        tags = _tags(str(signature))
        signed = {h.strip().lower() for h in tags.get("h", "").split(":")}
        domain = tags.get("d", "").lower()
        if ({"list-unsubscribe", "list-unsubscribe-post"} <= signed
                and domain in passed and _aligned(domain, author)):
            return True
    return False


def parse_list_unsubscribe_header(value: str | None, post_value: str | None = None, *,
                                  authenticated: bool = False, one_click_executable: bool = True) -> list[dict]:
    """RFC 2369 entries as reviewable actions; one-click only if authenticated."""
    raw = str(value or "").strip()
    if not raw:
        return []
    one_click = authenticated and "list-unsubscribe=one-click" in re.sub(r"\s+", "", str(post_value or "")).lower()
    pieces = re.findall(r"<([^>]+)>", raw)
    if not pieces:
        pieces = [p.strip() for p in raw.split(",") if p.strip()]
    out: list[dict] = []
    seen = set()
    for piece in pieces:
        target = piece.strip().strip("<>").strip()
        if not target:
            continue
        parsed = urlparse(target)
        scheme = parsed.scheme.lower()
        key = target.lower()
        if key in seen:
            continue
        seen.add(key)
        if scheme == "mailto":
            addr = unquote(parsed.path or "").strip()
            if not addr or "\r" in addr or "\n" in addr:
                continue
            query = parse_qs(parsed.query or "", keep_blank_values=True)
            subject = unquote((query.get("subject") or ["unsubscribe"])[0] or "unsubscribe")
            body = unquote((query.get("body") or ["unsubscribe"])[0] or "unsubscribe")
            subject = re.sub(r"[\r\n]+", " ", subject).strip() or "unsubscribe"
            body = re.sub(r"[\r\n]+", "\n", body).strip() or "unsubscribe"
            out.append({
                "kind": "mailto",
                "target": addr,
                "subject": subject[:200],
                "body": body[:1000],
                "executable": True,
            })
        elif scheme in {"http", "https"}:
            is_one_click = one_click and scheme == "https"
            out.append({
                "kind": "url",
                "target": target,
                "one_click": is_one_click,
                "executable": is_one_click and one_click_executable,
            })
    return out
