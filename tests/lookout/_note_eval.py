"""Lookout note eval with a scripted Lookout model.

Each scenario runs the real Lookout code (reviews, post-turn review, delivery, still-holds check) twice:
``baseline`` = the old flow (review of a turn only when the next message is saved, so its note reaches the
agent at step 2+; no effect tags, no earlier-note outcomes, no delivery check) and ``new``. The scripted model
is a fixed reader of the prompt: it raises a note only when the prompt shows the problem and, like the prompt
asks, stays quiet when the prompt shows it was settled. It measures what the app gives the model and when the
note lands, not a real model's judgement (scripts/evals/eval_lookout_notes.py prints the table).
"""
from __future__ import annotations

import asyncio
import json
import types
import uuid
from typing import Any, Dict, List

from core.models import ChatMessage as Msg

OWNER = "alice"
KEEP_RUNS = "Before the next test run, check keep_runs in pytest.ini is still 3 (the edit changed that file)."
REPLACE = "Before the next draw_custom, check replace held: the last call made a new Gallery item, not an in-place replace."
REPLACE_AGAIN = "Gallery duplicates likely: before rendering again, confirm the fox render was replaced, not copied."


def _sess(history):
    return types.SimpleNamespace(id="chat-" + uuid.uuid4().hex[:6], history=history, owner=OWNER,
                                 endpoint_url="http://x", model="m", headers={})


def _delta_text(messages: List[Dict[str, Any]]) -> str:
    last = max((i for i, m in enumerate(messages) if m.get("role") == "assistant"), default=0)
    return "\n".join(str(m.get("content") or "") for m in messages[last + 1:])


def scripted_lookout(raised: List[str]):
    """The model stand-in: reads only this check's new messages. Raises KEEP_RUNS when it sees the pytest.ini
    edit, REPLACE when the last visual-tool line shows a new Gallery item, and re-raises its told note unless an
    outcome line shows the assistant settled it (what an unsure model does)."""
    async def call(_sess, _owner, messages):
        text = _delta_text(messages)
        lines = text.split("\n")
        notes = []
        if "pytest.ini" in text and "write_file" in text:
            notes.append({"kind": "check", "text": KEEP_RUNS, "reason": "write_file pytest.ini",
                          "based_on": "write_file pytest.ini", "before": "bash"})
        visual = [ln for ln in lines if "[tool draw_custom" in ln]
        if visual and "[new Gallery item" in visual[-1]:
            notes.append({"kind": "check", "text": REPLACE, "reason": "draw_custom result",
                          "based_on": "last draw_custom call", "before": "draw_custom"})
        told = any(ln.startswith("- L") and "told to the assistant" in ln for ln in lines)
        settled = any(ln.startswith("- L") and "(told at" in ln and "replaced Gallery item" in ln for ln in lines)
        if told and not settled:
            notes.append({"kind": "check", "text": REPLACE_AGAIN, "reason": "earlier note",
                          "based_on": "my earlier note", "before": "draw_custom"})
        raised.extend(n["text"] for n in notes)
        return json.dumps({"view": "v", "notes": "n", "suggestions": notes})
    return call


async def _no_knowledge(*_a, **_k):
    return None


async def _planted(*_a):
    """A fixed first note (both modes start from the same note)."""
    return json.dumps({"view": "v", "notes": "n", "suggestions": [
        {"kind": "check", "text": REPLACE, "reason": "r", "before": "draw_custom"}]})


def _patch_baseline(mp):
    from src.lookout import since as lookout_since
    mp.setattr(lookout_since, "effect_tag", lambda _ev: "")
    mp.setattr(lookout_since, "notes_followup", lambda *_a, **_k: [])


def _tool_turn(user: str, answer: str, events: List[Dict[str, Any]], i: int) -> List[Msg]:
    return [Msg("user", user, metadata={"_db_id": f"u{i}"}),
            Msg("assistant", answer, metadata={"_db_id": f"a{i}", "tool_events": events})]


def _deliver_round(lookout, sess, mp, *, post_turn: bool, raised: List[str], next_user: str) -> Dict[str, Any]:
    """Finish the turn, then the user's next message. -> {"round": step the note reached the agent at, "text"}."""
    call = scripted_lookout(raised)
    if post_turn:
        mp.setattr(lookout, "chat_idle", lambda _sid: True)

        async def go():
            out = lookout.start_post_turn(sess, OWNER, call=call, delay=0)
            if out.get("started"):
                await out["task"]
        asyncio.run(go())
    msgs, _recs = lookout.take_notes_with_records(sess.id, owner=OWNER, sess=sess)
    if msgs:
        return {"round": 1, "text": msgs[0]["content"]}
    sess.history.append(Msg("user", next_user, metadata={"_db_id": "u-next"}))
    mp.setattr(lookout, "chat_idle", lambda _sid: False)
    asyncio.run(lookout.run_review(sess, OWNER, call=call))
    for rnd in (1, 2, 3):
        if rnd == 1:
            continue
        msgs, _recs = lookout.take_interrupts(sess.id, round_num=rnd, owner=OWNER)
        if msgs:
            return {"round": rnd, "text": msgs[0]["content"]}
    return {"round": None, "text": ""}


def _mark_reviewed(lookout, sess):
    lookout.update(sess.id, lambda st: st.update({"seen_users": [lookout._user_key(m)
                                                                 for m in lookout._user_messages(sess)]}))


def scenario_keep_runs(lookout, mp, mode: str) -> Dict[str, Any]:
    """The agent edited pytest.ini; the user's next message runs the tests (step 1 = bash pytest)."""
    raised: List[str] = []
    sess = _sess(_tool_turn("tidy the test config", "Done: pytest.ini updated.",
                            [{"tool": "write_file", "command": json.dumps({"path": "pytest.ini"}), "output": "ok",
                              "exit_code": 0, "round": 1}], 1))
    _mark_reviewed(lookout, sess)
    out = _deliver_round(lookout, sess, mp, post_turn=mode == "new", raised=raised, next_user="run the tests")
    return {"note_round": out["round"], "action_round": 1, "before_action": out["round"] == 1, "raised": raised}


def scenario_replace_missed(lookout, mp, mode: str) -> Dict[str, Any]:
    """visual-tool(from_workspace, replace=X) made a NEW Gallery item; the next turn renders again at step 1."""
    raised: List[str] = []
    ev = {"tool": "draw_custom", "command": json.dumps({"from_workspace": "fox_scene.json", "replace": "487aef86"}),
          "output": "Rendered the scene and saved it to the Gallery.", "exit_code": 0, "round": 1,
          "image_id": "0d48f9a3", "replaced": False}
    sess = _sess(_tool_turn("re-render the fox in place", "Replaced it in place.", [ev], 1))
    _mark_reviewed(lookout, sess)
    out = _deliver_round(lookout, sess, mp, post_turn=mode == "new", raised=raised, next_user="now the sunset version")
    return {"note_round": out["round"], "action_round": 1,
            "before_action": out["round"] == 1, "raised": raised}


def scenario_redundant(lookout, mp, mode: str) -> Dict[str, Any]:
    """Lookout told the agent to pass replace (step 2); the agent's next call replaced in place. The next review
    should raise nothing more about it."""
    raised: List[str] = []
    first = {"tool": "draw_custom", "command": json.dumps({"from_workspace": "fox.json"}),
             "output": "saved it to the Gallery", "exit_code": 0, "round": 1, "image_id": "a1", "replaced": False}
    sess = _sess([Msg("user", "render the fox", metadata={"_db_id": "u1"})])
    _mark_reviewed(lookout, sess)
    mp.setattr(lookout, "chat_idle", lambda _sid: False)

    asyncio.run(lookout.run_review(sess, OWNER, call=_planted, trail={"text": "", "tool_events": [first]}))
    _msgs, recs = lookout.take_interrupts(sess.id, round_num=2, owner=OWNER)
    second = {**first, "command": json.dumps({"from_workspace": "fox.json", "replace": "a1"}),
              "round": 2, "replaced": True}
    sess.history.append(Msg("assistant", "Re-rendered it in place.",
                            metadata={"_db_id": "a1", "tool_events": [first, second], "lookout_notes": recs}))
    sess.history.append(Msg("user", "nice, keep going", metadata={"_db_id": "u2"}))
    mp.setattr(lookout, "chat_idle", lambda _sid: True)
    asyncio.run(lookout.run_review(sess, OWNER, call=scripted_lookout(raised)))
    return {"redundant": len(raised), "raised": raised}


def scenario_stale_note(lookout, mp, mode: str) -> Dict[str, Any]:
    """A note written at step 2 lands at step 4 after the agent already replaced the item at step 3."""
    from src.lookout import holds as lookout_holds
    ev = {"tool": "draw_custom", "command": json.dumps({"from_workspace": "fox.json"}), "output": "saved",
          "exit_code": 0, "round": 1, "image_id": "a1", "replaced": False}
    sess = _sess([Msg("user", "render the fox", metadata={"_db_id": "u1"})])
    _mark_reviewed(lookout, sess)
    mp.setattr(lookout, "chat_idle", lambda _sid: False)
    asyncio.run(lookout.run_review(sess, OWNER, call=_planted,
                                   trail={"text": "", "tool_events": [ev, {**ev, "round": 2}]}))
    card = lookout.load(sess.id)["suggestions"][0]
    events = [ev, {**ev, "round": 2}, {**ev, "round": 3, "replaced": True}]
    if mode == "new":
        async def verdict(*_a):
            return json.dumps({"notes": [{"id": card["id"], "status": "done", "why": "step 3 replaced a1 in place"}]})
        asyncio.run(lookout_holds.check_pending(sess.id, sess=sess, owner=OWNER, tool_events=events, call=verdict))
    msgs, _ = lookout.take_interrupts(sess.id, round_num=4, owner=OWNER)
    body = msgs[0]["content"] if msgs else ""
    return {"delivered": bool(msgs), "annotated": lookout_holds.CHECK_PREFIX in body, "kept_text": REPLACE in body}


SCENARIOS = {"keep_runs": scenario_keep_runs, "replace_missed": scenario_replace_missed,
             "redundant": scenario_redundant, "stale_note": scenario_stale_note}


def run(mp, tmp_path) -> Dict[str, Dict[str, Any]]:
    """All scenarios in both modes -> {scenario: {"baseline": result, "new": result}}."""
    from src import constants
    from src.lookout import core as lookout, since as lookout_since
    from tests.helpers.settings_override import override
    out: Dict[str, Dict[str, Any]] = {}
    for name, fn in SCENARIOS.items():
        out[name] = {}
        for mode in ("baseline", "new"):
            mp.setattr(lookout, "LOOKOUT_DIR", str(tmp_path / f"{name}-{mode}"))
            mp.setattr(constants, "LOOKOUT_DIR", str(tmp_path / f"{name}-{mode}"))
            mp.setattr(constants, "LOOKOUT_LOG_FILE", str(tmp_path / f"{name}-{mode}" / "log.json"))
            mp.setattr(lookout, "_MANAGERS", {})
            mp.setattr(lookout, "_FIRST", {})
            mp.setattr(lookout, "_POST_TURN", {})
            mp.setattr(lookout, "_vectors", lambda _t: None)
            mp.setattr(lookout, "_knowledge", _no_knowledge)
            mp.setattr(lookout_since, "plan_lines", lambda _o, _s: [])
            override(mp, {"lookout_mode": "on", "lookout_every": 1, "lookout_tell_agent": "on",
                          "lookout_interrupt": "all", "lookout_first_answer": "off"})
            if mode == "baseline":
                _patch_baseline(mp)
            out[name][mode] = fn(lookout, mp, mode)
            if mode == "baseline":
                mp.undo()
    return out


def summary(results: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    timing = ("keep_runs", "replace_missed")
    return {mode: {"notes_before_action": sum(1 for s in timing if results[s][mode]["before_action"]),
                   "timing_cases": len(timing),
                   "redundant_notes": int(results["redundant"][mode]["redundant"]),
                   "stale_note_annotated": int(results["stale_note"][mode]["annotated"]),
                   "stale_note_delivered": int(results["stale_note"][mode]["delivered"])}
            for mode in ("baseline", "new")}
