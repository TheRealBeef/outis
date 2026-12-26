"""Wiki recall per chat turn: quick search on the conversation query; strong hits offer ``find_wiki`` and add
the best section of each trusted one as ``[[Page#Heading]]: section``, best last. Strength = how the search
found the page (``via``: meaning over the calibrated floor, title / alias name, or a section holding every
content term); a word-only hit (``terms`` alone) also needs meaning >= ``knowledge_word_only_floor`` while
vectors are up. No word-coverage test. Floor for a thin latest message: at most ``RECALL_PREVIOUS_ONLY_MAX``
hits that only the earlier turns found (``memory.context.cap_earlier_only``); size: the turn's recall budget
(``turn_recall.recall_limit``).

Settings ``wiki_recall`` (on/off), ``knowledge_word_only_floor`` (shared with atoms, entities, how-tos).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from src import constants as C
from core.lru import LRU
from src.settings.read import setting_bool

logger = logging.getLogger(__name__)

LABEL = "wiki pages: retrieved context"
LEAD = ("Wiki sections matching the conversation (best section of each page, best last; may be outdated; "
        + C.KNOWLEDGE_FACT_RECALL + "). "
        "Use one only if it bears on the request; cite it as its [[Page#Heading]] handle; "
        "find_wiki read target=\"Page#Heading\" for the whole section, target=\"Page\" for the page.")
STRONG_VIA = frozenset({"meaning", "name", "terms"})
EXCLUDED_FOLDERS = (C.VAULT_MEMORY_FOLDER, C.VAULT_ENTITIES_FOLDER, C.VAULT_MANUAL_FOLDER, C.VAULT_PLANS_FOLDER,
                    C.VAULT_SKILLS_FOLDER)
_EMPTY: Dict[str, Any] = {"offer": False, "hits": [], "untrusted": 0}
_CACHE = LRU(C.WIKI_RECALL_CACHE)


def enabled() -> bool:
    return setting_bool("wiki_recall")


def strong(hit: Dict[str, Any]) -> bool:
    """Found by meaning, by name, or a section holds every content term of the query."""
    return bool(STRONG_VIA & set(hit.get("via") or ()))


def word_only_floor() -> float:
    """Calibrated meaning a word-only hit needs while vectors are up (0 = words alone pass)."""
    try:
        from src.settings.specs import read
        return float(read("knowledge_word_only_floor"))
    except Exception:
        return float(C.RECALL_WORD_ONLY_FLOOR)


def word_bar(via, meaning: Optional[float], floor: Optional[float] = None) -> bool:
    """False only for a word-only hit (``terms`` without ``meaning`` / ``name``) whose known meaning
    score is under the floor; unknown meaning (no vectors, not embedded yet) keeps today's bar."""
    via = set(via or ())
    if via & {"meaning", "name"} or "terms" not in via or meaning is None:
        return True
    floor = word_only_floor() if floor is None else floor
    return floor <= 0 or meaning >= floor


def relevant(hit: Dict[str, Any], floor: Optional[float] = None) -> bool:
    """Strong and past the word-only bar (wiki sections, entity matches)."""
    return strong(hit) and word_bar(hit.get("via"), hit.get("meaning"), floor)


def _strong_hits(owner, query: str, project_page: Optional[str] = None) -> List[Dict[str, Any]]:
    from src.vault import search as vault_search
    if not query:
        return []
    found = vault_search.search_pages(owner, query, limit=None, exclude_folders=EXCLUDED_FOLDERS,
                                      skip_section=rules_section(owner, project_page))
    floor = word_only_floor()
    return [h for h in found.get("hits") or [] if relevant(h, floor) and not rules_page(owner, h.get("path"))]


def rules_page(owner, path) -> bool:
    from src.vault import library
    return library.special_kind(owner, path) == library.RULES


def rules_section(owner, project_page: Optional[str] = None):
    """``search_pages(skip_section=)``: rules are always on, never recalled: the Rules page and any section under a
    project page's ``## Rules`` (any ancestor heading). ``project_page`` (the chat's own project page path):
    its ``## Goals`` too, already in that chat's context."""
    from src.constants import VAULT_GOALS_HEADING, VAULT_RULES_HEADING
    from src.vault import library
    want = VAULT_RULES_HEADING.strip().lower()
    own = {VAULT_GOALS_HEADING.strip().lower()}
    mine = str(project_page or "").strip().lower()

    kinds: dict = {}

    def skip(path, heading_path) -> bool:
        kind = kinds.get(path)
        if kind is None:
            kind = kinds[path] = library.special_kind(owner, path)
        if kind == library.RULES:
            return True
        if kind != library.PROJECT:
            return False
        heads = {str(h).strip().lower() for h in heading_path or ()}
        return want in heads or (bool(mine) and str(path or "").strip().lower() == mine and bool(heads & own))
    return skip


def own_project_page(owner, session_id: Optional[str]) -> Optional[str]:
    """Path of the chat's own project page, or None."""
    if not session_id:
        return None
    try:
        from src.projects import store as projects
        from src.vault import library
        info = projects.project_of_session(session_id, owner)
        return library.project_rel(info["name"], owner=owner, pid=info["id"]) if info else None
    except Exception:
        return None


def _search(owner, query: str, previous: str = "", project_page: Optional[str] = None) -> Dict[str, Any]:
    from src.memory.context import cap_earlier_only, fuse_ranked
    from src.vault import store as vs, trust as vault_trust
    if not vs.enabled() or not vs.owner_root(owner).is_dir():
        return dict(_EMPTY)
    hits = _strong_hits(owner, query, project_page)
    if previous:
        fused = fuse_ranked(((hits, C.RECALL_LATEST_WEIGHT),
                             (_strong_hits(owner, previous, project_page), C.RECALL_PREVIOUS_WEIGHT)),
                            key=lambda h: h.get("id"), k=C.VAULT_SEARCH_RRF_K)
        hits = cap_earlier_only([h for h, _score in fused], {h.get("id") for h in hits}, lambda h: h.get("id"))
    trusted = [h for h in hits if vault_trust.is_trusted(h.get("trust"))]
    trusted.sort(key=lambda h: bool(h.get("stale")))
    return {"offer": bool(hits), "hits": trusted, "untrusted": len(hits) - len(trusted)}


def recall(owner, query: str, previous: str = "", project_page: Optional[str] = None) -> Dict[str, Any]:
    """{offer, hits (trusted, best first), untrusted (count)} for the latest message ``query`` and this
    chat's earlier turns ``previous`` (weighted lower); cached per query and index state. ``project_page``:
    the chat's own project page (``own_project_page``), whose Goals are left out (in context already)."""
    query = " ".join(str(query or "").split())
    previous = " ".join(str(previous or "").split())
    if not (query or previous) or not enabled():
        return dict(_EMPTY)
    try:
        from src.vault import search as vault_search
        key = (str(owner or ""), query, previous, vault_search.generation(), word_only_floor(),
               str(project_page or ""))
    except Exception:
        return dict(_EMPTY)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    try:
        out = _search(owner or None, query, previous, project_page)
    except Exception as exc:
        logger.debug("wiki recall skipped: %s", exc)
        out = dict(_EMPTY)
    return _CACHE.put(key, out)


def render(found: Dict[str, Any]) -> str:
    """Body for the context message: handle + best section of each trusted hit, best last."""
    hits: List[Dict[str, Any]] = found.get("hits") or []
    if not hits:
        return ""
    lines = [LEAD]
    if found.get("untrusted"):
        lines.append(f"{found['untrusted']} more matching page(s) hold outside content: find_wiki search shows them.")
    lines.extend(hit_line(hit) for hit in reversed(hits))
    return "\n".join(lines)


def unchecked_note(hit: Dict[str, Any]) -> str:
    """`` (as of <last review>, unchecked)`` for a page whose review is overdue (search ``stale``), else ''."""
    if not hit.get("stale"):
        return ""
    from src.vault import stale as vault_stale
    fm = hit.get("frontmatter") or {}
    since = vault_stale.reviewed_on(fm) or vault_stale._day(fm.get("updated")) or ""
    return f" (as of {since}, unchecked)" if since else " (unchecked)"


def hit_line(hit: Dict[str, Any]) -> str:
    """One hit's line: handle (review overdue: ``(as of <date>, unchecked)``) + best section."""
    from src.trust.prompt_security import neutralize_text
    text = " ".join(neutralize_text(hit.get("section") or hit.get("snippet") or "").split())
    head = f"- {hit.get('citation') or '[[' + str(hit.get('title') or '') + ']]'}{unchecked_note(hit)}"
    return head + (": " + text if text else "")


def message_for(found: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Late per-turn context message for ``found``, or None (no trusted strong hit)."""
    body = render(found)
    if not body:
        return None
    from src.trust.prompt_security import untrusted_context_message
    msg = untrusted_context_message(LABEL, body, arm_tool_gate=False)
    msg["_placement"] = "late"
    return msg


def context_message(owner, query: str, previous: str = "") -> Optional[Dict[str, Any]]:
    """Late per-turn context message, or None (no strong trusted hit, or off)."""
    return message_for(recall(owner, query, previous))


def offer(owner, query: str, previous: str = "") -> bool:
    """A strong wiki hit for this query: offer ``find_wiki`` this turn."""
    return bool(recall(owner, query, previous).get("offer"))
