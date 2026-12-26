"""The engine's capacity refusal as data: exact bounds for the room verdict and auto-fit. Pure.

A NInfer-all start / load refused for memory (control script memory record, ``fits: false``) carries the
engine's own numbers (src/runtime/engine/kv_capacity.cpp, fixed formats parsed by ninfer-control):
``required_bytes`` (smallest runtime reservation of its settings), ``headroom_bytes`` (auto pool) and
``available_bytes`` (free after the weights), or ``runtime_budget_bytes`` (= available - headroom). A start
that came up reports the same smallest reservation as ``minimum_reservation_mib`` and its
``available_after_weights_mib``.

Engine rule: auto KV fits iff runtime_min + headroom <= available after weights; runtime_min holds one
--max-context window of KV (at least a page per lane), the per-lane state, workspace, CUDA graphs and the
GPU snapshot slots (a default count yields down to one). So:

- runtime_min of a config = a linear fit over every record that measured it (features below, solved by
  room_learn.solve, the formula figures as the prior); a config in the span of the records is exact;
- otherwise a record of the same config but another context: its runtime_min moved by the KV of the
  window difference (bytes per token from the caller's estimate);
- available after weights = the newest record with the same weights (model, drafter, resident vision,
  embedding_q4, embedding host, lm_head_q6, proposal head),
  moved by the change in other GPU users (desktop) when both are known.

Features (MiB): seq_nonkv + workspace + graphs features of room_learn, ``dtype:X`` x window tokens x MTP
ratio / MiB (coefficient: bytes per token), ``slot`` / ``slot:fp16`` x GPU slots.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from src.constants import (
    ROOM_CONFIG_KEYS,
    ROOM_DEFAULT_HEADROOM_MIB,
    ROOM_DEFAULT_SNAPSHOT_EXTRA,
    ROOM_GDN_FP16_FACTOR,
    ROOM_KV_PAGE_TOKENS,
)
from src.models import room_learn

MIB = 1024 * 1024
_CONTEXT_KEYS = ("max_context", "kv_capacity", "kv_headroom_mib")


def _int(v: Any) -> Optional[int]:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def window_tokens(p: Dict[str, Any]) -> int:
    """Tokens of the smallest KV pool the engine starts with: one --max-context window (explicit
    kv_capacity: that), at least one page per lane, in whole pages."""
    lanes = max(1, _int(p.get("concurrency")) or 1)
    ctx = _int(p.get("kv_capacity")) or _int(p.get("max_context")) or 0
    return max(-(-max(0, ctx) // ROOM_KV_PAGE_TOKENS), lanes) * ROOM_KV_PAGE_TOKENS


def headroom_mib(p: Dict[str, Any]) -> float:
    """What an auto pool keeps free (explicit kv_capacity: none)."""
    if _int(p.get("kv_capacity")):
        return 0.0
    h = _int(p.get("kv_headroom_mib"))
    return float(ROOM_DEFAULT_HEADROOM_MIB if h is None else h)


def fewest_slots(p: Dict[str, Any]) -> int:
    """GPU slots the engine keeps at the least: catalog = device_state_slots; hybrid = the asked count,
    a default one yields down to one."""
    if p.get("cache_mode") == "catalog":
        return _int(p.get("device_state_slots")) or 0
    return _int(p.get("device_snapshot_slots")) or 1


def record_slots(rec: Dict[str, Any]) -> int:
    """GPU slots the record's start held (resolved, or the refusal's lowered count)."""
    prof = rec.get("profile") if isinstance(rec.get("profile"), dict) else {}
    if prof.get("cache_mode") == "catalog":
        return _int(prof.get("device_state_slots")) or 0
    got = _int(rec.get("device_snapshot_slots"))
    if got is not None:
        return got
    lanes = max(1, _int(prof.get("concurrency")) or 1)
    return _int(prof.get("device_snapshot_slots")) or lanes + ROOM_DEFAULT_SNAPSHOT_EXTRA


def is_refusal(rec: Any) -> bool:
    """A start / load the engine refused for capacity, with its numbers."""
    return isinstance(rec, dict) and rec.get("fits") is False and _int(rec.get("required_bytes")) is not None


def deficit_mib(rec: Dict[str, Any]) -> Optional[float]:
    """How much the refused settings were over (MiB, exact), None without the numbers."""
    req, head, avail = (_int(rec.get(k)) for k in ("required_bytes", "headroom_bytes", "available_bytes"))
    budget = _int(rec.get("runtime_budget_bytes"))
    if avail is not None:
        return ((req or 0) + (head or 0) - avail) / MIB
    if req is not None and budget is not None:
        return (req - budget) / MIB
    return None


def runtime_measured(rec: Dict[str, Any], fam: Dict[str, Any]) -> Optional[float]:
    """The record's smallest runtime reservation (MiB, sequence bytes per token taken out), or None."""
    req = _int(rec.get("required_bytes"))
    if req:
        mib = req / MIB
    elif _int(rec.get("minimum_reservation_mib")):
        mib = float(rec["minimum_reservation_mib"])
    else:
        return None
    prof = rec.get("profile") if isinstance(rec.get("profile"), dict) else {}
    return mib - window_tokens(prof) * float(fam.get("seq_bytes_per_token") or 0) / MIB


def available_mib(rec: Dict[str, Any]) -> Optional[float]:
    b = _int(rec.get("available_bytes"))
    if b is not None:
        return b / MIB
    a = _int(rec.get("available_after_weights_mib"))
    return float(a) if a else None


def _prior(fam: Dict[str, Any], kv_prior: Callable[[str], Optional[float]]) -> Callable[[str], float]:
    def prior(name: str) -> float:
        kind, _, arg = name.partition(":")
        if kind == "slot":
            state = float(fam.get("state_mib") or 0)
            return state * ROOM_GDN_FP16_FACTOR if arg == "fp16" else state
        return room_learn.prior(name, fam, lambda c: 0.0, kv_prior)
    return prior


class Bound:
    """Runtime-minimum fit and weights-config availability of one model from its records."""

    def __init__(self, records: List[Dict[str, Any]], fam: Dict[str, Any], drafter_of: Callable[[Dict[str, Any]], Optional[str]],
                 kv_prior: Callable[[str], Optional[float]]):
        self.fam, self.drafter_of = fam, drafter_of
        self.ratio = float(fam.get("mtp_kv_ratio") or 1.0)
        self.prior = _prior(fam, kv_prior)
        recs = [r for r in records if isinstance(r, dict) and isinstance(r.get("profile"), dict)]
        self.records = sorted(recs, key=lambda r: str(r.get("at") or ""), reverse=True)
        rows = []
        for r in self.records:
            v = runtime_measured(r, fam)
            if v is not None and (r.get("fits") is True or is_refusal(r)):
                rows.append((self.x(r["profile"], record_slots(r)), v))
        self.measured = rows
        self.fit = room_learn.solve(rows, self.prior)

    def x(self, p: Dict[str, Any], slots: int) -> Dict[str, float]:
        drafter = self.drafter_of(p)
        out: Dict[str, float] = {}
        for part in ("seq_nonkv", "workspace", "graphs"):
            out.update(room_learn.features(part, p, drafter, self.fam))
        ratio = self.ratio if drafter == "mtp" else 1.0
        out[f"dtype:{p.get('kv_dtype') or ''}"] = window_tokens(p) * ratio / MIB
        if slots:
            out["slot:fp16" if p.get("gdn_state_fp16") else "slot"] = float(slots)
        return out

    def runtime(self, p: Dict[str, Any], bpt: Optional[float]) -> Optional[Tuple[float, float, str]]:
        """(runtime_min MiB, error MiB, basis exact | fitted | nearby) of ``p``; None when no record says."""
        slots = fewest_slots(p)
        if self.fit is not None:
            pr = self.fit.predict(self.x(p, slots), self.prior)
            if pr.basis in ("exact", "fitted"):
                return pr.value, float(pr.error or 0.0), pr.basis
        if not bpt:
            return None
        keys = [k for k in ROOM_CONFIG_KEYS if k not in _CONTEXT_KEYS]
        for r in self.records:
            prof = r["profile"]
            v = runtime_measured(r, self.fam)
            if v is None or not all(prof.get(k) == p.get(k) for k in keys):
                continue
            slot_mib = self.prior("slot:fp16" if p.get("gdn_state_fp16") else "slot")
            moved = v + (window_tokens(p) - window_tokens(prof)) * bpt / MIB + (slots - record_slots(r)) * slot_mib
            return moved, 0.0, "nearby"
        return None

    def available(self, p: Dict[str, Any], other_now: Optional[int] = None) -> Optional[Tuple[float, Dict[str, Any]]]:
        """(MiB free after weights, record) of the newest record with the same weights."""
        def key(q: Dict[str, Any], model: Any) -> Tuple[Any, ...]:
            return (q.get("model") or model, self.drafter_of(q), room_learn.resident_vision(q),
                    bool(q.get("embedding_q4")), q.get("embedding_residency") == "host",
                    bool(q.get("lm_head_q6")) and q.get("spec") != "dflash2",
                    q.get("lm_head_draft") is not False)
        want = key(p, p.get("model"))
        for r in self.records:
            if key(r["profile"], r.get("model")) != want:
                continue
            a = available_mib(r)
            if a is None:
                continue
            then = _int(r.get("gpu_other_mib"))
            if then is not None and other_now is not None:
                a += then - other_now
            return a, r
        return None

    def check(self, p: Dict[str, Any], bpt: Optional[float], other_now: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """The engine's verdict for ``p`` from the records: {fits, runtime_mib, headroom_mib, available_mib,
        short_mib, max_context, basis, error_mib}; None when the records do not decide it."""
        rt = self.runtime(p, bpt)
        av = self.available(p, other_now)
        if rt is None or av is None:
            return None
        runtime, err, basis = rt
        avail, rec = av
        head = headroom_mib(p)
        short = runtime + head + err - avail
        out: Dict[str, Any] = {"fits": short <= 0, "runtime_mib": round(runtime), "headroom_mib": round(head),
                               "available_mib": round(avail), "short_mib": max(0, round(short)), "basis": basis,
                               "error_mib": round(err), "record_at": rec.get("at"), "max_context": None}
        per = bpt
        name = f"dtype:{p.get('kv_dtype') or ''}"
        if not per and self.fit is not None and name in self.fit.names:
            per = float(self.fit.coef[self.fit.names.index(name)]) * (self.ratio if self.drafter_of(p) == "mtp" else 1.0)
        if per and not _int(p.get("kv_capacity")):
            window = window_tokens(p)
            nonkv = runtime - window * per / MIB
            lanes = max(1, _int(p.get("concurrency")) or 1)
            tokens = int((avail - head - err - nonkv) * MIB / per) // ROOM_KV_PAGE_TOKENS * ROOM_KV_PAGE_TOKENS
            out["max_context"] = tokens if tokens >= lanes * ROOM_KV_PAGE_TOKENS else 0
            out["nonkv_mib"] = round(nonkv)
        return out


def text(key: str, chk: Dict[str, Any]) -> str:
    """"qwen3.8-27b won't fit with these settings: needs 5126 MiB + 1024 MiB headroom, 3190 MiB free after
    the weights (2960 MiB short); most context that fits: 20k"."""
    what = (f"needs {chk['runtime_mib']:,} MiB" + (f" + {chk['headroom_mib']:,} MiB headroom" if chk["headroom_mib"] else "")
            + f", {chk['available_mib']:,} MiB free after the weights ({chk['short_mib']:,} MiB short)")
    ctx = chk.get("max_context")
    tail = (f"; most context that fits: {round(ctx / 1000)}k" if ctx else
            "; no context fits: change spec, concurrency or KV type" if ctx == 0 else "")
    return f"{key} won't fit with these settings: {what}{tail}"


__all__ = ["Bound", "deficit_mib", "is_refusal", "text", "window_tokens", "headroom_mib"]
