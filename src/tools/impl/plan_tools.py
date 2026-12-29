"""The chat's planning tools over src/plans/ (store, acceptance, verify): update_steps, log_plan_item,
update_acceptance, report_plan_check. No `action` field: the fields present say what to do. Wrong call
shapes get a teaching error (``invalid_args``: not a failed round); a store failure is a real error."""
import json
import logging

from src.tools.utils import invalid_args, tool_args

logger = logging.getLogger(__name__)


def _args(content, text_key):
    """Args dict; bad JSON kept as ``{text_key: text}``; None for a non-object."""
    try:
        return tool_args(content, text_key=text_key)
    except ValueError:
        text = str(content or "").strip()
        return {text_key: text} if text else {}


def _ids(ctx):
    return (ctx or {}).get("owner"), (ctx or {}).get("session_id")


def _falsy(value) -> bool:
    """False for False, 0, "false" / "0" / "no"."""
    if isinstance(value, str):
        return value.strip().lower() in ("false", "0", "no")
    return value is False or (isinstance(value, (int, float)) and value == 0)


def _flag(value):
    """Bool from a bool-ish field; None when absent."""
    return None if value is None else not _falsy(value)


def _ignored(parsed: dict, known) -> str:
    extra = [k for k in parsed if k not in known]
    return f" (ignored: {', '.join(sorted(extra)[:8])})" if extra else ""


def _maybe_json(value):
    if isinstance(value, str) and value.strip()[:1] in ("[", "{"):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _scoped(fn):
    """Run's request id tags what the call writes (ticked steps, items)."""
    async def execute(self, content, ctx):
        from src.plans import store as plans_store
        auth = (ctx or {}).get("request_authority")
        with plans_store.run_scope(getattr(auth, "request_id", None)):
            return fn(self, content, ctx)
    return execute


_STEPS_KEYS = ("step", "done", "result", "steps", "plan", "note", "status", "text")
_DONE_STATUS = ("completed", "complete", "done")
_OPEN_STATUS = ("pending", "open", "todo", "not_started")
_IN_PROGRESS = ("in_progress", "in-progress", "inprogress", "active", "doing")
CODEX_NOTE = ("Read as the step list (completed = ticked). Next time tick by number: "
              "{\"step\": N, \"done\": true, \"result\": \"...\"}.")
IN_PROGRESS_NOTE = ("Nothing changed: steps have no in-progress state; the first open step is the current one. "
                    "Tick it when finished.")


def _status_done(status):
    """completed -> True, pending -> False, in progress -> "progress", else None."""
    s = str(status or "").strip().lower()
    if s in _DONE_STATUS:
        return True
    if s in _OPEN_STATUS:
        return False
    if s in _IN_PROGRESS:
        return "progress"
    return None


def _strip_bullet(line: str) -> str:
    s = line.strip()
    for mark in ("- ", "* ", "+ "):
        if s.startswith(mark):
            return s[2:].strip()
    head, dot, rest = s.partition(".")
    if dot and head.isdigit() and rest.startswith(" "):
        return rest.strip()
    return s


def _step_list(raw):
    """``steps`` / ``plan`` value -> ``([{text, done?}], codex shape)``; None when not a list of steps."""
    from src.plans import store as plans_store
    raw = _maybe_json(raw)
    if isinstance(raw, str):
        parsed = plans_store.parse_steps(raw)
        if parsed:
            return [{"text": s["text"], "done": s["done"], "tools": s["tools"]} for s in parsed], False
        lines = [_strip_bullet(x) for x in raw.splitlines()]
        return [{"text": x} for x in lines if x], False
    if not isinstance(raw, list):
        return None
    out, codex = [], False
    for item in raw:
        if isinstance(item, str):
            marked = plans_store.parse_steps(item.strip())
            if len(marked) == 1:
                out.append({"text": marked[0]["text"], "done": marked[0]["done"], "tools": marked[0]["tools"]})
            elif item.strip():
                out.append({"text": item.strip()})
            continue
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or item.get("step") or item.get("title") or "").strip()
        if not text:
            continue
        entry = {"text": text}
        if "status" in item:
            codex = True
            done = _status_done(item.get("status"))
            entry["done"] = done is True
        elif item.get("done") is not None:
            entry["done"] = not _falsy(item.get("done"))
        out.append(entry)
    return out, codex


def _target_steps(owner, sid):
    """Current steps the list replaces: the approved plan's, else the chat's own checklist's."""
    from src.plans import store as plans_store
    active = plans_store.active_plan(owner, sid)
    if active and active.get("kind") == "plan":
        return active.get("steps") or []
    own = next((p for p in plans_store.for_chat(owner, sid)
                if p.get("kind") == "checklist" and p.get("status") != "dropped"), None)
    return (own or {}).get("steps") or []


def _checklist_text(new, old) -> str:
    """``- [ ]`` lines; a step without its own done flag keeps the matched old step's tick."""
    from src.plans import store as plans_store
    match, _ = plans_store._match_steps(old, [{"text": s["text"]} for s in new])
    lines = []
    for j, s in enumerate(new):
        done = s.get("done")
        if done is None:
            i = match[j] if j < len(match) else None
            done = bool(i is not None and old[i].get("done"))
        lines.append(plans_store.step_line({"text": s["text"], "done": done, "tools": s.get("tools") or []}))
    return "\n".join(lines)


def _helper_at_work(sid, card, n) -> str:
    """Note on a ticked step its helper still works on."""
    from src.agent import subagents
    h = subagents.step_helpers(str(sid), card.get("id")).get(int(n)) if sid else None
    return (f" Helper #{h['number']} still works on this step: check its report when it comes, reopen the step if "
            "something is missing, or stop the helper if it isn't needed.") if h else ""


def _unworked(sid, card, n) -> str:
    """Note on a ticked step nothing was done for: its helper never ran, or no call of this turn could be its work."""
    from src.agent import subagents
    from src.plans.start_gate import OWN_TOOLS
    from src.tools.runtime.journal import current_journal
    step = ((card or {}).get("steps") or [{}] * int(n))[int(n) - 1]
    if not sid or subagents.step_helpers(str(sid), card.get("id"), statuses=(*subagents.LIVE, *subagents.TERMINAL)).get(int(n)):
        return ""
    if step.get("delegate"):
        return (f" Step {n} is marked for a helper and none ran for it: if you did it yourself, say so in its result; else "
                "reopen it (done false) and start its helper.")
    journal = current_journal()
    if journal is None or step.get("results") or any(
            (a.outcome or {}).get("success") and a.tool not in OWN_TOOLS - {"delegate_task", "use_tool"}
            for a in journal.actions):
        return ""
    return (f" No call in this turn did any work for step {n}: if it was done earlier or needs none, say what in its "
            "result; else reopen it (done false) and do it.")


class UpdateStepsTool:
    execute = _scoped(lambda self, content, ctx: self._execute(content, ctx))

    def _execute(self, content, ctx):
        from src.plans import store as plans_store
        parsed = _args(content, "steps")
        owner, sid = _ids(ctx)
        ignored = _ignored(parsed, _STEPS_KEYS)
        notes = []
        raw_steps = parsed.get("steps") if parsed.get("steps") not in (None, "", []) else parsed.get("plan")
        step = _maybe_json(parsed.get("step"))
        if isinstance(step, str) and step.strip().isdigit():
            step = int(step.strip())
        if isinstance(_maybe_json(raw_steps), list) and raw_steps and all(
                isinstance(x, int) and not isinstance(x, bool) for x in _maybe_json(raw_steps)) and step is None:
            step, raw_steps = list(_maybe_json(raw_steps)), None
            notes.append("Read `steps` as step numbers.")
        result_text = str(parsed.get("result") or parsed.get("note") or "").strip()
        done = _flag(parsed.get("done"))
        status = parsed.get("status")
        if status is not None and done is None:
            got = _status_done(status)
            if got == "progress":
                if not result_text and raw_steps in (None, "", []):
                    return "update_steps: nothing changed", {"output": IN_PROGRESS_NOTE + ignored, "exit_code": 0}
                notes.append(IN_PROGRESS_NOTE.removeprefix("Nothing changed: "))
            elif got is None:
                return "update_steps: invalid", invalid_args(
                    f"`status` {str(status)[:20]!r} is not a step state: tick with \"done\": true, reopen with "
                    "\"done\": false. " + plans_store.STEPS_CALLS)
            else:
                done = got
        steps_list = None
        codex = False
        if raw_steps not in (None, "", []):
            got = _step_list(raw_steps)
            if got is None or not got[0]:
                return "update_steps: invalid", invalid_args(
                    "`steps` is the whole step list in order, e.g. {\"steps\": [\"Read the 3 configs\", \"Fix the "
                    "port\", \"Run the tests\"]}. " + plans_store.STEPS_CALLS)
            steps_list, codex = got
        if str(parsed.get("text") or "").strip() and steps_list is None:
            n = step if isinstance(step, int) else "N"
            return "update_steps: invalid", invalid_args(
                f"`text` is not a field here. Step {n}'s result: {{\"step\": {n}, \"result\": \"...\"}} (+ \"done\": "
                f"true to tick it). To reword step {n}, send the whole list in `steps`.")
        steps_to_tick = step if isinstance(step, list) else ([step] if step not in (None, "", 0, "0") else [])
        if steps_list is None and not steps_to_tick:
            if done is not None or result_text:
                return "update_steps: step missing", invalid_args(
                    "Say which step: `step` (1-based). " + plans_store.STEPS_CALLS)
            return "update_steps: invalid", invalid_args(
                "update_steps needs `step` (+ done / result) or `steps` (the whole list). " + plans_store.STEPS_CALLS)
        if result_text and not steps_to_tick:
            return "update_steps: step missing", invalid_args(
                "Say which step the result belongs to: {\"step\": N, \"done\": true, \"result\": \"...\"} "
                "(send the step list and the result as two calls, or with `step` in the same call).")
        if steps_to_tick and done is None and not result_text:
            return "update_steps: invalid", invalid_args(
                "With `step`, send `done` (true ticks, false reopens) and / or `result`. " + plans_store.STEPS_CALLS)
        if len(steps_to_tick) > 1 and result_text:
            return "update_steps: invalid", invalid_args(
                "A result belongs to one step: send one call per step, {\"step\": N, \"done\": true, \"result\": "
                "\"...\"}.")
        if (steps_list is not None or done is not None) and plans_store.verifying_plan(owner, sid):
            return "update_steps: plan being checked", invalid_args(plans_store.VERIFYING_NOTE)
        try:
            return self._apply(owner, sid, ctx, steps_list, codex, steps_to_tick, done, result_text,
                               notes, ignored)
        except plans_store.PlanConflict as conflict:
            return "update_steps: user edited", {"plan_update": {"plan_card": conflict.plan, "note_only": True},
                                                 "output": str(conflict), "exit_code": 0}

    @staticmethod
    def _apply(owner, sid, ctx, steps_list, codex, steps_to_tick, done, result_text, notes, ignored):
        from src.plans import store as plans_store
        outside = bool((ctx or {}).get("outside_content_seen"))
        applied, out, card, change, own = [], [], None, None, False
        try:
            if steps_list is not None:
                text = _checklist_text(steps_list, _target_steps(owner, sid))
                active = plans_store.active_plan(owner, sid)
                try:
                    if active and active["kind"] == "plan":
                        card, msg = plans_store.write_steps(owner, active["id"], text, outside_content=outside)
                    else:
                        card, msg = plans_store.write_checklist(owner, sid, text, outside_content=outside)
                        own = True
                except plans_store.PlanConflict:
                    raise
                except plans_store.PlanError as exc:
                    return "update_steps: invalid", invalid_args(f"{exc} {plans_store.STEPS_CALLS}")
                if card is None:
                    return "update_steps: not saved", {
                        "error": "Not saved: this chat has no saved record, so it keeps no plan or checklist.",
                        "exit_code": 1}
                change = card.pop("proposed_change", None)
                n_done = sum(1 for s in card.get("steps") or [] if s.get("done"))
                total = len(card.get("steps") or [])
                line = (f"{'Checklist' if own else 'Steps'} saved ({n_done}/{total} done).")
                if not own and plans_store.ticked_note(card):
                    line += " " + plans_store.ticked_note(card)
                out.append(line + (f" {msg}" if msg else ""))
                applied.append("steps list")
                if codex:
                    notes.append(CODEX_NOTE)
            if steps_to_tick and done is not None:
                if change:
                    out.append("Not ticked: a change card waits for the user; tick after their answer.")
                else:
                    for n in steps_to_tick:
                        try:
                            card, msg = plans_store.tick_step(owner, sid, n, done=done, outside_content=outside)
                        except plans_store.PlanConflict:
                            raise
                        except plans_store.PlanError as exc:
                            if not applied:
                                return "update_steps: tick invalid", invalid_args(str(exc))
                            out.append(f"Step {n} not ticked: {exc}")
                            continue
                        card.pop("proposed_change", None)
                        k = sum(1 for s in card.get("steps") or [] if s.get("done"))
                        out.append(f"Step {int(n)} {'done' if done else 'open again'} "
                                   f"({k}/{len(card.get('steps') or [])} done)."
                                   + (" " + plans_store.ticked_note(card) if plans_store.ticked_note(card) else "")
                                   + (f" {msg}" if msg else "")
                                   + ((_helper_at_work(sid, card, n) or _unworked(sid, card, n)) if done else ""))
                        applied.append(f"step {n} {'tick' if done else 'reopen'}")
            if result_text and steps_to_tick:
                from src.tools.execution import run_taint_seen
                try:
                    res = plans_store.add_step_result(owner, sid, step=steps_to_tick[0], text=result_text,
                                                      outside=run_taint_seen())
                except plans_store.PlanError as exc:
                    if not applied:
                        msg = str(exc)
                        if msg == plans_store.NO_NOTE_PLAN:
                            msg = plans_store.NO_TICK_PLAN.format(step=steps_to_tick[0])
                        return "update_steps: result invalid", invalid_args(msg)
                    out.append(f"Result not saved: {exc}")
                else:
                    card = res
                    out.append(f"Step {card.pop('result_step')}'s result recorded"
                               + (f" (id {card.pop('result_id')})." if card.get("result_id") else "."))
                    applied.append(f"step {steps_to_tick[0]} result")
        except plans_store.PlanConflict:
            raise
        except Exception as exc:  # store failure: never reported as saved
            logger.exception("update_steps: plan not saved")
            return "update_steps: not saved", {
                "error": f"The plan was not saved ({type(exc).__name__}: {str(exc)[:200]}). Nothing above this "
                         "call changed; try again once, else say so in your answer.", "exit_code": 1}
        output = " ".join(out)
        if len(applied) > 1:
            output = "Applied in this order: " + ", then ".join(applied) + ". " + output
        output += "".join(" " + n for n in notes) + ignored
        result = {"plan_update": {"plan_card": card, "note_only": steps_list is None and done is None},
                  "output": output.strip(), "exit_code": 0}
        if own:
            result["plan_update"]["own"] = True
        if change and card:
            result["plan_change"] = {"plan_id": card["id"], "change_id": change, "session_id": card.get("session_id")}
        total = len((card or {}).get("steps") or [])
        k = sum(1 for s in (card or {}).get("steps") or [] if s.get("done"))
        logger.info("Tool executed: update_steps (%s)", ", ".join(applied))
        return (f"update_steps: {k}/{total} done" if total else "update_steps"), result


_ITEM_KEYS = ("kind", "text", "step", "id", "resolved", "note", "done")
ID_KIND_REFUSED = ("`kind` adds a new item and takes no `id`; that id is an existing item. Correct your own: "
                   "{\"id\": \"...\", \"text\": \"corrected text\"}; close it: {\"id\": \"...\", \"resolved\": true}.")


def _note_ids(plan) -> set:
    ids = {n["id"] for n in (plan or {}).get("notes") or [] if not n.get("removed")}
    ids |= {e["id"] for s in (plan or {}).get("steps") or [] for e in s.get("results") or []}
    return ids


class LogPlanItemTool:
    execute = _scoped(lambda self, content, ctx: self._execute(content, ctx))

    def _execute(self, content, ctx):
        from src.plans import store as plans_store
        from src.tools.execution import run_taint_seen
        parsed = _args(content, "text")
        owner, sid = _ids(ctx)
        ignored = _ignored(parsed, _ITEM_KEYS)
        text = str(parsed.get("text") or parsed.get("note") or "").strip()
        nid = plans_store.plan_ref_id(parsed.get("id"))
        resolved = _flag(parsed.get("resolved") if parsed.get("resolved") is not None else parsed.get("done"))
        target = plans_store.note_target(owner, sid)
        if target is None:
            return "log_plan_item: no plan", invalid_args(plans_store.NO_NOTE_PLAN)
        try:
            if nid:
                if nid not in _note_ids(target):
                    if parsed.get("kind") and text and resolved is None:
                        nid, ignored = "", ignored + " (`id` ignored: a new item takes none.)"
                    else:
                        return "log_plan_item: unknown id", invalid_args(
                            f"No note, result or item with id {nid[:16]}; ids show as id=... in the plan.")
                elif parsed.get("kind"):
                    return "log_plan_item: kind with id", invalid_args(ID_KIND_REFUSED)
            if nid and resolved is not None:
                out = ""
                if text:
                    item = next((n for n in target.get("notes") or [] if n["id"] == nid), None)
                    if item is not None and (item.get("by") or "agent") in ("agent", "helper"):
                        plans_store.edit_note(owner, sid, nid, f"{item['text']}\nResolved: {text}",
                                              outside=run_taint_seen())
                    else:
                        out = " (`text` not added: not your item; log a note without id instead.)"
                card = plans_store.resolve_note(owner, target["id"], nid, done=resolved)
                out = ("Item resolved." if resolved else "Item open again.") + out
                desc = "log_plan_item: " + ("resolve" if resolved else "reopen")
            elif nid:
                if not text:
                    return "log_plan_item: invalid", invalid_args(
                        "With `id`, send `text` (your corrected text) or `resolved` (true closes, false reopens). "
                        + plans_store.ITEM_CALLS)
                card = plans_store.edit_note(owner, sid, nid, text, outside=run_taint_seen())
                out = f"Corrected (id {card.pop('edited')})."
                desc = "log_plan_item: edit"
            else:
                if not text:
                    return "log_plan_item: invalid", invalid_args(
                        "log_plan_item needs `text`. " + plans_store.ITEM_CALLS)
                if resolved is not None:
                    return "log_plan_item: invalid", invalid_args(
                        "`resolved` needs the item's `id` (shown as id=... in the plan). " + plans_store.ITEM_CALLS)
                auth = (ctx or {}).get("request_authority")
                kind = str(parsed.get("kind") or "note").strip().lower()
                card = plans_store.append_note(owner, sid, kind=kind, text=text, step=parsed.get("step"),
                                               run=getattr(auth, "request_id", None), outside=run_taint_seen())
                if "result_step" in card:
                    rid = card.pop("result_id", None)
                    out = (f"Recorded as step {card.pop('result_step')}'s result" + (f" (id {rid})." if rid else ".")
                           + " Next time send a step's result with its tick: update_steps "
                             "{\"step\": N, \"done\": true, \"result\": \"...\"}.")
                else:
                    new_id = card.pop("appended")
                    out = (f"Added a plan note (id {new_id})." if kind == "note"
                           else f"Added {kind} to the plan (id {new_id}); no approval needed.")
                desc = f"log_plan_item: {kind}"
        except plans_store.PlanError as exc:
            return "log_plan_item: invalid", invalid_args(f"{exc} {plans_store.ITEM_CALLS}")
        logger.info("Tool executed: %s", desc)
        return desc, {"plan_update": {"plan_card": card, "note_only": True}, "output": out + ignored, "exit_code": 0}


_ACC_KEYS = ("acceptance", "proposed_acceptance", "correction", "ticks", "reword", "remove",
             "add", "origin", "item", "met", "done", "evidence", "note", "waived", "state", "text")
_TICK_FIELDS = ("met", "done", "evidence", "note", "waived", "state")


def _str_list(value):
    value = _maybe_json(value)
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(x) for x in value if str(x or "").strip()] if isinstance(value, list) else []


def _tick(t):
    """One tick dict as acceptance.set_many reads it (``waived: true`` -> state waived)."""
    t = dict(t)
    if _flag(t.get("waived")):
        t["state"] = "waived"
    return t


def _parts(parsed):
    """Fields (new and old shapes) -> (adds [(texts, origin)], rewords, removes, ticks | None, shape error)."""
    adds = []
    correction = bool(_flag(parsed.get("correction")))
    acc, prop = _str_list(parsed.get("acceptance")), _str_list(parsed.get("proposed_acceptance"))
    old_add = _str_list(parsed.get("add"))
    if old_add:
        origin = str(parsed.get("origin") or "request").strip().lower()
        (prop if origin == "proposed" else acc).extend(old_add)
        correction = correction or origin == "correction"
    if acc:
        adds.append((acc, "correction" if correction else "request"))
    if prop:
        adds.append((prop, "proposed"))
    rewords = _maybe_json(parsed.get("reword"))
    rewords = [rewords] if isinstance(rewords, dict) else (rewords if isinstance(rewords, list) else [])
    remove = parsed.get("remove")
    removes = [] if isinstance(remove, bool) else _str_list(remove)
    ticks = _maybe_json(parsed.get("ticks"))
    ticks = [ticks] if isinstance(ticks, dict) else (ticks if isinstance(ticks, list) and ticks else None)
    item = _maybe_json(parsed.get("item"))
    if item not in (None, "", []):
        items = item if isinstance(item, list) else [item]
        shared = {k: parsed.get(k) for k in _TICK_FIELDS if parsed.get(k) is not None}
        if remove is True or (isinstance(remove, str) and _flag(remove)):
            removes += [str(i) for i in items]
        elif shared:
            ticks = (ticks or []) + [{"item": i, **shared} for i in items]
        elif str(parsed.get("text") or "").strip():
            rewords += [{"item": i, "text": parsed["text"]} for i in items]
    if ticks is not None:
        if not all(isinstance(t, dict) and str(t.get("item") or "").strip() for t in ticks):
            return adds, rewords, removes, None, (
                "Each tick names its point: {\"ticks\": [{\"item\": \"a1b2c\", \"met\": true, \"evidence\": "
                "[\"ev3f9a1\"]}]} (item = the point's id). New points go in {\"acceptance\": [\"...\"]}.")
        ticks = [_tick(t) for t in ticks]
    return adds, rewords, removes, ticks, ""


class UpdateAcceptanceTool:
    execute = _scoped(lambda self, content, ctx: self._execute(content, ctx))

    def _execute(self, content, ctx):
        from src.plans import acceptance
        parsed = _args(content, "acceptance")
        owner, sid = _ids(ctx)
        ignored = _ignored(parsed, _ACC_KEYS)
        adds, rewords, removes, ticks, shape = _parts(parsed)
        if shape:
            return "update_acceptance: invalid", invalid_args(shape)
        if not (adds or rewords or removes or ticks):
            return "update_acceptance: invalid", invalid_args("Nothing to record. " + acceptance.CALLS)
        plan = acceptance.target(owner, sid)
        known = {i["id"] for i in acceptance.items(plan)}
        if adds and known and all(t.strip() in known for texts, _o in adds for t in texts):
            return "update_acceptance: invalid", invalid_args(
                "Those are point ids, not new points. Tick them: {\"ticks\": [{\"item\": \"a1b2c\", \"met\": true, "
                "\"evidence\": [\"ev3f9a1\"]}]}; add a new point with its text: {\"acceptance\": [\"The chart shows "
                "all 12 months\"]}.")
        parts, failed, card, hard = [], [], None, False
        for texts, origin in adds:
            try:
                card, new = acceptance.add(owner, sid, texts, origin=origin)
                parts.append((f"Points recorded ({', '.join(new)})" if new else "Those points were already there")
                             + (" as proposed by you" if origin == "proposed" and new else "") + ".")
            except acceptance.AcceptanceError as exc:
                failed.append(f"add: {exc}")
        plan = acceptance.target(owner, sid) if (rewords or removes) else plan
        for r in rewords:
            ref = (r or {}).get("item") if isinstance(r, dict) else None
            try:
                if plan is None:
                    raise acceptance.AcceptanceError("No acceptance points in this chat.")
                if not ref or not str((r or {}).get("text") or "").strip():
                    raise acceptance.AcceptanceError("reword takes [{\"item\": \"a1b2c\", \"text\": \"...\"}]")
                card = acceptance.edit(owner, plan["id"], ref, r["text"], by="agent")
                parts.append(f"Point {ref} reworded.")
            except acceptance.AcceptanceError as exc:
                failed.append(f"reword {ref or '?'}: {exc}")
        for ref in removes:
            try:
                if plan is None:
                    raise acceptance.AcceptanceError("No acceptance points in this chat.")
                card = acceptance.remove(owner, plan["id"], ref, by="agent")
                parts.append(f"Point {ref} removed.")
            except acceptance.AcceptanceError as exc:
                failed.append(f"remove {ref}: {exc}")
        if ticks:
            try:
                got, results, notes, hints = acceptance.set_many(owner, sid, ticks)
            except acceptance.AcceptanceError as exc:
                failed.append(f"ticks: {exc}")
            else:
                word = {"met": "met", "failed": "not met", "waived": "waived"}
                done = [f'{r["item"]} {word.get(r["state"], r["state"])}' for r in results if "state" in r]
                bad = [f'{r["item"]} ({r["error"]})' for r in results if "error" in r]
                hard = hard or any("stale" in r.get("error", "") or "not met" in r.get("error", "")
                                   or "ask_user card" in r.get("error", "") for r in results)
                if got is not None:
                    card = got
                    n = acceptance.counts(card)
                    parts.append(f"Recorded: {', '.join(done)} ({n['met']} met"
                                 + (f", {n['waived']} waived" if n["waived"] else "") + f" of {sum(n.values())}).")
                if bad:
                    failed.append("not recorded: " + "; ".join(bad) + ". " + " ".join(hints))
                if notes:
                    parts.append(notes)
        out = " ".join(parts)
        if failed:
            out = (out + " " if out else "") + "Not done: " + " | ".join(f.strip() for f in failed)
        if not parts:
            err = out.strip() + " " + acceptance.CALLS
            logger.info("update_acceptance: nothing recorded")
            return "update_acceptance: refused", ({"error": err, "exit_code": 1} if hard else invalid_args(err))
        if adds:
            out += " The user sees them in the plan panel. Tick each only with evidence ids once checked."
        logger.info("Tool executed: update_acceptance")
        return "update_acceptance", {"plan_update": {"plan_card": card, "note_only": True},
                                     "output": out.strip() + ignored, "exit_code": 0}


_CHECK_KEYS = ("passed", "note", "redo_steps", "reopen_points", "steps", "items", "text")


class ReportPlanCheckTool:
    execute = _scoped(lambda self, content, ctx: self._execute(content, ctx))

    def _execute(self, content, ctx):
        from src.plans import verify as plan_verify
        parsed = _args(content, "note")
        owner, sid = _ids(ctx)
        desc, result = plan_verify.verdict(owner, sid, parsed)
        if not result.get("error"):
            result["output"] = result.get("output", "") + _ignored(parsed, _CHECK_KEYS)
        logger.info("Tool executed: %s", desc)
        return desc, result
