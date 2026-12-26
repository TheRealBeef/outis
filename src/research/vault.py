"""Research projects mirrored into wiki; tables are truth."""
from __future__ import annotations

import contextvars
import hashlib
import html
import json
import logging
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

BEGIN = "<!-- outis:research begin (generated; edits here are kept below on the next update) -->"
END = "<!-- outis:research end -->"
LEGACY_RESEARCH_MARKER = "odysseus:research"
_MARKER_NAME = r"(?:outis|" + re.escape(LEGACY_RESEARCH_MARKER.split(":")[0]) + r"):research"
_BEGIN_RE = re.compile(r"<!--\s*" + _MARKER_NAME + r" begin[^>]*-->")
_END_RE = re.compile(r"<!--\s*" + _MARKER_NAME + r" end\s*-->")
_MARKER_ANY = re.compile(r"<!--\s*" + _MARKER_NAME + r"[^>]*-->", re.I)

PARTS = ("index", "report", "findings", "sources")
_PART_FILE = {"report": "Report", "findings": "Findings", "sources": "Sources"}
_PART_TYPE = {"index": "research", "report": "research", "findings": "finding", "sources": "source"}
WATCH_PART = "watch"

_SUPPRESS: contextvars.ContextVar[bool] = contextvars.ContextVar("research_vault_suppress", default=False)
_pending: Dict[Tuple[str, str], None] = {}
_pending_lock = threading.Lock()
_timer: Optional[threading.Timer] = None
_sync_lock = threading.RLock()


# ── scheduling ────────────────────────────────────────────────────────────

@contextmanager
def suppressed():
    """No mirroring inside block; watch-run projects stay out of notebook."""
    token = _SUPPRESS.set(True)
    try:
        yield
    finally:
        _SUPPRESS.reset(token)


def mode() -> str:
    """``OUTIS_RESEARCH_VAULT``: ``1`` debounced (default), ``manual`` queue only, ``0`` off."""
    import os
    value = (os.environ.get("OUTIS_RESEARCH_VAULT") or "1").strip().lower()
    return value if value in ("0", "manual") else "1"


def mark_dirty(owner: Optional[str], project_id: Optional[str]) -> None:
    """Re-render after ``VAULT_RESEARCH_SYNC_DELAY``."""
    global _timer
    if not project_id or _SUPPRESS.get():
        return
    how = mode()
    if how == "0":
        return
    from src.constants import VAULT_RESEARCH_SYNC_DELAY
    with _pending_lock:
        _pending[(str(owner or ""), str(project_id))] = None
        if how == "manual":
            return
        if _timer is not None:
            _timer.cancel()
        _timer = threading.Timer(VAULT_RESEARCH_SYNC_DELAY, flush)
        _timer.daemon = True
        _timer.start()


_backfilled = False


def backfill_once() -> int:
    """Render every project once per process; unchanged pages not rewritten."""
    global _backfilled
    if _backfilled or mode() == "0":
        return 0
    _backfilled = True
    from core.database import ResearchProject
    from src.research import store as rs
    with rs.SessionLocal() as db:
        rows = [(p.owner or "", p.id) for p in db.query(ResearchProject.owner, ResearchProject.id).all()]
    done = 0
    for owner, pid in rows:
        try:
            if sync_project(owner, pid) is not None:
                done += 1
        except Exception as exc:
            logger.warning("Research notebook pages of %s failed: %s", pid, exc)
    return done


def flush() -> int:
    """Render pending projects now; returns count."""
    global _timer
    with _pending_lock:
        items = list(_pending)
        _pending.clear()
        if _timer is not None:
            _timer.cancel()
            _timer = None
    done = 0
    for owner, pid in items:
        try:
            if sync_project(owner, pid) is not None:
                done += 1
        except Exception as exc:
            logger.warning("Research notebook pages of %s failed: %s", pid, exc)
    return done


# ── text helpers ──────────────────────────────────────────────────────────

def _esc(text: Any) -> str:
    """Web text in page: no raw HTML, no wiki links, one line."""
    value = html.escape(str(text or ""), quote=False)
    value = value.replace("[[", "[​[").replace("]]", "]​]")
    return " ".join(value.split())


def _clean_report(markdown_text: str) -> str:
    """Model draft: keep markdown, drop marker look-alikes (region can't break)."""
    return _MARKER_ANY.sub("", str(markdown_text or "")).strip()


def _url_link(title: Any, url: Any) -> str:
    label = _esc(title or url or "untitled")
    url = str(url or "")
    if re.match(r"^https?://", url):
        return f"[{label}](<{url.replace('>', '%3E').replace(' ', '%20')}>)"
    return label


def _region_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:16]


def _now_local() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def _date(dt) -> str:
    if not dt:
        return ""
    return dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10]


def _vault_owner(owner: Optional[str]) -> Optional[str]:
    return owner or None


def _tag(text: Any) -> str:
    return re.sub(r"[^a-z0-9_/-]+", "-", str(text or "").lower()).strip("-")


# ── rendering (from the research tables) ──────────────────────────────────

def _load(owner: str, project_id: str) -> Optional[Dict[str, Any]]:
    """Everything pages need, one session; None when not owner's."""
    from core.database import ResearchDraft, ResearchFinding, ResearchSource
    from src.research import store as rs
    with rs.SessionLocal() as db:
        p = rs._project_row(db, owner, project_id)
        if p is None:
            return None
        spec = rs._spec(p)
        sources = (db.query(ResearchSource).filter(ResearchSource.project_id == p.id)
                   .order_by(ResearchSource.created_at.asc(), ResearchSource.id.asc()).all())
        findings = (db.query(ResearchFinding)
                    .filter(ResearchFinding.project_id == p.id, ResearchFinding.status == "active")
                    .order_by(ResearchFinding.created_at.asc(), ResearchFinding.id.asc()).all())
        draft = None
        if p.current_draft_id:
            draft = db.query(ResearchDraft).filter(ResearchDraft.id == p.current_draft_id,
                                                   ResearchDraft.project_id == p.id).first()
        if draft is None:
            draft = (db.query(ResearchDraft).filter(ResearchDraft.project_id == p.id,
                                                    ResearchDraft.status == "done")
                     .order_by(ResearchDraft.number.desc()).first())
        removed = {s.id for s in sources if s.agent_excluded and not s.user_override}
        numbers = {s.id: i + 1 for i, s in enumerate(sources)}
        return {
            "id": p.id, "title": p.title or "Untitled research", "question": p.question or "",
            "status": p.status, "phase": p.phase, "archived": bool(p.archived),
            "created": _date(p.created_at), "finished": _date(p.finished_at),
            "spec_text": spec.describe(), "category": getattr(spec, "category", None) or "",
            "sources": [{"id": s.id, "n": numbers[s.id], "kind": s.kind, "url": s.url, "title": s.title,
                         "class": (s.source_class or "unknown").replace("_", " "), "score": int(s.score or 0),
                         "included": bool(s.included), "removed": s.id in removed}
                        for s in sources],
            "findings": [{"id": f.id, "claim": f.claim, "quote": f.quote, "verified": bool(f.quote_verified),
                          "confidence": f.confidence, "topic": (f.topic or "General").strip() or "General",
                          "source_id": f.source_id}
                         for f in findings if f.source_id not in removed],
            "draft": ({"number": draft.number, "markdown": draft.markdown or "", "status": draft.status}
                      if draft is not None and (draft.markdown or "").strip() else None),
        }


def _folder_link(folder: str, name: str, label: str) -> str:
    return f"[[{folder}/{name}|{label}]]"


def _render_index(data: Dict[str, Any], folder: str, index_name: str,
                  filed: Optional[List[str]] = None) -> str:
    status = data["status"] + (f" ({data['phase']})" if data.get("phase") and data["status"] != "done" else "")
    if data["archived"]:
        status += ", archived"
    lines = [f"# {_esc(data['title'])}", "", f"**Question:** {_esc(data['question']) or '(none)'}", "",
             f"**Status:** {status}" + (f" · finished {data['finished']}" if data.get("finished") else ""),
             "", "## Pages", ""]
    if data["draft"]:
        lines.append(f"- {_folder_link(folder, 'Report', 'Report')} (draft {data['draft']['number']})")
    lines.append(f"- {_folder_link(folder, 'Findings', 'Findings')} ({len(data['findings'])})")
    included = sum(1 for s in data["sources"] if s["included"] and not s["removed"])
    lines.append(f"- {_folder_link(folder, 'Sources', 'Sources')} ({included} of {len(data['sources'])} included)")
    if filed:
        lines += ["", "## In the wiki", ""] + [f"- [[{p[:-3] if p.endswith('.md') else p}|{p.rsplit('/', 1)[-1][:-3]}]]"
                                              for p in filed]
    lines += ["", "## Specification", "", _esc(data["spec_text"]) or "(default)", "",
              "The research itself (rounds, revisions, drafts) is in the Research panel; "
              "these pages follow it."]
    return "\n".join(lines)


def _confidence_word(value) -> str:
    if value is None:
        return ""
    return "high" if value >= 0.75 else "medium" if value >= 0.45 else "low"


def _render_findings(data: Dict[str, Any], folder: str) -> str:
    sources = {s["id"]: s for s in data["sources"]}
    by_topic: Dict[str, List[dict]] = {}
    for f in data["findings"]:
        by_topic.setdefault(f["topic"], []).append(f)
    lines = [f"# Findings: {_esc(data['title'])}", "", f"{len(data['findings'])} findings.", ""]
    for topic in sorted(by_topic, key=str.lower):
        lines += [f"## {_esc(topic)}", ""]
        for f in by_topic[topic]:
            conf = _confidence_word(f["confidence"])
            lines.append(f"- **{_esc(f['claim'])}**" + (f" (confidence {conf})" if conf else ""))
            if f.get("quote"):
                lines.append(f"  > {_esc(f['quote'])} *({'verified' if f['verified'] else 'unverified'} quote)*")
            src = sources.get(f.get("source_id") or "")
            if src:
                lines.append(f"  Source: S{src['n']} {_url_link(src['title'], src['url'])} "
                             f"({_folder_link(folder, 'Sources', 'all sources')})")
        lines.append("")
    if not data["findings"]:
        lines.append("No findings yet.")
    return "\n".join(lines).rstrip()


def _render_sources(data: Dict[str, Any]) -> str:
    rows = [s for s in data["sources"] if not s["removed"]]
    lines = [f"# Sources: {_esc(data['title'])}", "",
             f"{len(data['sources'])} sources, {sum(1 for s in rows if s['included'])} included.", ""]
    if rows:
        lines += ["| # | Source | Class | Score | Status |", "| --- | --- | --- | --- | --- |"]
        for s in rows:
            where = _url_link(s["title"], s["url"]) if s["kind"] == "web" else f"{_esc(s['title'] or s['kind'])} ({s['kind']})"
            lines.append(f"| S{s['n']} | {where.replace('|', '%7C')} | {s['class']} | {s['score']} | "
                         f"{'included' if s['included'] else 'excluded'} |")
    else:
        lines.append("No sources yet.")
    gone = [s for s in data["sources"] if s["removed"]]
    if gone:
        lines += ["", "## Removed by revisions", ""] + [f"- S{s['n']} {_esc(s['title'] or s['url'] or s['kind'])}"
                                                        for s in gone]
    return "\n".join(lines)


def _render_report(data: Dict[str, Any]) -> Optional[str]:
    draft = data.get("draft")
    if not draft:
        return None
    return _clean_report(draft["markdown"])


def _props(data: Dict[str, Any], part: str) -> Dict[str, Any]:
    tags = ["research"] + ([_tag(data["category"])] if data.get("category") else [])
    title = data["title"]
    summary = {
        "index": f"Research: {data['question'] or title}",
        "report": f"Report of the research {title}",
        "findings": f"{len(data['findings'])} findings of the research {title}",
        "sources": f"Sources of the research {title}",
    }[part]
    props: Dict[str, Any] = {
        "type": _PART_TYPE[part], "summary": " ".join(summary.split())[:240], "tags": tags,
        "status": "archived" if data["archived"] else data["status"],
        "source": "research", "research_project": data["id"], "research_part": part,
        "trust": "untrusted", "created": data["created"] or _now_local().strftime("%Y-%m-%d"),
        "updated": _now_local().strftime("%Y-%m-%d"),
    }
    if part != "index":
        props["title"] = f"{_PART_FILE[part]}: {title}"
    if part == "sources":
        from src.constants import VAULT_RESEARCH_SOURCE_URLS_MAX
        urls = [s["url"] for s in data["sources"] if s.get("url") and not s["removed"]]
        props["source_urls"] = urls[:VAULT_RESEARCH_SOURCE_URLS_MAX]
        if urls:
            props["source_url"] = urls[0]
    return props


# ── page I/O ──────────────────────────────────────────────────────────────

def _project_pages(sess, owner: Optional[str], project_id: str) -> Dict[str, Any]:
    from core.database import VaultPage
    from src.vault import store as vs
    from src.constants import VAULT_RESEARCH_FOLDER
    out: Dict[str, Any] = {}
    rows = (vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner)
            .filter(VaultPage.path.like(f"{VAULT_RESEARCH_FOLDER}/%")).all())
    for row in rows:
        try:
            fm = loads_or(row.frontmatter, {})
        except ValueError:
            continue
        if str(fm.get("research_project") or "") == project_id:
            part = str(fm.get("research_part") or "")
            if part and part not in out:
                out[part] = row
    return out


def _split_region(body: str) -> Tuple[str, Optional[str], str]:
    b = _BEGIN_RE.search(body or "")
    if not b:
        return body or "", None, ""
    e = _END_RE.search(body, b.end())
    if not e:
        return body[:b.start()], body[b.end():], ""
    return body[:b.start()], body[b.end():e.start()], body[e.end():]


def _merge_body(old_body: Optional[str], old_hash: Optional[str], generated: str) -> str:
    region = f"{BEGIN}\n{generated.strip()}\n{END}\n"
    if old_body is None:
        return region
    before, old_region, after = _split_region(old_body)
    if old_region is None:
        keep = old_body.strip()
        return region + ("\n" + keep + "\n" if keep else "")
    if old_hash and _region_hash(old_region) != old_hash and old_region.strip() != generated.strip():
        stamp = _now_local().strftime("%Y-%m-%d %H:%M")
        after = (after.rstrip() + "\n\n" if after.strip() else "\n") + \
            f"## Your edits (kept {stamp})\n\n{old_region.strip()}\n"
    lead = before.strip()
    return (lead + "\n\n" if lead else "") + region + (after if after.startswith("\n") else ("\n" + after if after else ""))


def _write_part(sess, owner, root, folder: str, name: str, page, generated: str, props: Dict[str, Any]) -> bool:
    """Write one generated page; True when file changed."""
    import uuid
    from src.vault import editor as vault_editor
    from src.vault import store as vs
    path = vs.confine(root, page.path) if page is not None else vs.confine(root, f"{folder}/{name}.md")
    old_text = path.read_text(encoding="utf-8") if path.is_file() else None
    fm_text, body = vs.split_frontmatter(old_text) if old_text is not None else (None, None)
    fm = vs.parse_frontmatter(fm_text) if fm_text else {}
    page_id = (page.id if page is not None else None) or (str(fm.get("id")) if fm.get("id") else None) \
        or str(uuid.uuid4())
    new_body = _merge_body(body, str(fm.get("research_hash") or "") or None, generated)
    updates = dict(props, id=page_id, research_hash=_region_hash(generated))
    unchanged_keys = {"updated"}
    if old_text is not None:
        cur = {k: fm.get(k) for k in updates if k not in unchanged_keys}
        want = {k: v for k, v in updates.items() if k not in unchanged_keys}
        if cur == json.loads(json.dumps(want, default=str)) and (body or "").strip() == new_body.strip():
            return False
    text = vs.join_frontmatter(vs.edit_frontmatter(fm_text, updates), new_body)
    vault_editor._commit_file(sess, owner, root, path, text, page_id)
    return True


def _folder_for(pages: Dict[str, Any], title: str) -> str:
    from src.vault import store as vs
    from src.constants import VAULT_RESEARCH_FOLDER
    index = pages.get("index")
    if index is not None and "/" in index.path:
        return index.path.rsplit("/", 1)[0]
    return f"{VAULT_RESEARCH_FOLDER}/{vs.safe_filename(title)}"


def sync_project(owner: Optional[str], project_id: str) -> Optional[Dict[str, Any]]:
    """Render project pages now -> {folder, index_path, changed}; None when not owner's."""
    from src.vault import history as vault_history
    from src.vault import store as vs
    owner = str(owner or "")
    data = _load(owner, project_id)
    if data is None:
        return None
    vowner = _vault_owner(owner)
    with _sync_lock, vs._LOCK, vault_history.actor("system", job=f"research:{project_id}",
                                                    reason="research pages"):
        root = vs.owner_root(vowner, create=True)
        sess = vs._default_session()
        try:
            pages = _project_pages(sess, vowner, project_id)
            folder = _folder_for(pages, data["title"])
            index_name = (pages["index"].path.rsplit("/", 1)[-1][:-3] if pages.get("index") is not None
                          else vs.safe_filename(data["title"]))
            if pages.get("index") is None and vs.confine(root, f"{folder}/{index_name}.md").exists():
                folder = f"{folder} ({project_id[-6:]})"
            changed = []
            filed = _filed_paths(sess, vowner, owner, project_id)
            rendered = {"index": _render_index(data, folder, index_name, filed),
                        "findings": _render_findings(data, folder),
                        "sources": _render_sources(data),
                        "report": _render_report(data)}
            for part in PARTS:
                generated = rendered[part]
                if generated is None:
                    continue
                name = index_name if part == "index" else _PART_FILE[part]
                if _write_part(sess, vowner, root, folder, name, pages.get(part), generated, _props(data, part)):
                    changed.append(part)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return {"folder": folder, "index_path": f"{folder}/{index_name}.md", "changed": changed}


def remove_project(owner: Optional[str], project_id: str) -> int:
    """Project deleted: generated pages to vault trash; returns count."""
    from src.vault import history as vault_history
    from src.vault import store as vs
    vowner = _vault_owner(owner)
    n = 0
    with _sync_lock, vs._LOCK, vault_history.actor("system", job=f"research:{project_id}",
                                                    reason="research deleted"):
        sess = vs._default_session()
        try:
            pages = _project_pages(sess, vowner, project_id)
            for part, row in pages.items():
                if part in PARTS:
                    vs.delete_note_file(sess, row.id, vowner)
                    n += 1
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return n


def _filed_paths(sess, vowner: Optional[str], owner: str, project_id: str) -> List[str]:
    """Paths of "Add to wiki" pages by page id."""
    from core.database import VaultPage
    from src.vault import store as vs
    try:
        from src.automations import notebook_jobs
        ids = notebook_jobs.research_filed(owner, project_id)["page_ids"]
    except Exception:
        logger.debug("research filing state not read", exc_info=True)
        return []
    if not ids:
        return []
    rows = (vs._owner_filter(sess.query(VaultPage), VaultPage.owner, vowner)
            .filter(VaultPage.id.in_(ids)).all())
    by_id = {r.id: r.path for r in rows if r.path}
    return [by_id[i] for i in ids if i in by_id]


def page_path(owner: Optional[str], project_id: str, part: str = "index") -> Optional[str]:
    """Path of one project page (``index``, ``report``, ...); None when not mirrored."""
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        row = _project_pages(sess, _vault_owner(owner), project_id).get(part)
        return row.path if row is not None else None
    except Exception:
        return None
    finally:
        sess.close()


def index_path(owner: Optional[str], project_id: str) -> Optional[str]:
    """Index page path; None when not mirrored."""
    return page_path(owner, project_id, "index")


def log_watch(owner: Optional[str], project_id: str, fresh: Iterable[Dict[str, Any]], *,
              run_title: str = "", when: Optional[datetime] = None) -> Optional[str]:
    """Append watch run's new findings to ``Watch log``; returns path."""
    from src.vault import editor as vault_editor
    from src.vault import history as vault_history
    from src.vault import store as vs
    from src.vault.knowledge import append_text
    items = list(fresh or [])
    if not items or mode() == "0":
        return None
    owner = str(owner or "")
    data = _load(owner, project_id)
    if data is None:
        return None
    synced = sync_project(owner, project_id) or {}
    folder = synced.get("folder") or _folder_for({}, data["title"])
    vowner = _vault_owner(owner)
    stamp = (when or _now_local()).strftime("%Y-%m-%d %H:%M")
    lines = [f"## {stamp}: {len(items)} new finding{'s' if len(items) != 1 else ''}", ""]
    for item in items:
        claim = _esc(item.get("claim"))[:400]
        lines.append(f"- {claim}" + (f" ({_url_link(item.get('title') or 'source', item['url'])})"
                                     if item.get("url") else ""))
    if run_title:
        lines += ["", f"Run: research \"{_esc(run_title)}\" (Research panel)."]
    section = "\n".join(lines)
    with _sync_lock, vs._LOCK, vault_history.actor("system", job=f"research-watch:{project_id}",
                                                    reason="topic watch: new findings"):
        root = vs.owner_root(vowner, create=True)
        sess = vs._default_session()
        try:
            row = _project_pages(sess, vowner, project_id).get(WATCH_PART)
            path = vs.confine(root, row.path) if row is not None else vs.confine(root, f"{folder}/Watch log.md")
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                fm_text, body = vs.split_frontmatter(text)
                fm = vs.parse_frontmatter(fm_text)
                page_id = (row.id if row is not None else None) or str(fm.get("id") or "") or None
            else:
                fm_text, body, page_id = None, f"# Watch log: {_esc(data['title'])}\n", None
            import uuid
            page_id = page_id or str(uuid.uuid4())
            props = {"id": page_id, "type": "log", "tags": ["research", "watch"], "source": "research",
                     "research_project": project_id, "research_part": WATCH_PART, "trust": "untrusted",
                     "summary": f"New findings of the topic watch on {data['title']}"[:240],
                     "updated": _now_local().strftime("%Y-%m-%d")}
            text = vs.join_frontmatter(vs.edit_frontmatter(fm_text, props), append_text(body, section))
            vault_editor._commit_file(sess, vowner, root, path, text, page_id)
            sess.commit()
            return vs.rel_path(root, path)
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
