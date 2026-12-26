"""Frontmatter ``type`` set by the agent (``write_wiki set_props type=...``; knowledge.md 1.4 "Page type").
Wiki kinds (note, folder, log, reference) switch in place; app kinds (entity, skill, memory, plan, manual,
prompt, template) stay their own tool's. Missing ``type`` = derived: ``<F>/<F>.md`` is the folder note, any
other page a note; an explicit type wins (Organise reads it)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from src import constants as C
from src.vault import store as vs
from src.vault.store import VaultError

KEY = "type"
FOLDER = "folder"


def norm(value: Any) -> str:
    return " ".join(str(value or "").split()).lower()


def _app_text() -> str:
    return "; ".join(f"{k}: {v}" for k, v in C.VAULT_PAGE_TYPES_APP.items())


def _allowed() -> str:
    return (f"wiki types: {', '.join(C.VAULT_PAGE_TYPES_WIKI)} (folder only on a folder's own page "
            "<F>/<F>.md); remove: [type] = derived from the path")


def check_value(value: Any) -> str:
    """Wiki type, normalised; app kinds and unknown values refused with the list."""
    t = norm(value)
    if t in C.VAULT_PAGE_TYPES_WIKI:
        return t
    if t in C.VAULT_PAGE_TYPES_APP:
        raise VaultError(f"props type {t}: an app kind, managed by {C.VAULT_PAGE_TYPES_APP[t]}, not set_props. "
                         f"Allowed {_allowed()}.")
    raise VaultError(f"props type {value!r}: not a page type. Allowed {_allowed()}. App kinds have their own "
                     f"tools ({_app_text()}); user, Rules and project pages are known by path.")


def slot(rel: str) -> bool:
    """``rel`` is a folder's own page ``<F>/<F>.md``."""
    rel = str(rel or "").replace("\\", "/").strip("/")
    if "/" not in rel:
        return False
    folder = rel.rsplit("/", 1)[0]
    return rel.casefold() == f"{folder}/{folder.rsplit('/', 1)[-1]}.md".casefold()


def is_folder_note(rel: str, fm: Optional[Dict[str, Any]]) -> bool:
    """Folder note: the slot page unless its ``type`` says otherwise (missing = derived folder)."""
    return slot(rel) and norm((fm or {}).get(KEY)) in ("", FOLDER)


def check_folder(rel: str, t: str) -> None:
    """type folder only on ``<F>/<F>.md``."""
    if t == FOLDER and not slot(rel):
        parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
        where = f"that is {parent}/{parent.rsplit('/', 1)[-1]}.md" if parent else "a root page has none"
        raise VaultError(f"type folder marks a folder's own page; {rel} isn't one ({where}). Move or rename it "
                         "there first, or keep it a note.")


def _read(owner, rel: str) -> Tuple[Dict[str, Any], str]:
    path = vs.confine(vs.owner_root(owner), rel)
    if not path.is_file():
        raise VaultError("Page not found")
    fm_text, body = vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    return vs.parse_frontmatter(fm_text), body


def _strip_index(body: str) -> str:
    from src.organise.core import INDEX_START, _INDEX_RX
    if INDEX_START not in body:
        return body
    return _INDEX_RX.sub("", body, count=1).rstrip("\n") + "\n"


def wanted(args: Dict[str, Any], props: Dict[str, Any]) -> bool:
    return KEY in props or KEY in [str(k) for k in (args.get("remove") or [])]


def set_type(owner, args: Dict[str, Any], session_id: Optional[str], props: Dict[str, Any]) -> Dict[str, Any]:
    """set_props with ``type`` (or ``remove: [type]`` = derived): checks, then one save (history, Undo, pings)."""
    from src.vault import editor as vault_editor, knowledge, library
    rel, _pid = knowledge.locate(owner, args)
    knowledge._refuse_internal(rel)
    if library.special_kind(owner, rel) in (library.USER, library.RULES, library.PROJECT, "profile"):
        raise VaultError(f"{rel} is known by its path (Profile/); it has no type to set.")
    knowledge._guard(owner, rel)
    fm, body = _read(owner, rel)
    old = norm(fm.get(KEY))
    if old in C.VAULT_PAGE_TYPES_APP:
        raise VaultError(f"{rel} is a {old} page, managed by {C.VAULT_PAGE_TYPES_APP[old]}; its type stays. "
                         f"set_props type switches {_allowed()}.")
    props = dict(props)
    remove = [str(k) for k in (args.get("remove") or []) if str(k) not in ("id", KEY)]
    new = norm(props.pop(KEY, ""))
    check_folder(rel, new)
    if slot(rel) and new not in ("", FOLDER):
        body = _strip_index(body)
    props = knowledge._special_props(owner, "set_props", rel, rel, props, remove)
    props.update(knowledge._agent_props(session_id, created=False))
    if new:
        props[KEY] = new
    else:
        remove.append(KEY)
    current = vs.confine(vs.owner_root(owner), rel).read_bytes()
    page = vault_editor.save_page(owner, rel, body=body, base_hash=vs._hash(current),
                                  set_props=props, remove_props=remove)
    shown = new or ("folder (derived)" if slot(rel) else "note (derived)")
    return {"response": f"Updated [[{Path(page['path']).stem}]] at {page['path']}: type {shown} "
                        f"(was {old or 'unset'}).", "exit_code": 0, "note_id": page.get("id"),
            "path": page["path"], "page": {"id": page.get("id"), "path": page["path"]}}
