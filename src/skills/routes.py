"""Skills REST API; one Skills/<name>.md page per skill (src/vault/skill_pages.py)."""

from core.off_loop import off_loop, spawn as _spawn
import asyncio
import logging
import re
from typing import List, Optional

import httpx

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from src.skills.store import SkillsManager, is_trusted_builtin
from core.deps import owner_of
from src.trust.prompt_security import untrusted_context_message
from src.models.text_helpers import strip_think
from src.models.reply_json import reply_json
from core.sse import iter_events
from src.skills import run_cleanup as _run_cleanup
from core.middleware import require_admin
from core.request_body import json_object
from src.settings.read import setting

logger = logging.getLogger(__name__)

_VERDICT_PROSE_RE = re.compile(
    r'verdict["\'\s:]*["\']?(pass|needs_work|fail|inconclusive)', re.I
)


def _verdict_efficiency(verdict: Optional[dict]) -> dict:
    if not isinstance(verdict, dict):
        return {}
    out = {"audit_summary": str(verdict.get("summary") or "")[:2000]}
    for key in ("saved_turns", "saved_tool_calls"):
        if key not in verdict:
            continue
        try:
            out[key] = int(verdict.get(key))
        except (TypeError, ValueError):
            pass
    baseline = str(verdict.get("baseline_verdict") or "").lower().strip()
    if baseline in {"better", "same", "worse", "unknown"}:
        out["baseline_verdict"] = baseline
    if "usefulness" in verdict:
        try:
            out["usefulness"] = max(0.0, min(1.0, float(verdict.get("usefulness"))))
        except (TypeError, ValueError):
            pass
    return out


class SkillAddRequest(BaseModel):
    name: Optional[str] = Field(None, max_length=80)
    description: Optional[str] = Field(None, max_length=200)
    category: str = Field("general", max_length=40)
    tags: List[str] = Field(default_factory=list)
    platforms: List[str] = Field(default_factory=list)
    requires_toolsets: List[str] = Field(default_factory=list)
    fallback_for_toolsets: List[str] = Field(default_factory=list)
    requires_any_toolsets: List[str] = Field(default_factory=list)
    when_to_use: Optional[str] = Field(None, max_length=2000)
    procedure: List[str] = Field(default_factory=list)
    pitfalls: List[str] = Field(default_factory=list)
    verification: List[str] = Field(default_factory=list)
    status: str = "draft"
    version: str = "1.0.0"
    confidence: float = 0.8
    source: str = "user"
    teacher_model: Optional[str] = None
    session_id: Optional[str] = None
    # Free text kept; strict = refuse lint errors
    body_extra: Optional[str] = Field(None, max_length=20000)
    strict: bool = False

    title: Optional[str] = Field(None, max_length=200)
    problem: Optional[str] = Field(None, max_length=2000)
    solution: Optional[str] = Field(None, max_length=5000)
    steps: List[str] = Field(default_factory=list)


class SkillImportUrlRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2000)


class SkillUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    tags: Optional[List[str]] = None
    platforms: Optional[List[str]] = None
    requires_toolsets: Optional[List[str]] = None
    fallback_for_toolsets: Optional[List[str]] = None
    requires_any_toolsets: Optional[List[str]] = None
    when_to_use: Optional[str] = None
    procedure: Optional[List[str]] = None
    pitfalls: Optional[List[str]] = None
    verification: Optional[List[str]] = None
    status: Optional[str] = None
    version: Optional[str] = None
    confidence: Optional[float] = None
    body_extra: Optional[str] = None
    title: Optional[str] = None
    problem: Optional[str] = None
    solution: Optional[str] = None
    steps: Optional[List[str]] = None


def _skill_test_task(skill: dict) -> str:
    if not isinstance(skill, dict):
        skill = {}
    ctx = (skill.get("when_to_use") or skill.get("description") or skill.get("name") or "").strip()
    return (
        "Complete this task end-to-end. Use this exact task context and do not ask "
        "the user for more input. Show the skill working with read-only steps where "
        "you can. If a write is needed, make one small new test item, state it "
        "explicitly, then verify the result. Do not change or delete existing items "
        "or perform externally visible actions. Task context: " + (ctx or "(general)")
    )


def _skill_baseline_task(skill: dict) -> str:
    return _skill_test_task(skill)


def _skill_test_messages(md: str, task: str) -> list[dict]:
    """Keep user-editable skill text out of system role."""
    return [
        {
            "role": "system",
            "content": (
                "You are TESTING a skill. Follow the supplied reusable procedure "
                "to complete the user's task for real, using available tools step "
                "by step. If the skill is wrong, unclear, or references tools that "
                "do not exist, do your best; the problems will be reviewed afterward. "
                + _run_cleanup.TEST_RUN_NOTE
            ),
        },
        untrusted_context_message("skill under test", md),
        {"role": "user", "content": task},
    ]


def _skill_baseline_messages(task: str) -> list[dict]:
    return [
        {
            "role": "system",
            "content": (
                "You are completing a baseline audit run. Do not use any saved "
                "skill text. Solve the user's task using only your normal tools "
                "and reasoning. " + _run_cleanup.TEST_RUN_NOTE
            ),
        },
        {"role": "user", "content": task},
    ]


async def _eval_skill_run(skill_md: str, task: str, transcript: str,
                          url: str, model: str, headers: Optional[dict],
                          baseline_transcript: str = "",
                          skill_stats: Optional[dict] = None,
                          baseline_stats: Optional[dict] = None,
                          workload: str = "foreground") -> dict:
    """LLM judge grades skill test transcript. Advisory only."""
    from src.models.llm_core import llm_call_async

    sys_prompt = (
        "You are a strict QA reviewer judging whether an AI 'skill' (a reusable "
        "procedure) actually works. You are given the SKILL, the TASK it was tested "
        "on, and the TRANSCRIPT of the agent's run.\n\n"
        "Judge honestly:\n"
        "- The functional verdict judges ONLY whether the SKILL RUN completed the "
        "task correctly and whether the skill procedure is usable. A correct skill "
        "run is pass even when the baseline is equally good. Record comparative "
        "value separately in baseline_verdict/usefulness.\n"
        "- Did following the skill accomplish the task accurately?\n"
        "- Are the steps clear, correct, and reproducible?\n"
        "- Did it reference tools/commands that don't exist or that errored?\n"
        "- Separately, compared with the baseline run WITHOUT the skill, did the skill make "
        "the agent more accurate, use fewer turns/tool calls, or avoid avoidable "
        "thrashing?\n"
        "- Do NOT penalize a skill merely for being broad or generic. A broad "
        "skill is useful if it makes the agent finish correctly in fewer turns "
        "or with fewer tools than baseline.\n"
        "- METADATA: do the frontmatter fields match what the skill actually does? "
        "Flag wrong/misleading/missing tags, a wrong category, a when_to_use that "
        "doesn't describe the real trigger, or a description that oversells or "
        "mismatches the body. List each metadata problem in 'issues' (prefix it "
        "with 'metadata:'). Metadata problems alone do NOT make the verdict 'fail' "
        "if the procedure works — note them as issues on an otherwise-passing run.\n\n"
        "Never use inconclusive merely because the baseline was the same or better. "
        "IMPORTANT — fairness rule: if the SKILL RUN could NOT proceed because it lacked "
        "an input or target the test never provided (e.g. there was no document/"
        "email/data to act on, so the agent reasonably asked for it), that is NOT "
        "the skill's fault. Return verdict \"inconclusive\" — do NOT mark it fail "
        "or needs_work. Only judge the skill's PROCEDURE; reserve fail/needs_work "
        "for when the steps themselves are wrong, vague, or reference missing tools.\n\n"
        "If you need to reason, do it inside <think></think> FIRST. Then output "
        "ONLY this JSON (no fences):\n"
        'Set baseline_verdict to how the SKILL RUN compares to the BASELINE RUN.\n\n'
        '{"verdict": "pass" | "needs_work" | "fail" | "inconclusive", '
        '"confidence": 0.0-1.0, "summary": "one short sentence", '
        '"issues": ["short issue", ...], '
        '"baseline_verdict": "better" | "same" | "worse" | "unknown", '
        '"usefulness": 0.0-1.0, "saved_turns": integer, "saved_tool_calls": integer}'
    )
    def _clip(t: str, limit: int = 24000) -> str:
        t = (t or "").strip() or "(no output produced)"
        if len(t) <= limit:
            return t
        head = limit // 4
        return t[:head] + "\n\n…[transcript trimmed for length]…\n\n" + t[-(limit - head):]
    skill_stats = skill_stats or {}
    baseline_stats = baseline_stats or {}
    user_msg = (
        f"=== SKILL ===\n{(skill_md or '')[:4000]}\n\n"
        f"=== TASK ===\n{task}\n\n"
        f"=== SKILL RUN STATS ===\n"
        f"turns={skill_stats.get('turns', 'unknown')} "
        f"tool_calls={skill_stats.get('tool_calls', 'unknown')}\n\n"
        f"=== SKILL RUN TRANSCRIPT ===\n{_clip(transcript)}\n\n"
        f"=== BASELINE RUN WITHOUT SKILL STATS ===\n"
        f"turns={baseline_stats.get('turns', 'unknown')} "
        f"tool_calls={baseline_stats.get('tool_calls', 'unknown')}\n\n"
        f"=== BASELINE RUN WITHOUT SKILL TRANSCRIPT ===\n{_clip(baseline_transcript)}"
    )
    _VERDICTS = ("pass", "needs_work", "fail", "inconclusive")

    def _parse(raw: str):
        """Final result dict, or None if unparseable."""
        text = (raw or '')
        text = strip_think(text, prompt_echo=False)

        # last object with "verdict" wins
        data = reply_json(text, keys=("verdict",), pick="last")

        v = str(data.get("verdict", "")).lower().strip() if isinstance(data, dict) else None
        if v not in _VERDICTS:
            km = _VERDICT_PROSE_RE.search(text)
            if km:
                v = km.group(1).lower()
                if data is None:
                    data = {}
        if not isinstance(data, dict) or v not in _VERDICTS:
            return None
        try:
            conf = float(data.get("confidence", 0))
        except (TypeError, ValueError):
            conf = 0
        try:
            usefulness = float(data.get("usefulness", 0.0))
        except (TypeError, ValueError):
            usefulness = 0.0
        try:
            saved_turns = int(data.get("saved_turns", 0))
        except (TypeError, ValueError):
            saved_turns = 0
        try:
            saved_tool_calls = int(data.get("saved_tool_calls", 0))
        except (TypeError, ValueError):
            saved_tool_calls = 0
        return {
            "verdict": v,
            "confidence": max(0.0, min(1.0, conf)),
            "summary": str(data.get("summary", ""))[:400],
            "issues": [str(x)[:200] for x in (data.get("issues") or []) if str(x).strip()][:8],
            "baseline_verdict": (
                str(data.get("baseline_verdict", "unknown")).lower().strip()
                if str(data.get("baseline_verdict", "unknown")).lower().strip() in {"better", "same", "worse", "unknown"}
                else "unknown"
            ),
            "usefulness": max(0.0, min(1.0, usefulness)),
            "saved_turns": saved_turns,
            "saved_tool_calls": saved_tool_calls,
        }

    last_text = ""
    last_err = None
    for attempt in range(2):
        msgs = [{"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_msg}]
        if attempt == 1:
            msgs[0]["content"] = (
                sys_prompt + "\n\nDO NOT use <think> or any reasoning. Your reply "
                "must START with '{' and be ONLY the JSON object, nothing else."
            )
        try:
            raw = await llm_call_async(
                url, model, msgs,
                temperature=0.1, max_tokens=32768, headers=headers, timeout=180,
                workload=workload,
            )
        except Exception as e:
            last_err = e
            continue
        last_text = (raw or '')
        parsed = _parse(raw)
        if parsed is not None:
            return parsed

    if last_err is not None and not last_text:
        return {"verdict": "unknown", "confidence": 0, "summary": f"Review call failed: {last_err}", "issues": []}
    return {"verdict": "unknown", "confidence": 0,
            "summary": "Reviewer returned unparseable output.", "issues": [], "raw": last_text[:300]}


async def _eval_skill_necessity(skill_md: str, others: list, url: str, model: str,
                                headers: Optional[dict],
                                workload: str = "foreground") -> Optional[dict]:
    """Necessity check (src/skills/quick_check.py judge). {necessary, kind, redundant_with, reason} or None."""
    from src.skills.quick_check import judge
    data = await judge(skill_md, others, url, model, headers, workload=workload)
    if data is None:
        return None
    return {
        "necessary": data["kind"] == "useful",
        "kind": data["kind"],
        "redundant_with": data["redundant_with"],
        "reason": data["reason"],
        **({"verdict": data} if data["kind"] in ("preference", "knowledge") else {}),
    }


def _should_check_retrieval_precision(skill: dict) -> bool:
    """Cheap prefilter for retrieval-precision judge."""
    broad = {
        "arch", "arch linux", "linux", "network", "networking", "wifi",
        "installation", "install", "system", "ssh", "document", "documents",
        "search", "email", "calendar", "gpu", "server", "python",
    }
    if not isinstance(skill, dict):
        return False
    tags = {str(t or "").strip().lower() for t in (skill.get("tags") or [])}
    if tags & broad:
        return True
    text = " ".join([
        str(skill.get("name") or ""),
        str(skill.get("description") or ""),
        str(skill.get("when_to_use") or ""),
    ]).lower()
    return sum(1 for t in broad if t in text) >= 2


async def _eval_skill_retrieval_precision(skill_md: str, others: list,
                                          url: str, model: str,
                                          headers: Optional[dict],
                                          workload: str = "foreground") -> Optional[dict]:
    """Advisory: would metadata over-select this skill?"""
    from src.models.llm_core import llm_call_async

    catalog = "\n".join(f"- {o.get('name')}: {o.get('description', '')}" for o in others[:80]) or "(no other skills)"
    sys_prompt = (
        "You are auditing retrieval metadata for a reusable AI skill. The app selects "
        "skills by matching user requests against the skill name, description, tags, "
        "when_to_use, and procedure text. Judge whether this skill is likely to be "
        "over-selected for nearby but wrong requests.\n\n"
        "Focus ONLY on metadata/retrieval precision, not whether the procedure works. "
        "Flag broad tags such as network, installation, system, document, search, ssh, "
        "python, gpu, or server when they would cause this narrow skill to match too "
        "many adjacent tasks. Recommend narrower tags/when_to_use wording. Compare "
        "against the other skills to spot boundaries.\n\n"
        "Return ok=true only when the trigger metadata is narrow enough. If not ok, "
        "issues MUST start with 'metadata: retrieval:' and be actionable. Output ONLY JSON:\n"
        '{"ok": true|false, "summary": "one short sentence", "issues": ["metadata: retrieval: ..."]}'
    )
    user_msg = (
        f"=== SKILL UNDER REVIEW ===\n{(skill_md or '')[:5000]}\n\n"
        f"=== OTHER SKILLS IN LIBRARY ===\n{catalog[:5000]}\n\n"
        "Decide if this skill's retrieval metadata should be narrowed so it only "
        "fires for its intended scenario and not for adjacent skills above."
    )
    try:
        raw = await llm_call_async(
            url, model,
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
            temperature=0.1, max_tokens=4096, headers=headers, timeout=90,
            workload=workload,
        )
    except Exception as e:
        logger.warning(f"Retrieval precision check failed: {e}")
        return None
    data = reply_json(raw, keys=("ok",))
    if data is None:
        return None
    return {
        "ok": bool(data.get("ok")),
        "summary": str(data.get("summary", ""))[:300],
        "issues": [str(x)[:220] for x in (data.get("issues") or []) if str(x).strip()][:6],
    }


def _skill_mcp_tools(md: str) -> set:
    """MCP tools skill names, offered even if retrieval misses."""
    import re as _re2
    try:
        from src.tools.execution import get_mcp_manager
        manager = get_mcp_manager()
        tools = manager.get_all_tools() if manager is not None else []
    except Exception:
        return set()
    text = md or ""
    return {
        t["qualified_name"] for t in tools
        if t.get("name") and t.get("qualified_name")
        and _re2.search(r"(?<![A-Za-z0-9_])" + _re2.escape(t["name"]) + r"(?![A-Za-z0-9_])", text)
    }


_skill_test_jobs: dict = {}


def _test_record_start(job: dict, owner, name: str) -> str:
    import uuid as _uuid
    from urllib.parse import quote as _quote
    from src.app import status as app_status
    from src.constants import SKILL_TEST_STATUS_KIND, SKILL_TEST_STATUS_LABEL
    rid = _uuid.uuid4().hex[:12]
    job["status_id"] = rid
    job["status_key"] = app_status.job_start(
        SKILL_TEST_STATUS_KIND, rid, owner, title=name, base=SKILL_TEST_STATUS_LABEL, href="#skill-" + _quote(name, safe=""))
    return rid


def _test_record_state(job: dict, status: str) -> None:
    """``job['status']`` set and mirrored on its record (awaiting_approval = waiting for you)."""
    from src.app import status as app_status
    job["status"] = status
    key = job.get("status_key")
    if not key:
        return
    if status == "awaiting_approval":
        app_status.job_state(key, "waiting_you", "approval")
    elif status == "running":
        app_status.job_state(key, "running")
    else:
        verdict = job.get("verdict") if isinstance(job.get("verdict"), dict) else {}
        word = str(verdict.get("verdict") or "").replace("_", " ")
        detail = f"{word}: {verdict.get('summary') or ''}".strip(": ") if word else ""
        app_status.job_end(key, "failed" if status == "failed" else "stopped" if status == "stopped" else "done",
                           detail)


def _test_record_step(job: dict, current: str) -> None:
    from src.app import status as app_status
    if job.get("status_key"):
        app_status.job_step(job["status_key"], current)


async def _guard_skill_test(job: dict, coro) -> None:
    """A test task that dies still ends its record."""
    try:
        await coro
    except asyncio.CancelledError:
        if job.get("status") == "running":
            _test_record_state(job, "stopped")
        raise
    except Exception as exc:
        logger.warning("Skill test failed", exc_info=True)
        job.setdefault("log", []).append({"type": "error", "error": str(exc)})
        if job.get("status") == "running":
            job["verdict"] = job.get("verdict") or {"verdict": "unknown", "confidence": 0,
                                                    "summary": f"Test failed: {exc}", "issues": []}
            _test_record_state(job, "done")


def _skill_run_tool_policy(owner):
    from src.trust.policy import build_effective_tool_policy
    from src.trust.security import run_denied_tools
    return build_effective_tool_policy(disabled_tools=run_denied_tools(owner))


def _test_log_emit(log: list, arm: str):
    """Cleanup events into a manual test's log, tagged with the arm."""
    def emit(ev):
        log.append({**ev, "arm": arm} if str(ev.get("type") or "").startswith("cleanup_") else ev)
    return emit


async def _revert_test_changes(job: dict, owner, messages, transcript: str, url, model, headers, md: str):
    """Manual test's own changes undone; cleanup turn logged."""
    changes = job.pop("_changes", None)
    return await _run_cleanup.revert(
        owner, changes, messages=messages, transcript=transcript, url=url, model=model, headers=headers,
        forced_tools=_skill_mcp_tools(md), emit=_test_log_emit(job["log"], "skill"))


def _note_leftovers(job: dict, cleanups: list) -> None:
    found = [c for c in cleanups if c]
    job["cleanup"] = {"results": found, "summary": _run_cleanup.summary(found)}
    left = _run_cleanup.leftovers(found)
    if left and isinstance(job.get("verdict"), dict):
        job["verdict"]["leftovers"] = left


async def _run_skill_test_job(
    key,
    name,
    md,
    task,
    url,
    model,
    headers,
    owner,
    skills_manager=None,
    *,
    messages=None,
    transcript=None,
    exact_approval=None,
    request_authority=None,
):
    """Background: run skill in agent loop, judge it, write _skill_test_jobs."""
    from src.agent.loop import stream_agent_loop
    from src.tools.runtime.authority import create_request_authority

    job = _skill_test_jobs.get(key)
    if job is None:
        return
    log = job["log"]
    transcript = transcript if isinstance(transcript, list) else []
    say_buf = []
    skill_stats = {"turns": 0, "tool_calls": 0}

    def _flush_say():
        if say_buf:
            log.append({"type": "say", "text": "".join(say_buf)})
            say_buf.clear()

    messages = list(messages) if isinstance(messages, list) else _skill_test_messages(md, task)
    _skill_run_policy = _skill_run_tool_policy(owner)
    changes = job.get("_changes") or _run_cleanup.ArmChanges()
    job["_changes"] = changes
    with changes.bound():
        try:
            async for chunk in stream_agent_loop(
                url, model, messages, headers=headers,
                temperature=0.3, max_tokens=0, max_rounds=8, owner=owner,
                exact_approval=exact_approval,
                forced_tools=_skill_mcp_tools(md) or None,
                review_source="skill test",
                request_authority=(request_authority or (
                    exact_approval.pending.request_authority if exact_approval is not None else None
                ) or create_request_authority(owner=owner, chat=False, policy=_skill_run_policy)),
                tool_policy=_skill_run_policy,
                disabled_tools=set(_skill_run_policy.disabled_tools),
            ):
                for d in [e.payload for e in iter_events(chunk) if e.payload is not None and not e.is_error]:
                    if d.get("delta"):
                        say_buf.append(d["delta"]); transcript.append(d["delta"])
                    elif d.get("type") == "tool_start":
                        _flush_say()
                        skill_stats["tool_calls"] += 1
                        cmd = str(d.get("command") or d.get("args") or "")[:300]
                        log.append({"type": "tool_start", "tool": d.get("tool"), "command": cmd})
                        _test_record_step(job, str(d.get("tool") or ""))
                        transcript.append(f"\n[tool {d.get('tool')}] {cmd}\n")
                    elif d.get("type") == "tool_output":
                        _flush_say()
                        approval = d.get("ask_user")
                        log.append(_run_cleanup.card_event(d))
                        transcript.append(f"[output] {str(d.get('output') or '')[:600]}\n")
                        changes.observe(d)
                        if (
                            isinstance(approval, dict)
                            and approval.get("kind") == "tool_approval"
                            and approval.get("approval_id")
                        ):
                            job["approval"] = approval
                            job["_transcript"] = transcript
                            _test_record_state(job, "awaiting_approval")
                            return
                    elif d.get("type") == "agent_step":
                        _flush_say()
                        try:
                            skill_stats["turns"] = max(skill_stats["turns"], int(d.get("round") or 0))
                        except (TypeError, ValueError):
                            pass
                        log.append({"type": "agent_step", "round": d.get("round")})
                        transcript.append(f"\n--- round {d.get('round')} ---\n")
                    elif d.get("type") == "metrics":
                        data = d.get("data") or {}
                        try:
                            skill_stats["turns"] = max(skill_stats["turns"], int(data.get("agent_rounds") or 0))
                        except (TypeError, ValueError):
                            pass
                        try:
                            skill_stats["tool_calls"] = max(skill_stats["tool_calls"], int(data.get("tool_calls") or 0))
                        except (TypeError, ValueError):
                            pass
                    if len(log) > 600:
                        del log[0:len(log) - 600]
            _flush_say()
        except Exception as e:
            _flush_say()
            log.append({"type": "error", "error": str(e)})

    job.pop("approval", None)
    job.pop("_transcript", None)
    job.pop("_run", None)
    cleanups = [await _revert_test_changes(job, owner, messages, "".join(transcript), url, model, headers, md)]
    log.append({"type": "evaluating"})
    _test_record_step(job, "Comparing with a run without the skill")
    try:
        baseline_task = task
        log.append({"type": "agent_step", "round": "baseline"})
        baseline_transcript, baseline_stats, baseline_approval = await _run_skill_audit_arm(
            _skill_baseline_messages(baseline_task),
            url,
            model,
            headers,
            owner,
            forced_tools=_skill_mcp_tools(md),
            emit=_test_log_emit(log, "baseline"),
        )
        cleanups.append(baseline_stats.get("cleanup"))
        if baseline_approval is not None:
            try:
                from src.tools.approvals import tool_approval_store
                tool_approval_store.consume(
                    baseline_approval.get("approval_id"),
                    decision="deny",
                    owner=owner,
                    session_id=None,
                    record_decision=False,
                )
            except Exception:
                logger.debug("Could not retire manual-test baseline approval", exc_info=True)
        job["verdict"] = await _eval_skill_run(
            md,
            task,
            "".join(transcript),
            url,
            model,
            headers,
            baseline_transcript=baseline_transcript,
            skill_stats=skill_stats,
            baseline_stats=baseline_stats,
        )
    except Exception as e:
        job["verdict"] = {"verdict": "unknown", "confidence": 0, "summary": f"Eval failed: {e}", "issues": []}
    _note_leftovers(job, cleanups)
    if skills_manager is not None:
        v = (job["verdict"] or {}).get("verdict") or "unknown"
        try:
            skills_manager.set_audit(
                name,
                v,
                by_teacher=False,
                worker_model=model,
                owner=owner,
                **_verdict_efficiency(job.get("verdict")),
            )
        except Exception:
            pass
        conf = {"pass": 0.95, "needs_work": 0.6, "fail": 0.4}.get(v)
        if conf is not None:
            try:
                skills_manager.update_skill(name, {"confidence": conf}, owner=owner)
            except Exception:
                pass
    _test_record_state(job, "done")


async def _finish_denied_skill_test(job: dict, run: dict, transcript: str) -> None:
    """Denied manual test undoes what ran before the held action, then ends."""
    cleanup = None
    try:
        cleanup = await _revert_test_changes(
            job, run.get("owner"), _skill_test_messages(run.get("md", ""), job.get("task", "")), transcript,
            run.get("url"), run.get("model"), run.get("headers"), run.get("md", ""))
    except Exception:
        logger.warning("Denied skill test cleanup failed", exc_info=True)
    job["verdict"] = {
        "verdict": "inconclusive",
        "confidence": 1.0,
        "summary": "The test stopped because its exact action was denied.",
        "issues": [],
    }
    _note_leftovers(job, [cleanup])
    _test_record_state(job, "done")


_skill_audit_jobs: dict = {}


def _audit_auto_publish_policy(owner) -> tuple[bool, float]:
    try:
        from src.settings.routes.prefs import _load_for_user
        prefs = _load_for_user(owner) or {}
    except Exception:
        prefs = {}
    # Floor from setting, never pref
    from src.settings.schema import read
    enabled = bool(prefs.get("auto_approve_skills", True))
    return enabled, float(read("skill_autosave_min_confidence"))


def _is_binned_now(skills_manager, name: str, owner) -> bool:
    """Never overwrite status of user-archived skill."""
    try:
        row = next((s for s in skills_manager.load(owner=owner) if s.get("name") == name), None)
    except Exception:
        return False
    return bool(row) and row.get("status") == "binned"


def _skill_duplicate_blocker(skills_manager, name: str, owner) -> Optional[str]:
    """Cheap duplicate guard matching UI grouping."""
    from src.skills.editor import base_name as _base, skill_similarity as _sim
    from src.constants import SKILL_SIMILAR_THRESHOLD

    def _score(sk: dict) -> float:
        return (
            (100000 if (sk.get("status") == "published") else 0)
            + int(sk.get("uses") or 0) * 100
            + round(float(sk.get("confidence") or 0) * 100)
            + (-5 if sk.get("audit_by_teacher") else 0)
            - (len(str(sk.get("name") or "")) / 1000)
        )

    skills = [s for s in skills_manager.load(owner=owner) if s.get("status") != "binned"]
    current = next((s for s in skills if (s.get("name") or s.get("id")) == name), None)
    if not current:
        return None
    # Pinned skill never duplicate loser
    if current.get("pinned"):
        return None
    duplicates = []
    cur_name = current.get("name") or current.get("id") or name
    for other in skills:
        other_name = other.get("name") or other.get("id")
        if not other_name or other_name == cur_name:
            continue
        if _base(cur_name) == _base(other_name) or _sim(current, other) >= SKILL_SIMILAR_THRESHOLD:
            duplicates.append(other)
    if not duplicates:
        return None
    keeper = sorted([current, *duplicates], key=_score, reverse=True)[0]
    keeper_name = keeper.get("name") or keeper.get("id") or ""
    if keeper_name and keeper_name != cur_name:
        try:
            skills_manager.set_necessity(
                cur_name,
                False,
                [keeper_name],
                f"Lower-priority duplicate of {keeper_name}",
                owner=owner,
            )
        except Exception:
            pass
        return keeper_name
    return None


def _finalize_audit_batch(skills_manager, results: list[dict], owner, log) -> None:
    """Draft failures, bin duplicate losers, publish best copy."""
    import re as _re

    auto_publish, min_conf = _audit_auto_publish_policy(owner)
    current = [
        s for s in skills_manager.load(owner=owner)
        if not is_trusted_builtin(s) and s.get("status") != "binned"
    ]
    by_name = {s.get("name"): s for s in current if s.get("name")}
    processed = {str(r.get("skill")) for r in results if r.get("skill")}
    protected = {
        str(r.get("skill")) for r in results
        if r.get("skill") and r.get("result") in {"approval_required", "superseded"}
    }
    pinned = {name for name, s in by_name.items() if s.get("pinned")}

    def tokens(sk: dict) -> set[str]:
        text = " ".join([
            str(sk.get("name") or ""), str(sk.get("description") or ""),
            str(sk.get("when_to_use") or ""), " ".join(sk.get("procedure") or []),
            " ".join(sk.get("tags") or []),
        ]).lower()
        text = _re.sub(r"-\d+\b", "", text)
        return {
            t for t in _re.split(r"[^a-z0-9]+", text)
            if len(t) > 2 and t not in {"the", "and", "with", "for", "from", "using"}
        }

    def similar(a: dict, b: dict) -> float:
        left, right = tokens(a), tokens(b)
        return len(left & right) / max(1, len(left | right)) if left and right else 0.0

    def base(name: str) -> str:
        return _re.sub(r"-\d+$", "", str(name or ""))

    def score(sk: dict) -> float:
        try:
            confidence = float(sk.get("confidence") or 0)
        except (TypeError, ValueError):
            confidence = 0.0
        return (
            (100000 if sk.get("status") == "published" else 0)
            + int(sk.get("uses") or 0) * 100
            + round(confidence * 100)
            + (-5 if sk.get("audit_by_teacher") else 0)
            - len(str(sk.get("name") or "")) / 1000
        )

    for name in processed - protected:
        skill = by_name.get(name)
        if not skill:
            continue
        verdict = str(skill.get("audit_verdict") or "").lower()
        try:
            confidence = float(skill.get("confidence") or 0)
        except (TypeError, ValueError):
            confidence = 0.0
        if verdict in {"needs_work", "fail"} or (
            verdict == "pass" and confidence < min_conf
        ):
            if _is_binned_now(skills_manager, name, owner):
                continue
            try:
                skills_manager.update_skill(name, {"status": "draft"}, owner=owner)
                log(f"{name}: kept as draft after audit")
            except Exception:
                logger.warning("Could not bin audited skill %s", name, exc_info=True)

    parent = {s["name"]: s["name"] for s in current}

    def find(name: str) -> str:
        while parent[name] != name:
            parent[name] = parent[parent[name]]
            name = parent[name]
        return name

    def unite(left: str, right: str) -> None:
        left, right = find(left), find(right)
        if left != right:
            parent[right] = left

    for index, left in enumerate(current):
        for right in current[index + 1:]:
            if base(left["name"]) == base(right["name"]) or similar(left, right) >= 0.38:
                unite(left["name"], right["name"])
    groups: dict[str, list[dict]] = {}
    for skill in current:
        groups.setdefault(find(skill["name"]), []).append(skill)

    for group in groups.values():
        if len(group) < 2:
            continue
        passing = []
        for skill in group:
            if skill["name"] not in processed or skill["name"] in protected:
                continue
            if str(skill.get("audit_verdict") or "").lower() != "pass":
                continue
            try:
                confidence = float(skill.get("confidence") or 0)
            except (TypeError, ValueError):
                confidence = 0.0
            if confidence >= min_conf:
                passing.append(skill)
        if not passing:
            continue
        keeper = max(passing, key=score)
        if auto_publish and not _is_binned_now(skills_manager, keeper["name"], owner):
            try:
                skills_manager.update_skill(keeper["name"], {"status": "published"}, owner=owner)
                log(f"{keeper['name']}: auto-approved as best passing duplicate")
            except Exception:
                logger.warning("Could not auto-approve skill %s", keeper["name"], exc_info=True)
        for skill in group:
            name = skill["name"]
            if name == keeper["name"] or name not in processed or name in protected or name in pinned:
                continue
            if _is_binned_now(skills_manager, name, owner):
                continue
            try:
                skills_manager.update_skill(name, {"status": "binned"}, owner=owner)
                log(f"{name}: moved to bin as duplicate of {keeper['name']}")
            except Exception:
                logger.warning("Could not bin duplicate skill %s", name, exc_info=True)


def _audit_flag_text(*parts) -> str:
    text_parts = []
    for part in parts:
        if isinstance(part, dict):
            text_parts.extend(str(v or "") for v in part.values())
        elif isinstance(part, (list, tuple, set)):
            text_parts.extend(str(v or "") for v in part)
        else:
            text_parts.append(str(part or ""))
    return " ".join(text_parts).lower()


_NOT_KEPT_KINDS = {"duplicate": "Duplicate of another skill", "one_off": "Written from a one-off event",
                   "fluff": "Generic advice without concrete steps"}


def _audit_utility_blocker(skill: Optional[dict], necessity: Optional[dict],
                           verdict_data: Optional[dict]) -> Optional[str]:
    """Reason passing skill stays draft, or None."""
    generic_re = re.compile(
        r"\b(duplicat\w*|redundan\w*|overlap\w*|same skill|same procedure)\b",
        re.I,
    )
    if isinstance(necessity, dict) and necessity.get("necessary") is False:
        reason = str(necessity.get("reason") or "")
        kind = necessity.get("kind")
        if kind in _NOT_KEPT_KINDS:
            return reason or _NOT_KEPT_KINDS[kind]
        if kind is None and generic_re.search(reason):
            return reason or "Duplicate or redundant skill"

    if isinstance(verdict_data, dict):
        baseline_verdict = str(verdict_data.get("baseline_verdict") or "unknown").lower()
        try:
            usefulness = float(verdict_data.get("usefulness", 0.0) or 0.0)
        except (TypeError, ValueError):
            usefulness = 0.0
        try:
            saved_turns = int(verdict_data.get("saved_turns", 0) or 0)
        except (TypeError, ValueError):
            saved_turns = 0
        try:
            saved_tool_calls = int(verdict_data.get("saved_tool_calls", 0) or 0)
        except (TypeError, ValueError):
            saved_tool_calls = 0
        if baseline_verdict == "worse":
            return "Skill performed worse than the no-skill baseline"
        verdict_text = _audit_flag_text(
            verdict_data.get("summary"),
            verdict_data.get("issues") or [],
        )
        if generic_re.search(verdict_text):
            return "Audit flagged the skill as duplicate or redundant"
    return None


def _audit_finalize_status(skills_manager, name: str, owner, verdict: str,
                           confidence: Optional[float], necessity: Optional[dict] = None,
                           verdict_data: Optional[dict] = None) -> str:
    auto_publish, min_conf = _audit_auto_publish_policy(owner)
    necessary = True
    current = next((s for s in skills_manager.load(owner=owner) if s.get("name") == name), None)
    if verdict in {"inconclusive", "unknown"}:
        return (current or {}).get("status") or "draft"
    utility_reason = _audit_utility_blocker(current, necessity, verdict_data)
    if (
        isinstance(necessity, dict)
        and necessity.get("necessary") is False
        and necessity.get("redundant_with")
    ):
        necessary = False
    kind = necessity.get("kind") if isinstance(necessity, dict) else None
    if utility_reason:
        necessary = False
        try:
            skills_manager.set_necessity(name, False, (necessity or {}).get("redundant_with") or [],
                                         utility_reason, owner=owner, kind=kind)
        except Exception:
            pass
    from src.skills.quick_check import BIN_KINDS, is_agent_made
    if kind in BIN_KINDS and utility_reason:
        if is_agent_made(current or {}):
            try:
                skills_manager.archive_skill(name, owner=owner)
            except Exception:
                pass
            return "binned"
        return (current or {}).get("status") or "draft"
    duplicate_of = _skill_duplicate_blocker(skills_manager, name, owner) if verdict == "pass" else None
    if duplicate_of:
        necessary = False
    c = float(confidence or 0.0)
    status = "published" if (auto_publish and necessary and verdict == "pass" and c >= min_conf) else "draft"
    if _is_binned_now(skills_manager, name, owner):
        return "binned"
    try:
        skills_manager.update_skill(name, {"status": status}, owner=owner)
    except Exception:
        pass
    return status


_METADATA_FIX_KEYS = ("description", "when_to_use", "tags", "category")


def _apply_skill_md(skills_manager, name: str, md: str, owner, metadata_only: bool = False,
                    by: str = "audit", op: str = "repair") -> bool:
    """Parse + persist a skill page; metadata_only keeps procedure. True on success."""
    from src.skills import history as skill_history
    with skill_history.actor(by, op=op):
        return _apply_skill_md_inner(skills_manager, name, md, owner, metadata_only)


def _apply_skill_md_inner(skills_manager, name: str, md: str, owner, metadata_only: bool) -> bool:
    try:
        from src.skills.format import Skill, slugify
        sk = Skill.from_markdown(md)
        # pin name: rename would orphan usage files
        sk.name = name
        if metadata_only:
            return bool(skills_manager.update_skill(
                name, {k: getattr(sk, k) for k in _METADATA_FIX_KEYS}, owner=owner))
        return bool(skills_manager.update_skill(name, {
            "name": sk.name, "description": sk.description, "version": sk.version,
            "category": sk.category, "tags": sk.tags, "platforms": sk.platforms,
            "requires_toolsets": sk.requires_toolsets, "fallback_for_toolsets": sk.fallback_for_toolsets,
            "requires_any_toolsets": sk.requires_any_toolsets,
            # app-owned fields; fixer can't set them
            "when_to_use": sk.when_to_use, "procedure": sk.procedure,
            "pitfalls": sk.pitfalls, "verification": sk.verification, "body_extra": sk.body_extra,
        }, owner=owner))
    except Exception as e:
        logger.warning(f"Audit: could not save edited skill {name}: {e}")
        return False


class SkillAuditUnavailable(RuntimeError):
    """Test infra failed; no evidence about skill."""


async def _run_skill_audit_arm(messages: list[dict], url, model, headers, owner,
                               workload: str = "foreground",
                               forced_tools: Optional[set] = None,
                               emit=None) -> tuple[str, dict, Optional[dict]]:
    """``emit`` gets cleanup log events."""
    import asyncio as _asyncio
    transcript = []
    stats = {"turns": 0, "tool_calls": 0}
    changes = _run_cleanup.ArmChanges()

    async def _clean(turn: bool):
        stats["cleanup"] = await _run_cleanup.revert(
            owner, changes, messages=messages, transcript="".join(transcript), url=url, model=model,
            headers=headers, workload=workload, forced_tools=forced_tools, emit=emit, turn=turn)
    try:
        with changes.bound():
            approval_required = await _skill_audit_arm_stream(messages, url, model, headers, owner, workload,
                                                              forced_tools, transcript, stats, changes)
    except _asyncio.CancelledError:
        await _clean(False)
        raise
    except BaseException:
        await _clean(True)
        raise
    await _clean(True)
    return "".join(transcript), stats, approval_required


async def _skill_audit_arm_stream(messages, url, model, headers, owner, workload, forced_tools,
                                  transcript: list, stats: dict, changes) -> Optional[dict]:
    """Arm's agent loop into ``transcript`` / ``stats``; held approval or None."""
    from src.agent.loop import stream_agent_loop
    from src.tools.runtime.authority import active_request_authority, create_request_authority
    approval_required = None
    _skill_run_policy = _skill_run_tool_policy(owner)
    try:
        async for chunk in stream_agent_loop(
            url, model, messages, headers=headers,
            temperature=0.3, max_tokens=4096, max_rounds=8,
            owner=owner, workload=workload, suppress_skills=True,
            review_source="skill test",
            forced_tools=forced_tools or None,
            request_authority=(active_request_authority()
                               or create_request_authority(owner=owner, chat=False, policy=_skill_run_policy)),
            tool_policy=_skill_run_policy,
            disabled_tools=set(_skill_run_policy.disabled_tools),
        ):
            for ev in iter_events(chunk):
                if ev.is_error:
                    raise SkillAuditUnavailable(ev.error_text or "Audit stream failed")
                d = ev.payload
                if d is None:
                    continue
                if d.get("error") or d.get("type") == "error":
                    raise SkillAuditUnavailable(str(d.get("error") or d.get("message") or "Audit stream failed"))
                if d.get("delta"):
                    transcript.append(d["delta"])
                elif d.get("type") == "tool_start":
                    stats["tool_calls"] += 1
                    transcript.append(f"\n[tool {d.get('tool')}] {str(d.get('command') or d.get('args') or '')[:300]}\n")
                elif d.get("type") == "tool_output":
                    transcript.append(f"[output] {str(d.get('output') or '')[:600]}\n")
                    changes.observe(d)
                    approval = d.get("ask_user")
                    if (
                        isinstance(approval, dict)
                        and approval.get("kind") == "tool_approval"
                    ):
                        approval_required = approval
                        break
                elif d.get("type") == "agent_step":
                    try:
                        stats["turns"] = max(stats["turns"], int(d.get("round") or 0))
                    except (TypeError, ValueError):
                        pass
                    transcript.append(f"\n--- round {d.get('round')} ---\n")
                elif d.get("type") == "metrics":
                    data = d.get("data") or {}
                    try:
                        stats["turns"] = max(stats["turns"], int(data.get("agent_rounds") or 0))
                    except (TypeError, ValueError):
                        pass
                    try:
                        stats["tool_calls"] = max(stats["tool_calls"], int(data.get("tool_calls") or 0))
                    except (TypeError, ValueError):
                        pass
            else:
                continue
            break
    except SkillAuditUnavailable:
        raise
    except Exception as e:
        raise SkillAuditUnavailable(str(e)) from e
    return approval_required


async def _run_skill_test_once(md: str, task: str, url, model, headers, owner,
                               workload: str = "foreground") -> tuple:
    """Run skill once in agent loop; (transcript, verdict)."""
    messages = _skill_test_messages(md, task)
    text, stats, approval_required = await _run_skill_audit_arm(
        messages, url, model, headers, owner, workload=workload,
        forced_tools=_skill_mcp_tools(md),
    )
    left = _run_cleanup.leftovers([stats.get("cleanup")])
    if approval_required is not None:
        try:
            from src.tools.approvals import tool_approval_store
            tool_approval_store.consume(
                approval_required.get("approval_id"),
                decision="deny",
                owner=owner,
                session_id=None,
                record_decision=False,
            )
        except Exception:
            logger.debug("Could not retire unattended skill approval", exc_info=True)
        return text, {
            "verdict": "inconclusive",
            "confidence": 1.0,
            "summary": (
                "This automated audit reached an exact action that requires "
                "a human approval; no action was executed."
            ),
            "issues": [
                "Run this skill's manual test and review the sealed action."
            ],
            "approval_required": True,
            **({"leftovers": left} if left else {}),
        }
    verdict = await _eval_skill_run(
        md,
        task,
        text,
        url,
        model,
        headers,
        skill_stats=stats,
        workload=workload,
    )
    if left and isinstance(verdict, dict):
        verdict["leftovers"] = left
    return text, verdict


async def _improve_skill_md(skill_md: str, verdict: dict, transcript: str, url, model, headers,
                            workload: str = "foreground"):
    """Model rewrites the skill page to fix reviewer issues; None if unusable."""
    import re as _re
    from src.models.llm_core import llm_call_async
    issues = "\n".join("- " + str(i) for i in (verdict.get("issues") or []))
    sys_prompt = (
        "You are improving a reusable AI SKILL written in Markdown (frontmatter + body). "
        "A QA reviewer found problems after a test run. Rewrite the skill page to fix them: "
        "make vague steps concrete, correct or remove references to tools that don't exist, "
        "ensure the procedure is reproducible. "
        "Keep the `name` field EXACTLY as-is (it is the skill's identity / filename). You MAY "
        "correct the OTHER frontmatter — tags, category, when_to_use, description — when the "
        "reviewer flagged them (issues prefixed 'metadata:') or they don't match the body; keep "
        "retrieval metadata narrow: remove broad tags that would over-select the skill, and make "
        "`when_to_use` say when NOT to use the skill if adjacent tasks are easy to confuse. Keep "
        "valid frontmatter structure. Do NOT invent capabilities the agent lacks. Reason in "
        "<think></think> first if needed, then output ONLY the full corrected skill page (no "
        "fences, no commentary)."
    )
    user_msg = (
        f"=== CURRENT SKILL PAGE ===\n{skill_md}\n\n"
        f"=== REVIEWER VERDICT ===\n{verdict.get('summary', '')}\nIssues:\n{issues}\n\n"
        f"=== TEST TRANSCRIPT ===\n{(transcript or '')[:6000]}"
    )
    try:
        raw = await llm_call_async(url, model,
                                   [{"role": "system", "content": sys_prompt},
                                    {"role": "user", "content": user_msg}],
                                   temperature=0.2, max_tokens=16384, headers=headers, timeout=180,
                                   workload=workload)
    except Exception as e:
        logger.warning(f"Audit: improve call failed: {e}")
        return None
    text = strip_think(raw or '', prompt_echo=False)
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    starts = list(_re.finditer(r'(?m)^---\s*\n(?=[\s\S]*?^name\s*:)', text))
    if starts:
        text = text[starts[-1].start():].strip()
    return text or None


class _AuditSuperseded(BaseException):
    """BaseException; only ``_audit_one_skill`` catches."""


class _AuditGuardedSkills:

    _WRITES = ("set_audit", "update_skill", "set_necessity", "archive_skill")

    def __init__(self, inner, name: str, owner):
        self._inner = inner
        self._name = name
        self._owner = owner
        self._fingerprint = getattr(inner, "content_fingerprint", None)
        self._expected = self._fingerprint(name, owner=owner) if self._fingerprint else None

    def _check(self, name):
        if name != self._name or not self._fingerprint:
            return
        if self._fingerprint(self._name, owner=self._owner) != self._expected:
            raise _AuditSuperseded(self._name)

    def __getattr__(self, attr):
        target = getattr(self._inner, attr)
        if attr not in self._WRITES:
            return target

        def guarded(name, *args, **kwargs):
            self._check(name)
            result = target(name, *args, **kwargs)
            if attr == "update_skill" and name == self._name and self._fingerprint:
                self._expected = self._fingerprint(self._name, owner=self._owner)
            return result
        return guarded


async def _audit_one_skill(skills_manager, skill, url, model, headers,
                           teacher, owner, log, workload: str = "foreground") -> dict:
    name = skill.get("name")
    guarded = _AuditGuardedSkills(skills_manager, name, owner)
    with _run_cleanup.collect() as cleanups:
        try:
            res = await _audit_one_skill_inner(guarded, skill, url, model, headers,
                                               teacher, owner, log, workload=workload)
        except _AuditSuperseded:
            log(f"{name}: edited during the audit — result discarded, it will be audited again")
            res = {"skill": name, "result": "superseded"}
    line = _run_cleanup.summary(cleanups)
    if line:
        left = _run_cleanup.leftovers(cleanups)
        res["cleanup"] = {"summary": line, "leftovers": left}
        log(f"{name}: {line}" + ("; check: " + "; ".join(e["label"] for e in left)[:300] if left else ""))
    return res


async def _try_pending_revision(skills_manager, skill, url, model, headers, owner, log,
                                workload: str = "foreground") -> Optional[dict]:
    """Test pending post-use revision first."""
    from src.skills import revisions as skill_revisions
    name = skill.get("name")
    row = skill_revisions.pending_for(owner, name)
    if row is None:
        return None
    if not skill_revisions.is_current(row):
        skill_revisions.expire(row)
        log(f"{name}: pending revision dropped (the skill changed since)")
        return None
    rev_md = skill_revisions.revision_text(row)
    if not rev_md:
        return None
    log(f"{name}: testing the pending revision from use…")
    _transcript, verdict = await _run_skill_test_once(
        rev_md, _skill_test_task(skill), url, model, headers, owner, workload=workload,
    )
    v = verdict.get("verdict")
    if v != "pass":
        skill_revisions.note_failed_test(row, verdict.get("summary") or v or "")
        log(f"{name}: pending revision = {v}; kept as a proposal")
        if skill.get("audit_verdict") == "pass":
            return {"skill": name, "result": "revision_kept", "verdict": verdict, "status": skill.get("status")}
        return None
    if not _apply_skill_md(skills_manager, name, rev_md, owner, by="audit", op="review"):
        return None
    from src.automations import review_updates
    skill_revisions.mark_promoted(row, review_updates._digest(skills_manager.read_skill_md(name, owner=owner) or ""))
    try:
        skills_manager.update_skill(name, {"confidence": 0.9}, owner=owner)
    except Exception:
        pass
    skills_manager.set_audit(name, "pass", by_teacher=False, worker_model=model, owner=owner,
                             **_verdict_efficiency(verdict))
    refreshed = next((s for s in skills_manager.load(owner=owner) if s.get("name") == name), None)
    status = _audit_finalize_status(skills_manager, name, owner, "pass", 0.9,
                                    (refreshed or {}).get("necessity"), verdict)
    log(f"{name}: pending revision passed and applied — {status}")
    return {"skill": name, "result": "revision_applied", "verdict": verdict, "confidence": 0.9, "status": status}


async def _audit_one_skill_inner(skills_manager, skill, url, model, headers,
                                 teacher, owner, log, workload: str = "foreground") -> dict:
    """Test -> judge -> self-edit -> teacher -> flag. Never deletes."""
    name = skill.get("name")

    def _set_conf(c):
        try:
            skills_manager.update_skill(name, {"confidence": c}, owner=owner)
        except Exception:
            pass

    md = skills_manager.read_skill_md(name, owner=owner)
    if not md:
        log(f"{name}: no source — skipped")
        return {"skill": name, "result": "skipped"}

    tried = await _try_pending_revision(skills_manager, skill, url, model, headers, owner, log, workload)
    if tried is not None:
        return tried

    duplicate_of = _skill_duplicate_blocker(skills_manager, name, owner)
    if duplicate_of:
        reason = f"Lower-priority duplicate of {duplicate_of}"
        try:
            if not _is_binned_now(skills_manager, name, owner):
                skills_manager.update_skill(name, {"status": "draft", "confidence": 0.35}, owner=owner)
            skills_manager.set_audit(name, "skipped", by_teacher=False, worker_model=model, owner=owner)
            skills_manager.set_necessity(name, False, [duplicate_of], reason, owner=owner)
        except Exception:
            pass
        log(f"{name}: draft — skipped audit ({reason[:100]})")
        return {"skill": name, "result": "skipped_duplicate", "reason": reason, "confidence": 0.35, "status": "draft"}

    others = []
    nec = None
    try:
        # same owner's skills only; never leak others'
        sk_owner = skill.get("owner")
        others = [
            {"name": s.get("name"), "description": s.get("description", "")}
            for s in skills_manager.load(owner=owner)
            if s.get("name") and s.get("name") != name
            and (not sk_owner or not s.get("owner") or s.get("owner") == sk_owner)
        ]
        nec = await _eval_skill_necessity(
            md, others, url, model, headers, workload=workload,
        )
        if nec is not None:
            skills_manager.set_necessity(name, nec.get("necessary", True),
                                         nec.get("redundant_with"), nec.get("reason"),
                                         owner=owner, kind=nec.get("kind"))
            if not nec.get("necessary", True):
                log(f"{name}: possibly unnecessary — {nec.get('reason', '')[:80]}")
            import asyncio
            from src.skills import quick_check
            if nec.get("verdict") and quick_check.is_agent_made(skill):
                routed = await asyncio.to_thread(quick_check.apply, skills_manager, name, owner, nec["verdict"])
                if routed:
                    log(f"{name}: binned — {routed['label'][:100]}")
                    return {"skill": name, "result": "routed", "reason": routed["label"], "status": "binned"}
    except Exception as e:
        log(f"{name}: necessity check skipped — {e}")

    try:
        if _should_check_retrieval_precision(skill):
            rp = await _eval_skill_retrieval_precision(
                md, others, url, model, headers, workload=workload,
            )
            if rp and not rp.get("ok"):
                issues = rp.get("issues") or ["metadata: retrieval: narrow tags and when_to_use to the intended trigger"]
                log(f"{name}: narrowing retrieval metadata — {(rp.get('summary') or issues[0])[:80]}")
                fixed = await _improve_skill_md(md, {
                    "verdict": "pass",
                    "confidence": 1.0,
                    "summary": rp.get("summary") or "Retrieval metadata is too broad.",
                    "issues": issues,
                }, "Retrieval audit only: the procedure may work, but matching metadata is too broad.",
                    url, model, headers, workload=workload)
                if fixed and fixed.strip() != md.strip() and _apply_skill_md(
                        skills_manager, name, fixed, owner, metadata_only=True):
                    md = skills_manager.read_skill_md(name, owner=owner) or md
                    refreshed = next((s for s in skills_manager.load(owner=owner) if s.get("name") == name), None)
                    if refreshed:
                        skill = refreshed
    except Exception as e:
        log(f"{name}: retrieval precision check skipped — {e}")

    task = _skill_test_task(skill)
    log(f"{name}: testing…")
    skill_messages = _skill_test_messages(md, task)
    transcript, skill_stats, approval_required = await _run_skill_audit_arm(
        skill_messages,
        url,
        model,
        headers,
        owner,
        workload=workload,
        forced_tools=_skill_mcp_tools(md),
    )
    if approval_required is not None:
        try:
            from src.tools.approvals import tool_approval_store
            tool_approval_store.consume(
                approval_required.get("approval_id"),
                decision="deny",
                owner=owner,
                session_id=None,
                record_decision=False,
            )
        except Exception:
            logger.debug("Could not retire unattended skill approval", exc_info=True)
        verdict = {
            "verdict": "inconclusive",
            "confidence": 1.0,
            "summary": (
                "This automated audit reached an exact action that requires "
                "a human approval; no action was executed."
            ),
            "issues": [
                "Run this skill's manual test and review the sealed action."
            ],
            "approval_required": True,
        }
    else:
        baseline_task = task
        log(f"{name}: running no-skill baseline…")
        baseline_transcript, baseline_stats, baseline_approval = await _run_skill_audit_arm(
            _skill_baseline_messages(baseline_task),
            url,
            model,
            headers,
            owner,
            workload=workload,
            forced_tools=_skill_mcp_tools(md),
        )
        if baseline_approval is not None:
            try:
                from src.tools.approvals import tool_approval_store
                tool_approval_store.consume(
                    baseline_approval.get("approval_id"),
                    decision="deny",
                    owner=owner,
                    session_id=None,
                    record_decision=False,
                )
            except Exception:
                logger.debug("Could not retire unattended baseline approval", exc_info=True)
        verdict = await _eval_skill_run(
            md,
            task,
            transcript,
            url,
            model,
            headers,
            baseline_transcript=baseline_transcript,
            skill_stats=skill_stats,
            baseline_stats=baseline_stats,
            workload=workload,
        )
    v = verdict.get("verdict")
    log(f"{name}: verdict = {v} ({verdict.get('summary', '')[:80]})")
    if verdict.get("approval_required"):
        skills_manager.set_audit(
            name,
            "inconclusive",
            by_teacher=False,
            worker_model=model,
            owner=owner,
            audit_summary=verdict.get("summary") or "The test requires approval for an external action.",
        )
        status = skill.get("status") or "draft"
        log(f"{name}: {status} unchanged — exact action needs manual approval")
        return {
            "skill": name,
            "result": "approval_required",
            "verdict": verdict,
            "status": status,
        }
    if v == "pass":
        meta_issues = [i for i in (verdict.get("issues") or []) if str(i).lower().lstrip().startswith("metadata:")]
        if meta_issues:
            log(f"{name}: pass, but fixing {len(meta_issues)} metadata issue(s)…")
            fixed = await _improve_skill_md(
                md, verdict, transcript, url, model, headers, workload=workload,
            )
            if fixed and fixed.strip() != md.strip():
                _apply_skill_md(skills_manager, name, fixed, owner, metadata_only=True)
        _set_conf(0.95)
        skills_manager.set_audit(
            name,
            "pass",
            by_teacher=False,
            worker_model=model,
            owner=owner,
            **_verdict_efficiency(verdict),
        )
        refreshed = next((s for s in skills_manager.load(owner=owner) if s.get("name") == name), None)
        status = _audit_finalize_status(skills_manager, name, owner, "pass", 0.95, (refreshed or {}).get("necessity"), verdict)
        log(f"{name}: {status} — confidence 95%")
        return {"skill": name, "result": "pass", "verdict": verdict, "confidence": 0.95, "status": status}
    if v in ("unknown", "inconclusive"):
        skills_manager.set_audit(
            name,
            "inconclusive",
            by_teacher=False,
            worker_model=model,
            owner=owner,
            **_verdict_efficiency(verdict),
        )
        status = _audit_finalize_status(skills_manager, name, owner, "inconclusive", skill.get("confidence") or 0.0, skill.get("necessity"))
        log(f"{name}: {status} — inconclusive")
        return {"skill": name, "result": "inconclusive", "verdict": verdict, "status": status}

    log(f"{name}: self-editing to fix issues…")
    new_md = await _improve_skill_md(
        md, verdict, transcript, url, model, headers, workload=workload,
    )
    if new_md and new_md.strip() != md.strip() and _apply_skill_md(skills_manager, name, new_md, owner):
        md = new_md
        transcript, verdict = await _run_skill_test_once(
            md, task, url, model, headers, owner, workload=workload,
        )
        v = verdict.get("verdict")
        log(f"{name}: retry (self) = {v}")
        if v == "pass":
            _set_conf(0.85)
            skills_manager.set_audit(
                name,
                "pass",
                by_teacher=False,
                worker_model=model,
                owner=owner,
                **_verdict_efficiency(verdict),
            )
            refreshed = next((s for s in skills_manager.load(owner=owner) if s.get("name") == name), None)
            status = _audit_finalize_status(skills_manager, name, owner, "pass", 0.85, (refreshed or {}).get("necessity"), verdict)
            log(f"{name}: {status} — confidence 85% after self-edit")
            return {"skill": name, "result": "pass_after_self_edit", "verdict": verdict, "confidence": 0.85, "status": status}

    teacher_ran = False
    if teacher and teacher[0] and teacher[1] and (teacher[1] != model or teacher[0] != url):
        teacher_ran = True
        t_url, t_model, t_headers = teacher
        log(f"{name}: teacher {t_model} rewriting the skill…")
        t_md = await _improve_skill_md(
            md, verdict, transcript, t_url, t_model, t_headers, workload=workload,
        )
        if t_md and t_md.strip() != md.strip() and _apply_skill_md(skills_manager, name, t_md, owner,
                                                                    by="teacher", op="rewrite"):
            md = t_md
            transcript, verdict = await _run_skill_test_once(
                md, task, url, model, headers, owner, workload=workload,
            )
        v = verdict.get("verdict")
        log(f"{name}: retry on student after teacher rewrite = {v}")
        if v == "pass":
            _set_conf(0.8)
            skills_manager.set_audit(
                name,
                "pass",
                by_teacher=True,
                worker_model=model,
                teacher_model=t_model,
                owner=owner,
                **_verdict_efficiency(verdict),
            )
            refreshed = next((s for s in skills_manager.load(owner=owner) if s.get("name") == name), None)
            status = _audit_finalize_status(skills_manager, name, owner, "pass", 0.8, (refreshed or {}).get("necessity"), verdict)
            log(f"{name}: {status} — confidence 80% after teacher rewrite")
            return {"skill": name, "result": "pass_after_teacher", "verdict": verdict, "confidence": 0.8, "status": status}

    # still failing → draft + low confidence + flag; never delete
    try:
        updates = {"confidence": 0.35}
        if not _is_binned_now(skills_manager, name, owner):
            updates["status"] = "draft"
        skills_manager.update_skill(name, updates, owner=owner)
    except Exception:
        pass
    skills_manager.set_audit(
        name, v or "fail", by_teacher=teacher_ran,
        worker_model=model,
        teacher_model=(teacher[1] if teacher_ran and teacher else ""),
        owner=owner,
        **_verdict_efficiency(verdict),
    )
    log(f"{name}: flagged — confidence lowered, kept as draft for manual review")
    return {"skill": name, "result": "flagged", "verdict": verdict, "confidence": 0.35}


def audit_job_id(run_id) -> str:
    return f"audit:{run_id}"


async def _run_audit_all_job(key, skills_manager, names, url, model, headers, teacher, owner,
                             workload: str = "foreground", progress_cb=None):
    import asyncio as _asyncio
    import time as _time

    job = _skill_audit_jobs.get(key)
    if job is None:
        return

    def log(msg):
        job["log"].append(msg)
        if len(job["log"]) > 1000:
            del job["log"][0:len(job["log"]) - 1000]

    cancelled = False
    from src.skills import history as skill_history
    _job_scope = skill_history.job_scope(audit_job_id(job.get("run_id") or f"t{int(job.get('started') or 0)}"))
    _job_scope.__enter__()
    try:
        for nm in names:
            if job.get("cancel"):
                cancelled = True
                log("(cancelled)")
                break
            job["current"] = nm
            if progress_cb:
                try:
                    progress_cb(f"Auditing {len(job['results']) + 1}/{len(names)}: {nm}")
                except Exception:
                    logger.debug("audit progress update failed", exc_info=True)
            skills = skills_manager.load(owner=owner)
            sk = next((s for s in skills if s.get("name") == nm), None)
            if not sk:
                continue
            if sk.get("status") == "binned":
                log(f"{nm}: archived — skipped")
                continue
            try:
                res = await _audit_one_skill(
                    skills_manager, sk, url, model, headers, teacher, owner, log,
                    workload=workload,
                )
            except _asyncio.CancelledError:
                cancelled = True
                job["cancel"] = True
                log("(cancelled)")
                raise
            except SkillAuditUnavailable as e:
                job["unavailable"] = str(e)
                log(f"Audit paused: {e}. Skill verdicts unchanged; retry when the model is available.")
                break
            except Exception as e:
                log(f"{nm}: error — {e}")
                res = {"skill": nm, "result": "error"}
                skills_manager.set_audit(nm, "inconclusive", worker_model=model, owner=owner)
            try:
                refreshed = next((s for s in skills_manager.load(owner=owner) if s.get("name") == nm), None)
                if refreshed:
                    res["skill_state"] = {
                        "name": refreshed.get("name"),
                        "status": refreshed.get("status"),
                        "confidence": refreshed.get("confidence"),
                        "audit_verdict": refreshed.get("audit_verdict"),
                        "audit_by_teacher": refreshed.get("audit_by_teacher"),
                        "audit_worker_model": refreshed.get("audit_worker_model"),
                        "audit_teacher_model": refreshed.get("audit_teacher_model"),
                        "audited_at": refreshed.get("audited_at"),
                        "saved_turns": refreshed.get("saved_turns"),
                        "saved_tool_calls": refreshed.get("saved_tool_calls"),
                        "baseline_verdict": refreshed.get("baseline_verdict"),
                        "usefulness": refreshed.get("usefulness"),
                        "necessity": refreshed.get("necessity"),
                    }
            except Exception:
                pass
            job["results"].append(res)
            job["done"] = len(job["results"])
    except _asyncio.CancelledError:
        cancelled = True
    finally:
        _job_scope.__exit__(None, None, None)
        if not cancelled and not job.get("cancel") and not job.get("unavailable"):
            try:
                _finalize_audit_batch(skills_manager, job.get("results") or [], owner, log)
            except Exception:
                logger.warning("Could not finalize skills audit batch", exc_info=True)
        job["current"] = None
        job["status"] = "cancelled" if cancelled or job.get("cancel") else "error" if job.get("unavailable") else "done"
        job["finished"] = _time.time()
        job.pop("task", None)
        if any((r or {}).get("result") == "superseded" for r in job.get("results") or []):
            try:
                from src.automations.event_bus import fire_event
                fire_event("skill_added", owner)
            except Exception:
                logger.debug("re-audit dispatch failed", exc_info=True)


def _resolve_audit_models(owner=None, model_spec=None, endpoint_url=None):
    """ValueError if no worker model."""
    from src.models.endpoints import resolve_endpoint, resolve_utility_fallback_candidates
    if model_spec and endpoint_url:
        # explicit task endpoint/model wins over global Utility
        from src.models.endpoints import build_headers, resolve_endpoint_runtime
        from core.database import ModelEndpoint, SessionLocal
        from src.models.endpoints import normalize_base, same_endpoint_base
        from core.deps import owner_filter
        url = endpoint_url
        model = model_spec
        headers = {}
        with SessionLocal() as db:
            query = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            for ep in owner_filter(query, ModelEndpoint, owner).all():
                base = normalize_base(getattr(ep, "base_url", "") or "")
                if same_endpoint_base(url, base):
                    runtime_base, api_key = resolve_endpoint_runtime(ep, owner=owner)
                    headers = build_headers(api_key, runtime_base or base)
                    break
    elif model_spec:
        from src.models.resolve import resolve_model
        url, model, headers = resolve_model(str(model_spec), owner=owner)
    else:
        url, model, headers = resolve_endpoint("utility", owner=owner)
    if not url or not model:
        for fallback_url, fallback_model, fallback_headers in resolve_utility_fallback_candidates(owner=owner):
            url, model, headers = fallback_url, fallback_model, fallback_headers
            break
    if not url or not model:
        raise ValueError("No model configured — set a Default or Utility model in Settings.")
    try:
        from src.models.llm_core import list_model_ids
        import os as _os
        _avail = list_model_ids(url, headers=headers)
        if _avail and model not in _avail:
            _base = _os.path.basename((model or "").rstrip("/"))
            model = next((a for a in _avail if _os.path.basename(a.rstrip("/")) == _base), None) or _avail[0]
    except Exception:
        pass

    teacher = None
    try:
        if setting("teacher_enabled"):
            spec = (setting("teacher_model") or "").strip()
            if spec:
                from src.models.resolve import resolve_role_model
                t_url, t_model, t_headers = resolve_role_model("teacher", spec, owner)
                if t_url and t_model:
                    teacher = (t_url, t_model, t_headers)
    except Exception as e:
        logger.warning(f"Audit teacher resolve failed: {e}")
    return url, model, headers, teacher


async def run_scheduled_skill_audit(skills_manager: SkillsManager,
                                    owner: Optional[str] = None,
                                    max_skills: int = 8) -> dict:
    import time as _time

    key = (owner or "",)
    existing = _skill_audit_jobs.get(key)
    if existing and existing.get("status") == "running":
        logger.info("Scheduled skill audit skipped — a run is already active.")
        return {"status": "running", "skipped": True}

    try:
        url, model, headers, teacher = _resolve_audit_models(owner=owner)
    except ValueError as e:
        logger.info(f"Scheduled skill audit skipped — {e}")
        return {"status": "skipped", "reason": str(e)}

    from src.skills.lifecycle import automatic_audit_candidates
    from src.skills.revisions import pending_names
    skills = automatic_audit_candidates(skills_manager.load(owner=owner), limit=max_skills,
                                        priority=pending_names(owner))
    names = [s["name"] for s in skills]
    if not names:
        return {"status": "done", "total": 0}

    _skill_audit_jobs[key] = {
        "status": "running", "scope": "scheduled", "model": model,
        "teacher": teacher[1] if teacher else None,
        "total": len(names), "done": 0, "current": None,
        "results": [], "log": [f"Nightly audit of {len(names)} least-recently-checked skill(s) with {model}"
                               + (f"; teacher {teacher[1]}" if teacher else "")],
        "started": _time.time(), "cancel": False,
    }
    logger.info(f"Scheduled skill audit starting: {len(names)} skill(s) (owner={owner or 'all'})")
    await _run_audit_all_job(
        key, skills_manager, names, url, model, headers, teacher, owner,
        workload="background",
    )
    job = _skill_audit_jobs.get(key, {})
    return {"status": "done", "total": len(names), "results": job.get("results", [])}


def setup_skills_routes(skills_manager: SkillsManager) -> APIRouter:
    from src.skills import seen_list as _skills_seen  # noqa: F401
    from src.skills import history as skill_history
    router = APIRouter(prefix="/api/skills", tags=["skills"], dependencies=[Depends(skill_history.as_user)])
    from src.skills import trash as skill_trash
    skill_trash.configure(skills_manager)

    def _verify_owner(skill: dict, user: Optional[str]):
        if user is None:
            return
        # SECURITY: strict owner check; missing owner = not owned
        if skill.get("owner") != user and not (
            skill.get("source") == "builtin" and not skill.get("owner")
        ):
            raise HTTPException(404, "Skill not found")

    def _fire_skill_added(user: Optional[str]):
        try:
            from src.automations.event_bus import fire_event
            fire_event("skill_added", user)
        except Exception:
            logger.debug("skill_added event dispatch failed", exc_info=True)

    @router.get("")
    async def list_skills(request: Request):
        user = owner_of(request)
        skills = skills_manager.load(owner=user)
        from src.skills.quick_check import ready as _ready_before_audit
        for sk in skills:
            if (sk.get("from_outside") or sk.get("user_trusted")) and sk.get("path"):
                sk["trust_key"] = skills_manager.trust_key(sk)
            sk["in_use_before_audit"] = _ready_before_audit(sk)
        return {"skills": skills, "count": len(skills)}

    @router.get("/index")
    async def get_index(request: Request):
        """`[{name, description, category}]` index agent prompt sees."""
        user = owner_of(request)
        idx = skills_manager.index_for(owner=user)
        return {"index": idx, "count": len(idx)}

    @router.get("/slash-catalog")
    async def get_slash_catalog(request: Request):
        """Skills offered as slash commands; mirrors agent prompt's published index."""
        user = owner_of(request)
        all_skills = {s.get("name"): s for s in skills_manager.load(owner=user)}
        entries = []
        for s in skills_manager.index_for(owner=user):
            name = (s.get("name") or "").strip()
            if not name:
                continue
            full = all_skills.get(name) or {}
            category = (s.get("category") or full.get("category") or "general").strip() or "general"
            entries.append({
                "type": "skill",
                "token": f"/{name}",
                "name": name,
                "category": f"Skills / {category}",
                "help": s.get("description") or full.get("description") or "",
                "usage": f"/{name} <request>",
                "uses": int(full.get("uses") or 0),
                "last_used": full.get("last_used"),
            })
        entries.sort(key=lambda row: row["name"])
        return {"skills": entries, "count": len(entries)}

    @router.post("/import-from-url")
    async def import_skill_from_url(request: Request, body: SkillImportUrlRequest):
        """Install SKILL.md bundle from public GitHub URL (skills.sh too)."""
        require_admin(request)
        user = owner_of(request)
        from src.skills.importer import SkillImportError, fetch_skill_bundle

        try:
            files, _src = fetch_skill_bundle(body.url.strip())
            entry = skills_manager.import_bundle_from_files(
                files,
                owner=user,
                source_url=body.url.strip(),
            )
        except SkillImportError as e:
            raise HTTPException(400, str(e)) from e
        except httpx.HTTPError as e:
            logger.warning("skill import fetch failed: %s", e)
            detail = str(e).strip() or "Could not download skill from URL"
            raise HTTPException(502, detail) from e
        except Exception as e:
            logger.error("skill import failed: %s", e)
            raise HTTPException(500, "Skill import failed") from e

        _fire_skill_added(user)
        return {"ok": True, "skill": entry, "files": len(files)}

    @router.post("/add")
    async def add_skill(request: Request, body: SkillAddRequest):
        user = owner_of(request)
        # API can't mint privileged skills; source always "user"
        if body.status not in ("draft", "published"):
            raise HTTPException(400, "status must be draft or published")
        body.source = "user"
        body.confidence = 0.8
        body.teacher_model = None
        if body.strict:
            from src.skills import editor as skill_editor
            from src.skills.lint import has_errors
            fields = body.dict()
            sk, info = skill_editor.build_draft(skill=fields)
            bundle = skill_editor.lint_bundle(sk, info, markdown=None, others=skills_manager.load(owner=user))
            if has_errors(bundle["findings"]):
                raise HTTPException(422, {"message": "Fix the errors in Checks before saving.",
                                          "findings": bundle["findings"]})
        entry = skills_manager.add_skill(
            name=body.name,
            description=body.description,
            category=body.category,
            tags=body.tags,
            platforms=body.platforms,
            requires_toolsets=body.requires_toolsets,
            fallback_for_toolsets=body.fallback_for_toolsets,
            requires_any_toolsets=body.requires_any_toolsets,
            when_to_use=body.when_to_use,
            procedure=body.procedure,
            pitfalls=body.pitfalls,
            verification=body.verification,
            status=body.status,
            version=body.version,
            confidence=body.confidence,
            source=body.source,
            teacher_model=body.teacher_model,
            session_id=body.session_id,
            owner=user,
            title=body.title or "",
            problem=body.problem or "",
            solution=body.solution or "",
            steps=body.steps,
        )
        if body.body_extra and not entry.get("_deduped"):
            skills_manager.update_skill(entry["name"], {"body_extra": body.body_extra}, owner=user)
            entry["body_extra"] = body.body_extra
        if not entry.get("_deduped"):
            _fire_skill_added(user)
        return {"ok": True, "deduped": bool(entry.get("_deduped")), "skill": entry}

    # ── skills editor ─────────────────────────────────────────────────────────

    def _verdict_after(user, name):
        row = next((s for s in skills_manager.load(owner=user) if s.get("name") == name), None)
        return (row or {}).get("audit_verdict")

    def _owned_match(user, skill_id: str) -> dict:
        skills = skills_manager.load(owner=user)
        match = next((s for s in skills if s.get("name") == skill_id or s.get("id") == skill_id), None)
        if not match:
            raise HTTPException(404, "Skill not found")
        _verify_owner(match, user)
        if match.get("source") == "builtin" and not match.get("owner"):
            raise HTTPException(400, "Built-in skills are edited from the built-in list")
        return match

    def _user_prefs(user) -> dict:
        try:
            from src.settings.routes.prefs import _load_for_user
            return _load_for_user(user) or {}
        except Exception:
            return {}

    def _editor_draft(user, body: dict):
        from src.skills import editor as skill_editor
        stored = None
        if body.get("name"):
            stored = _owned_match(user, str(body["name"]))
        markdown = body.get("markdown")
        if markdown is not None and not isinstance(markdown, str):
            raise HTTPException(400, "markdown must be a string")
        fields = body.get("skill")
        if markdown is None and not isinstance(fields, dict):
            raise HTTPException(400, "markdown or skill is required")
        try:
            sk, info = skill_editor.build_draft(markdown=markdown, skill=fields, stored=stored)
        except Exception as e:
            raise HTTPException(400, f"Could not read the skill: {e}")
        return sk, info, stored, markdown

    @router.get("/templates")
    async def skill_templates(request: Request):
        from src.skills.editor import TEMPLATES
        owner_of(request)
        return {"templates": [{"id": k, "label": v["label"], "skill": v["skill"]} for k, v in TEMPLATES.items()]}

    @router.post("/lint")
    async def lint_skill_draft(request: Request):
        """Parse draft: canonical form, markdown, lint, index line, injected text."""
        from src.skills import editor as skill_editor
        user = owner_of(request)
        body = await json_object(request)
        sk, info, stored, markdown = _editor_draft(user, body if isinstance(body, dict) else {})
        others = [s for s in skills_manager.load(owner=user) if not is_trusted_builtin(s)]
        return skill_editor.lint_bundle(sk, info, markdown=markdown, others=others)

    @router.post("/try")
    async def try_skill_query(request: Request):
        """Which skills inject for sample message; does draft/saved match."""
        from src.skills import editor as skill_editor
        user = owner_of(request)
        body = await json_object(request)
        query = str(body.get("query") or "").strip()[:4000]
        if not query:
            raise HTTPException(400, "query is required")
        target = None
        if body.get("markdown") is not None or isinstance(body.get("skill"), dict):
            sk, _info, stored, _md = _editor_draft(user, body)
            target = dict(stored or {}, **sk.to_dict())
            for key in ("audit_verdict", "uses", "pinned"):
                if stored and key in stored:
                    target[key] = stored[key]
            if not stored:
                target["name"] = target.get("name") or "new-skill"
        elif body.get("name"):
            target = _owned_match(user, str(body["name"]))
        pool = skills_manager.load(owner=user)
        return skill_editor.try_query(skills_manager, query, pool, _user_prefs(user), target=target)

    @router.post("/from-chat")
    async def skill_draft_from_chat(request: Request):
        from src.skills.extractor import draft_from_chat
        user = owner_of(request)
        body = await json_object(request)
        session_id = str((body or {}).get("session_id") or "").strip()
        if not session_id:
            raise HTTPException(400, "session_id is required")
        from src.chat.routes.sessions import verify_session_owner
        verify_session_owner(request, session_id)
        from core.models import get_session_manager_instance
        sm = get_session_manager_instance()
        try:
            sess = sm.get_session(session_id) if sm is not None else None
        except Exception:
            sess = None
        if sess is None:
            raise HTTPException(404, "Chat not found")
        try:
            messages = await asyncio.to_thread(sess.get_context_messages)
        except Exception:
            messages = []
        from src.constants import UI_HELPER_TIMEOUT_SECONDS
        from src.models.task_endpoint import task_llm_call_async

        async def _call(msgs):
            return await task_llm_call_async(
                msgs, fallback_url=getattr(sess, "endpoint_url", None),
                fallback_model=getattr(sess, "model", None),
                fallback_headers=getattr(sess, "headers", None),
                owner=user, timeout=UI_HELPER_TIMEOUT_SECONDS, foreground=True,
                reasoning_fallback=False,
            )

        try:
            from src.skills.store import known_names
            fields = await draft_from_chat(messages, _call, known=known_names(skills_manager, user))
        except Exception as e:
            logger.warning("skill draft from chat failed: %s", e)
            raise HTTPException(502, "The model could not draft a skill from this chat")
        if not fields:
            raise HTTPException(422, "This chat has nothing to turn into a skill yet")
        return {"skill": fields}

    def _action_point(body: dict) -> Optional[dict]:
        point = {k: body[k] for k in ("message_id", "anchor", "users_after") if body.get(k) not in (None, "")}
        if "users_after" in point:
            try:
                point["users_after"] = int(point["users_after"])
            except (TypeError, ValueError):
                raise HTTPException(400, "users_after must be a number")
        return point or None

    def _action_chat(request: Request, body: dict) -> str:
        session_id = str(body.get("session_id") or "").strip()
        if not session_id:
            raise HTTPException(400, "session_id is required")
        from src.chat.routes.sessions import verify_session_owner
        verify_session_owner(request, session_id)
        return session_id

    def _session_manager():
        from core.models import get_session_manager_instance
        return get_session_manager_instance()

    @router.post("/actions/learn")
    async def skill_action_learn(request: Request):
        from src.skills import actions as skill_actions
        body = await json_object(request, required=False)
        sid = _action_chat(request, body)
        try:
            draft = await skill_actions.learn(owner_of(request), _session_manager(), sid, _action_point(body),
                                              focus=str(body.get("focus") or ""))
        except skill_actions.ActionError as e:
            raise HTTPException(e.status, str(e))
        return {"draft": draft}

    @router.post("/actions/skills")
    async def skill_action_picker(request: Request):
        from src.skills import actions as skill_actions
        body = await json_object(request, required=False)
        sid = _action_chat(request, body)
        return skill_actions.picker(owner_of(request), _session_manager(), sid, _action_point(body))

    @router.post("/actions/refine")
    async def skill_action_refine(request: Request):
        from src.skills import actions as skill_actions
        body = await json_object(request, required=False)
        sid = _action_chat(request, body)
        try:
            return await skill_actions.refine(owner_of(request), _session_manager(), sid, str(body.get("name") or ""),
                                              _action_point(body), focus=str(body.get("focus") or ""))
        except skill_actions.ActionError as e:
            raise HTTPException(e.status, str(e))

    @router.post("/from-page")
    async def skill_from_page(request: Request):
        from src.skills import actions as skill_actions
        body = await json_object(request, required=False)
        path = str(body.get("path") or "").strip()
        if not path:
            raise HTTPException(400, "path is required")
        try:
            return {"draft": await skill_actions.page_card(owner_of(request), path)}
        except skill_actions.ActionError as e:
            raise HTTPException(e.status, str(e))

    @router.get("/merge-suggestions")
    async def skill_merge_suggestions(request: Request):
        from src.skills import actions as skill_actions
        found, note = await skill_actions.judged_suggestions(owner_of(request), skills_manager)
        return {"suggestions": found, "note": note}

    @router.post("/merge-suggestions/{action}")
    async def skill_merge_suggestion_action(request: Request, action: str):
        from src.skills import actions as skill_actions
        if action not in ("apply", "skip", "undo"):
            raise HTTPException(404, "Unknown action")
        _history_write_guard(request)
        user = owner_of(request)
        body = await json_object(request, required=False)
        try:
            if action == "apply":
                out = skill_actions.merge(user, str(body.get("key") or ""))
            elif action == "skip":
                out = skill_actions.skip(user, str(body.get("key") or ""))
            else:
                out = skill_actions.undo_merge(user, str(body.get("job") or ""))
        except skill_actions.ActionError as e:
            raise HTTPException(e.status, str(e))
        if action != "skip" and not _verdict_after(user, out["keeper"]):
            _fire_skill_added(user)
        return out

    @router.post("/similar")
    async def similar_skills_for_draft(request: Request):
        from src.skills import editor as skill_editor
        user = owner_of(request)
        body = await json_object(request)
        draft = body.get("skill") if isinstance(body.get("skill"), dict) else {}
        exclude = str(body.get("name") or "").strip() or None
        pool = [s for s in skills_manager.load(owner=user) if not is_trusted_builtin(s)]
        return {"similar": skill_editor.similar_skills(draft, pool, exclude=exclude)}

    @router.get("/assist/references")
    async def skill_assist_references(request: Request):
        from src.skills.assist import tool_names
        user = owner_of(request)
        skills = sorted({s.get("name") for s in skills_manager.load(owner=user)
                         if s.get("name") and s.get("status") != "binned"})
        return {"skills": skills, "tools": tool_names()}

    @router.post("/assist")
    async def skill_assist(request: Request):
        from src.skills import assist as skill_assist
        from src.constants import SKILL_ASSIST_REPLY_TOKENS, SKILL_ASSIST_TIMEOUT_SECONDS
        user = owner_of(request)
        body = await json_object(request)
        markdown = body.get("markdown")
        if not isinstance(markdown, str):
            raise HTTPException(400, "markdown is required")
        if body.get("name"):
            _owned_match(user, str(body["name"]))
        refs = []
        for ref in (body.get("references") or [])[:5]:
            if not isinstance(ref, dict):
                continue
            kind, name = str(ref.get("kind") or ""), str(ref.get("name") or "").strip()
            text = None
            if kind == "skill" and name:
                text = skills_manager.read_skill_md(name, owner=user)
            elif kind == "tool" and name:
                text = skill_assist.tool_reference(name)
            if text is None:
                raise HTTPException(400, f"Unknown reference: {kind} {name}")
            refs.append({"label": f"{kind} {name}", "text": text})
        turns = body.get("turns") if isinstance(body.get("turns"), list) else []
        fallback = {}
        session_id = str(body.get("session_id") or "").strip()
        if session_id:
            try:
                from src.chat.routes.sessions import verify_session_owner
                from core.models import get_session_manager_instance
                verify_session_owner(request, session_id)
                sm = get_session_manager_instance()
                sess = sm.get_session(session_id) if sm is not None else None
            except Exception:
                sess = None
            if sess is not None:
                fallback = {"fallback_url": getattr(sess, "endpoint_url", None),
                            "fallback_model": getattr(sess, "model", None),
                            "fallback_headers": getattr(sess, "headers", None)}
        from src.models.task_endpoint import task_llm_call_async

        async def _call(msgs):
            from src.models.llm_core import helper_call_kwargs
            return await task_llm_call_async(msgs, owner=user, timeout=SKILL_ASSIST_TIMEOUT_SECONDS,
                                             foreground=True, **helper_call_kwargs(SKILL_ASSIST_REPLY_TOKENS),
                                             **fallback)

        try:
            result = await skill_assist.propose(markdown, str(body.get("instruction") or ""), _call,
                                                references=refs, turns=turns)
        except skill_assist.AssistError as e:
            raise HTTPException(422, str(e))
        except HTTPException:
            raise
        except Exception as e:
            logger.warning("skill assist failed: %s", type(e).__name__)
            raise HTTPException(502, "The model could not edit the skill")
        return result

    @router.post("/{skill_id}/merge")
    async def merge_skill(request: Request, skill_id: str):
        from src.skills import editor as skill_editor
        user = owner_of(request)
        body = await json_object(request)
        other_name = str(body.get("from") or "").strip()
        draft = body.get("skill") if isinstance(body.get("skill"), dict) else None
        if other_name == skill_id or (not other_name and draft is None):
            raise HTTPException(400, "Pick another skill to merge in")
        target = _owned_match(user, skill_id)
        if target.get("status") == "binned":
            raise HTTPException(400, "Restore archived skills before merging")
        other = None
        if other_name:
            other = _owned_match(user, other_name)
            if (target.get("owner") or "") != (other.get("owner") or ""):
                raise HTTPException(400, "Both skills must belong to you")
            if other.get("status") == "binned":
                raise HTTPException(400, "Restore archived skills before merging")
            source = other
        else:
            source = skill_editor._clean_fields(draft)
        picks = body.get("picks") if isinstance(body.get("picks"), dict) else {}
        updates = skill_editor.merged_fields(target, source, picks)
        took_outside = bool(other is not None and other.get("from_outside")
                            and any(str(v) != "target" for v in picks.values()))
        with skill_history.actor("user", op="merge", outside=took_outside,
                                 reason=f"merged {other['name']}" if other else "merged a draft"):
            if not skills_manager.update_skill(target["name"], updates, owner=target.get("owner")):
                raise HTTPException(500, "Could not save the merged skill")
        if took_outside:
            skills_manager.mark_outside_content(target["name"], owner=target.get("owner"))
        if other is not None and not skills_manager.archive_skill(other["name"], owner=other.get("owner")):
            raise HTTPException(500, "Merged, but could not archive the duplicate")
        if not _verdict_after(user, target["name"]):
            _fire_skill_added(user)
        return {"ok": True, "name": target["name"], "archived": other["name"] if other else None}

    @router.post("/{skill_id}/pin")
    async def pin_skill(request: Request, skill_id: str):
        user = owner_of(request)
        body = await json_object(request)
        match = _owned_match(user, skill_id)
        pinned = bool((body or {}).get("pinned", True))
        if pinned and match.get("status") == "binned":
            raise HTTPException(400, "Restore the skill before pinning it")
        if not skills_manager.set_pinned(match["name"], pinned, owner=match.get("owner")):
            raise HTTPException(404, "Skill not found")
        return {"ok": True, "pinned": pinned}

    @router.post("/{skill_id}/trust")
    async def trust_skill(request: Request, skill_id: str):
        """Owner marks outside text trusted; signed-in user only, not loopback."""
        from src.tools.runtime.authority import require_user_approval_request
        from core.deps import require_user
        require_user(request)
        require_user_approval_request(request)
        user = owner_of(request)
        body = await json_object(request, required=False)
        trusted = bool(body.get("trusted", True))
        match = _owned_match(user, skill_id)
        if trusted and not match.get("from_outside") and not match.get("user_trusted"):
            raise HTTPException(400, "This skill is not from outside; it is already trusted")
        changed = "The skill changed since you looked at it. Look at it again first."
        expect = None
        if trusted and match.get("from_outside"):
            if str(body.get("trust_key") or "") != skills_manager.trust_key(match):
                raise HTTPException(409, changed)
            from src.skills.store import skill_trust_fingerprint
            expect = (skill_trust_fingerprint(match), skills_manager._refs_digest(match.get("path")))
        row = skills_manager.set_user_trusted(match["name"], trusted, owner=match.get("owner"), expect=expect)
        if row is None:
            raise HTTPException(409 if expect else 404, changed if expect else "Skill not found")
        return {"ok": True, "trusted": bool(row.get("user_trusted")),
                "from_outside": bool(row.get("from_outside")),
                "user_trusted_at": row.get("user_trusted_at")}

    def _history_skill(user, skill_id: str) -> dict:
        match = _owned_match(user, skill_id)
        if is_trusted_builtin(match) or not match.get("owner"):
            raise HTTPException(400, "Built-in skills have no history")
        return match

    @router.get("/{skill_id}/history")
    async def skill_history_list(request: Request, skill_id: str):
        user = owner_of(request)
        match = _history_skill(user, skill_id)
        ckey = skill_history.content_key(match)
        return {"name": match["name"], "ckey": ckey,
                "from_outside": bool(match.get("from_outside")), "user_trusted": bool(match.get("user_trusted")),
                "versions": skill_history.history(match.get("owner"), match["name"], current_ckey=ckey)}

    @router.get("/{skill_id}/history/{v}")
    async def skill_history_version(request: Request, skill_id: str, v: int):
        user = owner_of(request)
        match = _history_skill(user, skill_id)
        try:
            ver = skill_history.version(match.get("owner"), match["name"], v)
        except skill_history.HistoryError as e:
            raise HTTPException(404, str(e))
        current = skills_manager.read_skill_md(match["name"], owner=match.get("owner")) or ""
        out = {k: ver[k] for k in ("v", "ts", "author", "op", "reason", "outside", "user_trusted", "text")}
        out["current"] = ver["ckey"] == skill_history.content_key(match)
        out["diff"] = skill_history.diff_lines(current, ver["text"])
        return out

    def _history_write_guard(request: Request):
        # trust mark restore: signed-in user only, never agent loopback
        from src.tools.runtime.authority import require_user_approval_request
        from core.deps import require_user
        require_user(request)
        require_user_approval_request(request)

    def _restore_reply(user, res: dict) -> dict:
        if not _verdict_after(user, res["name"]):
            _fire_skill_added(user)
        return {"ok": True, **res}

    @router.post("/{skill_id}/history/{v}/restore")
    async def skill_history_restore(request: Request, skill_id: str, v: int):
        _history_write_guard(request)
        user = owner_of(request)
        match = _history_skill(user, skill_id)
        body = await json_object(request, required=False)
        base_key = str((body if isinstance(body, dict) else {}).get("base_key") or "") or None
        try:
            res = skills_manager.restore_version(match["name"], v, owner=match.get("owner"), base_key=base_key)
        except skill_history.HistoryConflict as e:
            raise HTTPException(409, str(e))
        except skill_history.HistoryError as e:
            raise HTTPException(400, str(e))
        return _restore_reply(user, res)

    @router.post("/{skill_id}/history/undo-run")
    async def skill_history_undo_run(request: Request, skill_id: str):
        _history_write_guard(request)
        user = owner_of(request)
        match = _history_skill(user, skill_id)
        body = await json_object(request, required=False)
        run_id = str((body if isinstance(body, dict) else {}).get("run_id") or "").strip()
        if not run_id:
            raise HTTPException(400, "run_id is required")
        try:
            res = skills_manager.undo_job(match["name"], audit_job_id(run_id), owner=match.get("owner"))
        except skill_history.HistoryConflict as e:
            raise HTTPException(409, str(e))
        except skill_history.HistoryError as e:
            raise HTTPException(400, str(e))
        return _restore_reply(user, res)

    @router.post("/{skill_id}/archive")
    async def archive_skill(request: Request, skill_id: str):
        user = owner_of(request)
        match = _owned_match(user, skill_id)
        if not skills_manager.archive_skill(match["name"], owner=match.get("owner")):
            raise HTTPException(500, "Could not archive the skill")
        return {"ok": True, "archived": True}

    @router.post("/{skill_id}/restore")
    async def restore_skill(request: Request, skill_id: str):
        user = owner_of(request)
        match = _owned_match(user, skill_id)
        if not skills_manager.restore_skill(match["name"], owner=match.get("owner")):
            raise HTTPException(500, "Could not restore the skill")
        _fire_skill_added(user)
        return {"ok": True, "status": "draft"}

    @router.post("/{skill_id}/invoke")
    async def invoke_skill(request: Request, skill_id: str):
        """Skill-pinned prompt for slash invocation; server-side for shared rules."""
        user = owner_of(request)
        body = await json_object(request, required=False)
        request_text = (body.get("request") or "").strip() if isinstance(body, dict) else ""

        invokable = {
            s.get("name"): s for s in skills_manager.index_for(owner=user)
            if (s.get("name") or "").strip()
        }
        match = invokable.get(skill_id)
        if not match:
            raise HTTPException(404, "Skill is not available for slash invocation")

        name = match.get("name")
        md = skills_manager.read_skill_md(name, owner=user)
        if md is None:
            raise HTTPException(404, "Skill source unavailable")

        message = (
            "Apply the skill below to my request, following its Procedure / Pitfalls / Verification.\n\n"
            f"--- BEGIN SKILL ---\n{md}\n--- END SKILL ---\n\n"
            + (f"Request: {request_text}" if request_text else "Request: (use the skill as appropriate)")
        )
        return {
            "ok": True,
            "type": "skill",
            "name": name,
            "command": f"/{name}",
            "message": message,
        }


    def _audit_owner(request: Request) -> str:
        from core.owner_identity import effective_storage_owner
        user = effective_storage_owner(owner_of(request))
        if not user:
            raise HTTPException(401, "Sign in to run the skills audit.")
        return user

    def _audit_automation(db, user):
        from core.database import Automation
        q = db.query(Automation).filter(Automation.automation_type == "action",
                                           Automation.action == "audit_skills")
        q = q.filter((Automation.owner.is_(None)) | (Automation.owner == "")) if not user \
            else q.filter(Automation.owner == user)
        return q.order_by(Automation.created_at.asc()).first()

    def _audit_run_view(row, automation, user) -> dict:
        out = {
            "id": row.id, "automation_id": automation.id, "automation_name": automation.name,
            "status": row.status, "result": row.result, "error": row.error,
            "started_at": row.started_at.isoformat() + "Z" if row.started_at else None,
            "finished_at": row.finished_at.isoformat() + "Z" if row.finished_at else None,
        }
        # run's rewrites with Undo; ``changed`` = Undo refused
        try:
            keys = {s.get("name"): skill_history.content_key(s) for s in skills_manager.load(owner=user)
                    if (s.get("owner") or "") == (user or "")}
            out["rewrites"] = []
            for c in skill_history.job_changes(user, audit_job_id(row.id)):
                changed = keys.get(c["name"]) != c.get("last_ckey")
                out["rewrites"].append({"name": c["name"], "authors": c["authors"], "ops": c["ops"],
                                        "changed": changed, "undoable": bool(c.get("before_v")) and not changed})
        except Exception:
            out["rewrites"] = []
        job = _skill_audit_jobs.get((user or "",))
        if job and job.get("run_id") == row.id:
            out.update({
                "total": job.get("total", 0), "done": job.get("done", 0),
                "current": job.get("current") if row.status in ("queued", "running") else None,
                "model": job.get("model"), "teacher": job.get("teacher"),
                "results": job.get("results", []),
            })
        return out

    @router.post("/audit-run")
    async def start_audit_run(request: Request):
        """Returns {automation_id, automation_name, run_id}."""
        import uuid as _uuid
        from core.database import SessionLocal
        from src.automations.event_bus import get_automation_scheduler
        user = _audit_owner(request)
        body = await json_object(request, required=False)
        names = body.get("names")
        if names is not None:
            if not isinstance(names, list) or not names:
                raise HTTPException(400, "names must be a non-empty list")
            params = {"names": [str(n)[:200] for n in names[:500]]}
        else:
            params = {"all": True}
        scheduler = get_automation_scheduler()
        if scheduler is None:
            raise HTTPException(503, "The automation scheduler is not running.")
        db = SessionLocal()
        try:
            automation = _audit_automation(db, user)
            if automation is None:
                db.close()
                await scheduler.ensure_defaults(user or "")
                db = SessionLocal()
                automation = _audit_automation(db, user)
            if automation is None:
                raise HTTPException(404, "The Skills Audit automation is missing; open Automations to restore the built-ins.")
            if automation.status not in ("active", "paused"):
                raise HTTPException(409, f"The automation \"{automation.name}\" is {automation.status}; revert it in Automations.")
            automation_id, automation_name = automation.id, automation.name
        finally:
            db.close()
        job = _skill_audit_jobs.get((user or "",))
        if job and job.get("status") == "running":
            raise HTTPException(409, "A skills audit is already running.")
        run_id = str(_uuid.uuid4())
        started = await scheduler.run_automation_now(automation_id, source="manual", params=params, run_id=run_id)
        if not started:
            raise HTTPException(409, f"\"{automation_name}\" is already running; see Automations.")
        return {"ok": True, "automation_id": automation_id, "automation_name": automation_name, "run_id": run_id}

    @router.get("/audit-run")
    @off_loop
    async def active_audit_run(request: Request):
        from core.database import SessionLocal, AutomationRun
        user = _audit_owner(request)
        with SessionLocal() as db:
            automation = _audit_automation(db, user)
            if automation is None:
                return {"run": None}
            row = db.query(AutomationRun).filter(AutomationRun.automation_id == automation.id,
                                           AutomationRun.status.in_(("queued", "running")))\
                .order_by(AutomationRun.started_at.desc()).first()
            return {"run": _audit_run_view(row, automation, user) if row else None}

    @router.get("/audit-run/{run_id}")
    @off_loop
    async def get_audit_run(request: Request, run_id: str):
        from core.database import SessionLocal, AutomationRun
        user = _audit_owner(request)
        with SessionLocal() as db:
            automation = _audit_automation(db, user)
            row = db.query(AutomationRun).filter(AutomationRun.id == str(run_id or "")).first() if automation else None
            if row is None or row.automation_id != automation.id:
                raise HTTPException(404, "Unknown run")
            return {"run": _audit_run_view(row, automation, user)}

    @router.get("/{skill_id}")
    async def get_skill(request: Request, skill_id: str):
        user = owner_of(request)
        skills = skills_manager.load(owner=user)
        for sk in skills:
            if sk.get("name") == skill_id or sk.get("id") == skill_id:
                return sk
        raise HTTPException(404, "Skill not found")

    @router.get("/{skill_id}/markdown")
    async def get_skill_markdown(request: Request, skill_id: str):
        """Raw skill page text for slash flow and view source."""
        user = owner_of(request)
        skills = skills_manager.load(owner=user)
        match = next((s for s in skills if s.get("name") == skill_id or s.get("id") == skill_id), None)
        if not match:
            raise HTTPException(404, "Skill not found")
        _verify_owner(match, user)
        skill_name = match.get("name") or match.get("id")
        md = skills_manager.read_skill_md(skill_name, owner=user)
        if md is None:
            raise HTTPException(404, "Skill source unavailable")
        return {"name": skill_name, "markdown": md}

    @router.post("/{skill_id}/test")
    async def test_skill(request: Request, skill_id: str):
        """Start background skill test; poll GET /{skill_id}/test-status."""
        import time as _time
        import asyncio as _asyncio
        from core.database import SessionLocal
        from src.models.endpoints import (
            build_chat_url, build_headers, resolve_endpoint, resolve_endpoint_runtime,
            resolve_owner_registered_endpoint,
        )

        user = owner_of(request)
        body = await json_object(request)
        task = (body.get("task") or "").strip()
        from src.tools.runtime.authority import RequestAuthority, request_authority_for_http
        request_authority = request_authority_for_http(
            request, owner=user, chat=False, policy=_skill_run_tool_policy(user))

        skills = skills_manager.load(owner=user)
        match = next((s for s in skills if s.get("name") == skill_id or s.get("id") == skill_id), None)
        if not match:
            raise HTTPException(404, "Skill not found")
        _verify_owner(match, user)
        name = match.get("name")
        md = skills_manager.read_skill_md(name, owner=user) or ""

        if not task:
            task = _skill_test_task(match)

        url, model, headers = resolve_endpoint("utility", owner=user)
        if not url or not model:
            if not url and body.get("endpoint_url") is not None:
                with SessionLocal() as db:
                    try:
                        endpoint = resolve_owner_registered_endpoint(db, body["endpoint_url"], user)
                        base, api_key = resolve_endpoint_runtime(endpoint, owner=user)
                        url = build_chat_url(base)
                        headers = build_headers(api_key, base)
                    except ValueError as exc:
                        raise HTTPException(400, str(exc)) from exc
            model = model or ((body.get("model") or "").strip() or None)
        if not url or not model:
            raise HTTPException(400, "No model configured — set a Default or Utility model in Settings.")

        try:
            from src.models.llm_core import list_model_ids
            _avail = list_model_ids(url, headers=headers)
            if _avail and model not in _avail:
                import os as _os
                _base = _os.path.basename((model or "").rstrip("/"))
                _match = next((a for a in _avail if _os.path.basename(a.rstrip("/")) == _base), None)
                model = _match or _avail[0]
        except Exception as _e:
            logger.warning(f"Skill-test model resolve failed: {_e}")

        key = (user or "", name)
        previous_job = _skill_test_jobs.get(key) or {}
        if previous_job.get("_changes") is not None:
            _prev_run = previous_job.get("_run") or {}
            _spawn(_run_cleanup.revert(
                user, previous_job.pop("_changes"), messages=_skill_test_messages(_prev_run.get("md", ""),
                                                                                previous_job.get("task", "")),
                transcript="".join(str(t) for t in previous_job.get("_transcript") or []),
                url=_prev_run.get("url"), model=_prev_run.get("model"), headers=_prev_run.get("headers")))
        if previous_job.get("status_key"):
            from src.app import status as app_status
            app_status.job_end(previous_job["status_key"], "stopped", "Replaced by a new test")
        previous_approval = previous_job.get("approval") or {}
        if previous_approval.get("approval_id"):
            try:
                from src.tools.approvals import tool_approval_store
                tool_approval_store.consume(
                    previous_approval["approval_id"],
                    decision="deny",
                    owner=user,
                    session_id=None,
                    record_decision=False,
                )
            except Exception:
                logger.debug("Could not retire replaced skill approval", exc_info=True)
        _skill_test_jobs[key] = {
            "status": "running",
            "task": task,
            "model": model,
            "skill": name,
            "started": _time.time(),
            "log": [{"type": "skill_test_start", "task": task, "skill": name, "model": model}],
            "verdict": None,
            "_run": {
                "md": md,
                "url": url,
                "model": model,
                "headers": headers,
                "owner": user,
                "request_authority": request_authority,
            },
        }
        rid = _test_record_start(_skill_test_jobs[key], user, name)
        _spawn(_guard_skill_test(_skill_test_jobs[key], _run_skill_test_job(
            key, name, md, task, url, model, headers, user, skills_manager,
            request_authority=request_authority)))
        return {"ok": True, "status": "running", "skill": name, "model": model, "status_id": rid}

    @router.post("/{skill_id}/test-approval")
    async def approve_skill_test_action(request: Request, skill_id: str):
        """Resume manual skill test with one server-sealed action."""
        import asyncio as _asyncio
        from src.tools.approvals import tool_approval_store
        from src.tools.runtime.authority import require_user_approval_request
        require_user_approval_request(request)

        user = owner_of(request)
        skills = skills_manager.load(owner=user)
        match = next(
            (s for s in skills if s.get("name") == skill_id or s.get("id") == skill_id),
            None,
        )
        if not match:
            raise HTTPException(404, "Skill not found")
        _verify_owner(match, user)
        name = match.get("name")
        key = (user or "", name)
        job = _skill_test_jobs.get(key)
        if not job or job.get("status") != "awaiting_approval":
            raise HTTPException(409, "This skill test is not awaiting an approval.")

        body = await json_object(request)
        approval_id = str(body.get("approval_id") or "")
        decision = str(body.get("decision") or "").strip().lower()
        expected = job.get("approval") or {}
        if approval_id != str(expected.get("approval_id") or ""):
            raise HTTPException(409, "This approval does not match the pending skill test action.")
        if decision not in {"approve", "deny"}:
            raise HTTPException(400, "Invalid tool approval decision.")

        pending = tool_approval_store.peek(approval_id)
        normalized_owner = str(user or "").strip().casefold()
        if (
            pending is None
            or pending.owner != normalized_owner
            or pending.session_id != ""
        ):
            raise HTTPException(409, "This tool approval is invalid or expired.")
        exact_approval = tool_approval_store.consume(
            approval_id,
            decision=decision,
            owner=user,
            session_id=None,
            allow_continuation=False,
        )

        if decision == "approve" and exact_approval is None:
            raise HTTPException(409, "This tool approval could not be consumed.")
        job.pop("approval", None)
        if decision == "deny":
            transcript = job.pop("_transcript", None) or []
            run = job.pop("_run", None) or {}
            job["log"].append({
                "type": "approval_denied",
                "text": "Exact action denied; the skill test stopped without executing it.",
            })
            _test_record_state(job, "running")
            _spawn(_guard_skill_test(job, _finish_denied_skill_test(job, run, "".join(str(t) for t in transcript))))
            return {"ok": True, "status": "running", "decision": "deny"}

        run = job.get("_run") or {}
        transcript = job.pop("_transcript", [])
        messages = _skill_test_messages(
            run.get("md", ""),
            job.get("task", ""),
        )
        if transcript:
            messages.append(untrusted_context_message(
                "skill test transcript",
                "".join(str(item) for item in transcript),
            ))
        messages.extend([
            {
                "role": "assistant",
                "content": str(expected.get("question") or "Allow this exact action once?"),
            },
            {
                "role": "user",
                "content": (
                    f"Approved the exact {exact_approval.pending.tool_name} "
                    "action shown above once."
                ),
            },
        ])
        _test_record_state(job, "running")
        job["log"].append({
            "type": "approval_granted",
            "text": (
                f"Approved exact {exact_approval.pending.tool_name} action once; "
                "resuming test."
            ),
        })
        _spawn(_guard_skill_test(job, _run_skill_test_job(
            key,
            name,
            run.get("md", ""),
            job.get("task", ""),
            run.get("url"),
            run.get("model"),
            run.get("headers"),
            run.get("owner"),
            skills_manager,
            messages=messages,
            transcript=transcript,
            exact_approval=exact_approval,
        )))
        return {"ok": True, "status": "running", "decision": "approve"}

    @router.get("/{skill_id}/test-status")
    async def test_skill_status(request: Request, skill_id: str):
        """Background-test state: status / log / verdict."""
        user = owner_of(request)
        skills = skills_manager.load(owner=user)
        match = next((s for s in skills if s.get("name") == skill_id or s.get("id") == skill_id), None)
        name = (match or {}).get("name", skill_id)
        job = _skill_test_jobs.get((user or "", name))
        if not job:
            return {"status": "none"}
        return {
            "status": job["status"],
            "task": job.get("task"),
            "model": job.get("model"),
            "log": job.get("log", []),
            "verdict": job.get("verdict"),
            "approval": job.get("approval"),
            "cleanup": job.get("cleanup"),
            "status_id": job.get("status_id"),
        }

    @router.post("/{skill_id}/markdown")
    async def save_skill_markdown(request: Request, skill_id: str):
        """Replace the skill page with raw content; validates first."""
        from src.skills.format import Skill
        user = owner_of(request)
        body = await json_object(request)
        new_content = body.get("markdown")
        if not isinstance(new_content, str) or not new_content.strip():
            raise HTTPException(400, "markdown is required")
        skills = skills_manager.load(owner=user)
        match = next((s for s in skills if s.get("name") == skill_id or s.get("id") == skill_id), None)
        if not match:
            raise HTTPException(404, "Skill not found")
        _verify_owner(match, user)
        from src.skills import editor as skill_editor
        from src.skills.lint import has_errors
        try:
            sk, info = skill_editor.build_draft(markdown=new_content, stored=match)
        except Exception as e:
            raise HTTPException(400, f"Could not parse the skill page: {e}")
        others = [s for s in skills_manager.load(owner=user) if not is_trusted_builtin(s)]
        bundle = skill_editor.lint_bundle(sk, info, markdown=new_content, others=others)
        if body.get("strict") and has_errors(bundle["findings"]):
            raise HTTPException(422, {"message": "Fix the errors in Checks before saving.",
                                      "findings": bundle["findings"]})
        if not sk.owner:
            sk.owner = match.get("owner") or user
        _op = "assist" if body.get("via") == "assist" else "edit"
        with skill_history.actor(skill_history.current().get("author") or "user", op=_op):
            ok = _save_markdown_update(match, sk, user)
        if not ok:
            raise HTTPException(500, "Update failed")
        if not _verdict_after(user, sk.name):
            _fire_skill_added(user)
        return {"ok": True, "name": sk.name, "findings": bundle["findings"],
                "ignored": info.get("ignored") or []}

    def _save_markdown_update(match, sk, user):
        return skills_manager.update_skill(match.get("name"), {
            "name": sk.name,
            "description": sk.description,
            "version": sk.version,
            "category": sk.category,
            "tags": sk.tags,
            "platforms": sk.platforms,
            "requires_toolsets": sk.requires_toolsets,
            "fallback_for_toolsets": sk.fallback_for_toolsets,
            "requires_any_toolsets": sk.requires_any_toolsets,
            "status": sk.status,
            "confidence": sk.confidence,
            "source": sk.source,
            "teacher_model": sk.teacher_model,
            "owner": sk.owner,
            "when_to_use": sk.when_to_use,
            "procedure": sk.procedure,
            "pitfalls": sk.pitfalls,
            "verification": sk.verification,
            "body_extra": sk.body_extra,
        }, owner=user)

    @router.put("/{skill_id}")
    async def update_skill(request: Request, skill_id: str, body: SkillUpdateRequest):
        user = owner_of(request)
        skills = skills_manager.load(owner=user)
        match = next((s for s in skills if s.get("name") == skill_id or s.get("id") == skill_id), None)
        if not match:
            raise HTTPException(404, "Skill not found")
        _verify_owner(match, user)

        updates = body.dict(exclude_none=True)
        updates.pop("confidence", None)
        if "status" in updates and updates["status"] not in ("draft", "published", "binned"):
            raise HTTPException(400, "status must be draft, published or binned")
        name = match.get("name")
        new_status = updates.get("status")
        if new_status == "binned" and match.get("status") != "binned":
            updates.pop("status")
            if updates and not skills_manager.update_skill(name, updates, owner=user):
                raise HTTPException(404, "Skill not found")
            if not skills_manager.archive_skill(name, owner=user):
                raise HTTPException(500, "Could not archive the skill")
            return {"ok": True}
        if new_status and new_status != "binned" and match.get("status") == "binned":
            if not skills_manager.restore_skill(name, owner=user):
                raise HTTPException(500, "Could not restore the skill")
            if new_status == "draft":
                updates.pop("status")
        if not updates:
            if new_status:
                _fire_skill_added(user)
            return {"ok": True}
        ok = skills_manager.update_skill(name, updates, owner=user)
        if not ok:
            raise HTTPException(404, "Skill not found")
        if not _verdict_after(user, name):
            _fire_skill_added(user)
        return {"ok": True}

    @router.delete("/{skill_id}")
    async def delete_skill(request: Request, skill_id: str):
        user = owner_of(request)
        skills = skills_manager.load(owner=user)
        match = next((s for s in skills if s.get("name") == skill_id or s.get("id") == skill_id), None)
        if not match:
            raise HTTPException(404, "Skill not found")
        _verify_owner(match, user)
        if match.get("status") != "binned":
            from src.data import trash as trash_mod
            try:
                trash_mod.trash(user, "skills", match.get("name"))
            except trash_mod.TrashError as exc:
                raise HTTPException(exc.status, str(exc))
            return {"ok": True, "archived": True, "undo": {"source": "skills", "id": match.get("name")}}
        ok = skills_manager.delete_skill(match.get("name"), owner=user)
        if not ok:
            raise HTTPException(404, "Skill not found")
        return {"ok": True}

    @router.post("/search")
    async def search_skills(request: Request):
        body = await json_object(request)
        query = body.get("query", "")
        if not query.strip():
            raise HTTPException(400, "query is required")
        user = owner_of(request)
        skills = skills_manager.load(owner=user)
        results = skills_manager.get_relevant_skills(query, skills, max_items=10)
        return {"skills": results, "query": query, "count": len(results)}

    return router
