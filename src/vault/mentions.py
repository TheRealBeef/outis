""""Find mentions" (Links pane button): the utility model reads one page and says which existing pages /
entities it talks about by topic. Candidates only; the user links each with its own Link button (nothing is
linked here, no name spotting in code)."""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict, List, Optional

from src.vault import store as vs

logger = logging.getLogger(__name__)

ModelCall = Callable[[List[Dict[str, str]]], Awaitable[str]]

SYSTEM_PROMPT = (
    "You read one wiki page and a list of names: other wiki pages and entities (people, organisations, "
    "places...). Pick the names this page talks about, by topic or meaning, even when the page never writes "
    "the name. Skip names it only shares a word with. Only use names from the list, spelled as listed. "
    'Reply with JSON only: {"items": [{"name": "<name from the list>", "why": "<a few words>"}]}; '
    '{"items": []} when none fit.'
)


class MentionsError(Exception):
    pass


async def _utility_call(owner) -> Optional[ModelCall]:
    from src.models.endpoints import resolve_endpoint
    url, model, headers = resolve_endpoint("utility", owner=owner)
    if not url or not model:
        return None

    async def call(messages: List[Dict[str, str]]) -> str:
        from src.models.llm_core import llm_call_async
        return await llm_call_async(url, model, messages, temperature=0.1, max_tokens=900, headers=headers,
                                    timeout=90, thinking_mode="off", reasoning_fallback=False)
    return call


def _candidates(owner, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Names offered to the model: related pages first, then same-folder pages, then the rest; entities;
    pages already linked from it, itself and internal folders left out."""
    from src.constants import VAULT_MENTIONS_MAX_CANDIDATES
    from src.vault import editor as vault_editor
    from src.vault import search as vault_search
    from src.vault import structure as vault_structure
    names = vault_editor.names(owner)
    linked = {str(l.get("path") or "").casefold() for l in page.get("links") or [] if l.get("path")}
    linked |= {str(l.get("target") or "").strip().casefold() for l in page.get("links") or []}
    internal = {f.casefold() for f in vault_structure.internal_folders()}
    here = str(page.get("path") or "")
    folder = here.rsplit("/", 1)[0] if "/" in here else ""
    pages = [p for p in names.get("pages") or []
             if p["path"] != here and p["path"].casefold() not in linked and p["title"].casefold() not in linked
             and p["path"].split("/", 1)[0].casefold() not in internal]
    rank: Dict[str, int] = {}
    try:
        for i, r in enumerate(vault_search.related(owner, page.get("id") or "", limit=50)["items"]):
            rank[r["path"]] = i
    except Exception:
        logger.debug("find mentions: related pages unavailable", exc_info=True)
    big = len(pages) + 1000
    pages.sort(key=lambda p: (rank.get(p["path"], big), (p["path"].rsplit("/", 1)[0] if "/" in p["path"] else "") != folder,
                              p["title"].casefold()))
    out: List[Dict[str, Any]] = []
    seen = set()
    for p in pages:
        key = p["title"].casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": p["title"], "kind": "page", "path": p["path"]})
    for e in names.get("entities") or []:
        key = str(e.get("name") or "").casefold()
        if not key or key in seen or key in linked:
            continue
        seen.add(key)
        out.append({"name": e["name"], "kind": "entity", "id": e["id"]})
    return out[:VAULT_MENTIONS_MAX_CANDIDATES]


async def find_mentions(owner, path: str, *, model_call: Optional[ModelCall] = None) -> Dict[str, Any]:
    """``{"items": [{name, kind, path|id, why, link}], "offered": n}``: the model's picks among existing
    names, in its order. Raises MentionsError when no model is set up."""
    import asyncio
    from src.constants import VAULT_MENTIONS_MAX_CHARS, VAULT_MENTIONS_MAX_HITS
    from src.vault import editor as vault_editor
    page = await asyncio.to_thread(vault_editor.page_view, owner, path)
    cands = await asyncio.to_thread(_candidates, owner, page)
    if not cands:
        return {"items": [], "offered": 0}
    call = model_call or await _utility_call(owner)
    if call is None:
        raise MentionsError("No utility model is set up (Settings > Roles).")
    from src.trust.prompt_security import HEADER_VAULT, guard
    listing = "\n".join(f"- {c['name']}" + (" (entity)" if c["kind"] == "entity" else "") for c in cands)
    body = str(page.get("body") or "")[:VAULT_MENTIONS_MAX_CHARS]
    user = (f"Names:\n{listing}\n\n"
            + guard(f"Page title: {page.get('title') or ''}\n\n{body}", untrusted=True, header=HEADER_VAULT))
    try:
        raw = await call([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}])
    except Exception as exc:
        logger.warning("find mentions: model call failed: %s", exc)
        raise MentionsError("The model call failed; try again.") from exc
    from src.models.reply_json import reply_json
    got = reply_json(raw) or {}
    picks = got.get("items") if isinstance(got, dict) else got if isinstance(got, list) else []
    by_name = {c["name"].casefold(): c for c in cands}
    out, seen = [], set()
    for pick in picks or []:
        name = pick.get("name") if isinstance(pick, dict) else pick
        c = by_name.get(str(name or "").strip().strip("[]").casefold())
        if c is None or c["name"] in seen:
            continue
        seen.add(c["name"])
        why = " ".join(str(pick.get("why") or "").split())[:160] if isinstance(pick, dict) else ""
        out.append({**c, "why": why, "link": f"[[{c['name']}]]"})
        if len(out) >= VAULT_MENTIONS_MAX_HITS:
            break
    return {"items": out, "offered": len(cands)}
