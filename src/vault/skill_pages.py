"""Skills as hidden library pages.

``Skills/<name>.md`` in the owner's vault = one skill (a skill because it lives there); body = When to Use /
Procedure / Pitfalls / Verification; run block in frontmatter (``skill`` slug, toolset / platform gates,
version, category, tags). Bundle files under ``Skills/<name>/`` (never indexed as pages). Owner = the vault
the page is in. Page writes are vault history; trust pinned from the writer.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

logger = logging.getLogger(__name__)

_AUTHOR = {"user": "user", "agent": "agent", "audit": "agent", "teacher": "agent",
           "import": "system", "system": "system"}


def _vs():
    from src.vault import store as vs
    return vs


def folder_name() -> str:
    from src.constants import VAULT_SKILLS_FOLDER
    return VAULT_SKILLS_FOLDER


def folder(owner: Optional[str], *, create: bool = False) -> Path:
    path = _vs().owner_root(owner or None, create=create) / folder_name()
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def page_path(owner: Optional[str], name: str, *, create: bool = False) -> Path:
    return folder(owner, create=create) / f"{name}.md"


def bundle_dir(path: Any) -> Path:
    """``Skills/<name>/`` beside page ``Skills/<name>.md``."""
    p = Path(str(path))
    return p.with_suffix("") if p.suffix.lower() == ".md" else p.parent


def rel(owner: Optional[str], path: Path) -> str:
    vs = _vs()
    return vs.rel_path(vs.owner_root(owner or None), Path(path))


def iter_pages() -> Iterator[Tuple[Optional[str], Path]]:
    """``(owner, page path)`` for every skill page in every app-created vault."""
    for owner, root in _vs().known_owner_roots():
        d = root / folder_name()
        if not d.is_dir() or d.is_symlink():
            continue
        for path in sorted(d.glob("*.md")):
            if path.name.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            yield owner or None, path


def signature() -> tuple:
    """Stat of every skill page, bundle file and built-in record (load cache key)."""
    sig: List[tuple] = []
    for owner, root in _vs().known_owner_roots():
        for p in (root / folder_name(), root / state_file_name()):
            if not p.exists():
                continue
            walk = os.walk(p, followlinks=False) if p.is_dir() else [(str(p.parent), [], [p.name])]
            for base, _dirs, files in walk:
                for name in [""] + sorted(files):
                    full = os.path.join(base, name) if name else base
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    sig.append((full, st.st_mtime_ns, st.st_size, st.st_ino))
    return tuple(sorted(sig))


def page_id_of(text: str) -> Optional[str]:
    vs = _vs()
    pid = vs.parse_frontmatter(vs.split_frontmatter(text or "")[0]).get("id")
    return str(pid) if pid else None


def levels(owner: Optional[str], wanted: Dict[str, Optional[str]]) -> Dict[str, Optional[str]]:
    """``{page id: file hash}`` -> ``{page id: trust level}`` from vault history."""
    if not wanted:
        return {}
    try:
        from src.vault import trust as vault_trust
        return vault_trust.levels_from_history(owner or None, wanted)
    except Exception:
        logger.debug("skill page levels unavailable", exc_info=True)
        return {}


def trust_for(who: Dict[str, Any], *, outside: bool, builtin: bool = False) -> str:
    from src.vault import trust as vault_trust
    if builtin:
        return vault_trust.APP
    if outside:
        return vault_trust.GENERATED if who.get("author") == "import" else vault_trust.AGENT_TAINTED
    return vault_trust.USER if who.get("author") == "user" else vault_trust.AGENT


def write(owner: Optional[str], path: Path, text: str, page_id: str, *, who: Dict[str, Any],
          trust: str) -> None:
    """Write one skill page: vault history row (pinned ``trust``) + index row."""
    from src.vault import editor as vault_editor, history as vault_history
    vs = _vs()
    root = vs.owner_root(owner or None, create=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    author = _AUTHOR.get(str(who.get("author") or "system"), "system")
    with vs._LOCK, vault_history.actor(author, session=who.get("session"), job=who.get("job"),
                                       reason=who.get("reason") or "skill", trust=trust):
        try:
            sess = vs._default_session()
        except Exception:
            vs._atomic_write(path, text)
            return
        try:
            vault_editor._commit_file(sess, owner or None, root, path, text, page_id)
            sess.commit()
        except Exception:
            sess.rollback()
            if not path.is_file() or path.read_text(encoding="utf-8", errors="replace") != text:
                vs._atomic_write(path, text)
            logger.warning("Skill page %s not indexed", path.name, exc_info=True)
        finally:
            sess.close()


def move(owner: Optional[str], src: Path, dest: Path) -> None:
    """Rename page + bundle; history and index follow the page id."""
    from src.vault import history as vault_history
    vs = _vs()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with vs._LOCK:
        os.replace(src, dest)
        if bundle_dir(src).is_dir():
            os.replace(bundle_dir(src), bundle_dir(dest))
        vault_history.record_move(src, dest)
        _reindex(owner, dest)


def move_owner(old_owner: Optional[str], new_owner: Optional[str], src: Path, dest: Path) -> None:
    """Page + bundle to another owner's vault; history rekeyed, index row follows."""
    from src.vault import history as vault_history
    vs = _vs()
    vs.owner_root(new_owner or None, create=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with vs._LOCK:
        pid = page_id_of(src.read_text(encoding="utf-8", errors="replace"))
        os.replace(src, dest)
        if bundle_dir(src).is_dir():
            os.replace(bundle_dir(src), bundle_dir(dest))
        if pid:
            vault_history.rekey_page(old_owner or None, new_owner or None, pid)
        _reindex(new_owner, dest)


def _reindex(owner: Optional[str], path: Path) -> None:
    vs = _vs()
    try:
        data = path.read_bytes()
        text = data.decode("utf-8", errors="replace")
        pid = page_id_of(text)
        if not pid:
            return
        sess = vs._default_session()
        try:
            vs._ingest(sess, owner or None, vs.owner_root(owner or None), path, text, data, page_id=pid)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    except Exception:
        logger.debug("skill page reindex failed", exc_info=True)


def remove(owner: Optional[str], path: Path) -> None:
    """Delete page + bundle for good: index row and page history go too."""
    from src.vault import history as vault_history
    vs = _vs()
    pid = None
    with vs._LOCK:
        try:
            pid = page_id_of(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        shutil.rmtree(bundle_dir(path), ignore_errors=True)
        if not pid:
            return
        try:
            from core.database import VaultLink, VaultPage
            sess = vs._default_session()
            try:
                row = sess.get(VaultPage, pid)
                if row is not None:
                    sess.query(VaultLink).filter(VaultLink.src_id == pid).delete(synchronize_session=False)
                    sess.delete(row)
                    sess.flush()
                    vs.relink_owner(sess, owner or None)
                sess.commit()
            finally:
                sess.close()
        except Exception:
            logger.debug("skill page index row not removed", exc_info=True)
        try:
            vault_history.purge_page(owner or None, pid)
        except Exception:
            logger.debug("skill page history not purged", exc_info=True)


def trash_page(owner: Optional[str], path: Path) -> None:
    """A page that reads as no skill -> the wiki Trash (``.trash/``, history kept: restorable)."""
    from src.constants import VAULT_TRASH_FOLDER
    from src.vault import history as vault_history
    vs = _vs()
    root = vs.owner_root(owner or None)
    with vs._LOCK:
        try:
            pid = page_id_of(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return
        sess = vs._default_session()
        try:
            from core.database import VaultPage
            row = sess.get(VaultPage, pid) if pid else None
            if row is not None:
                vs.delete_note_file(sess, pid, owner or None)
                sess.commit()
        finally:
            sess.close()
        if not path.exists():
            return
        trash = root / VAULT_TRASH_FOLDER
        trash.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes()
        os.replace(path, vs._unique(trash / path.name))
        vault_history.record_delete(path, data)


def latest_version(owner: Optional[str], page_id: str) -> Optional[Tuple[int, str]]:
    """``(vault version id, hash)`` of the page's newest history row."""
    from src.vault import history as vault_history
    try:
        with vault_history._db() as conn:
            row = conn.execute("SELECT id, hash FROM vault_versions WHERE owner_dir=? AND page_id=? "
                               "ORDER BY id DESC LIMIT 1", (_vs().owner_dir_name(owner or None), page_id)).fetchone()
        return (int(row["id"]), str(row["hash"])) if row else None
    except Exception:
        return None


def new_id() -> str:
    return str(uuid.uuid4())


def state_file_name() -> str:
    from src.constants import VAULT_SKILLS_STATE_FILE
    return VAULT_SKILLS_STATE_FILE


def load_state(owner: Optional[str]) -> Dict[str, str]:
    """``{skill name: page file hash}`` of built-ins installed in ``owner``'s vault."""
    try:
        data = json.loads((_vs().owner_root(owner or None) / state_file_name()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    pages = data.get("pages") if isinstance(data, dict) else None
    return {str(k): str(v) for k, v in pages.items()} if isinstance(pages, dict) else {}


def is_builtin_page(owner: Optional[str], rel: str) -> bool:
    """``Skills/<name>.md`` matching its install record at level app (read-only in the wiki)."""
    rel = str(rel or "")
    head, _, tail = rel.partition("/")
    if head != folder_name() or "/" in tail or not tail.lower().endswith(".md"):
        return False
    want = load_state(owner).get(tail[:-3])
    if not want:
        return False
    try:
        data = _vs().confine(_vs().owner_root(owner or None), rel).read_bytes()
    except Exception:
        return False
    h = _vs()._hash(data)
    pid = page_id_of(data.decode("utf-8", errors="replace"))
    if h != want or not pid:
        return False
    from src.vault import trust as vault_trust
    return levels(owner, {pid: h}).get(pid) == vault_trust.APP


BUILTIN_READ_ONLY = "Built-in skills are read-only (shipped with the app and refreshed on upgrade)."


def guard_builtin(owner: Optional[str], rel: Optional[str]) -> None:
    """Refuse a wiki change to an installed built-in skill page (VaultError)."""
    if rel and is_builtin_page(owner, rel):
        from src.vault.store import VaultError
        raise VaultError(BUILTIN_READ_ONLY)


SKILLS_WINDOW = ("Skills/ pages are skills: delete, rename or move them in the Skills window (its bin keeps "
                 "the files and audit state).")


def in_skills(rel: Optional[str]) -> bool:
    """``rel`` is the Skills/ folder or lies inside it."""
    top = str(rel or "").replace("\\", "/").strip("/").split("/", 1)[0]
    return bool(top) and top.lower() == folder_name().lower()


def guard_wiki(rel: Optional[str]) -> None:
    """Refuse a wiki-side delete / move / trash of a Skills/ page or folder (VaultError); built-ins included."""
    if in_skills(rel):
        from src.vault.store import VaultError
        raise VaultError(SKILLS_WINDOW)


def save_state(owner: Optional[str], pages: Dict[str, str]) -> None:
    root = _vs().owner_root(owner or None, create=True)
    path = root / state_file_name()
    from core.json_store import write_json
    write_json(path, {"pages": pages}, backup=False, indent=1, sort_keys=True)


def file_hash(path: Path) -> Optional[str]:
    try:
        return _vs()._hash(path.read_bytes())
    except OSError:
        return None


def owners() -> Iterable[Optional[str]]:
    return [o or None for o, _root in _vs().known_owner_roots()]


def mark_untrusted(owner: Optional[str], path: Path) -> None:
    """Current text from outside content: new history row at an untrusted level (same bytes)."""
    from src.vault import history as vault_history, trust as vault_trust
    try:
        data = path.read_bytes()
    except OSError:
        return
    pid = page_id_of(data.decode("utf-8", errors="replace"))
    if not pid:
        return
    level = levels(owner, {pid: _vs()._hash(data)}).get(pid)
    if level and not vault_trust.is_trusted(level):
        return
    with vault_history.actor("agent", reason="outside content", trust=vault_trust.AGENT_TAINTED):
        vault_history.record_current(owner or None, pid, rel(owner, path), data)
    try:
        from core.database import VaultPage
        sess = _vs()._default_session()
        try:
            sess.query(VaultPage).filter(VaultPage.id == pid).update(
                {VaultPage.trust: None, VaultPage.trust_hash: None}, synchronize_session=False)
            sess.commit()
        finally:
            sess.close()
    except Exception:
        logger.debug("skill page level cache not cleared", exc_info=True)
