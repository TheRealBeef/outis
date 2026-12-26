"""Link graph, embeds, attachments, daily notes."""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core import hooks
from src.vault import store as vs
from src.vault.store import VaultError

from src.constants import VAULT_FILE_TYPES as _TYPES
from core.jsonutil import loads_or
IMAGE_TYPES = dict(_TYPES["image"])
VIDEO_TYPES = dict(_TYPES["video"])
AUDIO_TYPES = dict(_TYPES["audio"])
MEDIA_TYPES = {**IMAGE_TYPES, **VIDEO_TYPES}
_FILE_EXT = re.compile(r"\.[A-Za-z0-9]{1,5}")


def is_file_link(target: str) -> bool:
    """Link names a file (extension, not .md / doc:), never a page."""
    t = str(target or "").strip()
    ext = os.path.splitext(t)[1].lower()
    return bool(ext) and ext != ".md" and not t.lower().startswith("doc:") and bool(_FILE_EXT.fullmatch(ext))


def file_link(owner, target: str) -> Dict[str, Any]:
    """{kind: file, path, url?} when the wiki has the file, else {kind: missing_file}."""
    from src.vault import file_types
    rel = find_file(owner, target)
    if not rel:
        return {"kind": "missing_file"}
    out: Dict[str, Any] = {"kind": "file", "path": rel}
    group = file_types.group_of(rel)
    if group:
        out.update({"url": file_url(rel), "group": group, "inline": file_types.inline(rel)})
    return out
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_EMBED = re.compile(r"!\[\[([^\[\]\n]+?)\]\]")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_DAILY_TEMPLATE = "# {{title}}\n\n## Today\n\n- [ ] \n\n## Notes\n\n"


def _pages(sess, owner):
    from core.database import VaultPage
    return vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()


# ── graph ─────────────────────────────────────────────────────────────────

def node_created(fm: dict, mtime_ns: int = 0) -> Optional[str]:
    """Timelapse time; frontmatter ``created``, else file mtime (ISO)."""
    raw = fm.get("created") if isinstance(fm, dict) else None
    if isinstance(raw, (date, datetime)):
        return raw.isoformat()
    if isinstance(raw, str) and re.match(r"^\d{4}-\d{2}-\d{2}", raw.strip()):
        return raw.strip()
    if mtime_ns:
        return datetime.fromtimestamp(mtime_ns / 1e9, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return None


def graph(owner) -> dict:
    """Owner's vault graph; capped at VAULT_GRAPH_MAX_NODES."""
    from core.database import VaultLink
    from src.constants import VAULT_GRAPH_MAX_NODES, VAULT_INTERNAL_FOLDERS
    from src.entities import vault_entities
    sess = vs._default_session()
    try:
        rows = _pages(sess, owner)
        links = vs._owner_filter(sess.query(VaultLink), VaultLink.owner, owner).all()
    finally:
        sess.close()
    nodes: Dict[str, dict] = {}
    for p in rows:
        fm = loads_or(p.frontmatter, {})
        folder = p.path.rsplit("/", 1)[0] if "/" in p.path else ""
        nodes[p.id] = {"id": p.id, "title": Path(p.path).stem, "path": p.path, "folder": folder,
                       "tags": loads_or(p.tags, []),
                       "kind": "entity" if vault_entities.is_entity_page(fm) else "page",
                       "type": str(fm.get("type") or "note"),
                       "archived": fm.get("archived") is True or str(fm.get("archived")).lower() == "true",
                       "created": node_created(fm, p.mtime_ns or 0),
                       "degree": 0}
    edges = set()
    index = vs.PageIndex((p.id, p.path, loads_or(p.aliases, [])) for p in rows)
    shared_names: Dict[str, bool] = {}
    shared_edges = set()
    for ln in links:
        if ln.src_id not in nodes:
            continue
        target = str(ln.target or "").strip()
        if ln.target_id and ln.target_id in nodes:
            dst = ln.target_id
            key = target.lower()
            if key not in shared_names:
                shared_names[key] = len(vs.resolve_candidates(target, index)) > 1
            if shared_names[key] and dst != ln.src_id:
                shared_edges.add((ln.src_id, dst))
        else:
            if not target or target.lower().startswith("doc:") or is_file_link(target) or ln.target_id:
                continue
            dst = "u:" + target.lower()
            if dst not in nodes:
                nodes[dst] = {"id": dst, "title": target, "path": "", "folder": "", "tags": [],
                              "kind": "unresolved", "type": "", "archived": False, "degree": 0}
        if dst == ln.src_id:
            continue
        edges.add((ln.src_id, dst))
    linked_edges = set()
    pairs = [pair for found in hooks.run("vault.graph_pairs", owner) for pair in (found or [])]
    for a, b in pairs:
        if a in nodes and b in nodes and (a, b) not in edges and (b, a) not in edges:
            edges.add((a, b))
            linked_edges.add((a, b))
    for a, b in edges:
        nodes[a]["degree"] += 1
        nodes[b]["degree"] += 1
    total = len(nodes)
    keep = list(nodes.values())
    truncated = total > VAULT_GRAPH_MAX_NODES
    if truncated:
        keep.sort(key=lambda n: (-n["degree"], n["kind"] == "unresolved", n["title"].lower()))
        keep = keep[:VAULT_GRAPH_MAX_NODES]
    ids = {n["id"] for n in keep}
    return {"nodes": keep,
            "edges": [{"s": a, "t": b, **({"ambiguous": True} if (a, b) in shared_edges else {}),
                       **({"linked": True} if (a, b) in linked_edges else {})}
                      for a, b in sorted(edges) if a in ids and b in ids],
            "total": total, "truncated": truncated,
            "internal": list(VAULT_INTERNAL_FOLDERS)}


# ── embeds ────────────────────────────────────────────────────────────────

def _section(body: str, heading: str) -> Optional[str]:
    """Text under ``heading`` to next same/higher heading; None if absent."""
    lines = body.split("\n")
    want = heading.strip().lower()
    start, level = None, 0
    in_fence = False
    for i, line in enumerate(lines):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _HEADING.match(line)
        if not m:
            continue
        if start is None and m.group(2).strip().lower() == want:
            start, level = i, len(m.group(1))
        elif start is not None and len(m.group(1)) <= level:
            return "\n".join(lines[start:i]).rstrip("\n")
    return "\n".join(lines[start:]).rstrip("\n") if start is not None else None


_BLOCK_MARK = re.compile(r"(?:^|\s)\^([A-Za-z0-9][A-Za-z0-9-]*)\s*$")
_LIST_ITEM = re.compile(r"^(\s*)(?:[-*+]|\d{1,9}[.)])\s")


def block_ids(body: str) -> List[Dict[str, str]]:
    """[{id, text}] of the blocks carrying a ``^id`` marker, in page order (code skipped)."""
    out, seen = [], set()
    for text, bid in _blocks(body):
        if bid.casefold() not in seen:
            seen.add(bid.casefold())
            out.append({"id": bid, "text": text})
    return out


def _blocks(body: str):
    lines = body.split("\n")
    in_fence = False
    for i, line in enumerate(lines):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _BLOCK_MARK.search(line)
        if m:
            yield _block_text(lines, i, m), m.group(1)


def _block_text(lines: List[str], i: int, m) -> str:
    line = lines[i]
    if line.strip() == "^" + m.group(1):
        end = i - 1
        while end >= 0 and not lines[end].strip():
            end -= 1
        if end < 0:
            return ""
        start = end
        while start > 0 and lines[start - 1].strip():
            start -= 1
        return "\n".join(lines[start:end + 1]).rstrip()
    own = line[:m.start()].rstrip() if m.start() else ""
    item = _LIST_ITEM.match(line)
    if item:
        ind = len(item.group(1))
        kids = []
        for nxt in lines[i + 1:]:
            if not nxt.strip() or len(nxt) - len(nxt.lstrip()) <= ind:
                break
            kids.append(nxt)
        return "\n".join([own] + kids).rstrip()
    start = i
    while start > 0 and lines[start - 1].strip() and not _HEADING.match(lines[start - 1]):
        start -= 1
    return "\n".join(lines[start:i] + [own]).rstrip()


def _block(body: str, block_id: str) -> Optional[str]:
    """Text of the block marked ``^block_id``; None if absent."""
    want = str(block_id or "").strip().lstrip("^").casefold()
    for text, bid in _blocks(body):
        if bid.casefold() == want:
            return text
    return None


def _part(body: str, heading: str) -> Optional[str]:
    """``#Heading`` section or ``#^id`` block of ``body``."""
    h = str(heading or "").strip()
    return _block(body, h[1:]) if h.startswith("^") else _section(body, h)


_NAME_INDEX: Dict[Any, tuple] = {}


def _name_index(owner, root: Path) -> Dict[str, List[str]]:
    """Every non-hidden file by lower-case name: one walk per vault generation (or TTL), not per lookup."""
    import time
    from src.constants import VAULT_TREE_CACHE_SECONDS
    gen = vs.generation()
    now = time.monotonic()
    hit = _NAME_INDEX.get(owner)
    if (hit is not None and hit[0] == gen and now - hit[1] < VAULT_TREE_CACHE_SECONDS and vs.generation_tracked()
            and vs.dir_stamps(root, hit[3]) == hit[4]):
        return hit[2]
    out: Dict[str, List[str]] = {}
    folders: List[str] = []
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d))]
        if dirpath != str(root):
            folders.append(vs.rel_path(root, Path(dirpath)))
        for f in files:
            if f.startswith("."):
                continue
            path = Path(dirpath) / f
            if not path.is_symlink():
                out.setdefault(f.lower(), []).append(vs.rel_path(root, path))
    if vs.generation() == gen:
        _NAME_INDEX[owner] = (gen, now, out, folders, vs.dir_stamps(root, folders))
    return out


def find_file(owner, name: str) -> Optional[str]:
    """Attachment vault path: exact, else Obsidian shortest-path match."""
    root = vs.owner_root(owner)
    name = str(name or "").strip().replace("\\", "/")
    if not name or not root.is_dir():
        return None
    if "/" in name:
        try:
            p = vs.find_existing(root, name)
            if p.is_file():
                return vs.rel_path(root, p)
        except VaultError:
            return None
    want = os.path.basename(name).lower()
    hits = list(_name_index(owner, root).get(want, ()))
    if not hits:
        return None
    exact = os.path.basename(name)
    hits.sort(key=lambda p: (os.path.basename(p) != exact, p.count("/"), len(p), p))
    return hits[0]


def _parse_raw(raw: str) -> Tuple[str, str, str]:
    return vs.split_link(raw)


def file_url(rel: str) -> str:
    from urllib.parse import quote
    return "/api/vault/file?path=" + quote(rel)


def embed(owner, raw: str, *, source: str = "", _depth: int = 0, _chain: Tuple[str, ...] = (),
          _pages_cache=None) -> dict:
    """What ``![[raw]]`` shows: {kind: page|image|unresolved|cycle|depth, ...}."""
    from src.constants import VAULT_EMBED_MAX_CHARS, VAULT_EMBED_MAX_DEPTH
    target, heading, alias = _parse_raw(raw)
    out: Dict[str, Any] = {"raw": raw, "target": target, "heading": heading}
    if not target:
        return {**out, "kind": "unresolved"}
    ext = os.path.splitext(target)[1].lower()
    if ext in MEDIA_TYPES:
        rel = find_file(owner, target)
        if not rel:
            return {**out, "kind": "unresolved"}
        width = int(alias) if alias.isdigit() else None
        kind = "video" if ext in VIDEO_TYPES else "image"
        return {**out, "kind": kind, "path": rel, "url": file_url(rel), "width": width}
    if target.lower().startswith("doc:"):
        return {**out, "kind": "unresolved"}
    if ext in AUDIO_TYPES:
        rel = find_file(owner, target)
        return {**out, "kind": "audio", "path": rel, "url": file_url(rel)} if rel else {**out, "kind": "unresolved"}
    if ext == ".pdf":
        rel = find_file(owner, target)
        if not rel:
            return {**out, "kind": "missing_file"}
        m = re.fullmatch(r"page=(\d{1,5})", heading.strip())
        return {**out, "kind": "pdf", "path": rel, "url": file_url(rel), "page": int(m.group(1)) if m else None,
                "height": int(alias) if alias.isdigit() else None}
    if is_file_link(target):
        return {**out, **file_link(owner, target)}
    if _pages_cache is None:
        sess = vs._default_session()
        try:
            _pages_cache = vs.PageIndex((p.id, p.path, loads_or(p.aliases, []))
                                        for p in _pages(sess, owner))
        finally:
            sess.close()
    pid = vs.resolve_target(target, _pages_cache, source)
    if not pid:
        return {**out, "kind": "unresolved"}
    path = next(p for i, p, _a in _pages_cache if i == pid)
    out.update({"id": pid, "path": path, "title": Path(path).stem})
    if pid in _chain:
        return {**out, "kind": "cycle"}
    if _depth >= VAULT_EMBED_MAX_DEPTH:
        return {**out, "kind": "depth"}
    try:
        text = vs.confine(vs.owner_root(owner), path).read_text(encoding="utf-8")
    except (OSError, VaultError):
        return {**out, "kind": "unresolved"}
    body = vs.split_frontmatter(text)[1]
    if heading:
        part = _part(body, heading)
        if part is None:
            return {**out, "kind": "unresolved"}
        body = part
    truncated = len(body) > VAULT_EMBED_MAX_CHARS
    body = body[:VAULT_EMBED_MAX_CHARS]
    children = {}
    for line in vs._without_code(body):
        for m in _EMBED.finditer(line):
            if m.group(1) not in children:
                children[m.group(1)] = embed(owner, m.group(1), source=path, _depth=_depth + 1,
                                             _chain=_chain + (pid,), _pages_cache=_pages_cache)
    return {**out, "kind": "page", "body": body, "truncated": truncated, "embeds": children}


def file_for(owner, rel: str) -> Tuple[Path, str]:
    """(absolute path, served type) of a stored wiki file (allowed type, under its group's size cap)."""
    from src.vault import file_types
    path = vs.find_existing(vs.owner_root(owner), rel)
    why = file_types.refusal(path.name)
    if why:
        raise VaultError(why)
    if not path.is_file() or path.is_symlink():
        raise VaultError("File not found")
    if path.stat().st_size > file_types.stored_max_bytes(path.name):
        raise VaultError("File is too large")
    return path, file_types.served_type(path.name)


# ── daily notes ───────────────────────────────────────────────────────────

def _today() -> str:
    """The user's date (core/timefmt.py user zone)."""
    from core.timefmt import user_today
    return user_today().isoformat()


def _template(root: Path) -> str:
    from src.constants import VAULT_TEMPLATES_FOLDER
    path = root / VAULT_TEMPLATES_FOLDER / "Daily.md"
    if path.is_file() and not path.is_symlink():
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    vs._atomic_write(path, DEFAULT_DAILY_TEMPLATE)
    return DEFAULT_DAILY_TEMPLATE


# ── page templates ────────────────────────────────────────────────────────

_TEMPLATE_VAR = re.compile(r"\{\{\s*(date|time|title|folder)\s*\}\}", re.IGNORECASE)


def fill_template(text: str, *, title: str = "", folder: str = "", now: Optional[datetime] = None) -> str:
    """``{{date}} {{time}} {{title}} {{folder}}`` filled (user's zone); other ``{{x}}`` kept."""
    from core.timefmt import user_now
    when = now or user_now()
    values = {"date": when.date().isoformat(), "time": when.strftime("%H:%M"), "title": str(title or ""),
              "folder": str(folder or "")}
    return _TEMPLATE_VAR.sub(lambda m: values[m.group(1).lower()], str(text or ""))


def templates(owner) -> List[Dict[str, str]]:
    """Page templates ``Templates/**/*.md`` (not the chat prompt templates), by path."""
    from src.constants import VAULT_PROMPTS_FOLDER, VAULT_TEMPLATES_FOLDER
    root = vs.owner_root(owner)
    base = root / VAULT_TEMPLATES_FOLDER
    if not base.is_dir():
        return []
    prompts = VAULT_PROMPTS_FOLDER.casefold() + "/"
    out = []
    for path in sorted(base.rglob("*.md")):
        if path.is_symlink() or any(p.startswith(".") for p in path.relative_to(root).parts):
            continue
        rel = vs.rel_path(root, path)
        if rel.casefold().startswith(prompts):
            continue
        out.append({"path": rel, "title": path.stem})
    return out


def template_text(owner, rel: str, *, title: str = "", folder: str = "") -> Tuple[Dict[str, Any], str]:
    """(frontmatter without id, body) of template ``rel``, variables filled."""
    from src.constants import VAULT_TEMPLATE_MAX_CHARS, VAULT_TEMPLATES_FOLDER
    rel = str(rel or "").strip().strip("/")
    if not rel.casefold().startswith(VAULT_TEMPLATES_FOLDER.casefold() + "/") or not rel.lower().endswith(".md"):
        raise VaultError(f"Templates live in {VAULT_TEMPLATES_FOLDER}/")
    path = vs.find_existing(vs.owner_root(owner), rel)
    if not path.is_file() or path.is_symlink():
        raise VaultError("Template not found")
    text = fill_template(path.read_text(encoding="utf-8", errors="replace")[:VAULT_TEMPLATE_MAX_CHARS],
                         title=title, folder=folder)
    fm_text, body = vs.split_frontmatter(text)
    props = {k: v for k, v in vs.parse_frontmatter(fm_text).items() if k != "id"}
    return props, body


def _now_time():
    from core.timefmt import user_now
    return user_now().time()


def daily(owner, day: Optional[str] = None) -> dict:
    """Open ``Daily/<day>.md``, creating from template."""
    from src.vault import editor as vault_editor
    from src.constants import VAULT_DAILY_FOLDER
    day = (day or "").strip() or _today()
    if not _DAY.match(day):
        raise VaultError("day must be YYYY-MM-DD")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise VaultError("day must be a real date")
    root = vs.owner_root(owner, create=True)
    rel = f"{VAULT_DAILY_FOLDER}/{day}.md"
    with vs._LOCK:
        if (root / rel).is_file():
            out = vault_editor.page_view(owner, rel)
            out["created"] = False
            return out
        text = fill_template(_template(root), title=day, folder=VAULT_DAILY_FOLDER,
                             now=datetime.combine(date.fromisoformat(day), _now_time()))
        fm_text, body = vs.split_frontmatter(text)
        props = {k: v for k, v in vs.parse_frontmatter(fm_text).items() if k != "id"}
        out = vault_editor.create_page(owner, VAULT_DAILY_FOLDER, day, body, props)
    out["created"] = True
    return out
