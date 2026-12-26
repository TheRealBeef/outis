"""built-in "Answer checks: Second pass" (action ``second_pass``), an overnight automation. The day's
automation runs whose answer check ran (``details.quality.self_check``, a Utility-model verdict pass / miss)
are checked again by the Main model with the same instructions, prompt and draft
(``output_quality.self_check_prompt``); the result lists only the runs where the two verdicts differ.
Nothing is changed or re-sent: it is a report. Picked because the answer check is the one small-model output
with a clear yes / no to compare; memory extraction has no verdict to disagree with. Runs since the last
pass (at most ``OVERNIGHT_SECOND_PASS_HOURS`` back, ``OVERNIGHT_SECOND_PASS_MAX_RUNS``); the mark moves
after each run checked, so a stopped pass continues.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from src import constants as C
from core.database import utcnow_naive
from src.overnight import store

logger = logging.getLogger(__name__)


def _since(owner: Optional[str]) -> datetime:
    floor = utcnow_naive() - timedelta(hours=C.OVERNIGHT_SECOND_PASS_HOURS)
    mark = store.read(lambda data: store.owner_state(data, owner).get("second_pass_since"))
    try:
        got = datetime.fromisoformat(str(mark).replace("Z", "")) if mark else None
    except ValueError:
        got = None
    return max(floor, got) if got else floor


def _set_since(owner: Optional[str], when: datetime) -> None:
    store.update(lambda data: store.owner_state(data, owner).__setitem__(
        "second_pass_since", when.isoformat()))


def candidates(owner: Optional[str]) -> List[Dict[str, Any]]:
    """[{run_id, automation_id, name, prompt, draft, verdict, finished}] oldest first."""
    from core.database import Automation, AutomationRun, SessionLocal
    since = _since(owner)
    out = []
    with SessionLocal() as db:
        q = (db.query(AutomationRun, Automation).join(Automation, Automation.id == AutomationRun.automation_id)
             .filter(AutomationRun.finished_at.isnot(None), AutomationRun.finished_at > since,
                     AutomationRun.details.isnot(None)))
        q = q.filter(Automation.owner == owner) if owner else q.filter(Automation.owner.is_(None))
        for run, auto in q.order_by(AutomationRun.finished_at.asc()).all():
            if getattr(run, "dry_run", None):
                continue
            try:
                quality = (json.loads(run.details or "{}") or {}).get("quality") or {}
            except ValueError:
                continue
            check = quality.get("self_check") or {}
            if check.get("verdict") not in ("pass", "miss") or check.get("failed") or not (run.result or "").strip():
                continue
            out.append({"run_id": run.id, "automation_id": auto.id, "name": auto.name or auto.id,
                        "prompt": auto.prompt or "", "draft": run.result or "", "verdict": check["verdict"],
                        "reason": check.get("reason") or "", "finished": run.finished_at})
            if len(out) >= C.OVERNIGHT_SECOND_PASS_MAX_RUNS:
                break
    return out


async def recheck(item: Dict[str, Any], owner: Optional[str]) -> Optional[Dict[str, Any]]:
    """Main-model verdict {verdict, reason}, or None when it gave none."""
    from types import SimpleNamespace
    from src.automations import output_quality as oq
    from src.models.side_call import role_call
    nonce = secrets.token_hex(6)
    msgs = [{"role": "system", "content": oq.SELF_CHECK_SYSTEM_PROMPT},
            {"role": "user", "content": oq.self_check_prompt(SimpleNamespace(prompt=item["prompt"]), item["draft"], nonce)}]
    call = role_call("main", owner, background=True, timeout=C.OVERNIGHT_SECOND_PASS_TIMEOUT_SECONDS)
    from src.models.llm_core import helper_max_tokens
    reply = await call(msgs, helper_max_tokens(C.AUTOMATION_SELF_CHECK_ANSWER_TOKENS))
    return oq.parse_self_check(reply)


async def run(owner: Optional[str], *, progress=None) -> Dict[str, Any]:
    """{"status": none | done, "text", "checked", "disagree": [...]}."""
    items = await asyncio.to_thread(candidates, owner)
    if not items:
        return {"status": "none", "text": "No answer checks to look at again.", "checked": 0, "disagree": []}
    disagree, checked, failed = [], 0, 0
    for n, item in enumerate(items):
        try:
            got = await recheck(item, owner)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Second pass on run %s failed: %s", item["run_id"], exc)
            got = None
        if got is None:
            failed += 1
        else:
            checked += 1
            if got["verdict"] != item["verdict"]:
                disagree.append({"run_id": item["run_id"], "automation": item["name"], "small": item["verdict"],
                                 "small_reason": item["reason"], "main": got["verdict"],
                                 "main_reason": got.get("reason") or ""})
        await asyncio.to_thread(_set_since, owner, item["finished"])
        if progress:
            progress(f"Run {n + 1} of {len(items)}: {item['name']}")
    lines = [f"Second pass: {checked} answer check(s) looked at again by the Main model; "
             f"{len(disagree)} disagree." + (f" {failed} gave no verdict." if failed else "")]
    for d in disagree:
        lines.append(f"- {d['automation']} (run {d['run_id']}): Utility said {d['small']} "
                     f"({d['small_reason'] or 'no reason'}); Main says {d['main']} ({d['main_reason'] or 'no reason'}).")
    return {"status": "done", "text": "\n".join(lines), "checked": checked, "disagree": disagree}
