"""``questions`` form of ``ask_user``."""
from __future__ import annotations

import re

from src.constants import (
    ASK_USER_KINDS,
    ASK_USER_LAYOUTS,
    ASK_USER_MAX_LIST_OPTIONS,
    ASK_USER_MAX_OPTIONS,
    ASK_USER_MAX_QUESTIONS,
)

CHOICE_KINDS = frozenset({"single", "multi", "dropdown", "rank", "cards"})
_LIST_KINDS = frozenset({"dropdown", "rank"})
_KIND_ALIASES = {
    "choice": "single", "radio": "single", "chips": "single", "select": "dropdown",
    "checkbox": "multi", "multiple": "multi", "yesno": "yes_no", "boolean": "yes_no",
    "bool": "yes_no", "free_text": "text", "textarea": "text", "ranked": "rank",
    "order": "rank", "card": "cards", "integer": "number", "date_time": "datetime",
}
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}$")
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
_FORMAT_RE = {"date": _DATE_RE, "time": _TIME_RE, "datetime": _DATETIME_RE}
_TEXT_MAX = 500
_PREVIEW_MAX = 600


class AskFormError(ValueError):
    """Unusable ``questions`` form; message tells model why."""


def _text(value, limit: int = _TEXT_MAX) -> str:
    return str(value if value is not None else "").strip()[:limit]


def _number(value):
    if isinstance(value, bool) or value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num or num in (float("inf"), float("-inf")):
        return None
    return int(num) if num.is_integer() else num


def _bool(value, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "0", "no", "off", "")
    return bool(value)


def _options(raw, n: int, kind: str) -> list[dict]:
    out, seen = [], set()
    for opt in raw if isinstance(raw, list) else []:
        if isinstance(opt, dict):
            label = _text(opt.get("label"), 120)
            item = {"label": label, "description": _text(opt.get("description"), 300)}
            preview = _text(opt.get("preview"), _PREVIEW_MAX)
            if preview:
                item["preview"] = preview
            if opt.get("act") is True or str(opt.get("act")).strip().lower() == "true":
                item["act"] = True
        elif isinstance(opt, (str, int, float)) and not isinstance(opt, bool):
            label = _text(opt, 120)
            item = {"label": label, "description": ""}
        else:
            continue
        if label and label.lower() not in seen:
            seen.add(label.lower())
            out.append(item)
    cap = ASK_USER_MAX_LIST_OPTIONS if kind in _LIST_KINDS else ASK_USER_MAX_OPTIONS
    if len(out) < 2:
        raise AskFormError(f"question {n} ({kind}) needs at least 2 `options`.")
    return out[:cap]


def _question_id(raw, n: int, used: set) -> str:
    base = re.sub(r"[^a-z0-9_-]+", "_", _text(raw, 40).lower()).strip("_") or f"q{n}"
    qid, i = base, 2
    while qid in used:
        qid, i = f"{base}_{i}", i + 1
    used.add(qid)
    return qid


def _default(kind: str, raw, q: dict):
    """Preselectable default, or None when it doesn't fit kind."""
    if raw is None or raw == "":
        return None
    labels = [o["label"] for o in q.get("options", [])]
    by_lower = {label.lower(): label for label in labels}
    if kind in ("single", "dropdown", "cards") and not q.get("multi"):
        return by_lower.get(_text(raw, 120).lower())
    if kind in ("multi", "cards", "rank"):
        items = raw if isinstance(raw, list) else str(raw).split("|")
        picked = [by_lower[_text(v, 120).lower()] for v in items if _text(v, 120).lower() in by_lower]
        if kind == "rank":
            picked = list(dict.fromkeys(picked))
            picked += [label for label in labels if label not in picked]
        return list(dict.fromkeys(picked)) or None
    if kind == "yes_no":
        if isinstance(raw, bool):
            return "Yes" if raw else "No"
        word = _text(raw, 10).lower()
        return {"yes": "Yes", "true": "Yes", "no": "No", "false": "No"}.get(word)
    if kind == "number":
        num = _number(raw)
        if num is None:
            return None
        if q.get("min") is not None and num < q["min"]:
            return None
        if q.get("max") is not None and num > q["max"]:
            return None
        return num
    if kind in _FORMAT_RE:
        value = _text(raw, 20)
        if kind == "datetime":
            value = value.replace(" ", "T")[:16]
        return value if _FORMAT_RE[kind].match(value) else None
    return _text(raw, 2000) or None


def normalize_question(raw, n: int, used: set, *, lenient: bool = False) -> dict:
    if isinstance(raw, str):
        raw = {"question": raw, "kind": "text"}
    if not isinstance(raw, dict):
        raise AskFormError(f"question {n} must be an object with a `question`.")
    text = _text(raw.get("question") or raw.get("text") or raw.get("label"))
    if not text:
        raise AskFormError(f"question {n} has no `question` text.")
    has_options = isinstance(raw.get("options"), list) and len(raw["options"]) > 0
    kind = _text(raw.get("kind") or raw.get("type"), 20).lower().replace("-", "_")
    kind = _KIND_ALIASES.get(kind, kind)
    if not kind:
        kind = ("multi" if raw.get("multi") else "single") if has_options else "text"
    if kind not in ASK_USER_KINDS:
        raise AskFormError(f"question {n} has unknown kind '{kind}'; use one of: {', '.join(ASK_USER_KINDS)}.")
    if lenient and kind in CHOICE_KINDS:
        usable = {(_text(o.get("label"), 120) if isinstance(o, dict) else _text(o, 120)).lower()
                  for o in (raw.get("options") if isinstance(raw.get("options"), list) else [])
                  if (isinstance(o, dict) or (isinstance(o, (str, int, float)) and not isinstance(o, bool)))}
        usable.discard("")
        if len(usable) < 2:
            only = next((o for o in raw.get("options") or []
                         if (o.get("label") if isinstance(o, dict) else o) not in (None, "")), None)
            label = _text(only.get("label") if isinstance(only, dict) else only, 120) if only is not None else ""
            raw = {**raw, "kind": "text", "options": None,
                   "default": raw.get("default") or label or None}
            kind = "text"
    q = {"id": _question_id(raw.get("id"), n, used), "question": text, "kind": kind,
         "required": _bool(raw.get("required"), True), "allow_note": _bool(raw.get("allow_note"), True)}
    if kind in CHOICE_KINDS:
        q["options"] = _options(raw.get("options"), n, kind)
    if kind == "cards" and raw.get("multi"):
        q["multi"] = True
    if kind == "number":
        lo, hi = _number(raw.get("min")), _number(raw.get("max"))
        if lo is not None and hi is not None and lo > hi:
            raise AskFormError(f"question {n}: `min` is larger than `max`.")
        step = _number(raw.get("step"))
        q.update({k: v for k, v in (("min", lo), ("max", hi), ("step", step)) if v is not None})
        unit = _text(raw.get("unit"), 20)
        if unit:
            q["unit"] = unit
    placeholder = _text(raw.get("placeholder"), 120)
    if placeholder and kind in ("text", "number", "dropdown"):
        q["placeholder"] = placeholder
    default = _default(kind, raw.get("default"), q)
    if default is not None:
        q["default"] = default
    return q


def normalize_form(parsed: dict, *, lenient: bool = False) -> dict:
    """``ask_user`` payload for ``questions`` call. Raises AskFormError."""
    raw = parsed.get("questions")
    if not isinstance(raw, list) or not raw:
        raise AskFormError("`questions` must be a non-empty list.")
    if len(raw) > ASK_USER_MAX_QUESTIONS:
        raise AskFormError(f"At most {ASK_USER_MAX_QUESTIONS} questions on one card (got {len(raw)}); ask the "
                           "rest on another card.")
    used: set = set()
    questions = [normalize_question(item, i + 1, used, lenient=lenient) for i, item in enumerate(raw)]
    layout = _text(parsed.get("layout"), 10).lower()
    if layout not in ASK_USER_LAYOUTS:
        layout = "steps" if len(questions) > 3 else "stack"
    title = _text(parsed.get("title") or parsed.get("question"))
    if not title:
        title = questions[0]["question"] if len(questions) == 1 else "A few questions"
    return {"question": title, "questions": questions, "layout": layout,
            "options": [], "multi": False}


def summary_for_model(payload: dict) -> str:
    """Tool result model reads while waiting for answers."""
    lines = [f"Asked the user {len(payload['questions'])} question(s) ({payload['layout']}):"]
    for i, q in enumerate(payload["questions"], 1):
        lines.append(f"Q{i} [{q['id']}, {q['kind']}] {q['question']}")
    lines.append("Awaiting their answers; they arrive as the next message, one line per question plus JSON.")
    return "\n".join(lines)
