"""Ways into an Organise run."""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

ACTION = "organise_tidy"


class EntryError(Exception):
    pass


def lead_persona(params: Dict[str, Any]) -> Optional[str]:
    """Bare persona id of a chat-started Tidy, else None."""
    from src.agent.personas import registry as personas
    raw = str((params or {}).get("persona") or "").strip()
    return (personas.bare_id(raw).lower() or None) if raw else None


def _strings(value: Any, limit: int) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    out = [" ".join(str(v).split())[:300] for v in value if isinstance(v, (str, int)) and str(v).strip()]
    return list(dict.fromkeys(out))[:limit]


def clean_params(params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Checked run params; unknown area refused."""
    params = dict(params or {})
    area = str(params.get("area") or "").strip().lower() or None
    if area is not None and area not in C.ORGANISE_CARD_AREAS:
        raise EntryError(f"No area {area!r}; one of {', '.join(C.ORGANISE_CARD_AREAS)}.")
    out: Dict[str, Any] = {"area": area}
    folder = " ".join(str(params.get("folder") or "").split()).strip().strip("/")
    paths = _strings(params.get("paths"), C.ORGANISE_SCOPE_PATHS)
    if paths:
        out["scope"] = {"paths": paths, "near": not params.get("exact")}
    elif folder:
        out["scope"] = {"folder": folder[:300]}
    lead = lead_persona(params)
    if lead:
        out["lead_persona"] = lead
    sid = str(params.get("session_id") or "").strip()
    if sid and len(sid) <= 100:
        out["session_id"] = sid
    return out


def _preset_manager():
    try:
        from src.data.owner_data import _preset_manager as pm
        return pm()
    except Exception:
        logger.debug("organise: no preset manager (user personas not resolved)", exc_info=True)
        return None


def render(out: Dict[str, Any]) -> str:
    """One-line run result with first findings."""
    text = out.get("summary") or "Organise finished."
    findings = [f for f in out.get("findings") or [] if f][:3]
    if findings:
        text += " Findings: " + "; ".join(findings)
    from src.constants import AUTOMATION_TEXT_CUT_MARKER
    return text if len(text) <= 2000 else text[:2000].rstrip() + AUTOMATION_TEXT_CUT_MARKER


async def run_area(owner, area: Optional[str], record: Dict[str, Any], *, params: Optional[Dict[str, Any]] = None,
                   progress: Optional[Callable[[str], None]] = None, model_call=None,
                   synth_call=None) -> Dict[str, Any]:
    """One engine run into ``record``. EntryError when it cannot run."""
    from src.automations.scheduler import AutomationRunTimeout, note_run_progress, run_stall_guarded
    from src.organise import core as organise
    p = clean_params({**(params or {}), "area": area})

    def say(text: str) -> None:
        note_run_progress()
        if progress is not None:
            progress(text)
    try:
        return await run_stall_guarded(
            organise.run(p["area"], owner, p.get("scope"), p.get("lead_persona"), record, progress=say,
                         preset_manager=_preset_manager(), model_call=model_call, synth_call=synth_call))
    except organise.OrganiseRunError as exc:
        raise EntryError(str(exc))
    except AutomationRunTimeout as exc:
        raise EntryError(str(exc))


async def run_action(owner, *, run_id: Optional[str] = None, params: Optional[Dict[str, Any]] = None,
                     progress_cb: Optional[Callable[[str], None]] = None, model_call=None,
                     synth_call=None) -> Dict[str, Any]:
    """``organise_tidy`` built-in; record kept on run (src/data/housekeeping_runs.py)."""
    from src.data import housekeeping_runs
    from src.organise import core as organise
    p = clean_params(params)
    rec = housekeeping_runs.new_record(p["area"] or "organise")
    if p.get("session_id"):
        rec["session_id"] = p["session_id"]
    from src.automations.scheduler import run_stall_guarded
    try:
        out = await run_stall_guarded(
            organise.run_scheduled(owner, run_id=run_id, params=p, progress_cb=progress_cb, record=rec,
                                   preset_manager=_preset_manager(), model_call=model_call,
                                   synth_call=synth_call))
    except organise.OrganiseRunError as exc:
        raise EntryError(str(exc))
    return out


async def start(owner, params: Optional[Dict[str, Any]] = None, *, scheduler=None) -> Dict[str, Any]:
    """Start owner's "Organise: Tidy" with checked ``params``."""
    from src.data import housekeeping_runs
    p = clean_params(params)
    raw = {"area": p["area"], **({"persona": p["lead_persona"]} if p.get("lead_persona") else {})}
    scope = p.get("scope") or {}
    if scope.get("paths"):
        raw["paths"] = scope["paths"]
        if not scope.get("near"):
            raw["exact"] = True
    elif scope.get("folder"):
        raw["folder"] = scope["folder"]
    if p.get("session_id") and housekeeping_runs.session_owned(owner, p["session_id"]):
        raw["session_id"] = p["session_id"]
    try:
        return await housekeeping_runs.start(owner, ACTION, raw, scheduler=scheduler)
    except housekeeping_runs.RunError as exc:
        raise EntryError(str(exc)) from exc


def _current_persona() -> Optional[str]:
    try:
        from src.agent.personas import registry as personas
        cur = personas.current()
        return personas.bare_id(cur.get("id")) if cur else None
    except Exception:
        return None


async def start_tool(owner, args: Dict[str, Any], session_id: Optional[str] = None) -> Dict[str, Any]:
    """``organise_wiki tidy`` / ``/tidy``: wiki run led by chat persona."""
    params: Dict[str, Any] = {"area": "wiki"}
    if session_id:
        params["session_id"] = str(session_id)
    paths = _strings(args.get("paths"), C.ORGANISE_SCOPE_PATHS) or _strings([args.get("path")], 1)
    if paths:
        params["paths"] = paths
    elif args.get("folder"):
        params["folder"] = str(args.get("folder"))
    lead = _current_persona()
    if lead:
        params["persona"] = lead
    try:
        out = await start(owner, params)
    except EntryError as exc:
        return {"error": str(exc), "exit_code": 1}
    scope = f" ({', '.join(paths)})" if paths else (f" ({params['folder']}/)" if params.get("folder") else "")
    return {"response": f"Tidy{scope} started as a run of \"{out['automation_name']}\" (run {out['run_id'][:8]}): "
                        "cards, clusters, persona lenses, apply, folder index, review jury; its progress card "
                        "shows in this chat, every change has its own Undo. Don't do the same work yourself.",
            "exit_code": 0, "organise_run": out["run_id"], "automation_id": out["automation_id"]}


def outcome(out: Dict[str, Any]) -> Tuple[str, bool]:
    """(result text, ok) of finished run for scheduler."""
    ok = not (out.get("errors") and not out.get("applied"))
    return render(out), ok
