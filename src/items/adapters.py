"""Tell / Ask adapters, one per item type (src/items/talk.py). Every write goes through the item's own path
(history, undo, trust, live pings unchanged)."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from src.items.talk import Adapter, TalkError, register
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_MANAGERS: Dict[str, Any] = {}


def configure(memory_manager=None, memory_vector=None, skills_manager=None, preset_manager=None) -> None:
    _MANAGERS.update(memory=memory_manager, vector=memory_vector, skills=skills_manager, presets=preset_manager)


def _f(field: str, label: str, type_: str = "text", desc: str = "", options=None) -> Dict[str, Any]:
    out = {"field": field, "label": label, "type": type_, "desc": desc or label}
    if options:
        out["options"] = list(options)
    return out


def _changed(before: Dict[str, Any], after: Dict[str, Any], fields) -> List[Dict[str, Any]]:
    return [{"field": f, "old": before.get(f), "new": after.get(f)} for f in fields
            if before.get(f) != after.get(f)]


def _vault_undo(owner: Any, job: str, reindex: Optional[str] = None) -> Dict[str, int]:
    from src.data import housekeeping_runs as hr
    step = {"op": "vault_job", "owner": owner or "", "job": job}
    if reindex:
        step["reindex"] = reindex
    return hr._undo_step(owner, step)


def _vault_actor(ctx: Dict[str, Any], level: Optional[str] = None):
    """User wrote it; an untrusted item keeps its level."""
    from src.vault import history as vault_history
    return vault_history.actor("user", job=ctx["job"], reason=ctx.get("reason"),
                               trust=None if ctx.get("trusted", True) else level)


# ── entities ──────────────────────────────────────────────────────────────

class EntityAdapter(Adapter):
    type = "entity"
    noun = "entity (person, organisation, place, service ...)"

    def _spec(self, kind: str) -> Dict[str, Any]:
        from src import constants as C
        for k in (*C.ENTITY_KIND_SPEC, *getattr(C, "LEGACY_ENTITY_KIND_SPEC", ())):
            if k["id"] == kind:
                return k
        return {"id": kind, "fields": ()}

    def load(self, owner, item_id):
        from src.entities import store as es
        from src.vault import trust as vault_trust
        try:
            ent = es.get_entity(owner, item_id)
        except es.EntityError:
            raise TalkError("Entity not found.", 404) from None
        if (es.norm_owner(ent.get("owner")) or None) != (es.norm_owner(owner) or None):
            raise TalkError("Entity not found.", 404)
        spec = self._spec(ent.get("kind") or "person")
        fields = {"name": ent.get("name") or "", "kind": ent.get("kind") or "",
                  "summary": ent.get("summary") or "", "aliases": list(ent.get("aliases") or []),
                  "context_words": list(ent.get("context_words") or []), "notes": ent.get("notes") or ""}
        extra = ent.get("fields") if isinstance(ent.get("fields"), dict) else None
        for f in spec.get("fields") or ():
            if f.get("core"):
                v = ent.get(f["key"])
                fields[f["key"]] = list(v or []) if f.get("multi") else (v or "")
            elif extra is not None:
                v = extra.get(f["key"])
                fields[f["key"]] = (list(v) if isinstance(v, list) else ([v] if v else [])) if f.get("multi") \
                    else (v or "")
        facts = [str(x.get("text") or "") for x in ent.get("facts") or [] if isinstance(x, dict)]
        level = vault_trust.level_of_path(owner or None, ent["page_path"]) if ent.get("page_path") else None
        return {"title": ent.get("name") or "", "fields": fields, "kind": ent.get("kind"),
                "has_extra": extra is not None, "extra": dict(extra or {}), "level": level, "facts": facts,
                "text": ("Facts:\n" + "\n".join(f"- {t}" for t in facts[-30:])) if facts else "",
                "trusted": level is None or vault_trust.is_trusted(level),
                "text_source": ent.get("text_source") or "user"}

    def schema(self, item):
        from src import constants as C
        kinds = list(C.ENTITY_KINDS)
        if item.get("kind") and item["kind"] not in kinds:
            kinds.append(item["kind"])
        out = [_f("name", "Name"), _f("kind", "Kind", "enum", "what it is", kinds),
               _f("summary", "Summary", "longtext", "one or two lines: who / what it is"),
               _f("aliases", "Aliases", "list", "other names it goes by")]
        for f in self._spec(item.get("kind") or "").get("fields") or ():
            if not f.get("core") and not item.get("has_extra"):
                continue
            type_ = "list" if f.get("multi") else ("date" if f.get("type") == "date" else "text")
            out.append(_f(f["key"], f["label"], type_, f"{f['label']} ({f.get('type') or 'text'})"))
        out += [_f("context_words", "Context words", "list", "role, field, places, topics that tell it apart"),
                _f("notes", "Notes", "longtext", "free notes"),
                _f("facts", "Facts", "add", "new dated facts to add (one line each); never repeat known ones")]
        return out

    def apply(self, owner, item_id, item, changes, ctx):
        from src.entities import store as es
        core = {"name", "kind", "summary", "aliases", "context_words", "notes", *es.LIST_FIELDS, *es.TEXT_FIELDS}
        data: Dict[str, Any] = {}
        extra = dict(item.get("extra") or {})
        extra_changed = False
        facts: List[str] = []
        for c in changes:
            if c["field"] == "facts":
                facts += c["value"]
            elif c["field"] in core:
                data[c["field"]] = c["value"]
            else:
                extra[c["field"]] = c["value"]
                extra_changed = True
        if extra_changed:
            data["fields"] = extra
        source = "user" if ctx.get("trusted", True) else (item.get("text_source") or "user")
        before = dict(item.get("fields") or {})
        try:
            with _vault_actor(ctx, item.get("level")):
                if data:
                    es.update_entity(owner, item_id, data, source=source)
                for text in facts:
                    es.add_fact(owner, item_id, text, source=source)
        except es.EntityError as exc:
            raise TalkError(str(exc)) from None
        fresh = self.load(owner, item_id)
        changed = _changed(before, fresh["fields"], [c["field"] for c in changes if c["field"] != "facts"])
        had = set(item.get("facts") or [])
        added = [t for t in fresh.get("facts") or [] if t not in had]
        if added:
            changed.append({"field": "facts", "old": None, "new": added})
        return {"changed": changed, "undo": {"job": ctx["job"]} if changed else None}

    def undo(self, owner, item_id, payload):
        from src.entities import store as es
        return _vault_undo(es.norm_owner(owner) or None, payload["job"])


# ── memories ──────────────────────────────────────────────────────────────

class MemoryAdapter(Adapter):
    type = "memory"
    noun = "memory (one remembered fact, rule or target)"

    def _mm(self):
        mm = _MANAGERS.get("memory")
        if mm is None:
            raise TalkError("Memories are not available.", 503)
        return mm

    def load(self, owner, item_id):
        from src.memory.context import memory_is_untrusted
        for m in self._mm().load(owner=owner or None):
            if m.get("id") == item_id:
                return {"title": str(m.get("text") or "")[:80],
                        "fields": {"text": m.get("text") or "", "kind": m.get("kind") or "fact",
                                   "subject": m.get("subject") or ""},
                        "trusted": not memory_is_untrusted(m),
                        "session": str(m.get("session_id") or ""), "at": m.get("timestamp")}
        raise TalkError("Memory not found.", 404)

    def schema(self, item):
        out = [_f("text", "Text", "longtext", "the memory itself, one statement"),
               _f("kind", "Kind", "enum", "fact = about the user / world, pref = how the user likes things done "
                  "(a default), rule = a standing order the user gave, target = a goal", ("fact", "pref", "rule", "target")),
               _f("subject", "Subject", "text", "page title it belongs under (person, project, topic)")]
        asked = item.get("asked") or []
        if asked:
            out.append(_f("confirmed", "Confirmed", "bool",
                          "true when the user says the memory is right as written (or right after your text change)"))
        if any(a.get("kind") == "conflict" for a in asked):
            out.append(_f("conflict", "Disagreement", "enum",
                          "which of the two disagreeing memories holds: this = this one (the other goes), other = "
                          "the other one (this one goes), both = both are true", ("this", "other", "both")))
            out.append(_f("other_text", "Other memory", "longtext",
                          "new text for the other memory (set only when both stay and it needs rewording); merge "
                          "into one = text holds both, conflict = this; neither = text is what is right, "
                          "conflict = this"))
        if any(a.get("kind") == "fold" for a in asked):
            out.append(_f("fold", "Page conflict", "enum",
                          "page = the wiki page is right (this memory goes to the Trash), memory = the memory is "
                          "right (its line is added to that page section; text may be corrected first), later = "
                          "leave it for the next fold", ("page", "memory", "later")))
        return out

    def apply(self, owner, item_id, item, changes, ctx):
        from fastapi import HTTPException
        from src.memory.routes import update_atom
        cur = dict(item["fields"])
        confirmed = any(c["field"] == "confirmed" and c["value"] is True for c in changes)
        which = next((c["value"] for c in changes if c["field"] == "conflict"), None)
        other_text = next((c["value"] for c in changes if c["field"] == "other_text"), None)
        fold_keep = next((c["value"] for c in changes if c["field"] == "fold"), None)
        edits = [c for c in changes if c["field"] in cur]
        new = {**cur, **{c["field"]: c["value"] for c in edits}}
        if not str(new["text"]).strip():
            raise TalkError("A memory needs its text.")
        try:
            with _vault_actor(ctx):
                if (edits or confirmed) and which != "other":
                    update_atom(self._mm(), _MANAGERS.get("vector"), owner or None, item_id, text=new["text"],
                                kind=new["kind"] if new["kind"] != cur["kind"] else None,
                                subject=new["subject"] if new["subject"] != cur["subject"] else None,
                                keep_source=not ctx.get("trusted", True) and not confirmed)
                if other_text and which == "both":
                    self._reword_other(owner, item, other_text, ctx)
                if which:
                    self._settle_conflict(owner, item_id, item, which)
                fold_job = self._settle_fold(owner, item_id, fold_keep) if fold_keep else None
        except HTTPException as exc:
            raise TalkError(str(exc.detail), exc.status_code) from None
        try:
            after = self.load(owner, item_id)["fields"]
        except TalkError:
            after = new
        changed = _changed(cur, after, [c["field"] for c in edits])
        if confirmed:
            changed.append({"field": "confirmed", "old": None, "new": True})
        if which:
            if other_text and which == "both":
                changed.append({"field": "other_text", "old": None, "new": other_text})
            changed.append({"field": "conflict", "old": None, "new": which})
        if fold_keep:
            changed.append({"field": "fold", "old": None, "new": fold_keep})
        undo = {"job": ctx["job"], **({"jobs": [fold_job]} if fold_job else {})}
        return {"changed": changed, "undo": undo if changed else None}

    def _other_id(self, item):
        return next((a["other"].get("id") for a in item.get("asked") or []
                     if a.get("kind") == "conflict" and isinstance(a.get("other"), dict)), None)

    def _reword_other(self, owner, item, text, ctx):
        """Both stay, the other memory reworded (same round, same job)."""
        from src.memory.routes import update_atom
        other = self._other_id(item)
        if not other or not str(text).strip():
            return
        update_atom(self._mm(), _MANAGERS.get("vector"), owner or None, other, text=str(text),
                    keep_source=not ctx.get("trusted", True))

    def _settle_fold(self, owner, item_id, keep):
        """Fold conflict answered; ``page`` deletes the memory in this round's job (Undo), ``memory`` writes the page
        in its own job (returned for Undo)."""
        from src.memory.store import MEMORY_STORE_LOCK
        from src.organise import fold as organise_fold
        mm = self._mm()
        try:
            if keep == "page":
                with MEMORY_STORE_LOCK:
                    entries = mm.load_all_for_update()
                    if not any(e.get("id") == item_id for e in entries):
                        raise KeyError(item_id)
                    mm.save([e for e in entries if e.get("id") != item_id])
                from src.memory import dedupe
                dedupe._vector_put(_MANAGERS.get("vector"), item_id, None)
                return None
            out = organise_fold.resolve_conflict(owner or None, item_id, keep, manager=mm,
                                                 vector=_MANAGERS.get("vector"))
        except KeyError:
            raise TalkError("That page conflict is settled already.", 409) from None
        except ValueError as exc:
            raise TalkError(str(exc)) from None
        return out.get("job")

    def _settle_conflict(self, owner, item_id, item, which):
        from src.memory import dedupe
        other = next((a["other"].get("id") for a in item.get("asked") or []
                      if a.get("kind") == "conflict" and isinstance(a.get("other"), dict)), None)
        if not other:
            raise TalkError("No other memory to compare with.")
        try:
            dedupe.resolve_conflict(self._mm(), owner or None, item_id, other,
                                    {"this": "a", "other": "b", "both": "both"}[which],
                                    vector=_MANAGERS.get("vector"))
        except KeyError:
            raise TalkError("The other memory is gone.", 409) from None

    def undo(self, owner, item_id, payload):
        out = _vault_undo(owner or None, payload["job"], reindex="memory")
        for job in payload.get("jobs") or []:
            got = _vault_undo(owner or None, job)
            out = {"undone": out["undone"] + got["undone"], "conflicts": out["conflicts"] + got["conflicts"]}
        return out


# ── skills ────────────────────────────────────────────────────────────────

_SKILL_FIELDS = ("description", "when_to_use", "category", "tags", "procedure", "pitfalls", "verification")


class SkillAdapter(Adapter):
    type = "skill"
    noun = "skill (a runnable how-to procedure)"

    def _sm(self):
        sm = _MANAGERS.get("skills")
        if sm is None:
            raise TalkError("Skills are not available.", 503)
        return sm

    def _row(self, owner, item_id):
        for s in self._sm().load(owner=owner or None):
            if s.get("name") == item_id or s.get("id") == item_id:
                return s
        raise TalkError("Skill not found.", 404)

    def load(self, owner, item_id):
        from src.skills.store import is_trusted_builtin
        s = self._row(owner, item_id)
        fields = {k: (list(s.get(k) or []) if k in ("tags", "procedure", "pitfalls", "verification")
                      else (s.get(k) or "")) for k in _SKILL_FIELDS}
        out = {"title": s.get("name") or "", "fields": fields, "name": s.get("name"),
               "trusted": not s.get("outside_content")}
        if is_trusted_builtin(s) or (s.get("owner") or "") != (owner or ""):
            out["read_only"] = "Built-in skills are read-only; copy it in the Skills window to change it."
        return out

    def schema(self, item):
        return [_f("description", "Description", "text", "one line: what the skill does"),
                _f("when_to_use", "When to use", "longtext", "when the agent should run it"),
                _f("category", "Category", "text"),
                _f("tags", "Tags", "list"),
                _f("procedure", "Steps", "list", "the procedure, one step per entry, in order"),
                _f("pitfalls", "Pitfalls", "list", "what goes wrong and how to avoid it"),
                _f("verification", "Checks", "list", "how to tell it worked")]

    def apply(self, owner, item_id, item, changes, ctx):
        from src.skills import history as skill_history
        sm = self._sm()
        name = item["name"]
        updates = {c["field"]: c["value"] for c in changes}
        before = dict(item["fields"])
        with skill_history.actor("user", op="edit", job=ctx["job"], reason=ctx.get("reason")), _vault_actor(ctx):
            ok = sm.update_skill(name, updates, owner=owner or None)
        if not ok:
            raise TalkError("The skill could not be saved.", 409)
        if not ctx.get("trusted", True):
            sm.mark_outside_content(name, owner=owner or None)
        after = self.load(owner, name)["fields"]
        changed = _changed(before, after, list(updates))
        undo = {"name": name, "before": {c["field"]: c["old"] for c in changed},
                "after": {c["field"]: c["new"] for c in changed}, "trusted": ctx.get("trusted", True)}
        return {"changed": changed, "undo": undo if changed else None}

    def undo(self, owner, item_id, payload):
        from src.skills import history as skill_history
        try:
            now = self.load(owner, payload["name"])["fields"]
        except TalkError:
            return {"undone": 0, "conflicts": 1}
        back = {k: v for k, v in payload["before"].items() if now.get(k) == payload["after"].get(k)}
        conflicts = len(payload["before"]) - len(back)
        if back:
            sm = self._sm()
            with skill_history.actor("user", op="restore", reason="Tell / Ask undo"):
                if not sm.update_skill(payload["name"], back, owner=owner or None):
                    return {"undone": 0, "conflicts": len(payload["before"])}
            if not payload.get("trusted", True):
                sm.mark_outside_content(payload["name"], owner=owner or None)
        return {"undone": len(back), "conflicts": conflicts}


# ── tasks ─────────────────────────────────────────────────────────────────

_TASK_PRIORITY = ("none", "low", "medium", "high")


def _local(value, all_day: bool) -> str:
    """Stored UTC -> the user's wall clock."""
    if value is None:
        return ""
    from datetime import timezone
    from src.settings.user_time import user_timezone
    local = value.replace(tzinfo=timezone.utc).astimezone(user_timezone())
    return local.date().isoformat() if all_day else local.strftime("%Y-%m-%d %H:%M")


class TaskAdapter(Adapter):
    type = "task"
    noun = "task (to-do or calendar item)"

    def _row_view(self, owner, item_id) -> Dict[str, Any]:
        from core.database import SessionLocal, TaskItem, TaskList
        from src.tasks.fields import PRIORITIES
        from src.tasks.store import task_owner
        with SessionLocal() as db:
            row = db.get(TaskItem, str(item_id))
            if row is None or (row.owner or "") != task_owner(owner) or row.deleted_at is not None:
                raise TalkError("Task not found.", 404)
            lst = db.get(TaskList, row.list_id) if row.list_id else None
            try:
                tags = loads_or(row.tags, [])
            except ValueError:
                tags = []
            return {"title": row.title or "", "content": row.content or "",
                    "due": _local(row.due_at, row.all_day), "start": _local(row.start_at, row.all_day),
                    "all_day": bool(row.all_day), "priority": PRIORITIES.get(int(row.priority or 0), "none"),
                    "tags": [str(t) for t in tags if str(t).strip()] if isinstance(tags, list) else [],
                    "repeat": row.rrule or "", "list": getattr(lst, "name", "") or ""}

    def load(self, owner, item_id):
        fields = self._row_view(owner, item_id)
        return {"title": fields["title"], "fields": fields, "trusted": True}

    def schema(self, item):
        return [_f("title", "Title"),
                _f("content", "Notes", "longtext", "the task's notes / description"),
                _f("due", "Due", "date", "due date or time in the user's time: \"2026-11-14 15:00\" or plain words "
                   "(\"friday 15:00\"); empty clears"),
                _f("start", "Start", "date", "start date or time, same forms"),
                _f("all_day", "All day", "bool"),
                _f("priority", "Priority", "enum", options=_TASK_PRIORITY),
                _f("tags", "Tags", "list"),
                _f("repeat", "Repeat", "text", "plain words (\"every monday\") or an RRULE; empty = no repeat"),
                _f("list", "List", "text", "name of the list it belongs to")]

    async def apply(self, owner, item_id, item, changes, ctx):
        import asyncio
        from src.tasks import batches
        from src.tasks.store import task_owner
        names = {"title": "new_title"}
        call: Dict[str, Any] = {"action": "update", "id": item_id}
        for c in changes:
            call[names.get(c["field"], c["field"])] = c["value"]
        out = await batches.apply(task_owner(owner), [call], job=ctx["job"], label="Tell / Ask",
                                  untrusted=not ctx.get("trusted", True))
        res = (out.get("results") or [{}])[0]
        if not batches.ok(res):
            raise TalkError(str(res.get("error") or "The task could not be saved.")[:300])
        after = await asyncio.to_thread(self._row_view, owner, item_id)
        changed = _changed(item["fields"], after, [c["field"] for c in changes])
        run = out.get("run") or {}
        return {"changed": changed, "undo": {"run": run.get("id")} if changed and run.get("id") else None}

    def undo(self, owner, item_id, payload):
        from src.tasks import batches
        from src.tasks.store import task_owner
        try:
            out = batches.undo(task_owner(owner), str(payload.get("run") or ""))
        except batches.BatchError:
            return {"undone": 0, "conflicts": 1}
        res = out.get("undo_result") if isinstance(out.get("undo_result"), dict) else out
        skipped = res.get("skipped") or []
        return {"undone": int(res.get("undone") or (0 if skipped else 1)), "conflicts": len(skipped)}


# ── automations ───────────────────────────────────────────────────────────

class AutomationAdapter(Adapter):
    type = "automation"
    noun = "automation (a scheduled or triggered agent run)"

    def _row(self, db, owner, item_id):
        from core.database import Automation
        row = db.query(Automation).filter(Automation.id == str(item_id)).first()
        if row is None or (owner and (row.owner or "") != owner):
            raise TalkError("Automation not found.", 404)
        return row

    def _fields(self, row) -> Dict[str, Any]:
        from src.automations.category import tags_of
        from src.automations.schedule import describe_schedule
        from src.automations.scheduler import automation_timezone_for
        try:
            sched = (describe_schedule(row, automation_timezone_for(row.owner))
                     if (row.trigger_type or "schedule") == "schedule" else "")
        except Exception:
            sched = row.schedule or ""
        return {"name": row.name or "", "schedule": sched, "category": row.category or "",
                "tags": list(tags_of(row)), "use_memory": bool(row.use_memory)}

    def load(self, owner, item_id):
        from core.database import SessionLocal
        with SessionLocal() as db:
            row = self._row(db, owner, item_id)
            fields = self._fields(row)
            prompt = (row.prompt or "")[:1500]
        return {"title": fields["name"], "fields": fields, "trusted": True,
                "text": f"What it does (read only here): {prompt}" if prompt else ""}

    def schema(self, item):
        return [_f("name", "Name"),
                _f("schedule", "Schedule", "text", "plain words: \"daily 08:00\", \"weekdays 7:30\", "
                   "\"every 2 hours\", \"monthly on the 1st 09:00\""),
                _f("category", "Category"),
                _f("tags", "Tags", "list"),
                _f("use_memory", "Uses memory", "bool", "the run sees the user's memories")]

    def _snapshot(self, owner, item_id):
        from core.database import SessionLocal
        from src.automations.run_undo import column_snapshot
        with SessionLocal() as db:
            return column_snapshot(self._row(db, owner, item_id))

    def _after(self, owner, item_id, before):
        from core.database import SessionLocal
        from src.automations.run_undo import column_changes
        with SessionLocal() as db:
            row = self._row(db, owner, item_id)
            return column_changes(row, before), self._fields(row)

    async def apply(self, owner, item_id, item, changes, ctx):
        import asyncio
        from src.tools.impl.system import run_automation_action
        before = await asyncio.to_thread(self._snapshot, owner, item_id)
        args: Dict[str, Any] = {"action": "edit", "automation_id": item_id}
        for c in changes:
            args[c["field"]] = c["value"]
        from src.automations.tool_args import stored_fields
        with stored_fields():
            res = await run_automation_action(json.dumps(args), owner or None)
        if not isinstance(res, dict) or res.get("error"):
            raise TalkError(str((res or {}).get("error") or "The automation could not be saved.")[:300])
        unit, after = await asyncio.to_thread(self._after, owner, item_id, before)
        changed = _changed(item["fields"], after, [c["field"] for c in changes])
        return {"changed": changed, "undo": unit if changed and unit else None}

    def undo(self, owner, item_id, payload):
        from src.automations.run_undo import _undo_cols
        out = _undo_cols(owner or "", {"key": "cols:talk", "kind": "cols", "label": "Tell / Ask", **payload})
        ok = out.get("status") == "undone"
        return {"undone": 1 if ok else 0, "conflicts": 0 if ok else 1}


# ── wiki pages ────────────────────────────────────────────────────────────

_WIKI_PROPS = ("tags", "aliases", "related", "status", "todo", "review_every")


class WikiAdapter(Adapter):
    type = "wiki"
    noun = "wiki page"

    def load(self, owner, item_id):
        from src.vault import knowledge as vault_knowledge, meta, store as vs, trust as vault_trust
        try:
            _text, fm_text, body = vault_knowledge._read_text(owner or None, item_id)
        except Exception:
            raise TalkError("Page not found.", 404) from None
        fm = vs.parse_frontmatter(fm_text)
        fields = {k: (meta.as_list(fm.get(k)) if k in ("tags", "aliases", "related", "todo")
                      else str(fm.get(k) or "")) for k in _WIKI_PROPS}
        level = vault_trust.level_of_path(owner or None, item_id)
        title = str(fm.get("title") or item_id.rsplit("/", 1)[-1].removesuffix(".md"))
        return {"title": title, "fields": fields, "text": f"Body:\n{body}", "level": level,
                "trusted": vault_trust.is_trusted(level), "path": item_id,
                "session": str(fm.get("session") or "")}

    def schema(self, item):
        return [_f("tags", "Tags", "list", "lower-case topic tags"),
                _f("aliases", "Aliases", "list", "other names the page is linked by"),
                _f("related", "Related", "list", "[[links]] to closely related pages"),
                _f("status", "Status", "text", "open | active | done | archived, or a short word"),
                _f("todo", "To-dos", "list", "short open to-dos"),
                _f("review_every", "Review every", "enum", options=("week", "month", "year", "never")),
                _f("body_edit", "Body", "edit",
                   "small exact edits: {find: text copied from the body, replace: new text}; never a rewrite"),
                *self._asked_fields(item)]

    def _asked_fields(self, item):
        """Answering an item question (src/items/questions.py)."""
        kinds = {a.get("kind") for a in item.get("asked") or []}
        out = []
        if kinds & {"claim", "review"}:
            out.append(_f("claims", "Unconfirmed claims", "edit",
                          "settle {?claim?} markers the user answered: {find: the claim text inside the marker, "
                          "replace: the claim as the user confirms it (same text = confirmed as is) or the "
                          "corrected statement}"))
        if "review" in kinds:
            out.append(_f("reviewed", "Reviewed", "bool", "true when the user says the page is still right"))
        if "proposal" in kinds:
            out.append(_f("make", "Line", "enum", "the user's choice for the line(s) asked about: rule (must follow), "
                          "pref (a default), global (also on the Rules page), keep (no change)",
                          options=("rule", "pref", "global", "keep")))
        return out

    def _claim_edits(self, owner, item_id, claims):
        """Claim answers -> exact body edits of the whole marker."""
        from src.vault import knowledge as vault_knowledge, unconfirmed
        if not claims:
            return []
        body = vault_knowledge._read_text(owner or None, item_id)[2]
        out = []
        for e in claims:
            try:
                mark = unconfirmed.pick(body, e["find"])
            except unconfirmed.ClaimError as exc:
                raise TalkError(str(exc)) from None
            out.append({"find": body[mark["start"]:mark["end"]],
                        "replace": " ".join(e["replace"].split()) or mark["claim"]})
        return out

    def _mark_reviewed(self, owner, item_id):
        from src.vault import editor as vault_editor, stale, store as vs
        raw = vs.confine(vs.owner_root(owner or None), item_id).read_bytes()
        fm_text, body = vs.split_frontmatter(raw.decode("utf-8", errors="replace"))
        vault_editor.save_page(owner or None, item_id, body=body or "", base_hash=vs._hash(raw),
                               set_props=stale.review_props(vs.parse_frontmatter(fm_text), body or ""), view=False)

    async def apply(self, owner, item_id, item, changes, ctx):
        import asyncio
        from src.tools.impl.wiki import do_write_wiki
        special = ("body_edit", "claims", "reviewed", "make")
        props = {c["field"]: c["value"] for c in changes if c["field"] not in special}
        edits = [e for c in changes if c["field"] == "body_edit" for e in c["value"]]
        claims = [e for c in changes if c["field"] == "claims" for e in c["value"]]
        reviewed = any(c["field"] == "reviewed" and c["value"] is True for c in changes)
        make = next((c["value"] for c in changes if c["field"] == "make"), None)
        asked_line = next((a for a in item.get("asked") or [] if a.get("kind") == "proposal"
                           and a.get("line")), {})
        line_id, also = asked_line.get("line"), list(asked_line.get("also") or [])
        before = await asyncio.to_thread(self.load, owner, item_id)
        claim_edits = await asyncio.to_thread(self._claim_edits, owner, item_id, claims)
        edits += claim_edits
        outs = []
        with _vault_actor(ctx, item.get("level")):
            if edits:
                outs.append(await do_write_wiki(json.dumps({"action": "edit", "path": item_id, "edits": edits}),
                                                 owner or None))
            if props:
                outs.append(await do_write_wiki(json.dumps({"action": "set_props", "path": item_id,
                                                             "props": props}), owner or None))
            bad = next((o for o in outs if not isinstance(o, dict) or o.get("error")), None)
            if reviewed and bad is None:
                await asyncio.to_thread(self._mark_reviewed, owner, item_id)
            made = None
            if make and make != "keep" and bad is None and line_id:
                from src.vault import operators
                try:
                    made = await asyncio.to_thread(operators.apply_choice, owner, line_id, make, also)
                except operators.LineError as exc:
                    raise TalkError(str(exc), exc.status) from None
        after = await asyncio.to_thread(self.load, owner, item_id)
        changed = _changed(before["fields"], after["fields"], list(props))
        plain = [e for e in edits if e not in claim_edits]
        if plain and after["text"] != before["text"]:
            changed.append({"field": "body_edit", "old": [e["find"] for e in plain],
                            "new": [e["replace"] for e in plain]})
        if claim_edits and after["text"] != before["text"]:
            changed.append({"field": "claims", "old": [e["find"] for e in claim_edits],
                            "new": [e["replace"] for e in claim_edits]})
        if reviewed and bad is None:
            changed.append({"field": "reviewed", "old": None, "new": True})
        if made and made.get("changed"):
            changed.append({"field": "make", "old": None, "new": make})
        if bad is not None and not changed:
            raise TalkError(str((bad or {}).get("error") or "The page could not be saved.")[:300])
        return {"changed": changed, "undo": {"job": ctx["job"]} if changed else None}

    def undo(self, owner, item_id, payload):
        return _vault_undo(owner or None, payload["job"])


# ── entity questions ──────────────────────────────────────────────────────

class EntityQuestionAdapter(Adapter):
    """A pending entity question (src/entities/questions.py); item id = question id. The answer's decision and
    values go through ``questions.apply_ops`` (the store paths, the source's trust) in the round's job; Undo
    reverts them and opens the question again."""
    type = "entity_question"
    noun = "entity question (the entity extractor was unsure and asked the user)"
    rules = (
        "- decision settles the question: create = a new entity from the draft (also when the user says it is not "
        "the known one), merge = it is the known entity named in into, confirm / reject = the checked value is "
        "right / wrong, skip = not worth keeping. Set it only when the answer settles it; else ask one short "
        "question.\n"
        "- The other fields describe the resulting entity: fill only what the user states (\"same person, keep the "
        "work email\" = merge + emails with that address; \"she works at Acme\" = facts / org)."
    )

    def _q(self, owner, item_id):
        from src.entities import questions as eq
        try:
            return eq.get_pending(owner, item_id)
        except eq.QuestionError as exc:
            raise TalkError(str(exc), exc.status) from None

    def _candidates(self, owner, q):
        from src.entities import store as es
        out: Dict[str, Dict[str, Any]] = {}
        for n in [q["name"], *([q["target"]] if q.get("target") and not q.get("check") else [])]:
            for e in es.find_by_name(owner, n):
                out[e["id"]] = {"name": e["name"], "kind": e["kind"], "summary": (e.get("summary") or "")[:160]}
        return list(out.values())[:5]

    def _fields_spec(self, kind):
        return [f for f in EntityAdapter()._spec(kind or "").get("fields") or () if f.get("core")]

    def load(self, owner, item_id):
        from src.entities import store as es
        q = self._q(owner, item_id)
        check = q.get("check") or {}
        cands = [] if check else self._candidates(owner, q)
        fields: Dict[str, Any] = {"decision": "", "into": ""}
        lines = [f"Question asked: {q['question']}", f"About: {q.get('about') or 'other'}",
                 f"Source: {q.get('source') or '?'}"]
        if q.get("quote"):
            lines.append(f"Quote: \"{q['quote']}\"")
        if check:
            try:
                ent = es.get_entity(owner, check["entity_id"])
            except es.EntityError:
                raise TalkError("That entity is gone.", 409) from None
            fields["value"] = ""
            lines.append(f"Checked value: {check.get('key')} = {check.get('value')!r} on {ent['name']} "
                         f"({ent.get('kind')})")
            kind = ent.get("kind") or ""
        else:
            kind = q.get("kind") or ""
            fields.update({"kind": kind, "name": q["name"], "summary": q.get("summary") or "", "aliases": []})
            for f in self._fields_spec(kind):
                fields[f["key"]] = [] if f.get("multi") else ""
            if q.get("facts"):
                lines.append("Draft facts:\n" + "\n".join(f"- {t}" for t in q["facts"]))
            lines.append("Known entities with that name: " + json.dumps(cands, ensure_ascii=False))
        return {"title": q["name"], "fields": fields, "text": "\n".join(lines), "trusted": bool(q.get("trusted")),
                "q": q, "candidates": cands, "kind": kind}

    def schema(self, item):
        from src import constants as C
        q = item["q"]
        if q.get("check"):
            out = [_f("decision", "Answer", "enum", "confirm | reject | skip", ("confirm", "reject", "skip"))]
            if str(q["check"].get("key") or "").startswith("field:"):
                out.append(_f("value", "Right value", "text", "the right value when the user corrects it (with reject)"))
            return out
        names = [c["name"] for c in item.get("candidates") or []]
        out = [_f("decision", "Answer", "enum", "create | merge | skip",
                  ("create", "merge", "skip") if names else ("create", "skip"))]
        if names:
            out.append(_f("into", "Same as", "enum", "the known entity it is (with merge)", names))
        out += [_f("kind", "Kind", "enum", "what it is", list(C.ENTITY_KINDS)), _f("name", "Name"),
                _f("summary", "Summary", "longtext", "one or two lines: who / what it is"),
                _f("aliases", "Aliases", "list", "other names it goes by")]
        for f in self._fields_spec(item.get("kind")):
            out.append(_f(f["key"], f["label"], "list" if f.get("multi") else "text", f["label"]))
        out.append(_f("facts", "Facts", "add", "facts the answer states, one line each"))
        return out

    def apply(self, owner, item_id, item, changes, ctx):
        from src import constants as C
        from src.entities import questions as eq, store as es
        q = item["q"]
        vals = {c["field"]: c["value"] for c in changes}
        decision = vals.get("decision")
        if not decision:
            raise TalkError("Not settled yet: say what it is, or skip it.")
        said = str(ctx.get("reason") or "").removeprefix("Tell: ")
        changed = [{"field": "decision", "old": None, "new": decision}]
        if decision in ("confirm", "reject", "skip") and (decision == "skip" or q.get("check")):
            try:
                out = eq.apply_ops(owner, q, [{"op": decision}], said, job=ctx["job"], record=False,
                                   correction=vals.get("value") if decision == "reject" else None)
            except eq.QuestionError as exc:
                raise TalkError(str(exc), exc.status) from None
            if vals.get("value") and decision == "reject":
                changed.append({"field": "value", "old": q["check"].get("value"), "new": vals["value"]})
            return {"changed": changed, "undo": {"qid": item_id, "steps": out.get("undo") or []}}
        if decision not in ("create", "merge") or q.get("check"):
            raise TalkError(f"{decision} does not answer this question.")
        kind = vals.get("kind") or item.get("kind") or ""
        op: Dict[str, Any] = {"op": decision, "kind": kind, "name": vals.get("name") or q["name"],
                              "summary": vals.get("summary") or "", "aliases": list(vals.get("aliases") or []),
                              "facts": list(vals.get("facts") or []), "own_facts": False}
        if decision == "create" and kind not in C.ENTITY_KINDS:
            raise TalkError("Which kind is it?")
        if decision == "merge":
            op["into"] = vals.get("into") or q.get("target") or ""
            if not op["into"]:
                raise TalkError("Which known entity is it?")
        extra = {f["key"]: vals[f["key"]] for f in self._fields_spec(kind) if f["key"] in vals}
        source = "user" if ctx.get("trusted", True) else "extracted"

        def after(ent):
            if not extra:
                return ent
            cur = es.get_entity(owner, ent["id"])
            patch = {k: (list(dict.fromkeys([*(cur.get(k) or []), *v])) if isinstance(v, list) else v)
                     for k, v in extra.items()}
            return es.update_entity(owner, ent["id"], patch, source=source)
        try:
            out = eq.apply_ops(owner, q, [op], said, job=ctx["job"], record=False, after=after)
        except eq.QuestionError as exc:
            raise TalkError(str(exc), exc.status) from None
        except es.EntityError as exc:
            raise TalkError(str(exc)) from None
        ents = out.get("entities") or []
        changed[0]["new"] = (f"merge into {ents[0]['name']}" if decision == "merge" and ents
                             else f"create {kind}" if decision == "create" else decision)
        before = item["fields"]
        for f, v in vals.items():
            if f not in ("decision", "into") and v != before.get(f):
                changed.append({"field": f, "old": before.get(f), "new": v})
        return {"changed": changed, "undo": {"qid": item_id, "steps": out.get("undo") or []}}

    def undo(self, owner, item_id, payload):
        from src.data import housekeeping_runs as hr
        from src.entities import questions as eq
        undone = conflicts = 0
        for step in reversed(payload.get("steps") or []):
            got = hr._undo_step(owner, step)
            undone += int(got.get("undone") or 0)
            conflicts += int(got.get("conflicts") or 0)
        if eq.reopen(owner, payload.get("qid") or item_id):
            undone += 1
        return {"undone": undone, "conflicts": conflicts}


# ── personas ──────────────────────────────────────────────────────────────

_PERSONA_FIELDS = ("name", "description", "intro", "instructions", "working_style", "avoid", "greeting",
                   "use_when", "use_when_examples", "hand_back", "preferred_categories", "skills", "plan_default",
                   "mode")


class PersonaAdapter(Adapter):
    """Persona fields + interview ("Tune with questions"). Written through the editor's path
    (``registry.save_edit``: built-in = override, Reset; history = editor Undo). Admin only (route)."""
    type = "persona"
    noun = "persona (how Outis works and sounds in a chat)"
    rules = (
        "- Persona text holds preferences: role, voice, habits, focus, when to switch. Never tool limits, "
        "permissions, approvals, secrets, or anything that loosens safety or the operating rules: leave such "
        "wishes out and say so in note.\n"
        "- Write the persona's own text in the second person, dense, the user's words for specifics. "
        "instructions: 2-6 lines starting \"- \". intro: one line \"You are Outis, working as the user's "
        "<role>.\"\n"
        "- use_when: when Outis should switch a chat to this persona; use_when_examples: short example requests; "
        "hand_back: when this persona should suggest switching away."
    )
    interview = ("what the user uses it for (name, description, intro); tone and voice; what it should always do "
                 "and never do (instructions, avoid); which tools it reaches for first (preferred_categories, "
                 "skills); whether it plans first (plan_default) and whether it needs tools at all (mode); when "
                 "Outis should switch to it (use_when, examples); when it should hand back (hand_back)")

    def _pm(self):
        pm = _MANAGERS.get("presets")
        if pm is None:
            raise TalkError("Personas are not available.", 503)
        return pm

    def _persona(self, item_id):
        from src.agent.personas import registry as personas
        p = personas.resolve(item_id, self._pm())
        if p["id"].lower() != personas.bare_id(item_id).lower():
            raise TalkError("Persona not found.", 404)
        return p

    def load(self, owner, item_id):
        from src.agent.personas import registry as personas
        p = self._persona(item_id)
        ed = personas.editable(p)
        return {"title": p.get("name") or p["id"], "fields": {k: ed[k] for k in _PERSONA_FIELDS},
                "trusted": True, "pid": p["id"], "builtin": bool(p.get("builtin"))}

    def schema(self, item):
        from src.tools.categories import CATEGORY_IDS
        intro = ("one line: \"You are Outis, working as the user's <role>.\"" if item.get("pid") != "generalist"
                 else "keep empty (the base Outis identity) unless the user asks to rename it")
        return [_f("name", "Name", "text", "short display name"),
                _f("description", "Description", "text", "one line for the persona picker"),
                _f("intro", "Intro", "text", intro),
                _f("instructions", "Instructions", "longtext", "tone and habits, 2-6 lines \"- ...\""),
                _f("working_style", "Working style", "longtext", "extra working habits, one per line (optional)"),
                _f("avoid", "Avoid", "longtext", "what it should never do or say"),
                _f("greeting", "Greeting", "text", "how it opens a new chat (optional)"),
                _f("use_when", "Switch to it when", "longtext", "when Outis should switch a chat to this persona"),
                _f("use_when_examples", "Example requests", "list", "short requests that fit it"),
                _f("hand_back", "Hand back when", "text", "when it should suggest another persona"),
                _f("preferred_categories", "Tools first", "list",
                   "tool categories it reaches for first; ids from: " + ", ".join(sorted(CATEGORY_IDS))),
                _f("skills", "Usual skills", "list", "skill names it uses often (up to 6)"),
                _f("plan_default", "Plan first", "bool", "chats on Auto start with Plan"),
                _f("mode", "Mode", "enum", "agent = can use tools; chat = talks only", ("agent", "chat"))]

    def _write(self, pid: str, values: Dict[str, Any]) -> Dict[str, Any]:
        from src.agent.personas import registry as personas
        pm = self._pm()
        cur = personas.editable(self._persona(pid))
        fields = personas.clean_edit({**cur, **values})
        if not fields["name"]:
            raise TalkError("A persona needs a name.")
        try:
            _pid, ok = personas.save_edit(pm, pid, fields)
        except KeyError:
            raise TalkError("Persona not found.", 404) from None
        if not ok:
            raise TalkError("The persona could not be saved.", 500)
        ed = personas.editable(self._persona(pid))
        return {k: ed[k] for k in _PERSONA_FIELDS}

    def apply(self, owner, item_id, item, changes, ctx):
        before = dict(item["fields"])
        after = self._write(item["pid"], {c["field"]: c["value"] for c in changes})
        changed = _changed(before, after, [c["field"] for c in changes])
        undo = {"pid": item["pid"], "before": {c["field"]: c["old"] for c in changed},
                "after": {c["field"]: c["new"] for c in changed}}
        return {"changed": changed, "undo": undo if changed else None}

    def undo(self, owner, item_id, payload):
        try:
            now = self.load(owner, payload["pid"])["fields"]
        except TalkError:
            return {"undone": 0, "conflicts": len(payload.get("before") or {}) or 1}
        back = {k: v for k, v in payload["before"].items() if now.get(k) == payload["after"].get(k)}
        if back:
            self._write(payload["pid"], back)
        return {"undone": len(back), "conflicts": len(payload["before"]) - len(back)}


for _ad in (EntityAdapter(), MemoryAdapter(), SkillAdapter(), TaskAdapter(), AutomationAdapter(), WikiAdapter(),
            PersonaAdapter(), EntityQuestionAdapter()):
    register(_ad)
