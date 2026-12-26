"""Research navigation primitives over Outis web tooling."""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.parse
from dataclasses import dataclass, field
from typing import Any

from src.constants import RESEARCH_SOURCE_CHUNK_CHARS, WEBEXPLORER_MAX_CHARS_LIMIT

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResearchAction:
    """Bounded navigation action from research planner."""

    tool: str
    args: dict[str, Any]


@dataclass
class ResearchPage:
    """Normalized readable page for extraction."""

    url: str
    title: str = ""
    content: str = ""
    og_image: str = ""
    figures: list[dict[str, Any]] = field(default_factory=list)
    success: bool = False
    retrieval: str = "fetch"
    error: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ResearchSourceAssessment:
    """Coarse quality metadata for gathered source."""

    kind: str
    score: int
    reason: str


def parse_research_actions(text: str, *, allowed_tools: set[str] | None = None) -> list[ResearchAction]:
    """Model reply -> bounded research actions; no arbitrary tools."""
    allowed = allowed_tools or {
        "web_search",
        "web_fetch",
        "library_search",
    }
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.removeprefix("```json").removeprefix("```").strip()
        if raw.endswith("```"):
            raw = raw[:-3].strip()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if isinstance(parsed, dict):
        parsed = parsed.get("actions")
    if not isinstance(parsed, list):
        return []
    actions: list[ResearchAction] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        has_tool_field = "tool" in item
        tool = str(item.get("tool") or item.get("action") or "").strip()
        if tool not in allowed:
            continue
        args = item.get("args")
        if not isinstance(args, dict):
            excluded = {"tool"} if has_tool_field else {"action"}
            args = {k: v for k, v in item.items() if k not in excluded}
        actions.append(ResearchAction(tool=tool, args=args))
    return actions


def assess_source(url: str, *, title: str = "", retrieval: str = "", summary: str = "") -> ResearchSourceAssessment:
    """Coarse source usefulness: primary vs secondary."""
    parsed = urllib.parse.urlparse(str(url or ""))
    host = (parsed.netloc or parsed.path.split("/", 1)[0]).lower().removeprefix("www.")
    path = (parsed.path or "").lower()
    text = " ".join([host, path, str(title or ""), str(summary or "")]).lower()
    retrieval = (retrieval or "fetch").lower()

    kind = "secondary"
    score = 55
    reason = "secondary web source"

    if host.endswith((".gov", ".edu", ".ac.uk")) or ".gov." in host:
        kind, score, reason = "official", 90, "government/academic domain"
    elif any(part in host for part in ("github.com", "huggingface.co", "docs.", "developer.", "support.")):
        kind, score, reason = "primary", 82, "primary project/vendor source"
    elif any(token in text for token in ("official", "documentation", "docs", "release notes", "press release")):
        kind, score, reason = "primary", 78, "primary-source wording"
    elif any(part in host for part in ("reddit.com", "quora.com", "stackoverflow.com", "news.ycombinator.com")):
        kind, score, reason = "community", 45, "community/forum source"
    elif any(token in text for token in ("affiliate", "coupon", "best-", "top-", "review")):
        kind, score, reason = "commercial", 40, "commercial/listicle source"

    if not str(summary or "").strip():
        score = max(10, score - 20)
        reason += "; weak extraction"

    return ResearchSourceAssessment(kind=kind, score=score, reason=reason)


class ResearchNavigator:
    """Web-navigation facade normalized for research."""

    def __init__(
        self,
        *,
        progress_callback=None,
        session_id: str = "",
        search_provider: str | None = None,
    ) -> None:
        self._progress = progress_callback
        self.session_id = session_id
        self.search_provider = (search_provider or "").strip()
        self.providers_used: list[str] = []
        self.last_search_error = ""

    async def search(self, query: str, *, count: int = 10) -> list[dict[str, Any]]:
        """Provider-chain web search, structured results."""
        try:
            from src.search.providers import _get_search_settings
            from src.search.core import _build_provider_chain, _call_provider

            settings = _get_search_settings()
            provider = self.search_provider or (settings.get("research_search_provider") or "").strip()
            if not provider:
                provider = settings.get("search_provider", "searxng")
            if provider == "auto":
                from src.search.providers import resolve_provider
                provider = resolve_provider(provider)
            if provider == "disabled":
                logger.info("Search is disabled for research")
                return []

            chain = _build_provider_chain(provider)
            raised = False
            for prov in chain:
                try:
                    results = await asyncio.to_thread(_call_provider, prov, query, count)
                    if results:
                        if prov not in self.providers_used:
                            self.providers_used.append(prov)
                        return results
                except Exception as e:
                    raised = True
                    logger.warning("Research search provider %s failed: %s", prov, e)
                    self.last_search_error = f"{prov}: {e}"
            if not raised:
                self.last_search_error = (
                    "no results from search provider(s): "
                    f"{', '.join(chain) if chain else provider}"
                )
            return []
        except Exception as e:
            logger.error("Research search failed for %r: %s", query, e)
            self.last_search_error = str(e)
            return []

    async def fetch(self, url: str, *, timeout: int = 10, max_bytes: int | None = None,
                    max_chars: int = RESEARCH_SOURCE_CHUNK_CHARS) -> ResearchPage:
        """Readable text from URL.  max_chars caps WebExplorer read."""
        try:
            from src.search.content import fetch_webpage_content
            from src.search import webexplorer_client as wx
            if await asyncio.to_thread(wx.backend) == "webexplorer":
                result = await wx.fetch_page(url, max_chars=max(200, min(int(max_chars), WEBEXPLORER_MAX_CHARS_LIMIT)))
                return self._normalize_fetch_page(url, wx.research_page(url, result))

            kwargs: dict[str, Any] = {"timeout": timeout}
            if max_bytes is not None:
                kwargs["max_bytes"] = max_bytes
            page = await asyncio.to_thread(fetch_webpage_content, url, **kwargs)
        except Exception as e:
            return ResearchPage(url=url, success=False, error=str(e))
        return self._normalize_fetch_page(url, page)

    @staticmethod
    def _normalize_fetch_page(url: str, page: Any) -> ResearchPage:
        if not isinstance(page, dict):
            return ResearchPage(url=url, success=False, error="fetch returned non-object result")
        content = str(page.get("content") or "").strip()
        return ResearchPage(
            url=url,
            title=str(page.get("title") or ""),
            content=content,
            og_image=str(page.get("og_image") or ""),
            figures=[f for f in (page.get("figures") or []) if isinstance(f, dict)],
            success=bool(page.get("success") and content),
            retrieval="fetch",
            error=str(page.get("error") or ""),
            meta=_page_meta(page),
        )

    async def library_search(self, query: str, *, owner: str, limit: int = 4,
                             include_research: bool = False,
                             exclude_ids: set[str] | None = None) -> list[dict[str, Any]]:
        """owner-scoped Library search, best first."""
        if owner is None:
            return []
        return await asyncio.to_thread(_library_search_sync, query, owner, limit,
                                       include_research, set(exclude_ids or ()))


_META_KEYS = ("author", "published", "date_published", "generator", "site_name")


def _page_meta(page: dict[str, Any]) -> dict[str, Any]:
    """Fetch metadata, normalised."""
    meta: dict[str, Any] = {}
    for key in ("meta_description", "meta_keywords"):
        if page.get(key):
            meta[key.removeprefix("meta_")] = str(page[key])[:500]
    for key in _META_KEYS:
        if page.get(key):
            meta["published" if key == "date_published" else key] = str(page[key])[:200]
    types = page.get("jsonld_types") or page.get("schema_types")
    if isinstance(types, (list, tuple)):
        meta["jsonld_types"] = [str(t)[:60] for t in types][:10]
    if meta:
        meta["has_meta"] = True
    return meta


def _library_search_sync(query: str, owner: str, limit: int, include_research: bool,
                         exclude_ids: set[str]) -> list[dict[str, Any]]:
    from core.database import Document, SessionLocal
    from src.documents.extras import score_document, search_terms
    from core.document_text import visible_text

    terms = search_terms(query)
    if not terms:
        return []
    phrase = " ".join(terms)
    with SessionLocal() as db:
        try:
            q = db.query(Document).filter(Document.owner == owner, Document.is_active == True)  # noqa: E712
            if not include_research:
                q = q.filter(Document.area != "research")
            rows = q.order_by(Document.updated_at.desc()).limit(500).all()
            scored = []
            for row in rows:
                if row.id in exclude_ids:
                    continue
                text = row.search_text or visible_text(row.current_content or "")
                score = score_document(row.title or "", text, terms, phrase)
                if score > 0:
                    scored.append((score, row, text))
            scored.sort(key=lambda item: -item[0])
            return [{"doc_id": row.id, "title": row.title or "Untitled", "text": text,
                     "earlier_research": (getattr(row, "area", "") == "research")}
                    for _score, row, text in scored[:max(1, limit)]]
        except Exception as exc:  # broken library must not stop web research
            logger.warning("Research library search failed: %s", exc)
            return []
