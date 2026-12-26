"""Automation delivery to wiki pages. Entity pages, plans never written."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

NOTE_DAILY = "note:daily"
NOTE_NEW = "note:new"
_TITLE_MAX = 200


def is_note_target(target) -> bool:
    return str(target or "").strip()[:5].lower() == "note:"


def _clean_ref(ref: str) -> str:
    ref = " ".join(str(ref or "").replace("\\", "/").split()).strip().strip("/")
    if ref.lower().endswith(".md"):
        ref = ref[:-3].rstrip()
    return ref


def _check_path(ref: str) -> None:
    parts = [p.strip() for p in ref.split("/")]
    if any(not p or p in (".", "..") or p.startswith(".") for p in parts):
        raise ValueError("A wiki page path can't be empty, hidden or go up a folder (..).")
    from src.constants import VAULT_ENTITIES_FOLDER, VAULT_TEMPLATES_FOLDER
    if len(parts) > 1 and parts[0].lower() in (VAULT_ENTITIES_FOLDER.lower(), VAULT_TEMPLATES_FOLDER.lower()):
        raise ValueError(f"Automations don't write to the {parts[0]} folder; pick another page.")


def normalize_note_target(value) -> str:
    """Normalize ``note:daily`` / ``note:new[:<folder>]`` / ``note:<page>``; ValueError if bad."""
    text = str(value or "").strip()
    if not is_note_target(text):
        raise ValueError("A wiki target looks like note:daily, note:<page> or note:new:<folder>")
    ref = _clean_ref(text[5:])
    if not ref:
        raise ValueError("note: needs a page, e.g. note:daily, note:Briefs/Weekly or note:new:Briefs")
    if ref.lower() == "daily":
        return NOTE_DAILY
    if ref.lower() == "new" or ref.lower().startswith("new:"):
        folder = _clean_ref(ref[4:]) if ":" in ref else ""
        if folder:
            _check_path(folder + "/x")
            return f"{NOTE_NEW}:{folder}"
        return NOTE_NEW
    if len(ref) > _TITLE_MAX:
        raise ValueError(f"The page name is too long (at most {_TITLE_MAX} characters)")
    _check_path(ref)
    return "note:" + ref


def describe_note_target(target) -> str:
    target = normalize_note_target(target)
    if target == NOTE_DAILY:
        return "a dated section appended to today's daily note in the wiki"
    if target.startswith(NOTE_NEW):
        from src.constants import VAULT_AUTOMATION_FOLDER
        folder = target[len(NOTE_NEW) + 1:] or VAULT_AUTOMATION_FOLDER
        return f"a new dated wiki page per run (folder \"{folder}\")"
    return f"a dated section appended to the wiki page \"{target[5:]}\" (created on the first run if missing)"


def _local_now(tz_name, now=None) -> datetime:
    from src.automations.doc_delivery import _local_now as _doc_now
    return _doc_now(tz_name, now)


def _resolve(owner, ref: str) -> Optional[str]:
    """Path of owner's page ``ref`` (path or title), else None."""
    from src.vault import editor as vault_editor
    from src.vault import store as vs
    root = vs.owner_root(owner)
    if "/" in ref:
        try:
            path = vs.confine(root, ref + ".md")
        except vs.VaultError:
            return None
        return vs.rel_path(root, path) if path.is_file() else None
    hit = vault_editor.resolve_many(owner, [ref]).get(ref)
    return hit["path"] if hit else None


def _is_protected(page: Dict[str, Any]) -> bool:
    from src.entities import vault_entities
    fm = page.get("frontmatter") or {}
    return vault_entities.is_entity_page(fm)


def _append(owner, rel: str, section: str, now_iso: str) -> Dict[str, Any]:
    """Append ``section`` to page (one retry if changed meanwhile)."""
    from src.vault import editor as vault_editor
    from src.vault.knowledge import append_text
    from src.vault.store import VaultConflict
    for attempt in (1, 2):
        page = vault_editor.page_view(owner, rel)
        if _is_protected(page):
            raise ValueError(f"{rel} is an entity page or a plan; automations don't write there.")
        try:
            out = vault_editor.save_page(owner, rel, body=append_text(page["body"], section),
                                         base_hash=page["hash"], set_props={"updated": now_iso})
            return out
        except VaultConflict:
            if attempt == 2:
                raise
    raise RuntimeError("unreachable")


def save_answer(automation, target, text, *, tz_name=None, now=None, job=None) -> Optional[Dict[str, Any]]:
    """Write run's answer to notebook target; {"path", "created"} or None.

    ``job`` = run's vault job, for Undo.
    """
    from src.vault import editor as vault_editor, extras as vault_extras, history as vault_history
    from src.constants import VAULT_AUTOMATION_FOLDER
    body = str(text or "").strip()
    if not body:
        return None
    target = normalize_note_target(target)
    owner = getattr(automation, "owner", None) or None
    name = " ".join(str(getattr(automation, "name", "") or "Automation").split())[:120] or "Automation"
    local = _local_now(tz_name, now)
    day = local.strftime("%Y-%m-%d")
    stamp = local.strftime("%Y-%m-%d %H:%M")
    automation_id = getattr(automation, "id", None)
    with vault_history.actor("agent", job=job or (f"automation:{automation_id}" if automation_id else None),
                             reason=f"Automation \"{name}\" run {stamp}"[:200]):
        if target == NOTE_DAILY:
            page = vault_extras.daily(owner, day)
            out = _append(owner, page["path"], f"## {name} ({local.strftime('%H:%M')})\n\n{body}", day)
            return {"path": out["path"], "created": bool(page.get("created"))}
        props = {"type": "log", "source": "agent", "automation": name, "created": day, "updated": day,
                 "summary": f"Automation \"{name}\" output"[:240]}
        if target.startswith(NOTE_NEW):
            folder = target[len(NOTE_NEW) + 1:] or VAULT_AUTOMATION_FOLDER
            page = vault_editor.create_page(owner, folder, f"{name} {day}", f"# {name} {stamp}\n\n{body}\n", props)
            return {"path": page["path"], "created": True}
        ref = target[5:]
        section = f"## {stamp}\n\n{body}"
        rel = _resolve(owner, ref)
        if rel is None:
            folder, _, title = ref.rpartition("/")
            page = vault_editor.create_page(owner, folder or VAULT_AUTOMATION_FOLDER, title,
                                            f"# {title}\n\n{section}\n", dict(props, summary=f"Runs of \"{name}\""[:240]))
            return {"path": page["path"], "created": True}
        out = _append(owner, rel, section, day)
        return {"path": out["path"], "created": False}
