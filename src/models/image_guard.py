"""image-capability guard.

Image work for a model that cannot see images pauses on a card ("This needs a model that can see
images"): switch the chat to an image-capable model or server preset, or continue without the images.
Signals are structured only: attachment MIME types (chat send) and image blocks in tool results (agent
loop, NInfer without ``--vision``). ``image_model_fallback`` (Settings > Roles > Vision, set by the card's
Always button) skips the card: the turn runs on that model, or the chat's host runs that server preset,
and the chat / host goes back after the turn. While the card waits, a status record says
"Waiting for you: image-capable model".
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

TITLE = "This needs a model that can see images"
SKIP_LABEL = "Continue without the images"
_KINDS = ("model", "preset")


# ── setting ───────────────────────────────────────────────────────────────


def parse_fallback(value: Any) -> Optional[Dict[str, str]]:
    """``model:<endpoint id>|<model>`` / ``preset:<host id>|<preset id>`` -> dict; else None."""
    text = str(value or "").strip()
    kind, sep, rest = text.partition(":")
    if not sep or kind not in _KINDS:
        return None
    first, sep, second = rest.partition("|")
    if not sep or not first.strip() or not second.strip():
        return None
    if kind == "model":
        return {"kind": "model", "endpoint_id": first.strip(), "model": second.strip()}
    return {"kind": "preset", "host_id": first.strip(), "preset_id": second.strip()}


def clean_setting(key: str, value: Any) -> str:
    text = str(value or "").strip()
    if text and (len(text) > 400 or parse_fallback(text) is None):
        raise ValueError("Image fallback must be empty, model:<endpoint id>|<model> or "
                         f"preset:<host id>|<preset id> ({key})")
    return text


def fallback_setting() -> Optional[Dict[str, str]]:
    from src.settings.read import setting
    try:
        return parse_fallback(setting(C.IMAGE_GUARD_FALLBACK_SETTING))
    except Exception:
        return None


def choice_value(choice: Dict[str, Any]) -> str:
    if choice.get("kind") == "preset":
        return f"preset:{choice['host_id']}|{choice['preset_id']}"
    return f"model:{choice['endpoint_id']}|{choice['model']}"


# ── capability ────────────────────────────────────────────────────────────


def ninfer_sees(url: str, model: str) -> Optional[bool]:
    """NInfer probe evidence (``modalities.vision``) for the route; None when not a known NInfer route."""
    from src.models import reasoning_effort as reff
    ev = reff.cached_evidence(url or "", model or "")
    if isinstance(ev, dict) and ev.get("server") == "ninfer":
        return reff.ninfer_vision(url or "", model or "")
    return None


async def sees_images(url: str, model: str, headers: Optional[Dict[str, str]] = None, *,
                      model_sees: Optional[Callable[[str, str], bool]] = None) -> bool:
    """Can ``model`` at ``url`` take image input? NInfer: the server's vision flag (probed when unknown);
    else ``model_sees(model, url)`` (the chat's endpoint report / model name check), False without one."""
    from src.models import reasoning_effort as reff
    known = ninfer_sees(url, model)
    if known is None and url and reff.is_ninfer_route(url, model):
        try:
            await reff.probe_reasoning_support(url, model, headers)
        except Exception:
            logger.debug("image guard: probe failed for %s", model, exc_info=True)
        known = ninfer_sees(url, model)
    if known is not None:
        return known
    if model_sees is None:
        return False
    return bool(await asyncio.to_thread(model_sees, model or "", url or ""))


def _sees_cached(url: str, model: str, name_sees: Optional[Callable[[str], bool]]) -> bool:
    """No-network check for listing choices: NInfer evidence, else ``name_sees(model)`` (None: no)."""
    known = ninfer_sees(url, model)
    if known is not None:
        return known
    return bool(name_sees(model)) if name_sees is not None else False


def image_upload_ids(att_ids: Iterable[str], upload_handler: Any, owner: Optional[str]) -> List[str]:
    """Attachments that are images (stored MIME type / image file type)."""
    out = []
    for att_id in att_ids or ():
        try:
            info = upload_handler.resolve_upload(att_id, owner=owner)
        except Exception:
            info = None
        if not info:
            continue
        mime = str(info.get("mime") or "").lower()
        if mime.startswith("image/") or upload_handler.is_image_file(info.get("name") or "", mime):
            out.append(str(att_id))
    return out


# ── choices ───────────────────────────────────────────────────────────────


def _endpoint_rows(owner: Optional[str]) -> list:
    from core.database import ModelEndpoint, SessionLocal
    with SessionLocal() as db:
        q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)  # noqa: E712
        if owner:
            from core.deps import owner_filter
            q = owner_filter(q, ModelEndpoint, owner)
        rows = q.all()
        for row in rows:
            db.expunge(row)
        return rows


def _model_choice(owner: Optional[str], endpoint_id: str, model: str) -> Optional[Dict[str, Any]]:
    from src.models.endpoints import _resolve_endpoint_by_id_with_descriptor
    resolved = _resolve_endpoint_by_id_with_descriptor(endpoint_id, model, owner=owner, require_exact_model=True)
    if not resolved:
        return None
    (url, mid, _headers), desc = resolved
    return {"kind": "model", "endpoint_id": desc["endpoint_id"], "model": mid, "url": url,
            "label": f"{mid} ({desc.get('endpoint_label') or desc['endpoint_id']})"}


def _preset_choice(host: Any, preset: Dict[str, Any]) -> Dict[str, Any]:
    return {"kind": "preset", "host_id": str(host.id), "preset_id": preset["id"],
            "label": f"{preset.get('name') or 'Preset'} preset on {getattr(host, 'name', '') or host.id}",
            "detail": preset.get("summary") or ""}


def choices(owner: Optional[str], *, current_url: str = "", current_model: str = "",
            current_endpoint_id: str = "", admin: bool = False,
            name_sees: Optional[Callable[[str], bool]] = None) -> List[Dict[str, Any]]:
    """Image-capable routes the card offers: the fallback setting, the Vision role and its fallbacks,
    other enabled models whose NInfer host (or ``name_sees``) says vision, then vision server presets
    (admins only)."""
    from src.settings.read import setting
    from src.models.endpoints import _endpoint_enabled_models, build_chat_url, normalize_base
    out: List[Dict[str, Any]] = []
    seen = set()

    def add(choice: Optional[Dict[str, Any]], **extra: Any) -> None:
        if not choice or len(out) >= C.IMAGE_GUARD_CHOICES_MAX:
            return
        if choice["kind"] == "model" and choice["model"] == current_model and (
                choice["endpoint_id"] == current_endpoint_id or choice.get("url") == current_url):
            return
        if choice["kind"] == "preset" and not admin:
            return
        value = choice_value(choice)
        if value in seen:
            return
        seen.add(value)
        choice.pop("url", None)
        out.append({**choice, **extra, "value": value})

    fb = fallback_setting()
    rows = []
    try:
        rows = _endpoint_rows(owner)
    except Exception:
        logger.debug("image guard: endpoints not listed", exc_info=True)
    by_id = {str(r.id): r for r in rows}
    if fb and fb["kind"] == "model":
        add(_model_choice(owner, fb["endpoint_id"], fb["model"]), fallback=True)
    elif fb and fb["kind"] == "preset" and fb["host_id"] in by_id:
        from src.models import presets as mp
        try:
            p = mp.get(fb["host_id"], fb["preset_id"])
            add(_preset_choice(by_id[fb["host_id"]], {**p, "summary": ""}), fallback=True)
        except mp.PresetError:
            pass
    try:
        if setting("vision_endpoint_id") and setting("vision_model"):
            add(_model_choice(owner, setting("vision_endpoint_id"), setting("vision_model")))
        elif not setting("vision_endpoint_id"):
            from src.models.role_resolve import loaded_target
            loaded = loaded_target("vision")
            if loaded and loaded.get("usable"):
                add(_model_choice(owner, loaded["endpoint_id"], loaded["model"]), loaded=True)
        for entry in setting("vision_model_fallbacks") or []:
            if isinstance(entry, dict):
                add(_model_choice(owner, entry.get("endpoint_id", ""), entry.get("model", "")))
    except Exception:
        logger.debug("image guard: vision role not read", exc_info=True)
    for row in rows:
        if (getattr(row, "model_type", None) or "llm") != "llm":
            continue
        url = build_chat_url(normalize_base(getattr(row, "base_url", "") or ""))
        for mid in _endpoint_enabled_models(row):
            if _sees_cached(url, mid, name_sees):
                add({"kind": "model", "endpoint_id": str(row.id), "model": mid, "url": url,
                     "label": f"{mid} ({getattr(row, 'name', '') or row.id})"})
    if admin:
        from src.models import hosts as mh, presets as mp
        for row in rows:
            if not mh.is_host_endpoint(row):
                continue
            for p in mp.vision_presets(str(row.id)):
                add(_preset_choice(row, p))
    return out


# ── card + status ─────────────────────────────────────────────────────────


def card(*, session_id: str, model: str, where: str, choices_: List[Dict[str, Any]],
         message: str = "", attachments: Iterable[str] = (), admin: bool = False) -> Dict[str, Any]:
    """``where``: "attachments" (send paused before the turn; message + attachments to send again) or
    "tool" (the turn ended at an image tool result)."""
    detail = "Switch this chat to a model that can, or go on without the images."
    return {"id": uuid.uuid4().hex[:12], "session_id": session_id, "title": TITLE, "detail": detail,
            "where": where, "model": model, "message": message, "attachments": list(attachments),
            "choices": choices_, "skip_label": SKIP_LABEL, "can_always": bool(admin)}


def _status_key(session_id: str) -> str:
    return f"{C.IMAGE_GUARD_STATUS_KIND}:{session_id}"


def guard_on() -> bool:
    """The guard runs only with vision on and its own switch on (``image_guard_enabled``)."""
    from src.settings.read import setting_bool
    return setting_bool("vision_enabled") and setting_bool(C.IMAGE_GUARD_SETTING)


def mark_waiting(session_id: str, owner: Any, title: str = "") -> None:
    """Status record "Waiting for you: image-capable model" until the chat sends again or the card closes."""
    from core import hooks
    hooks.run("status.job_wait", C.IMAGE_GUARD_STATUS_KIND, session_id, owner, C.IMAGE_GUARD_STATUS_REASON,
              title=title or "Chat", href=f"#open=chat:{session_id}", session_id=session_id)


def clear(session_id: str) -> None:
    from core import hooks
    hooks.run("status.job_end", _status_key(session_id), "done")


def waiting(session_id: str) -> bool:
    from core import hooks
    rec = next((r for r in hooks.run("status.job_get", _status_key(session_id)) if r), None)
    return bool(rec and rec.get("state") == "waiting_you")


def card_frames(card_: Dict[str, Any]) -> List[str]:
    """Paused send: the card's words as the reply (not saved), the card, done."""
    from core.sse import format_sse
    reply = (f"Paused before sending: this message has images and {card_.get('model') or 'this chat’s model'} "
             "cannot see them.")
    return [format_sse({"type": "final_response", "content": reply}),
            format_sse({"type": C.IMAGE_GUARD_EVENT, "data": card_}), "data: [DONE]\n\n"]


# ── auto-switch for one turn ──────────────────────────────────────────────


_PRESET_ACTIVE: Dict[str, Dict[str, Any]] = {}
_HOST_LOCKS: Dict[str, asyncio.Lock] = {}
_RESTORES: set = set()


@dataclass
class Switch:
    """One turn on the image fallback. ``note`` = visible line; ``leave()`` puts things back."""
    target: Dict[str, str]
    note: str = ""
    original: Dict[str, Any] = field(default_factory=dict)
    swapped: Dict[str, Any] = field(default_factory=dict)
    active: bool = False
    handed: bool = False

    def frames(self) -> List[str]:
        from core.sse import format_sse
        return [format_sse({"type": C.IMAGE_GUARD_SWITCH_EVENT,
                            "data": {"kind": self.target["kind"], "text": self.note}})] if self.note else []


_ROUTE_ATTRS = ("model", "endpoint_url", "headers", "endpoint_id")


def _swap_model(sess: Any, target: Dict[str, str], owner: Optional[str]) -> Optional[Switch]:
    from src.models.endpoints import _resolve_endpoint_by_id_with_descriptor
    resolved = _resolve_endpoint_by_id_with_descriptor(target["endpoint_id"], target["model"], owner=owner,
                                                       require_exact_model=True)
    if not resolved:
        return None
    (url, mid, headers), desc = resolved
    sw = Switch(target=target)
    sw.original = {a: getattr(sess, a, None) for a in _ROUTE_ATTRS}
    sw.swapped = {"model": mid, "endpoint_url": url, "headers": dict(headers or {}), "endpoint_id": desc["endpoint_id"]}
    for attr, value in sw.swapped.items():
        setattr(sess, attr, value)
    sw.active = True
    sw.note = (f"Using {mid} for this message: {sw.original.get('model') or 'the chat’s model'} cannot see "
               "images. The chat goes back to it after the reply.")
    return sw


async def _wait_vision(url: str, model: str, headers: Optional[Dict[str, str]]) -> bool:
    from src.models import reasoning_effort as reff
    deadline = time.monotonic() + C.IMAGE_GUARD_PRESET_READY_SECONDS
    while True:
        try:
            ev = await reff.probe_reasoning_support(url, model, headers)
        except Exception:
            ev = None
        if isinstance(ev, dict) and ev.get("server") == "ninfer" and ev.get("vision"):
            return True
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(C.IMAGE_GUARD_PRESET_POLL_SECONDS)


def _host_row(host_id: str):
    from core.database import ModelEndpoint, SessionLocal
    with SessionLocal() as db:
        row = db.query(ModelEndpoint).filter(ModelEndpoint.id == host_id, ModelEndpoint.is_enabled == True).first()  # noqa: E712
        if row is not None:
            db.expunge(row)
        return row


def _pause_key(host_id: str) -> str:
    return C.APP_PAUSE_IMAGE_KEY + host_id


async def _quiet_others(session_id: str, owner: Any, title: str) -> bool:
    """Hold new work app-wide (core/app_pause.py, this chat exempt) and wait until no other chat's turn runs;
    False (pause lifted) after ``IMAGE_GUARD_OTHERS_WAIT_SECONDS``. Running shows the wait on this chat."""
    from core import app_pause, hooks
    app_pause.hold(_pause_key(session_id), reason="Switching the model host to its image preset",
                   by="the image fallback", exempt=[session_id])
    deadline = time.monotonic() + C.IMAGE_GUARD_OTHERS_WAIT_SECONDS
    waiting = False
    try:
        while True:
            busy = {s for got in hooks.run("agent.busy_sessions") for s in (got or ())} - {session_id}
            if not busy:
                return True
            if not waiting:
                waiting = True
                hooks.run("status.job_start_wait", C.IMAGE_GUARD_STATUS_KIND, session_id, owner,
                                C.IMAGE_GUARD_OTHERS_REASON, title=title or "Chat", href=f"#open=chat:{session_id}")
            if time.monotonic() >= deadline:
                logger.info("image guard: other chats still busy after %ss", C.IMAGE_GUARD_OTHERS_WAIT_SECONDS)
                app_pause.release(_pause_key(session_id))
                return False
            await asyncio.sleep(C.IMAGE_GUARD_OTHERS_POLL_SECONDS)
    finally:
        if waiting:
            clear(session_id)


async def _apply_preset(sess: Any, target: Dict[str, str], session_id: str = "", owner: Any = None) -> Optional[Switch]:
    """The chat's own host runs the image preset for this turn (refcounted across chats). The first chat pauses
    new work app-wide and waits for other chats' turns to end before the host restarts; the pause lifts after
    the host is back on its own settings."""
    from src.models import hosts as mh, presets as mp
    host_id = target["host_id"]
    if str(getattr(sess, "endpoint_id", "") or "") != host_id:
        return None
    lock = _HOST_LOCKS.setdefault(host_id, asyncio.Lock())
    async with lock:
        active = _PRESET_ACTIVE.get(host_id)
        if active is not None:
            active["users"] += 1
        else:
            ep = _host_row(host_id)
            if ep is None or not mh.control_url(ep):
                return None
            if session_id and not await _quiet_others(session_id, owner, getattr(sess, "name", "") or ""):
                return None
            if mh._host_busy(getattr(sess, "endpoint_url", "") or ""):
                _lift(host_id, session_id)
                return None
            try:
                current = (await mh.profile_state(ep, wake=True)).get("profile") or {}
                back = mp.snapshot(host_id, current)
                preset = mp.get(host_id, target["preset_id"])
                await mp.apply(ep, target["preset_id"], current)
            except Exception:
                logger.warning("image guard: preset %s not applied on %s", target["preset_id"], host_id,
                               exc_info=True)
                _lift(host_id, session_id)
                return None
            model = (preset.get("profile") or {}).get("model") or ""
            _PRESET_ACTIVE[host_id] = {"users": 1, "back": back, "name": preset.get("name") or "image",
                                       "pause": session_id, "model": model}
            if not await _wait_vision(sess.endpoint_url, model or sess.model, getattr(sess, "headers", None)):
                logger.warning("image guard: host %s not ready with vision; putting it back", host_id)
                await _leave_preset(host_id, locked=True)
                return None
        name = _PRESET_ACTIVE[host_id]["name"]
        model = _PRESET_ACTIVE[host_id].get("model") or ""
    sw = Switch(target=target, active=True)
    if model and model != getattr(sess, "model", None):
        sw.original = {"model": getattr(sess, "model", None)}
        sw.swapped = {"model": model}
        sess.model = model
    sw.note = (f"The model host runs the {name} preset for this message so the model can see images"
               f"{f' (model {model})' if sw.swapped else ''}; it goes back to its previous settings after the reply.")
    return sw


def _lift(host_id: str, session_id: str) -> None:
    from core import app_pause
    if session_id:
        app_pause.release(_pause_key(session_id))


async def _leave_preset(host_id: str, *, locked: bool = False) -> None:
    from src.models import hosts as mh, presets as mp

    async def _do() -> None:
        active = _PRESET_ACTIVE.get(host_id)
        if active is None:
            return
        active["users"] -= 1
        if active["users"] > 0:
            return
        _PRESET_ACTIVE.pop(host_id, None)
        try:
            ep = _host_row(host_id)
            if ep is None:
                return
            current = (await mh.profile_state(ep, wake=True)).get("profile") or {}
            await mp.apply_snapshot(ep, active["back"], current)
            logger.info("image guard: host %s back to its settings", host_id)
        except Exception:
            logger.warning("image guard: host %s not put back", host_id, exc_info=True)
        finally:
            _lift(host_id, active.get("pause") or "")

    if locked:
        await _do()
        return
    async with _HOST_LOCKS.setdefault(host_id, asyncio.Lock()):
        await _do()


async def enter(sess: Any, target: Dict[str, str], owner: Optional[str], session_id: str = "") -> Optional[Switch]:
    """Start the fallback for this turn; None when it cannot be used (the card shows instead)."""
    if target["kind"] == "model":
        return _swap_model(sess, target, owner)
    return await _apply_preset(sess, target, session_id, owner)


def leave(sw: Optional[Switch], sess: Any) -> None:
    """Turn end: the chat's route back (unless changed meanwhile); a preset host back off the loop."""
    if sw is None or not sw.active:
        return
    sw.active = False
    if sw.target["kind"] == "model":
        if all(getattr(sess, a, None) == sw.swapped.get(a) for a in ("model", "endpoint_url")):
            for attr, value in sw.original.items():
                setattr(sess, attr, value)
        return
    if sw.swapped and getattr(sess, "model", None) == sw.swapped.get("model"):
        sess.model = sw.original.get("model")
    try:
        task = asyncio.get_running_loop().create_task(_leave_preset(sw.target["host_id"]))
    except RuntimeError:
        asyncio.run(_leave_preset(sw.target["host_id"]))
        return
    _RESTORES.add(task)
    task.add_done_callback(_RESTORES.discard)


# ── chat send entry ───────────────────────────────────────────────────────


@dataclass
class Decision:
    card: Optional[Dict[str, Any]] = None
    switch: Optional[Switch] = None


async def before_turn(sess: Any, session_id: str, *, owner: Optional[str], att_ids: Iterable[str],
                      upload_handler: Any, message: str = "", choice: str = "", admin: bool = False,
                      title: str = "", model_sees: Optional[Callable[[str, str], bool]] = None,
                      name_sees: Optional[Callable[[str], bool]] = None) -> Decision:
    """Chat send with image attachments: go on, auto-switch, or pause on the card."""
    clear(session_id)
    if choice == C.IMAGE_GUARD_SKIP or not guard_on():
        return Decision()
    images = image_upload_ids(att_ids, upload_handler, owner)
    if not images:
        return Decision()
    url, model = getattr(sess, "endpoint_url", "") or "", getattr(sess, "model", "") or ""
    if await sees_images(url, model, getattr(sess, "headers", None), model_sees=model_sees):
        return Decision()
    target = fallback_setting()
    if target is not None:
        sw = await enter(sess, target, owner, session_id)
        if sw is not None:
            logger.info("image guard: %s turn on %s", session_id, choice_value(target))
            return Decision(switch=sw)
    found = choices(owner, current_url=url, current_model=model,
                    current_endpoint_id=str(getattr(sess, "endpoint_id", "") or ""), admin=admin,
                    name_sees=name_sees)
    mark_waiting(session_id, owner, title)
    return Decision(card=card(session_id=session_id, model=model, where="attachments", choices_=found,
                              message=message, attachments=att_ids, admin=admin))


def tool_card(session_id: str, owner: Any, *, model: str, url: str, endpoint_id: str = "",
              admin: bool = False, title: str = "") -> Dict[str, Any]:
    """Agent loop: an image tool result for a model that cannot see it ends the turn on this card."""
    found = choices(owner, current_url=url, current_model=model, current_endpoint_id=endpoint_id, admin=admin)
    mark_waiting(session_id, owner, title)
    return card(session_id=session_id, model=model, where="tool", choices_=found, admin=admin)
