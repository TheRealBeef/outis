"""Lookout lesson cards, one lasting improvement per review."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from src.constants import (
    LOOKOUT_LESSON_DEFAULT, LOOKOUT_LESSON_FIND_MAX, LOOKOUT_LESSON_KINDS, LOOKOUT_LESSON_MODES,
    LOOKOUT_LESSON_TARGETS, LOOKOUT_REASON_MAX,
)
from src.settings.read import setting

logger = logging.getLogger(__name__)

_TARGETS_LINE = (
    '"target": "memory"|"entity"|"wiki"|"skill", "noticed": "<{noticed}, 1 line>", memory (1 line, any '
    'subject; pref=default, rule=user order): "kind": fact|pref|rule, "subject"?: page; entity (person/org): "entity": "<exact name>"; wiki '
    '(multi-line topic): "page": "<exact title>"+"find": "<exact text>"+"replace"|"append"; '
    'skill (procedure or its step): "skill": "<exact name>"+"find"+"replace", or "<new-name>"+"when"=new '
    'draft}. "text" = exact new text. Skip what target says. One per review besides hint/check.')
KIND_LINE = (
    '- lesson: what this chat\'s work taught, worth keeping. ONE lasting '
    'improvement by "type": "problem" (went avoidably wrong: mistake, dead '
    'end, retries, wrong assumption, user correction, needless complexity; the fix preventing it) or what went '
    'right: "pattern" (recurs across turns/chats: NOTES, SUMMARY, MEMORIES), "approach" (worked, reuse it), '
    '"preference" (user showed it twice+), "shortcut" (faster path). payload {"type", '
    + _TARGETS_LINE.replace("{noticed}", "what went wrong / what you saw"))
PROBLEM_LINE = (
    '- lesson: something in this turn went avoidably wrong (mistake, dead end, retries, wrong assumption, user '
    'correction, needless complexity): ONE fix preventing it next time. payload {"type": "problem", '
    + _TARGETS_LINE.replace("{noticed}", "what went wrong"))
_MEMORY_KIND = {"problem": "fact", "pattern": "pref", "approach": "fact", "preference": "pref", "shortcut": "fact"}
_MEMORY_TAIL = ('"text" = the exact memory, one line: a preference or rule as a one-line directive ("Use metric '
                'units"), facts and targets phrased as facts. Multi-line topic knowledge -> wiki, people/orgs -> '
                'entities. pref = how the user likes things (default); rule = only an explicit standing order the user '
                'gave; a multi-step procedure, or a step inside an '
                'existing skill\'s procedure -> that skill. Skip what KNOWN MEMORIES has, temporary details, or what is only '
                'true in this chat.')
MEMORY_FACTS_LINE = (
    '- memory: one durable line worth having later, on any subject (the user, their people, home, things, '
    'devices, places, projects, work, topics, tools, services, Outis setup: why/how, not what settings show). '
    'payload {"kind": fact|target, "subject"?: its page, none for the user} (target = an aim). Rules, patterns, shortcuts, fixes -> lesson. ' + _MEMORY_TAIL)
MEMORY_NO_FIX_LINE = (
    '- memory: one durable line worth having later, on any subject (the user, their people, home, things, '
    'devices, places, projects, work, topics, tools, services, Outis setup: why/how, not what settings show). '
    'payload {"kind": fact|pref|rule|target, "subject"?: its page, none for the user} (pref = how the user likes '
    'things, rule = an explicit standing order, target = an aim). A fix for what went wrong -> lesson. ' + _MEMORY_TAIL)
_AS_LESSON = {"on": {"rule": "preference", "pref": "preference"}, "problems": {"rule": "problem", "pref": "problem"}}


def kind_line() -> str:
    """Lesson line for current mode (``problems``: fixes only) + what a skill is."""
    from src.constants import SKILL_DEFINITION
    return (PROBLEM_LINE if mode() == "problems" else KIND_LINE) + "\n  target skill: " + SKILL_DEFINITION


def memory_line() -> str:
    """Memory kind line while lessons offered (facts only)."""
    return MEMORY_NO_FIX_LINE if mode() == "problems" else MEMORY_FACTS_LINE


def as_lesson(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Memory card as lesson when a lesson type owns its memory kind, else None."""
    payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
    mkind = str(payload.get("kind") or "").strip().lower()
    kind = _AS_LESSON.get(mode(), {}).get(mkind)
    if not kind or kind not in kinds():
        return None
    extra = {"subject": payload["subject"]} if isinstance(payload.get("subject"), str) and payload["subject"] else {}
    return {**item, "kind": "lesson", "payload": {"type": kind, "target": "memory", "kind": mkind,
                                                 "noticed": item.get("reason") or "", **extra}}


def kinds() -> tuple:
    """Lesson kinds current mode offers."""
    return ("problem",) if mode() == "problems" else LOOKOUT_LESSON_KINDS


def mode() -> str:
    value = str(setting("lookout_lessons") or "").strip().lower()
    return value if value in LOOKOUT_LESSON_MODES else LOOKOUT_LESSON_DEFAULT


def enabled() -> bool:
    """Lesson cards on: the Lesson feedback type is the one switch."""
    from src.lookout import config as lookout_config
    return lookout_config.kind_on("lesson")


def _clip(value, limit: int) -> str:
    from core.text_clip import one_line
    return one_line(value or "")[:limit] if not isinstance(value, (dict, list)) else ""


def _raw(value, limit: int) -> str:
    """Quoted page/skill text, whitespace kept (exact match)."""
    return str(value)[:limit] if isinstance(value, str) else ""


# ── when something went wrong (structured signals only) ───────────────────


def _meta(msg) -> Dict[str, Any]:
    from src.lookout import core as lookout
    return lookout._meta(msg)


def problems(span: list, *, owner=None, session_id: str = "") -> List[str]:
    """Went-wrong labels for span (failed/repeated calls, stops, plan issues); none while lessons are off."""
    if not enabled():
        return []
    failed = repeated = 0
    stopped = steered = False
    for m in span or []:
        meta = _meta(m)
        seen = set()
        for ev in meta.get("tool_events") or []:
            if not isinstance(ev, dict) or ev.get("held") or ev.get("card_turn_end"):
                continue
            code = ev.get("exit_code")
            if (isinstance(code, int) and not isinstance(code, bool) and code != 0) or ev.get("error"):
                failed += 1
            key = (str(ev.get("tool") or ""), str(ev.get("command") or "")[:400])
            if key[1] and key in seen:
                repeated += 1
            seen.add(key)
        if meta.get("stopped") or meta.get("interrupted") or meta.get("stopped_turn"):
            stopped = True
        if any(isinstance(s, dict) and str(s.get("text") or "").strip() for s in meta.get("steer_messages") or []):
            steered = True
    out = []
    if failed:
        out.append(f"{failed} failed tool call{'s' if failed > 1 else ''}")
    if repeated:
        out.append(f"{repeated} repeated call{'s' if repeated > 1 else ''}")
    if stopped:
        out.append("turn stopped")
    if steered:
        out.append("user wrote during the turn")
    if session_id:
        from src.lookout import core as lookout
        if lookout._span_plan_problem(owner, session_id, span):
            out.append("plan issue logged")
    return out


def wanted(span: list, *, owner=None, session_id: str = "", went_wrong: Optional[List[str]] = None) -> bool:
    """Lessons offerable for span; "problems" needs a signal."""
    if not enabled():
        return False
    if mode() == "on":
        return True
    return bool(problems(span, owner=owner, session_id=session_id) if went_wrong is None else went_wrong)


# ── checking one proposal (validate) ──────────────────────────────────────


def _known_memory(text: str, memories: list) -> bool:
    from src.lookout import core as lookout
    flat = " ".join(text.casefold().split())
    for t in memories or []:
        other = " ".join(str(t or "").casefold().split())
        if other == flat or lookout.similar_text(text, str(t or "")):
            return True
    return False


def _page(owner, title: str = "", *, path: str = ""):
    """``(path, page id, body)`` of page ``title`` (or ``path``), or None."""
    try:
        from src.vault import knowledge as vault_knowledge
        found = vault_knowledge.locate(owner, {"path": path} if path else {"title": title}, required=False)
        if not found:
            return None
        rel, pid = found
        _text, _fm, body = vault_knowledge._read_text(owner, rel)
        return rel, pid, body
    except Exception as exc:
        logger.debug("Lookout lesson: page %r not read: %s", title, exc)
        return None


def _entity(owner, name: str) -> Optional[dict]:
    try:
        from src.entities import store as entity_store
        rows = entity_store.find_by_name(owner, name)
        return rows[0] if len(rows) == 1 else None
    except Exception as exc:
        logger.debug("Lookout lesson: entity %r not found: %s", name, exc)
        return None


def r2_pending(owner, skill: str, cards: list = ()) -> bool:
    """Post-use review already proposed change to ``skill``."""
    for c in cards or []:
        if c.get("kind") == "skill_update" and (c.get("payload") or {}).get("skill") == skill \
                and c.get("status") in ("new", "dismissed"):
            return True
    try:
        from src.skills import revisions as skill_revisions
        return bool(skill_revisions._rows(owner, skill))
    except Exception:
        return False


def _skill_md(skills_manager, owner, name: str) -> Optional[str]:
    """Page text of owner's own patchable skill, else None."""
    if skills_manager is None:
        return None
    try:
        from src.skills.extractor import _patchable, _skill_row
        row = _skill_row(skills_manager, name, owner)
        if not _patchable(row, owner):
            return None
        return skills_manager.read_skill_md(name, owner=owner) or None
    except Exception as exc:
        logger.debug("Lookout lesson: skill %r not read: %s", name, exc)
        return None


def clean(text: str, raw_payload: dict, *, owner=None, skills: list = (), memories: list = (),
          skills_manager=None, cards: list = ()) -> Optional[Dict[str, Any]]:
    """Checked lesson payload; None when dropped."""
    p = raw_payload if isinstance(raw_payload, dict) else {}
    target = str(p.get("target") or "").strip().lower()
    if target not in LOOKOUT_LESSON_TARGETS or not text:
        return None
    # Kind must be offered.
    kind = _clip(p.get("type"), 20).lower() or "problem"
    if kind not in kinds():
        return None
    out: Dict[str, Any] = {"target": target, "type": kind, "noticed": _clip(p.get("noticed"), LOOKOUT_REASON_MAX)}
    if target == "memory":
        if _known_memory(text, list(memories or [])):
            return None
        from src.memory.context import clean_kind, clean_subject
        out["kind"] = clean_kind(p.get("kind")) or _MEMORY_KIND[kind]
        if isinstance(p.get("subject"), str) and clean_subject(p["subject"]):
            out["subject"] = clean_subject(p["subject"])
        return out
    if target == "entity":
        ent = _entity(owner, _clip(p.get("entity"), 120))
        if ent is None:
            return None
        from src.entities import store as entity_store
        if entity_store.fact_known(text, [f for f in ent.get("facts") or [] if isinstance(f, dict)]):
            return None
        out.update({"entity": ent.get("name") or "", "entity_id": ent.get("id") or ""})
        return out
    find = _raw(p.get("find"), LOOKOUT_LESSON_FIND_MAX)
    replace = _raw(p.get("replace") if p.get("replace") is not None else "", LOOKOUT_LESSON_FIND_MAX)

    def _as_memory():
        if find or _raw(p.get("append"), 10).strip():
            return None
        return clean(text, {**p, "target": "memory", "kind": ""}, owner=owner, skills=skills,
                     memories=memories, skills_manager=skills_manager, cards=cards)
    if target == "wiki":
        page = _page(owner, _clip(p.get("page"), 200))
        if page is None:
            return _as_memory()
        rel, pid, body = page
        append = _raw(p.get("append"), LOOKOUT_LESSON_FIND_MAX).strip()
        if find:
            if body.count(find) != 1 or not replace.strip() or replace == find or replace.strip() in body:
                return None
            out.update({"find": find, "replace": replace})
        else:
            new = append or text
            from src.lookout import core as lookout
            if not new.strip() or new.strip() in body or lookout.covers(new, body) >= 0.9:
                return None
            out["append"] = new
        out.update({"page": rel[:-3] if rel.lower().endswith(".md") else rel, "path": rel, "page_id": pid})
        return out
    names = {str(s.get("name") or "").lower(): str(s.get("name") or "") for s in skills or [] if s.get("name")}
    asked = _clip(p.get("skill"), 120)
    name = names.get(asked.lower())
    if not name:
        return _new_skill(out, asked, p, find, skills_manager, owner)
    if r2_pending(owner, name, cards):
        return None
    md = _skill_md(skills_manager, owner, name)
    if not md or not find or md.count(find) != 1 or not replace.strip() or replace == find \
            or replace.strip() in md:
        return None
    out.update({"skill": name, "find": find, "replace": replace})
    return out


def _new_skill(out: Dict[str, Any], asked: str, p: dict, find: str, skills_manager, owner) -> Optional[Dict[str, Any]]:
    """Procedure no skill holds -> new draft skill payload; None for a quoted edit or a taken name."""
    from src.skills.format import slugify
    slug = slugify(asked, fallback="") if asked else ""
    if find or not slug:
        return None
    try:
        if skills_manager is not None and skills_manager.read_skill_md(slug, owner=owner):
            return None
    except Exception:
        pass
    out.update({"skill": slug, "new": True, "when": _clip(p.get("when") or p.get("noticed"), 400)})
    return out


# ── Save and Undo ─────────────────────────────────────────────────────────


async def _run_tool(owner, session_id: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    from src.lookout.pane import run_tool
    return await run_tool(owner or "", session_id, tool, args, review_source="lookout lesson")


def _ok(result: Dict[str, Any]) -> bool:
    return isinstance(result, dict) and not result.get("error") and result.get("exit_code") in (None, 0)


def _current_version(owner, page_id: str, rel: str) -> Optional[int]:
    """Version id holding page's current text (recorded first if no history)."""
    from src.vault import history as vault_history, store as vs
    hist = vault_history.history(owner, page_id)
    for row in hist.get("versions") or []:
        if row.get("current"):
            return int(row["v"])
    path = vs.confine(vs.owner_root(owner), rel)
    vault_history.record_current(owner, page_id, rel, path.read_bytes())
    for row in vault_history.history(owner, page_id).get("versions") or []:
        if row.get("current"):
            return int(row["v"])
    return None


async def save(session_id: str, card: Dict[str, Any], *, owner=None, memory_manager=None, memory_vector=None,
               skills_manager=None, run=None, auto: bool = False) -> Dict[str, Any]:
    """Write saved lesson -> {"target", "message", ...}; ValueError if target changed.
    ``auto``: Lookout's own save (agent source; outside content stays outside)."""
    p = card.get("payload") or {}
    target = p.get("target")
    text = str(card.get("text") or "")
    runner = run or _run_tool
    if target == "memory":
        if memory_manager is None:
            raise ValueError("memory store unavailable")
        from src.memory import dedupe as memory_dedupe
        from src.memory.context import review_date_from
        mkind = p.get("kind") or "fact"
        if auto:
            from src.lookout.core import auto_source
            source, ref = auto_source(card, session_id)
        else:
            source, ref = "user", None
        saved = memory_dedupe.capture(memory_manager, text, source=source, source_ref=ref, kind=mkind, owner=owner,
                                      subject=p.get("subject") or None, session_id=session_id, vector=memory_vector,
                                      origin={"kind": "lookout"},
                                      review_by=review_date_from() if mkind == "fact" else None)
        entry = saved.get("entry") or {}
        if saved.get("action") == "duplicate":
            return {"target": target, "message": "Memory already exists"}
        out = {"target": target, "message": "Saved to memory" if saved.get("action") == "added"
               and not saved.get("rule_page") else memory_dedupe.describe(saved)}
        if saved.get("action") == "added" and entry.get("id"):
            out["memory_id"] = entry["id"]
        return out
    if target == "entity":
        from src.entities import store as entity_store
        ent = entity_store.add_fact(owner, p.get("entity_id") or "", text, source="lookout" if auto else "user")
        facts = [f for f in ent.get("facts") or [] if isinstance(f, dict)]
        idx = max((i for i, f in enumerate(facts) if f.get("text") == text.strip()), default=-1)
        out = {"target": target, "message": f"Fact saved on {ent.get('name') or 'the entity'}",
               "open": {"kind": "entity", "id": ent.get("id") or ""}}
        if idx >= 0:
            out["_undo"] = {"entity_id": ent.get("id"), "index": idx, "text": text.strip()}
        return out
    if target == "wiki":
        rel, pid = p.get("path") or "", p.get("page_id") or ""
        page = _page(owner, path=rel)
        if page is None or page[1] != pid:
            raise ValueError("The page is not there any more.")
        body = page[2]
        if p.get("find") and body.count(p["find"]) != 1:
            raise ValueError("The page changed: the quoted text is not on it once any more.")
        before = _current_version(owner, pid, rel)
        args = ({"action": "update", "path": rel, "find": p["find"], "replace": p.get("replace") or ""}
                if p.get("find") else {"action": "append", "path": rel, "content": p.get("append") or text})
        result = await runner(owner, session_id, "write_wiki", args)
        if not _ok(result):
            raise ValueError(str(result.get("error") or result.get("output") or "The wiki edit failed.")[:300])
        out = {"target": target, "message": f"Page {p.get('page') or rel} updated",
               "open": {"kind": "wiki", "id": rel}}
        if before is not None:
            from src.vault import history as vault_history
            out["_undo"] = {"page_id": pid, "v": before, "hash": vault_history.history(owner, pid).get("hash")}
        return out
    if target == "skill" and p.get("new"):
        if skills_manager is None:
            raise ValueError("skill store unavailable")
        from src.skills import history as skill_history
        with skill_history.actor("user", op="create", reason="Lookout lesson"):
            made = skills_manager.add_skill(name=p.get("skill") or "", title=p.get("skill") or "",
                                            problem=p.get("when") or "", steps=[text], source="learned",
                                            confidence=0.6, session_id=session_id, owner=owner, status="draft",
                                            outside_content=bool(card.get("untrusted")))
        if not made:
            raise ValueError("The draft skill was not saved.")
        if made.get("_deduped"):
            return {"target": target, "message": f"A similar skill exists: {made.get('name') or ''}".rstrip(": "),
                    "open": {"kind": "skill", "id": made.get("name") or ""}}
        return {"target": target, "message": f"Draft skill {made['name']} saved",
                "open": {"kind": "skill", "id": made["name"]}}
    if target == "skill":
        name = p.get("skill") or ""
        from src.skills import revisions as skill_revisions
        rows = skill_revisions._rows(owner, name)
        if rows:
            return {"target": target, "message": f"A pending update of {name} is waiting for review",
                    "open": {"kind": "skill_revision", "id": str(rows[0].draft_id)}}
        md = _skill_md(skills_manager, owner, name)
        if not md or md.count(p.get("find") or "\0") != 1:
            raise ValueError("The skill changed: the quoted text is not in it once any more.")
        new_md = md.replace(p["find"], p.get("replace") or "", 1)
        why = [p.get("noticed") or card.get("reason") or "Lookout lesson"]
        draft = await skill_revisions.propose(owner, name, md, new_md, why, turn="lookout-" + str(card.get("id") or ""),
                                              title=f"Update skill '{name}' (Lookout lesson)")
        if not draft:
            raise ValueError("The skill update was not accepted (not a valid skill page).")
        return {"target": target, "message": f"Update of {name} waits for your review",
                "open": {"kind": "skill_revision", "id": str(draft)}}
    raise ValueError("Unknown lesson target")


def undo(card: Dict[str, Any], *, owner=None) -> str:
    """Undo saved entity/wiki lesson -> toast; ValueError when nothing to undo."""
    p = card.get("payload") or {}
    u = card.get("_undo") or {}
    if not u:
        raise ValueError("Nothing to undo here.")
    if p.get("target") == "entity":
        from src.entities import store as entity_store
        entity_store.remove_fact(owner, u["entity_id"], int(u["index"]), u.get("text"))
        return "Fact removed"
    if p.get("target") == "wiki":
        from src.vault import history as vault_history
        vault_history.restore(owner, u["page_id"], int(u["v"]), base_hash=u.get("hash"))
        return "Page restored"
    raise ValueError("Nothing to undo here.")

