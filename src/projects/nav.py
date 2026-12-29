"""Project navigation data: tags, pin, links (project <-> project, project <-> entity), activity.

Stored in ``projects.nav`` (JSON): ``{"tags": [str], "pinned_at": iso | "", "links": [{"kind": "project",
"id", "note", "at", "by"}]}``. Project -> project links are stored once, on the project that made them; both
sides show them (``links_of`` reads the other projects' rows for incoming ones). Project <-> entity links
are entity links (target type ``project``, src/entities/store.py), so the entity page lists them with its
other linked items.

- ``of_row(row)``: the light part every list row carries (``to_dict`` -> ``row["nav"]``): tags, pinned, raw links.
- ``decorate(owner, rows, tasks=, now=)``: board extras: resolved link names (both directions), weekly
  ``activity`` counts from the project Log, tasks (made / done) and forge commits.
- ``normalize_views(value)``: saved board views (pref ``project_board_views``).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from core.timefmt import iso_utc, parse_iso
from src import constants as C

logger = logging.getLogger(__name__)

KINDS = ("project", "entity")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_PID_RE = re.compile(r"^pj-[0-9a-f]{12}$")


class NavError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return iso_utc(dt, timespec="seconds")


# ── stored shape ──────────────────────────────────────────────────────────

def _load(raw: Any) -> Dict[str, Any]:
    try:
        data = json.loads(raw) if isinstance(raw, str) and raw else (raw if isinstance(raw, dict) else {})
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    tags = [t for t in data.get("tags") or [] if isinstance(t, str) and t]
    links = []
    for ln in data.get("links") or []:
        if isinstance(ln, dict) and ln.get("kind") in KINDS and isinstance(ln.get("id"), str) and ln["id"]:
            links.append({"kind": ln["kind"], "id": ln["id"], "note": str(ln.get("note") or ""),
                          "at": str(ln.get("at") or ""), "by": str(ln.get("by") or "")})
    ideas = [i for i in data.get("ideas") or [] if isinstance(i, dict) and i.get("key") and i.get("from")]
    return {"tags": tags, "pinned_at": str(data.get("pinned_at") or ""), "links": links,
            "topic": data.get("topic") if data.get("topic") in C.PROJECT_TOPIC_KINDS else "", "ideas": ideas,
            "kept_at": str(data.get("kept_at") or ""), "skipped": [str(k) for k in data.get("skipped") or []],
            "suggest": data["suggest"] if isinstance(data.get("suggest"), dict) else {},
            "gaps": [g for g in data.get("gaps") or [] if isinstance(g, dict) and g.get("key") and g.get("text")],
            "review": _review(data.get("review"))}


def _review(value: Any) -> Dict[str, str]:
    """When the user last went through the project, and the rhythm: ``{"on": YYYY-MM-DD | "", "every"}``."""
    got = value if isinstance(value, dict) else {}
    every = str(got.get("every") or "")
    return {"on": str(got.get("on") or "")[:10], "every": every if every in C.VAULT_REVIEW_EVERY else ""}


def of_row(row) -> Dict[str, Any]:
    """Tags, pin and raw links of a ``Project`` row (no lookups)."""
    data = _load(getattr(row, "nav", None))
    return {"tags": data["tags"], "pinned": bool(data["pinned_at"]), "pinned_at": data["pinned_at"],
            "links": data["links"], "topic": data["topic"], "kept_at": data["kept_at"], "review": data["review"]}


def clean_tag(value: Any) -> str:
    text = " ".join(_CTRL_RE.sub(" ", str(value or "")).split()).strip().lstrip("#").strip()
    return text[:C.PROJECT_TAG_MAX_CHARS].strip()


def clean_tags(values: Any) -> List[str]:
    if isinstance(values, str):
        raise NavError("tags is a list of words.")
    out: List[str] = []
    seen = set()
    for v in values or []:
        t = clean_tag(v)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    if len(out) > C.PROJECT_TAGS_MAX:
        raise NavError(f"At most {C.PROJECT_TAGS_MAX} tags.")
    return out


def _mutate(owner: Optional[str], pid: str, change) -> Dict[str, Any]:
    """Read-change-write the nav JSON under the projects lock; pings ``nav``. Active or archived projects."""
    from src.projects import store as projects
    with projects._LOCK:
        db = projects._db()
        try:
            row = projects._row(db, owner, pid, statuses=(projects.ACTIVE, projects.ARCHIVED))
            data = _load(row.nav)
            change(data, db)
            row.nav = json.dumps(data, ensure_ascii=False)
            db.commit()
            out = of_row(row)
        finally:
            db.close()
    projects._events.publish(owner, pid, "nav")
    return out


def get_nav(owner: Optional[str], pid: str) -> Dict[str, Any]:
    from src.projects import store as projects
    db = projects._db()
    try:
        return of_row(projects._row(db, owner, pid, statuses=(projects.ACTIVE, projects.ARCHIVED)))
    finally:
        db.close()


def set_tags(owner: Optional[str], pid: str, tags: Any) -> Dict[str, Any]:
    clean = clean_tags(tags)

    def change(data, _db):
        data["tags"] = clean
    return _mutate(owner, pid, change)


def set_pinned(owner: Optional[str], pid: str, on: bool) -> Dict[str, Any]:
    def change(data, _db):
        data["pinned_at"] = (data["pinned_at"] or _iso(_now())) if on else ""
    return _mutate(owner, pid, change)


def set_review(owner: Optional[str], pid: str, *, on: Optional[str] = None, every: Optional[str] = None) -> Dict[str, Any]:
    """Reviewed on a day and / or the rhythm; None = as it is, "" clears."""
    if every and every not in C.VAULT_REVIEW_EVERY:
        raise NavError(f"every: one of {', '.join(C.VAULT_REVIEW_EVERY)}.")

    def change(data, _db):
        for key, value in (("on", on), ("every", every)):
            if value is not None:
                data["review"][key] = value
    return _mutate(owner, pid, change)


def _entity(owner: Optional[str], eid: str) -> Optional[Dict[str, Any]]:
    try:
        from src.entities import store as entities
        return entities.get_entities(owner or "", [eid]).get(eid)
    except Exception:
        logger.debug("entity %s not read", eid, exc_info=True)
        return None


def resolve_target(owner: Optional[str], target: Any) -> Tuple[str, str]:
    """Agent's ``target``: a project id (pj-...) / name, or an entity id / unique name -> (kind, id)."""
    t = " ".join(str(target or "").split())
    if not t:
        raise NavError("target is a project (pj-... id or name) or an entity (id or name).")
    if _PID_RE.match(t):
        return "project", t
    if _entity(owner, t):
        return "entity", t
    try:
        from src.entities import store as entities
        hits = entities.find_by_name(owner or "", t)
    except Exception:
        hits = []
    from src.projects import store as projects
    named = projects.named(owner, t)
    if len(named) + len(hits) > 1 and named:
        raise NavError(f"Several things are named {t!r}: " + ", ".join(
            [f"project {p['id']}" for p in named] + [f"entity {h['id']}" for h in hits[:8]]) + ". Pass the id.")
    if named:
        return "project", named[0]["id"]
    if len(hits) == 1:
        return "entity", hits[0]["id"]
    if len(hits) > 1:
        raise NavError("Several entities have that name: " + ", ".join(f"{h['name']} (id {h['id']})" for h in hits[:8])
                       + ". Pass the id.")
    raise NavError(f"No project or entity {t!r}.", 404)


def link(owner: Optional[str], pid: str, kind: str, target: str, note: Any = "", *, by: str = "user") -> Dict[str, Any]:
    """Project -> project: stored on this project. Project <-> entity: an entity link (target ``project``), so
    the entity page lists it with its other linked items."""
    from src.projects import store as projects
    kind = str(kind or "").strip().lower()
    target = str(target or "").strip()
    if kind not in KINDS:
        raise NavError("kind is project or entity.")
    note = " ".join(_CTRL_RE.sub(" ", str(note or "")).split())[:C.PROJECT_LINK_NOTE_MAX]
    if kind == "entity":
        get_nav(owner, pid)
        if not _entity(owner, target):
            raise NavError("Unknown entity.", 404)
        from src.entities import store as entities
        try:
            entities.link(owner or "", target, "project", pid, note)
        except entities.EntityError as exc:
            raise NavError(str(exc))
        projects._events.publish(owner, pid, "nav")
        return get_nav(owner, pid)
    if target == pid:
        raise NavError("A project cannot link to itself.")
    if not projects.exists(owner, target):
        raise NavError("Unknown project.", 404)

    def change(data, _db):
        for ln in data["links"]:
            if ln["kind"] == kind and ln["id"] == target:
                ln["note"] = note or ln["note"]
                return
        if len(data["links"]) >= C.PROJECT_LINKS_MAX:
            raise NavError(f"At most {C.PROJECT_LINKS_MAX} links per project.")
        data["links"].append({"kind": kind, "id": target, "note": note, "at": _iso(_now()), "by": by})
    out = _mutate(owner, pid, change)
    projects._events.publish(owner, target, "nav")
    return out


def unlink(owner: Optional[str], pid: str, kind: str, target: str) -> Dict[str, Any]:
    """Remove the link whichever side made it."""
    from src.projects import store as projects
    kind = str(kind or "").strip().lower()
    target = str(target or "").strip()
    if kind == "entity":
        get_nav(owner, pid)
        from src.entities import store as entities
        hits = [ln for ln in entities.links_of(owner or "", target) if ln["target_type"] == "project"
                and ln["target_id"] == pid]
        if not hits:
            raise NavError("No such link.", 404)
        for ln in hits:
            entities.unlink(owner or "", ln["id"])
        projects._events.publish(owner, pid, "nav")
        return get_nav(owner, pid)
    found = {}

    def change(data, _db):
        keep = [ln for ln in data["links"] if not (ln["kind"] == kind and ln["id"] == target)]
        found["here"] = len(keep) != len(data["links"])
        data["links"] = keep
    out = _mutate(owner, pid, change)

    def back(data, _db):
        keep = [ln for ln in data["links"] if not (ln["kind"] == "project" and ln["id"] == pid)]
        found["there"] = len(keep) != len(data["links"])
        data["links"] = keep
    try:
        _mutate(owner, target, back)
    except projects.ProjectError:
        pass
    if not (found.get("here") or found.get("there")):
        raise NavError("No such link.", 404)
    return out


def forget_project(owner: Optional[str], pid: str) -> None:
    """A purged project: other projects' links to it and entity links to it go."""
    from core.database import EntityLink
    from src.projects import store as projects
    for oid, _n, _s, data in _all_rows(owner):
        if oid != pid and any(ln["id"] == pid for ln in data["links"]):
            try:
                _mutate(owner, oid, lambda d, _db: d.__setitem__("links", [ln for ln in d["links"] if ln["id"] != pid]))
            except projects.ProjectError:
                pass
    from src.entities import store as entities
    with entities._session() as db:
        entities._visible(db.query(EntityLink), EntityLink, entities.norm_owner(owner)).filter(
            EntityLink.target_type == "project", EntityLink.target_id == pid).delete(synchronize_session=False)
        db.commit()


def _all_rows(owner: Optional[str]) -> List[Any]:
    from core.database import Project
    from src.projects import store as projects
    db = projects._db()
    try:
        rows = projects._query(db, projects._owner(owner)).filter(Project.status != projects.TRASHED).all()
        return [(r.id, r.name, r.status, _load(r.nav)) for r in rows]
    finally:
        db.close()


def _entity_links(owner: Optional[str]) -> Dict[str, List[Dict[str, Any]]]:
    """pid -> linked entities ``{id, name, kind}`` (entity links with target ``project``)."""
    try:
        from src.entities import store as entities
        return entities.entities_by_target(owner or "", "project")
    except Exception:
        logger.debug("project entity links not read", exc_info=True)
        return {}


def _merge_links(pid: str, rows: List[Tuple], ents: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    by_id = {r[0]: r for r in rows}
    mine = by_id.get(pid)
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for ln in (mine[3]["links"] if mine else []):
        other = by_id.get(ln["id"])
        if ln["kind"] != "project" or other is None:
            continue
        out[("project", ln["id"])] = {"kind": "project", "id": ln["id"], "name": other[1], "dir": "out",
                                      "note": ln["note"], "status": other[2]}
    for oid, oname, ostatus, onav in rows:
        if oid == pid:
            continue
        for ln in onav["links"]:
            if ln["kind"] == "project" and ln["id"] == pid:
                cur = out.get(("project", oid))
                if cur:
                    cur["dir"] = "both"
                    cur["note"] = cur["note"] or ln["note"]
                else:
                    out[("project", oid)] = {"kind": "project", "id": oid, "name": oname, "dir": "in",
                                             "note": ln["note"], "status": ostatus}
    for e in ents.get(pid, []):
        out[("entity", e["id"])] = {"kind": "entity", "id": e["id"], "name": e.get("name") or e["id"], "dir": "both",
                                    "note": "", "status": e.get("kind") or ""}
    return sorted(out.values(), key=lambda x: (x["kind"] != "project", x["name"].lower()))


def links_of(owner: Optional[str], pid: str) -> List[Dict[str, Any]]:
    """Both directions, names resolved: ``{kind, id, name, dir: out|in|both, note, status}`` (entity status =
    its kind)."""
    get_nav(owner, pid)
    return _merge_links(pid, _all_rows(owner), _entity_links(owner))


def projects_for_entity(owner: Optional[str], entity_id: str) -> List[Dict[str, Any]]:
    from src.entities import store as entities
    names = {r[0]: r for r in _all_rows(owner)}
    out = []
    for ln in entities.links_of(owner or "", entity_id):
        r = names.get(ln["target_id"]) if ln["target_type"] == "project" else None
        if r:
            out.append({"id": r[0], "name": r[1], "status": r[2], "note": ln.get("note") or ""})
    return sorted(out, key=lambda x: (x["status"] != "active", x["name"].lower()))


# ── activity (card sparkline) ─────────────────────────────────────────────

def _week_index(value: Any, start: datetime, weeks: int) -> int:
    dt = parse_iso(value)
    if dt is None or dt < start:
        return -1
    i = int((dt - start).total_seconds() // (7 * 86400))
    return i if 0 <= i < weeks else -1


def activity(owner: Optional[str], rows: List[Dict[str, Any]], *, tasks: Optional[Dict[str, List[Dict]]] = None,
             now: Optional[datetime] = None, newest: Optional[Dict[str, str]] = None) -> Dict[str, List[int]]:
    """pid -> weekly counts (``PROJECT_ACTIVITY_WEEKS``, oldest first): Log entries, tasks made / done, commits
    (forge watch state; fetched by its tick, never by this read). ``newest``: filled with pid -> its last Log entry
    (the Log is read once)."""
    from src.integrations import forge_watch
    from src.projects import spot
    now = now or _now()
    weeks = C.PROJECT_ACTIVITY_WEEKS
    start = (now - timedelta(days=7 * weeks))
    states = forge_watch.states(owner)
    out: Dict[str, List[int]] = {}
    logs = spot.log_files(owner, [r.get("spot") or "" for r in rows])
    for r in rows:
        pid = r["id"]
        counts = [0] * weeks
        where = r.get("spot") or ""
        entries = spot.log_entries(owner, where, rel=logs.get(where)) if where else []
        if newest is not None and entries:
            newest[pid] = spot.in_order(entries)[-1]
        stamps: List[Any] = list(spot.entry_dates(entries))
        for t in (tasks or {}).get(pid, []):
            stamps.append(t.get("created"))
            if t.get("completed"):
                stamps.append(t["completed"])
        repo = ((r.get("code_summary") or {}).get("repo") or {}).get("full_name")
        if repo:
            stamps += (states.get(repo.lower()) or {}).get("commits") or []
        for s in stamps:
            i = _week_index(s, start, weeks)
            if i >= 0:
                counts[i] += 1
        out[pid] = counts
    return out


def progress_weeks(marks: List[Dict[str, Any]], now: Optional[datetime] = None) -> List[int]:
    """Progress marks per week, the same weeks as ``activity``."""
    weeks = C.PROJECT_ACTIVITY_WEEKS
    start = (now or _now()) - timedelta(days=7 * weeks)
    counts = [0] * weeks
    for m in marks:
        i = _week_index(m.get("at"), start, weeks)
        if i >= 0:
            counts[i] += 1
    return counts


def decorate(owner: Optional[str], rows: List[Dict[str, Any]], *, tasks: Optional[Dict[str, List[Dict]]] = None,
             now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Board extras on ``row["nav"]``: ``links`` resolved (both sides), ``activity``. Never raises."""
    try:
        all_rows = _all_rows(owner)
        ents = _entity_links(owner)
    except Exception:
        logger.debug("board links not read", exc_info=True)
        all_rows, ents = [], {}
    newest: Dict[str, str] = {}
    try:
        act = activity(owner, rows, tasks=tasks, now=now, newest=newest)
    except Exception:
        logger.debug("board activity not read", exc_info=True)
        act = {}
    for r in rows:
        nav = dict(r.get("nav") or {"tags": [], "pinned": False, "pinned_at": "", "links": []})
        try:
            nav["links"] = _merge_links(r["id"], all_rows, ents)
        except Exception:
            nav["links"] = []
        nav["activity"] = act.get(r["id"], [0] * C.PROJECT_ACTIVITY_WEEKS)
        nav["progress"] = progress_weeks(r.get("progress_marks") or [], now=now)
        nav["last_entry"] = newest.get(r["id"], "")
        r["nav"] = nav
    return rows


# ── saved board views (pref) ──────────────────────────────────────────────

_VIEW_TEXT = ("type", "category", "machine", "place", "size", "tag", "q")


def normalize_views(value: Any) -> List[Dict[str, Any]]:
    """``[{name, filters: {type, category, status, machine, place, size, tag, q, stale, waiting}, group, sort, layout?, detail?, pictures? (only False is kept)}]``."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("project_board_views is a list of views")
    out, names = [], set()
    for v in value:
        if not isinstance(v, dict):
            raise ValueError("each view is an object")
        name = " ".join(_CTRL_RE.sub(" ", str(v.get("name") or "")).split())[:C.PROJECT_BOARD_VIEW_NAME_MAX]
        if not name:
            raise ValueError("each view needs a name")
        if name.lower() in names:
            continue
        names.add(name.lower())
        f = v.get("filters") if isinstance(v.get("filters"), dict) else {}
        filters: Dict[str, Any] = {k: " ".join(str(f.get(k) or "").split())[:200] for k in _VIEW_TEXT if f.get(k)}
        status = str(f.get("status") or "open")
        filters["status"] = status if status in C.PROJECT_BOARD_STATUSES else "open"
        filters.update({k: True for k in ("stale", "waiting") if f.get(k)})
        group = str(v.get("group") or "")
        looks = {k: v[k] for k, known in (("layout", C.PROJECT_BOARD_LAYOUTS), ("detail", C.PROJECT_BOARD_DETAILS)) if v.get(k) in known}
        if v.get("pictures") is False:
            looks["pictures"] = False
        out.append({"name": name, "filters": filters, "group": group if group in C.PROJECT_BOARD_GROUPS else "",
                    "sort": " ".join(str(v.get("sort") or "").split())[:20], **looks})
    if len(out) > C.PROJECT_BOARD_VIEWS_MAX:
        raise ValueError(f"At most {C.PROJECT_BOARD_VIEWS_MAX} saved views")
    return out
