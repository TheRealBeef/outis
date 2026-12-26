"""Skills "New" = seen list ``skills`` (core/seen.py).

Skills are ``Skills/<name>.md`` vault pages, so the list reads vault history like Wiki and Notes
(src/vault/seen_list.py ``history_items``): id = skill name, snap = name, description, version and a content
line (hash of the fields that make a new version), so a rewritten procedure is "Changed" too.
"""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional

from core import seen
from src import constants as C

SEEN_LIST = "skills"


def _skill_id(page) -> Optional[str]:
    parts = str(page.path or "").replace("\\", "/").lstrip("/").split("/")
    if len(parts) != 2 or parts[0].casefold() != C.VAULT_SKILLS_FOLDER.casefold() or not parts[1].endswith(".md"):
        return None
    return PurePosixPath(parts[1]).stem


def skill_snap(text: str, path: str) -> Dict[str, Any]:
    from src.skills.history import content_key
    from src.skills.format import Skill
    skill = Skill.from_markdown(text)
    data = skill.to_dict()
    return {"name": str(data.get("name") or PurePosixPath(path).stem), "description": str(data.get("description") or ""),
            "version": str(data.get("version") or ""), "content": f"content {content_key(data)[:8]}"}


def _provider(owner: str, since: float) -> List[Dict[str, Any]]:
    from src.vault import seen_list as vault_seen
    return vault_seen.history_items(SEEN_LIST, owner, since, select=_skill_id, snap_of=skill_snap)


def register() -> None:
    seen.register_list(SEEN_LIST, _provider, area="skills")


register()
