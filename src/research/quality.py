"""Research draft quality gates (lint + claim reviewer)."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src import constants as C
from src.research.cards import prose_view
from src.research.synth import (
    LABEL_RE, _is_factual, jaccard, progress_line, sentences, uncited_sentences, write_section_full,
)
from src.settings.read import setting, setting_bool

logger = logging.getLogger(__name__)

REWRITE_KINDS = frozenset({"wall", "structure", "uncited", "empty", "table", "shape", "subheading"})

_URL_RE = re.compile(r"(?<![\w(<\[/=\"'])https?://[^\s<>()\[\]\"'`]+")
_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_TASK_RE = re.compile(r"^\s*[-*+]\s+\[[ xX]\]\s+")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_HEAD_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_WORD_RE = re.compile(r"\b\w+\b")


# ── style ─────────────────────────────────────────────────────────────────
def resolved_style(spec: Any, draft: Optional[Dict[str, Any]] = None) -> str:
    """Draft writing style; "" = rules follow format."""
    if isinstance(getattr(type(spec), "resolved_style", None), property):
        return str(spec.resolved_style or "").strip().lower()
    for value in (getattr(spec, "resolved_style", None), getattr(spec, "style", None),
                  (draft or {}).get("resolved_style"), (draft or {}).get("style")):
        value = str(value or "").strip().lower()
        if value and value != "auto":
            return value
    return ""


def profile(fmt: str, style: str = "") -> Dict[str, Any]:
    """Lint thresholds for format + style (src/constants.py)."""
    shape = style if style in C.RESEARCH_LINT_SHAPES else (fmt if fmt in C.RESEARCH_LINT_SHAPES else "")
    para = C.RESEARCH_LINT_PARAGRAPH_WORDS
    words = para.get(style) or para.get(shape) or para.get(fmt) or para["default"]
    structure = (fmt in C.RESEARCH_LINT_STRUCTURED_FORMATS or bool(shape)) and style not in C.RESEARCH_LINT_PROSE_STYLES
    return {"format": fmt, "style": style, "shape": shape, "paragraph_words": words, "structure": structure,
            "structure_min_words": C.RESEARCH_LINT_STRUCTURE_MIN_WORDS, "empty_words": C.RESEARCH_LINT_EMPTY_WORDS}


# ── markdown blocks ───────────────────────────────────────────────────────
def _words(text: str) -> int:
    return len(_WORD_RE.findall(LABEL_RE.sub("", str(text or ""))))


def blocks(text: str) -> List[Dict[str, Any]]:
    """Blank-line blocks of a section, fences whole: [{kind, text}]."""
    out: List[Dict[str, Any]] = []
    cur: List[str] = []
    fence: Optional[str] = None

    def flush() -> None:
        if cur:
            out.append(_classify("\n".join(cur)))
            cur.clear()

    for line in str(text or "").splitlines():
        m = _FENCE_RE.match(line)
        if fence is not None:
            cur.append(line)
            if m and m.group(1) == fence and not line.strip()[3:].strip():
                head = re.match(r"\s*```\s*(card|chart)\b", cur[0])
                out.append({"kind": head.group(1) if head else "fence", "text": "\n".join(cur), "open": False})
                cur.clear()
                fence = None
            continue
        if m:
            flush()
            fence = m.group(1)
            cur.append(line)
            continue
        if not line.strip():
            flush()
            continue
        if _HEAD_RE.match(line):
            flush()
            out.append({"kind": "heading", "text": line.strip()})
            continue
        cur.append(line)
    if fence is not None:
        out.append({"kind": "fence", "text": "\n".join(cur), "open": True})
    else:
        flush()
    return out


def _classify(text: str) -> Dict[str, Any]:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    first = lines[0].lstrip() if lines else ""
    if all(ln.lstrip().startswith("|") for ln in lines):
        return {"kind": "table", "text": text}
    if first.startswith("!["):
        return {"kind": "image", "text": text}
    if first.startswith("*Image:"):
        return {"kind": "image", "text": text}
    if first.startswith(">"):
        return {"kind": "quote", "text": text}
    if lines and _LIST_RE.match(lines[0]):
        return {"kind": "list", "text": text}
    return {"kind": "prose", "text": text}


def _cells(row: str) -> int:
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return len(re.split(r"(?<!\\)\|", row))


def _table_ok(text: str) -> bool:
    rows = [ln for ln in text.splitlines() if ln.strip()]
    if len(rows) < 2 or not re.fullmatch(r"\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*", rows[1]):
        return False
    width = _cells(rows[0])
    return all(_cells(r) == width for r in rows)


def _norm_heading(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s?]", " ", str(text or "").lower()).split()).rstrip("?").strip()


# ── deterministic fixes ───────────────────────────────────────────────────
def _link_for(url: str) -> Tuple[str, str]:
    """(markdown link, trailing punctuation) for raw URL."""
    tail = ""
    while url and url[-1] in ".,;:!?":
        tail = url[-1] + tail
        url = url[:-1]
    host = re.sub(r"^https?://(?:www\.)?", "", url).split("/")[0] or url
    return f"[{host}]({url})", tail


def _outside_code(text: str, fn: Callable[[str], str]) -> str:
    parts = re.split(r"(`[^`\n]*`)", text)
    return "".join(p if i % 2 else fn(p) for i, p in enumerate(parts))


def _has_raw_url(text: str) -> bool:
    return any(_URL_RE.search(p) for i, p in enumerate(re.split(r"(`[^`\n]*`)", text)) if not i % 2)


def fix_raw_urls(text: str) -> Tuple[str, int]:
    """Raw URLs outside fences / code / links -> [host](url)."""
    count = 0

    def sub(chunk: str) -> str:
        nonlocal count

        def repl(m: re.Match) -> str:
            nonlocal count
            link, tail = _link_for(m.group(0))
            count += 1
            return link + tail
        return _URL_RE.sub(repl, chunk)

    out = []
    for b in blocks(text):
        out.append(b["text"] if b["kind"] in ("fence", "chart") else _outside_code(b["text"], sub))
    return ("\n\n".join(out) if count else text), count


def close_fences(text: str) -> Tuple[str, int]:
    bs = blocks(text)
    if bs and bs[-1]["kind"] == "fence" and bs[-1].get("open"):
        fence = _FENCE_RE.match(bs[-1]["text"].splitlines()[0]).group(1)
        return text.rstrip() + "\n" + fence, 1
    return text, 0


# ── lint ──────────────────────────────────────────────────────────────────
def lint_section(sec: Dict[str, Any], prof: Dict[str, Any], *, labels: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """One section's findings: [{kind, message, fixable}]."""
    text = str(sec.get("text") or "")
    personal = bool(sec.get("personal"))
    heading = str(sec.get("heading") or "")
    bs = blocks(text)
    found: List[Dict[str, Any]] = []

    def flag(kind: str, message: str) -> None:
        found.append({"kind": kind, "message": message, "fixable": kind in REWRITE_KINDS})

    prose_words = sum(_words(prose_view(b["text"]) if b["kind"] == "card" else b["text"])
                      for b in bs if b["kind"] in ("prose", "list", "table", "quote", "card"))
    if prose_words < prof["empty_words"]:
        flag("empty", f"section has almost no text ({prose_words} words); write it out from its findings")
        return found
    limit = prof["paragraph_words"]
    for b in bs:
        if b["kind"] == "prose" and _words(b["text"]) > limit:
            flag("wall", f"a paragraph of {_words(b['text'])} words (limit about {limit}): split it, or turn "
                         "parallel points into a list")
    structured = any(b["kind"] in ("list", "table", "heading", "fence", "card", "chart") for b in bs)
    prose_part = prof["shape"] in C.RESEARCH_FRAMED_FORMATS and sec.get("kind") in C.RESEARCH_LINT_PROSE_PART_KINDS
    if prof["structure"] and not personal and not prose_part and not structured \
            and prose_words >= prof["structure_min_words"]:
        flag("structure", f"{prose_words} words of plain paragraphs: add ### subheadings, a bullet list or a "
                          "table where the content has parts or compares items")
    if labels and not personal:
        for b in bs:
            if b["kind"] in ("prose", "list", "quote", "card") and not LABEL_RE.search(b["text"]):
                uncited = uncited_sentences(b["text"])
                if uncited:
                    flag("uncited", "a factual paragraph with no [S#] label: " + uncited[0][:140])
    for b in bs:
        if b["kind"] == "fence" and b.get("open"):
            flag("fence", "a code fence is never closed")
        if b["kind"] == "table" and not _table_ok(b["text"]):
            flag("table", "a Markdown table is broken (header separator row missing or rows with a different "
                          "number of cells)")
    subs = [_norm_heading(_HEAD_RE.match(b["text"]).group(2)) for b in bs if b["kind"] == "heading"]
    seen = set()
    for s in subs:
        if s and (s in seen or (s == _norm_heading(heading))):
            flag("subheading", f"subheading \"{s}\" repeats {'another subheading' if s in seen else 'the section heading'}")
        seen.add(s)
    if any(b["kind"] not in ("fence", "chart") and _has_raw_url(b["text"]) for b in bs):
        flag("raw_url", "raw URL in the text instead of a link")
    found += _shape_issues(sec, bs, prof)
    return found


def _shape_issues(sec: Dict[str, Any], bs: List[Dict[str, Any]], prof: Dict[str, Any]) -> List[Dict[str, Any]]:
    shape = prof["shape"]
    if not shape or sec.get("personal"):
        return []
    heading = _norm_heading(sec.get("heading"))
    out: List[Dict[str, Any]] = []

    def flag(message: str, kind: str = "shape") -> None:
        out.append({"kind": kind, "message": message, "fixable": kind in REWRITE_KINDS})

    lists = [b for b in bs if b["kind"] == "list"]
    if shape == "checklist" and heading in C.RESEARCH_LINT_CHECKLIST_HEADINGS:
        if not any(_TASK_RE.match(ln) for b in lists for ln in b["text"].splitlines()):
            flag("the steps must be a Markdown task list ('- [ ] step'), one action per item")
    elif shape == "faq":
        if not str(sec.get("heading") or "").strip().endswith("?"):
            flag("the section heading is not a question", kind="heading")
    elif shape == "comparison_table" and heading in C.RESEARCH_LINT_TABLE_HEADINGS:
        if not any(b["kind"] == "table" for b in bs):
            flag("the comparison must be a Markdown table: one row per option, one column per criterion")
    elif shape == "slide_outline":
        items = [ln for b in lists for ln in b["text"].splitlines() if _LIST_RE.match(ln)]
        lo, hi = C.RESEARCH_LINT_SLIDE_BULLETS
        if not lo <= len(items) <= hi:
            flag(f"a slide has {len(items)} bullets; use {lo}-{hi} short bullets")
        if not re.search(r"(?im)^\s*\**speaker notes", "\n".join(b["text"] for b in bs)):
            flag("the slide has no 'Speaker notes:' line")
    elif shape == "digest" and not lists:
        flag("a digest is one bullet per item (what happened + why it matters)")
    elif shape in C.RESEARCH_FRAMED_FORMATS:
        prose = [b for b in bs if b["kind"] == "prose"]
        if sec.get("kind") in C.RESEARCH_LINT_PROSE_PART_KINDS:
            if lists or any(b["kind"] == "heading" for b in bs):
                flag(f"\"{sec.get('heading')}\" is written as paragraphs: no bullets and no subheadings")
            if shape == "literature_review" and sec.get("kind") == "lead" and len(prose) > 1:
                flag("the abstract is a single paragraph")
        elif not sec.get("kind") and lists and not prose:
            flag("write the section as detailed paragraphs; a list may support them but not replace them")
    return out


def lint_sections(sections: List[Dict[str, Any]], prof: Dict[str, Any], *,
                  labels: Sequence[str] = ()) -> Dict[int, List[Dict[str, Any]]]:
    """Findings per section index, incl. duplicate headings."""
    out: Dict[int, List[Dict[str, Any]]] = {}
    for i, sec in enumerate(sections):
        got = lint_section(sec, prof, labels=labels)
        if got:
            out[i] = got
    seen: Dict[str, int] = {}
    for i, sec in enumerate(sections):
        key = _norm_heading(sec.get("heading"))
        if not key:
            continue
        if key in seen or any(jaccard(key, k) >= C.RESEARCH_LINT_HEADING_JACCARD for k in seen):
            out.setdefault(i, []).append({"kind": "duplicate_heading", "fixable": False,
                                          "message": f"heading \"{sec.get('heading')}\" repeats an earlier one"})
        seen.setdefault(key, i)
    return out


def _fixable(found: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [f for f in found if f.get("fixable")]


async def lint_and_fix(llm, question: str, spec: Any, sections: List[Dict[str, Any]],
                       findings_by_id: Dict[str, Dict[str, Any]], labels: Sequence[str], *, budget: int,
                       feedback: str = "", untrusted_feedback: str = "", style: str = "",
                       emit: Optional[Callable[..., None]] = None) -> Dict[str, Any]:
    """Lint, fix raw URLs / fences, one rewrite per fixable section.

    Rewrite kept only if it lints better. Returns lint report.
    """
    prof = profile(getattr(spec, "format", "full_report"), style)
    fixed = 0
    for sec in sections:
        text, n = fix_raw_urls(sec.get("text") or "")
        text, m = close_fences(text)
        if n or m:
            sec["text"] = text
            fixed += n + m
    before = lint_sections(sections, prof, labels=labels)
    rewritten: List[str] = []
    kept: List[str] = []
    todo = []
    for idx in sorted(before):
        sec = sections[idx]
        issues = _fixable(before[idx])
        if not issues or sec.get("personal"):
            continue
        fs = [findings_by_id[fid] for fid in sec.get("finding_ids", []) if fid in findings_by_id]
        if fs:
            todo.append((sec, issues, fs))
    for n_done, (sec, issues, fs) in enumerate(todo):
        if emit:
            emit("check", message=progress_line("Reformatting", n_done + 1, len(todo), sec["heading"]))
        out = await write_section_full(llm, question, spec, sec, fs, budget=sec.get("budget") or budget,
                                       feedback=feedback, untrusted_feedback=untrusted_feedback,
                                       issues=[f["message"] for f in issues], previous=sec["text"])
        text = out["text"]
        if not text:
            kept.append(sec["heading"])
            continue
        text, _n = fix_raw_urls(text)
        text, _m = close_fences(text)
        trial = dict(sec, text=text)
        if len(_fixable(lint_section(trial, prof, labels=labels))) < len(issues):
            sec["text"] = text
            if out["parts"]:
                sec["parts"] = out["parts"]
            rewritten.append(sec["heading"])
        else:
            kept.append(sec["heading"])
    after = lint_sections(sections, prof, labels=labels)
    open_issues = [{"section": sections[i]["heading"], "kind": f["kind"], "message": f["message"]}
                   for i in sorted(after) for f in after[i]]
    return {"profile": {k: prof[k] for k in ("format", "style", "shape", "paragraph_words", "structure")},
            "found": sum(len(v) for v in before.values()) + fixed, "fixed_inline": fixed,
            "rewritten": rewritten, "rewrite_kept_original": kept,
            "issues": open_issues}


# ── claim reviewer ────────────────────────────────────────────────────────
REVIEW_KINDS = ("soften", "cite", "disputed")
REVIEW_TASK = (
    "Review the claims of a research draft. Item: section | paragraph; [S#] are its source labels. Context: what "
    "the findings behind each label say, and known contradictions between findings. Flag only real problems; per "
    "paragraph at most one op. rewrite{kind, changes:[{before: verbatim text of that paragraph, after: its "
    "replacement}]}: kind soften = a claim stronger than its findings say, or with no label and no finding "
    "behind it: hedge or narrow it (keep its labels); kind cite = a claim a listed finding supports but without "
    "its label: add that [S#]; kind disputed = paragraphs (or a paragraph and the findings) that contradict each "
    "other: target them all and say in each that the sources disagree, citing both sides. Use only [S#] labels "
    "from Context; never drop one. report = a problem the text cannot fix. Nothing wrong = no op.")


def reviewer_on() -> bool:
    return setting_bool("research_reviewer")


def reviewer_tokens() -> int:
    lo, hi = C.RESEARCH_REVIEW_TOKENS_RANGE
    try:
        raw = setting("research_reviewer_tokens")
        value = C.RESEARCH_REVIEW_TOKENS_DEFAULT if isinstance(raw, bool) else int(raw)
    except Exception:
        value = C.RESEARCH_REVIEW_TOKENS_DEFAULT
    return max(lo, min(value, hi))


def model_calls(owner: Optional[str]) -> Optional[Tuple[Any, Any]]:
    """(Utility lens call, Main synthesis call), or None. Tests replace this."""
    try:
        from src.models.endpoints import resolve_endpoint
        url, model, _h = resolve_endpoint("utility", owner=owner or None)
    except Exception:
        return None
    if not url or not model:
        return None
    from src.organise.perspectives import role_model_call
    return role_model_call("utility", owner), role_model_call("default", owner)


def _paragraph_items(sections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for si, sec in enumerate(sections):
        if sec.get("personal"):
            continue
        for b in blocks(sec.get("text") or ""):
            if b["kind"] not in ("prose", "list", "quote", "table", "card"):
                continue
            if not any(_is_factual(s) for s in sentences(b["text"])):
                continue
            text = (prose_view(b["text"]) if b["kind"] == "card" else b["text"])[:C.RESEARCH_REVIEW_ITEM_CHARS]
            items.append({"id": f"p{len(items) + 1}", "section": si, "para": b["text"],
                          "text": f"{sec.get('heading')} | {text}",
                          "hash": hashlib.sha1(b["text"].encode("utf-8")).hexdigest()[:12], "trust": "app"})
    return items


def _context(sections: List[Dict[str, Any]], findings_by_label: Dict[str, List[Dict[str, Any]]],
             texts: Optional[Sequence[str]] = None) -> str:
    """Reviewer context: own labels' findings first, others fill."""
    used: List[str] = []
    for text in (texts if texts is not None else [sec.get("text") or "" for sec in sections]):
        for n in LABEL_RE.findall(text):
            if f"S{n}" not in used:
                used.append(f"S{n}")
    lines: List[str] = []
    contra: List[str] = []
    for label in sorted(findings_by_label, key=lambda k: (k not in used, int(k[1:]) if k[1:].isdigit() else 0)):
        if label not in used and len(lines) >= C.RESEARCH_REVIEW_CONTEXT_FINDINGS:
            break
        for f in findings_by_label[label][:2]:
            claim = " ".join(str(f.get("claim") or "").split())[:240]
            quote = " ".join(str(f.get("quote") or "").split())[:160]
            lines.append(f"[{label}] {claim}" + (f" (quote: {quote})" if quote else ""))
            if f.get("contradicts"):
                note = " ".join(str(f.get("contradiction_note") or "contradicted by another finding").split())
                contra.append(f"[{label}] {note[:200]}")
    return "Findings by label:\n" + "\n".join(lines) + (
        "\n\nKnown contradictions:\n" + "\n".join(contra) if contra else "")


def _labels(text: str) -> set:
    return {f"S{n}" for n in LABEL_RE.findall(str(text or ""))}


def apply_review(sections: List[Dict[str, Any]], items: List[Dict[str, Any]], ops: List[Dict[str, Any]],
                 known_labels: Sequence[str]) -> Dict[str, Any]:
    """Apply jury rewrite ops once -> {changes, reports, rejected}."""
    by_id = {it["id"]: it for it in items}
    known = set(known_labels)
    changes: List[Dict[str, Any]] = []
    reports: List[Dict[str, Any]] = []
    rejected = 0
    for op_no, op in enumerate(ops):
        targets = [by_id[t] for t in op.get("targets") or [] if t in by_id]
        if op.get("op") == "report":
            reports.append({"sections": sorted({sections[t["section"]]["heading"] for t in targets}),
                            "reason": op.get("reason", "")})
            continue
        if op.get("op") != "rewrite" or not targets:
            continue
        args = op.get("args") or {}
        kind = str(args.get("kind") or "").strip().lower()
        raw = args.get("changes")
        if kind not in REVIEW_KINDS or not isinstance(raw, list):
            rejected += 1
            continue
        done = []
        for ch in raw[:C.RESEARCH_REVIEW_CHANGES_PER_OP]:
            if len(changes) + len(done) >= C.RESEARCH_REVIEW_CHANGES_MAX:
                break
            before = str((ch or {}).get("before") or "") if isinstance(ch, dict) else ""
            after = str((ch or {}).get("after") or "") if isinstance(ch, dict) else ""
            target = next((t for t in targets if before and before in t["para"]), None)
            ok = (target is not None and after.strip() and after != before
                  and len(after) <= 2 * len(before) + C.RESEARCH_REVIEW_GROWTH_CHARS
                  and _labels(after) <= known and _labels(before) <= _labels(after)
                  and (kind != "cite" or _labels(after) - _labels(before)))
            sec = sections[target["section"]] if target else None
            if not ok or before not in (sec.get("text") or ""):
                rejected += 1
                continue
            sec["text"] = sec["text"].replace(before, after, 1)
            target["para"] = target["para"].replace(before, after, 1)
            done.append({"op": op_no, "kind": kind, "section": sec["heading"], "before": before[:400], "after": after[:600],
                         "reason": op.get("reason", ""), "by": list(op.get("proposed_by") or [])})
        if done:
            changes += done
    return {"changes": changes, "reports": reports[:C.RESEARCH_REVIEW_CHANGES_MAX], "rejected": rejected}


def reviewer_summary(changes: List[Dict[str, Any]], reports: List[Dict[str, Any]]) -> str:
    claims: Dict[str, set] = {k: set() for k in REVIEW_KINDS}
    for ch in changes:
        claims[ch["kind"]].add(ch.get("op"))
    words = {"soften": "softened", "cite": "cited", "disputed": "marked disputed"}
    parts = []
    for kind in REVIEW_KINDS:
        n = len(claims[kind])
        if n:
            parts.append(f"{n} claim{'' if n == 1 else 's'} {words[kind]}" if not parts else f"{n} {words[kind]}")
    if reports:
        parts.append(f"{len(reports)} flagged")
    return "Reviewer: " + (", ".join(parts) if parts else "no changes")


async def review_claims(sections: List[Dict[str, Any]], findings_by_label: Dict[str, List[Dict[str, Any]]],
                        known_labels: Sequence[str], *, owner: Optional[str] = None,
                        emit: Optional[Callable[..., None]] = None) -> Dict[str, Any]:
    """Claim reviewer. Edits sections."""
    if not reviewer_on():
        return {"ran": False, "skipped": "turned off (setting research_reviewer)"}
    items = await asyncio.to_thread(_paragraph_items, sections)
    if not items or not known_labels:
        return {"ran": False, "skipped": "no cited claims to review"}
    calls = model_calls(owner)
    if calls is None:
        return {"ran": False, "skipped": "no Utility model"}
    from src.organise import config as organise_config
    from src.organise.perspectives import Budget, OrganiseError, run_step
    try:
        personas = organise_config.step_personas("jury")
    except Exception as exc:
        logger.warning("research reviewer: no jury personas: %s", exc)
        return {"ran": False, "skipped": "no jury personas"}
    size = C.RESEARCH_REVIEW_ITEMS_MAX
    batches = [items[i:i + size] for i in range(0, len(items), size)]
    budget = Budget(reviewer_tokens())
    changes: List[Dict[str, Any]] = []
    reports: List[Dict[str, Any]] = []
    rejected = 0
    reviewed = 0
    tokens = 0
    stopped = ""
    op_base = 0
    for b_no, batch in enumerate(batches):
        payload = {"task": REVIEW_TASK, "ops": ["rewrite", "report"],
                   "items": [{k: it[k] for k in ("id", "text", "hash", "trust")} for it in batch],
                   "context": _context(sections, findings_by_label, [it["para"] for it in batch]),
                   "reply_tokens": C.RESEARCH_REVIEW_REPLY_TOKENS,
                   "synth_reply_tokens": C.RESEARCH_REVIEW_REPLY_TOKENS}
        if emit:
            emit("check", message=(f"Reviewer: checking {len(items)} paragraph(s) for unsupported claims"
                                   if len(batches) == 1 else
                                   f"Reviewer: checking paragraphs {reviewed + 1}-{reviewed + len(batch)} of "
                                   f"{len(items)} for unsupported claims"))
        try:
            res = await run_step("jury", payload, personas, owner=owner, model_call=calls[0], synth_call=calls[1],
                                 budget=budget)
        except OrganiseError as exc:
            if not b_no:
                return {"ran": False, "skipped": str(exc)[:200], "failed": True}
            stopped = str(exc)[:200]
            break
        except Exception as exc:
            logger.warning("research reviewer failed: %s", exc)
            if not b_no:
                return {"ran": False, "skipped": f"reviewer failed ({type(exc).__name__})", "failed": True}
            stopped = f"reviewer failed ({type(exc).__name__})"
            break
        tokens += int(res.get("tokens") or 0)
        if not res.get("ok"):
            errors = [str(e) for e in res.get("errors") or []]
            over = any("token budget" in e for e in errors) or any(
                "token budget" in str(p.get("error") or "") for p in res.get("perspectives") or [])
            if not b_no:
                out = {"ran": False, "skipped": "jury gave no answer", "errors": errors[:3], "tokens": tokens,
                       "failed": True}
                if over:
                    out["skipped"] = ("token budget reached before any paragraph was reviewed "
                                      "(setting research_reviewer_tokens)")
                return out
            stopped = ("token budget reached (setting research_reviewer_tokens)" if over
                       else "jury gave no answer")
            break
        ops = res.get("ops") or []
        applied = apply_review(sections, batch, ops, known_labels)
        changes += [dict(c, op=c["op"] + op_base) for c in applied["changes"]]
        op_base += len(ops)
        reports += applied["reports"]
        rejected += applied["rejected"]
        reviewed += len(batch)
    counts = {k: len({c["op"] for c in changes if c["kind"] == k}) for k in REVIEW_KINDS}
    out = {"ran": True, "paragraphs": reviewed, "changes": changes, "reports": reports,
           "rejected": rejected, "counts": counts, "tokens": tokens,
           "summary": reviewer_summary(changes, reports)}
    if reviewed < len(items):
        out.update(paragraphs_total=len(items), stopped=stopped)
        out["summary"] += f" (checked {reviewed} of {len(items)} paragraphs: {stopped})"
    return out


# ── the hook ──────────────────────────────────────────────────────────────
async def review_draft(llm, question: str, spec: Any, sections: List[Dict[str, Any]],
                       findings_by_id: Dict[str, Dict[str, Any]], labels: Dict[str, Any], *, budget: int,
                       feedback: str = "", untrusted_feedback: str = "", owner: Optional[str] = None,
                       emit: Optional[Callable[..., None]] = None) -> Dict[str, Any]:
    """Lint, then claim reviewer (not at quick). Returns quality report."""
    style = resolved_style(spec)
    out: Dict[str, Any] = {"style": style, "notes": []}
    if not sections:
        return out
    known = list(labels or {})
    try:
        out["lint"] = await lint_and_fix(llm, question, spec, sections, findings_by_id, known, budget=budget,
                                         feedback=feedback, untrusted_feedback=untrusted_feedback, style=style,
                                         emit=emit)
    except Exception as exc:  # lint bug never costs draft
        logger.warning("research lint failed: %s", exc, exc_info=True)
        out["lint"] = {"error": type(exc).__name__}
    lint = out["lint"]
    if lint.get("error"):
        out["notes"].append(f"Format not checked (lint failed: {lint['error']})")
    if lint.get("rewritten"):
        n = len(lint["rewritten"])
        out["notes"].append(f"Format: {n} section{'' if n == 1 else 's'} rewritten")
    if getattr(spec, "depth", "full") == "quick":
        out["reviewer"] = {"ran": False, "skipped": "depth quick"}
    else:
        by_label: Dict[str, List[Dict[str, Any]]] = {}
        for f in findings_by_id.values():
            for label in [f.get("label")] + list(f.get("support_labels") or []):
                if label:
                    by_label.setdefault(label, []).append(f)
        try:
            out["reviewer"] = await review_claims(sections, by_label, known, owner=owner, emit=emit)
        except Exception as exc:
            logger.warning("research reviewer failed: %s", exc, exc_info=True)
            out["reviewer"] = {"ran": False, "skipped": f"reviewer failed ({type(exc).__name__})", "failed": True}
    if out["reviewer"].get("ran"):
        out["notes"].append(out["reviewer"]["summary"])
    elif out["reviewer"].get("failed"):
        out["notes"].append(f"Claims not checked ({out['reviewer'].get('skipped') or 'reviewer failed'})")
    return out
