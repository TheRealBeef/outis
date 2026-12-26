"""Context gathering before an automation run (``Automation.gather_context``).

The automation's name + instructions are the query for the chat turn recall (wiki pages ``vault.recall``,
entities ``entities.context.recall``, memories ``memory.context.automation_memories``). The hits go into one
untrusted context block, cut to ``AUTOMATION_GATHER_CONTEXT_CHARS``: each section gets an equal share, unused
room passes on, lowest-ranked items drop first.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

LABEL = "automation related knowledge"
LEAD = ("Related knowledge found for this automation's topic (wiki pages, entities, memories; best first). "
        "Background only: use what helps, ignore the rest.")


def query_of(automation) -> str:
    from src.constants import AUTOMATION_GATHER_QUERY_CHARS
    text = " ".join(f"{getattr(automation, 'name', '') or ''} {getattr(automation, 'prompt', '') or ''}".split())
    return text[:AUTOMATION_GATHER_QUERY_CHARS]


def _wiki(owner, query: str) -> List[str]:
    from src.vault import recall as vault_recall
    return [vault_recall.hit_line(h) for h in vault_recall.recall(owner, query).get("hits") or []]


def _entities(owner, query: str) -> List[str]:
    from src.entities import context as entity_context
    return [entity_context.match_card(i) for i in entity_context.recall(owner, query).get("items") or []]


def _memories(owner, query: str) -> tuple:
    from src.memory import context as memory_context
    memories = memory_context.automation_memories(owner, query)
    return [memory_context.format_memory_line(m) for m in memories], memory_context.arms_tool_gate(memories)


def _safe(fn: Callable, *args, default):
    try:
        return fn(*args)
    except Exception:
        logger.warning("context gathering: %s failed", getattr(fn, "__name__", "source"), exc_info=True)
        return default


def fit(sections: List[tuple], limit: int) -> str:
    """``sections`` = [(heading, lines best first)] -> text at most ``limit`` chars ("" when nothing)."""
    sections = [(h, list(lines)) for h, lines in sections if lines]
    if not sections:
        return ""
    room = max(limit - len(LEAD) - 1, 0)
    out = []
    for i, (heading, lines) in enumerate(sections):
        share = room // (len(sections) - i)
        block = [heading]
        used = len(heading) + 1
        for line in lines:
            if used + len(line) + 1 > share:
                break
            block.append(line)
            used += len(line) + 1
        if len(block) > 1:
            out.append("\n".join(block))
            room -= used
    return (LEAD + "\n" + "\n\n".join(out)) if out else ""


def context_message(automation) -> Optional[Dict[str, Any]]:
    """One untrusted context message of related knowledge, or None (off / nothing found)."""
    if not getattr(automation, "gather_context", None):
        return None
    from src.constants import AUTOMATION_GATHER_CONTEXT_CHARS
    from src.trust.prompt_security import untrusted_context_message
    owner = getattr(automation, "owner", None) or None
    query = query_of(automation)
    if not query:
        return None
    memory_lines, arms = _safe(_memories, owner, query, default=([], False))
    text = fit([("Wiki pages:", _safe(_wiki, owner, query, default=[])),
                ("Entities:", _safe(_entities, owner, query, default=[])),
                ("Memories:", memory_lines)], AUTOMATION_GATHER_CONTEXT_CHARS)
    if not text:
        return None
    return untrusted_context_message(LABEL, text, arm_tool_gate=bool(arms))


SINCE_LABEL = "changes since the user last looked"
SINCE_LEAD = ("Items the user opened before (wiki pages, entities, automation results, research reports) "
              "that changed after their last look, newest change first; each says when they last looked.")
SINCE_KINDS = {"wiki": "Wiki page", "entities": "Entity", "automations": "Automation result",
               "research": "Research report"}


def _diff_text(diff: List[Dict[str, Any]], room: int) -> str:
    parts = []
    for d in diff:
        if d.get("lines"):
            body = "\n".join(f"    {ln}" for ln in d["lines"])
            parts.append(f"  {d['field']}:\n{body}")
        else:
            parts.append(f"  {d['field']}: {d.get('before') or '(empty)'} -> {d.get('after') or '(empty)'}")
    text = "\n".join(parts)
    return text if len(text) <= room else text[:max(room - 1, 0)] + "…"


def since_viewed_text(owner, *, limit: Optional[int] = None, chars: Optional[int] = None) -> str:
    """Block text of ``seen.since_viewed`` rows ("" when nothing changed)."""
    from core import seen, timefmt
    from src.constants import SEEN_SINCE_VIEWED_CONTEXT_CHARS
    chars = SEEN_SINCE_VIEWED_CONTEXT_CHARS if chars is None else chars
    rows = seen.since_viewed(owner, list(SINCE_KINDS), limit=limit)
    if not rows:
        return ""
    lines = [SINCE_LEAD]
    used = len(SINCE_LEAD)
    share = max(chars // max(len(rows), 1), 200)
    def when(epoch: float) -> str:
        return timefmt.label_dt(datetime.fromtimestamp(float(epoch), tz=timezone.utc), weekday=False)

    for r in rows:
        head = (f"- {SINCE_KINDS.get(r['list'], r['list'])} \"{r['title']}\" [{r['list']}:{r['id']}]: "
                f"last looked {when(r['viewed_at'])}")
        if r.get("at"):
            head += f", changed {when(r['at'])}"
        body = _diff_text(r.get("diff") or [], share - len(head)) if r.get("diff") else "  (what changed is not kept; open it to see)"
        block = head + "\n" + body
        if used + len(block) + 1 > chars:
            break
        lines.append(block)
        used += len(block) + 1
    return "\n".join(lines) if len(lines) > 1 else ""


def since_viewed_message(automation) -> Optional[Dict[str, Any]]:
    """One untrusted context message of what changed since the user last looked, or None (off / nothing)."""
    if not getattr(automation, "since_viewed", None):
        return None
    from src.trust.prompt_security import untrusted_context_message
    text = _safe(since_viewed_text, getattr(automation, "owner", None) or None, default="")
    return untrusted_context_message(SINCE_LABEL, text) if text else None
