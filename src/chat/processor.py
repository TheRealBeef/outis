import logging
import math
import re
import threading
import time
from collections import Counter
from typing import List, Dict, Any, Optional, Tuple
from src.chat.helpers import extract_urls
from src.documents.youtube import is_youtube_url
from src.search.core import comprehensive_web_search
from src.search.content import fetch_webpage_content
from src.trust.prompt_security import UNTRUSTED_CONTEXT_POLICY, untrusted_context_message

logger = logging.getLogger(__name__)


def _clean_search_query(query: str, max_len: int = 200) -> str:
    """Drop fenced code from search query, keep inline code. All-code -> ""."""
    import markdown as _md
    from bs4 import BeautifulSoup as _BS

    html = _md.markdown(query, extensions=["fenced_code"])
    soup = _BS(html, "html.parser")

    for pre in soup.find_all("pre"):
        pre.decompose()

    for code in soup.find_all("code"):
        code.replace_with(code.get_text())

    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text)
    return text[:max_len]


def _search_query_messages(message: str, history: Any) -> List[Dict[str, str]]:
    """Prompt that turns ``message`` into a search query; the last earlier messages resolve its references."""
    from src.constants import SEARCH_QUERY_HISTORY_TURN_CHARS, SEARCH_QUERY_HISTORY_TURNS
    from src.memory.context import _message_text
    from src.models.text_helpers import strip_helper_reply

    def _get(m, key):
        return m.get(key) if isinstance(m, dict) else getattr(m, key, None)
    turns = [m for m in (history if isinstance(history, list) else []) if _get(m, "role") in ("user", "assistant")]
    if turns and _get(turns[-1], "role") == "user":  # this turn's own message
        turns.pop()
    lines = []
    for m in turns[-SEARCH_QUERY_HISTORY_TURNS:]:
        said = " ".join(strip_helper_reply(_message_text(_get(m, "content"))).split())
        if said:
            lines.append(f"{_get(m, 'role')}: {said[:SEARCH_QUERY_HISTORY_TURN_CHARS]}")
    if not lines:
        return [{"role": "system", "content": "Extract a concise search query from the user's message. "
                                              "Reply ONLY with the query."},
                {"role": "user", "content": message}]
    return [{"role": "system", "content": "Extract a concise search query from the user's latest message. Use the "
                                          "earlier conversation only to resolve what it refers to (names, pronouns), "
                                          "and leave out earlier topics it does not refer to. "
                                          "Reply ONLY with the query."},
            {"role": "user", "content": "Earlier conversation:\n" + "\n".join(lines)
                                        + f"\n\nLatest message:\n{message}"}]


_STOPWORDS = frozenset(
    "a an the is am are was were be been being have has had do does did "
    "will would shall should can could may might must need ought dare "
    "i me my mine we us our ours you your yours he him his she her hers "
    "it its they them their theirs this that these those "
    "and but or nor not no so if then else than too also very "
    "in on at to for of by with from up out about into over after "
    "what when where which who whom how why all each every some any "
    "just very really actually like well also still already even "
    "oh ok okay yes yeah hey hi hello thanks thank please sorry "
    "much more most own other another such only same here there "
    "because while during before until since through between both "
    "few many several some none nothing something anything everything "
    "get got make made go going went been come came take took "
    "know think want let say tell give see look find way thing "
    "don doesn didn won wouldn couldn shouldn wasn weren isn aren haven hasn "
    "don't doesn't didn't won't wouldn't couldn't shouldn't "
    "it's i'm i've i'll i'd you're you've you'll he's she's we're we've they're they've "
    "that's there's here's what's who's how's let's can't".split()
)

def _content_tokens(text: str) -> list:
    """Content words: lowercase, >= 3 chars, no stopwords."""
    words = re.findall(r'[a-z0-9]+(?:[-_][a-z0-9]+)*', text.lower())
    return [w for w in words if len(w) >= 3 and w not in _STOPWORDS]


def _late(message: Dict[str, Any]) -> Dict[str, Any]:
    """Place per-turn message before latest user turn."""
    message["_placement"] = "late"
    return message


class ChatProcessor:
    _call_state = threading.local()

    @property
    def _last_used_memories(self):
        return getattr(self._call_state, "used_memories", [])

    @_last_used_memories.setter
    def _last_used_memories(self, value):
        self._call_state.used_memories = value

    @property
    def _last_always(self):
        """This call's always-on set (``library.always_on``), for the turn's tool sections."""
        return getattr(self._call_state, "always", None)

    @_last_always.setter
    def _last_always(self, value):
        self._call_state.always = value

    @property
    def _last_memory_plan(self):
        return getattr(self._call_state, "memory_plan", None)

    @_last_memory_plan.setter
    def _last_memory_plan(self, value):
        self._call_state.memory_plan = value

    def __init__(self, memory_manager, memory_vector=None, skills_manager=None):
        self.memory_manager = memory_manager
        self.memory_vector = memory_vector
        self.skills_manager = skills_manager
        try:
            from src.memory import context as memory_context
            memory_context.configure(memory_manager, memory_vector)
        except Exception:
            logger.debug("memory_context configure skipped", exc_info=True)

    def build_context_preface(
        self,
        message: str,
        session: Any,
        use_web: bool = False,
        use_memory: bool = True,
        time_filter: Optional[str] = None,
        preset_system_prompt: Optional[str] = None,
        owner: Optional[str] = None,
        agent_mode: bool = False,
        incognito: bool = False,
        memory_skip_reason: Optional[str] = None,
        selected_tools: Optional[List[str]] = None,
        recall_query: Optional[str] = None,
        recall_previous: str = "",
    ) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
        """Context preface; returns (preface messages, web_sources).

        KV cache: nothing per-turn in system messages.  per-turn messages get ``_placement: "late"`` (at the
        turn's position after the history, kept there by the NInfer replay); the always-on rules are early
        (agent turns: ``turn_recall.place_always_on`` freezes them per chat); ``recall_query`` (latest
        message) and ``recall_previous`` (earlier turns of this chat, weighted lower) pick memories.
        """
        preface = []

        if preset_system_prompt:
            preface.append({
                "role": "system",
                "content": preset_system_prompt
            })
        preface.append({
            "role": "system",
            "content": UNTRUSTED_CONTEXT_POLICY,
        })

        self._last_used_memories = []
        self._last_memory_plan = None
        self._last_always = None
        if use_memory:
            from src.memory import context as memory_context
            mem_entries = self.memory_manager.load(owner=owner)
            query = recall_query or message
            skip_reason = memory_skip_reason or memory_context.injection_skip_reason(
                "\n".join(p for p in (query, recall_previous) if p), selected_tools=selected_tools,
                vector_healthy=memory_context.vector_index_available(self.memory_vector),
            )
            plan = memory_context.plan_injection(
                query,
                mem_entries,
                memory_vector=self.memory_vector,
                session_id=getattr(session, "id", None) or None,
                turn=memory_context.session_turn(session),
                skip_reason=skip_reason,
                previous=recall_previous or "",
                project=memory_context.session_project(getattr(session, "id", None), owner),
            )
            self._last_memory_plan = plan

            _used_ids: list = []
            from src.chat import turn_recall
            from src.vault import library as knowledge_library
            try:
                _always = knowledge_library.always_on(owner, getattr(session, "id", None) or None)
                self._last_always = _always
                for _row in turn_recall.fit_profile(
                        _always["items"], lambda its: knowledge_library.message(its, _always["project"]),
                        limit=turn_recall.session_limit(session),
                        owner=owner, session_id=getattr(session, "id", None) or None):
                    _row.pop("_placement", None)
                    preface.append(_row)
            except Exception:
                logger.warning("always-on rules skipped", exc_info=True)

            recalled = [item["memory"] for item in plan["retrieved"]]
            late_msg = memory_context.retrieved_message(recalled)
            if late_msg:
                preface.append(late_msg)
                for m in recalled:
                    self._last_used_memories.append({
                        "text": m["text"],
                        "kind": m.get("kind", "fact"),
                        "type": "recalled",
                    })
                    if m.get("id"):
                        _used_ids.append(m["id"])

            if _used_ids and hasattr(self.memory_manager, "increment_uses"):
                try:
                    self.memory_manager.increment_uses(_used_ids)
                except Exception as _e:
                    logger.warning("Failed to increment memory uses: %s", _e)


        web_sources = []
        if use_web:
            try:
                from src.constants import UI_HELPER_TIMEOUT_SECONDS
                from src.models.llm_core import helper_call_kwargs, llm_call
                from src.models.text_helpers import strip_helper_reply

                t_url, t_model, t_headers = session.endpoint_url, session.model, session.headers

                fallback_query = next((line.strip() for line in message.split("\n") if line.strip()), "")
                search_query = fallback_query

                try:
                    generated_query = strip_helper_reply(llm_call(
                        t_url,
                        t_model,
                        _search_query_messages(message, None if incognito else getattr(session, "history", None)),
                        headers=t_headers,
                        temperature=0.1,
                        timeout=UI_HELPER_TIMEOUT_SECONDS,
                        **helper_call_kwargs(50),
                    ))

                    if generated_query:
                        search_query = generated_query
                    else:
                        logger.warning("LLM generated an empty search query, using fallback.")
                except Exception as e:
                    logger.warning(f"Failed to generate search query via LLM, using fallback: {e}")

                search_query = " ".join(search_query.split())
                if len(search_query) > 150:
                    search_query = search_query[:150].strip()

                search_query = _clean_search_query(search_query, max_len=150)

                if search_query:
                    web_context, web_sources = comprehensive_web_search(
                        search_query, time_filter=time_filter, return_sources=True
                    )
                    preface.append(_late(untrusted_context_message("web search results", web_context)))
            except Exception as e:
                logger.error(f"Web search failed: {e}")
                # Late, so a failed search never changes the cached system prefix
                preface.append(_late({"role": "system",
                                      "content": "Web search encountered an error and could not retrieve results."}))

        urls = extract_urls(message)
        non_yt_urls = [u for u in urls if not is_youtube_url(u)]
        skip_url_fetch = len(message) > 2000 or len(non_yt_urls) > 3
        if not skip_url_fetch:
            for url in non_yt_urls:
                try:
                    result = fetch_webpage_content(url)
                except Exception:
                    logger.warning("Automatic URL fetch failed while building context")
                    result = {"success": False, "error": ""}
                if result.get('success'):
                    content = result.get('content', '')[:10000]
                    preface.append(_late(untrusted_context_message(
                        f"web page: {url}",
                        f"Content from {url}:\n\n{content}",
                        provenance_origin="external",
                    )))
                    if not any(source.get("url") == url for source in web_sources):
                        web_sources.append({
                            "url": url,
                            "title": str(result.get("title") or url),
                            "acquisition": "automatic_url_fetch",
                        })
                else:
                    # Failure: fixed status only, never response-controlled text.
                    error = str(result.get("error") or "")
                    status = "the page was unavailable"
                    status_match = re.match(r"^HTTP\s+(\d{3})\b", error)
                    if status_match:
                        status = f"the server returned HTTP {status_match.group(1)}"
                    elif error.startswith("TooLarge:"):
                        status = "the response exceeded the fetch size limit"
                    elif error.startswith("Rate limit"):
                        status = "the request was rate limited"
                    preface.append(_late(untrusted_context_message(
                        "web page fetch failure",
                        f"A linked page was not read: {status}.",
                    )))

        return preface, web_sources
