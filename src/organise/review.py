"""Organise review jury (step 7). Undo only on jury undo AND serious metric loss."""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import statistics
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

from src import constants as C
from src.organise.textline import flat

logger = logging.getLogger(__name__)

VERDICTS = ("keep", "report", "undo")
DESTRUCTIVE = ("merge", "split", "rewrite", "trash", "archive", "harvest", "move", "rename")
Search = Callable[[Any, str, int], List[str]]

TASK = (
    "Review one finished Organise run of the user's wiki/library. Context = metrics before->after "
    "(lower better: orphans, broken, dups, spread; higher better: probe = share of card facts whose page "
    "wiki search finds; ! = worse, !! = seriously worse). Items = a sample of the run's changes. Answer "
    "exactly one op, targets []: keep (fine or better), report (some changes look wrong or lost "
    "information: findings name them), undo (the run made things seriously worse: info lost, structure "
    "broken, retrieval clearly down; reverts the whole run). Taste or a few weak changes are never an undo.")


def _vo(owner):
    return owner or None


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _page_id(target: Any) -> str:
    """Page id from card id (``wiki:<id>`` / ``notes:<id>``) or bare id."""
    text = str(target or "")
    return text.split(":", 1)[1] if text.startswith(("wiki:", "notes:")) else text


def _wiki_graph(owner) -> Dict[str, Any]:
    """Wiki-area {pages, orphans, broken}; index only, no file reads."""
    from core.database import VaultLink
    from src.organise import cards as organise_cards
    from src.vault import store as vs
    wiki = organise_cards.list_sources(owner, ["wiki"]).get("wiki", [])
    pages = {s.id: s.folder for s in wiki}
    if not pages:
        return {"pages": {}, "orphans": 0, "broken": 0}
    sess = vs._default_session()
    try:
        links = vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target_id, VaultLink.target),
                                 VaultLink.owner, _vo(owner)).all()
    finally:
        sess.close()
    linked = set()
    broken = 0
    for src_id, target_id, target in links:
        if target_id and target_id != src_id:
            linked.add(target_id)
        elif not target_id and src_id in pages and not str(target or "").startswith("doc:"):
            broken += 1
    return {"pages": pages, "orphans": sum(1 for pid in pages if pid not in linked), "broken": broken}


def _folder_spread(owner, wiki_pages: Dict[str, str]) -> Dict[str, Any]:
    from src.organise import cards as organise_cards
    counts: Dict[str, int] = {}
    for folder in wiki_pages.values():
        counts["wiki:" + (folder or "")] = counts.get("wiki:" + (folder or ""), 0) + 1
    try:
        for s in organise_cards.list_sources(owner, ["documents"]).get("documents", []):
            counts["documents:" + (s.folder or "")] = counts.get("documents:" + (s.folder or ""), 0) + 1
    except Exception:
        logger.debug("organise review: documents not counted", exc_info=True)
    sizes = list(counts.values())
    if not sizes:
        return {"n": 0, "largest": 0, "median": 0, "cv": 0.0, "singles": 0, "root": 0}
    mean = sum(sizes) / len(sizes)
    return {"n": len(sizes), "largest": max(sizes), "median": statistics.median(sizes),
            "cv": round(statistics.pstdev(sizes) / mean, 2) if mean else 0.0,
            "singles": sum(1 for n in sizes if n == 1),
            "root": counts.get("wiki:", 0) + counts.get("documents:", 0)}


def _dups(owner, live: set, cards: Optional[List[Dict[str, Any]]]) -> Optional[int]:
    """Near-duplicate pairs among live non-chat cards (None = not measured)."""
    try:
        from src.organise import cards as organise_cards, cluster as organise_cluster
        rows = cards if cards is not None else organise_cards.cards(owner, vectors=True)
        rows = [c for c in rows if c.get("area") != "chats" and (not live or c.get("id") in live)]
        if len(rows) < 2:
            return 0
        return len(organise_cluster.cluster_cards(rows).near_pairs)
    except Exception:
        logger.debug("organise review: near-duplicates not measured", exc_info=True)
        return None


def _probe_query(card: Dict[str, Any]) -> str:
    facts = [f for f in (card.get("facts") or []) if isinstance(f, str) and len(f.split()) >= 3]
    text = facts[0] if facts else re.split(r"(?<=[.!?])\s+", str(card.get("summary") or "").strip())[0]
    title = {w.casefold() for w in re.findall(r"\w+", str(card.get("title") or ""))}
    words = [w for w in text.split() if re.sub(r"\W+", "", w).casefold() not in title]
    return " ".join(words[:C.ORGANISE_REVIEW_PROBE_WORDS]) if len(words) >= 3 else ""


def make_probes(cards: Iterable[Dict[str, Any]], *, n: int = C.ORGANISE_REVIEW_PROBES,
                seed: int = C.ORGANISE_REVIEW_SEED) -> List[Dict[str, str]]:
    """[{id, q}] probes from seeded wiki card sample."""
    pool = []
    for card in sorted((c for c in cards if c.get("area") == "wiki"), key=lambda c: str(c.get("id"))):
        q = _probe_query(card)
        if q:
            pool.append({"id": str(card.get("item_id") or _page_id(card.get("id"))), "q": q})
    if len(pool) > n:
        pool = random.Random(seed).sample(pool, n)
    return pool


def default_search(owner, query: str, k: int) -> List[str]:
    from src.vault import search as vault_search
    return [str(h.get("id")) for h in vault_search.search_pages(_vo(owner), query, limit=k).get("hits") or []]


def snapshot(owner, *, probes: Optional[List[Dict[str, str]]] = None,
             cards: Optional[List[Dict[str, Any]]] = None, search: Optional[Search] = None,
             merged: Optional[Dict[str, str]] = None, seed: int = C.ORGANISE_REVIEW_SEED) -> Dict[str, Any]:
    """Metrics now. After run pass ``before["probes"]``; ``merged`` {old page: new page}."""
    from src.organise import cards as organise_cards
    graph = _wiki_graph(owner)
    pages = graph["pages"]
    if cards is None:
        try:
            cards = organise_cards.cards(owner, vectors=True)
        except Exception:
            logger.debug("organise review: no cards", exc_info=True)
            cards = []
    live = set()
    for area, srcs in organise_cards.list_sources(owner, ["documents", "notes"]).items():
        live.update(organise_cards.card_id(area, s.id) for s in srcs)
    live.update(organise_cards.card_id("wiki", pid) for pid in pages)
    if probes is None:
        probes = make_probes([c for c in cards if c.get("id") in live], seed=seed)
    find = search or default_search
    merged = {_page_id(k): _page_id(v) for k, v in (merged or {}).items()}
    hit: Dict[str, bool] = {}
    for p in probes:
        target = p["id"]
        seen = set()
        while target in merged and target not in seen:
            seen.add(target)
            target = merged[target]
        if target not in pages:
            continue
        try:
            found = find(owner, p["q"], C.ORGANISE_REVIEW_PROBE_TOP)
        except Exception:
            logger.debug("organise review: probe search failed", exc_info=True)
            continue
        hit[p["id"]] = target in [str(x) for x in found[:C.ORGANISE_REVIEW_PROBE_TOP]]
    return {"at": _now_iso(), "pages": len(pages), "orphans": graph["orphans"], "broken": graph["broken"],
            "dups": _dups(owner, live, cards), "folders": _folder_spread(owner, pages),
            "probe": {"n": len(hit), "hits": sum(hit.values()), "hit": hit}, "probes": list(probes)}


def _rise(pages: int, rule) -> int:
    n, share = rule
    return max(int(n), int(round(share * max(pages, 0))))


def compare(before: Dict[str, Any], after: Dict[str, Any], *, removed: int = 0) -> Dict[str, Any]:
    """{lines, worse, serious, probe {before, after, n}}."""
    pages = max(int(before.get("pages") or 0), 1)
    worse: List[str] = []
    serious: List[str] = []
    lines: List[str] = []

    def mark(name, delta_bad, threshold=None):
        if delta_bad > 0:
            worse.append(name)
            if threshold is not None and delta_bad >= threshold:
                serious.append(name)
                return " !!"
            return " !"
        return ""

    lost = int(before.get("pages") or 0) - int(after.get("pages") or 0) - max(0, int(removed))
    lines.append(f"pages {before.get('pages', 0)}->{after.get('pages', 0)} (run removed {removed})"
                 + mark("pages", lost, _rise(pages, C.ORGANISE_REVIEW_PAGE_LOSS)))
    for key, rule in (("orphans", C.ORGANISE_REVIEW_ORPHAN_RISE), ("broken", C.ORGANISE_REVIEW_BROKEN_RISE),
                      ("dups", C.ORGANISE_REVIEW_DUP_RISE)):
        b, a = before.get(key), after.get(key)
        if b is None or a is None:
            lines.append(f"{key} not measured")
            continue
        lines.append(f"{key} {b}->{a}" + mark(key, a - b, _rise(pages, rule)))
    fb, fa = before.get("folders") or {}, after.get("folders") or {}
    lines.append(f"spread folders {fb.get('n', 0)}->{fa.get('n', 0)} largest {fb.get('largest', 0)}->"
                 f"{fa.get('largest', 0)} cv {fb.get('cv', 0)}->{fa.get('cv', 0)} singles {fb.get('singles', 0)}->"
                 f"{fa.get('singles', 0)} root {fb.get('root', 0)}->{fa.get('root', 0)}"
                 + mark("spread", 1 if float(fa.get("cv") or 0) - float(fb.get("cv") or 0) >= 0.25 else 0))
    hb = (before.get("probe") or {}).get("hit") or {}
    ha = (after.get("probe") or {}).get("hit") or {}
    common = [k for k in hb if k in ha]
    probe = {"n": len(common), "before": None, "after": None}
    if common:
        rb = sum(hb[k] for k in common) / len(common)
        ra = sum(ha[k] for k in common) / len(common)
        probe.update(before=round(rb, 2), after=round(ra, 2))
        drop = rb - ra
        tag = ""
        if drop > 1e-9:
            worse.append("probe")
            if len(common) >= C.ORGANISE_REVIEW_PROBE_MIN and drop >= C.ORGANISE_REVIEW_PROBE_DROP - 1e-9:
                serious.append("probe")
                tag = " !!"
            else:
                tag = " !"
        lines.append(f"probe {probe['before']}->{probe['after']} of {len(common)}{tag}")
    else:
        lines.append("probe no common probes")
    return {"lines": lines, "worse": worse, "serious": serious, "probe": probe}


def _change_line(entry: Dict[str, Any]) -> str:
    if entry.get("op"):
        args = {k: v for k, v in (entry.get("args") or {}).items() if v not in (None, "", [], {})}
        text = (f"{entry['op']} {','.join(str(t) for t in (entry.get('targets') or [])[:6]) or '-'}"
                + (f" {json.dumps(args, ensure_ascii=False)}" if args else "")
                + f" | why: {flat(entry.get('reason'))}"
                + (f" | by: {','.join(entry.get('proposed_by') or [])}" if entry.get("proposed_by") else ""))
    else:
        text = f"{entry.get('change', 'changed')} {entry.get('kind') or ''} {entry.get('label') or ''}"
        if entry.get("before") is not None or entry.get("after") is not None:
            text += f" | {entry.get('before') or '-'} -> {entry.get('after') or '-'}"
    return flat(text, C.ORGANISE_REVIEW_CHANGE_CHARS)


def sample_changes(record: Dict[str, Any], *, n: int = C.ORGANISE_REVIEW_SAMPLE,
                   seed: int = C.ORGANISE_REVIEW_SEED) -> List[Dict[str, Any]]:
    """Jury items: destructive first, then seeded sample, run order kept."""
    entries = [e for e in (record.get("ops") or []) if isinstance(e, dict) and e.get("op")]
    if not entries:
        entries = [e for e in (record.get("items") or []) if isinstance(e, dict) and e.get("change") != "reviewed"]
    idx = list(range(len(entries)))
    if len(idx) > n:
        def kind(i):
            e = entries[i]
            return e.get("op") or e.get("change") or ""
        first = [i for i in idx if kind(i) in DESTRUCTIVE or kind(i) in ("removed", "merged", "trashed")]
        rest = [i for i in idx if i not in set(first)]
        rng = random.Random(seed)
        picked = (rng.sample(first, n) if len(first) > n
                  else first + rng.sample(rest, min(len(rest), n - len(first))))
        idx = sorted(picked)
    out = []
    for i in idx:
        e = entries[i]
        out.append({"id": f"ch{i + 1}", "text": _change_line(e), "hash": "",
                    "trust": "trusted" if e.get("trust") == "trusted" else str(e.get("trust") or "untrusted")})
    return out


def _wiki_target(target: Any) -> bool:
    """Wiki page target only; chat / doc / note cards never count."""
    text = str(target or "")
    return text.startswith("wiki:") or ":" not in text


def removed_pages(record: Dict[str, Any]) -> int:
    """Wiki pages run merged away or trashed."""
    n = 0
    for e in record.get("ops") or []:
        if not isinstance(e, dict):
            continue
        targets = [t for t in (e.get("targets") or []) if _wiki_target(t)]
        if e.get("op") == "merge":
            sources = [s for s in ((e.get("args") or {}).get("sources") or []) if _wiki_target(s)]
            n += len(sources) or max(0, len(targets) - 1)
        elif e.get("op") == "trash":
            n += len(targets)
    return n


def merged_map(record: Dict[str, Any]) -> Dict[str, str]:
    """{merged page: page it went into}; ``targets[0]`` keeps."""
    out: Dict[str, str] = {}
    for e in record.get("ops") or []:
        if not isinstance(e, dict) or e.get("op") != "merge" or not e.get("targets"):
            continue
        into = _page_id((e.get("args") or {}).get("into") or e["targets"][0])
        for s in list((e.get("args") or {}).get("sources") or []) + list(e["targets"][1:]):
            if _page_id(s) != into:
                out[_page_id(s)] = into
    return out


def _jury_verdict(res: Dict[str, Any]) -> tuple:
    """(verdict or None, reason) of jury result."""
    if not res.get("ok"):
        return None, ""
    by = {}
    for op in res.get("ops") or []:
        if op.get("op") in VERDICTS and op["op"] not in by:
            by[op["op"]] = op.get("reason") or ""
    for v in ("undo", "report", "keep"):
        if v in by:
            return v, by[v]
    return None, ""  # no verdict op: fail closed = report


def _decide(jury: Optional[str], serious: List[str], can_undo: bool) -> tuple:
    if jury == "undo" and serious and can_undo:
        return "undo", ""
    if jury == "undo" and serious:
        return "report", "nothing to undo"
    if jury == "undo":
        return "report", "undo needs a seriously worse metric"
    if jury is None:
        return "report", "jury gave no verdict"
    if jury == "keep" and serious:
        return "report", "metrics seriously worse: " + ", ".join(serious)
    return jury, ""


def _slim(snap: Dict[str, Any]) -> Dict[str, Any]:
    probe = snap.get("probe") or {}
    return {**{k: v for k, v in snap.items() if k not in ("probe", "probes")},
            "probe": {"n": probe.get("n", 0), "hits": probe.get("hits", 0)}}


async def review(owner, before: Dict[str, Any], record: Dict[str, Any], *, run_id: Optional[str] = None,
                 after: Optional[Dict[str, Any]] = None, personas=None, lead_persona=None, preset_manager=None,
                 model_call=None, synth_call=None, budget=None, seed: Optional[int] = None,
                 search: Optional[Search] = None, cards: Optional[List[Dict[str, Any]]] = None,
                 undo: bool = True, notify: bool = True,
                 progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Step 7. Sets and returns ``record["review"]``."""
    from src.data import housekeeping_runs as hr
    from src.organise import perspectives as op
    say = progress or (lambda _t: None)
    seed = C.ORGANISE_REVIEW_SEED if seed is None else seed
    if after is None:
        say("review: measuring")
        after = await asyncio.to_thread(snapshot, owner, probes=before.get("probes") or [], cards=cards,
                                        search=search, merged=merged_map(record), seed=seed)
    cmp = compare(before, after, removed=removed_pages(record))
    items = sample_changes(record, seed=seed)
    res: Dict[str, Any] = {"ok": False, "errors": [], "tokens": 0, "findings": []}
    if items:
        payload = {"task": TASK, "items": items, "ops": list(VERDICTS),
                   "context": "metrics before->after:\n" + "\n".join(cmp["lines"])}
        try:
            res = await op.run_step("jury", payload, personas, lead_persona, owner=owner,
                                    preset_manager=preset_manager, model_call=model_call, synth_call=synth_call,
                                    budget=budget, seed=seed, progress=progress)
        except Exception as exc:
            logger.warning("organise review jury failed: %s", exc)
            res = {"ok": False, "errors": [f"jury: {exc}"], "tokens": 0, "findings": []}
        jury, reason = _jury_verdict(res)
    else:
        jury, reason = ("keep", "run changed nothing") if not cmp["serious"] else (None, "")
    can_undo = undo and bool(record.get("undo")) and not record.get("undone")
    verdict, note = _decide(jury, cmp["serious"], can_undo)
    out = {"verdict": verdict, "jury": jury, "reason": reason, "note": note,
           "findings": list(res.get("findings") or []), "metrics": {"before": _slim(before), "after": _slim(after)},
           "lines": cmp["lines"], "worse": cmp["worse"], "serious": cmp["serious"], "probe": cmp["probe"],
           "sampled": len(items), "undone": None, "errors": list(res.get("errors") or []),
           "tokens": int(res.get("tokens") or 0), "at": _now_iso()}
    if verdict == "undo":
        say("review: undoing the run")
        out["undone"] = await asyncio.to_thread(hr.undo_record, owner, record, by="review")
    record["review"] = out
    label = f"Review: {verdict}" + (f" ({', '.join(cmp['serious'])} seriously worse)" if cmp["serious"] else "")
    record.setdefault("items", []).insert(0, hr.item("reviewed", label, after=reason or note or None,
                                                     kind="review"))
    if run_id:
        await asyncio.to_thread(hr.save, run_id, record)
    if notify and verdict != "keep":
        await _notify(owner, out)
    return out


async def _notify(owner, out: Dict[str, Any]) -> None:
    try:
        from src.notify import notifications
        title = "Organise run undone by its review" if out["verdict"] == "undo" else "Organise review: check the run"
        body = "; ".join(x for x in [out.get("reason"), out.get("note")] + list(out.get("findings") or [])[:3] if x)
        await notifications.notify("failures", title, body + "\n" + " | ".join(out["lines"]), owner=owner or None)
    except Exception:
        logger.debug("organise review notification not sent", exc_info=True)
