"""Move saved media when ``vault_media_folder`` changes.

Repoints links, Gallery rows, chat messages. Paths confined to owner vault; one move at a time.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, unquote

from src import constants as C
from src.vault import store as vs
from src.vault.store import VaultError

logger = logging.getLogger(__name__)

LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
_STATUS: Dict[str, Any] = {}

_WIKI_LINK = re.compile(r"(!?\[\[)([^\[\]|#\n]+?)(?=[#|\]])")
_MD_LINK = re.compile(r"(\]\()(?:<([^>\n]+)>|([^)\s]+))((?:\s+\"[^\"\n]*\")?\))")
_FILE_URL = re.compile(r"/api/vault/file\?path=([^&\"'\s)\]<>#\\]+)")


class MoveBusy(Exception):
    """Media folder move still running."""


# ── the job ───────────────────────────────────────────────────────────────

def clean_or_default(value: Any) -> str:
    """Stored setting value as ``media_folder`` would use it."""
    from src.constants import VAULT_ATTACHMENTS_FOLDER
    try:
        return vs.normalize_media_folder(value if value not in (None, "") else VAULT_ATTACHMENTS_FOLDER)
    except ValueError:
        return VAULT_ATTACHMENTS_FOLDER


def begin(before: Any, after: Any) -> Optional[Tuple[str, str]]:
    """Before save: (old, new) holding ``LOCK``, or None if unchanged. Raises MoveBusy."""
    old, new = clean_or_default(before), clean_or_default(after)
    if old == new:
        return None
    if not LOCK.acquire(blocking=False):
        raise MoveBusy("The wiki media folder is still moving; try again when it is done")
    return old, new


def abort() -> None:
    """Setting not saved after ``begin``."""
    try:
        LOCK.release()
    except RuntimeError:
        pass


def status() -> Dict[str, Any]:
    """Latest move status dict ({} before first)."""
    with _STATE_LOCK:
        return dict(_STATUS)


def _set_status(**kw) -> None:
    with _STATE_LOCK:
        _STATUS.update(kw)


def _owners() -> List[Tuple[Optional[str], Path]]:
    return vs.known_owner_roots()


def count_files(old: str, new: str) -> int:
    total = 0
    for _owner, root in _owners():
        try:
            total += len(_media_under(root, old, new))
        except VaultError:
            continue
    return total


def start(old: str, new: str, *, background: Optional[bool] = None) -> Dict[str, Any]:
    """Run move ``begin`` allowed; small inline, large in thread. Returns status."""
    from src.constants import MEDIA_MOVE_INLINE_MAX_FILES
    job = uuid.uuid4().hex[:12]
    try:
        files = count_files(old, new)
    except Exception:
        files = 0
    with _STATE_LOCK:
        _STATUS.clear()
        _STATUS.update({"id": job, "state": "running", "from": old, "to": new, "files": files,
                        "moved": 0, "renamed": 0, "pages": 0, "messages": 0, "problems": [],
                        "started": time.time()})
    if background is None:
        background = files > MEDIA_MOVE_INLINE_MAX_FILES
    if background:
        threading.Thread(target=_run, args=(job, old, new), name="media-folder-move", daemon=True).start()
    else:
        _run(job, old, new)
    return status()


def _run(job: str, old: str, new: str) -> None:
    try:
        totals = {"moved": 0, "renamed": 0, "pages": 0, "messages": 0}
        problems: List[str] = []
        for owner, _root in _owners():
            try:
                out = move_owner(owner, old, new, job=job)
            except Exception as exc:
                logger.warning("Media folder move for %s failed", owner, exc_info=True)
                problems.append(f"{owner or 'default'}: {exc}")
                continue
            for k in totals:
                totals[k] += out.get(k, 0)
            problems.extend(out.get("problems") or [])
            _set_status(**totals, problems=list(problems))
        _set_status(**totals, problems=problems, state="done", finished=time.time())
    except Exception as exc:
        logger.warning("Media folder move failed", exc_info=True)
        _set_status(state="failed", problems=[str(exc)], finished=time.time())
    finally:
        abort()


# ── one owner ─────────────────────────────────────────────────────────────

def _inside(rel: str, folder: str) -> bool:
    return rel == folder or rel.startswith(folder + "/")


def _media_under(root: Path, old: str, new: str) -> List[str]:
    """Vault paths of media under ``old`` (minus those under ``new`` when nested)."""
    from src.vault.file_types import is_wiki_file as is_media_name
    base = vs.confine(root, old)
    if not base.is_dir() or base.is_symlink():
        return []
    out = []
    for dirpath, dirs, files in os.walk(base, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d))]
        for name in files:
            if name.startswith(".") or not is_media_name(name):
                continue
            path = Path(dirpath) / name
            if path.is_symlink():
                continue
            rel = vs.rel_path(root, path)
            if _inside(new, old) and _inside(rel, new):
                continue
            out.append(rel)
    return sorted(out)


def _plan(root: Path, old: str, new: str, rels: Iterable[str]) -> List[Tuple[str, str]]:
    from src.vault.gallery import _spec_rel
    taken: List[Path] = []
    plan = []
    for rel in rels:
        src = vs.confine(root, rel)
        dest = vs.confine(root, new + rel[len(old):])
        if dest.exists() and not _same(src, dest):
            dest = vs._unique(dest, taken=taken)
            n = 2
            while (root / _spec_rel(vs.rel_path(root, dest))).exists():
                dest = vs._unique(dest.with_name(f"{Path(rel).stem} {n}{dest.suffix}"), taken=taken)
                n += 1
        elif str(dest) in {str(t) for t in taken}:
            dest = vs._unique(dest, taken=taken)
        taken.append(dest)
        vs.confine(root, vs.rel_path(root, dest))
        plan.append((rel, vs.rel_path(root, dest)))
    return plan


def _same(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _journal(root: Path, entry: Dict[str, Any]) -> None:
    """Upsert ``entry`` (by id) in owner's move journal."""
    from src.constants import MEDIA_MOVE_JOURNAL_KEEP, VAULT_MEDIA_MOVES_FILE
    path = root / VAULT_MEDIA_MOVES_FILE
    try:
        items = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        if not isinstance(items, list):
            items = []
    except (OSError, ValueError):
        items = []
    items = [e for e in items if isinstance(e, dict) and e.get("id") != entry["id"]] + [entry]
    items = items[-MEDIA_MOVE_JOURNAL_KEEP:]
    from core.json_store import write_json
    write_json(path, items, backup=False, ensure_ascii=False, indent=1)


def move_owner(owner, old: str, new: str, *, job: str) -> Dict[str, Any]:
    """Move owner's media ``old`` -> ``new``; returns {moved, renamed, pages, messages, problems, moves}."""
    from src.vault import gallery as vault_gallery
    from src.vault.gallery import _spec_rel, list_media
    owner = owner or None
    out: Dict[str, Any] = {"moved": 0, "renamed": 0, "pages": 0, "messages": 0, "problems": [], "moves": []}
    root = vs.owner_root(owner)
    if not root.is_dir():
        return out
    with vault_gallery._owner_sync_lock(vault_gallery._owner_key(owner)), vs._LOCK:
        rels = _media_under(root, old, new)
        if not rels:
            return out
        before = list_media(owner)
        plan = _plan(root, old, new, rels)
        entry = {"id": job, "at": time.time(), "from": old, "to": new, "state": "moving",
                 "moves": [list(p) for p in plan]}
        _journal(root, entry)
        done: Dict[str, str] = {}
        for rel, dest_rel in plan:
            src, dest = vs.confine(root, rel), vs.confine(root, dest_rel)
            try:
                if src.is_symlink() or not src.is_file():
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.replace(src, dest)
                from src.vault import gallery as vault_gallery
                vault_gallery.forget_thumbs(src)
            except OSError as exc:
                out["problems"].append(f"{rel}: {exc.strerror or exc}")
                continue
            done[rel] = dest_rel
            side_src, side_dest = root / _spec_rel(rel), root / _spec_rel(dest_rel)
            try:
                if side_src.is_file() and not side_src.is_symlink() and not side_dest.exists():
                    os.replace(side_src, side_dest)
            except OSError:
                pass
        _remove_empty_tree(root, old, new)
        out["moved"] = len(done)
        out["renamed"] = sum(1 for a, b in done.items() if os.path.basename(a) != os.path.basename(b))
        out["moves"] = [[a, b] for a, b in done.items()]
        if done:
            after = {done.get(k, k): v for k, v in before.items()}
            for rel, dest_rel in done.items():
                after.setdefault(dest_rel, (0, 0.0))
                before.setdefault(rel, (0, 0.0))
            out["pages"] = len(_rewrite_pages(owner, root, done, before, after, job))
            _move_gallery_rows(owner, done)
        entry.update(state="done", moves=out["moves"], pages=out["pages"], problems=out["problems"])
        _journal(root, entry)
    if done:
        vault_gallery.forget_sync(owner)
        try:
            out["messages"] = rewrite_chat_refs(owner, done)
        except Exception as exc:
            logger.warning("Media folder move: chat references for %s not rewritten", owner, exc_info=True)
            out["problems"].append(f"chat images: {exc}")
        entry.update(messages=out["messages"], problems=out["problems"])
        _journal(root, entry)
    return out


def _remove_empty_tree(root: Path, old: str, new: str) -> None:
    """Remove folders move emptied (old too); never new folder or its parents."""
    try:
        base = vs.confine(root, old)
    except VaultError:
        return
    if not base.is_dir() or base.is_symlink():
        return
    for dirpath, _dirs, _files in sorted(os.walk(base, followlinks=False), key=lambda t: -len(t[0])):
        p = Path(dirpath)
        rel = vs.rel_path(root, p)
        if _inside(new, rel):
            continue
        try:
            if not any(p.iterdir()):
                p.rmdir()
        except OSError:
            pass


# ── links ─────────────────────────────────────────────────────────────────

def _rewrite_urls(text: str, mapping: Dict[str, str]) -> str:
    def sub(m):
        rel = unquote(m.group(1))
        new = mapping.get(rel)
        return "/api/vault/file?path=" + quote(new) if new else m.group(0)
    return _FILE_URL.sub(sub, text) if "/api/vault/file?path=" in text else text


def rewrite_text(text: str, mapping: Dict[str, str], before, after) -> str:
    """``text`` with links to moved media repointed."""
    from src.vault.file_types import is_wiki_file as is_media_name
    from src.vault.gallery import resolve_image
    text = _rewrite_urls(text, mapping)

    def wiki(m):
        target = m.group(2).strip()
        if not is_media_name(target):
            return m.group(0)
        was = resolve_image(target, before)
        if was is None:
            return m.group(0)
        want = mapping.get(was, was)
        if "/" in target and was in mapping:
            return m.group(1) + want
        if resolve_image(target, after) == want:
            return m.group(0)
        name = os.path.basename(want)
        return m.group(1) + (name if resolve_image(name, after) == want else want)

    def md(m):
        angle, raw = m.group(2), m.group(3)
        target = unquote(angle if angle is not None else raw)
        new = mapping.get(target)
        if not new:
            return m.group(0)
        if angle is not None:
            rep = f"<{new}>"
        else:
            rep = quote(new) if ("%" in raw or " " in new) else new
        return m.group(1) + rep + m.group(4)

    text = _WIKI_LINK.sub(wiki, text)
    return _MD_LINK.sub(md, text)


def _rewrite_pages(owner, root: Path, mapping: Dict[str, str], before, after, job: str) -> List[str]:
    from core.database import VaultPage
    from src.vault.manual import installer as manual_installer
    hist = vs._history()
    with hist.actor("external", reason="changed outside Outis"):
        vs.scan_owner(owner)
    done: List[str] = []
    sess = vs._default_session()
    try:
        from src.vault import moc as vault_moc
        vault_moc.begin_pass(sess)
        with hist.actor("user", job=job, reason="wiki media folder moved"):
            for page in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all():
                if manual_installer.in_manual(page.path):
                    continue
                try:
                    path = vs.confine(root, page.path)
                    if path.is_symlink() or not path.is_file():
                        continue
                    text = path.read_text(encoding="utf-8")
                except (VaultError, OSError, UnicodeDecodeError):
                    continue
                new_text = rewrite_text(text, mapping, before, after)
                if new_text == text:
                    continue
                with hist.bookkeeping(C.VAULT_BOOKKEEPING_LINKS):
                    vs._atomic_write(path, new_text)
                data = new_text.encode("utf-8")
                _, body = vs._index_page(sess, owner, page.id, root, path, new_text, data)
                vs._store_links(sess, owner, page.id, body)
                sess.flush()
                done.append(page.path)
            vs.relink_owner(sess, owner)
            vault_moc.end_pass(sess)
        sess.commit()
    except Exception:
        sess.rollback()
        raise
    finally:
        sess.close()
    return done


def _move_gallery_rows(owner, mapping: Dict[str, str]) -> None:
    from core.database import GalleryImage, SessionLocal
    from src.vault.gallery import WIKI_SOURCE, _rows_query
    with SessionLocal() as db:
        try:
            rows = (_rows_query(db, owner).filter(GalleryImage.source == WIKI_SOURCE,
                                                  GalleryImage.vault_path.in_(list(mapping))).all())
            for r in rows:
                if r.is_active:
                    r.vault_path = mapping[r.vault_path]
            db.commit()
        except Exception:
            db.rollback()
            raise


# ── chats ─────────────────────────────────────────────────────────────────

def _rewrite_meta(value: Any, mapping: Dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {k: _rewrite_meta(v, mapping) for k, v in value.items()}
    if isinstance(value, list):
        return [_rewrite_meta(v, mapping) for v in value]
    if isinstance(value, str):
        return mapping.get(value) or _rewrite_urls(value, mapping)
    return value


def rewrite_chat_refs(owner, mapping: Dict[str, str]) -> int:
    """Repoint owner's chat messages showing moved file; returns count changed."""
    from sqlalchemy import or_
    from core.database import ChatMessage, ChatMessageArchive, Session, SessionLocal
    folders = {a.rsplit("/", 1)[0] for a in mapping if "/" in a}
    needles = ["%/api/vault/file?path=%"] + [f"%\"{f}/%" for f in folders]
    changed = 0
    touched: set = set()
    with SessionLocal() as db:
        try:
            owner_q = Session.owner == owner if owner else Session.owner.is_(None)
            for model in (ChatMessage, ChatMessageArchive):
                rows = (db.query(model).join(Session, Session.id == model.session_id).filter(owner_q)
                        .filter(or_(*[model.content.like(n) for n in needles],
                                    *[model.meta_data.like(n) for n in needles])).all())
                for m in rows:
                    hit = False
                    content = m.content or ""
                    new_content = _rewrite_urls(content, mapping)
                    if new_content != content:
                        m.content = new_content
                        hit = True
                    if m.meta_data:
                        try:
                            meta = json.loads(m.meta_data)
                        except ValueError:
                            meta = None
                        if meta is not None:
                            new_meta = _rewrite_meta(meta, mapping)
                            if new_meta != meta:
                                m.meta_data = json.dumps(new_meta)
                                hit = True
                    if hit:
                        changed += 1
                        touched.add(m.session_id)
            if changed:
                db.commit()
        except Exception:
            db.rollback()
            raise
    if touched:
        try:
            from core.models import get_session_manager_instance
            mgr = get_session_manager_instance()
            for sid in touched:
                if mgr is not None and sid in mgr.sessions:
                    try:
                        mgr._load_session_from_db(sid)
                    except Exception:
                        mgr.sessions.pop(sid, None)
        except Exception:
            pass
    return changed
