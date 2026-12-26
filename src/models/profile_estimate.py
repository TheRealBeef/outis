"""NInfer-all profile verdict from measured starts plus the room estimate. Pure, no I/O.

Exact profile measured by a start / fit of this engine build (tag + patch set) = that verdict. Only ``max_context`` changed against the
newest fitting start = one window against its measured ``kv_tokens``. Anything else: the per-part
room estimate (src/models/room_estimate.py, solved from all the model's measured starts) gives the verdict
(confidence ``solved`` / ``partly measured`` / ``estimated``); without a catalogue row it stays unknown.
The result carries ``room`` (parts, budget, most context that fits) when a row is known.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.constants import (
    PROFILE_CONTEXT_STEP,
    PROFILE_EMBEDDING_HOST_MIB,
    PROFILE_FAMILY_PRESETS,
    PROFILE_HOST_RAM_RESERVE_MIB,
    PROFILE_HOST_RAM_WARN_SHARE,
    PROFILE_HOST_STATE_IMAGE_MIB,
    PROFILE_NGRAM_HOT_MIB,
    PROFILE_POOL_KEYS,
    PROFILE_PRESET_LONG_LANES,
    PROFILE_PRESET_VISION_TOKENS,
    ROOM_FAMILIES,
    ROOM_KV_PAGE_TOKENS,
)


def _int(v: Any) -> Optional[int]:
    return int(v) if isinstance(v, int) and not isinstance(v, bool) else None


def _fmt_ctx(n: Optional[int]) -> str:
    return "?" if n is None else f"{round(n / 1000)}k"


def _records(memory: Any, history: Any) -> List[Dict[str, Any]]:
    """Measured records with a profile, newest first, memory first."""
    out: List[Dict[str, Any]] = []
    for r in [memory] + (list(history) if isinstance(history, list) else []):
        if isinstance(r, dict) and isinstance(r.get("profile"), dict) and r not in out:
            out.append(r)
    return out


def _other_build(rec: Dict[str, Any], build: Optional[str]) -> bool:
    """Record of another engine build (tag + patch set; patched and plain differ), both known."""
    from src.models.room_learn import build_ident
    mine = build_ident(rec.get("engine_build"), rec.get("engine_patches"))
    return bool(build and mine and mine != build)


def _pool_same(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return all(a.get(k) == b.get(k) for k in PROFILE_POOL_KEYS)


def _what(rec: Dict[str, Any]) -> str:
    return "test fit" if rec.get("source") == "fit" else "start"


def _unknown(note: str, **extra) -> Dict[str, Any]:
    return {"verdict": "unknown", "confidence": "none", "needed_tokens": None, "available_tokens": None,
            "basis": "", "notes": [note], **extra}


def host_ram(full: Dict[str, Any], host_memory: Any = None, image_mib: Optional[int] = None,
             row: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Pinned host RAM of a profile vs the GPU machine's RAM; None without the keys.

    hybrid / own: ``host_cache_mib``; catalog: host KV + host state slots x state image; plus a host token
    table (``embedding_residency`` host), routed experts in host RAM, streamed KV (Qwen4) and n-gram rows in
    RAM, as the control script counts them. ``row``: the model's catalogue row (family, artifact figures).
    Against the machine: the measured available RAM (``host_memory.available_mib``) less the profile's
    ``host_ram_reserve_mib`` when known, else the share of the total."""
    from src.models.room_estimate import drafter_of, stream_parts
    from src.models.room_learn import host_experts
    row = row if isinstance(row, dict) else {}
    fam = ROOM_FAMILIES.get(str(row.get("family") or "")) or {}
    if full.get("cache_mode") == "catalog" or "host_cache_mib" not in full:
        kv, slots = _int(full.get("host_kv_mib")), _int(full.get("host_state_slots"))
        if kv is None and slots is None:
            return None
        image = image_mib or PROFILE_HOST_STATE_IMAGE_MIB / (2 if full.get("gdn_state_fp16") else 1)
        pinned = (kv or 0) + int(round((slots or 0) * image))
    else:
        pinned = _int(full.get("host_cache_mib")) or 0
    parts = []
    if full.get("embedding_residency") == "host" and (not fam or fam.get("embedding_host_mib")
                                                      or (fam.get("weight_options_mib") or {}).get("embedding_host")):
        emb = _int(fam.get("embedding_host_mib")) or -_int((fam.get("weight_options_mib") or {}).get("embedding_host") or 0) \
            or PROFILE_EMBEDDING_HOST_MIB
        pinned += emb
    if host_experts(full, fam):
        mib = _int(row.get("host_experts_mib")) or _int(fam.get("host_experts_mib")) \
            or -_int((fam.get("weight_options_mib") or {}).get("host_experts") or 0)
        pinned += mib
        parts.append(f"experts {mib:,}")
    stream = stream_parts(fam, full, drafter_of(full, row.get("components") or [])) if fam else {}
    if stream.get("host_kv"):
        mib = int(round(stream["host_kv"]))
        pinned += mib
        parts.append(f"streamed KV {mib:,}")
    rows = full.get("ngram_residency")
    if rows in ("ram", "ram-hot"):
        mib = (_int(row.get("ngram_table_mib")) or 0) if rows == "ram" else \
            (_int(full.get("ngram_ram_mib")) or PROFILE_NGRAM_HOT_MIB)
        pinned += mib
        parts.append(f"n-gram rows {mib:,}")
    most = None
    mem = host_memory if isinstance(host_memory, dict) else {}
    total, avail = _int(mem.get("total_mib")), _int(mem.get("available_mib"))
    reserve = _int(full.get("host_ram_reserve_mib"))
    reserve = PROFILE_HOST_RAM_RESERVE_MIB if reserve is None else reserve
    text = f"Pinned host RAM {pinned:,} MiB"
    if total:
        text += f" of {total:,} MiB ({round(100 * pinned / total)}%)"
    if parts:
        text += f" (of which {', '.join(parts)} MiB)"
    if avail is not None:
        resident = _int((mem.get("pinned_all") or {}).get("resident_mib")) or 0
        room = avail + resident - reserve
        warn = pinned > room
        if stream.get("host_kv") and _int(full.get("max_context")):
            per = stream["host_kv"] / _int(full["max_context"])
            left = room - (pinned - int(round(stream["host_kv"])))
            most = max(0, int(left / per) // ROOM_KV_PAGE_TOKENS * ROOM_KV_PAGE_TOKENS) if per > 0 else None
        text += (f"; room {room:,} MiB = measured available {avail:,}" + (f" + resident {resident:,}" if resident else "")
                 + f" - kept free for the system {reserve:,} (host_ram_reserve_mib)")
        if warn:
            text += ": does not fit, it may swap or fail to start"
    else:
        warn = bool(total) and pinned > PROFILE_HOST_RAM_WARN_SHARE * total
        if warn:
            text += (f": over {round(100 * PROFILE_HOST_RAM_WARN_SHARE)}% of the machine's RAM, "
                     "it may swap or fail to start")
    out = {"pinned_mib": pinned, "total_mib": total, "available_mib": avail, "reserve_mib": reserve,
           "warn": warn, "text": text}
    if avail is not None and stream.get("host_kv") and most is not None:
        out["max_context"] = most
    return out


def estimate(candidate: Dict[str, Any], *, profile: Optional[Dict[str, Any]] = None,
             memory: Any = None, history: Any = None, host_memory: Any = None,
             models: Any = None, gpu_total_mib: Optional[int] = None,
             engine_build: Optional[str] = None, margin_mib: Optional[int] = None) -> Dict[str, Any]:
    """Verdict for partial ``candidate`` (rest from ``profile``) from the measured starts, the room
    estimate (``models`` = the view's catalogue rows) and pinned host RAM."""
    from src.models import room_estimate
    full = {**(profile or {}), **(candidate or {})}
    recs = _records(memory, history)
    out = _verdict(full, [r for r in recs if not _other_build(r, engine_build)])
    row = room_estimate.find_model(models, full.get("model") or "")
    if row:
        room = room_estimate.estimate_room(row, full, records=recs, gpu_total_mib=gpu_total_mib,
                                           engine_build=engine_build, margin_mib=margin_mib)
        out["room"] = room
        if out["verdict"] == "unknown" and room.get("fits") is not None:
            out.update({"verdict": "fits" if room["fits"] else "wont_fit", "confidence": room["confidence"],
                        "needed_tokens": _int(full.get("max_context")),
                        "available_tokens": room.get("kv_tokens") or out.get("available_tokens"),
                        "basis": f"estimate{', from ' + room['basis'] if room.get('basis') else ''}",
                        "notes": room.get("notes") or [],
                        "slack_mib": room.get("free_after_start_mib" if room["fits"] else "free_mib")})
    image = next((_int(r.get("host_state_image_mib")) for r in recs if _int(r.get("host_state_image_mib"))), None)
    ram = host_ram(full, host_memory, image, row)
    if ram:
        out["host_ram"] = ram
    return out


def _verdict(full: Dict[str, Any], recs: List[Dict[str, Any]]) -> Dict[str, Any]:
    for r in recs:
        if r.get("fits") is not None and r["profile"] == {k: full.get(k) for k in r["profile"]}:
            ok = r["fits"] is True
            res = {"verdict": "fits" if ok else "wont_fit", "confidence": "measured",
                   "needed_tokens": _int(full.get("max_context")), "available_tokens": _int(r.get("kv_tokens")),
                   "basis": f"{_what(r)} {r.get('at') or ''}".strip(),
                   "notes": [f"Measured by a {_what(r)} with these settings"]}
            slack = _int(r.get("slack_mib")) if ok else (-r["short_mib"] if _int(r.get("short_mib")) is not None else None)
            if slack is not None:
                res["slack_mib"] = slack
                res["notes"].append(f"{abs(slack):,} MiB {'spare' if ok else 'short'}")
            return res
    fitting = [r for r in recs if r.get("fits") is True and _int(r.get("kv_tokens"))]
    base = next((r for r in fitting if r["profile"].get("model") == full.get("model")), None) \
        or (fitting[0] if fitting else None)
    if base is None:
        return _unknown("No start measured yet: run Test fit")
    pool = _int(base["kv_tokens"])
    if not _pool_same(full, base["profile"]):
        changed = [k for k in PROFILE_POOL_KEYS if full.get(k) != base["profile"].get(k)]
        return _unknown(f"Changes the memory plan ({', '.join(changed)}): Test fit measures it",
                        available_tokens=pool)
    ctx = _int(full.get("max_context"))
    lanes = _int(full.get("concurrency")) or 1
    if not ctx:
        return _unknown("No context window set", available_tokens=pool)
    notes = [f"The last {_what(base)} had a KV pool of {pool:,} tokens; one window must fit in it"]
    if lanes > 1:
        notes.append(f"{lanes} requests share the pool: {_fmt_ctx(pool // lanes)} each when all are long")
    return {"verdict": "fits" if ctx <= pool else "wont_fit", "confidence": "high",
            "needed_tokens": ctx, "available_tokens": pool,
            "basis": f"last {_what(base)} {base.get('at') or ''}".strip(), "notes": notes}


def _family_label(pid: str, prof: Dict[str, Any]) -> str:
    name = {"normal": "Everyday", "long": "Long context"}.get(pid, pid)
    return f"{name}: {_fmt_ctx(prof.get('max_context'))} × {prof.get('concurrency') or 1}"


def presets(*, profile: Optional[Dict[str, Any]], native_context: Optional[int], memory: Any = None,
            history: Any = None, family: Optional[str] = None) -> List[Dict[str, Any]]:
    """Quick-pick profiles: a measured family's own (everyday, long), else long context, long + vision,
    max context one lane."""
    native = _int(native_context) or _int((profile or {}).get("max_context"))
    if family in PROFILE_FAMILY_PRESETS:
        out = []
        for pid, prof in PROFILE_FAMILY_PRESETS[family]:
            prof = dict(prof)
            if native and prof["max_context"] > native:
                prof["max_context"] = native
            out.append({"id": pid, "label": _family_label(pid, prof), "profile": prof})
        return out
    if not native:
        return []
    step = PROFILE_CONTEXT_STEP
    base = next((r for r in _records(memory, history) if r.get("fits") is True and _int(r.get("kv_tokens"))), None)
    pool = _int(base["kv_tokens"]) if base else None
    long_ctx = max(step * 4, min(native, pool or native) // step * step)
    lanes = PROFILE_PRESET_LONG_LANES
    return [
        {"id": "long", "label": f"Long context: {_fmt_ctx(long_ctx)} × {lanes}",
         "profile": {"concurrency": lanes, "vision": False, "max_context": long_ctx}},
        {"id": "vision", "label": f"Vision: {_fmt_ctx(long_ctx)} × {lanes} + {PROFILE_PRESET_VISION_TOKENS} img",
         "profile": {"concurrency": lanes, "vision": True, "vision_max_tokens": PROFILE_PRESET_VISION_TOKENS,
                     "max_context": long_ctx}},
        {"id": "max", "label": f"Max context: {_fmt_ctx(native)} × 1",
         "profile": {"concurrency": 1, "vision": False, "max_context": native}},
    ]
