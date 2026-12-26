"""Questions in messages: ``send_user`` ``questions`` (ask_user's question items, src/agent/ask_user_form.py,
plus kind ``checklist``), the user's answers, and the answers as text for the agent.

Checklist: ``entries`` [{label, ref?}], each answered done / not_done / snooze (with a date) + an optional note. ``ref``
is an id the agent already has (task id, ``oi:...``, plan step, any id); stored as given, never read from text.
Answer rows (the same shape as the ask_user form's ``ask-answers`` rows): {id, question, kind, value, note?}; a
checklist's value is the answered entries [{id, label, ref, state, date?, note?}].
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from src.agent.ask_user_form import AskFormError, CHOICE_KINDS, normalize_question

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}$")
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
_TEXT_MAX = 2000


class QuestionError(ValueError):
    pass


def _t(value, limit: int = 500) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def _example() -> str:
    return ('e.g. [{"kind": "checklist", "question": "Anything left from today?", "entries": '
            '[{"label": "Call the plumber", "ref": "<task id>"}]}, {"question": "Gym tomorrow?", "kind": "yes_no"}]')


def _checklist(raw: dict, n: int, used: set) -> Dict[str, Any]:
    from src.agent.ask_user_form import _question_id
    from src import constants as c
    title = _t(raw.get("question") or raw.get("title") or raw.get("text"))
    if not title:
        raise QuestionError(f"question {n} (checklist) has no `question` text (its title).")
    entries_raw = raw.get("entries") if raw.get("entries") is not None else raw.get("items")
    if not isinstance(entries_raw, list) or not entries_raw:
        raise QuestionError(f"question {n} (checklist) needs `entries`: [{{\"label\": ..., \"ref\": ...}}].")
    if len(entries_raw) > c.MESSAGE_CHECKLIST_MAX_ENTRIES:
        raise QuestionError(f"question {n} (checklist) has {len(entries_raw)} entries; at most "
                            f"{c.MESSAGE_CHECKLIST_MAX_ENTRIES}. Split it over two checklists or messages.")
    entries, ids = [], set()
    for i, e in enumerate(entries_raw, 1):
        if isinstance(e, str):
            e = {"label": e}
        if not isinstance(e, dict) or not _t(e.get("label") or e.get("text")):
            raise QuestionError(f"question {n} (checklist) entry {i} needs a `label`.")
        ref = e.get("ref")
        if ref is not None and not isinstance(ref, (str, int)):
            raise QuestionError(f"question {n} entry {i}: `ref` must be an id string (task id, oi:..., any id).")
        ref = _t(ref, c.MESSAGE_QUESTION_REF_CHARS)
        eid = f"e{i}"
        ids.add(eid)
        entry = {"id": eid, "label": _t(e.get("label") or e.get("text"), 300)}
        if ref:
            entry["ref"] = ref
        entries.append(entry)
    return {"id": _question_id(raw.get("id"), n, used), "question": title, "kind": c.MESSAGE_CHECKLIST_KIND,
            "required": False, "allow_note": False, "entries": entries}


def normalize(raw: Any) -> List[Dict[str, Any]]:
    """``questions`` -> clean list ([] when none). Raises QuestionError naming the item and the fix."""
    from src import constants as c
    if raw in (None, "", []):
        return []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise QuestionError("questions must be a list of question objects, " + _example())
    if len(raw) > c.ASK_USER_MAX_QUESTIONS:
        raise QuestionError(f"questions has {len(raw)} items; one message asks at most {c.ASK_USER_MAX_QUESTIONS}.")
    out, used = [], set()
    kinds = ", ".join(c.ASK_USER_KINDS + (c.MESSAGE_CHECKLIST_KIND,))
    for n, item in enumerate(raw, 1):
        kind = str((item or {}).get("kind") or "").strip().lower() if isinstance(item, dict) else ""
        if kind == c.MESSAGE_CHECKLIST_KIND or (isinstance(item, dict) and not kind and item.get("entries")):
            out.append(_checklist(item, n, used))
            continue
        if kind == "schedule":
            raise QuestionError(f"question {n}: kind schedule is for ask_user; use text or date here. Kinds: {kinds}.")
        try:
            out.append(normalize_question(item, n, used))
        except AskFormError as exc:
            raise QuestionError(f"{exc} Kinds: {kinds}; " + _example()) from exc
    return out


def count(questions: Any) -> int:
    return len([q for q in questions or [] if isinstance(q, dict)])


def model_note(questions: List[Dict[str, Any]]) -> str:
    if not questions:
        return ""
    return (f" Asked {len(questions)} question{'s' if len(questions) != 1 else ''}: the answers come back to you "
            "as the user's reply.")


def _value(q: dict, value: Any, n: int):
    """One answer value for question ``q`` (None = no answer). Raises QuestionError."""
    from src import constants as c
    kind = q.get("kind")
    if value in (None, "", []):
        return None
    if kind == c.MESSAGE_CHECKLIST_KIND:
        if not isinstance(value, list):
            raise QuestionError(f"Q{n}: a checklist answer is a list of entries.")
        entries = {e["id"]: e for e in q.get("entries") or []}
        out, seen = [], set()
        for a in value:
            if not isinstance(a, dict) or a.get("id") not in entries or a["id"] in seen:
                raise QuestionError(f"Q{n}: unknown or repeated checklist entry.")
            state = str(a.get("state") or "")
            if state not in c.MESSAGE_CHECKLIST_STATES:
                raise QuestionError(f"Q{n}: entry state must be one of {', '.join(c.MESSAGE_CHECKLIST_STATES)}.")
            e = entries[a["id"]]
            row = {"id": e["id"], "label": e["label"], "state": state}
            if e.get("ref"):
                row["ref"] = e["ref"]
            if state == "snooze":
                date = str(a.get("date") or "")
                if not _DATE_RE.match(date):
                    raise QuestionError(f"Q{n}: “{e['label']}”: pick the date to snooze to.")
                row["date"] = date
            note = _t(a.get("note"), _TEXT_MAX)
            if note:
                row["note"] = note
            seen.add(e["id"])
            out.append(row)
        return out or None
    if kind in ("multi", "rank") or (kind == "cards" and q.get("multi")):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise QuestionError(f"Q{n}: a list of choices.")
        return [_t(v, 200) for v in value if _t(v, 200)] or None
    if kind == "number":
        if isinstance(value, bool):
            raise QuestionError(f"Q{n}: a number.")
        try:
            num = float(value)
        except (TypeError, ValueError):
            raise QuestionError(f"Q{n}: a number.")
        if (q.get("min") is not None and num < q["min"]) or (q.get("max") is not None and num > q["max"]):
            raise QuestionError(f"Q{n}: out of range.")
        return int(num) if num.is_integer() else num
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise QuestionError(f"Q{n}: a text answer.")
    text = _t(value, _TEXT_MAX)
    fmt = {"date": _DATE_RE, "time": _TIME_RE, "datetime": _DATETIME_RE}.get(kind)
    if fmt and not fmt.match(text):
        raise QuestionError(f"Q{n}: not a valid {kind}.")
    if kind == "yes_no" and text not in ("Yes", "No"):
        raise QuestionError(f"Q{n}: Yes or No.")
    if kind in ("dropdown", "cards") and text not in {o["label"] for o in q.get("options") or []}:
        raise QuestionError(f"Q{n}: pick one of the choices.")
    return text


def clean_answers(questions: List[Dict[str, Any]], rows: Any) -> List[Dict[str, Any]]:
    """Submitted rows -> stored rows, one per question in order. Raises QuestionError (shown to the user)."""
    if not isinstance(rows, list):
        raise QuestionError("answers must be a list.")
    by_id = {}
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("id"), str):
            raise QuestionError("Each answer needs the question's id.")
        by_id[r["id"]] = r
    known = {q["id"] for q in questions}
    extra = [k for k in by_id if k not in known]
    if extra:
        raise QuestionError(f"Unknown question {extra[0]!r}.")
    out = []
    for n, q in enumerate(questions, 1):
        r = by_id.get(q["id"]) or {}
        value = _value(q, r.get("value"), n)
        if value is None and q.get("required", True):
            raise QuestionError(f"Answer Q{n} first: {q['question']}")
        row = {"id": q["id"], "question": q["question"], "kind": q["kind"], "value": value}
        note = _t(r.get("note"), _TEXT_MAX)
        if note:
            row["note"] = note
        out.append(row)
    return out


_STATE_WORDS = {"done": "done", "not_done": "not done"}


def _entry_line(a: dict) -> str:
    what = f"snooze to {a['date']}" if a["state"] == "snooze" else _STATE_WORDS[a["state"]]
    ref = f" [ref {a['ref']}]" if a.get("ref") else ""
    note = f" (note: {a['note']})" if a.get("note") else ""
    return f"  - {a['label']}{ref}: {what}{note}"


def answers_text(questions: List[Dict[str, Any]], rows: List[Dict[str, Any]]) -> str:
    """The answers as the agent reads them: one line per question, checklist entries with their refs."""
    from src import constants as c
    by_id = {r["id"]: r for r in rows}
    lines = ["The user answered the questions in your message:"]
    for n, q in enumerate(questions, 1):
        r = by_id.get(q["id"]) or {}
        v = r.get("value")
        note = f" (note: {r['note']})" if r.get("note") else ""
        if q["kind"] == c.MESSAGE_CHECKLIST_KIND:
            lines.append(f"Q{n} {q['question']} (checklist){note}:")
            answered = {a["id"]: a for a in v or []}
            for e in q.get("entries") or []:
                a = answered.get(e["id"])
                if a:
                    lines.append(_entry_line(a))
                else:
                    ref = f" [ref {e['ref']}]" if e.get("ref") else ""
                    lines.append(f"  - {e['label']}{ref}: no answer")
            continue
        shown = ", ".join(map(str, v)) if isinstance(v, list) else ("(skipped)" if v is None else str(v))
        lines.append(f"Q{n} {q['question']}: {shown}{note}")
    lines.append("Apply them with your normal tools (refs are the ids you gave: tick, snooze or note the items; "
                 "nothing for entries with no answer), then confirm briefly with send_user.")
    text = "\n".join(lines)
    return text[:c.MESSAGE_ANSWER_TEXT_MAX_CHARS]


def summary(rows: List[Dict[str, Any]]) -> str:
    """Short count for a notification / list row."""
    done = sum(1 for r in rows for a in (r.get("value") if isinstance(r.get("value"), list) else [])
               if isinstance(a, dict) and a.get("state") == "done")
    return f"{len(rows)} answered" + (f", {done} done" if done else "")
