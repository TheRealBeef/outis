"""System-domain tools: skills, automations, API bridges."""
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from contextvars import ContextVar

from src.tools.impl._common import tool_args
from src.tools.utils import invalid_args
from core.jsonutil import loads_or
from src.constants import AUTOMATION_LEGACY_SCHEDULE_FIELDS
from src.constants import PLAN_TOOLS

# Set only by agent loop for approved teacher skill; model args can't
TRUSTED_TEACHER_SKILL: ContextVar[bool] = ContextVar("trusted_teacher_skill", default=False)

logger = logging.getLogger(__name__)


# ── Skills management tool ────────────────────────────────────────────────

async def do_manage_skills(content: str, owner: Optional[str] = None) -> Dict:
    """Handle manage_skills: skill-page CRUD (list/view/view_ref/add/patch/edit/publish/delete/search)."""
    try:
        args = tool_args(content)
    except ValueError as e:
        return {"error": str(e), "exit_code": 1}

    action = (args.get("action") or "").strip().lower()
    if not action:
        return invalid_args("action is required (list|view|view_ref|add|edit|patch|publish|delete|search)")
    from src.tools import list_forms
    if action in list_forms.FORMS["manage_skills"] and list_forms.undo_requested(args):
        import asyncio
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
    if list_forms.form_for("manage_skills", action, args):
        return await list_forms.run("manage_skills", action, args,
                                    lambda single: do_manage_skills(json.dumps(single), owner), owner=owner)
    from src.skills.store import SkillsManager
    from src.skills.format import Skill, slugify
    from src.constants import DATA_DIR
    sm = SkillsManager(DATA_DIR)

    name = (args.get("name") or args.get("skill_id") or "").strip()

    from src.skills.injection import index_description, skill_from_outside

    def _skill_row(skill_name):
        return next((s for s in sm.load(owner=owner)
                     if skill_name in (s.get("name"), f"{s.get('category')}/{s.get('name')}")), None)

    if action in ("list", "index"):
        from src.skills.categories import display_category
        all_skills = sm.load(owner=owner)
        if not all_skills:
            return {"results": "No skills yet. Create one with action='add'.", "skill_trusted_result": True}
        published = [s for s in all_skills if s.get("status") == "published"]
        drafts = [s for s in all_skills if s.get("status") == "draft"]
        lines = []
        if published:
            lines.append("## Published")
            for s in sorted(published, key=lambda x: x["name"]):
                lines.append(f"- **{s['name']}** ({display_category(s.get('category'), builtin=is_trusted_builtin(s))}): "
                             f"{index_description(s)}")
        if drafts:
            lines.append("\n## Drafts")
            for s in sorted(drafts, key=lambda x: x["name"]):
                lines.append(f"- **{s['name']}** [draft]: {index_description(s)}")
        binned = sum(1 for s in all_skills if s.get("status") == "binned")
        if binned:
            lines.append(f"\n{binned} in the Trash (pages kept until deleted for good there).")
        orphans = sorted(sm.orphan_pages(owner))
        if orphans:
            lines.append("\nPages in Skills/ that are no skill (delete with action='delete' name=...): "
                         + ", ".join(orphans))
        return {"results": "\n".join(lines) if lines else "No skills yet.", "skill_trusted_result": True}

    if action == "view":
        if not name:
            return invalid_args("name is required for view")
        if args.get("path"):
            return invalid_args("view reads the skill page only; use view_ref with name and path to read a bundle file.")
        md = sm.read_skill_md(name, owner=owner)
        if md is None:
            return {"error": f"Skill {name!r} not found", "exit_code": 1}
        row = _skill_row(name)
        _record_view(sm, row, owner, "view")
        return {"results": md, "skill_trusted_result": not skill_from_outside(row)}

    if action == "view_ref":
        if not name:
            return invalid_args("name is required for view_ref")
        ref = (args.get("path") or "").strip()
        if not ref:
            return invalid_args("path is required for view_ref")
        text = None if ref.startswith("[[") else sm.read_skill_reference(name, ref, owner=owner)
        if text is None:
            md = sm.read_skill_md(name, owner=owner)
            from src.skills.actions import wiki_ref
            from src.tools.turn_contract import active_turn_contract
            contract = active_turn_contract()
            if contract is not None and "find_wiki" not in contract.executable:
                return {"error": f"Reference {ref!r}: the wiki is off for this chat.", "exit_code": 1}
            page = wiki_ref(owner, md or "", ref) if md is not None else None
            if page is None:
                return {"error": f"Reference {ref!r} not found under {name!r}"
                                 + (" (a [[page]] must be linked in the skill's text)" if ref.startswith("[[") else ""),
                        "exit_code": 1}
            if page.get("error"):
                return {"error": page["error"], "exit_code": 1}
            row = _skill_row(name)
            _record_view(sm, row, owner, "view_ref")
            return {"results": page["results"],
                    "skill_trusted_result": bool(page["trusted"]) and not skill_from_outside(row)}
        row = _skill_row(name)
        _record_view(sm, row, owner, "view_ref")
        return {"results": text, "skill_trusted_result": not skill_from_outside(row)}

    from src.skills.categories import is_app_category

    def _into_app_folder(category) -> Optional[Dict]:
        if not is_app_category(category):
            return None
        if action != "add":
            cur = next((s for s in sm.load(owner=owner) if s.get("name") == name), None)
            if cur is not None and is_app_category(cur.get("category")):
                return None
        return {"error": f"Category {category!r} is reserved for the app's built-in skills; "
                         "pick another category (e.g. general or workflows).", "exit_code": 1}

    if action in ("add", "edit") and "category" in args and _into_app_folder(args.get("category")):
        return _into_app_folder(args.get("category"))

    if action == "add":
        if not name:
            return invalid_args("name is required for add. Provide the exact slug the user should see, "
                                "then report the returned name.")
        proc = args.get("procedure")
        if proc is None:
            proc = args.get("steps") or []
        if not proc and not args.get("body_extra") and not args.get("solution"):
            return invalid_args("procedure (or solution body) is required")
        _status_arg = "draft"
        _teacher = TRUSTED_TEACHER_SKILL.get()
        entry = _versioned("create", sm.add_skill,
            name=args.get("name"),
            description=(args.get("description") or args.get("title") or "").strip(),
            category=args.get("category") or "general",
            tags=args.get("tags") or [],
            platforms=args.get("platforms") or [],
            requires_toolsets=args.get("requires_toolsets") or [],
            fallback_for_toolsets=args.get("fallback_for_toolsets") or [],
            requires_any_toolsets=args.get("requires_any_toolsets") or [],
            when_to_use=(args.get("when_to_use") if args.get("when_to_use") is not None
                         else args.get("problem", "")),
            procedure=proc,
            pitfalls=args.get("pitfalls") or [],
            verification=args.get("verification") or [],
            status=_status_arg,
            version=args.get("version") or "1.0.0",
            # Agent can't mint privileged sources
            confidence=0.8,
            source=("teacher-escalation" if _teacher
                    else args.get("source") if args.get("source") in ("learned", "taught", "imported")
                    else "learned"),
            teacher_model=args.get("teacher_model"),
            owner=owner,
            title=args.get("title", ""),
            problem=args.get("problem", ""),
            solution=args.get("solution", ""),
            steps=args.get("steps") or [],
            outside_content=_run_read_outside(),
        )
        if entry.get("_deduped"):
            return {"results": (
                f"A near-identical skill already exists: `{entry['name']}` — not creating "
                f"a duplicate. View or edit it with action='view', name='{entry['name']}'."
            )}
        try:
            from src.automations.event_bus import fire_event
            fire_event("skill_added", owner)
        except Exception:
            logger.debug("skill_added event dispatch failed", exc_info=True)
        verify_hint = ""
        if entry.get("status") == "draft":
            verify_hint = (
                "\n\nThis skill is a DRAFT. Run through the procedure once to verify, "
                f"then publish with action='publish', name='{entry['name']}'."
            )
        lint_note = _skill_lint_note(sm, entry["name"], owner)
        return {"results": f"Created skill `{entry['name']}` — {entry.get('description','')}{verify_hint}{lint_note}"}

    if action == "edit":
        if not name:
            return invalid_args("name is required for edit")
        new_content = args.get("content")
        if not isinstance(new_content, str) or not new_content.strip():
            metadata_updates = {
                key: args[key] for key in (
                    "description", "category", "when_to_use", "version",
                    "tags", "platforms", "requires_toolsets", "requires_any_toolsets",
                    "fallback_for_toolsets", "procedure", "pitfalls", "verification",
                ) if key in args
            }
            if not metadata_updates:
                return invalid_args("content (full skill page) or an editable metadata field is required for edit")
            before = _skill_lint_before(sm, name, owner)
            before_fp = _content_fp(sm, name, owner)
            refused = _not_editable(sm, name, owner)
            if refused:
                return refused
            ok = _versioned("edit", sm.update_skill, name, metadata_updates, owner=owner)
            if not ok:
                return _update_failed(sm, name, owner, metadata_updates)
            _mark_if_outside(sm, name, owner)
            _demote = _agent_text_in_user_skill(sm, name, owner, before_fp) + _demote_unaudited_edit(sm, name, owner, before_fp)
            _requeue_audit_if_cleared(sm, name, owner)
            return {"results": f"Edited skill `{name}`.{_demote}{_skill_lint_note(sm, name, owner, before)}"}
        try:
            sk_new = Skill.from_markdown(new_content)
        except Exception as e:
            return invalid_args(f"Could not parse content as a skill page: {e}")
        sk_new.name = slugify(sk_new.name or name)
        if _into_app_folder(getattr(sk_new, "category", "")):
            return _into_app_folder(getattr(sk_new, "category", ""))
        existing = sm.load(owner=owner)
        match = next((s for s in existing if s.get("name") == name), None)
        if not match:
            return {"error": f"Skill {name!r} not found", "exit_code": 1}
        refused = _not_editable(sm, name, owner)
        if refused:
            return refused
        before = _skill_lint_before(sm, name, owner)
        sk_new.name = name
        before_fp = _content_fp(sm, name, owner)
        _updates = _keep_managed(_skill_dump(sk_new))
        ok = _versioned("edit", sm.update_skill, name, _updates, owner=owner)
        if not ok:
            return _update_failed(sm, name, owner, _updates)
        _mark_if_outside(sm, name, owner)
        _demote = _agent_text_in_user_skill(sm, name, owner, before_fp) + _demote_unaudited_edit(sm, name, owner, before_fp)
        _requeue_audit_if_cleared(sm, name, owner)
        return {"results": f"Edited skill `{name}`.{_demote}{_skill_lint_note(sm, name, owner, before)}"}

    if action == "patch":
        if not name:
            return invalid_args("name is required for patch")
        old = args.get("old_string")
        new_str = args.get("new_string", "")
        if not isinstance(old, str) or not old:
            return invalid_args("old_string is required and must be non-empty")
        if not isinstance(new_str, str):
            return invalid_args("new_string must be a string; use an empty string to remove text")
        md = sm.read_skill_md(name, owner=owner)
        if md is None:
            return {"error": f"Skill {name!r} not found", "exit_code": 1}
        refused = _not_editable(sm, name, owner)
        if refused:
            return refused
        count = md.count(old)
        if count == 0:
            return {"error": "old_string not found in the skill page", "exit_code": 1}
        if count > 1:
            return {"error": f"old_string is ambiguous (appears {count} times). Make it more specific.", "exit_code": 1}
        new_md = md.replace(old, new_str, 1)
        try:
            sk_new = Skill.from_markdown(new_md)
        except Exception as e:
            return {"error": f"Patched content is not a valid skill page: {e}", "exit_code": 1}
        if _into_app_folder(getattr(sk_new, "category", "")):
            return _into_app_folder(getattr(sk_new, "category", ""))
        try:
            old_name = Skill.from_markdown(md).name
        except Exception:
            old_name = sk_new.name
        if (sk_new.name or "") != (old_name or ""):
            return invalid_args(f"patch cannot rename a skill (name stays {name}); patch other fields only.",
                                reason="validation", field="name")
        before = _skill_lint_before(sm, name, owner)
        sk_new.name = name
        before_fp = _content_fp(sm, name, owner)
        _updates = _keep_managed(_skill_dump(sk_new))
        ok = _versioned("patch", sm.update_skill, name, _updates, owner=owner)
        if not ok:
            return _update_failed(sm, name, owner, _updates)
        _mark_if_outside(sm, name, owner)
        _demote = _agent_text_in_user_skill(sm, name, owner, before_fp) + _demote_unaudited_edit(sm, name, owner, before_fp)
        _requeue_audit_if_cleared(sm, name, owner)
        return {"results": f"Patched skill `{name}`.{_demote}{_skill_lint_note(sm, name, owner, before)}"}

    if action == "publish":
        if not name:
            return invalid_args("name is required for publish")
        all_skills = sm.load(owner=owner)
        match = next((s for s in all_skills if s.get("name") == name), None)
        if not match:
            return {"error": f"Skill {name!r} not found", "exit_code": 1}
        if (_agent_publish_needs_audit(owner) and not is_trusted_builtin(match)
                and str(match.get("audit_verdict") or "").lower() != "pass"):
            return {"error": (f"`{name}` has not passed its skill audit yet, so it stays a draft "
                              "(automatic skill approval is off). The user can publish it from "
                              "the Skills panel, or it is published once the audit passes."),
                    "exit_code": 1}
        updates = {"status": "published"}
        if not sm.update_skill(name, updates, owner=owner):
            return {"error": "Skill could not be published; no update was saved.", "exit_code": 1}
        return {"results": f"Published `{name}`. Automatic use remains subject to skill audit and approval settings."}

    if action == "delete":
        if not name:
            return invalid_args("name is required for delete")
        # delete = Trash (binned, restorable); built-ins refused; orphan Skills/ pages trashed
        row = _skill_row(name)
        if row is not None and is_trusted_builtin(row):
            return _builtin_delete_refusal(name)
        if row is None:
            if sm.trash_orphan_page(name, owner):
                return {"results": f"`Skills/{name}.md` read as no skill (no skill entry); moved the page to the "
                                   "wiki Trash (restorable there)."}
            return {"error": f"Skill {name!r} not found", "exit_code": 1, "reason": "not_found"}
        if row.get("status") == "binned":
            return {"error": f"Skill `{name}` is already in the Trash (the user restores or deletes it there).",
                    "exit_code": 1, "reason": "already_binned"}
        if not sm.archive_skill(row.get("name") or name, owner=owner):
            return {"error": f"Skill {name!r} not found", "exit_code": 1, "reason": "not_found"}
        try:
            from src.skills import trash as skill_trash
            skill_trash.remember_status(owner, row.get("name") or name, row.get("status"))
        except Exception:
            logger.debug("skill pre-bin status not recorded", exc_info=True)
        return {"results": f"Moved skill `{name}` to the Trash (no longer used; its page stays until the Trash "
                           "deletes it for good). The user can restore it there."}

    if action == "search":
        query = (args.get("query") or "").strip()
        if not query:
            return invalid_args("query is required for search")
        skills = sm.load(owner=owner)
        results = sm.get_relevant_skills(query, skills, max_items=len(skills) or 1)
        if not results:
            return {"results": "No matching skills found.", "skill_trusted_result": True}
        total = len(results)
        try:
            limit = max(0, int(args.get("limit") or 0))
        except (TypeError, ValueError):
            limit = 0
        if limit:
            results = results[:limit]
        lines = [f"{total} matching skill(s)" + (f", the best {len(results)} shown (limit=0 lists all)"
                                                 if len(results) < total else "") + ":"]
        for sk in results:
            proc = sk.get("procedure") or sk.get("steps") or []
            steps_str = " → ".join(proc)
            lines.append(f"**{sk['name']}**: {sk.get('description','')}\n  When: {sk.get('when_to_use','')}\n  Steps: {steps_str}")
        return {"results": "\n\n".join(lines),
                "skill_trusted_result": not any(skill_from_outside(sk) for sk in results)}

    return invalid_args(f"Unknown action: {action!r}. "
                        "Use one of: list, view, view_ref, add, edit, patch, publish, delete, search.")


def _builtin_delete_refusal(name: str) -> Dict:
    return {"error": (f"`{name}` is a built-in skill: app-managed and read-only, so it can't be deleted or "
                      "binned (the app reinstalls it). To change it, copy it (action='add' with a new name); "
                      "to stop skills in chats, the Skills window's Skills in chats switch."),
            "exit_code": 1, "reason": "builtin_read_only"}


def is_trusted_builtin(skill) -> bool:
    from src.skills.store import is_trusted_builtin as _trusted
    return _trusted(skill)


def _not_editable(sm, name: str, owner) -> Optional[Dict]:
    """Why caller can't edit ``name``; None if own."""
    rows = [s for s in sm.load(owner=owner) if s.get("name") == name]
    if not rows:
        return None
    if any((s.get("owner") or "") == (owner or "") and not is_trusted_builtin(s) for s in rows):
        return None
    if any(is_trusted_builtin(s) for s in rows):
        return {"error": (f"`{name}` is a built-in skill and is read-only. To change it, copy it to a "
                          f"user skill: action='add' with a new name (view `{name}` for its text), "
                          "then edit that one."),
                "exit_code": 1, "reason": "builtin_read_only"}
    return {"error": f"`{name}` is not one of your skills, so it can't be edited here.",
            "exit_code": 1, "reason": "not_owner"}


def skill_edit_refusal(content: Any, owner: Optional[str] = None) -> Optional[Dict]:
    """sure-to-get refusal for skill edit / patch (delete: a built-in), else None."""
    try:
        args = tool_args(content)
    except ValueError:
        return None
    action = str(args.get("action") or "").strip().lower()
    if action not in ("edit", "patch", "delete"):
        return None
    name = str(args.get("name") or args.get("skill_id") or "").strip()
    if not name:
        return None
    try:
        from src.skills.store import SkillsManager
        from src.constants import DATA_DIR
        sm = SkillsManager(DATA_DIR)
        if action == "delete":
            rows = [s for s in sm.load(owner=owner) if s.get("name") == name]
            if rows and all(is_trusted_builtin(s) for s in rows):
                return _builtin_delete_refusal(name)
            return None
        if not any(s.get("name") == name for s in sm.load(owner=owner)):
            return {"error": f"Skill {name!r} not found", "exit_code": 1, "reason": "not_found"}
        return _not_editable(sm, name, owner)
    except Exception:
        return None


def _update_failed(sm, name: str, owner, updates: Dict) -> Dict:
    """Real reason update_skill saved nothing (it returns only False)."""
    refused = _not_editable(sm, name, owner)
    if refused:
        return refused
    from src.skills.format import slugify
    row = next((s for s in sm.load(owner=owner) if s.get("name") == name), None)
    if row is None:
        return {"error": f"Skill {name!r} not found (it may have been deleted or renamed meanwhile).",
                "exit_code": 1, "reason": "not_found"}
    category = updates.get("category") or row.get("category") or "general"
    new_name = slugify(updates.get("name") or name)
    if category != row.get("category") or new_name != name:
        return {"error": (f"Nothing saved: field category={category!r} would move the skill onto an "
                          f"existing skill folder ({category}/{new_name}). Keep the category, or pick "
                          "another one."),
                "exit_code": 1, "reason": "validation", "field": "category"}
    return {"error": f"Nothing saved: the skill store refused the update of `{name}`; view it and retry.",
            "exit_code": 1, "reason": "store_refused"}


def _record_view(sm, row, owner, via: str) -> None:
    """Opening skill counts as use."""
    if not row or not row.get("name"):
        return
    try:
        from src.skills.store import record_used_in_turn
        record_used_in_turn([row["name"]], via, owner=owner)
    except Exception:
        logger.debug("skill turn use not recorded", exc_info=True)


def _versioned(op: str, fn, *args, **kwargs):
    with _writer(op):
        return fn(*args, **kwargs)


def _writer(op: str):
    """Version attribution for agent skill write."""
    from src.skills import history as skill_history
    return skill_history.actor("teacher" if TRUSTED_TEACHER_SKILL.get() else "agent", op=op,
                               outside=_run_read_outside())


def _run_read_outside() -> bool:
    """Running tool's run read outside content?"""
    try:
        from src.tools.execution import run_taint_seen
        return run_taint_seen()
    except Exception:
        return True  # fail closed: unknown = outside


def _mark_if_outside(sm, name: str, owner) -> None:
    """Edit by tainted run marks skill from outside (sticky)."""
    if _run_read_outside():
        try:
            sm.mark_outside_content(name, owner=owner)
        except Exception:
            logger.warning("skill %s not marked as from outside content", name, exc_info=True)


def _agent_publish_needs_audit(owner) -> bool:
    """Approval off: agent may only publish audited text."""
    try:
        from src.skills.store import _approval_policy
        auto_approve, _ = _approval_policy(owner)
    except Exception:
        auto_approve = True
    return not auto_approve


def _content_fp(sm, name, owner):
    try:
        return sm.content_fingerprint(name, owner)
    except Exception:
        return None


def _agent_text_in_user_skill(sm, name, owner, before_fp=None) -> str:
    try:
        from src.skills import history as skill_history
        with _writer("edit"):
            if skill_history.current().get("author") == "user":
                return ""
        if before_fp is None or _content_fp(sm, name, owner) == before_fp:
            return ""
        row = next((s for s in sm.load(owner=owner) if s.get("name") == name), None)
        if not row or str(row.get("source") or "").strip().lower() != "user":
            return ""
        sm.update_skill(name, {"source": "learned"}, owner=owner)
        return " It now holds agent text, so it is offered only once it passes its audit."
    except Exception:
        logger.debug("user skill source change after agent edit failed", exc_info=True)
    return ""


def _demote_unaudited_edit(sm, name, owner, before_fp=None) -> str:
    """verdict-clearing agent edit sends published skill back to draft (approval off)."""
    if not _agent_publish_needs_audit(owner):
        return ""
    try:
        row = next((s for s in sm.load(owner=owner) if s.get("name") == name), None)
        if not row or is_trusted_builtin(row):
            return ""
        content_changed = before_fp is not None and _content_fp(sm, name, owner) != before_fp
        if row.get("source") == "teacher-escalation" and content_changed:
            sm.update_skill(name, {"status": "draft", "source": "learned"}, owner=owner)
            return (" It is a draft until it passes its audit (automatic skill "
                    "approval is off; the edit replaced the teacher's text).")
        if row.get("status") == "published" and not row.get("audit_verdict"):
            sm.update_skill(name, {"status": "draft"}, owner=owner)
            return (" It is a draft again until it passes its audit "
                    "(automatic skill approval is off).")
    except Exception:
        logger.debug("skill demote after edit failed", exc_info=True)
    return ""


def _skill_lint_note(sm, name: str, owner, before=None) -> str:
    """Lint findings a write introduced."""
    try:
        from src.skills.lint import format_for_agent, introduced, lint_skill
        from src.skills.howto import lines as howto_lines
        skills = sm.load(owner=owner)
        current = next((s for s in skills if s.get("name") == name), None)
        if not current:
            return ""
        others = [s for s in skills if not is_trusted_builtin(s)]
        after = lint_skill(current, others=others,
                           injected_text="\n".join(howto_lines([current])))
        found = introduced(before or [], after)
        note = format_for_agent(found)
        return ("\n\n" + note) if note else ""
    except Exception:
        logger.debug("skill lint note failed", exc_info=True)
        return ""


def _requeue_audit_if_cleared(sm, name, owner) -> None:
    try:
        row = next((s for s in sm.load(owner=owner) if s.get("name") == name), None)
        if row and not row.get("audit_verdict") and row.get("status") != "binned":
            from src.automations.event_bus import fire_event
            fire_event("skill_added", owner)
    except Exception:
        logger.debug("skill re-audit dispatch failed", exc_info=True)


def _skill_lint_before(sm, name: str, owner):
    try:
        from src.skills.lint import lint_skill
        skills = sm.load(owner=owner)
        current = next((s for s in skills if s.get("name") == name), None)
        if not current:
            return []
        return lint_skill(current, others=[s for s in skills if not is_trusted_builtin(s)])
    except Exception:
        return []


def _keep_managed(updates: Dict) -> Dict:
    """Status, confidence, source, teacher, owner keep stored values."""
    for key in ("status", "confidence", "source", "teacher_model", "owner"):
        updates.pop(key, None)
    return updates


def _skill_dump(sk) -> Dict:
    """Parsed Skill -> `update_skill` kwargs."""
    return {
        "name": sk.name,
        "description": sk.description,
        "version": sk.version,
        "category": sk.category,
        "tags": sk.tags,
        "platforms": sk.platforms,
        "requires_toolsets": sk.requires_toolsets,
        "requires_any_toolsets": sk.requires_any_toolsets,
        "fallback_for_toolsets": sk.fallback_for_toolsets,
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
    }


# ── automations (find_automations, save_automation, control_automation, overnight_queue, continue_later) ───

def _automation_date_utc(value, tz=None):
    """Advertised one-off ISO datetime -> DB naive UTC."""
    from datetime import datetime, timezone
    if not isinstance(value, str) or not value.strip():
        raise _AutomationArgsError("scheduled_date is required for a one-off automation")
    try:
        parsed = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError as exc:
        raise _AutomationArgsError("scheduled_date must be an ISO datetime") from exc
    if parsed.tzinfo is None:
        from src.automations.scheduler import default_automation_timezone
        from src.settings.user_time import server_zone_name, user_zone_name
        zone = str(tz or "").strip() or default_automation_timezone() or user_zone_name() or server_zone_name()
        if zone and zone.upper() != "UTC":
            from zoneinfo import ZoneInfo
            try:
                parsed = parsed.replace(tzinfo=ZoneInfo(zone))
            except Exception as exc:
                raise ValueError(f"Unknown timezone {zone!r}") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed

def _automation_structured_schedule(args, fallback_time=None):
    """Unambiguous day fields -> scheduler's legacy format."""
    if 'day_of_month' in args:
        day = args['day_of_month']
        if isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 31:
            raise _AutomationArgsError('day_of_month must be an integer from 1 to 31')
        if ('weekdays' in args or args.get('scheduled_day') is not None
                or args.get('cron_expression') or args.get('schedule') not in (None, 'monthly')
                or args.get('trigger_type', 'schedule') != 'schedule'):
            raise _AutomationArgsError('day_of_month is only for monthly schedules; omit other day fields')
        return {**args, 'schedule': 'monthly', 'scheduled_day': day}
    if 'weekdays' not in args:
        return args
    days = args['weekdays']
    names = ('sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday')
    if not isinstance(days, list) or not days or any(not isinstance(d, str) or d not in names for d in days):
        raise _AutomationArgsError('weekdays must contain weekday names from monday through sunday')
    if args.get('cron_expression') or args.get('scheduled_day') is not None:
        raise _AutomationArgsError('Use weekdays or cron_expression/scheduled_day, not both')
    if args.get('trigger_type', 'schedule') != 'schedule' or args.get('schedule') == 'once':
        raise _AutomationArgsError('weekdays requires a recurring schedule trigger')
    from datetime import datetime
    clock = args.get('scheduled_time', fallback_time)
    try:
        parsed = datetime.strptime(clock, '%H:%M')
    except (TypeError, ValueError) as exc:
        raise _AutomationArgsError('scheduled_time in HH:MM is required with weekdays') from exc
    cron_days = ','.join(str(n) for n in sorted({names.index(d) for d in days}))
    return {**args, 'schedule': 'cron', 'scheduled_time': parsed.strftime('%H:%M'),
            'cron_expression': f'{parsed.minute} {parsed.hour} * * {cron_days}'}


_AUTOMATION_LEGACY_ENUMS = frozenset({"once", "daily", "weekly", "monthly", "cron"})
_AUTOMATION_LEGACY_FIELDS = AUTOMATION_LEGACY_SCHEDULE_FIELDS
_AUTOMATION_EXAMPLES = {
    "create": ("save_automation", '{"action": "create", "name": "Tech news", "prompt": "Summarise the 5 most '
               'important tech news stories of the last 24 hours, one line each with a link.", "when": '
               '"every weekday 07:30", "tools": ["web"], "deliver": "inbox"}'),
    "edit": ("save_automation", '{"action": "edit", "automation_id": "<id>", "when": "daily 08:00"}'),
    "list": ("find_automations", '{"action": "list"}'),
    "get": ("find_automations", '{"action": "get", "automation_id": "<id>"}'),
    "versions": ("find_automations", '{"action": "versions", "automation_id": "<id>"}'),
    "audit": ("find_automations", '{"action": "audit"}'),
    "run_now": ("control_automation", '{"action": "run_now", "automation_id": "<id>", "wait": true}'),
    "test": ("control_automation", '{"action": "test", "automation_id": "<id>"}'),
    "rollback": ("control_automation", '{"action": "rollback", "automation_id": "<id>", "version": 3}'),
    "review_updates": ("control_automation", '{"action": "review_updates"}'),
    "continue_later": ("continue_later", '{"after": "in 30m", "notes": "Done: pages 1-3. Left: pages 4-6."}'),
    "queue": ("overnight_queue", '{"action": "list"}'),
    "queue_add": ("overnight_queue", '{"action": "add", "job_kind": "podcast", "job": {"url": "https://..."}}'),
    "queue_cancel": ("overnight_queue", '{"action": "cancel", "job_id": "<id>"}'),
}
_AUTOMATION_EXAMPLES["preview"] = ("save_automation",
                                   _AUTOMATION_EXAMPLES["create"][1].replace('"create"', '"preview"', 1))
for _a in ("pause", "resume", "delete"):
    _AUTOMATION_EXAMPLES[_a] = ("control_automation", f'{{"action": "{_a}", "automation_id": "<id>"}}')
_AUTOMATION_RESULT_OBJECT = (r"(?:me\s+)?(?:(?:the|this|that|a|an|my|your|today'?s)\s+)?"
                       r"(?:results?|summary|summaries|brief(?:ing)?|report|digest|answer|output|findings"
                       r"|update|overview|it|them)\b")
_SELF_DELIVERY = {
    "app": re.compile(r"\b(?:push|send|text)\s+" + _AUTOMATION_RESULT_OBJECT
                      + r"[^.\n]{0,40}\bto\s+(?:my\s+)?phone\b"
                      r"|\b(?:push|send|text)\s+(?:it\s+)?to\s+my\s+phone\b", re.I),
    "notification": re.compile(r"\bnotify\s+me\s+(?:with|of|about)\s+" + _AUTOMATION_RESULT_OBJECT
                               + r"|\bsend\s+(?:me\s+)?a\s+(?:push\s+|browser\s+)?notification\s+(?:with|of|about)\b"
                               r"|\b(?:push|send)\s+" + _AUTOMATION_RESULT_OBJECT
                               + r"[^.\n]{0,20}\bas\s+a\s+(?:push\s+|browser\s+)?notification\b", re.I),
    "email": re.compile(r"\bsend_email\b|\be-?mail\s+me\b|\b(?:send|e-?mail|mail|forward)\s+"
                        + _AUTOMATION_RESULT_OBJECT + r"[^.\n]{0,60}"
                        r"(?:\bto\s+me\b|\bto\s+my\s+(?:e-?mail|inbox|address)\b|\b(?:by|via)\s+e-?mail\b)", re.I),
}
_AUTOMATION_RUN_WAIT_CAP_SECONDS = 300
_AUTOMATION_RUN_POLL_SECONDS = 1.0
_AUTOMATION_HIDDEN_TOOLS = frozenset({"ask_user", "request_tools",
                                "set_delivery", "send_user"}) | PLAN_TOOLS
_AUTOMATION_RUN_EXTRA_LINE = ("Every run also has: send_user (its message to the user), set_delivery (how that "
                        "run's message is delivered) and the planning tools (update_steps, log_plan_item, update_acceptance; its "
                        "checklist); ask_user never (nobody is watching).")
_AUTOMATION_UNPINNED_OFFER_LINE = ("Each run is offered the tools above (and the reviewed ones) that fit its prompt, "
                             "picked per run; tools not listed here are not offered.")


def _automation_families_of(automation):
    from src.automations.tool_families import automation_families
    return automation_families(automation)


def _automation_tool_lines(perms, pinned, agent_run=True) -> list:
    """"Tools:" line plus reviewed / fixed run tools."""
    perms = perms or {}
    tools = [t for t in (perms.get("tools") or []) if t not in _AUTOMATION_HIDDEN_TOOLS]
    lines = ["Tools: " + (", ".join(tools) if tools else "none beyond answering")]
    if not agent_run:
        return lines
    review = [t for t in (perms.get("review_tools") or []) if t not in _AUTOMATION_HIDDEN_TOOLS]
    if review and not pinned:
        lines.append("Reviewed each call (writes and code): " + ", ".join(review))
    offer = perms.get("run_offer")
    if pinned and offer is not None:
        lines.append("Each run is offered exactly: " + (", ".join(offer) or "no tools")
                     + "; ask_user never (nobody is watching).")
        return lines
    lines.append(_AUTOMATION_RUN_EXTRA_LINE)
    if not pinned:
        lines.append(_AUTOMATION_UNPINNED_OFFER_LINE)
    return lines


from src.constants import AUTOMATION_EVENTS as _AUTOMATION_EVENTS  # noqa: E402


class _AutomationToolError(ValueError):
    """Validation error whose reply carries example call."""


class _AutomationArgsError(_AutomationToolError):
    """model's args rejected before anything ran (result flagged invalid_input)."""


class _AutomationRefused(_AutomationToolError):
    """Not allowed (permission, limit): no example call (another shape won't help)."""


def _automation_error(message, action, args=None, *, example=True) -> Dict:
    """Error plus an example call fitting what failed (trigger kind / type / job kind of ``args``)."""
    if not example:
        return {"error": message, "exit_code": 1}
    fitted = None
    if isinstance(args, dict):
        from src.tools.impl.automation_tools import error_example
        fitted = error_example(action, args)
    tool, example_text = fitted or _AUTOMATION_EXAMPLES.get(action) or _AUTOMATION_EXAMPLES["create"]
    return {"error": f"{message}\nExample: {tool} {example_text}", "exit_code": 1}


def _automation_invalid(message, action, args=None) -> Dict:
    return invalid_args(_automation_error(message, action, args)["error"])


def _automation_target_kind(target: str) -> str:
    target = target or "session"
    if target == "email" or target.startswith("email:"):
        return "email"
    return target


def _automation_self_delivery(prompt, target):
    """(same_target, other_targets) prompt tells run to deliver to itself."""
    text = str(prompt or "")
    kind = _automation_target_kind(target)
    hits = {k for k, rx in _SELF_DELIVERY.items() if rx.search(text)}
    if kind.startswith("mcp__") and kind in text:
        hits.add(kind)
    return kind in hits, sorted(hits - {kind})


_AUTOMATION_PUSH_HINT = "the run sets heading/priority with set_delivery push"
_AUTOMATION_TARGET_LABELS = {"email": "email", "notification": "a notification",
                       "session": "the automation's chat", "app": "the Outis app",
                       "inbox": "Results (Running > Activity)"}


def _automation_target_label(kind) -> str:
    if str(kind).startswith("chat:"):
        return "another chat"
    return _AUTOMATION_TARGET_LABELS.get(kind, kind)


def automation_self_delivery_warnings(prompt, target) -> list:
    """self-delivery check as plain warnings for Automations UI."""
    target = target or "session"
    same, other = _automation_self_delivery(prompt, target)
    kind = _automation_target_kind(target)
    out = []
    if same:
        out.append(f"The prompt tells the run to deliver its result via {_automation_target_label(kind)}, "
                   "but Delivery already sends the final answer there, so it would arrive twice. Remove the "
                   "delivery instructions from the prompt"
                   + (f"; {_AUTOMATION_PUSH_HINT}." if kind == "app" else "."))
    for hit in other:
        label = _automation_target_label(hit)
        fix = f"Set Delivery to {label} and remove that instruction from the prompt" \
              + (f"; {_AUTOMATION_PUSH_HINT}." if hit == "app" else ".")
        out.append(f"The prompt tells the run to send its result via {label} itself, but Delivery is "
                   f"{_automation_target_label(kind)}. {fix}")
    return out


def _automation_zone(tz=None):
    from src.automations.schedule import _zone
    zone, label, name = _zone(tz)
    return zone, label, name


def _automation_local(dt, tz=None) -> str:
    from datetime import timezone as _tz
    if dt is None:
        return "-"
    try:
        zone, _, _ = _automation_zone(tz)
    except ValueError:
        zone = _tz.utc
    aware = dt if dt.tzinfo else dt.replace(tzinfo=_tz.utc)
    return aware.astimezone(zone).strftime("%a %Y-%m-%d %H:%M")


def _automation_fields_of(automation) -> Dict:
    return {"schedule": automation.schedule, "scheduled_time": automation.scheduled_time,
            "scheduled_day": automation.scheduled_day, "scheduled_date": automation.scheduled_date,
            "cron_expression": automation.cron_expression}


def _automation_same_schedule(fields, automation) -> bool:
    """Same runs (cron: expression; once: moment), whatever display clock either keeps."""
    from src.automations.schedule import _as_utc
    kind = fields.get("schedule")
    if kind != automation.schedule:
        return False
    if kind == "cron":
        return fields.get("cron_expression") == automation.cron_expression
    if kind == "once":
        a, b = _as_utc(fields.get("scheduled_date")), _as_utc(automation.scheduled_date)
        return a is not None and b is not None and a.replace(second=0, microsecond=0) == b.replace(second=0, microsecond=0)
    return all(fields.get(c) == getattr(automation, c) for c in _automation_fields_of(automation))


def _automation_check_clock(value, what="scheduled_time"):
    from datetime import datetime
    try:
        return datetime.strptime(str(value), "%H:%M").strftime("%H:%M")
    except (TypeError, ValueError):
        raise _AutomationArgsError(f"{what} must be HH:MM (24h), got {value!r}")


def _automation_legacy_schedule(args, base, fallback_clock=None, tz_name=None):
    """Schedule fields from legacy fields merged over ``base``. New kind starts empty (clock kept)."""
    if args.get("day_of_week") is not None and "weekdays" not in args:
        day = args["day_of_week"]
        if isinstance(day, str) and day.strip().lower() in _AUTOMATION_DAY_NAMES:
            args = {**args, "weekdays": [_AUTOMATION_DAY_NAMES[day.strip().lower()]]}
        else:
            raise _AutomationArgsError(f"day_of_week must be a weekday name such as \"friday\", got {day!r}; "
                                 "or use schedule \"every fri 14:00\"")
    if args.get("schedule") == "daily" and "weekdays" in args:
        args = {k: v for k, v in args.items() if k != "schedule"}
    if "weekdays" in args or "day_of_month" in args:
        args = _automation_structured_schedule({"trigger_type": "schedule", **args}, fallback_time=fallback_clock)
    new_kind = args.get("schedule")
    if not new_kind and not base.get("schedule"):
        new_kind = ("cron" if args.get("cron_expression") else "once" if args.get("scheduled_date")
                    else "daily" if args.get("scheduled_time") is not None else None)
    if new_kind and base.get("schedule") and new_kind != base.get("schedule"):
        base = {"scheduled_time": base.get("scheduled_time") or fallback_clock}
    schedule = new_kind or base.get("schedule")
    if (schedule == "cron" and args.get("scheduled_time") is not None
            and args.get("cron_expression") is None):
        clock = _automation_check_clock(args["scheduled_time"])
        fields = (base.get("cron_expression") or "").split()
        # interval cron (*/15, * ...) has no clock: refuse, don't make it daily
        if len(fields) != 5 or "*" in fields[0] or "*" in fields[1]:
            raise _AutomationToolError(
                f"This automation's cron ({base.get('cron_expression') or 'none'}) has no single time to change; "
                "give the whole new schedule instead, e.g. schedule \"daily 08:00\" or a cron_expression")
        hour, minute = (int(x) for x in clock.split(":"))
        args = {**args, "scheduled_time": clock,
                "cron_expression": " ".join([str(minute), str(hour), *fields[2:]])}
    out = dict(base)
    if schedule is not None:
        out["schedule"] = schedule
    for field in ("scheduled_time", "scheduled_day", "cron_expression"):
        if args.get(field) is not None:
            out[field] = args[field]
    if "scheduled_date" in args:
        if args.get("scheduled_date") and out.get("schedule") != "once":
            raise _AutomationToolError("scheduled_date is only for schedule=once; use day_of_month and scheduled_time "
                                 "for monthly automations, or weekdays and scheduled_time for weekly automations")
        out["scheduled_date"] = _automation_date_utc(args["scheduled_date"], args.get("timezone") or tz_name)
    return out


_AUTOMATION_DAY_NAMES = {
    **{d: d for d in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")},
    "mon": "monday", "tue": "tuesday", "tues": "tuesday", "wed": "wednesday", "thu": "thursday",
    "thur": "thursday", "thurs": "thursday", "fri": "friday", "sat": "saturday", "sun": "sunday",
}


def _automation_check_fields(fields, tz_name):
    """Validate schedule fields, return next_run (naive UTC); refuse schedule that won't run."""
    from src.automations.scheduler import compute_next_run
    schedule = fields.get("schedule")
    if schedule not in _AUTOMATION_LEGACY_ENUMS:
        raise _AutomationArgsError("schedule is required, e.g. \"every weekday 07:00\", \"daily 07:30\", "
                             "\"in 2h\", \"once 2026-10-10 09:00\"" if not schedule
                             else f"Unknown schedule {schedule!r}")
    day = fields.get("scheduled_day")
    if schedule in ("daily", "weekly", "monthly"):
        if fields.get("scheduled_time") is None:
            raise _AutomationArgsError(f"A {schedule} schedule needs a time: give scheduled_time (HH:MM) or a "
                                 "schedule phrase such as \"monthly 1 09:00\"")
        fields["scheduled_time"] = _automation_check_clock(fields.get("scheduled_time"))
    if schedule == "weekly" and (isinstance(day, bool) or not isinstance(day, int) or not 0 <= day <= 6):
        raise _AutomationArgsError("A weekly schedule needs a weekday: use schedule \"every fri 14:00\" "
                             "(or weekdays [\"friday\"] with scheduled_time)")
    if schedule == "monthly" and (isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 31):
        raise _AutomationArgsError("A monthly schedule needs day_of_month 1..31: use schedule \"monthly 1 09:00\"")
    if schedule == "once" and fields.get("scheduled_date") is None:
        raise _AutomationArgsError("scheduled_date is required for a one-off automation (or use schedule \"tomorrow 09:00\")")
    if schedule == "cron":
        from src.automations.schedule import validate_cron
        try:
            validate_cron(fields.get("cron_expression"))
        except ValueError as exc:
            raise _AutomationArgsError(f"A valid cron_expression is required for schedule=cron: {exc}") from None
    next_run = compute_next_run(schedule, fields.get("scheduled_time"), day, fields.get("scheduled_date"),
                                cron_expression=fields.get("cron_expression"), tz_name=tz_name)
    if next_run is None:
        if schedule == "once":
            raise _AutomationArgsError("scheduled_date must be in the future")
        raise _AutomationArgsError("This schedule never runs; check the time and days")
    return next_run


def _automation_schedule_fields(args, *, base=None, tz_name=None, fallback_clock=None):
    """(fields, warnings) for requested schedule, or (None, []) if no change."""
    from datetime import datetime
    warnings = []
    phrase = args.get("schedule")
    legacy_keys = [k for k in _AUTOMATION_LEGACY_FIELDS if k in args] + (
        ["day_of_week"] if args.get("day_of_week") is not None else [])
    if isinstance(phrase, str) and phrase.strip() and phrase.strip().lower() not in _AUTOMATION_LEGACY_ENUMS:
        from src.automations.schedule import parse_schedule
        tz = args.get("timezone") or tz_name
        try:
            parsed = parse_schedule(phrase, tz)
        except ValueError as exc:
            raise _AutomationArgsError(str(exc))
        if legacy_keys:
            warnings.append(f"Ignored {', '.join(legacy_keys)}: the schedule phrase sets the whole schedule.")
        if parsed.get("note"):
            warnings.append(parsed["note"])
        date = parsed.get("scheduled_date")
        fields = {"schedule": parsed["schedule"], "scheduled_time": parsed.get("scheduled_time"),
                  "scheduled_day": parsed.get("scheduled_day"), "cron_expression": parsed.get("cron_expression"),
                  "scheduled_date": datetime.fromisoformat(date.replace("Z", "")) if date else None}
        return fields, warnings
    if phrase is None and not legacy_keys:
        return None, warnings
    if isinstance(phrase, str):
        args = {**args, "schedule": phrase.strip().lower() or None}
    return _automation_legacy_schedule(args, dict(base or {}), fallback_clock, tz_name), warnings


def _automation_timezone(args, current_tz):
    """Zone schedule times are read in; recurring always automation timezone."""
    tz = str(args.get("timezone") or "").strip()
    if tz:
        _automation_zone(tz)
    return tz or current_tz


def _automation_check_zone(args, fields, automation_tz):
    """Refuse timezone differing from automation zone unless one-off ("UTC" == "")."""
    from src.automations.schedule import same_zone
    tz = str(args.get("timezone") or "").strip()
    if tz and not same_zone(tz, automation_tz) and (fields or {}).get("schedule") != "once":
        raise _AutomationArgsError(f"timezone applies only to one-off times; recurring automations use the automation "
                             f"timezone ({automation_tz or 'UTC'}, Settings > Automations). Omit timezone.")


def _automation_cron_clock(automation):
    if automation.schedule == "cron":
        parts = (automation.cron_expression or "").split()
        if len(parts) == 5 and parts[0].isdigit() and parts[1].isdigit():
            return f"{int(parts[1]):02d}:{int(parts[0]):02d}"
        return None
    return automation.scheduled_time


def _automation_permissions_for(automation_like) -> Dict:
    try:
        from src.automations.info import automation_permissions
        return automation_permissions(automation_like)
    except Exception:
        logger.debug("automation permissions unavailable", exc_info=True)
        return {"tools": [], "backends": [], "unattended_tools": [], "review_tools": []}


def _automation_require_admin(owner, automation_type, action):
    from src.automations.action_policy import is_admin_only_automation_action, owner_has_admin_automation_privileges
    if is_admin_only_automation_action(automation_type, action) and not owner_has_admin_automation_privileges(owner):
        raise _AutomationRefused(f"Not saved: action '{action}' needs an admin account. Tell the user; don't retry.")


def _automation_refuse_data_backup(automation_type, action):
    """Data Backup automations set on Data page only."""
    if automation_type == "action" and action == "data_backup":
        raise _AutomationToolError("Scheduled backups are set on Settings > Data.")


def _automation_family_args(args):
    """(family ids or None, unknown) from ``tools`` arg."""
    if args.get("tools") is None:
        return None, []
    from src.automations.tool_families import resolve_family_ids
    value = args["tools"]
    if not isinstance(value, (list, str)):
        raise _AutomationArgsError("tools must be a list of tool family ids, e.g. [\"web\", \"tasks_read\"]")
    ids, unknown = resolve_family_ids(value)
    if unknown:
        from src.automations.tool_families import family_catalog
        valid = [f["id"] for f in family_catalog() if f.get("available")]
        raise _AutomationArgsError(f"Unknown tool families: {', '.join(unknown)}. Available: {', '.join(valid)}")
    return ids, []


def _automation_review_families(sealed, ids, owner=None, tool_names=None) -> list:
    """Families whose picked tools seal put in review tier."""
    try:
        review = set(json.loads(sealed)["authority"].get("review_tools") or ())
        from src.automations.tool_families import review_family_tools
        return list(review_family_tools(ids, review, owner, tool_names))
    except Exception:
        return []


def _automation_seal(prompt, automation_type, action, owner, families=None, tool_names=None, outside_tools=None):
    """(sealed JSON, permissions, missing tools, review families); ``missing`` always empty."""
    from types import SimpleNamespace
    from src.automations.info import seal_automation_authority_compat
    sealed = seal_automation_authority_compat(prompt, automation_type, action, owner=owner, tool_families=families,
                                        tool_names=tool_names, outside_tools=outside_tools)
    perms = _automation_permissions_for(SimpleNamespace(
        request_authority_json=sealed, prompt=prompt, automation_type=automation_type, action=action, owner=owner,
        tool_families=json.dumps(families) if families is not None else None,
        tool_names=json.dumps(tool_names) if tool_names else None, outside_tools=outside_tools))
    missing, review = [], []
    if families is not None and (automation_type or "llm") == "llm":
        review = _automation_review_families(sealed, families, owner, tool_names)
        try:
            from src.automations.tool_families import tools_for_families
            wanted = set(tools_for_families(families, owner, tool_names))
            sealed_auth = json.loads(sealed)["authority"]
            have = {g.get("tool") for g in sealed_auth.get("grants") or () if isinstance(g, dict)}
            have |= set(sealed_auth.get("review_tools") or ())
            from src.tools.turn_contract import canonical_tool
            perms["turn_capped"] = sorted(t for t in wanted if canonical_tool(t) not in have
                                          and t not in _AUTOMATION_HIDDEN_TOOLS)
        except Exception:
            logger.debug("capped family tools unavailable", exc_info=True)
    elif families is None and (automation_type or "llm") == "llm":
        try:
            from src.automations.tool_families import family_catalog
            from src.tools.turn_contract import canonical_tool
            from src.automations.script_check import _tool_policy_and_disabled
            off = set(_tool_policy_and_disabled())
            wanted = {t for f in family_catalog(owner) if f.get("available") and not str(f.get("id", "")).startswith(("mcp:", "integration:"))
                      for t in (f.get("tools") or ())}
            sealed_auth = json.loads(sealed)["authority"]
            have = {g.get("tool") for g in sealed_auth.get("grants") or () if isinstance(g, dict)}
            have |= set(sealed_auth.get("review_tools") or ())
            perms["turn_capped"] = sorted(t for t in wanted if canonical_tool(t) not in have and t not in off
                                          and t not in _AUTOMATION_HIDDEN_TOOLS)
        except Exception:
            logger.debug("capped inventory tools unavailable", exc_info=True)
    return sealed, perms, missing, review


def _automation_family_lines(families, prompt, automation_type, owner, review=(), outside=None, tool_names=None,
                       perms=None):
    """Tool family lines for reply: picked (or inferred legacy) families + missing-family warnings."""
    if (automation_type or "llm") != "llm":
        return [], []
    from src.automations.tool_families import describe_families, family_warnings
    lines, warnings = [], []
    if families is None:
        lines.append("Tool families: not pinned (the tools listed below, picked per run; reads run, writes "
                     "and code go to the approval reviewer each run). Pass tools: [...] with the family ids "
                     "this automation needs to pin them.")
        return lines, warnings
    lines.append("Tool families: " + describe_families(families)
                 + (f" (ids: {', '.join(families)})" if families else ""))
    if review:
        lines.append("Needs review: " + describe_families(review) + " — some of their selected tools run code "
                     "or have unknown effects, so each call to those goes to the approval reviewer (or the user) "
                     "when the automation runs.")
    if str(outside or "review") != "refuse":
        lines.append("Other tools: not offered to the run; if it calls one by name, the approval "
                     "reviewer decides (outside_tools=review).")
    warnings.extend(family_warnings(families, prompt, owner, tool_names))
    return lines, warnings


def _automation_plan_lines(*, name, fields, tz_name, trigger_type="schedule", trigger_event=None,
                     trigger_count=None, target, perms, missing, max_retries, delays, max_hops,
                     warnings, next_run=None, family_lines=(), automation_type="llm", pinned=True):
    from src.automations.schedule import describe_output_target, describe_schedule, next_runs
    sched = {**(fields or {}), "trigger_type": trigger_type, "trigger_event": trigger_event,
             "trigger_count": trigger_count}
    lines = [f"Schedule: {describe_schedule(sched, tz_name)}"]
    if trigger_type == "schedule" and fields:
        runs = [] if next_run is None else [next_run]
        try:
            for dt in next_runs(sched, tz_name, n=3, after=next_run):
                if len(runs) < 3:
                    runs.append(dt)
        except Exception:
            pass
        if runs:
            label = _automation_zone(tz_name)[1]
            lines.append(f"Next runs ({label}): " + ", ".join(_automation_local(dt, tz_name) for dt in runs[:3]))
    lines.append(f"Delivery: the final answer goes automatically to {describe_output_target(target, name)}.")
    if target == "session":
        lines.append(f"Run transcript: chat session \"[Automation] {name}\" (Automations folder).")
    lines.extend(family_lines)
    if perms.get("turn_capped"):
        from src.trust.policy import WEB_OFF_TOOLS
        web_off = sorted(set(perms["turn_capped"]) & set(WEB_OFF_TOOLS))
        lines.append("Not allowed by this chat turn: " + ", ".join(perms["turn_capped"]) + " (switched off or "
                     "not permitted in this chat, so the automation will not have them"
                     + (f"; {', '.join(web_off)} follow the chat's Web toggle, which is off" if web_off else "")
                     + f"; the user can add them in Automations > {name} > Edit > What it can use, or save "
                     "a draft card whose Tools row lists their families)")
    lines.extend(_automation_tool_lines(perms, pinned, (automation_type or "llm") == "llm"))
    if perms.get("backends"):
        lines.append("Backends: " + ", ".join(perms["backends"]))
    if perms.get("unattended_tools"):
        lines.append("Runs without approval: " + ", ".join(perms["unattended_tools"]))
    lines.append(f"Retries: {max_retries}" + (f" (after {', '.join(str(d) for d in delays)} min)"
                                              if max_retries and delays else "")
                 + f"; continue_later hop limit {max_hops}")
    for w in warnings:
        lines.append(f"WARNING: {w}")
    return lines


def _automation_limits(args, automation=None):
    """Validated (max_retries, retry_delays_min, max_hops) for create/edit."""
    from src.constants import AUTOMATION_DEFAULT_MAX_HOPS
    from src.automations.scheduler import parse_retry_delays
    out = {}
    if args.get("max_retries") is not None:
        value = args["max_retries"]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10:
            raise _AutomationArgsError("max_retries must be an integer 0..10")
        out["max_retries"] = value
    if args.get("retry_delays_min") is not None:
        out["retry_delays_min"] = parse_retry_delays(args["retry_delays_min"])
    if args.get("max_hops") is not None:
        value = args["max_hops"]
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
            raise _AutomationArgsError("max_hops must be an integer 1..100")
        out["max_hops"] = value
    retries = out.get("max_retries", getattr(automation, "max_retries", None) if automation else None)
    retries = 2 if retries is None else int(retries)
    delays_text = out.get("retry_delays_min", getattr(automation, "retry_delays_min", None) if automation else None) or "5,15"
    delays = [int(x) for x in str(delays_text).split(",") if x.strip().isdigit()]
    hops = out.get("max_hops", getattr(automation, "max_hops", None) if automation else None) or AUTOMATION_DEFAULT_MAX_HOPS
    return out, retries, delays, int(hops)


def _automation_after_seconds(value) -> int:
    """'in 30m' / '2h' / 45 (minutes) -> seconds."""
    from src.automations.schedule import _UNIT_MINUTES
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value * 60)
    m = re.fullmatch(r"(?:in\s+)?(\d+)\s*([a-z]+)", str(value or "").strip().lower())
    if not m or m.group(2) not in _UNIT_MINUTES:
        raise _AutomationArgsError(f"Cannot read after={value!r}; use a delay such as \"in 30m\" or \"in 2h\"")
    return int(m.group(1)) * _UNIT_MINUTES[m.group(2)] * 60


def _automation_run_input_count(run) -> int:
    try:
        return int((json.loads(run.details) if getattr(run, "details", None) else {}).get("input") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def _automation_run_line(run, tz_name, preview_chars):
    duration = getattr(run, "duration_ms", None)
    if duration is None and run.finished_at and run.started_at:
        duration = int((run.finished_at - run.started_at).total_seconds() * 1000)
    bits = [run.status or "?", _automation_local(run.started_at, tz_name)]
    if duration is not None:
        bits.append(f"{duration / 1000:.0f}s")
    if getattr(run, "attempt", None) and run.attempt > 1:
        bits.append(f"attempt {run.attempt}")
    if getattr(run, "delivery_status", None):
        bits.append(f"delivery {run.delivery_status}")
    if getattr(run, "dry_run", None):
        bits.append("dry run")
    if _automation_run_input_count(run):
        bits.append(f"run_id {run.id} (has trigger input)")
    line = ", ".join(bits)
    try:
        failures = json.loads(run.tool_failures) if getattr(run, "tool_failures", None) else []
    except (TypeError, ValueError):
        failures = []
    if failures:
        line += "; tool failures: " + "; ".join(
            f"{f.get('tool', '?')}: {str(f.get('error', ''))[:120]}" for f in failures[:5] if isinstance(f, dict))
    text = (run.result or run.error or "").strip().replace("\n", " ")
    if text:
        line += f' — "{text[:preview_chars]}{"…" if len(text) > preview_chars else ""}"'
    return line


from src.constants import AUTOMATION_THIS_CHAT_TARGETS as _THIS_CHAT_TARGETS  # noqa: E402


def _this_chat_target(session_id: Optional[str]) -> str:
    """deliver=this_chat from calling chat."""
    sid = str(session_id or "").strip()
    if not sid:
        raise _AutomationToolError("deliver=this_chat works only from a chat; use \"session\" "
                             "(the automation's own chat) or another target.")
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run()
    except Exception:
        run = None
    if run and run.get("automation_id"):
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            row = db.query(Automation.session_id).filter(Automation.id == run["automation_id"]).first()
            if row is not None and str(row[0] or "") == sid:
                return "session"
    return f"chat:{sid}"


def normalize_automation_args(content: str, session_id: Optional[str] = None, owner: Optional[str] = None,
                              current=None):
    """(stored-field args, action) of a save_automation call or stored card args. ``current``: what an edit changes
    (default: the automation it names).

    Raises _AutomationToolError / ValueError."""
    args = tool_args(content)
    if not isinstance(args, dict):
        raise ValueError("Arguments must be a JSON object")
    from src.tools.impl.automation_tools import flatten
    try:
        args = flatten(dict(args), owner, current)
    except ValueError as exc:
        raise _AutomationArgsError(str(exc)) from None
    if args.get("deliver") is not None and args.get("output_target") is None:
        args["output_target"] = args["deliver"]
    action = str(args.get("action") or "list").strip().lower()
    if isinstance(args.get("output_target"), str) and \
            args["output_target"].strip().lower() in _THIS_CHAT_TARGETS:
        args["output_target"] = _this_chat_target(session_id)
    return args, action


def _automation_tool_terms(result):
    """Stored field names in a refusal -> the automation tools' names."""
    from src.tools.impl.automation_tools import _renamed
    return _renamed(result)


_AUTOMATION_DRY_RUN: ContextVar[bool] = ContextVar("outis_automation_dry_run", default=False)


class _DryRunDb:
    """Session whose commit only flushes; caller rolls back."""

    def __init__(self, db):
        self._db = db

    def commit(self):
        self._db.flush()

    def __getattr__(self, name):
        return getattr(self._db, name)


async def dry_run_automation(content: str, owner: Optional[str] = None,
                             session_id: Optional[str] = None) -> Dict:
    """Run create / edit as tool would, then roll back.

    Returns {"ok", "action", "args", "result", "before", "after"}.
    """
    from src.agent.draft_cards.cards import automation_snapshot
    try:
        args, action = normalize_automation_args(content, session_id, owner)
    except (ValueError, _AutomationToolError) as exc:
        return {"ok": False, "action": "create", "result": _automation_tool_terms(_automation_error(str(exc), "create"))}
    if action not in ("create", "edit"):
        return {"ok": False, "action": action,
                "result": _automation_error(f"{action} is not a draftable action", action)}
    from core.database import SessionLocal, Automation
    db = SessionLocal()
    token = _AUTOMATION_DRY_RUN.set(True)
    try:
        before = None
        if action == "edit":
            automation, error = _automation_lookup(db, args, owner, "edit")
            if error:
                return {"ok": False, "action": action, "args": args, "result": error}
            before = automation_snapshot(automation)
        result = await _AUTOMATION_ACTIONS[action](_DryRunDb(db), args, owner)
        after = None
        if isinstance(result, dict) and not result.get("error"):
            automation_id = result.get("automation_id") or (before or {}).get("id")
            row = db.query(Automation).filter(Automation.id == automation_id).first() if automation_id else None
            after = automation_snapshot(row) if row is not None else None
        ok = isinstance(result, dict) and not result.get("error") and after is not None
        if not ok:
            result = _automation_tool_terms(result)
        return {"ok": ok, "action": action, "args": args, "result": result, "before": before, "after": after}
    except _AutomationRefused as exc:
        return {"ok": False, "action": action, "args": args, "result": _automation_error(str(exc), action, example=False)}
    except (_AutomationToolError, ValueError) as exc:
        return {"ok": False, "action": action, "args": args, "result": _automation_tool_terms(
            _automation_error(str(exc), action, args, example=not getattr(exc, "refusal", False)))}
    except Exception as exc:
        logger.error("save_automation dry run error: %s", exc, exc_info=True)
        return {"ok": False, "action": action, "args": args,
                "result": {"error": f"save_automation {action} could not be checked (internal error).",
                           "exit_code": 1}}
    finally:
        _AUTOMATION_DRY_RUN.reset(token)
        try:
            db.rollback()
        finally:
            db.close()


def _automation_version_source(owner, session_id) -> None:
    """This call's changes are the agent's (versions read wizard / review from the chat)."""
    from core import change_source
    change_source.set_source("agent", session_id=session_id)


async def run_automation_action(content: str, owner: Optional[str] = None,
                                session_id: Optional[str] = None) -> Dict:
    """One automation action on stored-field args (``action`` set by the automation tools)
    ``session_id`` = calling chat."""
    try:
        args = tool_args(content)
    except ValueError as e:
        return _automation_error(str(e), "create")
    if not isinstance(args, dict):
        return _automation_invalid("Arguments must be a JSON object", "create")
    if args.get("deliver") is not None and args.get("output_target") is None:
        args["output_target"] = args["deliver"]
    action = str(args.get("action") or "list").strip().lower()
    if isinstance(args.get("output_target"), str) and \
            args["output_target"].strip().lower() in _THIS_CHAT_TARGETS:
        try:
            args["output_target"] = _this_chat_target(session_id)
        except _AutomationToolError as exc:
            return _automation_error(str(exc), action)

    from src.tools import list_forms
    if action in list_forms.FORMS["control_automation"] and list_forms.undo_requested(args):
        import asyncio
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
    if list_forms.form_for("control_automation", action, args):
        return await list_forms.run("control_automation", action, {**args, "action": action},
                                    lambda single: run_automation_action(json.dumps(single), owner, session_id),
                                    owner=owner)

    if action in ("run_now", "create"):
        from src.constants import AUTOMATION_AGENT_CREATE_MAX_PER_RUN, AUTOMATION_AGENT_RUN_NOW_MAX_PER_RUN
        from src.automations.scheduler import note_run_action
        cap = AUTOMATION_AGENT_RUN_NOW_MAX_PER_RUN if action == "run_now" else AUTOMATION_AGENT_CREATE_MAX_PER_RUN
        count = note_run_action(action)
        if count > cap:
            verb = "start" if action == "run_now" else "create"
            return _automation_error(f"Not done: an automation run may {verb} at most {cap} automations; "
                               "this run has reached the limit.", action, example=False)

    _automation_version_source(owner, session_id)
    from core.database import SessionLocal
    with SessionLocal() as db:
        try:
            handler = _AUTOMATION_ACTIONS.get(action)
            if handler is None:
                return _automation_invalid(f"Unknown action {action!r}. Actions: {', '.join(_AUTOMATION_ACTIONS)}", "list")
            result = await handler(db, args, owner)
            if (action in _AUTOMATION_OWN_DATA_ACTIONS and action not in ("list", "get") and isinstance(result, dict)
                    and not result.get("error")):
                result.setdefault("own_data_result", True)
            return result
        except _AutomationArgsError as exc:
            db.rollback()
            return _automation_invalid(str(exc), action, args)
        except _AutomationRefused as exc:
            db.rollback()
            return _automation_error(str(exc), action, example=False)
        except _AutomationToolError as exc:
            db.rollback()
            return _automation_error(str(exc), action, args)
        except ValueError as exc:
            db.rollback()
            return _automation_error(str(exc), action, args, example=not getattr(exc, "refusal", False))
        except Exception as exc:
            db.rollback()
            logger.error("automation %s error: %s", action, exc, exc_info=True)
            return {"error": f"Automation {action} failed because of an internal error (details are in the "
                             "server log). Check the arguments and try again, or preview first.", "exit_code": 1}


_AUTOMATION_NOT_FOUND_HINT = "; find_automations lists automation ids"


async def _automation_versions(db, args, owner):
    """Versions / rollback live with the automations (core hook, no upward import)."""
    from core import hooks
    action = "rollback" if args.get("action") == "rollback" else "versions"
    automation, error = _automation_lookup(db, args, owner, "roll back" if action == "rollback" else "list versions of")
    if error:
        return error
    handlers = hooks.callbacks("automations.versions_tool")
    if not handlers:
        return _automation_error("Versions are not available.", action)
    return handlers[0](db, automation, action, args)


def _automation_close_names(db, name, owner) -> str:
    """"; close: 'A' (id ...), ..." for a name that matched nothing (up to 3)."""
    import difflib
    from core.database import Automation
    q = db.query(Automation.id, Automation.name)
    rows = (q.filter(Automation.owner == owner) if owner else q).all()
    by_low = {}
    for rid, rname in rows:
        by_low.setdefault(str(rname or "").lower(), (rid, rname))
    low = str(name or "").strip().lower()
    close = [n for n in by_low if low and n and (low in n or n in low)]
    close = list(dict.fromkeys(close + difflib.get_close_matches(low, list(by_low), n=3, cutoff=0.5)))[:3]
    return ("; close: " + ", ".join(f"'{by_low[c][1]}' (id {by_low[c][0]})" for c in close)) if close else ""


def _automation_lookup(db, args, owner, required_for):
    """(automation, error) by automation_id (id or exact name) or name, owner-checked."""
    import uuid as _uuid
    from core.database import Automation
    automation_id = args.get("automation_id")
    automation = None
    if automation_id and str(automation_id).startswith("d_"):
        from core.database import PendingDraft
        draft = (db.query(PendingDraft)
                 .filter(PendingDraft.draft_id == str(automation_id), PendingDraft.owner == (owner or ""))
                 .first())
        if draft is not None:
            if draft.status == "saved" and draft.result_ref and not draft.undone:
                automation_id = draft.result_ref
            else:
                _state = "undone" if draft.undone else draft.status
                return None, {"error": (f"{automation_id} is a draft card, not saved ({_state}), so there "
                                        f"is no automation to {required_for} yet. Its chat changes the card with "
                                        "edit and this id; after Save use the automation id the card reports. "
                                        "Don't retry this call."),
                              "exit_code": 1}
    if automation_id:
        automation = db.query(Automation).filter(Automation.id == str(automation_id)).first()
        if automation is None:
            try:
                _uuid.UUID(str(automation_id))
                return None, {"error": f"Automation {automation_id} not found{_AUTOMATION_NOT_FOUND_HINT}", "exit_code": 1}
            except (TypeError, ValueError):
                pass
        lookup_name = str(automation_id).strip()
    else:
        lookup_name = str(args.get("name") or "").strip()
        if not lookup_name:
            return None, _automation_invalid(f"automation_id is required for {required_for}", required_for)
    if automation is None:
        q = db.query(Automation).filter(Automation.name == lookup_name)
        if owner:
            q = q.filter(Automation.owner == owner)
        matches = q.order_by(Automation.created_at.desc()).all()
        if not matches:
            from sqlalchemy import func
            q = db.query(Automation).filter(func.lower(Automation.name) == lookup_name.lower())
            matches = (q.filter(Automation.owner == owner) if owner else q).order_by(Automation.created_at.desc()).all()
        if len(matches) > 1:
            return None, {"error": f"Automation name '{lookup_name}' matched {len(matches)} automations; use automation_id",
                          "exit_code": 1}
        if not matches:
            what = f"Automation {automation_id}" if automation_id else f"Automation named '{lookup_name}'"
            from core.database import PendingDraft
            pending = [d for d in (db.query(PendingDraft)
                                   .filter(PendingDraft.owner == (owner or ""), PendingDraft.tool == "save_automation",
                                           PendingDraft.action == "create", PendingDraft.status == "pending")
                                   .all())
                       if str((loads_or(d.proposed_args, {}) or {}).get("name") or "").strip() == lookup_name]
            if pending:
                return None, {"error": (f"'{lookup_name}' is draft card {pending[0].draft_id}, not saved yet, so there is "
                                        f"no automation to {required_for}. Its chat changes the card with edit and "
                                        "this name; after Save use the automation id the card reports. "
                                        "Don't retry this call."),
                              "exit_code": 1}
            return None, {"error": f"{what} not found{_automation_close_names(db, lookup_name, owner)}"
                                   f"{_AUTOMATION_NOT_FOUND_HINT}", "exit_code": 1}
        automation = matches[0]
    if owner and automation.owner != owner:
        return None, {"error": "Access denied", "exit_code": 1}
    return automation, None


def _automation_keep_runs_arg(args) -> int:
    """keep_runs arg (0 = off; true = default count)."""
    from src.automations.messages import normalise_keep_runs
    try:
        return normalise_keep_runs(args.get("keep_runs"))
    except ValueError as e:
        raise _AutomationArgsError(str(e))


def _automation_quality_args(args, automation=None) -> dict:
    """self_check / output_checks / no_repeats / forget_reported / gather_context / reply_note args -> column
    values (only given ones; on edit only changed ones). src/automations/output_quality.py, reported.py."""
    from src.automations.info import normalise_output_checks
    out = {}
    for key in ("self_check", "no_repeats", "forget_reported"):
        if args.get(key) is not None and not isinstance(args.get(key), bool):
            raise _AutomationArgsError(f"{key} must be true or false")
    for key in ("self_check", "no_repeats"):
        if args.get(key) is not None:
            value = True if args[key] else None
            if automation is None or bool(getattr(automation, key, None)) != bool(value):
                out[key] = value
    if args.get("output_checks") is not None:
        try:
            value = normalise_output_checks(args["output_checks"])
        except ValueError as e:
            raise _AutomationArgsError(str(e))
        if automation is None or value != (getattr(automation, "output_checks", None) or None):
            out["output_checks"] = value
    if automation is not None and args.get("forget_reported") is True and getattr(automation, "reported_items", None):
        out["reported_items"] = None
    for key in ("gather_context", "since_viewed", "overnight"):
        if args.get(key) is not None:
            if not isinstance(args[key], bool):
                raise _AutomationArgsError(f"{key} must be true or false")
            value = True if args[key] else None
            if automation is None or bool(getattr(automation, key, None)) != bool(value):
                out[key] = value
    if args.get("reply_note") is not None:
        from src.automations.info import normalise_reply_note
        try:
            value = normalise_reply_note(args["reply_note"])
        except ValueError as e:
            raise _AutomationArgsError(str(e))
        if automation is None or value != (getattr(automation, "reply_note", None) or None):
            out["reply_note"] = value
    return out


def _automation_quality_lines(automation) -> list:
    """Get lines for self-check, output checks, no repeats."""
    from src.automations.info import quality_lines
    return quality_lines(automation)


def _automation_task_filter_arg(args, owner) -> str:
    """task_filter arg (saved filter name or id; "" clears) -> filter id."""
    from src.tasks import filters
    try:
        return filters.resolve_ref(owner or "", args.get("task_filter"))
    except filters.FilterError as e:
        raise _AutomationToolError(str(e))


def _automation_format_arg(args):
    """Context.format (a Formats/ guide name; "" clears) -> stored name or None."""
    value = args.get("format")
    if not str(value or "").strip():
        return None
    from src.vault.formats import clean_name
    name = clean_name(value)
    if not name:
        raise _AutomationArgsError("format: a writing guide name from Formats/ (find_wiki action=format lists them)")
    return name


def _automation_tz(db, automation=None, owner=None):
    """Schedule zone: the automation's (automation timezone, else its owner's stored zone), else ``owner``'s."""
    from src.automations.scheduler import _resolve_automation_timezone, automation_timezone_for, default_automation_timezone
    try:
        if automation is None:
            return automation_timezone_for(owner)
        return _resolve_automation_timezone(db, automation)
    except Exception:
        return default_automation_timezone()


def _automation_check_trigger(trigger_type, trigger_event, trigger_count):
    if trigger_type not in ("schedule", "event", "webhook"):
        raise _AutomationArgsError("trigger_type must be schedule, event or webhook")
    if trigger_type == "event":
        if not trigger_event or not trigger_count:
            raise _AutomationArgsError("trigger_event and trigger_count are required for trigger_type=event")
        if trigger_event not in _AUTOMATION_EVENTS:
            raise _AutomationArgsError(f"Unknown trigger_event {trigger_event!r}. Events: {', '.join(_AUTOMATION_EVENTS)}")
    if trigger_count is not None and (isinstance(trigger_count, bool) or not isinstance(trigger_count, int)
                                      or not 1 <= trigger_count <= 1000):
        raise _AutomationArgsError("trigger_count must be an integer 1..1000")


def _automation_check_type(automation_type, prompt, action_name):
    if automation_type not in ("llm", "research", "action"):
        raise _AutomationArgsError("automation_type must be llm, research or action")
    if automation_type in ("llm", "research") and not prompt:
        raise _AutomationArgsError("prompt is required for llm/research automations: describe the work only")
    if automation_type == "action" and not action_name:
        raise _AutomationArgsError("action_name is required for action automations")


def _automation_check_action_params(automation_type, action_name, prompt):
    """A built-in watch saved without its target would fail every run."""
    if automation_type != "action":
        return
    from src.automations.info import check_action_params
    try:
        check_action_params(action_name, prompt)
    except ValueError as exc:
        raise _AutomationArgsError(str(exc)) from None


def _automation_check_args(args):
    """Type / length checks on text args (tool error, not Python/SQL error)."""
    from src.automations.info import check_basic_fields
    try:
        check_basic_fields({"name": args.get("name"), "prompt": args.get("prompt"),
                            "action": args.get("action_name"), "trigger_event": args.get("trigger_event"),
                            "timezone": args.get("timezone"), "automation_type": args.get("automation_type"),
                            "trigger_type": args.get("trigger_type"), "outside_tools": args.get("outside_tools")})
    except ValueError as exc:
        raise _AutomationArgsError(str(exc)) from None
    if args.get("schedule") is not None and not isinstance(args.get("schedule"), str):
        raise _AutomationArgsError("schedule must be text such as \"every weekday 07:00\"")


def _automation_change_check(value, automation_type):
    """`change_check` arg as stored monitor JSON; None clears."""
    from src.automations.monitor import validate_config
    try:
        cfg = validate_config(value)
    except ValueError as exc:
        raise _AutomationArgsError(str(exc))
    if cfg and (automation_type or "llm") != "llm":
        raise _AutomationArgsError("A change check only works with llm automations.")
    return json.dumps(cfg) if cfg else None


def _automation_research_spec_arg(value, automation_type, owner):
    """`research_spec` arg -> (stored JSON or None, notes); research automations only."""
    from src.research.spec import list_user_presets, automation_spec_from_args, automation_spec_json
    try:
        presets = list_user_presets(owner)
    except Exception:
        presets = {}
    try:
        spec, notes = automation_spec_from_args(value, user_presets=presets)
    except ValueError as exc:
        raise _AutomationToolError(str(exc))
    if spec and (automation_type or "llm") != "research":
        raise _AutomationArgsError("research_spec only works with research automations (automation_type \"research\").")
    return automation_spec_json(spec), notes


def _automation_watch_arg(args, owner):
    """``watch_project`` makes automation watch research project's question.

    Fills ``args`` in place; returns starting watch state or None.
    """
    project_id = args.get("watch_project")
    if project_id in (None, ""):
        return None
    if not isinstance(project_id, str):
        raise _AutomationArgsError("watch_project must be a research id")
    if (args.get("automation_type") or "research") != "research":
        raise _AutomationArgsError("watch_project only works with research automations (automation_type \"research\").")
    from src.research import watch as research_watch
    try:
        defaults = research_watch.watch_defaults(owner or "", project_id.strip())
    except ValueError as exc:
        raise _AutomationToolError(str(exc))
    args["automation_type"] = "research"
    if not args.get("prompt"):
        args["prompt"] = defaults["question"]
    if not args.get("name"):
        args["name"] = defaults["name"]
    if args.get("research_spec") in (None, "", {}) and defaults["spec"]:
        args["research_spec"] = defaults["spec"]
    if not args.get("schedule") and (args.get("trigger_type") or "schedule") == "schedule":
        args["schedule"] = research_watch.schedule_text("weekly")
    return defaults["state"]


def _automation_research_spec_line(value):
    from src.research.spec import describe_automation_spec
    text = describe_automation_spec(value)
    return f"Research spec: {text} (questions skipped)" if text else ""


async def _automation_script_review(automation):
    """(monitor_review JSON or None, error or None)."""
    from src.automations.monitor import config_of
    from src.automations import script_check
    if _AUTOMATION_DRY_RUN.get():
        return getattr(automation, "monitor_review", None), None
    try:
        return await script_check.review_for_save(automation, config_of(automation), agent_authored=True), None
    except script_check.ScriptCheckRefused as exc:
        return None, str(exc)


def _automation_script_review_line(automation):
    from src.automations.monitor import config_of
    from src.automations.script_check import public_review
    review = public_review(automation, config_of(automation))
    if not review:
        return None
    if review.get("verdict") in ("pass", "user"):
        return "Check script: reviewed, runs before each run."
    return ("Check script: waits for the user's approval in the Automations panel"
            + (f" ({review['reason']})" if review.get("reason") else "") + "; until then runs fail.")


def _automation_change_check_line(monitor_json):
    from src.automations.monitor import describe, validate_config
    try:
        cfg = validate_config(monitor_json)
    except ValueError:
        cfg = None
    if not cfg:
        return None
    from src.automations.monitor import describe_mode, raw_mode
    if raw_mode(cfg):
        return f"Runs only when this changes: {describe(cfg)}; {describe_mode(cfg)}"
    return f"Runs only when this changes: {describe(cfg)}"

def _automation_tool_args(args, families, automation_type):
    """(exact tool names, families, outside policy, event filter JSON)."""
    from src.automations.info import (
        families_for_tools, validate_event_filter, validate_outside_tools, validate_tool_names,
    )
    names = None
    if args.get("tool_names") is not None and (automation_type or "llm") == "llm":
        names = validate_tool_names(args["tool_names"], families)
        if names and families is None:
            families = families_for_tools(names)
    outside = validate_outside_tools(args.get("outside_tools"))
    from src.automations.info import validate_trigger_expect
    expect = validate_trigger_expect(args.get("trigger_expect"), args.get("trigger_type") or "schedule",
                                     args.get("trigger_event"))
    event_filter = validate_event_filter(args.get("event_filter"), args.get("trigger_type") or "schedule",
                                         args.get("trigger_event"), json.loads(expect) if expect else None)
    return names, families, outside, event_filter


def _automation_trigger_extras(args):
    """(time window JSON, calendar offset, expectation JSON) from create args."""
    from src.automations.info import validate_trigger_expect, validate_trigger_offset, validate_trigger_window
    trigger = args.get("trigger_type") or "schedule"
    return (validate_trigger_window(args.get("trigger_window"), trigger),
            validate_trigger_offset(args.get("trigger_offset"), trigger, args.get("trigger_event")),
            validate_trigger_expect(args.get("trigger_expect"), trigger, args.get("trigger_event")))


def _automation_folder_arg(args, owner):
    """Folder watch config JSON (file_added / file_changed) from create args."""
    from src.automations.info import validate_trigger_folder
    return validate_trigger_folder(args.get("trigger_folder"), args.get("trigger_type") or "schedule",
                                   args.get("trigger_event"), owner, create=not _AUTOMATION_DRY_RUN.get())


def _automation_run_mode_args(args, trigger=None) -> dict:
    """run_mode / trigger_batch from create args (src/automations/run_modes.py)."""
    from src.automations.info import validate_run_mode
    return validate_run_mode(args, trigger or args.get("trigger_type") or "schedule")


def _automation_turn_allows(tool) -> bool:
    """This turn may use ``tool`` at all; True outside turn."""
    try:
        from src.tools.runtime.authority import active_request_authority, grants_tool
        authority = active_request_authority()
    except Exception:
        return True
    if authority is None:
        return True
    return grants_tool(authority, tool)


def _automation_external_check(target, owner, confirm, verb="create"):
    """(external phrase or None, refusal or None)."""
    from src.automations.info import external_delivery, external_delivery_tool
    who = external_delivery(target, owner)
    if not who:
        return None, None
    tool = external_delivery_tool(target)
    if tool and not _automation_turn_allows(tool):
        return who, (f"Not {verb}d: this automation would send every result to {who} with {tool}, which is "
                     f"switched off or not permitted in this chat. Tell the user; do not retry.")
    if confirm is not True:
        return who, (f"Not {verb}d: every result would go to {who} (someone other than the user). Show the user "
                     f"the preview, and {verb} again with confirm: true only after they agree.")
    return who, None


_SCRIPT_AUTOMATION_ACTIONS = frozenset({"run_script", "run_local", "ssh_command"})


def automation_call_hold_reason(content, owner="", session_id=None) -> Optional[str]:
    """Hold reason for script action automation or external delivery, else None.

    Script automations run exact script every tick unreviewed, so held for review.
    """
    try:
        raw = content if isinstance(content, str) else json.dumps(content)
        args, action = normalize_automation_args(raw, session_id, owner or None)
    except Exception:
        return None
    if action not in ("create", "edit"):
        return None
    stored = None
    if action == "edit" and any(args.get(k) is not None
                                for k in ("prompt", "automation_type", "action_name")):
        try:
            from core.database import SessionLocal
            with SessionLocal() as db:
                stored, _error = _automation_lookup(db, args, owner or None, "edit")
        except Exception:
            stored = None
    automation_type = args.get("automation_type") or (getattr(stored, "automation_type", None) if stored else None) or "llm"
    script_action = args.get("action_name") or (getattr(stored, "action", None) if stored else None)
    script_changed = action == "create" or any(args.get(k) is not None
                                               for k in ("prompt", "automation_type", "action_name"))
    if automation_type == "action" and script_action in _SCRIPT_AUTOMATION_ACTIONS and script_changed:
        script = args.get("prompt")
        if script is None and stored is not None:
            script = getattr(stored, "prompt", "")
        head = str(script or "").strip().splitlines()[:3]
        return (f"this automation runs its {script_action} script on every run without further "
                f"review; check the exact script ({' / '.join(head)[:200] or 'empty'})")
    target = args.get("output_target")
    if target is not None:
        try:
            from src.automations.schedule import validate_output_target
            from src.automations.info import external_delivery
            who = external_delivery(validate_output_target(target, owner or None), owner)
        except Exception:
            return None
        if who:
            return (f"this automation would send every result to {who} (someone other than "
                    "the user) on every run")
    return None


def _automation_new_plan(db, args, owner, *, seal=True):
    """Validated create/preview plan; raises _AutomationToolError. ``seal=False`` skips seal."""
    from src.automations.schedule import validate_output_target
    watch_state = _automation_watch_arg(args, owner)
    _automation_check_args(args)
    automation_type = args.get("automation_type") or "llm"
    _automation_check_type(automation_type, args.get("prompt"), args.get("action_name"))
    _automation_check_action_params(automation_type, args.get("action_name"), args.get("prompt"))
    _automation_require_admin(owner, automation_type, args.get("action_name"))
    _automation_refuse_data_backup(automation_type, args.get("action_name"))
    trigger_type = args.get("trigger_type") or "schedule"
    _automation_check_trigger(trigger_type, args.get("trigger_event"), args.get("trigger_count"))
    if args.get("use_memory") is not None and not isinstance(args.get("use_memory"), bool):
        raise _AutomationArgsError("use_memory must be true or false")
    _automation_keep_runs_arg(args)
    _automation_quality_args(args)
    _automation_task_filter_arg(args, owner)
    _automation_format_arg(args)
    target = validate_output_target(args.get("output_target"), owner)
    save_to = _automation_save_to_arg(args, owner, target)
    base_tz = _automation_tz(db, owner=owner)
    tz_name = _automation_timezone(args, base_tz)
    fields, warnings, next_run = None, [], None
    if trigger_type == "schedule":
        fields, warnings = _automation_schedule_fields(args, base={}, tz_name=tz_name)
        if fields is None:
            raise _AutomationArgsError("schedule is required, e.g. \"every weekday 07:00\" or \"tomorrow 09:00\"")
        _automation_check_zone(args, fields, base_tz)
        next_run = _automation_check_fields(fields, base_tz)
    limits, retries, delays, hops = _automation_limits(args)
    prompt = args.get("prompt")
    same, other = _automation_self_delivery(prompt, target)
    if same:
        warnings.append(f"The prompt tells the run to deliver its own result, but deliver={target} already "
                        "delivers the final answer automatically (that would arrive twice). Remove the "
                        "delivery instructions from the prompt. Pass confirm: true only if the user explicitly "
                        "asked for a second, separate message.")
    for kind in other:
        warnings.append(f"The prompt mentions delivering via {kind}, but deliver={target}. If the user wants "
                        f"the result there, set deliver: \"{kind}\" and remove that instruction from the prompt"
                        + (f" ({_AUTOMATION_PUSH_HINT})." if kind == "app" else "."))
    families, _ = _automation_family_args(args)
    if automation_type != "llm":
        families = None
    tool_names, families, outside, event_filter = _automation_tool_args(args, families, automation_type)
    external, external_refusal = _automation_external_check(target, owner, args.get("confirm"))
    if target in ("email", "email:self") or target.startswith("email:"):
        from src.automations.schedule import _email_send_status
        ok, why = _email_send_status(owner)
        if not ok:
            warnings.append(f"Email delivery is not set up yet: {why}. Runs will fail to deliver until it is.")
    name = args.get("name") or (prompt or args.get("action_name") or "Automation")[:50]
    plan = {
        "name": name, "automation_type": automation_type, "trigger_type": trigger_type, "target": target,
        "fields": fields, "next_run": next_run, "tz": base_tz, "limits": limits, "retries": retries,
        "delays": delays, "hops": hops, "warnings": warnings, "self_delivery": same,
        "families": families, "family_lines": [], "missing": [], "perms": {}, "sealed": None, "review": [],
        "trigger_event": args.get("trigger_event"), "trigger_count": args.get("trigger_count"),
        "tool_names": tool_names, "outside_tools": outside or "review", "event_filter": event_filter,
        **dict(zip(("trigger_window", "trigger_offset", "trigger_expect"), _automation_trigger_extras(args))),
        "trigger_folder": _automation_folder_arg(args, owner),
        **_automation_run_mode_args(args),
        "external": external, "external_refusal": external_refusal, "prompt": prompt, "owner": owner,
        "action_name": args.get("action_name"), "save_to": save_to,
        **_automation_category_args(args),
        "monitor_json": _automation_change_check(args.get("change_check"), automation_type),
    }
    plan["research_spec"], spec_notes = _automation_research_spec_arg(args.get("research_spec"), automation_type, owner)
    warnings.extend(spec_notes)
    if watch_state is not None:
        from src.research import watch as research_watch
        plan["research_watch"] = research_watch.dumps(watch_state)
    if seal:
        _automation_finish_plan(plan, *_automation_seal(prompt, automation_type, args.get("action_name"), owner, families,
                                            tool_names, plan["outside_tools"]))
    return plan


def _automation_category_args(args):
    """Validated category (None = default) and tags json."""
    from src.automations.category import clean_category, clean_tags, tags_json
    try:
        return {"category": clean_category(args.get("category")),
                "tags": tags_json(clean_tags(args.get("tags")))}
    except ValueError as exc:
        raise _AutomationArgsError(str(exc)) from exc


def _automation_finish_plan(plan, sealed, perms, missing, review):
    plan.update(sealed=sealed, perms=perms, missing=missing, review=review)
    family_lines, family_warn = _automation_family_lines(plan["families"], plan["prompt"], plan["automation_type"],
                                                   plan["owner"], review, plan["outside_tools"],
                                                   plan["tool_names"], perms)
    family_lines = list(family_lines) + _automation_family_detail_lines(
        plan["tool_names"], plan["outside_tools"], plan["event_filter"], plan["external"],
        trigger_event=plan.get("trigger_event"), window=plan.get("trigger_window"), offset=plan.get("trigger_offset"),
        expect=plan.get("trigger_expect"), overlap=plan)
    check_line = _automation_change_check_line(plan.get("monitor_json"))
    if check_line:
        family_lines.append(check_line)
    spec_line = _automation_research_spec_line(plan.get("research_spec"))
    if spec_line:
        family_lines.append(spec_line)
    if plan.get("research_watch"):
        family_lines.append("Topic watch: each run reports only findings not reported before "
                            "(nothing new = nothing sent)")
    save_line = _automation_save_to_line(plan.get("save_to"))
    if save_line:
        family_lines.append(save_line)
    plan["family_lines"] = family_lines
    plan["warnings"].extend(family_warn)
    return plan


async def _automation_new_plan_async(db, args, owner):
    """_automation_new_plan with authority seal in worker thread."""
    import asyncio
    plan = _automation_new_plan(db, args, owner, seal=False)
    sealed = await asyncio.to_thread(_automation_seal, plan["prompt"], plan["automation_type"], plan["action_name"],
                                     owner, plan["families"], plan["tool_names"], plan["outside_tools"])
    return _automation_finish_plan(plan, *sealed)


def _automation_family_detail_lines(tool_names, outside, event_filter, external=None, *, trigger_event=None,
                                    window=None, offset=None, expect=None, overlap=None):
    """Reply lines for exact tools, outside policy, trigger filter / window / offset, external delivery."""
    lines = []
    if tool_names:
        lines.append("Exact tools: " + ", ".join(tool_names) + " (only these are offered to the run)")
    if outside == "refuse":
        lines.append("Calls outside the automation's tools: refused (blocked, reported in the run)")
    if event_filter:
        try:
            ef = json.loads(event_filter) if isinstance(event_filter, str) else dict(event_filter)
        except (TypeError, ValueError):
            ef = {}
        from src.automations.info import describe_event_filter
        text = describe_event_filter(ef, trigger_event, expect)
        if text:
            lines.append("Filter: " + text)
    from src.automations.info import describe_trigger_extras
    lines += ["Trigger: " + text for text in describe_trigger_extras(offset, trigger_event, window, expect)]
    if overlap is not None:
        from src.automations.info import describe_overlap
        lines += describe_overlap(overlap)
    if external:
        lines.append(f"External delivery: every result goes to {external} (needs the user's OK: confirm: true)")
    return lines


def _automation_save_to_arg(args, owner, target):
    """`save_to` arg (also save to Library document)."""
    from src.automations.doc_delivery import validate_save_to
    try:
        return validate_save_to(args.get("save_to"), owner, target)
    except ValueError as exc:
        raise _AutomationToolError(str(exc))


def _automation_save_to_line(save_to):
    if not save_to:
        return None
    from src.automations.doc_delivery import describe_doc_target
    return f"Also saved to: {describe_doc_target(save_to)}"


def _automation_plan_text(plan):
    return _automation_plan_lines(
        name=plan["name"], fields=plan["fields"], tz_name=plan["tz"], trigger_type=plan["trigger_type"],
        trigger_event=plan["trigger_event"], trigger_count=plan["trigger_count"],
        target=plan["target"], perms=plan["perms"], missing=plan["missing"], max_retries=plan["retries"],
        delays=plan["delays"], max_hops=plan["hops"], warnings=plan["warnings"], next_run=plan["next_run"],
        family_lines=plan["family_lines"], automation_type=plan.get("automation_type"),
        pinned=plan.get("families") is not None)


async def _automation_preview(db, args, owner):
    plan = await _automation_new_plan_async(db, args, owner)
    lines = [f"Preview of automation '{plan['name']}' (not saved; call create with the same fields to save it)."]
    lines += _automation_plan_text(plan)
    return {"response": "\n".join(lines), "exit_code": 0}


async def _automation_create(db, args, owner):
    import uuid as _uuid
    from core.database import Automation
    plan = await _automation_new_plan_async(db, args, owner)
    if plan["self_delivery"] and args.get("confirm") is not True:
        lines = [f"Not created: automation '{plan['name']}' needs a decision."] + _automation_plan_text(plan)
        return {"error": "\n".join(lines), "exit_code": 1}
    if plan["external_refusal"]:
        lines = [plan["external_refusal"]] + _automation_plan_text(plan)
        return {"error": "\n".join(lines), "exit_code": 1}
    fields = plan["fields"] or {}
    automation_id = str(_uuid.uuid4())
    sched = plan["trigger_type"] == "schedule"
    automation = Automation(
        id=automation_id, owner=owner, name=plan["name"], prompt=args.get("prompt"),
        request_authority_json=plan["sealed"], automation_type=plan["automation_type"], action=args.get("action_name"),
        schedule=fields.get("schedule") if sched else None,
        scheduled_time=fields.get("scheduled_time") if sched else None,
        scheduled_day=fields.get("scheduled_day") if sched else None,
        scheduled_date=fields.get("scheduled_date") if sched else None,
        cron_expression=fields.get("cron_expression") if sched else None,
        trigger_type=plan["trigger_type"], trigger_event=args.get("trigger_event"),
        trigger_count=args.get("trigger_count"), trigger_counter=0, next_run=plan["next_run"],
        status="active", output_target=plan["target"],
        tool_families=json.dumps(plan["families"]) if plan["families"] is not None else None,
        use_memory=bool(args.get("use_memory")),
        keep_runs=_automation_keep_runs_arg(args),
        task_filter=_automation_task_filter_arg(args, owner) or None,
        format_guide=_automation_format_arg(args),
        **{k: v for k, v in _automation_quality_args(args).items() if k != "reported_items"},
    )
    automation.created_via = "agent"
    automation.tool_names = json.dumps(plan["tool_names"]) if plan["tool_names"] else None
    automation.outside_tools = plan["outside_tools"]
    automation.event_filter = plan["event_filter"]
    automation.trigger_window, automation.trigger_offset = plan.get("trigger_window"), plan.get("trigger_offset")
    automation.trigger_expect = plan.get("trigger_expect")
    automation.trigger_folder = plan.get("trigger_folder")
    automation.run_mode, automation.trigger_batch = plan.get("run_mode"), plan.get("trigger_batch")
    automation.monitor_json = plan.get("monitor_json")
    automation.research_spec = plan.get("research_spec")
    automation.research_watch = plan.get("research_watch")
    automation.save_to = plan.get("save_to")
    automation.category, automation.tags = plan.get("category"), plan.get("tags")
    automation.monitor_review, script_error = await _automation_script_review(automation)
    if script_error:
        return {"error": f"Not created: {script_error}", "exit_code": 1}
    if plan["trigger_type"] == "webhook":
        import secrets
        automation.webhook_token = secrets.token_urlsafe(32)
    for key, value in plan["limits"].items():
        setattr(automation, key, value)
    db.add(automation)
    db.commit()
    lines = [f"Created automation [{plan['name']}](#automation-{automation_id}) (id: {automation_id})."] + _automation_plan_text(plan)
    review_line = _automation_script_review_line(automation)
    if review_line:
        lines.append(review_line)
    return {"response": "\n".join(lines), "automation_id": automation_id, "exit_code": 0}


async def _automation_edit(db, args, owner):
    from src.automations.schedule import validate_output_target
    from src.automations.tool_families import automation_families
    automation, error = _automation_lookup(db, args, owner, "edit")
    if error:
        return error
    _automation_check_args(args)
    tz_name = _automation_tz(db, automation)
    from src.automations.scheduler import builtin_config_snapshot, mark_builtin_customized
    _builtin_before = builtin_config_snapshot(automation)
    from src.automations.run_undo import column_changes, column_snapshot
    _cols_before = column_snapshot(automation)
    changes, changed, warnings = {}, [], []
    if args.get("name") is not None and args.get("automation_id") and args["name"] != automation.name:
        changes["name"] = args["name"]
    for field, col in (("prompt", "prompt"), ("automation_type", "automation_type"), ("action_name", "action"),
                       ("trigger_type", "trigger_type"), ("trigger_event", "trigger_event"),
                       ("trigger_count", "trigger_count")):
        if args.get(field) is not None and args[field] != getattr(automation, col):
            changes[col] = args[field]
    if args.get("output_target") is not None:
        target = validate_output_target(args["output_target"], owner)
        if target != automation.output_target:
            changes["output_target"] = target
            _, refusal = _automation_external_check(target, owner, args.get("confirm"), verb="change")
            if refusal:
                return {"error": refusal, "exit_code": 1}
    if "save_to" in args or ("output_target" in changes and getattr(automation, "save_to", None)):
        raw_save = args.get("save_to") if "save_to" in args else automation.save_to
        new_save = _automation_save_to_arg({"save_to": raw_save}, owner,
                                     changes.get("output_target", automation.output_target or "session"))
        if new_save != getattr(automation, "save_to", None):
            changes["save_to"] = new_save
    if args.get("use_memory") is not None:
        if not isinstance(args["use_memory"], bool):
            raise _AutomationArgsError("use_memory must be true or false")
        if bool(args["use_memory"]) != bool(getattr(automation, "use_memory", False)):
            changes["use_memory"] = bool(args["use_memory"])
    if args.get("keep_runs") is not None:
        keep = _automation_keep_runs_arg(args)
        if keep != int(getattr(automation, "keep_runs", None) or 0):
            changes["keep_runs"] = keep
    changes.update(_automation_quality_args(args, automation))
    if args.get("lessons") is not None:
        from src.automations.info import normalise_lessons
        try:
            stored = normalise_lessons(args["lessons"], automation.lessons)
        except ValueError as exc:
            raise _AutomationArgsError(str(exc))
        if stored != (automation.lessons or None):
            changes["lessons"] = stored
    if args.get("task_filter") is not None:
        tf = _automation_task_filter_arg(args, automation.owner) or None
        if tf != (getattr(automation, "task_filter", None) or None):
            changes["task_filter"] = tf
    if args.get("format") is not None:
        fg = _automation_format_arg(args)
        if fg != (getattr(automation, "format_guide", None) or None):
            changes["format_guide"] = fg
    if "category" in args or "tags" in args:
        cat = _automation_category_args(args)
        if "category" in args and cat["category"] != getattr(automation, "category", None):
            changes["category"] = cat["category"]
        if "tags" in args and cat["tags"] != getattr(automation, "tags", None):
            changes["tags"] = cat["tags"]
    automation_type = changes.get("automation_type", automation.automation_type or "llm")
    action_name = changes.get("action", automation.action)
    prompt = changes.get("prompt", automation.prompt)
    _automation_check_type(automation_type, prompt, action_name)
    if {"prompt", "action", "automation_type"} & set(changes):
        _automation_check_action_params(automation_type, action_name, prompt)
    _automation_require_admin(owner, automation_type, action_name)
    _automation_refuse_data_backup(automation_type, action_name)
    trigger = changes.get("trigger_type", automation.trigger_type or "schedule")
    _automation_check_trigger(trigger, changes.get("trigger_event", automation.trigger_event),
                        changes.get("trigger_count", automation.trigger_count))
    current_families = automation_families(automation)
    families, _ = _automation_family_args(args)
    if families is not None and families != current_families:
        changes["tool_families"] = json.dumps(families)
    effective_families = families if families is not None else current_families
    if automation_type != "llm":
        effective_families = None
    from src.automations.info import (
        event_filter_fits, families_for_tools, json_list as _jl, json_obj as _jo, validate_event_filter,
        validate_outside_tools, validate_tool_names,
    )
    current_names = _jl(getattr(automation, "tool_names", None)) or None
    effective_names = current_names
    if "tool_names" in args and automation_type == "llm":
        effective_names = validate_tool_names(args.get("tool_names"), effective_families)
        if effective_names and effective_families is None:
            effective_families = families_for_tools(effective_names)
            changes["tool_families"] = json.dumps(effective_families)
        if (json.dumps(effective_names) if effective_names else None) != getattr(automation, "tool_names", None):
            changes["tool_names"] = json.dumps(effective_names) if effective_names else None
    outside = validate_outside_tools(args.get("outside_tools"))
    if outside is not None and outside != (getattr(automation, "outside_tools", None) or "review"):
        changes["outside_tools"] = outside
    effective_outside = changes.get("outside_tools", getattr(automation, "outside_tools", None) or "review")
    next_event = changes.get("trigger_event", automation.trigger_event)
    next_expect = _jo(getattr(automation, "trigger_expect", None))
    if "trigger_expect" in args or "trigger_event" in changes or "trigger_type" in changes:
        from src.automations.info import validate_trigger_expect
        raw_expect = args.get("trigger_expect") if "trigger_expect" in args else next_expect
        if "trigger_expect" not in args and (trigger != "event" or next_event != "event_missing"):
            raw_expect = None
        new_expect = validate_trigger_expect(raw_expect, trigger, next_event)
        if new_expect != getattr(automation, "trigger_expect", None):
            changes["trigger_expect"] = new_expect
        next_expect = _jo(new_expect)
    if "trigger_folder" in args or "trigger_event" in changes or "trigger_type" in changes:
        from src.automations.info import validate_trigger_folder
        from src.constants import AUTOMATION_FILE_EVENTS as FILE_EVENTS
        raw_folder = args.get("trigger_folder") if "trigger_folder" in args else _jo(getattr(automation, "trigger_folder", None))
        if "trigger_folder" not in args and (trigger != "event" or next_event not in FILE_EVENTS):
            raw_folder = None
        new_folder = validate_trigger_folder(raw_folder, trigger, next_event, automation.owner,
                                             create=not _AUTOMATION_DRY_RUN.get())
        if new_folder != getattr(automation, "trigger_folder", None):
            changes["trigger_folder"] = new_folder
    if "event_filter" in args or "trigger_event" in changes or "trigger_type" in changes or "trigger_expect" in args:
        raw_filter = args.get("event_filter") if "event_filter" in args else _jo(getattr(automation, "event_filter", None))
        if raw_filter and "event_filter" not in args and (trigger != "event"
                                                          or not event_filter_fits(raw_filter, next_event, next_expect)):
            raw_filter = None
        new_filter = validate_event_filter(raw_filter, trigger, next_event, next_expect)
        if new_filter != getattr(automation, "event_filter", None):
            changes["event_filter"] = new_filter
    if {"trigger_window", "trigger_offset"} & set(args) or "trigger_event" in changes or "trigger_type" in changes:
        from src.automations.info import is_calendar_event, validate_trigger_offset, validate_trigger_window
        raw_window = args.get("trigger_window") if "trigger_window" in args else _jo(getattr(automation, "trigger_window", None))
        if raw_window and "trigger_window" not in args and trigger not in ("event", "webhook"):
            raw_window = None
        raw_offset = args.get("trigger_offset") if "trigger_offset" in args else getattr(automation, "trigger_offset", None)
        if "trigger_offset" not in args and (trigger != "event" or not is_calendar_event(next_event)):
            raw_offset = None
        new_window = validate_trigger_window(raw_window, trigger)
        new_offset = validate_trigger_offset(raw_offset, trigger, next_event)
        if new_window != getattr(automation, "trigger_window", None):
            changes["trigger_window"] = new_window
        if new_offset != getattr(automation, "trigger_offset", None):
            changes["trigger_offset"] = new_offset
    if {"run_mode", "trigger_batch"} & set(args) or "trigger_type" in changes:
        keep = trigger in ("event", "webhook")
        merged = {"run_mode": args["run_mode"] if "run_mode" in args
                  else (getattr(automation, "run_mode", None) if keep else None),
                  "trigger_batch": args["trigger_batch"] if "trigger_batch" in args
                  else (_jo(getattr(automation, "trigger_batch", None)) if keep else None)}
        for key, value in _automation_run_mode_args(merged, trigger).items():
            if value != getattr(automation, key, None):
                changes[key] = value
    if "change_check" in args:
        new_check = _automation_change_check(args.get("change_check"), automation_type)
        if new_check != getattr(automation, "monitor_json", None):
            changes["monitor_json"] = new_check
    elif automation_type != "llm" and getattr(automation, "monitor_json", None):
        changes["monitor_json"] = None
    if "research_spec" in args:
        new_spec, spec_notes = _automation_research_spec_arg(args.get("research_spec"), automation_type, owner)
        warnings += spec_notes
        if new_spec != getattr(automation, "research_spec", None):
            changes["research_spec"] = new_spec
    elif automation_type != "research" and getattr(automation, "research_spec", None):
        changes["research_spec"] = None
    limits, retries, delays, hops = _automation_limits(args, automation)
    fields, sched_warnings = _automation_schedule_fields(
        args, base=_automation_fields_of(automation), tz_name=tz_name, fallback_clock=_automation_cron_clock(automation))
    warnings += sched_warnings
    _automation_check_zone(args, fields, tz_name)
    next_run = None
    if fields is not None:
        if trigger != "schedule":
            raise _AutomationToolError("This automation is not time-triggered; set trigger_type \"schedule\" with the schedule")
        next_run = _automation_check_fields(fields, tz_name)
        if _automation_same_schedule(fields, automation):
            fields = None
    elif trigger == "schedule" and (automation.trigger_type or "schedule") != "schedule":
        if not automation.schedule:
            raise _AutomationArgsError("Switching to trigger_type \"schedule\" needs a schedule, e.g. "
                                 "schedule \"daily 07:00\"")
        next_run = _automation_check_fields(_automation_fields_of(automation), tz_name)
        fields = _automation_fields_of(automation)
    same, other = _automation_self_delivery(prompt, changes.get("output_target", automation.output_target or "session"))
    target = changes.get("output_target", automation.output_target or "session")
    if same and ("prompt" in changes or "output_target" in changes):
        warnings.append(f"The prompt tells the run to deliver its own result, but deliver={target} already "
                        "delivers the final answer automatically. Remove the delivery instructions from the prompt.")
    reseal = any(k in changes for k in ("prompt", "automation_type", "action", "tool_families", "tool_names",
                                        "outside_tools"))
    perms = None
    missing, review = [], []
    if reseal:
        import asyncio
        sealed, perms, missing, review = await asyncio.to_thread(
            _automation_seal, prompt, automation_type, action_name, owner, effective_families,
            effective_names if automation_type == "llm" else None, effective_outside)
        if effective_families is None:
            before = _automation_permissions_for(automation)
            lost_tools = sorted(set(before.get("tools") or []) - set(perms.get("tools") or []) - _AUTOMATION_HIDDEN_TOOLS)
            lost_backends = sorted(set(before.get("backends") or []) - set(perms.get("backends") or []))
            if (lost_tools or lost_backends) and args.get("confirm_permission_change") is not True:
                lines = [f"Not changed: editing the prompt of '{automation.name}' re-seals its permissions against this "
                         "chat turn, and that would remove:"]
                if lost_tools:
                    lines.append("- tools: " + ", ".join(lost_tools))
                if lost_backends:
                    lines.append("- backends: " + ", ".join(lost_backends))
                lines.append("Ask the user to name those services in their message and edit again, pick tool "
                             "families with tools: [...], or pass confirm_permission_change: true to accept the "
                             "loss. Schedule, deliver and name edits do not touch permissions.")
                return {"error": "\n".join(lines), "exit_code": 1}
        changes["request_authority_json"] = sealed
    substantive = any(k in changes for k in ("prompt", "automation_type", "action", "tool_families", "tool_names",
                                             "outside_tools", "output_target", "research_spec", "save_to"))
    for col, value in changes.items():
        setattr(automation, col, value)
        if col == "monitor_json":
            automation.monitor_state = None
            changed.append("change_check")
        elif col != "request_authority_json":
            changed.append(col)
    if substantive:
        automation.created_via = "agent"
    for key, value in limits.items():
        if getattr(automation, key, None) != value:
            setattr(automation, key, value)
            changed.append(key)
    if trigger != "schedule" and "trigger_type" in changes:
        automation.next_run = None
    if "trigger_type" in changes:
        if trigger == "webhook":
            import secrets
            automation.webhook_token = secrets.token_urlsafe(32)
        else:
            automation.webhook_token = None
    if fields is not None:
        for col in ("schedule", "scheduled_time", "scheduled_day", "scheduled_date", "cron_expression"):
            setattr(automation, col, fields.get(col))
        if "schedule" not in changed:
            changed.append("schedule")
        if automation.status in ("active", "completed", "failed"):
            automation.next_run = next_run
            if automation.status in ("completed", "failed"):
                automation.status = "active"
        automation.retry_attempt = 0
        from src.automations.scheduler import reset_continuation
        reset_continuation(automation)
    if not changed:
        return {"response": f"No changes for automation '{automation.name}' (the values given match the current ones).",
                "exit_code": 0}
    if getattr(automation, "monitor_json", None) or getattr(automation, "monitor_review", None):
        review_json, script_error = await _automation_script_review(automation)
        if script_error:
            db.rollback()
            return {"error": f"Not changed: {script_error}", "exit_code": 1}
        automation.monitor_review = review_json
    mark_builtin_customized(automation, _builtin_before)
    db.commit()
    family_lines, family_warn = _automation_family_lines(effective_families, prompt, automation_type, owner, review,
                                                   getattr(automation, "outside_tools", None),
                                                   _jl(getattr(automation, "tool_names", None)) or None, perms)
    if "tool_families" in changes or "prompt" in changes:
        warnings += family_warn
    lines = [f"Updated automation [{automation.name}](#automation-{automation.id}): {', '.join(changed)}."]
    family_lines = list(family_lines) + _automation_family_detail_lines(
        _jl(getattr(automation, "tool_names", None)) or None, getattr(automation, "outside_tools", None) or "review",
        getattr(automation, "event_filter", None), trigger_event=getattr(automation, "trigger_event", None),
        window=getattr(automation, "trigger_window", None), offset=getattr(automation, "trigger_offset", None),
        expect=getattr(automation, "trigger_expect", None), overlap=automation)
    check_line = _automation_change_check_line(getattr(automation, "monitor_json", None))
    if check_line:
        family_lines.append(check_line)
        review_line = _automation_script_review_line(automation)
        if review_line:
            family_lines.append(review_line)
    spec_line = _automation_research_spec_line(getattr(automation, "research_spec", None))
    if spec_line:
        family_lines.append(spec_line)
    save_line = _automation_save_to_line(getattr(automation, "save_to", None))
    if save_line:
        family_lines.append(save_line)
    lines += _automation_plan_lines(
        name=automation.name, fields=_automation_fields_of(automation), tz_name=tz_name, trigger_type=automation.trigger_type or "schedule",
        trigger_event=automation.trigger_event, trigger_count=automation.trigger_count, target=automation.output_target,
        perms=perms if perms is not None else _automation_permissions_for(automation), missing=missing,
        max_retries=retries, delays=delays, max_hops=hops, warnings=warnings,
        next_run=automation.next_run if automation.status == "active" else None, family_lines=family_lines,
        automation_type=automation.automation_type or "llm", pinned=_automation_families_of(automation) is not None)
    if automation.status == "paused":
        lines.append("Status: paused (resume to run it).")
    out = {"response": "\n".join(lines), "exit_code": 0}
    cols = column_changes(automation, _cols_before)
    if cols:
        out["previous_cols"] = cols
    return out


def _automation_category_line(automation) -> str:
    """"; category X, tags a, b" for list / get."""
    from src.automations.category import category_of, tags_of
    tags = tags_of(automation)
    return f"; category {category_of(automation)}" + (f", tags {', '.join(tags)}" if tags else "")


def _automation_live_state(automation_id):
    try:
        from src.automations.event_bus import get_automation_scheduler
        scheduler = get_automation_scheduler()
        return scheduler.live_state(automation_id) if scheduler is not None else "idle"
    except Exception:
        return "idle"


_AUTOMATION_OWN_DATA_ACTIONS = frozenset({"list", "get", "preview", "create", "edit", "pause", "resume", "delete",
                                          "versions", "rollback"})


def _automation_run_text_outside(automation, run) -> str:
    """Provenance of text ``run`` of ``automation`` wrote: "outside", "" (clean) or "unknown"."""
    try:
        if getattr(automation, "monitor_json", None):
            return "outside"
        if (getattr(automation, "automation_type", None) or "llm") != "llm":
            return "unknown"
        from src.trust import taint
        session_id = getattr(automation, "session_id", None)
        if run is None:
            marked = not session_id or taint.is_tainted(session_id)
        else:
            marked = taint.marked_by(session_id, getattr(run, "finished_at", None))
        return "outside" if marked else ""
    except Exception:
        logger.debug("automation run provenance unknown", exc_info=True)
        return "unknown"


def _worst(a: str, b: str) -> str:
    return "outside" if "outside" in (a, b) else ("unknown" if "unknown" in (a, b) else "")


def _automation_own_data(result: Dict, provenance: str) -> Dict:
    """Clean = own data; outside = untrusted (arms + marks chat); unknown = arms turn only."""
    if result.get("error"):
        return result
    if provenance == "outside":
        result["untrusted_content"] = True
    elif not provenance:
        result["own_data_result"] = True
    return result


async def _automation_list(db, args, owner):
    from core.database import Automation
    from src.automations.schedule import describe_schedule
    q = db.query(Automation)
    if owner:
        q = q.filter(Automation.owner == owner)
    status_filter = str(args.get("status") or "").strip().lower()
    if status_filter:
        q = q.filter(Automation.status == status_filter)
    name_filter = str(args.get("name") or "").strip()
    query_filter = str(args.get("query") or args.get("search") or args.get("pattern")
                       or args.get("prompt") or args.get("match") or "").strip()
    if name_filter:
        q = q.filter(Automation.name == name_filter)
    elif query_filter:
        from sqlalchemy import or_
        q = q.filter(or_(Automation.name.contains(query_filter), Automation.prompt.contains(query_filter),
                         Automation.tags.contains(query_filter)))
    from src.automations.scheduler import listed
    automations = listed(q.order_by(Automation.created_at.desc()).all())
    category_filter = None
    if args.get("category"):
        from src.automations.category import category_of, clean_category
        try:
            category_filter = clean_category(args.get("category"))
        except ValueError as exc:
            return invalid_args(str(exc))
        automations = [t for t in automations if category_of(t) == category_filter]
    if not automations:
        suffix = f" matching '{name_filter or query_filter}'" if (name_filter or query_filter) else ""
        suffix += f" in category {category_filter}" if category_filter else ""
        return {"response": f"No automations found{suffix}.", "exit_code": 0}
    try:
        from src.automations.info import latest_runs
        latest = latest_runs(db, [t.id for t in automations])
    except Exception:
        latest = {}
    tz_default = _automation_tz(db, owner=owner)
    try:
        from src.automations.audit import acknowledgements
        acks = acknowledgements(db, [t.id for t in automations])
    except Exception:
        acks = {}
    lines = [f"Found {len(automations)} automations (times in {_automation_zone(tz_default)[1]}):"]
    outside = ""
    for idx, t in enumerate(automations, 1):
        tz_name = tz_default
        state = _automation_live_state(t.id)
        bits = [t.status or "unknown"] + ([state] if state != "idle" else [])
        line = f"{idx}. [{t.name}](#automation-{t.id}) — {', '.join(bits)}; {describe_schedule(t, tz_name)}"
        line += _automation_category_line(t)
        if t.schedule == "cron" and t.cron_expression and (t.trigger_type or "schedule") == "schedule":
            line += f" [cron: {t.cron_expression}]"
        if t.status == "active" and t.next_run:
            line += f"; next {_automation_local(t.next_run, tz_name)}"
        try:
            from src.automations.audit import overdue_info
            streak = int(getattr(t, "consecutive_failures", 0) or 0)
            if streak:
                line += f"; FAILING ({streak} in a row)"
            over = overdue_info(t, tz_name=tz_name, acknowledged_at=acks.get(t.id))
            if over:
                line += f"; OVERDUE (expected a good run by {_automation_local(over['expected_by'], tz_name)})"
        except Exception as e:  # Report missing health, don't drop
            line += f"; health: unavailable ({type(e).__name__}: {str(e)[:80]})"
        if (t.automation_type or "llm") == "research" and getattr(t, "research_spec", None):
            from src.research.spec import describe_automation_spec
            line += f"; research spec: {describe_automation_spec(t.research_spec)}"
        last = latest.get(t.id)
        if last is not None:
            text = (last.result or last.error or "").strip().replace("\n", " ")
            line += f"; last run {last.status} {_automation_local(last.started_at, tz_name)}"
            if text:
                line += f' — "{text[:150]}{"…" if len(text) > 150 else ""}"'
                outside = _worst(outside, _automation_run_text_outside(t, last))
        lines.append(line)
    lines.append("find_automations get with an automation_id shows its settings, permissions and run history.")
    return _automation_own_data({"response": "\n".join(lines), "exit_code": 0}, outside)


async def _automation_get(db, args, owner):
    from core.database import AutomationRun
    from src.automations.schedule import describe_output_target, describe_schedule
    from src.automations.tool_families import describe_families, family_warnings, automation_families
    automation, error = _automation_lookup(db, args, owner, "get")
    if error:
        return error
    tz_name = _automation_tz(db, automation)
    _, retries, delays, hops = _automation_limits({}, automation)
    state = _automation_live_state(automation.id)
    lines = [f"Automation [{automation.name}](#automation-{automation.id}) (id: {automation.id})",
             f"Status: {automation.status}" + (f", {state}" if state != "idle" else ""),
             f"Type: {automation.automation_type or 'llm'}" + (f" ({automation.action})" if automation.action else ""),
             f"Schedule: {describe_schedule(automation, tz_name)}"
             + (f" [cron: {automation.cron_expression}]" if automation.schedule == "cron" and automation.cron_expression else ""),
             "Category:" + _automation_category_line(automation)[len("; category"):]]
    if automation.status == "active" and automation.next_run:
        lines.append(f"Next run: {_automation_local(automation.next_run, tz_name)} ({_automation_zone(tz_name)[1]})")
    lines.append(f"Delivery: {describe_output_target(automation.output_target, automation.name)}")
    save_line = _automation_save_to_line(getattr(automation, "save_to", None))
    if save_line:
        lines.append(save_line)
    if automation.prompt:
        lines.append(f"Prompt: {automation.prompt}")
    families = automation_families(automation)
    if families is not None:
        lines.append(f"Tool families: {describe_families(families)} (ids: {', '.join(families) or 'none'})")
        for w in family_warnings(families, automation.prompt, owner):
            lines.append(f"WARNING: {w}")
    elif (automation.automation_type or "llm") == "llm":
        lines.append("Tool families: not pinned (tools follow the prompt wording)")
    from src.automations.info import json_list as _jl
    lines += _automation_family_detail_lines(_jl(getattr(automation, "tool_names", None)) or None,
                                getattr(automation, "outside_tools", None) or "review", getattr(automation, "event_filter", None),
                                trigger_event=getattr(automation, "trigger_event", None),
                                window=getattr(automation, "trigger_window", None),
                                offset=getattr(automation, "trigger_offset", None),
                                expect=getattr(automation, "trigger_expect", None), overlap=automation)
    check_line = _automation_change_check_line(getattr(automation, "monitor_json", None))
    if check_line:
        lines.append(check_line)
    if (automation.automation_type or "llm") == "research":
        lines.append(_automation_research_spec_line(getattr(automation, "research_spec", None))
                     or "Research spec: Settings defaults (questions skipped)")
    lines.append("Created by: " + ("the assistant" if getattr(automation, "created_via", None) == "agent" else "the user"))
    try:
        from src.tools.impl.automation_tools import nested_settings, settings_of
        lines.append("Fields (save_automation shape; edit takes the keys to change): "
                     + json.dumps(nested_settings(automation, tz_name), ensure_ascii=False, default=str))
        advanced = settings_of(automation)
        if advanced:
            lines.append("Settings (automation_settings shape): "
                         + json.dumps(advanced, ensure_ascii=False, default=str))
    except Exception:
        logger.debug("nested automation settings unavailable", exc_info=True)
    if int(getattr(automation, "pending_trigger", 0) or 0):
        lines.append(f"Owed runs: {int(automation.pending_trigger)} trigger(s) arrived while it was busy")
    perms = _automation_permissions_for(automation)
    lines.extend(_automation_tool_lines(perms, automation_families(automation) is not None, (automation.automation_type or "llm") == "llm"))
    if perms.get("backends"):
        lines.append("Backends: " + ", ".join(perms["backends"]))
    if perms.get("legacy_identity_warning"):
        lines.append("WARNING: " + ", ".join(perms["legacy_identity_warning"]) + " were sealed before services "
                     "were locked to their configuration; the user should re-save this automation in Automations.")
    if getattr(automation, "use_memory", False):
        lines.append("Memory: saved memories are recalled for each run")
    if int(getattr(automation, "keep_runs", None) or 0):
        lines.append(f"Past runs: the last {int(automation.keep_runs)} runs' messages and replies go into each run")
    lines.extend(_automation_quality_lines(automation))
    from src.automations.info import parse_lessons
    _ls = parse_lessons(getattr(automation, "lessons", None))
    if _ls:
        lines.append("Lessons (the user accepted; each run gets them): " + "; ".join(i["text"] for i in _ls))
    if getattr(automation, "version", None):
        lines.append(f"Version: {automation.version} (find_automations versions lists them)")
    if getattr(automation, "task_filter", None):
        from src.tasks import filters as _tf
        _saved = _tf.find(automation.owner or "", automation.task_filter)
        lines.append(f"Task input: saved filter {_saved['name'] if _saved else automation.task_filter + ' (deleted)'}: "
                     "its current tasks go into each run")
    if getattr(automation, "format_guide", None):
        lines.append(f"Format: each run writes following the '{automation.format_guide}' writing guide (Formats/)")
    lines.append(f"Retries: {retries}" + (f" (after {', '.join(map(str, delays))} min)" if retries else "")
                 + f"; continuation hop {int(automation.hop_count or 0)}/{hops}")
    try:
        from src.automations.audit import acknowledgements, health_lines
        lines += health_lines(automation, tz_name=tz_name,
                              acknowledged_at=acknowledgements(db, [automation.id]).get(automation.id))
    except Exception as e:
        lines.append(f"Health: unavailable ({type(e).__name__}: {str(e)[:120]})")
    outside = ""
    if getattr(automation, "state_json", None):
        lines.append(f"Continuation notes: {automation.state_json[:300]}")
        outside = _automation_run_text_outside(automation, None)
    try:
        from src.automations import held_calls
        held = held_calls.public(held_calls.get(automation.id))
        if held:
            lines.append(f"Held for approval: {held.get('tool')} (the user can approve and re-run it in Automations)")
    except Exception:
        pass
    try:
        want = max(0, int(args.get("runs") if args.get("runs") not in (None, "") else 5))
    except (TypeError, ValueError):
        want = 5
    run_q = db.query(AutomationRun).filter(AutomationRun.automation_id == automation.id).order_by(AutomationRun.started_at.desc())
    run_total = run_q.count()
    runs = (run_q.limit(want) if want else run_q).all()
    if runs:
        lines.append(f"Last {len(runs)} of {run_total} runs ({_automation_zone(tz_name)[1]})"
                     + ("; runs=0 lists all" if len(runs) < run_total else "") + ":")
        lines += [f"- {_automation_run_line(r, tz_name, 300)}" for r in runs]
        for r in runs:
            if r.result or r.error or getattr(r, "tool_failures", None):
                outside = _worst(outside, _automation_run_text_outside(automation, r))
    else:
        lines.append("No runs yet.")
    return _automation_own_data({"response": "\n".join(lines), "exit_code": 0}, outside)


async def _automation_pause_resume(db, args, owner, action):
    from src.automations.scheduler import compute_next_run
    automation, error = _automation_lookup(db, args, owner, action)
    if error:
        return error
    tz_name = _automation_tz(db, automation)
    if action == "pause":
        automation.status = "paused"
    else:
        _automation_require_admin(owner, automation.automation_type, automation.action)
        if getattr(automation, "is_draft", False):  # Drafts never run
            raise _AutomationToolError("This automation is an unfinished draft from the form; the user finishes it "
                                       "with Create (or edit it, then the user creates it)")
        automation.status = "active"
        automation.retry_attempt = 0
        if (automation.trigger_type or "schedule") == "schedule":
            automation.next_run = compute_next_run(automation.schedule, automation.scheduled_time, automation.scheduled_day,
                                             automation.scheduled_date, cron_expression=automation.cron_expression,
                                             tz_name=tz_name)
            if automation.next_run is None:
                raise _AutomationToolError("This automation's schedule has no future run (a past one-off date?); edit its "
                                     "schedule instead")
    db.commit()
    reply = f"Automation [{automation.name}](#automation-{automation.id}) {action}d"
    if action == "resume" and automation.next_run:
        reply += f"; next run {_automation_local(automation.next_run, tz_name)} ({_automation_zone(tz_name)[1]})"
    return {"response": reply + ".", "exit_code": 0}


async def _automation_pause(db, args, owner):
    return await _automation_pause_resume(db, args, owner, "pause")


async def _automation_resume(db, args, owner):
    return await _automation_pause_resume(db, args, owner, "resume")


async def _automation_delete(db, args, owner):
    automation, error = _automation_lookup(db, args, owner, "delete")
    if error:
        return error
    from src.automations import automation_trash
    out = automation_trash.trash_automation(db, automation)
    if out.get("deferred"):
        return {"response": f"Automation '{out['name']}' goes to the Trash when this run ends (user can "
                            f"restore it from Library > Trash).", "exit_code": 0}
    stopped = " Its running run was stopped." if out.get("cancelled") else ""
    return {"response": f"Automation '{out['name']}' moved to the Trash (user can restore it from "
                        f"Library > Trash).{stopped}", "exit_code": 0,
            **({"trash": {"source": "automations", "id": out["id"]}} if out.get("id") else {})}


def _pause_all_on() -> bool:
    try:
        from src.automations.scheduler import _pause_all
        return bool(_pause_all())
    except Exception:
        return False


def _automation_replay_arg(db, args, owner):
    """run_id -> (automation id, replay {"run_id", "items"}); ValueError when unusable."""
    from core.database import Automation, AutomationRun
    from src.automations.info import stored_run_input
    run_id = str(args.get("run_id") or "").strip()
    if not run_id:
        return None, None
    row = (db.query(AutomationRun, Automation).join(Automation, Automation.id == AutomationRun.automation_id)
           .filter(AutomationRun.id == run_id, Automation.owner == owner).first())
    if row is None:
        raise _AutomationArgsError(f"No run {run_id!r}; get shows run ids")
    items = stored_run_input(row[0])
    if not items:
        raise _AutomationArgsError("That run had no trigger input to use again; use run_now without run_id")
    return row[1].id, {"run_id": run_id, "items": items}


async def _automation_test(db, args, owner):
    """Dry run (no changes, nothing delivered); run_id = with that run's input."""
    return await _automation_run_now(db, {**args, "_dry_run": True}, owner)


async def _automation_run_now(db, args, owner):
    import asyncio
    import time as _time
    from core.database import AutomationRun
    from src.automations.scheduler import current_automation_run
    dry = args.get("_dry_run") is True
    replay_automation, replay = _automation_replay_arg(db, args, owner)
    if replay_automation and not args.get("automation_id"):
        args = {**args, "automation_id": replay_automation}
    automation, error = _automation_lookup(db, args, owner, "test" if dry else "run_now")
    if error:
        return error
    if replay_automation and replay_automation != automation.id:
        raise _AutomationArgsError("run_id is a run of another automation")
    if dry and (automation.automation_type or "llm") != "llm":
        raise _AutomationArgsError("test works for prompt automations only (actions and research change things)")
    _automation_require_admin(owner, automation.automation_type, automation.action)
    _automation_refuse_data_backup(automation.automation_type, automation.action)
    running = current_automation_run()
    if running and (dry or replay):
        return _automation_error("test and run_id work only outside automation runs.", "run_now")
    if running and running["automation_id"] == automation.id:
        return _automation_error("An automation cannot start itself while it runs; use continue_later to run again later.",
                           "continue_later")
    from src.automations.event_bus import get_automation_scheduler
    scheduler = get_automation_scheduler()
    if not scheduler:
        return {"error": "Automation scheduler not available", "exit_code": 1}
    automation_id, name, tz_name = automation.id, automation.name, _automation_tz(db, automation)
    seen = {r.id for r in db.query(AutomationRun.id).filter(AutomationRun.automation_id == automation_id).all()}
    db.commit()
    if running:
        from src.constants import AUTOMATION_CHAIN_MAX_HOPS
        hop = int(running.get("hop") or 0) + 1
        if hop > AUTOMATION_CHAIN_MAX_HOPS:
            return _automation_error(f"Not started: {AUTOMATION_CHAIN_MAX_HOPS} automation-to-automation starts in a row "
                               "reached (one automation starting another); this chain stops here.", "run_now")
        if _pause_all_on():
            await scheduler.run_automation_now(automation_id, source="chain", hop=hop)
            return {"response": f"Automation [{name}](#automation-{automation_id}) not started now: all automations are "
                                "paused. It runs once they are resumed.", "exit_code": 0}
        if not await scheduler.run_automation_now(automation_id, source="chain", hop=hop):
            return {"error": f"Automation '{name}' is already running or queued; check it with get.",
                    "exit_code": 1}
    elif not await scheduler.run_automation_now(automation_id, source="manual", **({"dry_run": True} if dry else {}),
                                                **({"replay": replay} if replay else {})):
        return {"error": f"Automation '{name}' is already running or queued; check it with get.", "exit_code": 1}
    if running:
        # in-run queue serial: waiting would block
        return {"response": f"Automation [{name}](#automation-{automation_id}) queued; it starts after this run finishes "
                            "(wait is ignored inside an automation run). Its result is delivered as usual.",
                "exit_code": 0}
    started = ("Dry run of" if dry else "Automation") + f" [{name}](#automation-{automation_id}) started" + (
        " with that run's input" if replay else "")
    after = ("nothing is changed or delivered; the result is on the run" if dry
             else "its result is delivered as usual")
    if args.get("wait") is not True:
        return {"response": f"{started}; {after}. Use get to see the run.", "exit_code": 0}
    cap = _AUTOMATION_RUN_WAIT_CAP_SECONDS
    if isinstance(args.get("wait_seconds"), int) and not isinstance(args.get("wait_seconds"), bool):
        cap = max(1, min(cap, args["wait_seconds"]))
    deadline = _time.monotonic() + cap
    while True:
        db.expire_all()
        runs = [r for r in db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id)
                .order_by(AutomationRun.started_at.desc()).limit(20).all() if r.id not in seen]
        done = [r for r in runs if r.status not in ("queued", "running")]
        if done:
            run = done[0]
            return {"response": f"Automation [{name}](#automation-{automation_id}) finished: "
                                + _automation_run_line(run, tz_name, 4000), "exit_code": 0}
        if _time.monotonic() >= deadline:
            return {"response": f"Automation [{name}](#automation-{automation_id}) is still running after {cap}s; check it later "
                                "with get.", "exit_code": 0}
        db.commit()
        await asyncio.sleep(_AUTOMATION_RUN_POLL_SECONDS)


async def _automation_continue_later(db, args, owner):
    from core.database import Automation
    from src.constants import AUTOMATION_CONTINUATION_MIN_DELAY_SECONDS, AUTOMATION_STATE_JSON_MAX_BYTES
    from src.automations.scheduler import current_automation_run
    running = current_automation_run()
    if not running:
        return _automation_error("continue_later works only inside a running automation (it reschedules that "
                           "automation). From a chat, continuing later is schedule_wakeup.", "continue_later")
    from src.automations.event_bus import get_automation_scheduler
    scheduler = get_automation_scheduler()
    if not scheduler:
        return {"error": "Automation scheduler not available", "exit_code": 1}
    notes = str(args.get("notes") or "")
    if len(notes.encode("utf-8")) > AUTOMATION_STATE_JSON_MAX_BYTES:
        raise _AutomationArgsError(f"notes must be at most {AUTOMATION_STATE_JSON_MAX_BYTES} bytes; keep only what the "
                             "next run needs")
    done = args.get("done") is True
    delay = 0
    if not done:
        delay = _automation_after_seconds(args.get("after"))
        if delay < AUTOMATION_CONTINUATION_MIN_DELAY_SECONDS:
            raise _AutomationArgsError(f"after must be at least {AUTOMATION_CONTINUATION_MIN_DELAY_SECONDS // 60} minutes")
        if delay > 7 * 86400:
            raise _AutomationArgsError("after must be at most 7 days")
    result = scheduler.schedule_continuation(running["automation_id"], delay, notes, done=done)
    if not result.get("ok") and not result.get("hop_limit_reached"):
        return {"error": f"continue_later failed: {result.get('error') or 'unknown error'}", "exit_code": 1}
    from datetime import datetime
    row = db.query(Automation).filter(Automation.id == running["automation_id"]).first()
    tz_name = _automation_tz(db, row)
    nxt = result.get("next_run")
    nxt_text = _automation_local(datetime.fromisoformat(nxt.replace("Z", "")), tz_name) if nxt else "none"
    if result.get("hop_limit_reached"):
        return {"response": f"Hop limit reached ({result['hop_count']}/{result['max_hops']}): this automation will not "
                            "continue. Finish with what is done and say what is left; the notes are kept in the "
                            "run result.", "exit_code": 0}
    if result.get("done"):
        return {"response": f"Continuation cleared; the automation is back on its own schedule (next run {nxt_text}). "
                            "Finish with your answer.", "exit_code": 0}
    return {"response": f"Continuation scheduled: hop {result['hop_count']}/{result['max_hops']}, next run "
                        f"{nxt_text} ({_automation_zone(tz_name)[1]}). Your notes will be given to that run. Finish "
                        "this run now with a short summary of what is done.", "exit_code": 0}


async def _automation_review_updates(db, args, owner):
    """Start background "Review for updates"; proposals become ask-mode cards."""
    from src.automations.review_updates import tool_start
    return tool_start(owner, str(args.get("object_type") or "automations"))


async def _automation_audit(db, args, owner):
    """model-free 7-day health report of user's automations, never pushed."""
    import asyncio
    from src.automations import audit as automation_audit
    result = await asyncio.to_thread(automation_audit.run_audit_sync, owner)
    return {"response": result["text"] + f"\n\n(Weekly audit: {automation_audit.describe_schedule()}.)",
            "exit_code": 0}


async def _automation_queue(db, args, owner):
    """Overnight queue listing (open jobs in order, tonight's planned automations, last results)."""
    import asyncio
    from src.overnight.routes import listing
    data = await asyncio.to_thread(listing, owner or "")
    lines = [f"Overnight queue{' (paused)' if data['paused'] else ''}: {data['status'].get('waiting') or 'runs now when there is work'}"]
    for j in data["jobs"]:
        prog = j.get("progress") or {}
        done = f" {prog.get('done')}/{prog['total']}" if prog.get("total") else ""
        lines.append(f"- [{j['id']}] {j['title']} ({j['kind']}, {j['state']}{done}, priority {j['priority']}, "
                     f"by {j['created_by']})" + (f": {j['note']}" if j.get("note") else ""))
    for p in data["planned"]:
        lines.append(f"- planned: {p['title']} (automation {p['automation_id']}, joins {p['joins_at']})")
    for j in data["finished"][:5]:
        lines.append(f"- {j['state']}: {j['title']}" + (f": {j['error']}" if j.get("error") else ""))
    if len(lines) == 1:
        lines.append("Nothing queued.")
    return {"response": "\n".join(lines), "exit_code": 0}


async def _automation_queue_add(db, args, owner):
    """Add an overnight queue job (podcast link / transcribe / reembed)."""
    import asyncio
    kind = str(args.get("job_kind") or "")
    job = args.get("job") if isinstance(args.get("job"), dict) else {}
    outside = sorted(k for k in ("url", "title", "folder", "files", "path", "steps", "priority") if k in args)
    if outside:
        raise _AutomationArgsError(f"{', '.join(outside)} given beside job; the job's details go inside job"
                                   + (" (transcribe reads job.folder or job.files, not path)" if "path" in outside
                                      else "") + ".")
    from src.models.interactive_gate import automation_model_wait_mode
    by = "automation" if automation_model_wait_mode() is not None else "agent"
    try:
        if kind == "podcast":
            from src.overnight import podcast
            row = await asyncio.to_thread(podcast.add_item, owner or None, job.get("url"), title=job.get("title") or "",
                                          added_by=by)
            return {"response": f"Added to the reading list ({row['state']}): {row['url']}. It becomes a podcast "
                                "episode in the overnight queue.", "exit_code": 0}
        if kind not in ("transcribe", "reembed"):
            raise _AutomationArgsError("job_kind must be podcast, transcribe or reembed")
        from src.overnight.store import enqueue
        payload = {k: v for k, v in job.items() if k not in ("priority", "title")}
        row = await asyncio.to_thread(enqueue, kind, payload, owner or None, job.get("priority"), created_by=by,
                                      title=str(job.get("title") or ""))
    except ValueError as exc:
        raise _AutomationArgsError(str(exc))
    return {"response": f"Queued [{row['id']}] {row['title']} ({row['state']}); it runs while the user is away.",
            "exit_code": 0}


async def _automation_queue_cancel(db, args, owner):
    """Cancel an open overnight queue job."""
    import asyncio
    from src.overnight.store import cancel
    try:
        row = await asyncio.to_thread(cancel, str(args.get("job_id") or ""), owner or None)
    except KeyError:
        raise _AutomationArgsError("No open job with that job_id (overnight_queue action=list shows them).")
    return {"response": f"Cancelled [{row['id']}] {row['title']}.", "exit_code": 0}


_AUTOMATION_ACTIONS = {
    "audit": _automation_audit,
    "list": _automation_list, "get": _automation_get, "preview": _automation_preview, "create": _automation_create,
    "edit": _automation_edit, "run_now": _automation_run_now, "pause": _automation_pause, "resume": _automation_resume,
    "delete": _automation_delete, "continue_later": _automation_continue_later,
    "review_updates": _automation_review_updates,
    "test": _automation_test,
    "versions": _automation_versions, "rollback": _automation_versions,
    "queue": _automation_queue, "queue_add": _automation_queue_add,
    "queue_cancel": _automation_queue_cancel,
}


# ── API call tool ─────────────────────────────────────────────────────────

async def do_api_call(content: str, owner: Optional[str] = None) -> Dict:
    """Execute API call to registered integration (``owner``'s TickTick included once connected)."""
    from src.integrations.store import api_integrations, execute_api_call
    try:
        args = json.loads(content)
    except json.JSONDecodeError:
        lines = content.strip().split("\n")
        args = {"integration": lines[0].strip() if lines else ""}
        if len(lines) > 1:
            parts = lines[1].strip().split(" ", 1)
            args["method"] = parts[0] if parts else "GET"
            args["path"] = parts[1] if len(parts) > 1 else "/"
        if len(lines) > 2:
            try:
                args["body"] = json.loads("\n".join(lines[2:]))
            except json.JSONDecodeError:
                pass

    integration_name = args.get("integration", "")
    from src.tools.runtime.remote_resources import active_backend_operation
    bound = active_backend_operation()
    if bound is not None:
        bound.validate()
        if bound.resource.namespace != "integration":
            return {"error": "API call has no integration resource binding", "exit_code": 1}
        integration_name = bound.resource.server_id
        owner = bound.owner
    integrations = api_integrations(owner)
    intg = next((i for i in integrations if i["id"] == integration_name
                 or (bound is None and i["name"].lower() == integration_name.lower())), None)
    if not intg:
        available = ", ".join(i["name"] for i in integrations if i.get("enabled", True))
        return {"error": f"No integration matching '{integration_name}'. Available: {available or 'none configured'}", "exit_code": 1}

    extra_headers = args.get("headers")
    if args.get("secrets"):
        from src.trust.keyvault.http import api_call_headers
        vault_headers, refusal = api_call_headers(intg)
        if refusal:
            return {"error": refusal, "exit_code": 1, "blocked": True}
        extra_headers = {**(extra_headers if isinstance(extra_headers, dict) else {}), **vault_headers}

    return await execute_api_call(
        intg["id"],
        args.get("method", "GET"),
        args.get("path", "/"),
        params=args.get("params"),
        body=args.get("body"),
        extra_headers=extra_headers,
        integration=intg,
    )


# app_api refuses: auth/token/user admin, host shell
_APP_API_BLOCKLIST_PREFIXES = (
    "/api/auth",
    "/api/users",
    "/api/tokens",
    "/api/admin",
    "/api/shell",
    "/api/data",
    "/api/trust",
)

# (method, prefix) refusals; use dedicated tools / UI
_APP_API_BLOCKLIST_METHOD_PATH = (
    ("GET",    "/api/email/accounts"),
    ("POST",   "/api/research/start"),
    ("GET",    "/api/search"),
    ("POST",   "/api/search"),
    ("POST",   "/api/calendar/events"),
    ("PUT",    "/api/calendar/events"),
    ("DELETE", "/api/calendar/events"),
)


_APP_API_WRITE_BLOCKLIST = (
    (re.compile(r"^/api/presets(?:/|$)"),
     "Personas, presets and the operating manual are set in the UI only (they go into the trusted system role)."),
    (re.compile(r"^/api/automations(?:/|$)"), "Use find_automations / save_automation / control_automation for automations."),
    (re.compile(r"^/api/webhooks(?:/|$)"), "Use the `manage_webhooks` tool for webhooks."),
    (re.compile(r"^/api/memory(?:/|$)"), "Use the `manage_memory` tool for memories."),
    (re.compile(r"^/api/skills(?:/|$)"), "Use the `manage_skills` tool for skills."),
    (re.compile(r"^/api/entities(?:/|$)"), "Use the entity tools (find_entities, change_entity, entity_facts, link_entities) for entities."),
    (re.compile(r"^/api/todos(?:/|$)"), "Use the task tools (find_tasks, change_task, organise_tasks) for tasks."),
    (re.compile(r"^/api/integrations(?:/|$)"),
     "Integrations (the TickTick connection included) are set up in the UI only; call a connected one with api_call."),
    (re.compile(r"^/api/document/[^/]+/share-links(?:/|$)"),
     "Share links are created by the user in the Documents panel, never by the assistant."),
    (re.compile(r"^/api/document/[^/]+/comments(?:/|$)"),
     "Use the `manage_documents` tool (comments / comment_reply / comment_resolve) for comments."),
    (re.compile(r"^/api/mcp(?:/|$)"), "Use the `manage_mcp` tool for MCP servers; their headers and per-tool switches are set in the UI only."),
    (re.compile(r"^/api/session/[^/]+/mcp(?:/|$)"),
     "The user connects and disconnects MCP servers of a chat; request_tools mcp:<server> connects an available one."),
    (re.compile(r"^/api/prefs(?:/|$)"), "User preferences (and the TickTick token) are changed in the UI only."),
    (re.compile(r"^/api/system-prompt(?:/|$)"), "The operating prompt is edited in the UI only."),
    (re.compile(r"^/api/tools(?:/|$)"),
     "Tool switches and tool instructions are changed in Settings > Agent Tools only."),
    (re.compile(r"^/api/personas(?:/|$)"),
     "Personas are created, edited and switched in the UI only (they go into the trusted system role)."),
    (re.compile(r"^/api/wizards/state(?:/|$)"),
     "Chat wizards are started and stopped by the user in the UI only."),
    (re.compile(r"^/api/plans(?:/|$)"), "Plans are approved or dropped by the user on the plan card only."),
    (re.compile(r"^/api/lookout(?:/|$)"),
     "Use the `ask_lookout` tool; Lookout cards are accepted or run by the user only."),
    (re.compile(r"^/api/trash(?:/|$)"),
     "The Trash is emptied, restored and purged by the user in the UI only."),
    (re.compile(r"^/api/projects(?:/|$)"),
     "Use the `manage_project` tool; creating, card, sections, links, Log, moving chats and delete are its actions. "
     "Archiving and code settings are the user's, in the UI."),
    (re.compile(r"^/api/gallery/generate$"), "Use the `generate_image` tool."),
    (re.compile(r"^/api/visuals(?:/|$)"), "Use the visual tools (`make_graphic`, `draw_custom`, `animate_puppets`, `find_visual`)."),
    (re.compile(r"^/api/(?:block-edit|diagrams)(?:/|$)"),
     "Edit with agent is the user's dialog; edit pages with `write_wiki` and documents with `manage_documents`."),
    (re.compile(r"^/api/notifications(?:/|$)"), "Notifications are set in Settings only."),
    (re.compile(r"^/api/themes(?:/|$)"), "Theme Custom CSS is set by an admin in the Theme window only."),
    (re.compile(r"^/api/reindex(?:/|$)"), "Reindexing is started in Settings only."),
    (re.compile(r"^/api/setup(?:/|$)"), "Setup is done in Settings only."),
    (re.compile(r"^/api/model-hosts(?:/|$)"),
     "Model hosts (tokens, token variables, tests, load / unload, roles) are managed in Settings only."),
    (re.compile(r"^/api/model-endpoints(?:/|$)"),
     "Use the `manage_models` tool (add_host, delete_host, enable, disable); tests and other endpoint details are in Settings only."),
    (re.compile(r"^/api/companion(?:/|$)"),
     "Companion pairing mints an API token; the admin pairs devices in the UI only."),
    (re.compile(r"^/api/email/(?:send|schedule|pending)(?:/|$)"),
     "Use the `send_email` tool; mail it stages is approved by the user only."),
    # changed host would get stored password
    (re.compile(r"^/api/email/(?:accounts|config)(?:/|$)"),
     "Mail accounts and servers are set in Settings only."),
    (re.compile(r"^/api/email/delete-permanent(?:/|$)"),
     "Use manage_email (delete moves to Trash); emails are deleted for good in the UI only."),
    (re.compile(r"^/api/calendar/(?:config|test)(?:/|$)"),
     "Calendar accounts and servers are set in Settings only."),
    (re.compile(r"^/api/embeddings(?:/|$)"),
     "The embedding endpoint and its models are set in Settings only (every memory passes through it)."),
    # injected messages read as user's words
    (re.compile(r"^/api/session/[^/]+/(?:message|inject_messages|edit-message|update-last-meta|"
                r"delete-messages|truncate|merge-last-assistant|memory-injection|skill-injection)$"),
     "Chat history is written by the chat itself; use `manage_session` for chats."),
)


def _app_api_write_blocked(method: str, path: str) -> str | None:
    if method.upper() == "GET":
        return None
    for pattern, message in _APP_API_WRITE_BLOCKLIST:
        if pattern.match(path):
            return message
    return None


_APP_API_UNQUOTE_ROUNDS = 5


def _app_api_normalize_path(raw: str):
    """(normalised path, error or None) for app_api call.

    Decoded until stable; refuses "."/".." / empty segments, backslash, control chars.
    """
    from urllib.parse import unquote
    text = str(raw or "")
    text = text.split("#", 1)[0]
    path, sep, query = text.partition("?")
    decoded = path
    for _ in range(_APP_API_UNQUOTE_ROUNDS):
        nxt = unquote(decoded)
        if nxt == decoded:
            break
        decoded = nxt
    else:
        return "", "Path refused: too many layers of percent-encoding."
    bad = "Path refused: use a plain path such as /api/gallery/123 (no '..', '//', backslashes or encoded characters)."
    if (not decoded.startswith("/") or "\\" in decoded or "%" in decoded or "?" in decoded or "#" in decoded
            or any(ord(c) < 0x20 or ord(c) == 0x7f for c in decoded)):
        return "", bad
    segments = decoded.split("/")[1:]
    trailing = decoded.endswith("/")
    if any(seg in (".", "..", "") for seg in (segments[:-1] if trailing else segments)):
        return "", bad
    import posixpath
    normal = posixpath.normpath(decoded) + ("/" if trailing else "")
    if normal.startswith("//") or normal != decoded:
        return "", bad
    return normal + (sep + query if sep else ""), None


async def do_app_api(content: str, owner: Optional[str] = None) -> Dict:
    """Loopback to allowed internal Outis API endpoints.

    Args: action "call" (default) | "endpoints", path, method, body, query.
    """
    from src.tools.impl._common import _internal_headers, _INTERNAL_BASE

    import httpx
    try:
        args = tool_args(content)
    except ValueError as e:
        return {"error": str(e), "exit_code": 1}

    action = (args.get("action") or "call").lower()
    base = _INTERNAL_BASE

    if action == "endpoints":
        kw = (args.get("filter") or "").lower()
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(f"{base}/openapi.json",
                                        headers=_internal_headers())
                data = resp.json()
        except Exception as e:
            return {"error": f"OpenAPI fetch failed: {e}", "exit_code": 1}
        rows: List[Dict[str, Any]] = []
        for path, methods in (data.get("paths") or {}).items():
            if not isinstance(methods, dict):
                continue
            if any(path.startswith(p) for p in _APP_API_BLOCKLIST_PREFIXES):
                continue
            for method, op in methods.items():
                if method.lower() not in ("get", "post", "put", "patch", "delete"):
                    continue
                if _app_api_write_blocked(method, path):
                    continue
                if any(method.upper() == m and path.startswith(p) for m, p in _APP_API_BLOCKLIST_METHOD_PATH):
                    continue
                summary = (op or {}).get("summary") or (op or {}).get("description") or ""
                if isinstance(summary, str):
                    summary = summary.strip().split("\n")[0][:140]
                if kw and kw not in path.lower() and kw not in (summary or "").lower():
                    continue
                rows.append({"method": method.upper(), "path": path, "summary": summary})
        rows.sort(key=lambda r: (r["path"], r["method"]))
        if not rows:
            return {"output": f"No endpoints match filter {kw!r}." if kw else "No endpoints found.", "exit_code": 0}
        lines = [f"{len(rows)} endpoint(s)" + (f" matching {kw!r}" if kw else "") + ":"]
        for r in rows:
            line = f"  {r['method']:6s} {r['path']}"
            if r["summary"]:
                line += f"  — {r['summary']}"
            lines.append(line)
        return {"output": "\n".join(lines), "endpoints": rows, "exit_code": 0}

    path = args.get("path") or ""
    if not path:
        return invalid_args("path is required (e.g. '/api/gallery/library')")
    if not path.startswith("/"):
        path = "/" + path
    path, path_error = _app_api_normalize_path(path)
    if path_error:
        return {"error": path_error, "exit_code": 1}
    if any(path.startswith(p) for p in _APP_API_BLOCKLIST_PREFIXES):
        return {"error": f"Path blocked for safety: {path}. Sensitive endpoints are off-limits via app_api.", "exit_code": 1}

    method = (args.get("method") or "GET").upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        return invalid_args(f"Unsupported method: {method}")
    _blocked_write = _app_api_write_blocked(method, path)
    if _blocked_write:
        return {"error": f"{method} {path} is not available via app_api. {_blocked_write}", "exit_code": 1}
    if any(method == m and path.startswith(p) for m, p in _APP_API_BLOCKLIST_METHOD_PATH):
        if "/api/email/accounts" in path:
            return {"error": "Don't use /api/email/accounts via app_api — it is owner-filtered in tool context and may return empty. Use the `list_email_accounts` email tool, then pass `account` to list_emails/read_email.", "exit_code": 1}
        if "/api/research/start" in path:
            return {"error": "Don't POST /api/research/start directly — use the `trigger_research` tool (it surfaces the session in the Research panel).", "exit_code": 1}
        if "/api/search" in path:
            return {"error": "Don't hit /api/search via app_api — use the `web_search` tool for online lookups, or `web_fetch` for a specific URL.", "exit_code": 1}
        if "/api/calendar/events" in path:
            return {"error": "Don't hit /api/calendar/events via app_api — calendar items are tasks: use `change_task` (start, due, duration, reminders); `find_tasks` action=agenda lists the calendar.", "exit_code": 1}
        return {"error": f"{method} {path} is blocked for safety via app_api. Use the matching named tool.", "exit_code": 1}

    body = args.get("body")
    query = args.get("query") or None
    headers = {**_internal_headers(owner=owner), "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.request(
                method, f"{base}{path}",
                json=body if body is not None and method in ("POST", "PUT", "PATCH") else None,
                params=query,
                headers=headers,
            )
        try:
            payload = resp.json()
            preview = json.dumps(payload, indent=2, default=str)
            if len(preview) > 4000:
                preview = preview[:4000] + "\n... (truncated)"
        except Exception:
            payload = None
            preview = (resp.text or "")[:4000]
        if resp.status_code >= 400:
            return {
                "error": f"{method} {path} -> HTTP {resp.status_code}",
                "status_code": resp.status_code,
                "body": preview,
                "exit_code": 1,
                "untrusted_content": True,
            }
        return {
            "output": f"{method} {path} -> {resp.status_code}\n{preview}",
            "status_code": resp.status_code,
            "json": payload,
            "exit_code": 0,
        }
    except Exception as e:
        return {"error": f"{method} {path} failed: {e}", "exit_code": 1}
