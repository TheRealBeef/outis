"""Server presets per model host (Models window).

Saved presets have a scope:
- ``model`` (a model's tab): that model's own profile keys + ``model``, and its Outis overrides
  (``model_slots``, ``output_caps``) for that model only.
- ``server`` (the Server tab): the router keys (``MODEL_HOST_ROUTER_KEYS``) and the server host options
  ``MODEL_PRESET_HOST_OPTIONS``.
- ``all``: ``snapshot()`` only, the image guard's way back, held in memory for one turn and never stored.
  A stored preset without a scope counts as ``server``.
Apply writes through the normal paths: ``hosts.save_host_options``, ``set_model_slots`` / ``set_model_output_cap``,
``hosts.set_profile`` (a manual change: it ends an auto-fit state; a running server restarts when the profile changes).

Built-in presets (long / vision / max) are per model; their values come from ``profile_estimate.presets`` and an
edit saves an override (``MODEL_PRESET_OVERRIDES_FILE``); Reset to default drops it.

Store: ``MODEL_PRESETS_FILE`` ``{host id: [preset]}``; hosts are admin settings, so presets are per host.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()


class PresetError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _load() -> Dict[str, List[Dict[str, Any]]]:
    try:
        with open(C.MODEL_PRESETS_FILE, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): [p for p in v if isinstance(p, dict) and p.get("id")] for k, v in raw.items()
            if isinstance(v, list)}


def _save(data: Dict[str, List[Dict[str, Any]]]) -> None:
    from core.atomic_io import atomic_write_json
    folder = os.path.dirname(C.MODEL_PRESETS_FILE)
    if folder:
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass
    atomic_write_json(C.MODEL_PRESETS_FILE, data)


def _name(raw: Any) -> str:
    name = " ".join(str(raw or "").split())[:C.MODEL_PRESET_NAME_CHARS]
    if not name:
        raise PresetError("Give the preset a name.")
    return name


def list_presets(ep_id: str) -> List[Dict[str, Any]]:
    with _LOCK:
        rows = _load().get(str(ep_id), [])
    return [_public(p) for p in rows]


def get(ep_id: str, preset_id: str) -> Dict[str, Any]:
    with _LOCK:
        for p in _load().get(str(ep_id), []):
            if p.get("id") == preset_id:
                return dict(p)
    raise PresetError("Preset not found.", 404)


_ROUTER = frozenset(C.MODEL_HOST_ROUTER_KEYS)


def model_keys(profile: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """A model's own profile keys (no router keys, no ``model``)."""
    return {k: v for k, v in (profile or {}).items() if k not in _ROUTER and k != "model"}


def router_keys(profile: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return {k: v for k, v in (profile or {}).items() if k in _ROUTER}


def _short(prof: Dict[str, Any]) -> List[str]:
    bits = []
    if prof.get("max_context"):
        bits.append(f"{round(int(prof['max_context']) / 1000)}k context")
    if prof.get("concurrency"):
        bits.append(f"{prof['concurrency']} concurrent")
    if "vision" in prof:
        bits.append(f"vision {prof.get('vision_max_tokens') or 'on'}" if prof["vision"] else "vision off")
    if prof.get("kv_dtype"):
        bits.append(str(prof["kv_dtype"]))
    if prof.get("spec"):
        bits.append(f"spec {prof['spec']}")
    return bits


def _summary(p: Dict[str, Any]) -> str:
    prof = _profile_of(p)
    opts = p.get("options") or {}
    bits = _short(prof)
    if opts.get("context_window") and not prof.get("max_context"):
        bits.insert(0, f"{round(int(opts['context_window']) / 1000)}k context")
    for key, unit in (("sleep_idle_seconds", "sleep {} s"), ("unload_idle_seconds", "unload {} s"),
                      ("idle_stop_minutes", "stop {} min"), ("models_max", "{} at once")):
        if key in prof:
            bits.append(unit.format(prof[key]))
    n = len((p.get("models") or {}))
    if n and _scope(p) == "all":
        bits.append(f"{n} model override{'s' if n != 1 else ''}")
    elif n:
        m = next(iter((p.get("models") or {}).values()))
        if m.get("slots"):
            bits.append(f"{m['slots']} slots")
        if m.get("output_cap"):
            bits.append(f"output {m['output_cap']}")
    return " · ".join(bits)


def _scope(p: Dict[str, Any]) -> str:
    return p.get("scope") if p.get("scope") in ("model", "server", "all") else "server"


def _profile_of(p: Dict[str, Any]) -> Dict[str, Any]:
    """The profile keys a preset writes: a server preset only the router keys."""
    prof = dict(p.get("profile") or {})
    return router_keys(prof) if _scope(p) == "server" else prof


def _public(p: Dict[str, Any]) -> Dict[str, Any]:
    from src.app.status import _iso
    return {"id": p["id"], "name": p.get("name") or "", "summary": _summary(p), "scope": _scope(p),
            "model": str((p.get("profile") or {}).get("model") or "") if _scope(p) == "model" else "",
            "profile": _profile_of(p), "options": dict(p.get("options") or {}),
            "models": {k: dict(v) for k, v in (p.get("models") or {}).items() if isinstance(v, dict)},
            "created_at": _iso(p.get("created_at")), "updated_at": _iso(p.get("updated_at"))}


def snapshot(ep_id: str, profile: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The host's current server settings: {profile, options, models, scope: all}."""
    from src.models import hosts as mh
    opts = mh.host_options(ep_id)
    models: Dict[str, Dict[str, Any]] = {}
    for mid, n in (opts.get("model_slots") or {}).items():
        models.setdefault(mid, {})["slots"] = n
    for mid, cap in (opts.get("output_caps") or {}).items():
        models.setdefault(mid, {})["output_cap"] = cap
    return {"profile": dict(mh.clean_profile(profile) or {}),
            "options": {k: opts.get(k) for k in C.MODEL_PRESET_HOST_OPTIONS if k in opts},
            "models": models, "scope": "all"}


def _scoped(ep_id: str, profile: Optional[Dict[str, Any]], model: str) -> Dict[str, Any]:
    """``model`` set: that model's keys + its overrides; else the router keys + host options."""
    full = snapshot(ep_id, profile)
    if model:
        prof = {**model_keys(full["profile"]), "model": model}
        mine = full["models"].get(model)
        return {"profile": prof, "options": {}, "models": {model: mine} if mine else {}, "scope": "model"}
    return {"profile": router_keys(full["profile"]), "options": full["options"], "models": {}, "scope": "server"}


def save(ep_id: str, name: Any, profile: Optional[Dict[str, Any]], model: str = "") -> Dict[str, Any]:
    """New preset of the host's settings now: ``model`` = a model's preset (its keys of ``profile``), else the
    server's (router keys + host options). ``profile`` = the form's values ({} / None without a profile)."""
    preset = {"id": uuid.uuid4().hex[:12], "name": _name(name), **_scoped(ep_id, profile, str(model or "")),
              "created_at": time.time(), "updated_at": time.time()}
    with _LOCK:
        data = _load()
        rows = data.setdefault(str(ep_id), [])
        if len(rows) >= C.MODEL_PRESETS_MAX:
            raise PresetError(f"At most {C.MODEL_PRESETS_MAX} presets per host; delete one first.")
        rows.append(preset)
        _save(data)
    logger.info("Host %s: preset %r saved", ep_id, preset["name"])
    return _public(preset)


def update(ep_id: str, preset_id: str, name: Any = None, profile: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Rename and / or new values (``profile``, kept to the preset's scope)."""
    new = _name(name) if name is not None else None
    with _LOCK:
        data = _load()
        for p in data.get(str(ep_id), []):
            if p.get("id") == preset_id:
                if new is not None:
                    p["name"] = new
                if profile is not None:
                    old = p.get("profile") or {}
                    if _scope(p) == "model":
                        p["profile"] = {**model_keys(profile), "model": old.get("model") or ""}
                    elif _scope(p) == "server":
                        p["profile"] = router_keys(profile)
                    else:
                        p["profile"] = dict(profile)
                p["updated_at"] = time.time()
                _save(data)
                return _public(p)
    raise PresetError("Preset not found.", 404)


def rename(ep_id: str, preset_id: str, name: Any) -> Dict[str, Any]:
    return update(ep_id, preset_id, name=name)


def delete(ep_id: str, preset_id: str) -> None:
    with _LOCK:
        data = _load()
        rows = data.get(str(ep_id), [])
        keep = [p for p in rows if p.get("id") != preset_id]
        if len(keep) == len(rows):
            raise PresetError("Preset not found.", 404)
        data[str(ep_id)] = keep
        _save(data)


def forget_host(ep_id: str) -> None:
    with _LOCK:
        data = _load()
        if data.pop(str(ep_id), None) is not None:
            _save(data)
        over = _load_overrides()
        if over.pop(str(ep_id), None) is not None:
            _save_overrides(over)


def _load_overrides() -> Dict[str, Dict[str, Dict[str, Dict[str, Any]]]]:
    try:
        with open(C.MODEL_PRESET_OVERRIDES_FILE, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _save_overrides(data: Dict[str, Any]) -> None:
    from core.atomic_io import atomic_write_json
    folder = os.path.dirname(C.MODEL_PRESET_OVERRIDES_FILE)
    if folder:
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass
    atomic_write_json(C.MODEL_PRESET_OVERRIDES_FILE, data)


def _builtin_id(preset_id: str) -> str:
    if preset_id not in C.MODEL_BUILTIN_PRESET_NAMES:
        raise PresetError("Not a built-in preset.", 404)
    return preset_id


def _model_word(model: Any) -> str:
    from src.models import hosts as mh
    key = str(model or "")
    if not key or not mh._PROFILE_WORD_RE.match(key):
        raise PresetError("model: not a model of this host")
    return key


def save_builtin(ep_id: str, model: Any, preset_id: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    """Edit a built-in preset of ``model``: its values become ``profile`` (that model's keys)."""
    pid, key = _builtin_id(preset_id), _model_word(model)
    values = model_keys(profile)
    if not values:
        raise PresetError("Nothing to keep: set at least one value.")
    with _LOCK:
        data = _load_overrides()
        data.setdefault(str(ep_id), {}).setdefault(key, {})[pid] = {"profile": values, "updated_at": time.time()}
        _save_overrides(data)
    logger.info("Host %s: built-in preset %s of %s edited", ep_id, pid, key)
    return {"id": pid, "model": key, "profile": values, "edited": True}


def reset_builtin(ep_id: str, model: Any, preset_id: str) -> bool:
    """Reset to default: drop the edit. True when there was one."""
    pid, key = _builtin_id(preset_id), _model_word(model)
    with _LOCK:
        data = _load_overrides()
        rows = (data.get(str(ep_id)) or {}).get(key) or {}
        if rows.pop(pid, None) is None:
            return False
        if not rows:
            data[str(ep_id)].pop(key, None)
        _save_overrides(data)
    return True


def _builtin_label(pid: str, prof: Dict[str, Any]) -> str:
    return f"{C.MODEL_BUILTIN_PRESET_NAMES.get(pid, pid)}: {' · '.join(_short(prof)) or 'no values'}"


def builtin_rows(ep_id: str, model: str, defaults: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``defaults`` (profile_estimate.presets rows) with this model's edits on top."""
    over = ((_load_overrides().get(str(ep_id)) or {}).get(model) or {})
    out = []
    for d in defaults or []:
        pid = str(d.get("id") or "")
        base = dict(d.get("profile") or {})
        edit = (over.get(pid) or {}).get("profile")
        prof = dict(edit) if isinstance(edit, dict) else base
        out.append({"id": pid, "name": C.MODEL_BUILTIN_PRESET_NAMES.get(pid, d.get("label") or pid),
                    "label": _builtin_label(pid, prof) if edit else (d.get("label") or _builtin_label(pid, prof)),
                    "summary": " · ".join(_short(prof)), "profile": prof, "default_profile": base,
                    "edited": isinstance(edit, dict), "builtin": True})
    return out


def with_builtins(ep_id: str, view: Dict[str, Any], defaults_for) -> Dict[str, Any]:
    """Built-in presets on each catalogue row (``models[].presets``) and the profile model's (``presets``).
    ``defaults_for(settings, native_context, memory, history, family)`` -> profile_estimate.presets rows."""
    prof = view.get("profile") or {}
    top = str((view.get("model") or {}).get("key") or (view.get("model") or {}).get("id") or prof.get("model") or "")
    models = []
    for m in view.get("models") or []:
        key = str(m.get("key") or m.get("id") or "")
        own = key == top
        defaults = defaults_for(prof if own else (m.get("settings") or {}), m.get("native_context"),
                                m.get("memory") or (view.get("memory") if own else None),
                                view.get("history") if own else None, m.get("family"))
        models.append({**m, "presets": builtin_rows(ep_id, key, defaults)})
    native = (view.get("model") or {}).get("native_context")
    family = (view.get("model") or {}).get("family") or next(
        (m.get("family") for m in view.get("models") or [] if str(m.get("key") or m.get("id") or "") == top), None)
    top_rows = builtin_rows(ep_id, top, defaults_for(prof, native, view.get("memory"), view.get("history"),
                                                     family)) if top else []
    return {**view, "models": models, "presets": top_rows}


async def apply(ep: Any, preset_id: str, current_profile: Optional[Dict[str, Any]],
                view: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Write a preset. ``current_profile`` = the server's next-start profile (None: no profile host / unread);
    ``view`` = the profile view (a model preset is compared with that model's own settings).

    Returns {"options", "models", "profile": set_profile answer or None, "changed": [profile keys]}.
    Raises PresetError, ValueError (bad stored value) or hosts.ActionError (control endpoint)."""
    ep_id = str(getattr(ep, "id", "") or "")
    p = get(ep_id, preset_id)
    out = await apply_snapshot(ep, p, current_profile, view=view)
    logger.info("Host %s: preset %r applied%s", ep_id, p.get("name"),
                f" (profile: {', '.join(out['changed'])})" if out["changed"] else "")
    return out


def vision_presets(ep_id: str) -> List[Dict[str, Any]]:
    """The host's presets whose server profile has vision on (image guard choices)."""
    return [p for p in list_presets(ep_id)
            if _scope(p) in ("model", "all") and (p.get("profile") or {}).get("vision") is True]


def _base_for(key: str, current: Dict[str, Any], view: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What ``key``'s settings are now: the flat profile for the profile's model, else its catalogue row's."""
    if not key or key == current.get("model") or not view:
        return current
    row = next((m for m in view.get("models") or [] if (m.get("key") or m.get("id")) == key), None)
    if row is None:
        return current
    return {**(row.get("settings") or {}), **router_keys(current), "model": key}


async def apply_snapshot(ep: Any, p: Dict[str, Any], current_profile: Optional[Dict[str, Any]],
                         view: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Write a {profile, options, models, scope} snapshot (a preset, or ``snapshot()`` to put a host back).
    Scope ``model`` touches only that model's overrides, ``server`` none of them, ``all`` every one."""
    from src.models import hosts as mh
    ep_id = str(getattr(ep, "id", "") or "")
    scope = _scope(p)
    opts = {k: v for k, v in (p.get("options") or {}).items() if k in C.MODEL_PRESET_HOST_OPTIONS} \
        if scope != "model" else {}
    saved = snapshot(ep_id, None)
    models = p.get("models") or {}
    want_slots = {m: v["slots"] for m, v in models.items() if v.get("slots")}
    want_caps = {m: v["output_cap"] for m, v in models.items() if v.get("output_cap")}
    out: Dict[str, Any] = {"options": opts, "models": models, "profile": None, "changed": []}
    if opts:
        mh.save_host_options(ep_id, opts)
    profile = _profile_of(p)
    if scope == "all":
        mids = set((saved["models"] or {}).keys()) | set(models.keys())
    elif scope == "model":
        mids = {str(profile.get("model") or "")} - {""}
    else:
        mids = set()
    for mid in mids:
        if (saved["models"].get(mid) or {}).get("slots") != want_slots.get(mid):
            mh.set_model_slots(ep_id, mid, want_slots.get(mid) or "auto")
        if (saved["models"].get(mid) or {}).get("output_cap") != want_caps.get(mid):
            mh.set_model_output_cap(ep_id, mid, want_caps.get(mid) or "auto")
    if profile and current_profile is not None:
        key = str(profile.get("model") or "")
        top = (view or {}).get("model") or {}
        cur = str(current_profile.get("model") or top.get("key") or top.get("id") or "")
        base = _base_for(key, {**current_profile, "model": cur} if cur else current_profile, view)
        changes = {k: v for k, v in profile.items() if k != "model" and base.get(k) != v}
        other = bool(key) and key != cur
        if other and (changes or view is None):
            changes["model"] = key
        if changes:
            mh.profile_changes(changes)
            out["profile"] = await mh.set_profile(ep, changes, source="user")
            out["changed"] = sorted(changes)
    return out
