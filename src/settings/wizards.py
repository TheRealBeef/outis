"""Guided set-up wizard framework."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from src.constants import WIZARD_DEFS_DIR, WIZARD_TTL_HOURS
from src.settings.read import setting

STEP_MODES = ("static", "starters", "model", "review", "custom")
CUSTOM_RENDERERS: tuple = ()
STEP_PREPARERS = ("host_models",)
WIZARD_KINDS = ("setup", "create")
RUNS_IN = ("modal", "chat")
PREVIEW_KINDS = ("fields", "draft", "custom")
FINISH_HANDLERS = ("chat", "persona", "research_project", "mcp_server", "email_account",
                   "automation_chat", "ticktick", "model_host",
                   "none")
_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,39}$")
_PLACEHOLDER_RE = re.compile(r"\{([a-z][a-z0-9_]*)\}")


# ── definitions ───────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _load() -> Tuple[Dict[str, Any], ...]:
    out = []
    try:
        names = sorted(os.listdir(WIZARD_DEFS_DIR))
    except OSError:
        names = []
    for name in names:
        if not name.endswith(".json"):
            continue
        with open(os.path.join(WIZARD_DEFS_DIR, name), encoding="utf-8") as fh:
            out.append(_with_setting_options(json.load(fh)))
    out.sort(key=lambda d: (d.get("order", 100), d.get("id", "")))
    return tuple(out)


def _with_setting_options(defn: Dict[str, Any]) -> Dict[str, Any]:
    """``default_setting`` questions take setting's options."""
    from src.settings.schema import CHOICES
    for step in defn.get("steps") or []:
        for q in step.get("questions") or []:
            key = q.get("default_setting")
            if not key or key not in CHOICES:
                continue
            notes = q.get("option_descriptions") or {}
            blank = [o for o in q.get("options") or [] if o.get("value") == ""][:1]
            q["options"] = blank + [{"label": label, "value": value,
                                     **({"description": notes[value]} if value in notes else {})}
                                    for value, label in CHOICES[key] if value != ""]
            if not any(o["label"] == q.get("default") for o in q["options"]):
                q["default"] = q["options"][0]["label"] if q["options"] else q.get("default")
    return defn


def hideable(defn: Dict[str, Any]) -> bool:
    """Setup wizards never hidden; opt out via ``"hideable": false``."""
    return defn.get("kind") != "setup" and defn.get("hideable", True) is not False


def definitions() -> List[Dict[str, Any]]:
    return [dict(d) for d in _load()]


def get(wizard_id: str) -> Optional[Dict[str, Any]]:
    for d in _load():
        if d.get("id") == wizard_id:
            return d
    return None


def public(defn: Dict[str, Any], overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Browser view; model instructions stay server-side."""
    out = {k: v for k, v in defn.items() if k not in ("model", "_comment", "steps")}
    out["has_model"] = bool(defn.get("model"))
    ov = (overrides or {}).get(defn.get("id"), {})
    out["hideable"] = hideable(defn)
    out["hidden"] = bool(ov.get("hidden")) and out["hideable"]
    defaults = ov.get("defaults") or {}
    steps = []
    for step in defn.get("steps") or []:
        step = dict(step)
        if step.get("questions"):
            qs = []
            for q in step["questions"]:
                q = dict(q)
                if q.get("default_setting"):
                    label = _setting_default(q)
                    if label is not None:
                        q["default"] = label
                elif q.get("id") in defaults:
                    q["shipped_default"] = q.get("default")
                    q["default"] = defaults[q["id"]]
                if q.get("kind") == "yes_no" and q.get("default") not in (None, ""):
                    fitted = _fit_default(q, q["default"])
                    if fitted is not None:
                        q["default"] = fitted
                qs.append(q)
            step["questions"] = qs
        steps.append(step)
    out["steps"] = steps
    return out


# ── per-install overrides ─────────────────────────────────────────────────

def _norm_label(value: Any) -> str:
    return re.sub(r"[\s-]+", "_", str(value or "").strip().lower())


def _setting_default(q: Dict[str, Any]) -> Optional[Any]:
    """Option label for setting's value, or value itself."""
    from src.settings.store import get_setting
    value = get_setting(q["default_setting"])
    if value is None or value == "":
        return None
    options = q.get("options") or []
    if not options:
        return value
    hit = next((o["label"] for o in options if "value" in o and o["value"] == value), None)
    if hit is not None:
        return hit
    want = _norm_label(value)
    return next((o["label"] for o in options if _norm_label(o.get("label")) == want), None)


def overridable_questions(defn: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Static, non-secret questions not read from a tool setting."""
    return [q for s in defn.get("steps") or [] if s.get("mode") == "static"
            for q in s.get("questions") or [] if not q.get("secret") and not q.get("default_setting")]


def _fit_default(q: Dict[str, Any], value: Any) -> Any:
    from src.agent import ask_user_form
    try:
        return ask_user_form.normalize_question({**q, "default": value}, 1, set()).get("default")
    except ask_user_form.AskFormError:
        return None


def clean_overrides(value: Any, *, strict: bool = True) -> Dict[str, Any]:
    """Stored ``wizard_overrides``, known entries only. ``strict`` raises ValueError."""
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        if strict:
            raise ValueError("wizard_overrides must map wizard ids to {hidden, defaults}")
        return {}
    out: Dict[str, Any] = {}

    def bad(msg: str) -> None:
        if strict:
            raise ValueError(msg)

    for wid, entry in value.items():
        defn = get(str(wid))
        if defn is None:
            bad(f"wizard_overrides: no wizard called {wid}")
            continue
        if not isinstance(entry, dict) or set(entry) - {"hidden", "defaults"}:
            bad(f"wizard_overrides.{wid} takes hidden and defaults only")
            continue
        clean: Dict[str, Any] = {}
        hidden = entry.get("hidden", False)
        if not isinstance(hidden, bool):
            bad(f"wizard_overrides.{wid}.hidden must be true or false")
        elif hidden and not hideable(defn):
            bad(f"{defn.get('title')} cannot be hidden")
        elif hidden:
            clean["hidden"] = True
        defaults = entry.get("defaults") or {}
        if not isinstance(defaults, dict):
            bad(f"wizard_overrides.{wid}.defaults must map question ids to values")
            defaults = {}
        questions = {q.get("id"): q for q in overridable_questions(defn)}
        kept: Dict[str, Any] = {}
        for qid, raw in defaults.items():
            q = questions.get(qid)
            if q is None:
                bad(f"wizard_overrides.{wid}: no question {qid} with a default to change")
                continue
            if raw is None or raw == "" or raw == []:
                continue
            fitted = _fit_default(q, raw)
            if fitted is None:
                bad(f"wizard_overrides.{wid}.{qid}: {raw!r} does not fit \"{q.get('question')}\"")
                continue
            if fitted != _fit_default(q, q.get("default")):
                kept[qid] = fitted
        if kept:
            clean["defaults"] = kept
        if clean:
            out[str(wid)] = clean
    return out


def overrides() -> Dict[str, Any]:
    """Saved ``wizard_overrides``, stale entries dropped."""
    try:
        return clean_overrides(setting("wizard_overrides"), strict=False)
    except Exception:
        return {}


def step_ids(defn: Dict[str, Any]) -> List[str]:
    return [s["id"] for s in defn.get("steps") or []]


def _question_ids(defn: Dict[str, Any]) -> List[str]:
    return [q.get("id") for s in defn.get("steps") or [] for q in s.get("questions") or []]


def validate_definition(defn: Dict[str, Any]) -> List[str]:
    """Problems with one definition ([] when sound)."""
    from src.agent import ask_user_form
    wid = str(defn.get("id") or "?")
    problems: List[str] = []
    if not _ID_RE.match(wid):
        problems.append(f"{wid}: bad id")
    for key in ("title", "description", "area"):
        if not str(defn.get(key) or "").strip():
            problems.append(f"{wid}: missing {key}")
    if defn.get("kind") not in WIZARD_KINDS:
        problems.append(f"{wid}: kind must be one of {WIZARD_KINDS}")
    if not isinstance(defn.get("hideable", True), bool):
        problems.append(f"{wid}: hideable must be true or false")
    runs_in = defn.get("runs_in")
    if runs_in not in RUNS_IN:
        problems.append(f"{wid}: runs_in must be one of {RUNS_IN}")
    available = defn.get("available", True)
    if not available:
        if not defn.get("unavailable_note"):
            problems.append(f"{wid}: an unavailable wizard needs unavailable_note")
        return problems
    steps = defn.get("steps") or []
    if not steps:
        problems.append(f"{wid}: no steps")
    ids = [s.get("id") for s in steps]
    if len(set(ids)) != len(ids):
        problems.append(f"{wid}: duplicate step ids")
    qids: List[str] = []
    questions: Dict[str, Dict[str, Any]] = {}
    for s in steps:
        sid = s.get("id") or "?"
        problems.extend(_when_problems(wid, sid, s.get("when"), questions))
        if not s.get("label"):
            problems.append(f"{wid}.{sid}: missing label")
        mode = s.get("mode")
        if mode not in STEP_MODES:
            problems.append(f"{wid}.{sid}: mode must be one of {STEP_MODES}")
        if mode == "static":
            if not s.get("questions"):
                problems.append(f"{wid}.{sid}: a static step needs questions")
            used: set = set()
            for n, q in enumerate(s.get("questions") or [], 1):
                if not q.get("id"):
                    problems.append(f"{wid}.{sid}: question {n} needs an id")
                try:
                    questions[q.get("id")] = ask_user_form.normalize_question(q, n, used)
                except ask_user_form.AskFormError as exc:
                    problems.append(f"{wid}.{sid}: {exc}")
                if q.get("default_setting"):
                    from src.settings.store import DEFAULT_SETTINGS
                    if q["default_setting"] not in DEFAULT_SETTINGS:
                        problems.append(f"{wid}.{sid}: default_setting {q['default_setting']} is not a setting")
                qids.append(q.get("id"))
        if s.get("prepare") is not None and (mode != "static" or s.get("prepare") not in STEP_PREPARERS):
            problems.append(f"{wid}.{sid}: prepare must be one of {STEP_PREPARERS} on a static step")
        if mode == "custom" or (mode == "review" and s.get("renderer")):
            if s.get("renderer") not in CUSTOM_RENDERERS:
                problems.append(f"{wid}.{sid}: renderer must be one of {CUSTOM_RENDERERS}")
            if runs_in != "modal":
                problems.append(f"{wid}.{sid}: custom steps run in the dialog (runs_in {RUNS_IN[0]})")
        if mode == "model" and runs_in != "chat":
            problems.append(f"{wid}.{sid}: model steps need runs_in chat")
        if mode == "starters" and runs_in != "chat":
            problems.append(f"{wid}.{sid}: the starter gallery runs before a chat")
    if len(set(qids)) != len(qids):
        problems.append(f"{wid}: duplicate question ids")
    if not steps or steps[-1].get("mode") != "review":
        problems.append(f"{wid}: the last step must be the review")
    preview = defn.get("preview") or {}
    if preview.get("kind") not in PREVIEW_KINDS:
        problems.append(f"{wid}: preview kind must be one of {PREVIEW_KINDS}")
    if preview.get("kind") == "custom" and preview.get("renderer") not in CUSTOM_RENDERERS:
        problems.append(f"{wid}: a custom preview needs a renderer of {CUSTOM_RENDERERS}")
    for f in preview.get("fields") or []:
        if f.get("from") not in qids:
            problems.append(f"{wid}: preview field {f.get('label')} reads unknown answer {f.get('from')}")
    finish = defn.get("finish") or {}
    if finish.get("handler") not in FINISH_HANDLERS:
        problems.append(f"{wid}: finish handler must be one of {FINISH_HANDLERS}")
    for name in _PLACEHOLDER_RE.findall(str(finish.get("kickoff") or "")):
        if name not in qids:
            problems.append(f"{wid}: kickoff placeholder {{{name}}} has no question")
    if runs_in == "chat":
        model = defn.get("model") or {}
        if not str(model.get("instructions") or "").strip() and model.get("instructions_from") != "automation":
            problems.append(f"{wid}: a chat wizard needs model instructions")
        if not isinstance(model.get("tools"), list):
            problems.append(f"{wid}: a chat wizard lists its tools")
        if not any(s.get("mode") in ("model", "review") for s in steps):
            problems.append(f"{wid}: a chat wizard needs a model step")
    return problems


def _when_problems(wid: str, sid: str, when: Any, earlier: Dict[str, Dict[str, Any]]) -> List[str]:
    """Step shown only for some answers."""
    if when is None:
        return []
    if not isinstance(when, dict) or set(when) != {"question", "is"}:
        return [f"{wid}.{sid}: when needs exactly question and is"]
    q = earlier.get(when.get("question"))
    if q is None:
        return [f"{wid}.{sid}: when reads {when.get('question')}, not a question of an earlier step"]
    labels = {"Yes", "No"} if q.get("kind") == "yes_no" else {o["label"] for o in q.get("options") or []}
    wanted = when["is"] if isinstance(when["is"], list) else [when["is"]]
    bad = [w for w in wanted if w not in labels]
    return [f"{wid}.{sid}: when value {b!r} is not an option of {q['id']}" for b in bad]


def step_shown(step: Dict[str, Any], answers: Dict[str, Any]) -> bool:
    """Whether ``when`` step applies to answers."""
    when = step.get("when")
    if not when:
        return True
    wanted = when["is"] if isinstance(when["is"], list) else [when["is"]]
    value = answers.get(when["question"])
    values = value if isinstance(value, list) else [value]
    return any(v in wanted for v in values)


def validate_all() -> List[str]:
    problems: List[str] = []
    seen = set()
    for d in _load():
        if d.get("id") in seen:
            problems.append(f"{d.get('id')}: duplicate wizard id")
        seen.add(d.get("id"))
        problems.extend(validate_definition(d))
    return problems


# ── chat state ────────────────────────────────────────────────────────────

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _row(db, owner: Any, session_id: str):
    from core.database import Session
    if not session_id:
        return None
    q = db.query(Session)
    if owner:
        q = q.filter(Session.owner == owner)
    else:
        # No owner never means every chat
        from core.owner_identity import auth_disabled
        if not auth_disabled():
            return None
    return q.filter(Session.id == str(session_id)).first()


def _parse(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    try:
        value = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    if not isinstance(value, dict):
        return None
    defn = get(str(value.get("kind") or ""))
    if defn is None or defn.get("runs_in") != "chat":
        return None
    try:
        started = datetime.fromisoformat(str(value.get("started_at")))
    except (TypeError, ValueError):
        return None
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    if _now() - started > timedelta(hours=WIZARD_TTL_HOURS):
        return None
    if value.get("step") not in step_ids(defn):
        value["step"] = first_chat_step(defn)
    return value


def first_chat_step(defn: Dict[str, Any]) -> str:
    """First chat step after dialog's static steps."""
    for s in defn.get("steps") or []:
        if s.get("mode") in ("model", "review"):
            return s["id"]
    return step_ids(defn)[-1]


def _clean_answers(answers: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not isinstance(answers, dict):
        return out
    for key, value in list(answers.items())[:40]:
        if not isinstance(key, str) or not re.match(r"^[a-z][a-z0-9_-]{0,39}$", key):
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = value if not isinstance(value, str) else value[:2000]
        elif isinstance(value, list):
            out[key] = [str(v)[:300] for v in value[:20]]
    return out


def start(owner: Any, session_id: str, wizard_id: str, *, starter: Optional[str] = None,
          answers: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Put owner's chat in chat wizard; None if not theirs or no such wizard."""
    from core.database import SessionLocal
    defn = get(wizard_id)
    if defn is None or defn.get("runs_in") != "chat" or not defn.get("available", True):
        return None
    st: Dict[str, Any] = {"kind": wizard_id, "started_at": _now().isoformat(), "step": first_chat_step(defn)}
    if starter:
        from src.automations import starters as automation_starters
        if wizard_id != "automation" or automation_starters.get(starter) is None:
            return None
        st["starter"] = starter
    clean = _clean_answers(answers)
    if clean:
        st["answers"] = clean
    with SessionLocal() as db:
        row = _row(db, owner, session_id)
        if row is None:
            return None
        row.wizard = json.dumps(st)
        db.commit()
        return st


def stop(owner: Any, session_id: str) -> bool:
    from core.database import SessionLocal
    with SessionLocal() as db:
        row = _row(db, owner, session_id)
        if row is None:
            return False
        if row.wizard:
            row.wizard = None
            db.commit()
        return True


def state(owner: Any, session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Live wizard state of owner's chat (None: no wizard)."""
    from core.database import SessionLocal
    if not session_id:
        return None
    with SessionLocal() as db:
        try:
            row = _row(db, owner, session_id)
            return _parse(getattr(row, "wizard", None)) if row is not None else None
        except Exception:
            return None


def set_step(owner: Any, session_id: Optional[str], step: str) -> Optional[Dict[str, Any]]:
    """Move chat wizard to ``step`` (ignored if unknown). Returns state, None without wizard."""
    from core.database import SessionLocal
    if not session_id:
        return None
    with SessionLocal() as db:
        row = _row(db, owner, session_id)
        st = _parse(getattr(row, "wizard", None)) if row is not None else None
        if st is None:
            return None
        defn = get(st["kind"]) or {}
        step = str(step or "").strip().lower()
        if step in step_ids(defn) and step != st.get("step"):
            st["step"] = step
            row.wizard = json.dumps(st)
            db.commit()
        return st


def public_state(st: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not st:
        return {"active": False}
    defn = get(st["kind"]) or {}
    steps = [{"id": s["id"], "label": s["label"], "mode": s.get("mode")} for s in defn.get("steps") or []]
    ids = [s["id"] for s in steps]
    index = ids.index(st["step"]) if st.get("step") in ids else 0
    out = {"active": True, "wizard": st["kind"], "title": defn.get("title", ""), "steps": steps,
           "step": st.get("step"), "index": index, "total": len(steps), "started_at": st.get("started_at")}
    if st.get("starter"):
        from src.automations import starters as automation_starters
        starter = automation_starters.get(st["starter"]) or {}
        out["starter"] = {"id": st["starter"], "title": starter.get("title", "")}
    return out


def tools_for(owner: Any, session_id: Optional[str]) -> Tuple[str, ...]:
    """Tools a chat wizard's turns always offer."""
    st = state(owner, session_id)
    if st is None:
        return ()
    defn = get(st["kind"]) or {}
    return tuple(dict.fromkeys(["ask_user", *((defn.get("model") or {}).get("tools") or [])]))


WIZARD_READ_TOOLS = ("manage_memory",)


def read_tools_for(owner: Any, session_id: Optional[str]) -> Tuple[str, ...]:
    """Read-only tools a chat wizard's turns also offer."""
    tools = tools_for(owner, session_id)
    return tuple(t for t in WIZARD_READ_TOOLS if t not in tools) if tools else ()


def on_draft_preview(owner: Any, session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Draft card proposed / updated: review from last question step (or starter)."""
    st = state(owner, session_id)
    if st is None:
        return None
    defn = get(st["kind"]) or {}
    ids = step_ids(defn)
    review = next((s["id"] for s in defn.get("steps") or [] if s.get("mode") == "review"), ids[-1])
    here = ids.index(st["step"]) if st.get("step") in ids else 0
    if st.get("starter") or here >= ids.index(review) - 1:
        return set_step(owner, session_id, review)
    return st


# ── per-turn instructions ─────────────────────────────────────────────────

def _instructions(defn: Dict[str, Any]) -> str:
    model = defn.get("model") or {}
    if model.get("instructions_from") == "automation":
        from src.automations import wizard as automation_wizard
        return automation_wizard.INSTRUCTIONS
    return str(model.get("instructions") or "")


def context_message(owner: Any, session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Late system message of chat wizard turn (shipped text + step list)."""
    st = state(owner, session_id)
    if st is None:
        return None
    defn = get(st["kind"]) or {}
    lines = [_instructions(defn).rstrip(), "", "### Steps (progress strip)"]
    manual_lines = _manual_lines(st["kind"])
    current = st.get("step")
    for n, s in enumerate(defn.get("steps") or [], 1):
        if s.get("mode") == "starters":
            note = "picked in a dialog before this chat" if st.get("starter") else "skipped: the user describes it"
        elif s.get("mode") == "static":
            note = "answered in a dialog before this chat; answers in the first message"
        else:
            note = s.get("hint") or ""
        mark = "  <- current" if s["id"] == current else ""
        lines.append(f"{n}. {s['id']}: {s['label']}" + (f" ({note})" if note else "") + mark)
    lines.append("Asking about a step: ask_user `questions` with `wizard_step` = that step's id; one step per card.")
    if st.get("starter"):
        from src.automations import starters as automation_starters
        starter = automation_starters.get(st["starter"]) or {}
        slots = {q.get("id") for q in starter.get("questions") or []}
        fill = {k: v for k, v in (st.get("answers") or {}).items() if k in slots and v not in (None, "", [])}
        lines += ["", f"### Starting point: {starter.get('title', st['starter'])}",
                  "The user picked this starter and answered its questions; these fields are set. Keep them, ask "
                  "only about what is missing or unclear, then create with this call plus the fields that changed:",
                  "save_automation " + json.dumps({"action": "create", "starter": st["starter"], "fill": fill},
                                                  ensure_ascii=False)]
    lines += manual_lines
    return {"role": "system", "content": "\n".join(lines), "_placement": "late"}


def _manual_lines(wizard_id: str) -> List[str]:
    """wizard's manual section (src/vault/manual/map.py), bounded; [] if none."""
    from src.constants import WIZARD_MANUAL_CHARS
    try:
        from src.vault.manual import map as manual_map
        sec = manual_map.item_section("wizard", wizard_id, chars=WIZARD_MANUAL_CHARS)
    except Exception:
        return []
    if not sec:
        return []
    return ["", f"### Manual ({sec['id']}; read more with find_wiki action=read)", sec["text"]]
