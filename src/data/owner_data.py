"""Owner keys + per-owner local-patch store lifecycle.

Auth-off data keyed ``""`` (never NULL); prefs use ``user=None``.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import logging
import os
import shutil
import threading
from typing import Iterable, Optional

from core.json_store import owner_stores, read_json, register_owner_store, remove_json, write_json

logger = logging.getLogger(__name__)

TICKTICK_PREF_KEYS = (
    "ticktick_token", "ticktick_sync_state", "ticktick_sync_minutes",
    "ticktick_reminders_sent",
    "ticktick_token_parked",
)
_TASK_TABLES = ("task_items", "task_columns", "task_lists", "task_folders", "task_tags")


def prefs_user(owner: Optional[str]) -> Optional[str]:
    """Owner -> prefs ``user`` arg ("" -> None)."""
    owner = str(owner or "").strip()
    return owner or None


def local_owner(owner: Optional[str]) -> str:
    """Owner -> local-patch row / file key (None -> "")."""
    return str(owner or "").strip()


# ── helpers ───────────────────────────────────────────────────────────────

def _read_json(path: str) -> dict:
    return read_json(path, dict)


def _write_json(path: str, data: dict) -> None:
    write_json(path, data, indent=2)


def _rekey_json_file(path: str, old: str, new: Optional[str], lock=None) -> bool:
    """Move (``new``) or drop (None) one top-level JSON key. Existing ``new`` wins."""
    if not os.path.exists(path):
        return False
    ctx = lock if lock is not None else _NullLock()
    with ctx:
        data = _read_json(path)
        if old not in data:
            return False
        value = data.pop(old)
        if new is not None and new not in data:
            data[new] = value
        _write_json(path, data)
        return True


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _hashed_dir(base: str, owner: str, length: int) -> str:
    return os.path.join(base, hashlib.sha256(owner.encode("utf-8")).hexdigest()[:length])


def _move_dir(src: str, dst: str) -> bool:
    if not os.path.isdir(src) or os.path.exists(dst):
        return False
    try:
        shutil.move(src, dst)
        return True
    except OSError as e:
        logger.warning("Could not move %s: %s", src, e)
        return False


def _remove_path(path: str) -> None:
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
    except OSError as e:
        logger.warning("Could not remove %s: %s", path, e)


# ── per-store moves ───────────────────────────────────────────────────────

def _move_prefs_slot(old: Optional[str], new: Optional[str], *, keys: Optional[Iterable[str]] = None) -> bool:
    """Move prefs ``old`` -> ``new`` (None = auth-off slot).
    ``keys``: only those, only where ``new`` lacks them; ``new=None`` deletes."""
    from src.settings.routes.prefs import PREFS_LOCK, _load, _load_for_user, _save, _save_for_user
    with PREFS_LOCK:
        if new is None and old is not None:
            data = _load()
            users = data.get("_users")
            if not isinstance(users, dict) or old not in users:
                return False
            if keys is None:
                users.pop(old, None)
            else:
                slot = users.get(old) if isinstance(users.get(old), dict) else {}
                for key in keys:
                    slot.pop(key, None)
            _save(data)
            return True
        was_flat = not isinstance(_load().get("_users"), dict)
        source = _load_for_user(old) or {}
        moving = {k: v for k, v in source.items() if keys is None or k in keys}
        if not moving:
            return False
        target = _load_for_user(new) or {}
        changed = False
        for k, v in moving.items():
            if k not in target:
                target[k] = v
                changed = True
        if changed:
            _save_for_user(new, target)
        data = _load()
        users = data.get("_users")
        if old is None:
            if not was_flat:
                return changed
            for k in moving:
                data.pop(k, None)
            _save(data)
        elif isinstance(users, dict) and isinstance(users.get(old), dict):
            for k in moving:
                users[old].pop(k, None)
            if not users[old]:
                users.pop(old, None)
            _save(data)
        return changed


_PRESET_MANAGER = None


def bind_preset_manager(pm) -> None:
    """App PresetManager (its memory copy gets saved)."""
    global _PRESET_MANAGER
    _PRESET_MANAGER = pm


def _preset_manager():
    if _PRESET_MANAGER is not None:
        return _PRESET_MANAGER
    from src.constants import DATA_DIR
    from src.chat.presets import PresetManager
    return PresetManager(DATA_DIR)


def _move_persona_state(old: str, new: Optional[str]) -> bool:
    from src.chat.presets import _PERSONA_STATE_LOCK
    pm = _preset_manager()
    with _PERSONA_STATE_LOCK:
        states = pm.presets.get("persona_state")
        if not isinstance(states, dict) or old not in states:
            return False
        value = states.pop(old)
        if new is not None and new not in states:
            states[new] = value
        pm.save(pm.presets)
        return True


def _move_templates(old: str, new: Optional[str]) -> bool:
    from src.documents import extras as dx
    with dx._TEMPLATES_LOCK:
        src = dx._owner_file(old)
        if not os.path.exists(src):
            return False
        if new is None:
            remove_json(src)
            return True
        mine = dx._load_owner_locked(old)
        theirs = dx._load_owner_locked(new)
        have = {t.get("id") for t in theirs}
        dx._save_owner_locked(new, theirs + [t for t in mine if t.get("id") not in have])
        remove_json(src)
        return True


_PROFILE_LOCK = threading.Lock()


def _move_profile(old: str, new: Optional[str]) -> None:
    """Legacy profile text file (read once by the library migration): owner rekey / delete."""
    from src.constants import USER_PROFILES_FILE
    _rekey_json_file(USER_PROFILES_FILE, old, new, lock=_PROFILE_LOCK)


def _owner_folders(owner: str) -> list[str]:
    from src.constants import TOOL_OUTPUT_SPILL_DIR, TTS_OUTPUT_DIR
    from src.tools.output_spill import owner_folder_name
    return [_hashed_dir(TTS_OUTPUT_DIR, owner, 16),
            os.path.join(TOOL_OUTPUT_SPILL_DIR, owner_folder_name(owner))]


def _move_task_rows(old: str, new: Optional[str]) -> int:
    """task_* rows ``old`` -> ``new`` (None deletes)."""
    from sqlalchemy import text
    from core.database import SessionLocal
    from src.tasks.write import owner_lock
    count = 0
    names = sorted({old} | ({new} if new is not None else set()))
    locks = [owner_lock(n) for n in names]
    for lk in locks:
        lk.acquire()
    try:
        with SessionLocal() as db:
            for table in _TASK_TABLES:
                try:
                    if new is None:
                        res = db.execute(text(f"DELETE FROM {table} WHERE owner = :o"), {"o": old})
                    else:
                        res = db.execute(text(f"UPDATE {table} SET owner = :n WHERE owner = :o"),
                                         {"n": new, "o": old})
                    count += res.rowcount or 0
                except Exception as e:
                    logger.debug("Owner move skipped for %s: %s", table, e)
            db.commit()
    finally:
        for lk in reversed(locks):
            lk.release()
    return count


def _delete_entities(owner: str) -> int:
    """Forget deleted user's entity pages."""
    if not owner:
        return 0
    from core.database import EntityIndex
    from src.entities import store as es
    with es._session() as db:
        ids = [r.id for r in db.query(EntityIndex.id).filter(EntityIndex.owner == owner).all()]
    gone = 0
    for eid in ids:
        try:
            es.delete_entity(owner, eid, purge=True)
            gone += 1
        except es.EntityError:
            continue
    return gone


def _has_cols(db, table: str, cols) -> bool:
    from sqlalchemy import text
    try:
        names = {row[1] for row in db.execute(text(f"PRAGMA table_info({table})"))}
    except Exception:
        return False
    return all(c in names for c in cols)


# ── public entry points ───────────────────────────────────────────────────

def adopt_ownerless_data() -> dict:
    """auth-off ("") stores to the admin core picks (core.database.legacy_owner_admin)."""
    from core.database import legacy_owner_admin
    admin = legacy_owner_admin()
    return adopt_single_user_data(admin) if admin else {}


def adopt_single_user_data(admin: str) -> dict:
    """Move auth-off ("") local-patch data to ``admin``.
    Runs with upstream NULL-owner sweep, auth on only. Idempotent."""
    from core.owner_identity import auth_disabled
    admin = local_owner(admin)
    done: dict = {}
    if not admin or auth_disabled():
        return done
    try:
        done["tasks"] = _move_task_rows("", admin)
    except Exception as e:
        logger.warning("Task adoption failed: %s", e)
    try:
        moved = _move_prefs_slot(None, admin, keys=TICKTICK_PREF_KEYS)
        moved = _move_prefs_slot("", admin, keys=None) or moved
        done["prefs"] = moved
    except Exception as e:
        logger.warning("Prefs adoption failed: %s", e)
    for name, fn in (("templates", _move_templates), ("persona_state", _move_persona_state),
                     ("organise_cards", lambda _o, new: _organise_cards(None, new)),
                     ("organise_state", lambda _o, new: _organise_state("", new)),
                     ("organise_harvest_marks", _organise_harvest_marks)):
        try:
            done[name] = fn("", admin)
        except Exception as e:
            logger.warning("%s adoption failed: %s", name, e)
    if any(done.values()):
        logger.info("Adopted single-user data for %s: %s", admin, done)
    return done


def _organise_cards(old: Optional[str], new: Optional[str]) -> int:
    """Organise cards (single-user = NULL owner); ``new`` None deletes."""
    from core.database import OrganiseCard, SessionLocal
    with SessionLocal() as db:
        q = db.query(OrganiseCard)
        q = q.filter(OrganiseCard.owner.is_(None)) if not old else q.filter(OrganiseCard.owner == old)
        n = q.delete(synchronize_session=False) if new is None else \
            q.update({"owner": new}, synchronize_session=False)
        db.commit()
    return int(n or 0)


def _seen_forget(owner: str) -> bool:
    """Seen service marks of a deleted user (rename: SQL owner sweep)."""
    from core import seen
    seen.forget(owner)
    return True


def _organise_harvest_marks(old: Optional[str], new: Optional[str]) -> int:
    """Organise harvest marks; ``new`` None deletes."""
    from core.database import OrganiseHarvestMark, SessionLocal
    with SessionLocal() as db:
        q = db.query(OrganiseHarvestMark).filter(OrganiseHarvestMark.owner == (old or ""))
        if new is None:
            n = q.delete(synchronize_session=False)
            db.commit()
            return int(n or 0)
        theirs = {(r.source, r.item_id): r for r in
                  db.query(OrganiseHarvestMark).filter(OrganiseHarvestMark.owner == new).all()}
        n = 0
        for row in q.all():
            have = theirs.get((row.source, row.item_id))
            if have is None:
                row.owner = new
            else:
                if row.harvested_at and (have.harvested_at is None or row.harvested_at > have.harvested_at):
                    have.hash, have.marker, have.harvested_at = row.hash, row.marker, row.harvested_at
                    have.attempts, have.failed_hash = row.attempts or 0, row.failed_hash
                db.delete(row)
            n += 1
        db.commit()
    return n


def _organise_state(old: Optional[str], new: Optional[str]) -> int:
    """Organise last run / recent moves; ``new`` None deletes."""
    from src.organise import core as organise
    return organise.move_owner_state(old, new)


def _effect_log_owners(old: Optional[str], new: Optional[str]) -> int:
    """effect-log owner files renamed; ``new`` None removes."""
    from src.tools.runtime.effect_log import EffectLog
    return EffectLog.move_owner(old or "", new)


def _skill_history(old: Optional[str], new: Optional[str]) -> int:
    """Skill versions + turn signals; ``new`` None deletes."""
    from src.skills import actions as skill_actions, history as skill_history
    skill_actions.move_owner(old, new)
    return skill_history.rename_owner(old, new) if new else skill_history.purge_owner(old)


def _knowledge_uses(owner: str) -> int:
    """Shown / used rows (renames go with the SQL owner sweep)."""
    from src.vault import uses as knowledge_uses
    return knowledge_uses.purge_owner(owner)


def _lookout_effects(owner: str) -> int:
    """Lookout delivery rows + weekly counts (renames go with the SQL owner sweep)."""
    from src.lookout import effects as lookout_effects
    return lookout_effects.purge_owner(owner)


def _purge_projects(owner: str) -> int:
    from src.projects import store as projects
    return projects.purge_owner(owner)


def _workspace_files(owner: str) -> int:
    """Trash slots + provenance ledger entries."""
    from src.workspace import files as workspace_files
    return workspace_files.purge_owner(owner)


def _purge_uploads(owner: str) -> int:
    """Upload files and index rows (rename in src/app/routes/auth)."""
    from src.trust import upload_trust
    return upload_trust._handler().purge_owner(owner)


def _workspace_files_rename(old: str, new: str) -> int:
    """Trash slots + provenance follow rename."""
    from src.workspace import files as workspace_files
    return workspace_files.rename_owner(old, new)


def _skill_usage(owner: str) -> int:
    """Removes purged user's skill state records (rename in src/app/routes/auth)."""
    from src.constants import SKILL_USAGE_FILE
    data = _read_json(SKILL_USAGE_FILE)
    keep = {k: v for k, v in data.items() if k.partition("::")[0].lower() != owner or "::" not in k}
    if len(keep) == len(data):
        return 0
    _write_json(SKILL_USAGE_FILE, keep)
    try:
        from src.skills.store import bump_skills_generation
        bump_skills_generation()
    except Exception:
        logger.debug("skills generation bump failed", exc_info=True)
    return len(data) - len(keep)


def _purge_vault(owner: str) -> int:
    """Purged user's wiki folder (marker names them), index rows, history. Returns index pages removed."""
    from core.database import VaultChunk, VaultLink, VaultPage
    from src.vault import history as vh, search as vault_search, store as vs
    root = vs.owner_root(owner)
    owner_dir = vs.owner_dir_name(owner)
    with vs._LOCK:
        sess = vs._default_session()
        try:
            ids = {pid for (pid,) in sess.query(VaultPage.id).filter(VaultPage.owner == owner).all()}
            ids |= {pid for (pid,) in sess.query(VaultChunk.page_id).filter(VaultChunk.owner == owner).all()}
            vault_search._delete_chunks(sess, sorted(ids), vault_search.ensure_schema(sess))
            sess.query(VaultLink).filter(VaultLink.owner == owner).delete(synchronize_session=False)
            from src.vault import doc_links
            doc_links.forget_owner(sess, owner)
            pages = sess.query(VaultPage).filter(VaultPage.owner == owner).delete(synchronize_session=False)
            sess.commit()
        finally:
            sess.close()
        marker = vs.owner_marker_path(root)
        try:
            mine = (root.is_dir() and not root.is_symlink() and marker.is_file()
                    and json.loads(marker.read_text(encoding="utf-8")).get("owner") == owner)
        except (OSError, ValueError, AttributeError):
            mine = False
        if mine:
            shutil.rmtree(root, ignore_errors=True)
    if vh.history_root().is_dir():
        with vh._db() as conn:
            conn.execute("DELETE FROM vault_versions WHERE owner_dir=?", (owner_dir,))
            conn.execute("DELETE FROM vault_undos WHERE owner_dir=?", (owner_dir,))
        _remove_path(str(vh.history_root() / vh._dir_part(owner_dir)))
    return int(pages or 0)


def rename_vault(old: str, new: str) -> int:
    """Renamed user's whole wiki folder (pages, memories, entities, skills, profile pages, trash) moves to the new
    name; index rows, search keys and page history follow. Returns files moved (a folder move counts 1); a
    page the new folder already holds stays behind (logged). The user page Profile/<old>.md becomes
    Profile/<new>.md."""
    from core.database import EntityIndex, EntityRelIndex, MemoryIndex, VaultChunk, VaultLink, VaultPage
    from sqlalchemy import text
    from src.vault import history as vh, search as vault_search, store as vs
    old, new = local_owner(old), local_owner(new)
    if not old or not new or old == new:
        return 0
    old_dir, new_dir = vs.owner_dir_name(old), vs.owner_dir_name(new)
    src, dst = vs.owner_root(old), vs.owner_root(new)
    moved = 0
    with vs._LOCK:
        marker = vs.owner_marker_path(src)
        try:
            mine = (src.is_dir() and not src.is_symlink() and marker.is_file()
                    and json.loads(marker.read_text(encoding="utf-8")).get("owner") == old)
        except (OSError, ValueError, AttributeError):
            mine = False
        if mine and old_dir != new_dir:
            if not dst.exists():
                os.replace(src, dst)
                moved = 1
            else:
                for child in sorted(src.rglob("*"), key=lambda p: len(p.parts)):
                    if not child.is_file() or child.is_symlink() or child.name == marker.name:
                        continue
                    target = dst / child.relative_to(src)
                    if target.exists():
                        logger.warning("Vault rename %s -> %s: %s exists, left in place", old, new,
                                       child.relative_to(src))
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(child, target)
                    moved += 1
            vs.owner_marker_path(dst).write_text(json.dumps({"owner": new}), encoding="utf-8")
        sess = vs._default_session()
        try:
            from core.database import VaultDocLink
            for model in (VaultPage, VaultChunk, VaultLink, VaultDocLink, MemoryIndex, EntityIndex, EntityRelIndex):
                sess.query(model).filter(model.owner == old).update({"owner": new}, synchronize_session=False)
            if vault_search.ensure_schema(sess):
                sess.execute(text(f"UPDATE {vault_search._FTS} SET owner_key = :n WHERE owner_key = :o"),
                             {"n": vault_search._okey(new), "o": vault_search._okey(old)})
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    if old_dir != new_dir and vh.history_root().is_dir():
        with vh._db() as conn:
            conn.execute("UPDATE vault_versions SET owner_dir=?, owner=? WHERE owner_dir=?", (new_dir, new, old_dir))
            conn.execute("UPDATE vault_undos SET owner_dir=? WHERE owner_dir=?", (new_dir, old_dir))
        h_src, h_dst = vh.history_root() / vh._dir_part(old_dir), vh.history_root() / vh._dir_part(new_dir)
        if h_src.is_dir() and not h_dst.exists():
            os.replace(h_src, h_dst)
        elif h_src.is_dir():
            for page_dir in h_src.iterdir():
                if page_dir.is_dir() and not (h_dst / page_dir.name).exists():
                    os.replace(page_dir, h_dst / page_dir.name)
    from src.vault import library
    library.follow_owner_rename(old, new)
    return moved


def owner_tables() -> list:
    """Every mapped table with an ``owner`` column (the user purge / rename sweep list)."""
    from core.database import Base
    return sorted({m.class_.__table__.name for m in Base.registry.mappers
                   if "owner" in getattr(m.class_, "__table__").c})


def _purge_owner_chats(owner: str) -> int:
    """Purged user's chats in one transaction (hooks, files and state as a chat purge)."""
    from core.database import Session as DbSession, SessionLocal
    from src.data import trash
    with SessionLocal() as db:
        sids = [r[0] for r in db.query(DbSession.id).filter(DbSession.owner == owner).all()]
    if not sids:
        return 0
    after = trash.chats_deleting(sids)

    def _commit() -> bool:
        with SessionLocal() as tx:
            trash.delete_chat_rows(tx, sids)
            tx.commit()
        return True
    trash.retry_busy(_commit)
    trash.chats_deleted(owner, sids, after)
    return len(sids)


def _purge_owner_research(owner: str) -> int:
    """Purged user's research report files (live and Trash)."""
    from pathlib import Path
    from src.constants import DEEP_RESEARCH_DIR, RESEARCH_TRASH_DIR
    n = 0
    for folder in (Path(DEEP_RESEARCH_DIR), Path(RESEARCH_TRASH_DIR)):
        if not folder.is_dir():
            continue
        for path in folder.glob("*.json"):
            if not path.is_file() or path.is_symlink():
                continue
            data = _read_json(str(path))
            if isinstance(data, dict) and str(data.get("owner") or "").strip().lower() == owner:
                _remove_path(str(path))
                n += 1
    return n


def _purge_owner_rows(owner: str) -> int:
    """Every owner-scoped table's rows of a purged user, one transaction; rows of child tables with a plain (no
    cascade) foreign key to them go first."""
    from sqlalchemy import text
    from core.database import Base, SessionLocal
    from src.data import trash
    tables = {t: Base.metadata.tables[t] for t in owner_tables() if t in Base.metadata.tables}
    children = []
    for child in Base.metadata.tables.values():
        for fk in child.foreign_keys:
            parent = fk.column.table.name
            if parent in tables and child.name != parent and not (fk.ondelete or "").strip():
                children.append((child.name, fk.parent.name, parent, fk.column.name))
    counts: dict = {}

    def _commit() -> bool:
        counts.clear()
        with SessionLocal() as tx:
            have = {r[0] for r in tx.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
            for child, col, parent, pcol in children:
                if child in have and parent in have:
                    tx.execute(text(f'DELETE FROM "{child}" WHERE "{col}" IN '
                                    f'(SELECT "{pcol}" FROM "{parent}" WHERE lower(owner) = :o)'), {"o": owner})
            for name in tables:
                if name in have:
                    n = tx.execute(text(f'DELETE FROM "{name}" WHERE lower(owner) = :o'), {"o": owner}).rowcount
                    if n:
                        counts[name] = int(n)
            tx.commit()
        return True
    trash.retry_busy(_commit)
    return sum(counts.values())


def _keyvault_purge(owner: str) -> int:
    """Deleted user's Vault store."""
    from src.trust.keyvault import store as keyvault
    return keyvault.purge_owner(owner)


def _keyvault_rename(old: str, new: str) -> int:
    """re-encrypt Vault under new name's key."""
    from src.trust.keyvault import store as keyvault
    return keyvault.rename_owner(old, new)


def _move_owner_folders(old: str, new: Optional[str]) -> int:
    if new is None:
        for folder in _owner_folders(old):
            _remove_path(folder)
        return 1
    return sum(_move_dir(s, d) for s, d in zip(_owner_folders(old), _owner_folders(new)))


def _move_templates_file(old: str, new: Optional[str]) -> bool:
    return _move_templates(old, new)


OWNER_STORE_MODULES = (
    "src.mail.owner_rows",
    "src.automations.audit", "src.automations.held_calls", "src.automations.notebook_jobs",
    "src.automations.suggestions",
    "src.automations.web_watch", "src.chat.message_undo", "src.data.bulk_tidy", "src.data.trash",
    "src.lookout.effects", "src.lookout.log", "src.mcp_host.held", "src.lookout.pane", "src.lookout.quality", "src.lookout.review",
    "src.memory.trash", "src.notify.share_inbox", "src.organise.cards", "src.organise.core",
    "src.organise.library_state", "src.organise.looked", "src.organise.page_tags", "src.organise.plan_cache", "src.skills.trash",
)

register_owner_store("prefs", purge=lambda o: _move_prefs_slot(o, None))
register_owner_store("tasks", purge=lambda o: _move_task_rows(o, None))
register_owner_store("entities", purge=_delete_entities)
register_owner_store("templates", _move_templates_file)
register_owner_store("persona_state", _move_persona_state)
register_owner_store("profile", lambda o, n: _move_profile(o, n))
register_owner_store("projects", purge=_purge_projects)
register_owner_store("organise_cards", purge=lambda o: _organise_cards(o, None))
register_owner_store("organise_harvest_marks", purge=lambda o: _organise_harvest_marks(o, None))
register_owner_store("effect_log_owners", _effect_log_owners)
register_owner_store("skill_history", _skill_history)
register_owner_store("knowledge_uses", purge=_knowledge_uses)
register_owner_store("lookout_effects", purge=_lookout_effects)
register_owner_store("workspace_files", purge=_workspace_files, rename=_workspace_files_rename)
register_owner_store("keyvault", purge=_keyvault_purge, rename=_keyvault_rename)
register_owner_store("skill_usage", purge=_skill_usage)
register_owner_store("owner_folders", _move_owner_folders)
register_owner_store("seen_marks", purge=lambda o: _seen_forget(o))
register_owner_store("vault", purge=_purge_vault, order=10)
register_owner_store("chats", purge=_purge_owner_chats, order=15)
register_owner_store("research_reports", purge=_purge_owner_research, order=15)
register_owner_store("uploads", purge=_purge_uploads, order=18)
register_owner_store("owner_rows", purge=_purge_owner_rows, order=20)


def registered_owner_stores() -> dict:
    """Every per-owner store (imports the modules that register their own)."""
    for name in OWNER_STORE_MODULES:
        try:
            importlib.import_module(name)
        except Exception as e:
            logger.warning("Owner store module %s not loaded: %s", name, e)
    return owner_stores()


def purge_owner_data(owner: str) -> dict:
    """Remove deleted user's data from every registered per-owner store."""
    owner = local_owner(owner)
    done: dict = {}
    if not owner:
        return done
    for name, entry in sorted(registered_owner_stores().items(), key=lambda kv: kv[1].order):
        try:
            done[name] = entry.move(owner, None)
        except Exception as e:
            logger.warning("Purge of %s for %s failed: %s", name, owner, e)
    return done


def rename_owner_data(old: str, new: str) -> dict:
    """Registered stores the SQL sweep misses follow a rename, plus comment / share-link authors."""
    old, new = local_owner(old), local_owner(new)
    done: dict = {}
    if not old or not new or old == new:
        return done
    for name, entry in sorted(registered_owner_stores().items(), key=lambda kv: kv[1].order):
        if not entry.rename_too:
            continue
        try:
            done[name] = entry.move(old, new)
        except Exception as e:
            logger.warning("Rename of %s for %s failed: %s", name, old, e)
    try:
        from sqlalchemy import text
        from core.database import SessionLocal
        with SessionLocal() as db:
            if _has_cols(db, "document_comments", ("author", "author_kind")):
                db.execute(text("UPDATE document_comments SET author = :n "
                                "WHERE author = :o AND author_kind = 'user'"), {"n": new, "o": old})
            if _has_cols(db, "document_share_links", ("created_by",)):
                db.execute(text("UPDATE document_share_links SET created_by = :n WHERE created_by = :o"),
                           {"n": new, "o": old})
            db.commit()
        done["doc_authors"] = True
    except Exception as e:
        logger.warning("Rename of document authors for %s failed: %s", old, e)
    return done
