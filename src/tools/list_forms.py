"""Native list forms: one call, one action, many items.

One call = one gate decision / review / approval card; each item runs as
the single form would, results per item, one undo run (src/data/bulk_tidy.py
kind "list") covering every item that changed.
"""
from __future__ import annotations

import inspect
import json
import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple, Union

from src.constants import WIKI_TOOLS

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Form:
    """``plural`` list arg; each item becomes the single call's ``singular`` arg (objects: merged args)."""
    plural: str
    singular: str
    objects: bool = False
    vault_job: bool = False
    read: bool = False
    inverse: str = ""
    trash: str = ""


_W = dict(plural="paths", singular="path", vault_job=True)

FORMS: Mapping[str, Mapping[str, Form]] = {
    "find_wiki": {"read": Form("paths", "path", read=True)},
    "write_wiki": {"set_props": Form(**_W)},
    "organise_wiki": {
        "delete": Form(**_W), "attach": Form(**_W),
        "retarget": Form("pairs", "from", objects=True, vault_job=True),
    },
    "manage_project": {
        "file_to_wiki": Form("paths", "path"),
        "create": Form("projects", "name", objects=True),
        "update_card": Form("projects", "id", objects=True),
        "delete": Form("projects", "id", objects=True),
    },
    "manage_documents": {
        "read": Form("document_ids", "document_id", read=True),
        "delete": Form("document_ids", "document_id"),
        "to_wiki": Form("document_ids", "document_id"),
        "import": Form("paths", "path"),
    },
    "manage_memory": {
        "add": Form("items", "text", objects=True),
        "delete": Form("ids", "memory_id"),
    },
    "entity_facts": {
        "add_fact": Form("facts", "fact", vault_job=True),
        "remove_fact": Form("facts", "fact", vault_job=True),
    },
    "change_entity": {
        "delete": Form("ids", "id", vault_job=True),
        "archive": Form("ids", "id", vault_job=True),
    },
    "change_task": {
        "add": Form("items", "title", objects=True),
        "update": Form("items", "id", objects=True),
        "complete": Form("ids", "id", inverse="reopen"),
        "wont_do": Form("ids", "id", inverse="reopen"),
        "reopen": Form("ids", "id", inverse="complete"),
        "delete": Form("ids", "id"),
    },
    "control_automation": {
        "pause": Form("ids", "automation_id", inverse="resume"),
        "resume": Form("ids", "automation_id", inverse="pause"),
        "delete": Form("ids", "automation_id"),
    },
    "manage_skills": {
        "delete": Form("names", "name", trash="skills"),
    },
    "manage_research": {
        "archive": Form("ids", "id", inverse="unarchive"),
        "unarchive": Form("ids", "id", inverse="archive"),
        "pin": Form("ids", "id", inverse="unpin"),
        "unpin": Form("ids", "id", inverse="pin"),
        "delete": Form("ids", "id", trash="research"),
    },
}

UNDO_ARG = "undo"
UNDO_ARG_TOOLS = frozenset({"write_wiki", "organise_wiki", "manage_documents", "change_task",
                            "organise_tasks", "manage_project"})
_CREATED: Mapping[str, Tuple[str, Dict[str, str]]] = {
    "change_task": ("id", {"action": "delete", "key": "id"}),
    "manage_memory": ("memory_id", {"action": "delete", "key": "memory_id"}),
}


def _decode(value: Any) -> Any:
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def form_for(tool: str, action: str, args: Mapping[str, Any]) -> Optional[Form]:
    """List form of this call, or None (single form)."""
    form = (FORMS.get(tool) or {}).get(action)
    if form is None or not isinstance(args, Mapping):
        return None
    items = _decode(args.get(form.plural))
    return form if isinstance(items, list) and items else None


def split(args: Mapping[str, Any], form: Form) -> List[Tuple[str, Dict[str, Any]]]:
    """(label, single-call args) per item; a singular arg given too runs first."""
    base = {k: v for k, v in args.items() if k != form.plural}
    items = list(_decode(args.get(form.plural)) or [])
    out: List[Tuple[str, Dict[str, Any]]] = []
    if base.get(form.singular) not in (None, ""):
        items.insert(0, base.pop(form.singular))
    seen = set()
    for item in items:
        if form.objects and isinstance(item, Mapping):
            one = {**base, **{k: v for k, v in item.items() if k != "action"}}
        elif form.objects:
            one = {**base, form.singular: item}
        else:
            key = json.dumps(item, sort_keys=True, default=str)
            if key in seen:
                continue
            seen.add(key)
            one = {**base, form.singular: item}
        out.append((label_of(one, form), one))
    return out


def label_of(args: Mapping[str, Any], form: Form) -> str:
    keys = ("title", "name", form.singular) if form.objects else (form.singular, "title", "name")
    for key in (*keys, "text", "content", "path", "id"):
        value = args.get(key)
        if value not in (None, "", [], {}):
            return " ".join(str(value).split())[:120]
    return "item"


def ok(result: Any) -> bool:
    return (isinstance(result, Mapping) and not result.get("error") and not result.get("blocked")
            and result.get("exit_code") in (0, None))


def text_of(result: Any) -> str:
    if not isinstance(result, Mapping):
        return str(result or "")
    for key in ("error", "response", "output", "results", "result", "content"):
        value = result.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


_SOURCE_RANK = ("marked_outside", "stored_outside")
_ALL_KEYS = ("own_data_result", "vault_trusted_result", "memory_trusted_result", "skill_trusted_result")


def merge_trust(results: List[Mapping[str, Any]]) -> Dict[str, Any]:
    """One level for many items: least trusted wins."""
    out: Dict[str, Any] = {}
    done = [r for r in results if isinstance(r, Mapping)]
    if any(r.get("untrusted_content") for r in done):
        out["untrusted_content"] = True
    sources = [str(r["trust_source"]) for r in done if r.get("trust_source")]
    if sources:
        ranked = [s for s in _SOURCE_RANK if s in sources]
        out["trust_source"] = ranked[0] if ranked else sources[0]
    for key in _ALL_KEYS:
        if done and all(r.get(key) is True for r in done) and "untrusted_content" not in out:
            out[key] = True
    return out


def combine(tool: str, action: str, form: Form, rows: List[Tuple[str, Any]], run_id: Optional[str] = None,
            *, undo_hint: str = "") -> Dict[str, Any]:
    """Per-item results -> one result: '12 ok, 1 failed: <why>' + per-item lines (reads: full text)."""
    good = [(label, res) for label, res in rows if ok(res)]
    bad = [(label, res) for label, res in rows if not ok(res)]
    head = f"{action} {len(rows)} items: {len(good)} ok" + (f", {len(bad)} failed" if bad else "")
    if bad:
        head += ": " + "; ".join(f"{label}: {text_of(res).splitlines()[0][:200] if text_of(res) else 'failed'}"
                                 for label, res in bad[:3]) + ("; ..." if len(bad) > 3 else "")
    lines = [head + "."]
    for label, res in rows:
        body = text_of(res)
        if form.read and ok(res):
            lines.append(f"\n=== {label} ===\n{body}")
        elif ok(res):
            first = body.splitlines()[0] if body else "done"
            lines.append(f"- {label}: {first}")
        else:
            lines.append(f"- {label}: FAILED: {body or 'failed'}")
    if run_id and good:
        lines.append(undo_hint or (f'Undo all: the same tool with undo="{run_id}".' if tool in UNDO_ARG_TOOLS
                                   else f"Undo all: the user's Undo on this call or in Activity (run {run_id})."))
    out: Dict[str, Any] = {"response": "\n".join(lines), "exit_code": 0 if good else 1, "list_form": True,
                           "list_results": [{"item": label, "ok": ok(res),
                                             **({} if ok(res) else {"error": text_of(res)[:500]})}
                                            for label, res in rows]}
    if not good:
        out["error"] = out["response"]
    out.update(merge_trust([res for _label, res in good]))
    if form.read:
        out["paged"] = all(isinstance(res, Mapping) and res.get("paged") for _l, res in good) if good else False
        if not out["paged"]:
            out.pop("paged")
    if run_id and good and not form.read:
        out["bulk_report"] = {"run_id": run_id, "area": area_of(tool, action), "op": action,
                              "changed": [label for label, _r in good],
                              "skipped": [f"{label}: {text_of(res)[:120]}" for label, res in bad], "dry_run": False}
    return out


_AREA = {**{t: "wiki" for t in WIKI_TOOLS},
         "manage_project": "wiki", "manage_documents": "documents",
         "manage_memory": "memory", "change_entity": "entities", "entity_facts": "entities",
         "link_entities": "entities", "find_tasks": "tasks", "change_task": "tasks", "organise_tasks": "tasks",
         "control_automation": "automations", "manage_skills": "skills", "manage_research": "research",
         "manage_session": "chats",
         "manage_open_items": "wiki",
         "manage_timeline": "wiki",
         "make_graphic": "gallery", "draw_custom": "gallery", "animate_puppets": "gallery",
         "manage_gallery": "gallery"}


def area_of(tool: str, action: str) -> str:
    if action in ("clear_issues", "restore_issues"):
        return "review"
    if tool == "manage_project" and action in ("create", "update_card", "update_section", "move_chats", "change_log", "sort_idea", "keep", "delete"):
        return "projects"
    return "facts" if action in ("add_fact", "remove_fact", "edit_fact", "move_fact") else _AREA.get(tool, tool)


def undo_steps(tool: str, action: str, form: Form, one: Mapping[str, Any], result: Any) -> List[Dict[str, Any]]:
    """Undo steps for one finished item (applied newest first)."""
    if not ok(result) or not isinstance(result, Mapping):
        return []
    steps: List[Dict[str, Any]] = []
    trash = result.get("trash")
    if isinstance(trash, Mapping) and trash.get("source") and trash.get("id"):
        steps.append({"op": "trash", "source": str(trash["source"]), "id": str(trash["id"])})
    elif form.trash and one.get(form.singular):
        item = str(one[form.singular]).strip()
        steps.append({"op": "trash", "source": form.trash, "id": item.removeprefix("research-")})
    job = result.get("job")
    if job and not form.vault_job and isinstance(job, str):
        steps.append({"op": "job", "job": job})
    if form.inverse and one.get(form.singular):
        steps.append({"op": "call", "tool": tool,
                      "args": {"action": form.inverse, form.singular: str(one[form.singular])}})
    steps += [dict(s) for s in result.get("undo_steps") or []]
    page = result.get("page")
    if tool == "manage_project" and isinstance(page, Mapping) and page.get("id"):
        steps.append({"op": "discard", "source": "pages", "id": str(page["id"])})
    if tool == "change_task" and action == "update" and result.get("previous") and result.get("id"):
        steps.append({"op": "call", "tool": tool,
                      "args": {**result["previous"], "action": "update", "id": str(result["id"])}})
    if form.objects and action == "add" and tool in _CREATED:
        key, spec = _CREATED[tool]
        made = result.get(key)
        if tool == "manage_memory" and result.get("outcome") not in ("added", "conflict"):
            made = None
        if made:
            steps.append({"op": "call", "tool": tool, "args": {"action": spec["action"], spec["key"]: str(made)}})
    return steps


Runner = Callable[[Dict[str, Any]], Union[Awaitable[Any], Any]]


async def run(tool: str, action: str, args: Mapping[str, Any], one: Runner, *, owner: Optional[str],
              undo_hint: str = "") -> Dict[str, Any]:
    """Run each item through ``one`` (the single form) -> combined result + one undo run."""
    form = form_for(tool, action, args)
    if form is None:
        raise ValueError("not a list form")
    from src.data import bulk_tidy
    items = split(args, form)
    run_id = None if form.read else bulk_tidy._new_run_id()
    rows: List[Tuple[str, Any]] = []
    steps: List[Dict[str, Any]] = []

    async def _each():
        for label, single in items:
            try:
                res = one(single)
                if inspect.isawaitable(res):
                    res = await res
            except Exception as exc:  # one item's failure never stops the rest
                logger.warning("%s %s list item failed", tool, action, exc_info=True)
                res = {"error": str(exc) or exc.__class__.__name__, "exit_code": 1}
            rows.append((label, res))
            if run_id:
                steps.extend(undo_steps(tool, action, form, single, res))

    if form.vault_job and run_id:
        with bulk_tidy._vault_run(run_id, f"{tool} {action} ({len(items)} items)"):
            await _each()
    else:
        await _each()
    changed = [label for label, res in rows if ok(res)]
    has_undo = bool(run_id and changed and (form.vault_job or steps))
    if has_undo:
        try:
            bulk_tidy.record_run(owner, {"id": run_id, "kind": "list", "area": area_of(tool, action), "op": action,
                                         "tool": tool, "changed": changed, "vault_job": form.vault_job,
                                         "steps": steps})
        except Exception:
            logger.warning("list run %s not journaled", run_id, exc_info=True)
            has_undo = False
    out = combine(tool, action, form, rows, run_id if has_undo else None, undo_hint=undo_hint)
    if has_undo:
        try:
            out["activity_run"] = bulk_tidy.record_activity(owner, out["bulk_report"])
        except Exception:
            logger.warning("list run %s not recorded in Activity", run_id, exc_info=True)
    return out


def single_undo(tool: str, action: str, label: str, steps: List[Dict[str, Any]], *, owner: Optional[str],
                run_id: Optional[str] = None, vault_job: bool = False) -> Dict[str, Any]:
    """One call's undo run (journal + Activity + Undo on the chat card) -> result keys, {} if none."""
    from src.data import bulk_tidy
    if not steps and not vault_job:
        return {}
    run_id = run_id or bulk_tidy._new_run_id()
    area = area_of(tool, action)
    try:
        bulk_tidy.record_run(owner, {"id": run_id, "kind": "list", "area": area, "op": action, "tool": tool,
                                     "changed": [label], "vault_job": vault_job, "steps": steps})
    except Exception:
        logger.warning("%s %s undo run not journaled", tool, action, exc_info=True)
        return {}
    report = {"run_id": run_id, "area": area, "op": action, "changed": [label], "skipped": [], "dry_run": False}
    out: Dict[str, Any] = {"undo": run_id, "undo_card": True, "bulk_report": report,
                           "undo_hint": f'Undo: {tool} action={action} undo="{run_id}" (or the user\'s Undo on this call / in Activity).'}
    try:
        out["activity_run"] = bulk_tidy.record_activity(owner, report)
    except Exception:
        logger.warning("%s %s undo run not recorded in Activity", tool, action, exc_info=True)
    return out


def undo_requested(args: Mapping[str, Any]) -> Optional[str]:
    """Run id of an ``undo`` call for a list run, else None."""
    import re
    raw = str((args or {}).get(UNDO_ARG) or "").strip()
    return raw if re.fullmatch(r"bulk-[0-9a-f]{12}", raw) else None


def undo(owner: Optional[str], run_id: str) -> Dict[str, Any]:
    """``undo=<run id>`` on any list-form tool."""
    from src.data import bulk_tidy
    try:
        out = bulk_tidy.undo(owner, run_id)
    except bulk_tidy.BulkError as exc:
        return {"error": str(exc), "exit_code": 1}
    bulk_tidy._activity_undone(owner, run_id, out)
    return {"response": bulk_tidy.render_undo(out), "exit_code": 0, "bulk_undo": out}
