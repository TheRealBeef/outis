"""Room estimator learning: what each setting costs, solved from every measured start. Pure.

Every start / load / fit record of a model that measured its parts is an observation. Each part is a
fixed linear function of the settings that drive it (``FEATURES`` below states them). The history is
solved by ordinary least squares, all observations equal:

- a coefficient (or a candidate's whole feature vector) in the span of the observations is determined:
  "exact" when the fit leaves no residual (rounding: <= 1 MiB) or nothing is left over to judge it, else
  "fitted" with an error bar of 2 standard errors of the prediction (residual sigma x sqrt(x' (X'X)^+ x));
  new observations refine the values and shrink the bar;
- a direction the history cannot determine is "not yet measured": only there the engine figure
  (``prior``) is used (minimum change to the formula that still fits the data), with a hint which
  start would measure it;
- engine builds pool unless a build-specific offset removes residuals beyond ``ROOM_BUILD_SPLIT_MIB``;
  then the part is split by build (an offset per build) and says so.

Deterministic: records sorted by time, a closed-form solve, no weights, no randomness.

Features per part (MiB unless said):
  weights   = text + drafter[spec] + vision (on and resident) + opt[embedding_q4 / lm_head_q6 on]
              + opt[draft_head] (MTP with the proposal head, lm_head_draft not off)
              + opt[embedding_host] (embedding_residency host: the table leaves the GPU for pinned host RAM)
              + opt[dflash2_drafter_q4]
              + opt[host_experts] (routed experts in host RAM, expert_cache_mib > 0 or expert_residency host:
              what stays on the GPU; a set GPU cache is its own part, the setting itself, outside the
              engine's weights arena; the automatic one takes the leftover)
  seq_nonkv = lane x lanes + lane[spec] x lanes + lane_fp16 x lanes (half-size state)
  workspace = base + chunk x (prefill_chunk - 1024) + vision_token x vision tokens (resident)
              + split_ws x (prefill_split_workspace_mib - 64)  (0 = the engine's 64)
  graphs    = graph[spec] + graph_lane[spec] x (lanes - 1) + graph_short[spec] (DFlash2, context <= 8192);
              a set cuda_graph_allowance_mib: allowance x the setting instead
  kv_bpt    = bytes_per_token[kv dtype]   (KV = kv_tokens x it; MTP's ratio applied on top)
  reserve   = reserve (GPU total - weights - free after weights)

kv_lease_growth, gdn_value_tile, cuda_sync and sampled_mtp_drafts (about 80 KiB of MTP buffers) move no
memory worth a part: not features, not config keys.

Build identity = image tag + engine patch set (``build_ident``): a patched build (tag
local-<commit12>-p<hash8>, records' ``engine_patches``) and the plain one are different builds, so an
exact config is reused only from its own build and the parts split by build when they differ.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from src.constants import (
    ROOM_CONFIG_KEYS,
    ROOM_EXPERT_MARGINS_MIB,
    ROOM_DFLASH2_SHORT_CONTEXT,
    ROOM_GDN_FP16_FACTOR,
    ROOM_GPU_RESERVE_MIB,
    ROOM_GRAPH_LANE_GROWTH,
    ROOM_BUILD_SPLIT_MIB,
    ROOM_EXACT_TOLERANCE_KV_BYTES,
    ROOM_EXACT_TOLERANCE_MIB,
    ROOM_QWEN35_KV_UNIT_BYTES,
    ROOM_SPLIT_WORKSPACE_DEFAULT_MIB,
    ROOM_VISION_WORKSPACE_KIB_PER_TOKEN,
    ROOM_WORKSPACE_BASE_CHUNK,
    ROOM_WORKSPACE_MIB_PER_CHUNK_TOKEN,
)

MIB = 1024 * 1024
NEWEST_PARTS = ("graphs", "reserve")
PARTS = ("weights", "seq_nonkv", "workspace", "graphs", "kv_bpt", "reserve")


def _int(v: Any) -> Optional[int]:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def build_ident(tag: Any, patches: Any) -> str:
    """Image tag + engine patch set: "" unknown; a patch set the tag does not name is appended."""
    tag, patches = str(tag or ""), str(patches or "")
    if patches and not tag.endswith(f"-p{patches}"):
        return f"{tag}+p{patches}"
    return tag


def build_of(rec: Dict[str, Any]) -> str:
    """Engine build key of a record: version + tag with patch set + CUDA arch ("" unknown)."""
    parts = [str(rec.get("engine_version") or ""), build_ident(rec.get("engine_build"), rec.get("engine_patches")),
             str(rec.get("build_arch") or "")]
    return "|".join(parts) if any(parts) else ""


def same_config(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return all(a.get(k) == b.get(k) for k in ROOM_CONFIG_KEYS)


def vision_mode(p: Dict[str, Any], fam: Optional[Dict[str, Any]] = None) -> str:
    """vision_residency as the engine resolves it: ``auto`` = overlay beside host experts (own-cache families),
    else resident (NInfer-all ``with_family_vision``)."""
    mode = p.get("vision_residency") or "resident"
    if mode != "auto":
        return mode
    return "overlay" if fam is not None and offgpu_experts(p, fam) else "resident"


def resident_vision(p: Dict[str, Any], fam: Optional[Dict[str, Any]] = None) -> bool:
    return bool(p.get("vision")) and vision_mode(p, fam) == "resident"


def host_experts(p: Dict[str, Any], fam: Dict[str, Any]) -> bool:
    """Routed experts in pinned host RAM: a GPU cache size set, or expert_residency host (the engine's automatic
    cache); only families with a host_experts weight figure. Disk experts: not pinned."""
    if "host_experts" not in (fam.get("weight_options_mib") or {}) or p.get("expert_residency") == "disk":
        return False
    return bool(_int(p.get("expert_cache_mib"))) or p.get("expert_residency") == "host"


def offgpu_experts(p: Dict[str, Any], fam: Dict[str, Any]) -> bool:
    """Routed experts off the GPU (host RAM or read from the model file), the GPU caching the most routed: the GPU
    side of ``host_experts`` (weights, expert cache, margins)."""
    return host_experts(p, fam) or (p.get("expert_residency") == "disk"
                                     and "host_experts" in (fam.get("weight_options_mib") or {}))


# ── features and formula priors per part ──────────────────────────────────
def features(part: str, p: Dict[str, Any], drafter: Optional[str], fam: Dict[str, Any]) -> Dict[str, float]:
    lanes = max(1, _int(p.get("concurrency")) or 1)
    if part == "weights":
        out = {"text": 1.0}
        if drafter:
            out[f"drafter:{drafter}"] = 1.0
        if resident_vision(p, fam):
            out["vision"] = 1.0
        opts = fam.get("weight_options_mib") or {}
        if "embedding_q4" in opts and p.get("embedding_q4"):
            out["opt:embedding_q4"] = 1.0
        if "lm_head_q6" in opts and p.get("lm_head_q6") and drafter != "dflash2":
            out["opt:lm_head_q6"] = 1.0
        if "draft_head" in opts and drafter == "mtp" and p.get("lm_head_draft") is not False:
            out["opt:draft_head"] = 1.0
        if "embedding_host" in opts and p.get("embedding_residency") == "host":
            out["opt:embedding_host"] = 1.0
        if "dflash2_drafter_q4" in opts and drafter == "dflash2" and p.get("dflash2_drafter_q4"):
            out["opt:dflash2_drafter_q4"] = 1.0
        if offgpu_experts(p, fam):
            out["opt:host_experts"] = 1.0
        return out
    if part == "seq_nonkv":
        out = {"lane": float(lanes)}
        if drafter in (fam.get("spec_lane_mib") or {}):
            out[f"lane:{drafter}"] = float(lanes)
        if p.get("gdn_state_fp16"):
            out["lane:fp16"] = float(lanes)
        return out
    if part == "workspace":
        out = {"base": 1.0}
        chunk = (_int(p.get("prefill_chunk")) or ROOM_WORKSPACE_BASE_CHUNK) - ROOM_WORKSPACE_BASE_CHUNK
        if chunk:
            out["chunk"] = float(chunk)
        if resident_vision(p, fam):
            out["vision_token"] = float(_int(p.get("vision_max_tokens")) or 0)
        split = _int(p.get("prefill_split_workspace_mib"))
        if split and split != ROOM_SPLIT_WORKSPACE_DEFAULT_MIB:
            out["split_ws"] = float(split - ROOM_SPLIT_WORKSPACE_DEFAULT_MIB)
        if "host_experts" in (fam.get("workspace_options_mib") or {}) and offgpu_experts(p, fam):
            out["ws:host_experts"] = 1.0
        return out
    if part == "graphs":
        allowance = _int(p.get("cuda_graph_allowance_mib"))
        if allowance:
            return {"allowance": float(allowance)}
        d = drafter or "none"
        out = {f"graph:{d}": 1.0}
        if lanes > 1:
            out[f"graph_lane:{d}"] = float(lanes - 1)
        ctx = _int(p.get("max_context")) or 0
        if d in (fam.get("graph_short_mib") or {}) and 0 < ctx <= ROOM_DFLASH2_SHORT_CONTEXT:
            out[f"graph_short:{d}"] = 1.0
        return out
    if part == "kv_bpt":
        out = {f"dtype:{p.get('kv_dtype') or ''}": 1.0}
        if drafter in (fam.get("drafter_kv_bytes") or {}):
            out[f"kv_draft:{drafter}"] = 1.0
        return out
    return {"reserve": 1.0}


def prior(name: str, fam: Dict[str, Any], sizes: Callable[[str], float], kv_prior: Callable[[str], Optional[float]]) -> float:
    kind, _, arg = name.partition(":")
    if kind == "text":
        return sizes("text")
    if kind == "drafter":
        return sizes(arg)
    if kind == "vision":
        return sizes("vision")
    if kind == "opt":
        return float((fam.get("weight_options_mib") or {}).get(arg, 0))
    if kind == "ws":
        return float((fam.get("workspace_options_mib") or {}).get(arg, 0))
    if kind == "allowance":
        return 1.0
    if kind == "lane":
        if not arg:
            return float(fam.get("state_mib") or 0) + float(fam.get("lane_fixed_mib") or 0)
        if arg == "fp16":
            return -float(fam.get("state_mib") or 0) * (1 - ROOM_GDN_FP16_FACTOR)
        return float((fam.get("spec_lane_mib") or {}).get(arg, 0))
    if kind == "base":
        return float(fam.get("workspace_mib") or 0)
    if kind == "chunk":
        return ROOM_WORKSPACE_MIB_PER_CHUNK_TOKEN
    if kind == "vision_token":
        return ROOM_VISION_WORKSPACE_KIB_PER_TOKEN / 1024
    if kind == "split_ws":
        return 1.0
    table = fam.get("graph_mib") or {}
    base = float(table.get(arg, table.get("none", 0)))
    if kind == "graph":
        return base
    if kind == "graph_lane":
        return base * ROOM_GRAPH_LANE_GROWTH
    if kind == "graph_short":
        return float((fam.get("graph_short_mib") or {}).get(arg, base)) - base
    if kind == "dtype":
        return kv_prior(arg) or 0.0
    if kind == "kv_draft":
        return float((fam.get("drafter_kv_bytes") or {}).get(arg, 0))
    return float(ROOM_GPU_RESERVE_MIB)


def workspace_extras(fam: Dict[str, Any], prof: Dict[str, Any], drafter: Optional[str] = None,
                     rec: Optional[Dict[str, Any]] = None) -> float:
    """What an engine's workspace arena holds that the estimate shows as its own lines (Qwen4 / Flash-Next): the
    streamed KV staging copy and the expert misses' staging, MiB. A record's own figures (server_start
    memory.reserves, P13) win over the formula."""
    if not fam.get("kv_stream"):
        return 0.0
    got = (rec or {}).get("reserves_mib") if isinstance((rec or {}).get("reserves_mib"), dict) else {}
    if _int(got.get("kv_staging")) is not None and _int(got.get("expert_miss_staging")) is not None:
        return float(got["kv_staging"] + got["expert_miss_staging"])
    from src.models.room_estimate import stream_parts
    out = float(stream_parts(fam, prof, drafter).get("kv_staging") or 0.0)
    if fam.get("expert_margins") and offgpu_experts(prof, fam) and not _int(prof.get("expert_cache_mib")):
        v = _int(prof.get("expert_miss_staging_mib"))
        out += v if v is not None and v >= 0 else ROOM_EXPERT_MARGINS_MIB["expert_miss_staging_mib"]
    return out


def measured(part: str, rec: Dict[str, Any], mtp_ratio: float, fam: Optional[Dict[str, Any]] = None) -> Optional[float]:
    """The record's measured value of ``part`` (MiB; KV bytes per token per lane, MTP ratio taken out).
    Per-lane families (``fam`` not a pool): the record's KV figure covers every lane, and with
    ``kv_has_ring`` each lane's fixed ring too; both come out."""
    w, kv, tok = _int(rec.get("weights_mib")), _int(rec.get("text_kv_mib")), _int(rec.get("kv_tokens"))
    if part == "weights":
        return w
    if part == "seq_nonkv":
        seq = _int(rec.get("sequence_mib"))
        if seq is None or kv is None or seq <= kv:
            return None
        slots, img = _int(rec.get("device_snapshot_slots")), _int(rec.get("host_state_image_mib"))
        return float(seq - kv - (slots * img if slots and img else 0))
    if part == "workspace":
        w = _int(rec.get("workspace_mib"))
        prof = rec.get("profile") if isinstance(rec.get("profile"), dict) else {}
        return None if w is None else w - workspace_extras(fam or {}, prof, None, rec)
    if part == "graphs":
        return _int(rec.get("cuda_graph_mib"))
    if part == "kv_bpt":
        if not kv or not tok or (fam or {}).get("kv_stream"):
            return None
        prof = rec.get("profile") if isinstance(rec.get("profile"), dict) else {}
        per = float(kv)
        if fam is not None and not fam.get("pool"):
            per /= max(1, _int(prof.get("concurrency")) or 1)
            if fam.get("kv_has_ring"):
                per -= float(fam.get("ring_mib") or 0)
        return per * MIB / tok / (mtp_ratio if prof.get("spec") == "mtp" else 1.0) if per > 0 else None
    total, after = _int(rec.get("gpu_total_mib")), _int(rec.get("available_after_weights_mib"))
    if total and w is not None and after is not None:
        return float(max(0, total - w - after))
    return None


HINTS = {
    "text": "any start", "vision": "a start with vision on, resident", "lane": "a start with another concurrency",
    "lane_fp16": "a start with half-size state on", "base": "any start", "chunk": "a start with another prefill chunk",
    "vision_token": "a start with resident vision and another image size", "reserve": "any start",
    "split_ws": "a start with another prefill split workspace",
}
OPT_HINTS = {"draft_head": "a start with lm_head_draft switched",
             "embedding_host": "a start with the embedding table in host RAM",
             "dflash2_drafter_q4": "a start with spec dflash2 and the Q4 drafter switched",
             "host_experts": "a start with the experts in host RAM"}


def hint(name: str) -> str:
    kind, _, arg = name.partition(":")
    if kind == "drafter":
        return f"a start with spec {arg}"
    if kind in ("opt", "ws"):
        return OPT_HINTS.get(arg, f"a start with {arg} switched")
    if kind == "allowance":
        return "a start with a set CUDA graph allowance"
    if kind == "lane" and arg:
        return f"starts with spec {arg} at two concurrencies" if arg != "fp16" else HINTS["lane_fp16"]
    if kind == "graph":
        return f"a start with spec {arg}"
    if kind == "graph_lane":
        return f"a start with spec {arg} and another concurrency"
    if kind == "graph_short":
        return f"a start with spec {arg} and context <= {ROOM_DFLASH2_SHORT_CONTEXT}"
    if kind == "dtype":
        return f"a start with KV type {arg}"
    if kind == "build":
        return "a start on this engine build"
    return HINTS.get(kind, "another start")


class Prediction:
    """One part's value for a profile: ``basis`` exact | fitted | unmeasured; ``error`` MiB (None unmeasured)."""

    def __init__(self, value: float, basis: str, error: Optional[float], n: int, hints: List[str], split: str = ""):
        self.value, self.basis, self.error, self.n, self.hints, self.split = value, basis, error, n, hints, split


class PartFit:
    """Least-squares solution of one part over the whole history."""

    def __init__(self, names: List[str], X: np.ndarray, y: np.ndarray, b0: np.ndarray, split: str = "",
                 tol: float = ROOM_EXACT_TOLERANCE_MIB):
        self.names, self.X, self.y, self.split, self.tol = names, X, y, split, tol
        self.coef = b0 + np.linalg.pinv(X) @ (y - X @ b0)
        self.rank = int(np.linalg.matrix_rank(X, tol=1e-6)) if len(X) else 0
        resid = y - X @ self.coef
        self.max_resid = float(np.max(np.abs(resid))) if len(resid) else 0.0
        self.n = len(y)
        self.dof = self.n - self.rank
        self.sigma = float(np.sqrt(np.sum(resid ** 2) / self.dof)) if self.dof > 0 else 0.0
        self.cov = np.linalg.pinv(X.T @ X) if len(X) else np.zeros((0, 0))

    def determined(self, vec: np.ndarray) -> bool:
        if not self.n:
            return False
        return int(np.linalg.matrix_rank(np.vstack([self.X, vec]), tol=1e-6)) == self.rank

    def predict(self, x: Dict[str, float], prior_of: Callable[[str], float]) -> Prediction:
        vec = np.zeros(len(self.names))
        value, unseen = 0.0, []
        for k, v in x.items():
            if k in self.names:
                vec[self.names.index(k)] = v
                value += float(self.coef[self.names.index(k)]) * v
            else:
                value += prior_of(k) * v
                unseen.append(k)
        if unseen or not self.determined(vec):
            missing = unseen or [k for k in x if k in self.names and not self.determined(
                np.eye(len(self.names))[self.names.index(k)])]
            return Prediction(value, "unmeasured", None, self.n, sorted({hint(k) for k in missing}), self.split)
        if self.max_resid <= self.tol or self.dof == 0:
            return Prediction(value, "exact", 0.0, self.n, [], self.split)
        bar = 2 * self.sigma * float(np.sqrt(max(0.0, vec @ self.cov @ vec)))
        return Prediction(value, "fitted", bar, self.n, [], self.split)


def solve(rows: List[Tuple[Dict[str, float], float]], prior_of: Callable[[str], float],
          split: str = "", tol: float = ROOM_EXACT_TOLERANCE_MIB) -> Optional[PartFit]:
    """OLS over ``rows`` = (features, measured value); None without data."""
    rows = [(x, v) for x, v in rows if v is not None]
    if not rows:
        return None
    names = sorted({k for x, _ in rows for k in x})
    X = np.array([[x.get(k, 0.0) for k in names] for x, _ in rows], dtype=float)
    y = np.array([float(v) for _, v in rows], dtype=float)
    b0 = np.array([prior_of(k) for k in names], dtype=float)
    return PartFit(names, X, y, b0, split, tol)


class Learned:
    """Every part's solution for one model from all its measured records."""

    def __init__(self, records: List[Dict[str, Any]], fam: Dict[str, Any], drafter_of: Callable,
                 sizes: Callable[[str], float], kv_prior: Callable[[str], Optional[float]],
                 current_build: Optional[str] = None):
        """``current_build``: the running engine's tag (view ``engine.tag``); else the newest record's build."""
        self.fam, self.drafter_of, self.sizes, self.kv_prior = fam, drafter_of, sizes, kv_prior
        recs = [r for r in records if isinstance(r.get("profile"), dict) and r.get("fits") is True]
        self.records = sorted(recs, key=lambda r: (str(r.get("at") or ""), str(r.get("source") or "")), reverse=True)
        self.current = current_build if any(r.get("engine_build") or r.get("engine_patches")
                                            for r in self.records) else None
        self.build = self.build_key(self.records[0]) if self.records else ""
        if self.current:
            self.build = self.current
        self.same_build = [r for r in self.records if self.is_same(r)]
        self.other_builds = sorted({self.build_key(r) or "?" for r in self.records if not self.is_same(r)})
        ratio = float(fam.get("mtp_kv_ratio") or 1.0)
        self.fits: Dict[str, Optional[PartFit]] = {}
        self.splits: Dict[str, str] = {}
        for part in PARTS:
            rows = [(self.x(part, r["profile"]), measured(part, r, ratio, fam)) for r in self.records]
            if part in NEWEST_PARTS:
                kept, seen = [], set()
                for x, v in rows:
                    key = tuple(sorted(x.items()))
                    if v is not None and key not in seen:
                        seen.add(key)
                        kept.append((x, v))
                rows = kept
            tol = ROOM_EXACT_TOLERANCE_KV_BYTES if part == "kv_bpt" else ROOM_EXACT_TOLERANCE_MIB
            pooled = solve(rows, self.prior, tol=tol)
            self.fits[part] = pooled
            builds = sorted({self.build_key(r) for r in self.records})
            if pooled is None or len(builds) < 2 or pooled.max_resid <= ROOM_BUILD_SPLIT_MIB:
                continue
            ref = self.build if self.build in builds else self.build_key(self.records[0])
            split_rows = []
            for (x, v), r in zip(rows, self.records):
                b = self.build_key(r)
                split_rows.append(({**x, **({f"build:{b}": 1.0} if b != ref else {})}, v))
            split = solve(split_rows, self.prior, split=ref, tol=tol)
            if split and pooled.max_resid - split.max_resid > ROOM_BUILD_SPLIT_MIB:
                self.fits[part] = split
                gaps = {k.split(":", 1)[1]: float(split.coef[split.names.index(k)])
                        for k in split.names if k.startswith("build:")}
                self.splits[part] = ", ".join(f"{b} {round(g):+d} MiB" for b, g in sorted(gaps.items()))

    def build_key(self, r: Dict[str, Any]) -> str:
        return build_ident(r.get("engine_build"), r.get("engine_patches")) if self.current else build_of(r)

    def is_same(self, r: Dict[str, Any]) -> bool:
        return self.build_key(r) == self.build

    def prior(self, name: str) -> float:
        if name.startswith("build:"):
            return 0.0
        return prior(name, self.fam, self.sizes, self.kv_prior)

    def x(self, part: str, p: Dict[str, Any]) -> Dict[str, float]:
        return features(part, p, self.drafter_of(p), self.fam)

    def predict(self, part: str, p: Dict[str, Any]) -> Prediction:
        x = self.x(part, p)
        fit = self.fits.get(part)
        if fit is None:
            return Prediction(sum(self.prior(k) * v for k, v in x.items()), "unmeasured", None, 0,
                              sorted({hint(k) for k in x}))
        return fit.predict(x, self.prior)

    def coefficient(self, name: str) -> Optional[float]:
        for fit in self.fits.values():
            if fit and name in fit.names:
                return float(fit.coef[fit.names.index(name)])
        return None

    def exact(self, p: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Records of this exact config, same build first."""
        hits = [r for r in self.records if same_config(r["profile"], p)]
        return sorted(hits, key=lambda r: not self.is_same(r))


def kv_unit_scale(dtype_from: str, dtype_to: str) -> Optional[float]:
    a, b = ROOM_QWEN35_KV_UNIT_BYTES.get(dtype_from), ROOM_QWEN35_KV_UNIT_BYTES.get(dtype_to)
    return b / a if a and b else None
