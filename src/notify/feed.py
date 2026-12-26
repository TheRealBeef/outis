"""Stored notification feed, per-client cursor."""
from __future__ import annotations

import json
import logging
import re
from datetime import timedelta
from typing import Any, Optional

from src.constants import (NOTIFICATION_FEED_BODY_CHARS, NOTIFICATION_FEED_KEEP_DAYS,
                           NOTIFICATION_FEED_KEEP_PER_OWNER, NOTIFICATION_FEED_PAGE_MAX)
from src.notify import attention

logger = logging.getLogger(__name__)

_CHAT_LINK = re.compile(r"^#open=chat:([A-Za-z0-9_.:-]{1,200})$")


def source_of(automation_id: Optional[str], status: str) -> str:
    """Source of in-app entry: ``notify:<source>`` automation ids, else "automation"."""
    tid = str(automation_id or "")
    if tid.startswith("notify:"):
        return tid[7:] or "notify"
    if status in ("missed", "audit"):
        return "failures"
    if status == "entities_new":
        return "entities"
    return "automation"


def chat_of(link: str) -> Optional[str]:
    m = _CHAT_LINK.match(str(link or ""))
    return m.group(1) if m else None


def add(*, owner: Optional[str], title: str, body: Optional[str] = None, status: str = "success",
        source: Optional[str] = None, automation_id: Optional[str] = None, automation_type: Optional[str] = None,
        chat_id: Optional[str] = None, item_id: Optional[str] = None, url: Optional[str] = None,
        web: bool = True, kind: Optional[str] = None, app: bool = False,
        data: Optional[dict] = None, quiet: bool = False) -> Optional[int]:
    """Store one entry; returns id (None when DB unavailable)."""
    from core.database import NotificationFeedItem, SessionLocal
    from src.notify.notifications import clip_body
    text = clip_body(body, NOTIFICATION_FEED_BODY_CHARS) if body else None
    link = str(url or "")[:500] or None
    try:
        with SessionLocal() as db:
            row = NotificationFeedItem(
                owner=owner or None, source=(source or source_of(automation_id, status))[:64],
                title=_clip_title(title) or "Outis", body=text, status=(status or "success")[:40],
                automation_id=(str(automation_id)[:200] if automation_id else None), automation_type=automation_type or None,
                chat_id=chat_id or chat_of(link or "") or None, item_id=(str(item_id)[:200] if item_id else None),
                url=link, web=bool(web), kind=(str(kind)[:32] if kind else None), app=bool(app),
                data=_data_text(data), quiet=bool(quiet))
            db.add(row)
            db.flush()
            new_id = int(row.id)
            alert = attention.is_alert(item_dict(row))
            _prune(db, owner or None)
            db.commit()
            if alert:
                _ping_alerts(owner)
            return new_id
    except Exception:
        logger.warning("Could not store the notification feed entry", exc_info=True)
        return None


def _clip_title(title: Any) -> str:
    from src.notify.notifications import clip_title
    return clip_title(title)


def _data_text(data: Any) -> Optional[str]:
    if not isinstance(data, dict) or not data:
        return None
    try:
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return None


def _data_obj(text: Optional[str]) -> Optional[dict]:
    if not text:
        return None
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _prune(db, owner: Optional[str]) -> None:
    from core.database import NotificationFeedItem, utcnow_naive
    try:
        nested = db.begin_nested()
    except Exception:
        logger.debug("notification feed prune skipped", exc_info=True)
        return
    try:
        cutoff = utcnow_naive() - timedelta(days=NOTIFICATION_FEED_KEEP_DAYS)
        q = db.query(NotificationFeedItem)
        db.query(NotificationFeedItem).filter(NotificationFeedItem.created_at < cutoff).delete(
            synchronize_session=False)
        own = q.filter(NotificationFeedItem.owner == owner) if owner else q.filter(
            NotificationFeedItem.owner.is_(None))
        edge = (own.order_by(NotificationFeedItem.id.desc())
                .offset(NOTIFICATION_FEED_KEEP_PER_OWNER).limit(1).first())
        if edge is not None:
            own.filter(NotificationFeedItem.id <= edge.id).delete(synchronize_session=False)
        nested.commit()
    except Exception:
        nested.rollback()
        logger.debug("notification feed prune failed", exc_info=True)


def _iso(value) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(value, z=True)


def item_dict(row) -> dict[str, Any]:
    """App-facing entry shape."""
    out = {
        "id": int(row.id), "owner": row.owner, "source": row.source, "title": row.title,
        "body": row.body or "", "status": row.status, "chat_id": row.chat_id, "item_id": row.item_id,
        "url": row.url, "created_at": _iso(row.created_at),
        "kind": row.kind,
        "automation_id": row.automation_id, "automation_type": row.automation_type, "web": bool(row.web),
        "app": bool(getattr(row, "app", False)), "data": _data_obj(getattr(row, "data", None)),
        "read": getattr(row, "read_at", None) is not None,
        "quiet": bool(getattr(row, "quiet", False)),
        "summary": _summary(row.body),
    }
    out["attention"] = attention.of(out)
    out["alert"] = attention.is_alert(out)
    return out


def _ping_alerts(owner: Optional[str]) -> None:
    """An alert entry came or changed read state: the Needs-you source ``alerts`` (and its badges) moved."""
    try:
        from core import hooks
        hooks.run("live.publish", owner or "", "needs_you")
    except Exception:
        logger.debug("needs-you ping for alerts failed", exc_info=True)


def _alert_ids(db, ids: list[int]) -> bool:
    """Any of ``ids`` an alert entry."""
    from core.database import NotificationFeedItem
    if not ids:
        return False
    rows = db.query(NotificationFeedItem).filter(NotificationFeedItem.id.in_(ids)).all()
    return any(attention.is_alert(item_dict(r)) for r in rows)


def _summary(body: Optional[str]) -> str:
    if not body:
        return ""
    try:
        from src.notify.notifications import summary_text
        return summary_text(body)
    except Exception:
        return str(body)[:280]


def last_id(owner: Optional[str]) -> int:
    from core.database import NotificationFeedItem, SessionLocal
    from sqlalchemy import func
    try:
        with SessionLocal() as db:
            value = (db.query(func.max(NotificationFeedItem.id))
                     .filter(NotificationFeedItem.owner == owner).scalar())
            return int(value or 0)
    except Exception:
        logger.debug("notification feed last id failed", exc_info=True)
        return 0


def feed(owner: str, *, after: Optional[int] = None, limit: int = 50) -> dict[str, Any]:
    """``{"items": [...], "last_id": n}`` of owner's entries, oldest first. ``after`` omitted: newest ``limit``."""
    from core.database import NotificationFeedItem, SessionLocal
    limit = max(0, min(int(limit or 0), NOTIFICATION_FEED_PAGE_MAX))
    try:
        with SessionLocal() as db:
            q = db.query(NotificationFeedItem).filter(NotificationFeedItem.owner == owner)
            if after is not None:
                rows = (q.filter(NotificationFeedItem.id > int(after))
                        .order_by(NotificationFeedItem.id.asc()).limit(limit).all()) if limit else []
            else:
                rows = list(reversed(q.order_by(NotificationFeedItem.id.desc()).limit(limit).all())) if limit else []
            items = [item_dict(r) for r in rows]
    except Exception:
        logger.warning("Could not read the notification feed", exc_info=True)
        return {"items": [], "last_id": int(after or 0)}
    if items:
        cursor = items[-1]["id"]
    elif after is not None and limit:
        cursor = max(int(after), 0)
        newest = last_id(owner)
        if newest < cursor:
            cursor = newest
    else:
        cursor = last_id(owner)
    return {"items": items, "last_id": cursor}


def get(feed_id: Optional[int]) -> Optional[dict[str, Any]]:
    """One entry by id (any owner; callers pass own ids)."""
    if not feed_id:
        return None
    from core.database import NotificationFeedItem, SessionLocal
    try:
        with SessionLocal() as db:
            row = db.query(NotificationFeedItem).filter(NotificationFeedItem.id == int(feed_id)).first()
            return item_dict(row) if row is not None else None
    except Exception:
        logger.debug("notification feed get failed", exc_info=True)
        return None


def mark_app(feed_id: Optional[int], *, data: Optional[dict] = None, kind: Optional[str] = None,
             quiet: bool = False) -> Optional[dict]:
    """Mark caller's own entry taken by app channel. Returns entry."""
    if not feed_id:
        return None
    from core.database import NotificationFeedItem, SessionLocal
    try:
        with SessionLocal() as db:
            row = db.query(NotificationFeedItem).filter(NotificationFeedItem.id == int(feed_id)).first()
            if row is None:
                return None
            row.app = True
            if quiet:
                row.quiet = True
            if kind:
                row.kind = str(kind)[:32]
            if data:
                row.data = _data_text(data)
            db.commit()
            return item_dict(row)
    except Exception:
        logger.warning("Could not mark the notification feed entry for the app", exc_info=True)
        return None


def app_after(owner: Optional[str], after: int, limit: int) -> list[dict[str, Any]]:
    """``owner``'s app-channel entries after ``after``, oldest first."""
    from core.database import NotificationFeedItem, SessionLocal
    try:
        with SessionLocal() as db:
            rows = (db.query(NotificationFeedItem)
                    .filter(NotificationFeedItem.owner == owner, NotificationFeedItem.app.is_(True),
                            NotificationFeedItem.id > int(after))
                    .order_by(NotificationFeedItem.id.asc()).limit(max(1, int(limit))).all())
            return [item_dict(r) for r in rows]
    except Exception:
        logger.warning("Could not read the notification feed for a resume", exc_info=True)
        return []


def mark_read(owner: Optional[str], *, ids: Optional[list] = None, before: Optional[int] = None) -> list[int]:
    """Mark owner's unread entries read (``ids`` and/or up to ``before``). Returns the ids it marked. ``before``
    (Mark all read) leaves alert entries alone: they are Needs-you rows, read only by their own open /
    Dismiss or by id."""
    from core.database import NotificationFeedItem, SessionLocal, utcnow_naive
    from sqlalchemy import or_
    clauses = []
    clean = _ids(ids)
    if clean:
        clauses.append(NotificationFeedItem.id.in_(clean))
    if before is not None:
        clauses.append(NotificationFeedItem.id <= int(before))
    if not clauses:
        return []
    with SessionLocal() as db:
        q = db.query(NotificationFeedItem).filter(NotificationFeedItem.owner == owner,
                                                  NotificationFeedItem.read_at.is_(None), or_(*clauses))
        rows = q.all()
        named = set(clean)
        marked = [int(r.id) for r in rows if int(r.id) in named or not attention.is_alert(item_dict(r))]
        alert = any(int(r.id) in named and attention.is_alert(item_dict(r)) for r in rows)
        dismissed = [item_dict(r) for r in rows if int(r.id) in named]
        if marked:
            (db.query(NotificationFeedItem).filter(NotificationFeedItem.id.in_(marked))
             .update({"read_at": utcnow_naive()}, synchronize_session=False))
            db.commit()
    if alert:
        _ping_alerts(owner)
        _resolve_automation_alerts(owner, dismissed)
    return marked


def mark_unread(owner: Optional[str], ids: Optional[list]) -> int:
    """Undo of a read mark: owner's ``ids`` unread again. Returns count."""
    from core.database import NotificationFeedItem, SessionLocal
    clean = _ids(ids)
    if not clean:
        return 0
    with SessionLocal() as db:
        alert = _alert_ids(db, clean)
        n = (db.query(NotificationFeedItem)
             .filter(NotificationFeedItem.owner == owner, NotificationFeedItem.id.in_(clean),
                     NotificationFeedItem.read_at.isnot(None))
             .update({"read_at": None}, synchronize_session=False))
        db.commit()
    if alert and n:
        _ping_alerts(owner)
    return int(n or 0)


def read_alerts_of(owner: Optional[str], automation_id: str) -> list[int]:
    """The automation's unread alert entries read (its failure resolved). Returns ids."""
    from core.database import NotificationFeedItem as F, SessionLocal, utcnow_naive
    from src.constants import NOTIFY_ALERT_STATUSES
    if not automation_id:
        return []
    with SessionLocal() as db:
        ids = [int(r[0]) for r in db.query(F.id).filter(
            F.owner == owner if owner else F.owner.is_(None), F.automation_id == str(automation_id),
            F.read_at.is_(None), F.status.in_(NOTIFY_ALERT_STATUSES)).all()]
        if ids:
            db.query(F).filter(F.id.in_(ids)).update({"read_at": utcnow_naive()}, synchronize_session=False)
            db.commit()
    if ids:
        _ping_alerts(owner)
    return ids


def _resolve_automation_alerts(owner: Optional[str], rows: list) -> None:
    """An automation failure entry read by id = that failure dismissed everywhere."""
    seen: set = set()
    for item in rows:
        aid = str(item.get("automation_id") or "")
        if not aid or aid.startswith("notify:") or aid in seen or not attention.is_alert(item):
            continue
        seen.add(aid)
        try:
            from src.automations import incidents
            incidents.resolve(aid, owner, reason="dismissed")
        except Exception:
            logger.debug("automation failure not resolved from the inbox", exc_info=True)


def forget_chat(session_id: Any, *_args: Any, **_kw: Any) -> int:
    """``session.deleted``: drop the chat's entries (their links lead nowhere)."""
    from core.database import NotificationFeedItem, SessionLocal
    sid = str(session_id or "")
    if not sid:
        return 0
    try:
        with SessionLocal() as db:
            n = (db.query(NotificationFeedItem).filter(NotificationFeedItem.chat_id == sid)
                 .delete(synchronize_session=False))
            db.commit()
            return int(n or 0)
    except Exception:
        logger.warning("notification feed entries of %s not removed", sid, exc_info=True)
        return 0


def _link_match(column, links: list[str]):
    """``column`` is one of ``links`` or one of them plus ``&...`` (extra hash params)."""
    from sqlalchemy import or_
    conds = []
    for link in links:
        esc = link.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conds += [column == link, column.like(esc + "&%", escape="\\")]
    return or_(*conds)


def forget_links(*links: str, automation_id: Optional[str] = None) -> int:
    """Purged item: drop entries whose link opens it (exact, or with extra ``&`` params) or that belong to
    ``automation_id``; their links would open an empty window."""
    from sqlalchemy import or_
    from core.database import NotificationFeedItem, SessionLocal
    links = [str(x) for x in links if x]
    conds = [_link_match(NotificationFeedItem.url, links)] if links else []
    if automation_id:
        conds.append(NotificationFeedItem.automation_id == str(automation_id))
    if not conds:
        return 0
    try:
        with SessionLocal() as db:
            n = db.query(NotificationFeedItem).filter(or_(*conds)).delete(synchronize_session=False)
            db.commit()
            return int(n or 0)
    except Exception:
        logger.warning("notification feed entries of %s not removed", links or automation_id, exc_info=True)
        return 0


def forget_project(project_id: Any) -> int:
    """Project purge: drop entries that open it (its chats' entries go with ``session.deleted``)."""
    pid = str(project_id or "")
    return forget_links(f"#open=projects&id={pid}", f"#open=project:{pid}") if pid else 0


def forget_automation(automation_id: Any) -> int:
    """Automation purge: drop its run entries and links to it."""
    aid = str(automation_id or "")
    return forget_links(f"#open=automation:{aid}", automation_id=aid) if aid else 0


def forget_research(report_id: Any) -> int:
    """Research report purge: drop entries that open it."""
    rid = str(report_id or "")
    return forget_links(f"#research-{rid}", f"#open=research:{rid}") if rid else 0


def _ids(ids: Optional[list]) -> list[int]:
    return [int(i) for i in (ids or []) if isinstance(i, int) and not isinstance(i, bool)]
