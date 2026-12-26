"""Automation starter catalogue."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any, Dict, List, Optional

from src.constants import AUTOMATION_STARTERS_FILE

_PLACEHOLDER_RE = re.compile(r"\{\{|\}\}|\{([a-z][a-z0-9_]*)\}")
PREFILL_KEYS = frozenset({
    "name", "prompt", "params", "automation_type", "action_name", "trigger_type", "trigger_event", "trigger_count",
    "schedule", "tools", "deliver", "save_to", "change_check", "event_filter", "research_spec", "use_memory",
    "keep_runs",
    "category",
    "trigger_window", "trigger_offset", "trigger_expect",
    "trigger_folder",
    "reply_note", "gather_context",
    "since_viewed",
    "overnight",
    "output_checks", "no_repeats", "tool_names", "outside_tools",
})
AUTOMATION_TYPES = ("llm", "research", "action")
TRIGGER_TYPES = ("schedule", "event", "webhook")


@lru_cache(maxsize=1)
def _load() -> Dict[str, Any]:
    with open(AUTOMATION_STARTERS_FILE, encoding="utf-8") as fh:
        data = json.load(fh)
    starters = list(data.get("starters") or [])
    from src.automations.category import DEFAULT_CATEGORY, STARTER_CATEGORY
    for s in starters:
        s["list_category"] = STARTER_CATEGORY.get(s.get("category"), DEFAULT_CATEGORY)
    return {"categories": list(data.get("categories") or []), "starters": starters}


def catalogue() -> Dict[str, Any]:
    """Categories and starters as gallery shows them."""
    data = _load()
    return {"categories": data["categories"], "starters": data["starters"]}


def get(starter_id: str) -> Optional[Dict[str, Any]]:
    for starter in _load()["starters"]:
        if starter.get("id") == starter_id:
            return starter
    return None


def placeholders(value: Any) -> List[str]:
    """``{id}`` names used in a prefill value."""
    found: List[str] = []
    if isinstance(value, str):
        found.extend(m.group(1) for m in _PLACEHOLDER_RE.finditer(value) if m.group(1))
    elif isinstance(value, dict):
        for v in value.values():
            found.extend(placeholders(v))
    elif isinstance(value, list):
        for v in value:
            found.extend(placeholders(v))
    return found


def _answer_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        return ", ".join(_answer_text(v) for v in value)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$", text):
        text = text.replace("T", " ")
    return text


def _fill(value: Any, answers: Dict[str, str]) -> Any:
    if isinstance(value, str):
        return _PLACEHOLDER_RE.sub(
            lambda m: "{" if m.group(0) == "{{" else "}" if m.group(0) == "}}" else answers.get(m.group(1), ""),
            value)
    if isinstance(value, dict):
        out = {k: _fill(v, answers) for k, v in value.items()}
        return {k: v for k, v in out.items() if v not in ("", None)}
    if isinstance(value, list):
        # An object that lost a key to an unanswered optional answer drops out (filter condition)
        out = []
        for v in value:
            filled = _fill(v, answers)
            if isinstance(v, dict) and isinstance(filled, dict) and len(filled) < len(v):
                continue
            out.append(filled)
        return out
    return value


def resolve(starter_id: str, answers: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Starter prefill with answers filled. None for unknown starter."""
    starter = get(starter_id)
    if starter is None:
        return None
    given = answers if isinstance(answers, dict) else {}
    values: Dict[str, str] = {}
    for q in starter.get("questions") or []:
        raw = given.get(q["id"])
        if raw is None or raw == "" or raw == []:
            raw = q.get("default")
        values[q["id"]] = _answer_text(raw)
    prefill = _fill(dict(starter.get("prefill") or {}), values)
    if starter.get("list_category"):
        prefill.setdefault("category", starter["list_category"])
    if "params" in prefill:
        prefill["prompt"] = json.dumps(prefill.pop("params") or {}, separators=(",", ":"), ensure_ascii=False)
    return prefill


def tool_args(prefill: Dict[str, Any]) -> Dict[str, Any]:
    """Stored-field create args (``action`` create) for resolved prefill."""
    args = {"action": "create"}
    args.update({k: v for k, v in prefill.items() if k in PREFILL_KEYS and k != "params"})
    if args.get("trigger_type") == "event" and not args.get("trigger_count"):
        args["trigger_count"] = 1
    return args


def validate() -> List[str]:
    """Catalogue problems ([] when sound); for tests."""
    from src.agent import ask_user_form
    problems: List[str] = []
    data = _load()
    cat_ids = [c.get("id") for c in data["categories"]]
    if len(set(cat_ids)) != len(cat_ids):
        problems.append("duplicate category ids")
    from src.automations.category import STARTER_CATEGORY
    for cid in cat_ids:
        if cid not in STARTER_CATEGORY:
            problems.append(f"category {cid} is not an automation category")
    seen = set()
    for s in data["starters"]:
        sid = s.get("id") or "?"
        if sid in seen:
            problems.append(f"{sid}: duplicate id")
        seen.add(sid)
        for key in ("category", "title", "description", "prefill"):
            if not s.get(key):
                problems.append(f"{sid}: missing {key}")
        if s.get("category") not in cat_ids:
            problems.append(f"{sid}: unknown category {s.get('category')}")
        prefill = s.get("prefill") or {}
        unknown = set(prefill) - PREFILL_KEYS
        if unknown:
            problems.append(f"{sid}: unknown prefill keys {sorted(unknown)}")
        if prefill.get("automation_type") not in AUTOMATION_TYPES:
            problems.append(f"{sid}: automation_type must be one of {AUTOMATION_TYPES}")
        if prefill.get("trigger_type") not in TRIGGER_TYPES:
            problems.append(f"{sid}: trigger_type must be one of {TRIGGER_TYPES}")
        if prefill.get("automation_type") == "action" and not prefill.get("action_name"):
            problems.append(f"{sid}: an action starter needs action_name")
        if prefill.get("automation_type") != "action" and not prefill.get("prompt"):
            problems.append(f"{sid}: needs a prompt")
        if not prefill.get("name"):
            problems.append(f"{sid}: needs a name")
        used: set = set()
        qids = []
        for n, q in enumerate(s.get("questions") or [], 1):
            try:
                ask_user_form.normalize_question(q, n, used)
            except ask_user_form.AskFormError as exc:
                problems.append(f"{sid}: {exc}")
            qids.append(q.get("id"))
        for name in placeholders(prefill):
            if name not in qids:
                problems.append(f"{sid}: placeholder {{{name}}} has no question")
    return problems
