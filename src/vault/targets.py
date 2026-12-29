"""Pages and folders one wiki or review call changes. The executors (src/tools/impl/wiki.py, src/vault/knowledge.py)
and the helper gate (src/plans/start_gate.py) read a call's arguments through these, so both mean the same pages.

A folder is given with a trailing ``/``. A target that can't be told raises VaultError or gives none.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from src.constants import WIKI_PARTIAL_EDITS
from src.vault import knowledge, store as vs

VaultError = vs.VaultError


def _clean(owner, rel: Any) -> str:
    """Path inside the wiki, ``..`` resolved, folder case as on disk."""
    root = vs.owner_root(owner)
    text = str(rel or "").replace("\\", "/").strip().strip("/")
    folder, _, name = text.rpartition("/")
    if folder:
        text = f"{vs.fold_folder(root, folder)}/{name}"
    return vs.rel_path(root, vs.confine(root, text)) if text else ""


def _folder(owner, rel: Any) -> str:
    root = vs.owner_root(owner)
    text = str(rel or "").replace("\\", "/").strip().strip("/")
    return vs.rel_path(root, vs.confine(root, vs.fold_folder(root, text))).strip("/") + "/" if text else ""


def _md(rel: str) -> str:
    return rel if rel.lower().endswith(".md") else rel + ".md"


def named_folder(owner: Optional[str], args: Dict[str, Any]) -> str:
    """Folder a ``path`` / ``target`` / ``title`` names exactly while no page has that path; '' = none."""
    if args.get("id"):
        return ""
    name = next((str(args[k]).strip() for k in ("path", "target", "title") if str(args.get(k) or "").strip()), "")
    rel = name.removeprefix("[[").removesuffix("]]").strip().strip("/")
    if not rel or rel.lower().endswith(".md"):
        return ""
    root = vs.owner_root(owner)
    try:
        path = vs.confine(root, rel)
    except VaultError:
        return ""
    if not path.is_dir() or path.is_symlink():
        return ""
    page = knowledge.locate(owner, {"path": rel}, required=False)
    if page and page[0].lower() == rel.lower() + ".md":
        return ""
    if "/" not in rel and not name.endswith("/") and knowledge.locate(owner, args, required=False):
        return ""
    return rel


def deleted(owner: Optional[str], args: Dict[str, Any]) -> Tuple[str, Optional[Tuple[str, str]]]:
    """(folder, page (path, id)) a delete takes; exactly one is set. ``folder`` counts only without a page."""
    if args.get("folder") and not any(args.get(k) for k in ("path", "target", "id", "title")):
        return str(args["folder"]), None
    named = named_folder(owner, args)
    if named:
        return named, None
    return "", knowledge.locate(owner, knowledge.page_args(owner, args, "delete"))


def attach_page(owner: Optional[str], ref: Any) -> str:
    ref = str(ref or "").strip()
    return knowledge.locate(owner, {"path": ref} if ref.lower().endswith(".md") else {"target": ref})[0]


def _moved_to(owner, rel: str, args: Dict[str, Any]) -> str:
    title, folder = knowledge.move_target(args)
    home = rel.rpartition("/")[0] if folder is None else folder
    name = vs.safe_filename(title) if title else os.path.basename(rel)[:-3]
    return _clean(owner, f"{home}/{name}.md")


def _into(owner, args: Dict[str, Any]) -> str:
    into = str(args.get("into") or "").strip()
    if not into:
        raise VaultError("it needs `into`")
    return _clean(owner, knowledge.host_path(owner, into)[0])


def _write_wiki(owner, action: str, args: Dict[str, Any]) -> List[str]:
    if action == "write" and str(args.get("action") or "").replace("-", "_").strip().lower() in WIKI_PARTIAL_EDITS:
        # page_args as the edit reads them, whatever it turns into (append, set_props)
        return [knowledge.locate(owner, knowledge.edit_page_args(owner, args)[0])[0]]
    if action in ("write", "rewrite"):
        to = knowledge.target_path(owner, "write", knowledge.write_args(args))
        return [_clean(owner, to)] if to else []
    if action == "append" and args.get("daily") is True:
        return [knowledge.target_path(owner, action, args) or ""]
    if action in ("append", "set_props", "link"):
        return [knowledge.locate(owner, knowledge.page_args(owner, args, action))[0]]
    if action == "propose_rewrite":
        return [knowledge.locate(owner, args)[0]]
    if action == "merge":
        return [p for p, _id in knowledge.merge_pages(owner, knowledge.page_args(owner, args, action))]
    if action == "compact":
        return [knowledge.locate(owner, knowledge.page_args(owner, args, action))[0], _into(owner, args)]
    if action == "consolidate":
        also = args.get("also") or []
        refs = knowledge.folded_in(args) + (also if isinstance(also, list) else [also])
        return [knowledge.locate(owner, knowledge._page_ref(x))[0] for x in refs] + [_into(owner, args)]
    return []


def _organise_wiki(owner, action: str, args: Dict[str, Any]) -> List[str]:
    if action == "move":
        rel = knowledge.locate(owner, knowledge.page_args(owner, args, action))[0]
        return [rel, _moved_to(owner, rel, args)]
    if action == "delete":
        folder, page = deleted(owner, args)
        return [_folder(owner, folder)] if page is None else [page[0]]
    if action in ("bulk_move", "bulk_tag"):
        from src.data import bulk_tidy
        try:
            pages = [p["path"] for p in bulk_tidy.wiki_select(owner, args)]
        except bulk_tidy.BulkError as exc:
            raise VaultError(str(exc)) from exc
        if action == "bulk_move":
            home = _folder(owner, args.get("to_folder"))
            pages += [home + os.path.basename(p) for p in pages]
        return pages
    if action == "retarget":
        from src.vault import maintenance
        source = knowledge._link_parts(args.get("from"))[1]
        pages = maintenance.pages_linking(owner, source, check=lambda rel: knowledge._retarget_check(owner, rel))
        if not pages:
            raise VaultError(f"no page links to [[{source}]]")
        return pages
    if action == "rehome":
        from src.data import bulk_tidy
        paths = bulk_tidy._list_arg(args.get("paths"))
        if paths:
            return [knowledge.locate(owner, {"path": p} if p.lower().endswith(".md") else {"target": p})[0]
                    for p in paths]
        return [_folder(owner, args.get("folder"))]
    if action == "attach":
        return [attach_page(owner, args["to"])] if str(args.get("to") or "").strip() else []
    return []


def _review(owner, action: str, args: Dict[str, Any]) -> List[str]:
    from src.vault import review
    if action == "mark" and isinstance(args.get("paths"), list) and args["paths"]:
        return [review._locate(owner, p) for p in args["paths"]]
    pages = [review._locate(owner, args.get("path") or args.get("target"))]
    return pages + ([review._locate(owner, args.get("to"))] if action == "move_section" else [])


def of_call(owner: Optional[str], tool: str, action: str, args: Dict[str, Any]) -> List[str]:
    """Every page and folder one call (single form, canonical ``action``) changes by its arguments; links that follow a
    moved page aside. Raises VaultError when a page it names can't be found."""
    owner = owner or None
    pick = {"write_wiki": _write_wiki, "organise_wiki": _organise_wiki, "manage_review": _review}.get(tool)
    out = pick(owner, action, args) if pick else []
    return list(dict.fromkeys(p for p in out if p))
