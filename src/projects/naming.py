"""Project name from its goal (New project without a name)."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from src import constants as C

logger = logging.getLogger(__name__)

_PROMPT = ("Name this project in 2 to 5 words, like a folder name: plain words, no quotes, no punctuation "
           "at the end, same language as the goal. Answer with the name only.")


_CLAUSE = re.compile(r"\s*(?:[:;,.!?(\[]|\s[-–—]\s)")
# words a cut name must not end on ("Plan a bike tour across")
_DANGLING = frozenset("a an the and or but of to for with without in on at by from into onto across over under "
                      "about after before between through via per than so that which who".split())


def fallback_name(goal: Any) -> str:
    """The goal's first clause (first line, up to , ; : . or a dash), its first words, never ending on a
    dangling article / preposition / conjunction; trimmed to the name limit."""
    line = next((ln.strip() for ln in str(goal or "").splitlines() if ln.strip()), "")
    line = re.sub(r"^[-*#>\d.)\s]+", "", line)
    clause = _CLAUSE.split(line, maxsplit=1)[0].strip() or line
    words = clause.split()[:C.PROJECT_NAME_SUGGEST_WORDS]
    while len(words) > 1 and words[-1].lower().strip(".,;:-") in _DANGLING:
        words.pop()
    name = " ".join(words).strip(" .,;:-")
    while len(name) > C.PROJECT_NAME_MAX and " " in name:
        name = name.rsplit(" ", 1)[0]
    name = name[:C.PROJECT_NAME_MAX]
    return (name[:1].upper() + name[1:]) if name else "New project"


def _clean(answer: Any) -> str:
    """First non-empty line of the model answer (think blocks dropped), without wrapping quotes / markup."""
    from src.models.text_helpers import strip_helper_reply
    line = next((ln.strip() for ln in strip_helper_reply(answer).splitlines() if ln.strip()), "")
    line = line.strip(" \t\"'`*_#.").strip()
    if not line or len(line) > C.PROJECT_NAME_MAX or re.search(r"[\x00-\x1f\x7f]", line):
        return ""
    return line


async def suggest_name(owner: Any, goal: Any) -> str:
    """One small utility-model call; the goal's first words when it fails, is slow or answers junk."""
    goal = str(goal or "").strip()
    if not goal:
        return "New project"
    try:
        from src.models.llm_core import helper_max_tokens
        from src.models.task_endpoint import task_llm_call_async
        answer = await asyncio.wait_for(task_llm_call_async(
            [{"role": "system", "content": _PROMPT}, {"role": "user", "content": goal[:2000]}],
            owner=owner or None, foreground=True, max_tokens=helper_max_tokens(C.PROJECT_NAME_SUGGEST_TOKENS),
            timeout=C.PROJECT_NAME_SUGGEST_TIMEOUT_SECONDS, max_retries=1,
            reasoning_fallback=False,  # reasoning is never a name
        ), timeout=C.PROJECT_NAME_SUGGEST_TIMEOUT_SECONDS + 2)
        name = _clean(answer)
        if name:
            return name
    except Exception as exc:
        logger.info("Project name suggestion fell back: %s", type(exc).__name__)
    return fallback_name(goal)
