"""save_automation / automation_settings argument shaping.

save_automation takes one when key (when | watch | on | on_files | expect | webhook) and one what-runs key
(prompt | research | builtin); automation_settings takes the editor's advanced settings. Both map to the
stored fields the handlers in ``src/tools/impl/system.py`` read, and back for ``find_automations get``.
Storage is unchanged: a watch {page | price | feed | release | hf_model} is a built-in watch_* action on a
schedule, a watch {url | script} a change check before a prompt run.
"""
from __future__ import annotations

import contextlib
import difflib
import json
import re
from contextvars import ContextVar
from types import SimpleNamespace
from typing import Any, Dict, Optional, Tuple

from src.constants import (
    AUTOMATION_BUILTIN_TOOL_NAMES, AUTOMATION_RUN_KEYS, AUTOMATION_SETTINGS_KEYS, AUTOMATION_USER_ONLY_TARGETS,
    AUTOMATION_WATCH_BUILTINS, AUTOMATION_WATCH_CHECK_TARGETS, AUTOMATION_WHEN_KEYS,
    SAVE_AUTOMATION_RETIRED_ARGS,
)

_STORED_FIELDS_CALL: ContextVar[bool] = ContextVar("outis_automation_stored_fields", default=False)


@contextlib.contextmanager
def stored_fields():
    """Calls inside take stored-field args (draft cards, review proposals): no old-shape refusal."""
    token = _STORED_FIELDS_CALL.set(True)
    try:
        yield
    finally:
        _STORED_FIELDS_CALL.reset(token)


def stored_fields_call() -> bool:
    return _STORED_FIELDS_CALL.get()


_KIND_KEYS: Dict[str, Tuple[str, ...]] = {
    "schedule": ("when",),
    "change": ("when", "url", "selector", "json_path", "regex", "script", "lang", "mode"),
    "event": ("event", "count", "filter", "window", "offset", "batch", "run_mode"),
    "webhook": ("count", "window", "batch", "run_mode"),
    "folder": ("on", "folders", "settle_seconds", "recursive", "count", "filter", "window", "batch", "run_mode"),
    "missing": ("watch", "every", "at", "day", "hours", "filter"),
}
_CHECK_KEYS = ("url", "selector", "json_path", "regex", "script", "lang", "mode")
_EXPECT_KEYS = ("watch", "every", "at", "day", "hours")
_FOLDER_KEYS = ("folders", "settle_seconds", "recursive")
_EVENT_EXTRAS = {"count": "trigger_count", "filter": "event_filter", "window": "trigger_window",
                 "offset": "trigger_offset", "batch": "trigger_batch", "run_mode": "run_mode"}
_EXTRA_CLEARED = {"filter": {}, "window": {}, "offset": None, "batch": {}, "run_mode": None}
_FILE_EVENTS = {"added": "file_added", "changed": "file_changed"}
_SPECIAL_EVENTS = {"event_missing": "missing", "file_added": "folder", "file_changed": "folder"}
STORED_TRIGGER_FIELDS = frozenset({"schedule", "timezone", "trigger_type", "trigger_event", "trigger_count",
                                   "event_filter", "trigger_window", "trigger_offset", "trigger_batch", "run_mode",
                                   "trigger_expect", "trigger_folder", "change_check"})
QUALITY_FIELDS = {"self_check": "self_check", "checks": "output_checks", "no_repeats": "no_repeats",
                  "forget_reported": "forget_reported"}
CONTEXT_FIELDS = ("use_memory", "keep_runs", "gather_context", "since_viewed", "task_filter",
                  "format")
WHEN_OBJECT_KEYS: Dict[str, Tuple[str, ...]] = {
    "on": ("event", "filter", "offset", "count"),
    "on_files": ("folders", "on", "recursive", "filter"),
    "expect": ("event", "filter", "every", "at", "day", "hours"),
}
_WATCH_TARGET_KEYS: Dict[str, Tuple[str, ...]] = {
    "page": ("selector",), "price": ("below", "selector"), "feed": (), "release": (), "hf_model": (),
    "url": ("selector", "json_path", "regex", "mode"), "script": ("lang", "mode"),
}
_WATCH_TARGETS = (*AUTOMATION_WATCH_BUILTINS, *AUTOMATION_WATCH_CHECK_TARGETS)
_RESEARCH_KEYS = ("question", "spec", "watch_project")
_PUBLIC_WHEN = {"schedule": "when", "change": "watch", "event": "on", "webhook": "webhook", "folder": "on_files",
                "missing": "expect"}
WHEN_EXAMPLES: Dict[str, Dict[str, Any]] = {
    "when": {"when": "every weekday 07:30"},
    "watch": {"watch": {"url": "https://example.com/news", "selector": "main h2", "every": "every 30m"}},
    "watch_builtin": {"watch": {"price": "https://shop.example/item", "below": 99, "every": "every 6h"}},
    "on": {"on": {"event": "email_received",
                  "filter": {"conditions": [{"field": "from", "op": "contains", "value": "bank"}]}}},
    "on_files": {"on_files": {"folders": ["Shared/Inbox"], "on": "added"}},
    "expect": {"expect": {"event": "email_received", "every": "month", "day": 28, "at": "09:00"}},
    "webhook": {"webhook": True},
}
_KIND_EXAMPLE = {"schedule": "when", "change": "watch", "event": "on", "webhook": "webhook", "folder": "on_files",
                 "missing": "expect"}
_DAY_NUMBERS = {d: i for i, d in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun"))}


class SaveArgsError(ValueError):
    """save_automation / automation_settings arguments refused before anything ran."""


def _example(key: str) -> str:
    return json.dumps(WHEN_EXAMPLES.get(key, WHEN_EXAMPLES["when"]))


def _when_error(message: str, key: str) -> SaveArgsError:
    return SaveArgsError(f"{message} Example: {_example(key)}")


# ── stored state ──────────────────────────────────────────────────────────

def _get(row, key, default=None):
    if isinstance(row, dict):
        return row.get(key, default)
    return getattr(row, key, default)


def kind_of(row) -> str:
    """Stored trigger kind of an automation (or snapshot dict)."""
    trigger = _get(row, "trigger_type") or "schedule"
    if trigger == "webhook":
        return "webhook"
    if trigger == "event":
        return _SPECIAL_EVENTS.get(_get(row, "trigger_event") or "", "event")
    return "change" if _get(row, "monitor_json") else "schedule"


def flat_kind(flat: dict) -> str:
    """Stored trigger kind of stored-field arguments (``change_check`` instead of ``monitor_json``)."""
    return kind_of({**flat, "monitor_json": flat.get("monitor_json") or flat.get("change_check")})


def builtin_watch(row) -> Optional[str]:
    """watch_* built-in a stored automation runs, else None."""
    if (_get(row, "automation_type") or "llm") != "action":
        return None
    name = _get(row, "action") or _get(row, "action_name")
    return name if name in AUTOMATION_WATCH_BUILTINS.values() else None


def run_kind_of(row) -> str:
    """prompt | research | builtin | watch (a built-in watch runs itself)."""
    kind = _get(row, "automation_type") or "llm"
    if kind == "research":
        return "research"
    if kind == "action":
        return "watch" if builtin_watch(row) else "builtin"
    return "prompt"


def _json_obj(text) -> dict:
    if isinstance(text, dict):
        return dict(text)
    try:
        value = json.loads(text) if text else None
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _json_list(text) -> list:
    if isinstance(text, list):
        return list(text)
    try:
        value = json.loads(text) if text else None
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _day_number(value, what: str):
    """"mon".."sun" (or monday..) -> 0..6; numbers pass through."""
    if isinstance(value, str):
        low = value.strip().lower()[:3]
        if low in _DAY_NUMBERS:
            return _DAY_NUMBERS[low]
        if value.strip().lstrip("-").isdigit():
            return int(value.strip())
        raise SaveArgsError(f"{what} takes 0..6 (0=Mon) or mon..sun; got {value!r}.")
    return value


def _window_days(window):
    if isinstance(window, dict) and isinstance(window.get("days"), list):
        return {**window, "days": [_day_number(d, "window.days") for d in window["days"]]}
    return window


# ── internal trigger (stored kinds) -> stored fields ──────────────────────

def _flatten_trigger(trigger: dict, flat: dict, current, creating: bool, public: Optional[str] = None) -> None:
    """``trigger``: {kind, kind keys} in stored terms (built from the public when keys); ``public``: the when
    key it came from (errors name it)."""
    current_kind = kind_of(current) if current is not None else None
    kind = trigger["kind"]
    allowed = _KIND_KEYS[kind]
    switching = creating or kind != current_kind
    t = {k: v for k, v in trigger.items() if k != "kind"}
    if kind == "missing" and "day" in t and (t.get("every") in (None, "week") or isinstance(t["day"], str)):
        t["day"] = _day_number(t["day"], "expect.day")
    public = public or _PUBLIC_WHEN[kind]
    if kind in ("schedule", "change"):
        flat["trigger_type"] = "schedule"
        if "when" in t:
            flat["schedule"] = t["when"]
        elif switching and (creating or current is None or not _get(current, "schedule")):
            what = "watch.every" if public == "watch" else "when"
            raise _when_error(f"{what} is needed: how often it runs.", public)
        if kind == "schedule":
            if current is not None and _get(current, "monitor_json"):
                flat["change_check"] = {}
            return
        check = {k: t[k] for k in _CHECK_KEYS if k in t}
        base = _json_obj(_get(current, "monitor_json")) if current_kind == "change" else {}
        if check.get("url") and "script" not in check:
            for k in ("script", "lang", "kind"):
                base.pop(k, None)
        if check.get("script") and "url" not in check:
            for k in ("url", "selector", "json_path", "kind"):
                base.pop(k, None)
        merged = {**base, **check}
        if not (merged.get("url") or merged.get("script")):
            raise _when_error("watch needs url or script (or page / price / feed / release / hf_model).", "watch")
        if check or switching:
            flat["change_check"] = merged
        return
    if current_kind == "change":
        flat["change_check"] = {}
    flat["trigger_type"] = "webhook" if kind == "webhook" else "event"
    if kind == "event":
        event = t.get("event")
        if event in _SPECIAL_EVENTS:
            other = _PUBLIC_WHEN[_SPECIAL_EVENTS[event]]
            raise _when_error(f"event {event} is the when key {other}.", other)
        if event is not None:
            flat["trigger_event"] = event
        elif switching:
            raise _when_error("on needs event.", "on")
    elif kind == "folder":
        on = t.get("on")
        if on is not None:
            if on not in _FILE_EVENTS:
                raise _when_error("on_files.on must be added or changed.", "on_files")
            flat["trigger_event"] = _FILE_EVENTS[on]
        elif switching:
            flat["trigger_event"] = "file_added"
        folder = {k: t[k] for k in _FOLDER_KEYS if k in t}
        if folder or switching:
            base = _json_obj(_get(current, "trigger_folder")) if current_kind == "folder" else {}
            flat["trigger_folder"] = {**base, **folder}
    elif kind == "missing":
        flat["trigger_event"] = "event_missing"
        expect = {k: t[k] for k in _EXPECT_KEYS if k in t}
        if expect or switching:
            base = _json_obj(_get(current, "trigger_expect")) if current_kind == "missing" else {}
            flat["trigger_expect"] = {**base, **expect}
    for key, field in _EVENT_EXTRAS.items():
        if key in t:
            flat[field] = t[key]
        elif switching and current is not None and key not in allowed and key != "count":
            flat[field] = _EXTRA_CLEARED[key]
    if "trigger_count" in flat or kind == "webhook" or not switching:
        return
    if creating or current_kind is None or "count" not in _KIND_KEYS.get(current_kind, ()) \
            or "count" not in allowed or not _get(current, "trigger_count"):
        flat["trigger_count"] = 1


# ── public when / what-runs keys -> stored fields ─────────────────────────

def _check_keys(obj: Any, key: str, allowed) -> dict:
    if not isinstance(obj, dict):
        raise _when_error(f"{key} must be an object.", key)
    extra = sorted(k for k in obj if k not in allowed)
    if extra:
        settings = [k for k in extra if k in AUTOMATION_SETTINGS_KEYS or k == "settle_seconds"]
        owners = sorted({o for o, keys in WHEN_OBJECT_KEYS.items() for e in extra if e in keys and o != key})
        hint = ""
        if settings:
            hint += f" {', '.join(settings)}: automation_settings (after saving)."
        if owners:
            hint += f" Those keys belong to {' / '.join(owners)}."
        raise _when_error(f"{key} takes only {', '.join(allowed)}; got {', '.join(extra)}.{hint}", key)
    return dict(obj)


def _watch_target(w: dict) -> Optional[str]:
    given = [k for k in _WATCH_TARGETS if k in w]
    if len(given) > 1:
        raise _when_error(f"watch takes one target; got {', '.join(given)}.", "watch")
    return given[0] if given else None


def _base_watch_target(row) -> str:
    """Public watch target of a stored watch (page / price / feed / release / hf_model / url / script)."""
    name = builtin_watch(row)
    if name == "watch_release":
        return "hf_model" if _params_of(row).get("model") else "release"
    if name:
        return next(t for t, n in AUTOMATION_WATCH_BUILTINS.items() if n == name)
    return "script" if _json_obj(_get(row, "monitor_json")).get("script") else "url"


def _params_of(row) -> dict:
    return _json_obj(_get(row, "prompt")) if (_get(row, "automation_type") or "llm") == "action" else {}


def _builtin_watch_fields(w: dict, target: Optional[str], base) -> dict:
    """watch {page | price | feed | release | hf_model} -> action fields (prompt = the params JSON)."""
    current = builtin_watch(base) if base is not None else None
    name = AUTOMATION_WATCH_BUILTINS[target] if target else current
    params = dict(_params_of(base)) if base is not None and name == current else {}
    if target:
        value = w[target]
        if not isinstance(value, str) or not value.strip():
            raise _when_error(f"watch.{target} takes text.", "watch_builtin")
        value = value.strip()
        key = "model" if target == "hf_model" else "url"
        if target == "release" and not re.match(r"^https?://", value):
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", value):
                raise _when_error("watch.release takes a GitHub \"owner/name\" (or its URL); a Hugging Face "
                                  "model is hf_model \"org/name\".", "watch_builtin")
            key = "repo"
        for k in ("url", "feed", "repo", "model"):
            if k != key:
                params.pop(k, None)
        params[key] = value
    for k in ("selector", "below"):
        if k in w:
            if w[k] in (None, ""):
                params.pop(k, None)
            else:
                params[k] = w[k]
    return {"automation_type": "action", "action_name": name,
            "prompt": json.dumps(params, ensure_ascii=False)}


def _builtin_fields(b: Any, base, creating: bool) -> dict:
    if not isinstance(b, dict):
        raise SaveArgsError('builtin must be an object {name, ...its params}. Example: '
                            '{"builtin": {"name": "organise_tidy", "area": "wiki", "folder": "Inbox"}}')
    current = _get(base, "action") if base is not None and run_kind_of(base) == "builtin" else None
    name = b.get("name") or current
    if not name:
        raise SaveArgsError("builtin needs name: " + ", ".join(AUTOMATION_BUILTIN_TOOL_NAMES) + ".")
    if name in AUTOMATION_WATCH_BUILTINS.values():
        raise _when_error(f"{name} is a watch: give watch {{page | price | feed | release | hf_model, every}} "
                          "and no builtin.", "watch_builtin")
    if name not in AUTOMATION_BUILTIN_TOOL_NAMES and (creating or name != current):
        raise SaveArgsError(f"Unknown builtin {name!r}; builtins: {', '.join(AUTOMATION_BUILTIN_TOOL_NAMES)}.")
    params = {k: v for k, v in b.items() if k != "name"}
    if name == "notify":
        text = params.get("text")
        needs_text = creating or name != current or "text" in params
        if any(k != "text" for k in params) or (needs_text and not (isinstance(text, str) and text.strip())):
            raise SaveArgsError('builtin notify takes text (the message). Example: {"builtin": {"name": "notify", '
                                '"text": "Stretch break"}}')
        out = {"automation_type": "action", "action_name": name}
        if "text" in params:
            out["prompt"] = params["text"]
        return out
    if name == current:
        stored = str(_get(base, "prompt") or "")
        if stored.strip() and not _prompt_is_params(stored):
            if params:
                raise SaveArgsError(f"builtin {name} runs its saved text, not params; the user changes it in "
                                    "the Automations editor.")
            return {}
        params = {**_params_of(base), **params}
    params = {k: v for k, v in params.items() if v is not None}
    return {"automation_type": "action", "action_name": name,
            "prompt": json.dumps(params, ensure_ascii=False) if params else ""}


def _research_fields(r: Any, base, creating: bool) -> dict:
    if not isinstance(r, dict):
        raise SaveArgsError('research must be an object {question, spec?, watch_project?}. Example: '
                            '{"research": {"question": "What changed in open-weight models this week?"}}')
    extra = sorted(k for k in r if k not in _RESEARCH_KEYS)
    if extra:
        raise SaveArgsError(f"research takes only {', '.join(_RESEARCH_KEYS)}; got {', '.join(extra)}.")
    switching = creating or base is None or run_kind_of(base) != "research"
    if "watch_project" in r and not creating:
        raise SaveArgsError("research.watch_project is for create; edit changes question / spec.")
    if switching and not r.get("question") and not r.get("watch_project"):
        raise SaveArgsError("research needs question (or watch_project on create).")
    out: Dict[str, Any] = {"automation_type": "research"}
    if r.get("question") is not None:
        out["prompt"] = r["question"]
    if "spec" in r:
        out["research_spec"] = r["spec"] if r["spec"] is not None else {}
    if r.get("watch_project"):
        out["watch_project"] = r["watch_project"]
    return out


def _prompt_is_params(prompt: Any) -> bool:
    if not isinstance(prompt, str) or not prompt.strip().startswith("{"):
        return False
    try:
        return isinstance(json.loads(prompt), dict)
    except ValueError:
        return False


def _shape(public: dict, out: dict, base, creating: bool, started: bool,
           prompt_only: bool = False) -> Tuple[dict, bool]:
    """Public when / what-runs keys -> (stored fields, trigger replaced). ``base``: the edited automation or
    the starter's fields (row-like)."""
    when_given = [k for k in AUTOMATION_WHEN_KEYS if k in public]
    if len(when_given) > 1:
        raise SaveArgsError(f"One when key per automation; got {' and '.join(when_given)}. "
                            f"Example: {_example(when_given[0])}")
    run_given = [k for k in AUTOMATION_RUN_KEYS if k in public or (k == "prompt" and "prompt" in out)]
    if len(run_given) > 1:
        raise SaveArgsError(f"One what-runs key per automation; got {' and '.join(run_given)}: prompt = the "
                            "agent runs it, research = a research run, builtin = a built-in job.")
    if "prompt" in run_given and _prompt_is_params(out["prompt"]):
        raise SaveArgsError("prompt is the request in words; built-in params go in builtin {name, ...} "
                            '(watches in watch). Example: {"builtin": {"name": "organise_tidy", "area": "wiki"}}')
    if prompt_only:
        return {}, False
    base_when = _PUBLIC_WHEN[kind_of(base)] if base is not None else None
    base_run = run_kind_of(base) if base is not None else None
    base_sub = ("builtin" if builtin_watch(base) else "check" if base_when == "watch" else None) \
        if base is not None else None
    if base_sub == "builtin":
        base_when = "watch"
    new_when = when_given[0] if when_given else base_when
    research = public.get("research") if isinstance(public.get("research"), dict) else {}
    if new_when is None and not research.get("watch_project"):
        raise SaveArgsError("A when key is needed: when (time / repeat), watch (page / price / feed / release / "
                            "url / script), on (app event), on_files, expect (missing event) or webhook. Example: "
                            + _example("when"))
    sub = None
    if new_when == "watch":
        if "watch" in public:
            w = public["watch"]
            if not isinstance(w, dict):
                raise _when_error("watch must be an object.", "watch")
            target = _watch_target(w)
            sub = ("builtin" if target in AUTOMATION_WATCH_BUILTINS else "check") if target else base_sub
            if sub is None:
                raise _when_error("watch needs one of " + ", ".join(_WATCH_TARGETS) + ".", "watch")
            shown = target or _base_watch_target(base)
            _check_keys(w, "watch", ("every", shown, *_WATCH_TARGET_KEYS[shown]))
        else:
            sub = base_sub
    run_kind = run_given[0] if run_given else base_run
    if sub == "builtin":
        if run_given:
            raise _when_error(f"watch {{page | price | feed | release | hf_model}} sends its own report: no "
                              f"{run_given[0]}. For a model run on each change use watch {{url | script}} + prompt.",
                              "watch")
    else:
        if base_run == "watch" and not run_given:
            raise SaveArgsError("This automation is a built-in watch; with another when key give what runs too "
                                "(prompt, research or builtin), or change the watch with watch {...}.")
        if run_kind is None and not started:
            raise SaveArgsError("What runs is needed: prompt (the agent runs it), research {question} or builtin "
                                '{name}. Example: {"prompt": "Summarise the top 5 tech news stories."}')
        if sub == "check" and run_kind in ("research", "builtin"):
            raise _when_error("watch {url | script} runs a prompt on each change; give prompt.", "watch")
    flat: Dict[str, Any] = {}
    trigger: Optional[dict] = None
    if "when" in public:
        if not isinstance(public["when"], str) or not public["when"].strip():
            raise _when_error("when takes one phrase.", "when")
        trigger = {"kind": "schedule", "when": public["when"]}
    elif "watch" in public:
        w = public["watch"]
        if sub == "check":
            trigger = {"kind": "change", **{k: w[k] for k in _CHECK_KEYS if k in w}}
        else:
            trigger = {"kind": "schedule"}
            flat.update(_builtin_watch_fields(w, _watch_target(w), base))
        if "every" in w:
            trigger["when"] = w["every"]
    elif "on" in public:
        o = _check_keys(public["on"], "on", WHEN_OBJECT_KEYS["on"])
        trigger = {"kind": "event", **o}
    elif "on_files" in public:
        o = _check_keys(public["on_files"], "on_files", WHEN_OBJECT_KEYS["on_files"])
        trigger = {"kind": "folder", **o}
    elif "expect" in public:
        o = _check_keys(public["expect"], "expect", WHEN_OBJECT_KEYS["expect"])
        trigger = {"kind": "missing", **{("watch" if k == "event" else k): v for k, v in o.items()}}
    elif "webhook" in public:
        if public["webhook"] is not True:
            raise _when_error("webhook takes true (a URL call starts it); another when key replaces it.", "webhook")
        trigger = {"kind": "webhook"}
    replaced = False
    if trigger is not None:
        key = when_given[0]
        if started and trigger["kind"] != kind_of(base):
            replaced = True
            _flatten_trigger(trigger, flat, None, creating=True, public=key)
        else:
            _flatten_trigger(trigger, flat, base, creating=creating and not started, public=key)
    if "prompt" in run_given:
        flat["automation_type"] = "llm"
    elif "research" in run_given:
        flat.update(_research_fields(public["research"], base, creating))
    elif "builtin" in run_given:
        flat.update(_builtin_fields(public["builtin"], base, creating))
    return flat, replaced


def _starter_row(started: dict):
    """Starter's stored fields as a row-like base the public keys merge into."""
    check = started.get("change_check")
    return SimpleNamespace(**{k: started.get(k) for k in ("schedule", "trigger_type", "trigger_event",
                                                          "trigger_count", "trigger_folder", "trigger_expect",
                                                          "automation_type", "prompt")},
                           action=started.get("action_name"),
                           monitor_json=json.dumps(check) if isinstance(check, dict) and check else None)


def card_edit_base(base: dict, edit: dict) -> Tuple[Any, dict]:
    """(row-like, base kept) for an edit of an unsaved create card's stored-field ``base``: a new when key of
    another kind drops the old trigger fields, a new what-runs key the old kind's fields."""
    row = _starter_row(base)
    when = next((k for k in AUTOMATION_WHEN_KEYS if k in edit), None)
    base_when = "watch" if builtin_watch(row) else _PUBLIC_WHEN[kind_of(row)]
    drop = set()
    if when is not None and when != base_when:
        drop |= STORED_TRIGGER_FIELDS
    run = next((k for k in AUTOMATION_RUN_KEYS if edit.get(k) is not None), None)
    if (run is not None or (when == "watch" and isinstance(edit.get("watch"), dict)
                            and _watch_target(edit["watch"]) in AUTOMATION_WATCH_BUILTINS)) \
            and run != run_kind_of(row):
        drop |= {"action_name", "research_spec", "watch_project"}
    return row, {k: v for k, v in base.items() if k not in drop}


# ── starters ──────────────────────────────────────────────────────────────

def find_starter(ref: str) -> Optional[dict]:
    """Starter by id, or by id / title ignoring case."""
    from src.automations import starters
    ref = str(ref or "").strip()
    found = starters.get(ref)
    if found is not None:
        return found
    low = ref.lower()
    hits = [s for s in starters.catalogue()["starters"]
            if str(s.get("id") or "").lower() == low or str(s.get("title") or "").strip().lower() == low]
    return hits[0] if len(hits) == 1 else None


def _starter_suggestions(ref: str) -> str:
    from src.automations import starters
    rows = starters.catalogue()["starters"]
    names = {str(s.get("title") or ""): s["id"] for s in rows}
    names.update({s["id"]: s["id"] for s in rows})
    close = difflib.get_close_matches(str(ref or ""), list(names), n=3, cutoff=0.5)
    ids = list(dict.fromkeys(names[c] for c in close))
    return f" Close: {', '.join(ids)}." if ids else ""


def _option_values(q: dict) -> Dict[str, str]:
    out = {}
    for o in q.get("options") or []:
        if isinstance(o, dict):
            label = o.get("value", o.get("label"))
            if label is not None:
                out[str(label).lower()] = str(label)
                if o.get("label") is not None:
                    out[str(o["label"]).lower()] = str(label)
    return out


def _check_fill(sid: str, q: dict, value: Any) -> Any:
    """``value`` checked against starter slot ``q`` (kind, options, range); canonical value."""
    slot, kind = q["id"], q.get("kind") or "text"
    where = f"Starter {sid} slot {slot}"
    if kind == "number":
        if isinstance(value, str) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", value):
            value = float(value) if "." in value else int(value)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SaveArgsError(f"{where} takes a number; got {value!r}.")
        lo, hi = q.get("min"), q.get("max")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            raise SaveArgsError(f"{where} takes {lo if lo is not None else ''}..{hi if hi is not None else ''}; "
                                f"got {value}.")
        return value
    options = _option_values(q)
    if kind == "single":
        key = str(value).strip().lower() if isinstance(value, (str, int, float)) else None
        if options and key not in options:
            raise SaveArgsError(f"{where} takes one of {', '.join(dict.fromkeys(options.values()))}; got {value!r}.")
        return options.get(key, value)
    if kind == "multi":
        items = value if isinstance(value, list) else [v for v in str(value).split(",")] if isinstance(value, str) \
            else None
        if items is None:
            raise SaveArgsError(f"{where} takes a list of {', '.join(dict.fromkeys(options.values()))}.")
        out = []
        for item in items:
            key = str(item).strip().lower()
            if options and key not in options:
                raise SaveArgsError(f"{where} takes only {', '.join(dict.fromkeys(options.values()))}; "
                                    f"got {item!r}.")
            out.append(options.get(key, str(item).strip()))
        return out
    if kind in ("schedule", "datetime"):
        if not isinstance(value, str) or not value.strip():
            raise SaveArgsError(f"{where} takes a schedule phrase such as \"daily 07:30\" or \"tomorrow 09:00\".")
        from src.automations.schedule import parse_schedule
        try:
            parse_schedule(value.replace("T", " ") if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d", value.strip())
                           else value)
        except ValueError as exc:
            raise SaveArgsError(f"{where}: {exc}") from None
        return value
    if isinstance(value, (dict, list)) or isinstance(value, bool):
        raise SaveArgsError(f"{where} takes text; got {value!r}.")
    return value


def starter_flat(args: dict) -> dict:
    """Starter + fill -> stored fields (explicit fields override them later)."""
    from src.automations import starters
    sid = str(args.get("starter") or "").strip()
    starter = find_starter(sid)
    if starter is None:
        raise SaveArgsError(f"Unknown starter {sid!r}; find_automations action=starters lists them."
                            + _starter_suggestions(sid))
    sid = starter["id"]
    fill = args.get("fill")
    if fill is None:
        fill = {}
    if not isinstance(fill, dict):
        raise SaveArgsError("fill must be an object {slot: value}; find_automations action=starters lists slots.")
    slots = {q.get("id"): q for q in starter.get("questions") or []}
    unknown = sorted(str(k) for k in fill if k not in slots)
    if unknown:
        raise SaveArgsError(f"Starter {sid} has no slot {', '.join(unknown)}; its slots: "
                            f"{', '.join(slots) or 'none'}.")
    missing = [k for k, q in slots.items() if q.get("required", True) and "default" not in q
               and fill.get(k) in (None, "", [])]
    if missing:
        raise SaveArgsError(f"Starter {sid} needs fill for {', '.join(missing)} "
                            f"(find_automations action=starters shows each slot).")
    checked = {k: (_check_fill(sid, slots[k], v) if v not in (None, "", []) else v) for k, v in fill.items()}
    return starters.tool_args(starters.resolve(sid, checked) or {})


def _run_switch(public: dict, out: dict, current, switch: bool) -> None:
    """Edit: another what-runs key than the current one needs switch_run=true (explicit switch, never a silent
    one). Built-in watches switch with a when key."""
    for k in AUTOMATION_RUN_KEYS:
        if (public if k != "prompt" else out).get(k, 0) is None:
            (public if k != "prompt" else out).pop(k)
    cur = run_kind_of(current) if current is not None else None
    if cur not in AUTOMATION_RUN_KEYS:
        return
    new = [k for k in AUTOMATION_RUN_KEYS if k != cur and k in (public if k != "prompt" else out)]
    if not new or switch:
        return
    key = new[0]
    value = (public if key != "prompt" else out)[key]
    aid = out.get("automation_id") or "<id>"
    lines = [f"Nothing ran: this automation runs {cur}; {key} would switch it to a {key} run."]
    if key == "prompt":
        if cur == "research":
            same, what = {"research": {"question": value}}, "question"
        elif _get(current, "action") == "notify":
            same, what = {"builtin": {"text": value}}, "text"
        else:
            same, what = {"builtin": _params_of(current) or {"<param>": "<value>"}}, "params"
        lines.append(f"Its {what}: save_automation "
                     + json.dumps({"action": "edit", "automation_id": aid, **same}, ensure_ascii=False))
    lines.append(f"To switch it to {key}: save_automation "
                 + json.dumps({"action": "edit", "automation_id": aid, key: value, "switch_run": True},
                              ensure_ascii=False))
    raise SaveArgsError("\n".join(lines))


def flatten_save_args(args: dict, current=None) -> dict:
    """save_automation arguments -> stored-field arguments the handlers read; SaveArgsError when refused.

    ``current``: the edited automation (edit giving a when key, research or builtin). Other keys pass
    through (stored-field callers: draft cards, review proposals)."""
    out = dict(args)
    action = str(out.get("action") or "").strip().lower()
    public = {k: out.pop(k) for k in (*AUTOMATION_WHEN_KEYS, "research", "builtin", "starter", "fill") if k in out}
    switch = out.pop("switch_run", None) is True
    if action == "edit" and not stored_fields_call():
        _run_switch(public, out, current, switch)
    if not public and (stored_fields_call() or "prompt" not in out
                       or any(k in SAVE_AUTOMATION_RETIRED_ARGS for k in out)):
        return out
    if not public and action == "edit":
        _shape({}, out, None, creating=False, started=False, prompt_only=True)
        return {**out, "automation_type": "llm"}
    started: dict = {}
    if "starter" in public:
        if action == "edit":
            raise SaveArgsError("starter is for create / preview; edit changes the keys given.")
        started = {k: v for k, v in starter_flat({"starter": public["starter"], "fill": public.get("fill")}).items()
                   if k != "action"}
    elif "fill" in public:
        raise SaveArgsError("fill goes with starter.")
    if stored_fields_call() and not ({*public} - {"starter", "fill"}):
        return {**started, **out}
    base = _starter_row(started) if started else current
    shaped, replaced = _shape(public, out, base, creating=action != "edit", started=bool(started))
    if replaced:
        started = {k: v for k, v in started.items() if k not in STORED_TRIGGER_FIELDS}
    if started and shaped.get("automation_type") not in (None, "action"):
        started.pop("action_name", None)
    return {**started, **out, **shaped}


# ── automation_settings -> stored fields ──────────────────────────────────

def _settings_groups(args: dict, out: dict) -> None:
    for group, keys in (("quality", QUALITY_FIELDS), ("context", {k: k for k in CONTEXT_FIELDS})):
        value = args.get(group)
        if value is None:
            continue
        if not isinstance(value, dict):
            raise SaveArgsError(f"{group} must be an object with {', '.join(keys)}.")
        extra = sorted(k for k in value if k not in keys)
        if extra:
            raise SaveArgsError(f"{group} takes only {', '.join(keys)}; got {', '.join(extra)}.")
        for key, field in keys.items():
            if key in value:
                out[field] = value[key]


_TRIGGER_SETTINGS = {"window": "trigger_window", "batch": "trigger_batch", "run_mode": "run_mode",
                     "count": "trigger_count"}
_PASS_SETTINGS = ("max_retries", "max_hops", "outside_tools", "tool_names", "lessons", "reply_note", "tags",
                  "category", "overnight", "save_to", "confirm_permission_change")


def flatten_settings_args(args: dict, current) -> dict:
    """automation_settings arguments (id + settings) -> stored-field edit arguments; SaveArgsError when refused."""
    out: Dict[str, Any] = {"action": "edit", "automation_id": args.get("automation_id")}
    _settings_groups(args, out)
    kind = kind_of(current)
    for key, field in _TRIGGER_SETTINGS.items():
        if key not in args:
            continue
        if kind not in ("event", "folder", "webhook"):
            raise SaveArgsError(f"{key} applies to on / on_files / webhook automations; this one runs at "
                                f"{_PUBLIC_WHEN[kind]}.")
        out[field] = _window_days(args[key]) if key == "window" else args[key]
    if "settle_seconds" in args:
        if kind != "folder":
            raise SaveArgsError("settle_seconds applies to on_files automations.")
        out["trigger_folder"] = {**_json_obj(_get(current, "trigger_folder")), "settle_seconds": args["settle_seconds"]}
    for key in _PASS_SETTINGS:
        if key in args:
            out[key] = args[key]
    return out


_CRON_DAY_NAMES = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")


def _cron_days_phrase(expr: str) -> Optional[str]:
    """"M H * * d,d" (weekday list or range) -> "every mon,wed HH:MM", else None."""
    parts = str(expr or "").split()
    if len(parts) != 5 or not (parts[0].isdigit() and parts[1].isdigit()) or parts[2:4] != ["*", "*"]:
        return None
    days = []
    for piece in parts[4].split(","):
        lo, _, hi = piece.partition("-")
        if not lo.isdigit() or (hi and not hi.isdigit()):
            return None
        days.extend(range(int(lo), int(hi or lo) + 1))
    if not days or any(d > 7 for d in days):
        return None
    names = [_CRON_DAY_NAMES[d % 7] for d in sorted({d % 7 for d in days}, key=lambda d: (d + 6) % 7)]
    days_text = "weekday" if names == ["mon", "tue", "wed", "thu", "fri"] else ",".join(names)
    return f"every {days_text} {int(parts[1]):02d}:{int(parts[0]):02d}"


def _cron_interval_phrase(expr: str) -> Optional[str]:
    """"*/N * * * *" -> "every Nm"; "0 */N * * *" / "0 * * * *" -> "every Nh" (as parse_schedule writes them)."""
    parts = str(expr or "").split()
    if len(parts) != 5 or parts[2:] != ["*", "*", "*"]:
        return None
    minute, hour = parts[0], parts[1]
    if hour == "*" and re.fullmatch(r"\*/\d+", minute):
        return f"every {minute[2:]}m"
    if minute == "0" and (hour == "*" or re.fullmatch(r"\*/\d+", hour)):
        return f"every {hour[2:] if hour != '*' else 1}h"
    return None


def when_phrase(row, tz_name: Optional[str]) -> Optional[str]:
    """Schedule phrase parse_schedule reads back, or None."""
    from src.automations.schedule import DAY_NAMES, _as_utc, _zone
    schedule = _get(row, "schedule")
    clock = _get(row, "scheduled_time") or "09:00"
    day = _get(row, "scheduled_day")
    if schedule == "daily":
        return f"daily {clock}"
    if schedule == "weekly":
        return f"every {DAY_NAMES[int(day or 0) % 7][:3]} {clock}"
    if schedule == "monthly":
        return f"monthly {int(day or 1)} {clock}"
    if schedule == "cron" and _get(row, "cron_expression"):
        expr = _get(row, "cron_expression")
        return _cron_interval_phrase(expr) or _cron_days_phrase(expr) or f"cron: {expr}"
    if schedule == "once":
        when = _as_utc(_get(row, "scheduled_date"))
        if when is None:
            return None
        try:
            zone = _zone(tz_name)[0]
        except ValueError:
            zone = None
        return (when.astimezone(zone) if zone else when).strftime("%Y-%m-%d %H:%M")
    return None


def _watch_value(row, target: str):
    params = _params_of(row)
    if target == "hf_model":
        return params.get("model")
    if target == "release":
        return params.get("repo") or params.get("url")
    return params.get("url") or params.get("feed")


def _filter_of(row) -> Optional[dict]:
    return _json_obj(_get(row, "event_filter")) or None


def nested_settings(row, tz_name: Optional[str] = None) -> dict:
    """save_automation-shaped fields of a stored automation (``get`` shows them; edit takes them back)."""
    out: Dict[str, Any] = {"name": _get(row, "name")}
    kind, run = kind_of(row), run_kind_of(row)
    every = when_phrase(row, tz_name)
    if run == "watch":
        target = _base_watch_target(row)
        watch: Dict[str, Any] = {target: _watch_value(row, target)}
        params = _params_of(row)
        watch.update({k: params[k] for k in _WATCH_TARGET_KEYS[target] if params.get(k) not in (None, "")})
        if every:
            watch["every"] = every
        out["watch"] = watch
    elif kind == "schedule":
        if every:
            out["when"] = every
    elif kind == "change":
        watch = {k: v for k, v in _json_obj(_get(row, "monitor_json")).items() if k in _CHECK_KEYS and v}
        if every:
            watch["every"] = every
        out["watch"] = watch
    elif kind == "event":
        on: Dict[str, Any] = {"event": _get(row, "trigger_event")}
        if _filter_of(row):
            on["filter"] = _filter_of(row)
        if _get(row, "trigger_offset") is not None:
            on["offset"] = _get(row, "trigger_offset")
        if (_get(row, "trigger_count") or 1) != 1:
            on["count"] = _get(row, "trigger_count")
        out["on"] = on
    elif kind == "folder":
        files: Dict[str, Any] = {"on": "changed" if _get(row, "trigger_event") == "file_changed" else "added"}
        files.update({k: v for k, v in _json_obj(_get(row, "trigger_folder")).items() if k in ("folders", "recursive")})
        if _filter_of(row):
            files["filter"] = _filter_of(row)
        out["on_files"] = files
    elif kind == "missing":
        expect = {("event" if k == "watch" else k): v for k, v in _json_obj(_get(row, "trigger_expect")).items()
                  if k in _EXPECT_KEYS}
        if _filter_of(row):
            expect["filter"] = _filter_of(row)
        out["expect"] = expect
    else:
        out["webhook"] = True
    prompt = _get(row, "prompt")
    if run == "prompt" and prompt:
        out["prompt"] = prompt
    elif run == "research":
        research: Dict[str, Any] = {"question": prompt or ""}
        spec = _json_obj(_get(row, "research_spec"))
        if spec:
            research["spec"] = spec
        out["research"] = research
    elif run == "builtin":
        name = _get(row, "action")
        out["builtin"] = {"name": name, "text": prompt or ""} if name == "notify" else {"name": name,
                                                                                         **_params_of(row)}
    out["deliver"] = _get(row, "output_target") or "inbox"
    if _get(row, "tool_families") is not None:
        out["tools"] = _json_list(_get(row, "tool_families"))
    return out


def settings_of(row) -> dict:
    """automation_settings-shaped settings of a stored automation (set ones only)."""
    out: Dict[str, Any] = {}
    quality = {"self_check": bool(_get(row, "self_check")) or None,
               "checks": _json_list(_get(row, "output_checks")) or None,
               "no_repeats": bool(_get(row, "no_repeats")) or None}
    quality = {k: v for k, v in quality.items() if v}
    if quality:
        out["quality"] = quality
    context = {"use_memory": bool(_get(row, "use_memory")) or None,
               "keep_runs": int(_get(row, "keep_runs") or 0) or None,
               "gather_context": bool(_get(row, "gather_context")) or None,
               "since_viewed": bool(_get(row, "since_viewed")) or None,
               "task_filter": _get(row, "task_filter") or None,
               "format": _get(row, "format_guide") or None}
    context = {k: v for k, v in context.items() if v}
    if context:
        out["context"] = context
    kind = kind_of(row)
    if kind in ("event", "folder", "webhook"):
        for key, field in (("window", "trigger_window"), ("batch", "trigger_batch")):
            if _json_obj(_get(row, field)):
                out[key] = _json_obj(_get(row, field))
        if _get(row, "run_mode"):
            out["run_mode"] = _get(row, "run_mode")
        if kind != "event" and (_get(row, "trigger_count") or 1) != 1:
            out["count"] = _get(row, "trigger_count")
    if kind == "folder" and _json_obj(_get(row, "trigger_folder")).get("settle_seconds") is not None:
        out["settle_seconds"] = _json_obj(_get(row, "trigger_folder"))["settle_seconds"]
    from src.constants import AUTOMATION_DEFAULT_MAX_HOPS
    for key, default in (("max_retries", 2), ("max_hops", AUTOMATION_DEFAULT_MAX_HOPS)):
        if _get(row, key) not in (None, default):
            out[key] = _get(row, key)
    if (_get(row, "outside_tools") or "review") != "review":
        out["outside_tools"] = _get(row, "outside_tools")
    for key in ("reply_note", "category", "save_to"):
        if _get(row, key):
            out[key] = _get(row, key)
    for key in ("tool_names", "tags"):
        if _json_list(_get(row, key)):
            out[key] = _json_list(_get(row, key))
    from src.automations.info import parse_lessons
    lessons = [item["text"] for item in parse_lessons(_get(row, "lessons"))]
    if lessons:
        out["lessons"] = lessons
    if _get(row, "overnight"):
        out["overnight"] = True
    return out


# ── reply wording ─────────────────────────────────────────────────────────

_TERMS = (
    (r"trigger_type must be schedule, event or webhook",
     "the when key must be when, watch, on, on_files, expect or webhook"),
    (r"trigger_event and trigger_count are required for trigger_type=event", "on needs event"),
    (r"schedule must be text such as", "when must be text such as"),
    (r"set trigger_type \"schedule\" with the schedule", "give when"),
    (r"Switching to trigger_type \"schedule\" needs a schedule, e.g. schedule \"daily 07:00\"",
     "Switching to when needs a time, e.g. when \"daily 07:00\""),
    (r"prompt is required for llm/research automations: describe the work only",
     "what runs is needed: prompt (the work only) or research {question}"),
    (r"action_name is required for action automations", "builtin needs name"),
    (r"automation_type must be llm, research or action", "what runs must be prompt, research or builtin"),
    (r"research_spec only works with research automations \(automation_type \"research\"\)\.?",
     "research.spec goes inside research {...}."),
    (r"watch_project only works with research automations \(automation_type \"research\"\)\.?",
     "watch_project goes inside research {...}."),
    (r"A change check only works with llm automations\.", "watch {url | script} runs a prompt."),
    (r"trigger_expect\.(\w+)", r"expect.\1"), (r"event_filter\.(\w+)", r"filter.\1"),
    (r"trigger_window\.(\w+)", r"window.\1"),
    (r"trigger_event", "on.event"), (r"trigger_count", "count"),
    (r"event_filter", "filter"), (r"trigger_window", "window"),
    (r"trigger_offset", "on.offset"), (r"trigger_batch", "batch"),
    (r"trigger_expect", "expect"), (r"trigger_folder", "on_files"),
    (r"change_check", "watch"), (r"trigger_type", "when key"),
    (r"output_checks", "quality.checks"), (r"self_check", "quality.self_check"),
    (r"no_repeats", "quality.no_repeats"), (r"forget_reported", "quality.forget_reported"),
    (r"use_memory", "context.use_memory"), (r"keep_runs", "context.keep_runs"),
    (r"gather_context", "context.gather_context"), (r"since_viewed", "context.since_viewed"),
    (r"task_filter", "context.task_filter"), (r"format_guide", "context.format"),
    (r"research_spec", "research.spec"),
    (r"schedule is required", "a when key is required"),
)
_TERMS_RX = [(re.compile(r"(?<![\w.\"])" + a + r"(?![\w\"])"), b) for a, b in _TERMS]


def nested_terms(text: str) -> str:
    """Stored field names in a save_automation / automation_settings reply -> the tools' names."""
    for rx, repl in _TERMS_RX:
        text = rx.sub(repl, text)
    return text


# ── example calls for errors ──────────────────────────────────────────────

_LLM_EXAMPLES = {
    "schedule": ("Tech news", "Summarise the 5 most important tech news stories of the last 24 hours, one line "
                              "each with a link."),
    "change": ("News page", "Report what changed on the page, one line per new item."),
    "event": ("Bank mail", "Summarise the email and list any amounts due."),
    "webhook": ("Deploy report", "Summarise the payload the webhook call sent."),
    "folder": ("New files", "Summarise each new file in two lines."),
    "missing": ("Statement check", "Tell the user the monthly statement email did not arrive."),
}
_BUILTIN_EXAMPLES = {
    "organise_tidy": {"area": "wiki", "folder": "Inbox"},
    "notebook_file_chats": {"focus": "project notes"},
    "email_starred_tasks": {"list": "Work"},
    "notify": {"text": "Stretch break"},
}
_JOB_EXAMPLES = {
    "podcast": {"url": "https://example.com/article"},
    "transcribe": {"folder": "Shared/voice memos"},
    "reembed": {"steps": ["wiki"]},
}


def error_example(action: str, args: dict) -> Optional[Tuple[str, str]]:
    """(tool, example call JSON) fitting the failed call's when key / what runs / job kind, or None."""
    if action == "queue_add":
        kind = args.get("job_kind") if args.get("job_kind") in _JOB_EXAMPLES else "podcast"
        return "overnight_queue", json.dumps({"action": "add", "job_kind": kind, "job": _JOB_EXAMPLES[kind]})
    if action not in ("create", "preview", "edit"):
        return None
    kind = flat_kind(args)
    atype = args.get("automation_type") or "llm"
    name = args.get("action_name") if isinstance(args.get("action_name"), str) else None
    watch_builtin = atype == "action" and name in AUTOMATION_WATCH_BUILTINS.values()
    when = WHEN_EXAMPLES["watch_builtin" if watch_builtin else _KIND_EXAMPLE[kind]]
    if action == "edit":
        return "save_automation", json.dumps({"action": "edit", "automation_id": "<id>", **when})
    call: Dict[str, Any] = {"action": action}
    if watch_builtin:
        call.update(name="Price watch", **when)
    elif atype == "action":
        name = name if name in AUTOMATION_BUILTIN_TOOL_NAMES else "organise_tidy"
        call.update(name=name.replace("_", " ").capitalize(),
                    builtin={"name": name, **_BUILTIN_EXAMPLES.get(name, {})},
                    **(when if kind != "schedule" else {"when": "every sun 03:00"}))
    elif atype == "research":
        call.update(name="Model digest", research={"question": "What changed in open-weight language models "
                                                               "this week?"}, **when)
    else:
        title, prompt = _LLM_EXAMPLES[kind]
        call.update(name=title, prompt=prompt, **when)
        if kind in ("schedule", "change"):
            call["tools"] = ["web"]
    return "save_automation", json.dumps(call)


# ── old shapes -> teaching error ──────────────────────────────────────────

_SAVE_KEEP = ("action", "automation_id", "name", "prompt", "deliver", "tools", "starter", "fill", "confirm",
              "timezone", "confirm_permission_change", "switch_run", *AUTOMATION_WHEN_KEYS, "research", "builtin")
_FLAT_QUALITY = {"self_check": "self_check", "output_checks": "checks", "no_repeats": "no_repeats",
                 "forget_reported": "forget_reported"}


def _old_trigger(trigger: dict, call: dict, settings: dict) -> None:
    kind = str(trigger.get("kind") or "schedule").strip().lower()
    t = {k: v for k, v in trigger.items() if k != "kind"}
    for key in ("window", "batch", "run_mode", "settle_seconds"):
        if key in t:
            settings[key] = t.pop(key)
    if "timezone" in t:
        call["timezone"] = t.pop("timezone")
    if kind == "change":
        call["watch"] = {**{k: t[k] for k in _CHECK_KEYS if k in t}, **({"every": t["when"]} if "when" in t else {})}
    elif kind == "event":
        call["on"] = {k: t[k] for k in WHEN_OBJECT_KEYS["on"] if k in t}
    elif kind == "folder":
        call["on_files"] = {k: t[k] for k in WHEN_OBJECT_KEYS["on_files"] if k in t}
        if "count" in t:
            settings["count"] = t["count"]
    elif kind == "missing":
        call["expect"] = {("event" if k == "watch" else k): v for k, v in t.items()
                          if k in (*_EXPECT_KEYS, "filter")}
    elif kind == "webhook":
        call["webhook"] = True
        if "count" in t:
            settings["count"] = t["count"]
    elif "when" in t:
        call["when"] = t["when"]


def _converted(args: dict) -> Tuple[dict, dict]:
    """Old-shape args -> (save_automation call, automation_settings changes) for the teaching error."""
    call = {k: v for k, v in args.items() if k in _SAVE_KEEP}
    settings: Dict[str, Any] = {k: v for k, v in args.items()
                                if k in AUTOMATION_SETTINGS_KEYS and k != "confirm_permission_change"}
    call.pop("count", None)
    if isinstance(args.get("trigger"), dict):
        _old_trigger(args["trigger"], call, settings)
    if isinstance(args.get("schedule"), str) and not any(k in call for k in AUTOMATION_WHEN_KEYS):
        call["when"] = args["schedule"]
    if args.get("trigger_type") == "webhook":
        call["webhook"] = True
    elif args.get("trigger_type") == "event" and args.get("trigger_event"):
        call["on"] = {"event": args["trigger_event"],
                      **({"filter": args["event_filter"]} if args.get("event_filter") else {})}
    if isinstance(args.get("change_check"), dict) and args["change_check"]:
        call["watch"] = {**{k: v for k, v in args["change_check"].items() if k in _CHECK_KEYS},
                         **({"every": call.pop("when")} if "when" in call else {})}
    if args.get("output_target") and "deliver" not in call:
        call["deliver"] = args["output_target"]
    atype = args.get("automation_type")
    if atype == "research" or "research_spec" in args or "watch_project" in args:
        research = {"question": call.pop("prompt", None), "spec": args.get("research_spec"),
                    "watch_project": args.get("watch_project")}
        call["research"] = {k: v for k, v in research.items() if v not in (None, "")}
    elif atype == "action" or args.get("action_name"):
        name = str(args.get("action_name") or "")
        prompt = call.pop("prompt", None)
        params = _json_obj(prompt) if _prompt_is_params(prompt) else {}
        if name in AUTOMATION_WATCH_BUILTINS.values():
            target = {"watch_page": "page", "watch_price": "price", "watch_feed": "feed"}.get(name) or \
                ("hf_model" if params.get("model") else "release")
            value = params.get("model") or params.get("repo") or params.get("url") or params.get("feed")
            call.pop("watch", None)
            call["watch"] = {target: value or "<target>",
                             **{k: params[k] for k in _WATCH_TARGET_KEYS[target] if k in params},
                             **({"every": call.pop("when")} if "when" in call else {})}
        elif name == "notify":
            call["builtin"] = {"name": name, "text": prompt or ""}
        else:
            call["builtin"] = {"name": name or "<builtin>", **params}
    elif atype == "llm" and "prompt" not in call:
        call["prompt"] = "<the request>"
    for flat_name, key in (("trigger_window", "window"), ("trigger_batch", "batch")):
        if flat_name in args and key not in settings:
            settings[key] = args[flat_name]
    for group, keys in (("quality", _FLAT_QUALITY), ("context", {k: k for k in CONTEXT_FIELDS})):
        found = {short: args[flat] for flat, short in keys.items() if flat in args}
        if isinstance(args.get(group), dict):
            found = {**args[group], **found}
        if found:
            settings[group] = found
    return {k: v for k, v in call.items() if v is not None}, settings


def retired_error(args: dict) -> Optional[str]:
    """Teaching error for old save_automation shapes / settings keys (nothing runs), else None."""
    retired = sorted(k for k in args if k in SAVE_AUTOMATION_RETIRED_ARGS)
    moved = sorted(k for k in args if k in AUTOMATION_SETTINGS_KEYS and k != "confirm_permission_change")
    if not retired and not moved:
        return None
    call, settings = _converted(args)
    parts = []
    if retired:
        parts.append(f"{', '.join(retired)}: the old save_automation shape. When it runs is one key: when | "
                     "watch | on | on_files | expect | webhook; what runs is one key: prompt | research {question, "
                     "spec} | builtin {name, ...params}.")
    if moved or settings:
        parts.append(f"{', '.join(sorted(settings) or moved)}: automation_settings (an existing automation's "
                     "advanced settings).")
    lines = ["Nothing ran. " + " ".join(parts)]
    if any(k not in ("action", "automation_id", "confirm", "confirm_permission_change") for k in call):
        lines.append("New call: save_automation " + json.dumps(call, ensure_ascii=False))
    if settings:
        lines.append(("Then: " if len(lines) > 1 else "New call: ") + "automation_settings "
                     + json.dumps({"automation_id": args.get("automation_id") or "<id>", **settings},
                                  ensure_ascii=False))
    return "\n".join(lines)


def settings_retired_error(args: dict) -> Optional[str]:
    """Teaching error for save_automation keys / old stored names sent to automation_settings (nothing runs), else
    None."""
    from src.constants import AUTOMATION_SAVE_ONLY_KEYS
    wrong = sorted(k for k in args if k in AUTOMATION_SAVE_ONLY_KEYS or k in SAVE_AUTOMATION_RETIRED_ARGS)
    if not wrong:
        return None
    aid = args.get("automation_id") or "<id>"
    call, settings = _converted({**args, "action": "edit", "automation_id": aid})
    lines = [f"Nothing ran: {', '.join(wrong)}: not automation_settings keys."]
    if any(k not in ("action", "automation_id", "confirm", "confirm_permission_change") for k in call):
        lines.append("What it is, when it runs and delivery are save_automation's: save_automation "
                     + json.dumps(call, ensure_ascii=False))
    if settings:
        lines.append("Settings: automation_settings " + json.dumps({"automation_id": aid, **settings},
                                                                  ensure_ascii=False))
    return "\n".join(lines)


# ── starters ──────────────────────────────────────────────────────────────

def starter_lines() -> str:
    """One line per starter: id, title, slots (kind, choices, default)."""
    from src.automations import starters
    lines = ["Starters (save_automation action=create starter=<id> fill={slot: value}; fields given beside it "
             "override it; a slot with a default can be left out):"]
    for s in starters.catalogue()["starters"]:
        slots = []
        for q in s.get("questions") or []:
            bits = [q.get("kind") or "text"]
            opts = [o.get("label") for o in q.get("options") or [] if isinstance(o, dict) and o.get("label")]
            if opts:
                bits.append("|".join(opts))
            if q.get("min") is not None or q.get("max") is not None:
                bits.append(f"{q.get('min', '')}-{q.get('max', '')}")
            if "default" in q:
                d = q["default"]
                bits.append("default " + (", ".join(map(str, d)) if isinstance(d, list) else str(d)))
            elif q.get("required", True):
                bits.append("required")
            slots.append(f"{q['id']} ({'; '.join(bits)})")
        lines.append(f"- {s['id']}: {s.get('title')} - {s.get('description')}"
                     + (f" Slots: {', '.join(slots)}." if slots else " No slots."))
    return "\n".join(lines)


# ── one-off ping ──────────────────────────────────────────────────────────

def reaches_user_only(target) -> bool:
    """Delivery that only reaches the user (their inbox, app, notification, a chat of theirs)."""
    text = str(target or "").strip().lower()
    return not text or text in AUTOMATION_USER_ONLY_TARGETS or text.startswith("chat:")


def _is_once(schedule, tz) -> bool:
    if not isinstance(schedule, str):
        return False
    from src.automations.schedule import parse_schedule
    try:
        return parse_schedule(schedule, tz or None).get("schedule") == "once"
    except Exception:
        return False


def one_off_notify(flat: dict, current=None) -> bool:
    """A notify-only automation with a one-off time that only reaches the user (structured fields only).

    ``current``: the edited automation; true only when the edit makes it one."""
    def state(get_type, get_action, trigger, once, target):
        return ((get_type or "llm") == "action" and get_action == "notify" and (trigger or "schedule") == "schedule"
                and once and reaches_user_only(target))
    target = flat.get("output_target", flat.get("deliver"))
    if current is None:
        return state(flat.get("automation_type"), flat.get("action_name"), flat.get("trigger_type"),
                     _is_once(flat.get("schedule"), flat.get("timezone")), target)
    before = state(current.automation_type, current.action, current.trigger_type,
                   current.schedule == "once", current.output_target)
    after = state(flat.get("automation_type") or current.automation_type,
                  flat.get("action_name") or current.action,
                  flat.get("trigger_type") or current.trigger_type,
                  _is_once(flat["schedule"], flat.get("timezone")) if "schedule" in flat
                  else current.schedule == "once",
                  target if target is not None else current.output_target)
    return after and not before
