"""Harvest source adapters and registry."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field, replace
from datetime import timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

@dataclass
class Item:
    source: str
    id: str
    name: str
    owner: Optional[str] = None
    text: str = ""
    trust: str = ""
    ref: str = ""
    wikilink: str = ""
    updated: float = 0.0
    marker: str = ""
    hash: str = ""
    cut: bool = False
    archived: bool = False
    pinned: bool = False
    project: bool = False
    windows: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"

    @property
    def trusted(self) -> bool:
        from src.vault import trust as vault_trust
        return vault_trust.is_trusted(self.trust)


def content_hash(text: Any) -> str:
    from src.organise.cards import content_hash as h
    return h(text)


def _now():
    from core.database import utcnow_naive
    return utcnow_naive()


def _epoch(dt: Any) -> float:
    if not dt:
        return 0.0
    if isinstance(dt, (int, float)):
        return float(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


_DAY_LINE = re.compile(r"\[\d{4}-\d{2}-\d{2}\]$")  # alone on its line: never a message (those start U: / A:)


def windows(text: str, size: Optional[int] = None) -> List[str]:
    """Text cut into windows of <= ``size`` chars on line ends."""
    size = size or C.ORGANISE_HARVEST_WINDOW_CHARS
    text = str(text or "")
    if len(text) <= size:
        return [text] if text.strip() else []
    out: List[str] = []
    cur: List[str] = []
    n = 0
    for line in text.split("\n"):
        while len(line) > size:
            if cur:
                out.append("\n".join(cur))
                cur, n = [], 0
            out.append(line[:size])
            line = line[size:]
        if n + len(line) + 1 > size and cur:
            out.append("\n".join(cur))
            cur, n = [], 0
        cur.append(line)
        n += len(line) + 1
    if cur and "\n".join(cur).strip():
        out.append("\n".join(cur))
    return out


def _owner_key(owner) -> str:
    return str(owner or "")


def load_marks(owner, source: str) -> Dict[str, Tuple[Optional[str], Optional[str]]]:
    """{item id: (hash, marker)} last harvest read of ``source``."""
    from core.database import OrganiseHarvestMark, SessionLocal
    with SessionLocal() as db:
        rows = (db.query(OrganiseHarvestMark.item_id, OrganiseHarvestMark.hash, OrganiseHarvestMark.marker)
                .filter(OrganiseHarvestMark.owner == _owner_key(owner), OrganiseHarvestMark.source == source).all())
    return {iid: (h, m) for iid, h, m in rows}


def save_mark(owner, source: str, item_id: str, *, digest: Optional[str], marker: str,
              harvested_at=None, touch_only: bool = False) -> None:
    """Upsert one mark. ``touch_only``: marker moves, ``harvested_at`` stays."""
    from core.database import OrganiseHarvestMark, SessionLocal
    with SessionLocal() as db:
        row = (db.query(OrganiseHarvestMark)
               .filter(OrganiseHarvestMark.owner == _owner_key(owner), OrganiseHarvestMark.source == source,
                       OrganiseHarvestMark.item_id == item_id).first())
        if row is None:
            if touch_only:
                return
            row = OrganiseHarvestMark(owner=_owner_key(owner), source=source, item_id=item_id)
            db.add(row)
        row.marker = marker or None
        if not touch_only:
            row.hash = digest
            row.harvested_at = harvested_at or _now()
            row.attempts, row.failed_hash = 0, None
        db.commit()


def failed_try(owner, source: str, item_id: str, digest: Optional[str]) -> int:
    """Count failed try of content ``digest``; returns count."""
    from sqlalchemy.exc import IntegrityError
    from core.database import OrganiseHarvestMark, SessionLocal
    for _try in range(2):
        with SessionLocal() as db:
            row = (db.query(OrganiseHarvestMark)
                   .filter(OrganiseHarvestMark.owner == _owner_key(owner), OrganiseHarvestMark.source == source,
                           OrganiseHarvestMark.item_id == item_id).first())
            if row is None:
                row = OrganiseHarvestMark(owner=_owner_key(owner), source=source, item_id=item_id, attempts=0)
                db.add(row)
            row.attempts = (int(row.attempts or 0) if row.failed_hash == digest else 0) + 1
            row.failed_hash = digest
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                continue
            return int(row.attempts)
    return 1


def clear_tries(owner, source: str, item_id: str) -> None:
    """Item marked: drop its failed tries."""
    from core.database import OrganiseHarvestMark, SessionLocal
    with SessionLocal() as db:
        q = db.query(OrganiseHarvestMark).filter(
            OrganiseHarvestMark.owner == _owner_key(owner), OrganiseHarvestMark.source == source,
            OrganiseHarvestMark.item_id == item_id, OrganiseHarvestMark.attempts > 0)
        if source == "chats":
            q.delete(synchronize_session=False)
        else:
            q.update({OrganiseHarvestMark.attempts: 0, OrganiseHarvestMark.failed_hash: None},
                     synchronize_session=False)
        db.commit()


def forget_all(*, chats: bool = True) -> int:
    """Drop all owners' harvest state so content re-harvests."""
    from core.database import OrganiseHarvestMark, Session, SessionLocal
    with SessionLocal() as db:
        n = db.query(OrganiseHarvestMark).delete(synchronize_session=False)
        if chats:
            n += db.query(Session).filter(Session.harvest_hash.isnot(None)).update(
                {Session.harvest_hash: None, Session.updated_at: Session.updated_at}, synchronize_session=False)
        db.commit()
    return int(n or 0)


class HarvestSource:
    name = ""
    noun = ""
    archivable = False

    def list(self, owner, *, ids: Optional[Iterable[str]] = None) -> List[Item]:
        raise NotImplementedError

    def load(self, owner, item: Item) -> None:
        raise NotImplementedError

    def _read(self, owner, item: Item) -> bool:
        """Load, cap, hash. False = nothing to harvest."""
        try:
            self.load(owner, item)
        except Exception as exc:
            logger.debug("harvest %s %s not read: %s", self.name, item.id, exc)
            return False
        text = str(item.text or "")
        if not text.strip():
            return False
        item.hash = content_hash(text)
        if len(text) > C.ORGANISE_HARVEST_ITEM_CHARS:
            text = text[:C.ORGANISE_HARVEST_ITEM_CHARS].rsplit("\n", 1)[0] + "\n[... rest cut ...]"
            item.cut = True
        item.text = text
        item.windows = windows(text)
        return bool(item.windows)

    def candidates(self, owner, *, now=None, ids: Optional[Iterable[str]] = None,
                   limit: Optional[int] = None) -> List[Item]:
        """Quiet, changed items; longest quiet first."""
        now = now or _now()
        wanted = list(ids) if ids is not None else None
        cutoff = _epoch(now - timedelta(days=C.ORGANISE_HARVEST_IDLE_DAYS))
        items = [i for i in self.list(owner, ids=wanted)
                 if wanted is not None or not i.updated or i.updated <= cutoff]
        items.sort(key=lambda i: i.updated)
        marks = load_marks(owner, self.name)
        out: List[Item] = []
        for item in items:
            old_hash, old_marker = marks.get(item.id, (None, None))
            if old_hash and item.marker and old_marker == item.marker:
                continue
            if not self._read(owner, item):
                continue
            if old_hash and item.hash == old_hash:
                save_mark(owner, self.name, item.id, digest=None, marker=item.marker, touch_only=True)
                continue
            out.append(item)
            if limit and len(out) >= limit:
                break
        return out

    def current_hash(self, owner, item: Item) -> Optional[str]:
        """Current content hash; None = gone/unreadable."""
        fresh = replace(item, text="", windows=[], meta=dict(item.meta))
        return fresh.hash if self._read(owner, fresh) else None

    def mark(self, owner, item: Item, now=None) -> None:
        save_mark(owner, self.name, item.id, digest=item.hash, marker=item.marker, harvested_at=now)


def _chat_source(owner, sid: str, name: str):
    from src.organise import cards as oc
    src = oc.Source("chats", sid, name)
    oc._chat_load(owner, src)
    return src


def chat_load(owner, sid: str, name: str) -> Tuple[str, str, str]:
    """(transcript, trust level, hash) of one chat."""
    src = _chat_source(owner, sid, name)
    return src.text or "", src.trust, content_hash(src.text)


def dated_windows(text: str, days: List[str]) -> List[str]:
    """Windows of a transcript with a ``[YYYY-MM-DD]`` line where the day changes and on top of each window."""
    lines: List[str] = []
    day = ""
    for line, at in zip(text.split("\n"), days):
        if at and at != day:
            day = at
            lines.append(f"[{day}]")
        lines.append(line)
    out: List[str] = []
    day = ""
    for window in windows("\n".join(lines)):
        rows = window.split("\n")
        out.append(window if not day or _DAY_LINE.match(rows[0]) else f"{day}\n{window}")
        day = next((r for r in reversed(rows) if _DAY_LINE.match(r)), day)
    return out


def _special_chats(db, ids: List[str]) -> Tuple[set, set]:
    """(project chat ids, automation chat ids) among ``ids``."""
    from core.database import ProjectChat, Automation
    project = {r[0] for r in db.query(ProjectChat.session_id).filter(ProjectChat.session_id.in_(ids)).all()} \
        if ids else set()
    automation_chats = {r[0] for r in db.query(Automation.session_id).filter(Automation.session_id.isnot(None)).all()}
    return project, automation_chats


class ChatSource(HarvestSource):
    """Chats: state on ``sessions``; only source the harvest may archive."""
    name = "chats"
    noun = "chat transcript (U=user A=assistant)"
    archivable = True

    def candidates(self, owner, *, now=None, ids: Optional[Iterable[str]] = None,
                   limit: Optional[int] = None) -> List[Item]:
        """Eligible quiet, changed chats; longest quiet first."""
        from sqlalchemy import func
        from core.database import ChatMessage, Session, SessionLocal
        now = now or _now()
        cutoff = now - timedelta(days=C.ORGANISE_HARVEST_IDLE_DAYS)
        wanted = set(ids) if ids is not None else None
        with SessionLocal() as db:
            q = db.query(Session).filter(Session.trashed_at.is_(None))
            if owner:
                q = q.filter(Session.owner == owner)
            if wanted is not None:
                q = q.filter(Session.id.in_(list(wanted) or [""]))
            rows = [s for s in q.all() if (s.name or "").strip() != "Incognito"
                    and s.memory_extraction_enabled is not False]
            sids = [s.id for s in rows]
            last: Dict[str, Any] = {}
            from core.database import in_chunks
            for chunk in in_chunks(sids):
                for sid, ts in (db.query(ChatMessage.session_id, func.max(ChatMessage.timestamp))
                                .filter(ChatMessage.session_id.in_(chunk)).group_by(ChatMessage.session_id).all()):
                    last[sid] = ts
            project, automation_chats = _special_chats(db, sids)
            picked = []
            for s in rows:
                ts = last.get(s.id)
                if ts is None or s.id in automation_chats:
                    continue
                if wanted is None and ts > cutoff:
                    continue
                picked.append((ts, s))
            picked.sort(key=lambda p: p[0])
            meta = [(s.id, s.name or "Chat", bool(s.archived), bool(s.is_important), s.id in project,
                     s.harvest_hash, _epoch(ts)) for ts, s in picked]
        out: List[Item] = []
        for sid, name, archived, pinned, in_project, old_hash, upd in meta:
            src = _chat_source(owner, sid, name)
            text, trust, digest = src.text or "", src.trust, content_hash(src.text)
            if not text.strip() or digest == old_hash:
                continue
            out.append(Item("chats", sid, name, owner, text, trust, ref=f"chat:{sid}", updated=upd, hash=digest,
                            archived=archived, pinned=pinned, project=in_project, windows=dated_windows(text, src.days)))
            if limit and len(out) >= limit:
                break
        return out

    def current_hash(self, owner, item: Item) -> Optional[str]:
        return chat_load(owner, item.id, item.name)[2]

    def mark(self, owner, item: Item, now=None) -> None:
        """Set harvested_at + harvest_hash; ``updated_at`` untouched."""
        from core.database import Session, SessionLocal
        with SessionLocal() as db:
            q = db.query(Session).filter(Session.id == item.id)
            if owner:
                q = q.filter(Session.owner == owner)
            row = q.first()
            if row is not None:
                q.update({Session.harvested_at: now or _now(), Session.harvest_hash: item.hash,
                          Session.updated_at: row.updated_at}, synchronize_session=False)
                db.commit()


class DocumentSource(HarvestSource):
    """Library documents (not email-made). Read only."""
    name = "documents"
    noun = "Library document"

    def list(self, owner, *, ids=None) -> List[Item]:
        from src.organise import cards as oc
        wanted = set(ids) if ids is not None else None
        out = []
        for s in oc._doc_list(owner):
            if s.source == "email" or (wanted is not None and s.id not in wanted):
                continue
            out.append(Item("documents", s.id, s.title, owner, ref=f"doc:{s.id}", updated=s.updated,
                            marker=s.marker))
        return out

    def load(self, owner, item: Item) -> None:
        from src.organise import cards as oc
        src = oc.Source("documents", item.id, item.name)
        oc._doc_load(owner, src)
        item.text, item.trust = src.text or "", src.trust


def _page_link(path: str) -> str:
    return path[:-3] if path.lower().endswith(".md") else path


class NoteSource(HarvestSource):
    """Daily notes. Never written, moved or archived."""
    name = "notes"
    noun = "daily note"

    def list(self, owner, *, ids=None) -> List[Item]:
        from src.organise import cards as oc
        wanted = set(ids) if ids is not None else None
        out = []
        for s in oc._vault_list(owner).get("notes", []):
            if wanted is not None and s.id not in wanted and s.path not in wanted:
                continue
            out.append(Item("notes", s.id, s.title, owner, trust=s.trust, ref=f"note:{s.path}",
                            wikilink=_page_link(s.path), updated=s.updated, marker=s.marker,
                            meta={"path": s.path}))
        return out

    def load(self, owner, item: Item) -> None:
        from src.organise import cards as oc
        src = oc.Source("notes", item.id, item.name, path=item.meta.get("path") or "")
        oc._vault_load(owner, src)
        item.text = src.text or ""


def wiki_page_ref(path: str) -> str:
    return f"wiki:{path}"


class WikiSource(HarvestSource):
    """Wiki pages -> entities + links on the page (cards' wiki area: no internal / tool folder, entity, plan page).

    Nightly (no ids): trusted pages only. Named: any trust.
    """
    name = "wiki"
    noun = "wiki page"

    def pages(self, owner) -> List[Item]:
        from src.organise import cards as oc
        return [Item("wiki", s.id, s.title, owner, trust=s.trust, ref=wiki_page_ref(s.path),
                     wikilink=_page_link(s.path), updated=s.updated, marker=s.marker, meta={"path": s.path})
                for s in oc._vault_list(owner).get("wiki", [])]

    def list(self, owner, *, ids=None) -> List[Item]:
        items = self.pages(owner)
        if ids is None:
            return [i for i in items if i.trusted]
        wanted = set(ids)
        return [i for i in items if i.id in wanted or i.meta["path"] in wanted]

    def load(self, owner, item: Item) -> None:
        from src.organise import cards as oc
        src = oc.Source("wiki", item.id, item.name, path=item.meta.get("path") or "")
        oc._vault_load(owner, src)
        item.text = src.text or ""

    def candidates(self, owner, *, now=None, ids: Optional[Iterable[str]] = None,
                   limit: Optional[int] = None) -> List[Item]:
        if ids is None:
            return super().candidates(owner, now=now, limit=limit)
        ids = list(ids)
        return super().candidates(owner, now=now, ids=ids,
                                  limit=limit or min(max(1, len(ids)), C.ORGANISE_HARVEST_WIKI_PAGES_MAX))


_CITE = re.compile(r"\[(S\d+(?:\s*,\s*S\d+)*)\](?!\()")


def inline_citations(text: str, urls: Dict[int, str]) -> str:
    """``[S3]`` -> ``[S3](url)`` so each window carries citations."""
    def one(tag: str) -> str:
        url = urls.get(int(tag[1:]))
        return f"[{tag}](<{url}>)" if url else f"[{tag}]"

    def sub(m: re.Match) -> str:
        return ", ".join(one(t.strip()) for t in m.group(1).split(","))
    return _CITE.sub(sub, text or "")


def _mirror_reports(owner) -> Dict[str, Tuple[str, str]]:
    """{project id: (Report.md path, page hash)} of Research/ mirror."""
    import json
    from core.database import VaultPage
    from src.vault import store as vs
    out: Dict[str, Tuple[str, str]] = {}
    if not vs.enabled():
        return out
    sess = vs._default_session()
    try:
        rows = (vs._owner_filter(sess.query(VaultPage.path, VaultPage.hash, VaultPage.frontmatter),
                                 VaultPage.owner, owner or None)
                .filter(VaultPage.path.like(f"{C.VAULT_RESEARCH_FOLDER}/%")).all())
    finally:
        sess.close()
    for path, digest, fm_raw in rows:
        try:
            fm = loads_or(fm_raw, {})
        except ValueError:
            continue
        pid = str(fm.get("research_project") or "") if isinstance(fm, dict) else ""
        if pid and str(fm.get("research_part") or "") == "report" and pid not in out:
            out[pid] = (path, digest or "")
    return out


class ResearchSource(HarvestSource):
    """Finished research reports. Always untrusted."""
    name = "research"
    noun = "research report (citations [S#](url): keep them in what you write)"

    def list(self, owner, *, ids=None) -> List[Item]:
        from core.database import ResearchProject, SessionLocal
        from src.research import vault as research_vault
        wanted = set(ids) if ids is not None else None
        mirror = _mirror_reports(owner)
        with SessionLocal() as db:
            rows = (db.query(ResearchProject.id, ResearchProject.title, ResearchProject.current_draft_id,
                             ResearchProject.updated_at, ResearchProject.finished_at)
                    .filter(ResearchProject.owner == (owner or ""), ResearchProject.status == "done").all())
        out = []
        for pid, title, draft, upd, fin in rows:
            if wanted is not None and pid not in wanted:
                continue
            path, digest = mirror.get(pid, ("", ""))
            index = research_vault.index_path(owner, pid) if path else None
            out.append(Item("research", pid, title or "Untitled research", owner, ref=f"research:{pid}",
                            wikilink=_page_link(index or ""), updated=max(_epoch(upd), _epoch(fin)),
                            marker=f"{draft}:{_epoch(upd)}:{digest}", meta={"report": path}))
        return out

    def load(self, owner, item: Item) -> None:
        from src.research import vault as research_vault
        from src.vault import trust as vault_trust
        from src.vault import store as vs
        data = research_vault._load(owner or "", item.id)
        if data is None:
            raise LookupError("research gone")
        text = ""
        path = item.meta.get("report") or ""
        if path and vs.enabled():
            try:
                raw = vs.confine(vs.owner_root(owner or None), path).read_bytes().decode("utf-8", errors="replace")
                _fm, body = vs.split_frontmatter(raw)
                text = research_vault._MARKER_ANY.sub("", body or "").strip()
            except OSError:
                text = ""
        if not text and data.get("draft"):
            text = research_vault._clean_report(data["draft"]["markdown"])
        urls = {s["n"]: str(s["url"]) for s in data.get("sources") or []
                if s.get("kind") == "web" and re.match(r"^https?://", str(s.get("url") or ""))
                and not s.get("removed")}
        item.text = inline_citations(text, urls)
        item.trust = vault_trust.AGENT_TAINTED


_SOURCES: Dict[str, HarvestSource] = {}


def register(source: HarvestSource) -> HarvestSource:
    _SOURCES[source.name] = source
    return source


for _s in (ChatSource(), DocumentSource(), NoteSource(), ResearchSource(), WikiSource()):
    register(_s)


def sources(names: Optional[Iterable[str]] = None) -> List[HarvestSource]:
    """Registered sources in ORGANISE_HARVEST_SOURCES order; None = all."""
    order = list(C.ORGANISE_HARVEST_SOURCES) + [n for n in _SOURCES if n not in C.ORGANISE_HARVEST_SOURCES]
    wanted = set(order if names is None else names)
    return [_SOURCES[n] for n in order if n in wanted and n in _SOURCES]


def get(name: str) -> Optional[HarvestSource]:
    return _SOURCES.get(name)


def privilege(name: str) -> str:
    """Privilege reading ``name`` needs ("" = none)."""
    return C.ORGANISE_HARVEST_SOURCE_PRIVILEGE.get(name, "")


def privilege_label(name: str) -> str:
    """Privilege label for Skipped line."""
    key = privilege(name)
    return C.PRIVILEGE_LABELS.get(key, key)


def permitted(owner, name: str) -> bool:
    """Owner may have ``name`` read by background work."""
    key = privilege(name)
    if not key:
        return True
    from src.automations.action_policy import owner_privilege
    return owner_privilege(owner, key)
