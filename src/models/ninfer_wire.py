"""append-only turn replay (prefix / KV cache reuse on every host).

NInfer-all's hybrid prefix cache reuses 64-token KV blocks by content plus sparse recurrent-state
snapshots, so a resent prefix hits only while its rendered tokens match exactly (chat-completions.md: a changed
rendered input "can reuse only an earlier exact checkpoint"). A finished turn is replayed in every later
request exactly as it was sent: its late context (``pre``: the turn's context label, recall, rules delta,
runtime / date blocks, at the turn's own position after the earlier turns), the user row, its rounds with
their ``reasoning_content``, and the answer with its thinking. So every request starts with the bytes of the
one before, through the end of the previous turn; only the new turn's late context and message are new.
The one rewrite is compaction. Every agent turn is saved this way, on every host; thinking rides in it where
the route takes it back (``reasoning_effort.replay_thinking``; NInfer always, its ``preserve_thinking`` tells the
template whether to render closed turns' reasoning).

``head``: the chat's frozen always-on rules block (early, after the system prompt) as sent this turn; the next
turn sends the same bytes again (``frozen_rules``) and rule changes go late as a delta (``rules`` metadata).

Rows with images are saved too (``wire_media``): each image part becomes a ref (SHA-256, mime), its bytes
stored once, and replay rebuilds the identical data URL, so the engine's multimodal prefix match (token
types, MRoPE positions, SHA-256 of the image bytes, scheduling.md "Compatible prefixes") holds. Tool images
keep their first-sent form across rounds on NInfer (``loop_results._append_tool_results``). The user's own
image row lives in history; the record keeps its refs only to recognise it.

Also keeps each chat's last agent request (``remember_request``) so compaction can fork it on the same
model: same tools[] and messages plus one user row, a near full prefix hit (``fork_request``)."""
from __future__ import annotations

import hmac
import json
import logging
import time
from collections import OrderedDict
from hashlib import sha256
from typing import Any, Dict, List, Optional

from src.models import wire_media
from src.constants import (NINFER_FORK_MAX_CHATS, NINFER_FORK_TTL_SECONDS, NINFER_WIRE_KEY,
                           NINFER_WIRE_MAX_CHARS, NINFER_WIRE_VERSION, SAID_ONCE_KEY)

logger = logging.getLogger(__name__)

WIRE_ACTIVE = "_ninfer_wire_active"

_KEEP = ("role", "content", "tool_calls", "tool_call_id", "name", "reasoning_content")
# Metadata on a turn's late-context rows (value: the turn's context number): injected context, never
# summarized.
TURN_CONTEXT_KEY = "turn_context"
RULES_KEY = "rules"
# Metadata of a late row sent as "unchanged since turn N" (value N; agent loop_context unchanged_late_rows);
# the row's whole text rides under UNCHANGED_FULL_KEY (never saved) until send.
UNCHANGED_KEY = "unchanged_since"
UNCHANGED_FULL_KEY = "_unchanged_full"
# "sources" keeps untrusted gate armed on replay.
_META_KEEP = ("trusted", "source", "sources", "tool_gate_untrusted", "chat_taint", "secondhand", TURN_CONTEXT_KEY,
              RULES_KEY, "spill_path", UNCHANGED_KEY)
# Security: replay ``trusted: True`` rows only with valid server HMAC.
_SIG = "sig"


def _signature(wire: Dict[str, Any]) -> Optional[str]:
    from src.trust.approvals.scopes import _grant_key
    key = _grant_key()
    if key is None:
        return None
    try:
        body = json.dumps({k: v for k, v in wire.items() if k != _SIG}, ensure_ascii=False,
                          sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return None
    return hmac.new(key, ("ninfer-wire\x00" + body).encode("utf-8"), sha256).hexdigest()


def _signed(wire: Dict[str, Any]) -> bool:
    sig = wire.get(_SIG)
    if not isinstance(sig, str) or not sig:
        return False
    want = _signature(wire)
    return want is not None and hmac.compare_digest(sig, want)


def _claims_trust(message: Any) -> bool:
    if not isinstance(message, dict):
        return True
    if message.get("role") == "system":
        return True
    meta = message.get("metadata")
    return isinstance(meta, dict) and meta.get("trusted") is True


def _clean(message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Wire form of one message, None when not exactly saveable."""
    if not isinstance(message, dict):
        return None
    content = wire_media.pack(message.get("content"))
    if content is None and message.get("content") is not None:
        return None
    out = {k: message[k] for k in _KEEP if k in message}
    if "role" not in out:
        return None
    if "content" in out:
        out["content"] = content
    if message.get(SAID_ONCE_KEY):  # what the row says in short: whole again on replay once its earlier copy is gone
        out[SAID_ONCE_KEY] = [list(piece) for piece in message[SAID_ONCE_KEY]]
    meta = message.get("metadata")
    if isinstance(meta, dict):
        kept = {k: meta[k] for k in _META_KEEP if k in meta}
        if kept:
            out["metadata"] = kept
    return out


def _user_form(user: Any) -> bool:
    return isinstance(user, str) or (isinstance(user, list) and bool(user))


def _unsaveable(message: Any) -> str:
    """Why ``_clean`` refuses ``message`` (log text)."""
    if not isinstance(message, dict):
        return "not a message"
    if "role" not in message:
        return "no role"
    return f"{message.get('role')} row with a part not kept exactly (audio, remote or unstored image)"


def snapshot(messages: List[Dict[str, Any]], start: int, user_index: int, user_message: Any,
             final_content: str, final_reasoning: str = "",
             max_chars: int = NINFER_WIRE_MAX_CHARS, card_calls: Optional[List[str]] = None) -> Optional[Dict[str, Any]]:
    """Turn as the last request sent it, or None: ``pre`` (``messages[start:user_index]``, the turn's late context,
    each row tagged ``TURN_CONTEXT_KEY``), the user row, the rounds after it with their thinking, the answer
    (+ ``final_reasoning``), and ``head`` (the always-on rows marked ``_always_head``, [] = none). Kept
    byte-exact, secrets in the model's context included; the record lives only on the chat's own row and
    goes with the chat. A continuation turn's row is its system frame (stored, never in history): ``row``.
    ``card_calls`` (ids of the round that ended the turn on a card: ask_user, propose_plan): the card form:
    pre + user + the rounds before it as sent, ``card`` true; the card round itself is never sent back as
    calls (its results never reached the model): replay puts its trail record before the final text.
    """
    if card_calls is not None:
        messages = _without_card_round(messages, user_index, card_calls)
    messages = restore_unchanged(messages)
    if not (0 <= start <= user_index < len(messages)) or messages[user_index] is not user_message:
        logger.info("[ninfer-wire] turn not saved exactly: its row moved (compaction rewrote the turn)")
        return None
    user = wire_media.pack(messages[user_index].get("content"), store=False)
    if not _user_form(user) or not str(final_content or "").strip():
        logger.info("[ninfer-wire] turn not saved exactly: %s",
                    "no final answer text" if _user_form(user) else "turn row has a part not kept exactly")
        return None
    pre = [_clean(m) for m in messages[start:user_index]]
    post = [_clean(m) for m in messages[user_index + 1:]]
    head_src = [m for m in messages[:start] if isinstance(m, dict) and m.get("_always_head")]
    head = [_clean(m) for m in head_src]
    rows = [*messages[start:user_index], *messages[user_index + 1:], *head_src]
    bad = [m for m, c in zip(rows, [*pre, *post, *head]) if c is None]
    if bad:
        logger.info("[ninfer-wire] turn not saved exactly: %s", _unsaveable(bad[0]))
        return None
    number = next((r["metadata"][TURN_CONTEXT_KEY] for r in pre
                   if isinstance((r.get("metadata") or {}).get(TURN_CONTEXT_KEY), int)), True)
    for r in pre:
        r["metadata"] = {**(r.get("metadata") or {}), TURN_CONTEXT_KEY: number}
    final: Dict[str, Any] = {"content": str(final_content)}
    if str(final_reasoning or "").strip():
        final["reasoning_content"] = str(final_reasoning)
    wire = {"v": NINFER_WIRE_VERSION, "pre": pre, "user": user, "post": post, "final": final, "head": head}
    if card_calls is not None:
        wire["card"] = True
    if messages[user_index].get("role") == "system":
        wire["row"] = _clean(messages[user_index])
    try:
        size = len(json.dumps(wire, ensure_ascii=False))
    except (TypeError, ValueError):
        return None
    if size > max_chars:
        logger.info("[ninfer-wire] turn not saved exactly: %d chars over the %d limit", size, max_chars)
        return None
    sig = _signature(wire)
    if sig:
        wire[_SIG] = sig
    elif any(_claims_trust(m) for m in (*pre, *post, *head, *([wire["row"]] if "row" in wire else []))):
        # Replay would refuse it (``_valid``).
        logger.info("[ninfer-wire] turn not saved exactly: it holds system rows and no signing key is set")
        return None
    return wire


def _without_card_round(messages: List[Dict[str, Any]], user_index: int, ids: List[str]) -> List[Dict[str, Any]]:
    """``messages`` cut before the card round's assistant call (and its results), when it is there."""
    want = set(ids or ())
    for i in range(len(messages) - 1, user_index, -1):
        m = messages[i]
        if m.get("role") != "assistant" or not m.get("tool_calls"):
            continue
        got = {str(c.get("id")) for c in m["tool_calls"] if isinstance(c, dict)}
        if got and want and got <= want:
            return messages[:i]
        break
    return messages


def _valid(md: Any) -> Optional[Dict[str, Any]]:
    wire = md.get(NINFER_WIRE_KEY) if isinstance(md, dict) else None
    if not isinstance(wire, dict) or wire.get("v") != NINFER_WIRE_VERSION:
        return None
    if not all(isinstance(wire.get(k), list) for k in ("pre", "post", "head")):
        return None
    final = wire.get("final")
    if not _user_form(wire.get("user")) or not isinstance(final, dict) or not isinstance(final.get("content"), str):
        return None
    row = wire.get("row")
    if row is not None and (not isinstance(row, dict) or row.get("role") != "system"
                            or row.get("content") != wire["user"]):
        return None
    if not _signed(wire) and any(_claims_trust(m) for m in (*wire["pre"], *wire["post"], *wire["head"],
                                                             *([row] if row else []))):
        logger.warning("[ninfer-wire] unsigned saved turn claims trust; sending the trail instead")
        return None
    return wire


def restore_unchanged(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Shortened rows whole again when the copy they point at has left the context."""
    from src.agent.context.said_once import restore
    messages = restore(messages)
    if not any(isinstance(m, dict) and UNCHANGED_FULL_KEY in m for m in messages or ()):
        return messages
    have = set()
    for m in messages:
        meta = m.get("metadata") if isinstance(m, dict) else None
        if isinstance(meta, dict) and type(meta.get(TURN_CONTEXT_KEY)) is int and UNCHANGED_KEY not in meta:
            have.add((meta.get("source"), meta[TURN_CONTEXT_KEY]))
    out = []
    for m in messages:
        if isinstance(m, dict) and UNCHANGED_FULL_KEY in m:
            meta = m.get("metadata") or {}
            if (meta.get("source"), meta.get(UNCHANGED_KEY)) not in have:
                m = {**m, "content": m[UNCHANGED_FULL_KEY],
                     "metadata": {k: v for k, v in meta.items() if k != UNCHANGED_KEY}}
        out.append(m)
    return out


def strip(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rows minus saved wire, so context doesn't carry turns twice."""
    out = []
    for m in messages:
        md = m.get("metadata")
        if isinstance(md, dict) and NINFER_WIRE_KEY in md:
            m = {**m, "metadata": {k: v for k, v in md.items() if k != NINFER_WIRE_KEY}}
        out.append(m)
    return out


def _is_untrusted(message: Dict[str, Any]) -> bool:
    return isinstance(message.get("metadata"), dict) and message["metadata"].get("trusted") is False


def _anchor(messages: List[Dict[str, Any]], index: int, user_text: Any) -> Optional[int]:
    """Index of user row answered by assistant row at ``index`` (``user_text``: saved wire form)."""
    for j in range(index - 1, -1, -1):
        m = messages[j]
        if m.get("role") == "user" and _is_untrusted(m):
            continue
        if m.get("role") == "user" and (m.get("metadata") or {}).get("trusted") is not False \
                and wire_media.same(m.get("content"), user_text):
            return j
        return None
    return None


def _continuation_anchor(messages: List[Dict[str, Any]], index: int, wire: Dict[str, Any]) -> bool:
    """Continuation turn (no user row of its own): signed wire with its frame on a server-written continuation
    answer right after an earlier answer or a saved user row the turn woke on (lead steer, walk click,
    question answer: saved, then a wakeup; the row was in the request before the late context), or as the first turn
    a compaction kept."""
    if "row" not in wire or not _signed(wire):
        return False
    md = messages[index].get("metadata") or {}
    if not isinstance(md.get("continuation"), dict):
        return False
    prev = next((m for m in reversed(messages[:index]) if not _is_untrusted(m)), None)
    if prev is None:
        return False
    from src.agent.context.compactor import is_compaction_summary
    return prev.get("role") in ("assistant", "user") or is_compaction_summary(prev)


def _anchored(messages: List[Dict[str, Any]], index: int, wire: Dict[str, Any]) -> bool:
    if "row" in wire:
        return _continuation_anchor(messages, index, wire)
    return _anchor(messages, index, wire["user"]) is not None


_REPORTED: Dict[str, None] = {}


def _first_report(wire: Dict[str, Any]) -> bool:
    """Once per saved turn (context is built several times a turn)."""
    key = str(wire.get(_SIG) or id(wire))
    if key in _REPORTED:
        return False
    if len(_REPORTED) > 1000:
        _REPORTED.clear()
    _REPORTED[key] = None
    return True


def _media_present(wire: Dict[str, Any]) -> bool:
    return all(wire_media.available(m.get("content")) for m in (*wire["pre"], *wire["post"])
               if isinstance(m, dict))


def mark(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag (``WIRE_ACTIVE``) assistant rows ``expand`` will replace."""
    out = list(messages)
    for i, m in enumerate(messages):
        if m.get("role") != "assistant" or (m.get("metadata") or {}).get("stopped"):
            continue
        wire = _valid(m.get("metadata"))
        if wire is not None and not _media_present(wire):
            if _first_report(wire):
                logger.info("[ninfer-wire] saved turn not replayed (trail instead): an image file is missing")
            continue
        if wire is not None and _anchored(messages, i, wire):
            out[i] = {**m, "metadata": {**m["metadata"], WIRE_ACTIVE: True}}
        elif wire is not None and _first_report(wire):
            prev = next((p for p in reversed(messages[:i]) if not _is_untrusted(p)), {})
            logger.info("[ninfer-wire] saved turn not replayed (trail instead): %s",
                        "continuation answer without its frame anchor" if "row" in wire
                        else f"its user row changed or is missing (row before it: {prev.get('role')})")
    return out


def _part(message: Dict[str, Any], kind: str, trail_mark: str) -> Dict[str, Any]:
    part = {k: v for k, v in message.items() if k != "metadata"}
    if isinstance(part.get("content"), list):
        # checked by mark (_media_present); a file lost since: the text parts alone
        part["content"] = wire_media.unpack(part["content"]) or [
            p for p in part["content"] if isinstance(p, dict) and p.get("type") == "text"]
    part["metadata"] = {**(message.get("metadata") or {}), trail_mark: kind}
    return part


def expand(messages: List[Dict[str, Any]], trail_mark: str, trail_original: str,
           card_trail=None) -> List[Dict[str, Any]]:
    """Context messages with saved wire replayed: each turn as sent, its late context
    before its user row. ``card_trail(metadata)``: the trail record of a card-ended turn's last round (passed
    in by the caller; agent layer)."""
    anchors: Dict[int, Dict[str, Any]] = {}
    for i, m in enumerate(messages):
        wire = _valid(m.get("metadata")) if (m.get("metadata") or {}).get(WIRE_ACTIVE) else None
        anchor = _anchor(messages, i, wire["user"]) if wire and "row" not in wire else None
        if anchor is not None:
            anchors[anchor] = wire
    out: List[Dict[str, Any]] = []
    for i, m in enumerate(messages):
        md = m.get("metadata") or {}
        if i in anchors:
            out.extend(_part(p, "before", trail_mark) for p in anchors[i]["pre"])
            out.append(m)
            continue
        if md.get(WIRE_ACTIVE):
            wire = _valid(md)
            if "row" in wire:
                out.extend(_part(p, "before", trail_mark) for p in (*wire["pre"], wire["row"]))
            out.extend(_part(p, "before", trail_mark) for p in wire["post"])
            if wire.get("card") and card_trail is not None:
                record = card_trail(md)
                if record is not None:
                    out.append(record)
            row = {k: v for k, v in m.items() if k != "metadata"}
            row_md = {k: v for k, v in md.items() if k not in (WIRE_ACTIVE, NINFER_WIRE_KEY)}
            final = wire["final"]
            if m.get("content") != final["content"]:
                row_md[trail_original] = m.get("content")
                row["content"] = final["content"]
            row.pop("reasoning_content", None)
            if final.get("reasoning_content"):
                row["reasoning_content"] = final["reasoning_content"]
            row["metadata"] = row_md
            out.append(row)
            continue
        out.append(m)
    return strip(out)


def frozen_rules(messages: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The chat's frozen always-on head and what the model has been told, from the turns ``mark`` would replay:
    {"head": [rows as sent], "told": {rule id: text}}, or None (no replayed turn saved one: freeze anew).
    ``head`` comes from the newest such turn; ``told`` = its lines, then every rules delta in the late
    context of the replayed turns that carried the same head, oldest first."""
    wires = [_valid(m.get("metadata")) for m in mark(messages)
             if (m.get("metadata") or {}).get(WIRE_ACTIVE)]
    wires = [w for w in wires if w is not None]
    if not wires:
        return None
    head = wires[-1]["head"]
    told: Dict[str, str] = {}
    for row in head:
        told.update(_lines(((row.get("metadata") or {}).get(RULES_KEY) or {}).get("lines")))
    for wire in wires:
        if wire["head"] != head:
            continue
        for row in wire["pre"]:
            delta = (row.get("metadata") or {}).get(RULES_KEY) or {}
            told.update(_lines(delta.get("add")))
            for key in _lines(delta.get("drop")):
                told.pop(key, None)
    return {"head": [dict(r) for r in head], "told": told}


def _lines(value: Any) -> Dict[str, str]:
    """[[id, text], ...] metadata as {id: text} (malformed entries skipped)."""
    out: Dict[str, str] = {}
    for entry in value if isinstance(value, list) else ():
        if isinstance(entry, list) and len(entry) == 2 and all(isinstance(x, str) for x in entry):
            out[entry[0]] = entry[1]
    return out


_LAST: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()


def _route(url: str) -> str:
    from src.models.llm.providers import _normalize_openai_chat_url
    return _normalize_openai_chat_url(url)


def remember_request(url: str, model: str, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]],
                     *, session_id: Optional[str], workload: str = "foreground", purpose: str = "") -> bool:
    """Keep a chat's agent round as sent to stream_llm (NInfer only); True when kept. Never raises."""
    try:
        from src.constants import LOCAL_OUTPUT_CAP_AGENT_PURPOSES
        if not session_id or not tools or not messages or str(workload).lower() == "background":
            return False
        if str(purpose or "").split(":", 1)[0] not in LOCAL_OUTPUT_CAP_AGENT_PURPOSES:
            return False
        from src.models.reasoning_effort import is_ninfer_route
        if not is_ninfer_route(url, model):
            return False
        from src.models import conversation
        key = str(conversation.resolve(session_id))
        _LAST[key] = {"url": url, "model": model, "at": time.monotonic(),
                      "messages": [dict(m) if isinstance(m, dict) else m for m in messages],
                      "tools": list(tools)}
        _LAST.move_to_end(key)
        while len(_LAST) > NINFER_FORK_MAX_CHATS:
            _LAST.popitem(last=False)
        return True
    except Exception:
        logger.debug("[ninfer-wire] last request not kept", exc_info=True)
        return False


def last_request(session_id: Optional[str], url: str, model: str) -> Optional[Dict[str, Any]]:
    """The chat's last agent request on ``url`` / ``model`` (same route), or None (none, stale, other model)."""
    hit = _LAST.get(str(session_id or ""))
    if not hit or time.monotonic() - hit["at"] > NINFER_FORK_TTL_SECONDS:
        return None
    try:
        if hit["model"] != model or _route(hit["url"]) != _route(url):
            return None
    except Exception:
        return None
    return hit


def fork_request(session_id: Optional[str], url: str, model: str, ask: str) -> Optional[Dict[str, Any]]:
    """Last agent request plus one user row ``ask``: {url, model, messages, tools}, or None."""
    hit = last_request(session_id, url, model)
    if hit is None:
        return None
    return {"url": hit["url"], "model": hit["model"], "tools": list(hit["tools"]),
            "messages": [*hit["messages"], {"role": "user", "content": ask}]}


def forget_session(session_id: Optional[str]) -> None:
    """Drop the chat's kept request (chat trashed or deleted: it may hold what the chat held)."""
    from src.models.conversation import chat_of
    sid = str(session_id or "")
    for key in [k for k in _LAST if chat_of(k) == sid]:
        _LAST.pop(key, None)


def forget_requests() -> None:
    """Tests: drop kept requests."""
    _LAST.clear()
