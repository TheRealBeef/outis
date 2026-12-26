"""Organise re-checks memories past ``review_by``."""
from __future__ import annotations

import copy
import hashlib
import logging
import re
import time
import uuid
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from src.organise.textline import flat

logger = logging.getLogger(__name__)

OPS = ("keep", "rewrite", "trash")
UNDO_OP = "memory_restore"

TASK = (
    "Re-check Outis memories whose review date came (item: kind, saved date | text). Context: current "
    "settings (key (label) = value), manual sections, newer memories. Per item at most one op: keep = still "
    "true (looked at again after a while); rewrite{text: one sentence, same subject, the value Context gives} = "
    "partly out of date (new text, new review date); trash = wrong, feature gone, replaced by a newer memory, "
    "or only restates a setting (deleted, undoable). Judge by Context only, never by general knowledge; "
    "Context silent or unsure = keep. No op = keep. Never merge two memories or add facts.")

_WORD = re.compile(r"[a-z0-9]{3,}")
_STOP = frozenset("""
the and for with that this from have has had was were are not but you your our its into when then than
them they their there what which who will would should could can may might must also only just very more
most some such each every any all use used uses using set sets get gets got make makes made outis user
""".split())


def _words(text: Any) -> set:
    return {w for w in _WORD.findall(str(text or "").lower()) if w not in _STOP}


def memory_hash(entry: Dict[str, Any]) -> str:
    raw = f"{entry.get('kind') or ''}|{entry.get('text') or ''}|{entry.get('review_by') or ''}"
    return hashlib.sha1(raw.encode("utf-8", errors="replace")).hexdigest()[:16]


def _manager():
    from src.organise.harvest import _memory_manager
    return _memory_manager()


def _mine(entries: Iterable[Dict[str, Any]], owner) -> List[Dict[str, Any]]:
    want = owner or None
    return [e for e in entries if isinstance(e, dict) and (e.get("owner") or None) == want]


def may_manage_memory(owner) -> bool:
    """Owner's ``can_manage_memory`` privilege."""
    from src.automations.action_policy import owner_privilege
    return owner_privilege(owner or None, "can_manage_memory")


def due(owner, now: Optional[float] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(trusted due, untrusted due) memories of ``owner``, oldest first."""
    from src.memory.context import memory_is_untrusted, review_due
    manager, _vector = _manager()
    got = review_due(_mine(manager.load_all(), owner), now)
    trusted = [e for e in got if not memory_is_untrusted(e)]
    untrusted = [e for e in got if memory_is_untrusted(e)]
    return trusted, untrusted


def _settings_lines(owner, memories: List[Dict[str, Any]]) -> List[str]:
    """Related settings as ``key (label) = value``. Security: no secrets, values scrubbed."""
    from src.settings import sections as ss
    from src.settings.store import DEFAULT_SETTINGS, get_setting
    from src.settings.scrub import _scrub_value
    from src.trust.security import owner_is_admin_or_single_user
    hidden = () if owner_is_admin_or_single_user(owner or None) else C.ADMIN_ONLY_SETTING_KEYS
    keyed = []
    for key in DEFAULT_SETTINGS:
        if ss.is_secret(key) or key in hidden:
            continue
        label = ss.label_of(key)
        keyed.append((key, label, _words(key.replace("_", " ")) | _words(label)))
    picked: List[str] = []
    for mem in memories:
        words = _words(mem.get("text"))
        scored = sorted(((len(words & kw), key, label) for key, label, kw in keyed if words & kw),
                        key=lambda t: (-t[0], t[1]))
        for _n, key, label in scored[:C.ORGANISE_MEMORY_REVIEW_SETTINGS]:
            if key not in picked:
                picked.append(key)
    out = []
    for key in picked:
        try:
            value = _scrub_value(key, get_setting(key, DEFAULT_SETTINGS.get(key)))
        except Exception:
            continue
        if isinstance(value, (dict, list)) and len(str(value)) > 120:
            value = f"({type(value).__name__}, {len(value)} entries)"
        label = ss.label_of(key)
        if not isinstance(value, str):
            import json
            value = json.dumps(value, default=str)
        out.append(f"{key}{f' ({label})' if label and label != key else ''} = {flat(value, 120)}")
    return out


def _manual_lines(owner, memories: List[Dict[str, Any]]) -> List[str]:
    try:
        from src.vault import search as vault_search
    except Exception:
        return []
    out: List[str] = []
    seen = set()
    for mem in memories:
        try:
            hits = vault_search.search_pages(owner or None, flat(mem.get("text"), 200),
                                             folder=C.VAULT_MANUAL_FOLDER,
                                             limit=C.ORGANISE_MEMORY_REVIEW_MANUAL).get("hits") or []
        except Exception:
            logger.debug("memory re-check: manual search failed", exc_info=True)
            return out
        for h in hits:
            key = (h.get("path"), h.get("heading"))
            if key in seen:
                continue
            seen.add(key)
            text = h.get("section") or h.get("snippet") or h.get("summary") or ""
            out.append(f"{h.get('title') or h.get('path')}"
                       f"{' > ' + str(h.get('heading')) if h.get('heading') else ''}: "
                       f"{flat(text, C.ORGANISE_MEMORY_REVIEW_MANUAL_CHARS)}")
    return out


def _newer_lines(owner, memories: List[Dict[str, Any]], all_entries: List[Dict[str, Any]]) -> List[str]:
    from src.memory.context import memory_is_untrusted
    ids = {m.get("id") for m in memories}
    oldest = min((float(m.get("timestamp") or 0) for m in memories), default=0)
    pool = [e for e in all_entries if e.get("id") not in ids and not e.get("archived")
            and not memory_is_untrusted(e) and float(e.get("timestamp") or 0) > oldest]
    want = set()
    for m in memories:
        want |= _words(m.get("text"))
    scored = sorted(((len(_words(e.get("text")) & want), -float(e.get("timestamp") or 0), e) for e in pool),
                    key=lambda t: (-t[0], t[1]))
    out = []
    for n, _ts, e in scored:
        if n < 2 or len(out) >= C.ORGANISE_MEMORY_REVIEW_NEWER:
            break
        out.append(f"[{e.get('kind') or 'fact'} saved {_date(e)}] {flat(e.get('text'), 300)}")
    return out


def _date(entry: Dict[str, Any]) -> str:
    from src.memory.context import _saved_date
    return _saved_date(entry) or "earlier"


def context(owner, memories: List[Dict[str, Any]], all_entries: List[Dict[str, Any]]) -> str:
    """Read-only context of one re-check call, capped."""
    parts = []
    for title, lines in (("Settings now", _settings_lines(owner, memories)),
                         ("Manual", _manual_lines(owner, memories)),
                         ("Newer memories", _newer_lines(owner, memories, all_entries))):
        if lines:
            parts.append(title + ":\n" + "\n".join(f"- {line}" for line in lines))
    text = "\n\n".join(parts) or "(nothing related found)"
    return text[:C.ORGANISE_MEMORY_REVIEW_CONTEXT_CHARS]


def _label(entry: Dict[str, Any]) -> str:
    return flat(entry.get("text"), 200) or "(empty memory)"


async def run(owner, record: Dict[str, Any], *, lead_persona: Any = None, preset_manager=None,
              model_call=None, synth_call=None, budget=None, seed: Optional[int] = None,
              now: Optional[float] = None, progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Re-check owner's due memories into ``record``. Returns stats dict."""
    now = time.time() if now is None else now
    out: Dict[str, Any] = {"due": 0, "kept": 0, "rewritten": 0, "deleted": 0, "skipped": 0, "untrusted": 0,
                           "tokens": 0, "errors": []}
    if not may_manage_memory(owner):
        return out
    try:
        trusted, untrusted = due(owner, now)
    except Exception as exc:
        logger.warning("memory re-check: memories not read: %s", exc)
        out["errors"].append(f"memories: {exc}")
        return out
    out["due"] = len(trusted)
    out["untrusted"] = len(untrusted)
    if untrusted:
        record.setdefault("skipped", []).append(
            f"{len(untrusted)} due memor{'y' if len(untrusted) == 1 else 'ies'} from outside content not "
            "re-checked (check them in Memory): " + "; ".join(_label(e)[:80] for e in untrusted[:3]))
    from src.organise.perspectives import in_batches
    job = f"organise-memory-{uuid.uuid4().hex[:12]}"
    done = 0
    for batch in in_batches(trusted, budget, out):
        if progress:
            progress(f"memories: re-checking {done + 1}-{done + len(batch)} of {len(trusted)} due")
        if not await _batch(owner, record, batch, out, job, now, lead_persona=lead_persona,
                            preset_manager=preset_manager, model_call=model_call, synth_call=synth_call,
                            budget=budget, seed=seed, progress=progress):
            out["left"] = len(trusted) - done
            break
        done += len(batch)
    return out


async def _batch(owner, record, trusted, out, job, now, *, lead_persona, preset_manager, model_call, synth_call,
                 budget, seed, progress) -> bool:
    """Re-check one batch and write it; False = model or store trouble, stop here."""
    from src.memory.context import AGENT_CLEAN_SOURCE, REVIEW_KEY, review_date_from
    from src.organise import config as organise_config
    from src.organise.perspectives import OrganiseError, run_step
    from src.vault import history as vault_history
    manager, vector = _manager()
    all_entries = _mine(manager.load_all(), owner)
    payload = {"task": TASK,
               "items": [{"id": e["id"], "text": f"{e.get('kind') or 'fact'} saved {_date(e)} | "
                                                 f"{flat(e.get('text'), 400)}",
                          "hash": memory_hash(e), "trust": "trusted"} for e in trusted],
               "ops": list(OPS), "context": context(owner, trusted, all_entries)}
    personas = organise_config.step_personas("harvest", preset_manager, chat_persona=lead_persona)
    try:
        res = await run_step("harvest", payload, personas, owner=owner, preset_manager=preset_manager,
                             model_call=model_call, synth_call=synth_call, budget=budget, seed=seed,
                             progress=progress)
    except OrganiseError as exc:
        out["errors"].append(f"memories: {exc}")
        return False
    out["tokens"] += int(res.get("tokens") or 0)
    out["errors"] += [f"memories: {e}" for e in res.get("errors") or []][:3]
    if not res.get("ok"):
        return False
    decided: Dict[str, Dict[str, Any]] = {}
    for op in res.get("ops") or []:
        for mid in op.get("targets") or []:
            decided.setdefault(mid, op)  # first op wins
    try:
        entries = manager.load_all_for_update()
    except Exception as exc:
        out["errors"].append(f"memories: {exc}")
        return False
    by_id = {e.get("id"): e for e in entries if isinstance(e, dict)}
    changes: List[Tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]] = []
    for mem in trusted:
        cur = by_id.get(mem["id"])
        if cur is None or memory_hash(cur) != memory_hash(mem):
            out["skipped"] += 1
            continue
        op = decided.get(mem["id"]) or {"op": "keep"}
        before = copy.deepcopy(cur)
        if op["op"] == "trash":
            if not op.get("reason"):
                out["skipped"] += 1
                continue
            changes.append(("deleted", before, None))
            continue
        if op["op"] == "rewrite":
            text = (op.get("args") or {}).get("text")
            text = flat(text, C.ORGANISE_HARVEST_MEMORY_CHARS) if isinstance(text, str) else ""
            if not text or text == flat(cur.get("text")):
                op = {"op": "keep"}
            else:
                cur["text"] = text
                cur["source"] = AGENT_CLEAN_SOURCE
                cur["timestamp"] = int(now)
        cur[REVIEW_KEY] = review_date_from(now)
        changes.append(("edited" if op["op"] == "rewrite" else "rechecked", before, cur))
    if not changes:
        return True
    gone = {b["id"] for kind, b, _a in changes if kind == "deleted"}
    try:
        with vault_history.actor("system", job=job, reason="organise memory re-check"):
            manager.save([e for e in entries if e.get("id") not in gone])
    except Exception as exc:
        logger.warning("memory re-check: not saved: %s", exc)
        out["errors"].append(f"memories: not saved ({type(exc).__name__})")
        return False
    from src.memory import dedupe as memory_dedupe
    from src.vault import memories as vault_memories
    key = vault_memories._owner_key(owner) or ""
    undo = record.setdefault("undo", [])
    items = record.setdefault("items", [])
    for kind, before, after in changes:
        if kind == "deleted":
            memory_dedupe._vector_put(vector, before["id"], None)
            out["deleted"] += 1
        elif kind == "edited":
            memory_dedupe._vector_put(vector, before["id"], after["text"])
            out["rewritten"] += 1
        else:
            out["kept"] += 1
        undo.append({"op": UNDO_OP, "owner": key, "id": before["id"], "before": before, "change": kind,
                     "now": None if after is None else memory_hash(after)})
        from src.data import housekeeping_runs as hr
        it = hr.item(kind, before.get("text"), before=before.get("text") if kind == "edited" else None,
                     after=after.get("text") if kind == "edited" else (
                         f"review by {after.get(REVIEW_KEY)}" if after is not None else None),
                     kind="memory")
        it["step"] = len(undo) - 1
        reason = (decided.get(before["id"]) or {}).get("reason")
        if reason:
            it["reason"] = flat(reason, 200)
        items.append(it)
    return True


def summary(out: Dict[str, Any]) -> str:
    parts = [f"{out[k]} {w}" for k, w in (("kept", "kept"), ("rewritten", "rewritten"), ("deleted", "deleted"))
             if out.get(k)]
    if out.get("left"):
        parts.append(f"{out['left']} left for the next run")
    return ("memories re-checked: " + ", ".join(parts)) if parts else ""


def undo_step(owner, step: Dict[str, Any]) -> Dict[str, int]:
    """Restore memory as before re-check, unless changed again."""
    from src.memory import dedupe as memory_dedupe
    from src.vault import history as vault_history
    from src.memory.context import REVIEW_KEY, review_date_from
    before = step.get("before")
    if not isinstance(before, dict) or not before.get("id"):
        return {"undone": 0, "conflicts": 1}
    restored = copy.deepcopy(before)
    if REVIEW_KEY in restored and step.get("change") != "rechecked":
        restored[REVIEW_KEY] = review_date_from(time.time())
    manager, vector = _manager()
    entries = manager.load_all_for_update()
    idx = next((i for i, e in enumerate(entries) if isinstance(e, dict) and e.get("id") == before["id"]), None)
    if step.get("now") is None:
        if idx is not None:
            return {"undone": 0, "conflicts": 1}
        entries.append(restored)
    else:
        if idx is None or memory_hash(entries[idx]) != step.get("now"):
            return {"undone": 0, "conflicts": 1}
        entries[idx] = restored
    cur = vault_history.current()
    author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "user"
    with vault_history.actor(author, session=cur.get("session"), reason="undo memory re-check"):
        manager.save(entries)
    memory_dedupe._vector_put(vector, before["id"], before.get("text"))
    return {"undone": 1, "conflicts": 0}
