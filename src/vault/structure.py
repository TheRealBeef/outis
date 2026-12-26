"""Wiki folder structure: structural overview (Restructure lead's scoping input, ``find_wiki overview``),
folder moves, folder notes."""
from __future__ import annotations

import logging
import os
import re
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.vault import store as vs
from src.vault.store import VaultError
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

NOTE_KEYS = ("purpose", "filing")
NOTE_TYPE = "folder"
_NOTE_MAX = 300
_LINK = re.compile(r"(!?\[\[)([^\[\]|#\n]+?)(\.md)?(?=[#|\]]|\\\|)", re.IGNORECASE)

INTERNAL_ROLES = {
    "Memory": "one-line memory atoms (Memory/Facts.md)",
    "Entities": "people, organisations, places, services and the other entity kinds",
    "Profile": "user page, Rules page, project pages",
    "Skills": "skills (Skills window)",
    "Manual": "the app manual (read-only)",
    "Templates": "page templates",
    "Research": "Research panel mirrors",
    "Daily": "daily notes",
    "Plans": "chat plans",
}


class StructureError(VaultError):
    """Structure change refused (message shown to user)."""


_FIXED_GUARD: ContextVar[bool] = ContextVar("wiki_fixed_guard", default=False)


def restructure_chat(owner, session_id: Optional[str]) -> bool:
    """Chat belongs to the owner's Wiki structure project (lead, workers, members)."""
    if not session_id:
        return False
    from src.constants import PROJECT_KIND_WIKI_STRUCTURE
    from src.projects import store as projects
    info = projects.project_of_session(session_id, owner or None)
    return bool(info and info.get("kind") == PROJECT_KIND_WIKI_STRUCTURE)


def guard_fixed(on: bool):
    """Turn the fixed-folder guard on for this call; returns the reset token."""
    return _FIXED_GUARD.set(bool(on))


def unguard_fixed(token) -> None:
    _FIXED_GUARD.reset(token)


def fixed_folder(path: Any) -> str:
    """Fixed internal folder ``path`` lies in ('' = none)."""
    from src.constants import WIKI_FIXED_FOLDERS
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p.strip() not in ("", ".")]
    top = parts[0].strip() if len(parts) > 1 or (parts and not parts[0].lower().endswith(".md")) else ""
    return next((f for f in WIKI_FIXED_FOLDERS if top and f.lower() == top.lower()), "")


def refuse_fixed(path: Any, op: str) -> None:
    """In a restructure run: ``op`` on or into a fixed internal folder is refused."""
    if not _FIXED_GUARD.get():
        return
    hit = fixed_folder(path)
    if hit:
        raise StructureError(f"{hit}/ is an internal folder: a restructure keeps its pages where they are "
                             f"({op} refused).")


# ── folder rules ──────────────────────────────────────────────────────────

def internal_folders() -> Tuple[str, ...]:
    from src.constants import VAULT_INTERNAL_FOLDERS
    return tuple(VAULT_INTERNAL_FOLDERS)


def page_move_refused() -> Tuple[str, ...]:
    """Top folders a tree move doesn't put pages into (the app files there); Templates/, Daily/ take them."""
    from src.constants import VAULT_DAILY_FOLDER, VAULT_TEMPLATES_FOLDER
    return tuple(f for f in internal_folders() if f not in (VAULT_TEMPLATES_FOLDER, VAULT_DAILY_FOLDER))


def refuse_page_into(src_rel: Optional[str], folder: Optional[str]) -> None:
    """A page moved by hand into an app folder (Memory/, Entities/, Profile/, Skills/, ...) is refused; moves
    inside the folder it already sits in and Manual/Notes/ stay allowed."""
    if folder is None:
        return
    dest = str(folder or "").strip().strip("/")
    top = _top(dest).lower()
    if not top or top not in {f.lower() for f in page_move_refused()}:
        return
    if src_rel is not None and _top(src_rel).lower() == top:
        return
    from src.vault.manual import installer as manual_installer
    if manual_installer.in_notes(dest + "/x.md"):
        return
    raise StructureError(f"{_top(dest)}/ is filed by the app; pages aren't moved into it by hand.")


def _top(path: str) -> str:
    return str(path or "").strip("/").split("/", 1)[0]


def is_internal(path: str) -> bool:
    """``path`` is or lies inside internal folder."""
    top = _top(path).lower()
    return bool(top) and top in {f.lower() for f in internal_folders()}


def in_formats(path: str) -> bool:
    """``path`` is or lies inside a Formats folder: top ``Formats/`` or a project's ``<spot>/Formats/`` (any folder
    of that name). Organise / Restructure / tidy leave them alone."""
    from src.constants import FORMATS_PROJECT_SUBFOLDER, VAULT_FORMATS_FOLDER
    segs = [s for s in str(path or "").replace("\\", "/").strip("/").split("/") if s]
    if segs and segs[-1].lower().endswith(".md"):
        segs = segs[:-1]
    names = {VAULT_FORMATS_FOLDER.casefold(), FORMATS_PROJECT_SUBFOLDER.casefold()}
    return any(s.casefold() in names for s in segs)


def app_kept(path: str) -> bool:
    """Internal folder or any Formats folder: never re-filed, merged or moved by Organise."""
    return is_internal(path) or in_formats(path)


def _app_top() -> set:
    from src.vault import trash as vault_trash
    return {f.lower() for f in vault_trash._protected_top()}


def clean_folder(path: Any) -> str:
    """Typed folder path: slashes trimmed, each part safe."""
    parts = [p.strip() for p in str(path or "").replace("\\", "/").split("/")]
    parts = [p for p in parts if p]
    out = []
    for p in parts:
        name = vs.safe_filename(p)
        if name != p or p.startswith(".") or p == "..":
            raise StructureError(f"\"{p}\" is not a usable folder name.")
        out.append(name)
    if not out:
        raise StructureError("Name the folder.")
    return "/".join(out)


def note_rel(folder: str) -> str:
    """Folder note vault path: ``<Folder>/<Name>.md``."""
    folder = folder.strip("/")
    return f"{folder}/{folder.rsplit('/', 1)[-1]}.md"


def _check_movable(src: str, dest: str, folders: set) -> None:
    from src.vault.manual import installer as manual_installer
    for p in (src, dest):
        if manual_installer.in_manual(p + "/") or _top(p).lower() == manual_installer.folder().lower():
            raise StructureError("The Manual folder is read-only; it stays where it ships.")
        if is_internal(p):
            raise StructureError(f"{_top(p)}/ is an internal folder; the app keeps its name and contents.")
        if in_formats(p):
            raise StructureError(f"{p}/ holds writing guides; the app keeps its name and contents.")
    if "/" not in src and src.lower() in _app_top():
        raise StructureError(f"{src}/ is one of the app's own folders; it keeps its name.")
    if src.lower() not in {f.lower() for f in folders}:
        raise StructureError(f"No folder {src}/ in the wiki.")
    if dest == src:
        raise StructureError(f"{src}/ is already there.")
    if dest.lower() == src.lower():
        return
    if (dest + "/").lower().startswith((src + "/").lower()):
        raise StructureError(f"{src}/ can't move into itself.")
    twin = next((f for f in sorted(folders) if f.lower() == dest.lower()), None)
    if twin:
        raise StructureError(f"A folder {twin}/ exists already"
                             + (" (only the case differs)" if twin != dest else "") + "; pick another name.")


# ── reading ───────────────────────────────────────────────────────────────

def _walk_folders(root: Path) -> set:
    out = set()
    if not root.is_dir():
        return out
    for dirpath, dirs, _files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d))]
        rel = Path(dirpath).relative_to(root).as_posix()
        if rel != ".":
            out.add(rel)
    return out


def empty_folders(owner, folder: str = "") -> List[str]:
    """Names of the folders directly in ``folder`` with no file at any depth (app-owned ones left out)."""
    from src.vault import trash as vault_trash
    root = vs.owner_root(owner or None)
    rel = str(folder or "").strip().strip("/")
    try:
        base = vs.confine(root, rel) if rel else root
        names = sorted(d.name for d in base.iterdir() if d.is_dir() and not d.is_symlink() and not d.name.startswith("."))
    except (OSError, vs.VaultError):
        return []
    app = {f.lower() for f in vault_trash._protected_top()} if not rel else set()
    return [n for n in names if n.lower() not in app and not vault_trash.has_files(base / n)]


def _pages_by_path(owner) -> Dict[str, Any]:
    from core.database import VaultPage
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()
        return {p.path: {"id": p.id, "fm": loads_or(p.frontmatter, {}), "tags": loads_or(p.tags, [])}
                for p in rows}
    finally:
        sess.close()


def folder_note(pages: Dict[str, Any], folder: str) -> Optional[Dict[str, Any]]:
    """Folder note of ``folder`` from index snapshot, or None."""
    page = pages.get(note_rel(folder))
    if page is None:
        return None
    fm = page["fm"]
    return {"path": note_rel(folder), "id": page["id"],
            **{k: " ".join(str(fm.get(k) or "").split())[:_NOTE_MAX] for k in NOTE_KEYS}}


def _in(path: str, folder: str) -> bool:
    return not folder or path == folder or path.startswith(folder + "/")


def overview(owner) -> Dict[str, Any]:
    """Structural map of the wiki (no page text): folders with page counts, MOCs, most-linked pages and the
    folders they link to, root pages, Inbox, fixed internal folders, lint counts. The Restructure lead's
    scoping input and ``find_wiki overview``."""
    from core.database import VaultLink, VaultPage
    from src.constants import (VAULT_INBOX_FOLDER, VAULT_TRASH_FOLDER, WIKI_FIXED_FOLDERS,
                               WIKI_OVERVIEW_TOP_PAGES)
    from src.vault import maintenance as vault_maintenance, moc as vault_moc, trust as vault_trust
    owner = owner or None
    root = vs.owner_root(owner, create=True)
    on_disk = _walk_folders(root)
    sess = vs._default_session()
    try:
        rows = [p for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()
                if not _in(p.path, VAULT_TRASH_FOLDER)]
        links = vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target_id), VaultLink.owner, owner).all()
        levels = vault_trust.page_levels(sess, owner, rows)
    finally:
        sess.close()
    fixed = {f.lower() for f in WIKI_FIXED_FOLDERS}
    by_id = {p.id: p for p in rows}
    from src.vault import uses as vault_uses
    used = vault_uses.used_pages(owner)
    inbound: Dict[str, int] = {}
    for src, tgt in links:
        if tgt and tgt != src and tgt in by_id:
            inbound[tgt] = inbound.get(tgt, 0) + 1

    def folder_of(path: str) -> str:
        return path.rsplit("/", 1)[0] if "/" in path else ""

    from src.vault import attachments as vault_attachments
    rows = [p for p in rows if not vault_attachments.in_area(p.path)]
    folders: Dict[str, Dict[str, Any]] = {}
    for f in on_disk | {folder_of(p.path) for p in rows if "/" in p.path}:
        if f.split("/", 1)[0].lower() in fixed or f.startswith(".") or vault_attachments.is_area(f) \
                or in_formats(f):
            continue
        folders[f] = {"path": f, "pages": 0, "total": 0, "untrusted": 0, "unused": 0, "unconfirmed": 0, "mocs": [], "top": [],
                      "links_to": {}}
    for p in rows:
        top = p.path.split("/", 1)[0].lower() if "/" in p.path else ""
        if top in fixed:
            continue
        here = folder_of(p.path)
        trusted = vault_trust.is_trusted(levels.get(p.id, vault_trust.UNKNOWN))
        f = here
        while f:
            if f in folders:
                folders[f]["total"] += 1
            f = folder_of(f)
        if here in folders:
            row = folders[here]
            row["pages"] += 1
            row["untrusted"] += 0 if trusted else 1
            row["unused"] += 1 if used is not None and p.id not in used else 0
            row["unconfirmed"] += int(getattr(p, "unconfirmed", 0) or 0)
            try:
                fm = loads_or(p.frontmatter, {})
            except ValueError:
                fm = {}
            if vault_moc.is_moc(fm):
                row["mocs"].append(Path(p.path).stem)
    for src, tgt in links:
        a, b = by_id.get(src), by_id.get(tgt) if tgt else None
        if a is None or b is None:
            continue
        fa, fb = folder_of(a.path), folder_of(b.path)
        if fa in folders and fb != fa:
            key = fb or "(top level)"
            folders[fa]["links_to"][key] = folders[fa]["links_to"].get(key, 0) + 1
    in_folder: Dict[str, list] = {}
    for p in rows:
        in_folder.setdefault(folder_of(p.path), []).append(p)
    for f, row in folders.items():
        pages = list(in_folder.get(f, ()))
        pages.sort(key=lambda p: (-inbound.get(p.id, 0), p.path.lower()))
        row["top"] = [{"title": Path(p.path).stem, "links": inbound.get(p.id, 0),
                       "trusted": vault_trust.is_trusted(levels.get(p.id, vault_trust.UNKNOWN))}
                      for p in pages[:WIKI_OVERVIEW_TOP_PAGES] if inbound.get(p.id)]
        row["links_to"] = [{"folder": k, "links": n} for k, n in
                           sorted(row["links_to"].items(), key=lambda kv: (-kv[1], kv[0].lower()))[:WIKI_OVERVIEW_TOP_PAGES]]
        row["inbox"] = _in(f, VAULT_INBOX_FOLDER)
    root_pages = sorted((p for p in rows if "/" not in p.path), key=lambda p: p.path.lower())
    inbox = [p for p in rows if _in(p.path, VAULT_INBOX_FOLDER)]
    report = vault_maintenance.lint(owner, "")
    fx = report["findings"]
    lint = {"broken": len(fx.get("broken_links") or []), "retarget_pairs": len(fx.get("retarget_pairs") or []),
            "alias_only": len(fx.get("alias_only") or []), "missing_files": len(fx.get("missing_files") or []),
            "orphans": len(fx.get("orphans") or []), "duplicates": len(fx.get("duplicate_titles") or [])
            + int(fx.get("near_duplicates_total") or len(fx.get("near_duplicates") or [])), "unwritten": len(fx.get("unwritten_links") or []),
            "case_duplicates": [list(g) for g in fx.get("case_duplicates") or []]
            + [[f"{x}/" for x in g] for g in fx.get("case_folders") or []],
            "pages": report.get("pages", 0), "clipped": bool(report.get("clipped"))}
    fixed_rows = []
    tops: Dict[str, int] = {}
    for p in rows:
        if "/" in p.path:
            top = p.path.split("/", 1)[0]
            tops[top] = tops.get(top, 0) + 1
    for name in WIKI_FIXED_FOLDERS:
        n = sum(1 for p in rows if _in(p.path, name)) if "/" in name else tops.get(name, 0)
        if n or name.lower() in {f.split("/", 1)[0].lower() for f in on_disk}:
            fixed_rows.append({"name": name, "role": INTERNAL_ROLES.get(name, ""), "pages": n})
    return {
        "folders": sorted(folders.values(), key=lambda r: (not r["inbox"], r["path"].lower())),
        "root_pages": [Path(p.path).stem for p in root_pages],
        "root_untrusted": sum(1 for p in root_pages
                              if not vault_trust.is_trusted(levels.get(p.id, vault_trust.UNKNOWN))),
        "inbox": {"folder": VAULT_INBOX_FOLDER, "pages": len(inbox),
                  "untrusted": sum(1 for p in inbox if not vault_trust.is_trusted(levels.get(p.id, vault_trust.UNKNOWN)))},
        "fixed": fixed_rows,
        "lint": lint,
        "pages": sum(1 for p in rows if (p.path.split("/", 1)[0].lower() if "/" in p.path else "") not in fixed),
        "usage": used is not None,
    }


def overview_text(owner) -> Tuple[str, bool]:
    """``overview`` as lines for the agent (untrusted titles neutralized), and whether every page named is
    trusted."""
    from src.constants import WIKI_OVERVIEW_MAX_CHARS
    from src.trust.prompt_security import neutralize_text
    ov = overview(owner)
    n = lambda t: neutralize_text(str(t), untrusted=True)  # noqa: E731
    lines = [f"Wiki structure: {ov['pages']} ordinary pages in {len(ov['folders'])} folders. "
             f"Inbox/: {ov['inbox']['pages']} page(s) to file ({ov['inbox']['untrusted']} untrusted: they stay)."]
    lines.append("Fixed (never moved, merged or deleted): " + ", ".join(
        f"{f['name']}/ ({f['pages']}; {f['role']})" if f["role"] else f"{f['name']}/ ({f['pages']})" for f in ov["fixed"]))
    lint = ov["lint"]
    lines.append(f"Lint: {lint['broken']} broken link(s), {lint['retarget_pairs']} retarget pair(s), "
                 f"{lint['alias_only']} alias-only link(s), {lint['missing_files']} missing file(s), "
                 f"{lint['orphans']} orphan(s), {lint['duplicates']} duplicate group(s)"
                 + (" (first pages only)" if lint["clipped"] else "") + "; details: organise_wiki lint.")
    if lint["case_duplicates"]:
        lines.append("Case-only duplicates (merge each pair: write_wiki merge path=<one> into=<other>): "
                     + "; ".join(" and ".join(n(x) for x in g) for g in lint["case_duplicates"][:20]))
    if ov["root_pages"]:
        lines.append(f"Top-level pages ({len(ov['root_pages'])}): " + ", ".join(n(t) for t in ov["root_pages"][:40])
                     + (" ..." if len(ov["root_pages"]) > 40 else ""))
    from src.constants import KNOWLEDGE_USES_KEEP_DAYS
    lines.append("Folders (pages here / with subfolders; MOC; most-linked pages; links out to"
                 + (f"; unused = pages here no chat used in {KNOWLEDGE_USES_KEEP_DAYS} days, a hint only: long-term "
                    f"knowledge stays" if ov["usage"] else "")
                 + "):")
    for f in ov["folders"]:
        bits = [f"- {n(f['path'])}/ {f['pages']}/{f['total']}"]
        if f["untrusted"]:
            bits.append(f"{f['untrusted']} untrusted")
        if ov["usage"] and f["unused"]:
            bits.append(f"{f['unused']} unused")
        if f.get("unconfirmed"):
            bits.append(f"{f['unconfirmed']} unconfirmed claim(s)")
        bits.append("MOC: " + ", ".join(n(m) for m in f["mocs"]) if f["mocs"] else "no MOC")
        if f["top"]:
            bits.append("top: " + ", ".join(f"{n(t['title'])} ({t['links']})" for t in f["top"]))
        if f["links_to"]:
            bits.append("links to: " + ", ".join(f"{n(t['folder'])} {t['links']}" for t in f["links_to"]))
        lines.append(" · ".join(bits))
    text = "\n".join(lines)
    if len(text) > WIKI_OVERVIEW_MAX_CHARS:
        text = text[:WIKI_OVERVIEW_MAX_CHARS].rsplit("\n", 1)[0] + "\n(clipped; map with folder for one area)"
    return text, not any(f["untrusted"] for f in ov["folders"]) and not ov["root_untrusted"]


def snapshot(owner) -> List[Dict[str, Any]]:
    """Current ordinary folders with page counts (a brief proposal's "before")."""
    return [{"path": f["path"], "pages": f["pages"], "moc": bool(f["mocs"])} for f in overview(owner)["folders"]]


def snapshot_pages(owner) -> Tuple[List[str], List[str]]:
    """Ordinary page paths and folders (also empty ones): a Restructure proposal's input (``proposal_tree``)."""
    from core.database import VaultPage
    from src.constants import VAULT_TRASH_FOLDER, WIKI_FIXED_FOLDERS
    owner = owner or None
    fixed = {f.lower() for f in WIKI_FIXED_FOLDERS}

    from src.vault import attachments as vault_attachments

    def ordinary(path: str) -> bool:
        top = path.split("/", 1)[0].lower() if "/" in path else ""
        return top not in fixed and not _in(path, VAULT_TRASH_FOLDER) and not path.startswith(".") \
            and not vault_attachments.in_area(path) and not in_formats(path)
    root = vs.owner_root(owner, create=True)
    sess = vs._default_session()
    try:
        pages = [p for (p,) in vs._owner_filter(sess.query(VaultPage.path), VaultPage.owner, owner).all()
                 if ordinary(p)]
    finally:
        sess.close()
    folders = [f for f in _walk_folders(root) if ordinary(f + "/x") and not f.startswith(".")]
    return sorted(pages), sorted(folders)


def proposal_tree(owner, proposal: Optional[Dict[str, Any]], *, unplaced: bool = True) -> Dict[str, Any]:
    """Resulting tree of a brief proposal over the wiki now (``proposal_tree.compute``)."""
    from src.constants import VAULT_INBOX_FOLDER, WIKI_FIXED_FOLDERS, WIKI_TREE_PAGES_MAX
    from src.vault import proposal_tree as pt
    from src.vault import attachments as vault_attachments
    pages, folders = snapshot_pages(owner)
    root = vs.owner_root(owner or None)
    with_files = [p for p in pages[:WIKI_TREE_PAGES_MAX] if (root / vault_attachments.note_dir(p)).is_dir()]
    tree = pt.compute(pages[:WIKI_TREE_PAGES_MAX], folders, proposal, fixed=WIKI_FIXED_FOLDERS,
                      inbox=VAULT_INBOX_FOLDER, unplaced=unplaced, attachments=with_files)
    tree["clipped_pages"] = max(0, len(pages) - WIKI_TREE_PAGES_MAX)
    return tree


# ── writing ───────────────────────────────────────────────────────────────

def make_folder(owner, path: str) -> Dict[str, Any]:
    """Create folder and parents; refused inside internal folders."""
    owner = owner or None
    path = clean_folder(path)
    root = vs.owner_root(owner, create=True)
    if is_internal(path):
        raise StructureError(f"{_top(path)}/ is an internal folder; make folders elsewhere.")
    target = vs.confine(root, vs.fold_folder(root, path))
    target.mkdir(parents=True, exist_ok=True)
    return {"type": "folder", "path": vs.rel_path(root, target)}


def move_folder(owner, src: str, dest: str) -> Dict[str, Any]:
    """Move folder ``src`` to ``dest`` with all pages. Returns {from, to, pages, relinked}."""
    from core.database import VaultLink, VaultPage
    owner = owner or None
    src, dest = clean_folder(src), clean_folder(dest)
    root = vs.owner_root(owner)
    with vs._LOCK:
        with vs._history().actor("external", reason="changed outside Outis"):
            vs.scan_owner(owner)
        folders = _walk_folders(root)
        if src not in folders:
            twins = sorted(f for f in folders if f.lower() == src.lower())
            if len(twins) > 1:
                raise StructureError(f"{src}/ matches {len(twins)} folders that differ only by case: "
                                     + " and ".join(f"{t}/" for t in twins) + ". Pass the exact name.")
            if twins:
                src = twins[0]
        if "/" in dest and dest.lower() != src.lower():
            parent, _, name = dest.rpartition("/")
            dest = f"{vs.fold_folder(root, parent)}/{name}"
        _check_movable(src, dest, folders)
        s, d = vs.confine(root, src), vs.confine(root, dest)
        if d.exists() and not vs._same(s, d):
            raise StructureError(f"Something called {dest} exists already; pick another name.")
        sess = vs._default_session()
        try:
            rows = [p for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()
                    if p.path.startswith(src + "/")]
            moved_ids = {p.id for p in rows}
            path_links = [(l.src_id, l.target, l.target_id) for l in
                          vs._owner_filter(sess.query(VaultLink), VaultLink.owner, owner)
                          .filter(VaultLink.target_id.in_(list(moved_ids) or [""])).all()
                          if "/" in str(l.target or "")]
            old_paths = {p.id: p.path for p in rows}
            note_relink = None
            from src.vault import moc as vault_moc
            vault_moc.begin_pass(sess)
            from src.vault import attachments as vault_attachments
            files_before = vault_attachments.Files(vault_attachments.all_files(root))
            d.parent.mkdir(parents=True, exist_ok=True)
            os.replace(s, d)
            from src.vault import gallery as vault_gallery
            vault_gallery.forget_thumbs(s)
            for page_id, old in old_paths.items():
                new = d / old[len(src) + 1:]
                vs._history().record_move(root / old, new)
                data = new.read_bytes()
                vs._ingest(sess, owner, root, new, data.decode("utf-8", errors="replace"), data, page_id=page_id)
            sess.flush()
            old_name, new_name = src.rsplit("/", 1)[-1], dest.rsplit("/", 1)[-1]
            note_old, note_new = d / f"{old_name}.md", d / f"{new_name}.md"
            if old_name != new_name and note_old.is_file() and not note_new.exists():
                note_id = next((pid for pid, old in old_paths.items() if old == f"{src}/{old_name}.md"), None)
                os.replace(note_old, note_new)
                vs._history().record_move(note_old, note_new)
                if note_id:
                    data = note_new.read_bytes()
                    vs._ingest(sess, owner, root, note_new, data.decode("utf-8", errors="replace"), data,
                               page_id=note_id)
                    sess.flush()
                    note_relink = vs._rename_links(sess, owner, root, note_id, old_name, new_name,
                                                   old_rel=f"{src}/{old_name}.md",
                                                   new_rel=vs.rel_path(root, note_new))
                    sess.flush()
            relinked, link_count = _rewrite_path_links(sess, owner, root, path_links)
            relinked = sorted(set(relinked) | set(vault_attachments.folder_moved(sess, owner, root, src, dest,
                                                                                  files_before)))
            if old_name != new_name and note_new.is_file() and not note_old.exists():
                note_id = next((pid for pid, old in old_paths.items() if old == f"{src}/{old_name}.md"), None)
                vault_attachments.follow(sess, owner, root, note_id, f"{dest}/{old_name}.md",
                                         vs.rel_path(root, note_new))
            sess.flush()
            relink = {"pages": sorted(set(relinked) | set((note_relink or {}).get("pages") or ())),
                      "links": link_count + int((note_relink or {}).get("links") or 0),
                      "missed": list((note_relink or {}).get("missed") or ())}
            vs.relink_owner(sess, owner)
            vault_moc.end_pass(sess)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    from src.vault.knowledge import relink_line
    return {"from": src, "to": dest, "pages": len(old_paths), "relinked": relinked, "relink": relink,
            "relink_text": relink_line(relink)}


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _noext(path: str) -> str:
    return path[:-3] if path.lower().endswith(".md") else path


def _rewrite_path_links(sess, owner, root: Path, path_links: List[Tuple[str, str, str]]) -> Tuple[List[str], int]:
    """Point ``[[Old/Path]]`` links at new paths; returns (pages, links). Code skipped."""
    from core.database import VaultPage
    wanted: Dict[str, Dict[str, str]] = {}
    for src_id, target, target_id in path_links:
        page = sess.get(VaultPage, target_id)
        if page is None:
            continue
        wanted.setdefault(src_id, {})[_noext(str(target)).lower()] = _noext(page.path)
    done, count = [], 0
    for src_id, mapping in wanted.items():
        page = sess.get(VaultPage, src_id)
        if page is None:
            continue
        path = root / page.path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue

        hits = [0]

        def sub(m):
            new = mapping.get(m.group(2).strip().lower())
            if new:
                hits[0] += 1
            return m.group(1) + new + (m.group(3) or "") if new else m.group(0)
        new_text = vs.sub_outside_code(_LINK, text, sub)
        if new_text == text:
            continue
        count += hits[0]
        with vs._history().bookkeeping(C.VAULT_BOOKKEEPING_LINKS):
            vs._atomic_write(path, new_text)
        _, body = vs._index_page(sess, owner, page.id, root, path, new_text, new_text.encode("utf-8"))
        vs._store_links(sess, owner, page.id, body)
        sess.flush()
        done.append(page.path)
    return done, count


def set_folder_note(owner, folder: str, *, purpose: str = "", filing: str = "") -> Dict[str, Any]:
    """Write folder note purpose / filing (made when missing)."""
    from src.vault import editor as vault_editor
    owner = owner or None
    folder = clean_folder(folder)
    if is_internal(folder):
        raise StructureError(f"{_top(folder)}/ is an internal folder; its pages explain it.")
    root = vs.owner_root(owner, create=True)
    if not vs.confine(root, folder).is_dir():
        raise StructureError(f"No folder {folder}/ in the wiki.")
    props = {"type": NOTE_TYPE, "purpose": " ".join(str(purpose or "").split())[:_NOTE_MAX],
             "filing": " ".join(str(filing or "").split())[:_NOTE_MAX]}
    rel = note_rel(folder)
    path = vs.confine(root, rel)
    name = folder.rsplit("/", 1)[-1]
    if path.is_file():
        data = path.read_bytes()
        _fm, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
        if "type" in (vs.parse_frontmatter(_fm) if _fm else {}):
            props.pop("type")
        return vault_editor.save_page(owner, rel, body=body, base_hash=vs._hash(data), set_props=props)
    body = (f"# {name}\n\nWhat goes in {folder}/. Its purpose and filing hint are this page's "
            "properties.\n")
    return vault_editor.create_page(owner, folder, name, body, props)
