"""Think-tag and reasoning-leak stripping for LLM output."""

from __future__ import annotations

import re

from src.models.think_tags import mask_code_tags, unmask

_THINK_TAG_NAME = r"(?:(?:mm:)?think(?:ing)?|thought)"

_THINK_OPEN_TAG_RE = re.compile(rf"<{_THINK_TAG_NAME}(?:\s[^<>]*)?>", re.IGNORECASE)
_THINK_CLOSE_TAG_RE = re.compile(rf"</{_THINK_TAG_NAME}>\s*", re.IGNORECASE)
_THINK_TAG_RE = re.compile(rf"</?{_THINK_TAG_NAME}[^<>]*>\s*", re.IGNORECASE)
_THINK_OPEN_RE = re.compile(rf"<{_THINK_TAG_NAME}(?:\s[^<>]*)?>[\s\S]*$", re.IGNORECASE)
_THINK_ATTR_RE = re.compile(rf"<{_THINK_TAG_NAME}\s[^<>]*>", re.IGNORECASE)
_THINK_ATTR_CLOSE_RE = re.compile(rf"</{_THINK_TAG_NAME}\s[^<>]*>", re.IGNORECASE)
_GEMMA_THOUGHT_OPEN_RE = re.compile(r"<\|channel>thought\s*\n?[\s\S]*$", re.IGNORECASE)
_GEMMA_RESPONSE_OPEN_RE = re.compile(r"<\|channel>response\s*\n?", re.IGNORECASE)
_GEMMA_CHANNEL_CLOSE_RE = re.compile(r"<channel\|>", re.IGNORECASE)
_THOUGHT_TAG_OPEN_RE = re.compile(r"<(?:thought|mm:think)(\s[^<>]*)?>", re.IGNORECASE)
_THOUGHT_TAG_CLOSE_RE = re.compile(r"</(?:thought|mm:think)>", re.IGNORECASE)
_GEMMA_THOUGHT_CHANNEL_OPEN_RE = re.compile(r"<\|channel>thought\s*\n?", re.IGNORECASE)
_GEMMA_CHANNEL_CLOSE_TRIM_RE = re.compile(r"<channel\|>\s*", re.IGNORECASE)
_QWEN_THINKING_RE = re.compile(
    r"^Thinking Process:.*?(?=\n\n#|\n\n\*\*|\Z)",
    re.IGNORECASE | re.DOTALL,
)
# Leaked prompt-echo headers.
_PROMPT_ECHO_RES = (
    re.compile(r"^The user asks:.*?(?=\n\n#|\n\n\*\*[A-Z]|\Z)", re.DOTALL),
    re.compile(r"^We need to.*?(?=\n\n#|\n\n\*\*[A-Z]|\Z)", re.DOTALL),
)

_REASONING_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"the user (?:wants|is|asks|needs|wrote|said|told|messaged|requested)|"
    r"i (?:need|should|have|'ll|will|am going)(?: to)? (?:write|draft|reply|respond|read|check|look|review|consider|think|provide|generate|produce|craft|compose|acknowledge|summarize|answer|give|keep|aim|make|address|focus|use|just|simply|analyze|format|create|build|note|decide)|"
    r"let me (?:think|look|see|check|read|review|consider|draft|write|analyze|format|summarize|create|produce|craft|note|extract|identify|figure)|"
    r"looking at (?:the|this|that)|"
    r"(?:okay|alright|hmm|right|so|well|first|next|now)[,.]?\s+(?:the|i|let|so|now|this|here)|"
    r"based on (?:the|this|what|context)|"
    r"to (?:draft|write|reply|respond|summarize|answer)"
    r")\b",
    re.IGNORECASE,
)


def _strip_reasoning_prose(text: str) -> str:
    if not text or not text.strip():
        return text
    paragraphs = re.split(r"\n\s*\n", text.strip())
    if len(paragraphs) <= 1:
        return text
    first_keep = 0
    for i, p in enumerate(paragraphs):
        if _REASONING_PREFIX_RE.match(p):
            first_keep = i + 1
        else:
            break
    if first_keep == 0:
        return text
    keep = paragraphs[first_keep:]
    return "\n\n".join(keep).strip() if keep else text


def _sub_delimited(text, open_re, close_re, repl):
    """Forward-only re.sub of open_re...close_re; O(n), no ReDoS."""
    out = []
    pos = 0
    while True:
        om = open_re.search(text, pos)
        if om is None:
            break
        cm = close_re.search(text, om.end())
        if cm is None:
            break
        out.append(text[pos:om.start()])
        out.append(repl(text[om.end():cm.start()]))
        pos = cm.end()
    out.append(text[pos:])
    return "".join(out)


def normalize_thinking_markup(text: str) -> str:
    """Canonicalize thinking wrappers (Gemma channel, `<thought>`) to `<think>`. Tags quoted in code stay."""
    return unmask(_normalize(mask_code_tags(text)))


def _normalize(text: str) -> str:
    if not text:
        return text
    out = _THOUGHT_TAG_OPEN_RE.sub(lambda m: "<think" + (m.group(1) or "") + ">", text)
    out = _THOUGHT_TAG_CLOSE_RE.sub("</think>", out)

    def _replace_gemma_thought(inner: str) -> str:
        thought = inner.strip()
        return f"<think>{thought}</think>\n" if thought else ""

    out = _sub_delimited(
        out, _GEMMA_THOUGHT_CHANNEL_OPEN_RE, _GEMMA_CHANNEL_CLOSE_TRIM_RE, _replace_gemma_thought
    )
    out = _sub_delimited(
        out, _GEMMA_RESPONSE_OPEN_RE, _GEMMA_CHANNEL_CLOSE_RE, lambda inner: inner
    )
    out = _GEMMA_RESPONSE_OPEN_RE.sub("", out)
    out = _GEMMA_CHANNEL_CLOSE_RE.sub("", out)
    return out


def strip_think(text: str, *, prose: bool = False, prompt_echo: bool = True) -> str:
    """Strip <think> blocks from model output.

    prose: also untagged reasoning (LLM-only output).
    prompt_echo: also "Thinking Process:" / prompt echoes.
    """
    if not text:
        return ""
    text = _normalize(mask_code_tags(text))
    text = _GEMMA_THOUGHT_OPEN_RE.sub("", text)
    text = _THINK_ATTR_RE.sub("<think>", text)
    text = _THINK_ATTR_CLOSE_RE.sub("</think>", text)
    out = _sub_delimited(text, _THINK_OPEN_TAG_RE, _THINK_CLOSE_TAG_RE, lambda _inner: "")
    out = _THINK_OPEN_RE.sub("", out)
    out = _THINK_TAG_RE.sub("", out)
    if prompt_echo:
        out = _QWEN_THINKING_RE.sub("", out)
        for _re in _PROMPT_ECHO_RES:
            out = _re.sub("", out)
    if prose:
        out = _strip_reasoning_prose(out)
    return unmask(out).strip()


def strip_thinking(text: str) -> str:
    return strip_think(text or "", prose=False, prompt_echo=True)


def strip_helper_reply(text) -> str:
    """Answer part of one-shot helper reply."""
    out = strip_think(str(text or ""), prose=False, prompt_echo=False)
    return _QWEN_THINKING_RE.sub("", out).strip()


_CLOSED_THINK_OPEN_RE = re.compile(rf"<{_THINK_TAG_NAME}(?:\s[^<>]*)?>", re.IGNORECASE)
_CLOSED_THINK_CLOSE_RE = re.compile(rf"</{_THINK_TAG_NAME}>", re.IGNORECASE)


def strip_closed_think_blocks(text) -> str:
    """Remove closed ``<think>``/``<thinking>`` blocks; forward-only, O(n). Unclosed opener kept."""
    if isinstance(text, (bytes, bytearray)):
        text = text.decode("utf-8", "replace")
    elif text is not None and not isinstance(text, str):
        text = str(text)
    return unmask(_sub_delimited(mask_code_tags(text or ""), _CLOSED_THINK_OPEN_RE, _CLOSED_THINK_CLOSE_RE,
                                 lambda _inner: ""))
