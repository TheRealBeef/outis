"""A whole project in one go (``manage_project`` create / update_card, New project route).

- ``check(owner, spec) -> spec``: everything checkable is refused before anything is made.
- ``make(owner, spec, session_id=, by=)``: project + card + tags + sections + Goals / Notes; a failed part removes
  the project again (``drop_new``).
- ``card(owner, pid, fields)``: change card fields -> one undo step per field (``undo_card``).
- ``move_chats(owner, pid, ids, out=)``: chats into / out of a project.
- ``undo_create`` / ``undo_card`` / ``undo_chat`` / ``undo_section``: called by ``src/data/bulk_tidy._INTERNAL_UNDO``; raise when
  the value changed since.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.projects import code as project_code, log_book, marks, nav, record, sections as project_sections, spot, store as projects

logger = logging.getLogger(__name__)

_ERRORS = (project_code.CodeError, nav.NavError, project_sections.SectionError, spot.SpotError)
_SUMMARY = {"summary": "tldr", "size": "size", "size_reason": "size_reason"}
_MARKS = ("progress", "waiting", "priority", "picture")


def _fail(exc: Exception) -> projects.ProjectError:
    return projects.ProjectError(str(exc), getattr(exc, "status", 400))


def drop_new(owner: Optional[str], pid: str, *, sid: str = "", keep_folder: bool = False) -> None:
    """A half-made project goes: its chat leaves, its wiki folder (unless it was there before) to the wiki
    Trash, the record is purged."""
    try:
        if sid:
            projects.remove_chat(owner, pid, sid)
    except Exception:
        logger.warning("New project %s: chat %s not released", pid, sid, exc_info=True)
    try:
        projects.delete_project(owner, pid, wiki="keep" if keep_folder else "delete")
        projects.trash_purge(owner, pid)
    except Exception:
        logger.warning("New project %s not removed after a failed create", pid, exc_info=True)


def _free_name(owner: Optional[str], name: Any, *, but: str = "") -> str:
    """Clean name; refused while another live project has it."""
    name = projects._clean_name(name)
    twin = next((p for p in projects.named(owner, name) if p["id"] != but), None)
    if twin:
        raise projects.ProjectError(f"there is a project {twin['name']!r} already (id {twin['id']}, {twin['status']}): "
                                    "change that one, or give another name", 409)
    return name


def _stage(value: Any) -> str:
    stage = str(value or "").strip().lower()
    if stage not in C.PROJECT_STAGES:
        raise projects.ProjectError(f"stage: one of {', '.join(C.PROJECT_STAGES)}.")
    return stage


def _summary_words(fields: Dict[str, Any]) -> Dict[str, str]:
    """Card words checked (nothing saved)."""
    words = {key: str(fields[k]) for k, key in _SUMMARY.items() if fields.get(k) is not None}
    if words:
        project_code._summary(words, {}, "agent")
    return words


def _section_calls(data: Any) -> List[Tuple[str, Dict[str, Any]]]:
    """``{"build": {"budget": 50, "parts": [...]}}`` -> ``update_section`` calls (fields, then each table)."""
    if data in (None, {}):
        return []
    if not isinstance(data, dict):
        raise projects.ProjectError("sections is an object, e.g. {\"place\": {\"dates\": {\"target\": \"2027-03-01\"}}}.")
    out: List[Tuple[str, Dict[str, Any]]] = []
    for sec, values in data.items():
        sec = str(sec).strip().lower()
        if sec not in project_sections.DATA_SECTIONS or not isinstance(values, dict):
            raise projects.ProjectError(f"sections: {', '.join(project_sections.DATA_SECTIONS)}, each an object.")
        tables = project_sections.TABLES[sec]
        fields = {k: v for k, v in values.items() if k not in tables}
        if fields:
            out.append((sec, {"fields": fields}))
        out += [(sec, {"table": t, "rows": values[t]}) for t in tables if values.get(t)]
    return out


def _place_note(owner: Optional[str], fields: Dict[str, Any], name: str = "") -> str:
    """What the agent should know about the place it chose: the category is new, or (``name``, a new project) an
    ordinary folder of that name sits elsewhere. Never a refusal."""
    if not spot._on() or fields.get("folder"):
        return ""
    cat = spot._clean_category(fields["category"]) if fields.get("category") else ""
    notes = []
    if cat and cat.casefold() != C.PROJECT_DEFAULT_CATEGORY.casefold() and not spot.existing_folder(owner, cat):
        notes.append(f"{cat}/ is a new wiki folder")
    if name:
        here = f"{cat or C.PROJECT_DEFAULT_CATEGORY}/{name}".casefold()
        twins = [t for t in spot.folders_named(owner, name) if t.casefold() != here]
        if twins:
            notes.append(f"the wiki also has {' and '.join(t + '/' for t in twins)}: if that is this project, "
                         "update_card folder = it joins them")
    return "; ".join(notes)


def check(owner: Optional[str], spec: Dict[str, Any]) -> Dict[str, Any]:
    """``spec`` cleaned (name, goals, notes, category | folder, summary, size, size_reason, stage, tags, template |
    on, sections); ProjectError before anything is made."""
    out = {k: spec.get(k) for k in ("goals", "notes")}
    out["name"] = _free_name(owner, spec.get("name"))
    try:
        if spec.get("folder") and spec.get("category"):
            raise projects.ProjectError("category or folder, not both (folder = an existing wiki folder that becomes "
                                        "the project's).")
        out["category"] = spot._clean_category(spec["category"]) if spec.get("category") else None
        out["folder"] = spot.check_folder(owner, "", spec["folder"]) if spec.get("folder") else None
        out["place_note"] = _place_note(owner, spec, out["name"])
        out["words"] = _summary_words(spec)
        out["stage"] = _stage(spec["stage"]) if spec.get("stage") else None
        out["tags"] = nav.clean_tags(spec["tags"]) if spec.get("tags") else None
        out["marked"] = _marked(owner, {k: spec.get(k) for k in ("waiting_on", "waiting_since", "priority", "target", "picture") if spec.get(k)}, {})
        template = str(spec.get("template") or "").strip().lower()
        if template and template not in C.PROJECT_SECTION_TEMPLATES:
            raise projects.ProjectError(f"template: one of {', '.join(C.PROJECT_SECTION_TEMPLATES)}.")
        on = project_sections._on(spec["on"]) if spec.get("on") is not None else \
            list(C.PROJECT_SECTION_TEMPLATES[template]) if template else None
        out["calls"] = _section_calls(spec.get("sections"))
        out["on"] = on
    except _ERRORS as exc:
        raise _fail(exc)
    return out


def make(owner: Optional[str], spec: Dict[str, Any], *, session_id: Optional[str] = None,
         by: str = "agent") -> Dict[str, Any]:
    """``check``ed spec -> the project's dict; nothing is left behind on failure."""
    pid = projects.create(owner, spec["name"], category=spec["category"], folder=spec["folder"])["id"]
    try:
        if spec["words"]:
            project_code.set_summary(owner, pid, by=by, **spec["words"])
        if spec["stage"]:
            projects.update(owner, pid, stage=spec["stage"])
        if spec["tags"]:
            nav.set_tags(owner, pid, spec["tags"])
        if spec["on"] is not None:
            project_sections.set_sections(owner, pid, spec["on"])
        if spec["marked"]:
            projects.update(owner, pid, **spec["marked"])
        for sec, call in spec["calls"]:
            project_sections.update_section(owner, pid, sec, by=by, **call)
        text = {k: str(spec[k]).strip() for k in ("goals", "notes") if str(spec.get(k) or "").strip()}
        if text:
            projects.write_state(owner, pid, source=by, session_id=session_id, **text)
        return projects.get(owner, pid, detail=False)
    except BaseException as exc:
        drop_new(owner, pid, keep_folder=bool(spec["folder"]))
        raise (_fail(exc) if isinstance(exc, _ERRORS) else exc)


def undo_create(owner, *, project_id: str, keep_folder: bool = False) -> None:
    """Undo of a create: to the Trash with its wiki folder (a folder it took over stays); restorable."""
    projects.delete_project(owner, project_id, wiki="keep" if keep_folder else "delete")


# ── card ──────────────────────────────────────────────────────────────────

def _card_now(owner, pid: str) -> Dict[str, Any]:
    row = projects.get(owner, pid, detail=False)
    return {"name": row["name"], "stage": row["stage"], "category": row["category"], 
            **{k: row[k] for k in _MARKS}, "target": row["target"],
            "tags": list((row.get("nav") or {}).get("tags") or []),
            "summary": project_code.get_code(owner, pid)["summary"]}


def _marked(owner: Optional[str], fields: Dict[str, Any], now: Dict[str, Any]) -> Dict[str, Any]:
    """The agent's marks and target date checked -> ``projects.update`` arguments."""
    got: Dict[str, Any] = {}
    if fields.get("waiting_on") is not None or fields.get("waiting_since"):
        was = now.get("waiting")
        text = fields["waiting_on"] if fields.get("waiting_on") is not None else (was or {}).get("text")
        if not text and fields.get("waiting_since"):
            raise projects.ProjectError("waiting_since needs waiting_on: what the project waits on.")
        got["waiting"] = marks.waiting(text, fields.get("waiting_since"), by="agent", now=was)
    if fields.get("priority") is not None:
        got["priority"] = marks.priority(fields["priority"])
    if fields.get("picture") is not None:
        got["picture"] = marks.picture(owner, fields["picture"])
    out: Dict[str, Any] = {"marks": got} if got else {}
    if fields.get("target") is not None:
        out["target"] = project_sections._day(fields["target"], "Target date")
    return out


def _progressed(fields: Dict[str, Any]) -> bool:
    return bool(str(fields.get("progress") or "").strip() or fields.get("progress_on"))


def _words_of(summary: Dict[str, Any]) -> Dict[str, str]:
    return {k: str((summary or {}).get(k) or "") for k in _SUMMARY.values()}


def card(owner: Optional[str], pid: str, fields: Dict[str, Any], *,
         session_id: Optional[str] = None) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Change the given ``PROJECT_CARD_FIELDS`` -> (card now, undo steps)."""
    projects.active_row_for_write(owner, pid)
    before = _card_now(owner, pid)
    try:
        words = _summary_words(fields)
        place: Dict[str, Any] = {}
        place_note = ""
        if fields.get("name") is not None:
            place["name"] = _free_name(owner, fields["name"], but=pid)
        if fields.get("stage") is not None:
            place["stage"] = _stage(fields["stage"])
        if fields.get("folder") and fields.get("category") is not None:
            raise projects.ProjectError("category or folder, not both.")
        if fields.get("category") is not None:
            place_note = _place_note(owner, fields)
            place["category"] = spot._clean_category(fields["category"])
        if fields.get("folder"):
            place["folder"] = spot.check_folder(owner, pid, fields["folder"])
        place.update(_marked(owner, fields, before))
        if _progressed(fields):
            marks.progress(fields.get("progress"), fields.get("progress_on"), by="agent")
        tags = nav.clean_tags(fields["tags"]) if fields.get("tags") is not None else None
        if words:
            project_code.set_summary(owner, pid, by="agent", **words)
        if tags is not None:
            nav.set_tags(owner, pid, tags)
        if "name" in place and ("folder" in place or "category" in place):
            projects.update(owner, pid, name=place.pop("name"))
        moved = (projects.update(owner, pid, **place).get("moved") or {}) if place else {}
    except _ERRORS as exc:
        raise _fail(exc)
    now = _card_now(owner, pid)
    noted = record.note(owner, pid, fields.get("progress"), kind=C.PROJECT_LOG_PROGRESS, on=fields.get("progress_on"),
                        session_id=session_id) if _progressed(fields) else None
    taken = log_book.take_back(owner, pid, by="agent", session_id=session_id) \
        if fields.get("progress") is not None and not _progressed(fields) else None
    steps = [{"op": "internal", "name": "project_card", "label": f"{now['name']}: {k}",
              "args": {"project_id": pid, "field": k, "before": before[k], "after": now[k]}}
             for k in now if k != "progress" and now[k] != before[k] and not (k == "category" and moved.get("joined"))]
    if noted and not noted.get("known"):
        steps.append({"op": "internal", "name": "project_note", "label": f"{now['name']}: progress", "args": noted["undo"]})
    if taken:
        steps.append({"op": "internal", "name": "project_log_change", "label": f"{now['name']}: progress", "args": taken})
    if noted or taken:
        now = _card_now(owner, pid)
    if moved.get("joined") or place.get("folder") and moved.get("job"):
        steps.append({"op": "job", "job": moved["job"]})
    return {**now, "spot": projects.stored_spot(owner, pid), "place_note": place_note}, steps


def undo_card(owner, *, project_id: str, field: str, before: Any, after: Any) -> None:
    cur = _card_now(owner, project_id)[field]
    same = _words_of(cur) == _words_of(after) if field == "summary" else cur == after
    if not same:
        raise projects.ProjectError("changed since", 409)
    if field == "summary":
        project_code.restore_summary(owner, project_id, before)
    elif field == "tags":
        nav.set_tags(owner, project_id, before)
    elif field in _MARKS:
        projects.update(owner, project_id, marks={field: before})
    else:
        projects.update(owner, project_id, **{field: before})


def _chat_now(owner: Optional[str], sid: str) -> Tuple[Optional[str], str]:
    """(project id or None, title) of one of the owner's live chats; refuses a chat a lead run uses."""
    from core.database import LeadRun, LeadWorker, ProjectChat, Session as DbSession, SessionLocal
    with SessionLocal() as db:
        q = db.query(DbSession).filter(DbSession.id == sid, DbSession.trashed_at.is_(None))
        if owner:
            q = q.filter(DbSession.owner == owner)
        chat = q.first()
        if chat is None:
            raise projects.ProjectError("no such chat (list_sessions shows them)", 404)
        active = db.query(LeadRun.id).filter(LeadRun.status == "active")
        if active.filter(LeadRun.session_id == sid).first() is not None or db.query(LeadWorker.id).filter(
                LeadWorker.session_id == sid, LeadWorker.lead_id.in_(active)).first() is not None:
            raise projects.ProjectError("a running project lead uses this chat; it stays where it is", 409)
        link = db.get(ProjectChat, sid)
        return (link.project_id if link is not None else None), chat.name or "Untitled"


def move_chats(owner: Optional[str], pid: str, ids: List[str], *, out: bool = False) -> Dict[str, Any]:
    """Chats into the project (from another one or none), or ``out`` of it -> {moved: [titles], failed: [lines],
    steps: undo steps}; a chat that can't move never stops the rest."""
    moved, failed, steps = [], [], []
    projects.active_row_for_write(owner, pid)
    for sid in dict.fromkeys(ids):
        title = sid
        try:
            before, title = _chat_now(owner, sid)
            if out and before != pid:
                raise projects.ProjectError("not in this project")
            if not out and before == pid:
                raise projects.ProjectError("already in this project")
            (projects.remove_chat if out else projects.add_chat)(owner, pid, sid)
        except projects.ProjectError as exc:
            failed.append(f"{title}: {exc}")
            continue
        moved.append(title)
        steps.append({"op": "internal", "name": "project_chat", "label": title,
                      "args": {"session_id": sid, "before": before, "after": None if out else pid}})
    return {"moved": moved, "failed": failed, "steps": steps}


def undo_chat(owner, *, session_id: str, before: Optional[str], after: Optional[str]) -> None:
    now, _title = _chat_now(owner, session_id)
    if now != after:
        raise projects.ProjectError("the chat moved again since", 409)
    if before:
        projects.add_chat(owner, before, session_id)
    else:
        projects.remove_chat(owner, after, session_id)


def undo_section(owner, *, project_id: str, before: Optional[str], after: Optional[str]) -> None:
    project_sections.restore(owner, project_id, before, after)
