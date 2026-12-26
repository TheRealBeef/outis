"""read-only app manual installed into every owner's wiki."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

HISTORY_REASON = "app manual"
INDEX_PAGE = "Manual.md"
TEMPLATE_SECTIONS = ("What it is", "Where in the UI", "What you can do", "Agent tools", "Settings",
                     "Automations", "Tips & limits", "See also")
NOT_INSTALLED = frozenset({"README.md"})
_MANUAL_KEYS = ("type", "manual_version", "generated", "area", "sections")
_H2 = re.compile(r"^##\s+(.+?)\s*#*\s*$")
_installed: Dict[str, Tuple[str, Dict[str, Any]]] = {}
_install_lock = threading.Lock()


def enabled() -> bool:
    return (os.environ.get("OUTIS_MANUAL") or "1").strip().lower() not in ("0", "off", "false", "no")


def folder() -> str:
    from src.constants import VAULT_MANUAL_FOLDER
    return VAULT_MANUAL_FOLDER


def notes_folder() -> str:
    from src.constants import VAULT_MANUAL_NOTES_FOLDER
    return VAULT_MANUAL_NOTES_FOLDER


def in_manual(rel: str) -> bool:
    rel = str(rel or "")
    return rel.startswith(folder() + "/")


def in_notes(rel: str) -> bool:
    return str(rel or "").startswith(notes_folder() + "/")


def is_manual_page(rel: str, fm: Optional[Dict[str, Any]] = None, *, owner: Any) -> bool:
    """Shipped read-only manual page (recorded in owner's ``.manual.json``)."""
    if not in_manual(rel) or in_notes(rel):
        return False
    if str((fm or {}).get("type") or "").lower() != "manual":
        return False
    return rel in installed_paths(owner)


def installed_paths(owner: Any) -> frozenset:
    """Vault paths of manual pages installed for ``owner``."""
    from src.vault import store as vs
    try:
        root = vs.owner_root(owner)
    except Exception:
        return frozenset()
    pages = _load_state(root).get("pages")
    return frozenset(f"{folder()}/{rel}" for rel in pages) if isinstance(pages, dict) else frozenset()


DESTINATION_MESSAGE = ("Manual/ holds the app's shipped manual pages; new or moved pages can't go there. "
                       "Use Manual/Notes/ (or any other folder) for notes about the manual.")
MANUAL_ONLY_KEYS = ("manual_version", "generated")


def refuse_destination(owner: Any, dest_folder: Optional[str]) -> None:
    """Refuse agent/bulk create or move into ``Manual/``."""
    from src.vault import store as vs
    from src.vault.store import VaultError
    raw = str(dest_folder or "").strip().strip("/")
    if not raw:
        return
    root = vs.owner_root(owner)
    try:
        path = vs.confine(root, raw)
    except VaultError:
        return
    cands = {vs.rel_path(root, path)}
    try:
        cands.add(os.path.relpath(os.path.realpath(path), os.path.realpath(root)).replace(os.sep, "/"))
    except (OSError, ValueError):
        pass
    top, notes = folder().casefold(), notes_folder().casefold()
    for rel in cands:
        low = rel.casefold().strip("/")
        if (low == top or low.startswith(top + "/")) and not (low == notes or low.startswith(notes + "/")):
            raise VaultError(DESTINATION_MESSAGE)


def strip_manual_props(props: Dict[str, Any]) -> Dict[str, Any]:
    """Agent frontmatter can't mark a page manual."""
    out = {k: v for k, v in (props or {}).items() if str(k) not in MANUAL_ONLY_KEYS}
    if str(out.get("type") or "").strip().lower() == "manual":
        out.pop("type", None)
    return out


# ── building the shipped pages ────────────────────────────────────────────

def _version(text: str) -> str:
    return "m" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def sections_of(body: str) -> List[str]:
    out, in_fence = [], False
    for line in (body or "").split("\n"):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        m = None if in_fence else _H2.match(line)
        if m:
            out.append(m.group(1).strip())
    return out


def source_pages() -> Dict[str, Dict[str, Any]]:
    """Hand-written pages: {"<rel under Manual/>": {title, summary, body, area, aliases}}."""
    from src.vault import store as vs
    from src.constants import MANUAL_SOURCE_DIR
    from src.documents import size_goals
    from src.vault.manual.reference import outis_text
    out: Dict[str, Dict[str, Any]] = {}
    root = Path(MANUAL_SOURCE_DIR)
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root).as_posix()
        if path.name in NOT_INSTALLED or any(p.startswith(".") for p in rel.split("/")):
            continue
        text = path.read_text(encoding="utf-8")
        fm_text, body = vs.split_frontmatter(text)
        fm = vs.parse_frontmatter(fm_text)
        out[rel] = {"title": str(fm.get("title") or path.stem), "summary": str(fm.get("summary") or ""),
                    "body": outis_text(body), "area": str(fm.get("area") or ""),
                    "aliases": vs._as_list(fm.get("aliases")), "status": str(fm.get("status") or ""),
                    "size_goal_reason": size_goals.reason_of(fm),
                    "generated": False}
    return out


def source_files() -> Dict[str, bytes]:
    """Shipped pictures {"Attachments/<Page>/<name>": bytes} (MANUAL_FILE_TYPES)."""
    from src.constants import MANUAL_ATTACHMENTS_FOLDER, MANUAL_FILE_MAX_BYTES, MANUAL_FILE_TYPES, MANUAL_SOURCE_DIR
    sub = MANUAL_ATTACHMENTS_FOLDER[len(folder()) + 1:]
    base = Path(MANUAL_SOURCE_DIR) / sub
    out: Dict[str, bytes] = {}
    if not base.is_dir():
        return out
    for path in sorted(base.rglob("*")):
        rel = path.relative_to(Path(MANUAL_SOURCE_DIR)).as_posix()
        if not path.is_file() or path.is_symlink() or any(p.startswith(".") for p in rel.split("/")) \
                or path.suffix.lower() not in MANUAL_FILE_TYPES:
            continue
        if path.stat().st_size > MANUAL_FILE_MAX_BYTES:
            logger.warning("Manual file %s is over %d bytes: not installed", rel, MANUAL_FILE_MAX_BYTES)
            continue
        out[rel] = path.read_bytes()
    return out


def _install_files(root: Path, files: Dict[str, bytes], shipped: Dict[str, str]) -> Tuple[List[str], List[str]]:
    from src.vault import store as vs
    from src.vault.gallery import _write_bytes
    written, removed = [], []
    for rel, data in files.items():
        vrel = f"{folder()}/{rel}"
        path = vs.confine(root, vrel)
        digest = vs._hash(data)
        try:
            same = path.is_file() and not path.is_symlink() and vs._hash(path.read_bytes()) == digest
        except OSError:
            same = False
        if not same:
            _write_bytes(path, data)
            written.append(vrel)
        shipped[rel] = digest
    for rel in [r for r in shipped if r not in files]:
        vrel = f"{folder()}/{rel}"
        try:
            path = vs.confine(root, vrel)
            if path.is_file() and not path.is_symlink():
                path.unlink()
                removed.append(vrel)
        except Exception:  # noqa: BLE001  # bad old path never blocks install
            pass
        shipped.pop(rel, None)
    return written, removed


def size_goal_findings(pages: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """hand-written pages over goal with their reason."""
    from src.constants import MANUAL_PAGE_CHARS_GOAL
    return [{"page": rel, "chars": len(p["body"]), "goal": MANUAL_PAGE_CHARS_GOAL,
             "reason": str(p.get("size_goal_reason") or "")}
            for rel, p in sorted(pages.items())
            if not p.get("generated") and len(p["body"]) > MANUAL_PAGE_CHARS_GOAL]


def build_pages() -> Dict[str, Dict[str, Any]]:
    """Pages to install under ``Manual/``: ``text`` and ``version``."""
    from src.vault.manual import reference as manual_reference
    from src.vault import store as vs
    pages = source_pages()
    for rel, page in manual_reference.build_reference().items():
        pages[rel] = {**page, "area": "reference", "aliases": [], "status": "", "generated": True}
    for rel, page in pages.items():
        props: Dict[str, Any] = {"type": "manual", "area": page["area"] or "manual",
                                 "generated": bool(page["generated"])}
        if page["summary"]:
            props["summary"] = page["summary"]
        if page["aliases"]:
            props["aliases"] = page["aliases"]
        if page["status"]:
            props["status"] = page["status"]
        props["sections"] = sections_of(page["body"])
        props["tags"] = ["manual"]
        page["props"] = props
        page["version"] = _version(json.dumps(props, sort_keys=True, default=str) + "\n" + page["body"])
    return pages


def _build_key(pages: Dict[str, Dict[str, Any]], files: Optional[Dict[str, bytes]] = None) -> str:
    text = "".join(f"{k}={pages[k]['version']};" for k in sorted(pages))
    text += "".join(f"{k}={hashlib.sha256(v).hexdigest()};" for k, v in sorted((files or {}).items()))
    return hashlib.sha256(text.encode()).hexdigest()


# ── install / refresh ─────────────────────────────────────────────────────

_SHIPPED: List[str] = []


def shipped_key() -> str:
    """Build key of the manual this process ships (pages + pictures), once per process; '' when it cannot be built.
    Memory provenance stamps it (src/memory/context.py)."""
    if not _SHIPPED:
        try:
            _SHIPPED.append(_build_key(build_pages(), source_files()))
        except Exception:
            logger.debug("manual build key not computed", exc_info=True)
            _SHIPPED.append("")
    return _SHIPPED[0]


def _state_path(root: Path) -> Path:
    from src.constants import VAULT_MANUAL_STATE_FILE
    return root / VAULT_MANUAL_STATE_FILE


def _load_state(root: Path) -> Dict[str, Any]:
    try:
        data = json.loads(_state_path(root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(root: Path, state: Dict[str, Any]) -> None:
    from core.json_store import write_json
    write_json(_state_path(root), state, backup=False, indent=1, sort_keys=True)


def _keep_edits(sess, owner, root: Path, rel: str, text: str) -> str:
    """Keep changed manual page text as a note before refresh."""
    from src.vault import editor as vault_editor, history as vault_history
    from src.vault import store as vs
    fm_text, body = vs.split_frontmatter(text)
    stem = Path(rel).stem
    stamp = vs.name_date(owner)
    dest = vs._unique(vs.confine(root, f"{notes_folder()}/{vs.safe_filename(f'{stem} (your edits {stamp})')}.md"))
    page_id = str(uuid.uuid4())
    fm = vs.parse_frontmatter(fm_text)
    keep = {k: v for k, v in fm.items() if k not in _MANUAL_KEYS and k not in ("id", "summary")}
    props = {**keep, "id": page_id, "type": "note", "copy_of": f"[[{folder()}/{rel[:-3]}]]",
             "created": vs.created_stamp()}
    # Untrusted "generated" level.
    with vault_history.actor("system", reason="app manual: kept edits"):
        vault_editor._commit_file(sess, owner, root, dest,
                                  vs.join_frontmatter(vs.edit_frontmatter(None, props), body), page_id)
    return vs.rel_path(root, dest)


def install(owner: Optional[str], *, force: bool = False) -> Dict[str, Any]:
    """Install or refresh one owner's manual -> {written, removed, kept, unchanged}."""
    from src.vault import editor as vault_editor, history as vault_history
    from src.vault import store as vs
    stats: Dict[str, Any] = {"written": [], "removed": [], "kept": [], "unchanged": 0}
    if not enabled():
        return stats
    pages = build_pages()
    files = source_files()
    key = _build_key(pages, files)
    odir = vs.owner_dir_name(owner)
    cached = _installed.get(odir)
    if not force and cached and cached[0] == key and _stamp(owner, {**pages, **files}) == cached[1]:
        stats["unchanged"] = len(pages)
        return stats
    from src.vault import trust as vault_trust
    with _install_lock, vs._LOCK, vault_history.actor("system", reason=HISTORY_REASON, trust=vault_trust.APP):
        root = vs.owner_root(owner, create=True)
        state = _load_state(root)
        shipped = state.get("pages") if isinstance(state.get("pages"), dict) else {}
        shipped_files = state.get("files") if isinstance(state.get("files"), dict) else {}
        sess = vs._default_session()
        try:
            for rel, page in pages.items():
                vrel = f"{folder()}/{rel}"
                path = vs.confine(root, vrel)
                rec = shipped.get(rel) or {}
                disk = path.read_bytes() if path.is_file() else None
                disk_hash = vs._hash(disk) if disk is not None else None
                if disk is not None and rec.get("version") == page["version"] and rec.get("hash") == disk_hash \
                        and _level(owner, disk, disk_hash) == vault_trust.APP:
                    stats["unchanged"] += 1
                    continue
                old_fm: Dict[str, Any] = {}
                if disk is not None:
                    text = disk.decode("utf-8", errors="replace")
                    old_fm = vs.parse_frontmatter(vs.split_frontmatter(text)[0])
                    edited = rec.get("hash") != disk_hash if rec.get("hash") else \
                        str(old_fm.get("type") or "").lower() != "manual"
                    if edited:
                        stats["kept"].append(_keep_edits(sess, owner, root, vrel, text))
                row = vault_editor._page_at(sess, owner, vrel)
                page_id = (row.id if row else None) or (str(old_fm.get("id")) if old_fm.get("id") else None) \
                    or str(uuid.uuid4())
                fm = vs.edit_frontmatter(None, {"id": page_id, **page["props"],
                                                "manual_version": page["version"]})
                new_text = vs.join_frontmatter(fm, page["body"])
                if disk is None or new_text.encode("utf-8") != disk:
                    vault_editor._commit_file(sess, owner, root, path, new_text, page_id)
                    stats["written"].append(vrel)
                elif _level(owner, disk, disk_hash) != vault_trust.APP:
                    # Same bytes lost app trust: re-pin as app.
                    _repin(sess, owner, page_id, vrel, disk)
                    stats["written"].append(vrel)
                shipped[rel] = {"version": page["version"], "hash": vs._hash(new_text.encode("utf-8"))}
            for rel in [r for r in shipped if r not in pages]:
                vrel = f"{folder()}/{rel}"
                row = vault_editor._page_at(sess, owner, vrel)
                if row is not None:
                    vs.delete_note_file(sess, row.id, owner)
                    stats["removed"].append(vrel)
                shipped.pop(rel, None)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
        wrote, gone = _install_files(root, files, shipped_files)
        stats["files"] = {"written": wrote, "removed": gone}
        _save_state(root, {"pages": shipped, "files": shipped_files, "build": key})
    _installed[odir] = (key, _stamp(owner, {**pages, **files}))
    if stats["written"] or stats["removed"]:
        logger.info("Manual for %s: %d written, %d removed, %d kept edits", odir, len(stats["written"]),
                    len(stats["removed"]), len(stats["kept"]))
    return stats


def _stamp(owner, pages: Dict[str, Any]) -> Dict[str, Any]:
    """Installed-file stamps for cheap change check."""
    from src.vault import store as vs
    root = vs.owner_root(owner)
    out: Dict[str, Any] = {}
    for rel in pages:
        try:
            st = (root / folder() / rel).stat()
            out[rel] = (st.st_mtime_ns, st.st_size)
        except OSError:
            out[rel] = None
    return out


def _level(owner, data: bytes, digest: Optional[str]) -> str:
    from src.vault import trust as vault_trust
    from src.vault import store as vs
    pid = str(vs.parse_frontmatter(vs.split_frontmatter(data.decode("utf-8", errors="replace"))[0]).get("id") or "")
    return vault_trust.page_level(owner, pid, digest)


def _repin(sess, owner, page_id: str, vrel: str, data: bytes) -> None:
    """Record page's shipped text as app text; drop cached level on index row."""
    from core.database import VaultPage
    from src.vault import history as vault_history
    vault_history.record_current(owner, page_id, vrel, data)
    sess.query(VaultPage).filter(VaultPage.id == page_id).update(
        {VaultPage.trust: None, VaultPage.trust_hash: None}, synchronize_session=False)


def install_all() -> int:
    """Refresh every known owner's manual -> owners done."""
    from src.vault import store as vs
    if not enabled():
        return 0
    done = 0
    for owner, _root in vs.known_owner_roots():
        try:
            install(owner)
            done += 1
        except Exception as exc:
            logger.warning("Manual install for %s failed: %s", vs.owner_dir_name(owner), exc)
    return done


def ensure(owner: Optional[str]) -> None:
    """Install once per process per owner; quiet on failure."""
    from src.vault import store as vs
    if not enabled():
        return
    cached = _installed.get(vs.owner_dir_name(owner))
    if cached:
        try:
            if _stamp(owner, cached[1]) == cached[1]:
                return
        except Exception:
            pass
    try:
        install(owner)
    except Exception as exc:
        logger.warning("Manual install for %s failed: %s", vs.owner_dir_name(owner), exc)


def reset_cache() -> None:
    """Tests: forget what process installed."""
    _installed.clear()


# ── read-only rules ───────────────────────────────────────────────────────

READ_ONLY_MESSAGE = ("Manual pages are read-only (shipped with the app and refreshed on upgrade). "
                     "Keep your own notes in a page under Manual/Notes/ instead (\"Make a personal copy\" "
                     "in the Wiki).")


def _fm_at(owner, rel: str) -> Dict[str, Any]:
    from src.vault import store as vs
    try:
        path = vs.confine(vs.owner_root(owner), rel)
        if not path.is_file():
            return {}
        return vs.parse_frontmatter(vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))[0])
    except Exception:
        return {}


def guard(owner, rel: Optional[str]) -> None:
    """Refuse change to shipped manual page (VaultError)."""
    from src.vault.store import VaultError
    if rel and in_manual(rel) and not in_notes(rel) and is_manual_page(rel, _fm_at(owner, rel), owner=owner):
        raise VaultError(READ_ONLY_MESSAGE)


def info(owner, rel: str, fm: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Read-only editor info for manual page, else None."""
    if not is_manual_page(rel, fm, owner=owner):
        return None
    return {"area": str(fm.get("area") or ""), "generated": fm.get("generated") is True,
            "version": str(fm.get("manual_version") or ""), "notes_folder": notes_folder()}


def personal_copy(owner, rel: str) -> Dict[str, Any]:
    """Editable copy at ``Manual/Notes/<Page>.md`` -> copy's page view."""
    from src.vault import editor as vault_editor
    from src.vault import store as vs
    from src.vault.store import VaultError
    root = vs.owner_root(owner)
    path = vs.confine(root, rel)
    if not path.is_file():
        raise VaultError("Page not found")
    text = path.read_text(encoding="utf-8", errors="replace")
    fm_text, body = vs.split_frontmatter(text)
    fm = vs.parse_frontmatter(fm_text)
    if not is_manual_page(vs.rel_path(root, path), fm, owner=owner):
        raise VaultError("Only manual pages have a personal copy.")
    stem = path.stem
    target = vs.confine(root, f"{notes_folder()}/{vs.safe_filename(stem)}.md")
    if target.is_file():
        return vault_editor.page_view(owner, vs.rel_path(root, target))
    link = f"[[{vs.rel_path(root, path)[:-3]}]]"
    props = {"type": "note", "copy_of": link, "tags": ["manual-notes"]}
    return vault_editor.create_page(owner, notes_folder(), stem, body, props)
