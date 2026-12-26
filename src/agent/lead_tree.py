"""Where each worker shows in the lead plan. Pure.

One rule for web, Android and the lead chat's plan rail: every worker appears once in full. Linked to one
step: under it. Several: under the first in plan order, a "covers" chip, and a pointer line on each other
linked step. None, or every linked step removed: "Other work" after the plan, in start order.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

LIVE = ("queued", "running", "blocked")


def step_state(done: bool, states: List[str]) -> str:
    """todo | running | blocked | checking | done of a step from its linked workers' states (ticked wins)."""
    if done:
        return "done"
    if "blocked" in states:
        return "blocked"
    if "running" in states:
        return "running"
    if any(s in LIVE for s in states):
        return "todo"
    if "checking" in states:
        return "checking"
    if any(s in ("failed", "stopped") for s in states) and "done" not in states:
        return "blocked"
    return "todo"


def worker_look(status: str) -> str:
    """Plain-state key of a worker (LEAD_STATE_WORDS): blocked = its turn ended on a card for the user."""
    return "needs_you" if status == "blocked" else (status or "todo")


def step_look(done: bool, states: List[str]) -> str:
    """Plain-state key of a step: blocked splits into needs_you (a worker waits on the user's card) and
    stuck (every worker ended without a result: the lead's turn); queued only = waiting to start."""
    st = step_state(done, states)
    if st == "blocked":
        return "needs_you" if "blocked" in states else "stuck"
    if st == "todo" and "queued" in states:
        return "queued"
    return st


def span_text(numbers: List[int]) -> str:
    """[3, 4, 5, 7] -> "3–5, 7"."""
    out, run = [], []
    for n in sorted(set(numbers)):
        if run and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            out.append(f"{run[0]}–{run[-1]}" if len(run) > 1 else str(run[0]))
        run = [n]
    if run:
        out.append(f"{run[0]}–{run[-1]}" if len(run) > 1 else str(run[0]))
    return ", ".join(out)


def letter(k: int) -> str:
    """0 -> a, 25 -> z, 26 -> aa."""
    s = ""
    k += 1
    while k:
        k, r = divmod(k - 1, 26)
        s = chr(97 + r) + s
    return s


def place(steps: List[Dict[str, Any]], workers: List[Dict[str, Any]],
          subplans: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """``{"steps": [...], "other": [...]}``.

    ``steps``: plan steps in order (``id``, ``done``, any other keys kept). ``workers``: start order not
    required (sorted by ``number``); each with ``id``, ``number``, ``label``, ``status``, ``step_ids``,
    ``session_id``. ``subplans``: worker chat id -> its plan view (attached as ``subplan``). Each step gets
    ``n``, ``state``, ``look`` (plain-state key), ``workers`` (full entries: ``slot`` "2a", ``steps``
    numbers, ``covers`` "3–5" when several) and ``pointers`` (``{id, label, under}``); ``other`` = unplaced
    workers."""
    subplans = subplans or {}
    index = {str(s.get("id") or ""): i for i, s in enumerate(steps) if s.get("id")}
    out_steps = [{**s, "n": i + 1, "workers": [], "pointers": []} for i, s in enumerate(steps)]
    states: List[List[str]] = [[] for _ in steps]
    other = []
    for w in sorted(workers, key=lambda x: int(x.get("number") or 0)):
        linked = [str(x) for x in (w.get("step_ids") or [])]
        at = sorted({index[x] for x in linked if x in index})
        entry = {**w, "steps": [i + 1 for i in at], "subplan": subplans.get(w.get("session_id") or ""),
                 "look": worker_look(str(w.get("status") or ""))}
        if not at:
            entry.update(slot="", covers="", removed=bool(linked))
            other.append(entry)
            continue
        for i in at:
            states[i].append(str(w.get("status") or ""))
        first = out_steps[at[0]]
        entry.update(slot=f"{at[0] + 1}{letter(len(first['workers']))}",
                     covers=span_text(entry["steps"]) if len(at) > 1 else "", removed=False)
        first["workers"].append(entry)
        for i in at[1:]:
            out_steps[i]["pointers"].append({"id": w.get("id"), "label": w.get("label") or "", "under": at[0] + 1,
                                             "session_id": w.get("session_id") or ""})
    for i, s in enumerate(out_steps):
        s["state"] = step_state(bool(s.get("done")), states[i])
        s["look"] = step_look(bool(s.get("done")), states[i])
    return {"steps": out_steps, "other": other}
