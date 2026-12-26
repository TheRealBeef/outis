"""Deep research engine: think, search, extract, synthesize loop."""
import asyncio
import json
import logging
import re
import time
import urllib.parse
from typing import Callable, Dict, List, Optional, Set, Tuple

from src.research.utils import strip_thinking, is_low_quality
from src.research.navigator import (
    ResearchAction, ResearchNavigator, ResearchPage, assess_source, parse_research_actions,
)

from src.research.legacy.goal_based_extractor import EXTRACTOR_SYSTEM
from src.trust.prompt_security import HEADER_RESEARCH, untrusted_context_message
from src.constants import (  # noqa: E402
    FALLBACK_REPORT_MAX_CHARS, FALLBACK_REPORT_SUMMARY_CHARS, PAGE_CHALLENGE_MAX_CHARS as _PAGE_CHALLENGE_MAX_CHARS,
    PAGE_FALLBACK_EVIDENCE_CHARS, PAGE_FALLBACK_MIN_CHARS, PAGE_FALLBACK_SUMMARY_CHARS, QUERY_RETRY_MAX_TOKENS,
    RAW_EXTRACTION_EVIDENCE_CHARS, RAW_EXTRACTION_QUALITY_PREFIX_CHARS, RAW_EXTRACTION_SUMMARY_CHARS,
    SYNTHESIS_EVIDENCE_CHARS, SYNTHESIS_MIN_FINDING_CHARS, SYNTHESIS_TOTAL_EVIDENCE_CHARS,
    RESEARCH_CLAIMS_PER_SOURCE, RESEARCH_LIBRARY_SEARCH_RESULTS, RESEARCH_SOURCE_CHUNK_CHARS,
)
from src.settings.read import setting_bool

logger = logging.getLogger(__name__)


def _user_today_iso() -> str:
    from core.timefmt import user_today
    return user_today().isoformat()


def current_date_context() -> str:
    """Current-date preamble; planners skip training-cutoff year."""
    from core.timefmt import label_date, user_now
    now = user_now()
    return (
        f"Today's date is {label_date(now)} ({now.strftime('%Y-%m-%d')}). "
        f"When a search query needs a year or refers to 'latest'/'current'/"
        f"'this year', use {now.strftime('%Y')} or relative wording — never a "
        f"year inferred from training data.\n\n"
    )

RESEARCH_PLAN_PROMPT = """\
You are a research strategist. Plan the research for this question before any search.

**Question:** {question}

Work out the sub-topics a comprehensive answer needs, the data points, facts or perspectives to look for, \
and what a complete, high-quality answer includes.

Return a JSON object:
- "sub_questions": 3-6 specific sub-questions to investigate
- "key_topics": key topics/angles to cover
- "success_criteria": one sentence on what a complete answer looks like

Example:
{{
  "sub_questions": ["What is the cost of living in X?", "How is the healthcare system?"],
  "key_topics": ["economy", "healthcare", "safety", "culture"],
  "success_criteria": "A balanced comparison covering cost, quality of life, and practical considerations."
}}
"""

QUERY_GEN_PROMPT = """\
You plan web searches for a research question.

**Original question:** {question}

**Research plan:**
{research_plan}

**What we know so far:**
{report}

**Round:** {round_num}

Write {num_queries} focused search queries that help answer the question.
{round_instruction}

Return ONLY a JSON array of query strings.
Example: ["query one", "query two", "query three"]
"""

SMALL_MODEL_QUERY_GEN_PROMPT = """\
You choose web searches for a research task.

Today: {today}
Question: {question}
Round: {round_num}

Return ONLY a JSON array containing {num_queries} short search-query strings.
Use the question's exact topic. Do not explain your answer.
Example: ["topic latest news", "topic official sources"]
"""

STRICT_QUERY_RETRY_PROMPT = """\
Return exactly {num_queries} useful web-search queries for the research question below.
Output ONLY one valid JSON array of strings. No prose, Markdown, or code fence.

Question:
{question}

JSON array:"""

RESEARCH_ACTION_PROMPT = """\
You control a bounded research navigator. Choose the next actions that best answer the user's question.

**Original question:** {question}

**Research plan:**
{research_plan}

**What we know so far:**
{report}

**Evidence/source state:**
{source_state}

**Structured source coverage JSON:**
{source_coverage_json}

**Recent navigation observations:**
{navigation_trace}

**Already visited URLs:**
{visited_urls}

**Round:** {round_num}

Actions:
- web_search: broad/current discovery. Args: {{"query": "focused search query"}}
- web_fetch: read a known URL/domain as text. Args: {{"url": "https://..."}}

Rules:
- If the user's latest wording is a meta request like "search this" or "can you search", infer the real topic from the original question, plan and report; never use the meta request itself as the search query.
- web_search for open questions and discovery; web_fetch for official/source URLs you already know.
- Primary/official evidence missing: search for or fetch source-owned pages.
- Thin source diversity: search a different angle, not the same source cluster.
- Never repeat a failed/no-result action without a meaningfully changed query or URL, nor a visited URL.
- web_fetch failed or unreadable on an important URL: search another source on the same topic.
- At most {max_actions} actions.
- Return ONLY JSON: {{"actions": [{{"tool": "web_search", "query": "..."}}, {{"tool": "web_fetch", "url": "https://..."}}]}}
"""

LIBRARY_ACTION_HINT = """
Also available:
- library_search: search the user's own Library documents, when their notes or documents may already cover part of the question. Args: {"query": "keywords"}
"""

SYNTHESIZE_PROMPT = """\
You update an evolving research report.

**Original question:** {question}

**Current report:**
{report}

**New findings from this round:**
{new_findings}

**Evidence/source state:**
{source_state}

**Structured source coverage JSON:**
{source_coverage_json}

**Recent navigation observations:**
{navigation_trace}

Integrate the new findings into a well-organized updated report that answers the original question as \
completely as all evidence so far allows. Remove redundancy, resolve contradictions, keep logical flow \
and source URLs as inline citations. Prefer claims backed by primary/official sources; name weak or \
missing evidence plainly; avoid overconfident conclusions when the trace shows failed searches or \
fetches, or thin source diversity.

Write only the updated report, no preamble or meta-commentary.
"""

SYNTHESIZE_CLOSING_LINE = "Now write only the updated report."

STOP_PROMPT = """\
You decide whether a research report is comprehensive enough.

**Original question:** {question}

**Current report:**
{report}

**Evidence/source state:**
{source_state}

**Structured source coverage JSON:**
{source_coverage_json}

**Rounds completed:** {round_num} of {max_rounds}

Is there enough to answer the question comprehensively? Check: key aspects addressed; obvious gaps or \
unanswered sub-questions; enough evidence from multiple sources; primary/official sources where they \
should exist. Well below the target rounds: prefer continuing unless the report is already exhaustive.

Reply with ONLY "YES" or "NO" and a one-sentence reason.
Example: "YES — The report covers all major aspects with evidence from multiple sources."
Example: "NO — We still lack information about the economic impact."
"""

FINAL_REPORT_PROMPT = """\
Write a **long, detailed, comprehensive** research report answering this question:

**Question:** {question}

**All collected evidence and analysis:**
{report}

**Evidence/source state:**
{source_state}

**Structured source coverage JSON:**
{source_coverage_json}

**Recent navigation observations:**
{navigation_trace}

Requirements:
- At MINIMUM 1500 words: a thorough, magazine-quality article, engaging and informative, not dry
- Brief executive summary at the top; clear ## headings and ### subheadings
- Several detailed paragraphs per section, not just bullet points
- Analyze, don't list: explain WHY things matter, compare, give context
- Specific data points, numbers and statistics from the evidence, with source URLs as inline citations [like this](url)
- Prefer primary/official evidence over commercial, community or roundup sources; say where sources agree and disagree
- Weak, missing or only secondary evidence: say so directly, never fill gaps with guesses
- End with a clear conclusion that directly answers the question
"""


_META_SEARCH_QUERIES = {
    "search",
    "search this",
    "can you search",
    "can you search this",
    "please search",
    "look it up",
    "look this up",
    "web search",
    "use web",
    "search online",
}


_PRODUCT_NOUNS = (
    "camera", "computer", "gpu", "hardware", "headphone", "laptop",
    "monitor", "phone", "router", "speaker", "tablet", "tv",
)


def _infer_research_category(question: str) -> Optional[str]:
    """Resolve strong format intent locally before classifier LLM."""
    text = re.sub(r"\s+", " ", str(question or "").strip().lower())
    if not text:
        return None
    if re.search(
        r"\b(fact[ -]?check|debunk|is (?:it|this|that) true|verify (?:the )?claim|"
        r"does .{1,80} really|evidence (?:for|against) (?:the )?claim)\b",
        text,
    ):
        return "factcheck"
    if re.search(
        r"\b(compare|comparison|versus|differences? between|which is better|"
        r"(?:pros and cons|advantages and disadvantages) of .{1,80} (?:and|versus|vs)|"
        r"alternatives? to)\b",
        text,
    ) or " vs " in text:
        return "comparison"
    if re.search(
        r"\b(where (?:can|should) i buy|what should i buy|buying guide|shopping guide|"
        r"product recommendations?|recommend (?:a|an|the) .{1,50} (?:to buy|under|for my))\b",
        text,
    ):
        return "product"
    if re.search(r"\b(best|top)\b", text) and any(noun in text for noun in _PRODUCT_NOUNS):
        return "product"
    if re.search(
        r"\b(how to|how (?:can|do|should) (?:i|we|you)|step[ -]?by[ -]?step|tutorial|"
        r"setup guide|install guide|configuration guide|configure guide|walk me through|"
        r"instructions? (?:for|to))\b",
        text,
    ):
        return "howto"
    return None


def _is_meta_search_query(query: str) -> bool:
    normalized = re.sub(r"\s+", " ", str(query or "").strip().lower().strip("!.? "))
    return normalized in _META_SEARCH_QUERIES


CATEGORY_PROMPTS = {
    "product": """IMPORTANT FORMAT OVERRIDE — this is a PRODUCT research report:
- Structure as a RANKED LIST of products/options (best first)
- For EACH product include: name as ### heading, approximate price, 2-3 sentence summary, **Pros:** bullet list, **Cons:** bullet list, **Where to buy:** URLs as links
- Start with a quick-compare markdown table of top picks (columns: Name, Price, Best For, Rating)
- End with a ## Verdict section picking Best Overall and Best Value
- Still include source citations inline""",

    "comparison": """IMPORTANT FORMAT OVERRIDE — this is a COMPARISON report:
- Create a ## Comparison Table as a markdown table comparing ALL options across key criteria (rows = criteria, columns = options)
- Use checkmarks, ratings, or short values in cells
- Write a ## section per option with its strengths, weaknesses, and ideal use case
- End with ## Best For verdicts (e.g., "**Best for small teams:** Option A because...")
- Include a ## Shared Considerations section for things that apply to all options""",

    "howto": """IMPORTANT FORMAT OVERRIDE — this is a HOW-TO guide:
- Start with ## Quick Guide — a super concise numbered list (one line per step, no details, just the action). Example: 1. Install X  2. Run Y  3. Configure Z
- Then ## Prerequisites listing what's needed before starting
- Then the detailed steps: ## Step 1: ..., ## Step 2: ...
- Each step should have a clear heading and detailed instructions
- Use blockquotes (> ) for tips and warnings: > **Tip:** ... or > **Warning:** ...
- End with ## Common Mistakes section
- Add estimated time and difficulty level near the top""",

    "factcheck": """IMPORTANT FORMAT OVERRIDE — this is a FACT-CHECK report:
- Start with ## The Claim restating what's being checked
- Create ## Evidence For and ## Evidence Against sections
- Each piece of evidence should be a ### with source name, what it found, and how strong the evidence is
- Include a ## Verdict section with one of: **Supported**, **Mixed Evidence**, or **Unsupported**
- End with ## Nuance & Caveats for important context and limitations
- Be balanced and cite sources for every claim""",

}

EXTRACTION_MODE_PAGE_FALLBACK = "rendered_page_fallback"
_PAGE_CHALLENGE_TITLES = frozenset({
    "client challenge", "just a moment", "security verification",
    "verify you are human", "attention required", "access denied",
    "are you a robot", "before you continue", "privacy consent",
})
_PAGE_CHALLENGE_RE = re.compile(
    r"checking (?:if the site connection is secure|your browser)"
    r"|verify (?:that )?you are (?:a )?human|are you a robot"
    r"|enable javascript(?: and cookies)? to continue|performing security"
    r"|required part of this site|attention required|access denied"
    r"|ray id|captcha|before you continue"
    r"|(?:accept|reject) all(?: cookies)?|cookie (?:consent|settings|preferences)"
    r"|we (?:use|value) (?:cookies|your privacy)|manage (?:your )?consent",
    re.IGNORECASE,
)


def page_excerpt_is_junk(title: str, text: str) -> bool:
    """True for excerpt that is no evidence (challenge, consent)."""
    body = " ".join(str(text or "").split())
    if len(body) < PAGE_FALLBACK_MIN_CHARS:
        return True
    page_title = " ".join(str(title or "").split()).casefold().rstrip(".!")
    if page_title in _PAGE_CHALLENGE_TITLES and len(body) < _PAGE_CHALLENGE_MAX_CHARS * 2:
        return True
    return len(body) < _PAGE_CHALLENGE_MAX_CHARS and bool(_PAGE_CHALLENGE_RE.search(body))


def _trim_at_paragraph(text: str, limit: int, min_ratio: float = 0.8) -> str:
    """Cut ``text`` to ``limit`` chars, at nearby paragraph break."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    last_para = cut.rfind("\n\n")
    if last_para > limit * min_ratio:
        return cut[:last_para]
    return cut


def split_chunks(text: str, size: int, max_chunks: int) -> List[str]:
    """``text`` in up to ``max_chunks`` chunks of ``size`` chars."""
    text = str(text or "")
    size = max(1, int(size))
    chunks: List[str] = []
    while text and len(chunks) < max(1, int(max_chunks)):
        part = _trim_at_paragraph(text, size)
        if not part.strip():
            part = text[:size]
        if part.strip():
            chunks.append(part)
        text = text[len(part):].lstrip("\n")
    return chunks or [""]

class DeepResearcher:
    """Iterative research engine."""

    def __init__(
        self,
        llm_endpoint: str,
        llm_model: str,
        llm_headers: Optional[Dict] = None,
        max_rounds: int = 8,
        max_time: int = 300,
        max_urls_per_round: int = 3,
        max_content_chars: int = RESEARCH_SOURCE_CHUNK_CHARS,
        max_report_tokens: int = 8192,
        extraction_timeout: int = 90,
        planning_timeout: int = 90,
        query_timeout: int = 120,
        extraction_concurrency: int = 3,
        min_rounds: int = 2,
        max_empty_rounds: int = 2,
        synthesis_window: int = 10,
        progress_callback: Optional[Callable] = None,
        search_provider: Optional[str] = None,
        category: Optional[str] = None,
        session_id: str = "",
        owner: Optional[str] = None,
        source_policy=None,
        use_library: bool = False,
        include_research_docs: bool = False,
        skip_final_report: bool = False,
        time_sensitive: bool = False,
        max_source_chunks: Optional[int] = None,
    ):
        self.llm_endpoint = llm_endpoint
        self.llm_model = llm_model
        self.simple_research_mode = self._looks_like_small_local_model(llm_model)
        self.llm_headers = llm_headers
        self.search_provider_override = search_provider
        self.category = category
        self.session_id = session_id
        self.max_rounds = max_rounds
        self.max_time = max_time
        self.max_urls_per_round = max_urls_per_round
        self.max_content_chars = max_content_chars
        if max_source_chunks is None:
            from src.research.spec import source_chunks_ceiling
            max_source_chunks = source_chunks_ceiling()
        self.max_source_chunks = max(1, int(max_source_chunks))
        self.max_report_tokens = max_report_tokens
        self.extraction_timeout = min(3600, max(15, int(extraction_timeout or 90)))
        self.planning_timeout = min(3600, max(15, int(planning_timeout or 90)))
        self.query_timeout = min(3600, max(15, int(query_timeout or 120)))
        self.extraction_concurrency = min(12, max(1, int(extraction_concurrency or 3)))
        self.min_rounds = min_rounds
        self.max_empty_rounds = max_empty_rounds
        self.synthesis_window = synthesis_window
        self._progress = progress_callback
        self._cancelled = False
        self._start_time: float = 0
        self.queries_used: Set[str] = set()
        self.urls_fetched: Set[str] = set()
        self.analyzed_urls: List[Dict[str, str]] = []
        self.round_count: int = 0
        self.providers_used: List[str] = []
        self.findings: List[Dict] = []
        self.evolving_report: str = ""
        self.research_plan: str = ""
        self.action_trace: List[Dict[str, object]] = []
        self.navigation_trace: List[Dict[str, object]] = []
        self.navigator = ResearchNavigator(
            progress_callback=progress_callback,
            search_provider=search_provider,
            session_id=session_id,
        )
        self.owner = owner
        self.source_policy = source_policy
        self.use_library = bool(use_library) and owner is not None
        self.include_research_docs = bool(include_research_docs)
        self.skip_final_report = bool(skip_final_report)
        self.time_sensitive = bool(time_sensitive)
        self.library_docs_seen: Set[str] = set()

    def cancel(self):
        self._cancelled = True

    @staticmethod
    def _looks_like_small_local_model(model: str) -> bool:
        """Model names that need lower-complexity loop."""
        name = str(model or "").lower()
        for match in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)\s*b(?!\w)", name):
            try:
                if 0 < float(match.group(1)) <= 10:
                    return True
            except ValueError:
                continue
        return bool(
            any(marker in name for marker in ("odysseus", "heretic", "trial55"))
        )

    @staticmethod
    def _looks_like_simple_fact_question(question: str) -> bool:
        """Questions not needing iterative report writing."""
        text = re.sub(r"\s+", " ", str(question or "").strip().lower())
        return bool(re.match(
            r"^(?:where is|what is|who is|when was|when is|how many|how far is)\b",
            text,
        ))

    async def research(
        self,
        question: str,
        prior_report: str = "",
        prior_findings: Optional[List[Dict]] = None,
        prior_urls: Optional[Set[str]] = None,
    ) -> str:
        """Run iterative research; return final report."""
        self._start_time = time.time()
        self.fast_fact_mode = (
            self.simple_research_mode and self._looks_like_simple_fact_question(question)
        )
        if self.fast_fact_mode:
            self.max_rounds = min(self.max_rounds, 1)
            self.min_rounds = 1
            self.extraction_concurrency = min(self.extraction_concurrency, 2)
            logger.info("Using fast factual research path for small model %s", self.llm_model)
        findings: List[Dict] = list(prior_findings) if prior_findings else []
        report = prior_report or ""

        if not prior_report:
            self._emit(phase="planning")
            if self.simple_research_mode:
                self.research_plan = (
                    "Use direct web searches for the user's question and gather "
                    "current, source-backed evidence."
                )
                logger.info("Using simplified research loop for model %s", self.llm_model)
            else:
                self.research_plan = await self._create_plan(question)
            logger.info(f"Research plan: {self.research_plan[:200]}")
        else:
            self._emit(phase="planning")
            if self.simple_research_mode:
                self.research_plan = (
                    "Use direct web searches for the user's question and gather "
                    "current, source-backed evidence."
                )
            else:
                self.research_plan = await self._create_plan(question)
            logger.info(f"Continuation plan: {self.research_plan[:200]}")
        if not self.category and not prior_report and not self.simple_research_mode:
            self.category = await self._classify_category(question, self.research_plan)
            if self.category:
                logger.info(f"Auto-detected category: {self.category}")

        if prior_urls:
            self.urls_fetched.update(prior_urls)
        self.findings = findings
        consecutive_empty_rounds = 0

        for round_num in range(1, self.max_rounds + 1):
            self.round_count = round_num
            if self._cancelled:
                logger.info(f"Research cancelled after {round_num - 1} rounds")
                break
            if self._time_exceeded():
                logger.info(f"Time limit reached after {round_num - 1} rounds")
                break

            logger.info(f"=== Research Round {round_num} ===")
            self._emit(phase="searching", round=round_num, total_sources=len(self.urls_fetched))

            actions = await self._plan_research_actions(question, report, round_num)
            if round_num == 1:
                actions = self._merge_seed_actions(
                    self._explicit_url_actions(question),
                    actions,
                    max_actions=4,
                )
            queries = [a.args.get("query", "") for a in actions if a.tool == "web_search" and a.args.get("query")]
            if not actions:
                queries = await self._generate_queries(question, report, round_num)
                actions = [ResearchAction("web_search", {"query": q}) for q in queries]
                self._record_action_plan(round_num, actions, source="query_fallback")
            if not actions:
                logger.warning(f"Round {round_num}: no queries generated, stopping")
                break

            self._emit(phase="searching", round=round_num, queries=len(queries),
                       query_preview=queries[0] if queries else "",
                       total_sources=len(self.urls_fetched))

            round_findings = await self._execute_research_actions(actions, question)
            for found in round_findings or []:
                if isinstance(found, dict):
                    found.setdefault("round", round_num)
            if round_findings:
                findings.extend(round_findings)
                self.findings = findings
                consecutive_empty_rounds = 0
                logger.info(f"Round {round_num}: extracted {len(round_findings)} findings")
                self._emit(phase="reading", round=round_num,
                           new_sources=len(round_findings),
                           total_sources=len(self.urls_fetched),
                           total_findings=len(findings),
                           source_state=self._source_state_summary())
            else:
                consecutive_empty_rounds += 1
                logger.info(f"Round {round_num}: no new findings ({consecutive_empty_rounds} consecutive empty)")
                if consecutive_empty_rounds >= self.max_empty_rounds:
                    logger.warning(f"Search appears to be down — {self.max_empty_rounds} consecutive rounds with no results")
                    err_detail = getattr(self, '_last_search_error', 'unknown error')
                    self._emit(phase="error", message=f"Search engine unavailable: {err_detail}")
                    if not findings:
                        return (
                            f"**Search unavailable** — Web search failed after "
                            f"{round_num} rounds. Error: {err_detail}\n\n"
                            "Please check your search provider settings and ensure the service is running."
                        )
                    break

            if findings:
                if self.fast_fact_mode:
                    report = self._compact_fact_report(question, findings)
                    self.evolving_report = report
                    break
                self._emit(phase="analyzing", round=round_num,
                           total_sources=len(self.urls_fetched),
                           total_findings=len(findings),
                           source_state=self._source_state_summary())
                report = await self._synthesize(question, findings, report)
                self.evolving_report = report

            if round_num >= self.min_rounds:
                depth_reason = self._needs_more_evidence_before_stop(round_num)
                if depth_reason:
                    logger.info("Continuing research before stop decision: %s", depth_reason)
                    self._emit(phase="analyzing", round=round_num,
                               message=f"Continuing: {depth_reason}",
                               total_sources=len(self.urls_fetched),
                               total_findings=len(findings),
                               source_state=self._source_state_summary())
                    continue
                should_stop = await self._should_stop(question, report, round_num)
                if should_stop:
                    logger.info(f"LLM decided to stop after round {round_num}")
                    break

        self._emit(phase="writing", total_sources=len(self.urls_fetched),
                   total_findings=len(findings))
        if not report:
            if findings:
                logger.warning(
                    "Synthesis produced no report; returning %d gathered "
                    "finding(s) as a fallback", len(findings)
                )
                return self._fallback_report(question, findings)
            return "No information could be gathered for this question."

        self.evolving_report = report
        if getattr(self, "skip_final_report", False):
            return report
        if self.fast_fact_mode:
            logger.info("Research complete via fast factual report")
            return report
        final = await self._final_report(question, report)
        elapsed = time.time() - self._start_time
        logger.info(
            f"Research complete: {self.round_count} rounds, "
            f"{len(findings)} findings, {len(self.urls_fetched)} URLs, "
            f"{elapsed:.1f}s"
        )
        return final

    async def _llm(self, messages: List[Dict], temperature: float = 0.3,
                   max_tokens: int = 4096, timeout: int = 60,
                   reasoning_fallback: bool = False) -> str:
        """Async LLM call, content only; reasoning-only reply -> ""."""
        from src.models.llm_core import llm_call_async
        kwargs = {}
        if not reasoning_fallback:
            kwargs["reasoning_fallback"] = False
        if getattr(self, "_llm_thinking_off", False):
            kwargs["thinking_mode"] = "off"
        response = await llm_call_async(
            url=self.llm_endpoint,
            model=self.llm_model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            headers=self.llm_headers,
            timeout=timeout,
            **kwargs,
        )
        return strip_thinking(response)

    async def _create_plan(self, question: str) -> str:
        prompt = current_date_context() + RESEARCH_PLAN_PROMPT.format(question=question)
        try:
            response = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=1024,
                timeout=getattr(self, "planning_timeout", 90),
            )
            parsed = self._parse_json_object(response)
            if parsed:
                parts = []
                if parsed.get("sub_questions"):
                    parts.append("Sub-questions: " + "; ".join(parsed["sub_questions"]))
                if parsed.get("key_topics"):
                    parts.append("Key topics: " + ", ".join(parsed["key_topics"]))
                if parsed.get("success_criteria"):
                    parts.append("Success: " + parsed["success_criteria"])
                return "\n".join(parts) if parts else response
            return response
        except Exception as e:
            logger.warning(f"Research planning failed: {e}")
            self._emit(phase="warning", message="Planning step failed, proceeding with direct search")
            return ""

    async def _classify_category(self, question: str, research_plan: str = "") -> Optional[str]:
        """Report structure from explicit intent and plan context."""
        inferred = _infer_research_category(question)
        if inferred:
            return inferred
        plan_context = str(research_plan or "").strip()[:1600]
        prompt = (
            "Choose the report STRUCTURE that best answers this research request.\n"
            "Return exactly one label: product, comparison, howto, factcheck, or general.\n\n"
            "product: the reader is choosing what or where to purchase; prices, ranked picks, "
            "pros/cons, and sellers are useful.\n"
            "comparison: two or more options need direct side-by-side criteria and best-for verdicts.\n"
            "howto: the reader wants actionable ordered steps to complete a task.\n"
            "factcheck: the reader asks whether a specific factual claim is true and needs evidence "
            "for, against, and a verdict.\n"
            "general: explanations, current news, history, broad surveys, analyses, or any request "
            "that does not clearly need one specialized structure.\n\n"
            "Do not select product merely because software or a product is mentioned. Do not select "
            "howto for 'how does X work' explanations. Do not select comparison for a report that "
            "only mentions several related things without asking to evaluate them.\n\n"
            f"Question: {question}\n"
            f"Research plan: {plan_context or '(not available)'}\n\n"
            "Label:"
        )
        try:
            result = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0, max_tokens=20, timeout=15,
            )
            cat = (result or "").strip().lower()
            parts = cat.split()
            first = parts[0].strip(".,\"'*:") if parts else ""
            if first in CATEGORY_PROMPTS:
                return first
            for c in CATEGORY_PROMPTS:
                if c in cat:
                    return c
            return None
        except Exception as e:
            logger.warning(f"Category classification failed: {e}")
            return None

    async def _generate_queries(self, question: str, report: str,
                                round_num: int) -> List[str]:
        if round_num == 1:
            num_queries = 4
            round_instruction = (
                "This is the first round — generate broad, diverse queries "
                "that explore the key facets of the question."
            )
        else:
            num_queries = 3
            round_instruction = (
                "We already have partial findings.  Generate targeted follow-up "
                "queries to fill gaps, verify claims, or explore specific aspects "
                "that the report doesn't yet cover well."
            )

        if getattr(self, "simple_research_mode", False):
            prompt = SMALL_MODEL_QUERY_GEN_PROMPT.format(
                today=_user_today_iso(),
                question=question,
                round_num=round_num,
                num_queries=num_queries,
            )
        else:
            prompt = current_date_context() + QUERY_GEN_PROMPT.format(
                question=question,
                research_plan=self.research_plan or "(No plan — search broadly.)",
                report=report or "(No findings yet.)",
                round_num=round_num,
                num_queries=num_queries,
                round_instruction=round_instruction,
            )

        def _usable(queries: List[str]) -> List[str]:
            return [
                q for q in queries
                if q not in self.queries_used and not _is_meta_search_query(q)
            ]

        new_queries: List[str] = []
        try:
            response = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.5,
                max_tokens=512 if getattr(self, "simple_research_mode", False) else 4096,
                timeout=getattr(self, "query_timeout", 120),
            )
            new_queries = _usable(self._parse_json_array(response))
        except Exception as e:
            logger.error(f"Query generation failed: {e}")
            self._emit(phase="warning", message=f"Query generation failed: {e}")
        if not new_queries:
            logger.warning(
                "Round %s query response was empty or malformed; retrying with "
                "a minimal strict-JSON prompt", round_num,
            )
            self._emit(phase="warning", message="Search planning returned malformed output; retrying once")
            retry_prompt = (
                current_date_context()
                + STRICT_QUERY_RETRY_PROMPT.format(num_queries=num_queries, question=question)
            )
            self._llm_thinking_off = True
            try:
                response = await self._llm(
                    [{"role": "user", "content": retry_prompt}],
                    temperature=0,
                    max_tokens=QUERY_RETRY_MAX_TOKENS,
                    timeout=getattr(self, "query_timeout", 120),
                )
                new_queries = _usable(self._parse_json_array(response))[:num_queries]
            except Exception as e:
                logger.error(f"Query generation retry failed: {e}")
            finally:
                self._llm_thinking_off = False
        if not new_queries:
            fallback = self._deterministic_search_topic(question)
            fallback_queries = [
                fallback,
                f"{fallback} fact check",
                f"{fallback} reliable sources",
            ]
            new_queries = [
                query for query in fallback_queries
                if query and not _is_meta_search_query(query)
                and query not in self.queries_used
            ][:num_queries]
            if new_queries:
                logger.warning(
                    "Round %s query planner returned no usable queries; "
                    "using deterministic fallback searches: %s",
                    round_num, new_queries,
                )
                self._emit(
                    phase="warning",
                    message="Search planning returned no usable queries; trying fallback searches.",
                )
        self.queries_used.update(new_queries)
        logger.info(f"Round {round_num} queries: {new_queries}")
        return new_queries

    async def _plan_research_actions(self, question: str, report: str,
                                     round_num: int) -> List[ResearchAction]:
        """Model chooses bounded search / fetch actions."""
        if getattr(self, "simple_research_mode", False):
            return []
        try:

            enabled = setting_bool("research_action_planning")
        except Exception:
            enabled = True
        if not enabled:
            return []

        max_actions = 4 if round_num == 1 else 3
        visited = "\n".join(f"- {u}" for u in list(self.urls_fetched)[-20:]) or "(none)"
        prompt = current_date_context() + RESEARCH_ACTION_PROMPT.format(
            question=question,
            research_plan=self.research_plan or "(No plan yet.)",
            report=report or "(No findings yet.)",
            source_state=self._source_state_summary(),
            source_coverage_json=self._source_coverage_json(),
            navigation_trace=self._navigation_trace_summary(),
            visited_urls=visited,
            round_num=round_num,
            max_actions=max_actions,
        )
        if getattr(self, "use_library", False):
            prompt += LIBRARY_ACTION_HINT
        try:
            response = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.25,
                max_tokens=1536,
                timeout=getattr(self, "query_timeout", 120),
            )
        except Exception as e:
            logger.warning("Research action planning failed: %s", e)
            self._emit(phase="warning", message=f"Research action planning failed: {e}")
            return []

        actions = parse_research_actions(response)
        rejected_actions: List[Dict[str, object]] = []
        actions = self._normalize_research_actions(
            actions,
            max_actions=max_actions,
            rejected=rejected_actions,
        )
        if actions:
            logger.info("Round %s research actions: %s", round_num, actions)
            self._record_action_plan(round_num, actions, source="planner")
        if rejected_actions:
            self._record_action_rejections(round_num, rejected_actions, source="planner")
        return actions

    def _normalize_research_actions(self, actions: List[ResearchAction], *,
                                    max_actions: int,
                                    rejected: Optional[List[Dict[str, object]]] = None) -> List[ResearchAction]:
        normalized: List[ResearchAction] = []
        seen = set()

        def _reject(tool: str, args: Dict, reason: str) -> None:
            if rejected is not None:
                rejected.append({
                    "tool": str(tool or ""),
                    "query": str(args.get("query") or "")[:240],
                    "url": str(args.get("url") or "")[:500],
                    "reason": reason,
                })

        for action in actions:
            tool = action.tool
            args = dict(action.args or {})
            queries_used = getattr(self, "queries_used", set())
            urls_fetched = getattr(self, "urls_fetched", set())
            if tool == "web_search":
                query = str(args.get("query") or args.get("q") or args.get("search_query") or "").strip()
                if not query:
                    _reject(tool, args, "empty query")
                    continue
                if query in queries_used:
                    _reject(tool, args, "duplicate query")
                    continue
                if _is_meta_search_query(query):
                    _reject(tool, args, "meta search request")
                    continue
                key = (tool, query.lower())
                args = {"query": query}
            elif tool == "library_search":
                if not getattr(self, "use_library", False):
                    _reject(tool, args, "library search unavailable")
                    continue
                query = str(args.get("query") or args.get("q") or "").strip()
                if not query:
                    _reject(tool, args, "empty query")
                    continue
                key = (tool, query.lower())
                args = {"query": query}
            elif tool == "web_fetch":
                url = str(args.get("url") or args.get("href") or args.get("link") or "").strip()
                if not url:
                    _reject(tool, args, "empty URL")
                    continue
                if url in urls_fetched:
                    _reject(tool, args, "already visited URL")
                    continue
                key = (tool, url)
                normalized_args = {"url": url}
                requested_by = str(args.get("requested_by") or "").strip()
                if requested_by:
                    normalized_args["requested_by"] = requested_by
                args = normalized_args
            else:
                _reject(tool, args, "unsupported tool")
                continue
            if key in seen:
                _reject(tool, args, "duplicate action")
                continue
            seen.add(key)
            normalized.append(ResearchAction(tool, args))
            if len(normalized) >= max_actions:
                break
        return normalized

    def _merge_seed_actions(self, seed_actions: List[ResearchAction],
                            planned_actions: List[ResearchAction], *,
                            max_actions: int) -> List[ResearchAction]:
        """User-provided URLs first, then model-planned actions."""
        if not seed_actions:
            return planned_actions
        return self._normalize_research_actions(
            [*seed_actions, *(planned_actions or [])],
            max_actions=max_actions,
        )

    def _explicit_url_actions(self, question: str, *, max_urls: int = 4) -> List[ResearchAction]:
        """URLs in question -> direct reads."""
        actions: List[ResearchAction] = []
        seen = set()
        for url in self._extract_explicit_urls(question):
            if url in seen:
                continue
            seen.add(url)
            actions.append(ResearchAction("web_fetch", {
                "url": url,
                "requested_by": "explicit_url",
            }))
            if len(actions) >= max_urls:
                break
        return actions

    @staticmethod
    def _extract_explicit_urls(text: str) -> List[str]:
        urls: List[str] = []
        for raw in re.findall(r'https?://[^\s<>"\']+', text or ""):
            url = raw.rstrip('.,);]}')
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme in {"http", "https"} and parsed.netloc:
                urls.append(urllib.parse.urlunparse(parsed))
        return urls

    @staticmethod
    def _result_host(url: str) -> str:
        parsed = urllib.parse.urlparse(str(url or ""))
        return (parsed.netloc or parsed.path.split("/", 1)[0]).lower().removeprefix("www.")

    @staticmethod
    def _topic_terms(question: str) -> Set[str]:
        """Topic anchors from question; gate search hits and pages."""
        stopwords = {
            "a", "about", "an", "and", "are", "be", "can", "does", "for",
            "from", "how", "in", "is", "it", "latest", "of", "on", "or",
            "prone", "should", "the", "this", "to", "was", "were", "what",
            "when", "where", "which", "why", "with", "would",
        }
        return {
            token for token in re.findall(r"[^\W_]+", str(question or "").casefold())
            if len(token) >= 2 and token not in stopwords
        }

    @classmethod
    def _topic_overlap(cls, question: str, text: str) -> int:
        """Count distinct question anchors in text."""
        terms = cls._topic_terms(question)
        haystack = str(text or "").lower()
        overlap = 0
        for term in terms:
            variants = [term]
            if term.endswith("s") and len(term) > 3:
                variants.append(term[:-1])
            if any(re.search(rf"(?<![a-z0-9]){re.escape(variant)}(?![a-z0-9])", haystack)
                   for variant in variants):
                overlap += 1
        return overlap

    @classmethod
    def _topic_relevant(cls, question: str, text: str) -> bool:
        """Require enough topical overlap before page reaches model."""
        if not str(question or "").isascii() or not str(text or "").isascii():
            return True
        terms = cls._topic_terms(question)
        if not terms:
            return True
        overlap = cls._topic_overlap(question, text)
        return overlap >= (1 if len(terms) <= 1 else 2)

    @staticmethod
    def _deterministic_search_topic(question: str) -> str:
        """Failed planner question -> clean search topic."""
        topic = re.sub(r"\s+", " ", str(question or "").strip())
        topic = re.sub(
            r"^(?:please\s+)?(?:what is|what are|where is|where are|who is|"
            r"when was|when is|how does|how do|can you explain)\s+",
            "",
            topic,
            flags=re.IGNORECASE,
        )
        topic = re.sub(r"[?!.,;:]+$", "", topic).strip()
        return topic or re.sub(r"[?!.,;:]+$", "", str(question or "").strip())

    def _prioritize_search_results(self, results: List[Dict], *, limit: int,
                                   question: str = "") -> List[Dict]:
        """Rank search hits by quality and diversity before extraction."""
        if limit <= 0:
            return []

        candidates = []
        stopwords = {
            "about", "after", "also", "best", "between", "could", "does",
            "from", "have", "into", "most", "only", "people", "should",
            "still", "that", "their", "there", "these", "this", "what",
            "when", "where", "which", "with", "would", "your", "common",
        }
        definition_question = bool(re.search(
            r"\b(?:define|definition|meaning|mean|what is)\b",
            str(question or "").lower(),
        ))
        question_terms = self._topic_terms(question)
        seen_urls = set()
        for idx, result in enumerate(results or []):
            if not isinstance(result, dict):
                continue
            url = str(result.get("url") or "").strip()
            if not url or url in seen_urls or url in self.urls_fetched:
                continue
            host = self._result_host(url)
            if not definition_question and any(token in host for token in (
                "dictionary", "wiktionary", "merriam-webster", "collinsdictionary",
            )):
                continue
            seen_urls.add(url)
            title = str(result.get("title") or "")
            summary = str(result.get("content") or result.get("snippet") or "")
            searchable_text = " ".join((title, summary, url)).lower()
            result_terms = set(re.findall(r"[a-z0-9]+", searchable_text))
            relevance = len(question_terms & result_terms)
            assessment = assess_source(url, title=title, summary=summary)
            candidates.append({
                "idx": idx,
                "host": host,
                "assessment": assessment,
                "relevance": relevance,
                "result": result,
            })

        relevant = [candidate for candidate in candidates if self._topic_relevant(
            question,
            " ".join((candidate["result"].get("title") or "", candidate["result"].get("content") or candidate["result"].get("snippet") or "", candidate["result"].get("url") or "")),
        )]
        if relevant:
            candidates = relevant
        policy = getattr(self, "source_policy", None)
        if policy is not None:
            from src.research.classify import class_weight, domain_class
            for candidate in candidates:
                prior, _reason = domain_class(candidate["result"].get("url") or "")
                candidate["policy_score"] = class_weight(prior, policy) if prior else candidate["assessment"].score
                candidate["excluded"] = bool(prior and prior in (policy.exclude or []))
            kept = [c for c in candidates if not c["excluded"]]
            candidates = kept or candidates
            candidates.sort(key=lambda c: (-c["relevance"], -c["policy_score"], c["host"], c["idx"]))
        else:
            candidates.sort(key=lambda c: (-c["relevance"], -c["assessment"].score, c["host"], c["idx"]))
        picked = []
        picked_ids = set()
        used_hosts = set()

        for candidate in candidates:
            if candidate["host"] in used_hosts:
                continue
            picked.append(candidate)
            picked_ids.add(candidate["idx"])
            used_hosts.add(candidate["host"])
            if len(picked) >= limit:
                break

        if len(picked) < limit:
            for candidate in candidates:
                if candidate["idx"] in picked_ids:
                    continue
                picked.append(candidate)
                if len(picked) >= limit:
                    break

        prioritized = []
        for candidate in picked:
            result = dict(candidate["result"])
            result["_source_kind_hint"] = candidate["assessment"].kind
            result["_source_score_hint"] = candidate["assessment"].score
            result["_source_reason_hint"] = candidate["assessment"].reason
            prioritized.append(result)
        return prioritized

    async def _execute_research_actions(self, actions: List[ResearchAction],
                                        question: str) -> List[Dict]:
        """Run bounded research actions; extract findings."""
        all_findings: List[Dict] = []
        queries = [str(a.args.get("query") or "").strip() for a in actions if a.tool == "web_search"]
        self.queries_used.update(q for q in queries if q)
        library_queries = [str(a.args.get("query") or "").strip() for a in actions
                           if a.tool == "library_search" and getattr(self, "use_library", False)]
        direct_reads = [
            a for a in actions
            if a.tool == "web_fetch" and str(a.args.get("url") or "").strip()
        ]

        search_tasks = [self._search(q) for q in queries]
        search_results = await asyncio.gather(*search_tasks, return_exceptions=True)

        urls_to_fetch = []
        for action in direct_reads:
            url = str(action.args.get("url") or "").strip()
            if not url or url in self.urls_fetched:
                continue
            assessment = assess_source(url, title=url)
            self.urls_fetched.add(url)
            urls_to_fetch.append({"url": url, "title": url})
            self.analyzed_urls.append({
                "url": url,
                "title": url,
                "requested_by": action.args.get("requested_by") or action.tool,
                "source_kind": assessment.kind,
                "source_score": assessment.score,
                "source_reason": assessment.reason,
            })

        raw_search_hits = []
        for result in search_results:
            if isinstance(result, Exception):
                logger.warning(f"Search error: {result}")
                continue
            if not result:
                continue
            for r in result:
                if isinstance(r, dict):
                    raw_search_hits.append(r)

        search_limit = self.max_urls_per_round * max(1, len(queries))
        for r in self._prioritize_search_results(
            raw_search_hits, limit=search_limit, question=question
        ):
            url = str(r.get("url") or "").strip()
            if not url or url in self.urls_fetched:
                continue
            assessment = assess_source(
                url,
                title=str(r.get("title") or ""),
                summary=str(r.get("content") or r.get("snippet") or ""),
            )
            urls_to_fetch.append(r)
            self.urls_fetched.add(url)
            self.analyzed_urls.append({
                "url": url,
                "title": r.get("title", "") or url,
                "requested_by": "web_search",
                "source_kind": assessment.kind,
                "source_score": assessment.score,
                "source_reason": assessment.reason,
            })

        if self._cancelled or self._time_exceeded():
            return all_findings

        semaphore = asyncio.Semaphore(self.extraction_concurrency)

        async def _bounded_extract(result: Dict) -> Optional[Dict]:
            async with semaphore:
                return await self._fetch_and_extract(result["url"], question, result.get("title", ""))

        extract_tasks = [_bounded_extract(r) for r in urls_to_fetch]
        for query in library_queries:
            docs = await self.navigator.library_search(
                query, owner=self.owner, limit=RESEARCH_LIBRARY_SEARCH_RESULTS,
                include_research=getattr(self, "include_research_docs", False),
                exclude_ids=self.library_docs_seen)
            self._record_navigation("library_search", query=query,
                                    status="ok" if docs else "no_results", results=len(docs))
            for doc in docs:
                self.library_docs_seen.add(doc["doc_id"])

                async def _bounded_doc(doc=doc):
                    async with semaphore:
                        return await self.extract_text_source(
                            question, title=doc["title"], text=doc["text"], kind="library",
                            doc_id=doc["doc_id"], earlier_research=doc.get("earlier_research", False))
                extract_tasks.append(_bounded_doc())
        results_gathered = await asyncio.gather(*extract_tasks, return_exceptions=True)

        for result in results_gathered:
            if isinstance(result, Exception):
                logger.warning(f"Extraction error: {result}")
                continue
            if result:
                all_findings.append(result)

        return all_findings

    async def _search_and_extract(self, queries: List[str],
                                  question: str) -> List[Dict]:
        actions = [ResearchAction("web_search", {"query": q}) for q in queries]
        return await self._execute_research_actions(actions, question)

    async def _search(self, query: str) -> List[Dict]:
        """Search via configured research provider."""
        navigator = getattr(self, "navigator", None)
        if navigator is None:
            navigator = ResearchNavigator(
                search_provider=self.search_provider_override,
                session_id=getattr(self, "session_id", ""),
            )
            self.navigator = navigator
        try:
            results = await navigator.search(query, count=10)
            self.providers_used = list(dict.fromkeys([*self.providers_used, *navigator.providers_used]))
            status = "ok" if results else "no_results"
            error = ""
            if not results and navigator.last_search_error:
                self._last_search_error = navigator.last_search_error
                error = navigator.last_search_error
            self._record_navigation(
                "web_search",
                query=query,
                status=status,
                results=len(results or []),
                error=error,
            )
            return results
        except Exception as e:
            self._record_navigation("web_search", query=query, status="error", error=str(e))
            raise

    async def _fetch_and_extract(self, url: str, question: str,
                                 title: str) -> Optional[Dict]:
        """Fetch URL; LLM extracts relevant info."""
        display = title or url
        self._emit(phase="reading", url=url, title=display,
                   total_sources=len(self.urls_fetched))
        navigator = getattr(self, "navigator", None)
        if navigator is None:
            navigator = ResearchNavigator(
                progress_callback=self._progress,
                search_provider=self.search_provider_override,
                session_id=getattr(self, "session_id", ""),
            )
            self.navigator = navigator

        page: ResearchPage
        requested_tool = "web_fetch"
        page = await navigator.fetch(url, timeout=10, max_chars=self._read_chars())
        if not page.success or not page.content:
            self._record_navigation(
                requested_tool,
                url=url,
                title=display,
                status="no_content" if page.success else "error",
                retrieval=page.retrieval,
                error=getattr(page, "error", "") or "",
            )
            return None

        page_topic_text = " ".join((page.title or title or "", page.content or "", url))
        if (getattr(self, "simple_research_mode", False)
                and not self._topic_relevant(question, page_topic_text)):
            logger.info("Skipping topically unrelated research page %s", url)
            self._record_navigation(
                requested_tool,
                url=url,
                title=title or page.title,
                status="topic_mismatch",
                retrieval=page.retrieval,
            )
            return None

        chunks = self._chunks(page.content)
        content = chunks[0]

        try:
            response = await self._llm(
                [
                    {"role": "user", "content": EXTRACTOR_SYSTEM.format(goal=question)},
                    untrusted_context_message("webpage", content),
                ],
                temperature=0.2,
                max_tokens=2048,
                timeout=self.extraction_timeout,
            )
        except Exception as e:
            logger.warning(f"LLM extraction failed for {url}: {e}")
            self._record_navigation(
                requested_tool,
                url=url,
                title=title or page.title,
                status="extraction_error",
                retrieval=page.retrieval,
                error=str(e),
            )
            return self._page_fallback_finding(url, title, page, content,
                                               question=question)

        parsed = self._parse_json_object(response)
        if parsed:
            parsed["url"] = url
            parsed["title"] = title or page.title
            parsed["og_image"] = page.og_image
            parsed["figures"] = list(getattr(page, "figures", None) or [])
            parsed["retrieval"] = page.retrieval
            if len(chunks) > 1 and not is_low_quality(parsed.get("summary", "")):
                parsed["claims"] = (list(parsed.get("claims") or [])
                                    + await self._extract_more(question, chunks[1:], "webpage",
                                                               title=parsed["title"] or url))
                parsed["chunks_read"] = len(chunks)
            self._enrich(parsed, "\n\n".join(chunks), page, chunks=len(chunks))
            assessment = assess_source(
                url,
                title=parsed["title"],
                retrieval=page.retrieval,
                summary=str(parsed.get("summary") or parsed.get("evidence") or ""),
            )
            parsed["source_kind"] = assessment.kind
            parsed["source_score"] = assessment.score
            parsed["source_reason"] = assessment.reason
            self._mark_analyzed_url(
                url,
                source_kind=assessment.kind,
                source_score=assessment.score,
                source_reason=assessment.reason,
            )
            if is_low_quality(parsed.get("summary", "")):
                logger.info(f"Skipping low-quality extraction from {url}")
                self._record_navigation(
                    requested_tool,
                    url=url,
                    title=parsed["title"],
                    status="low_quality",
                    retrieval=page.retrieval,
                    source_kind=assessment.kind,
                    source_score=assessment.score,
                )
                return None
            self._record_navigation(
                requested_tool,
                url=url,
                title=parsed["title"],
                status="ok",
                retrieval=page.retrieval,
                source_kind=assessment.kind,
                source_score=assessment.score,
            )
            return parsed
        raw_response = str(response or "").strip()
        if not raw_response:
            logger.warning(
                "Extraction returned an empty answer for %s; keeping a "
                "bounded page excerpt", url,
            )
            return self._page_fallback_finding(url, title, page, content,
                                               question=question)
        if is_low_quality(raw_response[:RAW_EXTRACTION_QUALITY_PREFIX_CHARS]):
            logger.info(f"Skipping low-quality extraction from {url}")
            return None
        assessment = assess_source(
            url,
            title=title or page.title,
            retrieval=page.retrieval,
            summary=raw_response,
        )
        self._record_navigation(
            requested_tool,
            url=url,
            title=title or page.title,
            status="ok",
            retrieval=page.retrieval,
            source_kind=assessment.kind,
            source_score=assessment.score,
        )
        self._mark_analyzed_url(
            url,
            source_kind=assessment.kind,
            source_score=assessment.score,
            source_reason=assessment.reason,
        )
        return self._enrich({
            "url": url,
            "title": title or page.title,
            "og_image": page.og_image,
            "figures": list(getattr(page, "figures", None) or []),
            "retrieval": page.retrieval,
            "source_kind": assessment.kind,
            "source_score": assessment.score,
            "source_reason": assessment.reason,
            "rational": "LLM extraction (raw)",
            "evidence": raw_response[:RAW_EXTRACTION_EVIDENCE_CHARS],
            "summary": raw_response[:RAW_EXTRACTION_SUMMARY_CHARS],
        }, content, page)

    def _enrich(self, finding: Dict, content: str, page=None, *, kind: str = "web",
                meta: Optional[Dict] = None, chunks: int = 1) -> Dict:
        """Verified claims + source class. Never fails extraction."""
        try:
            from src.research.classify import enrich_finding
            meta = meta if meta is not None else (getattr(page, "meta", None) or {})
            enrich_finding(finding, page_text=content, meta=meta,
                           policy=getattr(self, "source_policy", None), kind=kind,
                           time_sensitive=getattr(self, "time_sensitive", False),
                           claims_limit=RESEARCH_CLAIMS_PER_SOURCE * max(1, int(chunks)))
        except Exception:
            logger.warning("research finding enrichment failed", exc_info=True)
        return finding

    async def extract_text_source(self, question: str, *, title: str, text: str, kind: str = "library",
                                  doc_id: Optional[str] = None, upload_id: Optional[str] = None,
                                  earlier_research: bool = False) -> Optional[Dict]:
        """Claims from Library doc / upload; finding or None."""
        chunks = self._chunks(str(text or ""))
        content = chunks[0]
        if not content.strip():
            return None
        self._emit(phase="reading", title=title, total_sources=len(self.urls_fetched))
        try:
            response = await self._llm(
                [{"role": "user", "content": EXTRACTOR_SYSTEM.format(goal=question)},
                 untrusted_context_message("document", content)],
                temperature=0.2, max_tokens=2048, timeout=self.extraction_timeout)
        except Exception as e:
            logger.warning("Library extraction failed for %s: %s", doc_id or upload_id, e)
            response = ""
        parsed = self._parse_json_object(response) or {}
        raw = str(response or "").strip()
        finding = {
            "url": "", "title": title, "retrieval": "library", "kind": kind,
            "doc_id": doc_id, "upload_id": upload_id,
            "rational": parsed.get("rational") or "library document",
            "evidence": parsed.get("evidence") or (raw or content)[:RAW_EXTRACTION_EVIDENCE_CHARS],
            "summary": parsed.get("summary") or (raw or content)[:RAW_EXTRACTION_SUMMARY_CHARS],
            "claims": parsed.get("claims"),
        }
        if len(chunks) > 1:
            more = await self._extract_more(question, chunks[1:], "document", title=title)
            if more:
                finding["claims"] = list(finding.get("claims") or []) + more
            finding["chunks_read"] = len(chunks)
        self._enrich(finding, "\n\n".join(chunks), kind=kind, meta={"earlier_research": earlier_research},
                     chunks=len(chunks))
        return finding

    def _chunk_settings(self) -> Tuple[int, int]:
        size = int(getattr(self, "max_content_chars", RESEARCH_SOURCE_CHUNK_CHARS) or RESEARCH_SOURCE_CHUNK_CHARS)
        return size, max(1, int(getattr(self, "max_source_chunks", 1) or 1))

    def _chunks(self, text: str) -> List[str]:
        size, most = self._chunk_settings()
        return split_chunks(text, size, most)

    def _read_chars(self) -> int:
        """Chars asked of one page read (all chunks)."""
        size, most = self._chunk_settings()
        return size * most

    async def _extract_more(self, question: str, chunks: List[str], label: str, *, title: str = "") -> List[Dict]:
        """Claims from long source's later chunks; stops on cancel."""
        claims: List[Dict] = []
        total = len(chunks) + 1
        for k, chunk in enumerate(chunks, start=2):
            if getattr(self, "_cancelled", False):
                break
            self._emit(phase="reading", title=f"{title} (part {k} of {total})" if title else f"part {k} of {total}",
                       total_sources=len(getattr(self, "urls_fetched", ()) or ()))
            try:
                response = await self._llm(
                    [{"role": "user", "content": EXTRACTOR_SYSTEM.format(goal=question)},
                     untrusted_context_message(f"{label} (part {k} of {total})", chunk)],
                    temperature=0.2, max_tokens=2048, timeout=self.extraction_timeout)
            except Exception as e:
                logger.info("Extraction of chunk %d/%d failed: %s", k, total, e)
                continue
            parsed = self._parse_json_object(response) or {}
            found = parsed.get("claims")
            if isinstance(found, list):
                claims.extend(c for c in found if isinstance(c, (dict, str)))
        return claims

    def _page_fallback_finding(self, url: str, title: str, page,
                               content: str, *, question: str = "") -> Optional[Dict]:
        """page-text finding when extractor gave nothing; untrusted."""
        rendered = str(content or "").strip()
        if not rendered:
            return None
        page_title = title or getattr(page, "title", "") or ""
        retrieval = getattr(page, "retrieval", "") or ""
        reject = ""
        if page_excerpt_is_junk(getattr(page, "title", "") or page_title, rendered):
            reject = "page_fallback_junk"
        elif question and not self._topic_relevant(
                question, " ".join((page_title, rendered[:PAGE_FALLBACK_EVIDENCE_CHARS], url))):
            reject = "topic_mismatch"
        if reject:
            logger.info("Not keeping page excerpt from %s (%s)", url, reject)
            self._record_navigation(
                "web_fetch",
                url=url,
                title=page_title,
                status=reject,
                retrieval=retrieval,
            )
            return None
        evidence = _trim_at_paragraph(rendered, PAGE_FALLBACK_EVIDENCE_CHARS)
        summary = _trim_at_paragraph(evidence, PAGE_FALLBACK_SUMMARY_CHARS, 0.66)
        assessment = assess_source(url, title=page_title, retrieval=retrieval, summary=summary)
        self._record_navigation(
            "web_fetch",
            url=url,
            title=page_title,
            status="page_fallback",
            retrieval=retrieval,
            source_kind=assessment.kind,
            source_score=assessment.score,
        )
        self._mark_analyzed_url(
            url,
            source_kind=assessment.kind,
            source_score=assessment.score,
            source_reason=assessment.reason,
        )
        return {
            "url": url,
            "title": page_title,
            "og_image": getattr(page, "og_image", "") or "",
            "figures": list(getattr(page, "figures", None) or []),
            "retrieval": retrieval,
            "source_kind": assessment.kind,
            "source_score": assessment.score,
            "source_reason": assessment.reason,
            "rational": (
                "The page was fetched but the research model returned no usable "
                "extraction; a bounded excerpt of the page was kept instead."
            ),
            "evidence": evidence,
            "summary": summary,
            "extraction_mode": EXTRACTION_MODE_PAGE_FALLBACK,
        }

    def _mark_analyzed_url(self, url: str, **updates) -> None:
        for item in self.analyzed_urls:
            if item.get("url") == url:
                item.update({k: v for k, v in updates.items() if v})
                return

    def _record_navigation(self, tool: str, **fields) -> None:
        """Bounded trace of navigation outcomes."""
        trace = getattr(self, "navigation_trace", None)
        if trace is None:
            trace = []
            self.navigation_trace = trace
        item = {
            "tool": str(tool or ""),
            "status": str(fields.get("status") or ""),
            "query": str(fields.get("query") or "")[:240],
            "url": str(fields.get("url") or "")[:500],
            "title": str(fields.get("title") or "")[:240],
            "retrieval": str(fields.get("retrieval") or ""),
            "error": str(fields.get("error") or "")[:240],
        }
        for key in ("results", "source_score"):
            try:
                value = int(fields.get(key))
                item[key] = value
            except (TypeError, ValueError):
                pass
        source_kind = str(fields.get("source_kind") or "")
        if source_kind:
            item["source_kind"] = source_kind
        trace.append({k: v for k, v in item.items() if v != ""})
        del trace[:-80]

    def _record_action_plan(self, round_num: int, actions: List[ResearchAction],
                            *, source: str = "planner") -> None:
        """Bounded trace of model-planned actions."""
        trace = getattr(self, "action_trace", None)
        if trace is None:
            trace = []
            self.action_trace = trace
        for action in actions or []:
            if not isinstance(action, ResearchAction):
                continue
            args = dict(action.args or {})
            item = {
                "round": int(round_num or 0),
                "source": str(source or "planner"),
                "tool": str(action.tool or ""),
                "query": str(args.get("query") or "")[:240],
                "url": str(args.get("url") or "")[:500],
                "requested_by": str(args.get("requested_by") or "")[:120],
            }
            trace.append({k: v for k, v in item.items() if v not in ("", 0)})
        del trace[:-80]

    def _record_action_rejections(self, round_num: int, rejected: List[Dict[str, object]],
                                  *, source: str = "planner") -> None:
        trace = getattr(self, "action_trace", None)
        if trace is None:
            trace = []
            self.action_trace = trace
        for item in rejected or []:
            if not isinstance(item, dict):
                continue
            trace.append({
                k: v for k, v in {
                    "round": int(round_num or 0),
                    "source": str(source or "planner"),
                    "status": "skipped",
                    "tool": str(item.get("tool") or ""),
                    "query": str(item.get("query") or "")[:240],
                    "url": str(item.get("url") or "")[:500],
                    "reason": str(item.get("reason") or "")[:160],
                }.items() if v not in ("", 0)
            })
        del trace[:-80]

    def _navigation_trace_summary(self, limit: int = 8) -> str:
        """Compact recent tool outcomes for next planning round."""
        trace = [t for t in getattr(self, "navigation_trace", []) if isinstance(t, dict)]
        if not trace:
            return "(none yet)"
        lines = []
        for item in trace[-limit:]:
            tool = str(item.get("tool") or "tool")
            status = str(item.get("status") or "unknown")
            if item.get("query"):
                target = f'"{item.get("query")}"'
            else:
                target = str(item.get("url") or item.get("title") or "").strip()
            detail = ""
            if "results" in item:
                detail = f"; {item['results']} result(s)"
            elif item.get("source_kind") or item.get("source_score") is not None:
                kind = item.get("source_kind") or "source"
                score = item.get("source_score")
                detail = f"; {kind}"
                if score is not None:
                    detail += f" score {score}"
            elif item.get("error"):
                detail = f"; {item['error']}"
            lines.append(f"- {tool} {target} -> {status}{detail}")
        return "\n".join(lines)

    def _source_state_summary(self) -> str:
        """Compact source-quality state for planning / stop."""
        coverage = self._source_coverage()
        if not coverage["useful_findings"] and not coverage["sources_analyzed"]:
            return (
                "No sources gathered yet. Need discovery searches, then primary/official "
                "sources where available."
            )

        mix = coverage.get("source_mix", {})
        parts = [
            f"Sources analyzed: {coverage['sources_analyzed']}; useful findings: {coverage['useful_findings']}.",
            "Source mix: " + (", ".join(f"{k}={v}" for k, v in sorted(mix.items())) or "unknown"),
            f"Best source score: {coverage['best_source_score']}/100.",
        ]
        gaps = coverage.get("gaps") or ["no obvious source-quality gap"]
        parts.append("Gaps: " + "; ".join(gaps) + ".")
        return "\n".join(parts)

    def _source_coverage(self) -> Dict[str, object]:
        """Machine-readable source quality / coverage state."""
        findings = [f for f in getattr(self, "findings", []) if isinstance(f, dict)]
        # Fallback excerpts don't count
        useful = [f for f in findings
                  if f.get("extraction_mode") != EXTRACTION_MODE_PAGE_FALLBACK]
        analyzed = [u for u in getattr(self, "analyzed_urls", []) if isinstance(u, dict)]
        counts: Dict[str, int] = {}
        scored: List[int] = []
        by_url: Dict[str, Dict] = {}
        anonymous: List[Dict] = []
        for item in [*analyzed, *findings]:
            url = str(item.get("url") or "")
            if url:
                merged = dict(by_url.get(url) or {})
                for key, value in item.items():
                    if value not in (None, "", [], {}):
                        merged[key] = value
                by_url[url] = merged
            else:
                anonymous.append(item)
        for item in [*by_url.values(), *anonymous]:
            url = str(item.get("url") or "")
            kind = str(item.get("source_kind") or "").strip()
            if not kind and url:
                assessment = assess_source(
                    url,
                    title=str(item.get("title") or ""),
                    retrieval=str(item.get("retrieval") or ""),
                    summary=str(item.get("summary") or item.get("evidence") or ""),
                )
                kind = assessment.kind
                scored.append(assessment.score)
            else:
                try:
                    scored.append(int(item.get("source_score")))
                except (TypeError, ValueError):
                    pass
            if kind:
                counts[kind] = counts.get(kind, 0) + 1

        best = max(scored) if scored else 0
        gaps = []
        primary_count = counts.get("official", 0) + counts.get("primary", 0)
        if primary_count == 0:
            gaps.append("primary/official evidence missing")
        if len(useful) < 3:
            gaps.append("source diversity still thin")
        if counts.get("commercial", 0) and primary_count == 0:
            gaps.append("commercial/listicle evidence needs verification")
        if not gaps:
            gaps.append("no obvious source-quality gap")
        return {
            "sources_analyzed": len(analyzed),
            "useful_findings": len(useful),
            "page_fallback_findings": len(findings) - len(useful),
            "unique_urls": len(by_url),
            "source_mix": counts,
            "primary_or_official": primary_count,
            "best_source_score": best,
            "gaps": gaps,
        }

    def _source_coverage_json(self) -> str:
        try:
            return json.dumps(self._source_coverage(), sort_keys=True)
        except Exception:
            return "{}"

    def _needs_more_evidence_before_stop(self, round_num: int) -> str:
        """Depth gate before asking LLM if research complete."""
        if round_num >= self.max_rounds:
            return ""
        coverage = self._source_coverage()
        useful = int(coverage.get("useful_findings") or 0)
        analyzed = int(coverage.get("sources_analyzed") or 0)
        primary = int(coverage.get("primary_or_official") or 0)
        best = int(coverage.get("best_source_score") or 0)
        if useful < 2:
            return "fewer than two useful findings"
        if analyzed < 2:
            return "fewer than two analyzed sources"
        if primary == 0 and useful < 4:
            return "no primary or official source yet"
        if best < 55 and useful < 4:
            return "source quality still weak"
        return ""

    async def _synthesize(self, question: str, findings: List[Dict],
                          current_report: str) -> str:
        """Synthesize findings into updated report."""
        window = findings[-self.synthesis_window:]
        if len(findings) > self.synthesis_window:
            logger.info(f"Synthesis using last {self.synthesis_window} of {len(findings)} findings")
        findings_text = self._format_findings(window)

        # Findings in untrusted block
        prompt = SYNTHESIZE_PROMPT.format(
            question=question,
            report=current_report or "(First round — no report yet.)",
            new_findings="(in the source data block after these instructions)",
            source_state=self._source_state_summary(),
            source_coverage_json=self._source_coverage_json(),
            navigation_trace=self._navigation_trace_summary(),
        )

        try:
            result = await self._llm(
                [
                    {"role": "user", "content": prompt},
                    untrusted_context_message(
                        "research findings", findings_text, header=HEADER_RESEARCH,
                    ),
                    {"role": "user", "content": SYNTHESIZE_CLOSING_LINE},
                ],
                temperature=0.3,
                max_tokens=self.max_report_tokens,
                timeout=180,
            )
            if not str(result or "").strip():
                logger.warning("Synthesis returned an empty answer; keeping previous report")
                self._emit(phase="warning", message="Synthesis returned nothing, keeping previous report")
                return current_report
            return result
        except Exception as e:
            logger.error(f"Synthesis failed: {e}")
            self._emit(phase="warning", message="Synthesis failed, keeping previous report")
            return current_report

    async def _should_stop(self, question: str, report: str,
                           round_num: int) -> bool:
        """LLM decides whether report is comprehensive enough."""
        prompt = STOP_PROMPT.format(
            question=question,
            report=report,
            source_state=self._source_state_summary(),
            source_coverage_json=self._source_coverage_json(),
            round_num=round_num,
            max_rounds=self.max_rounds,
        )

        try:
            response = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=128,
            )
            clean = strip_thinking(response).strip()
            answer = re.sub(r'^[\s*_`"\'>#\-]+', '', clean).upper()
            should_stop = answer.startswith("YES")
            logger.info(f"Stop decision (round {round_num}): {clean[:120]}")
            return should_stop
        except Exception as e:
            logger.warning(f"Stop decision failed: {e}")
            return False

    async def _final_report(self, question: str, report: str) -> str:
        """Polished final report; retry if too short."""
        cat_extra = CATEGORY_PROMPTS.get(self.category or "", "")
        prompt = FINAL_REPORT_PROMPT.format(
            question=question,
            report=report,
            source_state=self._source_state_summary(),
            source_coverage_json=self._source_coverage_json(),
            navigation_trace=self._navigation_trace_summary(limit=12),
        )
        if cat_extra:
            prompt += "\n\n" + cat_extra

        try:
            result = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=self.max_report_tokens,
                timeout=180,
            )
            if not str(result or "").strip():
                logger.warning("Final report returned an empty answer; keeping the evolving report")
                return report

            if len(result.split()) < 400:
                logger.info(f"Final report too short ({len(result.split())} words), requesting expansion")
                self._emit(phase="writing", message="Expanding report...")
                expanded = await self._llm(
                    [
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": result},
                        {"role": "user", "content":
                            "This report is too brief. Please expand it significantly:\n"
                            "- Add detailed paragraphs for each section (not just bullet points)\n"
                            "- Include specific data, numbers, and comparisons from the evidence\n"
                            "- Explain context and significance — don't just list facts\n"
                            "- Use ## headings and ### subheadings\n"
                            "- Target at least 1000 words\n"
                            "Write the full expanded report now."
                        },
                    ],
                    temperature=0.4,
                    max_tokens=self.max_report_tokens,
                    timeout=180,
                )
                if len(expanded.split()) > len(result.split()):
                    return expanded

            return result
        except Exception as e:
            logger.error(f"Final report generation failed: {e}")
            return report

    def _emit(self, **kwargs):
        if self._progress:
            try:
                self._progress(kwargs)
            except Exception:
                pass

    def _time_exceeded(self) -> bool:
        if not self.max_time:
            return False
        return (time.time() - self._start_time) > self.max_time

    def _parse_json_array(self, text: str) -> List[str]:
        """JSON array of strings from LLM output; last array wins, a cut-off tail is closed."""
        from src.models.reply_json import reply_json
        parsed = reply_json(text, kind=list, pick="last", close_truncated=True)
        if parsed is None:
            logger.warning(f"Could not parse JSON array from: {str(text or '')[:200]}")
            return []
        return [str(item) for item in parsed]

    def _parse_json_object(self, text: str) -> Optional[Dict]:
        """JSON object from LLM output."""
        from src.models.reply_json import reply_json
        return reply_json(text)

    def _format_findings(self, findings: List[Dict]) -> str:
        """Findings as text for synthesis prompt."""
        parts = []
        remaining = SYNTHESIS_TOTAL_EVIDENCE_CHARS
        for i, f in enumerate(findings, 1):
            url = f.get("url", "unknown")
            title = f.get("title", "")
            summary = f.get("summary", "")
            evidence = f.get("evidence", "")
            allowed = min(SYNTHESIS_EVIDENCE_CHARS, max(remaining, SYNTHESIS_MIN_FINDING_CHARS))
            if evidence:
                bounded = str(evidence)
                if summary and not bounded.startswith(str(summary)):
                    content = f"Summary: {summary}\n\nEvidence:\n{bounded}"
                else:
                    content = bounded
            else:
                content = summary or "(no content)"
            content = _trim_at_paragraph(str(content), allowed)
            remaining -= len(content)
            if f.get("extraction_mode") == EXTRACTION_MODE_PAGE_FALLBACK:
                content = "(raw page excerpt; the extractor returned nothing)\n" + content
            parts.append(f"**Finding {i}** — [{title}]({url})\n{content}")
        return "\n\n".join(parts)

    def _fallback_report(self, question: str, findings: List[Dict]) -> str:
        """Basic report from findings when synthesis produced none."""
        rows = self._summary_rows(findings, FALLBACK_REPORT_MAX_CHARS)
        return (
            f"# {question}\n\n"
            "_Automatic synthesis did not complete, so this report lists the "
            f"{len(findings)} finding(s) gathered during research._\n\n"
            + "\n\n".join(rows)
        )

    @staticmethod
    def _finding_model_summary(finding: Dict) -> str:
        """model-written text of finding; "" for page excerpt."""
        if finding.get("extraction_mode") == EXTRACTION_MODE_PAGE_FALLBACK:
            return ""
        text = str(finding.get("summary") or finding.get("evidence") or "").strip()
        return _trim_at_paragraph(text, FALLBACK_REPORT_SUMMARY_CHARS, 0.66)

    def _summary_rows(self, findings: List[Dict], max_chars: int) -> List[str]:
        """One bounded line per finding, model summaries only."""
        rows: List[str] = []
        used = 0
        for index, finding in enumerate(findings):
            if not isinstance(finding, dict):
                continue
            title = finding.get("title") or finding.get("url") or "Source"
            url = finding.get("url") or ""
            link = f" [{url}]({url})" if url else ""
            summary = self._finding_model_summary(finding)
            if summary:
                row = f"- **{title}**: {summary}{link}"
            elif finding.get("extraction_mode") == EXTRACTION_MODE_PAGE_FALLBACK:
                row = f"- **{title}**: page read, but no summary was extracted.{link}"
            else:
                continue
            if used + len(row) > max_chars and rows:
                rows.append(f"- ...and {len(findings) - index} more finding(s) not listed.")
                break
            rows.append(row)
            used += len(row)
        return rows

    def _compact_fact_report(self, question: str, findings: List[Dict]) -> str:
        """Useful answer without second slow local-model pass."""
        rows = self._summary_rows(findings[:4], FALLBACK_REPORT_MAX_CHARS)
        return f"## {question.strip()}\n\n" + "\n\n".join(rows)

    def get_stats(self) -> Dict:
        elapsed = time.time() - self._start_time if self._start_time else 0
        stats = {
            "Duration": f"{elapsed:.1f}s",
            "Rounds": self.round_count,
            "Queries": len(self.queries_used),
            "URLs": len(self.urls_fetched),
            "Model": self.llm_model,
        }
        if self.providers_used:
            stats["Search"] = ", ".join(self.providers_used)
        if self.category:
            stats["Category"] = self.category.capitalize()
        return stats
