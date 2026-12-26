"""Question card form (ask_user arguments) and the answer text its asker reads.

Form: ``{title, layout, questions: [{id, question, kind, options?, about?, excerpt?, ...}]}``; one plain
``question`` (+ ``options``) is a one-question form. Answer text mirrors the web's ``formatAskAnswers``
(static/js/agent/askUserForm.js): ``Qn <question>: <answer> (note: ...)`` lines + an ``ask-answers`` JSON fence,
so the chat shows the lines and hides the JSON wherever the answer was given.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

ANSWER_FENCE = C.QUESTION_ANSWER_FENCE


class FormError(ValueError):
    """Unusable question form; the message tells the model why."""


def _line(value: Any) -> str:
    return " ".join(str("" if value is None else value).split())


def clean_about(raw: Any) -> Optional[Dict[str, str]]:
    """``{kind page | folder | term | area, label, path?}``; None when it names nothing."""
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "").strip().lower()
    path = " ".join(str(raw.get("path") or "").replace("\\", "/").split()).strip("/")[:C.LEAD_BRIEF_ITEM_CHARS]
    label = _line(raw.get("label") or (path.rsplit("/", 1)[-1] if path else ""))[:120]
    if kind not in C.QUESTION_ABOUT_KINDS:
        kind = "page" if path.lower().endswith(".md") else ("folder" if path else "term")
    if not (label or path):
        return None
    return {"kind": kind, "label": label or path, **({"path": path} if path else {})}


def _extras(raw: Dict[str, Any], q: Dict[str, Any]) -> Dict[str, Any]:
    about = clean_about(raw.get("about"))
    if about:
        q["about"] = about
    excerpt = str(raw.get("excerpt") or "").strip()
    if excerpt:
        q["excerpt"] = excerpt[:C.QUESTION_EXCERPT_CHARS]
    return q


def clean_form(args: Dict[str, Any]) -> Dict[str, Any]:
    """ask_user arguments -> form. ``questions`` (1-ASK_USER_MAX_QUESTIONS, each its own kind) or one ``question`` with optional
    ``options`` (none = free text); top-level ``about`` / ``excerpt`` belong to the first question."""
    from src.agent import ask_user_form
    if not isinstance(args, dict):
        raise FormError("ask_user needs an object with `question` or `questions`.")
    raw = args.get("questions")
    if raw in (None, []):
        text = str(args.get("question") or args.get("message") or "").strip()
        if not text:
            raise FormError("ask_user needs `question` (or a `questions` list).")
        opts = args.get("options") if isinstance(args.get("options"), list) else []
        multi = bool(args.get("multi") or args.get("multiSelect"))
        one: Dict[str, Any] = {"question": text, "id": "q1"}
        if opts:
            one.update(kind="multi" if multi else "single", options=opts)
        else:
            one["kind"] = "text"
        raw = [one]
        args = {**args, "questions": raw, "question": text}
    elif not isinstance(raw, list):
        raise FormError("`questions` must be a list.")
    try:
        form = ask_user_form.normalize_form(args, lenient=True)
    except ask_user_form.AskFormError as exc:
        raise FormError(f"{exc} Each entry of `questions` needs `question` and a `kind`; choice kinds need 2+ "
                        "`options`.")
    for i, q in enumerate(form["questions"]):
        src = raw[i] if i < len(raw) and isinstance(raw[i], dict) else {}
        _extras(src, q)
    if form["questions"]:
        first = form["questions"][0]
        if "about" not in first and clean_about(args.get("about")):
            first["about"] = clean_about(args.get("about"))
        if "excerpt" not in first and str(args.get("excerpt") or "").strip():
            first["excerpt"] = str(args.get("excerpt")).strip()[:C.QUESTION_EXCERPT_CHARS]
    return {"title": form["question"], "layout": form["layout"], "questions": form["questions"]}


def summary(form: Dict[str, Any]) -> str:
    """Questions as the model reads them in its tool result."""
    qs = form.get("questions") or []
    lines = [f"Q{i} [{q['id']}, {q['kind']}] {q['question']}" for i, q in enumerate(qs, 1)]
    return "\n".join(lines)


# ── answers ───────────────────────────────────────────────────────────────

def _empty(value: Any) -> bool:
    return value is None or value == "" or (isinstance(value, list) and not value)


def _num(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


def answer_text(q: Dict[str, Any], value: Any) -> str:
    """One answer as text (web ``answerText``)."""
    if _empty(value):
        return "(skipped)"
    if isinstance(value, list):
        if q.get("kind") == "rank":
            return ", ".join(f"{i}. {_line(v)}" for i, v in enumerate(value, 1))
        return ", ".join(_line(v) for v in value)
    if q.get("kind") == "number":
        return f"{_num(value)} {q['unit']}" if q.get("unit") else _num(value)
    if q.get("kind") == "datetime":
        return str(value).replace("T", " ")
    if isinstance(value, bool):
        return "true" if value else "false"
    return _line(value)


def _value(q: Dict[str, Any], raw: Any) -> Any:
    """A client's value, kept to plain text / numbers / lists of them."""
    if isinstance(raw, list):
        return [_line(v)[:500] for v in raw if not isinstance(v, (dict, list)) and _line(v)][:C.ASK_USER_MAX_LIST_OPTIONS]
    if isinstance(raw, bool) or raw is None:
        return None if raw is None else ("Yes" if raw else "No")
    if isinstance(raw, (int, float)) and q.get("kind") == "number":
        return raw
    text = str(raw).strip()[:C.QUESTION_ANSWER_CHARS]
    return text or None


def format_answers(form: Dict[str, Any], answers: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    """(text, rows) for ``answers`` {question id: {value, note} | value}; questions not given = skipped."""
    lines, rows = [], []
    for i, q in enumerate(form.get("questions") or [], 1):
        got = answers.get(q["id"]) if isinstance(answers, dict) else None
        if isinstance(got, dict):
            value, note = _value(q, got.get("value")), _line(got.get("note"))[:500]
        else:
            value, note = _value(q, got), ""
        lines.append(f"Q{i} {_line(q['question'])}: {answer_text(q, value)}" + (f" (note: {note})" if note else ""))
        row: Dict[str, Any] = {"id": q["id"], "question": q["question"], "kind": q["kind"], "value": value}
        if note:
            row["note"] = note
        rows.append(row)
    data = json.dumps({"answers": rows}, ensure_ascii=False, separators=(",", ":")).replace("`", "\\u0060")
    return "\n".join(lines) + f"\n\n```{ANSWER_FENCE}\n{data}\n```", rows


def parse_fenced(text: str) -> Optional[Dict[str, Any]]:
    """Answers of a card's own form message (lines + ``ask-answers`` fence) as {question id: {value, note}}."""
    import re
    m = re.search(r"```" + ANSWER_FENCE + r"[ \t]*\n([\s\S]*?)\n```", str(text or "").replace("\r\n", "\n"))
    if not m:
        return None
    try:
        rows = json.loads(m.group(1)).get("answers")
    except (ValueError, AttributeError):
        return None
    if not isinstance(rows, list):
        return None
    return {str(r["id"]): {"value": r.get("value"), "note": r.get("note") or ""}
            for r in rows if isinstance(r, dict) and r.get("id")}


def text_answers(form: Dict[str, Any], text: str) -> Dict[str, Any]:
    """A typed reply (chat composer, a plain answer box): the answer of a one-question card; with several
    questions it answers the first and the asker reads the whole reply."""
    qs = form.get("questions") or []
    return {qs[0]["id"]: {"value": text}} if qs else {}


def shown_rows(rows: List[Dict[str, Any]], form: Dict[str, Any]) -> List[Dict[str, str]]:
    """``question_answers`` metadata rows the chat's "Answered" block shows."""
    by_id = {q["id"]: q for q in form.get("questions") or []}
    out = []
    for r in rows:
        q = by_id.get(r.get("id")) or {"kind": r.get("kind")}
        value = r.get("value")
        out.append({"id": str(r.get("id") or ""), "question": _line(r.get("question"))[:300],
                    "answer": "" if _empty(value) else answer_text(q, value)
                    + (f" (note: {r['note']})" if r.get("note") else "")})
    return out
