"""read-only scheduled-automation facts. Cached; GET /api/automations polls."""

from __future__ import annotations

import json
import logging
import re
import secrets
from typing import Any, Dict, List, Optional

from core.lru import LRU

logger = logging.getLogger(__name__)

_PERMS_CACHE = LRU(256)


def latest_runs(db, automation_ids) -> dict:
    """{automation_id: latest AutomationRun} in one query."""
    if not automation_ids:
        return {}
    from sqlalchemy import func
    from core.database import AutomationRun
    latest = (db.query(AutomationRun.automation_id, func.max(AutomationRun.started_at).label("ts"))
              .filter(AutomationRun.automation_id.in_(list(automation_ids)),
                      AutomationRun.dry_run.isnot(True))
              .group_by(AutomationRun.automation_id).subquery())
    rows = (db.query(AutomationRun).join(latest, (AutomationRun.automation_id == latest.c.automation_id)
                                   & (AutomationRun.started_at == latest.c.ts)).all())
    return {r.automation_id: r for r in rows}


def _mcp_manager():
    try:
        from src.tools.utils import get_mcp_manager
        return get_mcp_manager()
    except Exception:
        return None


def mcp_server_name(server_id: str) -> str:
    mgr = _mcp_manager()
    try:
        if mgr is not None:
            conn = (getattr(mgr, "_connections", {}) or {}).get(server_id) or {}
            cfg = (getattr(mgr, "_connect_configs", {}) or {}).get(server_id) or {}
            return str(conn.get("name") or cfg.get("name") or server_id)
    except Exception:
        pass
    return server_id


def mcp_state_key() -> tuple:
    """Connection state that changes restored authority resolution."""
    mgr = _mcp_manager()
    try:
        conns = getattr(mgr, "_connections", {}) or {} if mgr is not None else {}
        return tuple(sorted((str(sid), str(c.get("status")), str(c.get("name")))
                            for sid, c in conns.items() if isinstance(c, dict)))
    except Exception:
        return ()


def integration_names() -> dict:
    """{integration id: display name}; one file load."""
    try:
        from src.integrations.store import load_integrations
        return {str(i.get("id")): str(i.get("name") or i.get("preset") or i.get("id"))
                for i in load_integrations() if i.get("id")}
    except Exception:
        return {}


class LazyIntegrationNames(dict):
    """Lazy integration_names(), reused per request."""

    def __init__(self):
        super().__init__()
        self._loaded = False

    def get(self, key, default=None):
        if not self._loaded:
            self.update(integration_names())
            self._loaded = True
        return super().get(key, default)


def _unattended_entries() -> dict:
    try:
        from src.automations.scheduler import unattended_tool_entries
        return unattended_tool_entries()
    except Exception:
        return {}


def automation_permissions(t, unattended: dict | None = None, integrations: dict | None = None) -> dict:
    """Sealed authority's permissions (display only).

    {tools, backends, unattended_tools, review_tools}.
    """
    key = (getattr(t, "request_authority_json", None), getattr(t, "prompt", None), getattr(t, "automation_type", None),
           getattr(t, "action", None), getattr(t, "owner", None), getattr(t, "tool_families", None),
           mcp_state_key())
    cached = _PERMS_CACHE.get(key)
    if cached is not None:
        out = {k: list(v) if isinstance(v, list) else v for k, v in cached.items()}
    else:
        out = _compute_permissions(t, integrations)
        _PERMS_CACHE.put(key, out)
        out = {k: list(v) if isinstance(v, list) else v for k, v in out.items()}
    if unattended is None:
        unattended = _unattended_entries()
    granted = set(out["tools"])
    out["unattended_tools"] = sorted(e for e, names in (unattended or {}).items() if set(names) & granted)
    if not out.get("review_tools"):
        out.pop("review_tools", None)
    if not out.get("legacy_identity_warning"):
        out.pop("legacy_identity_warning", None)
    offer = _run_offer(t)
    if offer is not None:
        out["run_offer"] = sorted(offer)
    return out


def _run_offer(t):
    """run_offer as run computes it; None for unpinned / non-llm."""
    if (getattr(t, "automation_type", None) or "llm") != "llm":
        return None
    try:
        from src.tools.runtime.authority import restore_automation_authority, with_run_tool
        from src.automations.tool_families import _disabled_tools, run_offer, automation_families
        if automation_families(t) is None:
            return None
        auth = restore_automation_authority(getattr(t, "request_authority_json", None), t.prompt, t.automation_type,
                                      t.action, owner=t.owner, quiet=True)
        for tool in ("set_delivery", "send_user", "continue_later"):
            auth = with_run_tool(auth, tool)
        return run_offer(t, auth, _disabled_tools())
    except Exception:
        logger.debug("run offer unavailable", exc_info=True)
        return None


def clear_permission_cache() -> None:
    _PERMS_CACHE.clear()


def _compute_permissions(t, integrations: dict | None) -> dict:
    out = {"tools": [], "backends": [], "review_tools": [], "legacy_identity_warning": []}
    try:
        from src.tools.runtime.authority import restore_automation_authority
        from src.tools.runtime.resources import ExternalResource
        auth = restore_automation_authority(getattr(t, "request_authority_json", None), t.prompt, t.automation_type,
                                      t.action, owner=t.owner, quiet=True)
    except Exception:
        return out
    review = set(getattr(auth, "review_tools", ()) or ())
    tools = sorted({g.tool for g in auth.grants} - set(auth.denied) - review)
    out["tools"] = tools
    out["review_tools"] = sorted(r for r in review if ":" not in r and "@" not in r)
    try:
        from src.tools.runtime.remote_resources import unfingerprinted_backends
        out["legacy_identity_warning"] = unfingerprinted_backends(auth.backend_resources or ())
    except Exception:
        out["legacy_identity_warning"] = []
    names = integrations if integrations is not None else None
    backends = []
    for r in auth.backend_resources or ():
        if isinstance(r, ExternalResource):
            if r.namespace == "mcp":
                if r.server_id != "email" and not any(x.startswith(f"mcp__{r.server_id}__") for x in tools):
                    continue
                backends.append(f"MCP: {mcp_server_name(r.server_id)}")
            elif r.namespace == "integration":
                if names is None:
                    names = integration_names()
                if f"api_call@{r.server_id}" in review or "api_call" in review:
                    continue
                backends.append(f"Integration: {names.get(r.server_id, r.server_id)}")
            else:
                backends.append(f"{r.namespace}: {r.server_id}")
    for tool in tools:
        if tool.startswith("mcp__") and tool.count("__") >= 2:
            backends.append(f"MCP: {mcp_server_name(tool.split('__')[1])}")
    out["backends"] = sorted(set(backends))
    return out


def json_list(text) -> list:
    if not text:
        return []
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _loads_list(raw) -> list:
    try:
        value = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _lessons_now() -> str:
    from core.database import utcnow_naive
    from core.timefmt import iso_utc
    return iso_utc(utcnow_naive())


def lesson_key(text) -> str:
    """Lesson compared case- and space-blind."""
    return re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".").casefold()


def parse_lessons(raw) -> List[Dict[str, Any]]:
    """Stored lessons: [{id, text, at?, run_id?}]."""
    value = _loads_list(raw) if isinstance(raw, str) else (raw or [])
    out = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, str):
            item = {"text": item}
        if isinstance(item, dict) and str(item.get("text") or "").strip():
            out.append({"id": str(item.get("id") or _lesson_id()), "text": str(item["text"]).strip(),
                        **({"at": item["at"]} if item.get("at") else {}),
                        **({"run_id": str(item["run_id"])} if item.get("run_id") else {})})
    return out


def _lesson_id() -> str:
    return "l_" + secrets.token_hex(4)


def normalise_lessons(value, existing=None) -> Optional[str]:
    """API / tool list (strings or {id?, text}) -> stored JSON (None = no lessons). ValueError when wrong.
    Items keep their id, date and run when their id (or text) matches a stored one."""
    from src.constants import AUTOMATION_LESSON_MAX_CHARS, AUTOMATION_LESSONS_MAX
    if value in (None, "", []):
        return None
    if not isinstance(value, list):
        raise ValueError("lessons must be a list of short lines")
    old = parse_lessons(existing)
    by_id = {o["id"]: o for o in old}
    by_text = {lesson_key(o["text"]): o for o in old}
    out, seen = [], set()
    for item in value:
        text = item.get("text") if isinstance(item, dict) else item
        if not isinstance(text, str) or not text.strip():
            raise ValueError("each lesson needs text")
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > AUTOMATION_LESSON_MAX_CHARS:
            raise ValueError(f"a lesson is at most {AUTOMATION_LESSON_MAX_CHARS} characters")
        if lesson_key(text) in seen:
            continue
        seen.add(lesson_key(text))
        base = by_id.get(str(item.get("id") or "")) if isinstance(item, dict) else None
        base = base or by_text.get(lesson_key(text)) or {}
        out.append({"id": base.get("id") or _lesson_id(), "text": text,
                    **({"at": base["at"]} if base.get("at") else {"at": _lessons_now()}),
                    **({"run_id": base["run_id"]} if base.get("run_id") else {})})
    if len(out) > AUTOMATION_LESSONS_MAX:
        raise ValueError(f"at most {AUTOMATION_LESSONS_MAX} lessons")
    return json.dumps(out, ensure_ascii=False) if out else None


AUTOMATION_NAME_MAX = 200
AUTOMATION_PROMPT_MAX = 16000
AUTOMATION_TEXT_MAX = 300
AUTOMATION_TOOL_NAMES_MAX = 64
OUTSIDE_TOOLS_MODES = ("review", "refuse")
from src.constants import AUTOMATION_EVENTS  # noqa: E402,F401


def check_text(field: str, value, limit: int = AUTOMATION_TEXT_MAX, *, allow_none: bool = True):
    """``value`` as str or None; ValueError if bad."""
    if value is None:
        if allow_none:
            return None
        raise ValueError(f"{field} is required")
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    if len(value) > limit:
        raise ValueError(f"{field} is too long ({len(value)} characters; at most {limit})")
    return value


def check_basic_fields(values: dict) -> None:
    """Type / length checks for create/edit string fields."""
    caps = {"name": AUTOMATION_NAME_MAX, "prompt": AUTOMATION_PROMPT_MAX}
    for field, value in values.items():
        if value is None:
            continue
        check_text(field, value, caps.get(field, AUTOMATION_TEXT_MAX))
    event = values.get("trigger_event")
    if event not in (None, "") and event not in AUTOMATION_EVENTS:
        raise ValueError(f"Unknown trigger event {event!r}. Events: {', '.join(AUTOMATION_EVENTS)}")
    action = values.get("action")
    if action not in (None, ""):
        known = known_action_names()
        if known and action not in known:
            import difflib
            close = difflib.get_close_matches(str(action), sorted(known), n=3)
            hint = f" Did you mean {', '.join(close)}?" if close else ""
            raise ValueError(f"Unknown built-in action {action!r}.{hint}")


def known_action_names() -> set:
    """Built-in action names an automation may use (dispatch table, admin actions)."""
    known = set()
    try:
        from src.automations.builtin_actions import BUILTIN_ACTION_INFO, BUILTIN_ACTIONS
        known |= set(BUILTIN_ACTION_INFO) | set(BUILTIN_ACTIONS)
    except Exception:
        pass
    try:
        from src.automations.action_policy import ADMIN_ONLY_AUTOMATION_ACTIONS
        known |= set(ADMIN_ONLY_AUTOMATION_ACTIONS)
    except Exception:
        pass
    return known


def catalog_tool_names() -> set:
    """Every tool an automation can be given (all family tools)."""
    try:
        from src.automations.tool_families import family_catalog
        return {t for f in family_catalog() for t in (f.get("tools") or ())}
    except Exception:
        return set()


def families_for_tools(names) -> list:
    """Family ids covering ``names``, read-only families preferred."""
    try:
        from src.automations.tool_families import family_catalog
        catalog = family_catalog()
    except Exception:
        return []
    out = []
    for name in names or ():
        fam = next((f["id"] for f in catalog if name in (f.get("tools") or ())), None)
        if fam and fam not in out:
            out.append(fam)
    return out


def validate_tool_names(values, families=None):
    """Exact tool names for an automation, None to clear. ValueError on unknown names."""
    if values is None:
        return None
    if isinstance(values, str):
        import re as _re
        values = [v for v in _re.split(r"[,\s]+", values) if v]
    if not isinstance(values, (list, tuple)) or not all(isinstance(v, str) for v in values):
        raise ValueError("tool_names must be a list of tool names, e.g. [\"web_search\", \"web_fetch\"]")
    if len(values) > AUTOMATION_TOOL_NAMES_MAX:
        raise ValueError(f"tool_names lists too many tools (at most {AUTOMATION_TOOL_NAMES_MAX})")
    names = []
    for v in values:
        v = v.strip()
        if v and v not in names:
            names.append(v)
    known = catalog_tool_names()
    unknown = [n for n in names if n not in known]
    if unknown and known:
        import difflib
        from src.constants import TOOL_RETIRED
        retired = [n for n in unknown if n in TOOL_RETIRED]
        if retired:
            raise ValueError(" ".join(f"{n} was removed. {TOOL_RETIRED[n]}" for n in retired))
        parts = []
        for n in unknown:
            close = difflib.get_close_matches(n, sorted(known), n=3, cutoff=0.5)
            parts.append(f"{n!r}" + (f" (did you mean {', '.join(close)}?)" if close else ""))
        raise ValueError("Unknown tools: " + "; ".join(parts)
                         + ". See GET /api/automations/meta/tool-families for the tools of each family.")
    if families is not None:
        try:
            from src.automations.tool_families import tools_for_families
            allowed = tools_for_families(families)
        except Exception:
            allowed = None
        if allowed is not None:
            outside = [n for n in names if n not in allowed]
            if outside:
                extra = families_for_tools(outside)
                raise ValueError(f"{', '.join(outside)} {'is' if len(outside) == 1 else 'are'} not in the selected "
                                 f"tool families; add {', '.join(extra) or 'the matching family'} or drop "
                                 f"{'it' if len(outside) == 1 else 'them'}.")
    return names or None


def validate_outside_tools(value):
    if value is None:
        return None
    if not isinstance(value, str) or value.strip().lower() not in OUTSIDE_TOOLS_MODES:
        raise ValueError("outside_tools must be \"review\" (ask the reviewer / you) or \"refuse\" (block them)")
    return value.strip().lower()


def event_filter_fits(value, trigger_event, expect=None) -> bool:
    """Every condition names a field ``trigger_event``'s payload has (event_missing: the watched one)?"""
    from src.automations.triggers import filter_fits
    return filter_fits(value, trigger_event, expect)


def describe_event_filter(value, trigger_event=None, expect=None) -> str:
    """One reply line for a filter ("" for none)."""
    from src.automations.triggers import describe_filter
    return describe_filter(value, trigger_event, expect)


def validate_event_filter(value, trigger_type=None, trigger_event=None, expect=None):
    """JSON text of the structured event filter, or None (empty / cleared)."""
    from src.automations.triggers import normalise_filter
    if (trigger_type or "schedule") != "event":
        empty = value in (None, "", {}) or (isinstance(value, dict) and not value.get("conditions"))
        if empty:
            return None
        raise ValueError("event_filter works only with event triggers")
    out = normalise_filter(value, trigger_event, expect)
    return json.dumps(out, ensure_ascii=False) if out else None


def validate_trigger_expect(value, trigger_type=None, trigger_event=None):
    """JSON text of the event_missing expectation, or None for other triggers."""
    from src.automations.triggers import normalise_expect
    out = normalise_expect(value, trigger_type, trigger_event)
    return json.dumps(out) if out else None


def validate_trigger_folder(value, trigger_type=None, trigger_event=None, owner=None, create=True):
    """JSON text of the folder watch config (file_added / file_changed), or None.
    ``create``: make missing workspace folders (False for a dry run)."""
    from src.automations.folder_watch import normalise
    out = normalise(value, trigger_type, trigger_event, owner, create=create)
    return json.dumps(out, ensure_ascii=False) if out else None


def validate_trigger_window(value, trigger_type=None):
    """JSON text of the event / webhook time window, or None."""
    from src.automations.triggers import normalise_window
    out = normalise_window(value, trigger_type)
    return json.dumps(out) if out else None


def validate_run_mode(args, trigger_type=None) -> dict:
    """Checked ``run_mode`` / ``trigger_batch`` (JSON) from create / edit args; ValueError."""
    from src.automations.run_modes import normalise_batch, normalise_run_mode
    return {"run_mode": normalise_run_mode(args.get("run_mode"), trigger_type),
            "trigger_batch": normalise_batch(args.get("trigger_batch"), trigger_type)}


def stored_run_input(run) -> list:
    """The trigger items a run kept (for Run again with this input)."""
    from src.automations.run_modes import run_input
    return run_input(getattr(run, "trigger_input", None))


def describe_trigger_extras(offset, trigger_event, window, expect=None) -> list:
    """Reply lines for a calendar offset, an expectation and a time window."""
    from src.automations.triggers import describe_expect, describe_offset, describe_window
    return [t for t in (describe_offset(offset, trigger_event), describe_expect(expect), describe_window(window)) if t]


def describe_overlap(automation_or_plan) -> list:
    """"Batching / overlap: ..." line for event / webhook triggers (automation or plan dict)."""
    from types import SimpleNamespace
    from src.automations.run_modes import TRIGGER_KINDS, describe, describe_batch
    row = SimpleNamespace(**{k: automation_or_plan.get(k) for k in ("trigger_type", "run_mode", "trigger_batch",
                                                                     "trigger_count")}) \
        if isinstance(automation_or_plan, dict) else automation_or_plan
    if (getattr(row, "trigger_type", None) or "schedule") not in TRIGGER_KINDS:
        return []
    parts = [describe_batch(getattr(row, "trigger_batch", None), getattr(row, "trigger_count", None)),
             describe(row)]
    return ["Batching / overlap: " + "; ".join(p for p in parts if p)]


def is_calendar_event(trigger_event) -> bool:
    from src.automations.triggers import CALENDAR_EVENTS
    return trigger_event in CALENDAR_EVENTS


def validate_trigger_offset(value, trigger_type=None, trigger_event=None):
    """Calendar trigger offset minutes (todo_starts / todo_ends), else None."""
    from src.automations.triggers import normalise_offset
    return normalise_offset(value, trigger_type, trigger_event)


_ACTION_TARGETS = {
    "watch_feed": (("url", "feed"), '{"url": "https://.../feed.xml"}'),
    "watch_page": (("url",), '{"url": "https://..."}'),
    "watch_price": (("url",), '{"url": "https://...", "below": 99}'),
    "watch_release": (("url", "repo", "model"), '{"repo": "owner/name"} or {"model": "org/name"}'),
}


def check_action_params(action, prompt) -> None:
    """ValueError when a built-in action's prompt JSON lacks the target every run needs."""
    need = _ACTION_TARGETS.get(str(action or ""))
    if need is None:
        return
    text = str(prompt or "").strip()
    try:
        params = json.loads(text) if text.startswith("{") else {}
    except ValueError:
        params = {}
    if not isinstance(params, dict) or not any(str(params.get(k) or "").strip() for k in need[0]):
        raise ValueError(f"Not saved: {action} needs its target as JSON in prompt: {need[1]}.")


def json_obj(text):
    if not text:
        return None
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def owner_addresses(owner) -> set:
    """Lower-cased addresses of owner's email accounts."""
    out = set()
    if owner and "@" in str(owner):
        out.add(str(owner).strip().lower())
    try:
        from core.database import EmailAccount, SessionLocal
        with SessionLocal() as db:
            q = db.query(EmailAccount)
            if owner:
                q = q.filter(EmailAccount.owner == owner)
            for row in q.all():
                for attr in ("from_address", "imap_user", "smtp_user"):
                    v = str(getattr(row, attr, "") or "").strip().lower()
                    if "@" in v:
                        out.add(v)
    except Exception:
        logger.debug("owner addresses unavailable", exc_info=True)
    return out


def external_delivery(target, owner) -> str | None:
    """Phrase naming who outside owner receives run result, else None."""
    target = str(target or "session").strip()
    if target.startswith("email:"):
        addr = target.split(":", 1)[1].split("|", 1)[0].strip().lower()
        if addr and addr != "self" and addr not in owner_addresses(owner):
            return f"an email to {addr}"
        return None
    if target.startswith("mcp__"):
        return f"the MCP tool {target}"
    return None


def external_delivery_tool(target) -> str | None:
    target = str(target or "")
    if target.startswith("email:"):
        return "send_email"
    if target.startswith("mcp__"):
        return target
    return None


def automation_health(t, db=None, rows=None) -> dict | None:
    """Scheduler's 7-day health summary."""
    try:
        from src.automations.scheduler import automation_health as _health
    except ImportError:
        return None
    own = db is None
    try:
        if own:
            from core.database import SessionLocal
            db = SessionLocal()
        return _health(db, t) if rows is None else _health(db, t, rows=rows)
    except Exception:
        logger.debug("automation health unavailable", exc_info=True)
        return None
    finally:
        if own and db is not None:
            db.close()


def automation_detail_fields(t, db=None, health_rows=None) -> dict:
    """Extra fields for automation dicts (routes and tool)."""
    out = {
        "tool_names": json_list(getattr(t, "tool_names", None)) or None,
        "outside_tools": getattr(t, "outside_tools", None) or "review",
        "created_via": getattr(t, "created_via", None) or "user",
        "event_filter": json_obj(getattr(t, "event_filter", None)),
        "trigger_window": json_obj(getattr(t, "trigger_window", None)),
        "trigger_offset": getattr(t, "trigger_offset", None),
        "trigger_expect": json_obj(getattr(t, "trigger_expect", None)),
        "trigger_folder": json_obj(getattr(t, "trigger_folder", None)),
        "expect_last_seen": _expect_last_seen(t),
        "pending_trigger": int(getattr(t, "pending_trigger", 0) or 0),
        "can_dry_run": can_dry_run(t),
        "health": automation_health(t, db, rows=health_rows.get(t.id) if health_rows is not None else None),
    }
    return out


def can_dry_run(t) -> bool:
    """Prompt automations and built-ins whose every change is recorded."""
    from src.constants import AUTOMATION_RECORDED_ACTIONS
    kind = getattr(t, "automation_type", None) or "llm"
    return kind == "llm" or (kind == "action" and (getattr(t, "action", None) or "") in AUTOMATION_RECORDED_ACTIONS)


def _expect_last_seen(t):
    if not getattr(t, "trigger_expect", None):
        return None
    from src.automations.expectations import last_seen
    return last_seen(t)


def family_for_tool(tool: str, *, write: bool = True):
    """Family id granting ``tool`` fully, or None for unknown tool."""
    try:
        from src.automations import tool_families as ttf
        catalog = ttf._catalog() if hasattr(ttf, "_catalog") else ttf.family_catalog()
    except Exception:
        return None
    hits = [f for f in catalog if tool in (f.get("tools") or ())]
    if not hits:
        return None
    if write:
        full = [f for f in hits if tool not in (f.get("read_only_tools") or ())]
        if full:
            return full[0]["id"]
    return hits[0]["id"]


def seal_automation_authority_compat(prompt, automation_type, action, *, tool_names=None, outside_tools=None, **kwargs):
    """seal_automation_authority with tool names when accepted."""
    import inspect
    from src.tools.runtime.authority import seal_automation_authority
    try:
        params = inspect.signature(seal_automation_authority).parameters
    except (TypeError, ValueError):
        params = {}
    if "tool_names" in params:
        kwargs["tool_names"] = tool_names
    if "outside_tools" in params:
        kwargs["outside_tools"] = outside_tools
    return seal_automation_authority(prompt, automation_type, action, **kwargs)


def normalise_output_checks(value):
    """output_checks arg -> stored JSON or None; ValueError when bad (tool entry point)."""
    from src.automations import output_quality
    return output_quality.stored(output_quality.normalise_checks(value))


def normalise_reply_note(value):
    """reply_note arg -> stored target or None; ValueError when bad (tool entry point)."""
    from src.automations import reply_note
    return reply_note.normalise(value)


def quality_lines(automation) -> list:
    """Get lines for answer check, output checks, no repeats (find_automations)."""
    from src.automations import output_quality, reported
    lines = []
    if getattr(automation, "self_check", None):
        lines.append("Self-check: on (utility model checks each answer against the prompt; a miss gets one revision)")
    checks = output_quality.checks_of(automation)
    if checks:
        lines.append("Output checks: " + "; ".join(output_quality.describe(c) for c in checks))
    if getattr(automation, "no_repeats", None):
        lines.append(f"No repeats: on, {reported.count(automation)} reported items remembered")
    if getattr(automation, "gather_context", None):
        lines.append("Context gathering: on (related wiki pages, entities and memories go into each run)")
    if getattr(automation, "since_viewed", None):
        lines.append("Since last look: on (what changed on items the user opened, since their last look, goes into each run)")
    if getattr(automation, "reply_note", None):
        lines.append(f"Replies saved to: {automation.reply_note} (each user reply on a run, dated)")
    return lines
