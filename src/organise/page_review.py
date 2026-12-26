"""Organise page re-look.

Every full run, in batches until done or out of time: pages whose review came due (``reviewed`` + ``review_every``, or
setting ``organise_review_days``) or that changed since their review (no rhythm of their own), then pages never looked at, by low use (``knowledge_uses``) and age. Ops: keep (mark reviewed today), rewrite (update
from Context), ask (one Needs-you question; budget: one open, KNOWLEDGE_RELOOK_ASK_GAP_DAYS apart), archive
(only when Context proves it obsolete; never the user / project page). Rare use alone never archives.
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from src.organise.textline import flat
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

OPS = ("keep", "rewrite", "ask", "archive")
UNDO_OP = "page_review_props"
ASK_UNDO_OP = "relook_ask"
STEP = "local"

TASK = (
    "Re-look wiki pages (item: path | why | summary | page text; why = review date came, or unchanged since a "
    "date). Context: manual sections, newer pages. Per page at most one op: keep = still right (marked current, "
    "next review date); rewrite{changes:[{before: verbatim page text, after: corrected text}]} = refresh what "
    "Context shows is out of date (keep links and URLs, change only what Context corrects); ask{question} = only "
    "the user can tell (a goal, plan or project still active? a fact still true?): one short question; "
    "archive = Context proves it obsolete (replaced by a newer page, the feature is gone; status archived, text "
    "kept, undoable); never archive a page marked special or one merely little used. Judge by Context only, never "
    "by general knowledge; Context silent and nothing to ask = keep. No op = keep. Never add facts.")

_WORD = re.compile(r"[a-z0-9]{3,}")


def _vo(owner):
    return owner or None


def _okey(owner) -> str:
    return owner or ""


def _special(owner, rel: str) -> str:
    """``user`` / ``project`` for the pages the re-look may touch in Profile/, else ''."""
    from src.vault import library
    kind = library.special_kind(owner, rel)
    return kind if kind in (library.USER, library.PROJECT) else ""


def _problem(owner, page: Dict[str, Any], now: Optional[float]) -> Optional[str]:
    from src.vault import wiki_improve as wi
    if _special(owner, page["path"]):
        mins = C.VAULT_ENRICH_QUIET_MINUTES
        t = time.time() if now is None else now
        return "edited just now" if mins and page.get("mtime", 0) > t - mins * 60 else None
    return wi.skip_reason(owner, page, now=now)


def due(owner, now: Optional[float] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(trusted pages due or changed since their review, outside-sourced due pages), oldest first."""
    from src.vault import stale as vault_stale
    from src.vault import store as vs
    from src.vault import wiki_improve as wi
    trusted, outside = [], []
    for row in vault_stale.stale_pages(_vo(owner), now=now, changed=True):
        if row["outside"]:
            if not row["changed"]:
                outside.append(row)
            continue
        try:
            page = wi._read(_vo(owner), row["path"])
        except (OSError, vs.VaultError):
            continue
        if _problem(_vo(owner), page, now):
            continue
        page["trust"] = wi._trust(_vo(owner), page)
        if vault_stale.outside_sourced(page["trust"]):
            if not row["changed"]:
                outside.append(row)
            continue
        page["since"] = row["since"]
        page["why"] = f"changed since its review, {row['since']}" if row["changed"] else f"review date came {row['since']}"
        trusted.append(page)
    return trusted, outside


def _day(ts: float) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def _use(owner) -> Dict[str, float]:
    """{page id: used / shown} over page reads + section uses from ``knowledge_uses`` (never shown = 0)."""
    from src.vault import uses as knowledge_uses
    shown: Dict[str, int] = {}
    used: Dict[str, int] = {}
    for kind in ("page", "section"):
        for item, n in knowledge_uses.stats(_okey(owner), kind).items():
            pid = item.split("#", 1)[0]
            shown[pid] = shown.get(pid, 0) + int(n.get("shown") or 0)
            used[pid] = used.get(pid, 0) + int(n.get("used") or 0)
    return {pid: used.get(pid, 0) / max(shown.get(pid, 0), used.get(pid, 0), 1) for pid in shown.keys() | used.keys()}


def _corrected(owner) -> Dict[str, int]:
    """{page id: turns that showed / used the page or a section of it and were then corrected}."""
    from src.vault import uses as knowledge_uses
    out: Dict[str, int] = {}
    for kind in ("page", "section"):
        for item, n in knowledge_uses.corrected(_okey(owner), kind).items():
            pid = item.split("#", 1)[0]
            out[pid] = out.get(pid, 0) + int(n)
    return out


def _cost(owner) -> Dict[str, int]:
    """{page id: ~tokens its shown sections took per turn, summed}."""
    from src.vault import uses as knowledge_uses
    out: Dict[str, int] = {}
    for item, n in knowledge_uses.costs(_okey(owner), "section").items():
        pid = item.split("#", 1)[0]
        out[pid] = out.get(pid, 0) + int(n)
    return out


def picks(owner, now: Optional[float] = None, exclude: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Trusted pages never looked at: unchanged >= KNOWLEDGE_RELOOK_MIN_AGE_DAYS, not marked current
    (review due ahead), no open question; most often corrected first, then lowest used / shown, then the most
    tokens per turn, then oldest."""
    import json
    from core.database import VaultPage
    from src.organise import library_state
    from src.vault import stale as vault_stale, store as vs, trust as vault_trust, wiki_improve as wi
    if not vs.enabled():
        return []
    now = time.time() if now is None else now
    vo = _vo(owner)
    today = _day(now)
    cut = _day(now - C.KNOWLEDGE_RELOOK_MIN_AGE_DAYS * 86400)
    skip = set(exclude) | {a.get("page_id") for a in library_state.asks(owner, now)} \
        | {r.get("id") for r in library_state.relooked_this_week(owner, now)}
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, vo).all()
        cands = []
        for p in rows:
            if p.id in skip:
                continue
            try:
                fm = loads_or(p.frontmatter, {})
            except (TypeError, ValueError):
                fm = {}
            if not (vault_stale.tracked(p.path, fm) or _special(vo, p.path)):
                continue
            if (vault_stale.review_date(fm, p.path) or "") > today or (
                    vault_stale.reviewed_on(fm) and not vault_stale.review_date(fm, p.path)):
                continue  # marked current (or review_every never)
            changed = vault_stale._day(fm.get("updated")) or vault_stale._day(fm.get("created")) \
                or vault_stale.row_date(p)
            if not changed or changed > cut:
                continue
            cands.append((p, fm, changed))
        levels = vault_trust.page_levels(sess, vo, [p for p, _f, _c in cands]) if cands else {}
    finally:
        sess.close()
    used = _use(owner) if cands else {}
    fixed = _corrected(owner) if cands else {}
    cost = _cost(owner) if cands else {}
    cands.sort(key=lambda t: (-fixed.get(t[0].id, 0), used.get(t[0].id, 0.0), -cost.get(t[0].id, 0), t[2],
                              t[0].path.lower()))
    out: List[Dict[str, Any]] = []
    for p, fm, changed in cands:
        level = levels.get(p.id, vault_trust.UNKNOWN)
        if vault_stale.outside_sourced(level):
            continue
        try:
            page = wi._read(vo, p.path)
        except (OSError, vs.VaultError):
            continue
        if _problem(vo, page, now):
            continue
        page["trust"] = level
        page["since"] = changed
        page["why"] = f"unchanged since {changed}"
        page["relook"] = True
        out.append(page)
    return out


def _manual_lines(owner, pages: List[Dict[str, Any]]) -> List[str]:
    from src.vault import search as vault_search
    out, seen = [], set()
    for page in pages:
        query = flat(f"{page['title']} {page['fm'].get('summary') or ''}", 200)
        try:
            hits = vault_search.search_pages(_vo(owner), query, folder=C.VAULT_MANUAL_FOLDER,
                                             limit=C.ORGANISE_PAGE_REVIEW_MANUAL).get("hits") or []
        except Exception:
            logger.debug("page re-check: manual search failed", exc_info=True)
            return out
        for h in hits:
            key = (h.get("path"), h.get("heading"))
            if key in seen:
                continue
            seen.add(key)
            text = h.get("section") or h.get("snippet") or h.get("summary") or ""
            out.append(f"{h.get('title')}{' > ' + str(h.get('heading')) if h.get('heading') else ''}: "
                       f"{flat(text, C.ORGANISE_MEMORY_REVIEW_MANUAL_CHARS)}")
    return out


def _newer_lines(owner, pages: List[Dict[str, Any]]) -> List[str]:
    """Trusted same-topic pages changed after stale page's date."""
    from src.vault import search as vault_search, trust as vault_trust
    ids = {p["id"] for p in pages}
    out, seen = [], set()
    for page in pages:
        try:
            hits = vault_search.search_pages(_vo(owner), flat(page["title"], 200), limit=6,
                                             exclude_folders=[C.VAULT_MANUAL_FOLDER]).get("hits") or []
        except Exception:
            logger.debug("page re-check: related search failed", exc_info=True)
            return out
        for h in hits:
            if h["id"] in ids or h["id"] in seen or h.get("stale") or not vault_trust.is_trusted(h.get("trust")):
                continue
            fm = h.get("frontmatter") or {}
            changed = str(fm.get("updated") or fm.get("created") or "")[:10]
            if not changed or changed <= page["since"]:
                continue
            seen.add(h["id"])
            text = h.get("summary") or h.get("section") or h.get("snippet") or ""
            out.append(f"[{h['title']} updated {changed}] {flat(text, 400)}")
    return out


def context(owner, pages: List[Dict[str, Any]]) -> str:
    parts = []
    for title, lines in (("Manual", _manual_lines(owner, pages)), ("Newer pages", _newer_lines(owner, pages))):
        if lines:
            parts.append(title + ":\n" + "\n".join(f"- {line}" for line in lines))
    return ("\n\n".join(parts) or "(nothing related found)")[:C.ORGANISE_PAGE_REVIEW_CONTEXT_CHARS]


def _item_text(owner, page: Dict[str, Any]) -> str:
    fm = page["fm"]
    special = _special(owner, page["path"])
    mark = f" (special: {'the user page' if special == 'user' else 'a project page'})" if special else ""
    return (f"{page['path']}{mark} | {page.get('why') or ''} | {flat(fm.get('summary'), 200)} | "
            f"{flat(page['body'], C.ORGANISE_PAGE_REVIEW_PAGE_CHARS)}")


def _span(body: str, before: str) -> Optional[Tuple[int, int]]:
    """Find ``before`` in ``body``, whitespace-tolerant."""
    words = before.split()
    if not words:
        return None
    m = re.search(r"\s+".join(re.escape(w) for w in words), body)
    return m.span() if m else None


def _hunks(page: Dict[str, Any], changes: Any) -> List[Dict[str, Any]]:
    from src.vault import provenance, wiki_improve as wi
    out, taken = [], []
    for k, ch in enumerate(changes if isinstance(changes, list) else [], 1):
        if not isinstance(ch, dict):
            continue
        before_raw, after = str(ch.get("before") or ""), str(ch.get("after") or "")
        span = _span(page["body"], before_raw)
        if span is None or any(span[0] < t[1] and t[0] < span[1] for t in taken):
            continue
        before = page["body"][span[0]:span[1]]
        after, _lost = provenance.keep(before, after)
        if before == after or wi._rewrite_check(before, after):
            continue
        taken.append(span)
        h = wi._hunk("replace", span[0], span[1], before, after, ch.get("reason") or "re-check")
        h["id"] = f"r{k}"
        out.append(h)
    return out


def _reviewed(fm: Dict[str, Any], now: Optional[float]) -> Dict[str, Any]:
    """reviewed today, rhythm kept (or the default); save_page stamps the body hash."""
    from src.vault import stale as vault_stale
    props = vault_stale.review_props(fm, "", now)
    props.pop(vault_stale.HASH, None)
    return props


def _set_props(owner, rel: str, props: Dict[str, Any], *, job: str, level: str, remove=()) -> Dict[str, Any]:
    """Write frontmatter keys under ``job``; body and level kept."""
    from src.vault import editor as vault_editor, history as vault_history
    from src.vault import wiki_improve as wi
    cur = wi._read(_vo(owner), rel)
    with vault_history.actor("improve", job=job, reason="organise page re-check", trust=level):
        vault_editor.save_page(_vo(owner), rel, body=cur["body"], base_hash=cur["hash"], set_props=props,
                               remove_props=remove)
    return wi._read(_vo(owner), rel)


async def run(owner, record: Dict[str, Any], *, lead_persona: Any = None, preset_manager=None,
              model_call=None, synth_call=None, budget=None, seed: Optional[int] = None,
              now: Optional[float] = None, progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Re-check owner's stale pages into ``record``. Returns stats dict."""
    import asyncio

    now = time.time() if now is None else now
    out: Dict[str, Any] = {"due": 0, "relook": 0, "kept": 0, "refreshed": 0, "asked": 0, "archived": 0,
                           "held": 0, "skipped": 0, "outside": 0, "tokens": 0, "errors": []}
    try:
        pages, outside = await asyncio.to_thread(due, owner, now)
        extra = await asyncio.to_thread(picks, owner, now, [p["id"] for p in pages])
    except Exception as exc:
        logger.warning("page re-check: pages not read: %s", exc)
        out["errors"].append(f"pages: {exc}")
        return out
    out["due"], out["relook"], out["outside"] = len(pages), len(extra), len(outside)
    pages = pages + extra
    if outside:
        record.setdefault("skipped", []).append(
            f"{len(outside)} stale page{'' if len(outside) == 1 else 's'} from outside content not re-checked "
            "(re-check each from its source: Re-check in chat on the page)")
    from src.organise.perspectives import in_batches
    looked: List[str] = []
    done = 0
    for batch in in_batches(pages, budget, out):
        if progress:
            progress(f"pages: re-looking {done + 1}-{done + len(batch)} of {len(pages)}")
        if not await _batch(owner, record, batch, out, looked, now, lead_persona=lead_persona,
                            preset_manager=preset_manager, model_call=model_call, synth_call=synth_call,
                            budget=budget, seed=seed, progress=progress):
            out["left"] = len(pages) - done
            break
        done += len(batch)
    return out


async def _batch(owner, record, pages, out, looked, now, *, lead_persona, preset_manager, model_call, synth_call,
                 budget, seed, progress) -> bool:
    """Re-check one batch and write it; False = model trouble, stop here."""
    import asyncio

    from src.data import housekeeping_runs as hr
    from src.organise import config as organise_config
    from src.organise.perspectives import OrganiseError, run_step
    payload = {"task": TASK, "ops": list(OPS),
               "items": [{"id": p["id"], "text": _item_text(_vo(owner), p), "hash": p["hash"], "trust": "trusted"}
                         for p in pages],
               "context": await asyncio.to_thread(context, owner, pages)}
    personas = organise_config.step_personas(STEP, preset_manager, chat_persona=lead_persona)
    try:
        res = await run_step(STEP, payload, personas, owner=owner, preset_manager=preset_manager,
                             model_call=model_call, synth_call=synth_call, budget=budget, seed=seed,
                             progress=progress)
    except OrganiseError as exc:
        out["errors"].append(f"pages: {exc}")
        return False
    out["tokens"] += int(res.get("tokens") or 0)
    out["errors"] += [f"pages: {e}" for e in res.get("errors") or []][:3]
    if not res.get("ok"):
        return False
    decided: Dict[str, Dict[str, Any]] = {}
    for op in res.get("ops") or []:
        for pid in op.get("targets") or []:
            decided.setdefault(pid, op)
    from src.organise import library_state
    undo = record.setdefault("undo", [])
    items = record.setdefault("items", [])
    for page in pages:
        op = decided.get(page["id"]) or {"op": "keep"}
        job = f"organise-page-{uuid.uuid4().hex[:12]}"
        try:
            got = await asyncio.to_thread(_apply_one, owner, page, op, job, now)
        except Exception as exc:
            logger.warning("page re-check: %s not written: %s", page["path"], exc)
            out["errors"].append(f"pages: {page['title']} not written ({type(exc).__name__})")
            continue
        if got is None:
            out["skipped"] += 1
            continue
        if got == "held":
            out["held"] += 1
            looked.append(page["id"])
            continue
        if page.get("relook"):
            looked.append(page["id"])
        change, step, after = got
        out[{"rechecked": "kept", "refreshed": "refreshed", "asked": "asked", "archived": "archived"}[change]] += 1
        undo.append(step)
        it = hr.item(change, page["title"], after=after, kind="page")
        it["step"] = len(undo) - 1
        if op.get("reason"):
            it["reason"] = flat(op["reason"], 200)
        items.append(it)
    if looked:
        await asyncio.to_thread(library_state.note_relooked, owner, looked, now)
        looked.clear()
    return True


def _apply_one(owner, page: Dict[str, Any], op: Dict[str, Any], job: str, now: float):
    """Write one decision; (change, undo step, after label), "held" (question budget spent) or None if skipped."""
    from src.vault import stale as vault_stale
    from src.vault import store as vs
    from src.vault import wiki_improve as wi
    try:
        cur = wi._read(_vo(owner), page["path"])
    except (OSError, vs.VaultError):
        return None
    if cur["hash"] != page["hash"]:
        return None
    level = page["trust"]
    fm = cur["fm"]
    name = op.get("op")
    if name == "archive" and _special(_vo(owner), cur["path"]):
        name = "keep"  # user / project page never archived
    if name == "ask":
        from src.organise import library_state
        question = flat((op.get("args") or {}).get("question") or op.get("question"), C.NEEDS_YOU_TITLE_CHARS)
        if not question:
            name = "keep"
        elif not library_state.ask_allowed(owner, now):
            return "held"
        else:
            ask = library_state.add_ask(owner, {**cur, "title": page["title"]}, question, now)
            return "asked", {"op": ASK_UNDO_OP, "owner": _okey(owner), "id": ask["id"]}, question
    if name == "rewrite":
        hunks = _hunks(cur, (op.get("args") or {}).get("changes"))
        if hunks:
            prop = {"page": cur["path"], "page_id": cur["id"], "base_hash": cur["hash"], "trust": level,
                    "kind": "rewrite", "hunks": hunks}
            res = wi.apply(_vo(owner), [prop], [h["id"] for h in hunks], actor_job=job)
            if not any(r["status"] in wi.WRITTEN_STATUSES for r in res["results"]):
                return None
            done = _set_props(owner, cur["path"], _reviewed(fm, now), job=job, level=level)
            nxt = vault_stale.review_date(done["fm"], done["path"]) or "never"
            return "refreshed", {"op": "vault_job", "owner": _okey(owner), "job": job}, f"next review {nxt}"
        name = "keep"
    before = {k: fm.get(k) for k in (vault_stale.REVIEWED, vault_stale.EVERY, vault_stale.HASH, "status")}
    if name == "archive":
        after = _set_props(owner, cur["path"], {"status": "archived"}, job=job, level=level)
        change, label = "archived", "status archived"
    else:
        after = _set_props(owner, cur["path"], _reviewed(fm, now), job=job, level=level)
        change, label = "rechecked", f"next review {vault_stale.review_date(after['fm'], after['path']) or 'never'}"
    step = {"op": UNDO_OP, "owner": _okey(owner), "path": after["path"], "id": cur["id"],
            "props": before, "now": after["hash"], "trust": level}
    return change, step, label


def summary(out: Dict[str, Any]) -> str:
    parts = [f"{out[k]} {k}" for k in ("kept", "refreshed", "asked", "archived") if out.get(k)]
    if out.get("left"):
        parts.append(f"{out['left']} left for the next run")
    return ("pages re-looked: " + ", ".join(parts)) if parts else ""


def undo_step(owner, step: Dict[str, Any]) -> Dict[str, int]:
    """Restore keys unless page changed; undone keep makes page due again; undone ask drops the question."""
    if step.get("op") == ASK_UNDO_OP:
        from src.organise import library_state
        gone = library_state.drop_ask(owner, str(step.get("id") or ""))
        return {"undone": 1 if gone else 0, "conflicts": 0}
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    from src.vault import wiki_improve as wi
    props = step.get("props")
    rel = str(step.get("path") or "")
    if not isinstance(props, dict) or not rel:
        return {"undone": 0, "conflicts": 1}
    try:
        cur = wi._read(_vo(owner), rel)
    except (OSError, vs.VaultError):
        return {"undone": 0, "conflicts": 1}
    if cur["hash"] != step.get("now") or (step.get("id") and cur["id"] != step["id"]):
        return {"undone": 0, "conflicts": 1}
    level = step.get("trust") if step.get("trust") in vault_trust.LEVELS else vault_trust.UNKNOWN
    put = {k: v for k, v in props.items() if v not in (None, "")}
    drop = [k for k, v in props.items() if v in (None, "")]
    who = vault_history.current()
    author = who.get("author") if who.get("author") in vault_history.AUTHORS else "user"
    with vault_history.actor(author, session=who.get("session"), reason="undo page re-check", trust=level):
        vault_editor.save_page(_vo(owner), rel, body=cur["body"], base_hash=cur["hash"], set_props=put,
                               remove_props=drop)
    return {"undone": 1, "conflicts": 0}
