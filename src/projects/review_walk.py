"""Review walk and ripple batches (knowledge.md "Wiki review", Walk).

Kept on the review project's row (``projects.review_walk`` JSON): per-page checks the agent stored while
scoping, the walk (ordered pages, current index, per-page status) and the ripple batches a correction made.
Pages are kept by id too, so a page a helper moved stays the same walk entry. List reviews (memories,
entities, rules, skills, projects; ``review_lists``) walk item refs in the same entries (``path`` = the ref,
``label``). A list the user walks alone (``review_lists.self_walk``): Next marks the item reviewed, the agent never
moves the walk, and only the current item has a card (``review_ahead`` writes the questions).
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)
_LOCK = threading.RLock()  # one read-change-write of a walk at a time


REST = "rest"  # skip: every item not reviewed yet
TO_WALK = ("pending", "checking")
LATER = "later"  # left with an open question: to come back to
OPEN = (*TO_WALK, LATER)


class WalkError(ValueError):
    """Walk / checks / ripple refusal (message for the model / user)."""


def _empty() -> Dict[str, Any]:
    return {"pages": [], "index": -1, "active": False, "paused": False, "done": False, "ripples": [],
            "updated": 0, "list": "wiki", "ask": False, "closed": ""}


def _row(db, owner: Any, pid: str):
    from core.database import Project
    from src.projects import store as projects
    row = db.get(Project, pid)
    if row is None or (row.owner or "") != projects._owner(owner) or row.kind not in C.REVIEW_PROJECT_KIND_SET:
        raise WalkError("Not a review project.")
    return row


def _parse(raw: Any) -> Dict[str, Any]:
    try:
        data = json.loads(raw or "null")
    except (TypeError, ValueError):
        data = None
    out = _empty()
    if isinstance(data, dict):
        out.update({k: data[k] for k in out if k in data})
    out["pages"] = [p for p in out["pages"] if isinstance(p, dict) and p.get("path")]
    out["ripples"] = [r for r in out["ripples"] if isinstance(r, dict) and r.get("id")]
    return out


def parse_row(row) -> Dict[str, Any]:
    """Walk of a project row; ``list`` from the project kind."""
    from src.projects import review_lists
    walk = _parse(getattr(row, "review_walk", None))
    walk["list"] = review_lists.list_of_kind(getattr(row, "kind", "")) or "wiki"
    return _sorted_out(walk)


def _sorted_out(walk: Dict[str, Any]) -> Dict[str, Any]:
    """A page gone through is checked only once none of its questions is open; until then it is one to come back to."""
    from src.projects import review_lists
    if not review_lists.self_walk(walk["list"]):
        for p in walk["pages"]:
            if p.get("status") in ("checked", LATER):
                p["status"] = LATER if any(c.get("state") == "open" for c in p.get("checks") or ()) else "checked"
    return walk


def left_open(walk: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What a walk at its end still waits for: the pages left with an open question."""
    return [p for p in walk["pages"] if p["status"] == LATER] if walk["done"] else []


def asking(walk: Dict[str, Any]) -> set:
    """Pages whose questions wait for the user now: the one they are at, at the end the ones left open."""
    cur = current(walk)
    return {cur["path"]} if cur is not None else {p["path"] for p in left_open(walk)}


def load(owner: Any, pid: str) -> Dict[str, Any]:
    from src.projects import store as projects
    db = projects._db()
    try:
        return _fresh_paths(owner, parse_row(_row(db, owner, pid)))
    finally:
        db.close()


def _update(owner: Any, pid: str, fn) -> Dict[str, Any]:
    """Read-modify-write under the row; ``fn(walk)`` changes it in place (may raise WalkError)."""
    from src.projects import store as projects
    with _LOCK:
        db = projects._db()
        try:
            row = _row(db, owner, pid)
            walk = _fresh_paths(owner, parse_row(row))
            result = fn(walk)
            _sorted_out(walk)
            walk["updated"] = int(time.time())
            row.review_walk = json.dumps(walk)
            db.commit()
            return result if result is not None else walk
        finally:
            db.close()


def _ids_paths(owner: Any) -> Dict[str, str]:
    from core.database import VaultPage
    from src.vault import store as vs
    if not vs.enabled():
        return {}
    sess = vs._default_session()
    try:
        return {r.id: r.path for r in vs._owner_filter(sess.query(VaultPage.id, VaultPage.path), VaultPage.owner,
                                                        owner or None)}
    finally:
        sess.close()


def _fresh_paths(owner: Any, walk: Dict[str, Any]) -> Dict[str, Any]:
    """Pages a helper moved: path follows the page id. Lines edited since: the entry follows the line. A page removed or
    merged away has nothing left to ask."""
    lines = {p["path"]: p.get("label") or "" for p in walk["pages"] if p["path"].startswith("line:")}
    if lines:
        from src.projects import review_lists
        try:
            now = review_lists.edited_lines(owner, lines)
        except Exception:
            logger.debug("edited lines not matched", exc_info=True)
            now = {}
        for p in walk["pages"]:
            it = now.get(p["path"])
            if it is not None:
                p.update(was=[*(p.get("was") or []), p["path"]][-5:], path=it["ref"], label=it["label"])
    if not any(p.get("id") for p in walk["pages"]):
        return walk
    try:
        paths = _ids_paths(owner)
    except Exception:
        return walk
    for p in walk["pages"]:
        if p.get("id") and paths.get(p["id"]) and paths[p["id"]] != p["path"]:
            p["path"] = paths[p["id"]]
        elif paths and p.get("id") and p["id"] not in paths and p["status"] == LATER:
            p["status"] = "skipped"
    return walk


def _page_ids(owner: Any, paths: List[str]) -> Dict[str, str]:
    by_path = {v: k for k, v in _ids_paths(owner).items()}
    return {p: by_path.get(p, "") for p in paths}


def _name(e: Dict[str, Any]) -> str:
    """Walk entry as the model / user reads it: [[Page]] or the item's ref + label."""
    from src.projects import review_lists
    if review_lists.is_page_ref(e["path"]):
        return f"[[{e['path'][:-3]}]]"
    return f'{e["path"]} "{(e.get("label") or "")[:60]}"'


def _entry(walk: Dict[str, Any], path: str) -> Optional[Dict[str, Any]]:
    want = str(path or "").strip().strip("/")
    hit = next((p for p in walk["pages"] if p["path"] == want or want in (p.get("was") or ())), None)
    if hit is not None or (want and ":" in want.split("/", 1)[0]):
        return hit
    if want and not want.endswith(".md"):
        want += ".md"
    for p in walk["pages"]:
        if p["path"] == want or p["path"].casefold() == want.casefold():
            return p
    stem = want.rsplit("/", 1)[-1].casefold()
    hits = [p for p in walk["pages"] if p["path"].rsplit("/", 1)[-1].casefold() == stem]
    return hits[0] if len(hits) == 1 else None


def _short(text: Any, n: int) -> str:
    from core.text_clip import one_line
    return one_line(text or "")[:n]


def _clean_check(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise WalkError("A check is {kind, question, claim?, options?}.")
    kind = str(raw.get("kind") or "doubt").strip().lower()
    if kind not in C.WIKI_REVIEW_CHECK_KINDS:
        raise WalkError(f"check kind: one of {', '.join(C.WIKI_REVIEW_CHECK_KINDS)}.")
    question = _short(raw.get("question"), C.WIKI_REVIEW_CHECK_CHARS)
    claim = _short(raw.get("claim"), C.WIKI_REVIEW_CHECK_CHARS)
    if not question and not claim:
        raise WalkError("A check needs a question (and the claim it is about).")
    out = {"id": "c" + uuid.uuid4().hex[:6], "kind": kind, "claim": claim,
           "question": question or f'Is this right: "{claim}"?', "state": "open", "answer": ""}
    opts = raw.get("options")
    if isinstance(opts, list):
        out["options"] = [_short(o, 120) for o in opts if str(o or "").strip()][:6]
    return out


def _marker_checks(owner: Any, path: str, have: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Open checks for the page's {?claims?} not already listed."""
    from src.projects import review_lists
    from src.vault import review as vault_review, unconfirmed
    if not review_lists.is_page_ref(path):
        return []
    known = {c.get("claim", "").casefold() for c in have}
    out = []
    for claim in unconfirmed.claims(vault_review._body(owner, path)):
        if claim.casefold() in known:
            continue
        out.append({"id": "c" + uuid.uuid4().hex[:6], "kind": "unconfirmed", "claim": _short(claim, C.WIKI_REVIEW_CHECK_CHARS),
                    "question": f'Inferred, not confirmed: "{_short(claim, 200)}". Is it right?', "state": "open",
                    "answer": ""})
    return out


def _order(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rank = {k: i for i, k in enumerate(C.WIKI_REVIEW_CHECK_KINDS)}
    return sorted(checks, key=lambda c: (c.get("state") != "open", rank.get(c.get("kind"), 9)))


def set_checks(owner: Any, pid: str, items: Any) -> Dict[str, Any]:
    """``items`` = [{path, checks: [...], done: [ids]}]: adds checks (unconfirmed markers first) and closes
    ``done`` ones. Pages outside the walk join it (pending)."""
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not items:
        raise WalkError("checks needs pages: [{path, checks: [{kind, claim?, question}], done?: [check ids]}].")
    from src.projects import review_lists
    from src.vault import knowledge as vault_knowledge

    def fn(walk):
        out = []
        for it in items:
            if not isinstance(it, dict):
                raise WalkError("Each pages item is {path, checks, done?}.")
            ref = str(it.get("path") or "").strip()
            e = _entry(walk, ref)
            if e is None and review_lists.owns_ref(ref) and not review_lists.is_page_ref(ref):
                if review_lists.item(owner, ref) is None:
                    raise WalkError(f"No item {ref!r}.")
                e = {"path": ref, "id": "", "label": review_lists.walk_label(owner, ref), "status": "pending",
                     "checks": []}
                walk["pages"].append(e)
            elif e is None:
                hit = vault_knowledge.locate(owner or None, {"path": ref}, required=False)
                if not hit:
                    raise WalkError(f"No page {ref!r}.")
                path, page_id = hit
                e = _entry(walk, path)
                if e is None:
                    e = {"path": path, "id": page_id, "status": "pending", "checks": []}
                    walk["pages"].append(e)
            path = e["path"]
            done = {str(x) for x in it.get("done") or []} if isinstance(it.get("done"), list) else set()
            for c in e["checks"]:
                if c["id"] in done:
                    c["state"] = "done"
                    c["answer"] = _short(it.get("answer"), C.WIKI_REVIEW_CHECK_CHARS) or c.get("answer", "")
            new = [_clean_check(c) for c in (it.get("checks") or [])] if isinstance(it.get("checks"), list) else []
            seen = {(c["kind"], c["claim"].casefold(), c["question"].casefold()) for c in e["checks"]}
            for c in new:
                if (c["kind"], c["claim"].casefold(), c["question"].casefold()) not in seen:
                    e["checks"].append(c)
            marked = _marker_checks(owner, path, e["checks"])
            if not (new or done or marked):
                raise WalkError(f"Nothing to store for {path}: checks needs pages=[{{path, checks: [{{kind, question, "
                                "claim?}], done?: [check ids]}].")
            e["checks"] = _order(e["checks"] + marked)[:C.WIKI_REVIEW_CHECKS_MAX]
            out.append(e)
        return {"pages": out, "walk": walk}
    res = _update(owner, pid, fn)
    here = (current(res["walk"]) or {}).get("path") if review_lists.self_walk(res["walk"]["list"]) else None
    for e in res["pages"]:
        if here is None or e["path"] == here:
            sync_questions(owner, pid, e)
    return res


def _set_current(walk: Dict[str, Any], i: int) -> None:
    walk["index"] = i
    if 0 <= i < len(walk["pages"]) and walk["pages"][i]["status"] == "pending":
        walk["pages"][i]["status"] = "checking"


def new_pass(owner: Any, pid: str) -> None:
    """A walk that reached its end starts over (the slice again, later); one under way stays."""
    def fn(walk):
        if walk["done"]:
            walk.update(pages=[], index=-1, active=False, done=False, closed="")
        walk["ask"] = True
        return walk
    _update(owner, pid, fn)


def take_ask(owner: Any, pid: str) -> bool:
    """One run per pass of a walk made without one: True for the first caller (a run the user stopped stays
    stopped until the review is started again)."""
    def fn(walk):
        was, walk["ask"] = walk["ask"], False
        return {"was": was}
    return bool(_update(owner, pid, fn)["was"])


def next_unprepared(walk: Dict[str, Any], ahead: int) -> Optional[Dict[str, Any]]:
    """The current item, else one of the ``ahead`` next ones, whose questions were not written yet."""
    if not walk["active"]:
        return None
    i = walk["index"]
    todo = [p for p in walk["pages"][i + 1:] if p["status"] == "pending"][:ahead]
    return next((p for p in walk["pages"][i:i + 1] + todo if not p.get("prepared")), None)


def store_prepared(owner: Any, pid: str, path: str, checks: List[Dict[str, Any]]) -> None:
    clean = [_clean_check(c) for c in checks]

    def fn(walk):
        e = _entry(walk, path)
        if e is not None:
            e["prepared"] = True
            if e["status"] in ("pending", "checking"):
                e["checks"] = (e["checks"] + clean)[:C.WIKI_REVIEW_CHECKS_MAX]
        return walk
    _update(owner, pid, fn)


def start(owner: Any, pid: str, sl: Dict[str, Any]) -> Dict[str, Any]:
    """Walk the slice: pages with open checks or unconfirmed claims first, then the rest (slice order).
    A walk already under way resumes where it was. List slices walk their item refs."""
    from src.projects import review_lists
    from src.vault import review as vault_review
    lst = review_lists.list_of(sl)
    paths = review_lists.refs(owner, sl)
    if not paths:
        raise WalkError("The slice has nothing to walk.")
    counts = {r.path: int(getattr(r, "unconfirmed", 0) or 0) for r, _fm in vault_review._rows(owner or None)} \
        if lst == "wiki" else {}
    ids = _page_ids(owner, [p for p in paths if review_lists.is_page_ref(p)])
    labels = {} if lst == "wiki" else {it["ref"]: it["label"] for it in review_lists.items(owner, sl)}

    def fn(walk):
        have = {p["path"]: p for p in walk["pages"]}
        for p in paths:
            if p not in have:
                e = {"path": p, "id": ids.get(p, ""), "status": "pending", "checks": []}
                if p in labels:
                    e["label"] = labels[p]
                walk["pages"].append(e)
        for p in walk["pages"]:
            p["checks"] = _order(p["checks"] + _marker_checks(owner, p["path"], p["checks"]))[:C.WIKI_REVIEW_CHECKS_MAX]
        pos = {p: i for i, p in enumerate(paths)}
        if walk["index"] < 0:
            walk["pages"].sort(key=lambda p: (not any(c["state"] == "open" or c.get("early") for c in p["checks"]),
                                              -counts.get(p["path"], 0), pos.get(p["path"], len(pos))))
        walk.update(active=True, paused=False, done=False)
        cur = walk["index"]
        if not (0 <= cur < len(walk["pages"])) or walk["pages"][cur]["status"] not in TO_WALK:
            nxt = next((i for i, p in enumerate(walk["pages"]) if p["status"] in ("pending", "checking")), -1)
            if nxt < 0:
                walk.update(active=False, done=True)
            _set_current(walk, nxt)
        return walk
    return _with_page_card(owner, pid, _update(owner, pid, fn))


def _reviewed(owner: Any, walk: Dict[str, Any]) -> None:
    """The user's Next on a list walked alone: the item is reviewed today (one gone meanwhile is passed over)."""
    from src.projects import nav, review_lists, store as projects
    cur = current(walk)
    if cur is None or not review_lists.self_walk(walk["list"]):
        return
    try:
        review_lists.mark(owner, cur["path"])
    except (review_lists.ReviewListError, projects.ProjectError, nav.NavError):
        logger.debug("%s not marked reviewed", cur["path"], exc_info=True)


def _named_entries(walk: Dict[str, Any], names: Any) -> List[Dict[str, Any]]:
    """The walk's entries for ``names`` (refs, or "rest" = every one not reviewed yet); an unknown one is refused."""
    names = [str(x or "").strip() for x in (names if isinstance(names, (list, tuple)) else [names])]
    if [x.lower() for x in names] == [REST]:
        return [p for p in walk["pages"] if p["status"] in OPEN]
    unknown = [x for x in names if _entry(walk, x) is None]
    if unknown:
        raise WalkError(f"Not in this walk: {', '.join(map(repr, unknown[:10]))}. Nothing was skipped.")
    out: List[Dict[str, Any]] = []
    for x in names:
        e = _entry(walk, x)
        if e not in out:
            out.append(e)
    return out


def _close_cards(owner: Any, pid: str, entries: List[Dict[str, Any]]) -> None:
    """The skipped items' questions leave their cards; the checks stay stored (asked again when gone back to)."""
    from src.questions import store as questions
    ids = {c["id"] for e in entries for c in e["checks"]}
    for card in questions.cards(owner, project_id=pid, status=("open",)) if ids else ():
        gone = [q["id"] for q in card["questions"] if card.get("source") == "walk" and q["id"] in ids]
        if gone:
            questions.close_questions(card["id"], gone, "skipped in the walk")


def move(owner: Any, pid: str, to: str, path: Any = None, *, at: Any = None) -> Dict[str, Any]:
    """next (current checked) | skip (the current one, or ``path``: refs or "rest") | back | goto (path). The run's
    Pause holds the walk. ``at`` = the item the user sees: a second click on one already left moves nothing."""
    from src.projects import review_lists
    to = str(to or "").strip().lower()
    if to not in ("next", "skip", "back", "goto"):
        raise WalkError("walk go: start | next | skip | back | goto (path) | view.")
    now = load(owner, pid)
    if at and (current(now) or {}).get("path") != at:
        return now
    if to == "next":
        _reviewed(owner, now)
    alone = review_lists.self_walk(now["list"])
    skipped: List[Dict[str, Any]] = []

    def fn(walk):
        if not walk["pages"]:
            raise WalkError("No walk yet: manage_review walk go=start.")
        walk["paused"] = False
        cur = walk["index"]
        pages = walk["pages"]
        if to == "skip":
            skipped.extend(_named_entries(walk, path) if path else pages[cur:cur + 1] if cur >= 0 else [])
            skipped[:] = [e for e in skipped if e["status"] in OPEN]
            for e in skipped:
                e["status"] = "skipped"
            if pages[cur] not in skipped if cur >= 0 else any(p["status"] in TO_WALK for p in pages):
                return walk  # the walk stays where it is
        if to == "next" and 0 <= cur < len(pages):
            pages[cur]["status"] = "checked"
            if alone:
                for c in pages[cur]["checks"]:
                    if c["state"] == "open":
                        c.update(state="done", answer="", dismissed=True)
        if to == "back":
            target = max(0, cur - 1) if cur >= 0 else len(pages) - 1
        elif to == "goto":
            e = _entry(walk, path)
            if e is None:
                raise WalkError(f"{path!r} is not in this walk.")
            target = pages.index(e)
        else:
            later = [i for i in range(cur + 1, len(pages)) if pages[i]["status"] in TO_WALK]
            earlier = [i for i in range(0, max(cur, 0)) if pages[i]["status"] in TO_WALK]
            target = (later or earlier or [-1])[0]
        if target < 0:
            walk.update(active=False, done=True, index=-1)
            return walk
        walk.update(active=True, done=False)
        if to in ("back", "goto") and cur != target and cur >= 0 and pages[cur]["status"] == "checking":
            pages[cur]["status"] = "pending"
        if to in ("back", "goto") and pages[target]["status"] not in TO_WALK:
            pages[target]["status"] = "checking"
        _set_current(walk, target)
        return walk
    walk = _update(owner, pid, fn)
    if skipped:
        _close_cards(owner, pid, skipped)
    return _with_page_card(owner, pid, walk)


def _with_page_card(owner: Any, pid: str, walk: Dict[str, Any]) -> Dict[str, Any]:
    """The walk's current page has its card (its checks, the {?claims?} found on it)."""
    from src.projects import review_lists
    if review_lists.self_walk(walk["list"]):
        only_card(owner, pid)
        return walk
    cur = current(walk)
    for e in [cur] if cur is not None and walk.get("active") else left_open(walk):
        try:
            sync_questions(owner, pid, e)
        except Exception:
            logger.debug("walk card not synced", exc_info=True)
    return walk


def only_card(owner: Any, pid: str) -> None:
    """A list walked alone: the item the walk is at now has the one card."""
    from src.questions import store as questions
    with _LOCK:
        walk = load(owner, pid)
        cur = current(walk) if walk["active"] else None
        for card in questions.cards(owner, project_id=pid, status=("open",)):
            if card.get("source") == "walk" and (cur is None or card.get("page") != cur["path"]):
                questions.close_questions(card["id"], [q["id"] for q in card["questions"]], "left in the walk")
        if cur is not None:
            sync_questions(owner, pid, cur)


def page_checked(owner: Any, pid: str, path: str, *, by_agent: bool = True) -> Optional[Dict[str, Any]]:
    """The agent's ``mark`` of the current page: checked, walk moves on. None when the page isn't current, or a
    helper marked it (the walk is the user's: helpers never move it)."""
    if not by_agent:
        return None
    from src.projects import review_lists
    walk = load(owner, pid)
    if review_lists.self_walk(walk["list"]):
        return None
    cur = current(walk)
    if not walk["active"] or cur is None or cur["path"] != path:
        _mark_other(owner, pid, path)
        return None
    return move(owner, pid, "next")


def gone_item(owner: Any, pid: str, ref: str) -> Tuple[str, str]:
    """(the ref a walked list item has now, "" or what to say when it was removed since)."""
    from src.projects import review_lists
    walk = load(owner, pid)
    e = _entry(walk, ref)
    if e is None or review_lists.is_page_ref(e["path"]) or review_lists.item(owner, e["path"]) is not None:
        return (e["path"] if e is not None else ref), ""
    new = review_lists.new_lines(owner, e["path"], {p["path"] for p in walk["pages"]}) \
        if e["path"].startswith("line:") else []
    return e["path"], (f"{_name(e)} is not there any more: nothing to mark, counted as done." + (
        " Reworded: mark its line now: " + "; ".join(f'{it["ref"]} "{it["label"]}"' for it in new[:5]) if new else ""))


def note_close(owner: Any, pid: str, how: str) -> None:
    """How the last ``manage_review close`` went ("done" | "failed: why"), for the goal check."""
    _update(owner, pid, lambda walk: walk.update(closed=how))


def _mark_other(owner: Any, pid: str, path: str) -> None:
    def fn(walk):
        e = _entry(walk, path)
        if e is not None and e["status"] in ("pending", "checking"):
            e["status"] = "checked"
        return walk
    _update(owner, pid, fn)


def close_claim(owner: Any, pid: str, path: str, claim: str, answer: str) -> None:
    """A confirmed / corrected claim closes its check (any kind naming that claim)."""
    want = " ".join(str(claim or "").split()).casefold()

    def fn(walk):
        e = _entry(walk, path)
        if e is None:
            return walk
        for c in e["checks"]:
            if c["state"] == "open" and c.get("claim") and (c["claim"].casefold() == want or want in c["claim"].casefold()):
                c.update(state="done", answer=_short(answer, C.WIKI_REVIEW_CHECK_CHARS))
        return e
    e = _update(owner, pid, fn)
    if isinstance(e, dict) and e.get("path"):
        sync_questions(owner, pid, e)


# ── checks = the page's questions (src/questions/) ────────────────────────

def _check_question(path: str, c: Dict[str, Any], item: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """``item``: a list item's view (its page is what the question is about; its text the excerpt)."""
    q: Dict[str, Any] = {"id": c["id"], "question": c["question"],
                         "about": {"kind": "page", "path": (item or {}).get("page") or path},
                         "kind": "single" if len(c.get("options") or []) >= 2 else "text"}
    if q["kind"] == "single":
        q["options"] = c["options"]
    if c.get("claim") or item:
        q["excerpt"] = c.get("claim") or str(item.get("text") or item.get("label") or "")[:C.QUESTION_EXCERPT_CHARS]
    return q


def sync_questions(owner: Any, pid: str, entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A page's stored checks are its questions: open checks no card asks yet make one card (project scope,
    beside the page in the Review tab); checks closed meanwhile leave their cards."""
    from src.questions import form as qform, store as questions
    path = entry.get("path") or ""
    have = [c for c in questions.cards(owner, project_id=pid, status=("open",)) if c.get("source") == "walk"]
    state = {c["id"]: c.get("state") for c in entry.get("checks") or []}
    for card in have:
        mine = card.get("page") == path and not any(q.get("item") for q in card["questions"])
        gone = [q["id"] for q in card["questions"]
                if (mine or q["id"] in state) and state.get(q["id"]) != "open"]
        if gone:
            questions.close_questions(card["id"], gone, "settled on the page")
    asked = {q["id"] for card in have for q in card["questions"]}
    new = [c for c in entry.get("checks") or [] if c.get("state") == "open" and c["id"] not in asked]
    if not new:
        return None
    from src.projects import guided
    run = guided.active(owner, pid)
    if run is None:
        return None
    from src.projects import review_lists
    stem = path.rsplit("/", 1)[-1].removesuffix(".md")
    item = None
    if not review_lists.is_page_ref(path):
        item = review_lists.item(owner, path) or {"label": entry.get("label") or path}
        stem = str(item.get("label") or path)[:80]
    try:
        form = qform.clean_form({"question": f"To check on {stem}",
                                 "questions": [_check_question(path, c, item) for c in new[:C.REVIEW_QUESTIONS_MAX]]})
        return questions.create(owner, session_id=run["session_id"], form=form, blocking=False, scope="project",
                                project_id=pid, run_id=run["id"], asker="walk", asker_label="Review walk",
                                source="walk", page=path, notify=False)
    except (qform.FormError, questions.QuestionError):
        logger.debug("walk card not made for %s", path, exc_info=True)
        return None


def ask_batch(owner: Any, pid: str, paths: Any) -> Dict[str, Any]:
    """One card for the open checks of several items (``paths`` = refs, at most REVIEW_QUESTIONS_MAX
    questions); each question carries its item's ref (``item``). Those checks leave the cards that asked them."""
    from src.projects import review_lists
    from src.questions import form as qform, store as questions
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, list) or not paths:
        raise WalkError("walk go=ask needs paths: [item refs or pages] to ask about on one card.")
    walk = load(owner, pid)
    entries: List[Dict[str, Any]] = []
    for ref in paths:
        e = _entry(walk, str(ref or ""))
        if e is None:
            raise WalkError(f"{ref!r} is not in this walk.")
        if e not in entries:
            entries.append(e)
    bare = [_name(e) for e in entries if not any(c["state"] == "open" for c in e["checks"])]
    if bare:
        raise WalkError(f"No open checks on {', '.join(bare[:5])}: store them first (manage_review checks).")
    pairs = [(e, c) for e in entries for c in e["checks"] if c["state"] == "open"]
    if len(pairs) > C.REVIEW_QUESTIONS_MAX:
        raise WalkError(f"{len(pairs)} open checks on those items; one card holds at most "
                        f"{C.REVIEW_QUESTIONS_MAX} questions: ask fewer items (or the rest on another card).")
    from src.projects import guided
    run = guided.active(owner, pid)
    if run is None:
        raise WalkError("The review run is not active.")
    ids = {c["id"] for _e, c in pairs}
    for card in questions.cards(owner, project_id=pid, status=("open",)):
        gone = [q["id"] for q in card["questions"] if card.get("source") == "walk" and q["id"] in ids]
        if gone:
            questions.close_questions(card["id"], gone, "asked together on one card")
    qs = []
    for e, c in pairs:
        item = None if review_lists.is_page_ref(e["path"]) else (
            review_lists.item(owner, e["path"]) or {"label": e.get("label") or e["path"]})
        q = _check_question(e["path"], c, item)
        q["about"]["label"] = _short((item or {}).get("label") or e["path"].rsplit("/", 1)[-1].removesuffix(".md"), 120)
        qs.append(q)
    cur = current(walk)
    page = cur["path"] if cur is not None and cur in entries else entries[0]["path"]
    lst = walk.get("list") or "wiki"
    noun = C.REVIEW_LIST_NOUNS_PLURAL.get(lst, "items") if len(entries) > 1 else C.REVIEW_LIST_NOUNS.get(lst, "item")
    title = f"To check on {len(entries)} {noun}" if len(entries) > 1 else f"To check on {_name(entries[0])}"
    try:
        form = qform.clean_form({"question": title, "questions": qs})
    except qform.FormError as exc:
        raise WalkError(str(exc))
    for q, (e, _c) in zip(form["questions"], pairs):
        q["item"] = e["path"]
    try:
        return questions.create(owner, session_id=run["session_id"], form=form, blocking=False, scope="project",
                                project_id=pid, run_id=run["id"], asker="walk", asker_label="Review walk",
                                source="walk", page=page, notify=False)
    except questions.QuestionError as exc:
        raise WalkError(str(exc))


def checks_answered(owner: Any, pid: str, path: str, rows: List[Dict[str, Any]], *, dismissed: bool = False,
                    ids: Optional[List[str]] = None) -> None:
    """A walk card answered (or dismissed): each answered question closes its own check, on whichever item
    it is (``ids`` = the card's question ids; none: the checks of ``path``); a skipped question leaves its
    check open and its item pending. The agent confirms / corrects from the answers."""
    from src.questions import form as qform
    by_id = {str(r.get("id")): r for r in rows or [] if isinstance(r, dict)}
    asked = {str(x) for x in ids} if ids else None

    def fn(walk):
        es = walk["pages"] if asked is not None else [e for e in [_entry(walk, path)] if e is not None]
        for e in es:
            for c in e["checks"]:
                if c["state"] != "open" or (asked is not None and c["id"] not in asked):
                    continue
                r = by_id.get(c["id"])
                if dismissed:
                    c.update(state="done", answer="", dismissed=True)
                elif r is not None and not qform._empty(r.get("value")):
                    c.update(state="done",
                             answer=_short(qform.answer_text(r, r.get("value")), C.WIKI_REVIEW_CHECK_CHARS))
                    if not walk["active"] and not walk["done"]:
                        c["early"] = True
        return walk
    _update(owner, pid, fn)


def early_answers(entry: Dict[str, Any]) -> str:
    """What the user answered on this item before the walk started: worked in when the walk gets there."""
    got = [f'{c["id"]} "{_short(c["question"], 140)}": {c["answer"]}' for c in entry.get("checks") or ()
           if c.get("early") and c.get("answer")]
    return "answered before the start, work them in here: " + "; ".join(got) if got else ""


def current(walk: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    i = walk.get("index", -1)
    return walk["pages"][i] if 0 <= i < len(walk["pages"]) else None


def needs_agent(walk: Dict[str, Any], go: str) -> bool:
    """A walk move the agent must hear about now: start / resume / pause, the walk ending, or a page with open
    checks or claims to ask about. Other moves wait for its next turn (its walk note). A list the user walks
    alone: only the end."""
    from src.projects import review_lists
    if review_lists.self_walk(walk.get("list")):
        return bool(walk.get("done"))
    if go == "start" or walk.get("done") or not walk.get("active"):
        return True
    cur = current(walk)
    return bool(cur and (any(c.get("state") == "open" for c in cur.get("checks") or ()) or early_answers(cur)))


def summary(walk: Dict[str, Any]) -> Dict[str, Any]:
    by = {s: 0 for s in C.WIKI_REVIEW_WALK_STATUSES}
    for p in walk["pages"]:
        by[p.get("status", "pending")] = by.get(p.get("status", "pending"), 0) + 1
    return {"total": len(walk["pages"]), **by,
            "open_checks": sum(1 for p in walk["pages"] for c in p["checks"] if c["state"] == "open")}


def view(owner: Any, pid: str) -> Dict[str, Any]:
    return view_of(load(owner, pid), owner)


def view_of(walk: Dict[str, Any], owner: Any = None) -> Dict[str, Any]:
    """Walk for the Overview / Android: pages (path, label, status, open checks), current (+ ``item``: a list
    item's reading view when ``owner`` is given), counts, ripples, ``list`` / ``noun``."""
    from src.projects import review_lists
    cur = current(walk)
    if cur is not None and not review_lists.is_page_ref(cur["path"]) and owner is not None:
        try:
            got = review_lists.item(owner, cur["path"])
        except Exception:
            got = None
        cur = {**cur, "item": got or {"ref": cur["path"], "label": cur.get("label") or cur["path"], "text": "",
                                      "where": "gone (changed or removed since)", "page": "", "gone": True}}
    lst = walk.get("list") or "wiki"
    return {"active": walk["active"], "done": walk["done"], "index": walk["index"], "list": lst,
            "alone": review_lists.self_walk(lst), "noun": C.REVIEW_LIST_NOUNS.get(lst, "page"),
            "current": cur, "pages": [{"path": p["path"], "status": p["status"],
                                       "label": p.get("label") or review_lists.label(p["path"]),
                                       "open": sum(1 for c in p["checks"] if c["state"] == "open")}
                                      for p in walk["pages"]],
            "counts": summary(walk), "ripples": [r for r in walk["ripples"] if r.get("status") == "open"],
            "started": bool(walk["pages"]) and (walk["index"] >= 0 or walk["done"])}


def note_text(walk: Dict[str, Any]) -> str:
    """Walk line for the run's [Background] note; '' when no walk."""
    if not walk["pages"]:
        return ""
    s = summary(walk)
    head = f"Walk {s['checked']} checked, {s['skipped']} skipped of {s['total']}"
    if walk["done"]:
        rest = left_open(walk)
        return head + ": walk done" + ((
            f", {len(rest)} left with an open question: " + "; ".join(_name(p) for p in rest[:10])
            + ". The user answers its card or leaves it as it is, either wakes you; when they want to finish without: "
              'manage_review walk go=skip paths=["rest"]') if rest else "")
    cur = current(walk)
    if not walk["active"] or cur is None:
        return "Walk not started (manage_review walk go=start after Start)"
    opened = [c for c in cur["checks"] if c["state"] == "open"]
    checks = "; ".join(f'{c["id"]} {c["kind"]}: {_short(c["question"], 140).rstrip(". ")}' for c in opened[:6]) or "none stored"
    ripples = sum(1 for r in walk["ripples"] if r.get("status") == "open")
    from src.projects import review_lists
    if review_lists.self_walk(walk.get("list")):
        return head + f"; the user is at {_name(cur)} ({walk['index'] + 1}/{s['total']}), open questions there: {checks}"
    early = early_answers(cur)
    return (head + f"; now {_name(cur)} ({walk['index'] + 1}/{s['total']}), open checks: {checks}"
            + (f"; {early}" if early else "")
            + (f"; {ripples} ripple batch(es) wait for the user" if ripples else "")
            + (". The user answers on its card, which wakes you: fix from each answer, then manage_review mark"
               f"{'' if (walk.get('list') or 'wiki') == 'wiki' else ' path=' + cur['path']} (moves on). End the turn while "
               "they answer" if opened else
               ". Then manage_review mark (moves on)" if early else
               ". Nothing to ask here: the user reads it and presses Next; a doubt of yours: manage_review checks puts it on "
               "the card. Answers in and fixed: manage_review mark (moves on)"))


# ── ripple batches ────────────────────────────────────────────────────────

def _clean_row(owner: Any, raw: Any) -> Dict[str, Any]:
    from src.vault import knowledge as vault_knowledge, review as vault_review
    if not isinstance(raw, dict):
        raise WalkError("A ripple edit is {path, before, after, apply, reason}.")
    hit = vault_knowledge.locate(owner or None, {"path": str(raw.get("path") or "")}, required=False)
    if not hit:
        raise WalkError(f"ripple: no page {raw.get('path')!r}.")
    before = str(raw.get("before") or "")
    after = str(raw.get("after") if raw.get("after") is not None else "")
    if not before.strip():
        raise WalkError(f"ripple {hit[0]}: before = the exact passage to change.")
    if len(before) > C.WIKI_REVIEW_RIPPLE_TEXT_CHARS or len(after) > C.WIKI_REVIEW_RIPPLE_TEXT_CHARS:
        raise WalkError(f"ripple {hit[0]}: before / after over {C.WIKI_REVIEW_RIPPLE_TEXT_CHARS} chars; split it.")
    n = vault_review._body(owner or None, hit[0]).count(before)
    if n != 1:
        raise WalkError(f"ripple {hit[0]}: before is found {n} times on the page; quote one exact passage.")
    return {"path": hit[0], "id": hit[1], "before": before, "after": after, "apply": bool(raw.get("apply", True)),
            "reason": _short(raw.get("reason"), 300), "status": "open"}


def add_ripple(owner: Any, pid: str, correction: Dict[str, Any], rows: Any) -> Dict[str, Any]:
    """One batch the user confirms: rows pre-ticked by the agent's judgement (apply / leave + reason)."""
    if not isinstance(rows, list) or not rows:
        raise WalkError("ripple needs edits: [{path, before, after, apply, reason}] (apply false = true there).")
    clean = [_clean_row(owner, r) for r in rows[:C.WIKI_REVIEW_RIPPLE_ROWS]]
    batch = {"id": "rp-" + uuid.uuid4().hex[:8], "from": _short(correction.get("from"), 400),
             "to": _short(correction.get("to"), 400), "why": _short(correction.get("why"), 400),
             "origin": str(correction.get("origin") or ""), "rows": clean, "status": "open",
             "made": int(time.time())}

    def fn(walk):
        walk["ripples"] = (walk["ripples"] + [batch])[-C.WIKI_REVIEW_RIPPLE_KEEP:]
        return batch
    return _update(owner, pid, fn)


def get_ripple(owner: Any, pid: str, rid: str) -> Dict[str, Any]:
    for r in load(owner, pid)["ripples"]:
        if r["id"] == rid:
            return r
    raise WalkError(f"No ripple batch {rid!r}.")


def finish_ripple(owner: Any, pid: str, rid: str, status: str, results: Optional[Dict[str, str]] = None,
                  run_id: str = "") -> None:
    def fn(walk):
        for r in walk["ripples"]:
            if r["id"] == rid:
                r["status"] = status
                if run_id:
                    r["run_id"] = run_id
                for row in r["rows"]:
                    if results and row["path"] in results:
                        row["status"] = results[row["path"]]
        return walk
    _update(owner, pid, fn)
