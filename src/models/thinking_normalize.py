"""server-side reasoning split for clients.

Port of static/js/ui/widgets/markdown.js thinking helpers; keep in step. Tags mark reasoning, never the wording.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from src.models.think_tags import mask_code_tags, unmask

_I = re.IGNORECASE

_MM_OPEN = re.compile(r"<mm:think(\s+[^>]*)?>", _I)
_MM_CLOSE = re.compile(r"</mm:think>", _I)
_THOUGHT_OPEN = re.compile(r"<thought(\s+[^>]*)?>", _I)
_THOUGHT_CLOSE = re.compile(r"</thought>", _I)
_GEMMA_THOUGHT = re.compile(r"<\|channel>thought\s*\n?([\s\S]*?)<channel\|>\s*", _I)
_GEMMA_RESPONSE_BLOCK = re.compile(r"<\|channel>response\s*\n?([\s\S]*?)<channel\|>", _I)
_GEMMA_RESPONSE_OPEN = re.compile(r"<\|channel>response\s*\n?", _I)
_GEMMA_CLOSE = re.compile(r"<channel\|>", _I)

_OPEN_TAG = re.compile(r"<(?:think(?:ing)?|thought)(?:\s+[^>]*)?>", _I)
_GEMMA_THOUGHT_OPEN = re.compile(r"<\|channel>thought", _I)
_CLOSE_TAG = re.compile(r"</(?:think(?:ing)?|thought)>", _I)

# Capture holds no other tag, so a later block never pulls answer text in
_TRIVIAL_FIRST = re.compile(
    r"<think(?:ing)?(?:\s+[^>]*)?>\s*</think(?:ing)?>\s*((?:(?!</?think)[\s\S])*?)</think(?:ing)?>", _I)
_CONSECUTIVE = re.compile(r"</think(?:ing)?>\s*<think(?:ing)?(?:\s+[^>]*)?>", _I)
_TIME = re.compile(r"<think(?:ing)?\s+time=\"([\d.]+)\"", _I)
_TIME_STRIP = re.compile(r"<think(?:ing)?\s+time=\"[\d.]+\"", _I)
_BLOCK = re.compile(r"<think(?:ing)?(?:\s+[^>]*)?>([\s\S]*?)</think(?:ing)?>", _I)
_STRAY_OPENER = re.compile(r"^\s*<think(?:ing)?(?:\s+[^>]*)?>([\s\S]*)\Z", _I)
_OPENER_TO_END = re.compile(r"<think(?:ing)?(?:\s+[^>]*)?>[\s\S]*\Z", _I)
_GEMMA_LEAD = re.compile(r"^<\|channel>thought\s*\n?", _I)
_ORPHAN = re.compile(r"^([\s\S]+?)</think(?:ing)?>", _I)
_ANY_CLOSE = re.compile(r"</think(?:ing)?>", _I)
_ANY_TAG = re.compile(r"<\s*/?\s*(?:think|thinking|thought|mm:think)\b|<\|channel>|<channel\|>", _I)


def _js_trim(text: str) -> str:
    return text.strip()


def normalize_markup(text: str) -> str:
    """ui/widgets/markdown.js normalizeThinkingMarkup: every dialect -> <think>. Tags quoted in code stay."""
    return unmask(_normalize(mask_code_tags(text)))


def _normalize(text: str) -> str:
    if not text:
        return text
    out = _MM_OPEN.sub(lambda m: f"<think{m.group(1) or ''}>", text)
    out = _MM_CLOSE.sub("</think>", out)
    out = _THOUGHT_OPEN.sub(lambda m: f"<think{m.group(1) or ''}>", out)
    out = _THOUGHT_CLOSE.sub("</think>", out)

    def _gemma(m: re.Match) -> str:
        thought = _js_trim(m.group(1) or "")
        return f"<think>{thought}</think>\n" if thought else ""
    out = _GEMMA_THOUGHT.sub(_gemma, out)
    out = _GEMMA_RESPONSE_BLOCK.sub(lambda m: m.group(1) or "", out)
    out = _GEMMA_RESPONSE_OPEN.sub("", out)
    out = _GEMMA_CLOSE.sub("", out)
    return out


def has_unclosed(text: str) -> bool:
    return _has_unclosed(_normalize(mask_code_tags(text or "")))


def _has_unclosed(text: str) -> bool:
    opens = len(_OPEN_TAG.findall(text)) + len(_GEMMA_THOUGHT_OPEN.findall(text))
    closes = len(_CLOSE_TAG.findall(text)) + len(_GEMMA_CLOSE.findall(text))
    return opens > closes


def extract(text: str) -> Tuple[List[str], str, Optional[str]]:
    """ui/widgets/markdown.js extractThinkingBlocks: ``(blocks, content, time)``; <= 1 merged block."""
    normalized = _normalize(mask_code_tags(text or ""))
    normalized = _TRIVIAL_FIRST.sub(lambda m: "<think>" + _js_trim(m.group(1)) + "</think>", normalized)
    normalized = _CONSECUTIVE.sub("\n\n", normalized)
    tm = _TIME.search(normalized)
    thinking_time = tm.group(1) if tm else None
    normalized = _TIME_STRIP.sub("<think", normalized)
    blocks = [b.strip() for b in _BLOCK.findall(normalized) if b.strip()]
    clean = _BLOCK.sub("", normalized)
    if _has_unclosed(normalized):
        gm = _GEMMA_THOUGHT_OPEN.search(clean)
        if gm:
            start = gm.start()
            leaked = _GEMMA_LEAD.sub("", clean[start:], count=1).strip()
            if start == 0 and leaked:
                blocks.append(leaked)
            clean = clean[:start]
        else:
            stray = _STRAY_OPENER.search(clean)
            if stray:
                clean = stray.group(1)
            else:
                clean = _OPENER_TO_END.sub("", clean)
    orphan = None if blocks else _ORPHAN.search(clean)
    if orphan and orphan.group(1).strip():
        blocks.append(orphan.group(1).strip())
        clean = clean[orphan.end():]
    clean = _ANY_CLOSE.sub("", clean)
    if len(blocks) > 1:
        blocks = ["\n\n".join(blocks)]
    return [unmask(b) for b in blocks], unmask(clean).strip(), thinking_time


def needs_split(text: Any) -> bool:
    """Cheap pre-check: would reader change text."""
    return isinstance(text, str) and bool(text) and bool(_ANY_TAG.search(text))


def split(content: Any, thinking: Any = "", thinking_time: Any = None) -> Dict[str, Any]:
    """Answer and reasoning as browser shows: {"content", "thinking", "thinking_time"}."""
    saved = str(thinking or "")
    if not isinstance(content, str):
        return {"content": content, "thinking": saved.strip(), "thinking_time": thinking_time}
    if not saved.strip() and not needs_split(content):
        return {"content": content, "thinking": "", "thinking_time": thinking_time}
    blocks, clean, tag_time = extract(content) if needs_split(content) else ([], content.strip(), None)
    parts = [p for p in (saved.strip(), blocks[0] if blocks else "") if p]
    return {"content": clean, "thinking": "\n\n".join(parts), "thinking_time": thinking_time or tag_time}


def split_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """One history row with reasoning split out (assistant rows).

    Returns new dict; input untouched.
    """
    if not isinstance(entry, dict) or entry.get("role") != "assistant":
        return entry
    meta = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
    out = dict(entry)
    new_meta = dict(meta)
    result = split(entry.get("content"), meta.get("thinking"), meta.get("thinking_time"))
    out["content"] = result["content"]
    if result["thinking"]:
        new_meta["thinking"] = result["thinking"]
    else:
        new_meta.pop("thinking", None)
    if result["thinking_time"]:
        new_meta["thinking_time"] = result["thinking_time"]
    rounds = meta.get("round_texts")
    if isinstance(rounds, list) and rounds:
        texts, thoughts = [], []
        saved = meta.get("round_thinking") if isinstance(meta.get("round_thinking"), list) else []
        for item in rounds:
            if isinstance(item, str) and needs_split(item):
                blocks, clean, _t = extract(item)
                texts.append(clean)
                thoughts.append(blocks[0] if blocks else "")
            else:
                texts.append(item)
                thoughts.append("")
        new_meta["round_texts"] = texts
        thoughts += [""] * (len(saved) - len(thoughts))
        new_meta["round_thinking"] = [
            "\n\n".join(p for p in (str(saved[i] or "").strip() if i < len(saved) else "", t) if p)
            for i, t in enumerate(thoughts)]
    new_meta["thinking_split"] = True
    out["metadata"] = new_meta
    return out
