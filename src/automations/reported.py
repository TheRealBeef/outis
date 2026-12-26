"""No repeats.

Per automation (``Automation.no_repeats``): the items its runs reported, keyed by the stable id a tool gave
(email message-id, link URL, task id, entity id). The run names them itself: ``send_user`` ``items``
[{key, title}] (explicit, never parsed from prose). A finished real run whose messages reached the user adds
them to ``Automation.reported_items`` (newest last, at most ``AUTOMATION_REPORTED_MAX``, oldest dropped);
each run gets the list plus the rule "report only new or changed items". Dry runs read it, never write it.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

RULE = ("No repeats is on for this automation: report only items that are new or changed since they were last "
        "reported (the list of already reported items follows; nothing listed = nothing reported yet). A changed "
        "item may be reported again; say what changed. Every send_user call that reports items lists them in "
        "`items` [{key, title}]: key = the item's stable id exactly as a tool gave it (email message-id, link URL, "
        "task id, entity id), title = a few words.")


class ItemsError(ValueError):
    pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def normalise_items(raw: Any) -> List[Dict[str, str]]:
    """send_user ``items`` -> [{key, title}] (a bare string is a key). Raises ItemsError."""
    from src.constants import (AUTOMATION_REPORTED_KEY_CHARS, AUTOMATION_REPORTED_PER_MESSAGE,
                               AUTOMATION_REPORTED_TITLE_CHARS)
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        raise ItemsError("items must be a list of {key, title}")
    if len(raw) > AUTOMATION_REPORTED_PER_MESSAGE:
        raise ItemsError(f"items holds at most {AUTOMATION_REPORTED_PER_MESSAGE} entries per message")
    out: List[Dict[str, str]] = []
    seen = set()
    for entry in raw:
        if isinstance(entry, str):
            entry = {"key": entry}
        if not isinstance(entry, dict):
            raise ItemsError("each item is {key, title}")
        key = str(entry.get("key") or "").strip()
        if not key:
            raise ItemsError("each item needs a key (the stable id a tool gave)")
        if len(key) > AUTOMATION_REPORTED_KEY_CHARS:
            raise ItemsError(f"item key is longer than {AUTOMATION_REPORTED_KEY_CHARS} characters")
        if key in seen:
            continue
        seen.add(key)
        out.append({"key": key, "title": _clean(entry.get("title"), AUTOMATION_REPORTED_TITLE_CHARS)})
    return out


def enabled(automation) -> bool:
    return bool(getattr(automation, "no_repeats", None)) and (getattr(automation, "automation_type", None)
                                                              or "llm") == "llm"


def _parse(raw) -> List[Dict[str, str]]:
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [e for e in value if isinstance(e, dict) and e.get("key")] if isinstance(value, list) else []


def load(automation) -> List[Dict[str, str]]:
    """Stored memory [{key, title, at}], oldest first."""
    return _parse(getattr(automation, "reported_items", None))


def load_by_id(automation_id) -> List[Dict[str, str]]:
    """Memory read in its own session (callers off the run's session / thread)."""
    if not automation_id:
        return []
    from core.database import Automation, SessionLocal
    with SessionLocal() as db:
        row = db.query(Automation.reported_items).filter(Automation.id == automation_id).first()
    return _parse(row[0] if row else None)


def count(automation) -> int:
    return len(load(automation))


def items_of(run_info: Optional[dict]) -> List[Dict[str, str]]:
    """Items of the run's messages that reached the user (a held message never published does not count)."""
    out: List[Dict[str, str]] = []
    for m in (run_info or {}).get("messages") or []:
        if isinstance(m, dict) and not m.get("withheld"):
            out += [i for i in m.get("items") or [] if isinstance(i, dict) and i.get("key")]
    return out


def remember(automation, run_info: Optional[dict]) -> int:
    """Add the run's reported items (re-reported keys move to newest); caller commits. Items added."""
    from src.constants import AUTOMATION_REPORTED_MAX
    if not enabled(automation) or (run_info or {}).get("dry_run"):
        return 0
    fresh = items_of(run_info)
    if not fresh:
        return 0
    at = _now_iso()
    keys = {i["key"] for i in fresh}
    kept = [e for e in load(automation) if e.get("key") not in keys]
    kept += [{"key": i["key"], "title": i.get("title") or "", "at": at} for i in fresh]
    automation.reported_items = json.dumps(kept[-AUTOMATION_REPORTED_MAX:], ensure_ascii=False)
    return len(fresh)


def forget(automation) -> int:
    """Clear the memory; how many items it held. Caller commits."""
    n = count(automation)
    automation.reported_items = None
    return n


def context_messages(automation) -> List[dict]:
    """Run context: the rule (trusted) + the reported list (untrusted: titles come from outside content)."""
    if not enabled(automation):
        return []
    from src.trust.prompt_security import untrusted_context_message
    rows = load_by_id(getattr(automation, "id", None))
    lines = [f"- {e['key']} | {e.get('title') or '-'} | {str(e.get('at') or '')[:10]}" for e in rows]
    body = ("Already reported (oldest first; key | title | date):\n" + "\n".join(lines)) if lines \
        else "Nothing reported yet."
    return [{"role": "user", "content": RULE},
            untrusted_context_message("automation reported items", body, arm_tool_gate=False)]


def current_keys() -> set:
    """Reported keys of the running automation with no repeats on (empty outside a run)."""
    try:
        from src.automations.scheduler import current_automation_run
        run = current_automation_run()
        if not run:
            return set()
        from core.database import Automation, SessionLocal
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == run["automation_id"]).first()
            if automation is None or not enabled(automation):
                return set()
        return {e["key"] for e in load_by_id(run["automation_id"])}
    except Exception:
        logger.debug("reported keys not read", exc_info=True)
        return set()
