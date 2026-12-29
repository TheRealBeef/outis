"""The projects' Logs as data: what the Timeline, Ideas, Story and Weekly review pages read and correct.

- ``parse(line) -> {line, key, day, kind, look, text, raw, by, chat}``; ``raw`` = the words with their links, for editing; ``look`` = ``PROJECT_LOG_LOOKS`` (progress | decision |
  failed | tried | idea | note). ``key`` = the words, stable when only the date or kind changes.
- ``timeline(owner, weeks, back, one_off=)``: every project with its entries and photo days in that window; one-offs only when asked.
- ``weekly(owner)``: entries since the last review + quiet projects to decide on; ``keep`` / ``finish_weekly``.
- ``change(owner, pid, line, ...)``: reword, re-date, change kind, move to another project, remove; the card's progress
  mark follows. ``undo_change`` puts line and mark back where they were; ``take_back``: the newest mark and its entry go.
- An entry = its line and the indented rows after it (``spot.log_entries``).
"""
from __future__ import annotations

import hashlib
import logging
import re
import textwrap
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional

from core.text_clip import clip
from core.timefmt import parse_iso, to_user
from src import constants as C
from src.projects import marks, nav, one_off as one_offs, spot, store as projects
from src.trust import taint
from src.vault import history as vault_history, trust as vault_trust

logger = logging.getLogger(__name__)

_LOOK_OF = {k.casefold(): look for look, kinds in C.PROJECT_LOG_LOOKS.items() for k in kinds}
_KIND_OF = {k.casefold(): k for kinds in C.PROJECT_LOG_LOOKS.values() for k in kinds}
_HEAD_RE = re.compile(r"\**([^:*]+?)\**:\**\s*")
_GONE = "That Log entry changed or is gone; reload and try again."
_CHAT_RE = re.compile(r"\(\[chat\]\(#session-([^)]*)\)\)")
_BY_RE = re.compile(r"\s\((" + "|".join(re.escape(a) for a in ("Outis", "app", C.PROJECT_REVIEW_AUTHOR)) + r")\)$")


def key_of(text: Any) -> str:
    return hashlib.sha1(spot._norm(text).encode()).hexdigest()[:12]


def _parts(line: str) -> Dict[str, str]:
    """An entry taken apart: ``day``, ``kind``, ``first`` (its words with links), ``more`` (its indented rows), ``by``,
    ``tail`` (author and chat links as written)."""
    day, words = spot.dated(line)
    first, _sep, more = words.partition("\n")
    links = "".join(m.group(0) for m in spot._CHAT_LINK_RE.finditer(first))
    first = spot._CHAT_LINK_RE.sub("", first).strip()
    by = _BY_RE.search(first)
    first = first[:by.start()].rstrip() if by else first
    head = _HEAD_RE.match(first)
    kind = _KIND_OF.get(head.group(1).strip().casefold(), "") if head else ""
    return {"day": day, "kind": kind, "first": first[head.end():] if kind else first, "more": more,
            "by": by.group(1) if by else "", "tail": (f" ({by.group(1)})" if by else "") + links}


def _raw(p: Dict[str, str]) -> str:
    return (p["first"] + "\n" + textwrap.dedent(p["more"])).strip()


def parse(line: str) -> Dict[str, str]:
    p, chat = _parts(line), _CHAT_RE.search(line.partition("\n")[0])
    text = spot.plain(_raw(p))
    return {"line": line, "key": key_of(text), "day": p["day"], "kind": p["kind"], "look": _LOOK_OF.get(p["kind"].casefold(), "note"),
            "text": text, "raw": _raw(p), "by": p["by"], "chat": chat.group(1) if chat else ""}


def entries_of(owner: Optional[str], rows: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, str]]]:
    """pid -> parsed, dated entries, oldest first (one Log lookup for all)."""
    logs = spot.log_files(owner, [r.get("spot") or "" for r in rows])
    out = {}
    for r in rows:
        where = r.get("spot") or ""
        lines = spot.log_entries(owner, where, rel=logs.get(where)) if where else one_offs.entries(owner, r["id"]) if r.get("one_off") else []
        got = [parse(ln) for ln in lines]
        out[r["id"]] = sorted((e for e in got if e["day"]), key=lambda e: e["day"])
    return out


def albums_of(pids: Iterable[str]) -> Dict[str, str]:
    from core.database import Project, SessionLocal, in_chunks
    from src.projects import sections
    out = {}
    with SessionLocal() as db:
        for chunk in in_chunks(list(pids)):
            for pid, raw in db.query(Project.id, Project.sections).filter(Project.id.in_(chunk)).all():
                album = sections._load(raw)["media"]["album_id"]
                if album:
                    out[pid] = album
    return out


def photos(album: str, *, since: Optional[datetime] = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Still images of an album, newest first: ``{id, url, day, title, favorite, width, height}``."""
    from core import database
    from src.vault.gallery import is_video_name, stable_url
    img = database.GalleryImage
    with database.SessionLocal() as db:
        q = db.query(img.id, img.vault_path, img.created_at, img.taken_at, img.favorite, img.width, img.height).filter(
            img.album_id == album, img.is_active == True, img.vault_path.isnot(None))  # noqa: E712
        if since:
            q = q.filter(img.created_at >= since.astimezone(timezone.utc).replace(tzinfo=None))
        rows = [r for r in q.order_by(img.created_at.desc()).all() if not is_video_name(r.vault_path)]
    return [{"id": r.id, "url": stable_url(r.id) + "?thumb=1", "favorite": bool(r.favorite), "title": r.vault_path.rsplit("/", 1)[-1].rsplit(".", 1)[0],
             "width": r.width, "height": r.height,
             "day": (r.taken_at.date() if r.taken_at else to_user(r.created_at.replace(tzinfo=timezone.utc)).date()).isoformat()
             if r.taken_at or r.created_at else ""}
            for r in rows[:limit]]


def _today() -> date:
    from core.timefmt import user_today
    return user_today()


def _head(r: Dict[str, Any]) -> Dict[str, Any]:
    n = r.get("nav") or {}
    return {"id": r["id"], "name": r["name"], "category": r.get("category") or "", "status": r.get("board_status") or r["status"],
            "one_off": bool(r.get("one_off")), "topic": n.get("topic") or "", "tags": n.get("tags") or [], "picture": r.get("picture"),
            "progress": r.get("progress"), "waiting": r.get("waiting")}


def timeline(owner: Optional[str], weeks: Any = None, back: Any = 0, *, one_off: bool = False) -> Dict[str, Any]:
    """The ``weeks`` that end ``back`` weeks ago. ``older``: entries before the window exist."""
    weeks = min(max(int(weeks or C.PROJECT_TIMELINE_WEEKS), 1), C.PROJECT_TIMELINE_WEEKS_MAX)
    most = (_today() - date.min).days // 7 - weeks - 1
    end = _today() - timedelta(weeks=min(max(int(back or 0), 0), most))
    start = end - timedelta(days=7 * weeks - 1)
    first, last = start.isoformat(), end.isoformat()
    rows = [r for r in projects.list_projects(owner, "all") if one_off or not r["one_off"]]
    logs, albums, out, older = entries_of(owner, rows), albums_of([r["id"] for r in rows]), [], False
    for r in rows:
        mine = logs[r["id"]]
        older = older or any(e["day"] < first for e in mine)
        shown = [e for e in mine if first <= e["day"] <= last]
        days: Dict[str, List[Dict[str, str]]] = {}
        if r["id"] in albums:
            try:
                for p in photos(albums[r["id"]], since=datetime.combine(start, datetime.min.time(), timezone.utc)):
                    if first <= p["day"] <= last:
                        days.setdefault(p["day"], []).append(p)
            except Exception:
                logger.debug("timeline photos not read", exc_info=True)
        shown += [{"line": "", "key": f"photos-{d}", "day": d, "kind": "", "look": "photo", "by": "", "chat": "",
                   "text": f"{len(ps)} photo{'s' if len(ps) != 1 else ''}", "photos": ps[:4]} for d, ps in days.items()]
        out.append({**_head(r), "entries": sorted(shown, key=lambda e: e["day"])})
    return {"start": first, "end": last, "weeks": weeks, "older": older, "projects": out}


# ── weekly review ─────────────────────────────────────────────────────────

def _last_weekly(owner: Optional[str]) -> Optional[datetime]:
    from src.settings.routes.prefs import _load_for_user
    return parse_iso(_load_for_user(owner or None).get(C.PROJECT_WEEKLY_PREF_KEY))


def quiet(owner: Optional[str], rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Active projects with no progress for ``PROJECT_BOARD_STALE_DAYS`` (never marked: no activity), not kept lately, the
    longest quiet first. Idea topics are never quiet."""
    from src.settings.store import get_setting
    now = datetime.now(timezone.utc)
    again = now - timedelta(days=int(get_setting("project_quiet_again_days", C.PROJECT_QUIET_AGAIN_DAYS)))
    out = []
    for r in rows:
        n = r.get("nav") or {}
        if n.get("topic") or (r.get("board_status") or r["status"]) != "active":
            continue
        at = parse_iso((r.get("progress") or {}).get("at") or r.get("last_activity"))
        kept = parse_iso(n.get("kept_at"))
        if at and (now - at).days >= C.PROJECT_BOARD_STALE_DAYS and not (kept and kept > again):
            out.append({**_head(r), "since": at.isoformat()})
    return sorted(out, key=lambda r: r["since"])


def weekly(owner: Optional[str]) -> Dict[str, Any]:
    from core.timefmt import iso_utc
    done, today = _last_weekly(owner), _today()
    since = min(to_user(done).date(), today - timedelta(days=C.PROJECT_LOOK_BACK_DAYS)) if done else today - timedelta(days=C.PROJECT_LOOK_BACK_DAYS)
    since = max(since, today - timedelta(days=C.PROJECT_LOOK_BACK_DAYS_MAX))
    rows = [r for r in projects.list_projects(owner, "active")
            if r["nav"]["topic"] != "loose" and not r["one_off"]]
    marks.sized(rows)
    logs = entries_of(owner, rows)
    logged = [{"project": _head(r), **e} for r in rows for e in logs[r["id"]] if e["day"] >= since.isoformat()]
    still = quiet(owner, rows)
    for q in still[:C.PROJECT_LOOK_BACK_QUIET]:
        q["last"] = logs[q["id"]][-1] if logs[q["id"]] else None
    return {"since": since.isoformat(), "done_at": iso_utc(done) if done else "", "stale_days": C.PROJECT_BOARD_STALE_DAYS,
            "entries": sorted(logged, key=lambda e: (e["day"], e["project"]["name"]), reverse=True),
            "quiet": still[:C.PROJECT_LOOK_BACK_QUIET], "quiet_total": len(still)}


def finish_weekly(owner: Optional[str], at: Any = None) -> str:
    """Remember that this week's review is done -> the earlier time ("" = never), for Undo."""
    from core.timefmt import iso_utc, now_iso
    from src.settings.routes.prefs import PREFS_LOCK, _load_for_user, _save_for_user
    with PREFS_LOCK:
        prefs = _load_for_user(owner or None)
        before = str(prefs.get(C.PROJECT_WEEKLY_PREF_KEY) or "")
        prefs[C.PROJECT_WEEKLY_PREF_KEY] = now_iso() if at is None else iso_utc(parse_iso(at)) if parse_iso(at) else ""
        _save_for_user(owner or None, prefs)
    return before


def keep(owner: Optional[str], pid: str, on: bool = True) -> Dict[str, Any]:
    """A quiet project stays active; it is offered again after ``project_quiet_again_days``."""
    def change(data, _db):
        data["kept_at"] = nav._iso(nav._now()) if on else ""
    return nav._mutate(owner, pid, change)


def undo_keep(owner: Optional[str], *, project_id: str) -> None:
    keep(owner, project_id, False)


# ── correcting ────────────────────────────────────────────────────────────

def actor(by: str, session_id: Optional[str]):
    """An agent's Log write at its chat's trust level, unless the caller set an actor."""
    if by != "agent" or vault_history._ACTOR.get() is not None:
        return nullcontext()
    level = vault_trust.AGENT_TAINTED if session_id and taint.is_tainted(session_id) else vault_trust.AGENT
    return vault_history.actor("agent", session=session_id, reason="project log", trust=level)


def _note_of(p: Dict[str, str]) -> str:
    """The words a Progress entry's mark carries: its first row."""
    return clip(spot.plain(p["first"]), C.PROJECT_CODE_TEXT_MAX)


def _is_progress(p: Dict[str, str], day: str, note: str) -> bool:
    return _LOOK_OF.get(p["kind"].casefold()) == "progress" and p["day"] == day \
        and key_of(_note_of(p)) == key_of(spot.plain(note))


def mark_of(owner: Optional[str], pid: str, line: str) -> Optional[Dict[str, Any]]:
    """The card's progress mark that belongs to a Progress entry."""
    p = _parts(line)
    return next((m for m in projects.get(owner, pid, detail=False)["progress_marks"]
                 if _is_progress(p, to_user(parse_iso(m["at"])).date().isoformat(), m.get("note") or "")), None)


def _progress_entries(owner: Optional[str], pid: str, day: str, note: str) -> List[str]:
    return [e for e in spot.entries(owner, pid) if _is_progress(_parts(e), day, note)] if note else []


def progress_entry(owner: Optional[str], pid: str, day: str, note: str) -> str:
    """The Progress entry of that day with those words, "" when none."""
    return (_progress_entries(owner, pid, day, note) or [""])[-1]


def _set_marks(owner: Optional[str], pid: str, *, drop: Any = None, add: Any = None) -> None:
    if drop or add:
        projects.update(owner, pid, marks={"progress": {"drop": drop, "add": add}})


def _across(owner: Optional[str], pid: str, line: str, dest: str, new: str, put: Callable[[], Any]) -> Dict[str, Any]:
    """An entry from one Log to another: ``put`` writes it there first, so it is never in neither."""
    added, place = put(), None
    try:
        place = spot.replace_line(owner, pid, line, "")
    finally:
        if place is None and added:
            spot.remove_line(owner, dest, new)
    if place is None:
        raise projects.ProjectError(_GONE, 409)
    return place


def change(owner: Optional[str], pid: str, line: Any, *, text: Any = None, kind: Any = None, day: Any = None,
           to: Any = None, remove: bool = False, by: str = "user", session_id: Optional[str] = None) -> Dict[str, Any]:
    """-> ``{project_id, line, undo}``; ``undo`` = ``undo_change``'s arguments."""
    projects.active_row_for_write(owner, pid)
    line = spot.as_entry(line)
    dest = projects.resolve(owner, to) if str(to or "").strip() else pid
    if dest != pid:
        projects.active_row_for_write(owner, dest)
    old = parse(line)
    new = "" if remove else _rewritten(line, text, kind, day)
    if new == line and dest == pid:
        raise projects.ProjectError("Nothing to change.")
    now, mark = parse(new) if new else None, None
    with projects._LOCK, spot._LOG_LOCK, actor(by, session_id):
        if line not in spot.entries(owner, pid):
            raise projects.ProjectError(_GONE, 409)
        was = mark_of(owner, pid, line)
        if now and now["look"] == "progress" and (was or old["look"] != "progress"):
            mark = marks.progress(_note_of(_parts(new)), now["day"], by=(was or {}).get("by") or by, session_id=now["chat"] or None)
        if was and len(_progress_entries(owner, pid, old["day"], was["note"])) > 1:
            was = None
        if dest == pid:
            place = spot.replace_line(owner, pid, line, new)
            if place is None:
                raise projects.ProjectError(_GONE, 409)
        else:
            level = one_offs.worst_level(one_offs._load(pid)) or vault_trust.APP if one_offs.is_local(owner, pid) \
                else vault_trust.level_of_path(owner or None, spot.log_path(owner, pid))
            place = _across(owner, pid, line, dest, new, lambda: spot.append_lines(
                owner, dest, [new], trust=None if vault_trust.is_trusted(level) else level))
        if dest == pid:
            _set_marks(owner, pid, drop=was, add=mark)
        else:
            _set_marks(owner, pid, drop=was)
            _set_marks(owner, dest, add=mark)
    topic = ""
    if now and old["look"] == "idea":
        from src.projects import ideas
        topic = ideas.follow(owner, (pid, old["key"]), dest, now)
    return {"project_id": dest, "line": new,
            "undo": {"project_id": pid, "line": line, "mark": was, "now_id": dest, "now_line": new, "now_mark": mark,
                     "place": place, "topic": topic}}


def take_back(owner: Optional[str], pid: str, *, by: str = "user", session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The newest progress mark and its Log entry go -> ``undo_change``'s arguments; None without marks."""
    projects.active_row_for_write(owner, pid)
    mark = projects.get(owner, pid, detail=False)["progress"]
    if mark is None:
        return None
    line = progress_entry(owner, pid, to_user(parse_iso(mark["at"])).date().isoformat(), mark.get("note") or "")
    undo = change(owner, pid, line, remove=True, by=by, session_id=session_id)["undo"] if line else {"project_id": pid, "line": ""}
    if not undo.get("mark"):
        _set_marks(owner, pid, drop=mark)
        undo["mark"] = mark
    return undo


def _rewritten(line: str, text: Any, kind: Any, day: Any) -> str:
    """``line`` with what is given changed; the rest stays as written, however long."""
    if text is None and kind is None and day in (None, ""):
        return textwrap.dedent(line)
    p = _parts(line)
    first, more, raw = p["first"], p["more"], _raw(p)
    text = raw if text is None else str(text).replace("\r\n", "\n").strip()
    if not text:
        raise projects.ProjectError("Write the entry, or remove it.")
    if text != raw:
        most = max(C.PROJECT_LOG_LINE_CHARS, len(raw))
        if len(text) > most:
            raise projects.ProjectError(f"An entry can have up to {most} characters; this one has {len(text)}. Shorten it.")
        first, _sep, more = text.partition("\n")
        first, more = " ".join(first.split()), textwrap.indent(textwrap.dedent(more), "  ")
    day = marks.past_day(day).isoformat() if day not in (None, "") else p["day"]
    return spot.as_entry(spot.written(day, p["kind"] if kind is None else spot.entry_kind(kind),
                                      first + ("\n" + more if more.strip() else ""), p["tail"]))


def undo_change(owner: Optional[str], *, project_id: str, line: str, mark: Any = None, now_id: str = "", now_line: str = "",
                now_mark: Any = None, place: Any = None, topic: str = "") -> None:
    """The entry back where it was; nothing happens when it is there already."""
    projects.active_row_for_write(owner, project_id)
    now_id, line, now_line = now_id or project_id, spot.as_entry(line), spot.as_entry(now_line)
    place = place if isinstance(place, dict) else None
    with projects._LOCK, spot._LOG_LOCK:
        if now_line and now_line not in spot.entries(owner, now_id):
            if line in spot.entries(owner, project_id):
                return
            raise projects.ProjectError("changed since", 409)
        if now_line and now_id == project_id:
            spot.replace_line(owner, project_id, now_line, line, place=place)
        elif now_line:
            _across(owner, now_id, now_line, project_id, line, lambda: spot.restore_line(owner, project_id, line, place))
        elif line and not spot.restore_line(owner, project_id, line, place):
            return
        if now_id == project_id:
            _set_marks(owner, project_id, drop=now_mark, add=mark)
        else:
            _set_marks(owner, now_id, drop=now_mark)
            _set_marks(owner, project_id, add=mark)
    if now_line and parse(line)["look"] == "idea":
        from src.projects import ideas
        ideas.follow(owner, (now_id, parse(now_line)["key"]), project_id, parse(line), topic=topic)
