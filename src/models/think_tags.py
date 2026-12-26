"""Think tags in model text: which mark reasoning, which are quoted in code.

One rule for the stream splitter, the saved text (thinking_normalize.py) and the browser (static/js/ui/widgets/
markdown.js maskCodeThinkTags; keep in step): a tag inside a code span or fence is text. Reads forward only, so a
half-arrived answer and the whole one agree.
- Fence: line start (spaces and ``>`` allowed), 3+ backticks or tildes; closed by a line-start run at least as long.
  Never closed = code to the end. A same-length backtick run on the opening line = a code span after all.
- Span: a backtick run, closed by the next run of the same length; a newline ends it.
- Reasoning: from an opener to the first closer, whatever is between.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

_NAMES = ("think", "thinking", "thought", "mm:think")
_NAME = r"(?:(?:mm:)?think(?:ing)?|thought)"
OPEN_TAG = re.compile(rf"<{_NAME}(?:\s[^<>]*)?>", re.IGNORECASE)
CLOSE_TAG = re.compile(rf"</{_NAME}\s*>", re.IGNORECASE)
_THINK_TAG = re.compile(rf"</?{_NAME}(?:\s[^<>]*)?>", re.IGNORECASE)
_TOKEN = re.compile(rf"\n|`+|~{{3,}}|</?{_NAME}(?:\s[^<>]*)?>|<\|channel>(?:thought)?|<channel\|>", re.IGNORECASE)
_LINE_LEAD = re.compile(r"[ \t>]*\Z")

CODE_MARK = "\ue000\ue001"

_TAG_HOLD_MAX = 64


class CodeState:
    """Are we inside a code span or fence? Fed left to right, any chunk size."""

    def __init__(self) -> None:
        self.lead = True
        self.fence = ""
        self.fence_line = False
        self.span = 0
        self._run = ""
        self._run_lead = False

    def _settle(self) -> None:
        run, self._run = self._run, ""
        if not run:
            return
        self.lead = False
        if self.fence:
            if run[0] != self.fence[0]:
                return
            if self.fence_line and run == self.fence and run[0] == "`":
                self.fence = ""
            elif not self.fence_line and self._run_lead and len(run) >= len(self.fence):
                self.fence = ""
        elif self.span:
            if run[0] == "`" and len(run) == self.span:
                self.span = 0
        elif self._run_lead and len(run) >= 3:
            self.fence, self.fence_line = run, True
        elif run[0] == "`":
            self.span = len(run)

    def feed(self, text: str) -> None:
        for piece in re.findall(r"\n|`+|~+|[^\n`~]+", text):
            char = piece[0]
            if char in "`~":
                if self._run and self._run[0] == char:
                    self._run += piece
                    continue
                self._settle()
                self._run, self._run_lead = piece, self.lead
                continue
            self._settle()
            if char == "\n":
                self.lead, self.fence_line, self.span = True, False, 0
            elif self.lead and not _LINE_LEAD.match(piece):
                self.lead = False

    def in_code(self) -> bool:
        """For what comes next, when that is no backtick or tilde."""
        self._settle()
        return bool(self.fence or self.span)


def mask_code_tags(text: str) -> str:
    """``text`` with every tag quoted in code made unreadable for tag regexes (``unmask`` undoes it)."""
    if not text or ("`" not in text and "~~~" not in text) or "<" not in text:
        return text
    out: List[str] = []
    state = CodeState()
    done = 0
    pos = 0
    closer = ""
    for match in _TOKEN.finditer(text):
        token = match.group(0)
        if token[0] != "<":
            continue
        low = token.lower()
        if closer:
            if low == "<channel|>" if closer == "channel" else low.startswith("</"):
                closer, state, pos = "", CodeState(), match.end()
            continue
        state.feed(text[pos:match.start()])
        pos = match.start()
        if state.in_code():
            out += (text[done:pos], CODE_MARK)
            done = pos + 1
        elif low == "<|channel>thought":
            closer = "channel"
        elif low[1] not in "/|c":
            closer = "think"
    out.append(text[done:])
    return "".join(out)


def unmask(text: str) -> str:
    return text.replace(CODE_MARK, "<") if text and CODE_MARK in text else text


class ThinkTagSplitter:
    """Answer text of one response as it arrives -> ``[(text, is_reasoning)]``."""

    def __init__(self) -> None:
        self.thinking = False
        self.reasoning_seen = False
        self.answer_seen = False
        self._closed = False
        self._carry = ""
        self._code = CodeState()

    def _hold(self, text: str) -> int:
        """Length of a trailing piece that may become a tag."""
        at = text.rfind("<", max(0, len(text) - _TAG_HOLD_MAX))
        if at < 0:
            return 0
        rest = text[at + 1:].lower()
        closing = rest.startswith("/")
        rest = rest[1:] if closing else rest
        partial = any(name.startswith(rest) for name in _NAMES) or re.match(rf"{_NAME}\s[^<>]*\Z", rest)
        return len(text) - at if partial and ">" not in rest else 0

    def feed(self, text: str) -> List[Tuple[str, bool]]:
        text, self._carry = self._carry + text, ""
        held = self._hold(text)
        if held:
            text, self._carry = text[:-held], text[-held:]
        return self._split(text)

    def take_carry(self) -> str:
        carry, self._carry = self._carry, ""
        return carry

    def flush(self) -> List[Tuple[str, bool]]:
        """End of the response: a tag never finished is text."""
        text, self._carry = self._carry, ""
        return [(text, self.thinking)] if text else []

    def _split(self, text: str) -> List[Tuple[str, bool]]:
        out: List[Tuple[str, bool]] = []
        answer = ""
        while text:
            if self.thinking:
                close = CLOSE_TAG.search(text)
                thought = text[:close.start()] if close else text
                if thought:
                    self.reasoning_seen = True
                    out.append((thought, True))
                if close is None:
                    break
                self.thinking, self._code, self._closed = False, CodeState(), True
                text = text[close.end():]
                continue
            if self._closed and not self.answer_seen:
                text = text.lstrip("\r\n")
                if not text:
                    break
                self._closed = False
            tag: Optional[re.Match] = _THINK_TAG.search(text)
            before = text[:tag.start()] if tag else text
            self._code.feed(before)
            answer += before
            if tag is None:
                break
            text = text[tag.end():]
            if self._code.in_code():
                self._code.feed(tag.group(0))
                answer += tag.group(0)
            elif tag.group(0)[1] != "/":
                if answer:
                    out.append((answer, False))
                    self.answer_seen, answer = self.answer_seen or bool(answer.strip()), ""
                self.thinking = True
            elif self.answer_seen or answer.strip():
                if not self.reasoning_seen:
                    answer += tag.group(0)
        if answer:
            self.answer_seen = self.answer_seen or bool(answer.strip())
            out.append((answer, False))
        return out
