"""Import OKF bundle into ``Inbox/<name>/`` (untrusted)."""
from __future__ import annotations

import posixpath
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote
from core.jsonutil import loads_or

_MD_LINK = re.compile(r"(!?)\[([^\]\n]*)\]\((<[^>\n]+>|[^)\s]+)((?:\s+\"[^\"\n]*\")?)\)")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
LOG_TITLE = "OKF log"


def _is_md(rel: str) -> bool:
    return rel.lower().endswith(".md")


def _stem(rel: str) -> str:
    name = rel.rsplit("/", 1)[-1]
    return name[:-3] if _is_md(name) else name


def bundle_root(entries: List[Tuple[str, bytes]]) -> str:
    """``"top/"`` when bundle in one top folder, else ``""``."""
    rels = [r for r, _d in entries]
    tops = {r.split("/", 1)[0] for r in rels}
    if len(tops) == 1 and all("/" in r for r in rels):
        top = next(iter(tops)) + "/"
        if any(r.lower() == (top + "index.md").lower() for r in rels):
            return top
    return ""


def _fm(data: bytes) -> Tuple[Dict[str, Any], str, bool]:
    from src.vault import store as vs
    fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
    return vs.parse_frontmatter(fm_text), body, fm_text is not None


def detect(entries: List[Tuple[str, bytes]]) -> bool:
    """Import is an OKF bundle?"""
    root = bundle_root(entries)
    files = {r[len(root):]: d for r, d in entries if r.startswith(root)}
    index = next((d for r, d in files.items() if r.lower() == "index.md"), None)
    if index is None:
        return False
    fm, _b, _has = _fm(index)
    if str(fm.get("okf_version") or "").strip():
        return True
    for rel, data in files.items():
        if not _is_md(rel):
            continue
        if b"[[" in data:
            return False
        if _stem(rel).lower() in ("index", "log"):
            continue
        fm, _b, _has = _fm(data)
        if not str(fm.get("type") or "").strip():
            return False
    return True


def _existing_names(owner) -> set:
    """Lower-case page names and aliases in owner's vault."""
    import json
    from core.database import VaultPage
    from src.vault import store as vs
    names = set()
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.aliases), VaultPage.owner, owner).all()
    except Exception:
        rows = []
    finally:
        sess.close()
    for path, aliases in rows:
        names.add(_stem(path).lower())
        try:
            names.update(str(a).lower() for a in loads_or(aliases, []))
        except ValueError:
            pass
    return names


def _okf_slug(text: str) -> str:
    from src.vault.export import okf_slug
    return okf_slug(text)


class _Bundle:
    def __init__(self, owner, entries: List[Tuple[str, bytes]], base: str):
        from src.vault import store as vs
        self.root = bundle_root(entries)
        self.base = base
        self.concepts: Dict[str, Tuple[str, str, Dict[str, Any], str]] = {}
        self.skipped: List[str] = []
        self.others: List[Tuple[str, bytes]] = []
        taken: Dict[str, set] = {}
        for rel, data in entries:
            inner = rel[len(self.root):] if rel.startswith(self.root) else rel
            if not _is_md(inner):
                self.others.append((inner, data))
                continue
            stem = _stem(inner)
            if stem.lower() == "index":
                self.skipped.append(f"{inner} (OKF index, generated)")
                continue
            fm, body, _has = _fm(data)
            segs = [s for s in (vs.safe_filename(p) for p in inner.split("/")[:-1]) if s]
            folder = "/".join([base, *segs])
            title = " ".join(str(fm.get("title") or "").split())
            name = LOG_TITLE if stem.lower() == "log" else vs.safe_filename(title or stem)
            used = taken.setdefault(folder.lower(), set())
            final, n = name, 2
            while final.lower() in used:
                final, n = f"{name} {n}", n + 1
            used.add(final.lower())
            self.concepts[inner] = (folder, final, fm, body)
        self.lower = {k.lower(): k for k in self.concepts}
        stems: Dict[str, int] = {}
        for _f, stem, _fm2, _b in self.concepts.values():
            stems[stem.lower()] = stems.get(stem.lower(), 0) + 1
        existing = _existing_names(owner)
        self.by_name = {k for k, n in stems.items() if n == 1 and k not in existing}
        self.stats = {"links": 0, "unresolved": 0}

    def _target(self, rel: str) -> Optional[str]:
        return rel if rel in self.concepts else self.lower.get(rel.lower())

    def _ref(self, rel: str) -> str:
        folder, stem, _fm2, _b = self.concepts[rel]
        return stem if stem.lower() in self.by_name else f"{folder}/{stem}"

    def _heading(self, rel: str, slug: str) -> Optional[str]:
        for line in self.concepts[rel][3].split("\n"):
            m = _HEADING.match(line)
            if m and _okf_slug(m.group(1)) == slug.lower():
                return m.group(1)
        return None

    def _link(self, here: str, m) -> str:
        bang, text, url, _title = m.group(1), m.group(2), m.group(3), m.group(4)
        raw = url[1:-1] if url.startswith("<") else url
        if _SCHEME.match(raw) or raw.startswith("#"):
            return m.group(0)
        path, _, anchor = raw.partition("#")
        path = unquote(path)
        if not _is_md(path):
            return m.group(0)
        joined = path.lstrip("/") if path.startswith("/") else posixpath.join(posixpath.dirname(here), path)
        norm = posixpath.normpath(joined)
        rel = None if norm.startswith("..") else self._target(norm)
        if rel is None:
            self.stats["unresolved"] += 1
            return m.group(0)
        self.stats["links"] += 1
        ref = self._ref(rel)
        if anchor:
            heading = self._heading(rel, unquote(anchor))
            if heading:
                ref += "#" + heading.replace("|", "-").replace("]", "")
        label = text.replace("|", "-").replace("]", "").strip()
        show = "" if not label or label.lower() == self.concepts[rel][1].lower() else f"|{label}"
        return f"{bang}[[{ref}{show}]]"

    def body(self, here: str, body: str) -> str:
        from src.vault import store as vs
        out, fence = [], False
        for line in body.split("\n"):
            if vs._FENCE.match(line):
                fence = not fence
                out.append(line)
                continue
            if fence or "](" not in line:
                out.append(line)
                continue
            parts = re.split(r"(`[^`\n]*`)", line)
            out.append("".join(p if i % 2 else _MD_LINK.sub(lambda m: self._link(here, m), p)
                               for i, p in enumerate(parts)))
        return "\n".join(out)


def props(fm: Dict[str, Any], *, log: bool = False) -> Dict[str, Any]:
    """Frontmatter for concept: kept keys + summary / okf_type; rest frozen."""
    from src.automations.notebook_jobs import import_props
    out = import_props(fm)
    out["type"] = "log" if log else "reference"
    okf_type = " ".join(str(fm.get("type") or "").split())[:60]
    if okf_type:
        out["okf_type"] = okf_type
    summary = " ".join(str(fm.get("description") or "").split())[:240]
    if summary:
        out["summary"] = summary
    return out


def convert(owner, entries: List[Tuple[str, bytes]], base: str) -> Dict[str, Any]:
    """{pages: [(folder, title, body, props, zip path, frontmatter)], others, skipped, stats}."""
    from src.constants import OKF_VERSION
    b = _Bundle(owner, entries, base)
    pages = []
    for rel, (folder, stem, fm, body) in b.concepts.items():
        pages.append((folder, stem, b.body(rel, body), props(fm, log=_stem(rel).lower() == "log"),
                      b.root + rel, fm))
    root_index = next((d for r, d in entries if r.lower() == (b.root + "index.md").lower()), None)
    version = str(_fm(root_index)[0].get("okf_version") or "").strip() if root_index is not None else ""
    stats = {**b.stats, "concepts": len(pages), "okf_version": version or None,
             "newer_spec": bool(version) and _newer(version, OKF_VERSION)}
    return {"pages": pages, "others": b.others, "skipped": b.skipped, "stats": stats}


def _newer(version: str, known: str) -> bool:
    def parts(v):
        try:
            return tuple(int(x) for x in v.split("."))
        except ValueError:
            return ()
    a, k = parts(version), parts(known)
    return bool(a and k) and a > k
