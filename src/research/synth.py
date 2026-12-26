"""Research synthesis, stored findings -> draft.

``llm``: async ``(messages, *, max_tokens, temperature, timeout) -> str``. No web access.
"""
from __future__ import annotations

import asyncio
import math
import logging
import re
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from src.constants import (
    RESEARCH_AUTO, RESEARCH_AUTO_SAMPLE_FINDINGS, RESEARCH_AUTO_SECTIONS_RANGE, RESEARCH_CHART_FORMATS,
    RESEARCH_CHART_MIN_NUMERIC_FINDINGS, RESEARCH_DRAFT_CHARTS_MAX,
    RESEARCH_FORMATS, RESEARCH_LENGTHS, RESEARCH_SOURCES_MAX_SITE_CHARS, RESEARCH_STYLE_FORMATS, RESEARCH_STYLES,
    RESEARCH_CONTRADICTION_FINDINGS_PER_TOPIC, RESEARCH_CONTRADICTION_GROUP_MAX, RESEARCH_CONTRADICTION_TOPICS_MIN,
    RESEARCH_DEDUPE_JACCARD, RESEARCH_DRAFT_IMAGES_MAX,
    RESEARCH_IMAGE_URL_MAX_CHARS, RESEARCH_OUTLINE_FINDINGS_MAX, RESEARCH_SECTION_FINDINGS_MIN,
    RESEARCH_SECTION_WORDS_PER_FINDING,
    RESEARCH_IMAGE_FORMATS, RESEARCH_META_FORMATS, RESEARCH_TITLE_MAX_CHARS,
    RESEARCH_IMAGE_CATALOG_PROMPT_MAX,
    RESEARCH_AUTO_WORDS_FROM_FINDINGS, RESEARCH_AUTO_WORDS_PER_FINDING, RESEARCH_LENGTH_WORDS,
    RESEARCH_OUTLINE_FINDINGS_PER_SECTION, RESEARCH_OUTLINE_FINDINGS_PROMPT_MAX, RESEARCH_OUTLINE_REPLY_TOKENS,
    RESEARCH_OUTLINE_SCALE_FROM, RESEARCH_OUTLINE_TOKENS_PER_FINDING, RESEARCH_OUTLINE_TOKENS_PER_SECTION,
    RESEARCH_SECTION_TOKENS_PER_WORD, RESEARCH_SECTION_WORDS, RESEARCH_SECTION_WORDS_MAX,
)
from src.trust.prompt_security import HEADER_RESEARCH, untrusted_context_message
from src.research.spec import ResearchSpec

logger = logging.getLogger(__name__)

LLM = Callable[..., Awaitable[str]]
Emit = Optional[Callable[..., None]]

LABEL_RE = re.compile(r"\[S(\d+)\]")
_GROUP_LABEL_RE = re.compile(r"\[(S\d+(?:\s*[,;]\s*S?\d+)+)\]")
_TOKEN_RE = re.compile(r"[a-z0-9ąćęłńóśźż]+")
_STOP = frozenset("""a an the and or but of in on at to for from by with as is are was were be been being this
that these those it its into over under than then there their they them he she we you your our not no
also more most less least very can could may might will would should has have had do does did""".split())
_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(\[])")
_CONTRAST_RE = re.compile(r"\b(however|but|whereas|while|although|disagree|conflict|contradict|differ|"
                          r"dispute|on the other hand|in contrast|others report|another source)\b", re.I)

FORMAT_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "full_report": {"headings": [], "intro": "Summary", "outro": "Open questions",
                    "rule": "Markdown: detailed paragraphs that explain why things matter, ### subheadings "
                            "where the section has parts, **bold** for key numbers and terms, a bullet list "
                            "or a Markdown table when comparing several items."},
    "classic": {
        "headings": [],
        "body": "Group the findings into 4-7 themed sections with descriptive headings, the most important first. "
                "Leave out an executive summary and a conclusion: they are added separately.",
        "frame": [
            {"heading": "Executive Summary", "kind": "lead", "weight": 0.45,
             "rule": "One or two paragraphs, no bullets and no subheadings, that answer the question directly with "
                     "the most important figures in **bold**."},
            {"heading": "Conclusion", "kind": "outro", "weight": 0.45,
             "rule": "Two or three paragraphs, no bullets, that draw the sections together and answer the question "
                     "directly and plainly; say how strong the evidence is; nothing the findings do not say."},
        ],
        "rule": "A long, detailed, magazine-quality section: several detailed paragraphs, not just bullet points; "
                "### subheadings where the section has parts; explain why things matter, draw comparisons, give "
                "context; specific numbers, dates and names, key figures in **bold**; a bullet list or a Markdown "
                "table only where it helps compare; note where sources agree and where they disagree; prefer "
                "primary and official sources, and where the evidence is weak, missing or only secondary, say so "
                "instead of filling the gap. Engaging and informative, not dry.",
    },
    "literature_review": {
        "headings": [],
        "body": "Group the findings into 3-6 themes (each heading names the theme), the best-supported first. Leave "
                "out an abstract, a method section, a section on gaps or limitations and a conclusion: they are "
                "added separately.",
        "frame": [
            {"heading": "Abstract", "kind": "lead", "weight": 0.4,
             "rule": "One paragraph of 120-220 words, no bullets and no subheadings: the question, what kinds of "
                     "sources were reviewed, the main findings with their labels, and the overall conclusion."},
            {"heading": "Gaps and limitations", "kind": "uncertain", "weight": 0.55,
             "rule": "Short paragraphs: where the sources disagree (both sides with labels), what rests on a single "
                     "or weak source, and what the sources leave unstudied."},
            {"heading": "Conclusion", "kind": "outro", "weight": 0.4,
             "rule": "One or two paragraphs, no bullets: what the evidence, taken together, says about the question, "
                     "how firm it is, and what would settle the open points."},
        ],
        "rule": "Academic prose that synthesises across sources instead of summarising them one by one (\"Three "
                "sources agree that ... [S1][S3][S4], while ... [S2]\"); say what kind of source a finding comes "
                "from (study, agency, news report) and its scale or method when the finding states it; flag "
                "single-source and low-confidence findings; ### subheadings for sub-themes; a Markdown table when "
                "several sources report the same measure.",
    },
    "brief": {"headings": ["Bottom line", "Key points", "Details"],
              "parts": {
                  "Bottom line": (0.35, "Two or three sentences, no bullets, that answer the question directly, the "
                                        "key figure in **bold**.", "bottom_line"),
                  "Key points": (0.8, "4-6 bullets, the most important first, each one sentence that opens with the "
                                      "point in **bold** (\"**Prices fell.** ...\")."),
                  "Details": (1.0, "Short paragraphs of two or three sentences, or bullets, with the specifics behind "
                                   "the key points: figures, dates, names, conditions."),
              },
              "rule": "Be terse: short bullets or two-sentence paragraphs."},
    "decision_memo": {"headings": ["Recommendation", "Background", "Options", "How the options compare", "Risks",
                                   "Next steps"],
                      "parts": {
                          "Recommendation": (0.4, "Open with '**Recommendation:**' and the call in one sentence, then "
                                                  "two or three sentences with the main reasons and how confident "
                                                  "the evidence lets you be.", "bottom_line"),
                          "Background": (0.45, "One short paragraph: the decision to make and the facts that frame "
                                               "it."),
                          "Options": (1.0, "One ### subheading per option (its name), then '**For:**' and "
                                           "'**Against:**' bullets with labels."),
                          "How the options compare": (0.7, "A Markdown table, one row per option and one column per "
                                                           "deciding criterion (cost, risk, effort, ...), short "
                                                           "cells with [S#] labels; then one sentence on what the "
                                                           "table shows."),
                          "Risks": (0.6, "Bullets: '**The risk** - how likely or how bad (as the findings say) - how "
                                         "to reduce it'.", "uncertain"),
                          "Next steps": (0.4, "A numbered list of 3-5 concrete actions in order; facts in them keep "
                                              "their labels."),
                      },
                      "rule": "Decision memo style: lead with the call, then the reasoning; bullets allowed."},
    "comparison_table": {"headings": ["Overview", "Comparison", "Option by option", "Verdict"],
                         "parts": {
                             "Overview": (0.4, "Two to four sentences: what is compared, on which criteria, and the "
                                               "headline difference."),
                             "Comparison": (0.9, "A Markdown table: one row per option, one column per criterion, a "
                                                 "[S#] label in each cell that states a fact; then one sentence on "
                                                 "the overall picture."),
                             "Option by option": (1.0, "One ### subheading per option: one sentence on what it is, "
                                                       "then '**Strengths:**' and '**Weaknesses:**' bullets and a "
                                                       "'**Best for:**' line, with labels."),
                             "Verdict": (0.5, "Bullets of the form '**Best for <need>:** <option> - why' with labels, "
                                              "then one sentence naming the overall pick or saying why there is "
                                              "none.", "bottom_line"),
                         },
                         "rule": "In the Comparison section output a Markdown table: one row per option, one "
                                 "column per criterion, a [S#] label in each cell that states a fact."},
    "checklist": {"headings": ["Before you start", "Steps", "Pitfalls"],
                  "parts": {
                      "Before you start": (0.5, "Bullets: what is needed (tools, parts, accounts, permissions, cost, "
                                                "time) with labels; when the findings state the time or difficulty, "
                                                "a first line '**Time:** ... · **Difficulty:** ...'."),
                      "Steps": (1.4, "A Markdown task list ('- [ ] ...'), one action per item, in order: the action "
                                     "in **bold**, then how to do it in one or two sentences with labels; a warning "
                                     "goes in its item as '**Warning:** ...'."),
                      "Pitfalls": (0.6, "Bullets: '**The mistake** - what goes wrong and how to avoid it', with "
                                        "labels."),
                  },
                  "rule": "Steps are a Markdown task list ('- [ ] step'), one action per item, in order."},
    "faq": {"headings": [], "rule": "Each section heading is a question a reader would ask; answer it directly: "
                                    "the first sentence gives the answer (yes / no / a number / a name when it can), "
                                    "then one or two short paragraphs or 2-5 bullets with the detail; do not restate "
                                    "the question."},
    "digest": {"headings": [],
               "body": "Group the items into 2-6 themed sections (each heading names the theme), the most "
                       "important first.",
               "rule": "One bullet per item, the most important first: '**What happened** - why it matters', one or "
                       "two lines with labels; when the finding has a date, start the bullet with it in italics."},
    "slide_outline": {"headings": [],
                      "rule": "Each section is one slide: 3-5 bullets of at most 12 words, each a complete point "
                              "(not a topic label) with its labels; no paragraphs; then a line 'Speaker notes:' "
                              "with 1-3 sentences on what to tell the audience."},
}
PART_WEIGHTS = {"lead": 0.5, "uncertain": 0.6, "outro": 0.5, "bottom_line": 0.5}
RESTATING_KINDS = frozenset({"lead", "outro", "bottom_line"})

STYLE_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "analytical": {
        "label": "Analytical", "what": "explain and assess: what is known, why it matters, how sure the evidence is",
        "lead": ("Key findings", "4-7 bullets, the most important first, one or two sentences each with its [S#] labels."),
        "body": "Group the topics into themed sections, the most important first.",
        "uncertain": ("What's uncertain or disputed",
                      "Bullets: each open or disputed point, what each side says (with labels) and how strong the "
                      "evidence is."),
        "outro": "",
        "rule": "Explanatory paragraphs that say what the evidence shows and why it matters; ### subheadings where the "
                "section has parts; **bold** for key numbers and terms; a bullet list or a Markdown table when "
                "comparing several items; note disagreement where it comes up.",
    },
    "narrative": {
        "label": "Narrative", "what": "tell the story in order: background, what happened, where it stands, what comes next",
        "lead": ("Overview", "One opening paragraph, no bullets, that sets the scene and gives the answer."),
        "body": "Order the sections as a story: background, the developments in time order, where things stand now, "
                "what comes next.",
        "uncertain": ("What we still don't know",
                      "One or two short paragraphs on what the accounts disagree about or leave open, with labels."),
        "outro": "",
        "rule": "Flowing prose paragraphs joined by transitions (then, because, as a result); few or no bullets; dates "
                "and names carry the story; where accounts differ, say so in the text.",
    },
    "argument": {
        "label": "Argument", "what": "make the case the evidence supports, then test it against the objections",
        "lead": ("Bottom line",
                 "Two or three sentences stating the position the evidence supports, as strongly as the evidence "
                 "allows and no more."),
        "body": "Each section is one supporting argument, the strongest first, its heading a claim.",
        "uncertain": ("Counterarguments and caveats",
                      "The strongest objections and contrary evidence, each with labels and an honest reply; concede "
                      "what the evidence concedes."),
        "outro": "Conclusion",
        "rule": "Persuasive but fair: open with the section's claim, then the evidence with labels, then why it "
                "supports the position; never claim more than the findings show.",
    },
    "comparative": {
        "label": "Comparative", "what": "weigh the options side by side",
        "lead": ("At a glance",
                 "A Markdown table, one row per option and a column per main criterion, short cells with [S#] "
                 "labels; then one sentence on the overall picture."),
        "body": "One section per criterion (cost, performance, risk, ...), each comparing every option on it.",
        "uncertain": ("Where sources disagree", "Bullets: the points where sources conflict, both sides with labels."),
        "outro": "Verdict",
        "rule": "Compare rather than describe one by one: every paragraph names at least two options; a small Markdown "
                "table when there are three or more figures; end with which option leads on this criterion and why.",
    },
    "technical": {
        "label": "Technical", "what": "how it works, with the data: definitions, mechanism, measurements, limits",
        "lead": ("Summary", "3-5 bullets with the main results and their key numbers."),
        "body": "Order: background and definitions, how it works (mechanism or method), results and data, practical "
                "implications.",
        "uncertain": ("Limitations and open issues",
                      "Bullets: measurement limits, conflicting results, untested conditions, each with labels and "
                      "how much it matters."),
        "outro": "",
        "rule": "Precise and dense: define terms on first use; numbers with units, conditions and labels; Markdown "
                "tables for data; `code` for identifiers; no marketing language.",
    },
    "briefing": {
        "label": "Briefing", "what": "bottom line up front for a busy reader",
        "lead": ("Key findings", "3-5 bullets, the most important first, one sentence each with labels."),
        "body": "A few short sections: what it means, then what to watch.",
        "uncertain": ("Uncertain or disputed", "Short bullets, one per open point, with labels."),
        "outro": "",
        "rule": "Terse: short bullets or two-sentence paragraphs; lead with the point; no background the reader "
                "does not need.",
    },
}
LEAD_FINDINGS_MAX = 10
UNCERTAIN_FINDINGS_MAX = 12
LOW_CONFIDENCE = 0.5


def style_of(spec: ResearchSpec) -> Optional[Dict[str, Any]]:
    """STYLE_TEMPLATES entry to follow (None: format's own)."""
    return STYLE_TEMPLATES.get(getattr(spec, "resolved_style", "") or "")


def shapes_whole_report(spec: ResearchSpec) -> bool:
    """Style shapes outline only for full_report without user headings."""
    return spec.format == "full_report" and not spec.sections and style_of(spec) is not None


# ── helpers ───────────────────────────────────────────────────────────────
def _tokens(text: str) -> set:
    return {t for t in _TOKEN_RE.findall(str(text or "").lower()) if t not in _STOP and len(t) > 2}


def jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def words(text: str) -> int:
    return len(re.findall(r"\b\w+\b", LABEL_RE.sub("", str(text or ""))))


def _strip_fences(text: str) -> str:
    text = str(text or "").strip()
    if text.startswith("```") and not re.match(r"```[ \t]*(?:card|chart)\b", text):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def parse_json(text: str) -> Any:
    """First JSON object / array in reply, or None."""
    from src.models.reply_json import reply_json
    return reply_json(text, kind="any")


def check_summary(check: Any) -> str:
    """One line from a draft's check_report (agent read, Log); "" when nothing to say."""
    if not isinstance(check, dict) or not check:
        return ""
    issues = [i for i in check.get("issues") or [] if isinstance(i, dict)]
    unsupported = check.get("unsupported")
    if not isinstance(unsupported, int):
        unsupported = sum(1 for i in issues if i.get("kind") == "unsupported")
    parts: List[str] = []
    missing = [str(m) for m in check.get("missing_sections") or []]
    if missing:
        parts.append(f"not written: {', '.join(missing)}")
    if unsupported:
        parts.append(f"{unsupported} claim{'' if unsupported == 1 else 's'} without a source")
    other = len(issues) - unsupported
    if other > 0:
        parts.append(f"{other} other open issue{'' if other == 1 else 's'}")
    quality = check.get("quality") if isinstance(check.get("quality"), dict) else {}
    parts += [str(n) for n in quality.get("notes") or [] if n]
    if check.get("skipped"):
        parts.append(f"check skipped ({check['skipped']})")
    if isinstance(check.get("words"), int):
        parts.append(f"{check['words']} words")
    return "; ".join(parts)


async def _call(llm: LLM, messages: List[Dict[str, Any]], *, max_tokens: int, temperature: float = 0.3,
                timeout: int = 180) -> str:
    try:
        return str(await llm(messages, max_tokens=max_tokens, temperature=temperature, timeout=timeout) or "")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("research synthesis call failed: %s", exc)
        return ""


def _spec_lines(spec: ResearchSpec) -> str:
    lines = [f"Format: {spec.format.replace('_', ' ')}"]
    style = style_of(spec)
    if style:
        lines.append(f"Style: {style['label'].lower()} ({style['what']})")
    if spec.audience:
        lines.append(f"Audience: {spec.audience}")
    if spec.tone:
        lines.append(f"Tone: {spec.tone}")
    lines.append("Language: " + ("the language of the question" if spec.language == "auto" else spec.language))
    return "\n".join(lines)


# ── 1. consolidate ────────────────────────────────────────────────────────
def consolidate(findings: List[Dict[str, Any]], *, threshold: float = RESEARCH_DEDUPE_JACCARD) -> List[Dict[str, Any]]:
    """Group near-duplicate claims per topic; returns new dicts."""
    out = [dict(f) for f in findings]
    by_topic: Dict[str, List[Dict[str, Any]]] = {}
    for f in out:
        if f.get("status") == "dropped":
            continue
        f["status"] = "active"
        f.setdefault("support", [])
        by_topic.setdefault((f.get("topic") or "general").lower(), []).append(f)
    for group in by_topic.values():
        group.sort(key=lambda f: (not f.get("quote_verified"), -(f.get("confidence") or 0)))
        kept: List[Dict[str, Any]] = []
        for f in group:
            match = next((k for k in kept if jaccard(k.get("claim", ""), f.get("claim", "")) >= threshold), None)
            if match is None:
                f["group_id"] = f.get("id")
                kept.append(f)
                continue
            f["status"] = "merged"
            f["group_id"] = match.get("id")
            if f.get("source_id") and f["source_id"] != match.get("source_id") \
                    and f["source_id"] not in match["support"]:
                match["support"].append(f["source_id"])
    return out


def active(findings: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [f for f in findings if (f.get("status") or "active") == "active"]


def contradiction_topics(n_findings: int) -> int:
    """contradiction-check topics, scaled with active findings."""
    return max(RESEARCH_CONTRADICTION_TOPICS_MIN, math.ceil(n_findings / RESEARCH_CONTRADICTION_FINDINGS_PER_TOPIC))


async def find_contradictions(llm: LLM, findings: List[Dict[str, Any]], *,
                              max_topics: Optional[int] = None) -> List[Dict[str, Any]]:
    """Flag contradicting claim pairs, one bounded call per topic."""
    by_topic: Dict[str, List[Dict[str, Any]]] = {}
    for f in active(findings):
        by_topic.setdefault((f.get("topic") or "general"), []).append(f)
    if max_topics is None:
        max_topics = contradiction_topics(sum(len(v) for v in by_topic.values()))
    topics = sorted((t for t, fs in by_topic.items() if len(fs) >= 2), key=lambda t: -len(by_topic[t]))
    by_id = {f.get("id"): f for f in findings}
    for f in findings:
        f.setdefault("contradicts", [])
    for topic in topics[:max_topics]:
        group = by_topic[topic][:RESEARCH_CONTRADICTION_GROUP_MAX]
        listing = "\n".join(f"C{i + 1}: {f.get('claim')}" for i, f in enumerate(group))
        reply = await _call(llm, [
            {"role": "user", "content":
                "These claims were gathered from different sources on one topic. List the pairs that "
                "contradict each other (cannot both be true). Return ONLY JSON: "
                '[{"a": "C1", "b": "C3", "note": "what differs"}] or [] when none conflict.'},
            untrusted_context_message("claims", f"Topic: {topic}\n{listing}", header=HEADER_RESEARCH),
        ], max_tokens=600, temperature=0.1, timeout=90)
        pairs = parse_json(reply)
        if not isinstance(pairs, list):
            continue
        for pair in pairs:
            if not isinstance(pair, dict):
                continue
            try:
                a = group[int(str(pair.get("a", "")).lstrip("Cc")) - 1]
                b = group[int(str(pair.get("b", "")).lstrip("Cc")) - 1]
            except (ValueError, IndexError):
                continue
            if a is b:
                continue
            note = " ".join(str(pair.get("note") or "").split())[:300]
            for x, y in ((a, b), (b, a)):
                target = by_id.get(x.get("id"), x)
                if y.get("id") not in target["contradicts"]:
                    target["contradicts"].append(y.get("id"))
                if note:
                    target["contradiction_note"] = note
    return findings


# ── source labels ─────────────────────────────────────────────────────────
def assign_labels(findings: List[Dict[str, Any]], sources: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """``{"S1": source, ...}`` in first-use order."""
    by_id = {s.get("id"): s for s in sources}
    labels: Dict[str, Dict[str, Any]] = {}
    seen: Dict[str, str] = {}
    for f in findings:
        for sid in [f.get("source_id")] + list(f.get("support") or []):
            if not sid or sid in seen or sid not in by_id:
                continue
            label = f"S{len(seen) + 1}"
            seen[sid] = label
            labels[label] = by_id[sid]
    for f in findings:
        f["label"] = seen.get(f.get("source_id"))
        f["support_labels"] = [seen[s] for s in (f.get("support") or []) if s in seen]
    return labels


def usable_findings(findings: List[Dict[str, Any]], sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Active findings with included source (policy + override)."""
    included = {s.get("id") for s in sources if s.get("included", True)}
    return [f for f in active(findings) if not f.get("source_id") or f.get("source_id") in included]


def _finding_line(f: Dict[str, Any], key: str) -> str:
    labels = " ".join(f"[{l}]" for l in [f.get("label")] + list(f.get("support_labels") or []) if l)
    quote = f.get("quote")
    dated = f", dated {f['source_date']}" if f.get("source_date") else ""
    parts = [f"{key} {labels} ({f.get('source_class') or 'unknown'}{dated}, "
             f"confidence {f.get('confidence') if f.get('confidence') is not None else '?'}"
             f"{', quote verified' if f.get('quote_verified') else ''}): {f.get('claim')}"]
    if quote:
        parts.append(f'   quote: "{str(quote)[:400]}"')
    if f.get("contradicts"):
        parts.append("   note: other sources disagree" +
                     (f" ({f['contradiction_note']})" if f.get("contradiction_note") else ""))
    return "\n".join(parts)


# ── 2. outline ────────────────────────────────────────────────────────────
def template_outline(spec: ResearchSpec, findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deterministic outline: spec sections, template, or one per topic."""
    ids = [f.get("id") for f in findings]
    tpl = FORMAT_TEMPLATES.get(spec.format, FORMAT_TEMPLATES["full_report"])
    headings = list(spec.sections) or list(tpl.get("headings") or [])
    if headings:
        outline = [{"heading": h, "purpose": "", "finding_ids": []} for h in headings]
        for i, fid in enumerate(ids):
            outline[i % len(outline)]["finding_ids"].append(fid)
        return mark_parts(spec, outline)
    topics: Dict[str, List[str]] = {}
    for f in findings:
        topics.setdefault(f.get("topic") or "general", []).append(f.get("id"))
    outline = []
    if spec.format == "full_report" and not shapes_whole_report(spec):
        outline.append({"heading": tpl["intro"], "purpose": "Answer the question in brief", "finding_ids": ids[:8]})
    for topic, fids in topics.items():
        heading = topic.capitalize() + ("?" if spec.format == "faq" else "")
        outline.append({"heading": heading, "purpose": "", "finding_ids": fids})
    return outline


def wanted_sections(spec: ResearchSpec) -> int:
    """Body section count for target words."""
    return max(1, math.ceil(spec.target_words() / RESEARCH_SECTION_WORDS))


def _outline_keep(spec: ResearchSpec) -> int:
    """Model outline sections kept, scaled to target."""
    return max(24, 2 * wanted_sections(spec), len(spec.sections or ()))


def _validate_outline(raw: Any, fid_map: Dict[str, str], spec: ResearchSpec) -> List[Dict[str, Any]]:
    if isinstance(raw, dict):
        raw = raw.get("sections") or raw.get("outline")
    if not isinstance(raw, list):
        return []
    outline = []
    for item in raw[:_outline_keep(spec)]:
        if not isinstance(item, dict):
            continue
        heading = " ".join(str(item.get("heading") or "").split())[:160]
        if not heading:
            continue
        refs = item.get("finding_ids") or item.get("findings") or []
        fids = []
        for ref in refs if isinstance(refs, list) else []:
            real = fid_map.get(str(ref).strip())
            if real and real not in fids:
                fids.append(real)
        outline.append({"heading": heading, "purpose": " ".join(str(item.get("purpose") or "").split())[:300],
                        "finding_ids": fids})
    fixed_headings = list(spec.sections) or list(FORMAT_TEMPLATES.get(spec.format, {}).get("headings") or [])
    if fixed_headings and outline:
        outline = fix_headings(outline, fixed_headings)
    return mark_parts(spec, outline)


def _heading_key(text: Any) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", str(text or "").lower()).split())


def fix_headings(outline: List[Dict[str, Any]], headings: Sequence[str]) -> List[Dict[str, Any]]:
    """Fixed headings in order, each taking matching model section."""
    by_key = {}
    for i, sec in enumerate(outline):
        by_key.setdefault(_heading_key(sec["heading"]), i)
    named = {by_key[_heading_key(h)] for h in headings if _heading_key(h) in by_key}
    used: set = set()
    fixed = []
    for i, heading in enumerate(headings):
        idx = by_key.get(_heading_key(heading))
        if idx is None and i < len(outline) and i not in named and i not in used:
            idx = i
        src = outline[idx] if idx is not None and idx not in used else {"purpose": "", "finding_ids": []}
        if idx is not None:
            used.add(idx)
        fixed.append({"heading": heading, "purpose": src["purpose"], "finding_ids": list(src["finding_ids"])})
    return fixed


def mark_parts(spec: ResearchSpec, outline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Weight, rule, kind for fixed-heading sections."""
    parts = FORMAT_TEMPLATES.get(spec.format, {}).get("parts") or {}
    if spec.sections or not parts:
        return outline
    keyed = {_heading_key(h): v for h, v in parts.items()}
    for sec in outline:
        part = keyed.get(_heading_key(sec.get("heading")))
        if part and not sec.get("rule"):
            sec["weight"], sec["rule"] = part[0], part[1]
            if len(part) > 2:
                sec["kind"] = part[2]
    return outline


def _place_leftovers(outline: List[Dict[str, Any]], findings: List[Dict[str, Any]]) -> None:
    """Untaken findings -> section sharing their topic."""
    placed = {fid for sec in outline for fid in sec["finding_ids"]}
    topic_of = {f.get("id"): f.get("topic") for f in findings}
    for f in findings:
        if f.get("id") in placed or not outline:
            continue
        best = max(outline, key=lambda sec: (
            sum(1 for fid in sec["finding_ids"] if topic_of.get(fid) == f.get("topic")),
            jaccard(sec["heading"], f.get("topic") or "")))
        best["finding_ids"].append(f.get("id"))


def _finding_rank(f: Dict[str, Any]) -> Tuple[bool, float, int]:
    return (not f.get("quote_verified"), -(f.get("confidence") or 0), -len(f.get("support") or []))


def frame_of(spec: ResearchSpec) -> List[Dict[str, Any]]:
    """Frame parts around body, or [] (none / user sections)."""
    if spec.sections:
        return []
    if shapes_whole_report(spec):
        style = style_of(spec)
        return [{"heading": style["lead"][0], "kind": "lead", "rule": style["lead"][1]},
                {"heading": style["uncertain"][0], "kind": "uncertain", "rule": style["uncertain"][1]}]
    return [dict(p) for p in FORMAT_TEMPLATES.get(spec.format, {}).get("frame") or []]


_FOLD_NAMES = {"lead": ("summary", "key findings", "overview", "executive summary", "abstract"),
               "outro": ("conclusion", "conclusions", "summary and conclusion")}
_PART_PURPOSE = {"lead": "The answer in brief", "uncertain": "What is open, weak or disputed",
                 "outro": "The answer, drawn together"}


def style_parts(spec: ResearchSpec, outline: List[Dict[str, Any]],
                findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Wrap body with lead, uncertain, outro parts."""
    frame = frame_of(spec)
    if not frame or not findings or any(s.get("kind") for s in outline):
        return outline
    parts = {p["kind"]: p for p in frame}
    body: List[Dict[str, Any]] = []
    extra: Dict[str, List[str]] = {k: [] for k in parts}
    for sec in outline:
        heading = sec.get("heading") or ""
        name = heading.strip().lower()
        hit = next((k for k, p in parts.items()
                    if jaccard(heading, p["heading"]) >= 0.5 or name in _FOLD_NAMES.get(k, ())), None)
        if hit:
            extra[hit] += sec.get("finding_ids") or []
        else:
            body.append(sec)
    by_id = {f.get("id"): f for f in findings}
    lead_ids = [f.get("id") for f in sorted(findings, key=_finding_rank)[:LEAD_FINDINGS_MAX]]
    contested = [f.get("id") for f in sorted(findings, key=_finding_rank, reverse=True)
                 if f.get("contradicts") or (f.get("confidence") is not None and f["confidence"] < LOW_CONFIDENCE)]
    ids = {"lead": lead_ids, "outro": lead_ids, "uncertain": contested[:UNCERTAIN_FINDINGS_MAX]}

    def part(kind: str) -> Optional[Dict[str, Any]]:
        p = parts.get(kind)
        if p is None:
            return None
        fids = list(dict.fromkeys(ids[kind] + [i for i in extra[kind] if i in by_id]))
        if kind == "uncertain" and not fids:
            return None
        return {"heading": p["heading"], "purpose": _PART_PURPOSE[kind], "kind": kind, "rule": p["rule"],
                "weight": p.get("weight") or PART_WEIGHTS[kind], "finding_ids": fids}

    out = [p for p in [part("lead")] if p] + body
    unc = part("uncertain")
    if unc:
        style = style_of(spec) if shapes_whole_report(spec) else None
        closing = bool(style and style.get("outro") and out and len(out) > 1
                       and jaccard(out[-1].get("heading") or "", style["outro"]) >= 0.5)
        out.insert(len(out) - 1 if closing else len(out), unc)
    outro = part("outro")
    if outro:
        out.append(outro)
    return out


def clean_title(value: Any) -> str:
    """Title as one plain bounded line; "" when unusable."""
    text = " ".join(re.sub(r"[#*_`\[\]<>|]", " ", str(value or "")).split()).strip(" \"'“”.:-")
    if len(text) > RESEARCH_TITLE_MAX_CHARS:
        text = text[:RESEARCH_TITLE_MAX_CHARS].rsplit(" ", 1)[0].rstrip(",;:-")
    return text if len(text.split()) >= 2 or len(text) >= 4 else ""


def question_title(question: str) -> str:
    """Fallback title: question as headline."""
    text = clean_title(question)
    return (text[:1].upper() + text[1:]) if text else "Research report"


def tpl_headings(spec: ResearchSpec) -> List[str]:
    return list(FORMAT_TEMPLATES.get(spec.format, {}).get("headings") or [])


def _count_hint(lo: int, hi: int, wanted: int) -> str:
    """"lo-hi", or "about N" when long target exceeds hi."""
    return f"about {wanted}" if wanted > max(hi, RESEARCH_OUTLINE_SCALE_FROM) else f"{lo}-{hi}"


async def build_outline(llm: LLM, question: str, spec: ResearchSpec, findings: List[Dict[str, Any]], *,
                        feedback: str = "", section_count: int = 0,
                        meta: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Model outline; ``meta`` gets cleaned ``title``."""
    all_findings = list(findings)
    wanted = wanted_sections(spec)
    scaled = wanted > RESEARCH_OUTLINE_SCALE_FROM
    shown_max = max(RESEARCH_OUTLINE_FINDINGS_MAX,
                    min(RESEARCH_OUTLINE_FINDINGS_PROMPT_MAX, wanted * RESEARCH_OUTLINE_FINDINGS_PER_SECTION))
    findings = all_findings[:shown_max]
    if not findings:
        return template_outline(spec, findings)
    fid_map = {f"F{i + 1}": f.get("id") for i, f in enumerate(findings)}
    key_of = {v: k for k, v in fid_map.items()}
    listing = "\n".join(f"{key_of[f.get('id')]} [{f.get('topic') or 'general'}] {str(f.get('claim'))[:200]}"
                        for f in findings)
    fixed = bool(spec.sections or tpl_headings(spec))
    sections_n = max(section_count, wanted) if scaled and not fixed else section_count
    tpl = FORMAT_TEMPLATES.get(spec.format, FORMAT_TEMPLATES["full_report"])
    shape = ""
    if spec.sections:
        shape = "Use exactly these section headings, in order: " + "; ".join(spec.sections)
    elif tpl.get("headings"):
        shape = "Use these section headings: " + "; ".join(tpl["headings"])
    elif spec.format == "faq":
        shape = (f"Each heading is a question the reader would ask ({_count_hint(5, 10, wanted)} questions), phrased as they would ask it and "
                 "ending with '?': the first is the main question itself, then from basic to specific.")
    elif spec.format == "slide_outline":
        shape = (f"Each heading is one slide title ({_count_hint(6, 12, wanted)} slides) stated as the slide's takeaway in a few words, not a "
                 "topic label: the first slide gives the answer, the last one is 'Next steps' or 'Summary'.")
    elif tpl.get("body"):
        shape = tpl["body"]
    elif shapes_whole_report(spec):
        style = style_of(spec)
        count = f"about {sections_n}" if sections_n else "3-8"
        shape = (f"{style['body']} Plan {count} body sections"
                 + (f", the last one '{style['outro']}'" if style["outro"] else "")
                 + ". Leave out a summary / key findings section and a section on uncertainty or disagreement: "
                   "they are added separately.")
    else:
        shape = (f"Start with '{tpl.get('intro', 'Summary')}', group the topics into {_count_hint(3, 8, wanted)} sections, "
                 f"end with '{tpl.get('outro', 'Open questions')}' if gaps remain.")
    prompt = (
        f"Plan the structure of a research write-up.\n\nQuestion: {question}\n{_spec_lines(spec)}\n"
        f"Target length: about {spec.target_words()} words.\n{shape}\n"
        + (f"Size: plan about {wanted} sections of roughly {RESEARCH_SECTION_WORDS} words each (### subsections "
           "inside a section are fine); this overrides any smaller section count above.\n"
           if scaled and not fixed else "")
        + (f"\nUser feedback for this draft: {feedback[:2000]}\n" if feedback else "")
        + "\nThe findings (ids F#) are in the data block. Assign every useful finding id to the section "
          "that will use it. Headings are short and specific (no numbering, no 'Section 1'). The title names the "
          "subject and the answer's angle in at most 12 words (a headline, not the question repeated). Return ONLY "
          'JSON: {"title": "...", "sections": [{"heading": "...", "purpose": "one line", "finding_ids": ["F1", "F4"]}]}'
    )
    reply = await _call(llm, [
        {"role": "user", "content": prompt},
        untrusted_context_message("research findings", listing, header=HEADER_RESEARCH),
    ], max_tokens=max(RESEARCH_OUTLINE_REPLY_TOKENS, 400 + wanted * RESEARCH_OUTLINE_TOKENS_PER_SECTION
                      + len(findings) * RESEARCH_OUTLINE_TOKENS_PER_FINDING),
       temperature=0.2, timeout=120 if not scaled else 300)
    parsed = parse_json(reply)
    if meta is not None and isinstance(parsed, dict) and clean_title(parsed.get("title")):
        meta["title"] = clean_title(parsed.get("title"))
    outline = _validate_outline(parsed, fid_map, spec)
    if not outline:
        outline = template_outline(spec, findings)
    _place_leftovers(outline, all_findings)
    return style_parts(spec, outline, all_findings)


# ── 2b. agent-picked options ──────────────────────────────────────────────
FORMAT_WHAT = {
    "full_report": "a full report in sections",
    "classic": "a long magazine-style report: executive summary, detailed themed sections, conclusion",
    "literature_review": "a review of the sources: abstract, method, themes, gaps, conclusion, references",
    "brief": "a bottom line, key points and details",
    "decision_memo": "a recommendation with background, options, a comparison, risks and next steps",
    "comparison_table": "options compared in a table, option by option, then a verdict",
    "checklist": "steps to follow, in order",
    "faq": "questions a reader would ask, each answered", "digest": "one line per news item",
    "slide_outline": "slides with short bullets and speaker notes",
}
LENGTH_WORDS = RESEARCH_LENGTH_WORDS
_NUM_RE = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?")
_YEAR_RE = re.compile(r"^(?:1[89]|20)\d\d$")


def _numbers(text: Any) -> List[float]:
    out: List[float] = []
    for m in _NUM_RE.finditer(str(text or "")):
        try:
            out.append(float(m.group(0).replace(",", "")))
        except ValueError:
            continue
    return out


def has_measure(text: Any) -> bool:
    """Number other than bare year."""
    return any(not _YEAR_RE.match(m.group(0)) for m in _NUM_RE.finditer(str(text or "")))


def shape_signals(findings: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    """Finding counts: ``resolve_auto`` input."""
    use = active(findings)
    return {
        "findings": len(use),
        "sources": len({f.get("source_id") for f in use if f.get("source_id")}),
        "topics": len({(f.get("topic") or "general").lower() for f in use}),
        "disputed": sum(1 for f in use if f.get("contradicts")),
        "low_confidence": sum(1 for f in use if f.get("confidence") is not None
                              and f["confidence"] < LOW_CONFIDENCE),
        "with_numbers": sum(1 for f in use if has_measure(f.get("claim"))),
    }


def signals_line(sig: Dict[str, int]) -> str:
    return (f"{sig['findings']} findings from {sig['sources']} sources in {sig['topics']} topics, "
            f"{sig['disputed']} disputed, {sig['with_numbers']} with figures")


def _wants_sections(spec: ResearchSpec, fmt: str) -> bool:
    return fmt == "full_report" and not spec.sections


def fallback_shape(sig: Dict[str, int], fields: Sequence[str], spec: ResearchSpec) -> Dict[str, Any]:
    """Fallback picks from finding counts only."""
    n = sig["findings"]
    out: Dict[str, Any] = {}
    if "format" in fields:
        out["format"] = "full_report" if n >= 10 else "brief"
    if "style" in fields:
        if n < 8:
            out["style"] = "briefing"
        elif sig["with_numbers"] >= max(4, n // 2):
            out["style"] = "technical"
        else:
            out["style"] = "analytical"
    if "length" in fields:
        if n >= RESEARCH_AUTO_WORDS_FROM_FINDINGS:
            out["length"] = f"words:{n * RESEARCH_AUTO_WORDS_PER_FINDING}"
        else:
            out["length"] = "short" if n < 10 else ("medium" if n < 30 else "long")
    lo, hi = RESEARCH_AUTO_SECTIONS_RANGE
    out["sections"] = max(lo, min(hi, sig["topics"] or lo))
    return out


def _valid_shape(data: Dict[str, Any], fields: Sequence[str]) -> Dict[str, Any]:
    allowed = {"format": RESEARCH_FORMATS, "style": RESEARCH_STYLES, "length": RESEARCH_LENGTHS}
    out: Dict[str, Any] = {}
    for key in fields:
        value = str(data.get(key) or "").strip().lower()
        if key == "length":
            value = ResearchSpec._length(data.get(key), "")
            if value and value != RESEARCH_AUTO:
                out[key] = value
        elif value in allowed[key]:
            out[key] = value
    try:
        count = int(data.get("sections"))
    except (TypeError, ValueError):
        count = 0
    lo, hi = RESEARCH_AUTO_SECTIONS_RANGE
    if lo <= count <= hi:
        out["sections"] = count
    return out


async def resolve_auto(llm: LLM, question: str, spec: ResearchSpec, findings: List[Dict[str, Any]],
                       ) -> Tuple[ResearchSpec, Dict[str, Any]]:
    """Resolve "auto" format / style / length via one JSON call.
    Returns ``(resolved spec, choice)``; choice ``{}`` when nothing auto.
    """
    fields = spec.auto_fields()
    if not fields:
        return spec, {}
    sig = shape_signals(findings)
    fallback = fallback_shape(sig, fields, spec)
    picked: Dict[str, Any] = {}
    reason = ""
    if sig["findings"]:
        fixed = [f"{k}: {getattr(spec, k)}" for k in ("format", "style", "length") if k not in fields]
        opts = []
        if "format" in fields:
            opts.append("format: " + "; ".join(f"{k} = {v}" for k, v in FORMAT_WHAT.items()))
        if "style" in fields:
            opts.append("style (used by full_report and brief): "
                        + "; ".join(f"{k} = {v['what']}" for k, v in STYLE_TEMPLATES.items()))
        if "length" in fields:
            opts.append("length: " + "; ".join(f"{k} = about {w} words" for k, w in LENGTH_WORDS.items())
                        + '; or "words:<n>" for any other size, with no upper limit. Make it as long as the '
                          "findings hold substantive, non-redundant material for, and no longer: many sources and "
                          "distinct findings across many topics can carry a long report; a few overlapping ones "
                          "cannot")
        lo, hi = RESEARCH_AUTO_SECTIONS_RANGE
        opts.append(f"sections: {lo}-{hi} body sections (full_report only; a length over "
                    f"{hi * RESEARCH_SECTION_WORDS} words gets about one per {RESEARCH_SECTION_WORDS} words)")
        keys = ", ".join(f'"{k}": "..."' for k in fields)
        prompt = (
            "Choose the shape of a research write-up from what the research found: the question type, how much "
            "was found, how much the sources agree and whether there are figures to compare.\n\n"
            f"Question: {question}\nWhat was found: {signals_line(sig)}, {sig['low_confidence']} low-confidence.\n"
            + (f"Fixed by the user: {', '.join(fixed)}\n" if fixed else "")
            + "\nOptions:\n" + "\n".join(f"- {o}" for o in opts)
            + "\n\nA sample of the findings is in the data block. Return ONLY JSON: {" + keys
            + ', "sections": 4, "reason": "one short line: why this fits what was found"}'
        )
        sample = "\n".join(f"- [{f.get('topic') or 'general'}] {str(f.get('claim'))[:200]}"
                            + (" (disputed)" if f.get("contradicts") else "")
                            for f in sorted(active(findings), key=_finding_rank)[:RESEARCH_AUTO_SAMPLE_FINDINGS])
        reply = await _call(llm, [{"role": "user", "content": prompt},
                                  untrusted_context_message("research findings", sample, header=HEADER_RESEARCH)],
                            max_tokens=300, temperature=0.1, timeout=60)
        data = parse_json(reply)
        if isinstance(data, dict):
            picked = _valid_shape(data, fields)
            reason = " ".join(str(data.get("reason") or "").split())[:200]
    chosen: Dict[str, Any] = {k: picked.get(k) or fallback[k] for k in fields}
    by = "agent" if reason and any(k in picked for k in fields) else "rules"
    if by == "rules":
        reason = signals_line(sig)
    resolved = spec.copy()
    for key, value in chosen.items():
        setattr(resolved, key, value)
    if resolved.style == RESEARCH_AUTO:
        resolved.style = "analytical"
    if resolved.format not in RESEARCH_STYLE_FORMATS:
        chosen.pop("style", None)
    if resolved.length == RESEARCH_AUTO:
        resolved.length = fallback.get("length") or "medium"
    if _wants_sections(resolved, resolved.format) and resolved.resolved_style:
        chosen["sections"] = picked.get("sections") or fallback["sections"]
    return resolved, {"fields": list(fields), "chosen": chosen, "reason": reason, "by": by, "signals": sig}


def choice_line(choice: Dict[str, Any]) -> str:
    """"Agent chose: narrative, medium, 4 sections - because ..." ("" for none)."""
    chosen = (choice or {}).get("chosen") or {}
    if not chosen:
        return ""
    parts = [str(chosen[k]).replace("_", " ") for k in ("format", "style", "length") if chosen.get(k)]
    parts = [f"{p[6:]} words" if p.startswith("words:") else p for p in parts]
    if chosen.get("sections"):
        parts.append(f"{chosen['sections']} sections")
    reason = str((choice or {}).get("reason") or "").strip()
    return "Agent chose: " + ", ".join(parts) + (f" - because {reason[:1].lower() + reason[1:]}" if reason else "")


# ── 3. sections ───────────────────────────────────────────────────────────
def _repeats_heading(line: str, heading: str) -> bool:
    """Lead line only repeating heading; ### kept."""
    stripped = line.lstrip()
    if not stripped.startswith("#"):
        return False
    level = len(stripped) - len(stripped.lstrip("#"))
    score = jaccard(stripped.lstrip("# "), heading)
    return score >= 0.8 or (level <= 2 and score >= 0.5)


def _clean_section(text: str, heading: str) -> str:
    text = _strip_fences(text)
    lines = text.splitlines()
    while lines and (not lines[0].strip() or _repeats_heading(lines[0], heading)):
        lines.pop(0)
    return demote_headings("\n".join(lines).strip())


_TOP_HEADING_RE = re.compile(r"^(\s{0,3})#{1,2}(?=\s+\S)")


def demote_headings(text: str) -> str:
    """``#`` / ``##`` inside section -> ``###`` (report owns those levels)."""
    out, fence = [], None
    for line in str(text or "").splitlines():
        m = re.match(r"^\s*(```|~~~)", line)
        if m:
            fence = None if fence == m.group(1) else (fence or m.group(1))
        elif fence is None:
            line = _TOP_HEADING_RE.sub(r"\1###", line)
        out.append(line)
    return "\n".join(out)


def section_rule(spec: ResearchSpec, section: Optional[Dict[str, Any]] = None) -> str:
    """Section writing rule: part, style, or format."""
    tpl = FORMAT_TEMPLATES.get(spec.format, FORMAT_TEMPLATES["full_report"])
    style = style_of(spec)
    if section and section.get("rule"):
        if style and spec.format != "full_report":
            return f"{section['rule']} Voice: {style['rule']}"
        return str(section["rule"])
    if style and spec.format == "full_report":
        return style["rule"]
    if style:
        return f"{tpl['rule']} Voice: {style['rule']}"
    return tpl["rule"]


async def write_section(llm: LLM, question: str, spec: ResearchSpec, section: Dict[str, Any],
                        findings: List[Dict[str, Any]], *, budget: int, feedback: str = "",
                        untrusted_feedback: str = "", issues: Sequence[str] = (),
                        previous: str = "") -> str:
    """One section from own findings; "" on failure."""
    findings = findings[:section_findings_cap(budget)]
    if not findings:
        return ""
    listing = "\n".join(_finding_line(f, f"- F{i + 1}") for i, f in enumerate(findings))
    rules = [
        "Use ONLY the findings in the data block; add nothing from memory.",
        "Every sentence that states a fact ends with the source label(s) of its finding, e.g. [S2] or [S2][S5].",
        "Never invent labels; use only the [S#] labels shown.",
        "When findings disagree, say so and cite both sides.",
        "Prefer verified quotes and high-confidence findings; flag low-confidence ones as uncertain.",
        "Do not repeat the section heading; no preamble, no closing remarks.",
        "Subheadings inside the section are ### (never # or ##).",
        "Put labels at the end of the sentence they support, at most three per sentence.",
        "Do not talk about the report or the section ('This section covers ...'); state the content.",
        section_rule(spec, section),
    ]
    plan = [str(h) for h in section.get("plan") or []]
    if plan and section.get("kind") in RESTATING_KINDS:
        rules.append("This part sums up the whole write-up: draw on all its sections, not only one.")
    elif plan:
        rules.append("Stick to this section's own subject: the other sections cover theirs, so do not repeat them.")
    part = section.get("part")
    if part:
        k, n = part
        done = [str(h) for h in section.get("part_done") or []]
        rules.append(f"This section is long, so it is written in {n} parts; write only part {k} of {n}, from "
                     "this part's findings. Open the part with a ### subheading naming its subject"
                     + (", and do not introduce the whole section" if k > 1 else "")
                     + (", and do not conclude the whole section" if k < n else "") + "."
                     + (" Earlier parts' subheadings (do not repeat them): " + "; ".join(done) if done else ""))
    plan_text = ("\nThe write-up's sections, in order: " + "; ".join(
        (f"[{h}]" if h == section["heading"] else h) for h in plan) + " (this one in brackets)\n") if plan else ""
    catalog = str(section.get("image_catalog") or "")
    if catalog:
        rules += [
            "Images: the image catalog (data block) lists pictures from the sources. Show one by putting "
            "![short caption](image:ID) on its own line where it helps the reader; any number, or none. Use only "
            "IDs from the catalog, each once in the whole write-up.",
            "Write each caption yourself: what the reader sees and why it matters here, from the catalog's "
            "description. Trust 'seen by the image reader' over the page's alt / caption text; use a 'NOT seen' "
            "image only when its page text plainly fits this section, and caption it cautiously.",
            "How many images: " + image_guidance(spec),
        ]
        if previous:
            rules.append("Keep the previous version's image lines unless the problems below concern them.")
    from src.research import cards as research_cards, charts as research_charts
    if not section.get("personal"):
        if charts_offered(spec, findings):
            rules.append(research_charts.CHART_SYNTAX)
        rules.append(research_cards.CARD_SYNTAX + " Which cards suit this write-up: "
                     + research_cards.guidance(spec.format, getattr(spec, "resolved_style", "") or ""))
        if section.get("kind") in ("lead", "uncertain", "bottom_line", "note"):
            rules.append("This part is already a box in the document: no bottom_line / uncertain / note cards "
                         "inside it.")
        if previous:
            rules.append("Keep the previous version's chart and card blocks unless the problems below concern them.")
    prompt = (
        f"Write the section \"{section['heading']}\" of a research write-up.\n\nQuestion: {question}\n"
        f"{_spec_lines(spec)}\nSection purpose: {section.get('purpose') or section['heading']}\n{plan_text}"
        f"Length: about {budget} words.\n\nRules:\n" + "\n".join(f"- {r}" for r in rules)
        + (f"\n\nUser feedback for this draft: {feedback[:2000]}" if feedback else "")
    )
    if issues and previous:
        prompt += ("\n\nYour previous version had these problems; fix them and return the full corrected "
                   "section:\n" + "\n".join(f"- {i}" for i in issues) + "\n\nPrevious version:\n" + previous)
    messages = [{"role": "user", "content": prompt},
                untrusted_context_message("research findings", listing, header=HEADER_RESEARCH)]
    if catalog:  # Page text + descriptions, untrusted
        messages.append(untrusted_context_message("image catalog", catalog, header=HEADER_RESEARCH))
    if untrusted_feedback:
        messages.append(untrusted_context_message("document comments (reader feedback)", untrusted_feedback,
                                                  header=HEADER_RESEARCH))
    messages.append({"role": "user", "content": "Write the section now, following the rules above."})
    reply = await _call(llm, messages, max_tokens=max(600, int(budget * RESEARCH_SECTION_TOKENS_PER_WORD)),
                        temperature=0.3)
    return _clean_section(reply, section["heading"])


_SUBHEAD_RE = re.compile(r"^\s{0,3}###\s+(.+?)\s*#*\s*$", re.M)


def section_findings_cap(budget: int) -> int:
    """Findings per section call, scaled with word budget."""
    return max(RESEARCH_SECTION_FINDINGS_MIN, math.ceil(int(budget or 0) / RESEARCH_SECTION_WORDS_PER_FINDING))


def part_count(budget: int, findings: int = 0) -> int:
    """Calls a section needs so every finding fits."""
    n = max(1, math.ceil(int(budget or 0) / RESEARCH_SECTION_WORDS_MAX))
    while n < findings and math.ceil(findings / n) > section_findings_cap(int(budget or 0) / n):
        n += 1
    return n


async def write_section_full(llm: LLM, question: str, spec: ResearchSpec, section: Dict[str, Any],
                             findings: List[Dict[str, Any]], *, budget: int, issues: Sequence[str] = (),
                             previous: str = "", offer: Optional[Callable[[], str]] = None,
                             on_text: Optional[Callable[[str], None]] = None,
                             **kw: Any) -> Dict[str, Any]:
    """One section in one call or ``part_count`` parts. Returns ``{"text", "parts": [{"text", "finding_ids",
    "budget"}]}``; ``text`` "" on failure.
    """
    n = part_count(budget, len(findings))
    if n == 1:
        sec = dict(section)
        if offer is not None:
            sec["image_catalog"] = offer()
        text = await write_section(llm, question, spec, sec, findings, budget=budget, issues=issues,
                                   previous=previous, **kw)
        if text and on_text:
            on_text(text)
        return {"text": text, "parts": []}
    old_parts = section.get("parts") or []
    if len(old_parts) == n and previous:
        groups = [[f for f in findings if f.get("id") in set(p.get("finding_ids") or [])] or findings
                  for p in old_parts]
    else:
        size = max(1, math.ceil(len(findings) / n))
        groups = [findings[i * size:(i + 1) * size] or findings[-size:] for i in range(n)]
    per = max(60, int(budget / n))
    parts: List[Dict[str, Any]] = []
    done: List[str] = []
    for k, fs in enumerate(groups):
        sec = {key: v for key, v in section.items() if key != "parts"}
        sec.update(part=(k + 1, n), part_done=list(done))
        if offer is not None:
            sec["image_catalog"] = offer()
        prev = old_parts[k].get("text", "") if (previous and len(old_parts) == n) else ""
        text = await write_section(llm, question, spec, sec, fs, budget=per, issues=issues if prev else (),
                                   previous=prev, **kw)
        if not text and prev:
            text = prev
        if text:
            parts.append({"text": text, "finding_ids": [f.get("id") for f in fs], "budget": per})
            done += [m.group(1) for m in _SUBHEAD_RE.finditer(text)][:6]
            if on_text:
                on_text(text)
    return {"text": "\n\n".join(p["text"] for p in parts), "parts": parts}


async def write_personal_section(llm: LLM, question: str, spec: ResearchSpec, personal_text: str,
                                 findings: List[Dict[str, Any]], *, budget: int = 220) -> str:
    """'What this means for you' from personal context + key findings."""
    if not personal_text.strip() or not findings:
        return ""
    listing = "\n".join(_finding_line(f, f"- F{i + 1}") for i, f in enumerate(findings[:12]))
    prompt = (
        f"Write a short section \"What this means for you\" for the reader of this research.\n\n"
        f"Question: {question}\n{_spec_lines(spec)}\nLength: about {budget} words.\n\n"
        "Use the reader's personal context (first data block) to say which findings matter to them and "
        "what they might do. Facts from the findings carry their [S#] labels; personal details carry none. "
        "Do not reveal private details beyond what is needed. If nothing in the context is relevant, "
        "answer exactly: NONE"
    )
    reply = await _call(llm, [
        {"role": "user", "content": prompt},
        untrusted_context_message("personal context", personal_text[:6000], arm_tool_gate=False),
        untrusted_context_message("research findings", listing, header=HEADER_RESEARCH),
    ], max_tokens=max(400, budget * 2), temperature=0.3)
    text = _clean_section(reply, "What this means for you")
    return "" if not text or text.strip().upper().startswith("NONE") else text


# ── 5. check pass ─────────────────────────────────────────────────────────
def sentences(text: str) -> List[str]:
    from src.research.cards import prose_view
    out = []
    lines = re.split(r"\n+", prose_view(str(text or "")))
    for i, block in enumerate(lines):
        block = block.strip()
        if not block or block.startswith("#") or set(block) <= set("|-: "):
            continue
        if block.startswith(("![", "*Image:")):
            continue
        if block.startswith("|") and i + 1 < len(lines) and lines[i + 1].strip().startswith("|") \
                and set(lines[i + 1].strip()) <= set("|-: "):
            continue
        block = re.sub(r"^(?:[-*+]|\d+\.)\s+(?:\[[ xX]\]\s+)?", "", block)
        out.extend(s.strip() for s in _SENT_RE.split(block) if s.strip())
    return out


def _is_factual(sentence: str) -> bool:
    plain = LABEL_RE.sub("", sentence)
    if len(plain.split()) < 5 or plain.rstrip().endswith("?") or plain.lower().startswith("speaker notes"):
        return False
    if re.search(r"\d", plain):
        return True
    names = [w for i, w in enumerate(plain.split()) if i and w[:1].isupper() and w.strip(".,;:").isalpha()]
    return len(names) >= 2


def uncited_sentences(text: str) -> List[str]:
    return [s for s in sentences(text) if _is_factual(s) and not LABEL_RE.search(s)]


def _shingles(text: str, n: int = 8) -> set:
    toks = re.findall(r"\w+", LABEL_RE.sub("", str(text or "")).lower())
    return {" ".join(toks[i:i + n]) for i in range(max(0, len(toks) - n + 1))}


def check_draft(sections: List[Dict[str, Any]], spec: ResearchSpec, findings_by_id: Dict[str, Dict[str, Any]],
                labels: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic draft checks.
    Returns {issues, by_section: {index: [text]}, words, target_words}.
    """
    issues: List[Dict[str, Any]] = []
    by_section: Dict[int, List[str]] = {}

    def flag(idx: Optional[int], kind: str, message: str, **extra: Any) -> None:
        issues.append({"kind": kind, "section": sections[idx]["heading"] if idx is not None else None,
                       "message": message, **extra})
        if idx is not None:
            by_section.setdefault(idx, []).append(message)

    for idx, sec in enumerate(sections):
        uncited = uncited_sentences(sec.get("text", ""))
        if uncited:
            flag(idx, "uncited", f"{len(uncited)} factual sentence(s) without a [S#] label: "
                                 + " | ".join(u[:120] for u in uncited[:3]), sentences=uncited[:10])
        unknown = sorted({f"S{n}" for n in LABEL_RE.findall(sec.get("text", ""))} - set(labels))
        if unknown:
            flag(idx, "unknown_label", "labels not in the sources: " + ", ".join(unknown))
        contested = [findings_by_id[fid] for fid in sec.get("finding_ids", [])
                     if fid in findings_by_id and findings_by_id[fid].get("contradicts")]
        if contested and not _CONTRAST_RE.search(sec.get("text", "")):
            flag(idx, "contradiction", "sources disagree here but the text does not say so: "
                                       + "; ".join((f.get("contradiction_note") or f.get("claim", ""))[:120]
                                                   for f in contested[:2]))
    shingles = [_shingles(sec.get("text", "")) for sec in sections]
    for i in range(len(sections)):
        for j in range(i + 1, len(sections)):
            if not shingles[i] or not shingles[j]:
                continue
            if RESTATING_KINDS & {sections[i].get("kind"), sections[j].get("kind")}:
                continue
            overlap = len(shingles[i] & shingles[j]) / min(len(shingles[i]), len(shingles[j]))
            if overlap >= 0.2:
                flag(j, "repetition", f"repeats \"{sections[i]['heading']}\" ({overlap:.0%} overlap)")
    total = sum(words(sec.get("text", "")) for sec in sections)
    target = spec.target_words()
    if total < target * 0.6 or total > target * 1.5:
        flag(None, "length", f"{total} words vs about {target} asked")
    return {"issues": issues, "by_section": by_section, "words": total, "target_words": target}


async def support_check(llm: LLM, sections: List[Dict[str, Any]], findings_by_label: Dict[str, List[Dict[str, Any]]],
                        *, sample: int = 6) -> Dict[int, List[str]]:
    """One bounded call: do sampled cited sentences follow from findings?"""
    picked: List[Tuple[int, str, str]] = []
    for idx, sec in enumerate(sections):
        for sent in sentences(sec.get("text", "")):
            cited = LABEL_RE.findall(sent)
            if cited and _is_factual(sent):
                claims = [f.get("claim", "") for n in cited for f in findings_by_label.get(f"S{n}", [])][:4]
                if claims:
                    picked.append((idx, sent, " / ".join(c[:200] for c in claims)))
                break
        if len(picked) >= sample:
            break
    if not picked:
        return {}
    listing = "\n".join(f"{i + 1}. SENTENCE: {s}\n   FINDINGS: {c}" for i, (_x, s, c) in enumerate(picked))
    reply = await _call(llm, [
        {"role": "user", "content": "For each numbered sentence, is it supported by the findings listed with it? "
                                    'Return ONLY JSON: [{"n": 1, "supported": true, "why": "short"}]'},
        untrusted_context_message("sentences and findings", listing, header=HEADER_RESEARCH),
    ], max_tokens=500, temperature=0.0, timeout=90)
    verdicts = parse_json(reply)
    out: Dict[int, List[str]] = {}
    for v in verdicts if isinstance(verdicts, list) else []:
        if not isinstance(v, dict) or v.get("supported") is not False:
            continue
        try:
            idx, sent, _c = picked[int(v.get("n")) - 1]
        except (TypeError, ValueError, IndexError):
            continue
        out.setdefault(idx, []).append(f"not supported by its source: {sent[:160]} ({str(v.get('why') or '')[:120]})")
    return out


# ── 6. citations ──────────────────────────────────────────────────────────
def _year(source: Dict[str, Any]) -> str:
    m = re.search(r"\b(19|20)\d\d\b", str(source.get("published") or ""))
    return m.group(0) if m else ""


def _title(source: Dict[str, Any]) -> str:
    title = " ".join(str(source.get("title") or "").split())
    if not title:
        title = re.sub(r"^https?://(www\.)?", "", str(source.get("url") or "")).split("/")[0] or "Source"
    return title.replace("[", "(").replace("]", ")")[:140]


def _date(source: Dict[str, Any]) -> str:
    """Published date as given (YYYY-MM-DD / YYYY-MM), else year."""
    m = re.search(r"\b(?:19|20)\d\d-[01]\d(?:-[0-3]\d)?\b", str(source.get("published") or ""))
    return m.group(0) if m else _year(source)


def _site(source: Dict[str, Any]) -> str:
    return _host(str(source.get("url") or ""))[:RESEARCH_SOURCES_MAX_SITE_CHARS]


def _linkable(url: Any) -> bool:
    url = str(url or "")
    return url.startswith(("http://", "https://")) and not re.search(r"[\s<>()\[\]]", url)


def _ref_line(source: Dict[str, Any]) -> str:
    """Sources entry, linked title · site · date."""
    title = _title(source)
    url = str(source.get("url") or "")
    text = f"[{title}]({url})" if _linkable(url) else title
    parts = [text]
    site = _site(source)
    if site and site.lower() not in title.lower():
        parts.append(site)
    if source.get("kind") in ("library", "upload") and not url:
        parts.append("your Library")
    date = _date(source)
    if date:
        parts.append(date)
    return " · ".join(parts)


def expand_label_groups(markdown: str) -> str:
    def _expand(m: re.Match) -> str:
        nums = re.findall(r"\d+", m.group(1))
        return "".join(f"[S{n}]" for n in nums)
    return _GROUP_LABEL_RE.sub(_expand, markdown)


def render_citations(markdown: str, labels: Dict[str, Dict[str, Any]], style: str, *,
                     heading: str = "Sources") -> str:
    """``[S#]`` -> chosen citation style; unknown labels dropped."""
    markdown = expand_label_groups(str(markdown or ""))
    order: List[str] = []
    for n in LABEL_RE.findall(markdown):
        label = f"S{n}"
        if label in labels and label not in order:
            order.append(label)
    number = {label: i + 1 for i, label in enumerate(order)}

    def _sub(fn: Callable[[List[str]], str]) -> str:
        """Replace each adjacent-marker run with ``fn(known labels)``."""
        def repl(m: re.Match) -> str:
            known = list(dict.fromkeys(f"S{n}" for n in LABEL_RE.findall(m.group(0)) if f"S{n}" in number))
            return fn(known) if known else ""
        return re.sub(r"(?:[ \t]*\[S\d+\])+", repl, markdown)

    if style == "numbered":
        def _num(l: str) -> str:
            url = labels[l].get("url")
            return f"[[{number[l]}]]({url})" if _linkable(url) else f"[{number[l]}]"
        body = _sub(lambda ls: " " + "".join(_num(l) for l in ls))
        refs = [f"{number[l]}. {_ref_line(labels[l])}" for l in order]
        tail = f"\n\n## {heading}\n\n" + "\n".join(refs) if refs else ""
    elif style == "footnotes":
        body = _sub(lambda ls: "".join(f"[^{number[l]}]" for l in ls))
        refs = [f"[^{number[l]}]: {_ref_line(labels[l])}" for l in order]
        tail = "\n\n" + "\n".join(refs) if refs else ""
    elif style == "inline":
        def inline(l: str) -> str:
            year = _year(labels[l])
            return f"{_title(labels[l])}{', ' + year if year else ''}"
        body = _sub(lambda ls: " (" + "; ".join(inline(l) for l in ls) + ")")
        refs = [f"- {_ref_line(labels[l])}" for l in order]
        tail = f"\n\n## {heading}\n\n" + "\n".join(refs) if refs else ""
    elif style == "links":
        body = _render_links(markdown, labels, number)
        refs = [f"- {_ref_line(labels[l])}" for l in order]
        tail = f"\n\n## {heading}\n\n" + "\n".join(refs) if refs else ""
    else:
        body = _sub(lambda ls: "")
        refs = [f"- {_ref_line(labels[l])}" for l in order]
        tail = f"\n\n## {heading}\n\n" + "\n".join(refs) if refs else ""
    body = re.sub(r"[ \t]+([.,;:!?])", r"\1", body)
    return body.rstrip() + tail + "\n"


def _render_links(markdown: str, labels: Dict[str, Dict[str, Any]], number: Dict[str, int]) -> str:
    """Inline links: last words before marker -> first web source."""
    def _is_web(label: str) -> bool:
        return str(labels[label].get("url") or "").startswith(("http://", "https://"))

    out, pos = "", 0
    for m in re.finditer(r"(?:[ \t]*\[S\d+\])+", markdown):
        out += markdown[pos:m.start()]
        pos = m.end()
        known = list(dict.fromkeys(f"S{n}" for n in LABEL_RE.findall(m.group(0)) if f"S{n}" in number))
        if not known:
            continue
        anchor = next((l for l in known if _is_web(l)), None)
        if re.search(r"\|[ \t]*$", out):
            cells = [f"[{_site(labels[l]) or _title(labels[l])}]({labels[l]['url']})" if _is_web(l)
                     else _title(labels[l]) for l in known]
            out = out.rstrip(" \t") + " " + " ".join(cells)
            continue
        # Numbers stay whole; link never starts after number.
        tail = re.search(r"((?:[^\n\[\]()*_`|.!?;:]|(?<=\d)[.:,](?=\d))+?)([.!?;:,]?)$", out) if anchor else None
        starts = [w.start() for w in re.finditer(r"\S+", tail.group(1))] if tail else []
        if starts:
            phrase = tail.group(1)
            k = min(5, len(starts))
            tokens = phrase.split()
            while k < min(len(starts), 8) and (re.search(r"\d", tokens[-k - 1]) or not re.match(r"\w", tokens[-k])):
                k += 1
            cut = starts[-k]
            out = (out[:tail.start()] + phrase[:cut] + f"[{phrase[cut:].rstrip()}]({labels[anchor]['url']})"
                   + tail.group(2))
            rest = [l for l in known if l != anchor]
        else:
            rest = known
        extra = [f"[{_title(labels[l])}]({labels[l]['url']})" if _is_web(l) else _title(labels[l]) for l in rest]
        if extra:
            out += " (" + "; ".join(extra) + ")"
    return out + markdown[pos:]


# ── images ────────────────────────────────────────────────────────────────
_IMAGE_SKIP_EXT_RE = re.compile(r"\.(svg|ico|gif)(?:[?#].*)?$", re.I)


def clean_image_url(url: Any) -> Optional[str]:
    """Showable source image (https, no icons / logos / svg)."""
    from webexplorer.figures import junk_image_url
    from src.research.visual_report import _is_icon_or_logo_url
    value = str(url or "").strip()
    if (not value.lower().startswith("https://") or len(value) > RESEARCH_IMAGE_URL_MAX_CHARS
            or re.search(r"[\s<>\"'()\\]", value) or _IMAGE_SKIP_EXT_RE.search(value)
            or _is_icon_or_logo_url(value) or junk_image_url(value)):
        return None
    return value


def source_images(source: Dict[str, Any]) -> List[Dict[str, str]]:
    """Source image candidates, best first."""
    out: List[Dict[str, str]] = []
    seen: set = set()
    for item in list(source.get("images") or []) + [{"url": source.get("image"), "kind": "og"}]:
        if not isinstance(item, dict):
            continue
        url = clean_image_url(item.get("url"))
        if url and url not in seen:
            seen.add(url)
            kind = item.get("kind") if item.get("kind") in ("og", "inline") else "figure"
            out.append({"url": url, "kind": kind,
                        **{k: str(item.get(k) or "").strip() for k in ("caption", "alt", "title", "context")}})
    order = {"figure": 0, "inline": 1, "og": 2}
    return sorted(out, key=lambda c: order[c["kind"]])


def _host(url: str) -> str:
    m = re.match(r"^https?://(?:www\.)?([^/:?#]+)", str(url or ""), re.I)
    return m.group(1) if m else ""


def _md_plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\[\]()<>*_`\\|#!]", " ", str(text or ""))).strip()


def _image_block(source: Dict[str, Any], image: str, caption: str = "") -> str:
    title = _md_plain(_title(source)) or "Source image"
    caption = _md_plain(caption)
    page = str(source.get("url") or "")
    credit = f"[{_host(page) or title}]({page})" if page.startswith(("http://", "https://")) and \
        not re.search(r"[\s<>()\[\]]", page) else title
    line = f"{caption} ({credit})" if caption else credit
    return f"![{caption or title}]({image})\n\n*Image: {line}*"


IMAGE_GUIDANCE: Dict[str, str] = {
    "full_report": "Use images where they show what the text discusses (a chart of the figures, a photo of the "
                   "thing, a diagram of how it works): often one per body section, none where nothing fits.",
    "classic": "Like a magazine feature: images where they show what a section discusses, often one per themed "
               "section; none in the executive summary or the conclusion.",
    "literature_review": "Sparingly: a chart, table or diagram from a reviewed source when it carries evidence; no "
                         "decorative photos; none in the abstract or the conclusion.",
    "brief": "At most one or two images in the whole brief, only where one says more than a sentence.",
    "decision_memo": "Few: a chart that compares the options or a photo of an option, in the background or the "
                     "options; none in the recommendation.",
    "comparison_table": "Few: a photo or chart per option where it helps tell them apart; never inside the table.",
    "checklist": "Rarely: only a diagram or photo that shows how to do a step.",
    "faq": "An image only for an answer about how something looks or works.",
    "digest": "An image for an item when it shows the news itself (a chart, a product, a place).",
    "slide_outline": "Slides are visual: give most slides an image that shows the slide's point and keep the bullets "
                     "short when it does; the image goes above the 'Speaker notes:' line.",
}
IMAGE_SUBJECT_RULE = ("When the question is about how things look (design, visual style, art, architecture, places, "
                      "products, appearance), the images are the evidence: show many, with less text around them.")
IMAGE_MARKER_RE = re.compile(r"!\[([^\]\n]{0,300})\]\(\s*image:\s*([A-Za-z0-9_-]{1,32})\s*(?:\"[^\"\n]*\"\s*)?\)")


def image_guidance(spec: ResearchSpec) -> str:
    return IMAGE_GUIDANCE.get(spec.format, IMAGE_GUIDANCE["full_report"]) + " " + IMAGE_SUBJECT_RULE


def marker_ids(text: Any) -> List[str]:
    """Catalog ids named by image markers, in order."""
    return [m.group(2) for m in IMAGE_MARKER_RE.finditer(str(text or ""))]


def _quote(text: Any, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip().replace('"', "'")
    return f'"{text[:limit]}"' if text else ""


def catalog_line(entry: Dict[str, Any], label: str = "") -> str:
    """Writer catalog entry; page hints lower-trust."""
    head = f"- {entry['id']}" + (f" [{label}]" if label else "")
    hints = [f"page {k}: {_quote(entry.get(k))}" for k in ("caption", "alt", "title") if entry.get(k)]
    if entry.get("context"):
        hints.append(f"text near it: {_quote(entry['context'], 120)}")
    if entry.get("verified"):
        parts = [f"{head} {entry.get('kind') or 'image'} (seen by the image reader): {entry.get('shows') or '?'}"]
        if entry.get("text"):
            parts.append(f"text in it: {_quote(entry['text'], 120)}")
        if entry.get("quality") and entry["quality"] != "good":
            parts.append(f"quality {entry['quality']}")
        parts += hints
        line = " | ".join(parts)
        if entry.get("conflict"):
            line += " | the page text does not match what the image shows: trust the description"
        return line
    kind = {"og": "page share image", "inline": "article image"}.get(entry.get("kind"), "article figure")
    return " | ".join([f"{head} {kind} (NOT seen: page text only, lower confidence)"] + (hints or ["no page text"]))


def section_catalog(entries: List[Dict[str, Any]], section: Dict[str, Any],
                    findings_by_id: Dict[str, Dict[str, Any]], used: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Section's image catalog: unused, own sources first."""
    own = {(findings_by_id.get(fid) or {}).get("source_id") for fid in section.get("finding_ids") or []}
    used = set(used)
    free = [e for e in entries if e["id"] not in used]
    return ([e for e in free if e.get("source_id") in own]
            + [e for e in free if e.get("source_id") not in own])[:RESEARCH_IMAGE_CATALOG_PROMPT_MAX]


def catalog_text(entries: List[Dict[str, Any]], labels: Dict[str, Dict[str, Any]]) -> str:
    label_of = {v.get("id"): k for k, v in labels.items()}
    return "\n".join(catalog_line(e, label_of.get(e.get("source_id"), "")) for e in entries)


def resolve_images(sections: List[Dict[str, Any]], entries: List[Dict[str, Any]], *,
                   limit: int = RESEARCH_DRAFT_IMAGES_MAX) -> List[str]:
    """Image markers -> image blocks; edits ``sections``, returns used names."""
    by_id = {e["id"]: e for e in entries}
    used: List[str] = []
    for sec in sections:
        text = str(sec.get("text") or "")
        if "image:" not in text:
            continue
        out: List[str] = []
        pics: List[str] = []
        notes_at: Optional[int] = None
        for block in text.split("\n\n"):
            found: List[str] = []

            def repl(m: "re.Match[str]") -> str:
                e = by_id.get(m.group(2))
                if e and e["name"] not in used and len(used) < limit:
                    used.append(e["name"])
                    caption = m.group(1).strip() or e.get("caption") or e.get("shows") or e.get("alt") or ""
                    found.append(_image_block(e.get("source") or {}, e["url"], caption))
                return ""

            rest = IMAGE_MARKER_RE.sub(repl, block)
            if rest.strip() and notes_at is None and re.match(r"\s*\**speaker notes", rest, re.I):
                notes_at = len(out)
            if rest.strip():
                out.append(re.sub(r"[ \t]+\n", "\n", rest).strip("\n"))
            if notes_at is not None:
                pics.extend(found)
            else:
                out.extend(found)
        if pics:
            out[notes_at:notes_at] = pics
        sec["text"] = "\n\n".join(b for b in out if b.strip())
    return used


def remote_catalog(sources: List[Dict[str, Any]], cited: Dict[str, int]) -> List[Dict[str, Any]]:
    """No stored-copy hook: remote URLs, unseen, no network."""
    from src.research import images as research_images
    return research_images.rank_catalog(
        [research_images.catalog_entry(c, c["url"], c["url"], None, i)
         for i, c in enumerate(research_images.candidates(sources, cited))], cited)


def numeric_findings(findings: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [f for f in active(findings) if has_measure(f.get("claim"))]


def charts_offered(spec: ResearchSpec, findings: Sequence[Dict[str, Any]]) -> bool:
    """Offer charts when on, format allows, findings have figures."""
    return (getattr(spec, "charts", "auto") != "off" and spec.format in RESEARCH_CHART_FORMATS
            and len(numeric_findings(findings)) >= RESEARCH_CHART_MIN_NUMERIC_FINDINGS)


def findings_by_label(findings: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """[S#] -> findings behind it (own + support labels)."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for f in findings:
        for label in [f.get("label")] + list(f.get("support_labels") or []):
            if label:
                out.setdefault(label, []).append(f)
    return out


# ── html ──────────────────────────────────────────────────────────────────
_CHECK_ITEM_RE = re.compile(r"<li>\s*(?:<p>)?\s*\[([ xX])\]\s*")
_BLOCK_GAP_RE = re.compile(r"\n+(?=</?(?:h[1-6]|p|pre|ul|ol|li|table|thead|tbody|tfoot|tr|th|td|blockquote|figure|"
                           r"figcaption|hr|div|dl|dt|dd)\b)", re.I)


def draft_html(markdown: str, fmt: str = "full_report",
               outline: Optional[List[Dict[str, Any]]] = None) -> str:
    """Markdown -> sanitized rich-text HTML, https images kept."""
    from src.research.visual_report import _md_to_html
    from src.research import cards as research_cards
    html = research_cards.tidy_html(_md_to_html(research_cards.cards_markdown(str(markdown or ""))))

    def _mark_list(match: re.Match) -> str:
        block = match.group(0)
        if not _CHECK_ITEM_RE.search(block):
            return block
        block = block.replace("<ul>", '<ul class="rich-checklist">', 1)
        return _CHECK_ITEM_RE.sub(lambda m: '<li data-checked="{0}" aria-checked="{0}">'.format(
            "true" if m.group(1).lower() == "x" else "false"), block)
    html = re.sub(r"<ul>.*?</ul>", _mark_list, html, flags=re.S)
    from src.research.doc_look import decorate
    html = decorate(html, outline)
    return _BLOCK_GAP_RE.sub("", html).strip()


# ── assembly helpers ──────────────────────────────────────────────────────
def section_budgets(sections: List[Dict[str, Any]], total: int) -> List[int]:
    """Words per section: ``total`` by weight (or PART_WEIGHTS, else 1), min 60."""
    weights = [float(sec.get("weight") or PART_WEIGHTS.get(sec.get("kind") or "", 1.0)) for sec in sections]
    whole = sum(weights) or 1.0
    return [max(60, int(total * w / whole)) for w in weights]


def meta_line(findings: List[Dict[str, Any]], labels: Dict[str, Dict[str, Any]]) -> str:
    """Summary line under classic report title: what draft rests on."""
    topics = len({(f.get("topic") or "general").lower() for f in findings})
    return (f"**Sources:** {len(labels)} · **Findings:** {len(findings)} · "
            f"**Topics:** {topics}")


_CLASS_WORDS = {
    "primary": "primary sources", "academic": "academic papers", "news": "news reports",
    "secondary": "secondary analyses", "commercial_vendor": "vendor pages", "forum": "forum posts",
    "own_document": "documents from your Library", "ai_slop": "machine-written pages", "unknown": "other pages",
}
_SOURCES_WHERE = {"web": "web search", "library": "your Library", "both": "web search and your Library"}
_SINGULAR = {"sources": "source", "findings": "finding", "papers": "paper", "reports": "report", "pages": "page",
             "analyses": "analysis", "posts": "post", "documents": "document"}


def _count(n: int, plural: str) -> str:
    """"1 news report" / "3 news reports"."""
    if n != 1:
        return f"{n} {plural}"
    head, _sp, last = plural.rpartition(" ")
    first, _sp2, rest = plural.partition(" ")
    if first in _SINGULAR:
        return f"1 {_SINGULAR[first]} {rest}".rstrip()
    return f"1 {(head + ' ') if head else ''}{_SINGULAR.get(last, last)}"


def write_method(spec: ResearchSpec, findings: List[Dict[str, Any]], labels: Dict[str, Dict[str, Any]],
                 sources: List[Dict[str, Any]]) -> str:
    """Literature review Method section from data, no model."""
    used = list(labels.values())
    counts: Dict[str, int] = {}
    for src in used:
        key = src.get("source_class") or "unknown"
        counts[key] = counts.get(key, 0) + 1
    kinds = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    kinds_text = ", ".join(_count(n, _CLASS_WORDS.get(k, k.replace('_', ' '))) for k, n in kinds)
    lines = [f"This review draws on **{_count(len(used), 'sources')}** found by "
             f"{_SOURCES_WHERE.get(spec.sources, 'web search')}" + (f": {kinds_text}." if kinds_text else ".")]
    years = sorted(y for y in (_year(src) for src in used) if y)
    if years:
        lines.append(f"Their publication dates run from {years[0]} to {years[-1]}." if years[0] != years[-1]
                     else f"They were published in {years[0]}.")
    verified = sum(1 for f in findings if f.get("quote_verified"))
    disputed = sum(1 for f in findings if f.get("contradicts"))
    weak = sum(1 for f in findings if f.get("confidence") is not None and f["confidence"] < LOW_CONFIDENCE)
    lines.append(f"From them, **{_count(len(findings), 'findings')}** were extracted and checked against the "
                 f"source text ({verified} with a verified quote); {disputed} "
                 f"{'is' if disputed == 1 else 'are'} disputed between sources and {weak} "
                 f"{'rests' if weak == 1 else 'rest'} on weak evidence.")
    left_out = sum(1 for src in sources if src.get("included") is False)
    excluded = ", ".join(_CLASS_WORDS.get(c, c) for c in spec.source_policy.exclude)
    if left_out or excluded:
        lines.append(f"{left_out} further source{'s were' if left_out != 1 else ' was'} left out"
                     + (f" by the source policy (excluded: {excluded}) or by hand." if excluded else " by hand."))
    return " ".join(lines)


# ── the whole draft ───────────────────────────────────────────────────────
def progress_line(verb: str, n: int, total: int, heading: str) -> str:
    """"Writing 12 of 43: <heading>" ("Writing <heading>" if single)."""
    return f"{verb} {n} of {total}: {heading}" if total > 1 else f"{verb} {heading}"


async def write_draft(llm: LLM, question: str, spec: ResearchSpec, findings: List[Dict[str, Any]],
                      sources: List[Dict[str, Any]], *, feedback: str = "", untrusted_feedback: str = "",
                      personal_text: str = "", emit: Emit = None,
                      outline: Optional[List[Dict[str, Any]]] = None, owner: Optional[str] = None,
                      images: Any = None) -> Dict[str, Any]:
    """Findings + sources -> {markdown, raw_markdown, outline, check_report,
    finding_ids, labels, resolved, agent_choice}.
    """
    def _emit(phase: str, **kw: Any) -> None:
        if emit:
            try:
                emit(phase=phase, **kw)
            except Exception:
                logger.debug("research emit failed", exc_info=True)

    use = usable_findings(findings, sources)
    labels = assign_labels(use, sources)
    by_id = {f.get("id"): f for f in use}
    source_by_id = {src.get("id"): src for src in sources}
    for f in use:
        if not f.get("source_date") and f.get("source_id") in source_by_id:
            f["source_date"] = _date(source_by_id[f["source_id"]])
    requested = spec
    if spec.auto_fields():
        _emit("outline", message="Choosing the report's shape from the findings")
    spec, agent_choice = await resolve_auto(llm, question, spec, use)
    meta: Dict[str, Any] = {}
    if outline is None:
        _emit("outline", message=f"Planning sections from {len(use)} findings")
        outline = await build_outline(llm, question, spec, use, feedback=feedback,
                                      section_count=int((agent_choice.get("chosen") or {}).get("sections") or 0),
                                      meta=meta)
    else:
        outline = [dict(sec, finding_ids=[fid for fid in sec.get("finding_ids", []) if fid in by_id])
                   for sec in outline]
    body_sections = [sec for sec in outline if sec.get("finding_ids")] or outline
    budget_total = spec.target_words()
    personal_on = bool(personal_text.strip()) and spec.personal_context.enabled
    per_section = max(60, int(budget_total * (0.9 if personal_on else 1.0) / max(1, len(body_sections))))
    budgets = section_budgets(body_sections, int(budget_total * (0.9 if personal_on else 1.0)))
    plan = [sec["heading"] for sec in body_sections]

    catalog: List[Dict[str, Any]] = []
    if spec.format in RESEARCH_IMAGE_FORMATS:
        cited: Dict[str, int] = {}
        for f in use:
            if f.get("source_id"):
                cited[f["source_id"]] = cited.get(f["source_id"], 0) + 1
        try:
            catalog = (await images.catalog(sources, cited, _emit) if images is not None
                       else remote_catalog(sources, cited))
        except Exception:
            logger.warning("research images: the catalog failed; the draft has none", exc_info=True)
            catalog = []
    used_ids: List[str] = []

    sections: List[Dict[str, Any]] = []
    missing: List[str] = []
    n_body = len(body_sections)
    for i, sec in enumerate(body_sections):
        fs = [by_id[fid] for fid in sec.get("finding_ids", []) if fid in by_id]
        n_parts = part_count(budgets[i], len(fs))
        _emit("write", message=progress_line("Writing", i + 1, n_body, sec["heading"])
              + (f" ({n_parts} parts)" if n_parts > 1 else ""), section=i + 1, sections=n_body)
        offers: List[str] = []

        def _offer(sec=sec) -> str:
            text = catalog_text(section_catalog(catalog, sec, by_id, used_ids), labels) if catalog else ""
            offers.append(text)
            return text
        out = await write_section_full(llm, question, spec, dict(sec, plan=plan), fs, budget=budgets[i],
                                       offer=_offer, on_text=lambda t: used_ids.extend(marker_ids(t)),
                                       feedback=feedback, untrusted_feedback=untrusted_feedback)
        if out["text"]:
            sections.append({"heading": sec["heading"], "text": out["text"],
                             "finding_ids": sec.get("finding_ids", []),
                             "plan": plan, "budget": budgets[i],
                             "image_catalog": offers[0] if offers else "",
                             **({"parts": out["parts"]} if out["parts"] else {}),
                             **{k: sec[k] for k in ("kind", "rule") if sec.get(k)}})
        else:
            missing.append(sec["heading"])

    if personal_on:
        _emit("write", message="Writing what this means for you")
        key = sorted(use, key=lambda f: -(f.get("confidence") or 0))[:12]
        text = await write_personal_section(llm, question, spec, personal_text, key,
                                            budget=min(RESEARCH_SECTION_WORDS, max(120, int(budget_total * 0.1))))
        if text:
            sections.append({"heading": "What this means for you", "text": text, "finding_ids": [],
                             "personal": True})
        else:
            missing.append("What this means for you")

    check_report: Dict[str, Any] = {"issues": [], "revised_sections": []}
    if spec.depth == "full" and sections:
        _emit("check", message="Checking citations, repetition and length")
        report = await asyncio.to_thread(check_draft, sections, spec, by_id, labels)
        for idx, msgs in (await support_check(llm, sections, findings_by_label(use))).items():
            report["by_section"].setdefault(idx, []).extend(msgs)
            report["issues"].extend({"kind": "unsupported", "section": sections[idx]["heading"], "message": m}
                                    for m in msgs)
        revised = []
        to_revise = [(idx, msgs) for idx, msgs in sorted(report["by_section"].items())
                     if not sections[idx].get("personal")]
        for n_done, (idx, msgs) in enumerate(to_revise):
            sec = sections[idx]
            fs = [by_id[fid] for fid in sec.get("finding_ids", []) if fid in by_id]
            _emit("check", message=progress_line("Revising", n_done + 1, len(to_revise), sec["heading"]))
            out = await write_section_full(llm, question, spec, sec, fs, budget=sec.get("budget") or per_section,
                                           feedback=feedback, untrusted_feedback=untrusted_feedback, issues=msgs,
                                           previous=sec["text"])
            if out["text"]:
                sec["text"] = out["text"]
                if out["parts"]:
                    sec["parts"] = out["parts"]
                revised.append(sec["heading"])
        if revised:
            report = await asyncio.to_thread(check_draft, sections, spec, by_id, labels)
        check_report = {"issues": report["issues"], "revised_sections": revised,
                        "words": report["words"], "target_words": report["target_words"]}
    elif sections:
        total = sum(words(s["text"]) for s in sections)
        check_report = {"issues": [], "revised_sections": [], "words": total,
                        "target_words": spec.target_words(), "skipped": f"depth {spec.depth}"}

    check_report["unsupported"] = sum(1 for i in check_report.get("issues") or [] if i.get("kind") == "unsupported")
    if missing:
        check_report["missing_sections"] = missing
    from src.research.quality import review_draft
    check_report["quality"] = await review_draft(llm, question, spec, sections, by_id, labels, budget=per_section,
                                                 feedback=feedback, untrusted_feedback=untrusted_feedback,
                                                 owner=owner, emit=_emit)
    by_label = findings_by_label(use)
    from src.research import cards as research_cards, charts as research_charts
    card_report = {"cards": 0, "stats_dropped": 0, "quotes_dropped": 0}
    for sec in sections:
        if "```" in str(sec.get("text") or ""):
            sec["text"], rep = research_cards.check_cards(sec["text"], by_label)
            for k, v in rep.items():
                card_report[k] += v
    if card_report["cards"]:
        check_report["cards"] = card_report
    store = getattr(images, "store_chart", None) if images is not None else None
    try:
        charts = await research_charts.resolve_charts(
            sections, by_label, labels, store=store, enabled=getattr(spec, "charts", "auto") != "off",
            limit=RESEARCH_DRAFT_CHARTS_MAX)
    except Exception:
        logger.warning("research charts failed; their blocks are left out", exc_info=True)
        for sec in sections:
            sec["text"] = research_charts.strip_charts(sec.get("text") or "")
        charts = None
    if charts and charts["charts"]:
        check_report["charts"] = charts
    if spec.format == "literature_review" and sections and not any(s.get("generated") for s in sections):
        method = {"heading": "Method", "purpose": "How the sources were found and used", "kind": "note",
                  "finding_ids": []}
        sections.insert(1 if sections[0].get("kind") == "lead" else 0,
                        dict(method, text=write_method(spec, use, labels, sources), generated=True))
        if not any(sec.get("heading") == "Method" for sec in outline):
            outline = list(outline)
            outline.insert(1 if outline and outline[0].get("kind") == "lead" else 0, method)
    used_names = resolve_images(sections, catalog,
                                limit=getattr(images, "limit", None) or RESEARCH_DRAFT_IMAGES_MAX)
    if images is not None and catalog:
        try:
            await images.placed(catalog, used_names)
        except Exception:
            logger.warning("research images: alternates not recorded", exc_info=True)
    if used_names:
        check_report["images"] = {"catalog": len(catalog), "placed": len(used_names),
                                  "seen": sum(1 for e in catalog if e.get("verified"))}
    raw = "\n\n".join(f"## {s['heading']}\n\n{s['text']}" for s in sections)
    title = meta.get("title") or question_title(question)
    if not raw.strip():
        raw = "No findings were usable for this draft." if not use else "The writer returned nothing."
    else:
        head = f"# {title}\n\n"
        if spec.format in RESEARCH_META_FORMATS and use:
            head += meta_line(use, labels) + "\n\n"
        raw = head + raw
    markdown = await asyncio.to_thread(render_citations, raw, labels, spec.citation_style,
                                       heading="References" if spec.format == "literature_review" else "Sources")
    resolved = {"format": spec.format, "style": spec.resolved_style, "length": spec.length,
                "requested": {k: getattr(requested, k) for k in ("format", "style", "length")}}
    return {"markdown": markdown, "raw_markdown": raw, "outline": outline, "check_report": check_report,
            "empty": not sections,
            "resolved": resolved, "agent_choice": agent_choice, "title": title,
            "finding_ids": [f.get("id") for f in use],
            "labels": {k: {"id": v.get("id"), "title": v.get("title"), "url": v.get("url")}
                       for k, v in labels.items()}}
