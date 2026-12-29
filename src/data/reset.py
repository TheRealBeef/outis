"""Reset data (Settings > Data). Fresh start, no migrations.

Runs in one maintenance window after full backup; restart-safe via pending marker.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from src.data import registry as reg
from src.data.archive import ArchiveError

logger = logging.getLogger(__name__)

_managers: Dict[str, Any] = {}


class ResetBlocked(ArchiveError):
    """Reset refused (pending task sync, ...)."""


def configure(*, session_manager: Any = None, preset_manager: Any = None, skills_manager: Any = None,
              automation_scheduler: Any = None) -> None:
    _managers.update({k: v for k, v in (("session_manager", session_manager),
                                         ("preset_manager", preset_manager),
                                         ("skills_manager", skills_manager)) if v is not None})
    if automation_scheduler is not None:
        from src.data import maintenance as data_maintenance
        data_maintenance.configure(scheduler=automation_scheduler)


def _c():
    from src import constants
    return constants


# ── checks ────────────────────────────────────────────────────────────────

def pending_task_syncs() -> List[str]:
    """Owners with TickTick token and unpushed task edits."""
    from src.data.archive import _raw_db, existing_tables
    with _raw_db() as raw:
        if "task_items" not in existing_tables(raw):
            return []
        owners = [r[0] for r in raw.cursor().execute(
            "SELECT DISTINCT owner FROM task_items WHERE sync_pending IS NOT NULL AND sync_pending != ''")]
    try:
        from src.integrations.ticktick.sync import has_token
    except Exception:
        return []
    return [o or "" for o in owners if _safe(has_token, o or "")]


def _safe(fn, *args) -> bool:
    try:
        return bool(fn(*args))
    except Exception:
        return False


def live_work(advice: bool = True) -> List[str]:
    """Live work purge / restore would break (``advice``: with what to do about it)."""
    out: List[str] = []
    try:
        from src.chat.routes import chat as _cr
        from src.agent import runs as agent_runs
        live = set(getattr(_cr, "_active_streams", {}) or {})
        live |= {sid for sid in list(getattr(agent_runs, "_RUNS", {}) or {}) if agent_runs.is_active(sid)}
        if live:
            out.append(f"{len(live)} chat turn(s) are running." + (" Stop them or wait until they finish." if advice else ""))
    except Exception:
        pass
    try:
        from src.agent import subagents
        helpers = len(subagents.running())
        if helpers:
            out.append(f"{helpers} helper(s) are at work." + (" Stop them or wait until they finish." if advice else ""))
    except Exception:
        pass
    try:
        from src.research import pipeline as rp
        entries = list((getattr(rp, "_runs", {}) or {}).values())
        handler = getattr(rp, "_handler", None)
        if handler is not None:
            entries += list((getattr(handler, "_active_tasks", {}) or {}).values())
        if any(isinstance(e, dict) and e.get("status") == "running" for e in entries):
            out.append("Research is running." + (" Cancel it or wait until it finishes." if advice else ""))
    except Exception:
        pass
    try:
        from src.data.archive import _raw_db, existing_tables
        with _raw_db() as raw:
            if "background_tool_jobs" in existing_tables(raw):
                n = raw.cursor().execute(
                    "SELECT COUNT(*) FROM background_tool_jobs WHERE status = 'running'").fetchone()[0]
                if n:
                    out.append(f"{n} background tool job(s) are running." + (" Wait until they finish." if advice else ""))
    except Exception:
        pass
    return out


def _cancel_task(task) -> None:
    """Cancel an asyncio task from a worker thread (on its own loop)."""
    if task is None or task.done():
        return
    try:
        task.get_loop().call_soon_threadsafe(task.cancel)
    except RuntimeError:
        task.cancel()


def stop_live_work() -> Dict[str, int]:
    """Reset stops live work itself: helpers, chat turns, research runs, shell background jobs. Returns {kind:
    count stopped}."""
    out = {"chat_turns": 0, "helpers": 0, "research": 0, "jobs": 0}
    try:
        from src.agent import subagents
        out["helpers"] = subagents.stop_running("the data is reset")
    except Exception:
        logger.warning("Reset: helpers not stopped", exc_info=True)
    try:
        from src.agent import runs as agent_runs
        for sid, run in list((getattr(agent_runs, "_RUNS", {}) or {}).items()):
            task = getattr(run, "task", None)
            if agent_runs.is_active(sid) and task is not None and not task.done():
                run.user_stopped = True
                _cancel_task(task)
                out["chat_turns"] += 1
    except Exception:
        logger.warning("Reset: chat turns not stopped", exc_info=True)
    try:
        from src.research import pipeline as rp
        entries = list((getattr(rp, "_runs", {}) or {}).values())
        handler = getattr(rp, "_handler", None)
        if handler is not None:
            entries += list((getattr(handler, "_active_tasks", {}) or {}).values())
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("status") != "running":
                continue
            researcher = entry.get("researcher")
            if researcher is not None:
                try:
                    researcher.cancel()
                except Exception:
                    pass
            _cancel_task(entry.get("task"))
            entry["status"] = "cancelled"
            out["research"] += 1
    except Exception:
        logger.warning("Reset: research not cancelled", exc_info=True)
    try:
        from src.agent import autonomy
        from src.data.archive import _raw_db, existing_tables
        with _raw_db() as raw:
            rows = raw.cursor().execute(
                "SELECT id, session_id, owner FROM background_tool_jobs WHERE status = 'running'").fetchall() \
                if "background_tool_jobs" in existing_tables(raw) else []
        for job_id, sid, owner in rows:
            res = autonomy.stop_job(sid, owner, job_id)
            if isinstance(res, dict) and not res.get("error"):
                out["jobs"] += 1
    except Exception:
        logger.warning("Reset: background jobs not stopped", exc_info=True)
    return out


def sync_task_edits() -> int:
    """Reset sends unsent task edits to TickTick itself (one sync per owner). Returns owners synced."""
    from src.data import maintenance as data_maintenance
    try:
        from src.integrations.ticktick import sync as ticktick_sync
    except Exception:
        return 0
    n = 0
    for owner in pending_task_syncs():
        try:
            data_maintenance.on_scheduler(lambda o=owner: ticktick_sync.pull(o),
                                          timeout=float(_c().DATA_RESET_SYNC_TIMEOUT_SECONDS))
            n += 1
        except Exception:
            logger.warning("Reset: TickTick sync for %s failed", owner or "(single user)", exc_info=True)
    return n


def stopped_text(stopped: Dict[str, int]) -> List[str]:
    """{kind: n} -> ["2 chat turns", ...] (only kinds with a count)."""
    words = {"task_syncs": ("TickTick sync", "TickTick syncs"), "automations": ("automation run", "automation runs"),
             "chat_turns": ("chat turn", "chat turns"), "helpers": ("helper", "helpers"), "research": ("research run", "research runs"),
             "jobs": ("background job", "background jobs")}
    return [f"{n} {words[k][0] if n == 1 else words[k][1]}" for k, n in stopped.items() if n and k in words]


def _settle(timeout: float) -> List[str]:
    """Wait up to ``timeout`` for stopped work to end; returns what still runs."""
    deadline = time.monotonic() + timeout
    busy = live_work()
    while busy and time.monotonic() < deadline:
        time.sleep(0.2)
        busy = live_work()
    return busy


def preflight() -> Dict[str, Any]:
    """What reset would do, and whether it may run now. Live work and unsent task edits do not block:
    ``will_stop`` names them; Reset stops / syncs them itself."""
    blocked = []
    will_stop = live_work(advice=False)
    if pending_task_syncs():
        will_stop.append("Unsent task edits are sent to TickTick first.")
    from src.data import maintenance as data_maintenance
    if data_maintenance.active():
        blocked.append(f"Busy: {data_maintenance.status().get('reason') or 'a data job'} is running.")
    return {
        "blocked": blocked,
        "will_stop": will_stop,
        "purge": [{"id": a.id, "label": a.label} for a in reg.purged_areas()],
        "keep": [{"id": a.id, "label": a.label} for a in reg.AREAS if a.reset == reg.KEEP],
        "vault_external": bool(os.environ.get("OUTIS_VAULT_DIR")),
    }


# ── pending marker (restart-safe) ─────────────────────────────────────────

def _mark(pending: Optional[Dict[str, Any]]) -> None:
    from core.atomic_io import atomic_write_json
    path = _c().DATA_MAINTENANCE_FILE
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    if pending is None:
        data.pop("pending", None)
    else:
        data["pending"] = pending
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write_json(path, data, indent=2)


def _pending() -> Optional[Dict[str, Any]]:
    try:
        with open(_c().DATA_MAINTENANCE_FILE, encoding="utf-8") as fh:
            value = json.load(fh).get("pending")
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, AttributeError):
        return None


# ── purge ─────────────────────────────────────────────────────────────────

def _remove(path: Path) -> bool:
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
            return True
        if path.exists() or path.is_symlink():
            path.unlink()
            return True
    except OSError as exc:
        logger.warning("Reset: could not remove %s: %s", path, exc)
    return False


def _purge_tables() -> Dict[str, int]:
    from src.data.archive import _raw_db, existing_tables
    names: List[str] = []
    for a in reg.purged_areas():
        names.extend(a.tables)
        names.extend(a.purge_tables)
    names.extend(reg.TASKS_CACHE_TABLES)
    out: Dict[str, int] = {}
    with _raw_db() as raw:
        have = existing_tables(raw)
        cur = raw.cursor()
        try:
            cur.execute("BEGIN IMMEDIATE")
            for t in names:
                if t in have:
                    out[t] = cur.execute(f'DELETE FROM "{t}"').rowcount
            raw.commit()
        except BaseException:
            raw.rollback()
            raise
    return out


def _purge_paths() -> int:
    names: List[str] = []
    for a in reg.purged_areas():
        names.extend(a.paths)
        names.extend(a.purge_paths)
    names.extend(reg.CACHE_PATHS)
    n = 0
    for a in reg.purged_areas():
        for name in a.purge_top_files:
            folder = Path(reg.path_of(name))
            if folder.is_dir():
                for child in folder.iterdir():
                    if child.is_file() or child.is_symlink():
                        n += int(_remove(child))
    from core.json_store import BAK_SUFFIX
    for name in names:
        path = Path(reg.path_of(name))
        was_dir = path.is_dir()
        if _remove(path):
            n += 1
        bak = Path(str(path) + BAK_SUFFIX)
        if bak.is_file():
            _remove(bak)
        if was_dir:
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
    return n


def _purge_vault(owners) -> int:
    """Every owner's vault folder and history store. Hard delete: backup is undo."""
    from src.vault import store as vs
    n = 0
    with vs._LOCK:
        for _owner, root in owners:
            if _remove(root):
                n += 1
        _remove(Path(_c().VAULT_HISTORY_DIR))
    try:
        from src.vault.manual import installer as manual_installer
        manual_installer.reset_cache()
    except Exception:
        pass
    return n


def _clear_task_sync_cursors() -> int:
    """Clear owners' TickTick cursors; token / reminders-sent kept."""
    from src.settings.routes.prefs import PREFS_LOCK, _load, _save
    from src.integrations.ticktick.sync import PREF_STATE
    n = 0
    with PREFS_LOCK:
        data = _load()
        if PREF_STATE in data:
            data.pop(PREF_STATE, None)
            n += 1
        users = data.get("_users")
        if isinstance(users, dict):
            for slot in users.values():
                if isinstance(slot, dict) and PREF_STATE in slot:
                    slot.pop(PREF_STATE, None)
                    n += 1
        if n:
            _save(data)
    return n


def _reset_memory_state() -> None:
    sm = _managers.get("session_manager")
    if sm is not None:
        try:
            sm.sessions.clear()
        except Exception:
            pass
    pm = _managers.get("preset_manager")
    if pm is not None:
        try:
            pm.presets = pm.load()
        except Exception:
            logger.warning("Reset: personas did not reload", exc_info=True)
    try:
        from src.settings import store as settings
        settings._invalidate_caches()
    except Exception:
        pass


def purge(say: Callable[[str], None]) -> Dict[str, Any]:
    from src.vault import store as vs
    owners = vs.known_owner_roots()
    say("Deleting database rows")
    tables = _purge_tables()
    say("Deleting files")
    paths = _purge_paths()
    say("Deleting the wiki")
    vault = _purge_vault(owners)
    cursors = _clear_task_sync_cursors()
    _reset_memory_state()
    return {"rows": sum(tables.values()), "tables": tables, "paths": paths, "vault_owners": vault,
            "task_cursors": cursors, "owners": [o for o, _r in owners]}


def reinstall(owners: List[Optional[str]], say: Callable[[str], None]) -> Dict[str, Any]:
    """First-start content: Manual/, Templates/Daily.md, built-in skills."""
    from src.vault.manual import installer as manual_installer
    from src.vault import extras as vault_extras, store as vs
    say("Reinstalling the manual")
    done = 0
    for owner in owners or [None]:
        try:
            root = vs.owner_root(owner, create=True)
            manual_installer.install(owner, force=True)
            vault_extras._template(root)
            done += 1
        except Exception:
            logger.warning("Reset: reinstall for %s failed", vs.owner_dir_name(owner), exc_info=True)
    skills = 0
    sk = _managers.get("skills_manager")
    if sk is not None:
        try:
            from src.skills.builtin import install_builtin_skills
            skills = install_builtin_skills(sk, ())
        except Exception:
            logger.warning("Reset: built-in skills not reinstalled", exc_info=True)
    try:
        vs.scan_all()
    except Exception:
        logger.warning("Reset: wiki scan after reinstall failed", exc_info=True)
    automations = reseed_automations(owners, say)
    return {"owners": done, "skills": skills, "automations": automations}


def _auth_users() -> List[str]:
    from core.owner_identity import account_names
    return account_names(include_fixtures=True)


def reseed_automations(owners: List[Optional[str]], say: Callable[[str], None]) -> int:
    """Seed built-in automations for every user."""
    from src.data import maintenance as data_maintenance
    sched = data_maintenance.scheduler()
    if sched is None:
        return 0
    names = sorted({*(o for o in owners if o), *_auth_users()})
    if not names:
        return 0
    say("Restoring the built-in automations")

    async def _seed() -> int:
        n = 0
        for owner in names:
            try:
                await sched.ensure_defaults(owner)
                n += 1
            except Exception:
                logger.warning("Reset: built-in automations for %s not restored", owner, exc_info=True)
        return n
    try:
        return int(data_maintenance.on_scheduler(_seed, timeout=60) or 0)
    except Exception:
        logger.warning("Reset: built-in automations not restored", exc_info=True)
        return 0


def _backup_current(backup_id: Optional[str]) -> bool:
    """``backup_id`` is full backup of current data."""
    from src.data import archive as data_archive, backups as data_backups
    if not backup_id:
        return False
    try:
        path = data_backups.path_for(backup_id)
    except FileNotFoundError:
        return False
    try:
        with data_archive.Archive(str(path)) as arc:
            m = arc.manifest or {}
            if not arc.trusted or m.get("kind") != "backup" or set(m.get("areas") or []) != set(reg.AREA_IDS):
                return False
            return m.get("fingerprint") == data_archive.fingerprint(reg.AREA_IDS)
    except ArchiveError:
        return False


def make_backup(*, user: Optional[str], passphrase: Optional[str] = None,
                say: Callable[[str], None] = lambda _m: None, include_vectors: bool = False,
                prune_old: bool = True) -> Dict[str, Any]:
    """Full backup inside maintenance window. ``include_vectors``, ``prune_old``."""
    from src.data import backups as data_backups, maintenance as data_maintenance
    with data_maintenance.window("backup"):
        return data_backups.create("backup", area_ids=reg.AREA_IDS, user=user, passphrase=passphrase,
                                   progress=say, include_vectors=include_vectors, prune_old=prune_old)


def run_reset(*, user: Optional[str], backup_id: Optional[str], passphrase: Optional[str] = None,
              say: Callable[[str], None] = lambda _m: None, include_vectors: bool = False) -> Dict[str, Any]:
    from src.data import backups as data_backups, maintenance as data_maintenance
    pre = preflight()
    if pre["blocked"]:
        raise ResetBlocked(" ".join(pre["blocked"]))
    stopped: Dict[str, int] = {}
    if pending_task_syncs():
        say("Sending task edits to TickTick")
        stopped["task_syncs"] = sync_task_edits()
        if pending_task_syncs():
            raise ResetBlocked("Some task edits could not be sent to TickTick, so nothing was deleted. "
                               "Check the TickTick connection in Tasks, then try again.")
    if live_work():
        say("Stopping running work")
        stopped.update(stop_live_work())
        busy = _settle(float(_c().DATA_RESET_CANCEL_WAIT_SECONDS))
        if busy:
            raise ResetBlocked("Nothing was deleted: some work did not stop. " + " ".join(busy))
    with data_maintenance.window("reset"):
        if pending_task_syncs():
            raise ResetBlocked("Some task edits are not in TickTick yet, so nothing was deleted. Try again.")
        busy = live_work()
        if busy:
            raise ResetBlocked("Nothing was deleted: " + " ".join(busy))
        data_maintenance.wait_task_syncs()
        say("Cancelling running automations")
        stopped["automations"] = data_maintenance.cancel_automation_runs()
        backup = None
        if _backup_current(backup_id):
            backup = next((b for b in data_backups.list_backups() if b["id"] == backup_id), {"id": backup_id})
        else:
            say("Making a full backup")
            backup = data_backups.create("backup", area_ids=reg.AREA_IDS, user=user, passphrase=passphrase,
                                         progress=say, include_vectors=include_vectors)
        _mark({"kind": "reset", "backup": backup.get("id"), "at": time.time()})
        result = purge(say)
        result["reinstalled"] = reinstall(result["owners"], say)
        _mark(None)
    data_maintenance.resume_task_syncs()
    _start_reindex("reset")
    logger.info("Reset data by %s: %d rows, %d stores, wiki of %d owner(s) deleted; backup %s",
                user or "admin", result["rows"], result["paths"], result["vault_owners"], backup.get("id"))
    return {"backup": backup, "stopped": stopped_text(stopped), **{k: v for k, v in result.items() if k != "tables"}}


def _start_reindex(reason: str) -> None:
    try:
        from src.models import reindex_job
        reindex_job.start(reason=reason)
    except Exception:
        logger.info("Re-index after %s not started", reason, exc_info=True)


def _undo_hint(backup_id: Optional[str]) -> str:
    if backup_id:
        return (f"Some parts may be half restored. The backup {backup_id} made just before holds your data "
                "as it was: restore it from Backups, or run the import again.")
    return "Run the import again: merge adds only what is not here yet."


def interrupted_notice() -> Optional[Dict[str, Any]]:
    """restart-cut import notice on Data page."""
    try:
        with open(_c().DATA_MAINTENANCE_FILE, encoding="utf-8") as fh:
            value = json.load(fh).get("interrupted")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(value, dict):
        return None
    try:
        if time.time() - float(value.get("at") or 0) > float(_c().DATA_INTERRUPTED_NOTICE_SECONDS):
            return None
    except (TypeError, ValueError):
        return None
    return value


def _clear_interrupted() -> None:
    if interrupted_notice() is None:
        return
    from core.atomic_io import atomic_write_json
    path = _c().DATA_MAINTENANCE_FILE
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and data.pop("interrupted", None) is not None:
            atomic_write_json(path, data, indent=2)
    except (OSError, ValueError):
        logger.info("Could not clear the interrupted-import notice", exc_info=True)


def _note_interrupted_import(pending: Dict[str, Any]) -> None:
    from core.atomic_io import atomic_write_json
    path = _c().DATA_MAINTENANCE_FILE
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    backup_id = pending.get("backup") if isinstance(pending.get("backup"), str) else None
    data.pop("pending", None)
    data["interrupted"] = {"kind": "import", "backup": backup_id, "at": time.time(),
                           "message": "A restart cut off an import. " + _undo_hint(backup_id)}
    atomic_write_json(path, data, indent=2)


def resume_interrupted() -> bool:
    """Startup: finish crash-cut reset. Cut import leaves notice."""
    from src.data import maintenance as data_maintenance
    pending = _pending()
    if pending and pending.get("kind") == "import":
        logger.warning("An import was cut off by a restart (backup %s)", pending.get("backup"))
        _note_interrupted_import(pending)
        return False
    if not pending or pending.get("kind") != "reset":
        return False
    logger.warning("Finishing the data reset a restart interrupted (backup %s)", pending.get("backup"))
    from src.vault import store as vs
    owners = [o for o, _r in vs.known_owner_roots()]
    with data_maintenance.window("reset"):
        purge(lambda _m: None)
        reinstall(owners, lambda _m: None)
        _mark(None)
    _start_reindex("reset")
    return True


def after_import(summary: Dict[str, Any], area_ids, user: Optional[str] = None) -> None:
    """Rebuild in-memory state and indexes after import."""
    from src.vault import store as vs
    ids = set(area_ids)
    if "chats" in ids:
        sm = _managers.get("session_manager")
        if sm is not None:
            try:
                sm.sessions.clear()
                sm.load_sessions()
            except Exception:
                logger.warning("Import: chats did not reload", exc_info=True)
    if "personas" in ids:
        pm = _managers.get("preset_manager")
        if pm is not None:
            try:
                pm.presets = pm.load()
            except Exception:
                pass
    if "skills" in ids and _managers.get("skills_manager") is not None:
        try:
            from src.skills.builtin import install_builtin_skills
            install_builtin_skills(_managers["skills_manager"], ())
        except Exception:
            pass
    try:
        from src.settings import store as settings
        settings._invalidate_caches()
    except Exception:
        pass
    if reg.vault_categories_of(ids):
        from src.vault import history as vault_history
        with vault_history.actor("system", reason="import"):
            vs.scan_all()
        try:
            from src.vault.manual import installer as manual_installer
            manual_installer.install_all()
        except Exception:
            pass
    _start_reindex("import")


def run_import(path: str, *, user: Optional[str], area_ids, modes: Optional[Dict[str, str]] = None,
               passphrase: Optional[str] = None, name: str = "",
               say: Callable[[str], None] = lambda _m: None) -> Dict[str, Any]:
    """Import zip. Signed: restore chosen areas in window. Other: markdown to ``Inbox/`` untrusted."""
    from src.data import archive as data_archive, maintenance as data_maintenance
    from src.data.owner_data import local_owner
    with data_archive.Archive(path) as arc:
        if not arc.trusted:
            say("Importing pages into Inbox/")
            return data_archive.import_foreign(arc, local_owner(user) or None, name=name)
        ids = [a for a in area_ids if a in arc.areas()]
        busy = live_work()
        if busy:
            raise ResetBlocked(" ".join(busy))
        with data_maintenance.window("import"):
            busy = live_work()
            if busy:
                raise ResetBlocked(" ".join(busy))
            data_maintenance.wait_task_syncs()
            replaced = [a for a in ids if (modes or {}).get(a) != "merge"]
            backup = None
            if replaced:
                from src.data import backups as data_backups
                say("Backing up the areas the import replaces")
                backup = data_backups.create("backup", area_ids=replaced, user=user, progress=say)
            backup_id = (backup or {}).get("id")
            _mark({"kind": "import", "backup": backup_id, "areas": ids, "at": time.time()})
            from src.trust import review as trust_review
            with trust_review.import_window(move_baseline="memories" in ids):
                try:
                    summary = data_archive.restore(arc, area_ids=ids, modes=modes, passphrase=passphrase,
                                                   progress=say)
                except Exception as exc:
                    _mark(None)
                    if isinstance(exc, ArchiveError):
                        raise
                    from core.disk_full import message_for
                    raise ArchiveError(f"The import stopped part way: {message_for(exc)} "
                                       + _undo_hint(backup_id)) from exc
                from src.app import convert_lead_chats
                try:
                    convert_lead_chats.convert(restored=True)
                    convert_lead_chats.plain_pages()
                except Exception:
                    logger.exception("Lead chats of the restored data not converted; tried again at the next start")
                if backup is not None:
                    summary["backup"] = backup
                say("Rebuilding indexes")
                after_import(summary, ids, user=user)
            _mark(None)
            _clear_interrupted()
        data_maintenance.resume_task_syncs()
    logger.info("Import by %s: %s", user or "admin", {k: v.get("mode") for k, v in summary["areas"].items()})
    return summary
