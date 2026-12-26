"""Wiki export as Obsidian zip or OKF bundle."""
from __future__ import annotations

import io
import json
import os
import re
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from src.vault import store as vs
from src.vault.store import VaultError
from core.jsonutil import loads_or

DEFAULT_INCLUDE = ("wiki",)


def categories() -> Dict[str, Tuple[str, ...]]:
    """Export checkbox -> top-level folders."""
    from src import constants as c
    return {
        "memory": (c.VAULT_MEMORY_FOLDER,),
        "entities": (c.VAULT_ENTITIES_FOLDER,),
        "research": (c.VAULT_RESEARCH_FOLDER,),
        "daily": (c.VAULT_DAILY_FOLDER,),
        "templates": (c.VAULT_TEMPLATES_FOLDER,),
        "manual": (c.VAULT_MANUAL_FOLDER,),
        "skills": (c.VAULT_SKILLS_FOLDER,),
    }


def _category(rel: str, cats: Dict[str, Tuple[str, ...]]) -> str:
    top = rel.split("/", 1)[0] if "/" in rel else ""
    for name, folders in cats.items():
        if top in folders:
            return name
    return "wiki"


def _walk(root: Path) -> Iterator[Tuple[str, Path, os.stat_result]]:
    def walk(dir_path: str, prefix: str):
        try:
            with os.scandir(dir_path) as it:
                entries = [e for e in it if not e.name.startswith(".")]
        except OSError:
            return
        files, dirs = [], []
        for e in entries:
            try:
                if e.is_symlink():
                    continue
                if e.is_dir():
                    dirs.append(e)
                elif e.is_file():
                    files.append(e)
            except OSError:
                continue
        for e in sorted(files, key=lambda e: e.name):
            try:
                st = e.stat()
            except OSError:
                continue
            yield prefix + e.name, Path(e.path), st
        for e in sorted(dirs, key=lambda e: e.name):
            yield from walk(e.path, prefix + e.name + "/")
    yield from walk(str(root), "")


def _tag_match(tags: Iterable[str], want: str) -> bool:
    want = want.lower().lstrip("#")
    for t in tags:
        t = str(t or "").lower().lstrip("#")
        if t == want or t.startswith(want + "/"):
            return True
    return False


def _page_tags(owner) -> Dict[str, List[str]]:
    from core.database import VaultPage
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.tags), VaultPage.owner, owner).all()
    finally:
        sess.close()
    out = {}
    for path, tags in rows:
        try:
            out[path] = loads_or(tags, [])
        except ValueError:
            out[path] = []
    return out


def _resolve_file(target: str, files: Dict[str, Path]) -> Optional[str]:
    """Obsidian shortest-path match among non-page files."""
    target = str(target or "").strip().replace("\\", "/")
    if not target:
        return None
    if target in files:
        return target
    want = os.path.basename(target).lower()
    exact = os.path.basename(target)
    hits = sorted((p for p in files if os.path.basename(p).lower() == want),
                  key=lambda p: (os.path.basename(p) != exact, p.count("/"), len(p), p))
    return hits[0] if hits else None


def _linked(pages, others) -> set:
    """Non-page files ``pages`` embed or link."""
    names = {r: p for r, (p, _s) in others.items()}
    out = set()
    for _rel, path, st in pages:
        if st.st_size > 5_000_000:
            continue
        try:
            body = vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))[1]
        except OSError:
            continue
        for link in vs.parse_links(body):
            hit = _resolve_file(link.get("target", ""), names)
            if hit:
                out.add(hit)
    return out


def plan(owner, *, include: Optional[Iterable[str]] = None, folder: str = "", tag: str = "") -> List[Tuple[str, Path, os.stat_result]]:
    """Export files as (vault path, absolute path, stat)."""
    from src.constants import VAULT_EXPORT_MAX_BYTES
    owner = owner or None
    cats = categories()
    wanted = {str(x).strip().lower() for x in (DEFAULT_INCLUDE if include is None else include) if str(x).strip()}
    unknown = wanted - set(cats) - {"wiki"}
    if unknown:
        raise VaultError(f"Unknown export part: {', '.join(sorted(unknown))}")
    root = vs.owner_root(owner)
    if not root.is_dir():
        return []
    folder = str(folder or "").strip().strip("/")
    if folder:
        froot = vs.confine(root, folder)
        if not froot.is_dir():
            raise VaultError("Folder not found")
        folder = vs.rel_path(root, froot)
    tag = str(tag or "").strip().lstrip("#")
    tags = _page_tags(owner) if tag else {}
    pages: List[Tuple[str, Path, os.stat_result]] = []
    others: Dict[str, Tuple[Path, os.stat_result]] = {}
    for rel, path, st in _walk(root):
        if rel.lower().endswith(".md"):
            if folder:
                if not rel.startswith(folder + "/"):
                    continue
            elif _category(rel, cats) not in wanted:
                continue
            if tag and not _tag_match(tags.get(rel, []), tag):
                continue
            pages.append((rel, path, st))
        else:
            others[rel] = (path, st)
    chosen = list(pages)
    linked = _linked(pages, others)
    if folder or tag:
        picked = set(linked)
        if folder and not tag:
            picked.update(r for r in others if r.startswith(folder + "/"))
    else:
        picked = {r for r in others if _category(r, cats) in wanted} | linked
    chosen += [(r, *others[r]) for r in picked]
    chosen.sort(key=lambda x: x[0])
    chosen = Plan(chosen)
    chosen.refs = doc_refs(owner, chosen)
    total = sum(s.st_size for _r, _p, s in chosen) + sum(s.st_size for _r, _p, s in chosen.refs["files"])
    if total > VAULT_EXPORT_MAX_BYTES:
        raise VaultError(f"The export is too large ({total // 1_000_000} MB; the limit is "
                         f"{VAULT_EXPORT_MAX_BYTES // 1_000_000} MB). Pick a folder or a tag.")
    return chosen


class Plan(list):
    """Export files + ``refs`` (doc: links -> PDFs placed under ``Reference/``)."""
    refs: Dict[str, Any] = {"pdfs": {}, "files": [], "pages": set()}


def doc_refs(owner, files) -> Dict[str, Any]:
    """Library documents the exported pages link with ``doc:``: {pdfs: doc id -> zip path, files: [(zip path,
    path, stat)], pages: page paths to rewrite}. Missing / other owner's / non-PDF documents are left out."""
    from core.database import Document, SessionLocal
    from src import constants as c
    from src.documents import reference
    from src.vault import doc_links
    linking: Dict[str, List[str]] = {}
    for rel, path, st in files:
        if not rel.lower().endswith(".md") or st.st_size > 5_000_000:
            continue
        try:
            body = vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))[1]
        except OSError:
            continue
        for item in doc_links.parse(body):
            linking.setdefault(item["doc_id"], []).append(rel)
    out: Dict[str, Any] = {"pdfs": {}, "files": [], "pages": set()}
    if not linking:
        return out
    taken = {r.lower() for r, _p, _s in files}
    with SessionLocal() as db:
        docs = db.query(Document).filter(Document.id.in_(sorted(linking)), Document.is_active == True).all()  # noqa: E712
        for doc in sorted(docs, key=lambda d: (d.title or "", d.id)):
            if (doc.owner or None) != (owner or None):
                continue
            try:
                found = reference.doc_pdf_path(owner, doc)
                st = os.stat(found) if found else None
            except Exception:
                found, st = None, None
            if not found or st is None:
                continue
            stem = vs.safe_filename(doc.title or "Document")
            rel, n = f"{c.REFERENCE_FOLDER}/{stem}.pdf", 2
            while rel.lower() in taken:
                rel, n = f"{c.REFERENCE_FOLDER}/{stem} {n}.pdf", n + 1
            taken.add(rel.lower())
            out["pdfs"][doc.id] = rel
            out["files"].append((rel, Path(found), st))
            out["pages"].update(linking[doc.id])
    return out


def rewrite_doc_links(text: str, page_rel: str, pdfs: Dict[str, str]) -> str:
    """``(doc:<id>#page=N)`` -> relative path of the exported PDF (``#page=N`` kept); outside fenced code."""
    import posixpath
    from urllib.parse import quote
    from src.vault import doc_links
    here = posixpath.dirname(page_rel)

    def sub(m):
        rel = pdfs.get(m.group(2))
        if not rel:
            return m.group(0)
        target = quote(posixpath.relpath(rel, here or "."), safe="/")
        return f"[{m.group(1)}]({target}" + (f"#page={m.group(3)}" if m.group(3) else "") + ")"
    out, fence = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        elif not fence and "doc:" in line:
            line = doc_links.DOC_LINK.sub(sub, line)
        out.append(line)
    return "\n".join(out)


def _user_today_iso() -> str:
    from core.timefmt import user_today
    return user_today().isoformat()


def archive_name(today: Optional[str] = None) -> str:
    return f"wiki-export-{today or _user_today_iso()}"


class _Sink:
    """Unseekable sink; zip uses data descriptors."""

    def __init__(self):
        self.buf = bytearray()

    def write(self, data) -> int:
        self.buf += data
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


def stream(files: List[Tuple[str, Path, os.stat_result]], top: str) -> Iterator[bytes]:
    """Zip of ``files`` under folder ``top``, as byte chunks.  plan's doc: links -> PDFs."""
    refs = getattr(files, "refs", None) or {"pdfs": {}, "files": [], "pages": set()}

    def entries():
        for rel, path, st in files:
            if rel in refs["pages"]:
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                yield f"{top}/{rel}", rewrite_doc_links(text, rel, refs["pdfs"]).encode("utf-8"), st.st_mtime
            else:
                yield f"{top}/{rel}", path, st.st_mtime
        for rel, path, st in refs["files"]:
            yield f"{top}/{rel}", path, st.st_mtime
    return _zip_stream(entries())


def _zip_stream(entries: Iterable[Tuple[str, Any, float]]) -> Iterator[bytes]:
    """Zip of ``(zip name, Path or bytes, mtime)`` as byte chunks."""
    from src.constants import VAULT_EXPORT_CHUNK_BYTES
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for arcname, source, mtime in entries:
            if isinstance(source, (bytes, bytearray)):
                fh, size = io.BytesIO(bytes(source)), len(source)
            else:
                try:
                    fh = open(source, "rb")
                    size = os.fstat(fh.fileno()).st_size
                except OSError:
                    continue
            with fh:
                info = zipfile.ZipInfo(arcname, date_time=time.localtime(max(mtime or 0, 315532800))[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                with zf.open(info, "w", force_zip64=size > 0x7FFFFFFF) as out:
                    while True:
                        chunk = fh.read(VAULT_EXPORT_CHUNK_BYTES)
                        if not chunk:
                            break
                        out.write(chunk)
                        if len(sink.buf) >= VAULT_EXPORT_CHUNK_BYTES:
                            yield sink.take()
            if sink.buf:
                yield sink.take()
    if sink.buf:
        yield sink.take()


OKF_RESERVED = ("index", "log")
_OKF_STATUS = ("draft", "stable", "deprecated")
_LOG_HEADING = re.compile(r"^## \d{4}-\d{2}-\d{2}$")
_LOG_OPS = {"create": "Creation", "restore": "Restore", "delete": "Deletion"}


def okf_archive_name(today: Optional[str] = None) -> str:
    return f"wiki-okf-{today or _user_today_iso()}"


def _okf_rel(rel: str) -> str:
    """Bundle page path; ``index`` / ``log`` reserved."""
    folder, _, name = rel.rpartition("/")
    stem = name[:-3] if name.lower().endswith(".md") else name
    if stem.lower() in OKF_RESERVED:
        name = f"{stem} (page).md"
    return f"{folder}/{name}" if folder else name


def _okf_url(rel: str) -> str:
    from urllib.parse import quote
    return "/" + quote(rel, safe="/()-_.~!$&'*+,;=:@")


def okf_slug(heading: str) -> str:
    s = re.sub(r"[^\w\s-]", "", str(heading or "").strip().lower())
    return re.sub(r"\s+", "-", s)


def _okf_instant(value: Any, fallback: float) -> str:
    """ISO 8601 with UTC offset."""
    from datetime import datetime, timezone
    dt = None
    if value:
        try:
            dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            dt = None
    if dt is None:
        dt = datetime.fromtimestamp(fallback or 0, tz=timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _one_line(value: Any, limit: int = 240) -> str:
    return " ".join(str(value or "").split())[:limit]


class OkfBundle:
    """OKF view of export plan."""

    def __init__(self, owner, files: List[Tuple[str, Path, os.stat_result]]):
        from src.vault import trust as vault_trust
        self.owner = owner or None
        self.files = files
        self.refs = getattr(files, "refs", None) or {"pdfs": {}, "files": [], "pages": set()}
        self.pages = [(r, p, s) for r, p, s in files if r.lower().endswith(".md")]
        self.others = {r: p for r, p, _s in files if not r.lower().endswith(".md")}
        self.out = {r: _okf_rel(r) for r, _p, _s in self.pages}
        self.meta: Dict[str, Dict[str, Any]] = {}
        hashes: Dict[str, Optional[str]] = {}
        index_rows = []
        for rel, path, _st in self.pages:
            try:
                data = path.read_bytes()
            except OSError:
                data = b""
            fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
            fm = vs.parse_frontmatter(fm_text)
            pid = str(fm.get("id") or "")
            self.meta[rel] = {"fm": fm, "id": pid}
            if pid:
                hashes[pid] = vs._hash(data)
            index_rows.append((rel, rel, vs._as_list(fm.get("aliases"))))
        self.index = vs.PageIndex(index_rows)
        found = vault_trust.levels_from_history(self.owner, hashes) if hashes else {}
        from src.trust import review as trust_review
        checked = trust_review.checked_from_history(self.owner, hashes) if hashes else {}
        authors = trust_review.checked_authors(self.owner, hashes) if checked else {}
        for rel, m in self.meta.items():
            m["level"] = found.get(m["id"]) or vault_trust.UNKNOWN
            m["checked"] = checked.get(m["id"], "") if m["level"] == vault_trust.USER else ""
            m["author"] = authors.get(m["id"], m["level"]) if m["checked"] else m["level"]
        self.stats = {"links": 0, "unresolved": 0}
        self.report = self._check()

    # ── links ─────────────────────────────────────────────────────────────────
    def _link(self, rel: str, match) -> str:
        bang, inner = match.group(1), match.group(2)
        target, heading, alias = vs.split_link(inner)  # Escaped pipe too
        if target.lower().startswith("doc:"):
            return alias or target[4:].strip()
        page = self.index_hit(target, rel) if target else rel
        if page:
            self.stats["links"] += 1
            text = alias or (heading if not target else (os.path.basename(target) + (f" > {heading}" if heading else "")))
            url = _okf_url(self.out[page]) + (f"#{okf_slug(heading)}" if heading else "")
            return f"[{text}]({url})"
        hit = _resolve_file(target, self.others)
        if hit:
            self.stats["links"] += 1
            return f"{bang}[{alias or os.path.basename(hit)}]({_okf_url(hit)})"
        self.stats["unresolved"] += 1
        return alias or (f"{target} > {heading}" if heading else target)

    def index_hit(self, target: str, source: str = "") -> Optional[str]:
        return vs.resolve_target(target, self.index, source)

    def _body(self, rel: str, body: str) -> str:
        out, in_fence = [], False
        for line in body.split("\n"):
            if vs._FENCE.match(line):
                in_fence = not in_fence
                out.append(line)
                continue
            if in_fence or "[[" not in line:
                out.append(line)
                continue
            parts = re.split(r"(`[^`\n]*`)", line)
            out.append("".join(p if i % 2 else vs._LINK_RE.sub(lambda m: self._link(rel, m), p)
                               for i, p in enumerate(parts)))
        return "\n".join(out)

    def _relations(self, rel: str, fm: Dict[str, Any]) -> List[str]:
        lines = []
        for key, value in fm.items():
            if key == "id":
                continue
            for v in value if isinstance(value, list) else [value]:
                if isinstance(v, str) and "[[" in v:
                    lines.append(f"* {key}: {vs._LINK_RE.sub(lambda m: self._link(rel, m), v)}")
        return lines

    # ── one page ──────────────────────────────────────────────────────────────
    def _frontmatter(self, rel: str, st: os.stat_result) -> Dict[str, Any]:
        from src.vault import trust as vault_trust
        m = self.meta[rel]
        fm = dict(m["fm"])
        out: Dict[str, Any] = {"type": str(fm.pop("type", "") or "").strip() or "note"}
        out["title"] = str(fm.pop("title", "") or "").strip() or Path(rel).stem
        summary = _one_line(fm.get("summary"))
        description = _one_line(fm.pop("description", "")) or summary
        if description:
            out["description"] = description
        raw = fm.pop("sources", None)
        sources = [dict(s) for s in raw if isinstance(s, dict) and s.get("resource")] if isinstance(raw, list) else []
        if raw and (not isinstance(raw, list) or len(sources) != len(raw)):
            out["outis_sources"] = raw
        urls = [fm.get("source_url")] + vs._as_list(fm.get("source_urls"))
        for i, url in enumerate(u for u in urls if u):
            if not any(s.get("resource") == url for s in sources):
                sources.append({"id": f"src{i + 1}", "resource": str(url)})
        if sources:
            out["sources"] = sources
        level = m["level"]
        author = m.get("author") or level
        by = (f"human:{self.owner or 'owner'}" if author == vault_trust.USER
              else "process:outis-manual" if author == vault_trust.APP
              else "outis/agent" if author in (vault_trust.AGENT, vault_trust.AGENT_TAINTED)
              else "process:outis")
        out["generated"] = {"by": by, "at": _okf_instant(fm.get("updated") or fm.get("created"), st.st_mtime)}
        status = str(fm.pop("status", "") or "").strip().lower()
        if status in _OKF_STATUS:
            out["status"] = status
        elif status:
            out["outis_status"] = status
            if status == "archived":
                out["status"] = "deprecated"
        from src.vault import stale as vault_stale
        due = vault_stale.due_of(fm)
        if due:
            out["stale_after"] = _okf_instant(due, st.st_mtime)
        fm.pop("verified", None)
        if m.get("checked"):
            out["verified"] = [{"by": f"human:{self.owner or 'owner'}",
                                "at": _okf_instant(m["checked"], st.st_mtime)}]
        if not vault_trust.is_trusted(level):
            out["outis_trust"] = vault_trust.label(level).strip("[]")
        else:
            fm.pop("trust", None)
        for key, value in fm.items():
            out.setdefault(key, value)
        return out

    def page(self, rel: str, path: Path, st: os.stat_result) -> bytes:
        import yaml
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        body = vs.split_frontmatter(text)[1]
        fm = self._frontmatter(rel, st)
        body = self._body(rel, body).rstrip("\n")
        if rel in self.refs["pages"]:
            body = rewrite_doc_links(body, self.out[rel], self.refs["pdfs"])
        rels = self._relations(rel, self.meta[rel]["fm"])
        if rels:
            body += "\n\n# Relations\n\n" + "\n".join(rels)
        head = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, default_flow_style=False, width=1000)
        return f"---\n{head}---\n{body}\n".encode("utf-8")

    # ── index.md / log.md ─────────────────────────────────────────────────────
    def indexes(self) -> Dict[str, bytes]:
        from src.constants import OKF_VERSION
        dirs: Dict[str, Dict[str, list]] = {"": {"pages": [], "dirs": []}}
        for rel, _p, _s in self.pages:
            out = self.out[rel]
            parts = out.split("/")[:-1]
            for i in range(len(parts)):
                parent, child = "/".join(parts[:i]), "/".join(parts[:i + 1])
                dirs.setdefault(parent, {"pages": [], "dirs": []})
                if child not in dirs:
                    dirs[child] = {"pages": [], "dirs": []}
                    dirs[parent]["dirs"].append(child)
            dirs.setdefault("/".join(parts), {"pages": [], "dirs": []})["pages"].append(rel)
        result = {}
        for d, entry in dirs.items():
            lines = [f'---\nokf_version: "{OKF_VERSION}"\n---'] if d == "" else []
            lines.append(f"# {d.rsplit('/', 1)[-1] if d else 'Wiki'}\n")
            for rel in sorted(entry["pages"], key=lambda r: self.out[r].lower()):
                fm = self.meta[rel]["fm"]
                title = _one_line(fm.get("title")) or Path(rel).stem
                desc = _one_line(fm.get("description") or fm.get("summary"), 200)
                lines.append(f"* [{title}]({_okf_url(self.out[rel])})" + (f" - {desc}" if desc else ""))
            if entry["dirs"]:
                lines.append("\n# Folders\n")
                lines += [f"* [{c.rsplit('/', 1)[-1]}]({_okf_url(c + '/index.md')})" for c in sorted(entry["dirs"])]
            result[f"{d}/index.md" if d else "index.md"] = ("\n".join(lines) + "\n").encode("utf-8")
        return result

    def log(self) -> Optional[bytes]:
        from src.vault import history as vault_history
        from src.constants import OKF_LOG_DAYS
        by_id = {m["id"]: rel for rel, m in self.meta.items() if m["id"]}
        dirs = {os.path.dirname(r) for r in self.out}
        since = time.time() - OKF_LOG_DAYS * 86400
        try:
            with vault_history._db() as conn:
                rows = conn.execute(
                    "SELECT page_id, path, ts, op FROM vault_versions WHERE owner_dir=? AND ts>=? "
                    "AND op IN ('create','restore','delete') ORDER BY ts DESC, id DESC LIMIT 2000",
                    (vs.owner_dir_name(self.owner), since)).fetchall()
        except Exception:
            return None
        days: Dict[str, List[str]] = {}
        for row in rows:
            rel = by_id.get(row["page_id"])
            word = _LOG_OPS[row["op"]]
            if rel and row["op"] != "delete":
                fm = self.meta[rel]["fm"]
                line = f"* **{word}** [{_one_line(fm.get('title')) or Path(rel).stem}]({_okf_url(self.out[rel])})"
            elif row["op"] == "delete" and not rel and row["path"] and os.path.dirname(row["path"]) in dirs:
                line = f"* **{word}** {Path(row['path']).stem} (was {row['path']})"
            else:
                continue
            day = time.strftime("%Y-%m-%d", time.gmtime(row["ts"]))
            if line not in days.setdefault(day, []):
                days[day].append(line)
        if not days:
            return None
        return ("\n\n".join(f"## {d}\n\n" + "\n".join(lines) for d, lines in days.items()) + "\n").encode("utf-8")

    def entries(self, top: str) -> Iterator[Tuple[str, Any, float]]:
        now = time.time()
        for rel, path, st in self.files:
            if rel.lower().endswith(".md"):
                yield f"{top}/{self.out[rel]}", self.page(rel, path, st), st.st_mtime
            else:
                yield f"{top}/{rel}", path, st.st_mtime
        for rel, path, st in self.refs["files"]:
            yield f"{top}/{rel}", path, st.st_mtime
        for name, data in self.indexes().items():
            yield f"{top}/{name}", data, now
        log = self.log()
        if log:
            yield f"{top}/log.md", log, now
        yield "okf-report.json", json.dumps(self.report, indent=2).encode("utf-8"), now

    # ── §11 ───────────────────────────────────────────────────────────────────
    def _check(self) -> Dict[str, Any]:
        from src.vault import trust as vault_trust
        from src.constants import OKF_VERSION
        problems: List[str] = []
        self.stats = {"links": 0, "unresolved": 0}
        for rel, path, st in self.pages:
            fm_text, _b = vs.split_frontmatter(self.page(rel, path, st).decode("utf-8"))
            fm = vs.parse_frontmatter(fm_text)
            if not fm_text or not isinstance(fm, dict) or not str(fm.get("type") or "").strip():
                problems.append(f"{self.out[rel]}: frontmatter missing or without type")
        links = dict(self.stats)
        for name, data in self.indexes().items():
            fm_text, _b = vs.split_frontmatter(data.decode("utf-8"))
            if fm_text and (name != "index.md" or set(vs.parse_frontmatter(fm_text)) != {"okf_version"}):
                problems.append(f"{name}: an index carries frontmatter")
        log = self.log()
        if log:
            for line in log.decode("utf-8").split("\n"):
                if line.startswith("#") and not _LOG_HEADING.match(line):
                    problems.append(f"log.md: heading {line!r} is not ## YYYY-MM-DD")
        renamed = sorted(self.out[r] for r in self.out if self.out[r] != r)
        return {"okf_version": OKF_VERSION, "concepts": len(self.pages),
                "files": len(self.others) + len(self.refs["files"]),
                "links": links["links"], "unresolved_links": links["unresolved"], "renamed": renamed,
                "untrusted": sum(1 for m in self.meta.values() if not vault_trust.is_trusted(m["level"])),
                "log": bool(log), "problems": problems[:50], "conformant": not problems}


def okf_report_line(report: Dict[str, Any]) -> str:
    """One line for toast / tool result."""
    bits = [f"{report['concepts']} pages", f"{report['links']} links"]
    if report.get("unresolved_links"):
        bits.append(f"{report['unresolved_links']} unresolved (plain text)")
    if report.get("renamed"):
        bits.append(f"{len(report['renamed'])} renamed (index/log are reserved)")
    if report.get("untrusted"):
        bits.append(f"{report['untrusted']} marked outis_trust untrusted")
    bits.append("OKF conformant" if report.get("conformant") else f"{len(report['problems'])} OKF conformance problems")
    return ", ".join(bits)


def okf_stream(bundle: OkfBundle, top: str) -> Iterator[bytes]:
    return _zip_stream(bundle.entries(top))
