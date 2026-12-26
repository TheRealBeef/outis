"""Organise engine (cards, cluster, plan, apply, index, review). See"""
from __future__ import annotations

import asyncio
import inspect
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from core import run_steps
from core.json_store import OwnerKeyedStore, register_owner_store
from core.jsonutil import loads_or
from src import constants as C
from src.organise.textline import flat

logger = logging.getLogger(__name__)

AREAS = C.ORGANISE_CARD_AREAS
_DEFAULT = object()

AREA_OPS: Dict[str, Tuple[str, ...]] = {
    "chats": ("move", "rename", "tag", "archive", "trash"),
    "documents": ("move", "subfolder", "rename", "tag", "merge", "split", "rewrite", "link", "entity_link",
                  "entity_create"),
    "notes": ("move", "rename", "tag", "merge", "rewrite", "link", "entity_link", "entity_create"),
    "wiki": ("move", "subfolder", "rename", "tag", "merge", "split", "rewrite", "link", "create", "entity_link",
             "entity_create"),
}
GLOBAL_OPS = ("move", "subfolder", "merge", "keep")
BOUNDARY_OPS = ("merge", "link", "move")
STRUCTURE_OPS = ("move", "subfolder", "rename", "tag", "entity_link", "entity_create", "archive", "trash")
CONTENT_OPS = ("merge", "split", "rewrite", "link", "create")
EXCLUSIVE_OPS = ("merge", "split", "archive", "trash")
PER_ITEM_OPS = ("move", "subfolder", "tag", "entity_link", "entity_create", "archive", "trash")
_KIND = {"subfolder": "move"}
_LINK_TARGET_AREAS = ("wiki", "notes")
_TEXT_LANGS = ("", "markdown", "md", "text", "txt", "plain", "plaintext")

LOCAL_TASK = (
    "Tidy cluster {cid} ({n} items: {areas}). Cards: {legend}. Fix clear problems only (misfiled, duplicate, "
    "unlinked related, unclear title, overlong mixed page, messy text); fine item = no op; no churn for taste. "
    "Args: move{{folder:'A/B'}} (existing preferred; plan in context), subfolder{{folder:'Sub'}} (new, under its "
    "folder), rename{{title}}, tag{{add:[],remove:[]}}, merge[keep,dup] (same-area near-duplicates), split[item] "
    f"(wiki page / document > {max(C.ORGANISE_DOC_SPLIT_CHARS, C.WIKI_IMPROVE_SPLIT_CHARS)}c, several topics), "
    "rewrite[page] (wording/structure only), "
    "link[item,related..] (related = wiki pages / notes), "
    "create{{sources:[n,..]}} (MOC page tying 2+ related wiki pages), entity_link{{entity:'Name'}} (existing "
    "entity it is about), entity_create{{kind:" + "|".join(C.ENTITY_KINDS) + ",name,summary,aliases:[]}} "
    "(what it is mainly about: " + C.ENTITY_WANTED_PROMPT + "; one that exists is linked instead), archive/trash (chats: done, "
    "empty, junk), report{{handoff:'cN'}} (belongs with another cluster). Ops by area: {area_ops}.")
GLOBAL_TASK = (
    "Plan the folder layout. Items = clusters ({legend}). Per cluster <=1 op: move{{folder:'A/B'}} (where its "
    "items belong; existing preferred), subfolder{{folder:'A/B/C'}} (new one for it), merge[cA,cB] (one topic = "
    "one folder), keep. No content ops. Findings = churn plan (fix first / leave). Existing folders in context.")
BOUNDARY_TASK = (
    "Boundary step: items handed off by their cluster (h=why) + cross-cluster near-duplicate pairs (in context, "
    "by card id). Cards: {legend}. Ops: merge[keep,dup] (same area, real duplicates only), link[item,related..] "
    "(related = wiki pages / notes), "
    "move{{folder:'A/B'}} (to its kin). Ops by area: {area_ops}.")


class OrganiseRunError(Exception):
    """Run cannot start (unknown area, already running)."""


class _Skip(Exception):
    """One op not applied; reason goes on record."""


class _Later(_Skip):
    """Nothing wrong with the op, only the moment (budget, quiet window): its items are not looked at yet."""


_RUNNING: set = set()


def _okey(owner) -> str:
    return str(owner or "")


_STATE = OwnerKeyedStore(lambda: C.ORGANISE_STATE_FILE)
register_owner_store("organise_state", _STATE)


def load_state(owner) -> Dict[str, Any]:
    """Owner's {"last_run": epoch, "moved": {card id: epoch}}."""
    got = _STATE.get(owner)
    got = got if isinstance(got, dict) else {}
    moved = got.get("moved") if isinstance(got.get("moved"), dict) else {}
    return {"last_run": float(got.get("last_run") or 0.0), "moved": {str(k): float(v) for k, v in moved.items()
                                                                       if isinstance(v, (int, float))}}


def save_state(owner, state: Dict[str, Any], now: Optional[float] = None) -> None:
    now = time.time() if now is None else now
    cutoff = now - C.ORGANISE_REMOVE_DAYS * 86400
    clean = {"last_run": float(state.get("last_run") or 0.0),
             "moved": {k: v for k, v in (state.get("moved") or {}).items() if v >= cutoff}}
    try:
        _STATE.put(owner, clean)
    except OSError:
        logger.warning("organise: state not saved", exc_info=True)


def move_owner_state(old, new) -> int:
    """Move ``old`` state to ``new`` (``new``'s own state wins); ``new`` None deletes. 1 if any."""
    return _STATE.move_owner(old, new)


def _look_key(card: Dict[str, Any]) -> str:
    return f"{card.get('id')}@{card.get('hash')}"


def _op_shape(op: Dict[str, Any], cards: Dict[str, Dict[str, Any]], areas: Iterable[str]) -> Optional[str]:
    """Why ``op`` can't apply to its items, or None."""
    name, targets = op["op"], list(op.get("targets") or [])
    if any(t not in cards for t in targets):
        return "unknown item"
    t_areas = [cards[t]["area"] for t in targets]
    if name == "create":
        srcs = [s for s in (op.get("args") or {}).get("sources") or [] if s in cards]
        if "wiki" not in areas:
            return "create makes wiki pages"
        if len(srcs) < C.WIKI_IMPROVE_CREATE_MIN_SOURCES or any(cards[s]["area"] != "wiki" for s in srcs):
            return f"create needs {C.WIKI_IMPROVE_CREATE_MIN_SOURCES}+ wiki sources"
        return None
    if not targets:
        return "no item named"
    for a in t_areas:
        if name not in AREA_OPS.get(a, ()):
            return f"{name} is not an op for {a}"
    if name == "merge":
        if len(targets) != 2 or len(set(t_areas)) != 1:
            return "merge takes two items of one area"
    elif name in ("split", "rewrite", "rename") and len(targets) != 1:
        return f"{name} takes one item"
    elif name == "link":
        if len(targets) == 1 and t_areas[0] != "wiki":
            return "link needs the related items"
        if any(a not in _LINK_TARGET_AREAS for a in t_areas[1:]):
            return "links go to wiki pages or notes"
    return None


def _expand(op: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One op per item for per-item kinds."""
    if op["op"] in PER_ITEM_OPS and len(op["targets"]) > 1:
        out = []
        for t in op["targets"]:
            out.append({**op, "targets": [t], "base_hash": {t: (op.get("base_hash") or {}).get(t, "")}})
        return out
    return [op]


def plan_ops(ops: Iterable[Dict[str, Any]], cards: Dict[str, Dict[str, Any]], *, areas: Iterable[str] = AREAS,
             moved: Optional[Dict[str, float]] = None,
             now: Optional[float] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(kept ops in apply order, dropped [{op, targets, why}]). First op per item wins."""
    now = time.time() if now is None else now
    areas = list(areas)
    moved = moved or {}
    recent = now - C.ORGANISE_REMOVE_DAYS * 86400
    dropped: List[Dict[str, Any]] = []
    claims: Dict[str, set] = {}
    keep: List[Dict[str, Any]] = []

    def drop(o, why):
        dropped.append({"op": o["op"], "targets": list(o.get("targets") or []), "why": why})

    for raw in ops:
        for op in _expand(raw):
            why = _op_shape(op, cards, areas)
            if not why and op.get("trust") != "trusted" and op["op"] not in C.ORGANISE_UNTRUSTED_OPS:
                why = "untrusted item: only " + " / ".join(C.ORGANISE_UNTRUSTED_OPS)  # missing trust = untrusted
            if why:
                drop(op, why)
                continue
            name = op["op"]
            kind = _KIND.get(name, name)
            touched = list(op["targets"])
            srcs = [s for s in (op.get("args") or {}).get("sources") or [] if s in cards] if name == "create" else []
            if name == "link":
                touched, srcs = touched[:1], touched[1:]
            if name in ("move", "subfolder") and any(moved.get(t, 0) >= recent for t in touched):
                drop(op, f"moved in the last {C.ORGANISE_REMOVE_DAYS} days")
                continue
            clash = None
            for t in touched + srcs:
                held = claims.get(t, set())
                if held & set(EXCLUSIVE_OPS):
                    clash = f"item is in a {sorted(held & set(EXCLUSIVE_OPS))[0]}"
                elif t in touched and name in EXCLUSIVE_OPS and held:
                    clash = f"item already has {sorted(held)[0]}"
                elif t in touched and kind in held:
                    clash = f"item already has {name if name == kind else 'a ' + kind}"
                elif name == "create" and "create" in held:
                    clash = "its sources already make a page"
                if clash:
                    break
            if clash:
                drop(op, clash)
                continue
            for t in touched:
                claims.setdefault(t, set()).add(kind)
            for s in srcs:
                claims.setdefault(s, set()).update(("source", "create") if name == "create" else ("source",))
            keep.append(op)
    keep.sort(key=lambda o: (0 if o["op"] in STRUCTURE_OPS else 1, 0 if o["op"] == "entity_create" else 1))
    return keep, dropped


def _vo(owner):
    return owner or None


def _arg(args: Any, key: str, limit: int) -> str:
    """Model-written string arg; "" for missing/non-string."""
    value = args.get(key) if isinstance(args, dict) else None
    return flat(value, limit) if isinstance(value, str) else ""


def _estimate_text(text: str) -> int:
    from src.models.context import estimate_tokens
    return estimate_tokens([{"role": "user", "content": text}])


async def _call(fn, messages, max_tokens):
    out = fn(messages, max_tokens)
    if inspect.isawaitable(out):
        out = await out
    if isinstance(out, tuple):
        out = out[0]
    return str(out or "")


def _is_folder_note(card: Dict[str, Any]) -> bool:
    from src.vault import page_types
    rel = card.get("path") or ""
    if card.get("area") != "wiki" or not page_types.slot(rel):
        return False
    return page_types.is_folder_note(rel, _page_fm(card.get("item_id")))  # Explicit type wins


def _page_fm(page_id: Any) -> Dict[str, Any]:
    from core.database import VaultPage
    from src.vault import store as vs
    if not page_id:
        return {}
    sess = vs._default_session()
    try:
        row = sess.get(VaultPage, str(page_id))
        return loads_or(row.frontmatter, {}) if row is not None else {}
    except ValueError:
        return {}
    finally:
        sess.close()


def _skip_card(card: Dict[str, Any]) -> bool:
    """Cards no step tidies: daily notes, folder notes."""
    if card.get("area") == "notes":
        return True
    return _is_folder_note(card)


def _in_scope(card: Dict[str, Any], scope: Any) -> bool:
    if not scope:
        return True
    if isinstance(scope, dict):
        ids = scope.get("ids")
        if ids:
            return card["id"] in set(str(i) for i in ids) or card.get("item_id") in set(str(i) for i in ids)
        folder = str(scope.get("folder") or "").strip().strip("/")
        if folder:
            f = (card.get("folder") or "").casefold()
            return f == folder.casefold() or f.startswith(folder.casefold() + "/")
    return True


def resolve_scope(cards: Iterable[Dict[str, Any]], scope: Any) -> Any:
    """``{"paths", "near"}`` scope -> ``{"ids"}``. Other scopes pass."""
    if not isinstance(scope, dict) or not scope.get("paths"):
        return scope
    cards = list(cards)
    wanted = {str(p).strip() for p in scope.get("paths") or () if str(p).strip()}
    named = [c for c in cards if c.get("path") in wanted or c["id"] in wanted or c.get("item_id") in wanted]
    ids = list(dict.fromkeys(c["id"] for c in named))
    if scope.get("near"):
        known = {c["id"] for c in cards}
        for c in named:
            near = [n[0] if isinstance(n, (list, tuple)) else n for n in c.get("neighbours") or ()]
            for other in [*near, *(c.get("links_out") or ()), *(c.get("links_in") or ())]:
                if other in known and other not in ids and len(ids) < C.ORGANISE_SCOPE_NEAR:
                    ids.append(other)
    return {"ids": ids or ["-"]}


def _page_path(owner, page_id: str) -> Optional[str]:
    from core.database import VaultPage
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        row = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, _vo(owner)).filter(VaultPage.id == page_id).first()
        return row.path if row is not None else None
    finally:
        sess.close()


def current_hash(owner, card: Dict[str, Any]) -> Optional[str]:
    """Item's content hash now (None = gone)."""
    from src.organise import cards as oc
    area = card["area"]
    path = card.get("path") or ""
    if area in ("notes", "wiki"):
        path = _page_path(owner, card["item_id"]) or ""
        if not path:
            return None
    src = oc.Source(area, card["item_id"], card.get("title") or "", path=path)
    try:
        oc.ADAPTERS[area].load(owner, src)
    except Exception:
        return None
    return oc.content_hash(src.text)


_PHASE_LABEL = {"cards": "Cards", "cluster": "Cluster", "global": "Plan folders", "local": "Plan cluster",
                "boundary": "Cross-cluster", "apply": "Apply", "index": "Folder indexes", "review": "Review jury"}


@dataclass
class _Ctx:
    owner: Any
    areas: List[str]
    record: Dict[str, Any]
    budget: Any
    utility: Any
    synth: Any
    lead_persona: Any
    preset_manager: Any
    say: Callable[[str], None]
    now: float
    seed: Optional[int]
    tag: str
    scope: Any = None
    started: float = field(default_factory=time.monotonic)
    rounds: int = 0
    round: int = 0
    errors: List[str] = field(default_factory=list)
    findings: List[str] = field(default_factory=list)
    lenses: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    own: Dict[str, Tuple[str, int]] = field(default_factory=dict)
    summarised: Dict[str, str] = field(default_factory=dict)
    reviewer: Any = None
    reviews: Dict[int, List[Dict[str, Any]]] = field(default_factory=dict)
    late: Dict[int, Any] = field(default_factory=dict)
    plan_keys: List[str] = field(default_factory=list)
    unsettled: set = field(default_factory=set)
    late_items: set = field(default_factory=set)
    resumed: int = 0

    async def write(self, n: int, fn: Callable[..., Any], *args: Any, **kw: Any) -> Any:
        """Run op ``n`` write in shielded thread; on cancel keep result for Undo, re-raise."""
        fut = asyncio.ensure_future(asyncio.to_thread(fn, *args, **kw))
        try:
            return await asyncio.shield(fut)
        except asyncio.CancelledError:
            while not fut.done():
                try:
                    await asyncio.wait({fut})
                except asyncio.CancelledError:
                    continue
            if not fut.cancelled() and fut.exception() is None:
                self.late[n] = fut.result()
            raise

    async def review(self, n: int, hunks: List[Dict[str, Any]], *, kind: str, card: Dict[str, Any],
                     page: Dict[str, Any], reason: str, other: Optional[Dict[str, Any]] = None,
                     allow_lost: Iterable[str] = ()) -> None:
        """Model review of checked hunks for op ``n`` (in place)."""
        if self.reviewer is None:
            return
        from src.organise.perspectives import trusted
        rows = await self.reviewer.review(hunks, kind=kind, title=flat(page.get("title") or card.get("title"), 120),
                                          area=card.get("area") or "", reason=reason,
                                          trusted=trusted(page.get("trust")), other=other, allow_lost=allow_lost)
        if rows:
            self.reviews.setdefault(n, []).extend(rows)

    def tick(self, step: str, text: str) -> None:
        run_steps.phase(_PHASE_LABEL.get(step, step), detail=text)
        self.round += 1
        self.rounds = max(self.rounds, self.round)
        self.record["progress"] = {"round": self.round, "rounds": self.rounds, "step": step, "text": text}
        try:
            self.say(f"Round {self.round}/{self.rounds}: {text}")
        except Exception:
            logger.debug("organise progress not shown", exc_info=True)

    def job(self, n: Any) -> str:
        return f"organise-{self.tag}-{n}"

    def tally(self, step: str, got: Dict[str, Any]) -> None:
        """per-lens stats (calls, good replies, ops proposed / lost)."""
        for p in got.get("perspectives") or []:
            pid = str(p.get("persona") or p.get("name") or "?")
            row = self.lenses.setdefault(pid, {"id": pid, "name": str(p.get("name") or pid), "steps": [],
                                                "calls": 0, "ok": 0, "ops": 0, "dropped": 0})
            row["calls"] += 1
            row["ok"] += 1 if p.get("ok") else 0
            row["ops"] += len(p.get("ops") or [])
            row["dropped"] += int(p.get("dropped") or 0) if not isinstance(p.get("dropped"), list) \
                else len(p["dropped"])
            if step not in row["steps"]:
                row["steps"].append(step)
        syn = got.get("synthesis") or {}
        if syn.get("ran"):
            row = self.lenses.setdefault("synthesis", {"id": "synthesis", "name": "Synthesis", "steps": [],
                                                       "calls": 0, "ok": 0, "ops": 0, "dropped": 0})
            row["calls"] += 1
            row["ok"] += 1 if syn.get("ok") else 0
            row["ops"] += len(got.get("ops") or []) if syn.get("ok") else 0
            if step not in row["steps"]:
                row["steps"].append(step)

    def wi_call(self):
        """Wiki Improve call on Utility, in run budget."""
        from src.organise.perspectives import call_cap, estimate

        async def call(_purpose, messages, max_tokens):
            cost = estimate(messages) + max_tokens
            if cost > call_cap():
                raise _Skip(f"text too big for one call ({cost} tokens)")
            if not self.budget.take(cost):
                raise _Later(self.budget.why())
            raw = await _call(self.utility, messages, max_tokens)
            if hasattr(self.budget, "refund"):
                self.budget.refund(max_tokens, raw)
            return raw
        return call

    async def step(self, step: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        from src.organise import perspectives as op
        try:
            got = await op.run_step(step, payload, None, self.lead_persona, owner=self.owner,
                                    preset_manager=self.preset_manager, model_call=self.utility,
                                    synth_call=self.synth, budget=self.budget, seed=self.seed, progress=self.say)
            self.tally(step, got)
            return got
        except op.OrganiseError:
            raise
        except Exception as exc:
            logger.warning("organise %s step failed: %s", step, exc, exc_info=True)
            return {"ok": False, "ops": [], "findings": [], "errors": [f"{step}: {exc}"], "tokens": 0}


def _area_ops_text(areas: Iterable[str]) -> str:
    return "; ".join(f"{a}={','.join(AREA_OPS[a])}" for a in areas if a in AREA_OPS)


def _item(card: Dict[str, Any], extra: str = "") -> Dict[str, Any]:
    from src.organise import cards as oc
    return {"id": card["id"], "text": oc.card_text(card) + (f" {extra}" if extra else ""),
            "hash": card.get("hash") or "", "trust": card.get("trust") or ""}


def _folders_text(owner, areas: List[str]) -> str:
    """Existing folders per area (read-only context)."""
    out = []
    try:
        if "wiki" in areas:
            from src.vault import wiki_improve as wi
            out.append("wiki folders: " + (", ".join(wi._folders(_vo(owner))) or "(none)"))
        if "documents" in areas:
            from core.database import SessionLocal
            from src.organise.cards import _doc_folder_paths
            with SessionLocal() as db:
                out.append("document folders: " + (", ".join(sorted(set(_doc_folder_paths(db, owner).values())))
                                                   or "(none)"))
        if "chats" in areas:
            from core.database import Session, SessionLocal
            with SessionLocal() as db:
                q = db.query(Session.folder).filter(Session.folder.isnot(None))
                if owner:
                    q = q.filter(Session.owner == owner)
                names = sorted({(f or "").strip() for (f,) in q.distinct().all()
                                if (f or "").strip() and (f or "").strip() != C.AUTOMATIONS_CHAT_FOLDER})
            out.append("chat folders: " + (", ".join(names[:200]) or "(none)"))
    except Exception:
        logger.debug("organise: folder list not read", exc_info=True)
    share = C.ORGANISE_FOLDERS_CHARS // max(1, len(out))
    return "\n".join(flat(line, share) for line in out)


async def _global(ctx: _Ctx, result, cards: List[Dict[str, Any]], folders: str) -> Dict[str, Dict[str, Any]]:
    """{cluster id: {"folder", "notes"}}: context for local steps."""
    from src.organise import cards as oc
    from src.organise import cluster as ocl
    from src.vault import trust as vault_trust
    lines = ocl.cluster_lines(result, cards)
    by_id = {c.id: c for c in result.clusters}
    trust = {c["id"]: c.get("trust") for c in cards}
    from src.organise import plan_cache
    batches: List[List[Dict[str, Any]]] = [[]]
    used = 0
    for line in lines:
        cid = line.split(" ", 1)[0]
        cost = _estimate_text(line)
        if batches[-1] and used + cost > C.ORGANISE_GLOBAL_TOKENS:
            batches.append([])
            used = 0
        used += cost
        members = by_id[cid].cards if cid in by_id else []
        all_trusted = all(vault_trust.is_trusted(trust.get(m)) for m in members)
        batches[-1].append({"id": cid, "text": line, "hash": oc.content_hash(",".join(members)),
                            "trust": "trusted" if all_trusted else "untrusted"})
    plan: Dict[str, Dict[str, Any]] = {c.id: {"folder": "", "notes": []} for c in result.clusters}
    batches = [b for b in batches if len(b) >= 2]
    cached = plan_cache.load(ctx.owner, ctx.now)
    ops: List[Dict[str, Any]] = []
    for n, items in enumerate(batches, 1):
        if len(batches) > 1:
            ctx.say(f"global: batch {n}/{len(batches)} ({len(items)} clusters)")
        fp = plan_cache.key("global", [it["text"] for it in items], ctx.lead_persona)
        ctx.plan_keys.append(fp)
        if fp in cached:
            ops += cached[fp].get("ops") or []
            ctx.resumed += 1
            continue
        res = await ctx.step("global", {"task": GLOBAL_TASK.format(legend=ocl.LINES_LEGEND), "items": items,
                                        "ops": list(GLOBAL_OPS), "context": folders})
        ctx.errors += [f"global: {e}" for e in res.get("errors") or []]
        ctx.findings += list(res.get("findings") or [])
        ops += list(res.get("ops") or [])
        if res.get("ok") and not res.get("errors"):
            plan_cache.put(ctx.owner, fp, list(res.get("ops") or []), now=ctx.now)
    for op in ops:
        folder = _clean_folder(_arg(op.get("args"), "folder", 160))
        if op["op"] in ("move", "subfolder") and folder:
            for cid in op["targets"]:
                plan.setdefault(cid, {"folder": "", "notes": []})
                if not plan[cid]["folder"]:
                    plan[cid]["folder"] = folder
                    plan[cid]["notes"].append(f"{op['op']} -> {folder}: {op['reason']}")
        elif op["op"] == "merge" and len(op["targets"]) >= 2:
            for cid in op["targets"]:
                others = [x for x in op["targets"] if x != cid]
                plan.setdefault(cid, {"folder": "", "notes": []})["notes"].append(
                    f"same topic as {','.join(others)}: {op['reason']}")
    return plan


def _chunks(members: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    out, cur, used = [], [], 0
    for card in members:
        cost = _estimate_text(_item(card)["text"])
        if cur and used + cost > C.ORGANISE_LOCAL_TOKENS:
            out.append(cur)
            cur, used = [], 0
        cur.append(card)
        used += cost
    if cur:
        out.append(cur)
    return out


def _trust_chunks(members: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Chunks of one trust class each, so untrusted text can't steer trusted ops."""
    from src.organise.perspectives import trusted
    good = [m for m in members if trusted(m.get("trust"))]
    bad = [m for m in members if not trusted(m.get("trust"))]
    return [c for group in (good, bad) if group for c in _chunks(group)]


async def _local(ctx: _Ctx, cid: str, members: List[Dict[str, Any]], plan: Dict[str, Any], others: str,
                 folders: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(ops, hand-offs [{id, to, why}]) of one cluster."""
    from src.organise import cards as oc
    areas = [a for a in AREAS if any(m["area"] == a for m in members)]
    allowed = sorted({o for a in areas for o in AREA_OPS[a]}) + ["report"]
    context = "\n".join(x for x in [
        f"plan for {cid}: " + ("; ".join(plan.get("notes") or []) or "none"),
        folders, f"other clusters: {others}"] if x)
    ops: List[Dict[str, Any]] = []
    handoffs: List[Dict[str, Any]] = []
    for chunk in _trust_chunks(members):
        payload = {"task": LOCAL_TASK.format(cid=cid, n=len(chunk), areas=",".join(areas), legend=oc.CARD_LEGEND,
                                             area_ops=_area_ops_text(areas)),
                   "items": [_item(c) for c in chunk], "ops": allowed, "context": context}
        res = await ctx.step("local", payload)
        ctx.errors += [f"local {cid}: {e}" for e in res.get("errors") or []]
        ctx.findings += list(res.get("findings") or [])[:3]
        for op in res.get("ops") or []:
            if op["op"] == "report":
                to = _arg(op.get("args"), "handoff", 40)
                if to:
                    handoffs += [{"id": t, "to": to, "why": op["reason"]} for t in op["targets"]]
                continue
            op["step"] = "local"
            op["untrusted_in_view"] = bool(res.get("untrusted_in_view"))
            ops.append(op)
    return ops, handoffs


async def _boundary(ctx: _Ctx, cards: Dict[str, Dict[str, Any]], handoffs: List[Dict[str, Any]],
                    pairs: List[Dict[str, Any]], folders: str) -> List[Dict[str, Any]]:
    """Hand-offs + cross-cluster duplicates, one call per trust class."""
    from src.organise.perspectives import trusted
    why: Dict[str, str] = {}
    for h in handoffs[:C.ORGANISE_HANDOFF_MAX]:
        if h["id"] in cards and h["id"] not in why:
            why[h["id"]] = f"h={h['to']}:{flat(h['why'], 80)}"
    pairs = [p for p in pairs if p["a"] in cards and p["b"] in cards][:C.ORGANISE_BOUNDARY_PAIRS]
    out: List[Dict[str, Any]] = []
    for good in (True, False):
        def mine(i):
            return trusted(cards[i].get("trust")) == good
        cls_pairs = [p for p in pairs if mine(p["a"]) and mine(p["b"])]
        ids = [i for i in why if mine(i)]
        for p in cls_pairs:
            for x in (p["a"], p["b"]):
                if x not in ids:
                    ids.append(x)
        if ids:
            out += await _boundary_call(ctx, cards, ids, why, cls_pairs, folders)
    return out


async def _boundary_call(ctx: _Ctx, cards: Dict[str, Dict[str, Any]], ids: List[str], why: Dict[str, str],
                         pairs: List[Dict[str, Any]], folders: str) -> List[Dict[str, Any]]:
    from src.organise import cards as oc
    areas = [a for a in AREAS if any(cards[i]["area"] == a for i in ids)]
    items, used = [], 0
    for i in ids:
        it = _item(cards[i], why.get(i, ""))
        cost = _estimate_text(it["text"])
        if used + cost > C.ORGANISE_LOCAL_TOKENS:
            break
        used += cost
        items.append(it)
    context = "\n".join(["near-duplicate pairs (card ids, score, why):"]
                        + [f"{p['a']} ~ {p['b']} {p['score']:.2f} {p['why']}" for p in pairs] + [folders])
    res = await ctx.step("local", {"task": BOUNDARY_TASK.format(legend=oc.CARD_LEGEND, area_ops=_area_ops_text(areas)),
                                   "items": items, "ops": list(BOUNDARY_OPS), "context": context})
    ctx.errors += [f"boundary: {e}" for e in res.get("errors") or []]
    if not res.get("ok"):
        ctx.unsettled |= set(ids)
    ctx.findings += list(res.get("findings") or [])[:3]
    out = []
    for op in res.get("ops") or []:
        op["step"] = "boundary"
        op["untrusted_in_view"] = bool(res.get("untrusted_in_view"))
        out.append(op)
    return out


@dataclass
class _Done:
    items: List[Dict[str, Any]] = field(default_factory=list)
    undo: List[Dict[str, Any]] = field(default_factory=list)
    moved: List[str] = field(default_factory=list)


def _hr_item(change, label, **kw):
    from src.data.housekeeping_runs import item
    return item(change, label, **kw)


def _vault_job(owner, job: str) -> Dict[str, Any]:
    return {"op": "vault_job", "owner": _vo(owner) or "", "job": job}


def _clean_folder(value: Any) -> str:
    from src.vault import wiki_improve as wi
    return wi._norm_folder(flat(value, 200))


def _actor(job: str, reason: str, level: Optional[str]):
    from src.vault import history as vault_history
    return vault_history.actor("improve", job=job, reason=f"organise: {flat(reason, 160)}", trust=level)


def _app_wrote_last(owner, page: Dict[str, Any]) -> bool:
    """Newest version is an Organise write (card summary, index, earlier run) or an undo, so the quiet window
    (meant for the user's edits) does not hold the page back."""
    from src.vault import history as vh
    from src.vault import store as vs
    try:
        path = vs.owner_root(_vo(owner)) / page["path"]
        where = vh._locate(path)
        if not where or not page.get("id"):
            return False
        with vh._db() as conn:
            row = vh._last_row(conn, where[0], page["id"])
        if row is None or row["hash"] != vh._hash(path.read_bytes()):
            return False
        return (str(row["job"] or "").startswith(("organise-", "fold-")) or str(row["reason"] or "").startswith("organise")
                or row["op"] == "undo")
    except Exception:
        logger.debug("organise: last page version not read", exc_info=True)
        return False


def _read_page(ctx: _Ctx, card: Dict[str, Any]) -> Dict[str, Any]:
    from src.vault import store as vs
    from src.vault import wiki_improve as wi
    rel = _page_path(ctx.owner, card["item_id"])
    if not rel:
        raise _Skip("page gone")
    try:
        page = wi._read(_vo(ctx.owner), rel)
    except (OSError, vs.VaultError) as exc:
        raise _Skip(f"page not read ({exc})")
    page["trust"] = wi._trust(_vo(ctx.owner), page)
    ours = card["id"] in ctx.own or (
        bool(ctx.summarised.get(card["id"])) and ctx.summarised[card["id"]] == page.get("hash")) \
        or _app_wrote_last(ctx.owner, page)
    if card["area"] == "wiki":
        why = wi.skip_reason(_vo(ctx.owner), page, now=ctx.now, quiet=not ours)
        if why:
            raise (_Skip if wi.skip_reason(_vo(ctx.owner), page, now=ctx.now, quiet=False) else _Later)(why)
    elif not ours and page.get("mtime", 0) > ctx.now - C.VAULT_ENRICH_QUIET_MINUTES * 60:
        raise _Later(f"edited in the last {C.VAULT_ENRICH_QUIET_MINUTES} minutes")
    return page


def _trusted_page(page: Dict[str, Any], name: str) -> Dict[str, Any]:
    """Recheck trust at apply; untrusted gets link / create / move / entity_link only."""
    from src.organise.perspectives import trusted
    if name not in C.ORGANISE_UNTRUSTED_OPS and not trusted(page.get("trust")):
        raise _Skip(f"an untrusted item gets no {name}")
    return page


def _prop(page: Dict[str, Any], kind: str, hunks: List[Dict[str, Any]], n: int, **extra) -> Dict[str, Any]:
    for k, h in enumerate(hunks, 1):
        h["id"] = f"o{n}.{k}"
    return {"page": page["path"], "page_id": page["id"], "base_hash": page["hash"], "trust": page.get("trust"),
            "kind": kind, "hunks": hunks, **extra}


def _wi_apply(ctx: _Ctx, prop: Dict[str, Any], n: int) -> Dict[str, Any]:
    from src.vault import wiki_improve as wi
    ids = [h["id"] for h in prop["hunks"] if h.get("verdict") != "reject"]
    if not ids:
        reasons = [h.get("verdict_reason") for h in prop["hunks"] if h.get("verdict_reason")]
        raise _Skip(reasons[0] if reasons else "nothing passed the check")
    out = wi.apply(_vo(ctx.owner), [prop], ids, actor_job=ctx.job(n))
    done = [r for r in out["results"] if r["status"] in wi.WRITTEN_STATUSES]
    if not done:
        msgs = [r.get("message") for r in out["results"] if r.get("message")]
        raise _Skip(msgs[0] if msgs else "nothing written")
    return {"result": done[0], "job": out["job"]}


def _vault_move(ctx: _Ctx, card: Dict[str, Any], op: Dict[str, Any], n: int, *, folder: Optional[str],
                title: Optional[str]) -> _Done:
    """Move and/or rename wiki page; links follow."""
    from src.vault import editor as vault_editor, trust as vault_trust
    from src.vault import store as vs
    from src.vault import wiki_improve as wi
    vo = _vo(ctx.owner)
    page = _read_page(ctx, card)
    rel, current = page["path"], wi._parent(page["path"])
    from src.vault import library
    if library.special_kind(vo, rel) in (library.USER, library.RULES, library.PROJECT) or library.app_kept(vo, rel):
        raise _Skip("kept at its path by the app")
    trusted = vault_trust.is_trusted(page["trust"])
    stem = (wi._title(title) if (title and trusted) else "") or page["title"]
    folder = current if folder is None else folder
    if folder.casefold() == current.casefold() and stem == page["title"]:
        raise _Skip("already there")
    index = wi._index(vo)
    if stem != page["title"] and wi._name_taken(index, stem, but=page["id"]):
        raise _Skip(f"another page is named {stem}")
    if folder.casefold() == current.casefold():
        with _actor(ctx.job(n), op["reason"], page["trust"]):
            moved = vault_editor.move_page(vo, rel, title=stem)
        return _Done([_hr_item("renamed", page["title"], before=page["title"], after=stem, kind="page")],
                     [_vault_job(ctx.owner, ctx.job(n))])
    why = wi.folder_problem(vo, folder)
    if why:
        raise _Skip(why)
    dest = f"{folder}/{stem}.md"
    vs.confine(vs.owner_root(vo), dest)
    if [t for t in vs.case_variants(vs.owner_root(vo), dest) if t != rel]:
        raise _Skip(f"a page named {stem} is already in {folder}")
    h = wi._hunk("move", 0, 0, rel, dest, op["reason"])
    h["folder"] = folder
    got = _wi_apply(ctx, _prop(page, "move", [h], n, move_to=dest), n)
    moved_to = got["result"].get("moved_to") or dest
    return _Done([_hr_item("moved", page["title"], before=current or "(top level)", after=wi._parent(moved_to),
                           kind="page")], [_vault_job(ctx.owner, got["job"])], [card["id"]])


def _vault_props(ctx: _Ctx, card: Dict[str, Any], op: Dict[str, Any], n: int, props: Dict[str, Any],
                 change: str, before: str, after: str) -> _Done:
    from src.vault import editor as vault_editor
    from contextlib import nullcontext
    from src.vault import history as vault_history
    page = _read_page(ctx, card)
    quiet = vault_history.bookkeeping(C.VAULT_BOOKKEEPING_TAGS) if set(props) == {"tags"} else nullcontext()
    with _actor(ctx.job(n), op["reason"], page["trust"]), quiet:
        vault_editor.save_page(_vo(ctx.owner), page["path"], body=page["body"], base_hash=page["hash"],
                               set_props=props)
    return _Done([_hr_item(change, page["title"], before=before, after=after, kind="page")],
                 [_vault_job(ctx.owner, ctx.job(n))])


def _clean_tags(values: Any) -> List[str]:
    from src.organise.cards import clean_tag
    vals = values if isinstance(values, list) else ([values] if isinstance(values, str) else [])
    out = []
    for v in vals:
        t = clean_tag(v)
        if t and t not in out:
            out.append(t)
    return out[:C.ORGANISE_CARD_TAGS]


async def _exec_vault(ctx: _Ctx, op: Dict[str, Any], cards: Dict[str, Dict[str, Any]], n: int) -> _Done:
    """Wiki pages."""
    from src.vault import store as vs
    from src.vault import wiki_improve as wi
    name, args = op["op"], op.get("args") or {}
    vo = _vo(ctx.owner)
    targets = [cards[t] for t in op["targets"]]
    card = targets[0] if targets else None

    if name in ("move", "subfolder"):
        folder = _clean_folder(_arg(args, "folder", 200))
        if not folder:
            raise _Skip("no folder named")
        if name == "subfolder":
            current = wi._parent(_page_path(ctx.owner, card["item_id"]) or card.get("path") or "")
            if "/" not in folder and current:
                folder = f"{current}/{folder}"
            elif current and not folder.casefold().startswith(current.casefold() + "/"):
                raise _Skip("a subfolder goes inside the item's folder")
        return await ctx.write(n, _vault_move, ctx, card, op, n, folder=folder, title=None)
    if name == "rename":
        title = _arg(args, "title", 200)
        if not title:
            raise _Skip("no new title")
        return await ctx.write(n, _vault_move, ctx, card, op, n, folder=None, title=title)
    if name == "tag":
        page = _trusted_page(await asyncio.to_thread(_read_page, ctx, card), name)
        add, remove = _clean_tags(args.get("add")), set(_clean_tags(args.get("remove")))
        cur = wi._tag_list((page.get("fm") or {}).get("tags"))
        new = [t for t in cur if t not in remove] + [t for t in add if t not in cur]
        if new == cur:
            raise _Skip("tags unchanged")
        return await ctx.write(n, _vault_props, ctx, card, op, n, {"tags": new}, "tagged",
                                  ", ".join(cur), ", ".join(new))
    if name == "entity_link":
        ent = _entity(ctx.owner, _arg(args, "entity", C.ENTITY_NAME_MAX_CHARS))
        return await ctx.write(n, _link_entity, ctx, card, op, n, ent)
    if name == "entity_create":
        return await ctx.write(n, _entity_create, ctx, card, op, n)

    call = ctx.wi_call()
    if name == "create":
        srcs = [cards[s] for s in args.get("sources") or [] if s in cards]
        pages = [await asyncio.to_thread(_read_page, ctx, s) for s in srcs]
        first, rest = pages[0], pages[1:]
        related = [{"id": p["id"], "path": p["path"], "title": p["title"], "summary": "", "trust": p["trust"]}
                   for p in rest]
        index = await asyncio.to_thread(wi._index, vo)
        folders = await asyncio.to_thread(wi._folders, vo)
        prop = await wi._propose_create(vo, first, related, index, folders, set(), ctx.now, call)
        if prop is None:
            raise _Skip("the model made no page")
        prop["hunks"][0]["id"] = f"o{n}.1"
        await ctx.review(n, prop["hunks"], kind="create", card=srcs[0],
                         page={"title": prop.get("title"), "trust": prop.get("trust")}, reason=op["reason"])
        got = await ctx.write(n, _wi_apply, ctx, prop, n)
        return _Done([_hr_item("created", Path(got["result"]["page"]).stem, after=got["result"]["page"],
                               kind="page")], [_vault_job(ctx.owner, got["job"])])
    page = await asyncio.to_thread(_read_page, ctx, card)
    if name != "link":
        _trusted_page(page, name)
    if name == "rewrite":
        hunks = await wi._propose_rewrite(vo, page, call)
        if not hunks:
            raise _Skip("the model changed nothing")
        prop = _prop(page, "rewrite", hunks, n)
        await ctx.review(n, prop["hunks"], kind="rewrite", card=card, page=page, reason=op["reason"])
        got = await ctx.write(n, _wi_apply, ctx, prop, n)
        return _Done([_hr_item("rewritten", page["title"], kind="page")], [_vault_job(ctx.owner, got["job"])])
    if name == "link":
        index = await asyncio.to_thread(wi._index, vo)
        if len(targets) > 1:
            related = []
            for other in targets[1:]:
                rel = await asyncio.to_thread(_page_path, ctx.owner, other["item_id"])
                if rel:
                    related.append({"id": other["item_id"], "path": rel, "title": Path(rel).stem,
                                    "summary": flat(other.get("summary"), 200), "trust": other.get("trust")})
        else:
            related = await asyncio.to_thread(wi._related, vo, page)
        hunks = await wi._propose_connect(vo, page, related, index, call)
        if not hunks:
            raise _Skip("no link fitted")
        prop = _prop(page, "connect", hunks, n)
        await ctx.review(n, prop["hunks"], kind="link", card=card, page=page, reason=op["reason"])
        got = await ctx.write(n, _wi_apply, ctx, prop, n)
        return _Done([_hr_item("linked", page["title"], after=", ".join(Path(r["path"]).stem for r in related)[:200],
                               kind="page")], [_vault_job(ctx.owner, got["job"])])
    if name == "merge":
        other_card = targets[1]
        other = _trusted_page(await asyncio.to_thread(_read_page, ctx, other_card), name)
        hunks = await wi._propose_merge(vo, page, other, call)
        if not hunks:
            raise _Skip("the pages are too long to merge in one call")
        prop = _prop(page, "merge", hunks, n, merge_with=other["path"], merge_hash=other["hash"],
                     merge_trust=other["trust"])
        await ctx.review(n, prop["hunks"], kind="merge", card=card, page=page, reason=op["reason"],
                         other={"title": other["title"], "body": other["body"]},
                         allow_lost=(Path(page["path"]).stem, Path(other["path"]).stem))
        got = await ctx.write(n, _wi_apply, ctx, prop, n)
        return _Done([_hr_item("merged", other["title"], before=other["path"], after=page["path"], kind="page")],
                     [_vault_job(ctx.owner, got["job"])])
    if name == "split":
        index = await asyncio.to_thread(wi._index, vo)
        folders = await asyncio.to_thread(wi._folders, vo)
        hunks = await wi._propose_split(vo, page, index, folders, call)
        if not hunks:
            raise _Skip("the page stays whole")
        prop = _prop(page, "split", hunks, n)
        await ctx.review(n, prop["hunks"], kind="split", card=card, page=page, reason=op["reason"])
        got = await ctx.write(n, _wi_apply, ctx, prop, n)
        parts = got["result"].get("parts") or []
        said = got["result"].get("summary") or ", ".join(Path(p).stem for p in parts)
        return _Done([_hr_item("split", page["title"], after=said[:200], kind="page")],
                     [_vault_job(ctx.owner, got["job"])])
    raise _Skip(f"{name} is not an op here")


def _entity(owner, name: Any) -> Dict[str, Any]:
    from src.entities import store as entity_store
    name = flat(name, C.ENTITY_NAME_MAX_CHARS)
    if not name:
        raise _Skip("no entity named")
    found = entity_store.find_by_name(owner or "", name)
    if not found:
        raise _Skip(f"no entity {name} (entity_create makes one)")
    return found[0]


def _item_text(owner, card: Dict[str, Any]) -> Tuple[str, str]:
    """(text, trust) of item now."""
    from src.organise import cards as oc
    path = card.get("path") or ""
    if card["area"] in ("notes", "wiki"):
        path = _page_path(owner, card["item_id"]) or ""
        if not path:
            raise _Skip("item gone")
    src = oc.Source(card["area"], card["item_id"], card.get("title") or "", path=path)
    try:
        oc.ADAPTERS[card["area"]].load(owner, src)
    except Exception:
        raise _Skip("item not read")
    trust = src.trust
    if card["area"] in ("notes", "wiki"):
        from src.vault import trust as vault_trust
        from src.vault import wiki_improve as wi
        try:
            trust = wi._trust(_vo(owner), wi._read(_vo(owner), path))
        except Exception:
            trust = vault_trust.UNKNOWN
    return src.text or "", trust


def _trusted_item(ctx: _Ctx, card: Dict[str, Any], name: str) -> None:
    """Item trust now (chats/documents; pages use ``_trusted_page``)."""
    _trusted_page({"trust": _item_text(ctx.owner, card)[1]}, name)


def _tag_column(row, args: Any, undo_op: str) -> Dict[str, Any]:
    """New tags on chat/document from ``args`` {add, remove}; {before, after, undo}. Not committed."""
    from src.documents import item_tags
    raw_old = row.tags
    cur = item_tags.load(raw_old)
    add = item_tags.clean((args or {}).get("add") if isinstance(args, dict) else None)
    remove = set(item_tags.clean((args or {}).get("remove") if isinstance(args, dict) else None))
    new = item_tags.clean([t for t in cur if t not in remove] + [t for t in add if t not in cur])
    if new == cur:
        raise _Skip("tags unchanged")
    row.tags = item_tags.dump(new)
    return {"before": ", ".join(cur) or "(none)", "after": ", ".join(new) or "(none)",
            "undo": {"op": undo_op, "id": row.id, "tags": raw_old, "now": row.tags}}


def _doc_tags(ctx: _Ctx, card: Dict[str, Any], op: Dict[str, Any]) -> _Done:
    from core.database import SessionLocal
    _trusted_item(ctx, card, "tag")
    with SessionLocal() as db:
        doc = _doc_row(db, ctx.owner, card["item_id"])
        step = _tag_column(doc, op.get("args"), "doc_tags")
        db.commit()
        return _Done([_hr_item("tagged", doc.title, before=step["before"], after=step["after"], kind="document")],
                     [step["undo"]])


def _names_in(text: str, names: Iterable[str]) -> bool:
    low = " ".join(str(text or "").split()).casefold()
    return any(n and re.search(r"(?<!\w)" + re.escape(" ".join(n.split()).casefold()) + r"(?!\w)", low)
               for n in names)


def _entity_create(ctx: _Ctx, card: Dict[str, Any], op: Dict[str, Any], n: int) -> _Done:
    """New entity linked to item (existing name/alias linked instead). Undo: unlink, then trash."""
    from src.entities import extraction as ex
    from src.entities import store as es
    from src.vault import history as vault_history, trust as vault_trust
    args = op.get("args") or {}
    raw = {"kind": _arg(args, "kind", 20).lower(), "name": _arg(args, "name", C.ENTITY_NAME_MAX_CHARS),
           "summary": _arg(args, "summary", C.ENTITY_EXTRACT_TEXT_CHARS),
           "aliases": [a for a in (args.get("aliases") if isinstance(args.get("aliases"), list) else [])
                       if isinstance(a, str)][:5]}
    items = ex.normalize_items([raw])
    if not items:
        raise _Skip(f"not a named entity of a known kind ({', '.join(C.ENTITY_KINDS)})")
    item = items[0]
    text, trust = _item_text(ctx.owner, card)
    _trusted_page({"trust": trust}, "entity_create")
    if not _names_in(text, [item["name"], *item["aliases"]]):
        raise _Skip(f"the item does not name {item['name']}")
    owner = es.norm_owner(ctx.owner)
    existing = ex._candidates(owner, item)
    if existing:
        ent = next((e for e in existing if e["kind"] == item["kind"]), existing[0])
        done = _link_entity(ctx, card, op, n, ent)
        done.items[0]["change"] = "entity linked (exists)"
        return done
    clean = not op.get("untrusted_in_view", True)
    with vault_history.actor("system", job=ctx.job(n) + "-entity", reason=f"organise: {flat(op['reason'], 160)}",
                             trust=vault_trust.AGENT if clean else vault_trust.AGENT_TAINTED):
        out = ex.store_items(owner, [item], source=f"organise:{card['id']}"[:80 - len(C.ENTITY_CLEAN_SOURCE_PREFIX)],
                             trusted=clean)
    created = out.get("created") or []
    if not created:
        raise _Skip("no entity made (a wiki page or an existing entity has that name)")
    ent = created[0]
    trash_step = {"op": "entity_trash", "owner": owner, "id": ent["id"],
                  "now": es.undo_fingerprint(owner, ent["id"])}
    try:
        done = _link_entity(ctx, card, op, n, ent)
    except Exception:
        from src.data import housekeeping_runs as hr
        hr._apply_step(ctx.owner, trash_step)
        raise
    try:
        ex.notify_new(ctx.owner, 1, "Organise")
    except Exception:
        logger.debug("organise: new entity not notified", exc_info=True)
    done.items.insert(0, _hr_item("entity created", ent.get("name") or item["name"], after=item["kind"],
                                  kind="entity"))
    done.undo.append(trash_step)
    return done


def _link_entity(ctx: _Ctx, card: Dict[str, Any], op: Dict[str, Any], n: int, ent: Dict[str, Any]) -> _Done:
    """Link item to ``ent``: pages via frontmatter, documents via entity link."""
    if card["area"] == "documents":
        return _entity_link(ctx.owner, ent, "document", card)
    page = _read_page(ctx, card)
    fm_ents = (page.get("fm") or {}).get("entities")
    cur = [str(e) for e in fm_ents if isinstance(e, (str, int))] if isinstance(fm_ents, list) else []
    if any(e.casefold() == ent["name"].casefold() for e in cur):
        raise _Skip("already linked")
    return _vault_props(ctx, card, op, n, {"entities": cur + [ent["name"]]}, "entity linked",
                        ", ".join(cur) or "(none)", ent["name"])


def _doc_row(db, owner, doc_id: str):
    from src.organise.cards import _doc_query
    from core.database import Document
    doc = _doc_query(db, owner).filter(Document.id == doc_id).first()
    if doc is None:
        raise _Skip("document gone")
    return doc


def _doc_folder_ids(db, owner, path: str, made: List[str]) -> str:
    """Folder id at ``path`` ("A/B"), created parents first."""
    from core.database import DocumentFolder
    from src.organise.cards import _doc_folder_paths
    from src.vault import store as vs
    segs = [s.strip() for s in path.split("/") if s.strip()]
    if not segs or len(segs) > C.WIKI_IMPROVE_FOLDER_DEPTH:
        raise _Skip("bad folder path")
    for s in segs:
        if vs.safe_filename(s) != s or len(s) > 120:
            raise _Skip(f"{s!r} is not a plain folder name")
    by_path = {p.casefold(): fid for fid, p in _doc_folder_paths(db, owner).items()}
    parent, cur = None, ""
    for s in segs:
        cur = f"{cur}/{s}" if cur else s
        fid = by_path.get(cur.casefold())
        if fid is None:
            fid = "fld-" + uuid.uuid4().hex[:12]
            db.add(DocumentFolder(id=fid, owner=owner or "", parent_id=parent, name=s, area="library"))
            db.flush()
            by_path[cur.casefold()] = fid
            made.append(fid)
        parent = fid
    return parent


def _doc_structure(ctx: _Ctx, card: Dict[str, Any], op: Dict[str, Any], n: int) -> _Done:
    from core.database import SessionLocal
    from src.organise.cards import _doc_folder_paths
    name, args = op["op"], op.get("args") or {}
    with SessionLocal() as db:
        doc = _doc_row(db, ctx.owner, card["item_id"])
        if name == "rename":
            title = _arg(args, "title", 200)
            if not title or title == doc.title:
                raise _Skip("no new title")
            old = doc.title
            doc.title = title
            db.commit()
            return _Done([_hr_item("renamed", old, before=old, after=title, kind="document")],
                         [{"op": "doc_title", "id": doc.id, "title": old, "now": title}])
        paths = _doc_folder_paths(db, ctx.owner)
        current = paths.get(doc.folder_id, "") if doc.folder_id else ""
        folder = "/".join(s.strip() for s in _arg(args, "folder", 200).split("/") if s.strip())
        if not folder:
            raise _Skip("no folder named")
        if name == "subfolder":
            if "/" not in folder and current:
                folder = f"{current}/{folder}"
            elif current and not folder.casefold().startswith(current.casefold() + "/"):
                raise _Skip("a subfolder goes inside the item's folder")
        if folder.casefold() == current.casefold():
            raise _Skip("already there")
        made: List[str] = []
        fid = _doc_folder_ids(db, ctx.owner, folder, made)
        old = doc.folder_id
        doc.folder_id = fid
        db.commit()
        undo = [{"op": "doc_folder", "id": doc.id, "folder_id": old, "now": fid}]
        undo += [{"op": "doc_folder_drop", "id": f} for f in reversed(made)]
        return _Done([_hr_item("moved", doc.title, before=current or "(no folder)", after=folder, kind="document")],
                     undo, [card["id"]])


def _doc_text(doc) -> str:
    lang = str(doc.language or "").strip().lower()
    if lang not in _TEXT_LANGS:
        raise _Skip(f"a {lang} document is not plain text")
    return doc.current_content or ""


def _doc_save(db, doc, content: str, summary: str) -> Dict[str, Any]:
    """New version with text; its undo step."""
    from datetime import datetime, timezone
    from core.database import DocumentVersion
    last = (db.query(DocumentVersion.source).filter(DocumentVersion.document_id == doc.id)
            .order_by(DocumentVersion.version_number.desc()).first())
    old = int(doc.version_count or 1)
    new = old + 1
    doc.current_content = content
    doc.version_count = new
    doc.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.add(DocumentVersion(id=str(uuid.uuid4()), document_id=doc.id, version_number=new, content=content,
                           summary=summary[:200], source=(last[0] if last else None) or "ai"))
    return {"op": "doc_revert", "id": doc.id, "version": old, "now": new}


def _page_dict(doc, content: str, trust: str) -> Dict[str, Any]:
    from src.organise.cards import content_hash
    return {"path": "", "id": doc.id, "hash": content_hash(content), "fm": {}, "body": content,
            "title": doc.title or "Untitled", "mtime": 0, "trust": trust}


async def _exec_doc(ctx: _Ctx, op: Dict[str, Any], cards: Dict[str, Dict[str, Any]], n: int) -> _Done:
    from core.database import SessionLocal
    from src.vault import wiki_improve as wi
    from src.documents.wiki import doc_trust
    name, args = op["op"], op.get("args") or {}
    targets = [cards[t] for t in op["targets"]]
    card = targets[0]
    if name in ("move", "subfolder", "rename"):
        return await ctx.write(n, _doc_structure, ctx, card, op, n)
    if name == "tag":
        return await ctx.write(n, _doc_tags, ctx, card, op)
    if name == "entity_create":
        return await ctx.write(n, _entity_create, ctx, card, op, n)
    if name == "entity_link":
        ent = _entity(ctx.owner, _arg(args, "entity", C.ENTITY_NAME_MAX_CHARS))
        return await ctx.write(n, _entity_link, ctx.owner, ent, "document", card)
    db = SessionLocal()
    try:
        doc = _doc_row(db, ctx.owner, card["item_id"])
        text = _doc_text(doc)
        page = _page_dict(doc, text, doc_trust(db, doc))
        if name != "link":
            _trusted_page(page, name)
        if name == "merge":
            other_doc = _doc_row(db, ctx.owner, targets[1]["item_id"])
            other = _trusted_page(_page_dict(other_doc, _doc_text(other_doc), doc_trust(db, other_doc)), name)
    finally:
        db.close()
    call = ctx.wi_call()
    if name == "split":
        from src.organise import doc_split as ods
        with SessionLocal() as db:
            taken = ods.taken_titles(db, ctx.owner)
        h = await ods.propose(ctx.owner, page, taken, call)
        if h is None:
            raise _Skip("the document stays whole")
        h["id"] = f"o{n}.1"
        await ctx.review(n, [h], kind="split", card=card, page=page, reason=op["reason"])
        if h.get("verdict") == "reject":
            raise _Skip(h.get("verdict_reason") or "the split failed the check")
        return await ctx.write(n, ods.apply, ctx, card, page["hash"], h, n, op["reason"])
    if name == "rewrite":
        hunks = [{**h, "id": f"o{n}.{k}"} for k, h in enumerate(await wi._propose_rewrite(_vo(ctx.owner), page, call), 1)]
        await ctx.review(n, hunks, kind="rewrite", card=card, page=page, reason=op["reason"])
        new, used = wi._splice(text, [h for h in hunks if h.get("verdict") != "reject"])
        if not used or new == text:
            why = next((h.get("verdict_reason") for h in hunks if h.get("verdict_reason")), "")
            raise _Skip(why or "nothing passed the check")
        change, label = "rewritten", page["title"]
    elif name == "link":
        lines = []
        for other_card in targets[1:]:
            rel = await asyncio.to_thread(_page_path, ctx.owner, other_card["item_id"])
            if rel and f"[[{Path(rel).stem}]]" not in text:
                lines.append(f"- [[{Path(rel).stem}]]\n")
        if not lines:
            raise _Skip("no new link")
        h = {**wi._see_also_hunk(text, "".join(lines), op["reason"]), "id": f"o{n}.1"}
        await ctx.review(n, [h], kind="link", card=card, page=page, reason=op["reason"])
        if h.get("verdict") == "reject":
            raise _Skip(h.get("verdict_reason") or "no new link")
        new, used = wi._splice(text, [h])
        if not used:
            raise _Skip("no new link")
        change, label = "linked", page["title"]
    elif name == "merge":
        hunks = await wi._propose_merge(_vo(ctx.owner), page, other, call)
        for k, h in enumerate(hunks, 1):
            h["id"] = f"o{n}.{k}"
        await ctx.review(n, hunks, kind="merge", card=card, page=page, reason=op["reason"],
                         other={"title": other["title"], "body": other["body"]},
                         allow_lost=(page["title"], other["title"]))
        if not hunks or hunks[0].get("verdict") == "reject":
            raise _Skip((hunks[0].get("verdict_reason") if hunks else "") or "the documents are too long to merge")
        new, change, label = hunks[0]["after"], "merged", other["title"]
    else:
        raise _Skip(f"{name} is not an op for documents")
    return await ctx.write(n, _doc_write, ctx, card, page["hash"], new, change, label, op,
                              targets[1] if name == "merge" else None, other["hash"] if name == "merge" else "")


def _doc_write(ctx: _Ctx, card, base: str, new: str, change: str, label: str, op, merged_card,
               merged_base: str = "") -> _Done:
    from core.database import SessionLocal
    from src.data import trash
    from src.organise.cards import content_hash
    with SessionLocal() as db:
        doc = _doc_row(db, ctx.owner, card["item_id"])
        if content_hash(doc.current_content or "") != base:
            raise _Skip("the document changed since the proposal")
        if merged_card is not None and content_hash(
                _doc_row(db, ctx.owner, merged_card["item_id"]).current_content or "") != merged_base:
            raise _Skip("the merged document changed since the proposal")
        step = _doc_save(db, doc, new, f"Organise: {change}")
        db.commit()
        title = doc.title
    undo = [step]
    if merged_card is not None:
        try:
            trash.trash(ctx.owner or None, "documents", merged_card["item_id"])
            undo.insert(0, {"op": "trash_restore", "source": "documents", "id": merged_card["item_id"]})
        except Exception as exc:
            logger.warning("organise: merged document not trashed: %s", exc)
    return _Done([_hr_item(change, label, after=title if merged_card is not None else None, kind="document")], undo)


def _entity_link(owner, ent: Dict[str, Any], target_type: str, card: Dict[str, Any]) -> _Done:
    from core.database import EntityLink, SessionLocal
    from src.entities import store as entity_store
    with SessionLocal() as db:
        if db.query(EntityLink.id).filter(EntityLink.entity_id == ent["id"], EntityLink.target_type == target_type,
                                          EntityLink.target_id == card["item_id"]).first():
            raise _Skip("already linked")
    try:
        got = entity_store.link(owner or "", ent["id"], target_type, card["item_id"], note="organise")
    except entity_store.EntityError as exc:
        raise _Skip(str(exc))
    return _Done([_hr_item("entity linked", card.get("title") or card["item_id"], after=ent["name"],
                           kind=target_type)], [{"op": "entity_unlink", "id": got["id"]}])


def _exec_chat(ctx: _Ctx, op: Dict[str, Any], cards: Dict[str, Dict[str, Any]], n: int) -> _Done:
    from core.database import ProjectChat, Session, SessionLocal, utcnow_naive
    from src.data import trash
    name, args = op["op"], op.get("args") or {}
    card = cards[op["targets"][0]]
    with SessionLocal() as db:
        row = db.query(Session).filter(Session.id == card["item_id"]).first()
        if row is None or (ctx.owner and row.owner != ctx.owner) or row.trashed_at is not None:
            raise _Skip("chat gone")
        if name == "move":
            folder = _arg(args, "folder", 80)
            raw_old = row.folder
            old = (raw_old or "").strip()
            if not folder or folder == old:
                raise _Skip("already there")
            if folder == C.AUTOMATIONS_CHAT_FOLDER:
                raise _Skip("the Automations folder holds automation chats only")
            row.folder = folder
            row.updated_at = utcnow_naive()
            db.commit()
            mem = trash._mem_session(row.id)
            if mem is not None:
                mem.folder = folder
            return _Done([_hr_item("moved", row.name, before=old or "(no folder)", after=folder, kind="chat")],
                         [{"op": "chat_folder", "id": row.id, "folder": raw_old, "now": folder}], [card["id"]])
        if name == "rename":
            title = _arg(args, "title", 120)
            if not title or title == row.name:
                raise _Skip("no new title")
            old = row.name
            row.name = title
            db.commit()
            mem = trash._mem_session(row.id)
            if mem is not None:
                mem.name = title
            return _Done([_hr_item("renamed", old, before=old, after=title, kind="chat")],
                         [{"op": "chat_name", "id": row.id, "name": old, "now": title}])
        if name == "tag":
            _trusted_item(ctx, card, name)
            step = _tag_column(row, args, "chat_tags")
            db.commit()
            return _Done([_hr_item("tagged", row.name, before=step["before"], after=step["after"], kind="chat")],
                         [step["undo"]])
        if row.is_important:
            raise _Skip("a pinned chat stays")
        if db.query(ProjectChat.session_id).filter(ProjectChat.session_id == row.id).first():
            raise _Skip("a project chat stays")
        from src.organise.cards import _epoch
        last = _epoch(row.last_message_at or row.created_at)
        if last > ctx.now - C.ORGANISE_HARVEST_IDLE_DAYS * 86400:
            raise _Skip(f"a chat used in the last {C.ORGANISE_HARVEST_IDLE_DAYS} days stays")
        if name == "archive":
            if row.archived:
                raise _Skip("archived already")
            from src.data import lifecycle
            lifecycle.archive_chat(None, row.id, by="organise", db=db)
            return _Done([_hr_item("archived", row.name, kind="chat")],
                         [{"op": "chat_archived", "id": row.id, "archived": False, "now": True}])
        sid, label = row.id, row.name
    if name == "trash":
        try:
            trash.trash(ctx.owner or None, "chats", sid)
        except Exception as exc:
            raise _Skip(str(exc))
        return _Done([_hr_item("trashed", label, kind="chat")], [{"op": "trash_restore", "source": "chats", "id": sid}])
    raise _Skip(f"{name} is not an op for chats")


async def _execute(ctx: _Ctx, op: Dict[str, Any], cards: Dict[str, Dict[str, Any]], n: int) -> _Done:
    area = area_of(op, cards)
    by: List[int] = []
    for t in op["targets"]:
        cur = await asyncio.to_thread(current_hash, ctx.owner, cards[t])
        if cur is None:
            raise _Skip("item gone")
        mine = ctx.own.get(t)
        if mine is not None:
            await asyncio.to_thread(_refresh_card, ctx.owner, cards[t])
        if cur != (op.get("base_hash") or {}).get(t):
            if mine is None or mine[0] != cur:
                raise _Skip("item changed since its card")
            by.append(mine[1])
    if by:
        op["re_resolved"] = sorted(set(by))
        why = await asyncio.to_thread(_conflict, ctx, op, cards)
        if why:
            raise _Skip(f"after op {', '.join(str(b) for b in op['re_resolved'])}: {why}")
    if area == "chats":
        return await ctx.write(n, _exec_chat, ctx, op, cards, n)
    if area == "documents":
        return await _exec_doc(ctx, op, cards, n)
    return await _exec_vault(ctx, op, cards, n)


def _refresh_card(owner, card: Dict[str, Any]) -> None:
    """card's current path / title / folder after earlier ops."""
    try:
        if card["area"] in ("notes", "wiki"):
            rel = _page_path(owner, card["item_id"])
            if rel:
                card["path"] = rel
                if card["area"] == "wiki":
                    card["title"] = Path(rel).stem
                    card["folder"] = rel.rsplit("/", 1)[0] if "/" in rel else ""
        elif card["area"] == "documents":
            from core.database import SessionLocal
            with SessionLocal() as db:
                card["title"] = _doc_row(db, owner, card["item_id"]).title or card.get("title")
        elif card["area"] == "chats":
            from core.database import Session, SessionLocal
            with SessionLocal() as db:
                row = db.query(Session.name).filter(Session.id == card["item_id"]).first()
                if row is not None and row[0]:
                    card["title"] = row[0]
    except _Skip:
        pass
    except Exception:
        logger.debug("organise: card not refreshed", exc_info=True)


def _conflict(ctx: _Ctx, op: Dict[str, Any], cards: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """Why op on item changed earlier this run is meaningless (None = apply)."""
    name, args = op["op"], op.get("args") or {}
    card = cards[op["targets"][0]]
    if name in ("entity_link", "entity_create"):
        ent = _arg(args, "entity" if name == "entity_link" else "name", C.ENTITY_NAME_MAX_CHARS)
        text, _trust = _item_text(ctx.owner, card)
        if ent and not _names_in(text, [ent]):
            return f"the item no longer names {ent}"
    if name == "link" and len(op["targets"]) > 1:
        text, _trust = _item_text(ctx.owner, card)
        stems = [Path(p).stem for p in (_page_path(ctx.owner, cards[t]["item_id"]) for t in op["targets"][1:]) if p]
        if not stems:
            return "its link targets are gone"
        low = text.casefold()
        if all(f"[[{s.casefold()}" in low for s in stems):
            return "already linked"
    return None


def _note_writes(ctx: _Ctx, done: _Done, cards: Dict[str, Dict[str, Any]], n: int,
                 targets: Iterable[str]) -> None:
    """Items op ``n`` wrote and hash after, for re-resolve."""
    ids = set(t for t in targets if t in cards)
    by_page = {c["item_id"]: cid for cid, c in cards.items() if c["area"] in ("notes", "wiki")}
    for step in done.undo:
        if step.get("op") == "vault_job" and step.get("job"):
            try:
                from src.vault import history as vault_history
                for page in vault_history.job_changes(_vo(ctx.owner), step["job"], internal=True):
                    if page.get("id") in by_page:
                        ids.add(by_page[page["id"]])
            except Exception:
                logger.debug("organise: job pages not read", exc_info=True)
        elif step.get("op") == "doc_revert" and f"documents:{step.get('id')}" in cards:
            ids.add(f"documents:{step.get('id')}")
    for cid in ids:
        h = current_hash(ctx.owner, cards[cid])
        if h:
            ctx.own[cid] = (h, n)


def _job_wrote(owner, job: str) -> bool:
    try:
        from src.vault import history as vault_history
        return bool(vault_history.job_changes(_vo(owner), job, internal=True))
    except Exception:
        return False


def _op_items(op: Dict[str, Any]) -> set:
    """Items an op is about, sources of a new page included."""
    return {*op["targets"], *((op.get("args") or {}).get("sources") or () if op["op"] == "create" else ())}


async def _apply(ctx: _Ctx, ops: List[Dict[str, Any]], cards: Dict[str, Dict[str, Any]],
                 state: Dict[str, Any]) -> Dict[str, int]:
    rec = ctx.record
    stats = {"applied": 0, "skipped": 0, "failed": 0, "re_resolved": 0}
    rec["undo"] = list(rec.get("undo") or [])
    for n, op in enumerate(ops, 1):
        title = ", ".join(flat(cards[t].get("title"), 60) for t in op["targets"] if t in cards) or op["op"]
        ctx.say(f"apply {n}/{len(ops)}: {op['op']} {title}")
        entry = {"n": n, "op": op["op"], "targets": list(op["targets"]), "args": op.get("args") or {},
                 "reason": op.get("reason") or "", "proposed_by": list(op.get("proposed_by") or []),
                 "trust": op.get("trust") or "untrusted", "step": op.get("step") or "", "titles": title}
        try:
            done = await _execute(ctx, op, cards, n)
        except asyncio.CancelledError:
            late = ctx.late.pop(n, None)
            done = late if isinstance(late, _Done) else _Done()
            steps = list(done.undo)
            job = ctx.job(n)
            if not any(s.get("op") == "vault_job" and s.get("job") == job for s in steps) and (
                    area_of(op, cards) not in ("chats", "documents") or _job_wrote(ctx.owner, job)):
                steps.insert(0, _vault_job(ctx.owner, job))
            if steps:
                for step in steps:
                    step["organise_op"] = n
                for it in done.items:
                    it["op"] = n
                rec["undo"][:0] = steps
                rec.setdefault("items", []).extend(done.items)
                rec.setdefault("ops", []).append({**entry, "steps": len(steps), "interrupted": True})
            raise
        except _Skip as exc:
            stats["skipped"] += 1
            if isinstance(exc, _Later) or ctx.budget.past():
                ctx.unsettled |= _op_items(op)
                ctx.late_items |= _op_items(op)
            if len(rec.setdefault("skipped", [])) < C.HOUSEKEEPING_RECORD_ITEMS:
                rec["skipped"].append({**{k: entry[k] for k in ("op", "targets", "titles")},
                                       "why": flat(exc, 200),
                                       **({"review": ctx.reviews.pop(n)} if n in ctx.reviews else {})})
            ctx.reviews.pop(n, None)
            continue
        except Exception as exc:
            logger.warning("organise: op %s failed", op["op"], exc_info=True)
            stats["failed"] += 1
            ctx.unsettled |= _op_items(op)
            ctx.reviews.pop(n, None)
            ctx.errors.append(f"{op['op']} {title}: {type(exc).__name__}: {flat(exc, 120)}")
            if _job_wrote(ctx.owner, ctx.job(n)):
                rec["undo"][:0] = [{**_vault_job(ctx.owner, ctx.job(n)), "organise_op": n}]
            continue
        stats["applied"] += 1
        if op.get("re_resolved"):
            entry["re_resolved"] = list(op["re_resolved"])
            stats["re_resolved"] += 1
        try:
            await asyncio.to_thread(_note_writes, ctx, done, cards, n, op["targets"])
        except Exception:
            logger.debug("organise: op writes not noted", exc_info=True)
        for step in done.undo:
            step["organise_op"] = n
        for it in done.items:
            it["op"] = n
        entry["steps"] = len(done.undo)
        if n in ctx.reviews:
            entry["review"] = ctx.reviews.pop(n)
        rec.setdefault("ops", []).append(entry)
        rec.setdefault("items", []).extend(done.items)
        rec["undo"][:0] = done.undo
        for cid in done.moved:
            state["moved"][cid] = ctx.now
    return stats


def area_of(op: Dict[str, Any], cards: Dict[str, Dict[str, Any]]) -> str:
    """Area an op writes in (``create`` = new wiki page)."""
    if op["op"] == "create":
        return "wiki"
    card = cards.get((op.get("targets") or [""])[0]) or {}
    return card.get("area") or "wiki"


INDEX_START = "<!-- organise:index -->"
INDEX_END = "<!-- /organise:index -->"
_INDEX_RX = re.compile(re.escape(INDEX_START) + r"[\s\S]*?" + re.escape(INDEX_END) + r"\n?")


def _first_sentence(text: str) -> str:
    text = flat(text)
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    return flat(m.group(1) if m else text, C.ORGANISE_INDEX_SUMMARY_CHARS)


def index_block(pages: List[Dict[str, Any]], subfolders: List[Tuple[str, int, bool]], index=None) -> str:
    """Generated index block. Untrusted pages counted, never quoted."""
    from src.vault import trust as vault_trust
    from src.vault import wiki_improve as wi
    lines = [INDEX_START, "## Contents", ""]
    for folder, count, noted in sorted(subfolders, key=lambda t: t[0].casefold()):
        name = folder.rsplit("/", 1)[-1]
        lines.append(f"- [[{folder}/{name}|{name}/]] ({count})" if noted else f"- {name}/ ({count})")
    trusted = [p for p in pages if vault_trust.is_trusted(p.get("trust"))]
    hidden = len(pages) - len(trusted)
    for p in sorted(trusted, key=lambda p: p["title"].casefold())[:C.ORGANISE_INDEX_ITEMS]:
        link = wi._link_text(index, p["path"]) if index is not None else p["title"]
        summary = _first_sentence(p.get("summary") or "")
        lines.append(f"- [[{link}]]" + (f": {summary}" if summary else ""))
    if hidden:
        lines.append(f"- {hidden} page{'' if hidden == 1 else 's'} from outside sources (open the folder)")
    lines.append(INDEX_END)
    return "\n".join(lines) + "\n"


def _write_indexes(ctx: _Ctx, cards: Dict[str, Dict[str, Any]]) -> int:
    from core.database import VaultPage
    from src.vault import (
        editor as vault_editor, history as vault_history, structure as vault_structure, trust as vault_trust,
    )
    from src.vault import store as vs
    from src.vault import wiki_improve as wi
    from src.organise.cards import _vault_skip
    vo = _vo(ctx.owner)
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, vo).all()
        pages = [(p.id, p.path or "", loads_or(p.frontmatter, {})) for p in rows]
    finally:
        sess.close()
    by_card = {c["item_id"]: c for c in cards.values() if c["area"] == "wiki"}
    from src.organise import cards as oc
    for c in oc.cards(ctx.owner, "wiki"):
        by_card.setdefault(c["item_id"], c)
    paths = {rel for _i, rel, _fm in pages}
    from src.vault import page_types
    # A folder's own page typed otherwise (set_props type=note) = no folder note there
    opted = {rel.casefold() for _i, rel, fm in pages if page_types.slot(rel) and not page_types.is_folder_note(rel, fm)}
    folders: Dict[str, List[Dict[str, Any]]] = {}
    for pid, rel, fm in pages:
        if "/" not in rel or _vault_skip(rel, fm) or wi._in_folder(rel, C.VAULT_DAILY_FOLDER):
            continue
        folder = rel.rsplit("/", 1)[0]
        if page_types.is_folder_note(rel, fm):
            continue
        if any(wi._casefold_in(folder, c) for c in wi._closed_folders()):
            continue
        if wi._in_folder(rel, C.VAULT_INBOX_FOLDER):
            continue
        card = by_card.get(pid) or {}
        folders.setdefault(folder, []).append({"path": rel, "title": Path(rel).stem, "summary": card.get("summary") or "",
                                               "trust": card.get("trust") or vault_trust.UNKNOWN})
    for folder in list(folders):
        parts = folder.split("/")
        for i in range(1, len(parts)):
            folders.setdefault("/".join(parts[:i]), [])
    count = {f: len(ps) for f, ps in folders.items()}
    total = dict(count)
    for f in sorted(folders, key=lambda f: -f.count("/")):
        parent = f.rsplit("/", 1)[0] if "/" in f else None
        if parent is not None and parent in total:
            total[parent] += total[f]
    wanted = {f for f in folders if (total[f] >= C.ORGANISE_INDEX_MIN_PAGES or vault_structure.note_rel(f) in paths)
              and vault_structure.note_rel(f).casefold() not in opted}
    if ctx.scope:
        ids = {c["item_id"] for c in cards.values() if c["area"] == "wiki"}
        held = {rel.rsplit("/", 1)[0] for pid, rel, _fm in pages if pid in ids and "/" in rel}
        wanted = {f for f in wanted if f in held or _in_scope({"id": "", "folder": f}, ctx.scope)}
    index = wi._index(vo)
    root = vs.owner_root(vo)
    job = ctx.job("index")
    wrote = 0
    for f in sorted(wanted, key=lambda f: -f.count("/")):
        subs = [(s, total[s], s in wanted or (vault_structure.note_rel(s) in paths
                                               and vault_structure.note_rel(s).casefold() not in opted))
                for s in folders if s.rsplit("/", 1)[0] == f and "/" in s]
        block = index_block(folders[f], subs, index)
        rel = vault_structure.note_rel(f)
        try:
            if wi.folder_problem(vo, f):
                continue
            path = vs.confine(root, rel)
            if path.is_file():
                data = path.read_bytes()
                fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
                new = _INDEX_RX.sub(block, body, count=1) if INDEX_START in body else \
                    (body.rstrip("\n") + "\n\n" + block if body.strip() else block)
                if new == body:
                    continue
                level = vault_trust.page_level(vo, str(vs.parse_frontmatter(fm_text).get("id") or ""), vs._hash(data))
                with vault_history.actor("system", job=job, reason="organise index", trust=level):
                    vault_editor.save_page(vo, rel, body=new, base_hash=vs._hash(data))
                change = "indexed"
            else:
                name = f.rsplit("/", 1)[-1]
                with vault_history.actor("system", job=job, reason="organise index", trust=vault_trust.APP):
                    vault_editor.create_page(vo, f, name, f"# {name}\n\n" + block,
                                             {"type": vault_structure.NOTE_TYPE})
                change = "index made"
        except Exception as exc:
            logger.warning("organise: index of %s not written: %s", f, exc)
            ctx.errors.append(f"index {f}: {type(exc).__name__}")
            continue
        wrote += 1
        ctx.record.setdefault("items", []).append(_hr_item(change, f, kind="folder"))
    if wrote:
        ctx.record["undo"] = [_vault_job(ctx.owner, job)] + list(ctx.record.get("undo") or [])
    return wrote


async def run(area: Optional[str] = None, owner=None, scope: Any = None, lead_persona: Any = None,
              record: Optional[Dict[str, Any]] = None, *, model_call=None, synth_call=None, embedder: Any = _DEFAULT,
              preset_manager=None, progress: Optional[Callable[[str], None]] = None, now: Optional[float] = None,
              seed: Optional[int] = None, budget=None, review: bool = True) -> Dict[str, Any]:
    """One Organise run. ``scope``: None, {"folder": "A/B"} or {"ids": [...]}. Returns run summary dict."""
    from src.organise import perspectives as op
    if area is not None and area not in AREAS:
        raise OrganiseRunError(f"unknown area {area!r}; one of {', '.join(AREAS)}")
    key = _okey(owner)
    if key in _RUNNING:
        raise OrganiseRunError("An Organise run is already going for this account.")
    _RUNNING.add(key)
    rec = record if record is not None else {}
    budget = budget if budget is not None else op.new_budget()
    try:
        with run_steps.stage(f"Organise {area or 'all areas'}") as counts:
            seen = _regression_mark(rec)
            out = await _run(area, owner, scope, lead_persona, rec, model_call=model_call, synth_call=synth_call,
                             embedder=embedder, preset_manager=preset_manager, progress=progress, now=now,
                             seed=seed, budget=budget, review=review)
            await _regression_guard(owner, rec, out, seen, model_call)
            counts.update({k: out.get(k) for k in ("clusters", "proposed", "applied", "skipped", "dropped",
                                                    "failed", "indexed")})
            for e in out.get("errors") or []:
                run_steps.error(e)
        if area is None and scope is None:
            with run_steps.stage("Memory re-check", errors=out.setdefault("errors", [])) as counts:
                await _memory_review(owner, rec, out, lead_persona=lead_persona, preset_manager=preset_manager,
                                     model_call=model_call, synth_call=synth_call, budget=budget, seed=seed,
                                     now=now, progress=progress)
                counts.update(_numbers(out.get("memories")))
            with run_steps.stage("Lift", errors=out.setdefault("errors", [])) as counts:
                await _lift(owner, rec, out, model_call=model_call, budget=budget, now=now, progress=progress)
                counts.update(_numbers(out.get("lifted"), skip=("tokens",)))
        from src.organise import rules_trim
        if rules_trim.covers(owner, area, scope):
            with run_steps.stage("Rules trim", errors=out.setdefault("errors", [])) as counts:
                got = await rules_trim.run_step(owner, rec, model_call=model_call, budget=budget, now=now)
                out["rules_trim"] = got["trim"]
                out["tokens"] = int(out.get("tokens") or 0) + got["tokens"]
                out["errors"].extend(got["errors"])
                counts["trim"] = got["trim"]
                line = rules_trim.summary(got)
                if line:
                    out["summary"] = (out.get("summary") or "").rstrip(".") + f"; {line}."
        if area in (None, "wiki") and scope is None:
            with run_steps.stage("Page re-check", errors=out.setdefault("errors", [])) as counts:
                seen = _regression_mark(rec)
                await _page_review(owner, rec, out, lead_persona=lead_persona, preset_manager=preset_manager,
                                   model_call=model_call, synth_call=synth_call, budget=budget, seed=seed, now=now,
                                   progress=progress)
                await _regression_guard(owner, rec, out, seen, model_call)
                counts.update(_numbers(out.get("pages_rechecked")))
            with run_steps.stage("Timeline from pages", errors=out.setdefault("errors", [])) as counts:
                await _timeline_pages(owner, rec, out, model_call=model_call, budget=budget, progress=progress)
                counts.update(_numbers(out.get("timeline")))
        if area in (None, "wiki"):
            with run_steps.stage("Consolidate", errors=out.setdefault("errors", [])) as counts:
                seen = _regression_mark(rec)
                await _consolidate(owner, rec, out, scope=scope, budget=budget, now=now, progress=progress)
                await _regression_guard(owner, rec, out, seen, model_call)
                counts.update(_numbers(out.get("consolidated")))
            if scope is None or (isinstance(scope, dict) and scope.get("folder")):
                with run_steps.stage("Fix links", errors=out.setdefault("errors", [])) as counts:
                    _fix_links(owner, rec, out, scope=scope)
                    counts.update({"links": (out.get("links_fixed") or {}).get("links") or 0})
        return out
    finally:
        _RUNNING.discard(key)


def _regression_mark(rec: Dict[str, Any]) -> List[int]:
    from src.vault import regression
    return regression.mark(rec)


async def _regression_guard(owner, rec: Dict[str, Any], out: Dict[str, Any], seen: List[int], model_call) -> None:
    """The pass's rewrites checked for lost facts / links (src/vault/regression.py); a loss is reverted and logged
    on the run. Never raises."""
    from src.vault import regression
    if rec.get("undone"):
        return
    try:
        from src.organise import cards as oc
        call = model_call or oc.utility_call(owner)
    except Exception:
        call = None
    from src.data import housekeeping_runs as hr
    got = await regression.guard(rec, regression.new_steps(rec, seen), undo_step=hr._undo_step,
                                 judge=regression.model_judge(call) if call is not None else None)
    regression.note(out, got)


def _numbers(got: Any, skip: Iterable[str] = ("tokens",)) -> Dict[str, int]:
    """A sub-run's non-zero numbers as stage counts."""
    if not isinstance(got, dict):
        return {}
    return {k: v for k, v in got.items() if k not in skip and isinstance(v, int) and not isinstance(v, bool) and v}


async def _consolidate(owner, rec: Dict[str, Any], out: Dict[str, Any], *, scope, budget, now, progress) -> None:
    """Consolidation step (src/organise/consolidate.py), unless the run was undone."""
    from src.organise import consolidate as ocons
    out["consolidated"] = None
    if rec.get("undone"):
        return
    if progress is not None:
        try:
            progress("Consolidating near-duplicate pages")
        except Exception:
            logger.debug("organise progress not shown", exc_info=True)
    try:
        got = await ocons.run(owner, rec, scope=scope if isinstance(scope, dict) else None, budget=budget, now=now)
    except Exception as exc:
        logger.warning("organise: consolidation failed", exc_info=True)
        out.setdefault("errors", []).append(f"consolidation: {exc}")
        return
    out["consolidated"] = got
    out["tokens"] = int(out.get("tokens") or 0) + int(got.get("tokens") or 0)
    out.setdefault("errors", []).extend(got.get("errors") or [])
    line = ocons.summary(got)
    if line:
        out["summary"] = (out.get("summary") or "").rstrip(".") + f"; {line}."
    stats = rec.setdefault("organise", {})
    stats["consolidated"] = {k: got.get(k) for k in ("merged", "pages", "apart", "kept", "skipped")}
    stats["tokens"] = out["tokens"]


def _fix_links(owner, rec: Dict[str, Any], out: Dict[str, Any], *, scope) -> None:
    """Broken links with one sure target repointed (vault knowledge.auto_retarget, its own undo run), unless the
    run was undone. Never raises."""
    from src.vault import knowledge as vault_knowledge
    out["links_fixed"] = None
    if rec.get("undone"):
        return
    folder = str(scope.get("folder") or "") if isinstance(scope, dict) else ""
    try:
        got = vault_knowledge.auto_retarget(owner, folder)
    except Exception as exc:
        logger.warning("organise: link fixes failed", exc_info=True)
        out.setdefault("errors", []).append(f"links: {exc}")
        return
    out["links_fixed"] = got
    if got.get("links"):
        out["summary"] = ((out.get("summary") or "").rstrip(".")
                          + f"; repointed {got['links']} broken link(s) in {len(got['pages'])} page(s)"
                          + " (one Undo in Activity).")
        rec.setdefault("organise", {})["links_fixed"] = {"links": got["links"], "pages": len(got["pages"]),
                                                         "run_id": got["run_id"]}


async def _memory_review(owner, rec: Dict[str, Any], out: Dict[str, Any], *, progress, **kw) -> None:
    """re-check due memories after run, unless jury undid it."""
    from src.organise import memory_review as omr
    out["memories"] = None
    if rec.get("undone"):
        return
    def say(text: str) -> None:
        if progress is not None:
            try:
                progress(text)
            except Exception:
                logger.debug("organise progress not shown", exc_info=True)
    try:
        got = await omr.run(owner, rec, progress=say, **kw)
    except Exception as exc:
        logger.warning("organise: memory re-check failed", exc_info=True)
        out.setdefault("errors", []).append(f"memories: {exc}")
        return
    out["memories"] = got
    out["tokens"] = int(out.get("tokens") or 0) + int(got.get("tokens") or 0)
    out.setdefault("errors", []).extend(got.get("errors") or [])
    line = omr.summary(got)
    if line:
        out["summary"] = (out.get("summary") or "").rstrip(".") + f"; {line}."
    stats = rec.setdefault("organise", {})
    stats["memories"] = {k: got.get(k) for k in ("due", "kept", "rewritten", "deleted", "skipped", "untrusted")}
    stats["tokens"] = out["tokens"]


async def _lift(owner, rec: Dict[str, Any], out: Dict[str, Any], *, progress, **kw) -> None:
    """Lift rules / skill drafts / pages from what repeats (src/organise/lift.py), unless undone."""
    from src.organise import lift as organise_lift
    out["lifted"] = None
    if rec.get("undone"):
        return
    def say(text: str) -> None:
        if progress is not None:
            try:
                progress(text)
            except Exception:
                logger.debug("organise progress not shown", exc_info=True)
    try:
        got = await organise_lift.run(owner, rec, progress=say, **kw)
    except Exception as exc:
        logger.warning("organise: lift failed", exc_info=True)
        out.setdefault("errors", []).append(f"lift: {exc}")
        return
    out["lifted"] = got
    out["tokens"] = int(out.get("tokens") or 0) + int(got.get("tokens") or 0)
    out.setdefault("errors", []).extend(got.get("errors") or [])
    line = organise_lift.summary(got)
    if line:
        out["summary"] = (out.get("summary") or "").rstrip(".") + f"; {line}."
    stats = rec.setdefault("organise", {})
    stats["lifted"] = {k: got.get(k) for k in ("rules", "skills", "trim", "dropped", "untrusted")}
    stats["tokens"] = out["tokens"]


async def _timeline_pages(owner, rec: Dict[str, Any], out: Dict[str, Any], *, progress, **kw) -> None:
    """Timeline entries from changed pages (src/organise/timeline_pages.py), unless undone."""
    from src.organise import timeline_pages
    out["timeline"] = None
    if rec.get("undone"):
        return
    def say(text: str) -> None:
        if progress is not None:
            try:
                progress(text)
            except Exception:
                logger.debug("organise progress not shown", exc_info=True)
    try:
        got = await timeline_pages.run(owner, rec, progress=say, **kw)
    except Exception as exc:
        logger.warning("organise: timeline from pages failed", exc_info=True)
        out.setdefault("errors", []).append(f"timeline: {exc}")
        return
    out["timeline"] = got
    out["tokens"] = int(out.get("tokens") or 0) + int(got.get("tokens") or 0)
    out.setdefault("errors", []).extend(got.get("errors") or [])
    line = timeline_pages.summary(got)
    if line:
        out["summary"] = (out.get("summary") or "").rstrip(".") + f"; {line}."


async def _page_review(owner, rec: Dict[str, Any], out: Dict[str, Any], *, progress, **kw) -> None:
    """re-check stale wiki pages after run, unless jury undid it."""
    from src.organise import page_review as opr
    out["pages_rechecked"] = None
    if rec.get("undone"):
        return
    def say(text: str) -> None:
        if progress is not None:
            try:
                progress(text)
            except Exception:
                logger.debug("organise progress not shown", exc_info=True)
    try:
        got = await opr.run(owner, rec, progress=say, **kw)
    except Exception as exc:
        logger.warning("organise: page re-check failed", exc_info=True)
        out.setdefault("errors", []).append(f"pages: {exc}")
        return
    out["pages_rechecked"] = got
    out["tokens"] = int(out.get("tokens") or 0) + int(got.get("tokens") or 0)
    out.setdefault("errors", []).extend(got.get("errors") or [])
    line = opr.summary(got)
    if line:
        out["summary"] = (out.get("summary") or "").rstrip(".") + f"; {line}."
    stats = rec.setdefault("organise", {})
    stats["pages"] = {k: got.get(k) for k in ("due", "relook", "kept", "refreshed", "asked", "archived", "held",
                                              "skipped", "outside")}
    stats["tokens"] = out["tokens"]


async def _run(area, owner, scope, lead_persona, record, *, model_call, synth_call, embedder, preset_manager,
               progress, now, seed, budget, review) -> Dict[str, Any]:
    from src.organise import cards as oc
    from src.organise import cluster as ocl
    from src.organise import perspectives as op
    rec = record if record is not None else {}
    rec.setdefault("area", "organise")
    rec.setdefault("items", [])
    rec.setdefault("undo", [])
    areas = [area] if area else list(AREAS)
    now = time.time() if now is None else now
    def say(text: str) -> None:  # progress failure never stops run
        if progress is not None:
            try:
                progress(text)
            except Exception:
                logger.debug("organise progress not shown", exc_info=True)
    ctx = _Ctx(owner, areas, rec, budget, model_call or op.tidy_model_call(owner),
               synth_call, lead_persona, preset_manager, say, now, seed, uuid.uuid4().hex[:10])
    ctx.rounds = 7
    from src.organise.hunk_review import Reviewer
    ctx.reviewer = Reviewer.for_run(ctx.utility, budget)
    out: Dict[str, Any] = {"area": area or "all", "cards": {}, "clusters": 0, "proposed": 0, "planned": 0,
                           "dropped": 0, "applied": 0, "skipped": 0, "failed": 0, "re_resolved": 0,
                           "indexed": 0, "resumed": 0, "resting": 0, "left": 0,
                           "findings": [], "errors": [], "tokens": 0, "review": None, "summary": ""}
    state = load_state(owner)
    ctx.scope = scope

    ctx.tick("cards", "bringing the cards up to date")
    card_budget = int(budget.remaining() * C.ORGANISE_CARD_SHARE)
    try:
        got = await oc.refresh_outdated(owner, area, card_budget, model_call=model_call or oc.utility_call(owner),
                                        **({} if embedder is _DEFAULT else {"embedder": embedder}),
                                        record=rec, progress=ctx.say, now=now, scope=scope,
                                        clock=budget, share=C.ORGANISE_CARD_SHARE)
        if got.get("resting"):
            ctx.findings.append(f"{got['resting']} page card(s) skipped after failing "
                                f"{C.ORGANISE_CARD_FAIL_REST} times in a row; tried again within a day")
        budget.spent += int(got.get("tokens") or 0)
        ctx.summarised.update(got.get("summarised") or {})
        out["cards"] = {k: got.get(k) for k in ("cards", "built", "kept", "failed", "left", "summaries")}
        card_errors = list(got.get("errors") or [])
        if got.get("failed") and card_errors and not any("No Utility" in str(e) for e in card_errors):
            ctx.findings.append(f"{got['failed']} page card(s) not built, tried again next run "
                                f"(first: {flat(str(card_errors[0]).split(': ', 1)[-1], 120)})")
        else:
            ctx.errors += card_errors[:5]
    except Exception as exc:
        logger.warning("organise: card refresh failed: %s", exc, exc_info=True)
        ctx.errors.append(f"cards: {exc}")
    listed_cards = [c for c in await asyncio.to_thread(oc.cards, owner, area, vectors=True) if not _skip_card(c)]
    scope = ctx.scope = resolve_scope(listed_cards, scope)
    all_cards = [c for c in listed_cards if _in_scope(c, scope)]
    cards = {c["id"]: c for c in all_cards}
    if len(cards) < 2:
        return _finish(ctx, out, state, "Fewer than two items to organise.")

    ctx.tick("cluster", f"grouping {len(cards)} items")
    result = await asyncio.to_thread(ocl.cluster_cards, all_cards)
    out["clusters"] = len(result.clusters)
    ctx.rounds = 4 + len(result.clusters) + 2
    folders = await asyncio.to_thread(_folders_text, owner, areas)

    try:
        ctx.tick("global", f"planning folders for {len(result.clusters)} clusters")
        plan = await _global(ctx, result, all_cards, folders)

        ops: List[Dict[str, Any]] = []
        handoffs: List[Dict[str, Any]] = []
        names = "; ".join(f"{c.id}={flat(c.name, 40)}" for c in result.clusters[:80])
        from src.organise import plan_cache
        cached = plan_cache.load(owner, now)
        from src.organise import looked
        rested = set() if scope else looked.fresh(owner, "items", now)
        planned_ids: List[str] = []
        plan_items: Dict[str, set] = {}
        for i, cl in enumerate(result.clusters, 1):
            members = [cards[m] for m in cl.cards if m in cards]
            if not members:
                continue
            if all(_look_key(m) in rested for m in members):
                out["resting"] += 1
                continue
            if budget.past(C.ORGANISE_PLAN_SHARE):
                out["left"] += 1
                continue
            fp = plan_cache.cluster_key(members, lead_persona)
            ctx.plan_keys.append(fp)
            plan_items[fp] = {m["id"] for m in members}
            if fp in cached:
                ctx.tick("local", f"cluster {i}/{len(result.clusters)} ({len(members)} items, planned before)")
                ops += cached[fp].get("ops") or []
                handoffs += cached[fp].get("handoffs") or []
                ctx.resumed += 1
                planned_ids += [m["id"] for m in members]
                continue
            ctx.tick("local", f"cluster {i}/{len(result.clusters)} ({len(members)} items)")
            errors_before = len(ctx.errors)
            got_ops, got_h = await _local(ctx, cl.id, members, plan.get(cl.id) or {}, names, folders)
            ops += got_ops
            handoffs += got_h
            if len(ctx.errors) == errors_before:
                plan_cache.put(owner, fp, got_ops, got_h, now)
                planned_ids += [m["id"] for m in members]

        ctx.tick("boundary", f"{len(handoffs)} hand-offs, cross-cluster duplicates")
        ops += await _boundary(ctx, cards, handoffs, ocl.duplicate_candidates(result), folders)
    except op.OrganiseError as exc:
        ctx.errors.append(str(exc))
        return _finish(ctx, out, state, f"No Organise plan: {exc}")

    out["proposed"] = len(ops)
    planned, dropped = plan_ops(ops, cards, areas=areas, moved=state["moved"], now=now)
    out["planned"], out["dropped"] = len(planned), len(dropped)
    if dropped:
        rec["dropped"] = dropped[:C.HOUSEKEEPING_RECORD_ITEMS]
    before = None
    if review and planned:
        try:
            from src.organise import review as organise_review
            before = await asyncio.to_thread(organise_review.snapshot, owner)
        except Exception:
            logger.debug("organise: review snapshot not taken", exc_info=True)
    ctx.tick("apply", f"applying {len(planned)} ops")
    stats = await _apply(ctx, planned, cards, state)
    for k in ("applied", "skipped", "failed"):
        run_steps.count(k, int(stats.get(k) or 0))
    from src.organise import plan_cache
    plan_cache.drop(owner, [k for k in ctx.plan_keys if not plan_items.get(k, set()) & ctx.late_items])
    out.update(stats)

    if "wiki" in areas:
        ctx.tick("index", "folder index pages")
        try:
            out["indexed"] = await asyncio.to_thread(_write_indexes, ctx, cards)
        except Exception as exc:
            logger.warning("organise: index pages failed", exc_info=True)
            ctx.errors.append(f"index: {exc}")

    if before is not None and stats["applied"]:
        fresh: Dict[str, Any] = {"items": [], "undo": []}
        try:
            got = await oc.refresh_outdated(owner, area, int(budget.remaining() * C.ORGANISE_CARD_SHARE),
                                            model_call=model_call or oc.utility_call(owner),
                                            **({} if embedder is _DEFAULT else {"embedder": embedder}),
                                            record=fresh, progress=ctx.say, now=now, clock=budget)
            budget.spent += int(got.get("tokens") or 0)
        except Exception as exc:
            logger.warning("organise: card refresh before the review failed: %s", exc)
        rec["undo"] = list(fresh["undo"]) + list(rec.get("undo") or [])
        rec.setdefault("items", []).extend(fresh["items"])
        try:
            from src.organise import review as organise_review
            run_steps.phase("Review jury", detail="did the changes make the library better")
            out["review"] = await organise_review.review(
                owner, before, rec, lead_persona=lead_persona, preset_manager=preset_manager,
                model_call=model_call, synth_call=synth_call, budget=budget, seed=seed, progress=ctx.say)
            if out["review"].get("verdict") == "undo":
                state["moved"] = {k: v for k, v in state["moved"].items() if v != ctx.now}
        except Exception as exc:
            logger.warning("organise: review failed", exc_info=True)
            ctx.errors.append(f"review: {exc}")
    if not rec.get("undone"):
        fresh_cards = await asyncio.to_thread(oc.cards, owner, area)
        want = set(planned_ids) - ctx.unsettled
        await asyncio.to_thread(looked.note, owner, "items", [_look_key(c) for c in fresh_cards if c["id"] in want], now)
    return _finish(ctx, out, state, "", applied=True)


def _finish(ctx: _Ctx, out: Dict[str, Any], state: Dict[str, Any], summary: str, *,
            applied: bool = False) -> Dict[str, Any]:
    """``applied``: "since last run" starts now."""
    out["resumed"] = ctx.resumed
    out["findings"] = list(dict.fromkeys(ctx.findings))[:C.ORGANISE_FINDINGS_MAX]
    out["errors"] = list(dict.fromkeys(ctx.errors))[:20]
    out["tokens"] = int(ctx.budget.spent)
    if not summary:
        parts = [f"Organised {out['applied']} change{'' if out['applied'] == 1 else 's'} over "
                 f"{out['clusters']} clusters"]
        if out["skipped"]:
            parts.append(f"{out['skipped']} skipped (item changed or check failed)")
        if out["re_resolved"]:
            parts.append(f"{out['re_resolved']} applied to items an earlier op changed")
        hr_ = ctx.reviewer.summary() if ctx.reviewer is not None else {}
        if hr_.get("reviewed"):
            parts.append(f"change review: {hr_['accepted']} accepted, {hr_['rejected']} rejected, "
                         f"{hr_['edited']} edited")
        if out["dropped"]:
            parts.append(f"{out['dropped']} dropped by the plan (conflict, recent move)")
        if out["resting"]:
            parts.append(f"{out['resting']} unchanged clusters looked at lately, skipped")
        if out["left"]:
            parts.append(f"{out['left']} clusters left for the next run (time limit)")
        if out["indexed"]:
            parts.append(f"{out['indexed']} folder indexes")
        if out["resumed"]:
            parts.append(f"{out['resumed']} planned steps reused from a stopped run")
        if out["failed"]:
            parts.append(f"{out['failed']} failed")
        short = sum(1 for e in ctx.errors if "token budget reached" in str(e))
        if short:
            parts.append(f"token budget used up: {short} planning call{'' if short == 1 else 's'} skipped "
                         "(Settings > Library & Wiki > Tidy, run token budget)")
        if out.get("review"):
            parts.append(f"review: {out['review'].get('verdict')}")
        summary = ", ".join(parts) + "."
    out["summary"] = summary
    if applied:
        state["last_run"] = ctx.now + (time.monotonic() - ctx.started)
        save_state(ctx.owner, state, ctx.now)
    ctx.record.pop("progress", None)
    ctx.record["organise"] = {k: out[k] for k in ("area", "clusters", "proposed", "planned", "dropped", "applied",
                                                  "skipped", "failed", "re_resolved", "indexed", "tokens", "left",
                                                  "resumed")}
    ctx.record["organise"]["findings"] = out["findings"]
    ctx.record["organise"]["lenses"] = list(ctx.lenses.values())
    if ctx.reviewer is not None:
        out["hunk_review"] = ctx.record["organise"]["hunk_review"] = ctx.reviewer.summary()
    return out


async def run_scheduled(owner, *, run_id: Optional[str] = None, params: Optional[Dict[str, Any]] = None,
                        progress_cb: Optional[Callable[[str], None]] = None, record: Optional[Dict[str, Any]] = None,
                        preset_manager=None, model_call=None, synth_call=None) -> Dict[str, Any]:
    """Automation/button run: params {"area", "scope", "lead_persona"}."""
    from src.data import housekeeping_runs
    params = params or {}
    rec = record if record is not None else housekeeping_runs.new_record("organise")

    def progress(text: str) -> None:
        try:
            from src.automations.scheduler import note_run_progress
            note_run_progress()
        except Exception:
            pass
        if progress_cb:
            progress_cb(text)
        housekeeping_runs.save(run_id, rec)
    try:
        out = await run(params.get("area") or None, owner, params.get("scope") or None,
                        params.get("lead_persona") or None, rec, progress=progress,
                        preset_manager=preset_manager, model_call=model_call, synth_call=synth_call)
    finally:
        housekeeping_runs.save(run_id, rec)
    return out


def undo_step(owner, step: Dict[str, Any]) -> Dict[str, int]:
    """Organise undo steps from src/data/housekeeping_runs.py."""
    kind = step.get("op")
    if kind == "doc_revert":
        return _undo_doc_revert(owner, step)
    if kind == "doc_unsplit":
        from src.organise import doc_split
        return doc_split.unsplit(owner, step)
    if kind == "doc_refs":
        from src.organise import doc_split
        return doc_split.undo_refs(step.get("moves") or [])
    if kind == "trash_item":
        from src.data import trash
        try:
            trash.trash(owner or None, str(step.get("source") or ""), str(step.get("id") or ""))
            return {"undone": 1, "conflicts": 0}
        except Exception:
            return {"undone": 0, "conflicts": 1}
    if kind == "entity_unlink":
        from src.entities import store as entity_store
        try:
            entity_store.unlink(owner or "", str(step.get("id") or ""))
            return {"undone": 1, "conflicts": 0}
        except Exception:
            return {"undone": 0, "conflicts": 1}
    return {"undone": 0, "conflicts": 0}


def _undo_doc_revert(owner, step: Dict[str, Any]) -> Dict[str, int]:
    """Revert document to ``version`` unless changed since; split parts trashed after."""
    from core.database import Document, DocumentVersion, SessionLocal
    with SessionLocal() as db:
        doc = db.query(Document).filter(Document.id == str(step.get("id") or "")).first()
        if doc is None or (owner and (doc.owner or None) != owner):
            return {"undone": 0, "conflicts": 1}
        if int(doc.version_count or 0) != int(step.get("now") or -1):
            return {"undone": 0, "conflicts": 1}
        old = (db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id,
                                                DocumentVersion.version_number == int(step.get("version") or 0))
               .first())
        if old is None:
            return {"undone": 0, "conflicts": 1}
        (db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id,
                                          DocumentVersion.version_number > old.version_number)
         .delete(synchronize_session=False))
        doc.current_content = old.content
        doc.version_count = old.version_number
        db.commit()
    parts = _undo_split_parts(owner, step.get("parts") or [])
    return {"undone": 1 + parts["undone"], "conflicts": parts["conflicts"]}


def _undo_split_parts(owner, parts: List[Dict[str, Any]]) -> Dict[str, int]:
    """Trash split parts after revert; edited/gone parts = conflict. Returns {"undone", "conflicts"}."""
    from core.database import Document, SessionLocal
    from src.data import trash
    from src.organise.cards import content_hash
    out = {"undone": 0, "conflicts": 0}
    for part in parts:
        with SessionLocal() as db:
            row = db.query(Document).filter(Document.id == str(part.get("id") or "")).first()
            same = (row is not None and row.is_active and not (owner and (row.owner or None) != owner)
                    and content_hash(row.current_content or "") == part.get("hash"))
        if not same:
            out["conflicts"] += 1
            continue
        try:
            trash.trash(owner or None, "documents", str(part["id"]))
            out["undone"] += 1
        except Exception:
            logger.debug("organise split undo: part not trashed", exc_info=True)
            out["conflicts"] += 1
    return out


def undo_op(owner, run_id: str, n: int) -> Dict[str, Any]:
    """Undo one op of finished run; steps marked ``undone``."""
    from src.data import housekeeping_runs as hr
    view = hr.get_run(owner, run_id)
    if view.get("status") in ("queued", "running"):
        raise hr.RunError("Wait for the run to finish before undoing it.")
    rec = view.get("record")
    entry = next((e for e in (rec or {}).get("ops") or [] if e.get("n") == int(n)), None)
    steps = [s for s in (rec or {}).get("undo") or [] if s.get("organise_op") == int(n)]
    if entry is None or not steps:
        raise hr.RunError("No such change in this run.")
    if rec.get("undone") or entry.get("undone") or all(s.get("undone") for s in steps):
        raise hr.RunError("That change is undone already.")
    total = {"undone": 0, "conflicts": 0}
    for step in steps:
        if step.get("undone"):
            continue
        got = hr._apply_step(owner, step)
        step["undone"] = {**got, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        total["undone"] += got["undone"]
        total["conflicts"] += got["conflicts"]
    entry["undone"] = {**total, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    hr.save(run_id, rec)
    return {"op": entry["op"], **total}
