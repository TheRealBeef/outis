"""Bulk tidy runs for tool actions. Journaled, undoable."""
from __future__ import annotations

import os
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.constants import (
    BULK_TIDY_ARCHIVE_DAYS, BULK_TIDY_JOURNAL_FILE, BULK_TIDY_JOURNAL_KEEP, BULK_TIDY_MAX_ITEMS,
    ENTITY_DUP_NAME_SIMILAR, ENTITY_DUP_SIMILAR_MAX_ROWS, ENTITY_UPCOMING_DAYS, ENTITY_UPCOMING_MAX_DAYS,
)

from core.json_store import OwnerKeyedStore, register_owner_store
from core.jsonutil import loads_or

_LOCK = threading.RLock()


class BulkError(Exception):
    """Bulk call that cannot run (no selection, unknown folder, ...)."""


def _list_arg(value: Any) -> List[str]:
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple, set)):
        items = value
    else:
        items = re.split(r"[,\n]", str(value))
    return [str(v).strip() for v in items if str(v).strip()]


def _tags_arg(value: Any) -> List[str]:
    return [t.lstrip("#").strip() for t in _list_arg(value) if t.lstrip("#").strip()]


def _bool(value: Any) -> bool:
    return value is True or str(value).strip().lower() in ("true", "1", "yes")


def _days(value: Any, default: int) -> int:
    try:
        return max(1, min(int(value), 3650))
    except (TypeError, ValueError):
        return default


def _new_run_id() -> str:
    return "bulk-" + uuid.uuid4().hex[:12]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


_JOURNAL = OwnerKeyedStore(lambda: BULK_TIDY_JOURNAL_FILE, ensure_ascii=False, json_default=str)
register_owner_store("bulk_tidy_journal", _JOURNAL)


def _journal_load() -> Dict[str, List[Dict[str, Any]]]:
    return _JOURNAL.read()


def _journal_save(data: Dict[str, List[Dict[str, Any]]]) -> None:
    _JOURNAL.write(data)


def _okey(owner: Optional[str]) -> str:
    return str(owner or "")


def record_run(owner: Optional[str], run: Dict[str, Any]) -> None:
    with _LOCK:
        data = _journal_load()
        runs = [r for r in data.get(_okey(owner), []) if r.get("id") != run["id"]]
        runs.append({**run, "created": _utcnow().isoformat(timespec="seconds")})
        data[_okey(owner)] = runs[-BULK_TIDY_JOURNAL_KEEP:]
        _journal_save(data)


def get_run(owner: Optional[str], run_id: str) -> Optional[Dict[str, Any]]:
    with _LOCK:
        for run in _journal_load().get(_okey(owner), []):
            if run.get("id") == run_id:
                return run
    return None


def list_runs(owner: Optional[str]) -> List[Dict[str, Any]]:
    with _LOCK:
        return list(reversed(_journal_load().get(_okey(owner), [])))


def _mark_undone(owner: Optional[str], run_id: str) -> None:
    with _LOCK:
        data = _journal_load()
        for run in data.get(_okey(owner), []):
            if run.get("id") == run_id:
                run["undone"] = True
        _journal_save(data)


def undo(owner: Optional[str], run_id: str) -> Dict[str, Any]:
    """Revert bulk run. Owner's own runs only."""
    run_id = str(run_id or "").strip()
    from src.data.run_records import claim_undo
    with claim_undo("bulk_tidy", (_okey(owner), run_id), BulkError(f"Run {run_id} was already undone.")):
        run = get_run(owner, run_id)
        if run is None:
            raise BulkError(f"No bulk run {run_id!r} to undo (only your recent runs are kept).")
        if run.get("undone"):
            raise BulkError(f"Run {run_id} was already undone.")
        return _undo_claimed(owner, run_id, run)


def _undo_claimed(owner: Optional[str], run_id: str, run: Dict[str, Any]) -> Dict[str, Any]:
    kind = run.get("kind")
    if kind == "vault":
        from src.vault import history as vault_history
        try:
            out = vault_history.undo(owner or None, job=run_id)
        except vault_history.HistoryError as exc:
            raise BulkError(str(exc)) from exc
        result = {"undone": out["undone"], "conflicts": out["conflicts"],
                  "items": [p.get("path") for p in out["pages"] if p.get("status") in ("restored", "removed")]}
        _drop_empty_folders(owner, run.get("folders") or [])
    elif kind == "tasks":
        result = _undo_tasks(owner, run)
    elif kind == "documents":
        result = _undo_documents(owner, run)
    elif kind == "list":
        result = _undo_list(owner, run_id, run)
    else:
        raise BulkError(f"Run {run_id} cannot be undone.")
    _mark_undone(owner, run_id)
    return {"id": run_id, "area": run.get("area"), "op": run.get("op"), **result}


def _run_coro(make):
    """Run ``make()`` coroutine from sync code (own loop; another thread when one is running)."""
    import asyncio
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(make())
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(make())).result()


_INTERNAL_UNDO = {
    "entity_link": "src.entities.store:undo_link",
    "entity_unlink": "src.entities.store:undo_unlink",
    "entity_merge": "src.entities.store:undo_merge",
    "task_list": "src.tools.impl.todos:undo_list_update",
    "task_arrange": "src.tasks.arrange:undo_arrange",
    "task_new_list": "src.tasks.arrange:undo_new_list",
    "task_folder": "src.tasks.arrange:undo_folder",
    "task_filter": "src.tasks.arrange:undo_filter",
    "task_day_plan": "src.tasks.arrange:undo_day_plan",
    "task_template": "src.tools.impl.todos:undo_template_delete",
    "research_source": "src.research.store:undo_source_override",
    "doc_reply": "src.documents.comments:undo_agent_reply",
    "session_name": "src.tools.impl.session_tools:undo_rename",
    "review_issue": "src.lookout.review:undo_clear",
    "project_create": "src.projects.compose:undo_create",
    "project_chat": "src.projects.compose:undo_chat",
    "project_card": "src.projects.compose:undo_card",
    "project_note": "src.projects.record:undo_note",
    "project_section": "src.projects.compose:undo_section",
    "project_log_change": "src.projects.log_book:undo_change",
    "project_idea": "src.projects.ideas:undo_place",
    "project_keep": "src.projects.log_book:undo_keep",
    "visual_replace": "src.tools.impl.visuals:undo_replace",
}


def _undo_list(owner: Optional[str], run_id: str, run: Dict[str, Any]) -> Dict[str, Any]:
    """list-form run: its vault job, then each item's step, newest first.

    Steps: trash (restore), discard (new item -> Trash), job (vault job undo), call (inverse tool call),
    internal (``_INTERNAL_UNDO`` reversal; raises when the item changed since).
    """
    from src.vault import history as vault_history
    undone, conflicts, items = 0, 0, []
    if run.get("vault_job"):
        try:
            out = vault_history.undo(owner or None, job=run_id)
            undone += out["undone"]
            conflicts += out["conflicts"]
            items += [p.get("path") for p in out["pages"] if p.get("status") in ("restored", "removed")]
        except vault_history.HistoryError:
            pass
    for step in reversed(run.get("steps") or []):
        op = step.get("op")
        try:
            if op == "trash":
                from src.data import trash
                trash.restore(owner or None, step["source"], step["id"])
                label = f"{step['source']} {step['id']}"
            elif op == "discard":
                from src.data import trash
                trash.trash(owner or None, step["source"], step["id"])
                label = f"{step['source']} {step['id']}"
            elif op == "job":
                out = vault_history.undo(owner or None, job=step["job"])
                conflicts += out["conflicts"]
                if not out["undone"]:
                    continue
                label = f"job {step['job']}"
            elif op == "internal":
                import importlib
                mod, attr = _INTERNAL_UNDO[str(step.get("name"))].split(":")
                getattr(importlib.import_module(mod), attr)(owner, **dict(step.get("args") or {}))
                label = str(step.get("label") or step.get("name"))
            elif op == "call":
                from core import hooks
                runs = hooks.callbacks("list_forms.undo_call")
                if not runs:
                    raise BulkError("no undo runner")
                res = _run_coro(lambda: runs[0](owner, step["tool"], step["args"]))
                if not isinstance(res, dict) or res.get("error") or res.get("exit_code") not in (0, None):
                    conflicts += 1
                    continue
                label = f"{step['args'].get('action')} {next(iter(v for k, v in step['args'].items() if k != 'action'), '')}"
            else:
                continue
        except Exception as exc:
            import logging
            logging.getLogger(__name__).info("list undo step %s skipped: %s", op, exc)
            conflicts += 1
            continue
        undone += 1
        items.append(label)
    return {"undone": undone, "conflicts": conflicts, "items": items}


def _drop_empty_folders(owner: Optional[str], folders: List[str]) -> None:
    """Drop empty folders a Wiki Improve run made, on Undo."""
    from src.vault import store as vs
    root = vs.owner_root(owner or None)
    for rel in sorted({str(f) for f in folders if f}, key=lambda f: -f.count("/")):
        try:
            path = vs.confine(root, rel)
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        except (OSError, vs.VaultError):
            continue


def render_undo(out: Dict[str, Any]) -> str:
    text = f"Undid bulk run {out['id']} ({out.get('area')} {out.get('op')}): {out.get('undone', 0)} item(s) put back."
    if out.get("conflicts"):
        text += f" {out['conflicts']} changed again since and were left as they are."
    return text


def report(run_id: Optional[str], area: str, op: str, changed: List[str], *, skipped: Iterable[str] = (),
           dry_run: bool = False, verb: str = "Changed", extra: str = "") -> Dict[str, Any]:
    """Bulk run result: headline, items, undo id."""
    skipped = list(skipped)
    if dry_run:
        head = f"Dry run, nothing changed: {len(changed)} {area} item(s) would be {verb.lower()}."
    elif not changed:
        head = f"Nothing to change ({area} {op})."
    else:
        head = f"{verb} {len(changed)} {area} item(s)."
    lines = [head]
    if extra:
        lines.append(extra)
    lines += [f"- {c}" for c in changed[:50]]
    if len(changed) > 50:
        lines.append(f"- ... and {len(changed) - 50} more")
    if skipped:
        lines.append(f"Skipped {len(skipped)}: " + "; ".join(skipped[:10]))
    if run_id and changed and not dry_run:
        lines.append(f"Undo: the same action with undo=\"{run_id}\".")
    out = {"response": "\n".join(lines), "exit_code": 0,
           "bulk_report": {"run_id": None if dry_run or not changed else run_id, "area": area, "op": op,
                           "changed": changed, "skipped": skipped, "dry_run": dry_run}}
    return out


def _vault_author():
    from src.vault import history as vault_history
    cur = vault_history.current()
    author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "system"
    return author, cur.get("session")


def _vault_run(run_id: str, reason: str):
    from src.vault import history as vault_history
    author, session = _vault_author()
    return vault_history.actor(author, session=session, job=run_id, reason=reason)


def wiki_select(owner: Optional[str], args: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Wiki pages a bulk call selects."""
    from src.vault import search as vault_search
    from src.vault import store as vs
    paths = _list_arg(args.get("paths")) + _list_arg(args.get("ids"))
    if paths:
        from src.vault import knowledge as vault_knowledge
        out = []
        for ref in paths:
            key = {"path": ref} if ref.lower().endswith(".md") else {"id": ref} if re.fullmatch(r"[0-9a-f-]{8,36}", ref) \
                else {"target": ref}
            try:
                rel, pid = vault_knowledge.locate(owner, key)
            except vs.VaultError as exc:
                raise BulkError(f"{ref}: {exc}") from exc
            out.append({"id": pid, "path": rel})
        return out
    folder = str(args.get("folder") or "").strip().strip("/")
    tag = str(args.get("tag") or "").lstrip("#").strip()
    query = str(args.get("query") or "").strip()
    if not (folder or tag or query):
        raise BulkError("Pick the pages: paths, or a folder / tag / query filter.")
    found = vault_search.search_pages(owner, query, tags=[tag] if tag else [], folder=folder,
                                      limit=BULK_TIDY_MAX_ITEMS + 1)
    hits = [{"id": h["id"], "path": h["path"]} for h in found["hits"]]
    return hits


def _page_state(owner, rel: str) -> Tuple[str, Dict[str, Any], str]:
    from src.vault import store as vs
    path = vs.confine(vs.owner_root(owner), rel)
    data = path.read_bytes()
    fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
    return vs._hash(data), vs.parse_frontmatter(fm_text), body


def _skip_reason(owner, rel: str) -> Optional[str]:
    from src.vault import knowledge as vault_knowledge, structure as vault_structure
    from src.vault.store import VaultError
    try:
        vault_structure.refuse_fixed(rel, "move")
        vault_knowledge._guard(owner, rel)
    except VaultError as exc:
        return str(exc).split(";")[0].split(".")[0]
    return None


def _stays(owner, rel: str) -> Optional[str]:
    """Special / app-kept pages (project page, Log, section mirror) skipped by moves."""
    from src.vault import library
    from src.vault.store import VaultError
    try:
        library.guard_wiki(owner, rel)
    except VaultError as exc:
        return str(exc).split(":")[0].split(";")[0]
    return None


def _too_many(items: List[Any], what: str) -> None:
    if len(items) > BULK_TIDY_MAX_ITEMS:
        raise BulkError(f"That picks more than {BULK_TIDY_MAX_ITEMS} {what}; narrow the selection.")


def wiki_bulk_tag(owner: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    from src.vault import editor as vault_editor
    add = _tags_arg(args.get("add_tags") or args.get("tags"))
    remove = _tags_arg(args.get("remove_tags"))
    if not add and not remove:
        raise BulkError("bulk_tag needs add_tags and/or remove_tags.")
    pages = wiki_select(owner, args)
    _too_many(pages, "pages")
    dry = _bool(args.get("dry_run"))
    run_id = _new_run_id()
    changed, skipped = [], []
    with _vault_run(run_id, "bulk tag"):
        for page in pages:
            reason = _skip_reason(owner, page["path"])
            if reason:
                skipped.append(f"{page['path']} ({reason})")
                continue
            digest, fm, body = _page_state(owner, page["path"])
            old = [str(t).lstrip("#") for t in (fm.get("tags") or [])] if isinstance(fm.get("tags"), list) \
                else _tags_arg(fm.get("tags"))
            new = [t for t in old if t.casefold() not in {r.casefold() for r in remove}]
            new += [t for t in add if t.casefold() not in {n.casefold() for n in new}]
            if new == old:
                continue
            changed.append(page["path"])
            if dry:
                continue
            vault_editor.save_page(owner, page["path"], body=body, base_hash=digest,
                                   set_props={"tags": new} if new else None,
                                   remove_props=() if new else ("tags",))
    if changed and not dry:
        record_run(owner, {"id": run_id, "kind": "vault", "area": "wiki", "op": "bulk_tag", "changed": changed})
    label = ", ".join([f"+{t}" for t in add] + [f"-{t}" for t in remove])
    return report(run_id, "wiki", "bulk_tag", changed, skipped=skipped, dry_run=dry, verb="Retagged",
                  extra=f"Tags: {label}")


_TAG_NAME = re.compile(r"^[A-Za-z][\w/-]*$")


def _renamed_tag(t: str, old: str, new: str) -> Optional[str]:
    """``t`` under ``old`` (itself or ``old/child``) renamed to ``new``; None when not under it."""
    if t.casefold() == old.casefold():
        return new
    if t.casefold().startswith(old.casefold() + "/"):
        return new + t[len(old):]
    return None


def _retag_body(body: str, old: str, new: str) -> str:
    """Inline ``#old`` / ``#old/child`` outside code renamed."""
    out, fence = [], None
    for line in body.split("\n"):
        f = re.match(r"^\s*(`{3,}|~{3,})", line)
        if f:
            fence = None if fence and f.group(1)[0] == fence else (fence or f.group(1)[0])
            out.append(line)
            continue
        if fence:
            out.append(line)
            continue
        parts = re.split(r"(`[^`\n]*`)", line)
        for i in range(0, len(parts), 2):
            parts[i] = re.sub(r"(?:(?<=\s)|^)#([A-Za-z][\w/-]*)",
                              lambda m: "#" + (_renamed_tag(m.group(1), old, new) or m.group(1)), parts[i])
        out.append("".join(parts))
    return "\n".join(out)


def wiki_tag_rename(owner: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    """Rename tag ``tag`` (and its ``tag/child`` tags) to ``to_tag`` on every wiki page, in the frontmatter and
    inline; an existing ``to_tag`` = merge. One run, one Undo."""
    from src.vault import editor as vault_editor
    old = str(args.get("tag") or "").lstrip("#").strip().strip("/")
    new = str(args.get("to_tag") or "").lstrip("#").strip().strip("/")
    if not old or not new:
        raise BulkError("tag_rename needs tag and to_tag.")
    if not _TAG_NAME.match(new) or "//" in new:
        raise BulkError("A tag starts with a letter and holds letters, digits, -, _ and / only.")
    if old.casefold() == new.casefold() and old == new:
        raise BulkError("That is the same tag.")
    pages = wiki_select(owner, {"tag": old})
    _too_many(pages, "pages")
    dry = _bool(args.get("dry_run"))
    run_id = _new_run_id()
    changed, skipped = [], []
    with _vault_run(run_id, "tag rename"):
        for page in pages:
            reason = _skip_reason(owner, page["path"])
            if reason:
                skipped.append(f"{page['path']} ({reason})")
                continue
            digest, fm, body = _page_state(owner, page["path"])
            raw = fm.get("tags")
            had = [str(t).lstrip("#") for t in raw] if isinstance(raw, list) else _tags_arg(raw)
            tags: List[str] = []
            for t in had:
                t = _renamed_tag(t, old, new) or t
                if t.casefold() not in {x.casefold() for x in tags}:
                    tags.append(t)
            new_body = _retag_body(body, old, new)
            if tags == had and new_body == body:
                continue
            changed.append(page["path"])
            if dry:
                continue
            vault_editor.save_page(owner, page["path"], body=new_body, base_hash=digest,
                                   set_props={"tags": tags} if tags != had and tags else None)
    if changed and not dry:
        record_run(owner, {"id": run_id, "kind": "vault", "area": "wiki", "op": "tag_rename", "changed": changed})
    return report(run_id, "wiki", "tag_rename", changed, skipped=skipped, dry_run=dry, verb="Retagged",
                  extra=f"Tags: #{old} -> #{new}")


def wiki_bulk_move(owner: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    from src.vault import store as vs
    raw_dest = args.get("to_folder")
    if raw_dest is None:
        raise BulkError("bulk_move needs to_folder: the folder to move the pages into (\"\" or \"/\" = the "
                        "wiki root).")
    dest = str(raw_dest).strip().strip("/")
    root = vs.owner_root(owner)
    if not dest:
        return _bulk_move_into(owner, args, "")
    try:
        dest_path = vs.confine(root, vs.fold_folder(root, dest))
    except vs.VaultError as exc:
        raise BulkError(f"Pages can't be moved into {dest}: {exc}.") from exc
    dest = vs.rel_path(root, dest_path)
    from src.vault.manual import installer as manual_installer
    try:
        manual_installer.refuse_destination(owner, dest)
    except vs.VaultError as exc:
        raise BulkError(str(exc)) from exc
    from src.vault import structure as vault_structure
    try:
        vault_structure.refuse_fixed(dest + "/", "move")
        vault_structure.refuse_page_into(None, dest)
    except vs.VaultError as exc:
        raise BulkError(str(exc)) from exc
    if not dest_path.is_dir() and not _bool(args.get("new_folder")):
        # A mistyped or guessed name ("root") never becomes a folder by accident
        raise BulkError(f"No folder {dest}/ in the wiki. Move into an existing folder (\"\" = the root), or "
                        "pass new_folder: true to make it.")
    return _bulk_move_into(owner, args, dest)


def _bulk_move_into(owner: Optional[str], args: Dict[str, Any], dest: str) -> Dict[str, Any]:
    """The moves of a checked ``bulk_move``; ``dest`` "" = the wiki root."""
    from src.vault import editor as vault_editor
    pages = wiki_select(owner, args)
    _too_many(pages, "pages")
    dry = _bool(args.get("dry_run"))
    run_id = _new_run_id()
    changed, skipped = [], []
    relink: Dict[str, Any] = {"pages": [], "links": 0, "missed": []}
    with _vault_run(run_id, "bulk move"):
        for page in pages:
            current = page["path"].rsplit("/", 1)[0] if "/" in page["path"] else ""
            if current == dest:
                continue
            reason = _skip_reason(owner, page["path"]) or _stays(owner, page["path"])
            if reason:
                skipped.append(f"{page['path']} ({reason})")
                continue
            if dry:
                changed.append(f"{page['path']} -> {dest}/" if dest else f"{page['path']} -> (wiki root)")
                continue
            moved = vault_editor.move_page(owner, page["path"], folder=dest)
            changed.append(f"{page['path']} -> {moved['path']}")
            stats = moved.get("relink") or {}
            relink["pages"] = sorted(set(relink["pages"]) | set(stats.get("pages") or []))
            relink["links"] += int(stats.get("links") or 0)
            relink["missed"] += list(stats.get("missed") or [])
    if changed and not dry:
        record_run(owner, {"id": run_id, "kind": "vault", "area": "wiki", "op": "bulk_move", "changed": changed})
    from src.vault.knowledge import relink_line
    out = report(run_id, "wiki", "bulk_move", changed, skipped=skipped, dry_run=dry, verb="Moved",
                 extra="" if dry else "Links to the moved pages: " + relink_line(relink))
    if not dry:
        out["relink"] = relink
    return out


def wiki_rehome(owner: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    """Files next to the notes linking them (src/vault/attachments.py); folder / paths = scope, default the whole
    wiki. Dry run lists moves, copies and files left unlinked."""
    from src.vault import attachments as vault_attachments, knowledge as vault_knowledge, store as vs
    paths = None
    if _list_arg(args.get("paths")):
        paths = []
        for ref in _list_arg(args.get("paths")):
            key = {"path": ref} if ref.lower().endswith(".md") else {"target": ref}
            try:
                paths.append(vault_knowledge.locate(owner, key)[0])
            except vs.VaultError as exc:
                raise BulkError(f"{ref}: {exc}") from exc
    dry = _bool(args.get("dry_run"))
    run_id = _new_run_id()
    try:
        plan = vault_attachments.plan(owner, folder=args.get("folder") or "", paths=paths)
        if not dry:
            with _vault_run(run_id, "re-home attachments"):
                done = vault_attachments.apply(owner, plan, tick=True)
    except vs.VaultError as exc:
        raise BulkError(str(exc)) from exc
    unlinked = plan["unlinked"]
    if dry:
        changed = vault_attachments.lines(plan)
        skipped = list(plan["skipped"])
    else:
        changed = [f"move {m['from']} -> {m['to']}" for m in done["moves"]] \
            + [f"copy {c['from']} -> {c['to']}" for c in done["copies"]]
        skipped = list(plan["skipped"]) + done["problems"]
    if changed and not dry:
        record_run(owner, {"id": run_id, "kind": "vault", "area": "wiki", "op": "rehome", "changed": changed})
    extra = (f"{len(plan['pages'])} page(s) relinked." if changed else "") \
        + (f" {len(unlinked)} file(s) no page links stay where they are." if unlinked else "")
    out = report(run_id, "wiki", "rehome", changed, skipped=skipped, dry_run=dry, verb="Re-homed",
                 extra=extra.strip())
    out["bulk_report"]["unlinked"] = unlinked[:200]
    out["bulk_report"]["pages"] = plan["pages"][:200]
    return out


def wiki_bulk_harvest(owner: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    """Pages a Bulk "Harvest entities" reads. Preview only; the run is organise_harvest (paths)."""
    from src.organise import harvest_sources as hs
    picked = wiki_select(owner, args)
    _too_many(picked, "pages")
    ok = {i.meta["path"] for i in hs.get("wiki").pages(owner)}
    changed = [p["path"] for p in picked if p["path"] in ok]
    skipped = [f"{p['path']}: internal, entity, plan or skill page" for p in picked if p["path"] not in ok]
    return report(None, "wiki", "bulk_harvest", changed, skipped=skipped, dry_run=True, verb="Harvested")


def wiki_bulk_review(owner: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    """Pages a Bulk "Review" takes into a picked-pages review slice. Preview only; the run is ``POST
    /api/projects/review`` (kind paths)."""
    from src.constants import WIKI_REVIEW_SLICE_MAX
    from src.vault import review as vault_review
    picked = wiki_select(owner, args)
    _too_many(picked, "pages")
    ok = {r.path for r, _fm in vault_review._rows(owner or None)}
    changed = [p["path"] for p in picked if p["path"] in ok][:WIKI_REVIEW_SLICE_MAX]
    skipped = [f"{p['path']}: not reviewed (internal or archived page)" for p in picked if p["path"] not in ok]
    return report(None, "wiki", "bulk_review", changed, skipped=skipped, dry_run=True, verb="Reviewed")


def _owned_docs(q, Document, owner):
    """Owner scope for document runs. "" owner sees all."""
    if owner:
        return q.filter(Document.owner == owner)
    from core.owner_identity import auth_disabled
    if owner == "" or auth_disabled():
        return q
    from sqlalchemy import false
    return q.filter(false())


def _doc_query(db, owner):
    from core.database import Document
    q = db.query(Document).filter(Document.is_active == True, Document.area == "library")  # noqa: E712
    q = q.filter((Document.archived == False) | (Document.archived.is_(None)))  # noqa: E712
    return _owned_docs(q, Document, owner)


def _folder_named(db, owner, name: str, *, create: bool):
    from core.database import DocumentFolder
    name = str(name or "").strip().strip("/")
    if not name:
        return None
    q = db.query(DocumentFolder).filter(DocumentFolder.area == "library", DocumentFolder.archived == False)  # noqa: E712
    q = q.filter(DocumentFolder.owner == (owner or ""))
    for f in q.all():
        if f.id == name or (f.name or "").strip().casefold() == name.casefold():
            return f
    if not create:
        raise BulkError(f"No Library folder named {name!r}.")
    folder = DocumentFolder(id="fld-" + uuid.uuid4().hex[:12], owner=owner or "", parent_id=None, name=name[:120],
                            area="library")
    db.add(folder)
    db.flush()
    return folder


def documents_select(db, owner, args: Dict[str, Any]):
    from core.database import Document
    ids = _list_arg(args.get("document_ids") or args.get("ids"))
    search = str(args.get("search") or args.get("query") or "").strip().casefold()
    in_folder = str(args.get("from_folder") or "").strip()
    if not (ids or search or in_folder):
        raise BulkError("Pick the documents: document_ids, or a search / from_folder filter.")
    q = _doc_query(db, owner)
    if ids:
        q = q.filter(Document.id.in_(ids))
    if in_folder:
        folder = _folder_named(db, owner, in_folder, create=False)
        q = q.filter(Document.folder_id == folder.id)
    docs = q.order_by(Document.updated_at.desc()).all()
    if search:
        docs = [d for d in docs if search in (d.title or "").casefold()
                or search in (d.search_text or d.current_content or "")[:200_000].casefold()]
    return docs


def documents_bulk_move(owner: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    from core.database import SessionLocal
    dest_name = str(args.get("folder") or args.get("to_folder") or "").strip()
    if not dest_name:
        raise BulkError("bulk_move needs folder: the Library folder to move the documents into (made if missing).")
    dry = _bool(args.get("dry_run"))
    run_id = _new_run_id()
    with SessionLocal() as db:
        docs = documents_select(db, owner, args)
        _too_many(docs, "documents")
        dest = _folder_named(db, owner, dest_name, create=not dry) if not dry else None
        changed, before = [], []
        for d in docs:
            if dest is not None and d.folder_id == dest.id:
                continue
            changed.append(d.title or d.id)
            if dry:
                continue
            before.append({"id": d.id, "folder_id": d.folder_id})
            d.folder_id = dest.id
        if not dry:
            db.commit()
    if changed and not dry:
        record_run(owner, {"id": run_id, "kind": "documents", "area": "documents", "op": "bulk_move",
                           "changed": changed, "before": before})
    return report(run_id, "documents", "bulk_move", changed, dry_run=dry, verb="Moved",
                  extra=f"Into the Library folder {dest_name}.")


def _undo_documents(owner, run: Dict[str, Any]) -> Dict[str, Any]:
    from core.database import Document, SessionLocal
    before = {b["id"]: b for b in run.get("before") or []}
    db = SessionLocal()
    undone, items = 0, []
    try:
        q = _owned_docs(db.query(Document).filter(Document.id.in_(list(before))), Document, owner)
        for d in q.all():
            b = before[d.id]
            if "folder_id" in b:
                d.folder_id = b["folder_id"]
            undone += 1
            items.append(d.title or d.id)
        db.commit()
    finally:
        db.close()
    return {"undone": undone, "conflicts": 0, "items": items}


_TASK_VIEWS = ("overdue", "today", "tomorrow", "upcoming", "inbox", "all", "list", "search")


def _iso_or_none(value) -> Optional[str]:
    return value.isoformat() if isinstance(value, datetime) else None


def tasks_bulk_update(owner: str, args: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """Reschedule / move / retag open tasks a read view picks. Returns (result, changed?)."""
    from core.database import SessionLocal
    from src.tasks import store, write
    from src.tools.impl.todos import _items_outside, _shared_list, parse_when
    from src.settings.user_time import user_timezone
    owner = owner or ""
    view = str(args.get("filter") or ("list" if args.get("list") else "overdue")).strip().lower()
    if view not in _TASK_VIEWS:
        raise BulkError(f"filter must be one of {', '.join(_TASK_VIEWS)}.")
    ids = _list_arg(args.get("ids"))
    dry = _bool(args.get("dry_run"))
    add, remove = _tags_arg(args.get("add_tags")), _tags_arg(args.get("remove_tags"))
    shift = args.get("shift_days")
    try:
        shift = int(shift) if shift not in (None, "") else None
    except (TypeError, ValueError):
        raise BulkError("shift_days must be a whole number of days.") from None
    due_raw = args.get("due")
    # Tasks multi-select only (route-only keys, never in the agent schema): status / Trash
    set_status = str(args.get("set_status") or "").strip().lower() or None
    if set_status not in (None, "done", "wont_do"):
        raise BulkError("set_status must be done or wont_do.")
    to_trash = _bool(args.get("trash"))
    roll_forward = _bool(args.get("roll_forward"))
    if due_raw in (None, "") and shift is None and not args.get("to_list") and not args.get("priority") \
            and not add and not remove and not set_status and not to_trash:
        raise BulkError("bulk_update needs a change: due, shift_days, to_list, priority, add_tags or remove_tags.")
    new_due = None
    if due_raw not in (None, ""):
        new_due, due_all_day, _tz = parse_when(due_raw)
        if new_due is None:
            raise BulkError(f"Could not read the date {due_raw!r}.")
    tz = user_timezone()
    run_id = _new_run_id()
    changed, before, shown = [], [], []
    outside = False
    with write.owner_lock(owner):
        with SessionLocal() as db:
            lists = store.lists_by_id(db, owner)
            list_id = None
            if args.get("list"):
                lst = store.find_list(db, owner, args.get("list"))
                if lst is None:
                    raise BulkError(f"No list {args.get('list')!r}; use action=lists.")
                list_id = lst.id
            to_list, to_list_name = None, ""
            if args.get("to_list"):
                to_list = store.find_list(db, owner, args.get("to_list"))
                if to_list is None:
                    raise BulkError(f"No list {args.get('to_list')!r}; use action=lists.")
                to_list_name = to_list.name
            query = str(args.get("query") or "").strip() or None
            if ids:
                # Ids resolve directly, any status (Completed / Won't do multi-select)
                from core.database import TaskItem
                q = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.deleted_at.is_(None),
                                              TaskItem.draft_at.is_(None))
                if list_id:
                    q = q.filter(TaskItem.list_id == list_id)
                rows = [r for r in q.all() if any(r.id.startswith(i) for i in ids)]
            else:
                rows = store.query_items(db, owner, {"search": "all"}.get(view, view), list_id=list_id,
                                         days=int(args.get("days") or 7), viewer_tz=tz, search=query,
                                         limit=BULK_TIDY_MAX_ITEMS + 1)
            _too_many(rows, "tasks")
            for row in rows:
                fields: Dict[str, Any] = {}
                prev: Dict[str, Any] = {"id": row.id}
                if to_trash or set_status:
                    prev["set"] = "trash" if to_trash else set_status
                    changed.append(row.title or row.id)
                    shown.append(row)
                    before.append(prev)
                    if not dry:
                        if to_trash:
                            write.delete_item(db, owner, row.id)
                        elif set_status == "done":
                            write.set_done(db, owner, row.id, True, roll_forward=roll_forward)
                        else:
                            write.set_wont_do(db, owner, row.id, True)
                    continue
                if new_due is not None:
                    fields["due_at"] = new_due
                    fields["all_day"] = due_all_day
                elif shift is not None and (row.due_at or row.start_at):
                    if row.due_at:
                        fields["due_at"] = row.due_at + timedelta(days=shift)
                    if row.start_at:
                        fields["start_at"] = row.start_at + timedelta(days=shift)
                if to_list is not None and row.list_id != to_list.id:
                    fields["list_id"] = to_list.id
                if args.get("priority"):
                    fields["priority"] = args["priority"]
                if add or remove:
                    try:
                        old = loads_or(row.tags, [])
                    except ValueError:
                        old = []
                    new = [t for t in old if str(t).casefold() not in {r.casefold() for r in remove}]
                    new += [t for t in add if t.casefold() not in {str(x).casefold() for x in new}]
                    if sorted(new) != sorted(old):
                        fields["tags"] = new
                if not fields:
                    continue
                for key in fields:
                    value = getattr(row, key, None)
                    if key == "tags":
                        try:
                            value = loads_or(value, [])
                        except ValueError:
                            value = []
                    prev[key] = _iso_or_none(value) if isinstance(value, datetime) else value
                if "due_at" in fields and "all_day" not in prev:
                    prev["all_day"] = bool(row.all_day)
                changed.append(row.title or row.id)
                shown.append(row)
                before.append(prev)
                if not dry:
                    write.update_item(db, owner, row.id, fields)
            outside = _items_outside(shown, lists) or _shared_list(to_list)
            if not dry:
                db.commit()
    if changed and not dry:
        record_run(owner, {"id": run_id, "kind": "tasks", "area": "tasks", "op": "bulk_update",
                           "changed": changed, "before": before})
    what = []
    if new_due is not None:
        what.append(f"due {due_raw}")
    elif shift is not None:
        what.append(f"moved {shift:+d} day(s)")
    if to_list is not None:
        what.append(f"to list {to_list_name}")
    if args.get("priority"):
        what.append(f"priority {args['priority']}")
    if add or remove:
        what.append("tags " + ", ".join([f"+{t}" for t in add] + [f"-{t}" for t in remove]))
    if set_status or to_trash:
        what.append({"done": "completed", "wont_do": "won't do"}.get(set_status or "", "moved to the Trash"))
    out = report(run_id, "tasks", "bulk_update", changed, dry_run=dry, verb="Updated",
                 extra=f"{view} tasks: " + "; ".join(what))
    out["_outside"] = outside
    return out, bool(changed) and not dry


def _undo_tasks(owner, run: Dict[str, Any]) -> Dict[str, Any]:
    from core.database import SessionLocal
    from src.tasks import write
    owner = owner or ""
    undone, items = 0, []
    with write.owner_lock(owner):
        with SessionLocal() as db:
            for prev in run.get("before") or []:
                fields = {}
                if prev.get("set"):
                    try:
                        if prev["set"] == "trash":
                            row = write.restore_item(db, owner, prev["id"])
                        elif prev["set"] == "done":
                            row = write.set_done(db, owner, prev["id"], False)
                        else:
                            row = write.set_wont_do(db, owner, prev["id"], False)
                    except write.TodoError:
                        continue
                    undone += 1
                    items.append(row.title or row.id)
                    continue
                for key, value in prev.items():
                    if key == "id":
                        continue
                    if key in ("due_at", "start_at"):
                        value = datetime.fromisoformat(value) if value else None
                    fields[key] = value
                try:
                    row = write.update_item(db, owner, prev["id"], fields)
                except write.TodoError:
                    continue
                undone += 1
                items.append(row.title or row.id)
            db.commit()
    return {"undone": undone, "conflicts": 0, "items": items}


def _norm_name(name: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", str(name or "").casefold()).split())


def entity_duplicates(owner: Optional[str], args: Dict[str, Any], *, similar: bool = False,
                      _rows: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Merge suggestions ``[{keep, drop, reason}]``.

    ``similar`` adds alike names, for model judging only.
    """
    from src.entities import store as es
    kind = str(args.get("kind") or "").strip().lower() or None
    rows = _rows if _rows is not None else es.list_entities(owner, kind=kind)
    by_id = {r["id"]: r for r in rows}
    pairs: Dict[Tuple[str, str], str] = {}

    def add(a: str, b: str, reason: str) -> None:
        if a == b or a not in by_id or b not in by_id:
            return
        key = tuple(sorted((a, b)))
        pairs.setdefault(key, reason)

    flagged = es.possible_duplicates(owner, list(by_id))
    for mine, others in flagged.items():
        for o in others:
            add(mine, o["id"], "flagged as a possible duplicate")
    names: Dict[Tuple[str, str], List[str]] = {}
    for r in rows:
        for n in [r["name"]] + list(r.get("aliases") or []):
            key = (r["kind"], _norm_name(n))
            if key[1]:
                names.setdefault(key, [])
                if r["id"] not in names[key]:
                    names[key].append(r["id"])
    for (_kind, name), ids in names.items():
        for other in ids[1:]:
            add(ids[0], other, f"same name ({name})")
    contacts: Dict[str, List[str]] = {}
    for r in rows:
        for v in list(r.get("emails") or []) + [re.sub(r"\D", "", p) for p in r.get("phones") or []]:
            v = str(v).strip().casefold()
            if len(v) >= 5:
                contacts.setdefault(v, [])
                if r["id"] not in contacts[v]:
                    contacts[v].append(r["id"])
    for v, ids in contacts.items():
        for other in ids[1:]:
            add(ids[0], other, f"shared email/phone ({v})")
    if similar and len(rows) <= ENTITY_DUP_SIMILAR_MAX_ROWS:
        from difflib import SequenceMatcher

        def _alike(x: str, y: str) -> bool:
            wx, wy = set(x.split()), set(y.split())
            if wx <= wy or wy <= wx:
                return True
            m = SequenceMatcher(None, x, y)
            return m.quick_ratio() >= ENTITY_DUP_NAME_SIMILAR and m.ratio() >= ENTITY_DUP_NAME_SIMILAR

        names_of = {r["id"]: [n for n in (_norm_name(v) for v in [r["name"]] + list(r.get("aliases") or [])) if n]
                    for r in rows}
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                if a["kind"] == b["kind"] and any(_alike(x, y) for x in names_of[a["id"]] for y in names_of[b["id"]]):
                    add(a["id"], b["id"], "similar name")

    def weight(e: Dict[str, Any]) -> int:
        return len(e.get("facts") or []) + len(e.get("emails") or []) + len(e.get("phones") or []) \
            + len(e.get("aliases") or []) + (1 if e.get("summary") else 0) + (1 if e.get("notes") else 0)

    out = []
    for (a, b), reason in pairs.items():
        ea, eb = by_id[a], by_id[b]
        keep, drop = (ea, eb) if weight(ea) >= weight(eb) else (eb, ea)
        out.append({"keep": {"id": keep["id"], "name": keep["name"], "kind": keep["kind"]},
                    "drop": {"id": drop["id"], "name": drop["name"], "kind": drop["kind"]}, "reason": reason})
    out.sort(key=lambda p: (p["keep"]["name"].casefold(), p["drop"]["name"].casefold()))
    return out[:BULK_TIDY_MAX_ITEMS]


def _entity_line(e: Dict[str, Any]) -> str:
    facts = [str(f.get("text") if isinstance(f, dict) else f) for f in (e.get("facts") or [])][:4]
    bits = [e.get("kind") or "", e.get("name") or ""]
    for label, value in (("aka", ", ".join(e.get("aliases") or [])), ("org", e.get("org")),
                         ("title", e.get("title")), ("email", ", ".join(e.get("emails") or [])),
                         ("phone", ", ".join(e.get("phones") or [])), ("summary", e.get("summary")),
                         ("facts", "; ".join(facts))):
        if value:
            bits.append(f"{label}: {value}")
    return " | ".join(bits)


async def entity_duplicates_judged(owner: Optional[str], args: Dict[str, Any], *, call=None
                                   ) -> Tuple[List[Dict[str, Any]], str]:
    """model-judged (merge suggestions, note). No model: rule pairs only."""
    import asyncio
    from src.memory import dedupe_judge
    from src.entities import store as es
    from src.constants import DEDUPE_NO_MODEL_NOTE
    kind = str(args.get("kind") or "").strip().lower() or None
    rows = await asyncio.to_thread(es.list_entities, owner, kind=kind)
    call = call or dedupe_judge.model_call(owner)
    if call is None:
        return entity_duplicates(owner, args, _rows=rows), DEDUPE_NO_MODEL_NOTE
    cands = entity_duplicates(owner, args, similar=True, _rows=rows)
    if not cands:
        return [], ""
    by_id = {r["id"]: r for r in rows}
    ids: List[str] = []
    for p in cands:
        for side in ("keep", "drop"):
            if p[side]["id"] not in ids:
                ids.append(p[side]["id"])
    edges = [(ids.index(p["keep"]["id"]), ids.index(p["drop"]["id"])) for p in cands]
    plan, unchecked = dedupe_judge.batches(len(ids), edges)
    same: Dict[Tuple[str, str], str] = {}
    try:
        for idx in plan:
            part = [ids[i] for i in idx]
            found = await dedupe_judge.judge(
                [_entity_line(by_id[x]) for x in part], what="entities (people, organisations, places, services, ...) in one user's address book", owner=owner, call=call, merged_text=False,
                rules="duplicate = the same real-world person, organisation or other entity entered twice. Same name alone is not "
                      "enough when other details point to two different ones; conflict is not used here.")
            for g in found:
                if g["verdict"] != "duplicate":
                    continue
                members = [part[i] for i in g["members"]]
                for a in members:
                    for b in members:
                        if a < b:
                            same[(a, b)] = g.get("reason") or "same entity"
    except dedupe_judge.JudgeFailed as exc:
        return entity_duplicates(owner, args, _rows=rows), f"model failed ({exc}) — text match only"
    out = []
    for p in cands:
        key = tuple(sorted((p["keep"]["id"], p["drop"]["id"])))
        if key in same:
            out.append(dict(p, reason=f"{same[key]} ({p['reason']})"))
    note = f"{unchecked} entities not checked: call cap" if unchecked else ""
    return out, note


def render_duplicates(pairs: List[Dict[str, Any]], note: str = "") -> str:
    if not pairs:
        return "No likely duplicate entities." + (f" ({note})" if note else "")
    lines = [f"{len(pairs)} likely duplicate pair(s){f' ({note})' if note else ''}; merge with action=merge "
             "id=<keep> merge_id=<drop> (only after the user agrees):"]
    for p in pairs:
        lines.append(f"- keep {p['keep']['name']} [id={p['keep']['id']}] <- {p['drop']['name']} "
                     f"[id={p['drop']['id']}] ({p['reason']})")
    return "\n".join(lines)


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                       "nov", "dec"), 1)}
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b|(?<![\d-])--?(\d{1,2})-(\d{1,2})\b")
_DATE_DMY = re.compile(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?\b")
_DATE_WORDS = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?(?:,?\s+(\d{4}))?\b"
                         r"|\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b")


def parse_month_day(text: str) -> Optional[Tuple[int, int, Optional[int]]]:
    """(month, day, year or None) from common date forms; None when no date."""
    s = str(text or "")
    m = _DATE_ISO.search(s)
    if m:
        if m.group(1):
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            y, mo, d = None, int(m.group(4)), int(m.group(5))
        return _valid(mo, d, y)
    m = _DATE_WORDS.search(s)
    while m:
        if m.group(1):
            d, word, y = int(m.group(1)), m.group(2), m.group(3)
        else:
            word, d, y = m.group(4), int(m.group(5)), m.group(6)
        mo = _MONTHS.get(word[:3].lower())
        if mo:
            return _valid(mo, d, int(y) if y else None)
        m = _DATE_WORDS.search(s, m.end())
    m = _DATE_DMY.search(s)
    if m:
        return _valid(int(m.group(2)), int(m.group(1)), int(m.group(3)) if m.group(3) else None)
    return None


def _valid(month: int, day: int, year: Optional[int]) -> Optional[Tuple[int, int, Optional[int]]]:
    try:
        date(2000, month, day)
    except ValueError:
        return None
    if year is not None and not (1800 <= year <= 2200):
        year = None
    return month, day, year


def _next_occurrence(month: int, day: int, today: date) -> date:
    for year in (today.year, today.year + 1, today.year + 2):
        try:
            when = date(year, month, day)
        except ValueError:
            when = date(year, 2, 28)
        if when >= today:
            return when
    return date(today.year + 1, month, min(day, 28))


def upcoming_dates(owner: Optional[str], args: Dict[str, Any], *, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """Birthdays + dated anniversaries (facts / notes) in next ``days`` days."""
    from src.entities import store as es
    from src.settings.user_time import user_timezone
    try:
        days = max(0, min(int(args.get("days") if args.get("days") is not None else ENTITY_UPCOMING_DAYS),
                          ENTITY_UPCOMING_MAX_DAYS))
    except (TypeError, ValueError):
        days = ENTITY_UPCOMING_DAYS
    today = today or datetime.now(user_timezone()).date()
    end = today + timedelta(days=days)
    out = []
    for e in es.list_entities(owner):
        found: List[Tuple[str, str]] = []
        if e.get("birthday"):
            found.append(("birthday", e["birthday"]))
        texts = [f.get("text") for f in e.get("facts") or [] if isinstance(f, dict)]
        texts += [line for line in str(e.get("notes") or "").splitlines()]
        for t in texts:
            if t and re.search(r"anniversar|wedding|married", str(t), re.I):
                found.append(("anniversary", str(t)))
        for what, raw in found:
            md = parse_month_day(raw)
            if md is None:
                continue
            month, day, year = md
            when = _next_occurrence(month, day, today)
            if when > end:
                continue
            item = {"id": e["id"], "name": e["name"], "kind": what, "date": when.isoformat(),
                    "in_days": (when - today).days, "detail": raw if what == "anniversary" else ""}
            if year:
                item["years"] = when.year - year
            out.append(item)
    out.sort(key=lambda i: (i["in_days"], i["name"].casefold()))
    return out


def render_upcoming(items: List[Dict[str, Any]], days: Any = None) -> str:
    window = days if days is not None else ENTITY_UPCOMING_DAYS
    if not items:
        return f"No birthdays or anniversaries in the next {window} days."
    lines = [f"Birthdays and anniversaries in the next {window} days:"]
    for i in items:
        when = "today" if i["in_days"] == 0 else "tomorrow" if i["in_days"] == 1 else f"in {i['in_days']} days"
        head = f"- {i['name']}: {i['kind']} {i['date']} ({when})"
        if i.get("years") is not None:
            head += f", turns {i['years']}" if i["kind"] == "birthday" else f", {i['years']} years"
        head += f"  [id={i['id']}]"
        lines.append(head)
        if i.get("detail"):
            lines.append(f"  {i['detail']}")
    return "\n".join(lines)


def run_action(fn, owner: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
    """One bulk tool call: ``undo: <run id>`` reverts, else ``fn`` runs."""
    from src.vault.store import VaultError, files_changed
    if str(args.get("undo") or "").strip():
        try:
            out = undo(owner, str(args["undo"]))
        except BulkError as exc:
            return {"error": str(exc), "exit_code": 1}
        _activity_undone(owner, str(args["undo"]).strip(), out)
        files_changed(owner)
        return {"response": render_undo(out), "exit_code": 0, "bulk_undo": out}
    try:
        out = fn(owner, args)
    except (BulkError, VaultError) as exc:
        return {"error": str(exc), "exit_code": 1}
    if str(getattr(fn, "__name__", "")).startswith("wiki_"):
        files_changed(owner)
    report = out.get("bulk_report") if isinstance(out, dict) else None
    if report and report.get("run_id") and not report.get("dry_run"):
        try:
            out["activity_run"] = record_activity(owner, report)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("bulk run not recorded in Activity", exc_info=True)
    return out


_CHANGE = {"bulk_tag": "retagged", "tag_rename": "retagged", "bulk_move": "moved", "archive_old": "archived",
           "delete": "deleted", "set_props": "updated", "attach": "attached", "file_to_wiki": "filed",
           "to_wiki": "filed", "import": "imported", "add": "added", "add_fact": "added", "archive": "archived",
           "unarchive": "restored", "complete": "completed", "reopen": "reopened", "pause": "paused",
           "resume": "resumed", "pin": "pinned", "unpin": "unpinned", "retarget": "relinked",
           "create": "created", "update_card": "changed", "update_section": "changed",
           "rehome": "re-homed",
           "update_list": "changed", "link": "linked", "set_source": "changed", "comment_reply": "replied to",
           "rename": "renamed", "clear_issues": "cleared", "restore_issues": "restored",
           "remove_fact": "removed", "edit_fact": "corrected", "move_fact": "moved",
           "remove_alias": "removed", "unlink": "unlinked", "unrelate": "unrelated"}
_AREA_LABEL = {"wiki": "wiki pages", "documents": "documents", "memory": "memories",
               "entities": "entities", "facts": "entity facts", "tasks": "tasks", "automations": "automations", "skills": "skills",
               "research": "research reports", "chats": "chats", "review": "System review issues",
               "projects": "projects"}


def record_activity(owner: Optional[str], report: Dict[str, Any]) -> Dict[str, Any]:
    """Confirmed bulk run as "Bulk changes" Activity run."""
    from src.data import housekeeping_runs as hr
    area, op = report.get("area") or "", report.get("op") or ""
    changed = [str(c) for c in report.get("changed") or []]
    rec = hr.new_record(area, [hr.item(_CHANGE.get(op, "changed"), c, kind=area) for c in changed],
                        [{"op": "bulk", "run": report["run_id"]}],
                        skipped=[str(x) for x in (report.get("skipped") or [])][:50], bulk_run=report["run_id"])
    n = len(changed)
    return hr.record_run(owner or "", "bulk_tidy", rec,
                         result=f"{_CHANGE.get(op, 'changed').capitalize()} {n} {_AREA_LABEL.get(area, area)}.")


def _activity_undone(owner: Optional[str], run_id: str, out: Dict[str, Any]) -> None:
    try:
        from src.data import housekeeping_runs
        housekeeping_runs.mark_bulk_undone(owner or "", run_id, out)
    except Exception:
        import logging
        logging.getLogger(__name__).debug("bulk undo: Activity run not marked", exc_info=True)
