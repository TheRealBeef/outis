"""near-duplicate and conflicting memories.

Same -> skip; near -> reword in place; conflict -> flag ``conflicts_with``.
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

from src.constants import MEMORY_OPERATOR_KINDS

logger = logging.getLogger(__name__)

_WORD = re.compile(r"[^\W_]+")
STOPWORDS = frozenset("""
a an the user users user's i im me my mine myself is are was were be been being am to of and or
in on at for with that this these those it its as by from has have had do does did really very also
just we our you your s anymore still currently now usually generally
""".split())
_PRONOUN_GROUPS = {}
for _g, _ws in (("m", "he him his himself"), ("f", "she her hers herself"),
                ("n", "they them their theirs themselves")):
    for _w in _ws.split():
        _PRONOUN_GROUPS[_w] = _g
NEGATIONS = frozenset("""
not no never nobody nothing none neither nor without dont doesnt didnt isnt arent wasnt werent cant
cannot wont wouldnt shouldnt hasnt havent hadnt
""".split())
_POLAR = {}
for _w in ("like", "likes", "liked", "love", "loves", "loved", "enjoy", "enjoys", "enjoyed",
           "prefer", "prefers", "preferred", "fan"):
    _POLAR[_w] = ("like", False)
for _w in ("dislike", "dislikes", "disliked", "hate", "hates", "hated", "detest", "detests",
           "avoid", "avoids", "avoided"):
    _POLAR[_w] = ("like", True)
CONFLICT_KEY = "conflicts_with"
CONFLICT_OK_KEY = "conflict_ok"

# Newer wording wins only from equally trusted source.
_SOURCE_RANK = {"user": 3, "approved": 3, "user_stated": 2, "ai_agent_clean": 2, "ai_agent": 2, "restored": 2, "auto": 1,
                "ai_agent_outside": 1, "auto_outside": 0}


@dataclass(frozen=True)
class Signature:
    flat: str
    words: FrozenSet[str]
    negative: bool
    seq: Tuple[str, ...] = ()
    people: FrozenSet[str] = frozenset()


def _stem(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def signature(text: Any) -> Signature:
    return _signature(str(text or ""))


@lru_cache(maxsize=20000)
def _signature(text: str) -> Signature:
    raw = text.lower().replace("’", "'").replace("'", "")
    tokens = _WORD.findall(raw)
    negative = False
    words = set()
    seq: List[str] = []
    people = set()

    def _add(w: str) -> None:
        if w not in words:
            seq.append(w)
        words.add(w)

    for tok in tokens:
        if tok in NEGATIONS:
            negative = not negative
            continue
        if tok in _POLAR:
            canon, flip = _POLAR[tok]
            negative ^= flip
            _add(canon)
            continue
        if tok in STOPWORDS:
            continue
        if tok in _PRONOUN_GROUPS:
            people.add(_PRONOUN_GROUPS[tok])
            _add(tok)
            continue
        _add(_stem(tok))
    return Signature(" ".join(tokens), frozenset(words), negative, tuple(seq), frozenset(people))


def _jaccard(a: FrozenSet[str], b: FrozenSet[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _lcs(a: List[str], b: List[str]) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return prev[-1]


def order_agreement(a: Signature, b: Signature) -> float:
    """Share of common content words in same order (1.0 = same)."""
    shared = a.words & b.words
    if len(shared) < 2:
        return 1.0
    sa = [w for w in a.seq if w in shared]
    sb = [w for w in b.seq if w in shared]
    return _lcs(sa, sb) / len(shared)


def _same_order(a: Signature, b: Signature) -> bool:
    from src.constants import MEMORY_DUP_ORDER_MIN
    if not a.seq or not b.seq:
        return True
    return order_agreement(a, b) >= MEMORY_DUP_ORDER_MIN


def _different_people(a: Signature, b: Signature) -> bool:
    return bool(a.people and b.people and a.people != b.people)


def never_duplicates(a: Signature, b: Signature) -> bool:
    """True when texts can't be duplicates: opposite polarity, other people, reordered."""
    return a.negative != b.negative or _different_people(a, b) or not _same_order(a, b)


def compare(a: Signature, b: Signature) -> Optional[str]:
    """"same", "near", "conflict" or None."""
    from src.constants import MEMORY_CONFLICT_TEXT, MEMORY_NEAR_DUP_TEXT
    if a.flat and a.flat == b.flat:
        return "same"
    if not a.words or not b.words:
        return None
    if _different_people(a, b):
        return None
    ordered = _same_order(a, b)
    if a.words == b.words:
        if a.negative != b.negative:
            return "conflict"
        return "same" if ordered else "conflict"
    sim = _jaccard(a.words, b.words)
    if min(len(a.words), len(b.words)) < 2:
        return None
    if a.negative == b.negative:
        return "near" if sim >= MEMORY_NEAR_DUP_TEXT and ordered else None
    return "conflict" if sim >= MEMORY_CONFLICT_TEXT else None


# ── helpers ───────────────────────────────────────────────────────────────

def _same_owner(entry: Dict[str, Any], owner: Optional[str]) -> bool:
    return (entry.get("owner") or None) == (owner or None)


def _live(entries: Iterable[Dict[str, Any]], owner: Optional[str]) -> List[Dict[str, Any]]:
    return [e for e in entries if isinstance(e, dict) and _same_owner(e, owner) and not e.get("archived")
            and str(e.get("text") or "").strip()]


def _rank(source: Any) -> int:
    return _SOURCE_RANK.get(str(source or "").strip().lower(), 0)


def _vector_on(vector) -> bool:
    try:
        return bool(vector is not None and vector.healthy)
    except Exception:
        return False


def _vector_hits(vector, text: str, ids: Iterable[str]) -> List[Tuple[str, float]]:
    """(id, score) of ``ids`` vector store finds >= MEMORY_NEAR_DUP_VECTOR similar to ``text``."""
    from src.constants import MEMORY_NEAR_DUP_VECTOR
    if not _vector_on(vector):
        return []
    ids = set(ids)
    try:
        hits = vector.search(text, k=8) or []
    except Exception as exc:
        logger.debug("Memory dedupe: vector search failed: %s", exc)
        return []
    return [(h["memory_id"], float(h.get("score") or 0)) for h in hits
            if h.get("memory_id") in ids and float(h.get("score") or 0) >= MEMORY_NEAR_DUP_VECTOR]


def _kind_with_vector(sa: Signature, sb: Signature) -> Optional[str]:
    """Vector match: duplicate unless polarity, order or people differ (embeddings barely see them)."""
    if sa.flat == sb.flat:
        return "same"
    if _different_people(sa, sb):
        return None
    if sa.negative != sb.negative:
        return "conflict"
    if not _same_order(sa, sb):
        return "conflict" if sa.words == sb.words else None
    return "near"


def _kind(value: Any) -> str:
    from src.memory.context import clean_kind
    return clean_kind(value) or "fact"


def _dismissed(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return b.get("id") in (a.get(CONFLICT_OK_KEY) or []) or a.get("id") in (b.get(CONFLICT_OK_KEY) or [])


def find_match(text: str, entries: List[Dict[str, Any]], *, vector=None, kind: Optional[str] = None
               ) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Best saved match: (match, entry) or (None, None); with ``kind``, an other-kind near ignored."""
    atom_kind = kind
    sig = signature(text)
    found: Dict[str, Dict[str, Any]] = {}
    by_id = {e.get("id"): e for e in entries}

    def _counts(kind, e) -> bool:
        return bool(kind) and not (kind == "near" and atom_kind is not None
                                   and _kind(e.get("kind")) != _kind(atom_kind))

    for e in sorted(entries, key=lambda x: int(x.get("timestamp") or 0)):
        kind = compare(sig, signature(e.get("text")))
        if _counts(kind, e):
            found[kind] = e
    for mid, _score in _vector_hits(vector, text, by_id):
        kind = _kind_with_vector(sig, signature(by_id[mid].get("text")))
        if _counts(kind, by_id[mid]):
            found.setdefault(kind, by_id[mid])
    for kind in ("same", "near", "conflict"):
        if kind in found:
            return kind, found[kind]
    return None, None


def _brief(e: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": e.get("id"), "text": e.get("text"), "kind": _kind(e.get("kind"))}


def _vector_put(vector, mid: str, text: Optional[str]) -> None:
    if not _vector_on(vector):
        return
    try:
        vector.remove(mid)
        if text:
            vector.add(mid, text)
    except Exception as exc:
        logger.debug("Memory dedupe: vector update failed: %s", exc)


# ── save ──────────────────────────────────────────────────────────────────

def save_memory(manager, text: str, *, source: str = "user", kind: str = "fact", owner: Optional[str] = None,
                session_id: Optional[str] = None, vector=None, source_ref: Optional[str] = None,
                scope: Optional[str] = None, subject: Optional[str] = None, anchor: str = "",
                origin: Optional[Dict[str, Any]] = None, about: str = "", evidence=()) -> Dict[str, Any]:
    """Save one new atom, deduplicated against live atoms (a trusted rule then goes to its Rules page:
    :func:`src.vault.library.capture_rule`, called by the writer). ``about`` / ``evidence``: see
    ``MemoryManager.add_entry`` (a merge re-stamps them).
    Returns {"action": added|conflict|merged|duplicate, "entry", ...}. Raises MemoryStoreUnreadable.
    """
    from src.memory import sources
    from src.memory.context import ABOUT_KEY, clean_about, stamp_provenance, strip_rendered
    from src.memory.store import MEMORY_STORE_LOCK
    text = strip_rendered(text)  # Rendered metadata never saved back
    if not text:
        raise ValueError("Memory text cannot be empty")
    with MEMORY_STORE_LOCK:
        entries = manager.load_all_for_update()
        match_kind = kind
        kind, match = find_match(text, _live(entries, owner), vector=vector, kind=match_kind)
        if kind == "same" or (kind == "near" and _rank(source) < _rank(match.get("source"))):
            return {"action": "duplicate", "entry": match}
        if kind == "near":
            previous = match.get("text")
            match["text"] = text
            match["timestamp"] = int(time.time())
            match["source"] = source
            if clean_about(about):
                match[ABOUT_KEY] = clean_about(about)
            stamp_provenance(match, evidence=evidence)
            if session_id and session_id != match.get("session_id"):
                match["session_id"] = session_id
                sources.stamp(match, force=True)
            # Agent turn ref (``msg:``) never replaces harvest back link on merge.
            old_ref = str(match.get("source_ref") or "")
            if source_ref and (not old_ref or old_ref.startswith("msg:") or not source_ref.startswith("msg:")):
                match["source_ref"] = source_ref
            manager.save(entries)
            _vector_put(vector, match["id"], text)
            return {"action": "merged", "entry": match, "previous_text": previous}
        entry = manager.add_entry(text, source, match_kind, owner=owner, scope=scope, subject=subject,
                                  anchor=anchor, about=about, evidence=evidence)
        if session_id:
            entry["session_id"] = session_id
        if source_ref:
            entry["source_ref"] = source_ref
        sources.stamp(entry, origin=origin)
        if kind == "conflict":
            entry[CONFLICT_KEY] = [match["id"]]
        entries.append(entry)
        manager.save(entries)
        _vector_put(vector, entry["id"], text)
        out = {"action": "conflict" if kind == "conflict" else "added", "entry": entry}
        if kind == "conflict":
            out["conflict_with"] = match
        return out


def capture(manager, text: str, *, kind: str = "fact", scope: Optional[str] = None,
            anchor: Optional[str] = None, subject: Optional[str] = None, source: str = "user", owner: Optional[str] = None,
            session_id: Optional[str] = None, vector=None, source_ref: Optional[str] = None,
            review_by: Optional[str] = None, origin: Optional[Dict[str, Any]] = None, about: str = "",
            evidence=()) -> Dict[str, Any]:
    """Capture one atom: kind / scope / subject checked, deduplicated save, then a trusted rule / preference goes
    to the Rules page (or the project page's ## Rules / ## Preferences) at once; ``anchor`` (tool:<name> /
    folder:<Folder>) puts it under that page's ``## When using`` / ``## In`` section. A rule / preference
    with no scope = :func:`src.memory.context.default_scope` (project chat: that project; global only when
    the scope says so). ``result["rule_page"]`` = that path. ValueError on a bad kind / scope / anchor /
    project; over the always-on target the line still goes in (``over_budget`` = new size, nudge in
    :func:`describe`); MemoryStoreUnreadable as save_memory."""
    from src.memory.context import clean_about, clean_anchor, clean_kind, clean_scope, clean_subject, default_scope
    got_kind = clean_kind(kind or "fact")
    if got_kind is None:
        raise ValueError(f"kind is fact, pref, rule or target (got {kind!r})")
    from src.constants import MEMORY_ABOUT_TASK, MEMORY_ABOUT_VALUES
    if str(about or "").strip() and not clean_about(about):
        raise ValueError(f"about is {', '.join(v for v in MEMORY_ABOUT_VALUES if v != MEMORY_ABOUT_TASK)} "
                         f"(got {about!r})")
    if clean_about(about) == MEMORY_ABOUT_TASK:
        raise ValueError("about task = this chat's work in progress: not a memory (a chat-only target, the plan "
                         "or a workspace note holds it)")
    from src.constants import MEMORY_ABOUT_CAPABILITY
    if clean_about(about) == MEMORY_ABOUT_CAPABILITY and got_kind in ("pref", "rule"):
        raise ValueError("a pref / rule says what the user wants; how a tool behaves or what it can do is "
                         "kind fact, about capability")
    got_anchor = clean_anchor(anchor)
    if got_anchor is None:
        raise ValueError("anchor is tool:<name> or folder:<Folder>")
    if got_anchor and got_kind not in ("rule", "pref"):
        raise ValueError("anchor is for rules and preferences only")
    if got_kind in MEMORY_OPERATOR_KINDS and not str(scope or "").strip():
        scope = default_scope(session_id, owner)
    from src.memory.context import resolve_scope
    got_scope = clean_scope(resolve_scope(scope, session_id))
    if got_scope is None:
        raise ValueError("scope is global, project:<pj-id> (the id manage_project list shows) or chat (a target "
                         "for this chat only)")
    if got_scope.startswith("chat:") and got_kind != "target":
        raise ValueError("scope chat is for targets only (an aim that matters only in this chat)")
    if got_scope.startswith("project:"):
        try:
            from src.projects import store as projects
            projects.get(owner, got_scope.split(":", 1)[1], detail=False)
        except Exception:
            raise ValueError(f"no project {got_scope.split(':', 1)[1]} (manage_project list shows the ids)")
    result = save_memory(manager, text, source=source, kind=got_kind, owner=owner, session_id=session_id,
                         vector=vector, source_ref=source_ref, scope=got_scope,
                         subject=clean_subject(subject) or None, anchor=got_anchor, origin=origin,
                         about=about, evidence=evidence)
    entry = result.get("entry") or {}
    if review_by and result["action"] in ("added", "conflict"):
        entries = manager.load_all_for_update()
        for e in entries:
            if e.get("id") == entry.get("id"):
                e["review_by"] = review_by
                entry["review_by"] = review_by
        manager.save(entries)
    if got_kind in ("rule", "pref") and result["action"] != "duplicate":
        from src.vault import library
        try:
            placed = library.capture_rule(owner, entry, manager)
        except Exception:
            logger.warning("Rule %s not placed on its Rules page", entry.get("id"), exc_info=True)
            placed = None
        if placed:
            result["rule_page"] = placed["path"]
            if placed.get("over"):
                result["over_budget"] = placed["over"]
    return result


def describe(result: Dict[str, Any]) -> str:
    """One line for tool result / toast (model-facing: no product names)."""
    e = result.get("entry") or {}
    action = result.get("action")
    if action == "duplicate":
        return f"Already saved: {e.get('text')}"
    if action == "merged":
        return f"Updated a near-duplicate memory to the newer wording: {e.get('text')} (was: {result.get('previous_text')})"
    if result.get("rule_page"):
        what = "Preference" if _kind(e.get("kind")) == "pref" else "Rule"
        anchor = str(e.get("anchor") or "")
        when = ("in turns that offer " + anchor[5:]) if anchor.startswith("tool:") else (
            "with wiki results in " + anchor[7:] + "/") if anchor.startswith("folder:") else "always on"
        if str(e.get("scope") or "").startswith("project:"):
            when += ", in this project's chats only"
        out = f"{what} added to {result['rule_page']} ({when} from the next turn): {e.get('text')}"
        if result.get("over_budget"):
            from src.vault import library
            out += ". " + library.consolidate_text(result["over_budget"])
        return out
    if action == "conflict":
        other = result.get("conflict_with") or {}
        return (f"Memory added: [{_kind(e.get('kind'))}] {e.get('text')}. It contradicts a saved memory "
                f"(\"{other.get('text')}\"); flagged for the user to resolve.")
    if _kind(e.get("kind")) in ("rule", "pref"):
        what = "Preference" if _kind(e.get("kind")) == "pref" else "Rule"
        return (f"{what} saved as a memory, not yet always on (it waits for the user's trust): {e.get('text')}")
    if str(e.get("scope") or "").startswith("chat:"):
        return (f"Memory added: [target, this chat only, expires {e.get('expires') or 'soon'}; then the user "
                f"reviews it] {e.get('text')}")
    return f"Memory added: [{_kind(e.get('kind'))}] {e.get('text')}"


# ── dedupe (the tidy action) ──────────────────────────────────────────────

def _groups(mine: List[Dict[str, Any]], vector=None) -> Tuple[List[List[Dict[str, Any]]], List[Tuple[Dict, Dict]]]:
    """Near-duplicate groups (2+) and conflicting pairs."""
    sigs = [signature(e.get("text")) for e in mine]
    parent = list(range(len(mine)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    cats = [_kind(e.get("kind")) for e in mine]
    conflicts: List[Tuple[int, int]] = []
    for i, j in _text_pair_pool(sigs):
        kind = compare(sigs[i], sigs[j])
        if kind in ("same", "near"):
            if cats[i] == cats[j]:  # merge never changes kind
                parent[find(i)] = find(j)
        elif kind == "conflict":
            conflicts.append((i, j))
    if _vector_on(vector):
        index = {e.get("id"): i for i, e in enumerate(mine)}
        for i, e in enumerate(mine):
            for mid, _score in _vector_hits(vector, e.get("text") or "", index):
                j = index[mid]
                if j == i:
                    continue
                vkind = _kind_with_vector(sigs[i], sigs[j])
                if vkind == "conflict":
                    conflicts.append((min(i, j), max(i, j)))
                elif vkind and cats[i] == cats[j]:
                    parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = {}
    for i in range(len(mine)):
        groups.setdefault(find(i), []).append(i)
    merged = [[mine[i] for i in g] for g in groups.values() if len(g) > 1]
    seen, pairs = set(), []
    for i, j in conflicts:
        if find(i) == find(j) or (i, j) in seen:
            continue
        seen.add((i, j))
        pairs.append((mine[i], mine[j]))
    return merged, pairs


def _keeper(group: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Newest wording among most trusted sources."""
    top = max(_rank(e.get("source")) for e in group)
    return max((e for e in group if _rank(e.get("source")) == top),
               key=lambda e: (int(e.get("timestamp") or 0), group.index(e)))


def dedupe(manager, owner: Optional[str], *, vector=None) -> Dict[str, Any]:
    """Merge owner's near-duplicates, flag conflicts; ``job`` undone by :func:`undo_dedupe`."""
    from src.vault import history as vault_history
    from src.memory.store import MEMORY_STORE_LOCK
    with MEMORY_STORE_LOCK:
        entries = manager.load_all_for_update()
        mine = sorted(_live(entries, owner), key=lambda e: int(e.get("timestamp") or 0))
        groups, pairs = _groups(mine, vector)
        report: Dict[str, Any] = {"merged": [], "conflicts": [], "removed": 0, "job": None}
        drop = set()
        for group in groups:
            keep = _keeper(group)
            others = [e for e in group if e is not keep]
            keep["uses"] = sum(int(e.get("uses") or 0) for e in group)
            keep["used"] = sum(int(e.get("used") or 0) for e in group)
            for e in others:
                drop.add(e.get("id"))
                for cid in e.get(CONFLICT_KEY) or []:
                    if cid != keep.get("id") and cid not in (keep.get(CONFLICT_KEY) or []):
                        keep.setdefault(CONFLICT_KEY, []).append(cid)
            report["merged"].append({"kept": _brief(keep), "removed": [_brief(e) for e in others]})
        for a, b in pairs:
            if a.get("id") in drop or b.get("id") in drop or _dismissed(a, b):
                continue
            newer, older = (b, a) if int(b.get("timestamp") or 0) >= int(a.get("timestamp") or 0) else (a, b)
            if older.get("id") in (newer.get(CONFLICT_KEY) or []) or newer.get("id") in (older.get(CONFLICT_KEY) or []):
                continue
            newer.setdefault(CONFLICT_KEY, []).append(older.get("id"))
            report["conflicts"].append({"a": _brief(newer), "b": _brief(older)})
        if not report["merged"] and not report["conflicts"]:
            return report
        for e in entries:
            if e.get(CONFLICT_KEY):
                e[CONFLICT_KEY] = [c for c in e[CONFLICT_KEY] if c not in drop]
                if not e[CONFLICT_KEY]:
                    e.pop(CONFLICT_KEY)
        keep_entries = [e for e in entries if e.get("id") not in drop]
        job = f"memory-dedupe-{uuid.uuid4().hex[:12]}"
        cur = vault_history.current()
        author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "user"
        with vault_history.actor(author, session=cur.get("session"), job=job, reason="dedupe memories"):
            manager.save(keep_entries)
        for mid in drop:
            _vector_put(vector, mid, None)
        report["removed"] = len(drop)
        report["job"] = job if drop else None
        return report


def undo_dedupe(owner: Optional[str], job: str, *, manager=None, vector=None) -> Dict[str, Any]:
    """Restore pages a dedupe run changed. With ``manager`` + ``vector``, re-index restored memories."""
    from src.vault import history as vault_history
    if not str(job or "").startswith("memory-dedupe-"):
        raise vault_history.HistoryError("Not a memory dedupe run.")
    before = None
    if manager is not None and _vector_on(vector):
        try:
            before = {e.get("id"): e.get("text") for e in manager.load_all()}
        except Exception:
            before = None
    out = vault_history.undo(owner or None, job=job)
    if before is not None:
        try:
            for e in manager.load_all():
                if before.get(e.get("id")) != e.get("text") and str(e.get("text") or "").strip():
                    _vector_put(vector, e["id"], e["text"])
        except Exception as exc:
            logger.debug("Memory dedupe: re-indexing after undo failed: %s", exc)
    return out


# ── judged dedupe ─────────────────────────────────────────────────────────

def _text_pair_pool(sigs: List[Signature]) -> List[Tuple[int, int]]:
    """sorted (i, j) pairs that can pass the text test: same wording, or word overlap at the lowest text bar
    (compare's hits need one of them; prefix-filtered set join, rarest words first)."""
    import math
    from collections import Counter
    from src.constants import MEMORY_CONFLICT_TEXT, MEMORY_DEDUPE_CANDIDATE_TEXT, MEMORY_NEAR_DUP_TEXT
    n = len(sigs)
    floor = min(MEMORY_DEDUPE_CANDIDATE_TEXT, MEMORY_NEAR_DUP_TEXT, MEMORY_CONFLICT_TEXT)
    if floor <= 0:
        return [(i, j) for i in range(n) for j in range(i + 1, n)]
    found: set = set()
    by_flat: Dict[str, List[int]] = {}
    for i, sig in enumerate(sigs):
        if sig.flat:
            by_flat.setdefault(sig.flat, []).append(i)
    for idx in by_flat.values():
        found.update((idx[x], idx[y]) for x in range(len(idx)) for y in range(x + 1, len(idx)))
    freq = Counter(w for sig in sigs for w in sig.words)
    index: Dict[str, List[int]] = {}
    for i, sig in enumerate(sigs):
        if not sig.words:
            continue
        ordered = sorted(sig.words, key=lambda w: (freq[w], w))
        # overlap >= ceil(floor * size): prefixes of size - that + 1 must meet (epsilon: never too short)
        keep = len(ordered) - math.ceil(floor * len(ordered) - 1e-9) + 1
        near: set = set()
        for w in ordered[:max(1, keep)]:
            near.update(index.get(w, ()))
            index.setdefault(w, []).append(i)
        found.update((j, i) for j in near if _jaccard(sigs[j].words, sig.words) >= floor)
    return sorted(found)


def _candidate_pairs(mine: List[Dict[str, Any]], vector=None) -> List[Tuple[int, int]]:
    """Index pairs worth judging: rule match, word overlap or vector hit."""
    from src.constants import MEMORY_DEDUPE_CANDIDATE_TEXT, MEMORY_DEDUPE_CANDIDATE_VECTOR
    sigs = [signature(e.get("text")) for e in mine]
    pairs: List[Tuple[int, int]] = [
        (i, j) for i, j in _text_pair_pool(sigs)
        if compare(sigs[i], sigs[j]) or _jaccard(sigs[i].words, sigs[j].words) >= MEMORY_DEDUPE_CANDIDATE_TEXT]
    if _vector_on(vector):
        index = {e.get("id"): i for i, e in enumerate(mine)}
        for i, e in enumerate(mine):
            try:
                hits = vector.search(e.get("text") or "", k=8) or []
            except Exception as exc:
                logger.debug("Memory dedupe: vector search failed: %s", exc)
                break
            for h in hits:
                j = index.get(h.get("memory_id"))
                if j is not None and j != i and float(h.get("score") or 0) >= MEMORY_DEDUPE_CANDIDATE_VECTOR:
                    pairs.append((min(i, j), max(i, j)))
    return pairs


def _embedding_pairs(mine: List[Dict[str, Any]], vector) -> Optional[List[Tuple[int, int, float]]]:
    """all-pairs cosine candidates from owner's embeddings; None without."""
    from src.constants import (MEMORY_DEDUPE_CANDIDATE_VECTOR, MEMORY_DEDUPE_NEIGHBOUR_FLOOR,
                               MEMORY_DEDUPE_NEIGHBOURS)
    embed = getattr(vector, "embed", None)
    if not _vector_on(vector) or not callable(embed):
        return None
    try:
        vecs = embed([str(e.get("text") or "") for e in mine])
    except Exception as exc:
        logger.warning("Memory dedupe: embedding failed, candidates by meaning skipped: %s", exc)
        return None
    if not vecs or len(vecs) != len(mine):
        return None
    import numpy as np
    m = np.asarray(vecs, dtype=float)
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    m = m / norms
    from src.models.embeddings import calibrate
    from src.constants import MEMORY_DEDUPE_SIM_CELLS
    model = getattr(vector, "embedding_model", "")
    out: Dict[Tuple[int, int], float] = {}
    k = min(MEMORY_DEDUPE_NEIGHBOURS, len(mine) - 1)
    n = len(mine)
    rows = max(1, MEMORY_DEDUPE_SIM_CELLS // n)
    for start in range(0, n, rows):
        block = calibrate(m[start:start + rows] @ m.T, model)
        span = np.arange(block.shape[0])
        block[span, span + start] = -1.0
        hit_rows, hit_cols = np.nonzero(block >= MEMORY_DEDUPE_CANDIDATE_VECTOR)
        bounds = np.searchsorted(hit_rows, np.arange(block.shape[0] + 1)).tolist()
        hit_cols = hit_cols.tolist()
        near = np.argpartition(-block, k - 1, axis=1)[:, :k] if k > 0 else None
        for x in span.tolist():
            i, row = start + x, block[x]
            js = set(hit_cols[bounds[x]:bounds[x + 1]])
            if near is not None:
                js |= {int(j) for j in near[x] if row[j] >= MEMORY_DEDUPE_NEIGHBOUR_FLOOR}
            for j in js:
                key = (min(i, j), max(i, j))
                out[key] = max(out.get(key, -1.0), float(row[j]))
    return [(a, b, s) for (a, b), s in out.items()]


async def _candidates(mine: List[Dict[str, Any]], vector, call, owner) -> Tuple[List[Tuple], str, str]:
    """(pairs, how, note) for store too big for one judge call."""
    from src.memory import dedupe_judge
    from src.constants import MEMORY_DEDUPE_TOPIC_OVERLAP
    import asyncio

    def _scan():
        sigs = [signature(e.get("text")) for e in mine]
        return ([(a, b, 0.5 + 0.5 * _jaccard(sigs[a].words, sigs[b].words)) for a, b in _candidate_pairs(mine, None)],
                _embedding_pairs(mine, vector))
    pairs, emb = await asyncio.to_thread(_scan)
    if emb is not None:
        return pairs + emb, "meaning", ""
    try:
        subjects = await dedupe_judge.topics([f"[{_kind(e.get('kind'))}] {e.get('text')}" for e in mine],
                                             what="saved memories about a user", owner=owner, call=call)
    except dedupe_judge.JudgeFailed as exc:
        return pairs, "words", (f"{exc}; only memories sharing words were compared, rewordings with no "
                                "word in common were not looked for")
    words = [signature(t).words if t else frozenset() for t in subjects]
    by_word: Dict[str, List[int]] = {}
    for i, ws in enumerate(words):
        for w in ws:
            by_word.setdefault(w, []).append(i)
    seen: set = set()
    for idx in by_word.values():
        for x in range(len(idx)):
            for y in range(x + 1, len(idx)):
                a, b = idx[x], idx[y]
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                sim = 1.0 if subjects[a] == subjects[b] else _jaccard(words[a], words[b])
                if sim >= MEMORY_DEDUPE_TOPIC_OVERLAP:
                    pairs.append((a, b, sim))
    return pairs, "subjects", ""


def _lowest_source(group: List[Dict[str, Any]]) -> Any:
    return min((e.get("source") for e in group), key=_rank)


async def dedupe_judged(manager, owner: Optional[str], *, vector=None, call=None) -> Dict[str, Any]:
    """Dedupe action: model judges duplicates and conflicts. Raises MemoryStoreUnreadable."""
    from src.memory import dedupe_judge
    from src.vault import history as vault_history
    from src.constants import DEDUPE_JUDGE_BATCH, DEDUPE_NO_MODEL_NOTE
    from src.memory.store import MEMORY_STORE_LOCK
    call = call or dedupe_judge.model_call(owner)
    if call is None:
        report = dedupe(manager, owner, vector=vector)
        report.update(mode="text", note=DEDUPE_NO_MODEL_NOTE)
        return report
    snapshot = sorted(_live(manager.load_all_for_update(), owner), key=lambda e: int(e.get("timestamp") or 0))
    how, pre_note = "whole", ""
    pairs: Any = ()
    if len(snapshot) > DEDUPE_JUDGE_BATCH:
        pairs, how, pre_note = await _candidates(snapshot, vector, call, owner)
    plan, unchecked = dedupe_judge.batches(len(snapshot), pairs)
    verdicts: List[Tuple[str, List[Dict[str, Any]], Dict[str, Any]]] = []
    failed = ""
    stats: Dict[str, int] = {"dropped": 0}
    judged_calls = 0
    for idx in plan:
        group = [snapshot[i] for i in idx]
        try:
            found = await dedupe_judge.judge(
                [f"[{_kind(e.get('kind'))}] {e.get('text')}" for e in group],
                what="saved memories about a user", owner=owner, call=call,
                kinds=[_kind(e.get("kind")) for e in group], stats=stats,
                rules="Memories of different kinds can still be duplicates; pick the kind that fits best.")
        except dedupe_judge.JudgeFailed as exc:
            failed = str(exc)
            logger.warning("Memory dedupe: judge failed after %d of %d call(s): %s", judged_calls, len(plan), exc)
            break
        judged_calls += 1
        for g in found:
            verdicts.append((g["verdict"], [group[i] for i in g["members"]], g))
    if failed and not judged_calls:
        report = dedupe(manager, owner, vector=vector)
        report.update(mode="text", failed=failed, total=len(snapshot),
                      note=f"model failed ({failed}) — text match only; rewordings and other kinds "
                           "were NOT checked")
        return report
    checked = {i for idx in plan[:judged_calls] for i in idx}
    report: Dict[str, Any] = {"merged": [], "conflicts": [], "removed": 0, "job": None, "mode": "model",
                              "checked": len(checked), "unchecked": len(snapshot) - len(checked) if failed
                              else unchecked, "total": len(snapshot), "candidates": how,
                              "dropped": stats["dropped"], "skipped": 0}
    notes = []
    if failed:
        report["failed"] = failed
        notes.append(f"model stopped part way ({failed}); {len(plan) - judged_calls} of {len(plan)} "
                     "batch(es) were not checked")
    if pre_note:
        notes.append(pre_note)
    if stats["dropped"]:
        notes.append(f"{stats['dropped']} group(s) the model named had no usable merged wording or items "
                     "and were left alone")
    if notes:
        report["note"] = "; ".join(notes)
    seen_text = {e.get("id"): e.get("text") for e in snapshot}
    changed: Dict[str, str] = {}
    drop: set = set()
    with MEMORY_STORE_LOCK:
        entries = manager.load_all_for_update()
        live = {e.get("id"): e for e in _live(entries, owner)}
        now = int(time.time())
        for verdict, members, g in verdicts:
            cur = [live.get(m.get("id")) for m in members]
            if any(c is None or c.get("text") != seen_text.get(c.get("id")) or c.get("id") in drop for c in cur):
                report["skipped"] += 1
                continue
            if verdict == "conflict":
                a, b = cur
                newer, older = (b, a) if int(b.get("timestamp") or 0) >= int(a.get("timestamp") or 0) else (a, b)
                if _dismissed(a, b) or older.get("id") in (newer.get(CONFLICT_KEY) or []) \
                        or newer.get("id") in (older.get(CONFLICT_KEY) or []):
                    continue
                newer.setdefault(CONFLICT_KEY, []).append(older.get("id"))
                report["conflicts"].append({"a": _brief(newer), "b": _brief(older), "reason": g.get("reason")})
                continue
            keep = _keeper(cur)
            others = [e for e in cur if e is not keep]
            before = keep.get("text")
            mixed = len({_rank(e.get("source")) for e in cur}) > 1
            keep["uses"] = sum(int(e.get("uses") or 0) for e in cur)
            keep["used"] = sum(int(e.get("used") or 0) for e in cur)
            if g.get("kind"):
                keep["kind"] = g["kind"]
            if g["text"] != before:
                keep["text"] = g["text"]
                keep["timestamp"] = now
                changed[keep["id"]] = g["text"]
                if mixed:
                    keep["source"] = _lowest_source(cur)
            for e in others:
                drop.add(e.get("id"))
                for cid in e.get(CONFLICT_KEY) or []:
                    if cid != keep.get("id") and cid not in (keep.get(CONFLICT_KEY) or []):
                        keep.setdefault(CONFLICT_KEY, []).append(cid)
            report["merged"].append({"kept": _brief(keep), "before": before,
                                     "removed": [_brief(e) for e in others], "reason": g.get("reason")})
        if not report["merged"] and not report["conflicts"]:
            return report
        for e in entries:
            if e.get(CONFLICT_KEY):
                e[CONFLICT_KEY] = [c for c in e[CONFLICT_KEY] if c not in drop]
                if not e[CONFLICT_KEY]:
                    e.pop(CONFLICT_KEY)
        job = f"memory-dedupe-{uuid.uuid4().hex[:12]}"
        cur_actor = vault_history.current()
        author = cur_actor.get("author") if cur_actor.get("author") in vault_history.AUTHORS else "user"
        with vault_history.actor(author, session=cur_actor.get("session"), job=job, reason="dedupe memories"):
            manager.save([e for e in entries if e.get("id") not in drop])
    for mid in drop:
        _vector_put(vector, mid, None)
    for mid, text in changed.items():
        _vector_put(vector, mid, text)
    report["removed"] = len(drop)
    report["job"] = job if (drop or changed) else None
    return report


def coverage(report: Dict[str, Any]) -> str:
    """Coverage note ("" when whole store judged)."""
    total = report.get("total")
    if report.get("mode") == "text":
        return "text match only"
    checked, unchecked = int(report.get("checked") or 0), int(report.get("unchecked") or 0)
    how = {"meaning": "candidates by meaning", "subjects": "candidates by subject",
           "words": "candidates by shared words only"}.get(report.get("candidates") or "")
    if report.get("candidates") in (None, "whole") and not unchecked:
        return ""
    out = f"model checked {checked}" + (f" of {total}" if total else "") + " memories"
    if how:
        out += f" ({how})"
    if unchecked and not report.get("failed"):
        out += f"; {unchecked} not checked: call cap"
    return out


def summary(report: Dict[str, Any]) -> str:
    """One line for Activity / tool result. Failed check leads."""
    n = int(report.get("removed") or 0)
    lead = "Dedupe incomplete" if report.get("failed") else "Dedupe"
    out = f"{lead}: merged {n} duplicate memor{'y' if n == 1 else 'ies'}"
    if report.get("conflicts"):
        out += f", flagged {len(report['conflicts'])} conflict(s)"
    out += "."
    extra = "; ".join(x for x in (report.get("note"), coverage(report) if report.get("mode") != "text" else "")
                      if x)
    if extra:
        out += f" ({extra})"
    return out


def record_run(owner: Optional[str], report: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Record changing Dedupe as a "Memory: Dedupe" run (Activity, Undo). Returns run view or None."""
    if not report.get("job"):
        return None
    from src.data import housekeeping_runs as hr
    items, undo = run_changes(owner, report)
    rec = hr.new_record("memory", items, undo)
    return hr.record_run(owner, "consolidate_memory", rec, result=summary(report))


def run_changes(owner: Optional[str], report: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(run items, undo steps) of dedupe report."""
    from src.data import housekeeping_runs as hr
    from src.vault import memories as vault_memories
    items: List[Dict[str, Any]] = []
    for g in report.get("merged") or []:
        kept = g["kept"].get("text")
        if g.get("before") is not None and g["before"] != kept:
            items.append(hr.item("updated", kept, before=g["before"], after=kept, kind="memory"))
        for r in g.get("removed") or []:
            items.append(hr.item("removed", r.get("text"), before=f"duplicate of: {kept}", kind="memory"))
    undo = [{"op": "vault_job", "owner": vault_memories._owner_key(owner), "job": report["job"],
             "reindex": "memory"}] if report.get("job") else []
    return items, undo


# ── conflicts ─────────────────────────────────────────────────────────────

def conflicts(entries: List[Dict[str, Any]], owner: Optional[str]) -> List[Dict[str, Any]]:
    """Owner's open conflicts: ``[{"a": newer, "b": older}]``."""
    mine = _live(entries, owner)
    by_id = {e.get("id"): e for e in mine}
    out = []
    for e in mine:
        for cid in e.get(CONFLICT_KEY) or []:
            other = by_id.get(cid)
            if other is not None and not _dismissed(e, other):
                out.append({"a": _brief(e), "b": _brief(other)})
    return out


def resolve_conflict(manager, owner: Optional[str], a_id: str, b_id: str, keep: str, *, vector=None) -> Dict[str, Any]:
    """Resolve conflict: ``keep`` "a"/"b" deletes other; "both" clears flag."""
    from src.memory.store import MEMORY_STORE_LOCK
    if keep not in ("a", "b", "both"):
        raise ValueError("keep must be a, b or both")
    with MEMORY_STORE_LOCK:
        entries = manager.load_all_for_update()
        mine = {e.get("id"): e for e in _live(entries, owner)}
        a, b = mine.get(a_id), mine.get(b_id)
        if a is None or b is None:
            raise KeyError("memory not found")
        for x, y in ((a, b), (b, a)):
            flags = [c for c in (x.get(CONFLICT_KEY) or []) if c != y.get("id")]
            if flags:
                x[CONFLICT_KEY] = flags
            else:
                x.pop(CONFLICT_KEY, None)
        removed = None
        if keep == "both":
            a.setdefault(CONFLICT_OK_KEY, [])
            if b_id not in a[CONFLICT_OK_KEY]:
                a[CONFLICT_OK_KEY].append(b_id)
        else:
            removed = b_id if keep == "a" else a_id
            entries = [e for e in entries if e.get("id") != removed]
        manager.save(entries)
        if removed:
            _vector_put(vector, removed, None)
        return {"ok": True, "removed": removed}
