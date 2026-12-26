"""Ambiguous [[Name]] links (several pages, one name)."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.vault import store as vs
from core.jsonutil import loads_or

_LINK = re.compile(r"(!?)\[\[([^\[\]\n]+?)\]\]")


def kind_of(path: str, fm_type: str = "") -> str:
    """Reader's word for page kind, from folder (and note type)."""
    from src import constants as C
    first = path.split("/", 1)[0] if "/" in path else ""
    by_folder = {C.VAULT_ENTITIES_FOLDER: "entity", C.VAULT_MEMORY_FOLDER: "memory",
                 C.VAULT_MANUAL_FOLDER: "manual",
                 C.VAULT_DAILY_FOLDER: "daily note", C.VAULT_TEMPLATES_FOLDER: "template",
                 C.VAULT_RESEARCH_FOLDER: "research", C.VAULT_DOCUMENTS_FOLDER: "document page"}
    if first in by_folder:
        return by_folder[first]
    t = str(fm_type or "").strip().lower()
    if t == "project":
        return "project"
    return "wiki page"


def _rows(sess, owner):
    from core.database import VaultPage
    return vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()


def index_of(rows) -> Tuple[vs.PageIndex, Dict[str, Any]]:
    pages = vs.PageIndex((p.id, p.path, loads_or(p.aliases, [])) for p in rows)
    return pages, {p.id: p for p in rows}


_LOADED: Dict[Any, Any] = {}
_DERIVE_MAX = 500


class _CopyOnWrite(dict):
    """Table whose lists are copied before the first change (the held index stays as it was)."""

    def __init__(self, base):
        super().__init__(base)
        self._own: set = set()

    def _mine(self, key):
        if key not in self._own:
            self._own.add(key)
            if dict.__contains__(self, key):
                dict.__setitem__(self, key, list(dict.__getitem__(self, key)))

    def get(self, key, default=None):
        self._mine(key)
        return dict.get(self, key, default)

    def setdefault(self, key, default=None):
        self._mine(key)
        return dict.setdefault(self, key, default)


def derive(held: Tuple[vs.PageIndex, Dict[str, Any]], rows) -> Optional[Tuple[vs.PageIndex, Dict[str, Any]]]:
    """``index_of(rows)`` from the held one plus the changed pages; None = rebuild."""
    pages, by_id = held
    entry_of = {e[0]: e for e in pages}
    entries, changes = [], []
    for p in rows:
        old = by_id.get(p.id)
        entry = entry_of.get(p.id)
        if old is None or entry is None or old.path != p.path or old.aliases != p.aliases:
            entry = (p.id, p.path, loads_or(p.aliases, []))
            changes.append((p.id, entry_of.get(p.id), entry))
        entries.append(entry)
    new_ids = {p.id for p in rows}
    changes += [(pid, e, None) for pid, e in entry_of.items() if pid not in new_ids]
    if len(changes) > _DERIVE_MAX:
        return None
    out = vs.PageIndex()
    out.extend(entries)
    if not changes:
        out.by_suffix, out.by_stem, out.by_alias = pages.by_suffix, pages.by_stem, pages.by_alias
    else:
        out.by_suffix, out.by_stem, out.by_alias = (
            _CopyOnWrite(pages.by_suffix), _CopyOnWrite(pages.by_stem), _CopyOnWrite(pages.by_alias))
        for pid, old, new in changes:
            out.update(pid, old[1:] if old else None, new[1:] if new else None)
        out.by_suffix, out.by_stem, out.by_alias = dict(out.by_suffix), dict(out.by_stem), dict(out.by_alias)
    return out, {p.id: p for p in rows}


def load(owner) -> Tuple[vs.PageIndex, Dict[str, Any]]:
    """(index, rows by id) of the owner's pages; read-only, kept per wiki generation ."""
    import time as _time
    from src.constants import VAULT_TREE_CACHE_SECONDS
    gen = vs.generation() if vs.generation_tracked() else None
    sess = vs._default_session()
    try:
        key = (sess.get_bind(), owner)
        hit = _LOADED.get(key) if gen is not None else None
        if hit and hit[0] == gen and _time.monotonic() - hit[1] < VAULT_TREE_CACHE_SECONDS:
            return hit[2]
        if gen is not None:
            from src.vault import search as vault_search
            rows = list(vault_search._page_rows(sess, owner)[0])
        else:
            rows = _rows(sess, owner)
            for r in rows:
                sess.expunge(r)
    finally:
        sess.close()
    held = _LOADED.get(key) if gen is not None else None
    out = (derive(held[2], rows) if held else None) or index_of(rows)
    if gen is not None:
        if len(_LOADED) > 16:
            _LOADED.clear()
        _LOADED[key] = (gen, _time.monotonic(), out)
    return out


def name_key(text: Any) -> str:
    """Name key, case-folded, whitespace collapsed."""
    return " ".join(str(text or "").split()).casefold()


def _in_tool_folder(path: str) -> bool:
    from src.constants import VAULT_TOOL_FOLDERS
    return "/" in path and path.split("/", 1)[0] in VAULT_TOOL_FOLDERS


def wiki_pages(owner) -> Dict[str, List[str]]:
    """Name key -> owner's wiki page paths, resolver order."""
    pages, by_id = load(owner or None)
    out: Dict[str, List[str]] = {}
    for pid, path, aliases in pages:
        if _in_tool_folder(path):
            continue
        row = by_id.get(pid)
        for name in (Path(path).stem, getattr(row, "title", "") or "", *(aliases or ())):
            key = name_key(name)
            if key and path not in out.setdefault(key, []):
                out[key].append(path)
    for paths in out.values():
        paths.sort(key=lambda p: (p.count("/"), len(p), p))
    return out


def wiki_names(owner) -> set:
    """Name keys of owner's wiki pages."""
    return set(wiki_pages(owner))


def repoint_links(owner, gone_path: str, to_path: str, *, reason: str = "") -> List[str]:
    """Repoint links to vanished page at ``to_path``. Returns pages changed."""
    from core.database import VaultLink
    from src.vault import editor as vault_editor, history as vault_history, maintenance as vault_maintenance
    from src.vault.store import VaultError
    from src import constants as C
    gone = vs._noext(str(gone_path or "")).strip("/").lower()
    pages, by_id = load(owner)
    if not gone or to_path not in {p for _i, p, _a in pages}:
        return []
    new_target = qualified_target(to_path, pages)
    sess = vs._default_session()
    try:
        srcs = {s for t, s in vs._owner_filter(sess.query(VaultLink.target, VaultLink.src_id),
                                               VaultLink.owner, owner).all()
                if str(t or "").strip().strip("/").lower().removesuffix(".md") == gone}
    finally:
        sess.close()

    def fn(bang, inner):
        target = vs.split_link(inner)[0].strip().strip("/").lower().removesuffix(".md")
        return _rewrite(inner, new_target) if target == gone else None
    root = vs.owner_root(owner)
    changed = []
    with vault_history.actor("system", reason=reason or f"links to {gone_path} -> {to_path}"), \
            vault_history.bookkeeping(C.VAULT_BOOKKEEPING_LINKS):
        for rel in sorted(by_id[s].path for s in srcs if s in by_id):
            try:
                path = vs.confine(root, rel)
                data = path.read_bytes()
                fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
                new_body = _map_links(body, fn)
                props = _map_props(vs.parse_frontmatter(fm_text), fn)
                if new_body == body and not props:
                    continue
                with vault_maintenance._keeping_level(owner, rel, True):
                    vault_editor.save_page(owner, rel, body=new_body, base_hash=vs._hash(data),
                                           set_props=props or None)
                changed.append(rel)
            except (OSError, VaultError):
                continue
    return changed


def _type_of(row) -> str:
    try:
        return str(loads_or(row.frontmatter, {}).get("type") or "")
    except ValueError:
        return ""


def describe(cands: Iterable[Tuple[str, str]], by_id: Dict[str, Any]) -> List[Dict[str, str]]:
    out = []
    for pid, path in cands:
        row = by_id.get(pid)
        out.append({"id": pid, "path": path, "kind": kind_of(path, _type_of(row) if row is not None else ""),
                    "title": str(getattr(row, "title", "") or Path(path).stem)})
    return out


def matches_for(target: str, pages, by_id, source: str = "") -> List[Dict[str, str]]:
    """Candidates when ambiguous (pick first), else []."""
    cands = vs.resolve_candidates(target, pages, source)
    return describe(cands, by_id) if len(cands) > 1 else []


def qualified_target(path: str, pages: vs.PageIndex) -> str:
    """Shortest ``Folder/Name`` naming only page at ``path``."""
    parts = vs._noext(path).split("/")
    index = pages if isinstance(pages, vs.PageIndex) else vs.PageIndex(pages)
    for i in range(len(parts) - 2, -1, -1):
        suffix = "/".join(parts[i:])
        # Suffix must name only this page. Index lookup, no sort of every same-name page (same answer as
        # resolve_candidates: an exact whole-path match wins, else every suffix match)
        lst = index.by_suffix.get(suffix.lower(), ())
        if len(lst) > 1 and i > 0:
            continue  # an exact whole-path match can't be this (longer) page: several = ambiguous
        exact = [c for c in lst if vs._noext(c[1]).lower() == suffix.lower()] if len(lst) > 1 else []
        cands = exact or lst
        if len(cands) == 1 and cands[0][1] == path:
            return suffix
    return "/" + "/".join(parts) if len(parts) == 1 else "/".join(parts)


def shown(target: str, heading: str = "") -> str:
    """Text an alias-less [[target#heading]] shows (``Target › Heading``)."""
    return f"{target} › {heading}" if heading else target


def _rewrite(inner: str, new_target: str) -> str:
    """``inner`` pointed at ``new_target``; alias kept."""
    target, heading, alias = vs.split_link(inner)
    sep = "\\|" if "\\|" in inner else "|"
    return new_target + (f"#{heading}" if heading else "") + sep + (alias or shown(target, heading))


def _map_links(text: str, fn) -> str:
    """Apply ``fn(bang, inner)`` to each [[link]] outside code."""
    out, in_fence = [], False
    for line in (text or "").split("\n"):
        if vs._FENCE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence or "[[" not in line:
            out.append(line)
            continue
        pieces, last = [], 0
        for m in vs._INLINE_CODE.finditer(line):
            pieces.append((line[last:m.start()], True))
            pieces.append((m.group(0), False))
            last = m.end()
        pieces.append((line[last:], True))

        def sub(m):
            new = fn(m.group(1), m.group(2))
            return m.group(0) if new is None else f"{m.group(1)}[[{new}]]"
        out.append("".join(_LINK.sub(sub, s) if live else s for s, live in pieces))
    return "\n".join(out)


def _map_props(fm: Dict[str, Any], fn) -> Dict[str, Any]:
    """Frontmatter props whose [[links]] ``fn`` changes -> new values."""
    def one(v):
        if not isinstance(v, str) or "[[" not in v:
            return v
        return _LINK.sub(lambda m: m.group(0) if (new := fn(m.group(1), m.group(2))) is None
                         else f"{m.group(1)}[[{new}]]", v)
    out = {}
    for key, value in (fm or {}).items():
        if key == "id":
            continue
        new = [one(v) for v in value] if isinstance(value, list) else one(value)
        if new != value:
            out[key] = new
    return out


def qualify_text(text: str, pages, by_id, source: str = "") -> Tuple[str, List[Dict[str, Any]]]:
    """Pin ambiguous [[links]] as ``[[Folder/Name|Name]]``. Returns changes."""
    if not text or "[[" not in text:
        return text, []
    notes: List[Dict[str, Any]] = []

    def fn(bang, inner):
        if bang:
            return None
        target, heading, _alias = vs.split_link(inner)
        if not target or target.lower().startswith("doc:"):
            return None
        found = matches_for(target, pages, by_id, source)
        if not found:
            return None
        pick = found[0]
        if _in_tool_folder(pick["path"]):
            return None
        new_target = qualified_target(pick["path"], pages)
        if new_target.lower() == target.lower().removesuffix(".md"):
            return None
        new = _rewrite(inner, new_target)
        notes.append({"target": target + (f"#{heading}" if heading else ""), "link": f"[[{new}]]", "path": pick["path"], "kind": pick["kind"],
                      "also": [{"path": m["path"], "kind": m["kind"]} for m in found[1:]]})
        return new
    return _map_links(text, fn), notes


def qualify_props(props: Dict[str, Any], pages, by_id, source: str = "") -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """``qualify_text`` over agent-written ``props``. VaultError if unqualifiable."""
    from src.vault.store import VaultError
    out, notes = dict(props or {}), []

    def nested_link(v) -> bool:
        if isinstance(v, dict):
            return any(nested_link(x) for x in v.values()) or any("[[" in str(k) for k in v)
        if isinstance(v, (list, tuple)):
            return any(nested_link(x) for x in v)
        return isinstance(v, str) and "[[" in v
    for key, value in (props or {}).items():
        if isinstance(value, str):
            out[key], got = qualify_text(value, pages, by_id, source)
            notes.extend(got)
        elif isinstance(value, list) and all(not isinstance(v, (dict, list, tuple)) for v in value):
            new = []
            for v in value:
                if isinstance(v, str):
                    v, got = qualify_text(v, pages, by_id, source)
                    notes.extend(got)
                new.append(v)
            out[key] = new
        elif nested_link(value):
            raise VaultError(f"props.{key}: a [[link]] in a property goes in a text value or a list of "
                             "text values, not inside a nested object/list.")
    return out, notes


def render_notes(notes: List[Dict[str, Any]]) -> str:
    """One tool-result line ('' if none)."""
    if not notes:
        return ""
    seen, bits = set(), []
    for n in notes:
        if n["link"] in seen:
            continue
        seen.add(n["link"])
        also = ", ".join(f"{a['path']} ({a['kind']})" for a in n["also"])
        bits.append(f"[[{n['target']}]] -> {n['link']} (also: {also})")
    return ("Ambiguous links qualified: " + "; ".join(bits)
            + ". Write another Folder/Name if you meant the other page.")


def collisions(owner, name: str, exclude_path: str = "", *, pages=None, by_id=None) -> List[Dict[str, str]]:
    """Other pages a bare [[name]] would also mean."""
    if pages is None:
        pages, by_id = load(owner)
    return [m for m in describe(vs.resolve_candidates(Path(str(name)).name.removesuffix(".md"), pages), by_id)
            if m["path"] != exclude_path]


def collision_warning(owner, path: str) -> str:
    """'' or shared-name warning for page at ``path``."""
    pages, by_id = load(owner)
    others = collisions(owner, Path(path).stem, path, pages=pages, by_id=by_id)
    if not others:
        return ""
    stem = Path(path).stem
    also = ", ".join(f"{o['path']} ({o['kind']})" for o in others[:4])
    return (f"name {stem!r} is also {also}: [[{stem}]] is ambiguous; pick a distinct name, "
            f"or link it as [[{qualified_target(path, pages)}|{stem}]].")


def linked_by_name(owner, page_id: str, path: str, pages, by_id) -> List[Dict[str, str]]:
    """Pages whose bare [[name]] could mean ``path`` but open another."""
    from sqlalchemy import func
    from core.database import VaultLink
    row = by_id.get(page_id)
    names = {Path(path).stem.lower()}
    if row is not None:
        try:
            names.update(str(a).strip().lower() for a in loads_or(row.aliases, []) if str(a).strip())
        except ValueError:
            pass
    sess = vs._default_session()
    try:
        links = vs._owner_filter(sess.query(VaultLink.target, VaultLink.src_id, VaultLink.target_id),
                                 VaultLink.owner, owner).filter(
            VaultLink.kind == "link", func.lower(func.trim(VaultLink.target)).in_(sorted(names))).all()
    finally:
        sess.close()
    out, seen = [], set()
    for target, src, target_id in links:
        if target_id == page_id or src == page_id or src in seen or src not in by_id:
            continue
        if path not in {p for _i, p in vs.resolve_candidates(target, pages)}:
            continue
        seen.add(src)
        opens = by_id.get(target_id)
        out.append({"path": by_id[src].path, "title": str(by_id[src].title or Path(by_id[src].path).stem),
                    "target": str(target).strip(), "opens": opens.path if opens is not None else ""})
    return sorted(out, key=lambda i: i["path"].lower())


def entity_name_warning(owner, entity: Dict[str, Any]) -> str:
    """``collision_warning`` for entity page."""
    path = str((entity or {}).get("page_path") or "")
    if not path:
        return ""
    try:
        return collision_warning(owner or None, path)
    except Exception:  # warning never fails save
        return ""


def ambiguous_names(owner, src_ids: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """Wiki link names several pages share; ``src_ids`` limits scope."""
    from core.database import VaultLink
    sess = vs._default_session()
    try:
        rows = _rows(sess, owner)
        links = vs._owner_filter(sess.query(VaultLink.target, VaultLink.src_id, VaultLink.kind),
                                 VaultLink.owner, owner).all()
        for r in rows:
            sess.expunge(r)
    finally:
        sess.close()
    pages, by_id = index_of(rows)
    scope = set(src_ids) if src_ids is not None else None
    found: Dict[str, Dict[str, Any]] = {}
    checked: Dict[str, List[Dict[str, str]]] = {}
    for target, src, kind in links:
        if kind != "link" or not target or str(target).lower().startswith("doc:"):
            continue
        if scope is not None and src not in scope:
            continue
        key = str(target).strip().lower()
        if key not in checked:
            checked[key] = matches_for(target, pages, by_id)
        if not checked[key]:
            continue
        item = found.setdefault(key, {"name": str(target).strip(), "pages": checked[key], "links": 0,
                                      "linked_from": []})
        item["links"] += 1
        src_row = by_id.get(src)
        if src_row is not None and src_row.path not in item["linked_from"]:
            item["linked_from"].append(src_row.path)
    for item in found.values():
        item["linked_from"].sort(key=str.lower)
        item["qualified"] = [qualified_target(p["path"], pages) for p in item["pages"]]
    return sorted(found.values(), key=lambda i: i["name"].lower())


def qualify_everywhere(owner, name: str, to_path: str, *, author: str = "user",
                       session: Optional[str] = None, sources: Optional[List[str]] = None) -> Dict[str, Any]:
    """Rewrite [[name]] links to ``to_path`` in one history job (Undo)."""
    from core.database import VaultLink
    from src.vault import editor as vault_editor, history as vault_history, maintenance as vault_maintenance
    from src.vault.store import VaultError
    name = str(name or "").strip()
    to_path = str(to_path or "").strip()
    pages, by_id = load(owner)
    cands = vs.resolve_candidates(name, pages)
    if to_path not in {p for _i, p in cands}:
        raise VaultError(f"{to_path!r} is not a page [[{name}]] can mean.")
    if len(cands) < 2:
        raise VaultError(f"[[{name}]] names one page; nothing to qualify.")
    new_target = qualified_target(to_path, pages)
    sess = vs._default_session()
    try:
        srcs = {s for t, s in vs._owner_filter(sess.query(VaultLink.target, VaultLink.src_id),
                                               VaultLink.owner, owner).all()
                if str(t or "").strip().lower() == name.lower()}
    finally:
        sess.close()
    rels = sorted(by_id[s].path for s in srcs if s in by_id)
    if sources is not None:
        only = {str(s).strip() for s in sources}
        rels = [r for r in rels if r in only]
    job = "qualify-" + uuid.uuid4().hex[:12]
    root = vs.owner_root(owner)
    changed, skipped = [], []

    def fn(bang, inner):
        if bang or vs.split_link(inner)[0].lower() != name.lower():
            return None
        return _rewrite(inner, new_target)
    with vault_history.actor(author, session=session, job=job, reason=f"qualify [[{name}]] links"):
        for rel in rels:
            try:
                path = vs.confine(root, rel)
                data = path.read_bytes()
                fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
                new_body = _map_links(body, fn)
                props = _map_props(vs.parse_frontmatter(fm_text), fn)
                if new_body == body and not props:
                    continue
                with vault_maintenance._keeping_level(owner, rel, True):
                    vault_editor.save_page(owner, rel, body=new_body, base_hash=vs._hash(data),
                                           set_props=props or None)
                changed.append(rel)
            except (OSError, VaultError):
                skipped.append(rel)
    return {"job": job if changed else "", "link": f"[[{new_target}|{Path(to_path).stem}]]",
            "changed": changed, "skipped": skipped}
