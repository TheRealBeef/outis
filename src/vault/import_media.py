"""Wiki import of images / attached files: placement and link rewrite (zip path -> wiki path)."""
from __future__ import annotations

import hashlib
import os
import posixpath
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, unquote

from src.vault import store as vs
from src.vault.media_folder_move import _MD_LINK, _WIKI_LINK, _rewrite_urls

_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def exts() -> frozenset:
    """Every wiki file type (src/vault/file_types.py) except text pages (.txt imports as a page)."""
    from src.vault import file_types
    return frozenset(file_types.all_types()) - {".txt"}


def is_import_file(name: str) -> bool:
    return os.path.splitext(str(name or ""))[1].lower() in exts()


def max_bytes(name: str) -> int:
    from src.vault.gallery import _max_bytes
    return _max_bytes(name)


def vault_files(root: Path) -> set:
    """Owner's media / attachment vault paths."""
    out = set()
    if not root.is_dir():
        return out
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d))]
        for f in files:
            if not f.startswith(".") and is_import_file(f) and not os.path.islink(os.path.join(dirpath, f)):
                out.add(vs.rel_path(root, Path(dirpath) / f))
    return out


def _sha(path: Path) -> Optional[str]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def place(root: Path, rel: str, data: bytes, *, taken: List[Path]) -> Tuple[str, bool]:
    """Write ``data`` at vault path ``rel`` (clash: same bytes reused, else free name). (vault path, renamed)."""
    from src.vault import file_types
    from src.vault.gallery import _spec_rel, _write_bytes
    file_types.check(rel, data)
    dest = vs.confine(root, rel)
    if dest.exists() and dest.is_file() and not dest.is_symlink() \
            and _sha(dest) == hashlib.sha256(data).hexdigest():
        return vs.rel_path(root, dest), False
    want = dest
    if vs.case_taken(dest) or str(dest).casefold() in {str(t).casefold() for t in taken}:
        dest = vs._unique(dest, taken=taken)
    n = 2
    while (root / _spec_rel(vs.rel_path(root, dest))).exists():
        dest = vs._unique(want.with_name(f"{want.stem} {n}{want.suffix}"), taken=taken)
        n += 1
    vs.confine(root, vs.rel_path(root, dest))
    taken.append(dest)
    _write_bytes(dest, data)
    return vs.rel_path(root, dest), dest != want


def target_rel(segs: Iterable[str]) -> str:
    """Zip path parts -> safe vault path parts (extension kept)."""
    out = []
    parts = [s for s in segs if s]
    for i, s in enumerate(parts):
        if i == len(parts) - 1:
            stem, ext = os.path.splitext(s)
            out.append(vs.safe_filename(stem) + ext.lower())
        else:
            out.append(vs.safe_filename(s))
    return "/".join(out)


def _resolve(target: str, files) -> Optional[str]:
    from src.vault.gallery import resolve_image
    return resolve_image(target, files)


def _shown(target: str, files) -> Optional[str]:
    """Which of ``files`` the wiki shows for ``target`` (``extras.find_file`` rule: exact path, else shortest)."""
    t = str(target or "").strip().replace("\\", "/")
    if "/" in t and t in files:
        return t
    want = os.path.basename(t).lower()
    hits = sorted((p for p in files if os.path.basename(p).lower() == want), key=lambda p: (p.count("/"), len(p), p))
    return hits[0] if hits else None


def find(target: str, page_rel: str, zip_files, *, root_first: bool) -> Optional[str]:
    """Zip file ``target`` names, written in page ``page_rel``: as path (page folder / zip root), then by name."""
    raw = str(target or "").strip().replace("\\", "/")
    forms = [f for f in dict.fromkeys((raw, unquote(raw))) if f]
    for form in forms:
        rooted = posixpath.normpath(form.lstrip("/"))
        local = rooted if form.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(page_rel), form))
        for cand in ((rooted, local) if root_first else (local, rooted)):
            if cand in zip_files:
                return cand
    for form in forms:
        hit = _resolve(form, zip_files)
        if hit:
            return hit
    return None


def rewrite(text: str, page_rel: str, mapping: Dict[str, str], after, *, root_first: bool) -> str:
    """Links in ``text`` (page at zip path ``page_rel``) to imported files repointed. ``mapping`` = zip path ->
    vault path; ``after`` = vault files once imported."""
    if not mapping:
        return text
    text = _rewrite_urls(text, mapping)

    def wiki(m):
        target = m.group(2).strip()
        if not is_import_file(unquote(target)):
            return m.group(0)
        hit = find(target, page_rel, mapping, root_first=True)
        if hit is None:
            return m.group(0)
        new = mapping[hit]
        if _shown(target, after) == new:
            return m.group(0)
        name = os.path.basename(new)
        return m.group(1) + (name if _shown(name, after) == new else new)

    def md(m):
        angle, raw = m.group(2), m.group(3)
        target = angle if angle is not None else raw
        if _SCHEME.match(target) or target.startswith("#") or not is_import_file(unquote(target)):
            return m.group(0)
        hit = find(target, page_rel, mapping, root_first=root_first)
        if hit is None or unquote(target) == mapping[hit]:
            return m.group(0)
        new = mapping[hit]
        if angle is not None:
            rep = f"<{new}>"
        else:
            rep = quote(new) if ("%" in raw or re.search(r"[\s%()<>]", new)) else new
        return m.group(1) + rep + m.group(4)

    text = _WIKI_LINK.sub(wiki, text)
    return _MD_LINK.sub(md, text)


def _split_fragment(target: str) -> Tuple[str, Optional[int]]:
    """``x.pdf#page=3`` -> (``x.pdf``, 3); other fragments dropped."""
    base, _, frag = str(target or "").partition("#")
    m = re.fullmatch(r"page=(\d{1,5})", frag.strip())
    return base, (int(m.group(1)) if m else None)


def _is_pdf(target: str) -> bool:
    return unquote(str(target or "")).lower().endswith(".pdf")


_WIKI_FULL = re.compile(r"!?\[\[([^\[\]\n]+)\]\]")


def linked_pdfs(text: str, page_rel: str, zip_files, *, root_first: bool) -> set:
    """Zip PDFs page ``text`` (at zip path ``page_rel``) links, as md links or wiki links."""
    out = set()
    for m in _MD_LINK.finditer(text or ""):
        target = m.group(2) if m.group(2) is not None else m.group(3)
        base, _page = _split_fragment(target)
        if _SCHEME.match(base) or not _is_pdf(base):
            continue
        hit = find(base, page_rel, zip_files, root_first=root_first)
        if hit:
            out.add(hit)
    for m in _WIKI_FULL.finditer(text or ""):
        base = vs.split_link(m.group(1))[0]
        if _is_pdf(base):
            hit = find(base, page_rel, zip_files, root_first=True)
            if hit:
                out.add(hit)
    return out


def rewrite_doc_links(text: str, page_rel: str, docs: Dict[str, str], *, root_first: bool) -> str:
    """Links to imported reference PDFs -> ``[label](doc:<id>#page=N)``. ``docs`` = zip path -> doc id."""
    if not docs:
        return text
    from src.vault import doc_links

    def md(m):
        label, target = m.group(1), (m.group(2) if m.group(2) is not None else m.group(3))
        base, page = _split_fragment(target)
        if _SCHEME.match(base) or not _is_pdf(base):
            return m.group(0)
        hit = find(base, page_rel, docs, root_first=root_first)
        if hit is None:
            return m.group(0)
        return doc_links.link(label, docs[hit], page)

    def wiki(m):
        target, heading, alias = vs.split_link(m.group(1))
        if not _is_pdf(target):
            return m.group(0)
        hit = find(target, page_rel, docs, root_first=True)
        if hit is None:
            return m.group(0)
        _b, page = _split_fragment("#" + heading) if heading else ("", None)
        label = alias or os.path.splitext(os.path.basename(unquote(target)))[0]
        return doc_links.link(label, docs[hit], page)

    text = _MD_WITH_LABEL.sub(md, text)
    return _WIKI_FULL.sub(wiki, text)


_MD_WITH_LABEL = re.compile(r"!?\[([^\]\n]*)\]\((?:<([^>\n]+)>|([^)\s]+))(?:\s+\"[^\"\n]*\")?\)")
