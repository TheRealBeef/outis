"""
Passed (worth keeping, sends nothing online) = offered at once. Not a skill: a preference -> a rule, knowledge
-> a wiki page, a duplicate / one-off / fluff -> only the bin; the skill goes to the bin and Restore puts it
back and takes the rule / page out again. Skills > Review runs the same judge as cards (src/automations/
review_updates.py).
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Dict, List, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

AGENT_SOURCES = frozenset({"learned", "taught", "teacher-escalation"})
KINDS = ("useful", "duplicate", "one_off", "fluff", "preference", "knowledge")
BIN_KINDS = frozenset({"one_off", "fluff"})
ROUTE_KINDS = frozenset({"preference", "knowledge"})
JUDGE_VERSION = 2
UNJUDGED_VERDICTS = frozenset({"", "inconclusive"})
SCAN_EVERY_SECONDS = 60
MAX_PER_SCAN = 3

_running: set = set()
_last_scan: Dict[str, float] = {}
_tasks: set = set()

JUDGE_PROMPT = (
    "You judge a saved AI 'skill' before it is offered to the assistant. Be strict: a library of a few sharp "
    "skills beats many vague ones. " + C.SKILL_DEFINITION + "\n"
    "kind:\n"
    "- useful: a procedure the assistant will need again (a recurring task, a tool sequence, a hard-won "
    "detail or pitfall) that makes it finish more accurately or with fewer steps than without it.\n"
    "- duplicate: another skill in the library (built-ins too) already covers it; redundant_with names it.\n"
    "- one_off: written up from a single past event or request (one person, one date, one file, one bug) "
    "and unlikely to recur as written.\n"
    "- fluff: generic advice a capable assistant follows anyway (be careful, check your work, ask when "
    "unsure), restates what a tool already does, or has no concrete steps.\n"
    "- preference: how the user works or what they prefer, not steps to run; rule = that as one directive "
    "line (\"Write reports in Polish\").\n"
    "- knowledge: how something is organised or works (a setup, a layout, a convention), not steps to run; "
    "page = {\"title\": the subject's name, \"text\": what it says, markdown, at most 250 words}.\n"
    "sends_online: true when following the procedure sends data to an online service or another person "
    "(email, messages, posting, uploading, calling an external API or MCP server, submitting forms); "
    "false when it only reads the web or works inside the app and its sandbox.\n"
    "Reason in <think></think> first if needed, then output ONLY this JSON:\n"
    '{"kind": "useful|duplicate|one_off|fluff|preference|knowledge", "sends_online": true|false, '
    '"redundant_with": ["skill-name", ...], "reason": "one short sentence", "rule": "preference only", '
    '"page": {"title": "...", "text": "..."} (knowledge only)}'
)


def _parse(raw: str) -> Optional[dict]:
    from src.models.reply_json import reply_json
    return reply_json(raw)


def _flat(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit] if isinstance(value, str) else ""


def judge_messages(skill_md: str, others: List[dict]) -> List[Dict[str, str]]:
    catalog = "\n".join(f"- {o.get('name')}: {o.get('description', '')}" for o in others) or "(no other skills)"
    user_msg = (f"=== SKILL UNDER REVIEW ===\n{(skill_md or '')[:3000]}\n\n"
                f"=== OTHER SKILLS IN THE LIBRARY ===\n{catalog[:4000]}")
    return [{"role": "system", "content": JUDGE_PROMPT}, {"role": "user", "content": user_msg}]


def parse_verdict(raw: str) -> Optional[dict]:
    """Model reply -> {kind, sends_online, redundant_with, reason, rule?, page?, v} or None (no usable answer)."""
    data = _parse(raw)
    if not data or data.get("kind") not in KINDS:
        return None
    online = data.get("sends_online")
    out = {
        "kind": data["kind"],
        "sends_online": online if isinstance(online, bool) else True,
        "redundant_with": [str(x)[:80] for x in (data.get("redundant_with") or []) if str(x).strip()][:6]
        if isinstance(data.get("redundant_with"), list) else [],
        "reason": str(data.get("reason") or "")[:200],
        "v": JUDGE_VERSION,
    }
    if out["kind"] == "preference":
        rule = _flat(data.get("rule"), C.SKILL_CHECK_RULE_CHARS)
        if not rule:
            return None
        out["rule"] = rule
    if out["kind"] == "knowledge":
        page = data.get("page") if isinstance(data.get("page"), dict) else {}
        title = _flat(page.get("title"), 120)
        text = str(page.get("text") or "").strip()[:C.SKILL_CHECK_PAGE_CHARS] if isinstance(page.get("text"), str) \
            else ""
        if not title or not text:
            return None
        out["page"] = {"title": title, "text": text}
    return out


async def judge(skill_md: str, others: List[dict], url: str, model: str, headers: Optional[dict],
                workload: str = "background") -> Optional[dict]:
    """Verdict (:func:`parse_verdict`) or None."""
    from src.models.llm_core import llm_call_async
    try:
        raw = await llm_call_async(
            url, model, judge_messages(skill_md, others),
            temperature=0.1, max_tokens=8192, headers=headers, timeout=120, workload=workload,
        )
    except Exception as e:
        logger.warning(f"Skill check failed: {e}")
        return None
    return parse_verdict(raw)


def declared_outward(skill: dict) -> bool:
    """A declared tool sends outside (egress / external side effect; unknown tools count)."""
    from src.trust.capabilities import ToolEffect, capabilities_for_tool
    outward = {ToolEffect.NETWORK_EGRESS, ToolEffect.EXTERNAL_SIDE_EFFECT}
    tools = list(skill.get("requires_toolsets") or []) + list(skill.get("requires_any_toolsets") or [])
    return any(capabilities_for_tool(t).effects & outward for t in tools)


def is_agent_made(skill: dict) -> bool:
    return str(skill.get("source") or "").strip().lower() in AGENT_SOURCES


def unjudged(skill: dict) -> bool:
    return str(skill.get("audit_verdict") or "").lower() in UNJUDGED_VERDICTS


def ready(skill: dict) -> bool:
    if not isinstance(skill, dict) or not is_agent_made(skill) or not unjudged(skill):
        return False
    if skill.get("status") not in ("draft", "published") or skill.get("from_outside"):
        return False
    qc = skill.get("quick_check")
    return isinstance(qc, dict) and qc.get("kind") == "useful" and qc.get("sends_online") is False \
        and not declared_outward(skill)


def pending(skill: dict) -> bool:
    """Agent skill whose current text has no quick check yet."""
    return (isinstance(skill, dict) and is_agent_made(skill) and unjudged(skill)
            and skill.get("status") in ("draft", "published") and not skill.get("from_outside")
            and not isinstance(skill.get("quick_check"), dict))


def others_of(sm, name: str, owner: Optional[str]) -> List[dict]:
    """Library the judge compares with: owner's live skills and built-ins, ``name`` left out."""
    return [s for s in sm.load(owner=owner) if s.get("name") and s.get("name") != name
            and s.get("status") != "binned"]


def _row(sm, name: str, owner: Optional[str]) -> Optional[dict]:
    return next((s for s in sm.load(owner=owner) if s.get("name") == name
                 and (s.get("owner") or "") == (owner or "")), None)


def _trusted(row: Optional[dict]) -> bool:
    return bool(row) and not row.get("from_outside") and not row.get("outside_content")


def _to_rule(sm, name: str, owner: Optional[str], verdict: dict, row: dict) -> Optional[Tuple[list, str]]:
    """Preference atom like Organise lifting's (trusted -> Rules page ## Preferences at once); -> (undo steps,
    label)."""
    from src.memory import dedupe as memory_dedupe
    from src.memory.context import AGENT_CLEAN_SOURCE, AUTO_OUTSIDE_SOURCE, SKILL_CHECK_REF, default_scope
    from src.skills import history as skill_history
    from src.organise.harvest import _memory_manager
    from src.organise.memory_review import may_manage_memory
    from src.vault import history as vault_history, library, memories as vault_memories
    if not may_manage_memory(owner):
        return None
    text = verdict["rule"]
    manager, vector = _memory_manager()
    job = f"skillcheck-{uuid.uuid4().hex[:10]}"
    sid = skill_history.source_session(owner, name)
    with vault_history.actor("system", job=job, reason="skill check: rule"):
        got = memory_dedupe.capture(manager, text, kind="pref", scope=default_scope(sid, owner),
                                    session_id=sid or None,
                                    source=AGENT_CLEAN_SOURCE if _trusted(row) else AUTO_OUTSIDE_SOURCE,
                                    owner=owner or None, vector=vector, source_ref=SKILL_CHECK_REF + name)
    if got.get("action") == "duplicate":
        return [], f"Already a preference: {text}"
    step = (library.rule_undo_step(got["entry"], got["rule_page"]) if got.get("rule_page")
            else {"op": "vault_job", "owner": vault_memories._owner_key(owner) or "", "job": job,
                  "reindex": "memory"})
    return [step], f"Now a preference: {text}"


def _to_page(sm, name: str, owner: Optional[str], verdict: dict, row: dict) -> Optional[Tuple[list, str]]:
    """New wiki page in Inbox/ (C.VAULT_NEW_PAGE_HOME), the skill's trust kept; -> (undo steps, label)."""
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    if not vs.enabled():
        return None
    title, text = verdict["page"]["title"], verdict["page"]["text"]
    trusted = _trusted(row)
    props = {"source": "skill", "skill": name}
    if not trusted:
        props["trust"] = "untrusted"
    vo = owner or None
    job = f"skillcheck-{uuid.uuid4().hex[:10]}"
    with vault_history.actor("system", job=job, reason="skill check: wiki page",
                             trust=vault_trust.AGENT if trusted else vault_trust.AGENT_TAINTED):
        page = vault_editor.create_page(vo, C.VAULT_INBOX_FOLDER, title, f"# {title}\n\n{text}\n", props)
    where = str((page or {}).get("path") or title)
    return [{"op": "vault_job", "owner": vo or "", "job": job}], f"Filed as wiki page: {where}"


def _undo(owner: Optional[str], steps: list) -> None:
    from src.data import housekeeping_runs as hr
    for step in reversed(steps or []):
        hr._apply_step(owner, step)


def covered_by(sm, name: str, owner: Optional[str], verdict: dict) -> List[str]:
    """Names in ``redundant_with`` that are live skills (built-ins too)."""
    from src.skills.store import known_names
    live = set(known_names(sm, owner, exclude=name))
    return [n for n in verdict.get("redundant_with") or [] if n in live]


def plan(sm, name: str, owner: Optional[str], verdict: dict) -> Optional[str]:
    """What applying ``verdict`` does, for a card: ``rule`` / ``page`` / ``bin``, or None (keep)."""
    kind = verdict.get("kind")
    if kind == "preference":
        return "rule"
    if kind == "knowledge":
        return "page"
    if kind in BIN_KINDS or (kind == "duplicate" and covered_by(sm, name, owner, verdict)):
        return "bin"
    return None


def apply(sm, name: str, owner: Optional[str], verdict: dict) -> Optional[dict]:
    """Route a not-a-skill verdict: rule / wiki page made, then the skill to the bin (Restore undoes both).
    -> {"kind", "label", "undo"} or None (kept: useful, unnamed duplicate, no privilege / wiki off, gone)."""
    kind = verdict.get("kind")
    if kind != "useful":
        sm.set_necessity(name, False, verdict.get("redundant_with"), verdict.get("reason") or "", owner=owner,
                         kind=kind)
    what = plan(sm, name, owner, verdict)
    row = _row(sm, name, owner)
    if what is None or row is None or row.get("status") == "binned":
        return None
    steps, label = [], ""
    if what == "bin":
        dup = covered_by(sm, name, owner, verdict) if kind == "duplicate" else []
        label = f"Duplicate of {', '.join(dup)}" if dup else ("One-off" if kind == "one_off" else "Too generic")
    else:
        made = (_to_rule if what == "rule" else _to_page)(sm, name, owner, verdict, row)
        if made is None:
            return None
        steps, label = made
    if not sm.archive_skill(name, owner=owner):
        _undo(owner, steps)
        return None
    info = {"kind": kind, "label": label, "undo": steps, "at": int(time.time())}
    sm.set_routed(name, info, owner=owner)
    reason = verdict.get("reason") or ""
    sm.set_necessity(name, False, verdict.get("redundant_with"), f"{reason} {label}.".strip() if label else reason,
                     owner=owner, kind=kind)
    return info


async def check_one(sm, name: str, owner: Optional[str]) -> Optional[dict]:
    """Judge one skill, record it by fingerprint, route / bin what is no skill."""
    from src.models.task_endpoint import resolve_task_endpoint
    fp = sm.content_fingerprint(name, owner)
    md = sm.read_skill_md(name, owner=owner)
    if not fp or not md:
        return None
    url, model, headers = resolve_task_endpoint(owner=owner)
    if not url or not model:
        return None
    result = await judge(md, others_of(sm, name, owner), url, model, headers)
    if result is None or sm.content_fingerprint(name, owner) != fp:
        return None
    sm.set_quick_check(name, fp, result, owner=owner)
    try:
        routed = await asyncio.to_thread(apply, sm, name, owner, result)
    except Exception:
        logger.warning("Skill check: %s not routed", name, exc_info=True)
        routed = None
    return {**result, "routed": routed}


async def _run(sm, owner: Optional[str], names: List[str]) -> None:
    for name in names:
        key = (owner or "", name)
        try:
            await check_one(sm, name, owner)
        except Exception:
            logger.debug("Skill quick check failed for %s", name, exc_info=True)
        finally:
            _running.discard(key)


def schedule(sm, owner: Optional[str], *, now: Optional[float] = None) -> List[str]:
    """Start checks for unchecked agent skills (background; rate-limited per owner)."""
    now = time.time() if now is None else now
    if now - _last_scan.get(owner or "", 0.0) < SCAN_EVERY_SECONDS:
        return []
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return []
    _last_scan[owner or ""] = now
    names = []
    for s in sm.load(owner=owner):
        key = (owner or "", s.get("name"))
        if pending(s) and key not in _running:
            names.append(s["name"])
            _running.add(key)
        if len(names) >= MAX_PER_SCAN:
            break
    if names:
        from core.off_loop import spawn
        spawn(_run(sm, owner, names), keep=_tasks, loop=loop)
    return names
