"""`manage_vault propose` secret held by the app, never in the call text.

The model's call is rewritten when it arrives (`mask_native_calls` / `mask_call_args`): the
secret fields go to a short-lived in-process stash, the call keeps a `proposal_ref`. Everything
after (assistant message, tool events, gate, reviewer, approvals, logs, spill) sees the mask.
"""
from __future__ import annotations

import json
import logging
import secrets as _random
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
from src.constants import VAULT_PROPOSAL_REF_ARG

logger = logging.getLogger(__name__)

TOOL = "manage_vault"
SECRET_ARGS = ("value", "password", "passphrase")
REF_ARG = VAULT_PROPOSAL_REF_ARG
HELD = "[held by the app]"
_STASH: Dict[str, Tuple[float, Dict[str, str]]] = {}
_LOCK = threading.Lock()


def _ttl() -> int:
    from src.constants import KEYVAULT_PROPOSAL_STASH_SECONDS
    return KEYVAULT_PROPOSAL_STASH_SECONDS


def _sweep(now: float) -> None:
    for key in [k for k, (exp, _v) in _STASH.items() if exp < now]:
        _STASH.pop(key, None)


def mask_call_args(name: Any, arguments: Any) -> Any:
    """``arguments`` (JSON text or dict) with propose secrets stashed; anything else unchanged."""
    return _mask(name, arguments)[0]


def _mask(name: Any, arguments: Any) -> Tuple[Any, Dict[str, str]]:
    """(arguments with propose secrets stashed, {field: secret} taken)."""
    if str(name or "").strip() != TOOL:
        return arguments, {}
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else arguments
    except (TypeError, ValueError):
        return arguments, {}
    if not isinstance(args, dict) or str(args.get("action") or "").strip().lower() != "propose":
        return arguments, {}
    held = {k: args[k] for k in SECRET_ARGS if isinstance(args.get(k), str) and args[k] and args[k] != HELD}
    if not held:
        return arguments, {}
    ref = _random.token_urlsafe(12)
    now = time.time()
    with _LOCK:
        _sweep(now)
        _STASH[ref] = (now + _ttl(), held)
    clean = dict(args)
    for key in held:
        clean[key] = HELD
    clean[REF_ARG] = ref
    return (json.dumps(clean, ensure_ascii=False) if isinstance(arguments, str) else clean), held


def mask_text_calls(blocks: Any) -> Tuple[List[Any], List[str]]:
    """Text-form (fenced / markup) calls: (blocks with propose secrets stashed, the secrets taken).

    The caller masks the same secrets in the round's assistant text, its call spans and the run buffer.
    """
    out: List[Any] = []
    taken: List[str] = []
    for block in blocks or ():
        if getattr(block, "tool_type", None) == TOOL and isinstance(block.content, str):
            content, held = _mask(TOOL, block.content)
            if held:
                block = block._replace(content=content)
            else:
                held = _peek(content)
            taken.extend(v for v in held.values() if v)
        out.append(block)
    return out, list(dict.fromkeys(taken))


def _peek(content: str) -> Dict[str, str]:
    try:
        ref = str((json.loads(content) or {}).get(REF_ARG) or "")
    except (TypeError, ValueError, AttributeError):
        return {}
    with _LOCK:
        slot = _STASH.get(ref)
    return dict(slot[1]) if slot else {}


def mask_text(text: Any, secrets: Iterable[str], label: str = "proposed") -> Any:
    """``text`` with each secret (and its encoded forms) shown as ``[secret <label> hidden]``."""
    items = tuple((label, s) for s in secrets or () if s)
    if not items or not isinstance(text, str) or not text:
        return text
    from src.trust.keyvault.bound_values import _scrubber_of
    return _scrubber_of(items).scrub(text, edges=False)


def mask_native_calls(calls: Any) -> Any:
    """Rewrite native tool calls in place (``{"name", "arguments"}`` dicts)."""
    for call in calls or ():
        if isinstance(call, dict) and call.get("name") == TOOL:
            try:
                call["arguments"] = mask_call_args(TOOL, call.get("arguments"))
            except Exception:
                logger.warning("Vault propose: call not masked", exc_info=False)
    return calls


def take_values(args: Dict[str, Any]) -> Dict[str, str]:
    """{"value", "passphrase"} of a propose call: from the stash (once), else raw arguments."""
    held: Dict[str, str] = {}
    ref = str(args.get(REF_ARG) or "")
    if ref:
        with _LOCK:
            slot = _STASH.pop(ref, None)
        if slot is not None and slot[0] >= time.time():
            held = dict(slot[1])
    for key in SECRET_ARGS:
        raw = args.get(key)
        if key not in held and isinstance(raw, str) and raw and raw != HELD:
            held[key] = raw
    out = {"value": held.get("value") or held.get("password") or ""}
    if held.get("passphrase"):
        out["passphrase"] = held["passphrase"]
    return out


def stash_size() -> int:
    with _LOCK:
        return len(_STASH)


_STORED: Dict[Tuple[str, str], List[str]] = {}
STORED_NOTICE_DELAY_S = 20


def note_stored(owner: Any, session_id: Any, name: str) -> None:
    """Collect auto-stored names; one "Stored N entries" notice per owner + chat after a short quiet."""
    import asyncio
    key = (str(owner or ""), str(session_id or ""))
    with _LOCK:
        first = key not in _STORED
        _STORED.setdefault(key, []).append(str(name))
    if not first:
        return
    try:
        asyncio.get_running_loop().call_later(STORED_NOTICE_DELAY_S, _flush_stored, key)
    except RuntimeError:
        _flush_stored(key)


def _flush_stored(key: Tuple[str, str]) -> None:
    with _LOCK:
        names = _STORED.pop(key, [])
    if not names:
        return
    try:
        from src.notify.notifications import spawn
        shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
        spawn("vault", f"Keys: stored {len(names)} {'entry' if len(names) == 1 else 'entries'}",
              f"Stored without asking (auto-store on): {shown}. Undo or edit them in Keys.",
              owner=key[0] or None)
    except Exception:
        logger.debug("Vault stored notice not sent", exc_info=True)
