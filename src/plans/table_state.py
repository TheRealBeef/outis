"""A started plan's wiki table against the wiki now: which rows are still open, which were taken out after Start.

``sources`` (kept with the brief) = {kind: {page: [page id, file time]}} at Start: a page that left counts as gone also
when another page has its old path since. Without it paths alone are compared."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

WORDS = {"moves": "move", "merges": "consolidate", "compacts": "compact", "removes": "remove", "rewrites": "rewrite"}
Pages = Dict[str, Tuple[str, int]]


def key(path: Any) -> str:
    return str(path or "").strip().strip("/").removesuffix(".md").lower()


def ns(stamp: Any) -> int:
    try:
        at = datetime.fromisoformat(str(stamp or "").replace("Z", "+00:00"))
    except ValueError:
        return 0
    return int((at if at.tzinfo else at.replace(tzinfo=timezone.utc)).timestamp() * 1e9)


def wiki_pages(owner: Any) -> Pages:
    """{path without .md, lower case: (page id, file time in ns)} of the wiki's pages."""
    from core.database import VaultPage
    from src.constants import VAULT_TRASH_FOLDER
    from src.vault import store as vs
    if not vs.enabled():
        return {}
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.id, VaultPage.mtime_ns), VaultPage.owner,
                                owner or None).all()
    finally:
        sess.close()
    return {key(p): (i, int(t or 0)) for p, i, t in rows if not p.startswith(VAULT_TRASH_FOLDER + "/")}


def _names(kind: str, row: Dict[str, Any]) -> List[str]:
    return [key(x) for x in ([row.get("from")] if kind == "moves" else [row.get("page")] if kind == "rewrites"
                             else row.get("pages") or [])]


def _rows(table: Optional[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    return [(k, m) for k in WORDS for m in (table or {}).get(k) or [] if isinstance(m, dict)]


def _page(name: str, *places: Any) -> str:
    """``name`` as a page key; a bare title names the one page called so."""
    for have in places:
        if name in have:
            return name
        if "/" not in name:
            hits = [p for p in have if p.rsplit("/", 1)[-1] == name]
            if len(hits) == 1:
                return hits[0]
    return name


def _under(page: str, folder: str) -> bool:
    return page.startswith(folder + "/")


def live(table: Optional[Dict[str, Any]], pages: Pages, sources: Optional[Dict[str, Any]] = None,
         since_ns: int = 0) -> List[Tuple[str, Dict[str, Any], List[str]]]:
    """(kind, row, its pages the wiki doesn't show carried out yet) per row."""
    out = []
    froms = [key(m.get("from")) for k, m in _rows(table) if k == "moves"]
    keep = [key(k) for k in (table or {}).get("keep") or []]
    now = {i: p for p, (i, _t) in pages.items()}
    for kind, row in _rows(table):
        known = None if sources is None else sources.get(kind) or {}

        def there(p: str) -> bool:
            return p in pages and (known is None or (known.get(p) or [""])[0] == pages[p][0])

        names = _names(kind, row)
        if kind == "moves":
            src, raw = names[0], str(row.get("to") or "").strip().strip("/")
            to = key(raw)
            page = _page(src, known or {}, pages)
            if any(_under(p, src) for p in (*pages, *(known or ()))):
                own = _under(to, src)  # into its own subfolder: only its own pages move
                deeper = [s for s in froms + keep if _under(s, src)] + ([to] if own else [])
                left = [p for p in pages if _under(p, src) and not (own and "/" in p[len(src) + 1:]) and there(p)
                        and not any(p == d or _under(p, d) for d in deeper)] if to != src else []
            else:
                goal = to if raw.lower().endswith(".md") else f"{to}/{page.rsplit('/', 1)[-1]}"
                left = [page] if there(page) and page not in (goal, to) else []
        elif kind == "rewrites":
            page = _page(names[0], known or {}, pages)
            if known is None:
                left = [page] if since_ns and 0 < pages.get(page, ("", 0))[1] < since_ns else []
            else:
                pid, at = (known.get(page) or ["", 0])[:2]
                left = [page] if pid in now and pages[now[pid]][1] <= at else []
        else:
            stays = {key(row.get("into")), *(key(x) for x in row.get("also") or [])} - {""}
            left = [p for p in (_page(n, known or {}, pages) for n in names) if there(p) and p not in stays]
        out.append((kind, row, left))
    return out


def open_rows(table: Dict[str, Any], pages: Pages, sources: Optional[Dict[str, Any]] = None,
              since_ns: int = 0) -> List[str]:
    out = []
    for kind, row, left in live(table, pages, sources, since_ns):
        if not left:
            continue
        if kind == "moves":
            out.append(f"move {row.get('from')} -> {row.get('to')}"
                       + (f" ({len(left)} pages still there)" if len(left) > 1 else ""))
        elif kind == "rewrites":
            out.append(f"rewrite {row.get('page')}")
        else:
            still = [str(p) for p in row.get("pages") or [] if _page(key(p), left) in left]
            out.append(f"{WORDS[kind]} {', '.join(still[:4])}" + (f" -> {row['into']}" if row.get("into") else ""))
    return out


def remember(table: Optional[Dict[str, Any]], pages: Pages, old: Optional[Dict[str, Any]] = None,
             old_table: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """``sources`` of ``table`` as the wiki is now; a source ``old_table`` had keeps what was remembered of it."""
    out = {k: dict(v) for k, v in (old or {}).items()}
    had = {(k, n) for k, m in _rows(old_table) for n in _names(k, m)} if old is not None else set()
    for kind, row in _rows(table):
        mine = out.setdefault(kind, {})
        for name in _names(kind, row):
            if (kind, name) in had:
                continue
            inside = [p for p in pages if _under(p, name)] if kind == "moves" else []
            for p in inside or [_page(name, pages)]:
                if p in pages:
                    mine[p] = list(pages[p]) if kind == "rewrites" else [pages[p][0]]
    return out


def to_do(table: Dict[str, Any], pages: Pages, sources: Optional[Dict[str, Any]],
          old_table: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """``table`` without what the started plan already carried out (its sources are gone, rightly)."""
    had = {(k, n) for k, m in _rows(old_table) for n in _names(k, m)}
    out = {**table, **{k: [] for k in WORDS}}
    for kind, row, left in live(table, pages, sources):
        known = (sources or {}).get(kind) or {}
        stays = {key(row.get("into")), *(key(x) for x in row.get("also") or [])}

        def done(name: str) -> bool:
            p = _page(name, known, pages)
            if (kind, name) not in had and p not in known:
                return False
            if kind == "moves":
                return not left
            return p not in pages if kind == "rewrites" or p in stays else p not in left

        gone = {n for n in _names(kind, row) if done(n)}
        if kind in ("moves", "rewrites"):
            if not gone:
                out[kind].append(row)
            continue
        rest = [p for p in row.get("pages") or [] if key(p) not in gone]
        if rest:
            out[kind].append({**row, "pages": rest})
    return out


def dropped(old: Dict[str, Any], old_table: Optional[Dict[str, Any]], table: Optional[Dict[str, Any]],
            sources: Dict[str, Any], pages: Pages, since_ns: int, at: str) -> List[Dict[str, Any]]:
    """Rows taken out after Start before they were carried out: those of brief ``old`` (minus the ones back in) and
    the new ones."""
    from src.constants import BRIEF_ITEM_CHARS, BRIEF_LIST_MAX
    from src.plans.brief import row_text
    still: Dict[str, set] = {}
    for kind, _row, left in live(table, pages, sources, since_ns):
        still.setdefault(kind, set()).update(left)
    out = [d for d in old.get("dropped") or [] if not still.get(d["kind"], set()) & set(d["pages"])]
    for kind, row, left in live(old_table, pages, old.get("sources"), since_ns):
        gone = [p for p in left if p not in still.get(kind, set())]
        if gone:
            part = f" (of these: {', '.join(gone[:BRIEF_LIST_MAX])})" if len(gone) < max(len(left), len(_names(kind, row))) else ""
            out.append({"kind": kind, "row": row_text(kind, row)[:BRIEF_ITEM_CHARS] + part, "pages": gone, "at": at})
    return out
