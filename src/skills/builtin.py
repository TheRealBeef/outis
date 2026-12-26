"""Install shipped built-in skills as read-only ``Skills/`` pages (level app) in every owner's vault.

Installed like the Manual: recorded per owner in ``.skills.json`` (name -> page hash); a page counts as
built-in only while its text matches that record and its history level is ``app``. A changed copy is kept as
the owner's own draft (``<name>-edited``) before the shipped text is put back; retired built-ins leave the
vault.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

from src.constants import BUILTIN_SKILLS_DIR

from .format import Skill
from .store import SkillsManager, bump_skills_generation

logger = logging.getLogger(__name__)

_BUILTIN_ROOT = Path(BUILTIN_SKILLS_DIR)
_SYSTEM = {"author": "system", "reason": "app skills"}


def shipped() -> Tuple[Dict[str, Skill], bool]:
    """``({name: Skill}, all files read)`` of ``resources/skills/``."""
    out: Dict[str, Skill] = {}
    ok = True
    paths = sorted(_BUILTIN_ROOT.rglob("SKILL.md")) if _BUILTIN_ROOT.is_dir() else []
    for path in paths:
        try:
            skill = Skill.from_markdown(path.read_text(encoding="utf-8"))
        except Exception:
            ok = False
            continue
        skill.owner, skill.source, skill.status, skill.confidence = None, "builtin", "published", 1.0
        skill.created = ""
        out[skill.name] = skill
    return out, ok


def _kept_copy(owner: Optional[str], path: Path) -> Optional[str]:
    """Move a changed / foreign page off a built-in's path; it stays the owner's own draft."""
    from src.vault import skill_pages as pages
    base = path.stem + "-edited"
    dest, i = path.with_name(f"{base}.md"), 2
    while dest.exists():
        dest, i = path.with_name(f"{base}-{i}.md"), i + 1
    try:
        pages.move(owner, path, dest)
        return dest.stem
    except Exception as exc:
        logger.warning("Built-in skill %s: changed copy not kept: %s", path.stem, exc)
        return None


def install_for(owner: Optional[str], skills: Dict[str, Skill], complete: bool) -> set:
    """Install / refresh one vault's built-in pages -> names newly installed."""
    from src.vault import skill_pages as pages
    from src.vault import trust as vault_trust
    from src.vault import store as vs
    owner = owner or None
    state = pages.load_state(owner)
    installed: set = set()
    changed = False
    for name, skill in skills.items():
        path = pages.page_path(owner, name, create=True)
        disk = pages.file_hash(path)
        pid = None
        if disk is not None:
            text = path.read_text(encoding="utf-8", errors="replace")
            pid = pages.page_id_of(text)
            same = pid is not None and vs._hash(skill.to_page(pid).encode("utf-8")) == disk
            if state.get(name) != disk and not (name not in state and same):
                _kept_copy(owner, path)  # owner's edit or own page: never overwritten
                disk = pid = None
        pid = pid or pages.new_id()
        new_text = skill.to_page(pid)
        new_hash = vs._hash(new_text.encode("utf-8"))
        level = pages.levels(owner, {pid: disk}).get(pid) if disk else None
        if disk == new_hash and level == vault_trust.APP:
            continue
        if name not in state or disk is None:
            installed.add(name)
        pages.write(owner, path, new_text, pid, who=_SYSTEM, trust=vault_trust.APP)
        if disk == new_hash:  # same bytes, lost app level: re-pin
            from src.vault import history as vault_history
            with vault_history.actor("system", reason="app skills", trust=vault_trust.APP):
                vault_history.record_current(owner, pid, pages.rel(owner, path), path.read_bytes())
        state[name] = new_hash
        changed = True
    if complete and skills:
        for name in [n for n in state if n not in skills]:
            path = pages.page_path(owner, name)
            if pages.file_hash(path) == state[name]:
                pages.remove(owner, path)
            state.pop(name, None)
            changed = True
    if changed:
        pages.save_state(owner, state)
        bump_skills_generation()
    return installed


def install_builtin_skills(manager: SkillsManager, owners: Iterable[Optional[str]]) -> int:
    """Install built-ins into the default vault, ``owners``' and every known vault -> names new anywhere."""
    from src.vault import skill_pages as pages
    skills, complete = shipped()
    targets = [None]
    for o in list(owners or ()) + list(pages.owners()):
        if (o or None) not in targets:
            targets.append(o or None)
    installed: set = set()
    for owner in targets:
        try:
            installed |= install_for(owner, skills, complete)
        except Exception as exc:
            logger.warning("Built-in skills for %s not installed: %s", owner or "default", exc)
    manager._ctx = None
    return len(installed)
