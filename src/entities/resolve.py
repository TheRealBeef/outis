"""Which entity a name means; ambiguous, never silent guess."""
from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from src.constants import ENTITY_MATCH_MIN_CHARS, ENTITY_RECENT_DAYS, ENTITY_RESOLVE_MARGIN

TIER_B_HOOK: Optional[Callable[[str, str, str, list], Optional[str]]] = None

NAME_BASE = 3.0
FULL_NAME_BONUS = 0.5
PARTIAL_BASE = 0.5

COMMON_WORDS = frozenset("""
a about above after again all also am amber an and any april are art as at
august autumn baker bank be bell berry bill bird black bloom blue bond brook
brown buck bud by can candy cannon carol case cash chase cherry china chip
christian clay cliff close cole cook coral crystal cross dale dash dawn day
dean december del delta destiny dixie do don dot dove drew duke dusty early
easter echo eve fall faith february fern fisher flower ford forest fox frank
friday from garden gene get gift ginger glen go gold golden grace grant gray
green grove guy hall hank happy harmony harper hazel heath heaven her hero
hill his holly honey hope hunter i if in iris is it it's ivy jack jade
january jay jean jewel joy july june just justice king lake lane lark lee
legend less liberty lily line long lord love lucky major march mark marsh
mason matt max may me melody mercy miles mill mint misty monday moon more
my nash new nick night no noble north not november now oak october of olive
on or our page park pat patience peace pearl penny pepper pierce pine piper
poppy price prince queen rain ray reed rich river rob robin rock rose royal
ruby rush rusty sage saint sandy saturday scott september shade sky smith
snow so sol spring star sterling stone storm sue summer sun sunday sunny
target the thursday to tom trinity true tuesday up valentine victor violet
wade ward we wednesday well wells west white will win winter with wolf wood
woods worth young
""".split())
_STOP = COMMON_WORDS | frozenset("""
this that these those there here what when where which who whom whose why how
have has had was were been being they them their then than into onto over
under very much many some such only own same other just should could would
""".split())
_WORD = re.compile(r"\w[\w'&.-]*")
# Blanked before scan: "github.com/bob" never mentions Bob.
_EMAIL_URL = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
    r"|(?:https?://|www\.)\S+"
    r"|\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?:/\S*)",
    re.IGNORECASE)
_BEFORE = r"(?<![\w@/])(?<!\w\.)"
_AFTER = r"(?:['’]s)?(?![\w@])(?!['’]\w)(?![./]\w)"


def _words(text: str) -> set[str]:
    return {w.lower().strip(".'") for w in _WORD.findall(text or "")}


def _has_phrase(text_lower: str, phrase: str) -> bool:
    phrase = phrase.strip().lower()
    if not phrase:
        return False
    rx = r"(?<!\w)" + re.escape(phrase) + r"(?:s|es)?(?!\w)"
    return re.search(rx, text_lower) is not None


def _names(entity: dict) -> list[tuple[str, bool]]:
    """(surface, is multi-word full name) for name, aliases, first name; short ones dropped."""
    name = (entity.get("name") or "").strip()
    out = [(name, len(name.split()) > 1)] + [(str(a).strip(), False) for a in entity.get("aliases") or []]
    if entity.get("kind") == "person":
        first = name.split()
        if len(first) > 1:
            out.append((first[0], False))
    seen, result = set(), []
    for surface, full in out:
        key = surface.lower()
        if len(surface) >= ENTITY_MATCH_MIN_CHARS and key not in seen:
            seen.add(key)
            result.append((surface, full))
    return result


def _sentence_initial(text: str, start: int) -> bool:
    before = text[:start].rstrip(" \t\"'“‘(")
    return not before or before[-1] in ".!?\n:"


def _blank_emails_urls(text: str) -> str:
    return _EMAIL_URL.sub(lambda m: " " * len(m.group(0)), text or "")


def _accept(text: str, start: int, found: str, stored: str) -> bool:
    """Case rules for one hit of ``stored`` written as ``found``."""
    if " " in stored.strip():
        return True
    proper = found[:1].isupper() or (found == stored and stored != stored.lower())
    if not proper:
        return False
    if stored.strip().lower() in COMMON_WORDS and _sentence_initial(text, start):
        return False
    return True


def mentioned(text: str, name: str) -> bool:
    """Is ``name`` a mention in ``text``?"""
    if len(name) < ENTITY_MATCH_MIN_CHARS:
        return False
    text = _blank_emails_urls(text)
    rx = re.compile(_BEFORE + "(" + re.escape(name) + ")" + _AFTER, re.IGNORECASE)
    return any(_accept(text, m.start(1), m.group(1), name) for m in rx.finditer(text))


def _recency_bonus(last_seen: str | None) -> float:
    if not last_seen:
        return 0.0
    try:
        seen = datetime.fromisoformat(last_seen)
    except ValueError:
        return 0.0
    age = datetime.now(timezone.utc) - (seen if seen.tzinfo else seen.replace(tzinfo=timezone.utc))
    if age <= timedelta(days=2):
        return 1.0
    if age <= timedelta(days=ENTITY_RECENT_DAYS):
        return 0.5
    return 0.0


def score(entity: dict, context: str, *, base: float, relations: list[dict] | None = None,
          link_count: int = 0) -> tuple[float, list[str]]:
    """Score candidate vs context -> (score, reasons)."""
    ctx = (context or "").lower()
    total, why = base, []
    for word in entity.get("context_words") or []:
        if _has_phrase(ctx, word):
            total += 2.0
            why.append(word)
    for rel in relations or []:
        if rel.get("other_name") and _has_phrase(ctx, rel["other_name"]):
            total += 1.5
            why.append(rel["other_name"])
    descr = " ".join(str(entity.get(k) or "") for k in ("summary", "title", "org"))
    extra = 0.0
    for word in _words(descr):
        if len(word) >= 4 and word not in _STOP and _has_phrase(ctx, word):
            extra += 0.5
            why.append(word)
    total += min(extra, 2.0)
    total += min(link_count * 0.25, 1.0)
    total += _recency_bonus(entity.get("last_seen_at"))
    return total, why


# ── batched reads ─────────────────────────────────────────────────────────

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[tuple, list[dict], Optional[re.Pattern], dict[str, list[tuple[dict, bool, str]]]]] = {}
_CACHE_MAX = 64


def _version(owner: str) -> tuple:
    from sqlalchemy import func
    from core.database import EntityIndex as Entity
    from src.entities import store as es
    with es._session() as db:
        q = es._visible(db.query(func.count(Entity.id), func.max(Entity.updated_at)), Entity, owner)
        count, updated = q.filter(Entity.status != "archived").one()
    return (count, str(updated))


def _index(owner: Any) -> tuple[list[dict], Optional[re.Pattern], dict[str, list[tuple[dict, bool, str]]]]:
    """(entities, alternation pattern, surface -> hits); rebuilt on entity-set change."""
    from src.entities import store as es
    key = es.norm_owner(owner)
    version = _version(key)
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] == version:
            return hit[1], hit[2], hit[3]
    entities = es.list_entities(key)
    surfaces: dict[str, list[tuple[dict, bool, str]]] = {}
    for entity in entities:
        for surface, full in _names(entity):
            surfaces.setdefault(surface.lower(), []).append((entity, full, surface))
    pattern = None
    if surfaces:
        alts = "|".join(re.escape(s) for s in sorted(surfaces, key=len, reverse=True))
        pattern = re.compile(_BEFORE + "(" + alts + ")" + _AFTER, re.IGNORECASE)
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = (version, entities, pattern, surfaces)
    return entities, pattern, surfaces


def forget_owner_cache(owner: Any) -> None:
    """Drop owner's cached name index now."""
    from src.entities import store as es
    with _CACHE_LOCK:
        _CACHE.pop(es.norm_owner(owner), None)


def _rank(owner: Any, cands: list[tuple[dict, float]], context: str) -> list[dict]:
    from src.entities import store as entity_store
    try:
        graph = entity_store.graph_summary(owner, [e["id"] for e, _ in cands])
    except Exception:
        graph = {}
    ranked = []
    for entity, base in cands:
        g = graph.get(entity["id"]) or {}
        if "last_seen_at" in g:
            entity = {**entity, "last_seen_at": g["last_seen_at"]}
        rels = [{"other_name": n} for n in g.get("related_names") or []]
        total, why = score(entity, context, base=base, relations=rels, link_count=g.get("link_count", 0))
        ranked.append({"entity": entity, "score": round(total, 2), "why": why})
    ranked.sort(key=lambda c: (-c["score"], c["entity"]["name"].lower()))
    return ranked


def _decide(owner: Any, name: str, context: str, ranked: list[dict]) -> dict:
    if not ranked:
        return {"status": "none", "name": name, "candidates": []}
    if len(ranked) == 1 or (ranked[0]["score"] - ranked[1]["score"] >= ENTITY_RESOLVE_MARGIN
                            and ranked[0]["why"]):
        return {"status": "winner", "name": name, "winner": ranked[0]["entity"], "candidates": ranked}
    if TIER_B_HOOK is not None:
        try:
            picked = TIER_B_HOOK(str(owner or ""), name, context, ranked)
        except Exception:
            picked = None
        for cand in ranked:
            if picked and cand["entity"]["id"] == picked:
                return {"status": "winner", "name": name, "winner": cand["entity"],
                        "candidates": ranked, "by": "reviewer"}
    return {"status": "ambiguous", "name": name, "candidates": ranked}


def _base(full: bool, written: str, context: str) -> float:
    """Exact hit; bonus when full multi-word name written out."""
    return NAME_BASE + (FULL_NAME_BONUS if full and _has_phrase(context.lower(), written) else 0.0)


def resolve(owner: Any, name: str, context: str = "", *, kind: str | None = None) -> dict:
    """Which visible entity ``name`` means given ``context``.
    Returns {status: winner | ambiguous | none, winner?, candidates, partial?}.
    """
    import copy
    from src.entities import store as entity_store
    needle = (name or "").strip()
    text = f"{needle} {context or ''}"
    want_kind = entity_store._read_kind(kind) if kind else None
    entities, _pattern, surfaces = _index(owner)
    if want_kind:
        entities = [e for e in entities if e["kind"] == want_kind]
    best: dict[str, tuple[dict, float]] = {}
    for entity, full, surface in surfaces.get(needle.lower()) or []:
        if want_kind and entity["kind"] != want_kind:
            continue
        base = _base(full, surface, text)
        if entity["id"] not in best or base > best[entity["id"]][1]:
            best[entity["id"]] = (entity, base)
    cands = [(copy.deepcopy(e), base) for e, base in best.values()]
    if cands:
        return _decide(owner, name, context or "", _rank(owner, cands, text))
    if len(needle) >= ENTITY_MATCH_MIN_CHARS:
        partial = [(copy.deepcopy(e), PARTIAL_BASE) for e in entities
                   if any(_has_phrase(s.lower(), needle) for s in [e["name"]] + list(e.get("aliases") or []))]
        if partial:
            ranked = _rank(owner, partial, text)
            return {"status": "ambiguous", "partial": True, "name": name, "candidates": ranked}
    return {"status": "none", "name": name, "candidates": []}


def find_mentions(owner: Any, text: str, recent: str = "", *, limit: int = 5) -> list[dict]:
    """Entities mentioned in ``text``, at most ``limit``; longest surface wins."""
    _entities, pattern, surfaces = _index(owner)
    if pattern is None or not text:
        return []
    scan = _blank_emails_urls(text)
    spans: dict[str, list[tuple[int, int]]] = {}
    for m in pattern.finditer(scan):
        found = m.group(1)
        key = found.lower()
        if key not in surfaces:
            continue
        if not any(_accept(scan, m.start(1), found, stored) for _e, _f, stored in surfaces[key]):
            continue
        spans.setdefault(key, []).append(m.span(1))
    context = f"{text}\n{recent}"
    taken_spans: list[tuple[int, int]] = []
    resolved_ids: set[str] = set()
    out = []
    for key in sorted(spans, key=len, reverse=True):
        own = spans[key]
        if all(any(a <= s and e <= b for a, b in taken_spans) for s, e in own):
            continue
        per: dict[str, tuple[dict, float]] = {}
        for entity, full, stored in surfaces[key]:
            base = _base(full, stored, context)
            if base > per.get(entity["id"], (None, 0.0))[1]:
                per[entity["id"]] = (entity, base)
        if resolved_ids & set(per):
            continue
        ranked = _rank(owner, list(per.values()), context)
        decision = _decide(owner, key, context, ranked)
        out.append(decision)
        taken_spans.extend(own)
        if decision.get("winner"):
            resolved_ids.add(decision["winner"]["id"])
        if len(out) >= limit:
            break
    return out
