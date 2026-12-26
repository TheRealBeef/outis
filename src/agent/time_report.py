"""Agent time report from the time ledger (src/models/time_ledger.py).

One function, ``build_report``, behind the API (/api/diagnostics/agent-time), the CLI
(scripts/dev/perf/agent_time.py) and Settings > Agent Tools > Context. Pure sqlite3; no app imports.
"""
from __future__ import annotations

import bisect
import sqlite3
import time
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C

CATEGORIES = ("reviewer", "background", "contention", "queue", "retry", "endpoint_queue", "prefill",
              "decode", "model_other", "approval", "tool", "unaccounted")
_PRIORITY = {c: len(CATEGORIES) - i for i, c in enumerate(CATEGORIES)}
CATEGORY_LABELS = {
    "decode": "decode (writing tokens)",
    "prefill": "prefill (reading the prompt)",
    "endpoint_queue": "queued at the model server",
    "model_other": "model call, other (network, untimed, stream handling)",
    "tool": "tool runs",
    "approval": "approval gate",
    "reviewer": "reviewer / checker calls",
    "background": "side model calls in the run",
    "contention": "waiting behind background model work",
    "queue": "waiting for the model slot / locks",
    "retry": "retries and backoff",
    "unaccounted": "unaccounted",
}

_COLS = ("id", "at", "dur", "kind", "purpose", "run_id", "chat_id", "parent_run", "round", "endpoint",
         "model", "outcome", "tok_in", "tok_cached", "tok_out", "prefill_ms", "decode_ms", "ttft_ms",
         "wait_ms", "retry_ms", "attempts", "held_by", "incognito")


def _family(purpose: str) -> str:
    return (purpose or "").split(":", 1)[0]


def _foreground(purpose: str, run_kind: Optional[str]) -> bool:
    fam = _family(purpose)
    return purpose in C.MODEL_PURPOSES_FOREGROUND or bool(run_kind) and fam == _family(run_kind)


def _is_background(purpose: str) -> bool:
    return bool(purpose) and purpose not in C.MODEL_PURPOSES_FOREGROUND


def _held_by_background(held_by: Optional[str]) -> bool:
    return any(_is_background(p) for p in (held_by or "").split(",") if p)


def load(conn: sqlite3.Connection, *, since: float, until: float, run_id: Optional[str] = None,
         chat_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Spans starting in [since, until] (plus every span of a picked run)."""
    sql = f"SELECT {', '.join(_COLS)} FROM spans WHERE "
    if run_id:
        rows = conn.execute(sql + "run_id = ? OR (kind = 'run' AND run_id = ?)", (run_id, run_id)).fetchall()
        spans = [dict(zip(_COLS, r)) for r in rows]
        if spans:
            lo = min(s["at"] for s in spans)
            hi = max(s["at"] + s["dur"] for s in spans)
            extra = conn.execute(sql + "kind = 'model' AND at < ? AND at + dur > ? AND "
                                 "(run_id IS NULL OR run_id != ?)", (hi, lo, run_id)).fetchall()
            spans += [dict(zip(_COLS, r)) for r in extra]
        return spans
    params: List[Any] = [since, until]
    where = "at >= ? AND at <= ?"
    if chat_id:
        where += " AND (chat_id = ? OR kind = 'model')"
        params.append(chat_id)
    return [dict(zip(_COLS, r)) for r in conn.execute(sql + where, params).fetchall()]


def _model_segments(sp: Dict[str, Any], run_kind: Optional[str]) -> List[Tuple[float, float, str]]:
    start, end = sp["at"], sp["at"] + sp["dur"]
    purpose = sp["purpose"] or ""
    out: List[Tuple[float, float, str]] = []
    t = start

    def put(seconds: float, cat: str) -> None:
        nonlocal t
        seconds = max(0.0, min(seconds, end - t))
        if seconds > 0:
            out.append((t, t + seconds, cat))
            t += seconds

    bg_held = _held_by_background(sp["held_by"])
    put((sp["wait_ms"] or 0) / 1000, "contention" if bg_held else "queue")
    put((sp["retry_ms"] or 0) / 1000, "retry")
    if purpose in C.MODEL_PURPOSES_REVIEW:
        put(end - t, "reviewer")
        return out
    if not _foreground(purpose, run_kind):
        put(end - t, "background")
        return out
    prefill = (sp["prefill_ms"] or 0) / 1000
    decode = (sp["decode_ms"] or 0) / 1000
    ttft = sp["ttft_ms"] / 1000 if sp["ttft_ms"] is not None else None
    body = end - t
    if prefill or decode:
        queued = max(0.0, ttft - prefill) if ttft is not None else 0.0
        need = queued + prefill + decode
        scale = body / need if need > body > 0 else 1.0
        put(queued * scale, "contention" if bg_held else "endpoint_queue")
        put(prefill * scale, "prefill")
        put(decode * scale, "decode")
    elif ttft is not None:
        put(ttft, "prefill")
        put(end - t, "decode")
    put(end - t, "model_other")
    return out


def _segments(sp: Dict[str, Any], run_kind: Optional[str]) -> List[Tuple[float, float, str]]:
    kind = sp["kind"]
    if kind == "model":
        return _model_segments(sp, run_kind)
    start, end = sp["at"], sp["at"] + sp["dur"]
    if kind == "tool":
        return [(start, end, "tool")]
    if kind == "approval":
        return [(start, end, "approval")]
    if kind == "wait":
        return [(start, end, "retry" if sp["purpose"] == "retry_backoff" else "queue")]
    return []


def split_wall(start: float, end: float, segments: Iterable[Tuple[float, float, str]]) -> Dict[str, float]:
    """Seconds per category over [start, end]; uncovered time = unaccounted. Sums to end - start."""
    events: List[Tuple[float, int, str]] = []
    for a, b, cat in segments:
        a, b = max(a, start), min(b, end)
        if b > a:
            events.append((a, 1, cat))
            events.append((b, -1, cat))
    events.sort(key=lambda e: (e[0], e[1]))
    out = {c: 0.0 for c in CATEGORIES}
    active: Dict[str, int] = defaultdict(int)
    t = start
    for at, delta, cat in events:
        if at > t:
            live = [c for c, n in active.items() if n > 0]
            out[max(live, key=_PRIORITY.__getitem__) if live else "unaccounted"] += at - t
            t = at
        active[cat] += delta
    if end > t:
        live = [c for c, n in active.items() if n > 0]
        out[max(live, key=_PRIORITY.__getitem__) if live else "unaccounted"] += end - t
    return out


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _run_summary(run: Dict[str, Any], own: List[Dict[str, Any]], foreign_models: List[Dict[str, Any]]) -> Dict[str, Any]:
    start, end = run["at"], run["at"] + run["dur"]
    kind = run["purpose"]
    segs: List[Tuple[float, float, str]] = []
    for sp in own:
        segs.extend(_segments(sp, kind))
    split = split_wall(start, end, segs)
    models = [s for s in own if s["kind"] == "model"]
    main = [s for s in models if _foreground(s["purpose"] or "", kind)]
    tok_out = sum(s["tok_out"] or 0 for s in main)
    dec_tok = sum(s["tok_out"] or 0 for s in main if s["decode_ms"])
    dec_s = sum((s["decode_ms"] or 0) for s in main) / 1000
    with_in = [s for s in main if s["tok_in"] is not None]
    tok_in = sum(s["tok_in"] for s in with_in)
    cached = sum(s["tok_cached"] or 0 for s in with_in)
    endpoints = {s["endpoint"] for s in models if s["endpoint"]}
    competing: Dict[str, float] = defaultdict(float)
    for f in foreign_models:
        if f["endpoint"] in endpoints and _is_background(f["purpose"] or ""):
            ov = _overlap(start, end, f["at"], f["at"] + f["dur"])
            if ov > 0:
                competing[f["purpose"]] += ov
    return {
        "run_id": run["run_id"], "chat_id": run["chat_id"], "kind": kind, "parent_run": run["parent_run"],
        "at": run["at"], "wall_s": round(run["dur"], 3), "rounds": run["round"] or 0, "outcome": run["outcome"],
        "split_s": {k: round(v, 3) for k, v in split.items()},
        "model_calls": len(models), "main_calls": len(main),
        "reviewer_calls": sum(1 for s in models if (s["purpose"] or "") in C.MODEL_PURPOSES_REVIEW),
        "tool_calls": sum(1 for s in own if s["kind"] == "tool"),
        "retried_calls": sum(1 for s in models if (s["attempts"] or 1) > 1),
        "tok_out": tok_out, "tok_in": tok_in, "tok_cached": cached, "tok_new": tok_in - cached,
        "timed_calls": len(with_in),
        "effective_tps": round(tok_out / run["dur"], 2) if run["dur"] > 0 else None,
        "decode_tps": round(dec_tok / dec_s, 2) if dec_s > 0 else None,
        "competing_s": {k: round(v, 3) for k, v in sorted(competing.items(), key=lambda kv: -kv[1])},
    }


def _pct(part: float, whole: float) -> float:
    return round(100.0 * part / whole, 1) if whole > 0 else 0.0


def _pcts(parts: Dict[str, float], whole: float) -> Dict[str, float]:
    """Tenths of a percent that add up to exactly 100 (largest remainder)."""
    if whole <= 0:
        return {k: 0.0 for k in parts}
    raw = {k: 1000.0 * v / whole for k, v in parts.items()}
    tenths = {k: int(r) for k, r in raw.items()}
    short = round(sum(raw.values())) - sum(tenths.values())
    for k in sorted(raw, key=lambda k: raw[k] - tenths[k], reverse=True)[:max(0, short)]:
        tenths[k] += 1
    return {k: t / 10.0 for k, t in tenths.items()}


def _flags(agg: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    wall = agg["wall_s"]
    split = agg["split_s"]

    def share(cat: str) -> float:
        return split.get(cat, 0.0) / wall if wall > 0 else 0.0

    def flag(key: str, text: str, value: Any) -> None:
        out.append({"key": key, "text": text, "value": value})

    hit = agg["cache_hit_ratio"]
    if hit is not None and agg["timed_calls"] >= 3 and hit < C.AGENT_TIME_FLAG_CACHE_HIT_MIN:
        flag("low_cache_hit", f"Only {round(hit * 100)}% of prompt tokens came from the prompt cache; "
             "each round re-reads most of the prompt.", hit)
    rounds = max(1, agg["main_calls"])
    per = agg["reviewer_calls"] / rounds
    if agg["reviewer_calls"] and per > C.AGENT_TIME_FLAG_REVIEWER_PER_ROUND:
        flag("reviewer_heavy", f"{agg['reviewer_calls']} reviewer/checker calls for {agg['main_calls']} "
             f"model rounds ({per:.2f} per round).", round(per, 2))
    comp = agg["competing_total_s"] / wall if wall > 0 else 0.0
    if share("contention") > C.AGENT_TIME_FLAG_CONTENTION_SHARE or comp > C.AGENT_TIME_FLAG_COMPETING_SHARE:
        top = ", ".join(f"{k} {v:.0f}s" for k, v in list(agg["competing_s"].items())[:3]) or "background work"
        flag("background_contention", f"Runs waited {split.get('contention', 0):.0f}s behind background model "
             f"work; side calls on the same endpoint during runs: {top}.", round(max(share("contention"), comp), 3))
    long_tools = [s for s in agg["top_spans"] if s["kind"] == "tool" and s["dur"] >= C.AGENT_TIME_FLAG_TOOL_SECONDS]
    if long_tools or share("approval") > C.AGENT_TIME_FLAG_APPROVAL_SHARE:
        names = ", ".join(sorted({s["purpose"] for s in long_tools})) or "approval gate"
        flag("long_tool_waits", f"Long tool or approval waits ({names}); approval gate {_pct(split.get('approval', 0), wall)}% "
             f"of run time.", len(long_tools))
    if agg["retried_calls"] >= C.AGENT_TIME_FLAG_RETRIES or share("retry") > C.AGENT_TIME_FLAG_RETRY_SHARE:
        flag("many_retries", f"{agg['retried_calls']} model calls retried, {agg['failed_calls']} failed; "
             f"{split.get('retry', 0):.0f}s in backoff.", agg["retried_calls"])
    new_per = agg["new_tokens_per_round"]
    if (new_per or 0) > C.AGENT_TIME_FLAG_PREFILL_TOKENS or share("prefill") > C.AGENT_TIME_FLAG_PREFILL_SHARE:
        flag("huge_prefill", f"Prefill is {_pct(split.get('prefill', 0), wall)}% of run time; "
             f"{new_per or 0:.0f} new prompt tokens per round.", new_per)
    short = [r for r in agg["runs"] if r["main_calls"] >= C.AGENT_TIME_FLAG_SHORT_ROUNDS_MIN
             and r["tok_out"] / max(1, r["main_calls"]) < C.AGENT_TIME_FLAG_SHORT_ROUND_TOKENS]
    if short:
        flag("short_rounds", f"{len(short)} run(s) with {C.AGENT_TIME_FLAG_SHORT_ROUNDS_MIN}+ rounds of under "
             f"{C.AGENT_TIME_FLAG_SHORT_ROUND_TOKENS} output tokens each; every round pays prefill and overhead.",
             len(short))
    if share("unaccounted") > C.AGENT_TIME_FLAG_UNACCOUNTED_SHARE:
        flag("unaccounted", f"{_pct(split.get('unaccounted', 0), wall)}% of run time is outside any model, "
             "tool or wait span (prompt building, context work, app code).", round(share("unaccounted"), 3))
    return out


def build_report(conn: sqlite3.Connection, *, hours: Optional[float] = None, since: Optional[float] = None,
                 until: Optional[float] = None, run_id: Optional[str] = None, chat_id: Optional[str] = None,
                 runs_limit: Optional[int] = None, top: Optional[int] = None) -> Dict[str, Any]:
    """Wall-time split per run and over the window, tokens/s, cache, top spans, purposes, flags."""
    until = time.time() if until is None else until
    if since is None:
        since = until - 3600 * float(hours if hours is not None else C.AGENT_TIME_REPORT_HOURS)
    runs_limit = C.AGENT_TIME_REPORT_RUNS if runs_limit is None else runs_limit
    top = C.AGENT_TIME_TOP_SPANS if top is None else top
    try:
        spans = load(conn, since=since, until=until, run_id=run_id, chat_id=chat_id)
    except sqlite3.OperationalError:
        spans = []
    runs = [s for s in spans if s["kind"] == "run" and (not run_id or s["run_id"] == run_id)
            and (not chat_id or s["chat_id"] == chat_id)]
    by_run: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    models = [s for s in spans if s["kind"] == "model"]
    for s in spans:
        if s["kind"] != "run" and s["run_id"]:
            by_run[s["run_id"]].append(s)
    models.sort(key=lambda m: m["at"])
    starts = [m["at"] for m in models]
    longest = max((m["dur"] for m in models), default=0.0)
    summaries = []
    for run in runs:
        own = by_run.get(run["run_id"], [])
        lo = bisect.bisect_left(starts, run["at"] - longest)
        hi = bisect.bisect_right(starts, run["at"] + run["dur"])
        foreign = [m for m in models[lo:hi] if m["run_id"] != run["run_id"]]
        summaries.append(_run_summary(run, own, foreign))
    summaries.sort(key=lambda r: -r["at"])

    wall = sum(r["wall_s"] for r in summaries)
    split = {c: sum(r["split_s"][c] for r in summaries) for c in CATEGORIES}
    competing: Dict[str, float] = defaultdict(float)
    for r in summaries:
        for k, v in r["competing_s"].items():
            competing[k] += v
    tok_in = sum(r["tok_in"] for r in summaries)
    cached = sum(r["tok_cached"] for r in summaries)
    tok_out = sum(r["tok_out"] for r in summaries)
    main_calls = sum(r["main_calls"] for r in summaries)
    timed = sum(r["timed_calls"] for r in summaries)
    run_ids = {r["run_id"] for r in summaries}
    own_models = [m for m in models if m["run_id"] in run_ids]
    scoped_models = own_models if (run_id or chat_id) else models
    dec_tok = sum(m["tok_out"] or 0 for m in own_models if m["decode_ms"]
                  and _foreground(m["purpose"] or "", None))
    dec_s = sum(m["decode_ms"] or 0 for m in own_models if m["decode_ms"]
                and _foreground(m["purpose"] or "", None)) / 1000

    purposes: Dict[str, Dict[str, Any]] = {}
    for s in spans:
        if s["kind"] == "run" or (chat_id and s["chat_id"] != chat_id and s["run_id"] not in run_ids):
            continue
        key = f"{s['kind']}:{s['purpose']}"
        p = purposes.setdefault(key, {"kind": s["kind"], "purpose": s["purpose"], "count": 0, "seconds": 0.0,
                                      "wait_s": 0.0, "tok_in": 0, "tok_out": 0, "failed": 0, "retried": 0})
        p["count"] += 1
        p["seconds"] += s["dur"]
        p["wait_s"] += (s["wait_ms"] or 0) / 1000
        p["tok_in"] += s["tok_in"] or 0
        p["tok_out"] += s["tok_out"] or 0
        p["failed"] += int(s["outcome"] in ("error", "timeout"))
        p["retried"] += int((s["attempts"] or 1) > 1)
    purpose_rows = sorted(purposes.values(), key=lambda p: -p["seconds"])
    for p in purpose_rows:
        p["seconds"] = round(p["seconds"], 3)
        p["wait_s"] = round(p["wait_s"], 3)

    in_scope = [s for s in spans if s["kind"] != "run"
                and (not (run_id or chat_id) or s["run_id"] in run_ids or (chat_id and s["chat_id"] == chat_id))]
    top_spans = [{"kind": s["kind"], "purpose": s["purpose"], "dur": round(s["dur"], 3), "at": s["at"],
                  "run_id": s["run_id"], "chat_id": s["chat_id"], "round": s["round"], "outcome": s["outcome"],
                  "wait_ms": s["wait_ms"], "held_by": s["held_by"], "tok_in": s["tok_in"],
                  "tok_cached": s["tok_cached"], "tok_out": s["tok_out"]}
                 for s in sorted(in_scope, key=lambda s: -s["dur"])[:top]]

    chats: Dict[str, Dict[str, Any]] = {}
    for r in summaries:
        if not r["chat_id"]:
            continue
        c = chats.setdefault(r["chat_id"], {"chat_id": r["chat_id"], "runs": 0, "run_s": 0.0,
                                            "first": r["at"], "last": r["at"] + r["wall_s"]})
        c["runs"] += 1
        c["run_s"] += r["wall_s"]
        c["first"] = min(c["first"], r["at"])
        c["last"] = max(c["last"], r["at"] + r["wall_s"])
    waits = defaultdict(lambda: defaultdict(float))
    for s in spans:
        if s["kind"] == "wait" and s["chat_id"]:
            waits[s["chat_id"]][s["purpose"]] += s["dur"]
    chat_rows = []
    for c in chats.values():
        span_s = c["last"] - c["first"]
        chat_rows.append({"chat_id": c["chat_id"], "runs": c["runs"], "span_s": round(span_s, 3),
                          "run_s": round(c["run_s"], 3), "between_runs_s": round(max(0.0, span_s - c["run_s"]), 3),
                          "waits_s": {k: round(v, 3) for k, v in waits[c["chat_id"]].items()}})
    chat_rows.sort(key=lambda c: -c["span_s"])

    agg: Dict[str, Any] = {
        "since": since, "until": until, "runs_count": len(summaries), "wall_s": round(wall, 3),
        "split_s": {k: round(v, 3) for k, v in split.items()},
        "split_pct": _pcts(split, sum(split.values())),
        "effective_tps": round(tok_out / wall, 2) if wall > 0 else None,
        "decode_tps": round(dec_tok / dec_s, 2) if dec_s > 0 else None,
        "tok_in": tok_in, "tok_cached": cached, "tok_out": tok_out, "timed_calls": timed,
        "cache_hit_ratio": round(cached / tok_in, 3) if tok_in > 0 else None,
        "new_tokens_per_round": round((tok_in - cached) / timed, 1) if timed else None,
        "cached_tokens_per_round": round(cached / timed, 1) if timed else None,
        "main_calls": main_calls, "reviewer_calls": sum(r["reviewer_calls"] for r in summaries),
        "retried_calls": sum(1 for m in scoped_models if (m["attempts"] or 1) > 1)
                         + sum(1 for s in spans if s["kind"] == "wait" and s["purpose"] == "retry_backoff"),
        "failed_calls": sum(1 for m in scoped_models if m["outcome"] in ("error", "timeout")),
        "competing_s": {k: round(v, 3) for k, v in sorted(competing.items(), key=lambda kv: -kv[1])},
        "competing_total_s": round(sum(competing.values()), 3),
        "purposes": purpose_rows, "top_spans": top_spans, "chats": chat_rows[:runs_limit],
        "runs": summaries,
    }
    agg["flags"] = _flags(agg)
    agg["runs"] = summaries[:runs_limit]
    agg["labels"] = CATEGORY_LABELS
    return agg


def report_from_path(path: str, **kwargs) -> Dict[str, Any]:
    """Report from a ledger DB file (opened read only)."""
    import os
    if not os.path.exists(path):
        return build_report(sqlite3.connect(":memory:"), **kwargs)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    try:
        return build_report(conn, **kwargs)
    finally:
        conn.close()


def _fmt_s(v: float) -> str:
    if v >= 3600:
        return f"{v / 3600:.1f}h"
    if v >= 60:
        return f"{v / 60:.1f}m"
    if v < 1:
        return f"{v * 1000:.0f}ms"
    return f"{v:.1f}s"


def _stamp(ts: float) -> str:
    from datetime import datetime, timezone
    from core.timefmt import to_user
    return to_user(datetime.fromtimestamp(ts, timezone.utc)).strftime("%Y-%m-%d %H:%M")


def format_text(rep: Dict[str, Any], *, runs: int = 5) -> str:
    """Plain-text report (CLI)."""
    lines: List[str] = []
    wall = rep["wall_s"]
    lines.append(f"Agent time, {_stamp(rep['since'])} .. {_stamp(rep['until'])}: "
                 f"{rep['runs_count']} runs, {_fmt_s(wall)} wall")
    if not rep["runs_count"]:
        lines.append("No agent runs recorded in this window.")
    lines.append("")
    lines.append("Where run time went:")
    for cat in sorted(CATEGORIES, key=lambda c: -rep["split_s"][c]):
        v = rep["split_s"][cat]
        if v > 0:
            lines.append(f"  {rep['split_pct'][cat]:5.1f}%  {_fmt_s(v):>7}  {CATEGORY_LABELS[cat]}")
    lines.append("")
    lines.append(f"Effective tok/s over runs: {rep['effective_tps']}   raw decode tok/s: {rep['decode_tps']}")
    hit = rep["cache_hit_ratio"]
    lines.append(f"Prompt cache: {'n/a' if hit is None else str(round(hit * 100)) + '%'} reused; per round "
                 f"{rep['new_tokens_per_round']} new vs {rep['cached_tokens_per_round']} cached prompt tokens")
    if rep["competing_s"]:
        lines.append("Side model calls on the run's endpoint during runs: "
                     + ", ".join(f"{k} {_fmt_s(v)}" for k, v in rep["competing_s"].items()))
    if rep["flags"]:
        lines.append("")
        lines.append("Likely culprits:")
        for f in rep["flags"]:
            lines.append(f"  - [{f['key']}] {f['text']}")
    lines.append("")
    lines.append("Slowest spans:")
    for s in rep["top_spans"]:
        extra = f" waited {s['wait_ms'] / 1000:.1f}s behind {s['held_by']}" if s.get("wait_ms") and s.get("held_by") else ""
        lines.append(f"  {_fmt_s(s['dur']):>7}  {s['kind']}:{s['purpose']}  round {s['round']}  {s['outcome']}{extra}")
    lines.append("")
    lines.append("Calls by purpose:")
    for p in rep["purposes"][:25]:
        lines.append(f"  {p['count']:5d}  {_fmt_s(p['seconds']):>7}  {p['kind']}:{p['purpose']}"
                     + (f"  wait {_fmt_s(p['wait_s'])}" if p["wait_s"] else "")
                     + (f"  {p['failed']} failed" if p["failed"] else ""))
    if rep["chats"]:
        lines.append("")
        lines.append("Chats (first run start to last run end):")
        for c in rep["chats"][:10]:
            waits = ", ".join(f"{k} {_fmt_s(v)}" for k, v in c["waits_s"].items())
            lines.append(f"  {c['chat_id']}: {c['runs']} runs, {_fmt_s(c['span_s'])} span, {_fmt_s(c['run_s'])} running,"
                         f" {_fmt_s(c['between_runs_s'])} between runs" + (f" ({waits})" if waits else ""))
    for r in rep["runs"][:runs]:
        lines.append("")
        lines.append(f"Run {r['run_id']} ({r['kind']}, chat {r['chat_id'] or '-'}, {r['rounds']} rounds, "
                     f"{_fmt_s(r['wall_s'])}, {r['outcome']}): eff {r['effective_tps']} tok/s, "
                     f"decode {r['decode_tps']} tok/s, prompt {r['tok_new']} new / {r['tok_cached']} cached")
        parts = [f"{k} {_fmt_s(v)}" for k, v in sorted(r["split_s"].items(), key=lambda kv: -kv[1]) if v > 0]
        lines.append("  " + ", ".join(parts))
    return "\n".join(lines)
