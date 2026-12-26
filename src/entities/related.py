""""Related" lines for a chat turn: 1-hop graph neighbours of what recall injected.

Seeds: wiki hits and entity pages shown this turn (page ids) plus recalled memories. Edges: wiki
[[links]] both ways, frontmatter ``entities`` both ways, entity links to notes / memories
(``entity_links``). Hubs (more than ``RELATED_HUB_DEGREE`` links) are neither listed nor expanded.
Only trusted pages / entities are listed; nothing is loaded, only a handle + summary each.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from src import constants as C
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

LABEL = "related: linked items"
LEAD = ("Linked to the recalled items above, not loaded (best last). Open a page with find_wiki read, "
        "an entity with find_entities {\"id\": ...}, if you need more.")
_EXCLUDED = (C.VAULT_MEMORY_FOLDER, C.VAULT_MANUAL_FOLDER, C.VAULT_PLANS_FOLDER, C.VAULT_SKILLS_FOLDER)


def _clip(text: Any) -> str:
    from src.trust.prompt_security import neutralize_text
    from core.text_clip import clip
    return clip(neutralize_text(text), C.RELATED_SUMMARY_CHARS, flat=True)


def _norm(name: Any) -> str:
    text = str(name or "").strip()
    if text.startswith("[[") and text.endswith("]]"):
        text = text[2:-2].split("|", 1)[0]
    return " ".join(text.lower().split())


def _excluded(path: str, fm: Dict[str, Any]) -> bool:
    from src.vault import store as vs
    return any(path.startswith(f + "/") for f in _EXCLUDED) or vs.is_plan_page(path, fm)


def neighbours(owner, *, page_ids: Iterable[str] = (), entity_ids: Iterable[str] = (),
               memory_ids: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Trusted 1-hop neighbours not among the seeds, most-connected first:
    ``[{"id", "kind": "page"|"entity", "line", "handle" (pages)}]``."""
    from core.database import EntityLink, VaultLink, VaultPage
    from src.entities import context as entity_context, store as es
    from src.vault import store as vs, trust as vault_trust
    from src.vault.meta import as_list
    seeds = {str(i) for i in (*page_ids, *entity_ids) if i}
    memory_ids = {str(i) for i in memory_ids if i}
    if not seeds and not memory_ids:
        return []
    e_owner = es.norm_owner(owner)
    counts: Dict[str, int] = {}

    def bump(pid: Optional[str]) -> None:
        if pid and pid not in seeds:
            counts[pid] = counts.get(pid, 0) + 1

    sess = vs._default_session()
    try:
        rows = {p.id: p for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()}
        links = [(a, b) for a, b in vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target_id),
                                                     VaultLink.owner, owner).all() if b and a != b]
        with es._session() as db:
            elinks = [(ln.entity_id, ln.target_type, ln.target_id) for ln in es._visible(
                db.query(EntityLink), EntityLink, e_owner).filter(
                EntityLink.target_type.in_(("memory", "note"))).all()]
        degree: Dict[str, int] = {}
        for a, b in links:
            degree[a] = degree.get(a, 0) + 1
            degree[b] = degree.get(b, 0) + 1
        for e, _t, t in elinks:
            degree[e] = degree.get(e, 0) + 1
            degree[t] = degree.get(t, 0) + 1

        def hub(pid: str) -> bool:
            return degree.get(pid, 0) > C.RELATED_HUB_DEGREE

        fms = {pid: loads_or(p.frontmatter, {}) for pid, p in rows.items()}
        names: Dict[str, set] = {}
        for pid, p in rows.items():
            names[pid] = {Path(p.path).stem.lower(), *(str(a).lower() for a in loads_or(p.aliases, []))}
        by_name: Dict[str, List[str]] = {}
        for pid, ns in names.items():
            for n in ns:
                by_name.setdefault(n, []).append(pid)
        live = {s for s in seeds if s in rows and not hub(s)}
        for a, b in links:
            if a in live:
                bump(b)
            if b in live:
                bump(a)
        for e, t_type, t in elinks:
            if t_type == "memory" and t in memory_ids:
                bump(e)
            elif t_type == "note":
                if e in live:
                    bump(t)
                if t in live:
                    bump(e)
        seed_names = set().union(*(names.get(s, set()) for s in live)) if live else set()
        for pid, fm in fms.items():
            listed = {_norm(x) for x in as_list(fm.get("entities"))}
            if not listed:
                continue
            if pid in live:
                for n in listed:
                    found = by_name.get(n) or []
                    if len(found) == 1:
                        bump(found[0])
            elif listed & seed_names:
                bump(pid)

        candidates = [pid for pid in counts if pid in rows and not hub(pid)
                      and not _excluded(rows[pid].path, fms[pid])]
        entity_folder = C.VAULT_ENTITIES_FOLDER + "/"
        pages = [rows[pid] for pid in candidates if not rows[pid].path.startswith(entity_folder)]
        levels = vault_trust.page_levels(sess, owner, pages) if pages else {}
        stems: Dict[str, int] = {}
        for p in rows.values():
            stem = Path(p.path).stem.lower()
            stems[stem] = stems.get(stem, 0) + 1
        out = []
        for pid in candidates:
            p = rows[pid]
            if p.path.startswith(entity_folder):
                try:
                    ent = es.get_entity(e_owner, pid)
                except Exception:
                    continue
                if not ent or ent.get("status") == "archived":
                    continue
                if not (entity_context.trusted_source(ent.get("origin"))
                        and entity_context.trusted_source(ent.get("text_source") or ent.get("origin"))):
                    continue
                line = f"- {_clip(ent.get('name'))} ({ent.get('kind') or 'entity'})"
                summary = _clip(ent.get("summary"))
                out.append({"id": pid, "kind": "entity",
                            "line": line + (f": {summary}" if summary else "") + f" · id {pid}"})
                continue
            if not vault_trust.is_trusted(levels.get(pid)):
                continue
            stem = Path(p.path).stem
            handle = p.path[:-3] if stems.get(stem.lower(), 0) > 1 and p.path.lower().endswith(".md") else stem
            summary = _clip(fms[pid].get("summary"))
            out.append({"id": pid, "kind": "page", "handle": handle,
                        "line": f"- [[{handle}]]" + (f": {summary}" if summary else "")})
    finally:
        sess.close()
    out.sort(key=lambda item: (-counts[item["id"]], item["line"].lower()))
    return out


def tools_for(items: Iterable[Dict[str, Any]]) -> List[str]:
    """Tools that open the listed items."""
    kinds = {i.get("kind") for i in items}
    return [t for t, k in (("find_wiki", "page"), ("find_entities", "entity")) if k in kinds]


def message_for(items: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Late untrusted-wrapped "related" message (items given best first, shown best last), or None."""
    if not items:
        return None
    from src.trust.prompt_security import untrusted_context_message
    body = "\n".join([LEAD, *(i["line"] for i in reversed(items))])
    msg = untrusted_context_message(LABEL, body, arm_tool_gate=False)
    msg["_placement"] = "late"
    return msg
