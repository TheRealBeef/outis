"""A visual-tool's editable spec file in the chat's workspace folder.

The first render of a spec-based visual (template, recipe, cutout, scene, storyboard, Mermaid) writes its call as
``<title>.spec.json``; the Gallery item records it (``made_by.spec_file`` = {path (as the agent sees it), abs}).
Iterating = edit the file, then ``visual-tool from_workspace=<file> replace=<id>``: the file is the whole spec.
Re-renders that do not read the file (an inline replace, the user's Adjust, Render final) write it again, so it
always holds what the item shows. Raw SVG, imported files and batches have no spec file.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

_NO_FILE = ("svg", "frames", "svg_file")


def file_args(kind: Any, fields: Any) -> Optional[Dict[str, Any]]:
    """visual-tool args that render ``kind`` with ``fields`` again (what from_workspace reads), or None."""
    from src.gallery.visuals import free_kind
    if not isinstance(fields, dict) or not kind:
        return None
    free = free_kind(kind)
    if free in _NO_FILE:
        return None
    clean = {k: v for k, v in fields.items() if not str(k).startswith("_")}
    if free == "scene":
        return {"scene": clean}
    if free == "mermaid":
        return {"mermaid": clean}
    if free == "recipe":
        return {"recipe": str(kind), "fields": clean}
    return {"template": str(kind), "fields": clean}


def from_stored(spec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """file_args of a stored Gallery spec (its theme / style back in the fields)."""
    fields = dict(spec.get("fields") or {}) if isinstance(spec.get("fields"), dict) else None
    if fields is None:
        return None
    for k in ("theme", "style"):
        if spec.get(k) and k not in fields:
            fields[k] = spec[k]
    return file_args(spec.get("template"), fields)


def recorded(spec: Any) -> Optional[Dict[str, str]]:
    """{path, abs} of the spec file a stored Gallery spec records, or None."""
    made = spec.get("made_by") if isinstance(spec, dict) else None
    rec = made.get("spec_file") if isinstance(made, dict) else None
    if isinstance(rec, dict) and rec.get("path") and rec.get("abs"):
        return {"path": str(rec["path"]), "abs": str(rec["abs"])}
    return None


def record_of(abs_path: str) -> Dict[str, str]:
    """The record of a file the call read (path as the agent sees it)."""
    from src.tools.execution import _display_tool_path
    real = os.path.realpath(abs_path)
    return {"path": _display_tool_path(real), "abs": real}


def locate(rec: Dict[str, str], owner: Optional[str], session_id: Optional[str]) -> str:
    """Absolute path of a recorded spec file that still exists inside the chat's workspace; VisualError if not."""
    from src.gallery import visual_import as VI
    from src.tools.execution import get_active_workspace
    if get_active_workspace():
        return VI.resolve(rec["path"], owner, session_id)
    return VI.resolve("", owner, session_id, stored=rec["abs"], stored_session=session_id)


def missing_error(rec: Dict[str, str]) -> str:
    return (f"replace: this item's spec file {rec['path']} is gone (moved or deleted). Pass from_workspace=<its "
            "path> with replace, or send the whole spec inline.")


def _stem(title: str) -> str:
    return re.sub(r"[^A-Za-z0-9._ -]+", "", str(title or "visual")).strip().replace(" ", "_") or "visual"


def _free_name(stem: str) -> str:
    """``<stem>.spec.json``, or ``<stem>-N.spec.json`` when taken (the suffix stays whole)."""
    from src.constants import VISUAL_SPEC_FILE_SUFFIX
    from src.tools.execution import _resolve_tool_path
    for n in range(1000):
        name = stem + (f"-{n}" if n else "") + VISUAL_SPEC_FILE_SUFFIX
        if not os.path.lexists(_resolve_tool_path(name)):
            return name
    raise ValueError("no free spec file name")


def _dump(args: Dict[str, Any]) -> bytes:
    from src.constants import VISUAL_DATA_MAX_BYTES
    data = (json.dumps(args, indent=2, ensure_ascii=False, default=str) + "\n").encode("utf-8")
    if len(data) > VISUAL_DATA_MAX_BYTES:
        raise ValueError(f"the spec is over {VISUAL_DATA_MAX_BYTES // 1024 ** 2} MB")
    return data


def _overwrite(path: str, data: bytes, owner: Optional[str], in_turn: bool) -> None:
    from src.workspace import files as ws_files
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    ws_files.share_agent_written([path])
    if in_turn:
        ws_files.mark_agent_written(owner, [path])


def write(args: Dict[str, Any], title: str, *, owner: Optional[str], session_id: Optional[str],
          existing: Optional[Dict[str, str]] = None, allow_new: bool = False) -> Tuple[Optional[Dict[str, str]], str]:
    """Write ``args`` to the item's spec file: ``existing`` overwritten in place (re-created at its path in a turn
    when gone); none and ``allow_new`` = a new ``<title>.spec.json`` in the chat's folder (a taken name gets -1).
    Returns (the record now, a problem line or ""). Never raises: the render is saved either way."""
    from src.gallery.visuals import VisualError
    from src.tools.execution import get_active_workspace
    from src.trust.security import owner_is_admin_or_single_user
    in_turn = bool(get_active_workspace())
    try:
        data = _dump(args)
        if existing:
            try:
                path = locate(existing, owner, session_id)
            except VisualError:
                path = ""
            if path:
                _overwrite(path, data, owner, in_turn)
                return record_of(path) if in_turn else existing, ""
            if not in_turn:
                return existing, ""
        elif not allow_new or not in_turn:
            return None, ""
        if not owner_is_admin_or_single_user(owner):
            return existing, ""
        from src.tools.impl.document_export import save_to_workspace
        from src.tools.execution import _resolve_tool_path
        raw = existing["path"] if existing else _free_name(_stem(title))
        where = save_to_workspace(raw, "", data, owner=owner, outside=False, label="visual spec")
        return record_of(_resolve_tool_path(where)), ""
    except Exception as exc:  # noqa: BLE001
        logger.info("visual spec file not written: %s", exc)
        return existing, f"Spec file not written: {exc}."
