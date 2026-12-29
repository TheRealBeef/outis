"""Acceptance checklist on the chat's plan / checklist (``chat_plans.acceptance``).

The agent writes the user's acceptance points through update_acceptance, from the request and from each
correction, and drafts its own (origin ``proposed``) when the request states none; nothing parses the user's
words. A proposed point is the agent's bar: it may reword or remove it; the user's edit or Keep makes it
theirs (origin ``user``). A point is met only with evidence ids from the chat's ledger
(src/agent/chat_evidence.py) that still describe the current file; a re-render of a cited Gallery item
reopens the point (retraction) and the agent is told until it says so. The user adds, edits, removes, ticks
and waives points in the plan panel; the agent records a waiver only with the id of the user's answered
ask_user card. A waived point gates nothing and passes the plan check, labelled "waived by the user". See
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, Iterable, List, Optional, Tuple

from core.jsonutil import loads_or
from src.constants import (ACCEPTANCE_EVIDENCE_MAX, ACCEPTANCE_MAX_ITEMS, ACCEPTANCE_NOTE_MAX, ACCEPTANCE_ORIGINS,
                           ACCEPTANCE_PROPOSED, ACCEPTANCE_SETTLED, ACCEPTANCE_SHAPE_ISSUES, ACCEPTANCE_STATES,
                           ACCEPTANCE_TEXT_MAX, ACCEPTANCE_USER_EVIDENCE, ACCEPTANCE_WAIVED_LABEL, ANSWER_STAYS)

CALLS = ('Tick: {"ticks": [{"item": "a1b2c", "met": true, "evidence": ["ev3f9a1"]}]} (evidence ids from tool '
         'results); not met: {"item": "a1b2c", "met": false, "note": "why"}; the user accepted it as it is: '
         '{"item": "a1b2c", "waived": true, "evidence": ["uq-<card id>"]}. Add the user\'s points: {"acceptance": '
         '["..."]} (+ "correction": true after a correction); your drafts: {"proposed_acceptance": ["..."]}. Reword '
         'your own: {"reword": [{"item": "a1b2c", "text": "..."}]}; drop your proposed one: {"remove": ["a1b2c"]}.')
NO_EVIDENCE = ("Not ticked: evidence takes ids from tool results ('Evidence id ev...' lines), e.g. [\"ev3f9a1\"]; "
               "read or inspect the result now and cite that call's id. Alt text, the spec and your own notes are "
               "claims, not evidence (a visual: inspect_media path=\"gallery:<id>\" at=[...]).")


class AcceptanceError(Exception):
    def __init__(self, msg: str, short: str = "", hint: str = ""):
        super().__init__(msg)
        self.short, self.hint = short or msg, hint


def _clean(text: Any, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def _new_id() -> str:
    return "a" + uuid.uuid4().hex[:5]


def _now() -> str:
    from core.database import utcnow_naive
    return utcnow_naive().isoformat() + "Z"


def normalize(raw: Any) -> List[Dict[str, Any]]:
    out = []
    for it in raw if isinstance(raw, list) else []:
        if not isinstance(it, dict) or not _clean(it.get("text"), ACCEPTANCE_TEXT_MAX):
            continue
        state = it.get("state") if it.get("state") in ACCEPTANCE_STATES else "open"
        item = {"id": str(it.get("id") or _new_id())[:12], "text": _clean(it["text"], ACCEPTANCE_TEXT_MAX),
                "origin": it.get("origin") if it.get("origin") in ACCEPTANCE_ORIGINS else "request",
                "by": "user" if it.get("by") == "user" else "agent", "state": state,
                "evidence": [str(e)[:24] for e in it.get("evidence") or []][:ACCEPTANCE_EVIDENCE_MAX],
                "seen": [s for s in it.get("seen") or [] if isinstance(s, dict)][:ACCEPTANCE_EVIDENCE_MAX],
                "note": _clean(it.get("note"), ACCEPTANCE_NOTE_MAX), "at": it.get("at"),
                "notes_n": int(it.get("notes_n") or 0)}
        shape = it.get("shape")
        if isinstance(shape, dict) and shape.get("issue") in ACCEPTANCE_SHAPE_ISSUES:
            item["shape"] = {"issue": shape["issue"], "of": str(shape.get("of") or "")[:12]}
        if isinstance(it.get("retracted"), dict):
            item["retracted"] = {"why": _clean(it["retracted"].get("why"), ACCEPTANCE_NOTE_MAX),
                                 "at": it["retracted"].get("at"), "told": bool(it["retracted"].get("told"))}
        out.append(item)
    return out[:ACCEPTANCE_MAX_ITEMS]


def of_row(row) -> List[Dict[str, Any]]:
    return normalize(loads_or(getattr(row, "acceptance", None), []))


def target(owner: Any, session_id: Optional[str]) -> Optional[dict]:
    """The chat's plan / checklist the points live on (active, else the rail plan)."""
    from src.plans import store
    if not session_id:
        return None
    return store.verifying_plan(owner, session_id) or store.note_target(owner, session_id)


def is_proposed(item: Optional[dict]) -> bool:
    """Drafted by the agent and not taken over by the user."""
    return bool(item) and item.get("origin") == ACCEPTANCE_PROPOSED and item.get("by") != "user"


def owner_words(item: Optional[dict]) -> str:
    """Whose point, for model and UI text."""
    return "proposed by the agent" if is_proposed(item) else "the user's"


def items(plan: Optional[dict]) -> List[Dict[str, Any]]:
    return list((plan or {}).get("acceptance") or [])


def open_items(plan: Optional[dict]) -> List[Dict[str, Any]]:
    return [i for i in items(plan) if i.get("state") not in ACCEPTANCE_SETTLED]


def counts(plan: Optional[dict]) -> Dict[str, int]:
    its = items(plan)
    return {s: sum(1 for i in its if i.get("state") == s) for s in ACCEPTANCE_STATES}


# ── writes ────────────────────────────────────────────────────────────────

def _write(owner: Any, plan_id: str, fn, *, by: str, op: str) -> dict:
    """Load, change (``fn(items) -> items``), save through the plan store (version, history, live push)."""
    from src.plans import store
    db = store._write_db()
    try:
        row = store._row(db, owner, plan_id)
        if row is None:
            raise AcceptanceError("No plan or checklist here.")
        new = fn(of_row(row))
        row.acceptance = json.dumps(normalize(new))
        return store._save(db, row, by=by, op=op, notice=False)
    finally:
        db.close()


def _ensure_target(owner: Any, session_id: Optional[str]) -> dict:
    """The plan / checklist to write on; a bare checklist (no steps) when the chat has none."""
    plan = target(owner, session_id)
    if plan is not None:
        return plan
    from core.database import ChatPlan
    from src.plans import store
    db = store._db()
    try:
        if not store._chat_exists(db, owner, session_id):
            raise AcceptanceError("Acceptance points need a saved chat.")
        row = ChatPlan(id=str(uuid.uuid4()), owner=owner or None, session_id=session_id, kind="checklist",
                       status="approved", title="Checklist", goal="", steps="[]", risks="[]", version=0,
                       agent_seen=0, user_seen=store._snapshot([], []))
        db.add(row)
        store._commit(db, row)
        return store._card(row)
    finally:
        db.close()


def add(owner: Any, session_id: Optional[str], texts: Iterable[Any], *, origin: str = "request",
        by: str = "agent", plan_id: Optional[str] = None) -> Tuple[dict, List[str]]:
    """Append points; ``(card, new ids)``. Same text as an existing point is not added twice."""
    origin = origin if origin in ACCEPTANCE_ORIGINS else "request"
    clean = [t for t in (_clean(x, ACCEPTANCE_TEXT_MAX) for x in texts or []) if t]
    if not clean:
        raise AcceptanceError("Give the points as {\"acceptance\": [\"...\", ...]} (one checkable point each).")
    pid = plan_id or _ensure_target(owner, session_id)["id"]
    new_ids: List[str] = []

    def fn(cur):
        have = {i["text"].casefold() for i in cur}
        for t in clean:
            if t.casefold() in have:
                continue
            if len(cur) >= ACCEPTANCE_MAX_ITEMS:
                raise AcceptanceError(f"At most {ACCEPTANCE_MAX_ITEMS} acceptance points.")
            iid = _new_id()
            new_ids.append(iid)
            cur.append({"id": iid, "text": t, "origin": origin, "by": by, "state": "open", "at": _now()})
            have.add(t.casefold())
        return cur
    return _write(owner, pid, fn, by=by, op="accept_add"), new_ids


def _ref(item_id: Any) -> str:
    return str(item_id or "").strip().strip("[]`").removeprefix("id=")


def _find(cur: List[dict], item_id: Any) -> dict:
    ref = _ref(item_id)
    hit = next((i for i in cur if i["id"] == ref), None)
    if hit is None:
        ids = ", ".join(i["id"] for i in cur) or "none"
        raise AcceptanceError(f"No point {ref}; this chat's points: {ids}.")
    return hit


def check_evidence(owner: Any, session_id: Optional[str], evidence: Iterable[Any]) -> Tuple[List[dict], List[str]]:
    """(current records, problems) for cited ids; a problem = unknown or stale id."""
    from src.agent import chat_evidence
    ids = [str(e).strip() for e in evidence or [] if str(e or "").strip()]
    found = chat_evidence.get_many(owner, session_id, ids)
    good, bad = [], []
    for e in ids:
        ev = found.get(e)
        if ev is None:
            bad.append(f"{e}: not an evidence id of this chat")
            continue
        why = chat_evidence.stale_reason(owner, ev)
        if why:
            bad.append(f"{e}: stale, {why}")
        else:
            good.append(ev)
    return good, bad


def _not_met(owner: Any, records: List[dict]) -> List[Tuple[str, List[str]]]:
    """(subject, not-met texts) of cited Gallery renders whose stored render report (of the same file: the record
    is current) has ``not met`` notes."""
    out = []
    for r in records:
        sub = str(r.get("subject") or "")
        if not sub.startswith("gallery:"):
            continue
        try:
            from src.gallery.visuals import render_report as RR
            texts = RR.not_met(RR.evidence(owner, sub.removeprefix("gallery:"), images=False).get("report"))
        except Exception:  # an unreadable report never blocks a tick
            continue
        if texts and sub not in [s for s, _t in out]:
            out.append((sub, texts))
    return out


def _ev_list(evidence: Any) -> list:
    return evidence if isinstance(evidence, list) else ([evidence] if evidence else [])


def _tick_patch(owner: Any, session_id: Optional[str], *, met: bool, evidence: Any, note: Any,
                by: str) -> Tuple[dict, List[str]]:
    """Validated change for one tick: ``(fields, report notes of the cited records)``; AcceptanceError if not."""
    ev_ids, records = _ev_list(evidence), []
    if met and by == "user":
        ev_ids = [ACCEPTANCE_USER_EVIDENCE]
    elif met:
        records, bad = check_evidence(owner, session_id, ev_ids)
        if bad or not records:
            raise AcceptanceError((NO_EVIDENCE + (" Problems: " + "; ".join(bad) + "." if bad else "")).strip(),
                                  short="; ".join(bad) or "no evidence ids", hint=NO_EVIDENCE)
        unmet = _not_met(owner, records)
        if unmet:  # A render whose report says not met never ticks a point
            raise AcceptanceError(
                "Not ticked: " + "; ".join(f"{sub} is NOT MET: {' | '.join(t)[:400]}" for sub, t in unmet)
                + ". Change what it names and render again (or set met=false with a note, or ask the user to "
                  "waive the point).", short="render not met: " + ", ".join(sub for sub, _t in unmet))
    elif ev_ids:
        records, _bad = check_evidence(owner, session_id, ev_ids)
    fields = {"state": "met" if met else "failed", "evidence": [str(e) for e in ev_ids][:ACCEPTANCE_EVIDENCE_MAX],
              "seen": [{"subject": r["subject"], "hash": r["file_hash"]} for r in records if r.get("file_hash")],
              "notes_n": sum(len(r.get("notes") or []) for r in records),
              "note": _clean(note, ACCEPTANCE_NOTE_MAX)}
    return fields, ([n for r in records for n in r.get("notes") or []] if met else [])


def _notes_msg(noted: List[str]) -> str:
    """Report notes of the cited records, once."""
    if not noted:
        return ""
    return ("The cited records have report notes: " + " | ".join(dict.fromkeys(noted))[:900]
            + ". If one contradicts a point, set it met=false citing it, and say so.")


def _apply(it: dict, fields: dict, by: str) -> None:
    it.update(fields)
    it["by"] = it.get("by") or by
    it.pop("retracted", None)
    it["at"] = _now()


def set_state(owner: Any, session_id: Optional[str], item_id: Any, *, met: bool, evidence: Any = None,
              note: Any = "", by: str = "agent", plan_id: Optional[str] = None) -> Tuple[dict, str]:
    """Tick (met, with current evidence) or mark not met; ``(card, message)``."""
    plan = target(owner, session_id) if plan_id is None else {"id": plan_id}
    if plan is None:
        raise AcceptanceError("No acceptance points in this chat yet: add them first ({\"acceptance\": [...]}).")
    fields, noted = _tick_patch(owner, session_id, met=met, evidence=evidence, note=note, by=by)

    def fn(cur):
        _apply(_find(cur, item_id), fields, by)
        return cur
    pid = plan["id"]
    return _write(owner, pid, fn, by=by, op="accept_met" if met else "accept_failed"), _notes_msg(noted)


def _is_waive(tick: dict) -> bool:
    return str(tick.get("state") or "").strip().lower() == "waived"


def set_many(owner: Any, session_id: Optional[str], ticks: Iterable[Any], *,
             by: str = "agent") -> Tuple[Optional[dict], List[dict], str, List[str]]:
    """Many ticks / not-mets / waivers in one call and ONE plan version; each validated as alone. ``(card or None
    when nothing landed, [{item, state} | {item, error}], report notes once, hints once)``."""
    plan = target(owner, session_id)
    if plan is None:
        raise AcceptanceError("No acceptance points in this chat yet: add them first ({\"acceptance\": [...]}).")
    known = {i["id"] for i in items(plan)}
    changes: Dict[str, dict] = {}
    results: List[dict] = []
    noted: List[str] = []
    hints: List[str] = []
    for t in list(ticks or [])[:ACCEPTANCE_MAX_ITEMS]:
        t = t if isinstance(t, dict) else {"item": t}
        ref = _ref(t.get("item"))
        try:
            if ref not in known:
                raise AcceptanceError("no such point", hint=f"This chat's points: {', '.join(sorted(known)) or 'none'}.")
            if ref in changes:
                raise AcceptanceError("listed twice in this call")
            if _is_waive(t):
                fields = _waive_fields(owner, session_id, t.get("evidence"), by)
            else:
                raw = t.get("met") if t.get("met") is not None else t.get("done")
                if raw is None:
                    raise AcceptanceError("say met=true (with evidence) or met=false (+ note)")
                met = not (raw is False or (isinstance(raw, (int, float)) and raw == 0)
                           or (isinstance(raw, str) and raw.strip().lower() in ("false", "0", "no")))
                fields, n = _tick_patch(owner, session_id, met=met, evidence=t.get("evidence"),
                                        note=t.get("note") or t.get("text"), by=by)
                noted += n
            changes[ref] = fields
            results.append({"item": ref, "state": fields["state"]})
        except AcceptanceError as exc:
            results.append({"item": ref or "?", "error": exc.short})
            if exc.hint and exc.hint not in hints:
                hints.append(exc.hint)
    if not changes:
        return None, results, "", hints

    def fn(cur):
        for it in cur:
            if it["id"] in changes:
                _apply(it, changes[it["id"]], by)
        return cur
    return _write(owner, plan["id"], fn, by=by, op="accept_ticks"), results, _notes_msg(noted), hints


def _answered_card(owner: Any, session_id: Optional[str], evidence: Iterable[Any]) -> dict:
    """The answered ask_user card of this chat among ``evidence`` (ids uq-...); AcceptanceError otherwise."""
    from src.questions import store as questions
    ids = [str(e).strip().strip("[]`") for e in evidence or [] if str(e or "").strip()]
    for qid in ids:
        try:
            c = questions.get(owner, qid)
        except questions.QuestionError:
            continue
        if c.get("session_id") == session_id and c.get("status") == "answered":
            return c
    raise AcceptanceError("Not waived: a waiver needs evidence=[\"uq-...\"], the id of an ask_user card in this "
                          "chat the user answered (accepting the point as it is). Without one, ask the user, or "
                          "mark it met=false with a note.", short="no answered ask_user card cited",
                          hint="A waiver cites the user's answered ask_user card: evidence=[\"uq-...\"].")


def _waive_fields(owner: Any, session_id: Optional[str], evidence: Any, by: str) -> dict:
    """The user's click is its own evidence; the agent cites the user's answered ask_user card (its answer is
    kept as the note)."""
    if by == "user":
        ev_ids, note = [ACCEPTANCE_USER_EVIDENCE], ACCEPTANCE_WAIVED_LABEL
    else:
        c = _answered_card(owner, session_id, _ev_list(evidence))
        answer = c.get("answer") or {}
        said = "; ".join(str(r.get("answer")) for r in answer.get("shown") or [] if isinstance(r, dict)
                         and r.get("answer")) or str(answer.get("text") or "")
        said = _clean(said, 200)
        ev_ids, note = [c["id"]], (f"{ACCEPTANCE_WAIVED_LABEL} ({said})" if said else ACCEPTANCE_WAIVED_LABEL)
    return {"state": "waived", "evidence": ev_ids, "seen": [], "notes_n": 0,
            "note": _clean(note, ACCEPTANCE_NOTE_MAX)}


def waive(owner: Any, session_id: Optional[str], item_id: Any, *, evidence: Any = None, by: str = "agent",
          plan_id: Optional[str] = None) -> dict:
    """The user accepts a point as it is: state ``waived``."""
    plan = target(owner, session_id) if plan_id is None else {"id": plan_id}
    if plan is None:
        raise AcceptanceError("No acceptance points in this chat.")
    fields = _waive_fields(owner, session_id, evidence, by)

    def fn(cur):
        it = _find(cur, item_id)
        it.update(fields, at=_now())
        it.pop("retracted", None)
        return cur
    return _write(owner, plan["id"], fn, by=by, op="accept_waive")


def reopen(owner: Any, plan_id: str, item_id: Any, *, by: str = "user") -> dict:
    def fn(cur):
        it = _find(cur, item_id)
        it.update(state="open", evidence=[], seen=[], notes_n=0, note="")
        it.pop("retracted", None)
        return cur
    return _write(owner, plan_id, fn, by=by, op="accept_reopen")


def edit(owner: Any, plan_id: str, item_id: Any, text: Any, *, by: str = "user") -> dict:
    new = _clean(text, ACCEPTANCE_TEXT_MAX)
    if not new:
        raise AcceptanceError("A point needs text.")

    def fn(cur):
        it = _find(cur, item_id)
        if by == "agent" and it.get("by") == "user":
            raise AcceptanceError("That point is the user's; only they reword it.")
        if by == "user":
            it["by"] = "user"
            if it.get("origin") == ACCEPTANCE_PROPOSED:
                it["origin"] = "user"
        if it["text"] != new:
            it["text"] = new
            it.pop("shape", None)
            if it["state"] in ACCEPTANCE_SETTLED and by != "user":
                it.update(state="open", evidence=[], seen=[], note="")
        return cur
    return _write(owner, plan_id, fn, by=by, op="accept_edit")


def remove(owner: Any, plan_id: str, item_id: Any, *, by: str = "user") -> dict:
    def fn(cur):
        it = _find(cur, item_id)
        if by == "agent" and not is_proposed(it):
            raise AcceptanceError("Only the user removes their points; if one no longer applies, ask with "
                                  "ask_user and record waived with that card's id.")
        return [i for i in cur if i is not it]
    return _write(owner, plan_id, fn, by=by, op="accept_remove")


def keep(owner: Any, plan_id: str, item_id: Any) -> dict:
    """The user keeps a proposed point as theirs (same text)."""
    def fn(cur):
        it = _find(cur, item_id)
        it["by"] = "user"
        if it.get("origin") == ACCEPTANCE_PROPOSED:
            it["origin"] = "user"
        return cur
    return _write(owner, plan_id, fn, by="user", op="accept_keep")


def retract(owner: Any, plan_id: str, item_ids: Iterable[Any], why: str, *, by: str = "server") -> Optional[dict]:
    """Reopen met points with a reason the agent must state (structured, ``retracted``)."""
    ids = {str(i).strip() for i in item_ids or [] if str(i or "").strip()}
    if not ids:
        return None

    def fn(cur):
        for it in cur:
            if it["id"] in ids and it["state"] == "met":
                it.update(state="open", evidence=[], seen=[], notes_n=0)
                it["retracted"] = {"why": _clean(why, ACCEPTANCE_NOTE_MAX), "at": _now(), "told": False}
        return cur
    return _write(owner, plan_id, fn, by=by, op="accept_retract")


def on_render(owner: Any, session_id: Optional[str], image_id: str, file_hash: str) -> List[str]:
    """A Gallery item was (re)rendered: met points whose evidence saw an older file of it reopen. Lines for the
    result that made the render."""
    plan = target(owner, session_id)
    subject = "gallery:" + str(image_id).removeprefix("gallery:")
    hit = [i for i in items(plan) if i.get("state") == "met"
           and any(s.get("subject") == subject and s.get("hash") != file_hash for s in i.get("seen") or [])]
    if not hit:
        return []
    why = f"{subject} was re-rendered; the evidence was the earlier file"
    retract(owner, plan["id"], [i["id"] for i in hit], why)
    return ["Acceptance reopened (" + ", ".join(f'{i["id"]} "{i["text"][:60]}"' for i in hit)
            + f"): {why}. Look at the new render and tick again with update_acceptance ticks (several in one call); if you told "
              "the user they were met, say they are open again."]


def flag_shape(owner: Any, card: dict, flags: Iterable[Any]) -> Optional[dict]:
    """The plan reviewer's shape flags (``{id, issue, of?}``) on the card's points; advice only, never a hold. A
    reworded point drops its flag. None when no flag names a point of the card."""
    known = {i["id"] for i in items(card)}
    marks = {}
    for f in flags or []:
        if isinstance(f, dict) and f.get("issue") in ACCEPTANCE_SHAPE_ISSUES and _ref(f.get("id")) in known:
            marks[_ref(f.get("id"))] = {"issue": f["issue"], "of": _ref(f.get("of"))[:12]}
    if not marks:
        return None

    def fn(cur):
        for it in cur:
            if it["id"] in marks:
                it["shape"] = marks[it["id"]]
        return cur
    return _write(owner, card["id"], fn, by="server", op="accept_shape")


def shape_line(item: dict, known: Optional[set] = None) -> str:
    """What the reviewer flagged on a point ("" = nothing), with the fix by existing actions."""
    sh = item.get("shape") or {}
    if sh.get("issue") == "compound":
        return "holds more than one claim: reword to one, add the rest"
    if sh.get("issue") == "restates" and (known is None or sh.get("of") in known):
        return f"restates {sh.get('of') or 'another point'}: drop or reword your own"
    if sh.get("issue") == "not_of_result":
        return "about the process, not the result: drop or reword your own"
    return ""


def shape_flags(plan: Optional[dict]) -> List[str]:
    """``id: issue`` lines for flagged points not settled."""
    its = items(plan)
    known = {i["id"] for i in its}
    return [f'{i["id"]} {line}' for i in its if i.get("state") not in ACCEPTANCE_SETTLED
            for line in [shape_line(i, known)] if line]


def untold(plan: Optional[dict]) -> List[dict]:
    return [i for i in items(plan) if (i.get("retracted") or {}).get("told") is False]


def mark_told(owner: Any, plan_id: str) -> None:
    def fn(cur):
        for it in cur:
            if isinstance(it.get("retracted"), dict):
                it["retracted"]["told"] = True
        return cur
    try:
        _write(owner, plan_id, fn, by="server", op="accept_told")
    except AcceptanceError:
        pass


# ── text for the model ────────────────────────────────────────────────────

_MARK = {"open": " ", "met": "x", "failed": "!", "waived": "~"}


def prompt_lines(plan: Optional[dict]) -> List[str]:
    its = items(plan)
    if not its:
        return []
    n_prop = sum(1 for i in its if is_proposed(i))
    whose = ("the user's" if not n_prop else "proposed by you; the user stated none" if n_prop == len(its)
             else "the user's; (proposed) = drafted by you")
    head = (f"Acceptance points ({whose}; tick only with evidence ids: update_acceptance "
            "{\"ticks\": [{\"item\": \"<id>\", \"met\": true, \"evidence\": [\"ev...\"]}]}):")
    lines = [head]
    known = {i["id"] for i in its}
    for i in its:
        bits = [f"- [{_MARK.get(i['state'], ' ')}] {i['id']}: {i['text']}"]
        if i["state"] == "met" and i.get("evidence"):
            bits.append(f"(evidence {', '.join(i['evidence'])})")
        if i["state"] == "failed" and i.get("note"):
            bits.append(f"(not met: {i['note'][:160]})")
        if i["state"] == "waived":
            bits.append(f"({i.get('note') or ACCEPTANCE_WAIVED_LABEL})"[:180])
        if i.get("retracted"):
            bits.append(f"(reopened: {i['retracted']['why'][:160]})")
        shape = shape_line(i, known) if i["state"] not in ACCEPTANCE_SETTLED else ""
        if shape:
            bits.append(f"(reviewer: {shape})")
        if i.get("by") == "user":
            bits.append("(the user's)")
        elif is_proposed(i):
            bits.append("(proposed)")
        lines.append(" ".join(bits))
    return lines


def gate_note(owner: Any, session_id: Optional[str]) -> Tuple[str, Optional[dict]]:
    """Note asking for evidence or plain words before the answer ships ("" = nothing open), and the plan."""
    plan = target(owner, session_id)
    if not plan:
        return "", None
    under_way = plan.get("kind") == "plan" and any(not s.get("done") for s in plan.get("steps") or [])
    still = [] if under_way else open_items(plan)  # the points judge the end of a plan, not each of its turns
    told = untold(plan)
    if not still and not told:
        return "", plan
    parts = []
    if still:
        parts.append("Acceptance points without current evidence: " + "; ".join(
            f'{i["id"]} "{i["text"][:80]}"' + (" (not met)" if i["state"] == "failed" else "")
            + (" (proposed by you)" if is_proposed(i) else "") for i in still) + ".")
    if told:
        parts.append("Reopened since you last answered: " + "; ".join(
            f'{i["id"]} ({i["retracted"]["why"][:100]})' for i in told) + ". Say plainly that they are open again.")
    parts.append("Before you finish: verify each (inspect_media path=\"gallery:<id>\" at=[...] / a read, "
                 "then update_acceptance {\"ticks\": [{\"item\": \"<id>\", \"met\": true, \"evidence\": "
                 "[\"<that result's id>\"]}]}), "
                 "or state plainly which points are not verified or not met. " + ANSWER_STAYS)
    return "Acceptance check: " + " ".join(parts), plan
