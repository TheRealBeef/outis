"""Agent loop web search: call signatures, follow-up queries, answers from search evidence."""

import json
import re
import shlex
import hashlib
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set
from urllib.parse import parse_qsl, urlparse
from src.models.text_helpers import strip_closed_think_blocks
from src.models.think_tags import mask_code_tags, unmask
from src.trust.policy import WEB_TOOL_NAMES
from src.trust.capabilities import tool_result_is_successful
from src.tools.types import ToolBlock
from src.tools.parsing import strip_tool_blocks
from src.agent.loop_common import (
    _STREAMED_TOOL_MARKUP_START_RE, _is_plain_user_message, _message_content_text, _resolved_tool_event_name,
)
from src.agent.loop_reply_text import _is_tool_preamble


def _detect_runaway_call(call_freq, threshold=15):
    """Tool name of call signature repeated >= ``threshold`` times, else ``None``."""
    sig = next((s for s, n in call_freq.items() if n >= threshold), None)
    return sig.split(":", 1)[0] if sig else None


def _tool_result_signature(tool_result_records: list[dict]) -> str:
    """Bounded fingerprint of tool batch's observable result (commands excluded)."""
    parts = set()
    for record in tool_result_records or []:
        if not isinstance(record, dict):
            continue
        result = record.get("result")
        if not isinstance(result, dict):
            result = {"value": result}
        observed = {
            "tool": str(record.get("tool_name") or ""),
            "output": result.get("output")
            or result.get("stdout")
            or result.get("results")
            or result.get("content")
            or result.get("response")
            or result.get("error")
            or "",
            "status": result.get("status"),
            "exit_code": result.get("exit_code"),
        }
        parts.add(json.dumps(observed, sort_keys=True, default=str)[:1600])
    return "|".join(sorted(parts))


def _tool_call_signature(tool_type: str, content: str) -> str:
    """Stable signature for one exact tool invocation."""

    normalized = str(content or "").strip()
    try:
        parsed = json.loads(normalized)
    except (TypeError, ValueError, json.JSONDecodeError):
        normalized = re.sub(r"\s+", " ", normalized)
    else:
        if isinstance(parsed, (dict, list)):
            normalized = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(normalized.encode("utf-8", errors="replace")).hexdigest()
    return f"{str(tool_type or '').strip().lower()}:{digest}"


_WEB_PAGINATION_QUERY_KEYS = {
    "after",
    "before",
    "cursor",
    "limit",
    "next",
    "offset",
    "page",
    "page_size",
    "per_page",
    "skip",
    "start",
    "token",
}


def _web_fetch_pagination_signature(tool_result_record: dict) -> str:
    """Source signature for repeated paginated web_fetch calls."""
    if not isinstance(tool_result_record, dict):
        return ""
    if tool_result_record.get("tool_name") != "web_fetch":
        return ""
    if not tool_result_is_successful(tool_result_record.get("result") or {}):
        return ""

    content = str(tool_result_record.get("content") or "").strip()
    url = ""
    try:
        parsed_content = json.loads(content)
        if isinstance(parsed_content, dict):
            url = str(parsed_content.get("url") or "").strip()
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    if not url:
        url = content.splitlines()[0].strip()

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""

    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    if not any(key.lower() in _WEB_PAGINATION_QUERY_KEYS for key, _ in query_pairs):
        return ""

    stable_pairs = sorted(
        (key.lower(), value)
        for key, value in query_pairs
        if key.lower() not in _WEB_PAGINATION_QUERY_KEYS
    )
    return json.dumps(
        {
            "host": parsed.netloc.lower(),
            "path": parsed.path.rstrip("/") or "/",
            "query": stable_pairs,
        },
        sort_keys=True,
    )


_WEB_SEARCH_QUERY_STOPWORDS = {
    "a", "an", "and", "for", "from", "in", "is", "of", "on", "or",
    "the", "to", "version", "what", "which", "with",
    "can", "could", "would", "will", "you", "it", "that", "this", "up",
}


_WEB_SEARCH_QUERY_FILLER_RE = re.compile(
    r"\b(?:please|pls|quick|quickly|short|briefly|brief|answer|explain|"
    r"explanation|tell|me|give|look|lookup|search|find|online|web|"
    r"google|links?|sources?|official|scientific|reliable)\b",
    re.IGNORECASE,
)


def _web_search_meaningful_words(value: str) -> set[str]:
    return {
        word
        for word in re.findall(r"[a-z0-9]+", str(value or "").lower())
        if len(word) > 2
        and word not in _WEB_SEARCH_QUERY_STOPWORDS
        and not _WEB_SEARCH_QUERY_FILLER_RE.fullmatch(word)
    }


def _web_search_query_from_user_text(user_text: str) -> str:
    """Conservative search query from user's real topic."""
    text = str(user_text or "")
    text = re.sub(r"https?://\S+", " ", text)
    if ":" in text:
        prefix, suffix = text.rsplit(":", 1)
        if re.search(r"\b(?:look|search|lookup|answer|source|links?|web|online)\b", prefix, re.IGNORECASE):
            text = suffix
    text = re.sub(
        r"\b(?:answer\s+with\s+\d+\s+(?:source\s+)?links?|with\s+\d+\s+(?:source\s+)?links?|"
        r"include\s+\d+\s+(?:source\s+)?links?|cite\s+\d+\s+sources?)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\b(?:use|prefer|check|from)\s+([a-z0-9][a-z0-9 .&'/-]{0,48}?)\s+"
        r"(?:if\s+possible|where\s+possible|if\s+you\s+can)\b",
        r"\1",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\b(?:if\s+possible|where\s+possible|if\s+you\s+can)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"[^\w\s./$€¥%'-]+", " ", text)
    text = _WEB_SEARCH_QUERY_FILLER_RE.sub(" ", text)
    text = re.sub(r"\b(?:whats|what's)\b", "what is", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" ,.;:")
    if re.match(r"\b(?:who|when|where|which|what|why|how)\b", text, re.IGNORECASE):
        words = text.split()
        return " ".join(words[:12]) if len(words) > 12 else text
    text = re.sub(
        r"\b(?:what\s+is|what\s+are|why\s+does|why\s+do|why\s+is|how\s+does|how\s+do|how\s+is|"
        r"can\s+you|could\s+you|i\s+want\s+to\s+know)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = " ".join(
        word
        for word in text.split()
        if word.lower() not in _WEB_SEARCH_QUERY_STOPWORDS
    )
    text = re.sub(r"\s+", " ", text).strip(" ,.;:")
    if not text:
        return str(user_text or "").strip()
    words = text.split()
    if len(words) > 12:
        text = " ".join(words[:12])
    return text


def _web_search_query_has_topic(text: str) -> bool:
    return bool(_web_search_meaningful_words(text))


def _web_search_query_is_actionable(query: str) -> bool:
    """True when model already supplied usable query."""
    value = str(query or "").strip()
    if not value:
        return False
    if _is_generic_web_search_followup(value):
        return False
    return len(_web_search_meaningful_words(value)) >= 2


def _has_recent_web_tool_context(messages: List[Dict], *, max_messages: int = 6,
                                 names: Iterable[str] = WEB_TOOL_NAMES) -> bool:
    """True when latest turn follows recent tool output from ``names`` (default public web)."""
    seen_latest_user = False
    checked = 0
    for message in reversed(messages or []):
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        if role == "user" and not seen_latest_user:
            seen_latest_user = True
            continue
        if not seen_latest_user:
            continue
        checked += 1
        if checked > max_messages:
            break
        metadata = message.get("metadata")
        if isinstance(metadata, dict):
            raw_events = metadata.get("tool_events")
            if isinstance(raw_events, list):
                for event in raw_events:
                    if (
                        isinstance(event, dict)
                        and _resolved_tool_event_name(event) in names
                    ):
                        return True
        text = _message_content_text(message)
        if names is WEB_TOOL_NAMES and re.search(
                r"\b(?:web_search|web_fetch|WEB SEARCH RESULTS|FETCHED PAGE CONTENT)\b", text):
            return True
    return False


def _is_generic_web_search_followup(text: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return False
    return not _web_search_query_has_topic(value)


def _has_answer_before_request(messages: List[Dict]) -> bool:
    """Assistant answer with text precedes latest direct user message."""
    msgs = [m for m in (messages or []) if isinstance(m, dict)]
    last = next((i for i in range(len(msgs) - 1, -1, -1) if _is_plain_user_message(msgs[i])), None)
    return last is not None and any(
        m.get("role") == "assistant" and _message_content_text(m).strip()
        for m in msgs[:last]
    )


def _web_query_from_args(raw: Any) -> str:
    """Query string from web_search arguments (JSON or raw)."""
    if isinstance(raw, dict):
        return str(raw.get("query") or raw.get("q") or "").strip()
    text = str(raw or "").strip()
    if text.startswith("{"):
        try:
            return _web_query_from_args(json.loads(text))
        except (TypeError, ValueError):
            return ""
    return text


def _prior_web_search_queries(messages: List[Dict], *, max_messages: int = 6) -> list[str]:
    """Model's own web_search queries from recent turns before latest user message, oldest first."""
    found: list[str] = []
    seen_latest_user = False
    checked = 0
    for message in reversed(messages or []):
        if not isinstance(message, dict):
            continue
        if message.get("role") == "user" and not seen_latest_user:
            seen_latest_user = True
            continue
        if not seen_latest_user:
            continue
        checked += 1
        if checked > max_messages:
            break
        metadata = message.get("metadata")
        events = metadata.get("tool_events") if isinstance(metadata, dict) else None
        for event in reversed(events if isinstance(events, list) else []):
            if isinstance(event, dict) and _resolved_tool_event_name(event) == "web_search":
                found.append(_web_query_from_args(event.get("command")))
        for call in reversed(message.get("tool_calls") or []):
            fn = (call or {}).get("function") if isinstance(call, dict) else None
            if isinstance(fn, dict) and fn.get("name") == "web_search":
                found.append(_web_query_from_args(fn.get("arguments")))
    return list(dict.fromkeys(q[:200] for q in reversed(found) if q))


def _web_evidence_text(last_user: str, queries: Sequence[str]) -> str:
    """Web evidence subject = raw user message + model's own web_search queries."""
    latest = str(last_user or "").strip()
    extra = [q for q in dict.fromkeys(str(q or "").strip() for q in queries or ()) if q and q != latest]
    return " ".join([latest] + extra).strip()


def _web_followup_context_directive(messages: List[Dict], last_user: str) -> str:
    """Turn note after a web turn: earlier queries, request and answer; the model judges relevance."""
    latest = str(last_user or "").strip()
    queries = _prior_web_search_queries(messages)
    prior_user = ""
    skipped = False
    for msg in reversed(messages or []):
        if not _is_plain_user_message(msg):
            continue
        text = _message_content_text(msg).strip()
        if not skipped:
            skipped = True
            continue
        prior_user = re.sub(r"\s+", " ", text)[:300]
        break

    prior_answer = ""
    for msg in reversed(messages or []):
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        metadata = msg.get("metadata")
        if isinstance(metadata, dict) and metadata.get("trusted") is False:
            continue
        text = strip_closed_think_blocks(strip_tool_blocks(_message_content_text(msg))).strip()
        if not text or _looks_like_web_source_dump(text) or _is_tool_preamble(text):
            continue
        prior_answer = re.sub(r"\s+", " ", text).strip()
        if len(prior_answer) > 420:
            prior_answer = prior_answer[:420].rsplit(" ", 1)[0].rstrip(" ,.;:") + "..."
        break

    parts = ["A recent turn in this chat ran a public web lookup."]
    if queries:
        parts.append("Earlier web_search queries: " + "; ".join(queries[-4:]) + ".")
    if prior_user:
        parts.append(f"Earlier request: {prior_user}")
    if prior_answer:
        parts.append(f"Prior answer context: {prior_answer}")
    if latest:
        parts.append(f"Current message: {latest}")
    parts.append(
        "If the current message follows up on that lookup, carry its subject into your "
        "web_search/web_fetch queries; never search a bare follow-up alone."
    )
    return "\n".join(parts)


def _should_emit_buffered_qwen_round(
    *,
    odysseus_finetune: bool,
    tool_router: bool,
    has_tools: bool,
    text: str,
    streamed_live: bool = False,
) -> bool:
    """Replay buffered Qwen round once parsing proves it final prose."""

    return bool(
        (odysseus_finetune or tool_router)
        and not has_tools
        and text
        and not streamed_live
    )


_QWEN_PRIVATE_PREFIXES = (
    "thinking:",
    "thinking process:",
    "the user ",
    "user wants",
    "we need ",
    "i need ",
    "i should ",
    "i will ",
    "i'll ",
    "i am going ",
    "let me think",
    "let me analyze",
    "let me check",
    "let me review",
)


def _incremental_qwen_visible_text(text: str) -> str:
    """Buffered tool-router stream to safe user-facing prose."""

    raw = str(text or "")
    if not raw:
        return ""
    masked = mask_code_tags(raw)
    close_matches = list(re.finditer(r"</think>", masked, re.IGNORECASE))
    if close_matches:
        return unmask(masked[close_matches[-1].end():]).lstrip()
    stripped = raw.lstrip()
    lowered = stripped.lower()
    if not lowered:
        return ""
    if lowered.startswith("<think") or any(
        prefix.startswith(lowered) or lowered.startswith(prefix)
        for prefix in _QWEN_PRIVATE_PREFIXES
    ):
        return ""
    if _STREAMED_TOOL_MARKUP_START_RE.search(raw):
        return ""
    return raw


def _web_search_query_from_block(block: ToolBlock) -> str:
    """User-facing query from web_search block."""
    raw = (block.content or "").strip()
    if raw.startswith("{"):
        try:
            args = json.loads(raw)
            if isinstance(args, dict):
                return str(args.get("query") or args.get("q") or raw).strip()
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return raw


def _normalize_native_tool_shell_wrapper(block: ToolBlock, user_text: str = "") -> ToolBlock:
    """Repair native tool name emitted as shell command."""
    if block.tool_type != "bash":
        return block
    raw = str(block.content or "").strip()
    if not raw or "\n" in raw or re.search(r"(?:&&|\|\||[;|<>`])", raw):
        return block
    try:
        parts = shlex.split(raw)
    except ValueError:
        return block
    if len(parts) < 2 or parts[0] != "web_fetch":
        return block
    url = parts[1].strip()
    if not url.lower().startswith(("http://", "https://")):
        return block
    # Query from model's own command only, never user message.
    query = " ".join(parts[2:]).strip()
    args = {"url": url}
    if query:
        args["query"] = query
    return type(block)(parts[0], json.dumps(args, ensure_ascii=False))


def _web_search_queries_overlap(left: str, right: str) -> bool:
    """Only true duplicate web searches within one turn."""
    def words(value: str) -> list[str]:
        return [
            word for word in re.findall(r"[a-z0-9]+", (value or "").lower())
            if word not in _WEB_SEARCH_QUERY_STOPWORDS and len(word) > 1
        ]

    left_words = words(left)
    right_words = words(right)
    if not left_words or not right_words:
        return False

    left_norm = " ".join(left_words)
    right_norm = " ".join(right_words)
    if left_norm == right_norm:
        return True

    left_set = set(left_words)
    right_set = set(right_words)

    left_numbers = {word for word in left_set if word.isdigit()}
    right_numbers = {word for word in right_set if word.isdigit()}
    if left_numbers and right_numbers and left_numbers != right_numbers:
        return False
    qualifier_words = {"com", "org", "net", "gov", "edu", "io", "www"}
    left_core = {
        word for word in left_set
        if not word.isdigit() and word not in qualifier_words
    }
    right_core = {
        word for word in right_set
        if not word.isdigit() and word not in qualifier_words
    }
    core_shared = left_core & right_core
    if (
        len(core_shared) >= 3
        and (left_core <= right_core or right_core <= left_core)
    ):
        return True

    shared = left_set & right_set
    union = left_set | right_set
    if not shared or not union:
        return False

    symmetric_diff = left_set ^ right_set
    if (
        len(shared) >= 2
        and len(symmetric_diff) <= 1
        and (left_norm in right_norm or right_norm in left_norm)
    ):
        return True

    jaccard = len(shared) / len(union)
    return jaccard >= 0.85


def _web_search_is_coordinate_query(user_text: str) -> bool:
    return bool(re.search(
        r"\b(?:coordinates?|co-?ordinates?|lat(?:itude)?|lon(?:gitude)?|gps)\b",
        str(user_text or ""),
        re.IGNORECASE,
    ))


def _web_search_coordinate_answer_from_text(user_text: str, text: str) -> str:
    if not _web_search_is_coordinate_query(user_text):
        return ""
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw:
        return ""
    subject = _web_search_query_from_user_text(user_text)
    subject = re.sub(
        r"\b(?:where|what|coordinates?|co-?ordinates?|lat(?:itude)?|lon(?:gitude)?|gps|official|exact|uk)\b",
        " ",
        subject,
        flags=re.IGNORECASE,
    )
    subject = re.sub(r"\s+", " ", subject).strip(" ,.;:") or "That location"
    if subject and subject != "That location":
        subject = subject[0].upper() + subject[1:]
    patterns = [
        r"latitude(?:\s+and\s+longitude)?(?:\s+is|:)?\s*([+-]?\d{1,2}(?:\.\d+)?(?:\s*°)?(?:\s*[NS])?)\s*(?:,|and|\s+longitude:?)\s*([+-]?\d{1,3}(?:\.\d+)?(?:\s*°)?(?:\s*[EW])?)",
        r"([+-]?\d{1,2}(?:\.\d+)?\s*°\s*(?:\d{1,2}\s*['′]\s*)?(?:\d{1,2}(?:\.\d+)?\s*[\"″]\s*)?[NS])\s*(?:,|and)\s*([+-]?\d{1,3}(?:\.\d+)?\s*°\s*(?:\d{1,2}\s*['′]\s*)?(?:\d{1,2}(?:\.\d+)?\s*[\"″]\s*)?[EW])",
        r"([+-]?\d{1,2}\.\d{3,})\s*,\s*([+-]?\d{1,3}\.\d{3,})",
    ]
    for pattern in patterns:
        match = re.search(pattern, raw, re.IGNORECASE)
        if not match:
            continue
        lat = match.group(1).strip()
        lon = match.group(2).strip()
        return f"{subject} is approximately at {lat}, {lon}."
    return ""


def _web_search_output_has_answer_evidence(user_text: str, output: str) -> bool:
    lowered_user = str(user_text or "").lower()
    lowered_output = re.sub(r"(?im)^\s*Query:\s*.*$", " ", str(output or "")).lower()
    if not lowered_output.strip():
        return False
    if re.search(
        r"\b(?:no (?:search )?results(?: found)?|found 0 results?|0 results?|"
        r"returned no results|did not return any results|could not find any results)\b",
        lowered_output,
    ):
        return False
    if "official | english meaning" in lowered_output and "official links" in lowered_output:
        return False
    user_asked_definition = bool(re.search(r"\b(?:definition|define|meaning|dictionary)\b", lowered_user))
    if not user_asked_definition:
        result_rows = _web_search_result_snippets(output, limit=10)
        dictionary_rows = 0
        for row in result_rows:
            identity = " ".join((row.get("title", ""), row.get("url", ""))).lower()
            if re.search(
                r"\b(?:cambridge dictionary|merriam(?:-webster)?|vocabulary\.com|"
                r"dictionary\.com|collins dictionary)\b",
                identity,
            ):
                dictionary_rows += 1
        if result_rows and dictionary_rows >= max(1, (len(result_rows) + 1) // 2):
            return False
    if _web_search_is_coordinate_query(user_text):
        return bool(_web_search_coordinate_answer_from_text(user_text, output))
    if (
        re.search(r"\b(?:euro|euros|eur)\b|€", lowered_user)
        and re.search(r"\b(?:gas|gasoline|petrol|fuel|diesel)\b", lowered_user)
        and re.search(r"\b(?:price|cost|per\s+liter|per\s+litre|/l)\b", lowered_user)
    ):
        subject_words = [
            word for word in _web_search_meaningful_words(user_text)
            if word not in {
                "current", "today", "latest", "price", "cost", "petrol",
                "gasoline", "fuel", "diesel", "liter", "litre", "euro",
                "euros", "eur", "per",
            }
        ]
        if subject_words:
            country_pattern = "|".join(re.escape(word) for word in subject_words)
            return bool(
                re.search(rf"(?:{country_pattern}).{{0,180}}€|€.{{0,180}}(?:{country_pattern})", lowered_output, re.IGNORECASE | re.DOTALL)
            )
        return "€" in lowered_output
    return True


def _web_search_fuel_euro_conversion_answer(user_text: str, output: str) -> str:
    """Fuel EUR/liter answer from fuel price + FX evidence."""
    user = str(user_text or "")
    if not (
        re.search(r"\b(?:euro|euros|eur)\b|€", user, re.IGNORECASE)
        and re.search(r"\b(?:gas|gasoline|petrol|fuel|diesel)\b", user, re.IGNORECASE)
        and re.search(r"\b(?:price|cost|per\s+liter|per\s+litre|/l)\b", user, re.IGNORECASE)
    ):
        return ""
    raw = re.sub(r"\s+", " ", str(output or "")).strip()
    if not raw:
        return ""

    subject_words = [
        word for word in _web_search_meaningful_words(user)
        if word not in {
            "current", "today", "latest", "price", "cost", "petrol",
            "gasoline", "gas", "fuel", "diesel", "liter", "litre",
            "euro", "euros", "eur", "per", "what",
        }
    ]
    subject = " ".join(word.capitalize() for word in subject_words[:3]) or "the requested location"
    fuel_label = "diesel" if re.search(r"\bdiesel\b", user, re.IGNORECASE) else "petrol"

    direct_eur_patterns = [
        r"(?:petrol|gasoline|gas|fuel)[^.\n]{0,80}€\s*(\d+(?:[.,]\d+)?)\s*(?:/|per\s+)(?:l|liter|litre)",
        r"€\s*(\d+(?:[.,]\d+)?)\s*(?:/|per\s+)(?:l|liter|litre)[^.\n]{0,80}(?:petrol|gasoline|gas|fuel)",
        r"(?:petrol|gasoline|gas|fuel)[^.\n]{0,80}(\d+(?:[.,]\d+)?)\s*(?:EUR|€)\s*(?:/|per\s+)(?:l|liter|litre)",
    ]
    for pattern in direct_eur_patterns:
        match = re.search(pattern, raw, re.IGNORECASE)
        if match:
            value = match.group(1).replace(",", ".")
            return f"{fuel_label.capitalize()} in {subject} is about €{value} per liter."

    usd_per_liter = None
    usd_patterns = [
        r"(?:gasoline|petrol|gas|fuel)[^.\n]{0,120}\$(\d+(?:[.,]\d+)?)\s*(?:/|per\s+)(?:l|liter|litre)",
        r"\$(\d+(?:[.,]\d+)?)\s*(?:/|per\s+)(?:l|liter|litre)[^.\n]{0,120}(?:gasoline|petrol|gas|fuel)",
        r"(?:gasoline|petrol|gas|fuel)[^.\n]{0,80}\$(\d+(?:[.,]\d+)?)\b",
    ]
    for pattern in usd_patterns:
        match = re.search(pattern, raw, re.IGNORECASE)
        if match:
            usd_per_liter = float(match.group(1).replace(",", "."))
            break

    nok_per_liter = None
    nok_patterns = [
        r"(?:gasoline|petrol|gas|fuel)[^.\n]{0,120}(?:kr|NOK)\s*(\d+(?:[.,]\d+)?)\s*(?:/|per\s+)?(?:l|liter|litre)?",
        r"(?:kr|NOK)\s*(\d+(?:[.,]\d+)?)\s*(?:/|per\s+)(?:l|liter|litre)[^.\n]{0,120}(?:gasoline|petrol|gas|fuel)",
    ]
    for pattern in nok_patterns:
        match = re.search(pattern, raw, re.IGNORECASE)
        if match:
            nok_per_liter = float(match.group(1).replace(",", "."))
            break

    eur_per_usd = None
    usd_per_eur = None
    match = re.search(r"1\s*USD\s*(?:=|equals?|is)\s*(\d+(?:[.,]\d+)?)\s*(?:EUR|€)", raw, re.IGNORECASE)
    if match:
        eur_per_usd = float(match.group(1).replace(",", "."))
    match = re.search(r"1\s*(?:EUR|€)\s*(?:=|equals?|is)\s*(?:US\$|\$|USD)?\s*(\d+(?:[.,]\d+)?)\s*(?:USD|US dollars?|\$)?", raw, re.IGNORECASE)
    if match:
        usd_per_eur = float(match.group(1).replace(",", "."))
    match = re.search(r"\bEUR\s*/\s*USD\b[^0-9]{0,20}(\d+(?:[.,]\d+)?)", raw, re.IGNORECASE)
    if match:
        usd_per_eur = float(match.group(1).replace(",", "."))
    match = re.search(r"\bUSD\s*/\s*EUR\b[^0-9]{0,20}(\d+(?:[.,]\d+)?)", raw, re.IGNORECASE)
    if match:
        eur_per_usd = float(match.group(1).replace(",", "."))

    eur_per_nok = None
    nok_per_eur = None
    match = re.search(r"1\s*NOK\s*(?:=|equals?|is)\s*(\d+(?:[.,]\d+)?)\s*(?:EUR|€)", raw, re.IGNORECASE)
    if match:
        eur_per_nok = float(match.group(1).replace(",", "."))
    match = re.search(r"1\s*(?:EUR|€)\s*(?:=|equals?|is)\s*(?:NOK|kr)?\s*(\d+(?:[.,]\d+)?)\s*(?:NOK|kr)?", raw, re.IGNORECASE)
    if match:
        nok_per_eur = float(match.group(1).replace(",", "."))

    if usd_per_liter is not None and (eur_per_usd or usd_per_eur):
        eur_value = usd_per_liter * eur_per_usd if eur_per_usd else usd_per_liter / usd_per_eur
        return (
            f"{fuel_label.capitalize()} in {subject} is about €{eur_value:.2f} per liter "
            f"(converted from ${usd_per_liter:.3f} per liter)."
        )
    if nok_per_liter is not None and (eur_per_nok or nok_per_eur):
        eur_value = nok_per_liter * eur_per_nok if eur_per_nok else nok_per_liter / nok_per_eur
        return (
            f"{fuel_label.capitalize()} in {subject} is about €{eur_value:.2f} per liter "
            f"(converted from {nok_per_liter:.2f} NOK per liter)."
        )
    return ""


def _web_search_answer_from_evidence(user_text: str, output: str) -> str:
    evidence = str(output or "")
    converted_fuel_answer = _web_search_fuel_euro_conversion_answer(user_text, evidence)
    if converted_fuel_answer:
        return converted_fuel_answer
    compact = _compact_web_search_terminal_summary(evidence, user_text=user_text)
    if (
        not compact
        or "Here are links for that topic" in compact
        or "```sources" in compact
        or "WEB SEARCH RESULTS" in compact
    ):
        return "I searched, but the returned results did not contain enough clear evidence to answer reliably."
    if not _web_search_output_has_answer_evidence(user_text, evidence):
        return (
            "I searched, but the returned results did not contain enough clear evidence to answer reliably. "
            "The search query likely needs better terms."
        )
    return compact


def _official_website_answer_from_search(user_text: str, output: str) -> str:
    """Canonical homepage for explicit official-site lookup."""

    request = re.sub(
        r"^\s*(?:please\s+)?(?:search|look\s+up)\s+"
        r"(?:(?:the\s+)?(?:web|internet|online)\s+)?(?:for\s+)?",
        "",
        str(user_text or "").strip(),
        flags=re.IGNORECASE,
    ).strip(" .?!")
    match = re.fullmatch(
        r"(?:the\s+)?official\s+(?P<before>.+?)\s+(?:website|web\s*site|site|homepage)"
        r"|(?P<after>.+?)\s+official\s+(?:website|web\s*site|site|homepage)",
        request,
        re.IGNORECASE,
    )
    if not match:
        return ""
    subject = (match.group("before") or match.group("after") or "").strip()
    subject_tokens = {
        token for token in re.findall(r"[a-z0-9]+", subject.lower()) if len(token) >= 3
    }
    if not subject_tokens:
        return ""

    candidates: list[tuple[int, str]] = []
    for raw_url in re.findall(r"https?://[^\s<>)\]]+", str(output or "")):
        raw_url = raw_url.rstrip(".,;:'\"")
        parsed = urlparse(raw_url)
        host = parsed.netloc.lower().removeprefix("www.")
        if not host or host in {
            "google.com", "bing.com", "search.yahoo.com", "duckduckgo.com",
        }:
            continue
        host_tokens = set(re.findall(r"[a-z0-9]+", host))
        if not subject_tokens & host_tokens:
            continue
        path = parsed.path or "/"
        canonical = f"{parsed.scheme or 'https'}://{parsed.netloc}{path}"
        score = len(path.strip("/"))
        candidates.append((score, canonical))
    if not candidates:
        return ""
    url = min(candidates, key=lambda item: item[0])[1]
    return f"The official {subject} website is {url}."


def _tool_routing_audit_payload(
    *,
    round_num: int,
    retrieved_tools: Optional[Set[str]],
    selected_tools: Optional[Set[str]],
    offered_tools: Sequence[str],
    declared_tools: Optional[Set[str]] = None,
    excluded_tools: Optional[Set[str]] = None,
    prompt_tokens: Optional[int] = None,
    transport: str = "unknown",
    system_prompt_chars: Optional[int] = None,
    tool_schema_chars: Optional[int] = None,
    offering_suppressed_reason: Optional[str] = None,
) -> dict[str, Any]:
    """Non-sensitive trace of each tool-routing stage."""

    def _names(values: Optional[Iterable[str]]) -> Optional[list[str]]:
        if values is None:
            return None
        return sorted({str(value) for value in values if str(value or "").strip()})

    retrieved = _names(retrieved_tools)
    selected = _names(selected_tools)
    offered = _names(offered_tools) or []
    declared = _names(declared_tools) or []
    excluded = _names(excluded_tools) or []
    suppression_reason = str(offering_suppressed_reason or "").strip() or None
    return {
        "type": "tool_routing_audit",
        "round": int(round_num),
        "retrieved_tools": retrieved,
        "selected_tools": selected,
        "declared_tools": declared,
        "intentionally_excluded_tools": excluded,
        "offered_tools": offered,
        "selected_not_offered": (
            []
            if suppression_reason
            else sorted(set(selected or ()) - set(offered) - set(excluded))
        ),
        "offering_suppressed_reason": suppression_reason,
        "transport": str(transport or "unknown"),
        "prompt_tokens_estimate": (
            max(0, int(prompt_tokens)) if prompt_tokens is not None else None
        ),
        "system_prompt_chars": (
            max(0, int(system_prompt_chars))
            if system_prompt_chars is not None else None
        ),
        "tool_schema_chars": (
            max(0, int(tool_schema_chars))
            if tool_schema_chars is not None else None
        ),
    }


def _unoffered_web_search_should_synthesize(
    requested_not_accepted: Sequence[str],
    *,
    accepted_tools: Sequence[str],
    tool_events: Sequence[dict[str, Any]],
) -> bool:
    """Recover unavailable search request once evidence exists."""
    if accepted_tools or "web_search" not in set(requested_not_accepted or ()):
        return False
    return any(
        _resolved_tool_event_name(event) == "web_fetch"
        and tool_result_is_successful(event)
        for event in (tool_events or ())
    )


def _web_search_safety_touch_hygiene_postprocess(user_text: str, answer: str) -> str:
    """Practical, not descriptive, safety-touch web answers."""
    text = str(answer or "").strip()
    if not text:
        return text
    user = str(user_text or "")
    if not re.search(r"\b(?:safe|okay|ok|dangerous|harmful|risk)\b", user, re.IGNORECASE):
        return text
    if not re.search(r"\b(?:touch|handle|hold|pick\s+up)\b", user, re.IGNORECASE):
        return text
    if re.search(r"\bwash(?:ing)?\s+(?:your\s+)?hands?\b", text, re.IGNORECASE):
        return text
    if not re.search(
        r"\b(?:irritat|skin|eyes?|mucus|slime|bacteria|parasite|toxic|poison|infection|allerg|contaminat)\b",
        text,
        re.IGNORECASE,
    ):
        return text
    return text.rstrip(" .") + ". If you do touch it, wash your hands afterward."


def _web_search_requested_unit_postprocess(user_text: str, answer: str) -> str:
    text = str(answer or "").strip()
    if not text:
        return text
    user = str(user_text or "")
    if (
        re.search(r"\bper\s+(?:liter|litre)\b", user, re.IGNORECASE)
        and re.search(r"/\s*l\b", text, re.IGNORECASE)
        and not re.search(r"\b(?:liter|litre)\b", text, re.IGNORECASE)
    ):
        return re.sub(r"/\s*l\b", " per liter", text, flags=re.IGNORECASE)
    return text


def _looks_like_web_source_dump(text: str) -> bool:
    value = str(text or "")
    return bool(re.search(
        r"WEB SEARCH RESULTS|SEARCH RESULTS SUMMARY|```sources|\b\d+\s+Web sources\b|"
        r"(?:^|\n)\s*\d+\s*\n[^\n]{2,160}\n[a-z0-9.-]+\.[a-z]{2,}\b|"
        r"Top results were:|Here are links for that topic",
        value,
        re.IGNORECASE,
    ))


def _looks_like_web_retry_preamble(text: str) -> bool:
    """Corrected-web-retry announcement isn't final answer."""
    visible = strip_closed_think_blocks(strip_tool_blocks(str(text or ""))).strip()
    if not visible:
        return False
    return bool(re.search(
        r"\b(?:"
        r"(?:search|results?)\s+(?:got|was|were|came\s+back|look(?:s|ed)?)\s+"
        r"(?:garbled|off[-\s]?topic|wrong|irrelevant|not\s+useful|unclear)|"
        r"(?:that|this)\s+search\s+(?:got|was|went)\s+(?:garbled|off[-\s]?topic|wrong)|"
        r"let\s+me\s+(?:retry|try\s+again|search\s+(?:again|more\s+specifically)|"
        r"do\s+a\s+more\s+targeted\s+search)|"
        r"(?:i(?:'ll| will)|i\s+should)\s+(?:retry|search\s+(?:again|more\s+specifically)|"
        r"do\s+a\s+more\s+targeted\s+search)|"
        r"need\s+(?:a\s+)?(?:better|more\s+targeted|more\s+specific)\s+search"
        r")\b",
        visible,
        re.IGNORECASE,
    ))


def _web_model_reports_insufficient_evidence(text: str) -> bool:
    """Model's explicit verdict that web evidence is inadequate."""
    visible = strip_closed_think_blocks(strip_tool_blocks(str(text or ""))).strip()
    if not visible:
        return False
    return bool(re.search(
        r"\b(?:"
        r"results?\s+(?:do(?:es)?\s+not|don['’]?t|did(?:\s+not|n['’]?t))\s+"
        r"(?:provide|contain|show|give|include).{0,45}(?:clear|definitive|specific|enough)|"
        r"(?:not|isn['’]?t|aren['’]?t)\s+enough\s+(?:clear\s+)?(?:evidence|information)|"
        r"couldn['’]?t\s+(?:find|verify|confirm)|unable\s+to\s+(?:find|verify|confirm)|"
        r"don['’]?t\s+have\s+(?:the\s+)?(?:actual|specific|enough)\s+(?:content|details?|information)"
        r")\b",
        visible,
        re.IGNORECASE | re.DOTALL,
    ))


def _looks_like_web_preamble_only_response(text: str) -> bool:
    """Transitional web-search lines with no answer."""
    visible = strip_closed_think_blocks(strip_tool_blocks(str(text or ""))).strip()
    if not visible or len(visible) > 600:
        return False
    if _substantive_web_model_answer(visible):
        return False
    parts = [
        part.strip(" -")
        for part in re.split(r"\n{2,}|(?<=[.!?])\s+(?=(?:Let me|I['’]?ll|I will|I need|I should|Going to|Let's)\b)", visible)
        if part.strip(" -")
    ]
    if not parts:
        return False
    return all(_is_tool_preamble(part) or _looks_like_web_retry_preamble(part) for part in parts)


def _substantive_web_model_answer(text: str) -> bool:
    visible = strip_closed_think_blocks(strip_tool_blocks(str(text or ""))).strip()
    if len(visible) < 180:
        return False
    if _looks_like_web_source_dump(visible) or _is_tool_preamble(visible):
        return False
    if visible.count(".") + visible.count("!") + visible.count("?") < 2:
        return False
    return True


def _web_search_terminal_summary_should_replace(model_text: str, summary: str) -> bool:
    visible = strip_closed_think_blocks(strip_tool_blocks(str(model_text or ""))).strip()
    if not visible:
        return True
    if _looks_like_web_source_dump(visible):
        return True
    if _substantive_web_model_answer(visible):
        return False
    summary_text = str(summary or "")
    if re.search(r"\bnot enough clear evidence\b|\bTop results were:\b", summary_text, re.IGNORECASE):
        return not _substantive_web_model_answer(visible)
    return True


def _web_search_result_snippets(output: str, *, limit: int = 4) -> list[dict[str, str]]:
    """Title/snippet pairs from local web_search renderer output."""
    raw = str(output or "")
    hits: list[dict[str, str]] = []
    for match in re.finditer(
        r"\[\d+\]\s+(?P<title>[^\n]+)\n"
        r"\s+URL:\s+(?P<url>\S+)\n"
        r"\s+Snippet:\s+(?P<snippet>.*?)(?=\n\s*\[\d+\]\s+|\n={5,}|\nIMPORTANT INSTRUCTIONS:|\Z)",
        raw,
        flags=re.DOTALL,
    ):
        title = re.sub(r"\s+", " ", match.group("title")).strip()
        snippet = re.sub(r"\s+", " ", match.group("snippet")).strip()
        if title or snippet:
            hits.append({"title": title, "snippet": snippet, "url": match.group("url")})
        if len(hits) >= limit:
            break
    return hits


def _web_search_snippets_are_low_signal(user_text: str, hits: list[dict[str, str]]) -> bool:
    if not hits:
        return True
    user_words = {
        word
        for word in re.findall(r"[a-z0-9]+", str(user_text or "").lower())
        if len(word) > 2 and word not in _WEB_SEARCH_QUERY_STOPWORDS
    }
    combined = " ".join((hit.get("title", "") + " " + hit.get("snippet", "")).lower() for hit in hits)
    if re.search(r"\b(?:cambridge dictionary|merriam-webster|vocabulary\.com)\b", combined) and not re.search(
        r"\b(?:definition|meaning|dictionary|define)\b",
        str(user_text or "").lower(),
    ):
        return True
    if not user_words:
        return False
    overlap = {word for word in user_words if word in combined}
    return len(overlap) == 0


def _web_search_snippet_synthesis(user_text: str, hits: list[dict[str, str]]) -> str:
    """Evidence-first fallback: snippets, not raw links/titles."""
    user = str(user_text or "")
    coordinate_answer = _web_search_coordinate_answer_from_text(
        user,
        " ".join(f"{hit.get('title', '')} {hit.get('snippet', '')}" for hit in hits),
    )
    if coordinate_answer:
        return coordinate_answer
    user_words = _web_search_meaningful_words(user)
    location_question = bool(re.search(r"^\s*(?:where\s+(?:is|are)|where'?s)\b", user, re.IGNORECASE))

    def score_hit(hit: dict[str, str]) -> tuple[int, int]:
        text = f"{hit.get('title', '')} {hit.get('snippet', '')}".lower()
        score = sum(1 for word in user_words if word in text)
        if location_question and re.search(
            r"\b(?:located|borders?|country|city|town|region|continent|peninsula|"
            r"northern|southern|eastern|western|central|north|south|east|west)\b",
            text,
            re.IGNORECASE,
        ):
            score += 4
        if re.search(r"\b(?:government|cabinet|prime minister|tourism|travel|startpage)\b", text, re.IGNORECASE):
            score -= 1
        return (score, -len(text))

    ranked_hits = sorted(hits, key=score_hit, reverse=True)
    useful: list[str] = []
    seen: set[str] = set()
    for hit in ranked_hits:
        snippet = re.sub(r"\s+", " ", hit.get("snippet", "")).strip(" .")
        title = re.sub(r"\s+", " ", hit.get("title", "")).strip(" .")
        candidate = snippet if len(snippet.split()) >= 7 else title
        candidate = re.sub(
            r"^\s*(?:[A-Z][a-z]{2,8}\s+\d{1,2},\s+\d{4}\s*[·:-]\s*)+",
            "",
            candidate,
        ).strip()
        candidate = re.sub(r"\b(?:Learn more|Read more|Click here)\b\.?", "", candidate, flags=re.IGNORECASE).strip(" .")
        if not candidate:
            continue
        key = candidate.lower()[:120]
        if key in seen:
            continue
        seen.add(key)
        useful.append(candidate)
        if len(useful) >= 3:
            break
    if not useful:
        return "I searched, but the returned snippets did not contain enough clear evidence to answer reliably."
    joined = " ".join(sentence.rstrip(".") + "." for sentence in useful)
    if re.search(r"\b(?:gas|gasoline|petrol|fuel)\b", user, re.IGNORECASE) and re.search(
        r"\b(?:price|cost|how much)\b",
        user,
        re.IGNORECASE,
    ):
        price_figure_re = re.compile(
            r"(?:\b(?:sek|eur|usd|nok|kr)\s*\d+(?:[.,]\d+)?|[€$]\s*\d+(?:[.,]\d+)?|"
            r"\d+(?:[.,]\d+)?\s*(?:sek|eur|usd|nok|kr|€|\$))"
            r"(?:\s*/\s*(?:l|liter|litre)|\s+per\s+(?:l|liter|litre))?",
            re.IGNORECASE,
        )
        if price_figure_re.search(joined):
            requested_euro = bool(re.search(r"\b(?:euro|euros|eur)\b|€", user, re.IGNORECASE))
            requested_per_liter = bool(re.search(r"\b(?:per\s+liter|per\s+litre|/l|/liter|/litre)\b", user, re.IGNORECASE))
            if requested_euro and requested_per_liter:
                euro_price_sentences = [
                    sentence.strip()
                    for sentence in re.split(r"(?<=[.!?])\s+", joined)
                    if re.search(r"[€]\s*\d+(?:[.,]\d+)?|\bEUR\s*\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s*(?:EUR|€)", sentence, re.IGNORECASE)
                    and re.search(r"\b(?:/l|per\s+(?:l|liter|litre)|lit(?:er|re))\b", sentence, re.IGNORECASE)
                ]
                if euro_price_sentences:
                    return " ".join(euro_price_sentences[:2])
            return f"The fuel-price results indicate: {joined}"
        return (
            "I found relevant fuel-price results, but the returned snippets did not expose a current per-liter price. "
            f"The useful source context was: {joined}"
        )
    if re.search(r"\b(?:smallest|largest|least populous|population)\b", user, re.IGNORECASE) and re.search(
        r"\b(?:town|city|place|village|municipality)\b",
        user,
        re.IGNORECASE,
    ):
        if re.search(r"\bpopulation\b.*\b\d|\b\d[\d,]*\s+(?:people|inhabitants|population)\b", joined, re.IGNORECASE):
            return f"The population results indicate: {joined}"
        return (
            "I found relevant population/listing results, but the returned snippets did not identify a definitive answer. "
            f"The useful source context was: {joined}"
        )
    if re.search(r"\b(?:swollen|swelling|puffed)\b", user, re.IGNORECASE) and re.search(r"\b(?:battery|lithium)\b", user, re.IGNORECASE):
        safety = " Treat a swollen lithium battery as unsafe because damaged cells can leak or catch fire; stop using or charging it and get it handled or replaced safely."
        if not re.search(r"\b(?:unsafe|fire)\b", joined, re.IGNORECASE):
            joined += safety
    if re.search(r"\b(?:safe|okay|ok|dangerous|harmful)\b", user, re.IGNORECASE) and re.search(
        r"\b(?:touch|handle|eat|use|wear|drink|take)\b",
        user,
        re.IGNORECASE,
    ):
        if re.search(r"\b(?:irritat|allerg|bacteria|parasite|toxic|poison|infection|unsafe|risk)\b", joined, re.IGNORECASE):
            return (
                "It is not risk-free; based on the search results, use caution and wash your hands after touching or handling it. "
                f"The relevant evidence was: {joined}"
            )
        return f"The safety-related results indicate: {joined}"
    if re.search(r"\b(?:why|what causes|reason|explain)\b", user, re.IGNORECASE):
        explanatory_sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+", joined)
            if re.search(
                r"\b(?:because|cause[sd]?|causes|due to|happens when|comes from|"
                r"results? from|main causes?|primary causes?|is hungry|not rotten|"
                r"gas(?:es)? build|buildup|decompos(?:e|es|ed|ing|ition)|"
                r"swells?\s+up|pressure|stress|defense|moisture)\b",
                sentence,
                re.IGNORECASE,
            )
        ]
        if explanatory_sentences:
            answer = " ".join(explanatory_sentences[:3])
            if re.search(r"\bsmells?\b", user, re.IGNORECASE):
                answer = re.sub(r"^\s*It\s+is\b", "It smells that way because it is", answer, flags=re.IGNORECASE)
            return answer
        return joined
    if re.search(r"\b(?:price|cost|rate|how much|converted|per\s+liter|per\s+litre|per\s+ounce)\b", str(user_text or ""), re.IGNORECASE):
        return f"The search results give these relevant figures/context: {joined}"
    return f"From the search results: {joined}"


def _web_search_fetched_content_chunks(output: str, *, limit: int = 4) -> list[str]:
    """Answer-like evidence from fetched pages in search artifact."""
    raw = str(output or "")
    match = re.search(
        r"FETCHED PAGE CONTENT:\s*-+\s*(?P<body>.*?)(?:={5,}\s*END OF WEB SEARCH RESULTS|IMPORTANT INSTRUCTIONS:|\Z)",
        raw,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not match:
        return []
    body = match.group("body")
    chunks: list[str] = []
    seen: set[str] = set()
    for block in re.split(r"\n(?=\[CONTENT(?:\s+\d+)?\]\s+From:)", body):
        block = block.strip()
        if not block:
            continue
        priority_parts: list[str] = []
        for section_name in ("Key Points", "TL;DR", "Data / Statistics"):
            section_match = re.search(
                rf"{re.escape(section_name)}:\s*(.*?)(?=\n[A-Z][A-Za-z /]+:|\n\[CONTENT|\Z)",
                block,
                flags=re.DOTALL,
            )
            if section_match:
                priority_parts.append(section_match.group(1))
        if not priority_parts:
            content_match = re.search(
                r"-{10,}\s*(.*?)(?=\n(?:Key Points|TL;DR|Important Quotes|Data / Statistics):|\Z)",
                block,
                flags=re.DOTALL,
            )
            if content_match:
                priority_parts.append(content_match.group(1)[:5000])
        for part in priority_parts:
            text = re.sub(r"\s+", " ", part).strip(" -")
            text = re.sub(r"<!--\s*SOURCES:.*?(?:-->|$)", " ", text, flags=re.IGNORECASE)
            text = re.sub(r"\b(?:Skip to content|Main menu|Home >|Read more)\b\.?", "", text, flags=re.IGNORECASE)
            for sentence in re.split(r"(?<=[.!?])\s+|(?:\s+-\s+)", text):
                sentence = re.sub(r"\s+", " ", sentence).strip(" -*")
                words = sentence.split()
                if len(words) < 7 or len(words) > 70:
                    continue
                if re.search(
                    r"\b(?:cookie policy|privacy policy|subscribe|sign in|main menu|"
                    r"special pages|all countries|move to sidebar|random article|"
                    r"help learn to edit|current events|cart is empty|continue shopping|"
                    r"have an account|about blog contact|free shipping|filed under|"
                    r"add comment share|in this article|i(?:'|’)ll explain|tell me if this sounds familiar)\b|"
                    r"Home\s+›|^What caused this\b",
                    sentence,
                    re.IGNORECASE,
                ):
                    continue
                key = sentence.lower()[:160]
                if key in seen:
                    continue
                seen.add(key)
                chunks.append(sentence.rstrip(".") + ".")
                if len(chunks) >= limit:
                    return chunks
    return chunks


def _web_search_fetched_content_synthesis(user_text: str, chunks: list[str]) -> str:
    if not chunks:
        return ""
    user_words = {
        word
        for word in re.findall(r"[a-z0-9]+", str(user_text or "").lower())
        if len(word) > 2 and word not in _WEB_SEARCH_QUERY_STOPWORDS
    }
    if user_words:
        joined_lower = " ".join(chunks).lower()
        if not any(word in joined_lower for word in user_words):
            return ""
    explanatory = bool(
        re.search(r"\b(?:why|how|what causes|reason|explain|summarize)\b", str(user_text or ""), re.IGNORECASE)
    )
    if explanatory:
        answer_like = [
            chunk for chunk in chunks
            if re.search(
                r"\b(?:because|cause[sd]?|causes|due to|happens when|comes from|"
                r"results? from|main causes?|primary causes?|is hungry|not rotten|"
                r"gas(?:es)? build|buildup|decompos(?:e|es|ed|ing|ition)|"
                r"swells?\s+up|pressure|stress|defense|moisture)\b",
                chunk,
                re.IGNORECASE,
            )
        ]
        if answer_like:
            chunks = answer_like
        else:
            return ""
    joined = " ".join(chunks[:3])
    if re.search(r"\b(?:why|how|what causes|reason|explain)\b", str(user_text or ""), re.IGNORECASE):
        return joined
    return f"From the fetched pages: {joined}"


def _compact_web_search_terminal_summary(output: str, user_text: str = "") -> str:
    """Compact fallback when router repeats web_search instead of answering."""
    raw = str(output or "")
    text = re.sub(r"\s+", " ", raw).strip()
    coordinate_answer = _web_search_coordinate_answer_from_text(user_text, raw)
    if coordinate_answer:
        return coordinate_answer
    if re.search(r"\b(?:why|how|what causes|reason|explain|summarize)\b", str(user_text or ""), re.IGNORECASE):
        fetched_summary = _web_search_fetched_content_synthesis(
            user_text,
            _web_search_fetched_content_chunks(raw, limit=24),
        )
        if fetched_summary:
            return fetched_summary
    hits = _web_search_result_snippets(raw)
    if hits and not _web_search_snippets_are_low_signal(user_text, hits):
        return _web_search_snippet_synthesis(user_text, hits)
    fetched_summary = _web_search_fetched_content_synthesis(
        user_text,
        _web_search_fetched_content_chunks(raw),
    )
    if fetched_summary:
        return fetched_summary
    if hits:
        titles = ", ".join(
            re.sub(r"\s+", " ", hit.get("title", "")).strip(" -")
            for hit in hits[:3]
            if hit.get("title")
        )
        if titles:
            return (
                "I searched, but the returned snippets did not contain enough clear evidence to answer reliably. "
                f"Top results were: {titles}."
            )
    summary_match = re.search(
        r"(?:SEARCH RESULTS SUMMARY:|WEB SEARCH RESULTS AND FETCHED CONTENT)(.*)",
        raw,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if summary_match:
        candidate = re.sub(r"\s+", " ", summary_match.group(1)).strip()
        candidate = re.sub(r"^\-+\s*", "", candidate)
        if candidate and not candidate.lower().startswith("query:"):
            return candidate[:1800].rstrip()
    sources_match = re.search(r"```sources\s+(.*?)```", raw, flags=re.DOTALL | re.IGNORECASE)
    if sources_match:
        source_text = re.sub(r"\s+", " ", sources_match.group(1)).strip()
        entries = re.findall(r"\[\d+\]\s+(.+?)\s+(https?://\S+)", source_text)
        if entries:
            titles = ", ".join(re.sub(r"\s+", " ", title).strip(" -") for title, _url in entries[:3])
            return f"I found sources for the topic, but not enough clear answer evidence to synthesize reliably. Top results included: {titles}."
    if not text:
        return "I found search results for that topic."
    text = re.split(
        r"={5,}\s*WEB SEARCH RESULTS AND FETCHED CONTENT|SEARCH RESULTS SUMMARY:",
        text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip()
    if text.lower().startswith("```sources"):
        text = "I found links for that topic."
    return text[:1800].rstrip()
