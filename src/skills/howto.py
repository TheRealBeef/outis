"""The how-to channel of per-turn recall.

Functions are matched by applicability: the request against each eligible skill's ``when`` (its
``when_to_use``; the description when it has none), never its body. BM25 over ``when`` + meaning
(calibrated) over ``when`` alone, fused by RRF; bar: meaning >= ``skill_semantic_threshold`` or a
distinctive shared word, and a word-only hit also needs meaning >= ``knowledge_word_only_floor`` while
vectors are up. Lines: name + when + how to open, best last; the body comes with ``request_tools``.
"""
from __future__ import annotations

import logging
import math
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

HEADER = "## How-tos matching this request"
INTRO = ("Matched by when to use (best last); none has to be used. One fits the task: open it before the work "
         "with request_tools {\"skills\": [\"<name>\"]} (or manage_skills action=view) and cite it as `name`.")


def when_text(skill: Dict[str, Any]) -> str:
    return " ".join(str(skill.get("when_to_use") or skill.get("description") or "").split())


def _floor() -> float:
    from src.vault import recall as vault_recall
    return vault_recall.word_only_floor()


def _semantic(query: str, skills: List[Dict[str, Any]]) -> Dict[int, float]:
    from src.settings.specs import read
    if not read("skill_semantic_retrieval"):
        return {}
    try:
        from src.skills.index import semantic_skill_scores
        return semantic_skill_scores(query, skills, text_of=lambda sk: f"Use when: {when_text(sk)}")
    except Exception as exc:
        logger.debug("how-to meaning scores unavailable: %s", exc)
        return {}


def score(query: str, skills: Iterable[Dict[str, Any]], *, scores: Optional[Dict[str, Dict]] = None
          ) -> List[Dict[str, Any]]:
    """``[{skill, score, via, meaning, words}]`` that clear the bar, best first. ``scores``: per name
    ``{lexical, semantic, lexical_threshold, semantic_threshold, matched, via}`` (skills editor)."""
    from src.constants import MEMORY_RRF_K
    from src.memory.context import COMMON_WORD_MIN_DOCS, COMMON_WORD_SHARE, MIN_MATCHED_IDF, _content_tokens, _ranks
    from src.settings.specs import read
    pool = [s for s in skills or () if isinstance(s, dict) and s.get("name") and when_text(s)]
    if not pool or not str(query or "").strip():
        return []
    toks = [set(_content_tokens(when_text(s))) for s in pool]
    n = len(pool)
    df: Counter = Counter(t for ts in toks for t in ts)
    q = _content_tokens(query)
    if n >= COMMON_WORD_MIN_DOCS:
        q = [t for t in q if df.get(t, 0) <= COMMON_WORD_SHARE * n]
    qset = set(q)

    def idf(t: str) -> float:
        return math.log((n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5) + 1)

    avg = max(sum(len(t) for t in toks) / n, 1)
    words: Dict[int, float] = {}
    matched_idf: Dict[int, float] = {}
    for i, ts in enumerate(toks):
        hit = [t for t in qset if t in ts]
        if not hit:
            continue
        matched_idf[i] = sum(idf(t) for t in hit)
        words[i] = sum(idf(t) * 2.5 / (1 + 1.5 * (0.25 + 0.75 * len(ts) / avg)) for t in hit)
    meaning = _semantic(query, pool)
    has_vec = bool(meaning)
    thr = float(read("skill_semantic_threshold"))
    floor = _floor()
    w_rank = _ranks({str(i): v for i, v in words.items()})
    m_rank = _ranks({str(i): v for i, v in meaning.items() if v > 0})
    out = []
    for i, sk in enumerate(pool):
        m = meaning.get(i)
        by_meaning = has_vec and m is not None and m >= thr
        by_words = i in matched_idf and (n < COMMON_WORD_MIN_DOCS or matched_idf[i] >= MIN_MATCHED_IDF)
        # word-only: meaning must clear the lower floor too while vectors are up (distractors)
        if by_words and not by_meaning and has_vec and m is not None and floor > 0 and m < floor:
            by_words = False
        via = [v for v, on in (("meaning", by_meaning), ("terms", by_words)) if on]
        if scores is not None:
            scores[sk["name"]] = {"lexical": round(matched_idf.get(i, 0.0), 3),
                                  "semantic": round(m, 3) if m is not None else -1.0,
                                  "lexical_threshold": MIN_MATCHED_IDF, "semantic_threshold": thr,
                                  "word_only_floor": floor, "matched": bool(via), "via": via}
        if not via:
            continue
        rrf = sum(1.0 / (MEMORY_RRF_K + r + 1) for r in (w_rank.get(str(i)), m_rank.get(str(i))) if r is not None)
        out.append({"skill": sk, "score": rrf, "via": via, "meaning": m, "words": words.get(i, 0.0)})
    out.sort(key=lambda h: (-h["score"], str(h["skill"].get("name") or "")))
    return out


def match(query: str, skills: Iterable[Dict[str, Any]], *, max_items: int,
          scores: Optional[Dict[str, Dict]] = None) -> List[Dict[str, Any]]:
    """Matched skills, best first, at most ``max_items`` (0 = none)."""
    if max_items <= 0:
        return []
    return [h["skill"] for h in score(query, skills, scores=scores)[:max_items]]


def lines(matched: Iterable[Dict[str, Any]]) -> List[str]:
    """The how-to block (leading empty line): one line per skill, best last. Outside-sourced skills show
    the index note instead of their own words."""
    from src.skills.injection import OUTSIDE_INDEX_NOTE, skill_from_outside
    rows = list(matched or ())
    if not rows:
        return []
    out = ["", HEADER, INTRO]
    for sk in reversed(rows):
        when = OUTSIDE_INDEX_NOTE if skill_from_outside(sk) else when_text(sk)
        out.append(f"- `{sk['name']}`: {when}")
    return out
