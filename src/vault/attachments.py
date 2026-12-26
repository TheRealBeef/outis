"""per-note attachment folders.

A note's files live in ``<note dir>/Attachments/<note stem>/`` unless it uses a shared repo: frontmatter
``attachments: <folder>`` on the note, else on the nearest folder note / MOC above it (its folder and
subfolders inherit it). The root media folder keeps media no note owns (Gallery, generated, chat images).
Renames, moves, deletes and merges carry a note's folder inside the same history job; ``plan`` / ``apply``
(re-home) move existing files next to the notes linking them (copies when several notes do).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import quote, unquote

from src import constants as C
from src.vault import store as vs
from src.vault.store import VaultError
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_WIKI = re.compile(r"(!?\[\[)([^\[\]|#\n]+?)(?=[#|\]]|\\\|)")
_MD = re.compile(r"(\]\()(?:<([^>\n]+)>|([^)\s]+))((?:\s+\"[^\"\n]*\")?\))")
_URL = re.compile(r"/api/vault/file\?path=([^&\"'\s)\]<>#\\]+)")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_FENCE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE = re.compile(r"`[^`\n]*`")


# ── rules ─────────────────────────────────────────────────────────────────

def _dir_name() -> str:
    from src.constants import VAULT_NOTE_ATTACHMENTS_DIR
    return VAULT_NOTE_ATTACHMENTS_DIR


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _join(*parts: str) -> str:
    return "/".join(p.strip("/") for p in parts if p and p.strip("/"))


def note_dir(note_rel: str) -> str:
    """Per-note folder of page ``note_rel``: ``<dir>/Attachments/<stem>``."""
    rel = str(note_rel or "").replace("\\", "/").strip("/")
    return _join(_parent(rel), _dir_name(), Path(rel).stem)


def is_area(folder: Any) -> bool:
    """Folder ``folder`` is (inside) an attachments folder: no page area."""
    want = _dir_name().casefold()
    return any(p.casefold() == want for p in str(folder or "").replace("\\", "/").split("/") if p)


def in_area(path: Any) -> bool:
    """File / page ``path`` lies in an attachments folder."""
    return is_area(_parent(str(path or "").replace("\\", "/").strip("/")))


def has_home(note_rel: Any) -> bool:
    """Page gets its own files (not tool-written folders, Trash or attachments folders)."""
    from src.constants import VAULT_TOOL_FOLDERS
    rel = str(note_rel or "").replace("\\", "/").strip("/")
    if not rel.lower().endswith(".md") or rel.startswith(".") or in_area(rel):
        return False
    top = rel.split("/", 1)[0].casefold() if "/" in rel else ""
    return top not in {f.casefold() for f in VAULT_TOOL_FOLDERS}


def clean_repo(value: Any) -> Optional[str]:
    """``attachments:`` value -> vault folder path, or None (empty / unsafe)."""
    if isinstance(value, list):
        value = value[0] if len(value) == 1 else None
    if not isinstance(value, str):
        return None
    raw = value.replace("\\", "/").strip().strip("/")
    if raw.startswith("[[") and raw.endswith("]]"):
        raw = raw[2:-2].strip().strip("/")
    from core.path_policy import RelPathRules, clean_rel_path
    try:
        clean = clean_rel_path(raw, RelPathRules(absolute="strip", spaces="strip", dot="drop", max_len=None,
                                                 part_ok=lambda p: p == vs.safe_filename(p)))
    except ValueError:
        return None
    return None if clean.lower().endswith(".md") else clean


def declared(owner, sess=None) -> Dict[str, Tuple[str, Optional[str]]]:
    """``{page path: (repo, folder it sets the repo for or None)}`` of pages with ``attachments:``. A folder
    note (``F/F.md``) or a MOC sets it for its folder; any page for itself."""
    from core.database import VaultPage
    from src.constants import VAULT_ATTACHMENTS_KEY
    from src.vault import moc as vault_moc
    own = sess is None
    sess = sess or vs._default_session()
    out: Dict[str, Tuple[str, Optional[str]]] = {}
    try:
        rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.frontmatter), VaultPage.owner, owner or None) \
            .filter(VaultPage.frontmatter.like(f'%"{VAULT_ATTACHMENTS_KEY}"%')).all()
    finally:
        if own:
            sess.close()
    for path, raw in rows:
        try:
            fm = loads_or(raw, {})
        except ValueError:
            continue
        repo = clean_repo(fm.get(VAULT_ATTACHMENTS_KEY))
        if not repo:
            continue
        folder = _parent(path)
        name = folder.rsplit("/", 1)[-1] if folder else ""
        sets_folder = vault_moc.is_moc(fm) or (folder and Path(path).stem == name)
        out[path] = (repo, folder if sets_folder else None)
    return out


def repo_of(owner, note_rel: str, decl: Optional[Dict[str, Tuple[str, Optional[str]]]] = None) -> Optional[str]:
    """Shared repo ``note_rel`` uses, or None (per-note folder)."""
    decl = declared(owner) if decl is None else decl
    own = decl.get(note_rel)
    if own:
        return own[0]
    scopes: Dict[str, str] = {}
    for path in sorted(decl):
        repo, scope = decl[path]
        if scope is not None:
            scopes.setdefault(scope.casefold(), repo)
    f = _parent(note_rel)
    while True:
        if f.casefold() in scopes:
            return scopes[f.casefold()]
        if not f:
            return None
        f = _parent(f)


def home_for(owner, note_path: str, *, decl: Optional[Dict[str, Tuple[str, Optional[str]]]] = None) -> str:
    """Folder new files of ``note_path`` go to: its repo, else ``<dir>/Attachments/<stem>``."""
    rel = str(note_path or "").replace("\\", "/").strip("/")
    return repo_of(owner, rel, decl) or note_dir(rel)


def _in_home(rel: str, home: str) -> bool:
    return rel.casefold().startswith(home.casefold() + "/")


def link_text(rel: str) -> str:
    """Embed / link to vault file ``rel`` by its full path."""
    from src.vault import file_types
    if file_types.group_of(rel) in ("image", "video", "audio"):
        return f"![[{rel}]]"
    return f"[[{rel}|{os.path.basename(rel)}]]"


# ── files ─────────────────────────────────────────────────────────────────

def all_files(root: Path) -> Set[str]:
    """Vault paths of non-page files (no hidden, no links, no visual specs)."""
    from src.constants import VISUAL_SPEC_SUFFIX
    out: Set[str] = set()
    if not root.is_dir():
        return out
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d))]
        for f in files:
            if f.startswith(".") or f.lower().endswith(".md") or f.endswith(VISUAL_SPEC_SUFFIX):
                continue
            if os.path.islink(os.path.join(dirpath, f)):
                continue
            out.add(vs.rel_path(root, Path(dirpath) / f))
    return out


class Files:
    """Non-page files with Obsidian name lookup (exact path, else shortest path with that name)."""

    def __init__(self, rels: Iterable[str]):
        self.rels = set(rels)
        self.by_name: Dict[str, List[str]] = {}
        for r in self.rels:
            self.by_name.setdefault(os.path.basename(r).lower(), []).append(r)
        for v in self.by_name.values():
            v.sort(key=lambda p: (p.count("/"), len(p), p))

    def resolve(self, target: str) -> Optional[str]:
        t = str(target or "").strip().replace("\\", "/").lstrip("/")
        if not t:
            return None
        if t in self.rels:
            return t
        hits = self.by_name.get(os.path.basename(t).lower())
        return hits[0] if hits else None

    def ambiguous(self, target: str) -> bool:
        return len(self.by_name.get(os.path.basename(str(target or "")).lower()) or ()) > 1


def _sha(path: Path) -> Optional[str]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def _abs(root: Path, rel: str) -> Path:
    """Vault path, ``.trash/...`` allowed (trashed note folders)."""
    from src.constants import VAULT_TRASH_FOLDER
    rel = str(rel or "").replace("\\", "/").strip("/")
    if rel.startswith(VAULT_TRASH_FOLDER + "/"):
        parts = rel.split("/")[1:]
        if not parts or any(p in ("", ".", "..") for p in parts):
            raise VaultError("Path is outside the wiki")
        path = root.joinpath(VAULT_TRASH_FOLDER, *parts)
        from core.path_confinement import is_inside
        if not is_inside(root / VAULT_TRASH_FOLDER, path, allow_root=False):
            raise VaultError("Path is outside the wiki")
        return path
    return vs.confine(root, rel)


def _prune(root: Path, rel: str) -> None:
    """Remove empty attachments folders from ``rel`` upward (top folders and the media folder stay)."""
    keep = vs.media_folder().casefold()
    while rel and "/" in rel and is_area(rel) and rel.casefold() != keep:
        try:
            path = vs.confine(root, rel)
            if not path.is_dir() or path.is_symlink() or any(path.iterdir()):
                return
            path.rmdir()
        except (OSError, VaultError):
            return
        rel = _parent(rel)


def _free(root: Path, rel: str, taken: List[Path]) -> Path:
    from src.vault.gallery import _spec_rel
    dest = vs.confine(root, rel)
    want = dest
    if dest.exists() or str(dest) in {str(t) for t in taken}:
        dest = vs._unique(dest, taken=taken)
    n = 2
    while (root / _spec_rel(vs.rel_path(root, dest))).exists():
        dest = vs._unique(want.with_name(f"{want.stem} {n}{want.suffix}"), taken=taken)
        n += 1
    taken.append(dest)
    return dest


def _same_in(root: Path, folder: str, name: str, digest: Optional[str]) -> Optional[str]:
    """``folder/name`` when it holds the same bytes."""
    if not digest:
        return None
    try:
        cand = vs.confine(root, _join(folder, name))
    except VaultError:
        return None
    if cand.is_file() and not cand.is_symlink() and _sha(cand) == digest:
        return vs.rel_path(root, cand)
    return None


def _to_trash(root: Path, owner, rel: str, page_id: Optional[str]) -> None:
    """Duplicate file -> wiki Trash (recorded; Undo brings it back)."""
    from src.constants import VAULT_TRASH_FOLDER
    trash = root / VAULT_TRASH_FOLDER
    trash.mkdir(parents=True, exist_ok=True)
    dest = vs._unique(trash / os.path.basename(rel))
    src = vs.confine(root, rel)
    os.replace(src, dest)
    _forget_thumbs(src)
    vs._history().record_file_op(owner, "move", rel, f"{VAULT_TRASH_FOLDER}/{dest.name}", page_id=page_id)


def _forget_thumbs(path) -> None:
    """Old path's grid thumbnails (src/vault/gallery.py)."""
    from src.vault import gallery as vault_gallery
    vault_gallery.forget_thumbs(path)


def _move_spec(root: Path, src_rel: str, dest_rel: str) -> None:
    from src.vault.gallery import _spec_rel
    try:
        a, b = _abs(root, _spec_rel(src_rel)), _abs(root, _spec_rel(dest_rel))
        if a.is_file() and not a.is_symlink() and not b.exists():
            os.replace(a, b)
    except (OSError, VaultError):
        pass


# ── links ─────────────────────────────────────────────────────────────────

def _sub(pattern: "re.Pattern", text: str, repl) -> str:
    """``pattern.sub`` outside fenced / inline code."""
    out, fence = [], False
    for line in text.split("\n"):
        if _FENCE.match(line):
            fence = not fence
            out.append(line)
            continue
        if fence:
            out.append(line)
            continue
        parts, pos = [], 0
        for m in _INLINE_CODE.finditer(line):
            parts.append(pattern.sub(repl, line[pos:m.start()]))
            parts.append(m.group(0))
            pos = m.end()
        parts.append(pattern.sub(repl, line[pos:]))
        out.append("".join(parts))
    return "\n".join(out)


def _file_target(target: str) -> bool:
    from src.vault.extras import is_file_link
    return is_file_link(target)


def linked(text: str, files: Files) -> Set[str]:
    """Vault files ``text`` embeds or links (wiki links, Markdown links, file URLs)."""
    out: Set[str] = set()

    def wiki(m):
        t = m.group(2).strip()
        if _file_target(t):
            hit = files.resolve(t)
            if hit:
                out.add(hit)
        return m.group(0)

    def md(m):
        t = unquote(m.group(2) if m.group(2) is not None else m.group(3))
        if not _SCHEME.match(t) and not t.startswith("#") and _file_target(t):
            hit = files.resolve(t)
            if hit:
                out.add(hit)
        return m.group(0)

    def url(m):
        rel = unquote(m.group(1))
        if rel in files.rels:
            out.add(rel)
        return m.group(0)
    _sub(_WIKI, text, wiki)
    _sub(_MD, text, md)
    _sub(_URL, text, url)
    return out


def rewrite(text: str, remap: Callable[[str], Optional[str]], files: Files, *, short: bool = False) -> str:
    """Links to files ``remap`` moves, repointed by full path. Short names: only when ambiguous, or ``short``."""

    def keep_short(t: str) -> bool:
        return "/" not in t and not short and not files.ambiguous(t)

    def wiki(m):
        t = m.group(2).strip()
        if not _file_target(t):
            return m.group(0)
        hit = files.resolve(t)
        new = remap(hit) if hit else None
        if not new or new == t or keep_short(t):
            return m.group(0)
        return m.group(1) + new

    def md(m):
        angle, raw = m.group(2), m.group(3)
        t = unquote(angle if angle is not None else raw)
        if _SCHEME.match(t) or t.startswith("#") or not _file_target(t):
            return m.group(0)
        hit = files.resolve(t)
        new = remap(hit) if hit else None
        if not new or new == t or keep_short(t):
            return m.group(0)
        rep = f"<{new}>" if angle is not None or " " in new else (quote(new) if "%" in raw else new)
        return m.group(1) + rep + m.group(4)

    def url(m):
        new = remap(unquote(m.group(1)))
        return "/api/vault/file?path=" + quote(new) if new else m.group(0)
    text = _sub(_WIKI, text, wiki)
    text = _sub(_MD, text, md)
    return _sub(_URL, text, url) if "/api/vault/file?path=" in text else text


def _write_page(sess, owner, root: Path, page, text: str) -> None:
    path = vs.confine(root, page.path)
    vs._atomic_write(path, text)
    _, body = vs._index_page(sess, owner, page.id, root, path, text, text.encode("utf-8"))
    vs._store_links(sess, owner, page.id, body)
    sess.flush()


def relink(sess, owner, root: Path, mapping: Dict[str, str], files: Files, *,
           also: Iterable[str] = (), short: bool = False) -> List[str]:
    """Rewrite owner's pages linking files of ``mapping`` (old -> new vault path); returns changed paths."""
    from core.database import VaultLink, VaultPage
    from src.vault.manual import installer as manual_installer
    if not mapping:
        return []
    names = {os.path.basename(a).lower() for a in mapping}
    ids = set(also)
    for src_id, target in vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target), VaultLink.owner,
                                            owner).all():
        if os.path.basename(str(target or "").replace("\\", "/")).lower() in names:
            ids.add(src_id)
    needles = {_parent(a) for a in mapping} | {os.path.basename(a) for a in mapping}
    needles |= {quote(n) for n in needles}
    done = []
    for page in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all():
        if manual_installer.in_manual(page.path):
            continue
        try:
            path = vs.confine(root, page.path)
            data = path.read_bytes()
        except (OSError, VaultError):
            continue
        text = data.decode("utf-8", errors="replace")
        if page.id not in ids and not any(n and n in text for n in needles):
            continue
        new_text = rewrite(text, mapping.get, files, short=short)
        if new_text != text:
            with vs._history().bookkeeping(C.VAULT_BOOKKEEPING_LINKS):
                _write_page(sess, owner, root, page, new_text)
            done.append(page.path)
    return done


def _chat_refs(owner, mapping: Dict[str, str]) -> None:
    from src.vault import file_moves, gallery as vault_gallery
    vault_gallery.forget_sync(owner)
    file_moves.carry(owner, mapping)
    try:
        from src.vault.media_folder_move import rewrite_chat_refs
        rewrite_chat_refs(owner, mapping)
    except Exception:
        logger.debug("attachments: chat references not rewritten", exc_info=True)


# ── follow-along ──────────────────────────────────────────────────────────

def _move_dir(root: Path, owner, src_rel: str, dest_rel: str, page_id: Optional[str]) -> Dict[str, str]:
    """Move folder ``src_rel`` to ``dest_rel`` (merged file by file when it exists); {old: new} per file."""
    src = vs.confine(root, src_rel)
    dest = vs.confine(root, dest_rel)
    hist = vs._history()
    inside = [vs.rel_path(root, Path(d) / f) for d, _ds, fs in os.walk(src, followlinks=False) for f in fs]
    mapping: Dict[str, str] = {}
    _forget_thumbs(src)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dest)
        hist.record_file_op(owner, "move", src_rel, dest_rel, page_id=page_id)
        for rel in inside:
            mapping[rel] = dest_rel + rel[len(src_rel):]
    else:
        taken: List[Path] = []
        for rel in inside:
            p = vs.confine(root, rel)
            if p.is_symlink() or not p.is_file():
                continue
            target = _free(root, dest_rel + rel[len(src_rel):], taken)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(p, target)
            new = vs.rel_path(root, target)
            hist.record_file_op(owner, "move", rel, new, page_id=page_id)
            mapping[rel] = new
        for d, _ds, _fs in sorted(os.walk(src, followlinks=False), key=lambda t: -len(t[0])):
            try:
                os.rmdir(d)
            except OSError:
                pass
    _prune(root, _parent(src_rel))
    from src.constants import VISUAL_SPEC_SUFFIX
    return {a: b for a, b in mapping.items() if not a.endswith(VISUAL_SPEC_SUFFIX)}


def follow(sess, owner, root: Path, page_id: Optional[str], old_rel: str, new_rel: str) -> Dict[str, Any]:
    """Note ``old_rel`` renamed / moved to ``new_rel``: its folder follows, links rewritten."""
    out: Dict[str, Any] = {}
    old_dir, new_dir = note_dir(old_rel), note_dir(new_rel)
    try:
        src = vs.confine(root, old_dir)
    except VaultError:
        src = None
    if old_dir != new_dir and src is not None and src.is_dir() and not src.is_symlink() and has_home(new_rel):
        files = Files(all_files(root))
        mapping = _move_dir(root, owner, old_dir, new_dir, page_id)
        out = {"from": old_dir, "to": new_dir, "files": len(mapping),
               "pages": relink(sess, owner, root, mapping, files, also=[page_id] if page_id else ())}
        _chat_refs(owner, mapping)
    return out


def folder_moved(sess, owner, root: Path, src: str, dest: str, files: Files) -> List[str]:
    """Folder ``src`` moved to ``dest`` (``files`` = before): links by path to its files and ``attachments:``
    repos inside it repointed."""
    from core.database import VaultPage
    from src.constants import VAULT_ATTACHMENTS_KEY
    pre = src + "/"
    mapping = {r: dest + r[len(src):] for r in files.rels if r.startswith(pre)}
    done = relink(sess, owner, root, mapping, files) if mapping else []
    for path, (repo, _scope) in declared(owner, sess).items():
        if repo != src and not repo.startswith(pre):
            continue
        page = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).filter(VaultPage.path == path).first()
        if page is None:
            continue
        p = vs.confine(root, page.path)
        fm_text, body = vs.split_frontmatter(p.read_text(encoding="utf-8"))
        text = vs.join_frontmatter(vs.edit_frontmatter(fm_text, {VAULT_ATTACHMENTS_KEY: dest + repo[len(src):]}), body)
        _write_page(sess, owner, root, page, text)
        done.append(page.path)
    if mapping:
        _chat_refs(owner, mapping)
    return done


def trash_dir(owner, root: Path, note_rel: str, page_id: Optional[str]) -> Optional[str]:
    """Deleted note's folder -> wiki Trash (restored with the page)."""
    from src.constants import VAULT_TRASH_FOLDER
    rel = note_dir(note_rel)
    try:
        src = vs.confine(root, rel)
    except VaultError:
        return None
    if not src.is_dir() or src.is_symlink():
        return None
    trash = root / VAULT_TRASH_FOLDER
    trash.mkdir(parents=True, exist_ok=True)
    dest = vs._unique(trash / f"{Path(note_rel).stem} attachments")
    os.replace(src, dest)
    _forget_thumbs(src)
    dest_rel = f"{VAULT_TRASH_FOLDER}/{dest.name}"
    vs._history().record_file_op(owner, "move", rel, dest_rel, page_id=page_id)
    _prune(root, _parent(rel))
    from src.vault import gallery as vault_gallery
    vault_gallery.forget_sync(owner)
    return dest_rel


def _trashed_rows(owner, page_id: str) -> List[Any]:
    from src.constants import VAULT_TRASH_FOLDER
    return [r for r in vs._history().file_ops(owner, page_id=page_id)
            if r["op"] == "move" and str(r["dest"]).startswith(VAULT_TRASH_FOLDER + "/")]


def restore_trashed(owner, page_id: str) -> int:
    """Library Trash restored the page: its trashed folder goes back where it was (free)."""
    owner = owner or None
    root = vs.owner_root(owner)
    n = 0
    with vs._LOCK:
        for r in _trashed_rows(owner, page_id):
            try:
                src, back = _abs(root, r["dest"]), vs.confine(root, r["src"])
            except VaultError:
                continue
            if not src.is_dir() or back.exists():
                continue
            back.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, back)
            vs._history().mark_file_op(owner, r["id"])
            n += 1
    if n:
        from src.vault import gallery as vault_gallery
        vault_gallery.forget_sync(owner)
    return n


def purge_trashed(owner, page_id: str) -> int:
    """Page purged from Trash: its trashed folder too."""
    owner = owner or None
    root = vs.owner_root(owner)
    n = 0
    for r in _trashed_rows(owner, page_id):
        try:
            path = _abs(root, r["dest"])
        except VaultError:
            continue
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
            _forget_thumbs(path)
            n += 1
        vs._history().mark_file_op(owner, r["id"])
    return n


def absorb(owner, source_rel: str, into_rel: str, page_id: Optional[str] = None) -> Dict[str, str]:
    """Merge: ``source_rel``'s files move into ``into_rel``'s folder (or repo); links follow."""
    owner = owner or None
    root = vs.owner_root(owner)
    rel = note_dir(source_rel)
    try:
        src = vs.confine(root, rel)
    except VaultError:
        return {}
    if not src.is_dir() or src.is_symlink() or not has_home(into_rel):
        return {}
    with vs._LOCK:
        sess = vs._default_session()
        try:
            files = Files(all_files(root))
            home = home_for(owner, into_rel, decl=declared(owner, sess))
            hist = vs._history()
            mapping: Dict[str, str] = {}
            taken: List[Path] = []
            for f in sorted(r for r in files.rels if r.startswith(rel + "/")):
                p = vs.confine(root, f)
                digest = _sha(p)
                same = _same_in(root, home, os.path.basename(f), digest)
                if same:
                    _to_trash(root, owner, f, page_id)
                    mapping[f] = same
                    continue
                target = _free(root, _join(home, os.path.basename(f)), taken)
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(p, target)
                _forget_thumbs(p)
                _move_spec(root, f, vs.rel_path(root, target))
                new = vs.rel_path(root, target)
                hist.record_file_op(owner, "move", f, new, page_id=page_id)
                mapping[f] = new
            for d, _ds, _fs in sorted(os.walk(src, followlinks=False), key=lambda t: -len(t[0])):
                try:
                    os.rmdir(d)
                except OSError:
                    pass
            _prune(root, _parent(rel))
            relink(sess, owner, root, mapping, files)
            vs.relink_owner(sess, owner)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    _chat_refs(owner, mapping)
    return mapping


# ── adding files ──────────────────────────────────────────────────────────

def place(owner, page_rel: Optional[str], name: str, data: bytes, *, outside: bool = False) -> Dict[str, str]:
    """Write a new file for page ``page_rel`` into its folder (or repo); same bytes there = reused. No page:
    the root media folder. Returns {path, embed}; undone with the job."""
    from src.vault import attach as vault_attach
    owner = owner or None
    if not page_rel or not has_home(page_rel):
        return vault_attach.attach(owner, name, data, outside=outside)
    return vault_attach.attach(owner, name, data, outside=outside, home=home_for(owner, page_rel))


def adopt(owner, page_rel: str, src_rel: str) -> str:
    """Wiki file ``src_rel`` used by page ``page_rel``: a copy in its folder (a repo file is linked; a file in
    its folder already stays). Returns the path to link."""
    from src.vault import gallery as vault_gallery
    owner = owner or None
    if not page_rel or not has_home(page_rel):
        return src_rel
    root = vs.owner_root(owner)
    home = home_for(owner, page_rel)
    if _in_home(src_rel, home):
        return src_rel
    src = vs.confine(root, src_rel)
    if not src.is_file() or src.is_symlink():
        raise VaultError("File not found")
    digest = _sha(src)
    with vs._LOCK:
        same = _same_in(root, home, src.name, digest)
        if same:
            return same
        dest = _free(root, _join(home, src.name), [])
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        rel = vs.rel_path(root, dest)
        vs._history().record_file_op(owner, "copy", src_rel, rel, digest=digest)
    vault_gallery.forget_sync(owner)
    return rel


# ── re-home ───────────────────────────────────────────────────────────────

_PROGRESS: Dict[str, Dict[str, Any]] = {}
_PROGRESS_LOCK = threading.Lock()


def progress(owner) -> Dict[str, Any]:
    """Running / last re-home of owner: {state, done, total, at, stalled}."""
    from src.constants import VAULT_REHOME_STALL_SECONDS
    with _PROGRESS_LOCK:
        cur = dict(_PROGRESS.get(vs.owner_dir_name(owner or None)) or {"state": "idle", "done": 0, "total": 0})
    cur["stalled"] = cur.get("state") == "running" and time.time() - float(cur.get("at") or 0) > VAULT_REHOME_STALL_SECONDS
    return cur


def _tick(owner, **kw) -> None:
    with _PROGRESS_LOCK:
        key = vs.owner_dir_name(owner or None)
        _PROGRESS[key] = {**(_PROGRESS.get(key) or {}), **kw, "at": time.time()}


def _scope_page(path: str, folder: str, paths: Optional[Set[str]]) -> bool:
    from src.constants import VAULT_TRASH_FOLDER
    from src.vault import structure as vault_structure
    if path.startswith(VAULT_TRASH_FOLDER + "/") or not has_home(path) or vault_structure.is_internal(path):
        return False
    if paths is not None:
        return path in paths
    return not folder or path.startswith(folder + "/")


def _movable(rel: str) -> bool:
    from src.constants import VAULT_TOOL_FOLDERS, VAULT_TEMPLATES_FOLDER
    top = rel.split("/", 1)[0].casefold() if "/" in rel else ""
    return top not in {f.casefold() for f in (*VAULT_TOOL_FOLDERS, VAULT_TEMPLATES_FOLDER)}


def plan(owner, *, folder: Any = "", paths: Optional[Iterable[str]] = None, sess=None) -> Dict[str, Any]:
    """Re-home dry run: per linked file of the pages in scope (``folder`` or page ``paths``): ``moves`` (every
    page linking it is in scope), ``copies`` (one per further folder), pages to relink; ``unlinked`` files in
    the scope's folders stay. No writes."""
    from core.database import VaultPage
    from src.constants import VAULT_REHOME_MAX_FILES, VAULT_TRASH_FOLDER
    owner = owner or None
    root = vs.owner_root(owner)
    folder = str(folder or "").replace("\\", "/").strip().strip("/")
    if folder:
        try:
            f = vs.confine(root, folder)
        except VaultError as exc:
            raise VaultError(f"No folder {folder}/ in the wiki.") from exc
        if not f.is_dir():
            raise VaultError(f"No folder {folder}/ in the wiki.")
        folder = vs.rel_path(root, f)
    wanted = None if paths is None else {str(p).replace("\\", "/").strip("/") for p in paths if p}
    files = Files(all_files(root))
    own = sess is None
    sess = sess or vs._default_session()
    try:
        rows = [(p.path, p.id) for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()
                if not p.path.startswith(VAULT_TRASH_FOLDER + "/")]
        decl = declared(owner, sess)
    finally:
        if own:
            sess.close()
    users: Dict[str, List[str]] = {}
    scope: Set[str] = set()
    for path, _pid in rows:
        try:
            text = vs.confine(root, path).read_text(encoding="utf-8", errors="replace")
        except (OSError, VaultError):
            continue
        for f in linked(text, files):
            users.setdefault(f, []).append(path)
        if _scope_page(path, folder, wanted):
            scope.add(path)
    homes = {p: home_for(owner, p, decl=decl) for p in scope}
    moves: List[Dict[str, str]] = []
    copies: List[Dict[str, str]] = []
    relinks: Dict[str, Dict[str, str]] = {}
    skipped: List[str] = []
    for f in sorted(users):
        mine = sorted(p for p in users[f] if p in scope)
        if not mine:
            continue
        if not _movable(f):
            skipped.append(f"{f} (internal folder)")
            continue
        targets: Dict[str, List[str]] = {}
        for p in mine:
            if not _in_home(f, homes[p]):
                targets.setdefault(homes[p], []).append(p)
        if not targets:
            continue
        held = any(_in_home(f, homes.get(p) or home_for(owner, p, decl=decl)) for p in users[f] if has_home(p))
        all_in = all(p in scope for p in users[f])
        order = sorted(targets)
        for i, home in enumerate(order):
            dest = _join(home, os.path.basename(f))
            kind = "move" if i == 0 and all_in and not held else "copy"
            (moves if kind == "move" else copies).append({"from": f, "to": dest, "pages": targets[home]})
            for p in targets[home]:
                relinks.setdefault(p, {})[f] = dest
    if len(moves) + len(copies) > VAULT_REHOME_MAX_FILES:
        raise VaultError(f"More than {VAULT_REHOME_MAX_FILES} files to re-home at once; pick a folder.")
    linked_any = set(users)
    area = [r for r in files.rels if (not folder or r.startswith(folder + "/")) and r not in linked_any
            and is_area(_parent(r))]
    unlinked = sorted(r for r in area if _movable(r))
    return {"folder": folder, "moves": moves, "copies": copies, "pages": sorted(relinks), "relink": relinks,
            "unlinked": unlinked, "skipped": skipped}


def lines(p: Dict[str, Any]) -> List[str]:
    """Plan as preview lines."""
    out = [f"move {m['from']} -> {m['to']}" for m in p["moves"]]
    out += [f"copy {c['from']} -> {c['to']}" for c in p["copies"]]
    return out


def apply(owner, p: Dict[str, Any], *, sess=None, tick: bool = False) -> Dict[str, Any]:
    """Carry out a ``plan`` (under the caller's history job): moves, copies, then the pages' links."""
    owner = owner or None
    root = vs.owner_root(owner)
    hist = vs._history()
    files = Files(all_files(root))
    total = len(p["moves"]) + len(p["copies"]) + len(p["relink"])
    done = 0
    if tick:
        _tick(owner, state="running", done=0, total=total, started=time.time())
    real: Dict[str, str] = {}
    out: Dict[str, Any] = {"moves": [], "copies": [], "pages": [], "problems": []}
    own = sess is None
    with vs._LOCK:
        sess = sess or vs._default_session()
        try:
            taken: List[Path] = []
            for kind in ("copies", "moves"):
                for item in p[kind]:
                    f, want = item["from"], item["to"]
                    try:
                        src = vs.confine(root, f)
                        if src.is_symlink() or not src.is_file():
                            raise VaultError("gone")
                        digest = _sha(src)
                        same = _same_in(root, _parent(want), os.path.basename(want), digest)
                        if same:
                            real[f + "\n" + want] = same
                            if kind == "moves":
                                _to_trash(root, owner, f, None)
                        else:
                            dest = _free(root, want, taken)
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            new = vs.rel_path(root, dest)
                            if kind == "moves":
                                os.replace(src, dest)
                                _forget_thumbs(src)
                                _move_spec(root, f, new)
                                hist.record_file_op(owner, "move", f, new)
                            else:
                                shutil.copy2(src, dest)
                                hist.record_file_op(owner, "copy", f, new, digest=digest)
                            real[f + "\n" + want] = new
                        out[kind].append({"from": f, "to": real[f + "\n" + want]})
                    except (OSError, VaultError) as exc:
                        out["problems"].append(f"{f}: {getattr(exc, 'strerror', None) or exc}")
                    done += 1
                    if tick:
                        _tick(owner, done=done)
            from core.database import VaultPage
            from src.vault import moc as vault_moc
            vault_moc.begin_pass(sess)
            for page_path, per in p["relink"].items():
                page = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner) \
                    .filter(VaultPage.path == page_path).first()
                mapping = {f: real[f + "\n" + d] for f, d in per.items() if f + "\n" + d in real}
                if page is not None and mapping:
                    try:
                        path = vs.confine(root, page.path)
                        text = path.read_text(encoding="utf-8")
                        new_text = rewrite(text, mapping.get, files, short=True)
                        if new_text != text:
                            _write_page(sess, owner, root, page, new_text)
                            out["pages"].append(page.path)
                    except (OSError, VaultError) as exc:
                        out["problems"].append(f"{page_path}: {exc}")
                done += 1
                if tick:
                    _tick(owner, done=done)
            for item in out["moves"]:
                _prune(root, _parent(item["from"]))
            vs.relink_owner(sess, owner)
            vault_moc.end_pass(sess)
            if own:
                sess.commit()
        except Exception:
            if own:
                sess.rollback()
            if tick:
                _tick(owner, state="failed")
            raise
        finally:
            if own:
                sess.close()
    moved = {m["from"]: m["to"] for m in out["moves"]}
    if out["moves"] or out["copies"]:
        _chat_refs(owner, moved)
    if tick:
        _tick(owner, state="done", done=total)
    return out


# ── undo ──────────────────────────────────────────────────────────────────

def undo_ops(owner, rows) -> List[Dict[str, Any]]:
    """Reverse file op rows (newest first): moves back, unchanged copies removed."""
    from src.vault import gallery as vault_gallery
    owner = owner or None
    root = vs.owner_root(owner)
    hist = vs._history()
    out = []
    for r in rows:
        item = {"id": f"file:{r['dest']}", "path": r["src"]}
        try:
            src, dest = _abs(root, r["src"]), _abs(root, r["dest"])
        except VaultError:
            out.append({**item, "status": "failed", "message": "Path outside the wiki."})
            continue
        try:
            if r["op"] == "move":
                if not dest.exists() or src.exists():
                    out.append({**item, "status": "conflict", "message": "Moved or replaced since; left as it is."})
                    continue
                src.parent.mkdir(parents=True, exist_ok=True)
                os.replace(dest, src)
                _forget_thumbs(dest)
                if src.is_file():
                    _move_spec(root, r["dest"], r["src"])
                _prune(root, _parent(r["dest"]))
                hist.mark_file_op(owner, r["id"])
                out.append({**item, "status": "restored"})
            elif r["op"] == "copy":
                if not r["hash"]:
                    hist.mark_file_op(owner, r["id"])
                    continue
                if not dest.is_file() or dest.is_symlink() or _sha(dest) != r["hash"]:
                    out.append({**item, "path": r["dest"], "status": "conflict",
                                "message": "Changed or gone since; left as it is."})
                    continue
                dest.unlink()
                _forget_thumbs(dest)
                _prune(root, _parent(r["dest"]))
                hist.mark_file_op(owner, r["id"])
                out.append({**item, "path": r["dest"], "status": "removed"})
        except OSError as exc:
            out.append({**item, "status": "failed", "message": str(exc)})
    vault_gallery.forget_sync(owner)
    return out
