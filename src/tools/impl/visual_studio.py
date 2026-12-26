"""find_visual list / organise over the Studio > Animation library.

``list_library`` (``studio``: {query, kind, folder, tag, collection}) lists refs of every reusable item (rigs,
motion clips, expressions, faces, looks, templates, storyboards, video edit lists, sound effects ...);
``organise_library`` (``studio``: {ref | refs, folder, tags, add_tags, remove_tags, collection,
remove_collection}) moves, tags and collects them. Storage: src/studio/library.py."""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from src.tools.utils import invalid_args, tool_err

ACTIONS = ("list_library", "organise_library")

_EXAMPLE = ('find_visual {"action": "organise", "ref": "rig:Grey fox", "folder": "Characters/Animals", '
            '"add_tags": ["hero"], "collection": "Fox short"}')


def _opts(args: Dict[str, Any]) -> Dict[str, Any]:
    v = args.get("studio")
    if isinstance(v, str) and v.strip().startswith("{"):
        try:
            v = json.loads(v)
        except ValueError as exc:
            raise ValueError(f"studio is not valid JSON ({exc.msg} at char {exc.pos}).")
    if v in (None, ""):
        return {}
    if not isinstance(v, dict):
        raise ValueError("studio: an object, e.g. " + _EXAMPLE)
    return v


def handle(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.studio import library as SL
    try:
        o = _opts(args)
        if action == "list_library":
            folder = o.get("folder")
            listing = SL.items(owner, query=str(o.get("query") or ""), kind=str(o.get("kind") or ""),
                               folder=None if folder is None else str(folder), tag=str(o.get("tag") or ""),
                               collection=str(o.get("collection") or ""), thumbs=False)
            return {"output": SL.describe_rows(listing), "exit_code": 0}
        refs = o.get("refs") if isinstance(o.get("refs"), list) else [o.get("ref")]
        if not any(refs):
            return invalid_args("ref: the item to organise, e.g. " + _EXAMPLE
                                + " (find_visual action=list shows the refs).")
        rows = SL.organise(owner, refs, folder=o.get("folder"), tags=o.get("tags"), add_tags=o.get("add_tags"),
                           remove_tags=o.get("remove_tags"), collection=o.get("collection"),
                           remove_collection=o.get("remove_collection"))
        lines = []
        for r in rows:
            bits = [f"folder {r['folder'] or '(top)'}", "tags " + (", ".join(r["tags"]) or "none")]
            if r["collections"]:
                bits.append("in " + ", ".join(r["collections"]))
            lines.append(f"- {r['ref']}: {'; '.join(bits)}")
        return {"output": "Organised in the Studio library:\n" + "\n".join(lines), "exit_code": 0}
    except SL.StudioError as exc:
        if exc.status == 404:
            return tool_err(str(exc), trust="own")
        return invalid_args(str(exc))
    except ValueError as exc:
        return invalid_args(str(exc))
