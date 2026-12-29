"""Brief of a plan that waits for the user's Start (``chat_plans.brief``).

Goal, done-when, scope lists and an optional wiki table (``proposal``) or review ``slice``. The plan's status is the
state: proposed = waits for Start (nothing that changes anything runs, ``start_gate``), approved = started. A
revision updates the same plan; after Start it needs Start again only when it adds removals or compactions.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

LISTS = ("in_scope", "out_scope", "constraints", "assumptions")
TABLE_KEYS = ("moves", "merges", "compacts", "removes", "rewrites", "new_folders", "keep")
CHANGE_KEYS = TABLE_KEYS[:5]
DROPPED_LABEL = "Taken out of the table after Start, not carried out"
WAITING, STARTED = "proposed", ("approved", "verifying", "done")

PROPOSAL_SHAPE_TEXT = (
    "This plan needs proposal: {moves: [{from, to}] (from = a folder: the whole folder moves / is "
    "renamed to `to`, an existing `to` = merged into it; from = a page: to = the folder it goes into, or a path "
    "ending in .md = renamed), merges: [{pages: [...], into: page path (may be new), also?: [more pages], why}] "
    "(consolidated by subject, or split over into + also; every fact kept), compacts: [{pages, into, why}] (key "
    "points into a heading of into, page to Trash), removes: [{pages, why}] (to Trash; why = what makes it not "
    "worth keeping, never only that it is unused), rewrites: [{page, why}], new_folders: [...], keep: [paths that "
    "deliberately stay], why}. Every page that moves needs a destination; a page leaves one way only; the user "
    "sees the resulting tree (Now | Proposed) with each item and presses Start.")
SLICE_SHAPE_TEXT = (
    "This review's plan needs slice: {topic, goal, must: [what the area must contain], must_not: [{what, where}], "
    "now (structure now), should: [one line per folder of the target layout: 'Path/: what it holds'], gaps: "
    "[questions], and the concrete changes: moves?: [{from, to}], merges?: [{pages, into, also?, why}], compacts?, "
    "removes?, rewrites?, new_folders?} with real paths only (reasons go in why); the user reads it and presses "
    "Start.")
ROUND_FIRST_TEXT = (
    "Ask before the brief: one question round first (one ask_user call, its `questions` list holding every "
    "question), answered or skipped by the user. Ask about what you don't understand: pages or folders whose "
    "subject, owner or purpose is unclear, names / terms / abbreviations you can't place, areas whose boundaries "
    "overlap, anything you would otherwise guess (per question: about = the page / folder / term, excerpt = a "
    "short quote). Options only when the choice is the user's preference. Then end the turn: the answers wake "
    "you.")


def _short(text: Any, limit: int) -> str:
    from core.text_clip import clip
    return clip(text, limit, flat=True)


def text_list(value: Any, limit: int = 12) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [str(v).strip() for v in value if str(v or "").strip()][:limit]


def _items(value: Any) -> List[str]:
    from src.constants import BRIEF_ITEM_CHARS, BRIEF_LIST_MAX
    return [_short(v, BRIEF_ITEM_CHARS) for v in text_list(value, BRIEF_LIST_MAX)]


def truthy(value: Any) -> bool:
    return value is True or str(value or "").strip().lower() in ("1", "true", "yes", "on")


# ── the wiki table ────────────────────────────────────────────────────────

def tree_summary(owner: Any, prop: Dict[str, Any], *, unplaced: bool = True) -> Optional[Dict[str, Any]]:
    from src.vault import proposal_tree, structure as vault_structure
    try:
        return proposal_tree.summary(vault_structure.proposal_tree(owner or None, prop, unplaced=unplaced))
    except Exception:
        logger.debug("proposal: wiki tree failed", exc_info=True)
        return None


def _blocking_text(summary: Optional[Dict[str, Any]]) -> str:
    if not summary or not summary.get("blocking"):
        return ""
    return "\n".join(f"- {i['kind']}: {i['text']}" + (f" ({', '.join(i['paths'][:8])})" if i.get("paths") else "")
                     for i in summary.get("issues") or [] if i.get("blocking"))


def _layout(value: Any) -> str:
    """Slice ``should``: one "Folder/: what it holds" line each (a list or text)."""
    from src.constants import BRIEF_ITEM_CHARS, BRIEF_TEXT_MAX_CHARS, WIKI_REVIEW_BRIEF_ITEMS
    if isinstance(value, list):
        lines = [_short(x, BRIEF_ITEM_CHARS) for x in text_list(value, WIKI_REVIEW_BRIEF_ITEMS)]
        return "\n".join(x for x in lines if x)[:BRIEF_TEXT_MAX_CHARS]
    return str(value or "").strip()[:BRIEF_TEXT_MAX_CHARS]


def clean_slice(value: Any) -> Optional[Dict[str, Any]]:
    """Clean review ``slice`` {topic, goal, must, must_not: [{what, where}], now, should, gaps, table keys};
    None when it says nothing."""
    from src.constants import BRIEF_ITEM_CHARS, BRIEF_TEXT_MAX_CHARS, WIKI_REVIEW_BRIEF_ITEMS
    from src.vault import proposal_tree
    if not isinstance(value, dict):
        return None

    def items(v: Any) -> List[str]:
        return [_short(x, BRIEF_ITEM_CHARS) for x in text_list(v, WIKI_REVIEW_BRIEF_ITEMS)]

    must_not = []
    raw = value.get("must_not") or []
    for m in raw if isinstance(raw, list) else [raw]:
        if isinstance(m, dict):
            what = _short(m.get("what") or m.get("item"), BRIEF_ITEM_CHARS)
            where = _short(m.get("where") or m.get("to"), BRIEF_ITEM_CHARS)
        else:
            what, where = _short(m, BRIEF_ITEM_CHARS), ""
        if what:
            must_not.append({"what": what, "where": where})
    out = {"topic": _short(value.get("topic"), BRIEF_ITEM_CHARS),
           "goal": str(value.get("goal") or "").strip()[:BRIEF_TEXT_MAX_CHARS],
           "must": items(value.get("must")), "must_not": must_not[:WIKI_REVIEW_BRIEF_ITEMS],
           "now": str(value.get("now") or "").strip()[:BRIEF_TEXT_MAX_CHARS],
           "should": _layout(value.get("should")), "gaps": items(value.get("gaps"))}
    moved = proposal_tree.clean({k: value.get(k) for k in TABLE_KEYS})
    if moved:
        out.update({k: moved[k] for k in TABLE_KEYS if moved.get(k)})
        if moved.get("clipped"):
            out["clipped"] = moved["clipped"]
    return out if out["topic"] or out["must"] or out["should"] else None


def table(brief: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The move table: a proposal, or a slice's changes; None without one."""
    prop = (brief or {}).get("proposal")
    if isinstance(prop, dict) and any(prop.get(k) for k in TABLE_KEYS[:6]):
        return prop
    sl = (brief or {}).get("slice")
    if isinstance(sl, dict) and any(sl.get(k) for k in TABLE_KEYS[:6]):
        return {k: sl.get(k) or [] for k in TABLE_KEYS} | {k: sl[k] for k in ("clipped", "tree") if sl.get(k)}
    return None


def scope_list(value: Any) -> List[str]:
    """Clean wiki paths of a helper's ``part`` (folders or pages)."""
    from src.constants import HELPER_PART_MAX
    out: List[str] = []
    for v in text_list(value, HELPER_PART_MAX):
        p = v.removeprefix("[[").removesuffix("]]").strip().strip("/")
        if p and p.lower() not in {o.lower() for o in out}:
            out.append(p)
    return out


def under(path: Any, scope: List[str]) -> bool:
    p = str(path or "").strip().strip("/").lower()
    p = p.removesuffix(".md")
    for s in scope:
        s = s.strip("/").lower().removesuffix(".md")
        if p == s or p.startswith(s + "/"):
            return True
    return False


def part_of(prop: Dict[str, Any], scope: List[str]) -> Dict[str, Any]:
    """Rows whose source or destination is under ``scope`` (all without)."""
    def items(key: str) -> List[Dict[str, Any]]:
        return [m for m in prop.get(key) or [] if isinstance(m, dict)]
    moves, merges, compacts, removes, rewrites = (items(k) for k in CHANGE_KEYS)
    folders, keep = list(prop.get("new_folders") or []), list(prop.get("keep") or [])
    steps = [x for x in ((prop.get("tree") or {}).get("instructions") or []) if isinstance(x, dict)]
    if scope:
        def group(m: Dict[str, Any]) -> bool:
            return any(under(x, scope) for x in [m.get("into"), *(m.get("also") or []), *(m.get("pages") or [])])
        moves = [m for m in moves if under(m.get("from"), scope) or under(m.get("to"), scope)]
        merges, compacts = [m for m in merges if group(m)], [m for m in compacts if group(m)]
        removes = [{**m, "pages": [x for x in m.get("pages") or [] if under(x, scope)]} for m in removes]
        removes = [m for m in removes if m["pages"]]
        rewrites = [m for m in rewrites if under(m.get("page"), scope)]
        folders, keep = [f for f in folders if under(f, scope)], [k for k in keep if under(k, scope)]
        steps = [x for x in steps if under(x.get("from"), scope) or under(x.get("to"), scope)
                 or any(under(p, scope) for p in x.get("pages") or [])]
    return {"moves": moves, "merges": merges, "compacts": compacts, "removes": removes, "rewrites": rewrites,
            "new_folders": folders, "keep": keep, "instructions": steps}


def _count(part: Dict[str, Any]) -> int:
    return sum(len(part.get(k) or []) for k in TABLE_KEYS[:6])


def row_count(prop: Dict[str, Any], scope: List[str]) -> int:
    return _count(part_of(prop, scope))


def folders(prop: Dict[str, Any]) -> List[str]:
    """Folders (or top-level pages) the table's rows touch, as ``part`` takes them, most rows first."""
    part, out = part_of(prop, []), {}
    paths = [x for m in part["moves"] for x in {str(m.get("from") or ""), str(m.get("to") or "")}]
    paths += [str(x) for k in ("merges", "compacts", "removes") for m in part[k]
              for x in [m.get("into"), *(m.get("also") or []), *(m.get("pages") or [])] if x]
    paths += [str(m.get("page") or "") for m in part["rewrites"]] + [f"{f}/" for f in part["new_folders"]]
    for p in paths:
        top = p.strip().lstrip("/").split("/", 1)[0].strip()
        if top:
            out[top] = out.get(top, 0) + 1
    return sorted(out, key=lambda k: (-out[k], k.lower()))


def _rows_text(part: Dict[str, Any]) -> List[str]:
    def why(m: Dict[str, Any]) -> str:
        return f" ({m['why']})" if m.get("why") else ""

    def pages(m: Dict[str, Any]) -> str:
        return ", ".join(m.get("pages") or [])
    lines = [f"- move {m.get('from')} -> {m.get('to')}" for m in part["moves"]]
    lines += [f"- consolidate {pages(m)} -> {', '.join([str(m.get('into')), *(m.get('also') or [])])}{why(m)}"
              for m in part["merges"]]
    lines += [f"- compact {pages(m)} -> {m.get('into')}{why(m)}" for m in part["compacts"]]
    lines += [f"- remove (to Trash) {pages(m)}{why(m)}" for m in part["removes"]]
    lines += [f"- rewrite {m.get('page')}{why(m)}" for m in part["rewrites"]]
    if part["new_folders"]:
        lines.append("- new folders: " + ", ".join(part["new_folders"]))
    if part["keep"]:
        lines.append("- stay where they are (keep): " + ", ".join(part["keep"]))
    how = [f"- {x.get('text')}" for x in part["instructions"]]
    if part["moves"]:
        how.insert(0, "- Each move above: organise_wiki move (one page) or bulk_move (paths / folder, to_folder); links and "
                      "note attachments follow")
    if how:
        lines += ["Execution instructions (follow exactly):", *how]
    return lines


def row_text(kind: str, row: Dict[str, Any]) -> str:
    return _rows_text({**{k: [] for k in (*TABLE_KEYS, "instructions")}, kind: [row]})[0][2:]


def dropped_rows(brief: Optional[Dict[str, Any]]) -> List[str]:
    """Rows of the approved table taken out after Start, not carried out."""
    return [str(d["row"]) for d in (brief or {}).get("dropped") or []]


def table_text(brief: Optional[Dict[str, Any]], scope: List[str]) -> List[str]:
    prop, gone = table(brief), dropped_rows(brief)
    out = [DROPPED_LABEL + ":", *(f"- {x}" for x in gone)] if gone and not scope else []
    if prop is None:
        return out
    part, total = part_of(prop, scope), _count(part_of(prop, []))
    head = (f"Rows under {', '.join(scope)} ({_count(part)} of {total} in the table):" if scope
            else f"Move table ({total} items):")
    tail = ["Pages the table doesn't list stay where they are."]
    if prop.get("clipped"):
        tail.append(f"The table was cut at {total} items ({prop['clipped']} more).")
    return [head, *(_rows_text(part) or ["- nothing listed there: those pages stay where they are"]), *tail, *out]


def _brief_lines(plan: Dict[str, Any], brief: Dict[str, Any]) -> List[str]:
    lines = [f"Goal: {_short(brief.get('goal') or plan.get('goal'), 600)}"]
    if brief.get("done_when"):
        lines.append(f"Done when: {_short(brief['done_when'], 400)}")
    lines += [k.replace("_", " ").capitalize() + ": " + "; ".join(brief[k]) for k in LISTS if brief.get(k)]
    sl = brief.get("slice") if isinstance(brief.get("slice"), dict) else {}
    if sl:
        lines.append(f"Slice: {sl.get('topic') or ''}" + (f"; must: {'; '.join(sl['must'])}" if sl.get("must") else ""))
        lines += [f"Must not: {m.get('what')}" + (f" (belongs in {m['where']})" if m.get("where") else "")
                  for m in sl.get("must_not") or []]
        if sl.get("should"):
            lines.append(f"Structure it should have: {_short(sl['should'], 800)}")
    why = (brief.get("proposal") or {}).get("why") if isinstance(brief.get("proposal"), dict) else ""
    if why:
        lines.append(f"Why (the proposal): {_short(why, 800)}")
    return lines


def helper_text(plan: Dict[str, Any], brief: Dict[str, Any], scope: List[str]) -> str:
    """What a helper gets of the plan: the brief and its rows, whole up to the tool result size."""
    from src.constants import TOOL_RESULT_MAX_CHARS
    lines = ["**The approved brief**"] + _brief_lines(plan, brief)
    rows = table_text(brief, scope)
    if rows:
        lines += [""] + rows + ["You may only change the pages of these rows (and the MOC of a folder they name)."]
    text = "\n".join(lines)
    if len(text) <= TOOL_RESULT_MAX_CHARS:
        return text
    return text[:TOOL_RESULT_MAX_CHARS].rsplit("\n", 1)[0] + "\n[cut: ask the main agent for the rest, or take a smaller part]"


def prompt_lines(plan: Dict[str, Any]) -> List[str]:
    """Brief lines of the pinned ACTIVE PLAN; the rows themselves are read with ``manage_review table``."""
    from src.constants import BRIEF_NOTE_CHARS
    brief = plan.get("brief") or {}
    if not brief:
        return []
    bits = [f"Brief (revision {int(brief.get('revision') or 1)}, the user pressed Start)"]
    if brief.get("done_when"):
        bits.append(f"done when: {_short(brief['done_when'], 200)}")
    bits += [k.replace("_", " ") + ": " + "; ".join(_short(i, 120) for i in brief[k]) for k in LISTS if brief.get(k)]
    n = brief.get("rows") or {}
    if n:
        bits.append("table: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in n.items())
                    + " (read it: manage_review {\"action\": \"table\", \"folder\": \"...\"}; a helper gets its rows "
                      "with delegate_task part)")
    if brief.get("dropped"):
        bits.append(f"{DROPPED_LABEL[0].lower()}{DROPPED_LABEL[1:]}: " + "; ".join(brief["dropped"]))
    return [_short(". ".join(bits) + ".", BRIEF_NOTE_CHARS)]


# ── the row ───────────────────────────────────────────────────────────────

def of_row(row) -> Dict[str, Any]:
    got = loads_or(getattr(row, "brief", None), None)
    return got if isinstance(got, dict) else {}


def view(row) -> Optional[Dict[str, Any]]:
    """Card part: the brief without the table (its row counts) and the previous revision."""
    b = of_row(row)
    if not b:
        return None
    out = {k: v for k, v in b.items() if k not in ("proposal", "slice", "previous", "sources", "dropped")}
    gone = dropped_rows(b)
    if gone:
        out["dropped"] = gone
        out["out_scope"] = [*(b.get("out_scope") or []), *(f"{DROPPED_LABEL}: {x}" for x in gone)]
    prop = table(b)
    if prop:
        out["rows"] = {k: len(prop.get(k) or []) for k in TABLE_KEYS[:6] if prop.get(k)}
    if isinstance(b.get("slice"), dict):
        out["topic"] = b["slice"].get("topic") or ""
    out["waiting"] = row.status == WAITING
    out["block"] = start_block(row) if out["waiting"] else ""
    return out


def _newest(db, session_id: Any, statuses: tuple):
    from core.database import ChatPlan
    return (db.query(ChatPlan).filter(ChatPlan.session_id == str(session_id), ChatPlan.brief.isnot(None),
                                      ChatPlan.status.in_(statuses))
            .order_by(ChatPlan.updated_at.desc(), ChatPlan.created_at.desc()).first())


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def current(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """The chat's plan with a brief: ``{plan_id, status, title, goal, brief, owner}``; the waiting one first."""
    if not session_id:
        return None
    db = _db()
    try:
        row = _newest(db, session_id, (WAITING,)) or _newest(db, session_id, STARTED)
        if row is None:
            return None
        return {"plan_id": row.id, "status": row.status, "title": row.title or "", "goal": row.goal or "",
                "brief": of_row(row), "owner": row.owner, "risks": loads_or(row.risks, [])}
    finally:
        db.close()


def waits(session_id: Optional[str]) -> bool:
    """A plan of this chat waits for the user's Start."""
    if not session_id:
        return False
    db = _db()
    try:
        return _newest(db, session_id, (WAITING,)) is not None
    finally:
        db.close()


def start_block(row) -> str:
    """Why Start isn't offered yet: "questions" open, or "revising" (a change request or answers under way)."""
    b = of_row(row)
    from src.projects import guided
    if any(c.get("status") == "open" for c in guided.round_cards(row.session_id)):
        return "questions"
    return "revising" if isinstance(b.get("pending"), dict) else ""


BLOCK_TEXT = {"questions": "The agent asked more questions: answer them (or skip them) first.",
              "revising": "The agent is revising after what you sent; Start once it has."}


def on_approve(row, by: str) -> None:
    """Start (``plans.store.approve``): the user only, and not while something is still open."""
    b = of_row(row)
    if not b or row.status != WAITING:
        return
    from src.plans import store
    if by != "user":
        raise store.PlanError("This plan waits for the user's own Start.")
    block = start_block(row)
    if block:
        raise store.PlanConflict(BLOCK_TEXT[block], store._card(row))
    for k in ("held_for", "kept", "dropped"):  # the user starts the table as it stands
        b.pop(k, None)
    if not b.get("started_at") and table(b):
        from src.plans import table_state
        b["sources"] = table_state.remember(table(b), table_state.wiki_pages(row.owner))
    b["started_at"] = store._now()
    row.brief = json.dumps(b)


def mark_pending(session_id: str, kind: str, text: str = "") -> bool:
    """The user sent a change or answers on a waiting plan: Start waits for the revision (or the turn's end)."""
    from src.plans import store
    db = _db()
    try:
        row = _newest(db, session_id, (WAITING,))
        if row is None:
            return False
        b = of_row(row)
        b.pop("kept", None)
        b["pending"] = {"kind": kind, "at": store._now(), "text": _short(text, 300)}
        row.brief = json.dumps(b)
        db.commit()
        return True
    finally:
        db.close()


def settle_pending(session_id: str) -> bool:
    """The turn ended with no revision: the plan stands; Start is offered again."""
    from src.plans import store
    db = _db()
    try:
        row = _newest(db, session_id, (WAITING,))
        b = of_row(row) if row is not None else {}
        if not isinstance(b.get("pending"), dict):
            return False
        b["kept"] = {"kind": b.pop("pending").get("kind"), "at": store._now()}
        row.brief = json.dumps(b)
        db.commit()
        return True
    finally:
        db.close()


def _new_losses(old: Dict[str, Any], new: Dict[str, Any]) -> List[str]:
    """Pages a revision newly removes or compacts (the user approves those again)."""
    def gone(b: Dict[str, Any]) -> set:
        src = table(b) or {}
        return {str(p).lower() for k in ("removes", "compacts") for g in src.get(k) or [] if isinstance(g, dict)
                for p in g.get("pages") or []}
    return sorted(gone(new) - gone(old))


# ── the agent's propose_plan ──────────────────────────────────────────────

class BriefError(ValueError):
    ask_first = False


def wanted(args: Dict[str, Any], session_id: Optional[str]) -> bool:
    """This propose_plan makes or revises a plan that waits for Start."""
    if not session_id:
        return False
    from src.projects import guided
    return bool(truthy(args.get("wait_for_start")) or isinstance(args.get("proposal"), dict)
                or isinstance(args.get("slice"), dict) or waits(session_id) or guided.brief_kind(session_id))


def _build(owner: Any, session_id: str, args: Dict[str, Any], old: Dict[str, Any], goal: str) -> Dict[str, Any]:
    from src.constants import BRIEF_TEXT_MAX_CHARS
    from src.projects import guided
    kind = guided.brief_kind(session_id)
    if kind and not guided.round_done(session_id):
        error = BriefError(ROUND_FIRST_TEXT)
        error.ask_first = True
        raise error
    out: Dict[str, Any] = {
        "goal": goal[:BRIEF_TEXT_MAX_CHARS],
        "done_when": str(args.get("done_when") or old.get("done_when") or guided.shown_texts_of(session_id)[1]).strip()[:BRIEF_TEXT_MAX_CHARS]}
    for key in LISTS:
        out[key] = _items(args[key]) if key in args else list(old.get(key) or [])
    from src.plans import table_state
    from src.vault import proposal_tree
    started = bool(old.get("started_at"))  # its table may shrink, and hold what is carried out
    for key, clean, shape, unplaced in (("proposal", lambda v: proposal_tree.clean(v, empty=started),
                                         PROPOSAL_SHAPE_TEXT, True), ("slice", clean_slice, SLICE_SHAPE_TEXT, False)):
        given = args.get(key)
        if given is None:
            if old.get(key):
                out[key] = old[key]
            elif kind == key:
                raise BriefError(shape)
            continue
        if started and isinstance(given, dict) and isinstance(old.get(key), dict):
            kept = old[key] if not any(k in given for k in TABLE_KEYS) else \
                {k: v for k, v in old[key].items() if k not in TABLE_KEYS}
            given = {**kept, **given}
        got = clean(given)
        if got is None:
            raise BriefError(shape)
        if any(got.get(k) for k in (TABLE_KEYS[:6] if key == "proposal" else CHANGE_KEYS)):
            left = got if not started else table_state.to_do(got, table_state.wiki_pages(owner), old.get("sources"),
                                                             table(old))
            got["tree"] = tree_summary(owner, left, unplaced=unplaced)
        text = _blocking_text(got.get("tree"))
        if text:
            raise BriefError(("The moves" if key == "slice" else "The proposal") + " can't be carried out; fix these "
                             "and propose the plan again:\n" + text)
        out[key] = got
    return out


def propose(owner: Any, session_id: str, args: Dict[str, Any], *, persona: Optional[dict] = None) -> tuple:
    """New waiting plan, or a revision of the chat's one -> ``(card, state)``: new | revised | adjusted | held."""
    from core.database import ChatPlan
    from src.plans import store
    from src.projects import guided
    db = _db()
    try:
        row = _newest(db, session_id, (WAITING,))
        if row is None and (args.get("proposal") is not None or args.get("slice") is not None
                            or guided.brief_kind(session_id)):
            row = _newest(db, session_id, ("approved",))
        pid, old, was = (row.id, of_row(row), row.status) if row is not None else (None, {}, "")
        kept_goal, had_steps = (row.goal, loads_or(row.steps, [])) if row is not None else ("", [])
    finally:
        db.close()
    goal = str(args.get("goal") or old.get("goal") or kept_goal or guided.shown_texts_of(session_id)[0]).strip()
    new = _build(owner, session_id, args, old, goal)
    steps = store.normalize_steps(args.get("steps"))
    if not steps and not had_steps:
        raise BriefError("The plan needs `steps` too: the work after Start, one step per area with its done-check.")
    if row is None:
        card = store.create(owner, session_id, title=args.get("title") or "", goal=goal, steps=steps,
                            risks=args.get("risks"), persona=persona,
                            brief={**new, "at": store._now(), "revision": 1})
        return card, "new"
    before = {k: v for k, v in old.items() if k not in ("previous", "pending", "kept", "adjusted", "held_for", "sources")}
    new.update(at=store._now(), revision=int(old.get("revision") or 0) + 1, previous=before)
    if old.get("started_at"):
        new["started_at"] = old["started_at"]
        from src.plans import table_state
        pages, had, has = table_state.wiki_pages(owner), table(old), table(new)
        new["sources"] = table_state.remember(has, pages, old.get("sources"), had)
        gone = table_state.dropped(old, had, has, new["sources"], pages, table_state.ns(old["started_at"]), store._now())
        if gone:
            new["dropped"] = gone
    losing = _new_losses(old, new) if was != WAITING else []
    state = "held" if losing else "adjusted" if was != WAITING else "revised"
    if losing:
        new["held_for"] = losing[:20]
    elif state == "adjusted":
        new["adjusted"] = True
    db = _db()
    try:
        row = db.query(ChatPlan).filter(ChatPlan.id == pid).first()
        if row is None or row.status not in (WAITING, "approved"):
            raise BriefError("The plan was dropped meanwhile; propose it again.")
        row.brief = json.dumps(new)
        if args.get("risks") is not None:
            row.risks = json.dumps(store._text_list(args.get("risks")))
        merged = None
        if steps:
            have = store.normalize_steps(had_steps)
            match, _ = store._match_steps(have, steps)
            merged = store._merge_steps(have, steps, match)
        card = store._save(db, row, title=args.get("title") or None, goal=goal, steps=merged,
                           status=WAITING if losing else None, op="revise", notice=False)
    finally:
        db.close()
    return card, state


def tool_result(card: Dict[str, Any], state: str) -> Dict[str, Any]:
    """propose_plan's answer for a plan with a brief; ``adjusted`` keeps the turn going (no card)."""
    b = card.get("brief") or {}
    head = f"Plan {'proposed' if state == 'new' else 'revised'}: {card['title']} (revision {b.get('revision') or 1})"
    if b.get("dropped"):
        head += (f". {DROPPED_LABEL}: {'; '.join(b['dropped'])}. The plan keeps showing that to the user and to the goal "
                 "check: only what the user no longer wants or the goal no longer needs")
    if state == "adjusted":
        return {"output": f"{head}; the work goes on (no new Start needed). Tell the helpers whose part changed "
                          "(delegate_task steer) and say what changed and why in your next report.", "exit_code": 0}
    if state == "held":
        text = (f"{head}; it adds removals / compactions ({', '.join((b.get('held_for') or [])[:5])}), so the user "
                "presses Start again first. End the turn.")
    else:
        text = (f"{head}. It waits for the user's Start: until then nothing that changes anything runs, here or in a "
                "helper (reading and read-only helpers are fine). End the turn; a change request wakes you to revise "
                "it with propose_plan.")
    return {"plan_card": card, "output": text, "exit_code": 0}
