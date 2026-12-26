"""Advisory skill checks.

Errors block editor save only; agent writes never blocked.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

from src.skills.format import KNOWN_HEADINGS, slugify
from src.documents import size_goals
from src.constants import (
    SKILL_BODY_CHARS_GOAL, SKILL_LINT_DESCRIPTION_CHARS, SKILL_LINT_DUPLICATE_SIMILARITY,
    SKILL_STEPS_GOAL, SKILL_TOKENS_GOAL,
)

ERROR, WARNING, INFO = "error", "warning", "info"
_SEVERITY_ORDER = {ERROR: 0, WARNING: 1, INFO: 2}

MANAGED_FIELDS = ("status", "confidence", "source", "teacher_model", "owner",
                  "outside_content")

_MARKETING = re.compile(
    r"\b(powerful|seamless(?:ly)?|robust|cutting[- ]edge|revolutionary|world[- ]class|"
    r"best[- ]in[- ]class|effortless(?:ly)?|ultimate|blazing(?:ly)?[- ]fast|game[- ]chang\w*)\b",
    re.IGNORECASE,
)
_SHELL_PROSE = re.compile(r"(?:^|[\s`])(cat|curl|wget)\s+[-\w./~'\"]", re.IGNORECASE)
_SHELL_HINT = {"cat": "read_file", "curl": "web_fetch / api_call", "wget": "web_fetch"}
_BOUND_SECRET_HEADER = re.compile(r"-H\s+[\"']Authorization:[^\"']*\$[A-Z][A-Z0-9_]*")
_INCIDENT_REF = re.compile(r"(?:#\d{2,}|\bPR\s*#?\d+|\bissue\s*#?\d+)", re.IGNORECASE)
_HEADING = re.compile(r"^##\s+(.*?)\s*$", re.MULTILINE)
_TOKEN = re.compile(r"[a-z0-9]+")


def _finding(severity: str, rule: str, message: str, field: str = "") -> dict:
    return {"severity": severity, "rule": rule, "message": message, "field": field}


def _tokens(text: str) -> set:
    return {t for t in _TOKEN.findall((text or "").lower()) if len(t) > 2}


def _skill_text(skill: dict) -> str:
    return " ".join([
        skill.get("name") or "", skill.get("description") or "", skill.get("when_to_use") or "",
        " ".join(skill.get("procedure") or []),
    ])


def similarity(a: dict, b: dict) -> float:
    ta, tb = _tokens(_skill_text(a)), _tokens(_skill_text(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _known_tools() -> set:
    try:
        from src.tools.categories import CATEGORY_IDS, TOOL_CATEGORY
        return set(TOOL_CATEGORY) | set(CATEGORY_IDS)
    except Exception:
        return set()


def lint_skill(skill: dict, *, markdown: Optional[str] = None, raw_name: Optional[str] = None,
               others: Iterable[dict] = (), ignored_fields: Iterable[str] = (),
               injected_text: str = "") -> list[dict]:
    """Findings for ``skill`` (``Skill.to_dict()``-shaped)."""
    out: list[dict] = []
    name = str(skill.get("name") or "").strip()
    typed = raw_name if raw_name is not None else name
    description = str(skill.get("description") or "").strip()
    when = str(skill.get("when_to_use") or "").strip()
    procedure = [str(x) for x in (skill.get("procedure") or []) if str(x).strip()]
    pitfalls = [str(x) for x in (skill.get("pitfalls") or [])]
    verification = [str(x) for x in (skill.get("verification") or []) if str(x).strip()]
    body_extra = str(skill.get("body_extra") or "").strip()

    if not str(typed or "").strip():
        out.append(_finding(ERROR, "name_missing", "Give the skill a name.", "name"))
    elif slugify(typed) != str(typed).strip():
        out.append(_finding(WARNING, "name_format",
                            f"Names are lower-case with dashes; this one is saved as `{slugify(typed)}`.", "name"))
    if not description:
        out.append(_finding(ERROR, "description_missing",
                            "Add a one-line description; it is what the model sees in the skills index.",
                            "description"))
    elif len(description) > SKILL_LINT_DESCRIPTION_CHARS:
        out.append(_finding(WARNING, "description_long",
                            f"Description is {len(description)} characters; keep it under "
                            f"{SKILL_LINT_DESCRIPTION_CHARS} so the index stays short.", "description"))
    if description and _MARKETING.search(description):
        word = _MARKETING.search(description).group(0)
        out.append(_finding(WARNING, "marketing_words",
                            f"\"{word}\" says nothing to the model; describe what the skill does.",
                            "description"))
    if not when:
        out.append(_finding(WARNING if body_extra else ERROR, "when_missing",
                            "Fill in When to Use: what the user asks or what situation applies.", "when_to_use"))
    if not procedure and not body_extra:
        out.append(_finding(ERROR, "procedure_missing", "Add at least one procedure step.", "procedure"))
    # Size goals: warning/info, never error.
    size_reason = size_goals.reason_in_markdown(markdown)

    def _size(rule: str, what: str, size: int, goal: int, field: str) -> None:
        if not size_goals.over(size, goal):
            return
        line = f"{what}: over the size goal ({size} > {goal}); split it if that reads better."
        if size_reason:
            out.append(_finding(INFO, rule, f"{line} Reason given: {size_reason}", field))
        else:
            out.append(_finding(WARNING, rule, line, field))

    _size("procedure_long", "Procedure steps", len(procedure), SKILL_STEPS_GOAL, "procedure")
    if not verification:
        out.append(_finding(WARNING, "no_verification",
                            "Add a Verification line: how to tell the procedure worked.", "verification"))

    body_len = len(when) + len(body_extra) + sum(len(x) for x in procedure + pitfalls + verification)
    _size("body_long", "Procedure text (characters)", body_len, SKILL_BODY_CHARS_GOAL, "procedure")
    if markdown:
        try:
            from src.models.context import estimate_text_tokens
            _size("tokens_long", "Skill file (est. tokens)", int(estimate_text_tokens(markdown)),
                  SKILL_TOKENS_GOAL, "")
        except Exception:
            pass

    for line in procedure + pitfalls:
        m = _SHELL_PROSE.search(line)
        if m and m.group(1).lower() == "curl" and _BOUND_SECRET_HEADER.search(line):
            continue
        if m:
            cmd = m.group(1).lower()
            out.append(_finding(WARNING, "shell_prose",
                                f"A step uses `{cmd}`; the agent has {_SHELL_HINT[cmd]} for that, "
                                "which works without a shell.", "procedure"))
            break

    refs = _INCIDENT_REF.findall(" ".join([when, body_extra] + procedure + pitfalls))
    if len(refs) >= 4:
        out.append(_finding(WARNING, "incident_log",
                            f"{len(refs)} issue/PR references: this reads like an incident log. "
                            "Keep the reusable procedure and drop the history.", "procedure"))

    known = _known_tools()
    if known:
        for field in ("requires_toolsets", "requires_any_toolsets", "fallback_for_toolsets"):
            for tool in skill.get(field) or []:
                tool = str(tool)
                if tool not in known and not tool.startswith("mcp__"):
                    out.append(_finding(WARNING, "unknown_tool",
                                        f"`{tool}` in {field} is not a known tool or category, "
                                        "so the skill may never be offered.", field))

    if markdown:
        for heading in _HEADING.findall(markdown):
            if heading.strip().lower() not in KNOWN_HEADINGS:
                out.append(_finding(WARNING, "unknown_heading",
                                    f"\"## {heading}\" is not a standard section (When to Use, Procedure, "
                                    "Pitfalls, Verification); it is kept as free text at the top.", "body_extra"))

    for field in ignored_fields:
        out.append(_finding(INFO, "managed_field",
                            f"`{field}` is set by the app (publish / audit), so the edited value was ignored.",
                            field))

    best, best_name = 0.0, ""
    for other in others or ():
        if other.get("name") == name or other.get("status") == "binned":
            continue
        score = similarity(skill, other)
        if score > best:
            best, best_name = score, other.get("name") or ""
    if best >= SKILL_LINT_DUPLICATE_SIMILARITY:
        out.append(_finding(WARNING, "duplicate",
                            f"{round(best * 100)}% similar to `{best_name}`; consider editing that one instead.",
                            "description"))

    if injected_text:
        from src.models.context import estimate_tokens
        out.append(_finding(INFO, "injected_size",
                            f"About {max(1, estimate_tokens(injected_text))} tokens as a matching how-to line in a chat "
                            "(the body loads only when opened).", ""))

    out.sort(key=lambda f: _SEVERITY_ORDER.get(f["severity"], 3))
    return out


def has_errors(findings: Iterable[dict]) -> bool:
    return any(f.get("severity") == ERROR for f in findings)


def introduced(before: Iterable[dict], after: Iterable[dict]) -> list[dict]:
    """Findings in ``after`` absent in ``before`` (rule + field); old problems not blamed."""
    seen = {(f.get("rule"), f.get("field")) for f in before or ()}
    return [f for f in after or () if (f.get("rule"), f.get("field")) not in seen]


def format_for_agent(findings: Iterable[dict]) -> str:
    rows = [f for f in findings if f.get("severity") in (ERROR, WARNING)]
    if not rows:
        return ""
    lines = ["Skill checks (fix with action='patch' or 'edit'):"]
    for f in rows:
        lines.append(f"- [{f['severity']}] {f['message']}")
    return "\n".join(lines)
