""""What the model saw" manifest for one assistant turn.

Incognito: never persisted, no hashes.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from src.settings.read import setting_bool

logger = logging.getLogger(__name__)

MANIFEST_VERSION = 1
HASH_RE = re.compile(r"^[0-9a-f]{32}$")

KIND_LABELS = {
    "system": "System prompt",
    "persona": "Persona instructions",
    "directives": "Agent directives",
    "policy": "Prompt-safety policy",
    "operating_prompt": "Operating prompt",
    "tool_instructions": "Tool instructions",
    "tools": "Tool schemas",
    "memory": "Memories",
    "skills": "Skills",
    "lookout": "Lookout note",
    "wizard": "Wizard instructions",
    "turn_rules": "Rules for this turn",
    "datetime": "Date and time",
    "handoff": "Persona handoff recap",
    "summary": "Compaction summary",
    "refs": "Attached references",
    "entities": "Entities mentioned",
    "retrieved": "Retrieved content",
    "document": "Open document",
    "runtime": "Runtime context",
    "integrations": "Integrations",
    "workspace": "Workspace AGENTS.md",
    "automation": "Automation context",
    "automation_run": "Automation run",
    "plan": "Plan",
    "context": "Context",
    "history": "Chat messages",
    "message": "Your message",
    "tool_rounds": "Tool calls and results",
    "trail": "Earlier turn's tool work",
    "dropped": "Messages left out",
}

# untrusted "Source: <label>" prefix -> kind; first match wins
_UNTRUSTED_KINDS = (
    ("lookout note", "lookout"),
    ("saved memory", "memory"),
    ("attached references", "refs"),
    ("entities mentioned", "entities"),
    ("available skills index", "skills"),
    ("skills", "skills"),
    ("skill", "skills"),
    ("web search", "retrieved"),
    ("web page", "retrieved"),
    ("prefetched search", "retrieved"),
    ("retrieved documents", "retrieved"),
    ("youtube transcript", "retrieved"),
    ("research", "retrieved"),
    ("injected research", "retrieved"),
    ("active editor document", "document"),
    ("active email reader", "document"),
    ("active email draft", "document"),
    ("recent outside tool context", "document"),
    ("current chat uploaded files", "document"),
    ("email writing style", "document"),
    ("client runtime context", "runtime"),
    ("backend runtime context", "runtime"),
    ("recent tool context", "runtime"),
    ("recent email tool context", "document"),
    ("mcp tools", "integrations"),
    ("integrations", "integrations"),
    ("agents.md", "workspace"),
    ("background", "automation"),
    ("completed background", "automation"),
    ("automation", "automation"),
    ("active plan", "plan"),
    ("plan", "plan"),
)

_DATETIME_PREFIX = "[Context — current date/time"
_TURN_RULES_RE = re.compile(r"^\[\s*[\w .-]{1,40} rules for this turn")
_HANDOFF_PREFIX = "[Persona handoff]"
_AUTOMATION_RUN_RE = re.compile(r"^\s*\[?\s*(?:Context\s*[—-]\s*)?This scheduled run\b", re.IGNORECASE)
_SOURCE_RE = re.compile(r"^Source: (.{0,200})$", re.MULTILINE)
_HEADING_RE = re.compile(r"^(#{1,3}) (.{1,80})$", re.MULTILINE)
_OPERATING_ANCHOR = "\n# Operating manual"
_TOOL_TEXT_ANCHORS = ("You are an AI assistant with tool access", "\n## Tool syntax\n")


def _known_directives() -> Tuple[str, ...]:
    """Fixed agent_loop directives, for messages missing ``_tail_directives``."""
    out: List[str] = []
    try:
        from src.agent.loop_plan import ASK_DIRECTIVE, LONG_OUTPUT_DIRECTIVE, PLAN_MODE_DIRECTIVE
        out += [LONG_OUTPUT_DIRECTIVE, PLAN_MODE_DIRECTIVE, ASK_DIRECTIVE]
    except Exception:
        pass
    try:
        from src.trust.policy import GUIDE_ONLY_DIRECTIVE
        out.append(GUIDE_ONLY_DIRECTIVE)
    except Exception:
        pass
    return tuple(d for d in out if d)


def _peel_tail_directives(text: str, tail: Optional[Iterable[str]]) -> Tuple[str, str]:
    """(text, directives), directives cut from END only; user prompt headings never taken."""
    tail = [str(d) for d in (tail or ()) if d]
    if tail:
        suffix = "".join("\n\n" + d for d in tail)
        if text.endswith(suffix):
            return text[: -len(suffix)], suffix.strip()
    known = _known_directives()
    cut = len(text)
    while True:
        hit = next((d for d in known if text[:cut].endswith("\n\n" + d)), None)
        if hit is None:
            break
        cut -= len(hit) + 2
    return (text[:cut], text[cut:].strip()) if cut < len(text) else (text, "")


def enabled() -> bool:
    """``prompt_manifest`` setting."""
    return setting_bool("prompt_manifest")


# ── helpers ───────────────────────────────────────────────────────────────

def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text":
                    out.append(str(item.get("text") or ""))
                elif item.get("type") in ("image_url", "image", "input_image"):
                    out.append("[image]")
        return "\n".join(out)
    return "" if content is None else str(content)


def _redact(text: str) -> str:
    try:
        from src.trust.approvals.decision_log import redact_text
        return redact_text(text)
    except Exception:
        return text


def _tokens(text: str) -> int:
    from src.models.context import estimate_text_tokens
    return int(estimate_text_tokens(text or ""))


def _msg_tokens(msg: Dict[str, Any]) -> int:
    from src.models.context import estimate_tokens
    return int(estimate_tokens([msg]))


def _preview(text: str, limit: int) -> str:
    from core.text_clip import clip
    return clip(_redact(text or ""), limit, flat=True)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:32]


def _sections(text: str, limit: int) -> List[Dict[str, Any]]:
    """``#``/``##`` headings of system text with section sizes."""
    marks = [(m.start(), m.group(2).strip()) for m in _HEADING_RE.finditer(text or "")]
    out = []
    for n, (start, title) in enumerate(marks[:limit]):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(text)
        out.append({"title": title[:80], "tokens": _tokens(text[start:end])})
    return out


def _untrusted_parts(text: str) -> Tuple[str, str]:
    """(source label, body) of untrusted context message."""
    from src.trust.prompt_security import GUARD_CLOSE, GUARD_OPEN
    m = _SOURCE_RE.search(text)
    label = m.group(1).strip() if m else ""
    body = text
    if GUARD_OPEN in body:
        body = body.split(GUARD_OPEN, 1)[1]
    if m:
        body = body.split(m.group(0), 1)[-1]
    body = body.replace(GUARD_CLOSE, "")
    return label, body.strip()


def _untrusted_kind(label: str) -> str:
    low = label.lower()
    for prefix, kind in _UNTRUSTED_KINDS:
        if low.startswith(prefix):
            return kind
    return "context"


def _is_untrusted(msg: Dict[str, Any], text: str) -> bool:
    from src.trust.prompt_security import GUARD_OPEN
    meta = msg.get("metadata")
    return (isinstance(meta, dict) and meta.get("trusted") is False) or GUARD_OPEN in text


def _system_segments(text: str, tail_directives: Optional[Iterable[str]] = None) -> List[Tuple[str, str, str]]:
    """Split (maybe merged) system message into (kind, label, text)."""
    from src.trust.prompt_security import UNTRUSTED_CONTEXT_POLICY
    segments: List[Tuple[str, str, str]] = []
    text, tail = _peel_tail_directives(text, tail_directives)
    if tail:
        segments.append(("directives", KIND_LABELS["directives"], tail))
    rest = text
    policy_at = rest.find(UNTRUSTED_CONTEXT_POLICY)
    if policy_at >= 0:
        before = rest[:policy_at].strip()
        if before:
            segments.append(("persona", KIND_LABELS["persona"], before))
        segments.append(("policy", KIND_LABELS["policy"], UNTRUSTED_CONTEXT_POLICY))
        rest = rest[policy_at + len(UNTRUSTED_CONTEXT_POLICY):]
    op_at = ("\n" + rest).find(_OPERATING_ANCHOR)
    if op_at >= 0:
        lead = rest[:op_at].strip()
        if lead:
            segments.append(("system", KIND_LABELS["system"], lead))
        rest = rest[op_at:]
        tool_at = min((i for i in (rest.find(a) for a in _TOOL_TEXT_ANCHORS) if i > 0), default=-1)
        manual = rest[:tool_at] if tool_at > 0 else rest
        try:
            from src.agent.prompt.system_prompt import DEFAULT_PROMPT_VERSION
            label = f"Operating prompt v{DEFAULT_PROMPT_VERSION}"
        except Exception:
            label = KIND_LABELS["operating_prompt"]
        segments.append(("operating_prompt", label, manual.strip()))
        if tool_at > 0:
            segments.append(("tool_instructions", KIND_LABELS["tool_instructions"], rest[tool_at:].strip()))
        rest = ""
    rest = rest.strip()
    if rest:
        tool_at = min((i for i in (rest.find(a) for a in _TOOL_TEXT_ANCHORS) if i >= 0), default=-1)
        if tool_at > 0:
            segments.append(("system", KIND_LABELS["system"], rest[:tool_at].strip()))
            segments.append(("tool_instructions", KIND_LABELS["tool_instructions"], rest[tool_at:].strip()))
        elif tool_at == 0:
            segments.append(("tool_instructions", KIND_LABELS["tool_instructions"], rest))
        else:
            segments.append(("system", KIND_LABELS["system"], rest))
    return segments


def _classify(msg: Dict[str, Any], text: str) -> Optional[Tuple[str, str, bool]]:
    """(kind, label, trusted) for context message; None for chat message."""
    from src.agent.context.compactor import is_compaction_summary
    role = msg.get("role")
    stripped = text.lstrip()
    if role == "system":
        if is_compaction_summary(msg):
            return "summary", KIND_LABELS["summary"], True
        if "### Steps (progress strip)" in text or stripped.startswith("## Automation wizard"):
            return "wizard", KIND_LABELS["wizard"], True
        return "system", KIND_LABELS["system"], True
    _meta = msg.get("metadata") if isinstance(msg.get("metadata"), dict) else {}
    if _meta.get("turn_trail") in ("before", "after"):
        trusted = _meta.get("trusted") is not False
        if ("_trail_record" in _meta and not _meta.get("trail_results")
                and not _meta.get("trail_thinking_tokens")):
            trusted = True
        what = "results"
        if _meta.get("trail_thinking_tokens"):
            what = "results and thinking" if _meta.get("trail_results") else "thinking"
        label = KIND_LABELS["trail"] + ("" if trusted else f" ({what}, outside data)")
        return "trail", label, trusted
    if role != "user":
        return None
    if _is_untrusted(msg, text):
        label, _body = _untrusted_parts(text)
        if not label:
            meta = msg.get("metadata") if isinstance(msg.get("metadata"), dict) else {}
            label = str(meta.get("source") or "")
        kind = _untrusted_kind(label)
        return kind, (label[:1].upper() + label[1:]) if label else KIND_LABELS[kind], False
    if stripped.startswith(_DATETIME_PREFIX):
        return "datetime", KIND_LABELS["datetime"], True
    if _TURN_RULES_RE.match(stripped):
        return "turn_rules", KIND_LABELS["turn_rules"], True
    if stripped.startswith(_HANDOFF_PREFIX):
        return "handoff", KIND_LABELS["handoff"], True
    if _AUTOMATION_RUN_RE.match(stripped):
        return "automation_run", KIND_LABELS["automation_run"], True
    if msg.get("_agent_injected") or msg.get("_placement") == "late" or stripped.startswith("[Context"):
        return "context", KIND_LABELS["context"], True
    return None


# ── pending full texts (until the turn is saved) ──────────────────────────

_PENDING: "OrderedDict[str, Tuple[str, str]]" = OrderedDict()
_PENDING_BYTES = [0]
_LOCK = threading.Lock()


def _remember(h: str, kind: str, text: str) -> None:
    from src.constants import PROMPT_PART_PENDING_MAX_BYTES
    with _LOCK:
        if h in _PENDING:
            _PENDING.move_to_end(h)
            return
        _PENDING[h] = (kind, text)
        _PENDING_BYTES[0] += len(text)
        while _PENDING_BYTES[0] > PROMPT_PART_PENDING_MAX_BYTES and len(_PENDING) > 1:
            _old, (_k, old_text) = _PENDING.popitem(last=False)
            _PENDING_BYTES[0] -= len(old_text)


def _pending_take(hashes: Iterable[str]) -> List[Tuple[str, str, str]]:
    out = []
    with _LOCK:
        for h in hashes:
            item = _PENDING.pop(h, None)
            if item is not None:
                _PENDING_BYTES[0] -= len(item[1])
                out.append((h, item[0], item[1]))
    return out


def _clear_pending() -> None:
    with _LOCK:
        _PENDING.clear()
        _PENDING_BYTES[0] = 0


# ── builder ───────────────────────────────────────────────────────────────

def _part(kind: str, label: str, text: str, *, role: str, tokens: int, trusted: bool,
          preview_text: Optional[str] = None, store: bool = True, **extra) -> Dict[str, Any]:
    from src.constants import PROMPT_MANIFEST_PREVIEW_CHARS, PROMPT_PART_TEXT_MAX_CHARS
    part: Dict[str, Any] = {
        "kind": kind, "label": label[:120], "role": role, "tokens": int(tokens),
        "chars": len(text), "trusted": bool(trusted),
        "preview": _preview(text if preview_text is None else preview_text, PROMPT_MANIFEST_PREVIEW_CHARS),
    }
    if store and text:
        clean = _redact(text)
        h = _hash(clean)
        part["hash"] = h
        _remember(h, kind, clean[:PROMPT_PART_TEXT_MAX_CHARS] if len(clean) > PROMPT_PART_TEXT_MAX_CHARS else clean)
    part.update({k: v for k, v in extra.items() if v not in (None, [], {})})
    return part


def _chat_group(kind: str, msgs: List[Dict[str, Any]], *, trusted: bool) -> Dict[str, Any]:
    roles: Dict[str, int] = {}
    tokens = 0
    for m in msgs:
        roles[str(m.get("role") or "?")] = roles.get(str(m.get("role") or "?"), 0) + 1
        tokens += _msg_tokens(m)
    first = _text(msgs[0].get("content")) if msgs else ""
    last = _text(msgs[-1].get("content")) if msgs else ""
    from src.constants import PROMPT_MANIFEST_PREVIEW_CHARS
    half = max(20, PROMPT_MANIFEST_PREVIEW_CHARS // 2)
    preview = _preview(first, half) if len(msgs) == 1 else f"{_preview(first, half)}  …  {_preview(last, half)}"
    names = [str(((c or {}).get("function") or {}).get("name") or "")
             for m in msgs for c in (m.get("tool_calls") or []) if isinstance(c, dict)]
    return {"kind": kind, "label": KIND_LABELS[kind], "role": "mixed" if len(roles) > 1 else next(iter(roles), ""),
            "tokens": tokens, "chars": sum(len(_text(m.get("content"))) for m in msgs),
            "trusted": trusted, "preview": preview, "count": len(msgs), "roles": roles,
            **({"tool_names": sorted({n for n in names if n})[:24]} if names else {})}


def build_manifest(messages: Iterable[Any], tools: Optional[List[Dict]] = None, *,
                   metrics: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Manifest of one model request."""
    from src.constants import PROMPT_MANIFEST_MAX_SECTIONS, PROMPT_MANIFEST_MAX_TOOLS
    msgs = [m for m in (messages or ()) if isinstance(m, dict)]
    if not msgs and not tools:
        return None
    classified = [(m, _text(m.get("content"))) for m in msgs]
    kinds = [_classify(m, t) for m, t in classified]
    latest = next((i for i in range(len(msgs) - 1, -1, -1)
                   if kinds[i] is None and msgs[i].get("role") == "user"), None)
    parts: List[Dict[str, Any]] = []
    run: List[Dict[str, Any]] = []
    run_kind = ""

    def flush():
        nonlocal run, run_kind
        if run:
            parts.append(_chat_group(run_kind, run, trusted=run_kind != "tool_rounds"))
        run, run_kind = [], ""

    from src.trust.prompt_security import UNTRUSTED_CONTEXT_POLICY
    policy_at = next((n for n, (_m, t) in enumerate(classified) if UNTRUSTED_CONTEXT_POLICY in t), -1)
    for i, ((m, text), kind) in enumerate(zip(classified, kinds)):
        role = str(m.get("role") or "")
        if kind is None:
            if i == latest:
                flush()
                parts.append(_part("message", KIND_LABELS["message"], text, role=role,
                                   tokens=_msg_tokens(m), trusted=True, store=False))
                continue
            group = "tool_rounds" if latest is not None and i > latest else "history"
            if group != run_kind:
                flush()
                run_kind = group
            run.append(m)
            continue
        flush()
        k, label, trusted = kind
        if k == "system":
            segments = _system_segments(text, m.get("_tail_directives"))
            if i < policy_at and [sk for sk, _l, _t in segments] == ["system"]:
                segments = [("persona", KIND_LABELS["persona"], segments[0][2])]
            for sk, slabel, stext in segments:
                parts.append(_part(sk, slabel, stext, role=role, tokens=_tokens(stext), trusted=True,
                                   sections=_sections(stext, PROMPT_MANIFEST_MAX_SECTIONS)))
            continue
        preview_text = _untrusted_parts(text)[1] if not trusted else None
        parts.append(_part(k, label, text, role=role, tokens=_msg_tokens(m), trusted=trusted,
                           preview_text=preview_text,
                           sections=_sections(text, PROMPT_MANIFEST_MAX_SECTIONS) if role == "system" else None))
    flush()

    if tools:
        from src.models.generation_budget import estimate_tool_schema_tokens
        items = []
        for t in tools:
            fn = (t or {}).get("function") if isinstance(t, dict) else None
            name = str((fn or {}).get("name") or (t or {}).get("name") or "?") if isinstance(t, dict) else "?"
            items.append({"name": name[:64], "tokens": int(estimate_tool_schema_tokens([t]))})
        items.sort(key=lambda it: -it["tokens"])
        try:
            schema_text = json.dumps(tools, ensure_ascii=False, indent=1)
        except (TypeError, ValueError):
            schema_text = str(tools)
        at = next((n for n, p in enumerate(parts) if p["kind"] not in
                   ("system", "directives", "persona", "policy", "operating_prompt", "tool_instructions")), len(parts))
        parts.insert(at, _part("tools", f"Tool schemas ({len(tools)})", schema_text, role="tools",
                               tokens=estimate_tool_schema_tokens(tools), trusted=True,
                               preview_text=", ".join(it["name"] for it in items[:12]),
                               items=items[:PROMPT_MANIFEST_MAX_TOOLS], count=len(tools)))

    m = metrics or {}
    if m.get("context_trimmed"):
        before = int(m.get("context_messages_before_trim") or 0)
        after = int(m.get("context_messages_after_trim") or 0)
        parts.append({"kind": "dropped", "label": KIND_LABELS["dropped"], "role": "", "tokens": 0, "chars": 0,
                      "trusted": True, "count": max(0, before - after),
                      "preview": (f"{max(0, before - after)} older messages trimmed to fit the window "
                                  f"({int(m.get('context_tokens_before_trim') or 0):,} → "
                                  f"{int(m.get('context_tokens_after_trim') or 0):,} tokens)")})
    for n, p in enumerate(parts):
        p["i"] = n
    manifest = {
        "v": MANIFEST_VERSION,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tokens": sum(int(p.get("tokens") or 0) for p in parts),
        "parts": parts,
    }
    return bound(manifest)


def bound(manifest: Dict[str, Any]) -> Dict[str, Any]:
    """Shrink manifest to PROMPT_MANIFEST_MAX_BYTES, dropping detail stepwise."""
    from src.constants import PROMPT_MANIFEST_MAX_BYTES, PROMPT_MANIFEST_MAX_PARTS

    def size():
        return len(json.dumps(manifest, ensure_ascii=False))

    parts = manifest.get("parts") or []
    if len(parts) > PROMPT_MANIFEST_MAX_PARTS:
        manifest["omitted"] = int(manifest.get("omitted") or 0) + len(parts) - PROMPT_MANIFEST_MAX_PARTS
        manifest["parts"] = parts = parts[:PROMPT_MANIFEST_MAX_PARTS]
    steps = (
        lambda p: p.update(preview=p["preview"][:80]) if len(p.get("preview") or "") > 80 else None,
        lambda p: (p.update(sections=p["sections"][:8]) if len(p.get("sections") or []) > 8 else None,
                   p.update(items=p["items"][:24]) if len(p.get("items") or []) > 24 else None),
        lambda p: p.pop("tool_names", None),
        lambda p: (p.pop("sections", None), p.pop("items", None)),
        lambda p: p.update(preview=""),
    )
    for step in steps:
        if size() <= PROMPT_MANIFEST_MAX_BYTES:
            return manifest
        for p in parts:
            step(p)
    while parts and size() > PROMPT_MANIFEST_MAX_BYTES:
        parts.pop()
        manifest["omitted"] = int(manifest.get("omitted") or 0) + 1
    return manifest


def attach(metrics: Dict[str, Any], messages: Iterable[Any], tools: Optional[List[Dict]] = None) -> None:
    """Set ``metrics["prompt_manifest"]``. Never raises."""
    if not enabled():
        return
    try:
        manifest = build_manifest(messages, tools, metrics=metrics)
        if manifest:
            metrics["prompt_manifest"] = manifest
    except Exception:
        logger.debug("prompt manifest skipped", exc_info=True)


# ── at save time ──────────────────────────────────────────────────────────

def _chat_count(sess) -> int:
    try:
        msgs = sess.get_context_messages() or []
    except Exception:
        return 0
    n = 0
    for m in msgs:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant", "tool"):
            continue
        if _classify(m, _text(m.get("content"))) is None:
            n += 1
    return n


def finalize(md: Dict[str, Any], sess=None, *, incognito: bool = False) -> None:
    """Pre-save: name persona, note unsent saved messages, persist part texts. Never raises."""
    manifest = md.get("prompt_manifest") if isinstance(md, dict) else None
    if not isinstance(manifest, dict):
        return
    try:
        parts = [p for p in (manifest.get("parts") or []) if isinstance(p, dict)]
        persona = md.get("persona") if isinstance(md.get("persona"), dict) else None
        pname = str((persona or {}).get("name") or "").strip()[:60]
        if pname:
            for p in parts:
                if p.get("kind") == "persona" and p.get("label") == KIND_LABELS["persona"]:
                    p["label"] = f"{KIND_LABELS['persona']} ({pname})"
        if sess is not None and not any(p.get("kind") == "dropped" for p in parts):
            sent = sum(int(p.get("count") or 0) for p in parts if p.get("kind") == "history")
            sent += sum(1 for p in parts if p.get("kind") == "message")
            missing = _chat_count(sess) - sent
            if missing > 0:
                parts.append({"kind": "dropped", "label": KIND_LABELS["dropped"], "role": "", "tokens": 0,
                              "chars": 0, "trusted": True, "count": missing, "i": len(parts),
                              "preview": f"{missing} saved message{'s' if missing != 1 else ''} of this chat "
                                         "not in this request (trimmed to fit, or folded into the summary)"})
                manifest["parts"] = parts
        hashes = [p["hash"] for p in parts if isinstance(p.get("hash"), str)]
        if incognito:
            for p in parts:
                p.pop("hash", None)
            _pending_take(hashes)
            return
        from core.off_loop import fire
        fire(persist, hashes)  # DB write + prune never on the event loop
    except Exception:
        logger.debug("prompt manifest finalize failed", exc_info=True)


_PRUNED = [-1e9]


def persist(hashes: Iterable[str]) -> int:
    """Move pending texts of ``hashes`` into store. Returns rows written/refreshed."""
    items = _pending_take(list(dict.fromkeys(h for h in hashes if HASH_RE.match(str(h or "")))))
    if not items:
        return 0
    from src.constants import PROMPT_PART_TEXT_MAX_CHARS
    from core.database import PromptPartText, SessionLocal, utcnow_naive
    with SessionLocal() as db:
        try:
            now = utcnow_naive()
            for h, kind, text in items:
                row = db.get(PromptPartText, h)
                if row is not None:
                    row.last_seen = now
                    continue
                db.add(PromptPartText(hash=h, kind=kind[:40], text=text[:PROMPT_PART_TEXT_MAX_CHARS],
                                      chars=len(text), truncated=len(text) > PROMPT_PART_TEXT_MAX_CHARS,
                                      created_at=now, last_seen=now))
            db.commit()
            import time
            from src.constants import PROMPT_PART_PRUNE_SECONDS
            if time.monotonic() - _PRUNED[0] >= PROMPT_PART_PRUNE_SECONDS:
                _PRUNED[0] = time.monotonic()
                _prune(db)
            return len(items)
        except Exception:
            db.rollback()
            logger.debug("prompt part texts not stored", exc_info=True)
            return 0


def _prune(db) -> int:
    """Drop least recently seen texts past row cap and PROMPT_PART_STORE_MAX_BYTES."""
    from sqlalchemy import func
    from src import constants
    from core.database import PromptPartText
    old: List[str] = []
    total = db.query(PromptPartText).count()
    if total > constants.PROMPT_PART_STORE_MAX_ROWS:
        old = [r.hash for r in db.query(PromptPartText.hash)
               .order_by(PromptPartText.last_seen.asc()).limit(total - constants.PROMPT_PART_STORE_MAX_ROWS)]
    size = int(db.query(func.coalesce(func.sum(func.length(PromptPartText.text)), 0)).scalar() or 0)
    budget = int(constants.PROMPT_PART_STORE_MAX_BYTES)
    if size > budget:
        dropping = set(old)
        size -= sum(int(n or 0) for (h, n) in db.query(PromptPartText.hash, func.length(PromptPartText.text))
                    .filter(PromptPartText.hash.in_(old)).all()) if old else 0
        for h, n in (db.query(PromptPartText.hash, func.length(PromptPartText.text))
                     .order_by(PromptPartText.last_seen.asc()).yield_per(200)):
            if size <= budget:
                break
            if h in dropping:
                continue
            old.append(h)
            dropping.add(h)
            size -= int(n or 0)
    from core.database import in_chunks
    for part in in_chunks(old):
        db.query(PromptPartText).filter(PromptPartText.hash.in_(part)).delete(synchronize_session=False)
    if old:
        db.commit()
    return len(old)


def _manifest_hashes(raw: Any) -> List[str]:
    try:
        meta = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except (TypeError, ValueError):
        return []
    manifest = meta.get("prompt_manifest") if isinstance(meta, dict) else None
    if not isinstance(manifest, dict):
        return []
    return [str(p["hash"]) for p in (manifest.get("parts") or [])
            if isinstance(p, dict) and HASH_RE.match(str(p.get("hash") or ""))]


def session_part_hashes(db, session_id: str) -> set:
    """Part hashes named by chat's saved manifests (read before delete)."""
    from core.database import ChatMessage as DbChatMessage
    out: set = set()
    rows = (db.query(DbChatMessage.meta_data)
            .filter(DbChatMessage.session_id == session_id)
            .filter(DbChatMessage.meta_data.like("%prompt_manifest%")))
    for (raw,) in rows.yield_per(200):
        out.update(_manifest_hashes(raw))
    return out


def purge_unreferenced(candidates: Iterable[str]) -> int:
    """Delete ``candidates`` texts no remaining message names. Never raises; returns rows removed."""
    left = {h for h in candidates if HASH_RE.match(str(h or ""))}
    if not left:
        return 0
    from core.database import ChatMessage as DbChatMessage, PromptPartText, SessionLocal
    with SessionLocal() as db:
        try:
            rows = db.query(DbChatMessage.meta_data).filter(DbChatMessage.meta_data.like("%prompt_manifest%"))
            for (raw,) in rows.yield_per(500):
                text = raw if isinstance(raw, str) else json.dumps(raw or {})
                hit = [h for h in left if h in text]
                if hit:
                    left.difference_update(hit)
                    if not left:
                        return 0
            doomed = sorted(left)
            from core.database import in_chunks
            for part in in_chunks(doomed):
                db.query(PromptPartText).filter(PromptPartText.hash.in_(part)) \
                    .delete(synchronize_session=False)
            db.commit()
            return len(doomed)
        except Exception:
            db.rollback()
            logger.debug("prompt part purge failed", exc_info=True)
            return 0


def purge_all() -> None:
    """All chats deleted: no stored text reachable."""
    from core.database import PromptPartText, SessionLocal
    with SessionLocal() as db:
        try:
            db.query(PromptPartText).delete(synchronize_session=False)
            db.commit()
        except Exception:
            db.rollback()
            logger.debug("prompt part purge failed", exc_info=True)


def load_text(part_hash: str) -> Optional[Dict[str, Any]]:
    if not HASH_RE.match(str(part_hash or "")):
        return None
    from core.database import PromptPartText, SessionLocal
    with SessionLocal() as db:
        row = db.get(PromptPartText, part_hash)
        if row is None:
            return None
        return {"hash": row.hash, "kind": row.kind, "text": row.text, "chars": int(row.chars or 0),
                "truncated": bool(row.truncated)}


def session_names_hash(session_id: str, part_hash: str) -> bool:
    """True when chat's saved manifest names hash."""
    if not HASH_RE.match(str(part_hash or "")):
        return False
    from core.database import ChatMessage as DbChatMessage, SessionLocal
    with SessionLocal() as db:
        rows = (db.query(DbChatMessage.meta_data)
                .filter(DbChatMessage.session_id == session_id)
                .filter(DbChatMessage.meta_data.like(f"%{part_hash}%"))
                .limit(5).all())
        for (raw,) in rows:
            try:
                meta = json.loads(raw) if isinstance(raw, str) else (raw or {})
            except (TypeError, ValueError):
                continue
            manifest = meta.get("prompt_manifest") if isinstance(meta, dict) else None
            if isinstance(manifest, dict) and any(
                    isinstance(p, dict) and p.get("hash") == part_hash for p in manifest.get("parts") or []):
                return True
        return False
