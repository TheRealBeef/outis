"""read-only CardDAV book of caller's people.

Outside session middleware: checks token itself, fails closed. Writes 403.
"""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET

from src.constants import (
    API_TOKEN_PREFIX, API_TOKEN_PREFIXES, CARDDAV_BOOK, CARDDAV_MAX_BODY_BYTES, CARDDAV_ROOT, CARDDAV_TOKEN_SCOPE,
    CARDDAV_TOKEN_TOUCH_SECONDS,
)
from core.timefmt import iso_utc

logger = logging.getLogger(__name__)

DAV = "DAV:"
CARD = "urn:ietf:params:xml:ns:carddav"
CS = "http://calendarserver.org/ns/"
_NS = {DAV: "d", CARD: "card", CS: "cs"}
READ_METHODS = ("OPTIONS", "GET", "HEAD", "PROPFIND", "REPORT")
WRITE_METHODS = ("PUT", "DELETE", "PROPPATCH", "MKCOL", "MOVE", "COPY", "POST", "LOCK", "UNLOCK")
DAV_HEADERS = {"DAV": "1, 3, addressbook", "Allow": ", ".join(READ_METHODS)}
REALM = 'Basic realm="Outis contacts", charset="UTF-8"'

for _uri, _prefix in _NS.items():
    ET.register_namespace(_prefix, _uri)


@dataclass
class Reply:
    status: int
    body: bytes = b""
    headers: dict = field(default_factory=dict)
    media_type: Optional[str] = None


def card_filename(name: str) -> str:
    """``<Name>.vcf`` without path or control chars."""
    clean = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]+', " ", str(name or "")).strip(" .")
    return (re.sub(r"\s+", " ", clean)[:80] or "contact") + ".vcf"


# ── auth ──────────────────────────────────────────────────────────────────

def _raw_token(authorization: str) -> Optional[str]:
    import base64
    value = str(authorization or "").strip()
    scheme, _, cred = value.partition(" ")
    scheme = scheme.lower()
    if scheme == "bearer":
        return cred.strip() or None
    if scheme == "basic":
        try:
            decoded = base64.b64decode(cred.strip(), validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return None
        _user, sep, password = decoded.partition(":")
        return password.strip() if sep and password.strip() else None
    return None


def token_owner(authorization: str) -> Optional[str]:
    """Owner of live contacts-scope token, else None."""
    raw = _raw_token(authorization)
    if not raw or not raw.startswith(API_TOKEN_PREFIXES) or not (12 <= len(raw) <= 100):
        return None
    import bcrypt
    from core.database import ApiToken, get_db_session
    from core.owner_identity import auth_disabled
    try:
        with get_db_session() as db:
            rows = db.query(ApiToken).filter(ApiToken.token_prefix == raw[:8],
                                             ApiToken.is_active.is_(True)).all()
            found = [(r.id, r.token_hash, r.owner, r.scopes, r.last_used_at) for r in rows]
    except Exception:
        logger.warning("carddav: token lookup failed", exc_info=True)
        return None
    for token_id, thash, owner, scopes, last_used in found:
        try:
            ok = bcrypt.checkpw(raw.encode(), str(thash).encode())
        except ValueError:
            ok = False
        if not ok:
            continue
        if CARDDAV_TOKEN_SCOPE not in {s.strip() for s in str(scopes or "").split(",")}:
            return None
        _touch(token_id, last_used)
        if owner is None:
            return "" if auth_disabled() else None
        return str(owner)
    return None


def _touch(token_id: str, last_used) -> None:
    """Record token use, throttled by CARDDAV_TOKEN_TOUCH_SECONDS (phones poll)."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if last_used is not None and (now - last_used).total_seconds() < CARDDAV_TOKEN_TOUCH_SECONDS:
        return
    from core.database import ApiToken, get_db_session
    try:
        with get_db_session() as db:
            db.query(ApiToken).filter(ApiToken.id == token_id).update({"last_used_at": now})
    except Exception:
        logger.debug("carddav: last_used_at not updated", exc_info=True)


# ── self-service phone passwords ──────────────────────────────────────────

def _db_owner(owner: str) -> Optional[str]:
    if owner:
        return owner
    from core.owner_identity import auth_disabled
    if auth_disabled():
        return None
    raise PermissionError("sign in first")


def _phone_q(db, owner: str):
    from core.database import ApiToken
    db_owner = _db_owner(owner)
    q = db.query(ApiToken).filter(ApiToken.scopes == CARDDAV_TOKEN_SCOPE)
    return q.filter(ApiToken.owner.is_(None) if db_owner is None else ApiToken.owner == db_owner)


def _token_row(t) -> dict:
    return {"id": t.id, "name": t.name or "", "token_prefix": t.token_prefix or "", "is_active": bool(t.is_active),
            "last_used_at": iso_utc(t.last_used_at),
            "created_at": iso_utc(t.created_at)}


def list_phone_tokens(owner: str) -> list[dict]:
    from core.database import get_db_session
    with get_db_session() as db:
        rows = _phone_q(db, owner).all()
        return sorted((_token_row(t) for t in rows), key=lambda r: r["created_at"] or "", reverse=True)


def mint_phone_token(owner: str, name: str) -> dict:
    """New contacts-only token; raw value returned once."""
    import secrets
    import uuid
    import bcrypt
    from core.database import ApiToken, get_db_session
    from src.constants import CARDDAV_TOKEN_NAME_MAX
    db_owner = _db_owner(owner)
    clean = re.sub(r"\s+", " ", str(name or "")).strip()[:CARDDAV_TOKEN_NAME_MAX] or "Phone"
    raw = API_TOKEN_PREFIX + secrets.token_urlsafe(32)
    token_id = uuid.uuid4().hex[:8]
    with get_db_session() as db:
        db.add(ApiToken(id=token_id, owner=db_owner, name=clean,
                        token_hash=bcrypt.hashpw(raw.encode(), bcrypt.gensalt()).decode(),
                        token_prefix=raw[:8], scopes=CARDDAV_TOKEN_SCOPE, is_active=True))
    return {"id": token_id, "name": clean, "token": raw, "token_prefix": raw[:8]}


def delete_phone_token(owner: str, token_id: str) -> dict:
    """Delete owner's revoked phone password for good."""
    from core.database import get_db_session
    with get_db_session() as db:
        token = _phone_q(db, owner).filter_by(id=str(token_id or "")).first()
        if token is None:
            raise LookupError("phone password not found")
        if token.is_active:
            raise PermissionError("revoke the phone password first")
        row = _token_row(token)
        db.delete(token)
        return row


def set_phone_token_active(owner: str, token_id: str, active: bool) -> dict:
    from core.database import get_db_session
    with get_db_session() as db:
        token = _phone_q(db, owner).filter_by(id=str(token_id or "")).first()
        if token is None:
            raise LookupError("phone password not found")
        token.is_active = bool(active)
        db.add(token)
        db.flush()
        return _token_row(token)


# ── cards ─────────────────────────────────────────────────────────────────

def _cards(owner: str) -> dict[str, str]:
    """entity id -> vCard 3.0 text, owner's people."""
    from src.entities import export as ex
    people = ex.people_for_export(owner)
    ctx = ex.card_context(owner, people)
    return {p["id"]: ex.vcard_for(p, version="3.0", context=ctx.get(p["id"])) for p in people}


def _etag(text: str) -> str:
    return '"' + hashlib.sha256(text.encode("utf-8")).hexdigest()[:32] + '"'


def _ctag(cards: dict[str, str]) -> str:
    joined = "\n".join(f"{k}:{_etag(v)}" for k, v in sorted(cards.items()))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:32]


# ── XML ───────────────────────────────────────────────────────────────────

def _q(ns: str, name: str) -> str:
    return f"{{{ns}}}{name}"


def _refuse_dtd(*_args) -> None:
    raise ValueError("DTDs are not accepted")


def _parse(body: bytes) -> Optional[ET.Element]:
    """Request XML; parser refuses DTDs in any declared encoding."""
    if not body or not body.strip():
        return None
    from xml.parsers import expat
    check = expat.ParserCreate()
    check.StartDoctypeDeclHandler = _refuse_dtd
    check.EntityDeclHandler = _refuse_dtd
    check.UnparsedEntityDeclHandler = _refuse_dtd
    check.ExternalEntityRefHandler = _refuse_dtd
    try:
        check.Parse(body, True)
    except expat.ExpatError as e:
        raise ValueError(f"bad XML: {e}") from None
    return ET.fromstring(body)


def _requested_props(root: Optional[ET.Element]) -> Optional[list[str]]:
    """Requested prop tags; None for allprop / empty body."""
    if root is None:
        return None
    prop = root.find(_q(DAV, "prop"))
    if prop is None:
        return None
    return [child.tag for child in prop]


class _Ctx:
    def __init__(self, base: str, owner: str):
        self.base = base.rstrip("/")
        self.owner = owner
        self._cards: Optional[dict[str, str]] = None

    @property
    def cards(self) -> dict[str, str]:
        if self._cards is None:
            self._cards = _cards(self.owner)
        return self._cards

    def root_href(self) -> str:
        return self.base + "/"

    def book_href(self) -> str:
        return f"{self.base}/{CARDDAV_BOOK}/"

    def card_href(self, entity_id: str) -> str:
        return f"{self.base}/{CARDDAV_BOOK}/{quote(entity_id, safe='')}.vcf"


def _href(parent: ET.Element, href: str) -> None:
    ET.SubElement(parent, _q(DAV, "href")).text = href


def _privileges(parent: ET.Element) -> None:
    ET.SubElement(ET.SubElement(parent, _q(DAV, "privilege")), _q(DAV, "read"))


def _prop_value(ctx: _Ctx, kind: str, tag: str, entity_id: str = "") -> Optional[ET.Element]:
    """Filled prop element, or None if resource lacks it."""
    el = ET.Element(tag)
    if tag == _q(DAV, "resourcetype"):
        if kind in ("root", "book"):
            ET.SubElement(el, _q(DAV, "collection"))
        if kind == "root":
            ET.SubElement(el, _q(DAV, "principal"))
        if kind == "book":
            ET.SubElement(el, _q(CARD, "addressbook"))
    elif tag == _q(DAV, "displayname"):
        el.text = {"root": "Outis", "book": "Outis people"}.get(kind)
        if el.text is None:
            return None
    elif tag in (_q(DAV, "current-user-principal"), _q(DAV, "principal-URL")):
        _href(el, ctx.root_href())
    elif tag == _q(CARD, "addressbook-home-set"):
        _href(el, ctx.root_href())
    elif tag == _q(DAV, "current-user-privilege-set"):
        _privileges(el)
    elif tag == _q(DAV, "supported-report-set") and kind == "book":
        for name in ("addressbook-multiget", "addressbook-query"):
            ET.SubElement(ET.SubElement(ET.SubElement(el, _q(DAV, "supported-report")), _q(DAV, "report")),
                          _q(CARD, name))
    elif tag == _q(CS, "getctag") and kind == "book":
        el.text = _ctag(ctx.cards)
    elif tag == _q(CARD, "supported-address-data") and kind == "book":
        ET.SubElement(el, _q(CARD, "address-data-type"), {"content-type": "text/vcard", "version": "3.0"})
    elif tag == _q(CARD, "addressbook-description") and kind == "book":
        el.text = "People from Outis Entities (read-only)"
    elif tag == _q(DAV, "getetag") and kind == "card":
        el.text = _etag(ctx.cards[entity_id])
    elif tag == _q(DAV, "getcontenttype") and kind == "card":
        el.text = "text/vcard; charset=utf-8"
    elif tag == _q(DAV, "getcontentlength") and kind == "card":
        el.text = str(len(ctx.cards[entity_id].encode("utf-8")))
    elif tag == _q(CARD, "address-data") and kind == "card":
        el.text = ctx.cards[entity_id]
    else:
        return None
    return el


_ALLPROP = {
    "root": [_q(DAV, "resourcetype"), _q(DAV, "displayname"), _q(DAV, "current-user-principal"),
             _q(CARD, "addressbook-home-set")],
    "book": [_q(DAV, "resourcetype"), _q(DAV, "displayname"), _q(CS, "getctag"),
             _q(DAV, "current-user-privilege-set")],
    "card": [_q(DAV, "resourcetype"), _q(DAV, "getetag"), _q(DAV, "getcontenttype")],
}


def _response(ms: ET.Element, ctx: _Ctx, kind: str, href: str, tags: Optional[list[str]],
              entity_id: str = "") -> None:
    resp = ET.SubElement(ms, _q(DAV, "response"))
    _href(resp, href)
    found, missing = [], []
    for tag in (tags if tags is not None else _ALLPROP[kind]):
        el = _prop_value(ctx, kind, tag, entity_id)
        (found if el is not None else missing).append(el if el is not None else ET.Element(tag))
    for items, status in ((found, "HTTP/1.1 200 OK"), (missing, "HTTP/1.1 404 Not Found")):
        if not items:
            continue
        ps = ET.SubElement(resp, _q(DAV, "propstat"))
        prop = ET.SubElement(ps, _q(DAV, "prop"))
        for item in items:
            prop.append(item)
        ET.SubElement(ps, _q(DAV, "status")).text = status


def _multistatus(ms: ET.Element) -> Reply:
    body = b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(ms, encoding="utf-8", xml_declaration=False)
    return Reply(207, body, dict(DAV_HEADERS), "application/xml; charset=utf-8")


def _target(rest: str) -> tuple[str, str]:
    """('root' | 'book' | 'card' | 'none', entity id)."""
    parts = [p for p in str(rest or "").split("/") if p]
    if not parts:
        return "root", ""
    if parts[0] != CARDDAV_BOOK or len(parts) > 2:
        return "none", ""
    if len(parts) == 1:
        return "book", ""
    name = unquote(parts[1])
    return ("card", name[:-4]) if name.endswith(".vcf") and len(name) > 4 else ("none", "")


def _propfind(ctx: _Ctx, kind: str, entity_id: str, depth: str, root: Optional[ET.Element]) -> Reply:
    tags = _requested_props(root)
    ms = ET.Element(_q(DAV, "multistatus"))
    if kind == "root":
        _response(ms, ctx, "root", ctx.root_href(), tags)
        if depth != "0":
            _response(ms, ctx, "book", ctx.book_href(), tags)
    elif kind == "book":
        _response(ms, ctx, "book", ctx.book_href(), tags)
        if depth != "0":
            for eid in ctx.cards:
                _response(ms, ctx, "card", ctx.card_href(eid), tags, eid)
    else:
        _response(ms, ctx, "card", ctx.card_href(entity_id), tags, entity_id)
    return _multistatus(ms)


def _report(ctx: _Ctx, kind: str, root: Optional[ET.Element]) -> Reply:
    if root is None or kind != "book":
        return Reply(400, b"Unsupported report", dict(DAV_HEADERS), "text/plain")
    tags = _requested_props(root) or [_q(DAV, "getetag"), _q(CARD, "address-data")]
    ms = ET.Element(_q(DAV, "multistatus"))
    if root.tag == _q(CARD, "addressbook-query"):
        for eid in ctx.cards:
            _response(ms, ctx, "card", ctx.card_href(eid), tags, eid)
    elif root.tag == _q(CARD, "addressbook-multiget"):
        for href_el in root.findall(_q(DAV, "href")):
            href = (href_el.text or "").strip()
            path = urlsplit(href).path
            at = path.rfind("/" + CARDDAV_BOOK + "/")
            kind_h, eid = _target(path[at + 1:]) if at >= 0 else ("none", "")
            if kind_h == "card" and eid in ctx.cards:
                _response(ms, ctx, "card", ctx.card_href(eid), tags, eid)
            else:
                resp = ET.SubElement(ms, _q(DAV, "response"))
                _href(resp, href)
                ET.SubElement(resp, _q(DAV, "status")).text = "HTTP/1.1 404 Not Found"
    else:
        return Reply(403, b"Unsupported report", dict(DAV_HEADERS), "text/plain")
    return _multistatus(ms)


def handle(method: str, rest: str, headers: Mapping[str, str], body: bytes, base: str) -> Reply:
    """One CardDAV request below ``base`` (root path + CARDDAV_ROOT)."""
    method = str(method or "").upper()
    if method == "OPTIONS":
        return Reply(200, b"", dict(DAV_HEADERS))
    owner = token_owner(headers.get("authorization") or "")
    if owner is None:
        return Reply(401, b"API token with the contacts scope needed",
                     {"WWW-Authenticate": REALM, **DAV_HEADERS}, "text/plain")
    if method in WRITE_METHODS:
        return Reply(403, b"This address book is read-only", dict(DAV_HEADERS), "text/plain")
    if method not in READ_METHODS:
        return Reply(405, b"", dict(DAV_HEADERS))
    kind, entity_id = _target(rest)
    ctx = _Ctx(base, owner)
    if kind == "none" or (kind == "card" and entity_id not in ctx.cards):
        return Reply(404, b"Not found", dict(DAV_HEADERS), "text/plain")
    if method in ("GET", "HEAD"):
        if kind != "card":
            return Reply(200, b"Outis CardDAV address book (read-only)", dict(DAV_HEADERS), "text/plain")
        text = ctx.cards[entity_id]
        etag = _etag(text)
        wanted = str(headers.get("if-none-match") or "")
        if wanted.strip() == "*" or etag in {t.strip().removeprefix("W/") for t in wanted.split(",")}:
            return Reply(304, b"", {**DAV_HEADERS, "ETag": etag})
        return Reply(200, b"" if method == "HEAD" else text.encode("utf-8"),
                     {**DAV_HEADERS, "ETag": etag}, "text/vcard; charset=utf-8")
    if len(body or b"") > CARDDAV_MAX_BODY_BYTES:
        return Reply(413, b"Request body too large", dict(DAV_HEADERS), "text/plain")
    try:
        root = _parse(body)
    except (ET.ParseError, ValueError):
        return Reply(400, b"Bad XML", dict(DAV_HEADERS), "text/plain")
    if method == "PROPFIND":
        depth = str(headers.get("depth") or "1").strip().lower()
        return _propfind(ctx, kind, entity_id, "0" if depth == "0" else "1", root)
    return _report(ctx, kind, root)

