"""Skills editor server side.

Managed fields never come from user text.
"""
from __future__ import annotations

from dataclasses import fields as dc_fields
from typing import Optional

from src.skills.format import Skill, parse_frontmatter, slugify
from src.skills.lint import MANAGED_FIELDS, lint_skill
from src.skills import injection as skill_injection

_LIST_FIELDS = ("tags", "platforms", "requires_toolsets", "requires_any_toolsets", "fallback_for_toolsets",
                "procedure", "pitfalls", "verification")
_TEXT_FIELDS = ("name", "description", "version", "category", "when_to_use", "body_extra",
                "format")
NEW_SKILL_DEFAULTS = {"status": "draft", "confidence": 0.8, "source": "user",
                      "teacher_model": None}

TEMPLATES = {
    "blank": {
        "label": "Blank",
        "skill": {"name": "", "description": "", "category": "general",
                  "when_to_use": "", "procedure": [""], "pitfalls": [], "verification": []},
    },
    "howto": {
        "label": "Procedure / how-to",
        "skill": {"name": "do-the-thing", "description": "How to do the thing on this setup",
                  "category": "general",
                  "when_to_use": "The user asks to do the thing, or the task needs it as a step.",
                  "procedure": ["Check the prerequisites.", "Do the main step.", "Tidy up."],
                  "pitfalls": ["A common mistake and how to recover from it."],
                  "verification": ["How to confirm it worked."]},
    },
    "troubleshoot": {
        "label": "Troubleshooting",
        "skill": {"name": "fix-the-problem", "description": "Diagnose and fix the problem",
                  "category": "troubleshooting",
                  "when_to_use": "The user reports the symptom, or a tool result shows it.",
                  "procedure": ["Confirm the symptom.", "Check the most likely cause first.",
                                "Apply the fix.", "Re-run the original action."],
                  "pitfalls": ["Symptom: ... Check: ... Fix: ..."],
                  "verification": ["The original action now succeeds."]},
    },
    "service": {
        "label": "Service integration",
        "skill": {"name": "use-the-service", "description": "Work with the service through its API",
                  "category": "integrations",
                  "when_to_use": "The user asks for something the service holds or does.",
                  "procedure": ["Find the right endpoint.", "Call it with the user's values.",
                                "Report the result with its id."],
                  "pitfalls": ["Auth errors: check the integration's token in Settings."],
                  "verification": ["Read the record back and compare."],
                  "requires_toolsets": ["api_call"]},
    },
}


def _clean_fields(raw: dict) -> dict:
    out: dict = {}
    for key in _TEXT_FIELDS:
        if key in raw and raw[key] is not None:
            out[key] = str(raw[key])
    for key in _LIST_FIELDS:
        if key in raw and raw[key] is not None:
            value = raw[key]
            if isinstance(value, str):
                value = [line for line in value.splitlines()]
            out[key] = [str(x).strip() for x in value if str(x).strip()]
    return out


def build_draft(*, markdown: Optional[str] = None, skill: Optional[dict] = None,
                stored: Optional[dict] = None) -> tuple[Skill, dict]:
    """Return ``(Skill, info)`` for editor draft.

    ``info``: ``raw_name``, ``ignored`` (managed fields), ``renamed_ignored``.
    """
    ignored: list[str] = []
    if markdown is not None:
        sk = Skill.from_markdown(markdown)
        fm, _body = parse_frontmatter(markdown)
        raw_name = str(fm.get("name") or "")
        if stored:
            for key in MANAGED_FIELDS:
                if key in fm and str(fm.get(key) or "") != str(stored.get(key) or ""):
                    if key == "confidence":
                        try:
                            if abs(float(fm.get(key)) - float(stored.get(key) or 0)) < 1e-6:
                                continue
                        except (TypeError, ValueError):
                            pass
                    ignored.append(key)
        else:
            for key in MANAGED_FIELDS:
                if key in fm and key != "owner" and str(fm.get(key) or "") != str(NEW_SKILL_DEFAULTS.get(key) or ""):
                    if key == "confidence":
                        continue
                    ignored.append(key)
    else:
        values = _clean_fields(skill or {})
        raw_name = values.get("name", "")
        known = {f.name for f in dc_fields(Skill)}
        kwargs = {k: v for k, v in values.items() if k in known}
        kwargs["name"] = slugify(raw_name or values.get("description", ""), fallback="skill")
        if stored and not values.get("version") and stored.get("version"):
            kwargs["version"] = stored["version"]
        sk = Skill(**kwargs)
    base = stored or NEW_SKILL_DEFAULTS
    sk.status = str(base.get("status") or "draft")
    try:
        sk.confidence = float(base.get("confidence") if base.get("confidence") is not None else 0.8)
    except (TypeError, ValueError):
        sk.confidence = 0.8
    sk.source = str(base.get("source") or "user")
    sk.teacher_model = base.get("teacher_model")
    sk.owner = (stored or {}).get("owner")
    # Provenance server-set, never from editor.
    sk.outside_content = (stored or {}).get("outside_content")
    renamed = False
    if stored:
        if sk.name != stored.get("name"):
            renamed = bool(raw_name.strip())
        sk.name = stored.get("name")
        if stored.get("created"):
            sk.created = stored["created"]
    return sk, {"raw_name": raw_name, "ignored": ignored, "renamed_ignored": renamed}


def form_fields(sk: Skill) -> dict:
    d = sk.to_dict()
    keep = _TEXT_FIELDS + _LIST_FIELDS + ("status", "confidence", "source")
    return {k: d.get(k) for k in keep}


def injected_text(sk_dict: dict) -> str:
    """How-to line a chat gets when the request matches its when (src/skills/howto.py)."""
    from src.skills import howto
    return "\n".join(howto.lines([sk_dict])).strip("\n")


def activated_text(sk_dict: dict) -> str:
    """Body block a chat gets only when the client activates the skill."""
    return "\n".join(skill_injection.relevant_lines([sk_dict], activated=True)).strip("\n")


def lint_bundle(sk: Skill, info: dict, *, markdown: Optional[str], others: list) -> dict:
    d = sk.to_dict()
    stored = next((o for o in others or () if o.get("name") == d.get("name")
                   and (o.get("owner") or "") == (d.get("owner") or "")), None)
    if stored and stored.get("user_trusted_fp"):
        d["user_trusted_fp"] = stored["user_trusted_fp"]
    injected = injected_text(d)
    findings = lint_skill(
        d, markdown=markdown, raw_name=info.get("raw_name"), others=others,
        ignored_fields=info.get("ignored") or [], injected_text=injected,
    )
    if info.get("renamed_ignored"):
        findings.append({"severity": "info", "rule": "rename_ignored",
                         "message": "An existing skill keeps its name here; the name edit was ignored.",
                         "field": "name"})
    return {
        "skill": form_fields(sk),
        "markdown": sk.to_markdown(),
        "findings": findings,
        "errors": any(f["severity"] == "error" for f in findings),
        "index_line": skill_injection.index_line(d),
        "injected": injected,
        "activated": activated_text(d),
    }


def eligibility_reason(skill: dict, prefs: Optional[dict]) -> str:
    """Why skill can't be injected now ("" when it can)."""
    from src.skills.store import is_trusted_builtin
    if is_trusted_builtin(skill):
        return ""
    status = skill.get("status") or "draft"
    if status == "binned":
        return "It is archived."
    verdict = str(skill.get("audit_verdict") or "").lower()
    if verdict in {"needs_work", "fail", "skipped"}:
        return f"Its last audit says {verdict.replace('_', ' ')}."
    min_conf, max_injected = skill_injection.selection_limits(prefs)
    if max_injected <= 0:
        return "Skills per request is set to 0: no how-tos are listed."
    if status != "published":
        return "It is a draft: it needs a passing audit and to be published before chats can use it."
    if not (prefs or {}).get("auto_approve_skills", True):
        return ""
    if verdict != "pass":
        return "It has no passing audit yet."
    try:
        confidence = float(skill.get("confidence") or 0)
    except (TypeError, ValueError):
        confidence = 0.0
    if confidence < min_conf:
        return f"Its confidence {round(confidence * 100)}% is below your {round(min_conf * 100)}% threshold."
    return ""


def try_query(sm, query: str, owner_skills: list, prefs: Optional[dict], *,
              target: Optional[dict] = None) -> dict:
    """Real agent-loop how-to pick for ``query`` (matched by when to use); reports target even if ineligible."""
    pool = [s for s in owner_skills if not target or s.get("name") != target.get("name")]
    if target is not None:
        pool.append(target)
    scores: dict = {}
    available = None
    try:
        from src.settings.store import get_setting
        from src.trust.policy import known_tool_names
        available = set(known_tool_names()) - set(get_setting("disabled_tools", []) or [])
    except Exception:
        available = None
    selected = skill_injection.select(sm, query, pool, prefs, scores=scores,
                                      available_toolsets=available)
    min_conf, max_injected = skill_injection.selection_limits(prefs)
    result = {
        "query": query,
        "selected": [s.get("name") for s in selected],
        "max_injected": max_injected,
        "min_confidence": min_conf,
        "target": None,
    }
    if target is not None:
        name = target.get("name")
        match: dict = {}
        if name not in scores:
            from src.skills import howto
            from src.skills.store import eligible_skills
            probe = dict(target, status="published", audit_verdict="pass")
            others = [s for s in eligible_skills(pool, min_confidence=min_conf, available_toolsets=available)
                      if s.get("name") != name]
            howto.score(query, others + [probe], scores=match)
        else:
            match = scores
        row = match.get(name) or {}
        result["target"] = {
            "name": name,
            "selected": name in result["selected"],
            "matched": bool(row.get("matched")),
            "lexical": row.get("lexical"),
            "semantic": row.get("semantic"),
            "lexical_threshold": row.get("lexical_threshold"),
            "semantic_threshold": row.get("semantic_threshold"),
            "blocked": eligibility_reason(target, prefs) or _tool_gate_reason(target, available),
        }
    return result


def _tool_gate_reason(skill: dict, available) -> str:
    """Why tool gate drops ``skill`` ("" when it doesn't)."""
    if available is None:
        return ""
    missing = [t for t in (skill.get("requires_toolsets") or []) if t not in available]
    if missing:
        return "It needs tools that aren't available: " + ", ".join(missing) + "."
    any_of = skill.get("requires_any_toolsets") or []
    if any_of and not any(t in available for t in any_of):
        return "It needs one of these tools, none of which is available: " + ", ".join(any_of) + "."
    present = [t for t in (skill.get("fallback_for_toolsets") or []) if t in available]
    if present:
        return "It is a fallback, turned off while " + ", ".join(present) + " is available."
    return ""


_STOP_TOKENS = {"the", "and", "with", "for", "from", "using"}
MERGE_FIELDS = ("description", "category", "when_to_use", "tags", "procedure",
                "pitfalls", "verification", "requires_toolsets", "requires_any_toolsets",
                "fallback_for_toolsets", "platforms", "body_extra")


def skill_tokens(sk: dict) -> set:
    import re as _re
    text = " ".join([
        str(sk.get("name") or ""),
        str(sk.get("description") or ""),
        str(sk.get("when_to_use") or ""),
        " ".join(str(x) for x in (sk.get("procedure") or [])),
        " ".join(str(x) for x in (sk.get("tags") or [])),
    ]).lower()
    text = _re.sub(r"-\d+\b", "", text)
    return {t for t in _re.split(r"[^a-z0-9]+", text) if len(t) > 2 and t not in _STOP_TOKENS}


def base_name(name) -> str:
    import re as _re
    return _re.sub(r"-\d+$", "", str(name or ""))


def skill_similarity(a: dict, b: dict) -> float:
    A, B = skill_tokens(a), skill_tokens(b)
    if not A or not B:
        return 0.0
    return len(A & B) / max(1, len(A | B))


def similar_skills(draft: dict, skills: list, *, exclude: Optional[str] = None,
                   limit: int = 3) -> list:
    """Non-archived skills like ``draft``, best first."""
    from src.constants import SKILL_SIMILAR_THRESHOLD
    out = []
    draft_name = str(draft.get("name") or "")
    for sk in skills or []:
        name = sk.get("name") or ""
        if not name or name == exclude or sk.get("status") == "binned":
            continue
        score = skill_similarity(draft, sk)
        same_base = bool(draft_name) and base_name(draft_name) == base_name(name)
        if same_base or score >= SKILL_SIMILAR_THRESHOLD:
            out.append({"name": name, "description": sk.get("description") or "",
                        "status": sk.get("status") or "draft",
                        "score": round(1.0 if same_base else score, 2)})
    out.sort(key=lambda r: r["score"], reverse=True)
    return out[:limit]


def merged_fields(target: dict, other: dict, picks: dict) -> dict:
    """Fields for ``target`` after merge; ``picks[key]``: "target", "other", "both"."""
    out = {}
    for key in MERGE_FIELDS:
        choice = str((picks or {}).get(key) or "target")
        tv, ov = target.get(key), other.get(key)
        if choice == "other":
            out[key] = ov if ov is not None else ([] if isinstance(tv, list) else "")
        elif choice == "both" and isinstance(tv, list):
            seen = {str(x).strip().lower() for x in tv}
            merged = list(tv)
            for item in ov or []:
                k = str(item).strip().lower()
                if k and k not in seen:
                    merged.append(item)
                    seen.add(k)
            out[key] = merged
        else:
            out[key] = tv if tv is not None else ([] if isinstance(ov, list) else "")
    return out
