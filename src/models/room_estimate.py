"""Room estimator: what an NInfer-all start of one model takes on the GPU, part by part. Pure.

Parts: text weights, drafter (spec on), vision tower (resident only) and its workspace, workspace by
prefill chunk, CUDA graph allowance, per-lane state (Qwen3.5 GDN state + fixed block; rings for the
own-cache families), GPU snapshot / state slots, KV (pool or per-lane windows), headroom (auto pool).
Host RAM: host cache, pinned overlay / CPU vision tower, a host-resident token embedding
(``embedding_residency`` host: its table leaves the weights arena for pinned host RAM), routed experts in
host RAM, streamed KV (Qwen4: past ``kv_resident`` positions a lane's whole KV sits in pinned RAM) and
n-gram rows held in RAM.

Inputs: catalogue row (family, ``component_mib`` from the artifact header, ``kv_geometry``,
``observations``), the profile, every measured start of the model (src/models/room_learn.py solves
each setting's cost from them; a record of this exact config is reused as measured; the mean
unexplained remainder of the same-build starts is the "other" part), GPU total. Figures without
data come from ``ROOM_FAMILIES``.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from src.constants import (
    PROFILE_HOST_RAM_RESERVE_MIB,
    PROFILE_HOST_STATE_IMAGE_MIB,
    PROFILE_NGRAM_HOT_MIB,
    ROOM_AUTO_DRAFTERS,
    ROOM_CONFIG_KEYS,
    ROOM_DRAFTERS,
    ROOM_EXPERT_MARGINS_MIB,
    ROOM_FAMILIES,
    ROOM_GDN_FP16_FACTOR,
    ROOM_KV_PAGE_TOKENS,
    ROOM_QWEN35_KV_UNIT_BYTES,
    ROOM_VISION_CPU_HOST_FACTOR,
    ROOM_WORKSPACE_BASE_CHUNK,
)
from src.models import room_learn
from src.models.room_learn import Learned, host_experts, offgpu_experts, resident_vision, vision_mode

MIB = 1024 * 1024
M, L, E = "measured", "learned", "estimated"

LABELS = {
    "weights": "Text weights", "drafter": "Drafter", "vision": "Vision tower", "expert_cache": "Expert cache",
    "vision_workspace": "Vision workspace", "workspace": "Workspace", "graphs": "CUDA graphs",
    "lane_state": "Per-request state", "snapshots": "GPU snapshots", "state_slots": "GPU state slots",
    "shared": "Shared context buffers", "kv": "KV cache", "kv_extra": "More KV pool (auto)",
    "headroom": "Headroom", "other": "Other (measured)",
    "expert_warm_margin": "Kept free after warm-up", "expert_miss_staging": "Expert miss staging",
    "lane_snapshots": "Per-request snapshots", "lane_holds": "Stop-string holds",
    "indexer_keys": "Indexer keys (whole context)", "kv_staging": "KV staging (one layer, whole context)",
    "host_cache": "Host cache", "host_vision": "Vision tower (host)", "host_embedding": "Token embedding (host)",
    "host_experts": "Routed experts (host)", "host_kv": "Streamed KV (host)", "host_ngram": "N-gram rows (RAM)",
}

ORDER = ("weights", "drafter", "vision", "expert_cache", "vision_workspace", "workspace", "expert_miss_staging", "graphs",
         "lane_state", "lane_snapshots", "lane_holds", "state_slots", "snapshots", "shared", "kv", "indexer_keys",
         "kv_staging", "kv_extra", "other", "expert_warm_margin", "headroom")


def _int(v: Any) -> Optional[int]:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _pages(tokens: int) -> int:
    return -(-max(0, tokens) // ROOM_KV_PAGE_TOKENS) * ROOM_KV_PAGE_TOKENS


def _floor_pages(tokens: float) -> int:
    return max(0, int(tokens // ROOM_KV_PAGE_TOKENS) * ROOM_KV_PAGE_TOKENS)


def _k(n: Optional[int]) -> str:
    return "?" if n is None else f"{round(n / 1000)}k"


def device_kv_tokens(fam: Dict[str, Any], prof: Dict[str, Any], ctx: int) -> int:
    """KV positions a lane keeps on the GPU. Streaming families (Qwen4 / Flash-Next ``kv_stream``): ``kv_resident``
    N, all, or auto = ``kv_resident_auto`` (with device experts the engine streams only when the whole KV
    would take more than half the free memory: counted as streaming, the smaller GPU plan)."""
    if not fam.get("kv_stream"):
        return ctx
    res = str(prof.get("kv_resident") or "auto")
    if res == "all":
        return ctx
    return min(ctx, int(res) if res.isdigit() else int(fam.get("kv_resident_auto") or ctx))


def expert_margin(prof: Dict[str, Any], key: str) -> int:
    """An expert cache margin (MiB): the profile's, else the engine's own (ROOM_EXPERT_MARGINS_MIB)."""
    v = _int(prof.get(key))
    return v if v is not None and v >= 0 else ROOM_EXPERT_MARGINS_MIB[key]


def stream_parts(fam: Dict[str, Any], prof: Dict[str, Any], drafter: Optional[str]) -> Dict[str, float]:
    """The context-sized parts of a streaming family (Qwen4 / Flash-Next), MiB: ``paged_bpt`` (paged KV bytes a
    token a lane over every attention layer, the MTP block's with spec mtp), ``indexer_keys`` (the pooled
    keys of every position, on the GPU), ``kv_staging`` (one layer's whole-context paged KV, on the GPU
    while KV streams), ``host_kv`` (every streamed lane's paged KV in pinned host RAM). {} for other
    families."""
    if not fam.get("kv_stream"):
        return {}
    ctx, lanes = _int(prof.get("max_context")) or 0, max(1, _int(prof.get("concurrency")) or 1)
    layers = int(fam.get("kv_layers") or 0)
    pooled = float(fam.get("pooled_bytes_per_layer") or 0)
    per = float((fam.get("kv_bytes") or {}).get(str(prof.get("kv_dtype") or "")) or 0)
    if not layers or not per:
        return {}
    paged_layer = max(0.0, per - pooled * layers) / layers
    with_mtp = layers + (1 if drafter == "mtp" else 0)
    streamed = device_kv_tokens(fam, prof, ctx) < ctx
    out = {"paged_bpt": paged_layer * with_mtp, "indexer_keys": ctx * lanes * pooled * with_mtp / MIB}
    if streamed:
        out["kv_staging"] = ctx * paged_layer / MIB if fam.get("kv_staging") else 0.0
        out["host_kv"] = ctx * lanes * paged_layer * with_mtp / MIB
    return out


def drafter_of(profile: Dict[str, Any], components: List[str]) -> Optional[str]:
    """Drafter component the profile's spec loads, or None (spec none / not in the artifact)."""
    spec = profile.get("spec")
    if spec in ROOM_DRAFTERS:
        return spec
    if spec == "auto":
        return next((c for c in ROOM_AUTO_DRAFTERS if c in components), None)
    return None


class _Plan:
    """Raw per-part MiB (floats) of one profile, before the pool is sized."""

    def __init__(self):
        self.gpu: Dict[str, Tuple[float, str, str]] = {}
        self.host: Dict[str, Tuple[float, str, str]] = {}
        self.meta: Dict[str, Dict[str, Any]] = {}

    def put(self, key: str, mib: float, source: str, detail: str = "", host: bool = False) -> None:
        if mib > 0 or key in ("kv",):
            (self.host if host else self.gpu)[key] = (float(mib), source, detail)

    def fixed(self) -> float:
        return sum(v[0] for k, v in self.gpu.items() if k not in ("kv", "kv_extra", "snapshots"))


def _sizes(fam: Dict[str, Any], model: Dict[str, Any]):
    """Component size (MiB): file header, else the family figure."""
    header = model.get("component_mib") if isinstance(model.get("component_mib"), dict) else {}
    table = fam.get("weights_mib") or {}

    def size(c: str) -> float:
        return float(header[c]) if _int(header.get(c)) else float(table.get(c) or 0)
    return size


def _kv_prior(fam: Dict[str, Any], model: Dict[str, Any]):
    """Formula KV bytes per token (one lane, no MTP, no per-token sequence bytes) of a dtype."""
    def kv(dtype: str) -> Optional[float]:
        if fam.get("pool"):
            unit = ROOM_QWEN35_KV_UNIT_BYTES.get(dtype)
            geo = model.get("kv_geometry") if isinstance(model.get("kv_geometry"), dict) else {}
            units = geo.get("kv_units") if isinstance(geo.get("kv_units"), (int, float)) and geo["kv_units"] > 0 \
                else fam["kv_units"]
            return unit * units if unit else None
        v = (fam.get("kv_bytes") or {}).get(dtype)
        return float(v) if v else None
    return kv


SOURCE_TEXT = {M: "measured (this exact config)", E: "engine figure"}


def _starts(n: int) -> str:
    return f"{n} start{'s' if n != 1 else ''}"


def source_text(src: str, meta: Optional[Dict[str, Any]] = None) -> str:
    """Basis of a part: measured (this config) / exact: solved from N starts / fitted: N starts, +-X /
    not yet measured: engine figure (and which start would measure it)."""
    m = meta or {}
    err = m.get("error")
    if src == M:
        return "measured (this exact config)" + (f", ±{round(err)} MiB over {_starts(m['n'])}" if err else "")
    if m.get("basis") == "exact":
        return f"exact: solved from {_starts(m.get('n', 0))}"
    if m.get("basis") == "fitted":
        return f"fitted: {_starts(m.get('n', 0))}, ±{round(err or 0)} MiB (2 sigma)"
    if m.get("basis") == "setting":
        return "the setting"
    if m.get("basis") == "unmeasured":
        hints = m.get("hints") or []
        return "not yet measured: engine figure" + (f" ({'; '.join(hints)} would measure it)" if hints else "")
    return SOURCE_TEXT.get(src, src)


def _meta_of(pr: "room_learn.Prediction") -> Tuple[str, Dict[str, Any]]:
    src = L if pr.basis in ("exact", "fitted") else E
    return src, {"basis": pr.basis, "n": pr.n, "error": pr.error, "hints": pr.hints, "split": pr.split}


def _src(vals: List[str]) -> str:
    """Weakest of several sources."""
    return E if E in vals else L if L in vals else M


class _Ctx:
    """What the estimate knows about one model: family, catalogue row, learned costs."""

    def __init__(self, fam: Dict[str, Any], model: Dict[str, Any], records: List[Dict[str, Any]],
                 engine_build: Optional[str] = None):
        self.fam, self.model = fam, model
        self.comps = model.get("components") or list((fam.get("weights_mib") or {}).keys())
        self.size = _sizes(fam, model)
        self.kv_prior = _kv_prior(fam, model)
        self.learned = Learned(records, fam, lambda p: drafter_of(p, self.comps), self.size, self.kv_prior,
                               engine_build)
        self.image_rec = next((r for r in self.learned.same_build + self.learned.records
                               if _int(r.get("host_state_image_mib"))), None)


def _put(plan: "_Plan", key: str, mib: float, src: str, detail: str, meta: Optional[Dict[str, Any]] = None,
         host: bool = False) -> None:
    plan.put(key, mib, src, detail, host=host)
    if key in (plan.host if host else plan.gpu):
        plan.meta[key] = meta or {"basis": {M: "measured"}.get(src, "figure"), "n": 0, "error": 0.0 if src == M else None}


def _reuse(cx: "_Ctx", prof: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Same-build records of this exact config as one record: numbers averaged, ``_err`` = max deviation."""
    recs = [r for r in cx.learned.exact(prof) if cx.learned.is_same(r)]
    if not recs:
        return None
    out = dict(recs[0])
    errs: Dict[str, float] = {}
    for f in ("weights_mib", "workspace_mib", "cuda_graph_mib", "sequence_mib", "text_kv_mib", "kv_tokens",
              "available_after_weights_mib", "vision_workspace_mib", "slack_mib"):
        vals = [float(r[f]) for r in recs if _int(r.get(f)) is not None]
        if f in ("cuda_graph_mib", "available_after_weights_mib", "kv_tokens") and vals:
            vals = vals[:1]
        if vals:
            mean = sum(vals) / len(vals)
            out[f] = round(mean)
            errs[f] = max(abs(v - mean) for v in vals)
    nonkv = [float(r["sequence_mib"]) - float(r["text_kv_mib"]) for r in recs
             if _int(r.get("sequence_mib")) is not None and _int(r.get("text_kv_mib")) is not None]
    if nonkv:
        errs["_nonkv"] = max(abs(v - sum(nonkv) / len(nonkv)) for v in nonkv)
    out["_err"], out["_n"] = errs, len(recs)
    return out


def _ex_meta(ex: Dict[str, Any], *fields: str) -> Dict[str, Any]:
    return {"basis": "measured", "n": ex.get("_n", 1), "error": sum((ex.get("_err") or {}).get(f, 0.0) for f in fields)}


def _weights(plan: "_Plan", cx: _Ctx, prof: Dict[str, Any], ex: Optional[Dict[str, Any]]) -> None:
    lr = cx.learned
    x = lr.x("weights", prof)
    pieces = {k: (lr.coefficient(k) if lr.coefficient(k) is not None else lr.prior(k)) for k in x}
    if ex and _int(ex.get("weights_mib")):
        total, src, meta = float(ex["weights_mib"]), M, _ex_meta(ex, "weights_mib")
    else:
        src, meta = _meta_of(lr.predict("weights", prof))
        total = lr.predict("weights", prof).value
    whole = max(1e-9, sum(pieces.values()))
    scale = total / whole
    groups: Dict[str, List[Tuple[str, float]]] = {}
    for k, v in pieces.items():
        part = ("weights" if k in ("text", "opt:embedding_q4", "opt:lm_head_q6", "opt:embedding_host",
                                   "opt:host_experts") else
                "vision" if k == "vision" else "drafter")
        groups.setdefault(part, []).append((k.split(":")[-1], v))
    for part, items in groups.items():
        v = sum(x for _, x in items)
        name = items[0][0]
        how = ("weights arena of this config" if src == M else "solved from the weights arenas" if src == L else
               "file header" if _int((cx.model.get("component_mib") or {}).get(name)) else "family figure")
        opts = [n for n, _ in items[1:]]
        share = dict(meta, error=None if meta.get("error") is None else meta["error"] * v / whole)
        _put(plan, part, v * scale, src, f"{name}: {how}" + (f" (with {', '.join(opts)})" if opts else ""), share)


def _state_image(cx: _Ctx, prof: Dict[str, Any]) -> Tuple[float, str]:
    r = cx.image_rec
    if r:
        img, src = float(r["host_state_image_mib"]), M
        if bool(r["profile"].get("gdn_state_fp16")) != bool(prof.get("gdn_state_fp16")):
            img *= ROOM_GDN_FP16_FACTOR if prof.get("gdn_state_fp16") else 1 / ROOM_GDN_FP16_FACTOR
            src = E
        return img, src
    img = float(cx.fam.get("state_mib") or PROFILE_HOST_STATE_IMAGE_MIB)
    return (img * ROOM_GDN_FP16_FACTOR if prof.get("gdn_state_fp16") else img), E


def _kv_bytes(cx: _Ctx, prof: Dict[str, Any], ex: Optional[Dict[str, Any]]
              ) -> Tuple[Optional[float], str, str, Dict[str, Any]]:
    """(bytes per token per lane, source, detail, meta: error in bytes per token); None without a figure."""
    fam, lr = cx.fam, cx.learned
    dtype = prof.get("kv_dtype") or ""
    ratio = float(fam.get("mtp_kv_ratio") or 1.0)
    meas = room_learn.measured("kv_bpt", ex, ratio, fam) if ex else None
    dev = _pages(device_kv_tokens(fam, prof, _int(prof.get("max_context")) or 0))
    lanes = max(1, _int(prof.get("concurrency")) or 1)
    if fam.get("kv_stream") and ex and _int(ex.get("text_kv_mib")) and dev:
        bpt = float(ex["text_kv_mib"]) * MIB / (dev * lanes)
        return bpt, M, f"{dtype}: this config's GPU KV windows, {round(bpt):,} B/token", \
            {"basis": "measured", "n": ex.get("_n", 1), "error": 0.0}
    if meas:
        bpt, src, detail = meas, M, f"{dtype}: this config's KV pool"
        meta = {"basis": "measured", "n": ex.get("_n", 1), "error": 0.0}
    else:
        pr = lr.predict("kv_bpt", prof)
        bpt = pr.value
        src, meta = _meta_of(pr)
        detail = f"{dtype}: " + ("solved from the KV pools" if src == L else "formula")
        if src == E:
            for r in lr.same_build + lr.records:
                other = r["profile"].get("kv_dtype") or ""
                got = lr.coefficient(f"dtype:{other}")
                scale = room_learn.kv_unit_scale(other, dtype) if fam.get("pool") else None
                if got and scale:
                    bpt, detail = got * scale, f"{dtype}: the measured {other} pool scaled by format bytes"
                    break
        if not bpt:
            return None, E, f"no figure for {dtype}", meta
    if fam.get("pool") and drafter_of(prof, cx.comps) == "mtp":
        bpt *= ratio
        detail += ", MTP drafts +6%"
    return bpt + fam.get("seq_bytes_per_token", 0), src, f"{detail}, {round(bpt):,} B/token", meta


def _plan(cx: _Ctx, prof: Dict[str, Any], ex: Optional[Dict[str, Any]]) -> Tuple["_Plan", Dict[str, Any]]:
    """Every part but KV / snapshots sized; facts for the pool step. ``ex`` = a record of this exact config."""
    fam, lr = cx.fam, cx.learned
    plan = _Plan()
    lanes = max(1, _int(prof.get("concurrency")) or 1)
    ctx = _int(prof.get("max_context")) or 0
    _weights(plan, cx, prof, ex)
    cache = _int(prof.get("expert_cache_mib"))
    if cache and offgpu_experts(prof, fam):
        _put(plan, "expert_cache", float(cache), M, "routed experts cached on the GPU (the setting)",
             {"basis": "setting", "n": 0, "error": 0.0})
    chunk = _int(prof.get("prefill_chunk")) or ROOM_WORKSPACE_BASE_CHUNK
    if ex and _int(ex.get("workspace_mib")):
        ws, src, meta = float(ex["workspace_mib"]), M, _ex_meta(ex, "workspace_mib")
    else:
        pr = lr.predict("workspace", prof)
        ws, (src, meta) = pr.value, _meta_of(pr)
    if resident_vision(prof, fam):
        tokens = _int(prof.get("vision_max_tokens")) or 0
        per = lr.coefficient("vision_token")
        vws = tokens * (per if per is not None else lr.prior("vision_token"))
        if ex and _int(ex.get("vision_workspace_mib")):
            vws = float(ex["vision_workspace_mib"])
        vws = min(vws, ws)
        _put(plan, "vision_workspace", vws, src, f"{tokens:,} tokens an image", dict(meta, error=0.0 if meta.get("error") is not None else None))
        ws -= vws
    split = _int(prof.get("prefill_split_workspace_mib"))
    stream = stream_parts(fam, prof, drafter_of(prof, cx.comps))
    if ex and _int(ex.get("workspace_mib")):
        ws -= room_learn.workspace_extras(fam, prof, drafter_of(prof, cx.comps), ex)
    _put(plan, "workspace", ws, src, f"prefill chunk {chunk:,}"
         + (f", split workspace {split:,} MiB" if split else ""), meta)
    if fam.get("expert_margins") and offgpu_experts(prof, fam) and not _int(prof.get("expert_cache_mib")):
        staging = expert_margin(prof, "expert_miss_staging_mib")
        _put(plan, "expert_miss_staging", staging, M, "device staging for missing experts, taken from the "
             "cache (expert_miss_staging_mib)", {"basis": "setting", "n": 0, "error": 0.0})
        warm = expert_margin(prof, "expert_cache_warm_margin_mib")
        _put(plan, "expert_warm_margin", warm, M, "free after the warm-up completes the automatic cache, "
             "for kernels, libraries and the desktop (expert_cache_warm_margin_mib)",
             {"basis": "setting", "n": 0, "error": 0.0})
    if "indexer_keys" in stream:
        _put(plan, "indexer_keys", stream["indexer_keys"], E, f"{lanes} x {_k(ctx)} positions, 128 B a position a "
             "layer, never streamed")
    if stream.get("kv_staging"):
        _put(plan, "kv_staging", stream["kv_staging"], E, f"one layer's {_k(ctx)} paged KV a prompt chunk reads")
    if ex and _int(ex.get("cuda_graph_mib")):
        gr, src, meta = float(ex["cuda_graph_mib"]), M, _ex_meta(ex, "cuda_graph_mib")
    else:
        pr = lr.predict("graphs", prof)
        gr, (src, meta) = pr.value, _meta_of(pr)
    drafter = drafter_of(prof, cx.comps)
    allowance = _int(prof.get("cuda_graph_allowance_mib"))
    _put(plan, "graphs", gr, src, f"allowance {allowance:,} MiB (the setting)" if allowance else
         f"{drafter or 'no drafter'}, {lanes} lane{'s' if lanes > 1 else ''}", meta)
    facts: Dict[str, Any] = {"lanes": lanes, "ctx": ctx, "paged_bpt": stream.get("paged_bpt")}
    if fam.get("pool"):
        img, img_src = _state_image(cx, prof)
        meas = room_learn.measured("seq_nonkv", ex, 1.0, fam) if ex else None
        if meas:
            seq, src, meta = meas, M, _ex_meta(ex, "_nonkv")
        else:
            pr = lr.predict("seq_nonkv", prof)
            seq, (src, meta) = pr.value, _meta_of(pr)
        _put(plan, "lane_state", seq, src, f"{lanes} x {round(seq / lanes)} MiB (recurrent state"
             f"{', drafter' if drafter in (fam.get('spec_lane_mib') or {}) else ''})", meta)
        facts["image"], facts["image_src"] = img, img_src
        if prof.get("cache_mode") == "catalog":
            slots = _int(prof.get("device_state_slots")) or 0
            _put(plan, "state_slots", slots * img, img_src, f"{slots} x {round(img)} MiB")
            facts["slots"], facts["slots_default"] = 0, False
        else:
            asked = _int(prof.get("device_snapshot_slots")) or 0
            facts["slots"] = asked or lanes + 2
            facts["slots_default"] = not asked
        headroom = _int(prof.get("kv_headroom_mib"))
        auto = not _int(prof.get("kv_capacity"))
        if auto:
            told = _int((ex or {}).get("kv_headroom_mib"))
            _put(plan, "headroom", 1024 if headroom is None else headroom,
                 M if told is not None and told == headroom else E, "kept free by the auto pool",
                 {"basis": "setting", "n": 0, "error": 0.0})
        facts["auto"] = auto
    else:
        dtype = prof.get("kv_dtype") or ""
        ring = fam.get("ring_mib")
        if isinstance(ring, dict):
            pair = ring.get(dtype) or next(iter(ring.values()))
            ring = pair[1 if drafter == "mtp" else 0] * (2 if prof.get("cache_mode", "own") != "none" else 1)
        extra = float((fam.get("spec_ring_mib") or {}).get(drafter, 0))
        _put(plan, "lane_state", (float(ring or 0) + extra) * lanes, E,
             f"{lanes} x {round((ring or 0) + extra)} MiB " + ("recurrent state" if fam.get("lane_snapshot_mib") else
                                                               "sliding rings") + (f" (with {drafter}'s)" if extra else ""))
        if fam.get("lane_snapshot_mib"):
            snap = float(fam["lane_snapshot_mib"])
            _put(plan, "lane_snapshots", snap * lanes, E, f"{lanes} x {round(snap)} MiB (context cache anchors)")
            if fam.get("lane_hold_mib") and (prof.get("structured_output") or prof.get("cache_mode", "own") != "none"):
                hold = float(fam["lane_hold_mib"])
                _put(plan, "lane_holds", hold * lanes, E, f"{lanes} x {round(hold)} MiB (a stop string's or banned "
                     "word's hold: context cache or structured output)")
        shared = fam.get("shared_bytes_per_token") or {}
        per = shared.get(dtype, shared.get("*", 0))
        if per or fam.get("shared_fixed_mib"):
            _put(plan, "shared", per * ctx / MIB + (fam.get("shared_fixed_mib") or 0), E,
                 f"{per:,} B per context token, all lanes")
        facts["shared_per_token"] = per
        facts["auto"] = False
        if fam.get("headroom_mib"):
            _put(plan, "headroom", float(fam["headroom_mib"]), E, "kept free by the engine at its largest fit")
    return plan, facts


def _resolve(plan: _Plan, facts: Dict[str, Any], fam: Dict[str, Any], prof: Dict[str, Any], bpt: float,
             budget: Optional[float], native: Optional[int], margin: float = 0.0) -> Dict[str, Any]:
    """Pool / windows, snapshot slots, fit verdict and the most context that fits. ``margin`` = the error bar
    (MiB): the verdict and the most context use the upper bound of the cost."""
    lanes, ctx = facts["lanes"], facts["ctx"]
    window = _pages(ctx) * bpt / MIB
    fixed = plan.fixed()
    out: Dict[str, Any] = {"kv_tokens": None, "slots": None, "fits": None, "max_ctx": None, "free": None}
    if fam.get("pool"):
        img, slots, default = facts.get("image", 0.0), facts.get("slots", 0), facts.get("slots_default", False)
        cap = _int(prof.get("kv_capacity")) or 0
        if budget is not None:
            avail = budget - fixed
            need = window if facts["auto"] else _pages(cap) * bpt / MIB
            while default and slots > 1 and avail - slots * img < need:
                slots -= 1
            least = 1 if default else slots
            out["max_ctx"] = _floor_pages((avail - margin - least * img) * MIB / bpt) if bpt else None
            if facts["auto"]:
                pool = max(0.0, avail - slots * img)
                out["kv_tokens"] = _floor_pages(pool * MIB / bpt)
                out["kv_tokens_low"] = _floor_pages(max(0.0, pool - margin) * MIB / bpt)
                out["fits"] = out["kv_tokens_low"] >= ctx > 0
                if not out["fits"]:
                    plan.put("kv", window, E, f"one {_k(ctx)} window; the pool would hold {_k(out['kv_tokens'])}")
                else:
                    kv = min(pool, window * lanes)
                    full = min(lanes, out["kv_tokens"] // max(1, ctx))
                    plan.put("kv", kv, E, f"{full} full window{'s' if full != 1 else ''} of {_k(ctx)}")
                    if pool > kv:
                        plan.put("kv_extra", pool - kv, E, f"pool {_k(out['kv_tokens'])} tokens in all")
            else:
                plan.put("kv", need, E, f"kv_capacity {cap:,} tokens")
                out["kv_tokens"] = _pages(cap)
        else:
            tokens = _pages(cap) if cap else _pages(ctx) * lanes
            plan.put("kv", tokens * bpt / MIB, E, f"{_k(tokens)} tokens")
        if slots and prof.get("cache_mode") != "catalog":
            plan.put("snapshots", slots * img, E, f"{slots} x {round(img)} MiB"
                     + (f" ({facts['slots']} asked, fewer to fit)" if slots < facts["slots"] else ""))
        out["slots"] = slots
    else:
        dev = device_kv_tokens(fam, prof, ctx)
        if dev < ctx:
            window = _pages(dev) * (facts.get("paged_bpt") or bpt) / MIB
            plan.put("kv", window * lanes, E, f"{lanes} x {_k(dev)} on the GPU of a {_k(ctx)} window "
                                              "(the rest streams from host RAM)")
            if budget is not None:
                grows = sum(plan.gpu.get(k, (0.0,))[0] for k in ("indexer_keys", "kv_staging"))
                per_tok = grows / ctx if ctx else 0.0
                room = budget - margin - (fixed - grows) - window * lanes
                if room < 0:
                    out["max_ctx"] = 0
                elif per_tok > 0:
                    out["max_ctx"] = _floor_pages(room / per_tok)
                else:
                    out["max_ctx"] = native or ctx
        else:
            plan.put("kv", window * lanes, E, f"{lanes} x {_k(ctx)} window")
        if budget is not None and dev >= ctx:
            per_ctx = lanes * bpt + facts.get("shared_per_token", 0)
            shared_now = plan.gpu.get("shared", (0.0,))[0]
            room = budget - margin - (fixed - shared_now) - (fam.get("shared_fixed_mib") or 0)
            out["max_ctx"] = _floor_pages(room * MIB / per_ctx) if per_ctx else None
            if fam.get("kv_stream") and str(prof.get("kv_resident") or "auto") == "auto" and native:
                out["max_ctx"] = native
    total = sum(v[0] for v in plan.gpu.values())
    if budget is not None:
        out["free"] = budget - total
        if out["fits"] is None:
            out["fits"] = total + margin <= budget
    if out["max_ctx"] is not None and native:
        limit = native * 4 if prof.get("rope_yarn") else native
        out["capped"] = out["max_ctx"] > limit
        out["max_ctx"] = min(out["max_ctx"], limit)
    return out


def _host(plan: _Plan, cx: _Ctx, prof: Dict[str, Any], ex: Optional[Dict[str, Any]]) -> None:
    if prof.get("cache_mode") == "catalog":
        img, src = _state_image(cx, prof)
        kv, slots = _int(prof.get("host_kv_mib")) or 0, _int(prof.get("host_state_slots")) or 0
        plan.put("host_cache", kv + slots * img, src, f"host KV {kv:,} MiB + {slots} x {round(img)} MiB state images",
                 host=True)
    elif _int(prof.get("host_cache_mib")):
        mib = _int(prof["host_cache_mib"])
        meas = _int((ex or {}).get("host_cache_budget_mib"))
        plan.put("host_cache", mib, M if meas == mib else E, "pinned, KV blocks and state snapshots", host=True)
    if prof.get("embedding_residency") == "host" and "embedding_host" in (cx.fam.get("weight_options_mib") or {}):
        got = cx.learned.coefficient("opt:embedding_host")
        mib = -(got if got is not None else cx.learned.prior("opt:embedding_host"))
        plan.put("host_embedding", mib, L if got is not None else E,
                 "pinned; prompt and decode read it over PCIe (output unchanged)", host=True)
    fam = cx.fam
    if host_experts(prof, fam):
        row = _int(cx.model.get("host_experts_mib"))
        mib = row or -float((fam.get("weight_options_mib") or {}).get("host_experts", 0))
        plan.put("host_experts", mib, E, "pinned; the GPU keeps a cache of the most routed"
                 + (" (automatic: the GPU memory left)" if not _int(prof.get("expert_cache_mib")) else ""), host=True)
    ctx, lanes = _int(prof.get("max_context")) or 0, max(1, _int(prof.get("concurrency")) or 1)
    stream = stream_parts(fam, prof, drafter_of(prof, cx.comps))
    if stream.get("host_kv"):
        plan.put("host_kv", stream["host_kv"], E, f"{lanes} x {_k(ctx)} positions of paged KV, every one held in "
                 "pinned RAM; the GPU reads the selected blocks", host=True)
    rows = prof.get("ngram_residency")
    if rows in ("ram", "ram-hot"):
        mib = (_int(cx.model.get("ngram_table_mib")) or 0) if rows == "ram" else \
            (_int(prof.get("ngram_ram_mib")) or PROFILE_NGRAM_HOT_MIB)
        plan.put("host_ngram", mib, E, "the whole table" if rows == "ram" else "the hot rows; the rest from disk",
                 host=True)
    if prof.get("vision") and vision_mode(prof, fam) in ("overlay", "cpu"):
        size = cx.size("vision")
        cpu = vision_mode(prof, fam) == "cpu"
        plan.put("host_vision", size * (ROOM_VISION_CPU_HOST_FACTOR if cpu else 1), E,
                 "decoded for the CPU" if cpu else "pinned, streamed through a GPU window", host=True)


def _residual(cx: _Ctx, rec: Dict[str, Any]) -> Optional[float]:
    """What a start used beyond its own measured parts (snapshots by formula); None without the numbers."""
    after, kv = _int(rec.get("available_after_weights_mib")), _int(rec.get("text_kv_mib"))
    tokens = _int(rec.get("kv_tokens"))
    if not after or not kv or not tokens:
        return None
    prof = rec["profile"]
    plan, facts = _plan(cx, prof, rec)
    fixed = plan.fixed() - sum(plan.gpu.get(k, (0.0,))[0] for k in ("weights", "drafter", "vision"))
    snap = 0.0
    if cx.fam.get("pool"):
        slots = facts.get("slots") or 0
        if _int(rec.get("device_snapshot_slots")) is not None:
            slots = _int(rec["device_snapshot_slots"])
        elif facts.get("slots_default") and facts.get("auto"):
            need = _pages(facts["ctx"]) * kv / tokens
            while slots > 1 and after - fixed - slots * facts["image"] < need:
                slots -= 1
        snap = slots * facts.get("image", 0.0)
    if cx.fam.get("pool") and facts.get("auto"):
        return after - fixed - snap - kv
    needs = _int(rec.get("needs_mib"))
    if not cx.fam.get("pool") and needs:
        rings = float(cx.fam.get("ring_mib") or 0) * facts.get("lanes", 1) if cx.fam.get("kv_has_ring") else 0.0
        outside = sum(plan.gpu.get(k, (0.0,))[0] for k in ("headroom", "expert_warm_margin", "expert_cache",
                                                             "lane_snapshots", "lane_holds"))
        return needs - (fixed - outside - rings) - kv
    slack = _int(rec.get("slack_mib"))
    return None if slack is None else after - fixed - snap - kv - slack


def _gather(key: str, model: Dict[str, Any], records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The model's records (observations, last fit, newest, the view's history), newest first, once each."""
    out, seen = [], set()
    rows = list(model.get("observations") or []) + [model.get("last_fit"), model.get("memory")] + list(records)
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("profile"), dict):
            continue
        if (r["profile"].get("model") or r.get("model")) != key:
            continue
        ident = (r.get("at"), r.get("source"), r.get("kv_tokens"), r.get("weights_mib"))
        if ident in seen:
            continue
        seen.add(ident)
        out.append(r)
    return sorted(out, key=lambda r: str(r.get("at") or ""), reverse=True)


def _fmt_delta(mib: float) -> str:
    sign = "+" if mib >= 0 else "-"
    return f"{sign}{abs(mib) / 1024:.1f} GiB" if abs(mib) >= 1024 else f"{sign}{abs(round(mib)):,} MiB"


MODEL_KEYS = ("weights", "drafter", "vision", "expert_cache", "vision_workspace", "workspace", "expert_miss_staging",
              "graphs", "lane_state", "lane_snapshots", "lane_holds", "state_slots", "snapshots", "other",
              "expert_warm_margin", "headroom")
CONTEXT_KEYS = ("kv", "shared", "indexer_keys", "kv_staging")
MODEL_SETTINGS = ("spec", "draft_tokens", "vision", "vision_residency", "vision_max_tokens", "prefill_chunk",
                  "gdn_state_fp16", "cache_mode", "device_snapshot_slots", "device_state_slots", "kv_headroom_mib",
                  "concurrency", "embedding_q4", "embedding_residency", "lm_head_q6", "lm_head_draft",
                  "fast_prefill_kernel", "cuda_graph_allowance_mib", "prefill_split_workspace_mib",
                  "dflash2_drafter_q4", "expert_cache_mib", "expert_residency", "expert_cache_warm_margin_mib",
                  "expert_miss_staging_mib", "structured_output")
CONTEXT_SETTINGS = ("max_context", "concurrency", "kv_dtype", "kv_capacity", "kv_resident")


def _blocks(plan: "_Plan", budget: Optional[float], prof: Dict[str, Any], auto_cache: bool = False,
            measured_cache: Optional[int] = None) -> List[Dict[str, Any]]:
    """Model (fixed by the model and its settings) / Context (scales with context x lanes, KV type) / Leftover;
    ``parts`` = the plan parts each block sums (every MiB in one block). With experts in host RAM and the
    automatic cache the leftover is the expert cache (``expert_cache``; ``measured_mib`` = a start's)."""
    out = []
    for key, keys, settings in (("model", MODEL_KEYS, MODEL_SETTINGS), ("context", CONTEXT_KEYS, CONTEXT_SETTINGS)):
        here = [k for k in keys if k in plan.gpu]
        errs = [plan.meta.get(k, {}).get("error") for k in here]
        out.append({"key": key, "label": key.capitalize(), "mib": round(sum(plan.gpu[k][0] for k in here)),
                    "error_mib": round(sum(e for e in errs if e)),
                    "unmeasured": [k for k in here if plan.meta.get(k, {}).get("basis") == "unmeasured"],
                    "settings": [s for s in settings if s in prof], "parts": here})
    if budget is not None:
        left = {"key": "leftover", "label": "Leftover", "mib": round(budget - out[0]["mib"] - out[1]["mib"]),
                "error_mib": out[0]["error_mib"] + out[1]["error_mib"], "unmeasured": [], "settings": [], "parts": []}
        if auto_cache:
            left.update(label="Expert cache (automatic)", expert_cache=True, settings=["expert_cache_mib"],
                        **({"measured_mib": measured_cache} if measured_cache else {}))
        out.append(left)
    return out


def _changes(cx: _Ctx, prof: Dict[str, Any], last: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Setting by setting from the newest start to ``prof``: what each change moves, Model and Context."""
    if not last:
        return []
    cur = dict(last["profile"])
    out = []

    def cost(p):
        ex = _reuse(cx, p)
        plan, facts = _plan(cx, p, ex)
        bpt, kv_src, _, _ = _kv_bytes(cx, p, ex)
        model = sum(plan.gpu[k][0] for k in MODEL_KEYS if k in plan.gpu) + \
            (facts.get("slots") or 0) * facts.get("image", 0.0)
        per_tok = (bpt if cx.fam.get("kv_stream") and kv_src == M else facts.get("paged_bpt")) or bpt or 0
        context = _pages(device_kv_tokens(cx.fam, p, facts["ctx"])) * per_tok / MIB * facts["lanes"] + \
            sum(plan.gpu.get(k, (0.0,))[0] for k in CONTEXT_KEYS if k != "kv")
        return model, context, plan, kv_src

    m0, c0, plan_a, _ = cost(cur)
    for k in ROOM_CONFIG_KEYS:
        if prof.get(k) == cur.get(k):
            continue
        nxt = {**cur, k: prof.get(k)}
        m1, c1, plan_b, kv_b = cost(nxt)
        moved = [plan_b.gpu[p][1] for p in plan_b.gpu if p not in ("kv", "kv_extra", "other")
                 and round(plan_b.gpu[p][0]) != round(plan_a.gpu.get(p, (0.0,))[0])]
        if round(c1) != round(c0):
            moved.append(kv_b)
        src = _src(moved or [M])
        what = f"{k} {cur.get(k)} -> {prof.get(k)}"
        lines = [f"{name} {_fmt_delta(d)} ({what})" for name, d in (("Model", m1 - m0), ("Context", c1 - c0))
                 if round(d)]
        out.append({"key": k, "from": cur.get(k), "to": prof.get(k), "model_mib": round(m1 - m0),
                    "context_mib": round(c1 - c0), "mib": round(m1 - m0 + c1 - c0), "source": src,
                    "text": "; ".join(lines) or f"No change ({what})"})
        cur, m0, c0, plan_a = nxt, m1, c1, plan_b
    return out


MEASURED_RESERVES = {"indexer_keys": "indexer_pooled_keys", "kv_staging": "kv_staging",
                     "lane_snapshots": "sequence_snapshots", "lane_holds": "sequence_holds",
                     "expert_miss_staging": "expert_miss_staging", "expert_warm_margin": "expert_cache_warm_margin"}
ENGINE_RESERVES = {
    "expert_prefill_buffers": ("Expert prefill buffers", "expert_prefill_buffers", "workspace"),
    "span_planes": ("Prompt span planes (its stack)", "expert_span_share", "workspace"),
    "group_workspace": ("Span group workspace", "expert_group_share / expert_group_tokens", "workspace"),
    "head_gather": ("Head gather (tensor parallelism)", "head_gather_mib", "workspace"),
    "device_span_reserve": ("Device experts' span reserve", "expert_device_span_reserve_mib", "kept_free"),
    "host_cache_pin_reserve": ("Context cache pages pinned at start", "host_cache_pin_reserve_mib", "host_cache"),
}
RESERVE_WITHIN = ("model", "context", "workspace", "outside", "verdict", "transient", "expert_cache", "kept_free",
                  "host_cache", "host")


def apply_measured_reserves(plan: "_Plan", ex: Optional[Dict[str, Any]]) -> None:
    """The parts a start of this config measured (``reserves_mib``) replace the formula's."""
    got = (ex or {}).get("reserves_mib") if isinstance((ex or {}).get("reserves_mib"), dict) else {}
    for part, name in MEASURED_RESERVES.items():
        v = _int(got.get(name))
        if part in plan.gpu and v is not None:
            plan.gpu[part] = (float(v), M, plan.gpu[part][2] + "; measured by a start of these settings")
            plan.meta[part] = {"basis": "measured", "n": 1, "error": 0.0}


def _reserves(plan: "_Plan", fam: Dict[str, Any], prof: Dict[str, Any], reserve: float, reserve_src: str,
              gpu_other_mib: Optional[int], margin: float, margin_set: bool,
              ex: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every margin and reserve of the plan, one line each, so context is planned from them (the user may run at
    the knife edge): ``within`` = where it sits (RESERVE_WITHIN; each MiB once); ``counted`` = inside Model
    / Context (or the GPU budget); ``setting`` = the profile key (or host option) that sets it; ``basis`` =
    measured (a start reported it) / setting / estimated (the formula, until a start of these settings
    reports it). The workspace line carries ``lent_mib``: the engine's figure of how much of its parts the
    expert cache borrows between prompts (not memory of its own)."""
    out: List[Dict[str, Any]] = []

    def line(key, label, mib, setting, counted, detail, basis, within, **extra):
        out.append({"key": key, "label": label, "mib": round(mib), "setting": setting, "counted": counted,
                    "detail": detail, "basis": basis, "within": within, **extra})
    other = _int(gpu_other_mib)
    rb = "measured" if reserve_src in (M, L) else "estimated"
    if other is not None and other <= reserve:
        line("gpu_driver", "CUDA context + driver", reserve - other, None, True,
             "the GPU memory the engine's starts could not use, less the other GPU users", rb, "outside")
        line("gpu_other", "Other GPU users (desktop)", other, None, True, "measured now (nvidia-smi)", "measured",
             "outside")
    else:
        line("gpu_reserve", "CUDA context + driver (+desktop)", reserve, None, True,
             "measured by the last starts" if rb == "measured" else "prior until a start measures it", rb, "outside")
    got = (ex or {}).get("reserves_mib") if isinstance((ex or {}).get("reserves_mib"), dict) else {}
    if "workspace" in plan.gpu and fam.get("kv_stream"):
        lent = _int(got.get("expert_cache_lent"))
        apart = any(_int(got.get(n)) for n, v in ENGINE_RESERVES.items() if v[2] == "workspace")
        line("workspace", "Prefill workspace", plan.gpu["workspace"][0], "prefill_chunk", True,
             plan.gpu["workspace"][2] + ("; holds the span planes, group workspace and prefill buffers (listed "
                                         "under it)" if apart else "; holds the span planes, group workspace and "
                                         "prefill buffers until a start reports them apart")
             + (f"; the expert cache borrows {lent:,} MiB of them between prompts (the engine's figure, not "
                "memory of its own)" if lent else ""),
             "measured" if plan.gpu["workspace"][1] == M else "estimated", "model",
             **({"lent_mib": lent} if lent else {}))
    if fam.get("expert_margins") and offgpu_experts(prof, fam):
        line("expert_start_margin", "Expert cache start margin", expert_margin(prof, "expert_cache_start_margin_mib"),
             "expert_cache_start_margin_mib", False, "kept free while the cache first sizes; the warm-up gives it "
             "back (automatic cache) or a fixed cache stays below it", "setting", "transient")
        if _int(prof.get("expert_cache_mib")):
            line("expert_miss_staging", LABELS["expert_miss_staging"],
                 expert_margin(prof, "expert_miss_staging_mib"), "expert_miss_staging_mib", False,
                 "taken from the fixed expert cache's size", "setting", "expert_cache")
    settings = {"expert_warm_margin": "expert_cache_warm_margin_mib", "expert_miss_staging": "expert_miss_staging_mib",
                "headroom": "kv_headroom_mib" if fam.get("pool") else None, "indexer_keys": "max_context",
                "kv_staging": "max_context", "lane_snapshots": "concurrency", "lane_holds": "concurrency"}
    for key in ("expert_warm_margin", "expert_miss_staging", "indexer_keys", "kv_staging", "lane_snapshots",
                "lane_holds", "headroom"):
        if key in plan.gpu:
            basis = "measured" if (plan.meta.get(key) or {}).get("basis") == "measured" else \
                "setting" if key in ("expert_warm_margin", "expert_miss_staging", "headroom") else "estimated"
            line(key, LABELS[key], plan.gpu[key][0], settings.get(key), True, plan.gpu[key][2], basis,
                 "context" if key in CONTEXT_KEYS else "model")
    for name, (label, setting, within) in ENGINE_RESERVES.items():
        v = _int(got.get(name))
        if v:
            line(name, label, v, setting, False, f"inside: {within.replace('_', ' ')}", "measured", within)
    if margin or margin_set:
        line("uncertainty", "Uncertainty kept", margin, "room_margin_mib", True,
             ("set on the host" + (": 0 = no safety margin, the verdict plans to the knife edge" if not margin else "")
              if margin_set else "the error bars of the parts not yet measured exactly: the verdict and the most "
              "context count them (host option room_margin_mib; 0 = none)"), "setting" if margin_set else "estimated",
             "verdict")
    host = _int(prof.get("host_ram_reserve_mib"))
    line("host_reserve", "Host RAM kept free for the system", host if host is not None else PROFILE_HOST_RAM_RESERVE_MIB,
         "host_ram_reserve_mib", False, "host RAM: the pinned check compares the pins with the measured available "
         "less this", "setting", "host")
    return out


def estimate_room(model: Dict[str, Any], profile: Dict[str, Any], *, records: Optional[List[Dict[str, Any]]] = None,
                  gpu_total_mib: Optional[int] = None, engine_build: Optional[str] = None,
                  gpu_other_mib: Optional[int] = None, margin_mib: Optional[int] = None) -> Dict[str, Any]:
    """Per-part GPU plan of ``profile`` for catalogue row ``model``, learned from the model's measured starts.

    -> {total_mib, budget_mib, gpu_total_mib, reserve_mib, free_mib, free_after_start_mib, fits,
        max_context_that_fits, kv_tokens, kv_bytes_per_token, device_snapshot_slots,
        parts[{key,label,mib,source: measured|learned|estimated,source_text,observations,detail}], host_parts[...],
        host_total_mib, confidence measured|learned|partly learned|estimated|none, observations, changes[], basis, notes}"""
    model = model if isinstance(model, dict) else {}
    prof = {**(model.get("settings") or {}), **(profile or {})}
    key = prof.get("model") or model.get("key") or model.get("id") or ""
    prof["model"] = key
    family = model.get("family") or ""
    notes: List[str] = []
    fam = ROOM_FAMILIES.get(family)
    if fam is None:
        return {"total_mib": None, "budget_mib": None, "parts": [], "host_parts": [], "fits": None,
                "max_context_that_fits": None, "confidence": "none", "basis": "", "changes": [],
                "notes": [f"No memory figures for the {family} family: Test fit measures it" if family else
                          "The host's model list is not read yet (asleep or no control port)"]}
    allrecs = [r for r in ([model.get("last_fit"), model.get("memory")] + list(records or [])) if isinstance(r, dict)]
    recs = _gather(key, model, list(records or []))
    cx = _Ctx(fam, model, recs, engine_build)
    lr = cx.learned
    exact = lr.exact(prof)
    ex = _reuse(cx, prof)
    newest = (lr.same_build or lr.records or [None])[0]
    total_gpu = gpu_total_mib or next((_int(r.get("gpu_total_mib")) for r in lr.same_build + allrecs
                                       if _int(r.get("gpu_total_mib"))), None)
    meas_reserve = room_learn.measured("reserve", ex, 1.0) if ex else None
    if meas_reserve is not None:
        reserve, reserve_src, reserve_err = meas_reserve, M, 0.0
    else:
        pr = lr.predict("reserve", prof)
        reserve, (reserve_src, rmeta), reserve_err = pr.value, _meta_of(pr), pr.error
    res_list = [v for v in (_residual(cx, r) for r in ([ex] if ex else lr.records)) if v is not None]
    other = sum(res_list) / len(res_list) if res_list else 0.0
    other_meta = {"basis": "measured" if ex else ("exact" if res_list and max(abs(v - other) for v in res_list)
                                                  <= 1 else "fitted") if res_list else "figure",
                  "n": len(res_list), "error": max((abs(v - other) for v in res_list), default=0.0) if res_list else None}
    other_src = M if ex else L if res_list else E
    if other < 0:
        reserve, other = max(0.0, reserve + other), 0.0
    budget = total_gpu - reserve if total_gpu else None
    plan, facts = _plan(cx, prof, ex)
    apply_measured_reserves(plan, ex)
    if other > 0:
        _put(plan, "other", other, other_src, "what the starts used beyond the parts above", other_meta)
    bpt, kv_src, kv_detail, kv_meta = _kv_bytes(cx, prof, ex)
    if fam.get("kv_stream") and kv_src == M:
        facts["paged_bpt"] = bpt
    if bpt is None:
        notes.append(f"No KV figure for {prof.get('kv_dtype')} on this family: Test fit measures it")
        bpt = 0.0
    known = [plan.meta.get(k, {}).get("error") for k in plan.gpu if k not in ("kv", "kv_extra")]
    kv_err = (kv_meta.get("error") or 0.0) * _pages(device_kv_tokens(fam, prof, facts["ctx"])) * facts["lanes"] / MIB
    auto_margin = sum(e for e in known if e) + kv_err + (reserve_err or 0.0) + \
        (other_meta.get("error") or 0.0 if other > 0 else 0.0)
    margin = float(margin_mib) if margin_mib is not None and margin_mib >= 0 else auto_margin
    res = _resolve(plan, facts, fam, prof, bpt, budget, model.get("native_context"), margin)
    if ex is not None and facts.get("auto") and _int(ex.get("kv_tokens")):
        res["kv_tokens"] = int(ex["kv_tokens"])
    for k in ("kv", "kv_extra"):
        if k in plan.gpu:
            mib, _, detail = plan.gpu[k]
            plan.gpu[k] = (mib, kv_src, f"{detail}; {kv_detail}")
            plan.meta[k] = dict(kv_meta, error=None if kv_meta.get("error") is None else
                                kv_meta["error"] * mib * MIB / max(1.0, bpt) / MIB)
    if "snapshots" in plan.gpu:
        mib, _, detail = plan.gpu["snapshots"]
        plan.gpu["snapshots"] = (mib, facts.get("image_src", E), detail)
        plan.meta["snapshots"] = {"basis": "measured" if facts.get("image_src") == M else "figure", "n": 0,
                                  "error": 0.0 if facts.get("image_src") == M else None}
    _host(plan, cx, prof, ex)

    def rows(d):
        def one(k, v):
            m = plan.meta.get(k, {})
            err = m.get("error")
            return {"key": k, "label": LABELS.get(k, k), "mib": round(v[0]), "source": v[1],
                    "basis": m.get("basis") or ("measured" if v[1] == M else "figure"),
                    "error_mib": None if err is None else round(err), "observations": m.get("n", 0),
                    "source_text": source_text(v[1], m), "hints": m.get("hints") or [],
                    "detail": v[2] + (f"; split by engine build ({cx.learned.splits.get(k)})"
                                      if cx.learned.splits.get(k) else "")}
        return [one(k, v)
                for k, v in sorted(d.items(), key=lambda kv: ORDER.index(kv[0]) if kv[0] in ORDER else 99)
                if round(v[0]) > 0]
    parts, host_parts = rows(plan.gpu), rows(plan.host)
    total = sum(p["mib"] for p in parts)
    if budget is None:
        notes.append("GPU size unknown until a start reports it")
    ctx, lanes = facts["ctx"], facts["lanes"]
    if res["fits"] is False and res["max_ctx"] is not None:
        notes.append(f"Too big: {_k(res['max_ctx'])} context fits with these settings")
    if fam.get("pool") and res["kv_tokens"] and ctx and lanes > 1 and res["kv_tokens"] < ctx * lanes:
        notes.append(f"{lanes} requests share a {_k(res['kv_tokens'])} pool: {_k(res['kv_tokens'] // lanes)} each "
                     "when all are long")
    if res.get("capped"):
        notes.append("More would fit than the model's window" + (" with YaRN" if prof.get("rope_yarn") else ""))
    if res["slots"] is not None and facts.get("slots") and res["slots"] < facts["slots"]:
        notes.append(f"GPU snapshots {facts['slots']} -> {res['slots']} to fit (the engine does the same)")
    if prof.get("vision") and vision_mode(prof, fam) == "overlay":
        notes.append("Vision on demand: the tower lives in host RAM and borrows GPU room only while it encodes")
    if offgpu_experts(prof, fam) and not _int(prof.get("expert_cache_mib")):
        where = "on disk (read from the model file)" if prof.get("expert_residency") == "disk" else "in host RAM"
        notes.append(f"Experts {where} with the automatic GPU cache: what the start leaves becomes expert cache")
    least = _int((ex or {}).get("kv_resident_minimum_tokens"))
    if least:
        notes.append(f"Fewest KV positions on the GPU: {least:,} a request (what one call reads at once; "
                     "kv_resident below it is raised to it, inside the KV window)")
    if device_kv_tokens(fam, prof, ctx) < ctx:
        notes.append(f"KV past {_k(device_kv_tokens(fam, prof, ctx))} a request streams from pinned host RAM: "
                     "the context is bound by host RAM, not the GPU")
    if lr.records and not lr.same_build:
        notes.append(f"Solved from other engine builds ({', '.join(lr.other_builds)}): no start of this build yet")
    for part, gaps in sorted(lr.splits.items()):
        notes.append(f"The engine build changed {part.replace('_', ' ')}: {gaps} against this build")
    if exact and ex is None:
        notes.append("This exact config was measured on another engine build only")
    unmeasured = [p for p in parts if p["basis"] == "unmeasured"]
    if unmeasured and not lr.records:
        notes.append("No start of this model measured yet: engine figures until the first one")
    elif unmeasured:
        hints = sorted({h for p in unmeasured for h in p["hints"]} - {"any start"})
        notes.append(f"Not yet measured ({', '.join(p['label'].lower() for p in unmeasured)}): engine figures"
                     + (f"; {'; '.join(hints)} would measure it" if hints else ""))
    srcs = [p["source"] for p in parts if p["key"] not in ("headroom",)]
    if ex is not None:
        confidence = "measured"
    elif srcs and all(v in (M, L) for v in srcs):
        confidence = "solved"
    elif L in srcs or M in srcs and lr.records:
        confidence = "partly measured"
    else:
        confidence = "estimated"
    changes = _changes(cx, prof, newest)
    return {
        "model": key, "family": family,
        "total_mib": total, "budget_mib": round(budget) if budget is not None else None,
        "gpu_total_mib": total_gpu, "reserve_mib": round(reserve), "reserve_source": reserve_src,
        "free_mib": round(budget - total) if budget is not None else None,
        "free_after_start_mib": (round(plan.gpu["expert_warm_margin"][0]) if "expert_warm_margin" in plan.gpu
                                 else round(budget - total + plan.gpu.get("headroom", (0.0,))[0]))
        if budget is not None else None,
        "error_mib": round(margin), "unmeasured_parts": [p["key"] for p in unmeasured],
        "fits": res["fits"], "max_context_that_fits": res["max_ctx"], "kv_tokens": res["kv_tokens"],
        "kv_tokens_low": res.get("kv_tokens_low"),
        "kv_bytes_per_token": round(bpt) if bpt else None, "device_snapshot_slots": res["slots"],
        "parts": parts, "host_parts": host_parts, "host_total_mib": sum(p["mib"] for p in host_parts),
        "reserves": _reserves(plan, fam, prof, reserve, reserve_src, gpu_other_mib, margin,
                              margin_mib is not None and margin_mib >= 0, ex),
        "confidence": confidence, "observations": len(lr.records), "same_build_observations": len(lr.same_build),
        "changes": changes,
        "blocks": _blocks(plan, budget, prof, auto_cache=offgpu_experts(prof, fam) and not _int(prof.get("expert_cache_mib")),
                          measured_cache=_int((ex or {}).get("expert_cache_mib"))),
        "basis": (f"this exact config, {_starts(ex.get('_n', 1))}" if ex else
                  f"{len(lr.records)} measured start{'s' if len(lr.records) != 1 else ''}" if lr.records else ""),
        "notes": notes,
    }


def with_host_ram(room: Dict[str, Any], ram: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The most context is the smaller of the GPU's and host RAM's bounds (streamed KV is pinned host RAM):
    ``max_context_gpu`` / ``max_context_host_ram`` both kept, ``max_context_bound`` names the smaller."""
    out = {**room, **({"host_ram": ram} if ram else {})}
    host = _int((ram or {}).get("max_context"))
    if host is None:
        return out
    gpu = _int(room.get("max_context_that_fits"))
    out["max_context_gpu"], out["max_context_host_ram"] = gpu, host
    if gpu is None or host < gpu:
        out["max_context_that_fits"], out["max_context_bound"] = host, "host_ram"
        out["notes"] = [n for n in out.get("notes") or [] if not n.startswith("More would fit than the model's window")]
    else:
        out["max_context_bound"] = "gpu"
    return out


def find_model(models: Any, key: str) -> Dict[str, Any]:
    """Catalogue row ``key`` of a profile view's ``models``, {} when absent."""
    for m in models if isinstance(models, list) else []:
        if isinstance(m, dict) and (m.get("key") or m.get("id")) == key:
            return m
    return {}


def gpu_other(view: Dict[str, Any]) -> Optional[int]:
    """GPU memory other processes hold now (the control's nvidia-smi ``other_mib``: the desktop)."""
    g = view.get("gpu_memory") if isinstance(view.get("gpu_memory"), dict) else {}
    return _int(g.get("other_mib"))


def gpu_total(view: Dict[str, Any]) -> Optional[int]:
    """GPU size from a profile view: the start records' (the engine's CUDA total, which their reserves are measured
    against), else the control's nvidia-smi."""
    for r in [view.get("memory")] + list(view.get("history") or []):
        if isinstance(r, dict) and _int(r.get("gpu_total_mib")):
            return int(r["gpu_total_mib"])
    g = view.get("gpu_memory") if isinstance(view.get("gpu_memory"), dict) else {}
    if _int(g.get("total_mib")):
        return int(g["total_mib"])
    return None


__all__ = ["estimate_room", "with_host_ram", "find_model", "gpu_total", "gpu_other", "drafter_of", "device_kv_tokens", "stream_parts",
           "expert_margin"]
