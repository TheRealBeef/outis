"""per-turn recall blocks (memories, entities, wiki, related) and the always-on set, each fitted to a size.

Recall is per turn (sent at the turn's position after the history, then kept there: on NInfer a later turn
replays it as sent, ``src/models/ninfer_wire.py``) and has a per-turn budget,
``RECALL_TURN_BUDGET_TOKENS`` (:func:`recall_limit`; never above one tool result, ``src/tools/budget.py``):
relevance picks and orders the items, the budget caps how many ride inline. Over it the full text spills to
the chat's tool-output folder (``src/tools/output_spill.py``) and the lowest-ranked items drop inline until
it fits, with a pointer line naming the file. The always-on set keeps the tool-result size (rules are never
cut for budget) and sits early: on NInfer it is frozen per chat, changes go late (:func:`place_always_on`).
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional


logger = logging.getLogger(__name__)

POINTER_LABEL = "recall: full copy"
READ_TOOL = "read_file"


def pointer_text(path: str) -> str:
    """Model-facing sentence for a recall spill."""
    return (f"Recall was larger than fits here; lowest-ranked items are left out above. Full text saved to "
            f"{path}; read it with {READ_TOOL} (offset / limit) if needed.")


def pointer_path(msg: Optional[Dict[str, Any]]) -> Optional[str]:
    """Spill path a pointer message names, else None."""
    return ((msg or {}).get("metadata") or {}).get("spill_path") or None


def _size(msgs: List[Optional[Dict[str, Any]]]) -> int:
    return sum(len(str(m.get("content") or "")) for m in msgs if m)


def result_limit(window_tokens: int = 0) -> int:
    """Tool-result size for the model window (0 = unknown: full size)."""
    from src.tools.budget import for_window
    return for_window(window_tokens).result_chars


def recall_limit(sess: Any) -> int:
    """Per-turn recall size in chars: ``RECALL_TURN_BUDGET_TOKENS`` (chars per token as the estimator
    counts), never above :func:`session_limit`."""
    from src.constants import RECALL_TURN_BUDGET_TOKENS, TOKEN_ESTIMATE_CHAR_FACTOR
    return min(session_limit(sess), int(RECALL_TURN_BUDGET_TOKENS / TOKEN_ESTIMATE_CHAR_FACTOR))


def session_limit(sess: Any) -> int:
    """:func:`result_limit` for the session's model window."""
    try:
        from src.models.context import cached_context_length
        window = cached_context_length(getattr(sess, "endpoint_url", "") or "", getattr(sess, "model", "") or "")
    except Exception:
        window = 0
    return result_limit(window if isinstance(window, int) else 0)


def fit(blocks: List[Dict[str, Any]], *, limit: int, owner: Optional[str] = None,
        session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Messages for ``blocks`` (``{"items": best first, "build": items -> msg | None}``, highest priority
    first). Over ``limit`` chars: spill all, drop lowest-ranked items from the lowest-priority block first.
    The pointer is late (per turn) like every recall block."""
    return _fit(blocks, limit=limit, owner=owner, session_id=session_id)[0]


def _fit(blocks: List[Dict[str, Any]], *, limit: int, owner: Optional[str], session_id: Optional[str],
         pinned: bool = False) -> tuple:
    """(:func:`fit` messages, real spill path or None). ``pinned``: the always-on set's file
    (``output_spill.pinned_file_paths``: named by its content, never pruned, goes with the chat's folder)."""
    builds: List[Callable[[list], Optional[Dict[str, Any]]]] = [b["build"] for b in blocks]
    items = [list(b.get("items") or []) for b in blocks]
    msgs = [build(its) if its else None for build, its in zip(builds, items)]
    if _size(msgs) <= limit:
        return [m for m in msgs if m], None
    from src.tools.output_spill import pinned_file_paths, spill_file_paths
    full = "\n\n".join(str(m.get("content") or "") for m in msgs if m)
    outside = any((m.get("metadata") or {}).get("tool_gate_untrusted") for m in msgs if m)
    saved = None
    if pinned:
        from src.constants import ALWAYS_ON_SPILL_STEM
        saved = pinned_file_paths(full, owner=owner, session_id=session_id, stem=ALWAYS_ON_SPILL_STEM)
    if saved is None:
        saved = spill_file_paths(full, owner=owner, session_id=session_id, markdown=True,
                                 outside="recall output" if outside else None)
    if saved is None:
        return [m for m in msgs if m], None
    path, real = saved
    from src.trust.prompt_security import untrusted_context_message
    pointer = untrusted_context_message(POINTER_LABEL, pointer_text(path), arm_tool_gate=False)
    pointer["metadata"]["spill_path"] = path
    pointer["_placement"] = "late"
    room = max(limit - len(pointer["content"]), 0)
    for idx in reversed(range(len(blocks))):
        if _size(msgs) <= room:
            break
        others = _size(msgs[:idx] + msgs[idx + 1:])
        lo, hi = 0, len(items[idx])
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if others + _size([builds[idx](items[idx][:mid])]) <= room:
                lo = mid
            else:
                hi = mid - 1
        items[idx] = items[idx][:lo]
        msgs[idx] = builds[idx](items[idx]) if items[idx] else None
    return [m for m in msgs if m] + [pointer], real


def fit_profile(items: List[Dict[str, Any]], build: Callable[[list], Optional[Dict[str, Any]]], *,
                limit: int, owner: Optional[str] = None, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Always-on set through :func:`fit`. Over ``limit`` the whole set goes to the chat's pinned file
    (same text, same path: the pointer's bytes never change; kept while the chat's folder exists, so a frozen
    head that names it stays true); without a chat folder an ordinary spill."""
    msg = build(items) if items else None
    if not msg:
        return []
    if len(str(msg.get("content") or "")) <= limit:
        return [msg]
    return _fit([{"items": items, "build": build}], limit=limit, owner=owner, session_id=session_id,
                pinned=True)[0]


def place_always_on(msgs_lists, always: Optional[Dict[str, Any]], *, head_tools: Any, offered: Any,
                    frozen: Optional[Dict[str, Any]], freeze: bool, limit: int, owner: Optional[str] = None,
                    session_id: Optional[str] = None) -> List[Dict[str, str]]:
    """The always-on block for this turn in each of ``msgs_lists`` (in place), returns the shown rows.

    Early (after the leading system rows, before the summary and history), in place of the one
    ``build_context_preface`` made. ``freeze`` (a chat turn: append-only replay on every host): the chat's block
    is frozen, so its bytes repeat every turn: ``frozen`` (``ninfer_wire.frozen_rules``: the head an earlier
    replayed turn sent + what the model has been told) or, without one, rendered now with the ``When using``
    sections of ``head_tools`` (the fixed tools[]). Lines that changed since (edits, saved rules, a granted tool's
    section: ``offered``) go late as one delta message (``library.delta_message``), kept in history. Without ``freeze`` (no chat) the
    block is rendered now for ``offered``."""
    from src.vault import library, operators, uses
    items = list((always or {}).get("items") or [])
    project = (always or {}).get("project") or ""

    def build(tools):
        return fit_profile(items, lambda its: library.message(its, project, tools=tools),
                           limit=limit, owner=owner, session_id=session_id) if items else []

    delta = None
    if not freeze:
        head = build(offered)
        shown = uses.shown_in(head)
    else:
        if frozen is None:
            head = build(head_tools)
            told: Dict[str, str] = {}
            for row in head:
                for key, text in (((row.get("metadata") or {}).get("rules") or {}).get("lines") or ()):
                    told[key] = text
        else:
            head = [{k: v for k, v in r.items()} for r in frozen.get("head") or ()]
            told = dict(frozen.get("told") or {})
        current = {i["item"]: i for i in items}
        desired = operators.shown(items, offered) if items else []
        added = [i for i in desired if i["item"] not in told]
        dropped = [{"item": key, "text": text} for key, text in told.items() if key not in current]
        delta = library.delta_message(added, dropped, project, offered)
        shown = library.shown_rows([i for i in desired if i["item"] in told]) + uses.shown_in([delta] if delta else [])
    for row in head:
        row.pop("_placement", None)
        row["_always_head"] = True
    for msgs in msgs_lists:
        _replace_head(msgs, [dict(r) for r in head])
        if delta is not None:
            at = next((n for n in range(len(msgs) - 1, -1, -1) if msgs[n].get("role") == "user"), len(msgs))
            msgs.insert(at, dict(delta))
    return shown


def _replace_head(msgs: List[Dict[str, Any]], head: List[Dict[str, Any]]) -> None:
    """``head`` where the preface's always-on message (and its spill pointer) was, else after the leading
    system rows (before a compaction summary)."""
    from src.agent.context.compactor import is_compaction_summary
    from src.vault import library
    at = next((n for n, m in enumerate(msgs) if isinstance(m, dict)
               and (m.get("metadata") or {}).get("source") == library.ALWAYS_LABEL), None)
    drop = 0
    if at is None:
        at = 0
        while at < len(msgs) and msgs[at].get("role") == "system" and not is_compaction_summary(msgs[at]):
            at += 1
    else:
        drop = 1
        nxt = msgs[at + 1] if at + 1 < len(msgs) else None
        if nxt and pointer_path(nxt):
            drop = 2
    msgs[at:at + drop] = head


