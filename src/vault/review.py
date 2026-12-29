"""Wiki review (knowledge.md "Wiki review").

Per-page review data lives in the page's frontmatter (``reviewed``, ``review_every``, ``review``,
``review_note``, ``todo``; ``reviewed_hash`` stamped by the app): it moves with the page. The queue, the
Review view and slice packs are derived from it, never stored. Slices (folder, tag, MOC, entity, project,
search, hand-picked pages, review-due pages) become ``wiki_review`` projects (``src/projects/review_slice.py``).
"""
from __future__ import annotations

import difflib
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from src.vault import stale as vault_stale
from src.vault import store as vs
from src.vault.store import VaultError
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

QUEUE_KINDS = ("unreviewed", "due", "changed", "needs_more", "todo", "unconfirmed")
ROOT_AREA = ""


def _today(now: Optional[float] = None) -> str:
    from src.vault.stale import _today as user_today
    return user_today(now)


def _fm(row) -> Dict[str, Any]:
    try:
        fm = loads_or(row.frontmatter, {})
    except (TypeError, ValueError):
        fm = {}
    return fm if isinstance(fm, dict) else {}


def _tags(row) -> List[str]:
    try:
        tags = loads_or(row.tags, [])
    except (TypeError, ValueError):
        tags = []
    return [str(t).lstrip("#").casefold() for t in tags or [] if str(t).strip()]


def _rows(owner) -> List[Tuple[Any, Dict[str, Any]]]:
    """(row, frontmatter) of the owner's reviewable pages (stale.tracked), path order."""
    from core.database import VaultPage
    if not vs.enabled():
        return []
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner or None).all()
        for r in rows:
            sess.expunge(r)
    finally:
        sess.close()
    tools = _tool_project_ids(owner)
    out = []
    for r in rows:
        fm = _fm(r)
        if vault_stale.tracked(r.path, fm) and str(fm.get("project") or "") not in tools:
            out.append((r, fm))
    out.sort(key=lambda t: t[0].path.casefold())
    return out


def _tool_project_ids(owner) -> set:
    """Ids of the app's own review / restructure projects (their project pages stay out of the review)."""
    try:
        from core.database import Project
        from src.projects import store as projects
        db = projects._db()
        try:
            rows = projects._query(db, projects._owner(owner)).filter(Project.kind.in_(
                (*C.REVIEW_PROJECT_KIND_SET, C.PROJECT_KIND_WIKI_STRUCTURE))).all()
            return {r.id for r in rows}
        finally:
            db.close()
    except Exception:
        return set()


def area(rel: str) -> str:
    """Top folder of a page ("" = vault root)."""
    rel = str(rel or "")
    return rel.split("/", 1)[0] if "/" in rel else ROOT_AREA


def folder_of(rel: str) -> str:
    return rel.rsplit("/", 1)[0] if "/" in str(rel or "") else ""


def _in(rel: str, folder: str) -> bool:
    folder = str(folder or "").strip().strip("/")
    return not folder or rel.casefold().startswith(folder.casefold() + "/")


def _body(owner, rel: str) -> str:
    try:
        text = vs.confine(vs.owner_root(owner), rel).read_text(encoding="utf-8", errors="replace")
    except (OSError, VaultError):
        return ""
    return vs.split_frontmatter(text)[1]


def _body_at(owner, page_id: str, want: str) -> Optional[str]:
    """Body of the newest kept version whose body hash is ``want``, or None."""
    from src.vault import history as vault_history
    try:
        versions = vault_history.history(owner, page_id, limit=200).get("versions") or []
    except Exception:
        return None
    for v in versions:
        if v.get("op") == "delete":
            continue
        try:
            text = vault_history.version(owner, page_id, v["v"])["text"]
        except Exception:
            continue
        body = vs.split_frontmatter(text)[1]
        if vault_stale.body_hash(body) == want:
            return body
    return None


def lines_changed(old: str, new: str) -> int:
    """Lines added or removed (the larger), blank lines ignored."""
    a = [ln.rstrip() for ln in str(old or "").splitlines() if ln.strip()]
    b = [ln.rstrip() for ln in str(new or "").splitlines() if ln.strip()]
    added = removed = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op in ("replace", "delete"):
            removed += i2 - i1
        if op in ("replace", "insert"):
            added += j2 - j1
    return max(added, removed)


def changed_since_review(owner, row, fm: Dict[str, Any], body: Optional[str] = None) -> bool:
    """Reviewed page whose body moved on by VAULT_REVIEW_CHANGED_LINES or more since its ``reviewed_hash``
    (the old body is found in page history by that hash; not found = changed). No hash (date set outside
    the app): changed when the file is newer than the review date."""
    done = vault_stale.reviewed_on(fm)
    if not done:
        return False
    want = str(fm.get(vault_stale.HASH) or "").strip()
    if not want:
        return vault_stale.row_date(row) > done
    body = _body(owner, row.path) if body is None else body
    if vault_stale.body_hash(body) == want:
        return False
    old = _body_at(owner, row.id, want)
    return old is None or lines_changed(old, body) >= C.VAULT_REVIEW_CHANGED_LINES


def page_state(fm: Dict[str, Any], rel: str, now: Optional[float] = None) -> Dict[str, Any]:
    """Review fields of one page as the UI / tools show them (due computed, never stored)."""
    due = vault_stale.review_date(fm, rel)
    return {"reviewed": vault_stale.reviewed_on(fm), "every": vault_stale.every_of(fm),
            "due": due, "overdue": bool(due) and due <= _today(now), "state": vault_stale.state_of(fm),
            "note": " ".join(str(fm.get(vault_stale.NOTE) or "").split())[:C.VAULT_REVIEW_NOTE_CHARS],
            "todo": vault_stale.todos(fm)}


def _entry(row, fm: Dict[str, Any], now: Optional[float]) -> Dict[str, Any]:
    return {"id": row.id, "path": row.path, "title": Path(row.path).stem, "area": area(row.path),
            "folder": folder_of(row.path), "unconfirmed": int(getattr(row, "unconfirmed", 0) or 0),
            **page_state(fm, row.path, now)}


def queue(owner, *, folder: str = "", paths: Optional[Iterable[str]] = None,
          now: Optional[float] = None, changes: bool = True) -> Dict[str, Any]:
    """Review queue: ``{unreviewed, due, changed, needs_more, todo, counts, total}`` (one page may sit in
    several lists). ``paths`` limits it to those pages (a slice); ``folder`` to a folder."""
    want = {str(p) for p in paths} if paths is not None else None
    out: Dict[str, Any] = {k: [] for k in QUEUE_KINDS}
    total = 0
    for row, fm in _rows(owner):
        if want is not None and row.path not in want:
            continue
        if not _in(row.path, folder):
            continue
        total += 1
        e = _entry(row, fm, now)
        if not e["reviewed"]:
            out["unreviewed"].append(e)
        elif e["overdue"]:
            out["due"].append(e)
        elif changes and changed_since_review(owner, row, fm):
            out["changed"].append(e)
        if e["state"] == "needs_more":
            out["needs_more"].append(e)
        if e["todo"]:
            out["todo"].append(e)
        if e["unconfirmed"]:
            out["unconfirmed"].append(e)
    out["unconfirmed"].sort(key=lambda e: (-e["unconfirmed"], e["path"].casefold()))
    out["due"].sort(key=lambda e: (e["due"], e["path"].casefold()))
    out["counts"] = {k: len(out[k]) for k in QUEUE_KINDS}
    for k in QUEUE_KINDS:
        out[k] = out[k][:C.WIKI_REVIEW_QUEUE_MAX]
    out["total"] = total
    return out


def queue_text(q: Dict[str, Any], scope: str = "") -> str:
    """Model-facing queue."""
    c = q["counts"]
    head = (f"Review queue{(' for ' + scope) if scope else ''}: {q['total']} page(s); "
            f"{c['unreviewed']} not reviewed, {c['due']} due, {c['changed']} changed since review, "
            f"{c['needs_more']} needs_more, {c['todo']} with open todos, {c['unconfirmed']} with unconfirmed "
            "claims ({?...?}).")
    lines = [head]
    for kind, label in (("unconfirmed", "Unconfirmed claims"), ("due", "Due"), ("changed", "Changed since review"),
                        ("needs_more", "Needs more"), ("todo", "Open todos"), ("unreviewed", "Not reviewed")):
        rows = q[kind][:40]
        if not rows:
            continue
        lines.append(f"{label}:")
        for e in rows:
            bit = ""
            if kind == "due":
                bit = f" (due {e['due']}, every {vault_stale.every_label(e['every'])})"
            elif kind == "changed":
                bit = f" (reviewed {e['reviewed']})"
            elif kind == "needs_more":
                bit = f" ({e['note']})" if e["note"] else ""
            elif kind == "todo":
                bit = ": " + "; ".join(e["todo"])
            elif kind == "unconfirmed":
                bit = f" ({e['unconfirmed']})"
            lines.append(f"- [[{e['path'][:-3]}]]{bit}")
        if len(q[kind]) > 40:
            lines.append(f"  +{len(q[kind]) - 40} more")
    return "\n".join(lines)


# ── Review view (Library > Wiki) ──────────────────────────────────────────

def tree(owner, now: Optional[float] = None, rows=None) -> List[Dict[str, Any]]:
    """Folders (depth-first) with pages (nested included), reviewed share and next due date."""
    rows = _rows(owner) if rows is None else rows
    stats: Dict[str, Dict[str, Any]] = {}
    today = _today(now)
    for row, fm in rows:
        folder = folder_of(row.path)
        chain = [""]
        parts = folder.split("/") if folder else []
        for i in range(len(parts)):
            chain.append("/".join(parts[:i + 1]))
        st = page_state(fm, row.path, now)
        for f in chain:
            s = stats.setdefault(f, {"pages": 0, "reviewed": 0, "due": 0, "next_due": "", "unconfirmed": 0})
            s["pages"] += 1
            s["unconfirmed"] += int(getattr(row, "unconfirmed", 0) or 0)
            if st["reviewed"] and not st["overdue"]:
                s["reviewed"] += 1
            if st["overdue"]:
                s["due"] += 1
            if st["due"] and st["due"] > today and (not s["next_due"] or st["due"] < s["next_due"]):
                s["next_due"] = st["due"]
    out = []
    for f in sorted(stats, key=lambda x: [p.casefold() for p in x.split("/")] if x else []):
        s = stats[f]
        out.append({"folder": f, "name": f.rsplit("/", 1)[-1] if f else "", "depth": f.count("/") + 1 if f else 0,
                    "pages": s["pages"], "reviewed": s["reviewed"], "due": s["due"],
                    "pct": round(100 * s["reviewed"] / s["pages"]) if s["pages"] else 0, "next_due": s["next_due"],
                    "unconfirmed": s["unconfirmed"]})
    return out


def open_projects(owner) -> List[Dict[str, Any]]:
    """Active review slice projects: ``[{id, name, slice, phase, status}]``."""
    from core.database import Project
    from src.projects import guided, store as projects
    db = projects._db()
    try:
        rows = projects._query(db, projects._owner(owner)).filter(
            Project.kind == C.PROJECT_KIND_WIKI_REVIEW, Project.status == projects.ACTIVE).all()
        out = []
        for p in sorted(rows, key=lambda r: r.created_at, reverse=True):
            run = guided._facts(db, p)
            out.append({"id": p.id, "name": p.name, "slice": slice_of_row(p),
                        "status": run["status"] if run is not None else "",
                        "phase": guided.phase(run) if run is not None else ""})
        return out
    finally:
        db.close()


_VIEW_CACHE: Dict[Any, Any] = {}


def view(owner, now: Optional[float] = None) -> Dict[str, Any]:
    """Library > Wiki Review view: tree, open review projects, todos / needs_more by area, the queue. All but the
    projects kept per wiki generation and day (0.35 s at 10k pages)."""
    import time as _time
    from src.vault import store as vs
    gen = vs.generation() if (now is None and vs.generation_tracked()) else None
    from core import database
    key = (owner, str(vs.owner_root(owner)), id(database.SessionLocal), _today(now))
    hit = _VIEW_CACHE.get(key)
    if gen is not None and hit and hit[0] == gen and _time.monotonic() - hit[1] < C.VAULT_TREE_CACHE_SECONDS:
        base = hit[2]
    else:
        base = _view_base(owner, now)
        if gen is not None and vs.generation() == gen:
            if len(_VIEW_CACHE) > 16:
                _VIEW_CACHE.clear()
            _VIEW_CACHE[key] = (gen, _time.monotonic(), base)
    try:
        projects = open_projects(owner)
    except Exception:
        logger.debug("review view: projects not read", exc_info=True)
        projects = []
    from core import hooks
    extra: Dict[str, Any] = {"entities_unconfirmed": 0}
    for part in hooks.run("review.view_counts", owner):
        if isinstance(part, dict):
            extra.update(part)
    return {**base, "projects": projects, **extra}


def _view_base(owner, now: Optional[float] = None) -> Dict[str, Any]:
    rows = _rows(owner)
    q = queue(owner, now=now)
    by_area: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for kind in ("todo", "needs_more"):
        for e in q[kind]:
            by_area.setdefault(e["area"], {"todo": [], "needs_more": []})[kind].append(e)
    groups = [{"area": a, "todo": v["todo"], "needs_more": v["needs_more"]}
              for a, v in sorted(by_area.items(), key=lambda kv: kv[0].casefold())]
    profile = sum(1 for r, _fm in rows if vault_stale._profile_page(r.path.casefold()))
    return {"tree": tree(owner, now, rows), "groups": groups,
            "queue": {k: q[k] for k in ("unconfirmed", "unreviewed", "due", "changed")}, "counts": q["counts"],
            "total": q["total"], "profile": profile, "every": list(C.VAULT_REVIEW_EVERY), "today": _today(now)}


# ── slices ────────────────────────────────────────────────────────────────

def clean_slice(raw: Any) -> Dict[str, Any]:
    """``{kind, value, name}``; ``paths`` value = list of page paths. Raises VaultError."""
    if not isinstance(raw, dict):
        raise VaultError("A review slice is {kind, value}.")
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in C.WIKI_REVIEW_SLICE_KINDS:
        raise VaultError(f"Slice kind: one of {', '.join(C.WIKI_REVIEW_SLICE_KINDS)}.")
    value = raw.get("value")
    if kind == "paths":
        items = value if isinstance(value, list) else [value]
        value = [str(v).strip().strip("/") for v in items if str(v or "").strip()][:C.WIKI_REVIEW_SLICE_MAX]
        if not value:
            raise VaultError("A hand-picked slice needs pages.")
    else:
        value = " ".join(str(value or "").split()).strip().strip("/") if kind != "query" else \
            " ".join(str(value or "").split())
        if not value and kind != "due":
            raise VaultError(f"A {kind} slice needs a value.")
        if kind == "tag":
            value = value.lstrip("#")
    out = {"kind": kind, "value": value}
    out["name"] = " ".join(str(raw.get("name") or "").split())[:80] or slice_name(out)
    return out


def slice_name(sl: Dict[str, Any]) -> str:
    kind, value = sl.get("kind"), sl.get("value")
    if kind == "folder":
        return f"{value}/"
    if kind == "tag":
        return f"#{value}"
    if kind == "moc":
        return Path(str(value)).stem
    if kind == "entity":
        return str(value)
    if kind == "project":
        return f"project {value}"
    if kind == "query":
        return f'search "{value}"'
    if kind == "paths":
        n = len(value or [])
        return f"{n} picked page{'s' if n != 1 else ''}"
    return f"due pages in {value}/" if value else "due pages"


def slice_of_row(project_row) -> Optional[Dict[str, Any]]:
    try:
        sl = json.loads(getattr(project_row, "slice", None) or "null")
    except (TypeError, ValueError):
        return None
    return sl if isinstance(sl, dict) else None


def _page_row(rows, value: str):
    """Row a page reference names (path, title or alias), or None."""
    want = str(value or "").strip()
    if not want:
        return None
    low = want.casefold()
    low_md = low if low.endswith(".md") else low + ".md"
    md = want if low.endswith(".md") else want + ".md"
    try:
        hit = vs.pick_case([r.path for r, _fm in rows], md)
    except vs.VaultAmbiguous:
        return None
    if hit:
        return next(r for r, _fm in rows if r.path == hit)
    index = vs.PageIndex((r.id, r.path, loads_or(r.aliases, [])) for r, _fm in rows)
    pid = vs.resolve_target(want[:-3] if low.endswith(".md") else want, index)
    return next((r for r, _fm in rows if r.id == pid), None)


def _links_from(owner, ids: Iterable[str]) -> Dict[str, List[str]]:
    from core.database import VaultLink
    ids = list(ids)
    if not ids:
        return {}
    sess = vs._default_session()
    try:
        q = vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target_id), VaultLink.owner, owner or None)
        out: Dict[str, List[str]] = {}
        for s, t in q.filter(VaultLink.src_id.in_(ids)).all():
            if t:
                out.setdefault(s, []).append(t)
        return out
    finally:
        sess.close()


def _links_to(owner, ids: Iterable[str]) -> Dict[str, List[str]]:
    from core.database import VaultLink
    ids = list(ids)
    if not ids:
        return {}
    sess = vs._default_session()
    try:
        q = vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target_id), VaultLink.owner, owner or None)
        out: Dict[str, List[str]] = {}
        for s, t in q.filter(VaultLink.target_id.in_(ids)).all():
            out.setdefault(t, []).append(s)
        return out
    finally:
        sess.close()


def _entities_of(fm: Dict[str, Any]) -> List[str]:
    from src.vault.meta import as_list
    out = []
    for e in as_list(fm.get("entities")):
        name = str(e).strip().strip("[]").split("|")[-1].split("/")[-1].strip()
        if name:
            out.append(name.casefold())
    return out


def slice_paths(owner, sl: Dict[str, Any], now: Optional[float] = None, rows=None) -> List[str]:
    """Pages a slice covers (structural: folder, tag, MOC links, entity, project, search hits, picked, due)."""
    rows = _rows(owner) if rows is None else rows
    kind, value = sl.get("kind"), sl.get("value")
    by_id = {r.id: r for r, _fm in rows}
    picked: List[str] = []
    if kind == "folder":
        picked = [r.path for r, _fm in rows if _in(r.path, value)]
    elif kind == "tag":
        want = str(value).casefold()
        picked = [r.path for r, fm in rows if want in _tags(r)]
    elif kind == "moc":
        moc = _page_row(rows, value)
        if moc is None:
            raise VaultError(f"No page {value!r} for this slice.")
        picked = [moc.path] + [by_id[t].path for t in _links_from(owner, [moc.id]).get(moc.id, []) if t in by_id]
    elif kind == "entity":
        want = str(value).split("/")[-1].casefold()
        ent_ids = _entity_page_ids(owner, want)
        linking = {s for ids in _links_to(owner, ent_ids).values() for s in ids}
        picked = [r.path for r, fm in rows if want in _entities_of(fm) or r.id in linking]
    elif kind == "project":
        picked = _project_paths(owner, str(value), rows)
    elif kind == "query":
        from src.vault import search as vault_search
        hits = vault_search.search_pages(owner or None, str(value), limit=C.WIKI_REVIEW_PACK_RELATED).get("hits") or []
        have = {r.path for r, _fm in rows}
        picked = [h["path"] for h in hits if h.get("path") in have]
    elif kind == "paths":
        for v in value or []:
            r = _page_row(rows, v)
            if r is not None:
                picked.append(r.path)
    elif kind == "due":
        today = _today(now)
        picked = [r.path for r, fm in rows if _in(r.path, value)
                  and (vault_stale.review_date(fm, r.path) or "9999") <= today]
    return list(dict.fromkeys(picked))[:C.WIKI_REVIEW_SLICE_MAX]


def live_paths(owner, sl: Dict[str, Any], now: Optional[float] = None) -> List[str]:
    """``slice_paths`` of a slice under review; its map of contents removed meanwhile = nothing left."""
    if sl.get("kind") == "moc" and _page_row(_rows(owner), sl.get("value")) is None:
        return []
    return slice_paths(owner, sl, now)


def _entity_page_ids(owner, name: str) -> List[str]:
    from core.database import VaultPage
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage.id, VaultPage.path), VaultPage.owner, owner or None).all()
    finally:
        sess.close()
    folder = C.VAULT_ENTITIES_FOLDER.casefold() + "/"
    return [i for i, p in rows if p.casefold().startswith(folder) and Path(p).stem.casefold() == name]


def _project_place(owner, pid: str) -> Tuple[Any, str]:
    """(page id or None, wiki folder) of a project."""
    from src.projects import store as projects
    from src.vault import library
    try:
        project = projects.get(owner or None, pid, detail=False)
    except Exception:
        raise VaultError(f"No project {pid!r} for this slice.")
    folder = library.project_spot(owner or None, pid, str(project.get("name") or ""))
    return (library.find(owner or None, library.PROJECT, project=pid) or {}).get("id"), folder


def project_pages(owner, pid: str, rows) -> Tuple[List[str], Dict[str, set]]:
    """(own, linking): the project's page and folder; other pages that link to its page: {path: link targets used}."""
    from core.database import VaultLink
    page_id, folder = _project_place(owner, pid)
    own = [r.path for r, _fm in rows if r.id == page_id or _in(r.path, folder)]
    targets: Dict[str, set] = {}
    if page_id:
        sess = vs._default_session()
        try:
            q = vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target), VaultLink.owner, owner or None)
            for src, target in q.filter(VaultLink.target_id == page_id).all():
                targets.setdefault(src, set()).add(str(target).strip().casefold())
        finally:
            sess.close()
    mine = set(own)
    return own, {r.path: targets[r.id] for r, _fm in rows if r.id in targets and r.path not in mine}


def _project_paths(owner, pid: str, rows) -> List[str]:
    page_id, folder = _project_place(owner, pid)
    linking = set(_links_to(owner, [page_id]).get(page_id, [])) if page_id else set()
    out = [r.path for r, _fm in rows if r.id == page_id]
    out += [r.path for r, _fm in rows if _in(r.path, folder) or r.id in linking]
    return out


# ── slice pack (scoping input) ───────────────────────────────

def pack(owner, sl: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """Structural pack: slice pages (title, summary, outline, review fields, todos) and related pages outside
    the slice (links out / in, shared entities or aliases, top search matches), listed apart."""
    from src.vault import outline as vault_outline
    rows = _rows(owner)
    paths = slice_paths(owner, sl, now, rows)
    inside = set(paths)
    by_path = {r.path: (r, fm) for r, fm in rows}
    by_id = {r.id: (r, fm) for r, fm in rows}
    ids = [by_path[p][0].id for p in paths if p in by_path]
    pages = []
    for p in paths[:C.WIKI_REVIEW_PACK_PAGES]:
        row, fm = by_path[p]
        body = _body(owner, p)
        e = _entry(row, fm, now)
        e["summary"] = " ".join(str(fm.get("summary") or "").split())[:200]
        e["outline"] = vault_outline.line(fm, body)
        e["changed"] = changed_since_review(owner, row, fm, body)
        e["moc"] = str(fm.get("moc")).lower() == "true"
        e["source_url"] = str(fm.get("source_url") or "").strip()
        e["source_hash"] = str(fm.get(vault_stale.SOURCE_HASH) or "").strip()
        from src.vault import unconfirmed as vault_unconfirmed
        e["claims"] = vault_unconfirmed.claims(body)[:C.WIKI_REVIEW_PACK_CLAIMS]
        if e["moc"] and fm.get("expects"):
            from src.vault.meta import as_list
            e["expects"] = as_list(fm.get("expects"))
        pages.append(e)
    rest = [Path(p).stem for p in paths[C.WIKI_REVIEW_PACK_PAGES:]]
    related: Dict[str, List[str]] = {}

    def add(pid: str, why: str) -> None:
        if pid in by_id and by_id[pid][0].path not in inside:
            related.setdefault(by_id[pid][0].path, [])
            if why not in related[by_id[pid][0].path]:
                related[by_id[pid][0].path].append(why)

    for src, targets in _links_from(owner, ids).items():
        for t in targets:
            add(t, f"linked from [[{Path(by_id[src][0].path).stem}]]" if src in by_id else "linked from the slice")
    for t, srcs in _links_to(owner, ids).items():
        for s in srcs:
            add(s, f"links to [[{Path(by_id[t][0].path).stem}]]" if t in by_id else "links into the slice")
    ents = {e for p in paths if p in by_path for e in _entities_of(by_path[p][1])}
    names = set()
    for p in paths:
        if p in by_path:
            names.add(Path(p).stem.casefold())
            from src.vault.meta import as_list
            names.update(a.casefold() for a in as_list(by_path[p][1].get("aliases")))
    for r, fm in rows:
        if r.path in inside:
            continue
        shared = sorted(ents & set(_entities_of(fm)))
        if shared:
            add(r.id, "shares entity " + ", ".join(shared[:3]))
        from src.vault.meta import as_list
        same = sorted(names & ({Path(r.path).stem.casefold()} | {a.casefold() for a in as_list(fm.get("aliases"))}))
        if same:
            add(r.id, "same name or alias " + ", ".join(same[:3]))
    topic = str(sl.get("value") if sl.get("kind") in ("query", "tag", "entity") else sl.get("name") or "")
    topic = topic.strip("#/") or slice_name(sl)
    try:
        from src.vault import search as vault_search
        hits = vault_search.search_pages(owner or None, topic, limit=C.WIKI_REVIEW_PACK_SEARCH).get("hits") or []
    except Exception:
        hits = []
    for h in hits:
        if h.get("path") in by_path:
            add(by_path[h["path"]][0].id, f'search match for "{topic}"')
    rel_rows = []
    for p, whys in sorted(related.items(), key=lambda kv: (-len(kv[1]), kv[0].casefold()))[:C.WIKI_REVIEW_PACK_RELATED]:
        row, fm = by_path[p]
        rel_rows.append({"path": p, "title": Path(p).stem, "area": area(p),
                         "summary": " ".join(str(fm.get("summary") or "").split())[:160], "why": whys[:4]})
    q = queue(owner, paths=paths, now=now)
    return {"slice": sl, "pages": pages, "more": rest, "related": rel_rows, "total": len(paths),
            "counts": q["counts"]}


def pack_text(p: Dict[str, Any]) -> str:
    sl = p["slice"]
    c = p["counts"]
    lines = [f"Slice {sl.get('name') or slice_name(sl)} ({sl['kind']}): {p['total']} page(s); "
             f"{c['unreviewed']} not reviewed, {c['due']} due, {c['changed']} changed since review, "
             f"{c['needs_more']} needs_more, {c['todo']} with todos, {c['unconfirmed']} with unconfirmed claims.",
             "", "Slice pages:"]
    for e in p["pages"]:
        bits = [f"- [[{e['path'][:-3]}]]"]
        if e["summary"]:
            bits.append(e["summary"])
        if e["outline"]:
            bits.append(e["outline"])
        rv = (f"reviewed {e['reviewed']} every {vault_stale.every_label(e['every'])}" if e["reviewed"]
              else "not reviewed")
        if e["overdue"]:
            rv += f", due {e['due']}"
        if e.get("changed"):
            rv += ", changed since"
        if e["state"]:
            rv += f", {e['state']}" + (f" ({e['note']})" if e["note"] else "")
        bits.append(rv)
        if e["todo"]:
            bits.append("todo: " + "; ".join(e["todo"]))
        if e.get("expects"):
            bits.append("expects: " + "; ".join(e["expects"]))
        if e.get("claims"):
            bits.append("unconfirmed: " + "; ".join(f'{i + 1} "{t[:120]}"' for i, t in enumerate(e["claims"])))
        lines.append(" · ".join(bits))
    if p["more"]:
        lines.append(f"+{len(p['more'])} more: " + ", ".join(p["more"][:80]))
    lines += ["", "Related, outside the slice (not part of the review; touch only to move content in or out):"]
    if not p["related"]:
        lines.append("- none found")
    for r in p["related"]:
        lines.append(f"- [[{r['path'][:-3]}]] ({'; '.join(r['why'])})" + (f" · {r['summary']}" if r["summary"] else ""))
    text = "\n".join(lines)
    if len(text) > C.WIKI_REVIEW_PACK_MAX_CHARS:
        text = text[:C.WIKI_REVIEW_PACK_MAX_CHARS - 40].rsplit("\n", 1)[0] + "\n[pack cut; read pages directly]"
    return text


# ── writes ────────────────────────────────────────────────────────────────

def _check_page(owner, rel: str) -> None:
    from src.vault import knowledge as vault_knowledge
    vault_knowledge._refuse_internal(rel)
    vault_knowledge._guard(owner, rel)


def _locate(owner, ref: Any) -> str:
    from src.vault import knowledge as vault_knowledge
    hit = vault_knowledge.locate(owner, {"path": str(ref or "")}, required=False)
    if hit is None:
        hit = vault_knowledge.locate(owner, {"target": str(ref or "")}, required=False)
    if hit is None:
        raise VaultError(f"No page {ref!r}.")
    return hit[0]


def _lines_arg(value: Any, total: int) -> Tuple[int, int]:
    m = re.match(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$", str(value or ""))
    if not m:
        raise VaultError("lines: 'from-to' line numbers of the page body, e.g. '12-30'.")
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    if not 1 <= a <= b <= total:
        raise VaultError(f"lines: the body has lines 1-{total}.")
    return a - 1, b


def _cut(body: str, heading: str, lines: Any) -> Tuple[str, str, str]:
    """(remaining body, moved block, heading title or "")."""
    from src.vault import knowledge as vault_knowledge
    rows = body.split("\n")
    if str(heading or "").strip():
        want = str(heading).lstrip("#").strip()
        hits = [s for s in vault_knowledge._heading_spans(body) if s[3].casefold() == want.casefold()]
        if not hits:
            shown = ", ".join(s[3] for s in vault_knowledge._heading_spans(body)) or "none"
            raise VaultError(f"No heading '{want}' on the page (headings: {shown}).")
        if len(hits) > 1:
            raise VaultError(f"Heading '{want}' is on the page {len(hits)} times; give lines instead.")
        a, b, _lv, title = hits[0]
    else:
        a, b = _lines_arg(lines, len(rows))
        title = ""
    block = "\n".join(rows[a:b]).strip("\n")
    if not block.strip():
        raise VaultError("Nothing to move there.")
    rest = rows[:a] + rows[b:]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(rest)).strip("\n") + "\n"
    return text, block, title


def move_section(owner, args: Dict[str, Any]) -> Dict[str, Any]:
    """Move a heading section (or a line range) from one page to another; links to ``[[Source#Heading]]``
    follow it to ``[[Dest#Heading]]``. The caller wraps it in one undo run (``src/tools/impl/review.py``)."""
    from src.vault import editor as vault_editor, knowledge as vault_knowledge
    src = _locate(owner, args.get("path") or args.get("target"))
    dest = _locate(owner, args.get("to"))
    if src == dest:
        raise VaultError("move_section: `to` is the same page.")
    for rel in (src, dest):
        _check_page(owner, rel)
    root = vs.owner_root(owner)
    src_data = vs.confine(root, src).read_bytes()
    src_body = vs.split_frontmatter(src_data.decode("utf-8", errors="replace"))[1]
    rest, block, title = _cut(src_body, str(args.get("heading") or ""), args.get("lines"))
    dest_data = vs.confine(root, dest).read_bytes()
    dest_body = vs.split_frontmatter(dest_data.decode("utf-8", errors="replace"))[1]
    under = str(args.get("to_heading") or "").strip()
    new_dest = vault_knowledge.append_text(dest_body, block, under) if under else \
        vault_knowledge.append_text(dest_body, block)
    vault_editor.save_page(owner, dest, body=new_dest, base_hash=vs._hash(dest_data))
    vault_editor.save_page(owner, src, body=rest, base_hash=vs._hash(src_data))
    relinked = _relink_heading(owner, src, dest, title) if title else []
    changed = [dest, src] + [p for p in relinked if p not in (dest, src)]
    what = f"section '{title}'" if title else f"lines {args.get('lines')}"
    text = (f"Moved {what} from [[{Path(src).stem}]] to [[{Path(dest).stem}]]"
            + (f" under '{under}'" if under else "") + ".")
    if relinked:
        text += f" Links to it repointed in {len(relinked)} page(s): " + ", ".join(Path(p).stem for p in relinked[:10]) + "."
    return {"response": text, "exit_code": 0, "path": dest, "from": src, "pages": changed}


def _relink_heading(owner, src: str, dest: str, heading: str) -> List[str]:
    """``[[Src#heading]]`` links -> ``[[Dest#heading]]`` in every page (the moved section's own links too)."""
    from core.database import VaultLink
    from src.vault import ambiguity as vault_ambiguity, editor as vault_editor, maintenance as vault_maintenance
    pages, by_id = vault_ambiguity.load(owner)
    src_id = next((pid for pid, row in by_id.items() if row.path == src), None)
    if not src_id:
        return []
    want = heading.casefold()
    sess = vs._default_session()
    try:
        linkers = {s for s, h in vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.heading),
                                                  VaultLink.owner, owner or None)
                   .filter(VaultLink.target_id == src_id).all() if str(h or "").strip().casefold() == want}
    finally:
        sess.close()
    new = vault_maintenance.link_name(dest, pages)
    root = vs.owner_root(owner)
    done: List[str] = []
    for sid in sorted(linkers):
        row = by_id.get(sid)
        if row is None:
            continue
        rel = row.path

        def fn(_bang, inner, rel=rel):
            target, head, shown = vs.split_link(inner)
            if not target or head.casefold() != want or vs.resolve_target(target, pages, rel) != src_id:
                return None
            sep = "\\|" if "\\|" in inner else "|"
            return new + f"#{head}" + (sep + shown if shown else "")
        try:
            path = vs.confine(root, rel)
            data = path.read_bytes()
            body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))[1]
            new_body = vault_ambiguity._map_links(body, fn)
            if new_body == body:
                continue
            with vault_maintenance._keeping_level(owner, rel, True):
                vault_editor.save_page(owner, rel, body=new_body, base_hash=vs._hash(data))
            done.append(rel)
        except (OSError, VaultError) as exc:
            logger.info("move_section: link in %s not repointed: %s", rel, exc)
    return done


def mark(owner, args: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """A full review of one page done: reviewed today (+ body hash), rhythm (``every``), state
    (``state`` needs_more + ``note``; none = cleared), ``todo`` list (replaces; done items left out)."""
    from src.vault import editor as vault_editor
    rel = _locate(owner, args.get("path") or args.get("target"))
    _check_page(owner, rel)
    every = str(args.get("every") or "").strip().lower()
    if every and every not in C.VAULT_REVIEW_EVERY:
        raise VaultError(f"every: one of {', '.join(C.VAULT_REVIEW_EVERY)}.")
    state = str(args.get("state") or "").strip().lower()
    if state and state not in C.VAULT_REVIEW_STATES:
        raise VaultError(f"state: one of {', '.join(C.VAULT_REVIEW_STATES)} (or none).")
    root = vs.owner_root(owner)
    data = vs.confine(root, rel).read_bytes()
    fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
    fm = vs.parse_frontmatter(fm_text)
    props = vault_stale.review_props(fm, body, now, every or None)
    props.pop(vault_stale.HASH, None)
    remove: List[str] = []
    if state:
        props[vault_stale.STATE] = state
    else:
        remove.append(vault_stale.STATE)
    note = " ".join(str(args.get("note") or "").split())[:C.VAULT_REVIEW_NOTE_CHARS]
    if note and state == "needs_more":
        props[vault_stale.NOTE] = note
    else:
        remove.append(vault_stale.NOTE)
    seen = str(args.get("_source_hash") or "").strip()
    if seen:
        props[vault_stale.SOURCE_HASH] = seen
    if "todo" in args:
        items = vault_stale.todos({vault_stale.TODO: args.get("todo")})[:C.VAULT_REVIEW_TODO_MAX]
        if items:
            props[vault_stale.TODO] = items
        else:
            remove.append(vault_stale.TODO)
    remove = [k for k in remove if k in fm]
    page = vault_editor.save_page(owner, rel, body=body, base_hash=vs._hash(data), set_props=props,
                                  remove_props=remove)
    due = vault_stale.review_date({**fm, **props}, rel) or "never"
    text = (f"Marked [[{Path(rel).stem}]] reviewed {props[vault_stale.REVIEWED]}, every "
            f"{vault_stale.every_label(props.get(vault_stale.EVERY) or '')} (next {due})" + (f", {state}" if state else "") + ".")
    return {"response": text, "exit_code": 0, "path": page["path"], "page": {"id": page.get("id"), "path": page["path"]}}


def moc_of(owner, sl: Dict[str, Any]) -> Optional[str]:
    """The slice area's MOC: the MOC itself, else the nearest MOC of the folder."""
    rows = _rows(owner)
    if sl.get("kind") == "moc":
        r = _page_row(rows, sl.get("value"))
        return r.path if r is not None else None
    folder = str(sl.get("value") or "") if sl.get("kind") in ("folder", "due") else ""
    if not folder:
        return None
    mocs = {folder_of(r.path): r.path for r, fm in rows if str(fm.get("moc")).lower() == "true"}
    while folder:
        if folder in mocs:
            return mocs[folder]
        folder = folder_of(folder)
    return None


def close(owner, sl: Dict[str, Any], *, expects: Any = None, moc: Any = None,
          now: Optional[float] = None) -> Dict[str, Any]:
    """End of a review: the area's ``expects`` on its MOC; summary of the slice (reviewed, open todos,
    needs_more)."""
    from src.vault import editor as vault_editor
    from src.vault.meta import as_list
    items = [" ".join(str(x).split())[:C.BRIEF_ITEM_CHARS] for x in as_list(expects)
             if str(x or "").strip()][:C.WIKI_REVIEW_EXPECTS_MAX] if expects not in (None, "") else []
    target = _locate(owner, moc) if moc else moc_of(owner, sl)
    saved = ""
    paths = live_paths(owner, sl, now)
    if items and (target or paths):
        if not target:
            raise VaultError("No MOC for this slice: give moc (the area's map of contents page).")
        _check_page(owner, target)
        data = vs.confine(vs.owner_root(owner), target).read_bytes()
        body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))[1]
        vault_editor.save_page(owner, target, body=body, base_hash=vs._hash(data), set_props={"expects": items})
        saved = target
    q = queue(owner, paths=paths, now=now)
    done = q["total"] - q["counts"]["unreviewed"] - q["counts"]["due"]
    lines = [f"Slice {sl.get('name') or slice_name(sl)}: {done}/{q['total']} page(s) reviewed."]
    if items and not saved:
        lines.append("expects not saved: no page and no MOC is left in this slice.")
    if saved:
        lines.append(f"expects ({len(items)}) saved on [[{Path(saved).stem}]].")
    for kind, label in (("unreviewed", "Not reviewed"), ("due", "Still due"), ("needs_more", "Needs more"),
                        ("todo", "Open todos")):
        rows = q[kind]
        if rows:
            lines.append(f"{label}: " + "; ".join(
                f"[[{e['title']}]]" + (f" ({e['note']})" if kind == "needs_more" and e["note"] else "")
                + (": " + ", ".join(e["todo"]) if kind == "todo" else "") for e in rows[:30]))
    return {"response": "\n".join(lines), "exit_code": 0, "moc": saved, "reviewed": done, "total": q["total"],
            "counts": q["counts"]}


# ── unconfirmed claims: confirm / correct, ripple candidates ──────────────

def _save_body(owner, rel: str, edit) -> Dict[str, Any]:
    """``edit(body) -> (new body, info)``; saved as one page version."""
    from src.vault import editor as vault_editor
    _check_page(owner, rel)
    data = vs.confine(vs.owner_root(owner), rel).read_bytes()
    body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))[1]
    new, info = edit(body)
    if new != body:
        vault_editor.save_page(owner, rel, body=new, base_hash=vs._hash(data))
    return info


def confirm_claim(owner, args: Dict[str, Any]) -> Dict[str, Any]:
    """Unwrap one ``{?claim?}`` (``claim`` = its number or text; ``to`` = optional reworded claim)."""
    from src.vault import unconfirmed
    rel = _locate(owner, args.get("path") or args.get("target"))
    which = args.get("claim") if args.get("claim") not in (None, "") else args.get("n")
    try:
        mark = _save_body(owner, rel, lambda b: unconfirmed.confirm(b, which, args.get("to")))
    except unconfirmed.ClaimError as exc:
        raise VaultError(str(exc)) from exc
    left = unconfirmed.count(_body(owner, rel))
    return {"response": f'Confirmed on [[{Path(rel).stem}]]: "{mark["claim"][:160]}" ({left} unconfirmed left).',
            "exit_code": 0, "path": rel, "claim": mark["claim"], "left": left}


def correct_claim(owner, args: Dict[str, Any]) -> Dict[str, Any]:
    """Replace a ``{?claim?}`` (or one exact passage) by ``to``; then the ripple candidates."""
    from src.vault import unconfirmed
    rel = _locate(owner, args.get("path") or args.get("target"))
    which = args.get("claim") if args.get("claim") not in (None, "") else args.get("n")
    try:
        mark = _save_body(owner, rel, lambda b: unconfirmed.correct(b, which, args.get("to")))
    except unconfirmed.ClaimError as exc:
        raise VaultError(str(exc)) from exc
    cands = ripple_candidates(owner, rel, mark["claim"], str(args.get("to") or ""))
    return {"path": rel, "claim": mark["claim"], "to": str(args.get("to") or "").strip(), "candidates": cands}


def _snippets(body: str, words: List[str]) -> List[str]:
    from src.vault import unconfirmed
    out = []
    for ln in unconfirmed.strip(body).splitlines():
        low = ln.casefold()
        if ln.strip() and sum(1 for w in words if w in low) >= max(1, min(2, len(words))):
            out.append(" ".join(ln.split())[:300])
            if len(out) >= C.WIKI_REVIEW_RIPPLE_SNIPPETS:
                break
    return out


def _key_words(text: str) -> List[str]:
    """Distinct words of 4+ letters (casefolded), longest first: what a page repeating the claim shares."""
    seen = []
    for w in re.findall(r"[^\W_]{4,}", str(text or "").casefold()):
        if w not in seen:
            seen.append(w)
    return sorted(seen, key=len, reverse=True)[:8]


def ripple_candidates(owner, origin: str, wrong: str, right: str) -> List[Dict[str, Any]]:
    """Pages that may repeat or build on a corrected claim, anywhere in the wiki: search for the claim,
    pages linking to / from the corrected page, pages sharing its entities, pages written in the same chat.
    ``[{path, why, lines}]`` (lines = matching lines), best first."""
    rows = {r.path: (r, fm) for r, fm in _rows(owner)}
    origin_row = rows.get(origin)
    found: Dict[str, List[str]] = {}

    def add(path: str, why: str) -> None:
        if path and path != origin and path in rows:
            found.setdefault(path, [])
            if why not in found[path]:
                found[path].append(why)
    try:
        from src.vault import search as vault_search
        hits = vault_search.search_pages(owner or None, wrong, limit=C.WIKI_REVIEW_RIPPLE_CANDIDATES).get("hits") or []
    except Exception:
        hits = []
    for h in hits:
        add(h.get("path") or "", "mentions the claim")
    if origin_row is not None:
        oid = origin_row[0].id
        by_id = {r.id: p for p, (r, _fm) in rows.items()}
        for t in _links_from(owner, [oid]).get(oid, []):
            add(by_id.get(t, ""), "linked from the corrected page")
        for s in _links_to(owner, [oid]).get(oid, []):
            add(by_id.get(s, ""), "links to the corrected page")
        ents = set(_entities_of(origin_row[1]))
        chat = str(origin_row[1].get("session") or "")
        for p, (_r, fm) in rows.items():
            shared = sorted(ents & set(_entities_of(fm)))
            if shared:
                add(p, "shares entity " + ", ".join(shared[:3]))
            if chat and str(fm.get("session") or "") == chat:
                add(p, "written in the same chat")
    words = _key_words(wrong)
    out = []
    for p, whys in found.items():
        lines = _snippets(_body(owner, p), words) if words else []
        if "mentions the claim" not in whys and not lines:
            continue
        out.append({"path": p, "why": whys, "lines": lines})
    out.sort(key=lambda e: (-len(e["lines"]), -len(e["why"]), e["path"].casefold()))
    return out[:C.WIKI_REVIEW_RIPPLE_CANDIDATES]


def ripple_text(origin: str, wrong: str, right: str, cands: List[Dict[str, Any]]) -> str:
    head = (f'Corrected on [[{Path(origin).stem}]]: "{wrong[:200]}" -> "{right[:200]}".')
    if not cands:
        return head + " No other page seems to repeat or build on it."
    lines = [head, f"{len(cands)} page(s) may repeat or build on the old claim. Read each, judge whether the "
             "correction holds there (it may be specific to this page's project / topic and still true elsewhere), "
             "then manage_review ripple edits=[{path, before (exact passage), after, apply (false = true there), "
             "reason}] for the user to batch-confirm:"]
    for c in cands:
        lines.append(f"- [[{c['path'][:-3]}]] ({'; '.join(c['why'][:3])})"
                     + "".join(f"\n    > {ln}" for ln in c["lines"]))
    return "\n".join(lines)


def apply_ripple_row(owner, row: Dict[str, Any]) -> str:
    """One ticked row: ``before`` -> ``after`` when the passage is still there once. -> status."""
    try:
        rel = _locate(owner, row.get("path"))
    except VaultError:
        return "missing"

    def edit(body: str):
        if body.count(row["before"]) != 1:
            return body, "changed"
        return body.replace(row["before"], row["after"], 1), "applied"
    try:
        return _save_body(owner, rel, edit)
    except VaultError:
        return "refused"
