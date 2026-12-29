"""What the user or the agent marks on a project's card by hand, never worked out from activity (talk, tidying
tasks). ``projects.marks`` JSON, only the set ones: ``progress [{"at": ISO UTC, "note", "by", "chat"?:
session id}]`` every progress mark, oldest first (the newest = last progress); ``waiting {"text", "since":
ISO UTC, "by"}`` what blocks it; ``priority`` low | medium | high; ``picture {"id"}`` the card's Gallery
image. ``by`` = user | agent. The card's target date is Place and time's (``sections.set_target``)."""
from __future__ import annotations

import json
from datetime import date, datetime, time
from typing import Any, Dict, List, Optional

from core.jsonutil import loads_or
from core.timefmt import iso_utc, label_date_short, now_iso, parse_iso, to_user, user_today, user_zone
from src import constants as C
from src.projects import store as projects

NO_PRIORITY = C.PROJECT_PRIORITIES[0]


def history(value: Any) -> List[Dict[str, str]]:
    """Stored progress marks, oldest first (one mark alone = a list of one)."""
    rows = value if isinstance(value, list) else [value]
    return sorted((p for p in rows if isinstance(p, dict) and parse_iso(p.get("at"))), key=lambda p: parse_iso(p["at"]))


def merged(stored: Any, change: Dict[str, Any]) -> Optional[str]:
    """Stored JSON after ``change``: ``progress`` = a mark to add (the same day and words once), or ``{drop, add}``;
    None takes the newest back; the other marks are replaced, None clears."""
    now = loads_or(stored, None)
    now = dict(now) if isinstance(now, dict) else {}
    for key, value in change.items():
        if key == "progress":
            rows = history(now.get("progress"))
            if value is None:
                value = rows[:-1]
            else:
                step = {"add": value} if "at" in value else value
                rows, new = [p for p in rows if p != step.get("drop")], step.get("add")
                if new:
                    same = lambda p: (_day(p["at"]), p.get("note")) == (_day(new["at"]), new.get("note"))  # noqa: E731
                    rows = history([p for p in rows if not same(p)] + [new])
                value = rows
        now[key] = value
    return json.dumps({k: v for k, v in now.items() if v and v != NO_PRIORITY}, ensure_ascii=False) or None


def of_row(row) -> Dict[str, Any]:
    """``{progress (the newest) | None, progress_marks [all], waiting | None, priority, picture {id, url} | None}``."""
    got = loads_or(getattr(row, "marks", None), None)
    got = got if isinstance(got, dict) else {}
    done, waiting = history(got.get("progress")), got.get("waiting")
    return {"progress": done[-1] if done else None, "progress_marks": done,
            "waiting": waiting if isinstance(waiting, dict) and waiting.get("text") else None,
            "priority": got["priority"] if got.get("priority") in C.PROJECT_PRIORITIES else NO_PRIORITY,
            "picture": _picture((got.get("picture") or {}).get("id"))}


def _picture(image_id: Any) -> Optional[Dict[str, str]]:
    from src.vault.gallery import stable_url
    return {"id": image_id, "url": stable_url(image_id) + "?thumb=1"} if image_id else None


def sized(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``width`` / ``height`` on each project dict's picture, where the Gallery knows them."""
    pics: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        if r.get("picture"):
            pics.setdefault(r["picture"]["id"], []).append(r["picture"])
    from core import database
    img = database.GalleryImage
    with database.SessionLocal() as db:
        for chunk in database.in_chunks(list(pics)):
            for iid, w, h in db.query(img.id, img.width, img.height).filter(img.id.in_(chunk)).all():
                for p in pics[iid] if w and h else ():
                    p.update(width=w, height=h)
    return rows


def picture(owner: Any, ref: Any) -> Optional[Dict[str, str]]:
    """One of the owner's Gallery images (id, ``gallery:<id>`` or its wiki path); None for empty, refuses videos."""
    ref = str(ref or "").strip().removeprefix("gallery:").removeprefix("wiki:").lstrip("/")
    if not ref:
        return None
    from core import database
    from core.owner_identity import owner_clause
    from src.vault.gallery import is_video_name
    img = database.GalleryImage
    with database.SessionLocal() as db:
        row = (db.query(img.id, img.vault_path).filter(img.is_active == True, img.vault_path.isnot(None),  # noqa: E712
                                                       owner_clause(img.owner, owner, empty="ownerless"))
               .filter((img.id == ref) | (img.vault_path == ref)).first())
    if row is None:
        raise projects.ProjectError(f"picture: {ref} is not an image in the Gallery.", 404)
    if is_video_name(row.vault_path):
        raise projects.ProjectError("picture: a still or animated image, not a video.")
    return _picture(row.id)


def _line(value: Any, label: str) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > C.PROJECT_CODE_TEXT_MAX:
        raise projects.ProjectError(f"{label} is over {C.PROJECT_CODE_TEXT_MAX} characters; one short line.")
    return text


def past_day(day: Any, label: str = "The day") -> date:
    """A date (or ISO time, in the user's zone) that is not in the future; empty = today."""
    if day in (None, ""):
        return user_today()
    text = str(day).strip()
    try:
        got = date.fromisoformat(text)
    except ValueError:
        at = parse_iso(text)
        if at is None:
            raise projects.ProjectError(f"{label} is a date, YYYY-MM-DD.")
        got = to_user(at).date()
    if got > user_today():
        raise projects.ProjectError(f"{label} is in the future.")
    return got


def _at(day: Any, label: str) -> str:
    """Stored time of a day in the user's zone; empty or today = now."""
    got = past_day(day, label)
    return iso_utc(datetime.combine(got, time(12), tzinfo=user_zone())) if got < user_today() else now_iso()


def progress(note: Any = "", on: Any = None, *, by: str, session_id: Optional[str] = None) -> Dict[str, str]:
    got = {"at": _at(on, "progress_on"), "note": _line(note, "progress"), "by": by}
    return {**got, "chat": session_id} if session_id else got


def waiting(text: Any, since: Any = None, *, by: str, now: Optional[Dict[str, str]] = None) -> Optional[Dict[str, str]]:
    """None for empty text; the same text again keeps its ``since`` (``now`` = the stored one)."""
    line = _line(text, "waiting_on")
    if not line:
        return None
    if since in (None, "") and now and now.get("text") == line:
        return now
    return {"text": line, "since": _at(since, "waiting_since"), "by": by}


def priority(value: Any) -> str:
    got = str(value or NO_PRIORITY).strip().lower()
    if got not in C.PROJECT_PRIORITIES:
        raise projects.ProjectError(f"priority: one of {', '.join(C.PROJECT_PRIORITIES)}.")
    return got


def _day(at: str) -> str:
    return label_date_short(parse_iso(at), year=True)


def lines(row: Dict[str, Any]) -> list:
    """The project dict's marks and target date, for the model."""
    p, w = row.get("progress"), row.get("waiting")
    out = [f"Last progress: {_day(p['at'])}" + (f": {p['note']}" if p.get("note") else "")] if p else \
        ["Last progress: (none marked)"]
    if w:
        out.append(f"Waiting on: {w['text']} (since {_day(w['since'])})")
    if row.get("priority") not in (None, NO_PRIORITY):
        out.append(f"Priority: {row['priority']}")
    if row.get("target"):
        out.append(f"Target date: {row['target']}")
    if row.get("picture"):
        out.append(f"Picture: gallery:{row['picture']['id']}")
    return out
