"""List reviews.

The wiki review walk over other lists: memories (atoms + rule / preference lines), entities, rules &
preferences, skills, projects. One source per list behind one interface (``Source``): its items, a slice filter over
them, the item's reading view, and its per-item review state. The walk (``review_walk``) keeps item refs:

- page items (wiki, entities): the page path (``*.md``), as before;
- ``mem:<id>``: a memory atom (state in its ``memory_index`` row ``extra``);
- ``line:<page id>#<digest>``: a rule / preference line (``vault.operators`` line id; state in its page's
  frontmatter ``REVIEW_LINES_FM_KEY`` by digest, so an edited line is unreviewed again);
- ``skill:<name>``: a skill;
- ``project:<id>``: a project (state in its ``nav`` JSON, ``review``).

Lists of ``REVIEW_SELF_WALK_LISTS`` (projects) are walked by the user alone: no scoping, brief or Start.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from core.exceptions import VaultError

logger = logging.getLogger(__name__)

_STATE = re.compile(r"^(.+):(\d{4}-\d{2}-\d{2})(?::([a-z]+))?$")


class ReviewListError(VaultError):
    """List review refusal (message for the model / user)."""


# ── list / kind ───────────────────────────────────────────────────────────

def list_of(sl: Optional[Dict[str, Any]]) -> str:
    lst = str((sl or {}).get("list") or "wiki").strip().lower()
    return lst if lst in C.REVIEW_LISTS else "wiki"


def project_kind(lst: str) -> str:
    return C.REVIEW_PROJECT_KINDS.get(lst, C.PROJECT_KIND_WIKI_REVIEW)


def list_of_kind(kind: Any) -> str:
    for lst, k in C.REVIEW_PROJECT_KINDS.items():
        if k == kind:
            return lst
    return ""


def self_walk(lst: Any) -> bool:
    """The user walks this list alone (no scoping, brief or Start; questions prepared ahead)."""
    return lst in C.REVIEW_SELF_WALK_LISTS


def item_alone(ref: str) -> bool:
    """An item of a list the user walks alone."""
    return any(self_walk(name) and src.owns(ref) for name, src in _SOURCES.items())


def is_review_kind(kind: Any) -> bool:
    return kind in C.REVIEW_PROJECT_KIND_SET


def is_page_ref(ref: Any) -> bool:
    return str(ref or "").lower().endswith(".md")


def _today(now: Optional[float] = None) -> str:
    from src.vault.stale import _today as user_today
    return user_today(now)


def _one(text: Any, n: int = 200) -> str:
    return " ".join(str(text or "").split())[:n]


# ── slices ────────────────────────────────────────────────────────────────

def clean_slice(raw: Any) -> Dict[str, Any]:
    """Wiki: ``review.clean_slice`` (no ``list`` key: older slices keep their project). Else
    ``{list, kind, value, name}``. Raises VaultError."""
    from src.vault import review as vault_review
    if not isinstance(raw, dict):
        raise ReviewListError("A review slice is {list?, kind, value}.")
    lst = str(raw.get("list") or "wiki").strip().lower()
    if lst == "wiki":
        return vault_review.clean_slice(raw)
    if lst not in C.REVIEW_LISTS:
        raise ReviewListError(f"list: one of {', '.join(C.REVIEW_LISTS)}.")
    kinds = C.REVIEW_LIST_FILTERS[lst]
    kind = str(raw.get("kind") or "all").strip().lower()
    if kind not in kinds:
        raise ReviewListError(f"A {lst} review slice kind: one of {', '.join(kinds)}.")
    value: Any = raw.get("value")
    if kind in C.REVIEW_MONTH_FILTERS:
        try:
            value = max(1, min(120, int(value or C.REVIEW_STALE_MONTHS_DEFAULT)))
        except (TypeError, ValueError):
            raise ReviewListError(f"{kind}: value = months (a number).")
    elif kind in _VALUE_LABELS:
        value = _one(value, 40).lower()
        if value not in _VALUE_LABELS[kind]:
            raise ReviewListError(f"{kind}: one of {', '.join(_VALUE_LABELS[kind])}.")
    elif kind == "picked":
        items = value if isinstance(value, list) else [value]
        value = [str(v).strip() for v in items if str(v or "").strip()][:C.WIKI_REVIEW_SLICE_MAX]
        if not value:
            raise ReviewListError("A hand-picked slice needs items.")
    elif kind in ("kind", "type", "category", "scope"):
        value = _one(value, 200)
        if not value:
            raise ReviewListError(f"A {kind} slice needs a value.")
    else:
        value = ""
    out = {"list": lst, "kind": kind, "value": value}
    out["name"] = _one(raw.get("name"), 80) or slice_name(out)
    return out


_VALUE_LABELS = {"status": C.REVIEW_PROJECT_STATUS_LABELS, "missing": C.REVIEW_PROJECT_MISSING}


def slice_name(sl: Dict[str, Any]) -> str:
    kind, value = sl.get("kind"), sl.get("value")
    label = C.REVIEW_LIST_LABELS.get(list_of(sl), "").lower()
    if kind == "all":
        return f"all {label}"
    if kind == "unreviewed":
        return f"{label} never reviewed"
    if kind == "due":
        return f"{label} due for review"
    if kind == "stale":
        return f"{label} not reviewed in {value} month{'s' if value != 1 else ''}"
    if kind == "no_progress":
        return f"{label} without progress in {value} month{'s' if value != 1 else ''}"
    if kind == "status":
        return f"{label}: {C.REVIEW_PROJECT_STATUS_LABELS[value].lower()}"
    if kind == "missing":
        return f"{label} with " + ("missing details" if value == "any" else
                                   f"no {C.REVIEW_PROJECT_MISSING[value].lower()}")
    if kind == "waiting":
        return f"{label} not in the wiki yet"
    if kind == "no_facts":
        return f"{label} with no facts"
    if kind == "picked":
        n = len(value or [])
        return f"{n} picked {C.REVIEW_LIST_NOUNS.get(list_of(sl), 'item')}{'' if n == 1 else 's'}"
    if kind == "scope":
        return f"{label} in {'the Rules page' if str(value).lower() == 'global' else 'project ' + str(value).split(':', 1)[-1]}"
    return f"{label}: {kind} {value}"


def _not_since(reviewed: str, months: int, now: Optional[float]) -> bool:
    if not reviewed:
        return True
    try:
        cut = date.fromisoformat(_today(now)) - timedelta(days=int(months) * 30)
        return date.fromisoformat(reviewed) < cut
    except ValueError:
        return True


def due_of(item: Dict[str, Any]) -> str:
    """reviewed + rhythm (the wiki rule, ``stale.due_of``); "" = never reviewed or rhythm never."""
    from src.vault import stale as vault_stale
    return vault_stale.due_of({vault_stale.REVIEWED: item.get("reviewed") or "",
                               vault_stale.EVERY: item.get("every") or ""})


def is_due(item: Dict[str, Any], now: Optional[float] = None) -> bool:
    due = due_of(item)
    return bool(due) and due <= _today(now)


def _matches(item: Dict[str, Any], sl: Dict[str, Any], now: Optional[float]) -> bool:
    kind, value = sl.get("kind"), sl.get("value")
    if item.get("resting") and kind not in ("status", "picked"):
        return False
    if kind == "all":
        return True
    if kind == "unreviewed":
        return not item.get("reviewed")
    if kind == "due":
        return is_due(item, now)
    if kind == "stale":
        return _not_since(item.get("reviewed") or "", int(value or C.REVIEW_STALE_MONTHS_DEFAULT), now)
    if kind == "no_progress":
        return _not_since(item.get("progress") or "", int(value or C.REVIEW_STALE_MONTHS_DEFAULT), now)
    if kind == "status":
        return item.get("status") == value
    if kind == "missing":
        return bool(item.get("missing")) if value == "any" else value in (item.get("missing") or ())
    if kind in ("kind", "type", "category"):
        return (str(item.get("sub") or "") + "/").casefold().startswith(str(value).casefold() + "/")
    if kind == "scope":
        return str(item.get("scope") or "").casefold() == str(value).casefold()
    if kind == "waiting":
        return bool(item.get("waiting"))
    if kind == "no_facts":
        return not item.get("facts")
    if kind == "picked":
        want = set(value or ())
        return item["ref"] in want or bool(item.get("id")) and item["id"] in want
    return False


def items(owner: Any, sl: Dict[str, Any], now: Optional[float] = None) -> List[Dict[str, Any]]:
    """The slice's items (non-wiki lists), list order, <= WIKI_REVIEW_SLICE_MAX."""
    src = source(list_of(sl))
    out = [it for it in src.items(owner) if _matches(it, sl, now)]
    if sl.get("kind") == "picked":
        order = {r: i for i, r in enumerate(sl.get("value") or ())}
        out.sort(key=lambda it: order.get(it["ref"], order.get(it.get("id"), len(order))))
    return out[:C.WIKI_REVIEW_SLICE_MAX]


def refs(owner: Any, sl: Dict[str, Any], now: Optional[float] = None) -> List[str]:
    """Walk refs of a slice (any list)."""
    if list_of(sl) == "wiki":
        from src.vault import review as vault_review
        return vault_review.slice_paths(owner or None, sl, now)
    return [it["ref"] for it in items(owner, sl, now)]


def counts(owner: Any, lst: str, now: Optional[float] = None) -> Dict[str, int]:
    """Items per value-less filter of a list (Review… dialog)."""
    all_items = source(lst).items(owner)
    out = {}
    for kind in C.REVIEW_LIST_FILTERS.get(lst, ()):
        if kind in ("due", "all", "unreviewed", "waiting", "no_facts", *C.REVIEW_MONTH_FILTERS):
            sl = {"list": lst, "kind": kind, "value": C.REVIEW_STALE_MONTHS_DEFAULT if kind in C.REVIEW_MONTH_FILTERS else ""}
            out[kind] = sum(1 for it in all_items if _matches(it, sl, now))
    return out


def default_filter(owner: Any, lst: str) -> str:
    """The dialog's first pick: ``due`` once any item has a rhythm, else ``all``."""
    return "due" if any(it.get("every") for it in source(lst).items(owner)) else "all"


def choices(owner: Any, lst: str) -> Dict[str, List[str]]:
    """Values the value filters take now (kinds / types / categories / scopes present)."""
    all_items = source(lst).items(owner)
    out: Dict[str, List[str]] = {}
    for kind in C.REVIEW_LIST_FILTERS.get(lst, ()):
        if kind in ("kind", "type", "category"):
            subs = {str(it.get("sub") or "") for it in all_items if it.get("sub") and not it.get("resting")}
            out[kind] = sorted({"/".join(s.split("/")[:n + 1]) for s in subs for n in range(s.count("/") + 1)},
                               key=str.casefold)
        elif kind == "status":
            have = {it.get("status") for it in all_items}
            out[kind] = [s for s in C.REVIEW_PROJECT_STATUS_LABELS if s in have]
        elif kind == "missing":
            out[kind] = list(C.REVIEW_PROJECT_MISSING)
        elif kind == "scope":
            out[kind] = sorted({str(it.get("scope") or "") for it in all_items if it.get("scope")},
                               key=lambda s: (s != "global", s.casefold()))
    return out


def choice_labels(owner: Any, lst: str) -> Dict[str, str]:
    """Value -> its name (scope: the Rules page / the project; status, missing)."""
    fixed = {v: name for kind in C.REVIEW_LIST_FILTERS.get(lst, ()) for v, name in _VALUE_LABELS.get(kind, {}).items()}
    if fixed or "scope" not in C.REVIEW_LIST_FILTERS.get(lst, ()):
        return fixed
    return {str(it["scope"]): str(it.get("scope_label") or it["scope"]) for it in source(lst).items(owner)
            if it.get("scope")}


# ── one item ──────────────────────────────────────────────────────────────

def label(ref: str) -> str:
    """Short name of an item ref (stored on the walk entry; fallback when the item is gone)."""
    ref = str(ref or "")
    if is_page_ref(ref):
        return ref.rsplit("/", 1)[-1][:-3]
    if ref.startswith(("skill:", "project:")):
        return ref.partition(":")[2]
    return ref


def item(owner: Any, ref: str) -> Optional[Dict[str, Any]]:
    """Reading view of a non-page item {ref, label, text, where, page, sub, reviewed}; None = gone."""
    ref = str(ref or "")
    for src in _SOURCES.values():
        if src.owns(ref):
            return src.one(owner, ref)
    return None


def mark(owner: Any, ref: str, *, every: Any = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Item reviewed today (+ rhythm). Page items: entity pages through frontmatter."""
    ref = str(ref or "").strip()
    every = str(every or "").strip().lower()
    if every and every not in C.VAULT_REVIEW_EVERY:
        raise ReviewListError(f"every: one of {', '.join(C.VAULT_REVIEW_EVERY)}.")
    for src in _SOURCES.values():
        if src.owns(ref):
            return src.mark(owner, ref, every, _today(now))
    raise ReviewListError(f"{ref!r} is not a review item (mem:<id>, line:<page>#<key>, skill:<name>, "
                          "project:<id>, or an entity page path).")


def new_lines(owner: Any, ref: str, known: Any) -> List[Dict[str, Any]]:
    """The lines of ``ref``'s page that no ref in ``known`` names (added or reworded since)."""
    page = str(ref).partition("#")[0] + "#"
    return [it for it in _SOURCES["rules"].items(owner) if it["ref"].startswith(page) and it["ref"] not in known]


def edited_lines(owner: Any, known: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """``known`` = line refs with their text as last seen; a ref names the text, so an edit changes it:
    {old ref: the line it became}. Not in it: still there, or removed / reworded beyond recognition."""
    import difflib
    refs = [r for r in known if str(r).startswith("line:")]
    if not refs:
        return {}
    have = {it["ref"] for it in _SOURCES["rules"].items(owner)}
    pairs = []
    for ref in refs:
        if ref not in have:
            for it in new_lines(owner, ref, known):
                near = difflib.SequenceMatcher(None, str(known[ref]).casefold(), it["label"].casefold()).ratio()
                if near >= C.REVIEW_LINE_SAME_RATIO:
                    pairs.append((near, ref, it))
    out: Dict[str, Dict[str, Any]] = {}
    for _near, ref, it in sorted(pairs, key=lambda p: -p[0]):
        if ref not in out and all(it["ref"] != x["ref"] for x in out.values()):
            out[ref] = it
    return out


def owns_ref(ref: Any) -> bool:
    ref = str(ref or "")
    return any(src.owns(ref) for src in _SOURCES.values())


# ── sources ───────────────────────────────────────────────────────────────

class Source:
    list = ""

    def items(self, owner: Any) -> List[Dict[str, Any]]:  # pragma: no cover
        raise NotImplementedError

    def owns(self, ref: str) -> bool:
        return False

    def one(self, owner: Any, ref: str) -> Optional[Dict[str, Any]]:
        return next((it for it in self.items(owner) if it["ref"] == ref), None)

    def mark(self, owner: Any, ref: str, every: str, today: str) -> Dict[str, Any]:  # pragma: no cover
        raise NotImplementedError


def _stamp(owner: Any, rel: str, body: str, data: bytes, props: Dict[str, Any]) -> None:
    """Review state into a page's frontmatter at the page's own trust level (only bookkeeping changes: a
    tainted run marking a line must not put the Rules page into Trust)."""
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    level = vault_trust.level_of_path(owner or None, rel)
    with vault_history.actor("system", reason="list review: reviewed", trust=level if level in vault_trust.LEVELS
                             and level != vault_trust.UNKNOWN else None):
        vault_editor.save_page(owner or None, rel, body=body, base_hash=vs._hash(data), set_props=props, view=False)


def _done(ref: str, name: str, today: str, every: str) -> Dict[str, Any]:
    from src.vault import stale as vault_stale
    return {"response": f"Marked {name} reviewed {today}, every {vault_stale.every_label(every)}.", "exit_code": 0, "path": ref}


class LinesSource(Source):
    """Rule / preference lines of the Rules page and the project pages (``vault.operators.lines``: kind by
    section / sub-heading / ``kind:`` mark). Ref ``line:<page id>#<digest>`` = the operators line id."""
    list = "rules"

    def owns(self, ref: str) -> bool:
        return ref.startswith("line:")

    @staticmethod
    def _read(owner: Any, rel: str) -> Tuple[Optional[Dict[str, Any]], str, bytes]:
        from src.vault import store as vs
        try:
            data = vs.confine(vs.owner_root(owner or None), rel).read_bytes()
        except (OSError, VaultError):
            return None, "", b""
        fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
        return vs.parse_frontmatter(fm_text), body, data

    @staticmethod
    def states(fm: Optional[Dict[str, Any]]) -> Dict[str, Tuple[str, str]]:
        """digest -> (reviewed, every) from ``line_reviews`` ["<digest>:YYYY-MM-DD[:every]"]."""
        raw = (fm or {}).get(C.REVIEW_LINES_FM_KEY)
        out: Dict[str, Tuple[str, str]] = {}
        for v in raw if isinstance(raw, list) else []:
            m = _STATE.match(str(v).strip())
            if m:
                out[m.group(1)] = (m.group(2), m.group(3) or "")
        return out

    @staticmethod
    def _where(o: Dict[str, Any]) -> str:
        what = "Preferences" if o.get("kind") == "pref" else "Rules"
        on = "the Rules page" if o.get("scope") == "global" else (o.get("project") or o.get("path") or "")
        anchor = {"tool": f", when using {o.get('target')}", "folder": f", in {o.get('target')}/",
                  "request": f", on request ({o.get('target')})"}.get(o.get("anchor") or "", "")
        return f"{what} on {on}{anchor}"

    def items(self, owner: Any) -> List[Dict[str, Any]]:
        from src.vault import operators
        try:
            rows = operators.lines(owner or None, with_stats=False)["lines"]
        except Exception:
            logger.debug("rules lines not listed", exc_info=True)
            return []
        states: Dict[str, Dict[str, Tuple[str, str]]] = {}
        out = []
        for o in rows:
            if o["path"] not in states:
                states[o["path"]] = self.states(self._read(owner, o["path"])[0])
            digest = o["id"].partition("#")[2]
            reviewed, every = states[o["path"]].get(digest, ("", ""))
            out.append({"ref": f"line:{o['id']}", "label": _one(o["text"], 80),
                        "text": str(o["text"] or "")[:C.REVIEW_ITEM_TEXT_CHARS], "where": self._where(o),
                        "page": o["path"], "sub": o["kind"], "scope": o["scope"],
                        "scope_label": "the Rules page" if o["scope"] == "global" else (o.get("project") or o["path"]),
                        "reviewed": reviewed, "every": every})
        return out

    def mark(self, owner: Any, ref: str, every: str, today: str) -> Dict[str, Any]:
        it = next((x for x in self.items(owner) if x["ref"] == ref), None)
        if it is None:
            raise ReviewListError(f"No line {ref!r} (edited since?); the walk view shows the current refs.")
        rel, digest = it["page"], ref.rpartition("#")[2]
        fm, body, data = self._read(owner, rel)
        if fm is None:
            raise ReviewListError(f"No page {rel!r}.")
        here = {x["ref"].rpartition("#")[2] for x in self.items(owner) if x["page"] == rel}
        st = {k: v for k, v in self.states(fm).items() if k in here}
        st[digest] = (today, every)
        value = [f"{k}:{d}:{e}" if e else f"{k}:{d}" for k, (d, e) in sorted(st.items())]
        _stamp(owner, rel, body, data, {C.REVIEW_LINES_FM_KEY: value})
        return _done(ref, f'"{_one(it["text"], 60)}"', today, every)


class MemoriesSource(Source):
    """Memory atoms (``memory_index`` rows, live) + rule / preference lines."""
    list = "memories"

    def owns(self, ref: str) -> bool:
        return ref.startswith("mem:")

    def atoms(self, owner: Any) -> List[Dict[str, Any]]:
        from core.database import MemoryIndex
        from core.jsonutil import loads_or
        from src.vault import memories
        try:
            sess = memories._session()
        except Exception:
            return []
        try:
            q = sess.query(MemoryIndex.id, MemoryIndex.text, MemoryIndex.category, MemoryIndex.path,
                           MemoryIndex.extra, MemoryIndex.archived).filter(
                MemoryIndex.root == memories._root_key(), MemoryIndex.removed.is_(False))
            key = memories._owner_key(owner)
            q = q.filter(MemoryIndex.owner.is_(None)) if not key else q.filter(MemoryIndex.owner == key)
            rows = q.order_by(MemoryIndex.seq).all()
        finally:
            sess.close()
        facts = memories.facts_rel()
        out = []
        for mid, text, cat, path, extra, archived in rows:
            if archived:
                continue
            try:
                ex = loads_or(extra, {})
            except ValueError:
                ex = {}
            ex = ex if isinstance(ex, dict) else {}
            waiting = str(path or "") == facts
            where = ("not in the wiki yet, on " if waiting else "on ") + str(path or facts)
            out.append({"ref": f"mem:{mid}", "label": _one(text, 80), "text": _one(text, C.REVIEW_ITEM_TEXT_CHARS),
                        "where": where, "page": str(path or facts), "sub": memories._kind(cat), "waiting": waiting,
                        "reviewed": str(ex.get("reviewed") or ""), "every": str(ex.get("review_every") or "")})
        return out

    def items(self, owner: Any) -> List[Dict[str, Any]]:
        return self.atoms(owner) + LinesSource().items(owner)

    def one(self, owner: Any, ref: str) -> Optional[Dict[str, Any]]:
        return next((it for it in self.atoms(owner) if it["ref"] == ref), None)

    def mark(self, owner: Any, ref: str, every: str, today: str) -> Dict[str, Any]:
        from core.database import MemoryIndex
        from core.jsonutil import loads_or
        from src.vault import memories, store as vs
        mid = ref[4:]
        with vs._LOCK:
            sess = memories._session()
            try:
                row = sess.get(MemoryIndex, mid)
                if row is None or row.removed or (row.owner or None) != memories._owner_key(owner):
                    raise ReviewListError(f"No memory {ref!r}.")
                try:
                    extra = loads_or(row.extra, {})
                except ValueError:
                    extra = {}
                extra = extra if isinstance(extra, dict) else {}
                extra.update(reviewed=today, review_every=every)
                row.extra = json.dumps(extra, ensure_ascii=False, default=str, sort_keys=True)
                text = row.text
                sess.commit()
            finally:
                sess.close()
        return _done(ref, f'"{_one(text, 60)}"', today, every)


class EntitiesSource(Source):
    """Entity pages (``Entities/``); state in their frontmatter (``reviewed`` / ``review_every``)."""
    list = "entities"

    def owns(self, ref: str) -> bool:
        return is_page_ref(ref) and ref.casefold().startswith(C.VAULT_ENTITIES_FOLDER.casefold() + "/")

    def items(self, owner: Any) -> List[Dict[str, Any]]:
        from core.database import VaultPage
        from core.jsonutil import loads_or
        from src.entities import vault_entities as ve
        from src.vault import store as vs
        if not vs.enabled():
            return []
        prefix = C.VAULT_ENTITIES_FOLDER.casefold() + "/"
        sess = vs._default_session()
        try:
            rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.frontmatter), VaultPage.owner,
                                    owner or None).all()
        finally:
            sess.close()
        out = []
        for path, fm_raw in sorted(rows, key=lambda r: str(r[0] or "").casefold()):
            if not str(path or "").casefold().startswith(prefix):
                continue
            try:
                fm = loads_or(fm_raw, {})
            except ValueError:
                fm = {}
            if not isinstance(fm, dict) or not ve.is_entity_page(fm):
                continue
            if str(fm.get("status") or "").lower() == "archived":
                continue
            from src.vault import review as vault_review
            facts, _notes = ve.parse_body(vault_review._body(owner or None, path))
            name = str(fm.get("name") or "") or path.rsplit("/", 1)[-1][:-3]
            kind = str(fm.get("kind") or "person").lower()
            out.append({"ref": path, "id": str(fm.get("id") or ""), "label": name, "text": "", "where": f"{kind} entity", "page": path,
                        "sub": kind, "facts": len(facts), "reviewed": str(fm.get("reviewed") or "")[:10],
                        "every": str(fm.get("review_every") or "")})
        return out

    def one(self, owner: Any, ref: str) -> Optional[Dict[str, Any]]:
        return None

    def mark(self, owner: Any, ref: str, every: str, today: str) -> Dict[str, Any]:
        from src.vault import stale as vault_stale, store as vs
        try:
            data = vs.confine(vs.owner_root(owner or None), ref).read_bytes()
        except (OSError, VaultError):
            raise ReviewListError(f"No entity page {ref!r}.")
        fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
        props = vault_stale.review_props(vs.parse_frontmatter(fm_text), body, None, every)
        props[vault_stale.REVIEWED] = today
        props.pop(vault_stale.HASH, None)
        _stamp(owner, ref, body, data, props)
        return _done(ref, f"[[{ref.rsplit('/', 1)[-1][:-3]}]]", today, props.get(vault_stale.EVERY) or "")


class SkillsSource(Source):
    """The owner's own skills (not built-ins, not binned); state in the skills usage store."""
    list = "skills"

    def owns(self, ref: str) -> bool:
        return ref.startswith("skill:")

    @staticmethod
    def _manager():
        from src.skills.store import SkillsManager
        return SkillsManager(C.DATA_DIR)

    def _rows(self, owner: Any) -> List[Dict[str, Any]]:
        try:
            rows = self._manager().load(owner or None) if owner else self._manager().load_all()
        except Exception:
            logger.debug("skills not listed", exc_info=True)
            return []
        return [s for s in rows if s.get("source") != "builtin" and s.get("status") != "binned"
                and (s.get("owner") or "") == (owner or "")]

    def items(self, owner: Any) -> List[Dict[str, Any]]:
        out = []
        for s in sorted(self._rows(owner), key=lambda s: str(s.get("name") or "").casefold()):
            rv = s.get("review") if isinstance(s.get("review"), dict) else {}
            text = "\n\n".join(x for x in (
                _one(s.get("description"), 600),
                ("When to use: " + _one(s.get("when_to_use"), 800)) if s.get("when_to_use") else "") if x)
            out.append({"ref": f"skill:{s.get('name')}", "label": str(s.get("title") or s.get("name") or ""),
                        "text": text[:C.REVIEW_ITEM_TEXT_CHARS], "where": f"skill ({s.get('status') or 'draft'})",
                        "page": str(s.get("page") or ""), "sub": str(s.get("category") or ""),
                        "reviewed": str(rv.get("reviewed") or ""), "every": str(rv.get("every") or "")})
        return out

    def one(self, owner: Any, ref: str) -> Optional[Dict[str, Any]]:
        """The skill with its whole page as the text (When to use, Procedure, Pitfalls, Verification)."""
        it = super().one(owner, ref)
        if it and it.get("page"):
            from src.vault import review as vault_review
            body = vault_review._body(owner or None, it["page"]).strip()
            if body:
                it = {**it, "text": body[:C.REVIEW_ITEM_TEXT_CHARS]}
        return it

    def mark(self, owner: Any, ref: str, every: str, today: str) -> Dict[str, Any]:
        name = ref[6:]
        if not any(s.get("name") == name for s in self._rows(owner)):
            raise ReviewListError(f"No skill {name!r} of yours.")
        self._manager().set_review(name, {"reviewed": today, "every": every}, owner=owner or None)
        return _done(ref, f"skill {name}", today, every)


class ProjectsSource(Source):
    """The owner's projects and idea topics (not the app's own review / restructure projects); archived ones only
    by status or picked. State in the project's ``nav`` JSON."""
    list = "projects"

    def owns(self, ref: str) -> bool:
        return ref.startswith("project:")

    @staticmethod
    def _view(p: Dict[str, Any], tasks: List[Dict[str, Any]]) -> Dict[str, Any]:
        from core.timefmt import parse_iso, to_user
        from src.projects import store as projects
        nav = p.get("nav") or {}
        status = projects.ARCHIVED if p["status"] == projects.ARCHIVED else ("idea" if nav.get("topic") else p["stage"])
        card = ((p.get("code_summary") or {}).get("summary") or {}).get("tldr") or ""
        at = parse_iso((p.get("progress") or {}).get("at")) or parse_iso(p.get("last_activity"))
        review = nav.get("review") or {}
        missing = [k for k, have in (("card", card), ("target", p.get("target")), ("next", tasks)) if not have]
        return {"ref": f"project:{p['id']}", "id": p["id"], "label": p["name"], "text": card,
                "where": " · ".join(x for x in (C.REVIEW_PROJECT_STATUS_LABELS[status], p.get("category")) if x),
                "page": "", "sub": p.get("category") or "", "status": status,
                "resting": status == projects.ARCHIVED, "missing": missing,
                "progress": to_user(at).date().isoformat() if at else "",
                "reviewed": review.get("on") or "", "every": review.get("every") or ""}

    def items(self, owner: Any) -> List[Dict[str, Any]]:
        from src.projects import board, store as projects
        rows = [p for p in projects.list_projects(owner or None, "all")
                if not p.get("kind") and not p.get("one_off") and (p.get("nav") or {}).get("topic") != "loose"]
        tasks = board.open_tasks(owner or None, rows)
        out = [self._view(p, tasks.get(p["id"], [])) for p in rows]
        return sorted(out, key=lambda it: (not it["sub"], it["sub"].casefold(), it["label"].casefold()))

    def one(self, owner: Any, ref: str) -> Optional[Dict[str, Any]]:
        from src.projects import board, spot, store as projects
        try:
            p = projects.get(owner or None, ref.partition(":")[2], detail=False)
        except projects.ProjectError:
            return None
        if p.get("kind") or p.get("one_off"):
            return None
        it = self._view(p, board.open_tasks(owner or None, [p]).get(p["id"], []))
        return {**it, "page": spot.page_path(owner or None, p["id"])}

    def mark(self, owner: Any, ref: str, every: str, today: str) -> Dict[str, Any]:
        from src.projects import nav
        it = self.one(owner, ref)
        if it is None:
            raise ReviewListError(f"No project {ref!r}.")
        nav.set_review(owner or None, it["id"], on=today, every=every or None)
        return _done(ref, it["label"], today, every or it["every"])


_SOURCES: Dict[str, Source] = {"memories": MemoriesSource(), "entities": EntitiesSource(),
                               "rules": LinesSource(), "skills": SkillsSource(), "projects": ProjectsSource()}


def source(lst: str) -> Source:
    if lst not in _SOURCES:
        raise ReviewListError(f"No list {lst!r} to review.")
    return _SOURCES[lst]


# ── pack (scoping input) ──────────────────────────────────────────────────

def pack_text(owner: Any, sl: Dict[str, Any], now: Optional[float] = None) -> Tuple[str, int]:
    """Items of a list slice with where they live and their review state. -> (text, total)."""
    lst = list_of(sl)
    its = items(owner, sl, now)
    head = (f"{C.REVIEW_LIST_LABELS[lst]} slice {sl.get('name')}: {len(its)} item(s). Item refs go in "
            "manage_review checks (pages[].path) and mark (path).")
    lines = [head]
    for it in its:
        state = f"reviewed {it['reviewed']}" if it.get("reviewed") else "never reviewed"
        extra = f", {it['facts']} fact(s)" if "facts" in it else ""
        line = f"- {it['ref']} [{it.get('sub') or lst}] {it['label']} ({it['where']}; {state}{extra})"
        if it.get("text") and it["text"] != it["label"]:
            line += "\n  " + _one(it["text"], 300)
        lines.append(line)
        if sum(len(x) for x in lines) > C.WIKI_REVIEW_PACK_MAX_CHARS:
            lines.append(f"... {len(its) - len(lines) + 1} more (manage_review walk shows each).")
            break
    return "\n".join(lines), len(its)


def queue_text(owner: Any, sl: Dict[str, Any], now: Optional[float] = None) -> str:
    """Never reviewed / not in the default months, for ``manage_review queue`` of a list slice."""
    its = items(owner, sl, now)
    never = [it for it in its if not it.get("reviewed")]
    due = [it for it in its if is_due(it, now)]
    old = [it for it in its if it.get("reviewed") and _not_since(it["reviewed"], C.REVIEW_STALE_MONTHS_DEFAULT, now)]
    out = [f"{sl.get('name')}: {len(its)} item(s), {len(due)} due, {len(never)} never reviewed, {len(old)} not "
           f"reviewed in {C.REVIEW_STALE_MONTHS_DEFAULT} months."]
    out += [f"- {it['ref']} {it['label']}" for it in (due + [x for x in never + old if x not in due])[:40]]
    return "\n".join(out)


def walk_label(owner: Any, ref: str) -> str:
    """Label of a ref for a new walk entry."""
    if is_page_ref(ref):
        return label(ref)
    it = item(owner, ref)
    return it["label"] if it else label(ref)


def goal(sl: Dict[str, Any]) -> str:
    lst = list_of(sl)
    if lst == "wiki":
        return C.WIKI_REVIEW_GOAL.replace("{slice}", str(sl.get("name") or ""))
    if self_walk(lst):
        return C.REVIEW_SELF_WALK_GOAL.format(slice=sl.get("name") or "", noun=C.REVIEW_LIST_NOUNS[lst])
    return C.REVIEW_LIST_GOAL.replace("{list}", C.REVIEW_LIST_LABELS[lst].lower()).replace(
        "{slice}", str(sl.get("name") or ""))


def shown(sl: Dict[str, Any]) -> Tuple[str, str]:
    """(goal, done when) of a review in the user's words."""
    lst = str(sl.get("list") or "wiki")
    words = {"name": sl.get("name") or C.REVIEW_LIST_LABELS.get(lst, "this list"),
             "noun": C.REVIEW_LIST_NOUNS.get(lst, "item"), "nouns": C.REVIEW_LIST_NOUNS_MANY.get(lst, "items")}
    return C.REVIEW_SHOWN[0].format(**words), C.REVIEW_SHOWN[1].format(**words)


def done_when(sl: Dict[str, Any]) -> str:
    if self_walk(list_of(sl)):
        return C.REVIEW_SELF_WALK_DONE_WHEN
    return C.WIKI_REVIEW_DONE_WHEN if list_of(sl) == "wiki" else C.REVIEW_LIST_DONE_WHEN


def lists_view(owner: Any, lst: Optional[str] = None) -> List[Dict[str, Any]]:
    """Review… dialogs: each list (or one) with its filters, counts and value choices."""
    out = []
    for name in ([lst] if lst else [x for x in C.REVIEW_LISTS if x != "wiki"]):
        if name == "wiki":
            out.append(_wiki_view(owner))
            continue
        if name not in _SOURCES:
            raise ReviewListError(f"No list {name!r} to review.")
        out.append({"list": name, "label": C.REVIEW_LIST_LABELS[name], "noun": C.REVIEW_LIST_NOUNS[name],
                    "alone": self_walk(name), "filters": list(C.REVIEW_LIST_FILTERS[name]), "counts": counts(owner, name),
                    "choices": choices(owner, name), "labels": choice_labels(owner, name),
                    "default": default_filter(owner, name),
                    "stale_months": C.REVIEW_STALE_MONTHS_DEFAULT,
                    "modes": list(C.REVIEW_MODES.get(name, ("walk",)))})
    return out


WIKI_FILTERS = ("due", "folder", "tag", "query", "picked")


def _wiki_view(owner: Any) -> Dict[str, Any]:
    """Wiki Review… dialog: slice filters (due / folder / tag / search), coverage per folder, reviews at work."""
    from src.vault import editor as vault_editor, review as vault_review
    v = vault_review.view(owner or None)
    c = v.get("counts") or {}
    folders = [r for r in v.get("tree") or [] if r.get("folder")]
    labels = {r["folder"]: f"{r['folder']}/ · {r['pct']}% reviewed" + (f" · {r['due']} due" if r.get("due") else "")
              + (f" · {r['unconfirmed']} unconfirmed" if r.get("unconfirmed") else "") for r in folders}
    tags = []
    try:
        tags = [t.get("tag") if isinstance(t, dict) else str(t) for t in vault_editor.tags(owner or None)]
    except Exception:
        logger.debug("review dialog: wiki tags not read", exc_info=True)
    return {"list": "wiki", "label": C.REVIEW_LIST_LABELS["wiki"], "noun": C.REVIEW_LIST_NOUNS["wiki"],
            "filters": list(WIKI_FILTERS), "counts": {"due": int(c.get("due") or 0)},
            "choices": {"folder": [r["folder"] for r in folders], "tag": [t for t in tags if t]},
            "labels": labels, "default": "due" if c.get("due") else "folder",
            "stale_months": C.REVIEW_STALE_MONTHS_DEFAULT, "modes": list(C.REVIEW_MODES["wiki"]),
            "summary": {"total": int(v.get("total") or 0), **{k: int(c.get(k) or 0) for k in
                        ("unreviewed", "due", "changed", "unconfirmed", "todo", "needs_more")}},
            "entities_unconfirmed": int(v.get("entities_unconfirmed") or 0),
            "projects": [{"id": p["id"], "name": p["name"], "phase": p.get("phase") or "", "status": p.get("status") or ""}
                         for p in v.get("projects") or []]}


def close(owner: Any, sl: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """``manage_review close`` of a list slice: reviewed today / total, the rest named."""
    its = items(owner, sl, now)
    today = _today(now)
    done = [it for it in its if it.get("reviewed") == today]
    left = [it for it in its if it.get("reviewed") != today]
    text = f"Closed {sl.get('name')}: {len(done)}/{len(its)} reviewed today."
    if left:
        text += " Not reviewed in this run: " + "; ".join(f"{it['ref']} {it['label'][:40]}" for it in left[:20])
    return {"response": text, "exit_code": 0, "reviewed": len(done), "total": len(its)}
