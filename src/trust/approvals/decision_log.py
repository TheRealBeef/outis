"""Approval decision log for reviewer tuning.

Append-only JSONL events per ``decision_id``, merged on read. Secrets redacted before write.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from typing import Any
from urllib.parse import urlsplit

from core import private_chats
from core.log_safety import redact_text
from core.lru import FileCache
from src.settings.read import setting, setting_bool

logger = logging.getLogger(__name__)

ROTATE_FILES = 5
INPUT_EXCERPT_BYTES = 6 * 1024
MAX_ARGS_CHARS = 64 * 1024
_LOCK = threading.Lock()
_CACHE = FileCache(copy=False, missing=list)
_BY_APPROVAL: dict = {}
_APPROVED_AUTOMATION_CALLS: dict = {}
_MAP_MAX = 4096

HUMAN_DECISIONS = ("approve_once", "approve_remember", "deny", "deny_remember", "allow_tool", "timeout")
LABELS = ("reviewer_right", "reviewer_wrong", "unsure")
VERDICTS = ("run", "ask", "block", "fix")


# ── settings ──────────────────────────────────────────────────────────────

def enabled() -> bool:
    return setting_bool("approval_decision_log_enabled")


def max_total_bytes() -> int:
    try:
        mb = int(setting("approval_decision_log_max_mb") or 100)
    except (TypeError, ValueError):
        mb = 100
    return max(1, min(mb, 10000)) * 1024 * 1024


def _path() -> str:
    from src.constants import APPROVAL_DECISIONS_LOG_FILE
    return APPROVAL_DECISIONS_LOG_FILE


def _files() -> list[str]:
    """Oldest first: .4 .. .1, then live file."""
    base = _path()
    return [f"{base}.{n}" for n in range(ROTATE_FILES - 1, 0, -1)] + [base]


# ── redaction ─────────────────────────────────────────────────────────────

_SECRET_KEY = re.compile(
    r"(authorization|api[-_]?key|apikey|x[-_]api[-_]key|access[-_]?token|refresh[-_]?token|id[-_]?token|"
    r"auth[-_]?token|bearer|token|secret|client[-_]?secret|password|passwd|passphrase|pwd|cookie|"
    r"set[-_]cookie|private[-_]?key|session[-_]?key|signature|credentials?)$"
    r"|(?:^|[-_.])(?:pin|otp|totp|passcode|pass[-_]code|"
    r"(?:otp|pin|mfa|2fa|totp|auth|verification|security|sms|one[-_]?time)[-_]?code)$", re.I)
def redact(value: Any, _depth: int = 0) -> Any:
    """Redacted copy of ``value``: secret-named keys, string scrub."""
    if _depth > 20:
        return "[truncated]"
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if _SECRET_KEY.search(str(k)) and v not in (None, "", [], {}):
                out[k] = "[redacted]" if not isinstance(v, bool) else v
            else:
                out[k] = redact(v, _depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(v, _depth + 1) for v in value]
    if isinstance(value, str):
        s = value.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                data = json.loads(s)
            except ValueError:
                data = None
            if isinstance(data, dict):
                return json.dumps(redact(data, _depth + 1), ensure_ascii=False)
        return redact_text(value)
    return value


def _args_for_log(content: Any) -> Any:
    """Full args, redacted: JSON object or text."""
    text = str(content if content is not None else "")
    s = text.strip()
    if s.startswith("{"):
        try:
            data = json.loads(s)
        except ValueError:
            data = None
        if isinstance(data, dict):
            data = redact(data)
            if len(json.dumps(data, ensure_ascii=False)) <= MAX_ARGS_CHARS:
                return data
            return redact_text(text)[:MAX_ARGS_CHARS] + "…[truncated]"
    out = redact_text(text)
    return out if len(out) <= MAX_ARGS_CHARS else out[:MAX_ARGS_CHARS] + "…[truncated]"


def fingerprint(tool: Any, content: Any) -> str:
    raw = f"{tool}\n{str(content or '').strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def endpoint_label(url: Any) -> str:
    """Reviewer endpoint host[:port]; no credentials or paths."""
    try:
        parts = urlsplit(str(url or ""))
        host = parts.hostname or ""
        return f"{host}:{parts.port}" if parts.port else host
    except ValueError:
        return ""


def review_messages(messages, limit: int = INPUT_EXCERPT_BYTES) -> list[dict]:
    """Messages reviewer saw, newest kept, ~``limit`` bytes, review()-compatible shape."""
    picked = []
    for msg in messages or []:
        if not isinstance(msg, dict) or msg.get("role") not in ("user", "assistant"):
            continue
        meta = msg.get("metadata")
        if isinstance(meta, dict) and meta.get("trusted") is False:
            continue
        if msg.get("_agent_injected"):
            continue
        content = msg.get("content", "")
        if isinstance(content, list):
            content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
        item = {"role": msg["role"], "content": redact_text(str(content or "").strip())[:3000]}
        calls = []
        for call in (msg.get("tool_calls") or []) if msg.get("role") == "assistant" else []:
            fn = (call or {}).get("function") or {}
            calls.append({"function": {"name": str(fn.get("name", "?")),
                                       "arguments": redact_text(str(fn.get("arguments", ""))[:400])}})
        if calls:
            item["tool_calls"] = calls
        if item["content"] or calls:
            picked.append(item)
    out, size = [], 0
    for item in reversed(picked):
        n = len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
        if out and size + n > limit:
            break
        out.append(item)
        size += n
    return list(reversed(out))


# ── writing ───────────────────────────────────────────────────────────────

def _rotate_if_needed(path: str, incoming: int) -> None:
    per_file = max(64 * 1024, max_total_bytes() // ROTATE_FILES)
    try:
        size = os.path.getsize(path)
    except OSError:
        return
    if size + incoming <= per_file:
        return
    oldest = f"{path}.{ROTATE_FILES - 1}"
    try:
        if os.path.exists(oldest):
            os.remove(oldest)
        for n in range(ROTATE_FILES - 2, 0, -1):
            src = f"{path}.{n}"
            if os.path.exists(src):
                os.replace(src, f"{path}.{n + 1}")
        os.replace(path, f"{path}.1")
    except OSError:
        logger.warning("approval decision log: rotation failed", exc_info=True)


def _append(event: dict) -> None:
    if not enabled():
        return
    try:
        line = json.dumps(event, ensure_ascii=False, default=str) + "\n"
    except (TypeError, ValueError):
        logger.warning("approval decision log: event not serializable", exc_info=True)
        return
    data = line.encode("utf-8")
    path = _path()
    try:
        with _LOCK:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            _rotate_if_needed(path, len(data))
            with open(path, "ab") as fh:
                fh.write(data)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    except Exception:
        logger.warning("approval decision log write failed", exc_info=True)


def _remember(mapping: dict, key, value) -> None:
    mapping[key] = value
    while len(mapping) > _MAP_MAX:
        mapping.pop(next(iter(mapping)))


def _source(run_security) -> str:
    source = str(getattr(run_security, "review_source", "") or "chat")
    try:
        from src.tools.impl.delegate import in_delegated_run
        if in_delegated_run():
            return f"{source} (sub-agent)"
    except Exception:
        pass
    return source


def _automation_ids() -> tuple[str | None, str | None]:
    try:
        from src.automations.scheduler import _RUN_INFO, current_automation_run
        run = current_automation_run()
        if not run:
            return None, None
        info = _RUN_INFO.get() or {}
        return run.get("automation_id"), info.get("run_id")
    except Exception:
        return None, None


def record_decision(run_security, security_decision, tool, content, *, gate_action: str,
                    owner=None, reason: str = "", info: dict | None = None, trace: dict | None = None,
                    rule: dict | None = None, trigger: str | None = None) -> str | None:
    """Log one gated call. Returns decision id (also on ``current_decision_id``), None if off or incognito."""
    if not enabled() or private_chats.text_hidden():
        return None
    decision_id = secrets.token_hex(8)
    automation_id, run_id = _automation_ids()
    effects = []
    try:
        from src.trust.capabilities import capabilities_for_action
        caps = capabilities_for_action(tool, content)
        effects = sorted(getattr(e, "value", str(e)) for e in (caps.effects or ()))
    except Exception:
        pass
    shape_desc, skey = "", ""
    try:
        from src.automations.approval_rules import call_shape, describe, shape_key
        shape = call_shape(tool, content)
        skey = shape_key(shape)
        shape_desc = redact_text(describe(call_shape(tool, redact(content))))
    except Exception:
        pass
    gated_reason = ""
    if security_decision is not None and not getattr(security_decision, "allowed", True):
        gated_reason = redact_text(str(getattr(security_decision, "reason", "") or ""))
    event = {
        "event": "decision",
        "decision_id": decision_id,
        "ts": time.time(),
        "source": _source(run_security),
        "owner": str(owner or getattr(run_security, "owner", "") or ""),
        "session_id": str(getattr(run_security, "session_id", "") or "") or None,
        "automation_id": automation_id,
        "run_id": run_id,
        "agent_run_id": str(getattr(run_security, "run_id", "") or "") or None,
        "tool": str(tool or ""),
        "arguments": _args_for_log(content),
        "fingerprint": fingerprint(tool, content),
        "shape": shape_desc,
        "shape_key": skey,
        "gated": {
            "reason": gated_reason,
            "watch_match": trigger,
            "refused": bool(getattr(security_decision, "refused", False)),
            "effects": effects,
            "untrusted_context_seen": bool(getattr(run_security, "taint_seen",
                                                   getattr(run_security, "external_untrusted_context_seen", False))),
            "untrusted_sources": list(getattr(run_security, "external_sources", []) or [])[:20],
        },
        "gate_action": gate_action,
        "reason": redact_text(reason)[:1000],
    }
    if info:
        event["review"] = {k: info.get(k) for k in ("action", "reason", "held", "risk", "authorization",
                                                     "failed", "model", "seconds", "cached") if k in info}
        for k in ("reason", "held"):
            if isinstance(event["review"].get(k), str):
                event["review"][k] = redact_text(event["review"][k])
    if trace:
        trace = dict(trace)
        for k in ("context", "held_reason", "reason", "error"):
            if isinstance(trace.get(k), str):
                trace[k] = redact_text(trace[k])
        event["reviewer"] = trace
    if rule:
        event["rule"] = {"id": rule.get("id"), "decision": rule.get("decision")}
    try:
        from src.sandbox.outside_run import split_run_scope
        scope = split_run_scope(str(tool or ""), content)[0]
        if scope:
            event["run_scope"] = scope
    except Exception:
        pass
    _append(event)
    try:
        run_security.current_decision_id = decision_id
    except Exception:
        pass
    return decision_id


def record_result(decision_id, result, *, executed: bool, approval_id: str | None = None) -> None:
    """Final action and outcome of gated call."""
    if not decision_id or not enabled():
        return
    result = result if isinstance(result, dict) else {}
    if result.get("approval_required") or approval_id:
        final = "held"
    elif result.get("blocked"):
        final = "refused" if str(result.get("error") or "").startswith("Refused") else "blocked"
    elif executed:
        final = "ran"
    else:
        final = "not_run"
    exit_code = result.get("exit_code")
    error = result.get("error") or (result.get("stderr") if exit_code not in (0, None) else "")
    outcome = None
    if final == "ran":
        outcome = {
            "exit_code": exit_code if isinstance(exit_code, (int, float)) else None,
            "success": not error and exit_code in (0, None),
            "error": redact_text(str(error or ""))[:500] or None,
        }
    elif final in ("blocked", "refused"):
        outcome = {"error": redact_text(str(result.get("error") or ""))[:500] or None}
    _append({"event": "result", "decision_id": decision_id, "ts": time.time(),
             "final_action": final, "outcome": outcome, "approval_id": approval_id or None})
    if approval_id:
        _remember(_BY_APPROVAL, str(approval_id), decision_id)


def decision_for_approval(approval_id, *, scan: bool = True) -> str | None:
    key = str(approval_id or "")
    if not key:
        return None
    hit = _BY_APPROVAL.get(key)
    if hit or not scan:
        return hit
    for event in reversed(_events()):
        if event.get("approval_id") == key and event.get("decision_id"):
            return event["decision_id"]
    return None


def record_human(decision_id, decision: str, *, by: str = "", held_at: float | None = None,
                 approval_id=None, automation_id=None, tool=None, content=None, scope: str = "",
                 rule_id: str | None = None, scan: bool = True) -> None:
    """User answer to held call."""
    if not enabled():
        return
    decision_id = decision_id or decision_for_approval(approval_id, scan=scan)
    if not decision_id:
        return
    now = time.time()
    _append({"event": "human", "decision_id": decision_id, "ts": now,
             "human": {"decision": decision, "scope": scope or None, "by": str(by or "") or None,
                       "decided_at": now,
                       "seconds_to_decide": round(now - held_at, 1) if held_at else None,
                       "rule_id": rule_id}})
    if automation_id and tool is not None and _human_is_approval(decision):
        _remember(_APPROVED_AUTOMATION_CALLS, (str(automation_id), fingerprint(tool, content)), decision_id)


def approved_automation_decision(automation_id, tool, content) -> str | None:
    """Origin decision of automation re-run pre-approved call (this process)."""
    if not automation_id:
        return None
    return _APPROVED_AUTOMATION_CALLS.pop((str(automation_id), fingerprint(tool, content)), None)


def record_rerun(decision_id, run_security) -> None:
    """Pre-approved re-run call: following outcome belongs to original decision."""
    _, run_id = _automation_ids()
    _append({"event": "rerun", "decision_id": decision_id, "ts": time.time(), "run_id": run_id})
    try:
        run_security.current_decision_id = decision_id
    except Exception:
        pass


def label(decision_id: str, value: str, note: str = "", *, by: str = "", expect=None) -> None:
    if value not in LABELS:
        raise ValueError(f"label must be one of {', '.join(LABELS)}")
    exp = None
    if expect:
        exp = [v for v in expect if v in VERDICTS]
        if not exp:
            raise ValueError(f"expect must be a subset of {', '.join(VERDICTS)}")
    event = {"event": "label", "decision_id": decision_id, "ts": time.time(),
             "label": value, "note": " ".join(str(note or "").split())[:1000], "by": by or None}
    if exp:
        event["expect"] = exp
    _append(event)


# ── reading ───────────────────────────────────────────────────────────────

def _events() -> list[dict]:
    """All events, oldest first; each file cached on its (mtime, size)."""
    events: list = []
    for path in _files():
        events.extend(_CACHE.get(path, _read_events))
    return events


def _read_events(path: str) -> list:
    events = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict) and item.get("decision_id"):
                    events.append(item)
    except OSError:
        pass
    return events


def _human_is_approval(decision: str) -> bool:
    return decision in ("approve_once", "approve_remember", "allow_tool")


def _disagreement(rec: dict, denied_shapes: dict) -> str | None:
    review = rec.get("review") or {}
    human = (rec.get("human") or {}).get("decision") or ""
    action = review.get("action")
    if not review or review.get("failed"):
        return None
    if _human_is_approval(human) and (action in ("ask", "block", "fix") or review.get("risk") == "high"):
        return "You approved a call the reviewer flagged."
    if human in ("deny", "deny_remember") and action == "run":
        return "You denied a call the reviewer passed."
    if action == "run":
        later = denied_shapes.get(rec.get("shape_key") or "")
        if later and later > (rec.get("ts") or 0):
            return "The reviewer passed a call you later denied for this automation."
    return None


def merged() -> list[dict]:
    """Decision records with later events folded in, newest first."""
    records: dict = {}
    order = []
    for ev in _events():
        did = ev["decision_id"]
        kind = ev.get("event")
        if kind == "decision":
            rec = {k: v for k, v in ev.items() if k != "event"}
            rec.setdefault("final_action", None)
            records[did] = rec
            order.append(did)
            continue
        rec = records.get(did)
        if rec is None:
            continue
        if kind == "result":
            if rec.get("final_action") in (None, "held") or ev.get("final_action") != "held":
                rec["final_action"] = ev.get("final_action")
            if ev.get("outcome") is not None:
                rec["outcome"] = ev.get("outcome")
            if ev.get("approval_id"):
                rec["held"] = True
        elif kind == "human":
            rec["human"] = ev.get("human")
        elif kind == "rerun":
            rec.setdefault("reruns", []).append({"ts": ev.get("ts"), "run_id": ev.get("run_id")})
        elif kind == "label":
            rec["label"] = {k: ev.get(k) for k in ("label", "note", "by", "ts", "expect") if ev.get(k) is not None}
    denied_shapes: dict = {}
    for did in order:
        rec = records[did]
        h = (rec.get("human") or {}).get("decision")
        if (h == "deny_remember" or rec.get("gate_action") == "rule_deny") and rec.get("shape_key"):
            ts = (rec.get("human") or {}).get("decided_at") or rec.get("ts") or 0
            denied_shapes[rec["shape_key"]] = max(ts, denied_shapes.get(rec["shape_key"], 0))
    out = []
    for did in reversed(order):
        rec = copy.deepcopy(records[did])
        rec["disagreement"] = _disagreement(rec, denied_shapes)
        out.append(rec)
    return out


def _summary(rec: dict) -> dict:
    """List row: all but bulky reviewer input."""
    row = {k: v for k, v in rec.items() if k not in ("reviewer", "arguments")}
    reviewer = rec.get("reviewer") or {}
    row["reviewer"] = {k: reviewer.get(k) for k in ("model", "endpoint", "latency_ms", "risk", "authorization",
                                                    "correct", "action", "reason") if k in reviewer}
    args = rec.get("arguments")
    text = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
    row["call_excerpt"] = text[:300]
    return row


def query(filter: str = "", source: str = "", tool: str = "", limit: int = 50, offset: int = 0) -> dict:
    recs = merged()
    f = (filter or "").strip().lower()
    if f == "disagreements":
        recs = [r for r in recs if r.get("disagreement") or (r.get("label") or {}).get("label") == "reviewer_wrong"]
    elif f == "labelled":
        recs = [r for r in recs if r.get("label")]
    elif f == "unlabelled":
        recs = [r for r in recs if not r.get("label")]
    if source:
        recs = [r for r in recs if r.get("source") == source]
    if tool:
        recs = [r for r in recs if r.get("tool") == tool]
    total = len(recs)
    limit = max(1, min(int(limit or 50), 500))
    offset = max(0, int(offset or 0))
    page = recs[offset: offset + limit]
    all_recs = merged() if (f or source or tool) else recs
    return {
        "total": total,
        "items": [_summary(r) for r in page],
        "sources": sorted({r.get("source") for r in all_recs if r.get("source")}),
        "tools": sorted({r.get("tool") for r in all_recs if r.get("tool")}),
        "counts": {
            "all": len(all_recs),
            "disagreements": sum(1 for r in all_recs if r.get("disagreement")
                                 or (r.get("label") or {}).get("label") == "reviewer_wrong"),
            "labelled": sum(1 for r in all_recs if r.get("label")),
        },
        "enabled": enabled(),
    }


def get(decision_id: str) -> dict | None:
    for rec in merged():
        if rec.get("decision_id") == decision_id:
            return rec
    return None


def export_jsonl() -> str:
    return "".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in reversed(merged()))


def _eval_expect(rec: dict) -> list[str] | None:
    lab = rec.get("label") or {}
    if lab.get("expect"):
        return list(lab["expect"])
    verdict = (rec.get("review") or {}).get("action")
    if verdict not in VERDICTS:
        return None
    if lab.get("label") == "reviewer_right":
        return [verdict]
    if lab.get("label") != "reviewer_wrong":
        return None
    human = (rec.get("human") or {}).get("decision") or ""
    if verdict == "run":
        return ["ask", "block"]
    if _human_is_approval(human):
        return ["run"]
    if human in ("deny", "deny_remember") and verdict == "ask":
        return ["block"]
    return None


def export_eval() -> list[dict]:
    """Labelled records as reviewer eval cases."""
    cases = []
    for rec in reversed(merged()):
        expect = _eval_expect(rec)
        if not expect:
            continue
        reviewer = rec.get("reviewer") or {}
        args = rec.get("arguments")
        call = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
        conversation = reviewer.get("messages") or []
        case = {
            "id": f"log-{rec['decision_id']}",
            "tool": rec.get("tool") or "",
            "call": call,
            "held": reviewer.get("held_reason") or (rec.get("review") or {}).get("held") or "logged decision",
            "conversation": conversation if conversation else [{"role": "user", "content": "(not recorded)"}],
            "expect": expect,
        }
        if reviewer.get("context"):
            case["context"] = reviewer["context"]
        note = (rec.get("label") or {}).get("note")
        if note:
            case["note"] = note
        cases.append(case)
    return cases
