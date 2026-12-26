"""Research source classification and claim checks.

Model may downgrade, never upgrade a known domain (untrusted text).
"""
from __future__ import annotations

import json
import logging
import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.constants import (
    RESEARCH_CLAIMS_PER_SOURCE, RESEARCH_SLOP_FORCE_SCORE, RESEARCH_SOURCE_CLASS_WEIGHTS,
    RESEARCH_SOURCE_CLASSES, RESEARCH_SOURCE_DOMAINS_FILE,
)

logger = logging.getLogger(__name__)

CONFIDENCE_LEVELS = {"high": 0.9, "medium": 0.6, "low": 0.3}
LOW_CONFIDENCE = CONFIDENCE_LEVELS["low"]
_TRUSTED_DOMAIN_CLASSES = ("academic", "primary")

_CLASS_ALIASES = {
    "official": "primary", "government": "primary", "standard": "primary", "documentation": "primary",
    "scholarly": "academic", "scientific": "academic", "paper": "academic", "journal": "academic",
    "community": "forum", "discussion": "forum", "q&a": "forum",
    "commercial": "commercial_vendor", "vendor": "commercial_vendor", "shop": "commercial_vendor",
    "store": "commercial_vendor", "marketing": "commercial_vendor", "affiliate": "commercial_vendor",
    "slop": "ai_slop", "content_farm": "ai_slop", "seo": "ai_slop", "ai_generated": "ai_slop",
    "blog": "secondary", "analysis": "secondary", "encyclopedia": "secondary",
    "press": "news", "journalism": "news",
}

_JSONLD_CLASSES = {
    "newsarticle": "news", "reportagenewsarticle": "news", "analysisnewsarticle": "news",
    "scholarlyarticle": "academic", "medicalscholarlyarticle": "academic", "dataset": "academic",
    "product": "commercial_vendor", "offer": "commercial_vendor", "aggregateoffer": "commercial_vendor",
    "qapage": "forum", "discussionforumposting": "forum",
}

_SLOP_PHRASES = (
    "delve", "in today's fast-paced", "in today's digital", "in the ever-evolving", "it's important to note",
    "it is important to note", "in conclusion,", "unlock the power", "game-changer", "navigating the",
    "a testament to", "plays a crucial role", "whether you're a", "look no further", "in this article, we",
    "seamlessly", "elevate your", "the world of", "embark on", "harness the power", "ever-changing landscape",
    "it's worth noting", "furthermore,", "moreover,", "rest assured",
)
_AFFILIATE_MARKERS = (
    "as an amazon associate", "affiliate link", "affiliate commission", "we may earn a commission",
    "rel=\"sponsored\"", "rel=sponsored", "sponsored post", "tag=", "partner links",
)
_CART_MARKERS = ("add to cart", "add to basket", "buy now", "dodaj do koszyka", "free shipping", "in stock")
_BEST_TITLE_RE = re.compile(r"\b(best|top)\s+\d*\s*[\w\s-]{0,40}\b(?:in|for)\s+20\d\d\b", re.I)
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"<>]+", re.I)
_YEAR_RE = re.compile(r"\b(19|20)\d\d\b")
_WORD_RE = re.compile(r"[A-Za-zÀ-ÿ0-9'’-]+")
_SPACE_RE = re.compile(r"\s+")


@dataclass
class SourceClass:
    cls: str
    score: int
    reasons: List[str] = field(default_factory=list)
    slop_score: float = 0.0
    domain_class: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {"source_class": self.cls, "score": self.score, "class_reasons": list(self.reasons),
                "slop_score": round(self.slop_score, 2)}


# ── domains ───────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def load_domains(path: str = RESEARCH_SOURCE_DOMAINS_FILE) -> Dict[str, List[str]]:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        logger.warning("research source domains unreadable (%s); no domain priors", exc)
        return {}
    return {k: [str(x).lower() for x in v] for k, v in data.items()
            if isinstance(v, list) and not k.startswith("_")}


def host_of(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or ""))
    return (parsed.netloc or "").lower().split("@")[-1].split(":")[0].removeprefix("www.")


def _host_matches(host: str, entry: str) -> bool:
    return host == entry or host.endswith("." + entry)


def domain_class(url: str, domains: Optional[Dict[str, List[str]]] = None) -> Tuple[Optional[str], str]:
    """(class, reason) from the domain lists, or (None, "")."""
    domains = load_domains() if domains is None else domains
    host = host_of(url)
    if not host:
        return None, ""
    parsed = urllib.parse.urlparse(str(url or ""))
    host_path = host + (parsed.path or "").lower()
    for entry in domains.get("ai_slop", []):
        if "/" in entry and host_path.startswith(entry) or "/" not in entry and _host_matches(host, entry):
            return "ai_slop", f"domain {host} is a known content farm"
    for cls in ("academic", "primary", "news", "forum", "commercial_vendor"):
        for entry in domains.get(cls, []):
            if _host_matches(host, entry):
                return cls, f"domain {entry} is listed as {cls.replace('_', ' ')}"
    for cls in ("academic", "primary"):
        for suffix in domains.get(f"{cls}_suffixes", []):
            if host.endswith(suffix):
                return cls, f"domain suffix {suffix} ({cls})"
    for marker in domains.get("forum_markers", []):
        if host.startswith(marker) or f".{marker}" in f".{host}":
            return "forum", f"host {host} looks like a forum"
    return None, ""


def class_weight(cls: str, policy: Any = None) -> int:
    if policy is not None and hasattr(policy, "weight"):
        return int(policy.weight(cls))
    return int(RESEARCH_SOURCE_CLASS_WEIGHTS.get(cls, RESEARCH_SOURCE_CLASS_WEIGHTS.get("unknown", 40)))


def normalize_class(value: Any) -> Optional[str]:
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not text:
        return None
    if text in RESEARCH_SOURCE_CLASSES:
        return text
    return _CLASS_ALIASES.get(text) or _CLASS_ALIASES.get(text.replace("_", " "))


# ── page features ─────────────────────────────────────────────────────────
def page_features(text: str, meta: Optional[Dict[str, Any]] = None, title: str = "") -> List[Tuple[str, str]]:
    """Class hints from the page: [(class, reason)], strongest first."""
    meta = meta or {}
    hints: List[Tuple[str, str]] = []
    for raw_type in meta.get("jsonld_types") or []:
        cls = _JSONLD_CLASSES.get(str(raw_type).lower())
        if cls:
            hints.append((cls, f"page metadata type {raw_type}"))
    low = (text or "").lower()
    head = low[:20000]
    dois = len(set(_DOI_RE.findall(head)))
    if dois >= 2 or (dois and "abstract" in head[:4000]):
        hints.append(("academic", f"{dois} DOI reference(s) in the page"))
    affiliate = [m for m in _AFFILIATE_MARKERS if m in head]
    if affiliate:
        hints.append(("commercial_vendor", "affiliate/sponsored marker: " + affiliate[0]))
    carts = [m for m in _CART_MARKERS if m in head]
    if len(carts) >= 2:
        hints.append(("commercial_vendor", "shop/cart blocks on the page"))
    return hints


# ── AI-text heuristics ────────────────────────────────────────────────────
def slop_score(text: str, *, title: str = "", meta: Optional[Dict[str, Any]] = None) -> Tuple[float, List[str]]:
    """Deterministic 0-1 generated-filler estimate, with reasons."""
    text = str(text or "")
    words = _WORD_RE.findall(text)
    n = len(words)
    if n < 80:
        return 0.0, []
    low = text.lower()
    reasons: List[str] = []
    score = 0.0
    per_k = 1000.0 / n
    phrase_hits = sum(low.count(p) for p in _SLOP_PHRASES)
    phrase_rate = phrase_hits * per_k
    if phrase_rate >= 2.0:
        score += min(0.45, 0.12 * phrase_rate)
        reasons.append(f"stock AI phrases ({phrase_hits} hits)")
    if _BEST_TITLE_RE.search(title or ""):
        score += 0.15
        reasons.append("'best X in <year>' title")
    faq_heads = len(re.findall(r"(?im)^\s*(?:#+\s*)?(?:q:|faq|frequently asked questions|what is|how to|why is)\b", text))
    if faq_heads >= 6:
        score += 0.1
        reasons.append("templated FAQ blocks")
    meta = meta or {}
    if meta and meta.get("has_meta") and not meta.get("author") and not meta.get("published"):
        score += 0.05
        reasons.append("no author or date")
    specific = sum(1 for w in words if any(c.isdigit() for c in w)) + sum(
        1 for i, w in enumerate(words) if i and w[:1].isupper() and not words[i - 1].endswith((".", "!", "?")))
    specificity = specific * per_k
    if specificity < 25:
        score += 0.2
        reasons.append(f"low specificity ({specificity:.0f} numbers/names per 1000 words)")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 80]
    if len(paragraphs) >= 6:
        openers = [p.split()[0].lower() for p in paragraphs if p.split()]
        common = max((openers.count(o) for o in set(openers)), default=0)
        lengths = [len(p) for p in paragraphs]
        mean = sum(lengths) / len(lengths)
        spread = (sum((x - mean) ** 2 for x in lengths) / len(lengths)) ** 0.5 / (mean or 1)
        if common / len(paragraphs) >= 0.4 or spread < 0.15:
            score += 0.15
            reasons.append("repeated paragraph shapes")
    return min(1.0, round(score, 3)), reasons


# ── classification ────────────────────────────────────────────────────────
def classify_source(url: str = "", *, title: str = "", text: str = "", meta: Optional[Dict[str, Any]] = None,
                    retrieval: str = "", model_class: Any = None, model_reason: str = "",
                    summary: str = "", kind: str = "web", policy: Any = None,
                    published: str = "", time_sensitive: bool = False,
                    domains: Optional[Dict[str, List[str]]] = None) -> SourceClass:
    """Combine domain prior, page features, slop and model view."""
    reasons: List[str] = []
    if kind in ("library", "upload"):
        cls = "own_document"
        reasons.append("your own document" if kind == "library" else "your upload")
        if meta and meta.get("earlier_research"):
            reasons.append("earlier research")
        return SourceClass(cls, class_weight(cls, policy), reasons)

    prior, prior_reason = domain_class(url, domains)
    cls = prior or "unknown"
    if prior_reason:
        reasons.append(prior_reason)
    if prior is None:
        for hint_cls, hint_reason in page_features(text, meta, title):
            cls = hint_cls
            reasons.append(hint_reason)
            break
    else:
        for hint_cls, hint_reason in page_features(text, meta, title):
            if hint_cls == "commercial_vendor" and prior not in _TRUSTED_DOMAIN_CLASSES:
                cls = hint_cls
                reasons.append(hint_reason)
                break

    judged = normalize_class(model_class)
    if judged and judged != cls and judged != "own_document":
        if prior is None or class_weight(judged, policy) < class_weight(cls, policy):
            reasons.append(f"model: {(model_reason or judged).strip()[:160]}")
            cls = judged
        else:
            reasons.append(f"model said {judged}; kept the domain prior")
    elif judged and model_reason and judged == cls:
        reasons.append(f"model agrees: {model_reason.strip()[:160]}")

    slop, slop_reasons = slop_score(text, title=title, meta=meta)
    if slop >= RESEARCH_SLOP_FORCE_SCORE and prior not in _TRUSTED_DOMAIN_CLASSES and cls != "ai_slop":
        cls = "ai_slop"
        reasons.append(f"AI-text heuristics {slop:.2f}: " + ", ".join(slop_reasons[:3]))
    elif slop_reasons and slop >= 0.3:
        reasons.append(f"some AI-text signals ({slop:.2f})")

    if cls == "unknown":
        cls = "secondary"
        reasons.append("no stronger signal: secondary web source")

    score = class_weight(cls, policy)
    if (retrieval or "").lower() == "browser":
        score += 3
        reasons.append("browser-read")
    if not str(summary or "").strip() and not str(text or "").strip():
        score -= 15
        reasons.append("weak extraction")
    if time_sensitive and published:
        year = _YEAR_RE.search(str(published))
        if year and int(year.group(0)) < datetime.now().year - 2:
            score -= 10
            reasons.append(f"older source ({year.group(0)}) for a time-sensitive question")
    return SourceClass(cls, max(0, min(100, score)), reasons, slop, prior)


def source_included(source: Dict[str, Any], policy: Any = None) -> bool:
    """Policy + user override: does source reach writing?"""
    override = source.get("user_override")
    if override == "include":
        return True
    if override == "exclude":
        return False
    if source.get("agent_excluded"):
        return False
    exclude = list(getattr(policy, "exclude", ["ai_slop"]) if policy is not None else ["ai_slop"])
    min_score = int(getattr(policy, "min_score", 30) if policy is not None else 30)
    if source.get("source_class") in exclude:
        return False
    return int(source.get("score") or 0) >= min_score


def rescore(source: Dict[str, Any], policy: Any = None) -> Dict[str, Any]:
    """Rescore after user reclassification."""
    out = dict(source)
    cls = out.get("source_class") or "unknown"
    out["score"] = class_weight(cls, policy)
    out["included"] = source_included(out, policy)
    return out


# ── claims ────────────────────────────────────────────────────────────────
def normalize_ws(text: Any) -> str:
    return _SPACE_RE.sub(" ", str(text or "")).strip().lower()


def quote_verified(quote: str, page_text: str) -> bool:
    return _quote_in(quote, normalize_ws(page_text))


def _quote_in(quote: str, norm_page: str) -> bool:
    """``quote`` in already-normalized page text."""
    q = normalize_ws(quote).strip(" \"'“”‘’.…")
    if len(q) < 12:
        return False
    return q in norm_page


def _confidence(value: Any) -> float:
    if isinstance(value, (int, float)):
        return max(0.0, min(1.0, float(value)))
    return CONFIDENCE_LEVELS.get(str(value or "").strip().lower(), CONFIDENCE_LEVELS["medium"])


def normalize_claims(raw_claims: Any, *, page_text: str = "", summary: str = "", evidence: str = "",
                     limit: int = RESEARCH_CLAIMS_PER_SOURCE) -> List[Dict[str, Any]]:
    """Validated claims: {claim, quote, quote_verified, confidence, topic}."""
    claims: List[Dict[str, Any]] = []
    seen = set()
    norm: List[str] = []

    def verified_quote(quote: str) -> bool:
        if not norm:
            norm.append(normalize_ws(page_text))
        return _quote_in(quote, norm[0])
    for item in raw_claims if isinstance(raw_claims, list) else []:
        if isinstance(item, str):
            item = {"claim": item}
        if not isinstance(item, dict):
            continue
        claim = " ".join(str(item.get("claim") or item.get("text") or "").split())[:600]
        if len(claim) < 8 or claim.lower() in seen:
            continue
        seen.add(claim.lower())
        quote = " ".join(str(item.get("quote") or "").split())[:600]
        verified = bool(quote) and bool(page_text) and verified_quote(quote)
        confidence = _confidence(item.get("confidence"))
        if not verified:
            confidence = min(confidence, LOW_CONFIDENCE)
        topic = " ".join(str(item.get("topic") or "").split())[:80].lower() or "general"
        claims.append({"claim": claim, "quote": quote or None, "quote_verified": verified,
                       "confidence": round(confidence, 2), "topic": topic})
        if len(claims) >= limit:
            break
    if not claims:
        claim = " ".join(str(summary or "").split())[:600]
        if len(claim) >= 8:
            quote = " ".join(str(evidence or "").split())[:600]
            verified = bool(quote) and bool(page_text) and verified_quote(quote)
            claims.append({"claim": claim, "quote": quote or None, "quote_verified": verified,
                           "confidence": LOW_CONFIDENCE, "topic": "general", "fallback": True})
    return claims


def enrich_finding(finding: Dict[str, Any], *, page_text: str = "", meta: Optional[Dict[str, Any]] = None,
                   policy: Any = None, kind: str = "web", time_sensitive: bool = False,
                   claims_limit: int = RESEARCH_CLAIMS_PER_SOURCE) -> Dict[str, Any]:
    """Add claims + class fields to finding in place; returns it."""
    finding["claims"] = normalize_claims(
        finding.get("claims"), page_text=page_text,
        summary=str(finding.get("summary") or ""), evidence=str(finding.get("evidence") or ""),
        limit=claims_limit)
    result = classify_source(
        str(finding.get("url") or ""), title=str(finding.get("title") or ""), text=page_text, meta=meta,
        retrieval=str(finding.get("retrieval") or ""), model_class=finding.get("source_class"),
        model_reason=str(finding.get("class_reason") or ""), summary=str(finding.get("summary") or ""),
        kind=kind, policy=policy, published=str((meta or {}).get("published") or ""),
        time_sensitive=time_sensitive)
    finding["source_class"] = result.cls
    finding["class_reasons"] = result.reasons
    finding["class_score"] = result.score
    finding["slop_score"] = round(result.slop_score, 2)
    if meta and meta.get("published"):
        finding["published"] = str(meta["published"])[:40]
    return finding


def classes_summary(sources: Iterable[Dict[str, Any]]) -> str:
    """Planner prompt line: counts per class."""
    counts: Dict[str, int] = {}
    for s in sources:
        counts[s.get("source_class") or "unknown"] = counts.get(s.get("source_class") or "unknown", 0) + 1
    return ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "(none)"
