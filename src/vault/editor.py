"""Notes editor backend; saves never clobber disk changes."""
from __future__ import annotations

import os
import re
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from src.vault import store as vs
from src.vault.store import VaultConflict, VaultError
from src.constants import TREE_DELTA_MAX_ITEMS, TREE_SNAPSHOTS_KEPT
from src.constants import VAULT_CANVAS_EXT as C_CANVAS_EXT
from core.jsonutil import loads_or
from core.text_clip import clip

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_PROTECTED_KEYS = ("id",)
_SNIPPET_CHARS = 160


_SNIP_LINK = re.compile(r"!?\[\[([^\]|#]*)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
_SNIP_CLAIM = re.compile(r"\{\?(.*?)\?\}")


def _plain_snippet(line: str) -> str:
    """Backlink line as text: [[a|b]] -> b, {?claim?} -> claim, list/heading marks dropped."""
    s = _SNIP_LINK.sub(lambda m: (m.group(2) or m.group(1) or "").strip(), line)
    s = _SNIP_CLAIM.sub(lambda m: m.group(1), s)
    return re.sub(r"^\s*(?:[-*+]\s+(?:\[[ xX]\]\s+)?|#{1,6}\s+|>\s*)", "", s).strip()

def _pages(sess, owner):
    from core.database import VaultPage
    return vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()


def _page_at(sess, owner, rel: str):
    from core.database import VaultPage
    return vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).filter(VaultPage.path == rel).first()


def _session():
    return vs._default_session()


def _resolver(sess, owner):
    if vs.generation_tracked():
        from src.vault import ambiguity as vault_ambiguity
        return vault_ambiguity.load(owner)
    rows = _pages(sess, owner)
    pages = vs.PageIndex((p.id, p.path, loads_or(p.aliases, [])) for p in rows)
    by_id = {p.id: p for p in rows}
    return pages, by_id


def _resolve_link(owner, target: str, pages, by_id, source: str = "") -> Dict[str, Any]:
    """Link target kind / path / id in page ``source``."""
    t = str(target or "").strip()
    if t.lower().startswith("doc:"):
        doc = _find_doc(owner, t[4:].strip())
        return {"kind": "doc", "id": doc["id"]} if doc else {"kind": "unresolved"}
    from src.vault import extras as vault_extras
    if vault_extras.is_file_link(t):
        return vault_extras.file_link(owner, t)  # A file, never "no page yet"
    pid = vs.resolve_target(t, pages, source)
    if pid and pid in by_id:
        out = {"kind": "page", "id": pid, "path": by_id[pid].path}
        from src.vault import ambiguity as vault_ambiguity
        matches = vault_ambiguity.matches_for(t, pages, by_id, source)
        if matches:
            out["matches"] = matches
        return out
    ent = _find_entity(owner, t)
    if ent:
        return {"kind": "entity", "id": ent["id"]}
    return {"kind": "unresolved"}


def _find_entity(owner, name: str) -> Optional[dict]:
    try:
        from src.entities import store as entity_store
        hits = entity_store.find_by_name(owner or "", name)
        return hits[0] if hits else None
    except Exception:
        return None


def _find_doc(owner, title: str) -> Optional[dict]:
    from core.database import Document, like_escape
    if not title:
        return None
    db = _session()
    try:
        q = db.query(Document).filter(Document.archived.isnot(True))
        if owner is not None:
            q = q.filter(Document.owner == owner)
        row = q.filter(Document.title.ilike(like_escape(title), escape="\\")).order_by(Document.updated_at.desc()).first()
        return {"id": row.id, "title": row.title} if row else None
    finally:
        db.close()


# ── read ──────────────────────────────────────────────────────────────────

def page_view(owner, rel: Optional[str] = None, page_id: Optional[str] = None) -> dict:
    """Page with frontmatter, body, hash, note type, resolved links."""
    sess = _session()
    try:
        if not rel and page_id:
            from core.database import VaultPage
            row = sess.get(VaultPage, page_id)
            if row is None or row.owner != owner:
                raise VaultError("Page not found")
            rel = row.path
        page = vs.read_page(owner, rel or "", sess=sess)
        page["live_tag"] = vs.live_tag(page.get("id"), page["path"], page.get("hash") or "") if page.get("id") else ""
        page["user_hash"] = vs.user_hash(page.get("frontmatter") or {}, page.get("body") or "", page["path"])
        pages, by_id = _resolver(sess, owner)
        for link in page["links"]:
            link.update(_resolve_link(owner, link["target"], pages, by_id, page["path"]))
        from src.vault import doc_links
        page["doc_links"] = doc_links.describe(owner, page.get("body") or "")
        from src.vault import ambiguity as vault_ambiguity
        page["also_named"] = vault_ambiguity.collisions(owner, Path(page["path"]).stem, page["path"],
                                                        pages=pages, by_id=by_id)
        low = page["path"].casefold()
        page["case_twins"] = sorted(p for _i, p, _a in pages if p.casefold() == low and p != page["path"])
        page["linked_by_name"] = vault_ambiguity.linked_by_name(owner, page.get("id") or "", page["path"],
                                                                pages, by_id) if page.get("id") else []
        fm = page["frontmatter"]
        tags = vs._as_list(fm.get("tags"))
        for t in vs.inline_tags(page["body"]):
            if t not in tags:
                tags.append(t)
        page["tags"] = tags
        page["type"] = str(fm.get("type") or "note")
        from src.entities import vault_entities
        page["mirror"] = None
        page["entity"] = {"id": str(fm.get("id") or page.get("id") or "")} if vault_entities.is_entity_page(fm) else None
        from src.plans import pages as plan_pages
        page["plan"] = ({"id": str(fm.get("plan")), "chat": str(fm.get("chat") or "") or None}
                        if plan_pages.is_plan_page(fm) else None)
        page["folder"] = str(Path(page["path"]).parent.as_posix()) if "/" in page["path"] else ""
        from src.vault.manual import installer as manual_installer
        page["manual"] = manual_installer.info(owner, page["path"], fm)
        from src.vault import skill_pages
        page["builtin_skill"] = skill_pages.is_builtin_page(owner, page["path"])
        from src.vault import stale as vault_stale
        page["stale"] = vault_stale.stale_since(fm, page["path"])
        if page["stale"]:
            from src.vault import trust as vault_trust
            page["stale_outside"] = vault_stale.outside_sourced(vault_trust.level_of_path(owner, page["path"]))
        from src.vault import review as vault_review
        page["review"] = {**vault_review.page_state(fm, page["path"]), "tracked": vault_stale.tracked(page["path"], fm)}
        from src.trust import review as trust_review
        pid = str(page.get("id") or fm.get("id") or "")
        page["checked"] = trust_review.checked_from_history(owner, {pid: page.get("hash")}).get(pid, "") if pid else ""
        from src.vault import trust as _vault_trust
        page["untrusted"] = not _vault_trust.is_trusted(_vault_trust.level_of_path(owner, page["path"]))
        from src.vault import moc as vault_moc
        page["moc"] = vault_moc.is_moc(fm)
        page["moc_lines"] = (vault_moc.link_outlines(sess, owner, page["body"], page["path"])
                             if page["moc"] else {})
        return page
    finally:
        sess.close()


def resolve_many(owner, targets: Iterable[str]) -> Dict[str, Optional[dict]]:
    """Resolve chat [[links]] -> ``{target: {id, path} | None}``."""
    sess = _session()
    try:
        pages, by_id = _resolver(sess, owner)
    finally:
        sess.close()
    from src.vault import ambiguity as vault_ambiguity
    out: Dict[str, Optional[dict]] = {}
    for raw in targets:
        name = vs.split_link(raw)[0]
        pid = vs.resolve_target(name, pages) if name else None
        if not (pid and pid in by_id):
            out[raw] = None
            continue
        item = vault_ambiguity.describe([(pid, by_id[pid].path)], by_id)[0]
        matches = vault_ambiguity.matches_for(name, pages, by_id)
        if matches:
            item["matches"] = matches
        out[raw] = item
    return out


_TREE_CACHE: Dict[Any, tuple] = {}


def tree_view(owner) -> List[dict]:
    """Vault tree with page metadata. Cached per owner until the vault generation moves (``store.bump``) or
    VAULT_TREE_CACHE_SECONDS pass."""
    return [dict(i) for i in _tree_cached(owner)[1]]


_TREE_VERSION = [0]
_TREE_SNAPS: Dict[Any, "OrderedDict[int, List[dict]]"] = {}


def _tree_cached(owner):
    """(version, items) shared, never mutate. A new version per rebuild."""
    import time
    from src.constants import VAULT_TREE_CACHE_SECONDS
    gen = vs.generation()
    hit = _TREE_CACHE.get(owner)
    now = time.monotonic()
    root = vs.owner_root(owner)
    if (hit is not None and hit[0] == gen and now - hit[1] < VAULT_TREE_CACHE_SECONDS and vs.generation_tracked()
            and vs.dir_stamps(root, hit[3]) == hit[4]):
        return hit[5], hit[2]
    items = _tree_view(owner)
    folders = [i["path"] for i in items if i.get("type") == "folder"]
    stamps = vs.dir_stamps(root, folders)
    _TREE_VERSION[0] += 1
    version = _TREE_VERSION[0]
    if vs.generation() == gen:
        _TREE_CACHE[owner] = (gen, now, items, folders, stamps, version)
    snaps = _TREE_SNAPS.setdefault(owner, OrderedDict())
    snaps[version] = items
    while len(snaps) > TREE_SNAPSHOTS_KEPT:
        snaps.popitem(last=False)
    return version, items


def tree_delta(owner, since: int) -> Dict[str, Any]:
    """The tree as changes since version ``since`` (a move re-sent the whole tree, ~3.5 MB at 10k pages):
    ``{version, changed: [item + _after], removed: [path]}``; ``{version, items}`` when ``since`` is unknown
    or the change is big. ``_after`` = path of the item before it now (None = first)."""
    version, items = _tree_cached(owner)
    old = _TREE_SNAPS.get(owner, {}).get(int(since or 0))
    if old is None:
        return {"version": version, "items": [dict(i) for i in items]}
    if old is items:
        return {"version": version, "changed": [], "removed": []}
    before = {i["path"]: i for i in old}
    now_paths = set()
    changed = []
    prev = None
    for item in items:
        path = item["path"]
        now_paths.add(path)
        was = before.get(path)
        if was is None:
            changed.append({**item, "_after": prev})
        elif was != item:
            changed.append(dict(item))
        prev = path
        if len(changed) > TREE_DELTA_MAX_ITEMS:
            return {"version": version, "items": [dict(i) for i in items]}
    removed = [p for p in before if p not in now_paths]
    if len(changed) + len(removed) > TREE_DELTA_MAX_ITEMS:
        return {"version": version, "items": [dict(i) for i in items]}
    return {"version": version, "changed": changed, "removed": removed}


_TREE_META: Dict[Any, tuple] = {}


def _tree_view(owner) -> List[dict]:
    from sqlalchemy import select
    from core.database import VaultPage
    from src.vault.manual import installer as manual_installer
    from src.vault import skill_pages
    from src.vault import moc as vault_moc
    from src.vault import stale as vault_stale
    from src.vault import trust as vault_trust
    items = vs.tree(owner)
    sess = _session()
    try:
        t = VaultPage.__table__
        rows = sess.execute(select(t).where(t.c.owner.is_(None) if owner is None else t.c.owner == owner)).all()
        meta = {p.path: p for p in rows}
        levels = vault_trust.page_levels(sess, owner, rows)  # Untrusted mark in tree
        from core.timefmt import user_today
        today = user_today().isoformat()
        from src.vault import attachments as vault_attachments
        for item in items:
            if item["type"] == "folder" and vault_attachments.is_area(item["path"]):
                item["attachments"] = True
            p = meta.get(item["path"]) if item["type"] == "page" else None
            if p is None:
                continue
            level = levels.get(p.id, vault_trust.UNKNOWN)
            sig = (p.path, p.hash, level, today)
            hit = _TREE_META.get((owner, p.id))
            if hit is None or hit[0] != sig:
                fm = loads_or(p.frontmatter, {})
                fields = {"id": p.id, "note_type": str(fm.get("type") or "note"),
                          "tags": loads_or(p.tags, []),
                          "stale": vault_stale.row_stale(p, fm),
                          # Maps of contents listed first, untrusted marked
                          "moc": vault_moc.is_moc(fm),
                          "untrusted": not vault_trust.is_trusted(level),
                          "created": str(fm.get("created") or "")[:32]}
                from src.vault import page_types
                if page_types.is_folder_note(item["path"], fm):
                    fields["folder_note"] = True
                if ((manual_installer.in_manual(item["path"]) and manual_installer.is_manual_page(item["path"], fm, owner=owner))
                        or skill_pages.is_builtin_page(owner, item["path"])):
                    fields["read_only"] = True
                hit = (sig, fields)
                _TREE_META[(owner, p.id)] = hit
            item.update(hit[1])
            item["tags"] = list(hit[1]["tags"])
            item["mtime"] = int((p.mtime_ns or 0) // 1_000_000)
        if len(_TREE_META) > 4 * max(1, len(rows)) + 1000:
            _TREE_META.clear()
    finally:
        sess.close()
    return items


def names(owner) -> dict:
    """Every ``[[`` link target, for completion and pills."""
    from src.vault import ambiguity as vault_ambiguity
    sess = _session()
    try:
        pages = [{"id": p.id, "path": p.path, "title": Path(p.path).stem,
                  "aliases": loads_or(p.aliases, []),
                  "kind": vault_ambiguity.kind_of(p.path, vault_ambiguity._type_of(p))} for p in _pages(sess, owner)]
    finally:
        sess.close()
    entities = []
    try:
        from src.entities import store as entity_store
        for e in entity_store.list_entities(owner or "")[:2000]:
            entities.append({"id": e["id"], "name": e["name"], "aliases": e.get("aliases") or []})
    except Exception:
        pass
    docs = []
    try:
        from core.database import Document
        db = _session()
        try:
            q = db.query(Document.id, Document.title).filter(Document.archived.isnot(True))
            if owner is not None:
                q = q.filter(Document.owner == owner)
            docs = [{"id": i, "title": t or "Untitled"} for i, t in q.order_by(Document.updated_at.desc()).limit(500)]
        finally:
            db.close()
    except Exception:
        pass
    pages.sort(key=lambda p: p["path"].lower())
    return {"pages": pages, "entities": entities, "docs": docs}


def headings(owner, target: str, source: str = "") -> List[str]:
    sess = _session()
    try:
        pages, by_id = _resolver(sess, owner)
        pid = vs.resolve_target(target, pages, source)
        if not pid:
            return []
        try:
            text = vs.confine(vs.owner_root(owner), by_id[pid].path).read_text(encoding="utf-8")
        except (OSError, VaultError):
            return []
    finally:
        sess.close()
    out = []
    for line in vs._without_code(vs.split_frontmatter(text)[1]):
        m = _HEADING.match(line)
        if m and m.group(2) not in out:
            out.append(m.group(2))
    return out


def blocks(owner, target: str, source: str = "") -> List[dict]:
    """``[[target#^`` completion: [{id, text}] blocks carrying a ``^id``."""
    from src.vault import extras as vault_extras
    sess = _session()
    try:
        pages, by_id = _resolver(sess, owner)
        pid = vs.resolve_target(target, pages, source)
        if not pid:
            return []
        try:
            text = vs.confine(vs.owner_root(owner), by_id[pid].path).read_text(encoding="utf-8")
        except (OSError, VaultError):
            return []
    finally:
        sess.close()
    return [{"id": b["id"], "text": clip(_plain_snippet(b["text"].split("\n")[0]), _SNIPPET_CHARS)}
            for b in vault_extras.block_ids(vs.split_frontmatter(text)[1])]


def tags(owner) -> List[dict]:
    """[{tag, count, own}]:  nested tags ``a/b`` also list their parents (``a``); ``count`` = pages with the tag or
    one under it, ``own`` = pages with exactly it."""
    sess = _session()
    try:
        own: Dict[str, int] = {}
        total: Dict[str, int] = {}
        for p in _pages(sess, owner):
            if vs.is_plan_row(p):
                continue
            ptags = loads_or(p.tags, [])
            under = set()
            for t in ptags:
                own[t] = own.get(t, 0) + 1
                parts = str(t).split("/")
                under.update("/".join(parts[:i]) for i in range(1, len(parts) + 1) if all(parts[:i]))
            for t in under:
                total[t] = total.get(t, 0) + 1
    finally:
        sess.close()
    return [{"tag": t, "count": c, "own": own.get(t, 0)}
            for t, c in sorted(total.items(), key=lambda kv: (-kv[1], kv[0].lower()))]


# Wiki search box operators (typed by the user, never guessed): ``tag:x`` ``-tag:x`` ``path:x`` / ``folder:x``
# ``type:x`` ``"exact phrase"`` ``-word``; the rest is free text.
_QUERY_TOKEN = re.compile(r'(-?)(?:([A-Za-z]+):)?(?:"([^"]*)"?|(\S+))')


def parse_query(q: str) -> Dict[str, Any]:
    """``{text, tags, not_tags, folder, types, phrases, exclude, ops}``; ``ops`` = any operator used."""
    from src.constants import VAULT_SEARCH_OPERATORS
    out: Dict[str, Any] = {"text": [], "tags": [], "not_tags": [], "folder": "", "types": [], "phrases": [],
                           "exclude": []}
    for m in _QUERY_TOKEN.finditer(str(q or "")):
        neg, op, quoted, word = m.groups()
        value = quoted if quoted is not None else (word or "")
        op_l = (op or "").lower()
        if op and op_l not in VAULT_SEARCH_OPERATORS:
            value, op_l = f"{op}:{value}", ""
        value = value.strip()
        if not value:
            continue
        if op_l == "tag":
            (out["not_tags"] if neg else out["tags"]).append(value.lstrip("#"))
        elif op_l in ("path", "folder") and not neg:
            out["folder"] = value.strip("/")
        elif op_l == "type" and not neg:
            out["types"].append(value.lower())
        elif neg and not op_l:
            out["exclude"].append(value.lower())
        elif quoted is not None and not op_l:
            out["phrases"].append(value)
        else:
            out["text"].append(f"{op}:{value}" if op_l else (f"-{value}" if neg else value))
    out["ops"] = bool(out["tags"] or out["not_tags"] or out["folder"] or out["types"] or out["phrases"]
                      or out["exclude"])
    return out


def _search_ops(owner, parsed: Dict[str, Any], tag: str, limit: int) -> List[dict]:
    """Operator search through ``search_pages`` filters; phrases / ``-word`` checked on the text."""
    from src.vault import search as vault_search
    root = vs.owner_root(owner)
    folder = parsed["folder"]
    if folder:
        try:
            folder = vs.fold_folder(root, folder)
        except Exception:
            pass
    text = " ".join(parsed["text"] + parsed["phrases"])
    tags = parsed["tags"] + ([tag] if tag else [])
    try:
        hits = vault_search.search_pages(owner, text, tags=tags, folder=folder, types=parsed["types"],
                                         limit=None)["hits"]
    except Exception:
        hits = []
    reader = vs.ConfinedReader(root)
    cap = max(1, min(int(limit or 50), 500))
    phrases = [p.lower() for p in parsed["phrases"]]
    out = []
    for h in hits:
        ptags = [str(t) for t in h.get("tags") or []]
        if any(t == nt or t.startswith(nt + "/") for nt in parsed["not_tags"] for t in ptags):
            continue
        snippet = h.get("snippet") or ""
        if phrases or parsed["exclude"]:
            try:
                body = vs.split_frontmatter(reader.read(h["path"]))[1]
            except (OSError, VaultError):
                body = ""
            hay = (h["title"] + "\n" + body).lower()
            if not all(p in hay for p in phrases) or any(x in hay for x in parsed["exclude"]):
                continue
            if phrases and phrases[0] in body.lower():
                i = body.lower().index(phrases[0])
                snippet = body[max(0, i - 60):i + 100].replace("\n", " ").strip()
        out.append({"id": h["id"], "path": h["path"], "title": h["title"], "tags": ptags, "snippet": snippet,
                    "alias": "", "stale": h.get("stale") or ""})
        if len(out) >= cap:
            break
    return out


def search(owner, q: str = "", tag: str = "", limit: int = 50) -> List[dict]:
    """Pages matching ``q`` (and ``tag``)."""
    from src.vault import stale as vault_stale
    tag = (tag or "").strip().lstrip("#")
    parsed = parse_query(q)
    if parsed["ops"]:
        sess = _session()
        try:
            return _annotate(sess, owner, _search_ops(owner, parsed, tag, limit))
        finally:
            sess.close()
    low = (q or "").strip().lower()
    sess = _session()
    try:
        rows = _pages(sess, owner)
        root = vs.owner_root(owner)
        reader = vs.ConfinedReader(root)

        def _body(page) -> str:
            try:
                return vs.split_frontmatter(reader.read(page.path))[1]
            except (OSError, vs.VaultError):
                return ""
        chunk_hits: Dict[str, str] = {}
        moc_ids: set = set()
        if low:
            from sqlalchemy import func
            from core.database import VaultChunk
            from src.vault import moc as vault_moc
            from core.database import contains
            for pid, text in vs._owner_filter(sess.query(VaultChunk.page_id, VaultChunk.text), VaultChunk.owner, owner) \
                    .filter(contains(func.lower(VaultChunk.text), low, ci=False)).order_by(VaultChunk.ord):
                chunk_hits.setdefault(pid, text or "")
            for p in rows:
                if '"moc"' in (p.frontmatter or "") and vault_moc.is_moc(loads_or(p.frontmatter, {})):
                    moc_ids.add(p.id)
        out = []
        for p in rows:
            if vs.is_plan_row(p):
                continue
            ptags = loads_or(p.tags, [])
            if tag and not any(t == tag or t.startswith(tag + "/") for t in ptags):
                continue
            title = Path(p.path).stem
            snippet = ""
            alias = ""
            if low:
                aliases = loads_or(p.aliases, [])
                hay_title = [title.lower()] + [a.lower() for a in aliases]
                if any(low in h for h in hay_title) or any(low in t.lower() for t in ptags):
                    rank = 0 if title.lower().startswith(low) else 1
                    if low not in title.lower():
                        alias = next((a for a in aliases if low in a.lower()), "")
                elif low in (text := (_body(p) if p.id in moc_ids else chunk_hits.get(p.id, ""))).lower():
                    rank = 2
                    i = text.lower().index(low)
                    snippet = text[max(0, i - 60):i + 100].replace("\n", " ").strip()
                else:
                    continue
            else:
                rank = 0
            out.append((rank, p.path.lower(), {"id": p.id, "path": p.path, "title": title,
                                                "tags": ptags, "snippet": snippet, "alias": alias,
                                                "stale": vault_stale.row_stale(p)}))
        out.sort(key=lambda r: (r[0], r[1]))
        cap = max(1, min(int(limit or 50), 500))
        found = [r[2] for r in out[:cap]]
        if low and len(found) < cap:
            found += _ranked_extra(owner, q, tag, cap - len(found), {h["id"] for h in found})
        found = _annotate(sess, owner, found)
        if low and not tag and len(found) < cap:
            from src.vault import canvas as vault_canvas
            found += vault_canvas.search_hits(owner, low, cap - len(found))
        return found
    finally:
        sess.close()


def _ranked_extra(owner, q: str, tag: str, room: int, have: set) -> List[dict]:
    """Pages the agent's ranked search finds (words in any order, meaning) that the substring pass missed, after
    it."""
    from src.vault import search as vault_search
    try:
        hits = vault_search.search_pages(owner, q, tags=[tag] if tag else None, limit=room + len(have))["hits"]
    except Exception:
        return []
    out = []
    for h in hits:
        if h["id"] in have or len(out) >= room:
            continue
        out.append({"id": h["id"], "path": h["path"], "title": h["title"], "tags": h.get("tags") or [],
                    "snippet": h.get("snippet") or "", "alias": "", "stale": h.get("stale") or ""})
    return out


def _annotate(sess, owner, hits: List[dict]) -> List[dict]:
    """one-line summary, map of contents and trust per hit (search rows)."""
    from src.vault import moc as vault_moc
    from src.vault import trust as vault_trust
    if not hits:
        return hits
    rows = {p.id: p for p in _pages(sess, owner)}
    levels = vault_trust.page_levels(sess, owner, [rows[h["id"]] for h in hits if h["id"] in rows])
    for h in hits:
        row = rows.get(h["id"])
        fm = loads_or(row.frontmatter, {}) if row is not None else {}
        h["summary"] = str(fm.get("summary") or "")
        h["moc"] = vault_moc.is_moc(fm)
        h["untrusted"] = not vault_trust.is_trusted(levels.get(h["id"], vault_trust.UNKNOWN))
    return hits


def backlinks(owner, page_id: str) -> List[dict]:
    """Pages linking here, each with the linking line."""
    from core.database import VaultLink, VaultPage
    items = vs.backlinks(owner, page_id)
    sess = _session()
    try:
        if not vs.is_plan_row(sess.get(VaultPage, page_id)):
            items = [i for i in items if not vs.in_plans_folder(i["path"])
                     and not vs.is_plan_row(sess.get(VaultPage, i["id"]))]
        targets: Dict[str, List[str]] = {}
        for link in vs._owner_filter(sess.query(VaultLink), VaultLink.owner, owner).filter(
                VaultLink.target_id == page_id).all():
            targets.setdefault(link.src_id, []).append(link.target)
    finally:
        sess.close()
    root = vs.owner_root(owner)
    from src.vault import ambiguity as vault_ambiguity
    pages, by_id = vault_ambiguity.load(owner)
    here = getattr(by_id.get(page_id), "path", "")
    shared: Dict[str, List[str]] = {}
    for item in items:
        others = set()
        for t in targets.get(item["id"], []):
            key = t.strip().lower()
            if key not in shared:
                shared[key] = [m["path"] for m in vault_ambiguity.matches_for(t, pages, by_id)]
            others.update(p for p in shared[key] if p != here)
        if others:
            item["ambiguous"] = sorted(others, key=str.lower)
    for item in items:
        item["snippet"] = ""
        try:
            body = vs.split_frontmatter(vs.confine(root, item["path"]).read_text(encoding="utf-8"))[1]
        except (OSError, VaultError):
            continue
        wanted = [t.lower() for t in targets.get(item["id"], [])]
        for line in body.split("\n"):
            low = line.lower()
            if any(("[[" + t) in low for t in wanted):
                s = _plain_snippet(line)
                item["snippet"] = clip(s, _SNIPPET_CHARS)
                break
    return items


# ── write ─────────────────────────────────────────────────────────────────

def _clean_props(props: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = {}
    for key, value in (props or {}).items():
        key = str(key or "").strip()
        if not key or key in _PROTECTED_KEYS or not re.match(r"^[A-Za-z_][\w.-]*$", key):
            continue
        if key in ("tags", "aliases"):
            value = vs._as_list(value) if key == "tags" else [
                str(v).strip() for v in (value if isinstance(value, list) else str(value).split(",")) if str(v).strip()]
        out[key] = value
    return out


def _review_stamp(updates: Dict[str, Any], body: str, remove: List[str] = None) -> Dict[str, Any]:
    """A ``reviewed`` date set -> ``reviewed_hash`` of the body it was given with (changed since review); reviewed
    removed -> hash removed."""
    from src.vault import stale as vault_stale
    given = updates.pop(vault_stale.HASH, None)
    if str(updates.get(vault_stale.REVIEWED) or "").strip():
        updates[vault_stale.HASH] = str(given) if given else vault_stale.body_hash(body)
    if remove is not None and vault_stale.REVIEWED in remove and vault_stale.HASH not in remove:
        remove.append(vault_stale.HASH)
    return updates


def _commit_file(sess, owner, root: Path, path: Path, text: str, page_id: str) -> None:
    from src.timeline.page import repair_leaks  # Leaked Timeline meta mended on the next write
    text = repair_leaks(text)
    try:
        before = path.stat()
    except OSError:
        before = None
    internal = vs._atomic_write(path, text)
    if internal and before is not None:
        try:
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        except OSError:
            pass
        from src.constants import LIVE_QUIET_COMMIT as QUIET_COMMIT
        sess.info[QUIET_COMMIT] = True
        vs.bump()
    data = path.read_bytes()
    vs._ingest(sess, owner, root, path, data.decode("utf-8", errors="replace"), data, page_id=page_id)
    sess.flush()
    vs.relink_owner(sess, owner)


def _internal_base(owner, rel: str, disk_text: str, base_hash: str) -> Optional[Dict[str, Any]]:
    """Frontmatter of the ``base_hash`` text when disk differs from it only in internal frontmatter (a summary
    written while the page was open), else None."""
    page_id = str(vs.parse_frontmatter(vs.split_frontmatter(disk_text)[0]).get("id") or "").strip()
    if not page_id or not base_hash:
        return None
    try:
        base = vs._history().text_for_hash(owner, page_id, base_hash)
    except Exception:
        return None
    if base is None or not vs.internal_only_change(base, disk_text, rel):
        return None
    return vs.parse_frontmatter(vs.split_frontmatter(base)[0])


def _keep_internal(text: str, base_fm: Dict[str, Any], disk_text: str, rel: str) -> str:
    """whole-file save over an internal-only change: internal keys left as opened take disk's."""
    fm_text, body = vs.split_frontmatter(text)
    mine = vs.parse_frontmatter(fm_text)
    disk_fm = vs.parse_frontmatter(vs.split_frontmatter(disk_text)[0])
    put, drop = {}, []
    for key in vs._internal_props(rel):
        if mine.get(key) != base_fm.get(key):
            continue
        if key in disk_fm:
            put[key] = disk_fm[key]
        elif key in mine:
            drop.append(key)
    if not put and not drop:
        return text
    return vs.join_frontmatter(vs.edit_frontmatter(fm_text, put, drop), body)


def save_page(owner, rel: str, *, body: str, base_hash: str,
              set_props: Optional[Dict[str, Any]] = None, remove_props: Iterable[str] = (),
              force_over: Optional[str] = None, view: bool = True,
              frontmatter_text: Optional[str] = None, shown_keys: Iterable[str] = ()) -> Optional[dict]:
    """Save body and changed frontmatter. Stale ``base_hash`` -> VaultConflict. ``view=False`` returns None
    (background writers; the page view reads the whole index). ``frontmatter_text`` (Source mode YAML,
    hidden keys left out): its keys are set, and ``shown_keys`` missing from it removed; hidden keys stay as
    on disk."""
    typed = _source_frontmatter(frontmatter_text) if frontmatter_text is not None else None
    root = vs.owner_root(owner)
    path = vs.find_existing(root, rel)
    from src.vault.manual import installer as manual_installer
    manual_installer.guard(owner, vs.rel_path(root, path))
    from src.vault import skill_pages
    skill_pages.guard_builtin(owner, vs.rel_path(root, path))
    remove = [k for k in remove_props or () if k not in _PROTECTED_KEYS]
    with vs._LOCK:
        if not path.is_file():
            raise VaultError("Page not found")
        disk = path.read_bytes()
        disk_hash = vs._hash(disk)
        disk_text = disk.decode("utf-8", errors="replace")
        fm_text, disk_body = vs.split_frontmatter(disk_text)
        base_fm = None
        if base_hash != disk_hash and not (force_over and force_over == disk_hash):
            base_fm = _internal_base(owner, vs.rel_path(root, path), disk_text, base_hash)
            if base_fm is None:
                raise VaultConflict("The page changed on disk since you opened it.",
                                    note={"body": disk_body, "frontmatter": vs.parse_frontmatter(fm_text),
                                          "hash": disk_hash})
        from src.plans import pages as plan_pages
        plan_pages.guard(vs.parse_frontmatter(fm_text))
        sess = _session()
        try:
            page = _page_at(sess, owner, vs.rel_path(root, path))
            fm = vs.parse_frontmatter(fm_text)
            page_id = (page.id if page else None) or (str(fm.get("id")).strip() if fm.get("id") else None) \
                or str(uuid.uuid4())
            if typed is not None:
                set_props = {**{k: v for k, v in typed.items() if fm.get(k) != v}, **(set_props or {})}
                remove = remove + [k for k in shown_keys or () if k not in typed and k not in _PROTECTED_KEYS
                                   and k not in remove]
            updates = _review_stamp(_clean_props(set_props), body, remove)
            if base_fm is not None:
                for key in vs._internal_props(vs.rel_path(root, path)):
                    if key in updates and updates[key] == base_fm.get(key):
                        updates.pop(key)
            updates["id"] = page_id
            new_fm = vs.edit_frontmatter(fm_text, updates, remove)
            text = vs.join_frontmatter(new_fm, body or "")
            if text != disk_text:
                _commit_file(sess, owner, root, path, text, page_id)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return page_view(owner, vs.rel_path(root, path)) if view else None


def _source_frontmatter(text: str) -> Dict[str, Any]:
    """Source mode frontmatter text (fences optional) -> mapping; bad YAML -> VaultError."""
    import yaml
    lines = str(text or "").strip("\n").split("\n")
    if lines and lines[0].strip() == "---":
        lines = lines[1:]
    if lines and lines[-1].strip() == "---":
        lines = lines[:-1]
    src = "\n".join(lines)
    if not src.strip():
        return {}
    try:
        data = yaml.safe_load(src)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 2})" if mark is not None else ""
        raise VaultError(f"Properties are not valid YAML{where}; nothing was saved") from None
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise VaultError("Properties must be name: value lines; nothing was saved")
    return vs._plain(data)


def save_text(owner, rel: str, *, text: str, base_hash: str) -> dict:
    """Replace whole file (frontmatter too); one page versioned + indexed. Stale hash -> VaultConflict."""
    root = vs.owner_root(owner)
    path = vs.find_existing(root, rel)
    from src.vault.manual import installer as manual_installer
    manual_installer.guard(owner, vs.rel_path(root, path))
    from src.vault import skill_pages
    skill_pages.guard_builtin(owner, vs.rel_path(root, path))
    with vs._LOCK:
        if not path.is_file():
            raise VaultError("Page not found")
        disk = path.read_bytes()
        disk_text = disk.decode("utf-8", errors="replace")
        if base_hash != vs._hash(disk):
            base_fm = _internal_base(owner, vs.rel_path(root, path), disk_text, base_hash)
            if base_fm is None:
                raise VaultConflict("The page changed on disk since you opened it.")
            text = _keep_internal(text, base_fm, disk_text, vs.rel_path(root, path))
        fm_text, _ = vs.split_frontmatter(disk_text)
        from src.plans import pages as plan_pages
        plan_pages.guard(vs.parse_frontmatter(fm_text))
        sess = _session()
        try:
            page = _page_at(sess, owner, vs.rel_path(root, path))
            fm = vs.parse_frontmatter(fm_text)
            page_id = (page.id if page else None) or (str(fm.get("id")).strip() if fm.get("id") else None) \
                or str(uuid.uuid4())
            if text != disk_text:
                _commit_file(sess, owner, root, path, text, page_id)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return page_view(owner, vs.rel_path(root, path))


def _utf16_index(text: str, offset: int) -> int:
    """UTF-16 code-unit offset (CodeMirror / JS) -> str index; -1 = mid surrogate pair or past the end."""
    units = text.encode("utf-16-le")
    if offset < 0 or offset * 2 > len(units):
        return -1
    try:
        return len(units[:offset * 2].decode("utf-16-le"))
    except UnicodeDecodeError:
        return -1


def extract_to_page(owner, rel: str, *, base_hash: str, start: int, end: int, title: str,
                    folder: Optional[str] = None, picked: Optional[str] = None) -> dict:
    """Body text ``[start, end)`` (a heading's section or a selection) moved to a new page ``title`` in ``folder``
    (default: the page's own) and replaced by ``[[title]]``; the new page links back. ``start`` / ``end``:
    UTF-16 code units (the web editor's offsets); ``picked``: the selected text, which must match. Stale
    ``base_hash`` -> VaultConflict. Callers run it under one history job (one Undo)."""
    root = vs.owner_root(owner)
    path = vs.find_existing(root, rel)
    if not path.is_file():
        raise VaultError("Page not found")
    disk = path.read_bytes()
    if vs._hash(disk) != base_hash:
        fm_text, disk_body = vs.split_frontmatter(disk.decode("utf-8", errors="replace"))
        raise VaultConflict("The page changed on disk since you opened it.",
                            note={"body": disk_body, "frontmatter": vs.parse_frontmatter(fm_text), "hash": vs._hash(disk)})
    body = vs.split_frontmatter(disk.decode("utf-8", errors="replace"))[1]
    start, end = _utf16_index(body, int(start)), _utf16_index(body, int(end))
    if not (0 <= start < end <= len(body)):
        raise VaultError("Pick some text to extract first")
    piece = body[start:end]
    if picked is not None and piece != picked:
        raise VaultError("The picked text no longer matches the page: reopen it and try again")
    title = str(title or "").strip()
    if not piece.strip() or not title:
        raise VaultError("Pick some text and a page name first")
    here = vs.rel_path(root, path)
    src_title = path.stem
    folder = (here.rsplit("/", 1)[0] if "/" in here else "") if folder is None else folder
    text = piece.strip("\n")
    first, _nl, rest = text.partition("\n")
    head = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", first)
    if head and head.group(1).strip() == title:
        text = rest.strip("\n")
    new_body = (text + "\n\n" if text else "") + f"Extracted from [[{src_title}]].\n"
    made = create_page(owner, folder, title, new_body)
    link = f"[[{made['title']}]]"
    lead = "" if start == 0 or body[start - 1] == "\n" else "\n"
    tail = piece[len(piece.rstrip("\n")):]
    page = save_page(owner, here, body=body[:start] + lead + link + tail + body[end:], base_hash=base_hash)
    return {"page": page, "created": made}


def _folder_path(root: Path, folder: str) -> Path:
    folder = str(folder or "").strip().strip("/")
    return vs.confine(root, vs.fold_folder(root, folder)) if folder else root


def create_page(owner, folder: str, title: str, body: str = "",
                props: Optional[Dict[str, Any]] = None) -> dict:
    from src.constants import VAULT_INBOX_FOLDER
    root = vs.owner_root(owner, create=True)
    folder = folder if folder is not None else VAULT_INBOX_FOLDER
    with vs._LOCK:
        target_dir = _folder_path(root, folder)
        target_dir.mkdir(parents=True, exist_ok=True)
        path = vs._unique(target_dir / f"{vs.safe_filename(title)}.md")
        page_id = str(uuid.uuid4())
        fm = vs.edit_frontmatter(None, {"id": page_id, **_review_stamp(_clean_props(props), body)})
        sess = _session()
        try:
            _commit_file(sess, owner, root, path, vs.join_frontmatter(fm, body or ""), page_id)
            sess.commit()
            moved = vs.take_moved_links(sess)
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return _with_moved(page_view(owner, vs.rel_path(root, path)), moved)


def _with_moved(page: dict, moved: List[Dict[str, str]]) -> dict:
    """Other pages' [[name]] links now opening this page."""
    if moved:
        page["moved_links"] = moved
    return page


def move_page(owner, rel: str, *, folder: Optional[str] = None, title: Optional[str] = None,
              special: bool = False) -> dict:
    """Rename (``title``) and / or move (``folder``) page; links follow. Special pages (user, Rules, project)
    stay put unless ``special`` (the app's own project / owner rename)."""
    root = vs.owner_root(owner)
    low = str(rel or "").lower()
    if low.endswith((C_CANVAS_EXT, ".pdf")) or (not low.endswith(".md") and Path(low).suffix
                                                 and vs.confine(root, str(rel)).is_file()):
        return move_file(owner, rel, folder=folder, title=title)
    with vs._LOCK:
        src = vs.find_existing(root, rel)
        if not src.is_file():
            raise VaultError("Page not found")
        rel = vs.rel_path(root, src)
        from src.vault.manual import installer as manual_installer
        manual_installer.guard(owner, vs.rel_path(root, src))
        from src.vault import skill_pages
        skill_pages.guard_builtin(owner, vs.rel_path(root, src))
        skill_pages.guard_wiki(vs.rel_path(root, src))
        if folder is not None:
            skill_pages.guard_wiki(folder)
        if not special:
            from src.vault import library
            library.guard_wiki(owner, vs.rel_path(root, src), dest_folder=folder)
        from src.plans import pages as plan_pages
        plan_pages.guard(vs.parse_frontmatter(vs.split_frontmatter(src.read_text(encoding="utf-8", errors="replace"))[0]))
        dest_dir = _folder_path(root, folder) if folder is not None else src.parent
        from src.vault import attachments as vault_attachments
        if dest_dir != root and vault_attachments.is_area(vs.rel_path(root, dest_dir)):
            raise VaultError("That folder holds notes' attachments; pages go elsewhere.")
        stem = vs.safe_filename(title) if title else src.stem
        dest = dest_dir / f"{stem}.md"
        if dest == src:
            return page_view(owner, rel)
        dest = vs._unique(dest, ignore=src)
        dest_dir.mkdir(parents=True, exist_ok=True)
        sess = _session()
        try:
            page = _page_at(sess, owner, vs.rel_path(root, src))
            text = src.read_text(encoding="utf-8")
            fm_text, body = vs.split_frontmatter(text)
            fm = vs.parse_frontmatter(fm_text)
            from src.entities import vault_entities
            page_id = (page.id if page else None) or (str(fm.get("id")) if fm.get("id") else None) \
                or str(uuid.uuid4())
            stale = {"title"} | ({"name"} if vault_entities.is_entity_page(fm) else set())
            have = vs._as_list(fm.get("aliases")) if not isinstance(fm.get("aliases"), str) else [fm["aliases"]]
            keep = {} if dest.stem.casefold() == src.stem.casefold() or src.stem.casefold() in {
                str(a).casefold() for a in have} else {"aliases": [*have, src.stem]}
            if title and (stale & set(fm) or keep):
                text = vs.join_frontmatter(vs.edit_frontmatter(fm_text, keep, remove=stale & set(fm)), body)
                vs._atomic_write(src, text)
            import os
            os.replace(src, dest)
            vs._history().record_move(src, dest)
            data = dest.read_bytes()
            vs._ingest(sess, owner, root, dest, data.decode("utf-8", errors="replace"), data, page_id=page_id)
            sess.flush()
            files_moved = vault_attachments.follow(sess, owner, root, page_id, vs.rel_path(root, src),
                                                   vs.rel_path(root, dest))
            sess.flush()
            relink = vs._rename_links(sess, owner, root, page_id, src.stem, dest.stem,
                                      old_rel=vs.rel_path(root, src), new_rel=vs.rel_path(root, dest))
            sess.flush()
            vs.relink_owner(sess, owner)
            sess.commit()
            moved = vs.take_moved_links(sess)
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    out = _with_moved(page_view(owner, vs.rel_path(root, dest)), moved)
    out["relink"] = relink
    if files_moved:
        out["attachments"] = files_moved
    return out


def move_file(owner, rel: str, *, folder: Optional[str] = None, title: Optional[str] = None) -> dict:
    """A wiki file (canvas, PDF, any attachment) renamed / moved: links by path follow, its canvas history or PDF
    highlights too (attachments._chat_refs -> file_moves.carry). Returns {path, title, kind, relink}."""
    import os
    from src.vault import attachments as vault_attachments
    root = vs.owner_root(owner)
    with vs._LOCK:
        src = vs.confine(root, rel)
        if not src.is_file() or src.is_symlink():
            raise VaultError("File not found")
        old = vs.rel_path(root, src)
        from src.vault.manual import installer as manual_installer
        manual_installer.guard(owner, old)
        dest_dir = _folder_path(root, folder) if folder is not None else src.parent
        stem = vs.safe_filename(title) if title else src.stem
        dest = vs._unique(dest_dir / f"{stem}{src.suffix}", ignore=src)
        kind = "canvas" if src.suffix.lower() == C_CANVAS_EXT else "file"
        if dest == src:
            return {"path": old, "title": src.stem, "kind": kind, "relink": 0}
        files = vault_attachments.Files(vault_attachments.all_files(root))
        dest_dir.mkdir(parents=True, exist_ok=True)
        os.replace(src, dest)
        new = vs.rel_path(root, dest)
        from src.constants import VISUAL_SPEC_SUFFIX
        side = src.with_name(src.name + VISUAL_SPEC_SUFFIX)
        side_to = dest.with_name(dest.name + VISUAL_SPEC_SUFFIX)
        if side.is_file() and not side.is_symlink() and not side_to.exists():
            os.replace(side, side_to)
        vs._history().record_file_op(owner, "move", old, new)
        sess = _session()
        try:
            changed = vault_attachments.relink(sess, owner, root, {old: new}, files)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    vault_attachments._chat_refs(owner, {old: new})
    return {"path": new, "title": dest.stem, "kind": kind, "relink": len(changed)}


def save_copy(owner, rel: str, *, body: str, set_props: Optional[Dict[str, Any]] = None) -> dict:
    """"Open both": editor's version as ``Title (conflict ...).md``."""
    root = vs.owner_root(owner)
    src = vs.confine(root, rel)
    stamp = vs.name_date(owner)
    props = {k: v for k, v in _clean_props(set_props).items() if k != "title"}
    props["created"] = vs.created_stamp()
    return create_page(owner, vs.rel_path(root, src.parent) if src.parent != root else "",
                       f"{src.stem} (conflict {stamp})", body, props)


def make_folder(owner, rel: str) -> dict:
    root = vs.owner_root(owner, create=True)
    path = vs.confine(root, vs.fold_folder(root, str(rel or "").strip().strip("/")))
    path.mkdir(parents=True, exist_ok=True)
    return {"type": "folder", "path": vs.rel_path(root, path)}
