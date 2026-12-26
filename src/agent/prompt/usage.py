"""Context meter figure for header pill, message ring, compaction."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from src.models.context import estimate_tokens

logger = logging.getLogger(__name__)

BREAKDOWN_KEYS = ("system", "tools", "injected", "summary", "messages")
# "injected" per knowledge kind; "other" = web, files, wizard, date, ...
INJECTED_KEYS = ("always", "atoms", "sections", "howto", "entities", "related", "other")


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(item.get("text") or "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        )
    return ""


def _is_injected(msg: Dict[str, Any]) -> bool:
    """Per-turn context Outis adds around chat."""
    if msg.get("_agent_injected") or msg.get("_placement") == "late":
        return True
    meta = msg.get("metadata")
    if isinstance(meta, dict) and meta.get("turn_trail"):
        return False
    if isinstance(meta, dict) and meta.get("trusted") is False:
        return True
    from src.trust.prompt_security import GUARD_OPEN
    text = _content_text(msg.get("content")).lstrip()
    return GUARD_OPEN in text or text.startswith("[Context")


def _injected_kind(msg: Dict[str, Any]) -> str:
    """INJECTED_KEYS bucket from the message's source label (never its text)."""
    from src.entities import context as entity_context, related as entity_related
    from src.memory.context import RETRIEVED_LABEL
    from src.skills.injection import SKILLS_LABEL, UNTRUSTED_SKILLS_LABEL
    from src.vault.recall import LABEL as WIKI_LABEL
    from src.vault.library import ALWAYS_DELTA_LABEL, ALWAYS_LABEL
    meta = msg.get("metadata") if isinstance(msg.get("metadata"), dict) else {}
    source = meta.get("source")
    if meta.get("spill_path"):
        return "other" if msg.get("_placement") == "late" else "always"
    return {ALWAYS_LABEL: "always", ALWAYS_DELTA_LABEL: "always", RETRIEVED_LABEL: "atoms", WIKI_LABEL: "sections",
            SKILLS_LABEL: "howto", UNTRUSTED_SKILLS_LABEL: "howto",
            entity_context.LABEL: "entities", entity_context.RECALL_LABEL: "entities",
            entity_related.LABEL: "related"}.get(source, "other")


def injected_breakdown(messages: Iterable[Any]) -> Dict[str, int]:
    """Est. tokens of the ``injected`` part per INJECTED_KEYS kind; sums to ``injected``."""
    out = {key: 0 for key in INJECTED_KEYS}
    for msg in messages or ():
        if isinstance(msg, dict) and msg.get("role") == "user" and _is_injected(msg):
            out[_injected_kind(msg)] += estimate_tokens([msg])
    return out


def prompt_breakdown(messages: Iterable[Any], tools: Optional[List[Dict]] = None) -> Dict[str, int]:
    """Est. tokens per part of one request."""
    from src.agent.context.compactor import is_compaction_summary
    from src.models.generation_budget import estimate_tool_schema_tokens

    out = {key: 0 for key in BREAKDOWN_KEYS}
    for msg in messages or ():
        if not isinstance(msg, dict):
            continue
        tokens = estimate_tokens([msg])
        role = msg.get("role")
        if role == "system":
            # untrusted context never in system role; ignore merged flags
            key = "summary" if is_compaction_summary(msg) else "system"
        elif role == "user" and _is_injected(msg):
            key = "injected"
        else:
            key = "messages"
        out[key] += tokens
    out["tools"] = estimate_tool_schema_tokens(tools) if tools else 0
    return out


def choose_prompt_tokens(breakdown: Dict[str, int], provider_tokens: int = 0) -> tuple:
    """(tokens, source): provider count when plausible, else estimate."""
    from src.constants import PROMPT_USAGE_PROVIDER_MIN_RATIO

    estimate = sum(int(v or 0) for v in (breakdown or {}).values())
    provider = int(provider_tokens or 0)
    if provider > 0 and (not estimate or provider >= estimate * PROMPT_USAGE_PROVIDER_MIN_RATIO):
        return provider, "provider"
    return estimate, "estimate"


def apply_to_metrics(metrics: Dict[str, Any], messages: Iterable[Any],
                     tools: Optional[List[Dict]] = None, *, provider_tokens: int = 0,
                     context_length: int = 0) -> Dict[str, Any]:
    """Set request_context_tokens / context_percent / prompt_breakdown from last request."""
    breakdown = prompt_breakdown(messages, tools)
    tokens, source = choose_prompt_tokens(breakdown, provider_tokens)
    ctx = int(context_length or metrics.get("context_length") or 0)
    metrics["request_context_tokens"] = tokens
    metrics["prompt_breakdown"] = breakdown
    metrics["prompt_injected"] = injected_breakdown(messages)
    metrics["prompt_tokens_source"] = source
    metrics["prompt_tool_count"] = len(tools or ())
    from src.agent.stopped_turn import trail_usage
    metrics["prompt_trail"] = trail_usage([m for m in messages if isinstance(m, dict)])
    if source == "provider":
        estimate = sum(int(v or 0) for v in breakdown.values())
        logger.info("[token-calibration] model=%s provider=%s estimate=%s ratio=%.3f",
                    metrics.get("model") or "", tokens, estimate, tokens / estimate if estimate else 0.0)
    if ctx:
        metrics["context_length"] = ctx
        metrics["context_percent"] = min(round(tokens / ctx * 100, 1), 100.0)
    from src.agent.prompt.manifest import attach as _attach_manifest
    _attach_manifest(metrics, messages, tools)
    return metrics


# ── per-session record ────────────────────────────────────────────────────

def _context_message_dicts(session) -> List[Dict]:
    try:
        return [m for m in (session.get_context_messages() or []) if isinstance(m, dict)]
    except Exception:
        return []


def latest_turn_trail(messages: List[Dict]) -> Dict[str, int]:
    """earlier-work tokens newest turn adds (after last real user message)."""
    from src.agent.stopped_turn import trail_usage, turn_part_kind
    start = 0
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.get("role") == "user" and not turn_part_kind(m):
            start = i + 1
            break
    return trail_usage(messages[start:])


def record_from_metrics(session, metrics: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    tokens = int((metrics or {}).get("request_context_tokens") or 0)
    if tokens <= 0:
        return None
    breakdown = metrics.get("prompt_breakdown")
    if not isinstance(breakdown, dict):
        breakdown = {}
    from src.constants import PROMPT_RECORD_VERSION
    history = _context_message_dicts(session)
    return {
        "v": PROMPT_RECORD_VERSION,
        "tokens": tokens,
        "tool_count": int(metrics.get("prompt_tool_count") or 0),
        "context_length": int(metrics.get("context_length") or 0),
        "source": metrics.get("prompt_tokens_source") or "estimate",
        "breakdown": {k: int(breakdown.get(k) or 0) for k in BREAKDOWN_KEYS},
        "injected": {k: int((metrics.get("prompt_injected") or {}).get(k) or 0) for k in INJECTED_KEYS},
        "trail": {k: int((metrics.get("prompt_trail") or {}).get(k) or 0) for k in ("tokens", "thinking")},
        "trail_added": latest_turn_trail(history),
        "cache": ({"cached": int(metrics.get("cached_input_tokens") or 0),
                   "input": int(metrics.get("input_tokens") or 0)}
                  if "cached_input_tokens" in metrics else None),
        "model": str(metrics.get("model") or getattr(session, "model", "") or ""),
        "history_tokens": int(estimate_tokens(history)),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def save_last_prompt(session_id: str, session, metrics: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Store turn's prompt figure on session. Never raises."""
    try:
        record = record_from_metrics(session, metrics)
        if record is None:
            return None
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            row = db.query(DBSession).filter(DBSession.id == session_id).first()
            if row is None:
                return None
            row.last_prompt = json.dumps(record)
            db.commit()
        return record
    except Exception:
        logger.debug("last prompt record not saved for %s", session_id, exc_info=True)
        return None


def _parse(raw) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or int(data.get("tokens") or 0) <= 0:
        return None
    from src.constants import PROMPT_RECORD_VERSION
    if data.get("v") != PROMPT_RECORD_VERSION:
        return None
    return data


def calibration(raw_records: Iterable[Any]) -> Dict[str, Dict[str, float]]:
    """Per model provider/estimate ratio ({model: {n, ratio, min, max}})."""
    samples: Dict[str, List[float]] = {}
    for raw in raw_records or ():
        rec = _parse(raw)
        if not rec or rec.get("source") != "provider":
            continue
        estimate = sum(int(v or 0) for v in (rec.get("breakdown") or {}).values())
        if estimate > 0:
            samples.setdefault(str(rec.get("model") or "?"), []).append(int(rec["tokens"]) / estimate)
    return {model: {"n": len(vals), "ratio": round(sum(vals) / len(vals), 3),
                    "min": round(min(vals), 3), "max": round(max(vals), 3)}
            for model, vals in sorted(samples.items())}


def load_last_prompt(session_id: str) -> Optional[Dict[str, Any]]:
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            row = db.query(DBSession).filter(DBSession.id == session_id).first()
            return _parse(getattr(row, "last_prompt", None)) if row is not None else None
    except Exception:
        logger.debug("last prompt record not read for %s", session_id, exc_info=True)
        return None


def owner_baseline(owner: Optional[str], exclude_session: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Owner's latest record from any chat: system prompt stand-in. Never for tools."""
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            from sqlalchemy import or_
            q = db.query(DBSession).filter(DBSession.last_prompt.isnot(None))
            q = q.filter(DBSession.owner == owner) if owner else q.filter(
                or_(DBSession.owner.is_(None), DBSession.owner == ""))
            if exclude_session:
                q = q.filter(DBSession.id != exclude_session)
            for row in q.order_by(DBSession.last_accessed.desc()).limit(5):
                rec = _parse(row.last_prompt)
                if rec:
                    return rec
    except Exception:
        logger.debug("owner prompt baseline not read", exc_info=True)
    return None


_BASE_TOOLS_CACHE: Dict[bool, tuple] = {}


def base_tools_estimate() -> tuple:
    """(tokens, count) of base tool offer (MODEL_SELECTION_BASE_TOOLS). Cached."""
    from src.tools import detail as tool_detail
    full = tool_detail.full_descriptions_on()
    cached = _BASE_TOOLS_CACHE.get(full)
    if cached is not None:
        return cached
    try:
        from src.constants import MODEL_SELECTION_BASE_TOOLS
        from src.models.generation_budget import estimate_tool_schema_tokens
        from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
        base = [s for s in FUNCTION_TOOL_SCHEMAS
                if tool_detail.schema_name(s) in MODEL_SELECTION_BASE_TOOLS]
        if not full:
            base = [s if tool_detail.schema_name(s) in tool_detail.ALWAYS_FULL
                    else tool_detail.compact_schema(s) for s in base]
        cached = (int(estimate_tool_schema_tokens(base)), len(base))
    except Exception:
        logger.debug("base tool estimate failed", exc_info=True)
        return (0, 0)
    _BASE_TOOLS_CACHE[full] = cached
    return cached


def overhead_estimate(owner: Optional[str], session_id: Optional[str] = None) -> Dict[str, int]:
    """Typical turn system prompt + tools for owner."""
    rec = load_last_prompt(session_id) if session_id else None
    if rec:
        bd = rec.get("breakdown") or {}
        return {"system": int(bd.get("system") or 0), "tools": int(bd.get("tools") or 0),
                "tool_count": int(rec.get("tool_count") or 0)}
    tools, count = base_tools_estimate()
    base = owner_baseline(owner, exclude_session=session_id)
    if base:
        system = int((base.get("breakdown") or {}).get("system") or 0)
    else:
        try:
            from src.models.context import estimate_text_tokens
            from src.agent.prompt.system_prompt import render_operating_prompt
            system = int(estimate_text_tokens(render_operating_prompt("chat", owner=owner)))
        except Exception:
            system = 0
    return {"system": system, "tools": tools, "tool_count": count}


def compaction_extra_tokens(messages: Iterable[Any], *, owner: Optional[str] = None,
                            session_id: Optional[str] = None, tools: Optional[List[Dict]] = None) -> int:
    """Tokens beyond ``messages`` for compaction threshold: tool schemas + unadded system prompt."""
    from src.models.generation_budget import estimate_tool_schema_tokens

    if tools is not None:
        return int(estimate_tool_schema_tokens(tools))
    over = overhead_estimate(owner, session_id)
    present = prompt_breakdown(messages, None)["system"]
    return int(over["tools"]) + max(0, int(over["system"]) - present)


def _scaled_breakdown(breakdown: Dict[str, int], total: int) -> Dict[str, int]:
    """Scale part estimates to provider total so rows add up."""
    est = sum(breakdown.values())
    if est <= 0 or total <= 0 or est == total:
        return breakdown
    scaled = {k: int(v * total / est) for k, v in breakdown.items()}
    rest = total - sum(scaled.values())
    if rest:
        biggest = max(scaled, key=lambda k: breakdown[k])
        scaled[biggest] += rest
    return scaled


def _injected_parts(parts: Any, total: int) -> Optional[Dict[str, int]]:
    """record's per-kind split scaled to its (maybe provider-scaled) ``injected`` row."""
    if not isinstance(parts, dict):
        return None
    vals = {k: int(parts.get(k) or 0) for k in INJECTED_KEYS}
    return _scaled_breakdown(vals, int(total or 0)) if sum(vals.values()) else vals


def _record_trail(rec: Dict[str, Any]) -> Optional[Dict[str, int]]:
    """record's sent earlier work plus own turn's; None when absent."""
    sent = rec.get("trail")
    if not isinstance(sent, dict):
        return None
    added = rec.get("trail_added") if isinstance(rec.get("trail_added"), dict) else {}
    return {k: int(sent.get(k) or 0) + int(added.get(k) or 0) for k in ("tokens", "thinking")}


def _record_cache(rec: Dict[str, Any]) -> Optional[Dict[str, int]]:
    """{cached, input} prompt tokens of the record's turn; None without a cache count."""
    cache = rec.get("cache") if isinstance(rec.get("cache"), dict) else {}
    if "cached" not in cache:
        return None
    cached, total = int(cache.get("cached") or 0), int(cache.get("input") or 0)
    if cached < 0 or total <= 0:
        return None
    return {"cached": min(cached, total), "input": total}


def header_usage(session_id: str, session, ctx_len: int) -> Dict[str, Any]:
    """Header pill figure: last prompt adjusted for chat changes; else estimate."""
    msgs = _context_message_dicts(session)
    history_now = int(estimate_tokens(msgs))
    rec = load_last_prompt(session_id)
    if rec:
        breakdown = {k: int((rec.get("breakdown") or {}).get(k) or 0) for k in BREAKDOWN_KEYS}
        delta = history_now - int(rec.get("history_tokens") or 0)
        used = int(rec["tokens"])
        if rec.get("source") == "provider":
            breakdown = _scaled_breakdown(breakdown, used)
        basis = "last_prompt"
        if delta:
            used = max(breakdown["system"] + breakdown["tools"], used + delta)
            breakdown["messages"] = max(0, breakdown["messages"] + delta)
            basis = "last_prompt_adjusted"
        injected = _injected_parts(rec.get("injected"), breakdown["injected"])
        same_model = rec.get("model") and rec.get("model") == getattr(session, "model", None)
        if same_model and int(rec.get("context_length") or 0):
            ctx_len = int(rec["context_length"])
        return {"used": used, "context_length": ctx_len, "breakdown": breakdown,
                "basis": basis, "source": rec.get("source") or "estimate", "at": rec.get("at"),
                "tool_count": int(rec.get("tool_count") or 0),
                "trail": _record_trail(rec), "injected": injected, "cache": _record_cache(rec)}
    owner = getattr(session, "owner", None)
    over = overhead_estimate(owner, session_id)
    breakdown = prompt_breakdown(msgs, None)
    breakdown["system"] += over["system"]
    breakdown["tools"] = over["tools"]
    return {"used": sum(breakdown.values()), "context_length": ctx_len, "breakdown": breakdown,
            "basis": "estimate", "source": "estimate", "at": None,
            "tool_count": over["tool_count"], "injected": injected_breakdown(msgs)}
