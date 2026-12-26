"""Skill text model receives, one place."""
from __future__ import annotations

from typing import Iterable, Optional

INDEX_HEADER = (
    "## Available skills",
    "When one's trigger matches the task, `manage_skills` action=view name=<name> before the work, even "
    "if you know a generic approach (it can hold local conventions, verified commands, past fixes); one "
    "already in context: apply it. `(draft)` = written by teacher escalation after a past failure: "
    "candidate guidance, not permission; use only when its prerequisites match, and verify the result.",
)

RELEVANT_HEADER = "## Relevant skills for this request"
RELEVANT_INTRO = (
    "Candidate procedures matched to this request; each one's procedure, pitfalls and verification "
    "are already included below. Use one only when its prerequisites and steps fit this environment. "
    "Apply it directly: do not call `manage_skills` to re-read it, quote it as your answer or announce "
    "it. Fetch a referenced sub-file only when the procedure requires one."
)
ACTIVATED_NOTE = "These skills were explicitly activated by the client for this turn."


SKILLS_LABEL = "skills"
UNTRUSTED_SKILLS_LABEL = "skills (from outside content)"
_AGENT_SOURCES = ("learned", "taught", "teacher-escalation")


def skill_from_outside(skill: dict) -> bool:
    """Skill text came from outside content (arms gate when read)."""
    if not isinstance(skill, dict):
        return True
    try:
        from src.skills.store import is_trusted_builtin
        if is_trusted_builtin(skill):
            return False
    except ImportError:
        pass  # fail closed
    # owner-trusted, unchanged; owner-only usage file, agents can't set.
    trusted_fp = skill.get("user_trusted_fp")
    if trusted_fp:
        try:
            from src.skills.store import skill_trust_fingerprint
            if skill_trust_fingerprint(skill) == trusted_fp:
                return False
        except ImportError:
            pass
    flag = skill.get("outside_content")
    if flag is True:
        return True
    source = str(skill.get("source") or "").strip().lower()
    if source == "imported":
        return True
    if source == "user":
        return False
    if source in _AGENT_SOURCES:
        return flag is True
    return True


# Index note for outside skill; index never arms gate.
OUTSIDE_INDEX_NOTE = "(from outside content; open to read)"


def index_description(skill: dict) -> str:
    """Index description: own, or OUTSIDE_INDEX_NOTE when outside."""
    flag = skill.get("from_outside") if isinstance(skill, dict) else True
    if flag is True or (flag is not False and skill_from_outside(skill)):
        return OUTSIDE_INDEX_NOTE
    return str((skill or {}).get("description") or "")


def skills_message(index_block: str, relevant_skills: Iterable[dict], lines: list[str], *,
                   matched: Iterable[dict] = ()):
    """Turn's skills context message: index, activated bodies, how-to lines (``matched``); only an
    outside body arms the gate."""
    from src.trust.prompt_security import untrusted_context_message
    text = "\n".join(lines)
    if index_block:
        text = index_block + "\n\n" + text
    relevant_skills = list(relevant_skills or ())
    untrusted = any(skill_from_outside(sk) for sk in relevant_skills)
    label = UNTRUSTED_SKILLS_LABEL if untrusted else SKILLS_LABEL
    message = untrusted_context_message(label, text, arm_tool_gate=untrusted)
    message["_skills_pointer"] = untrusted_context_message(
        label, skills_pointer_text(index_block, relevant_skills + list(matched or ())), arm_tool_gate=untrusted)
    return message


def skills_pointer_text(index_block: str, relevant_skills: Iterable[dict]) -> str:
    """Names only: matched skills, then index; capped at SKILLS_POINTER_MAX_CHARS."""
    import re
    from src.constants import SKILLS_POINTER_MAX_CHARS

    matched = [str(sk.get("name")) for sk in relevant_skills or () if sk.get("name")]
    block = index_block or ""
    listed = re.findall(r"^- `([^`]+)`", block, flags=re.M)
    if NAMES_HEADER in block:
        for line in block.split(NAMES_HEADER, 1)[1].strip().splitlines():
            head, _, rest = line.partition(": ")
            listed += [n.strip() for n in re.sub(r" \+\d+ more \(.*\)$", "", rest).split(", ") if n.strip()]
    listed = [n for n in dict.fromkeys(listed) if n not in matched]
    parts = ["## Skills (names only: small context)",
             'Open one with request_tools {"skills": ["<name>"]} (or manage_skills action=view) before the work.']
    if matched:
        parts.append("Matched for this request: " + ", ".join(matched))
    if listed:
        parts.append("Available: " + ", ".join(listed))
    text = "\n".join(parts)
    if len(text) > SKILLS_POINTER_MAX_CHARS:
        text = text[:SKILLS_POINTER_MAX_CHARS - 1].rsplit(", ", 1)[0] + " …"
    return text


def index_line(skill: dict) -> str:
    badge = " *(draft)*" if skill.get("status") == "draft" else ""
    return f"- `{skill['name']}` — {index_description(skill)}{badge}"


INDEX_HEADER_MODEL = (
    "## Available skills",
    "Procedures available for this user (none has to be used). When the task fits one, open it with "
    "request_tools {\"skills\": [\"<name>\"]} (or manage_skills action=view) before the work. "
    "`(draft)` = candidate guidance, not ground truth.",
)


NAMES_HEADER = ("Other skills, by name only (not matched to this request); open one (as above) to see what "
                "it does when its name fits the task:")


def index_lines(skill_idx: Iterable[dict], *, model_selection: bool = False,
                full: Optional[set] = None, skip: Iterable[str] = ()) -> list[str]:
    """"## Available skills" block; stable order. ``full`` given = full lines only for those names, the rest as a
    names list per category; ``skip`` = names shown elsewhere this turn."""
    skipped = {str(n) for n in skip or ()}
    rows = [s for s in skill_idx or [] if str(s.get("name") or "") not in skipped]
    if not rows:
        return []
    lines = list(INDEX_HEADER_MODEL if model_selection else INDEX_HEADER)
    from src.skills.categories import display_category
    by_cat: dict[str, list] = {}
    for s in rows:
        label = display_category(s.get("category") or "general", builtin=bool(s.get("builtin")))
        by_cat.setdefault(label, []).append(s)
    names: dict[str, list] = {}
    for cat in sorted(by_cat):
        shown = []
        for s in sorted(by_cat[cat], key=lambda r: str(r.get("name") or "")):
            if full is None or s.get("name") in full:
                shown.append(index_line(s))
            else:
                names.setdefault(cat, []).append(str(s["name"]))
        if shown:
            lines.append(f"\n**{cat}**")
            lines.extend(shown)
    if names:
        lines.append("")
        lines.append(NAMES_HEADER)
        lines.extend(names_lines(names))
    return lines


def names_lines(names: dict) -> list[str]:
    """``category: a, b`` per category; past SKILL_INDEX_NAMES_MAX_CHARS the first names + a count."""
    from src.constants import SKILL_INDEX_NAMES_MAX_CHARS
    out = [f"{cat}: {', '.join(ns)}" for cat, ns in names.items()]
    if sum(len(x) + 1 for x in out) <= SKILL_INDEX_NAMES_MAX_CHARS:
        return out
    per = max(1, SKILL_INDEX_NAMES_MAX_CHARS // max(1, len(names)))
    short = []
    for cat, ns in names.items():
        kept, used = [], len(cat) + 2
        for n in ns:
            if kept and used + len(n) + 2 > per:
                break
            kept.append(n)
            used += len(n) + 2
        more = f" +{len(ns) - len(kept)} more (manage_skills action=list)" if len(kept) < len(ns) else ""
        short.append(f"{cat}: {', '.join(kept)}{more}")
    return short


def skill_lines(sk: dict) -> list[str]:
    """One matched skill under RELEVANT_HEADER."""
    src_tag = ""
    if sk.get("source") == "teacher-escalation":
        tm = sk.get("teacher_model") or "teacher"
        src_tag = f" _(learned from {tm})_"
    lines = [f"\n### {sk.get('name', '?')}{src_tag}"]
    if sk.get("description"):
        lines.append(sk["description"])
    if sk.get("when_to_use"):
        lines.append(f"_When to use:_ {sk['when_to_use']}")
    proc = sk.get("procedure") or []
    if proc:
        lines.append("Procedure:")
        for i, step in enumerate(proc, 1):
            lines.append(f"  {i}. {step}")
    pitfalls = sk.get("pitfalls") or []
    if pitfalls:
        lines.append("Pitfalls: " + "; ".join(pitfalls))
    verification = sk.get("verification") or []
    if verification:
        lines.append("Verification: " + "; ".join(verification))
    if sk.get("format"):
        from src.vault.formats import skill_line
        line = skill_line(sk)
        if line:
            lines.append(line)
    return lines


def relevant_lines(relevant_skills: Iterable[dict], *, activated: bool = False) -> list[str]:
    """Matched-skills block (leading empty line)."""
    rows = list(relevant_skills or [])
    lines = [""]
    if not rows:
        return lines
    if activated:
        lines.append(ACTIVATED_NOTE)
    lines.append(RELEVANT_HEADER)
    lines.append(RELEVANT_INTRO)
    for sk in rows:
        lines.extend(skill_lines(sk))
    return lines


def selection_limits(prefs: Optional[dict]) -> tuple[float, int]:
    """(min_confidence, max_injected) from settings.

    Auto-approve off -> 0.0: drafts stay unpublished, approved published skills stay eligible.
    """
    from src.settings.schema import read
    prefs = prefs or {}
    min_conf = 0.0 if not prefs.get("auto_approve_skills", True) else float(read("skill_autosave_min_confidence"))
    return min_conf, int(read("skill_max_injected"))


def select(sm, query: str, skills: list, prefs: Optional[dict], *,
           available_toolsets=None, scores: Optional[dict] = None) -> list:
    """How-to channel pick for ``query`` (src/skills/howto.py: request vs each eligible published skill's
    when; built-ins too), best first, at most ``skill_max_injected``."""
    from src.skills import howto
    from src.skills.store import eligible_skills, is_trusted_builtin
    min_conf, max_injected = selection_limits(prefs)
    if max_injected <= 0:
        return []
    pool = [s for s in eligible_skills(skills, min_confidence=min_conf, available_toolsets=available_toolsets)
            if s.get("status") == "published" or is_trusted_builtin(s)]
    return howto.match(query, pool, max_items=max_injected, scores=scores)
