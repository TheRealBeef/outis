"""Restructure proposal -> resulting wiki tree (pure).

``clean`` turns a brief's proposal into ``{moves, merges, new_folders, keep, why}``; ``compute`` applies it to
the wiki's ordinary pages and folders: per page old -> new path, per folder a status on the Now and Proposed
side with page counts, the issues (blocking: missing source, collision, fixed folder, a folder onto itself, a
page moved twice, too many moves; shown only: unplaced pages) and the execution instructions helpers follow
(``instructions``: subfolder, merge by full path, rename via move + new_title). No DB, no model.

Moves: ``from`` = a folder (whole folder moves / renames; ``to`` = its new path, an existing folder = merged
into it) or a page (``to`` = a folder it goes into, or a page path ending in .md = renamed). A page move beats
its folder's move; a subfolder's move beats its parent's. A folder moved into its own subfolder (X -> X/Sub)
moves only X's own pages there. Merges: ``{pages, into}`` (``into`` = the final page path; a bare title that
names one page = that page).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

STATUSES = ("new", "renamed", "moved", "merged", "emptied", "trimmed", "moved_in", "moved_out", "unchanged")
BLOCKING = ("missing_source", "collision", "fixed_folder", "into_itself", "conflict", "too_many", "bad_destination")
INSTRUCTION_KINDS = ("subfolder", "rename", "consolidate", "compact", "remove", "rewrite")
ROOT = ""


def _path(v: Any, limit: int = 300) -> str:
    text = " ".join(str(v or "").replace("\\", "/").split()).strip().strip("/")
    while "//" in text:
        text = text.replace("//", "/")
    return text[:limit]


def _md(p: str) -> str:
    return p if p.lower().endswith(".md") else p + ".md"


def _folder(p: str) -> str:
    return p.rsplit("/", 1)[0] if "/" in p else ROOT


def _name(p: str) -> str:
    return p.rsplit("/", 1)[-1]


def _ancestors(f: str) -> List[str]:
    out = []
    while f:
        out.append(f)
        f = _folder(f)
    return out


def _under(p: str, f: str) -> bool:
    return bool(f) and p.lower().startswith(f.lower() + "/")


def _stem(p: str) -> str:
    n = _name(p)
    return (n[:-3] if n.lower().endswith(".md") else n).lower()


def _group_instruction(kind: str, pages: List[str], to: str = "", why: str = "",
                       also: Optional[List[str]] = None) -> Dict[str, Any]:
    """Execution instruction over several pages (consolidate | compact | remove | rewrite)."""
    names = ", ".join(pages)
    because = f" ({why})" if why else ""
    if kind == "consolidate" and also:
        outs = ", ".join([to, *also])
        text = (f"consolidate into {outs}{because}: read all of {names}; split what they hold by subtopic over "
                f"those pages, each one coherent page organised by subject: every fact, number, date, decision, open "
                f"task, link and source kept once, repetition dropped, the pages linking each other; first write "
                f"each of {', '.join(also)} (write_wiki write), then write_wiki consolidate paths=[those] "
                f"into={to} also=[{', '.join(also)}] content=<{to}'s page> (checked against all of them). Links and "
                f"aliases of the old pages follow to {to}; the old pages go to Trash.")
    elif kind == "consolidate":
        text = (f"consolidate into {to}{because}: read all of {names}; write {to} as one coherent page organised "
                f"by subject, not by source page: every fact, number, date, decision, open task, link and source "
                f"kept once, repetition dropped; then write_wiki consolidate paths=[those] into={to} content=<the "
                f"page>. Links and aliases follow; the old pages go to Trash.")
    elif kind == "compact":
        text = (f"compact into {to}{because}: for each of {names}: read it, distil what still matters (key facts, "
                f"process steps, ideas, open tasks; nothing invented) into a short section, then write_wiki compact "
                f"path=<page> into={to} content=<section>. The page goes to Trash; its links open {to}.")
    elif kind == "remove":
        text = (f"remove{because}: organise_wiki delete each of {names} (to Trash). One that holds a fact no other "
                f"page has: report it instead of deleting.")
    else:
        text = (f"rewrite {names} whole in place{because}: read it, then write_wiki rewrite path={names} "
                f"content=<the full page>: same subject, every fact kept, clearer structure and wording.")
    out = {"kind": kind, "from": pages[0] if pages else "", "to": to or (pages[0] if pages else ""),
           "pages": list(pages), "text": text}
    if also:
        out["also"] = list(also)
    return out


def _instruction(kind: str, src: str, to: str, n: int = 0) -> Dict[str, Any]:
    """Execution instruction for the worker (template text)."""
    if kind == "subfolder":
        text = (f"{src}/ -> {to}/: move only {src}'s own {n} page(s) into {to}/ (organise_wiki move or bulk_move, "
                f"page by page); its subfolders stay where they are.")
    else:
        text = (f"rename: organise_wiki move {src} with new_title {_folder(to) + '/' if _folder(to) else ''}"
                f"{_name(to)[:-3] if to.lower().endswith('.md') else _name(to)}.")
    return {"kind": kind, "from": src, "to": to, "text": text}


def clean(value: Any, *, empty: bool = False) -> Optional[Dict[str, Any]]:
    """Brief proposal -> ``{moves: [{from, to}], merges: [{pages, into, why?}], compacts: [{pages, into, why?}],
    removes: [{pages, why?}], rewrites: [{page, why?}], new_folders, keep, why, clipped}``; None when it proposes
    nothing (``empty``: the empty table). ``folders`` (older briefs) = new_folders."""
    from src.constants import (BRIEF_ITEM_CHARS, BRIEF_TEXT_MAX_CHARS, WIKI_PROPOSAL_COMPACTS_MAX,
                               WIKI_PROPOSAL_FOLDERS_MAX, WIKI_PROPOSAL_KEEP_MAX, WIKI_PROPOSAL_MERGE_PAGES_MAX,
                               WIKI_PROPOSAL_MERGES_MAX, WIKI_PROPOSAL_MOVES_MAX, WIKI_PROPOSAL_REMOVES_MAX,
                               WIKI_PROPOSAL_REWRITES_MAX)
    if not isinstance(value, dict):
        return None

    def p(v: Any) -> str:
        return _path(v, BRIEF_ITEM_CHARS)

    def paths(raw: Any, limit: int) -> List[str]:
        out: List[str] = []
        for f in raw if isinstance(raw, list) else ([raw] if raw else []):
            x = p((f.get("path") or f.get("folder")) if isinstance(f, dict) else f)
            if x and x.lower() not in {o.lower() for o in out}:
                out.append(x)
        return out[:limit]

    moves, seen = [], set()
    raw_moves = value.get("moves") if isinstance(value.get("moves"), list) else []
    for m in raw_moves:
        if isinstance(m, dict) and p(m.get("from")) and p(m.get("to")):
            key = (p(m.get("from")).lower(), p(m.get("to")).lower())
            if key not in seen:
                seen.add(key)
                moves.append({"from": p(m.get("from")), "to": p(m.get("to"))})
    def why(m: Dict[str, Any]) -> Dict[str, str]:
        w = str(m.get("why") or "").strip()[:BRIEF_ITEM_CHARS]
        return {"why": w} if w else {}

    def groups(key: str, with_into: bool) -> List[Dict[str, Any]]:
        out_g = []
        for m in value.get(key) if isinstance(value.get(key), list) else []:
            if not isinstance(m, dict):
                continue
            group = paths(m.get("pages") or m.get("page") or m.get("path"), WIKI_PROPOSAL_MERGE_PAGES_MAX)
            targets = [_md(x) for x in paths(m.get("into"), WIKI_PROPOSAL_MERGE_PAGES_MAX)] if with_into else []
            if key == "merges":
                targets += [_md(x) for x in paths(m.get("also"), WIKI_PROPOSAL_MERGE_PAGES_MAX)
                            if _md(x).lower() not in {t.lower() for t in targets}]
            if group and (targets or not with_into):
                item = {"pages": group, **({"into": targets[0]} if with_into else {}), **why(m)}
                if len(targets) > 1 and key == "merges":
                    item["also"] = targets[1:]
                out_g.append(item)
        return out_g

    merges, compacts, removes = groups("merges", True), groups("compacts", True), groups("removes", False)
    rewrites, seen_rw = [], set()
    for m in value.get("rewrites") if isinstance(value.get("rewrites"), list) else []:
        page = p((m.get("page") or m.get("path")) if isinstance(m, dict) else m)
        if page and page.lower() not in seen_rw:
            seen_rw.add(page.lower())
            rewrites.append({"page": _md(page), **(why(m) if isinstance(m, dict) else {})})
    out = {"moves": moves[:WIKI_PROPOSAL_MOVES_MAX], "merges": merges[:WIKI_PROPOSAL_MERGES_MAX],
           "compacts": compacts[:WIKI_PROPOSAL_COMPACTS_MAX], "removes": removes[:WIKI_PROPOSAL_REMOVES_MAX],
           "rewrites": rewrites[:WIKI_PROPOSAL_REWRITES_MAX],
           "new_folders": paths(value.get("new_folders") or value.get("folders"), WIKI_PROPOSAL_FOLDERS_MAX),
           "keep": paths(value.get("keep"), WIKI_PROPOSAL_KEEP_MAX),
           "why": str(value.get("why") or "").strip()[:BRIEF_TEXT_MAX_CHARS]}
    clipped = (max(0, len(moves) - WIKI_PROPOSAL_MOVES_MAX) + max(0, len(merges) - WIKI_PROPOSAL_MERGES_MAX)
               + max(0, len(compacts) - WIKI_PROPOSAL_COMPACTS_MAX) + max(0, len(removes) - WIKI_PROPOSAL_REMOVES_MAX)
               + max(0, len(rewrites) - WIKI_PROPOSAL_REWRITES_MAX))
    if clipped:
        out["clipped"] = clipped
    if not empty and not any(out[k] for k in ("moves", "merges", "compacts", "removes", "rewrites", "new_folders")):
        return None
    return out


class _Index:
    def __init__(self, pages: Iterable[str], folders: Iterable[str]):
        self.pages = sorted({_path(x, 1000) for x in pages if _path(x, 1000)}, key=str.lower)
        self.page_lc = {x.lower(): x for x in self.pages}
        fs = set()
        for f in list(folders) + [_folder(x) for x in self.pages]:
            fs.update(_ancestors(_path(f, 1000)))
        self.folders = sorted(fs, key=str.lower)
        self.folder_lc = {f.lower(): f for f in self.folders}
        self.stems: Dict[str, List[str]] = {}
        for x in self.pages:
            self.stems.setdefault(_name(x)[:-3].lower() if x.lower().endswith(".md") else _name(x).lower(), []).append(x)

    def resolve(self, src: str) -> Tuple[str, str]:
        """-> (kind folder | page | "", path)."""
        lc = src.lower()
        if lc in self.folder_lc:
            return "folder", self.folder_lc[lc]
        if lc in self.page_lc:
            return "page", self.page_lc[lc]
        if _md(lc) in self.page_lc:
            return "page", self.page_lc[_md(lc)]
        if "/" not in src:
            hits = self.stems.get(lc[:-3] if lc.endswith(".md") else lc) or []
            if len(hits) == 1:
                return "page", hits[0]
        return "", src


def _note_dir(p: str) -> str:
    from src.constants import VAULT_NOTE_ATTACHMENTS_DIR
    stem = _name(p)[:-3] if p.lower().endswith(".md") else _name(p)
    return "/".join(x for x in (_folder(p), VAULT_NOTE_ATTACHMENTS_DIR, stem) if x)


def _area(p: str) -> bool:
    from src.constants import VAULT_NOTE_ATTACHMENTS_DIR
    return any(x.lower() == VAULT_NOTE_ATTACHMENTS_DIR.lower() for x in _path(p, 1000).split("/"))


def compute(pages: Iterable[str], folders: Iterable[str], proposal: Optional[Dict[str, Any]], *,
            fixed: Iterable[str] = (), inbox: str = "Inbox", unplaced: bool = True,
            attachments: Iterable[str] = ()) -> Dict[str, Any]:
    """Apply ``proposal`` (``clean`` output) to the wiki's ordinary ``pages`` (paths with .md) and ``folders``
    (also empty ones). ``fixed`` = top folders nothing may move into or out of. ``unplaced`` = report pages left
    at the top level, in ``inbox`` or in a folder the proposal partly empties. ``attachments`` = pages with an
    attachments folder: a moved / merged one's row names where the folder goes (attachments folders are never
    folders of the tree)."""
    from src.constants import WIKI_PROPOSAL_ISSUE_PATHS
    prop = proposal or {}
    pages = [x for x in pages if not _area(_folder(_path(x, 1000)))]
    ix = _Index(pages, [f for f in folders if not _area(f)])
    fixed_lc = {str(f).lower() for f in fixed if f}
    issues: List[Dict[str, Any]] = []

    def issue(kind: str, text: str, paths: List[str], ref: Optional[Dict[str, Any]] = None) -> None:
        item = {"kind": kind, "blocking": kind in BLOCKING, "text": text,
                "paths": paths[:WIKI_PROPOSAL_ISSUE_PATHS], "count": len(paths)}
        if ref:
            item.update(ref)
        issues.append(item)

    def is_fixed(p: str) -> bool:
        return bool(p) and p.split("/", 1)[0].lower() in fixed_lc

    planned = set(ix.folder_lc)
    for f in prop.get("new_folders") or []:
        planned.update(a.lower() for a in _ancestors(_path(f)))

    folder_dests = set()
    for m in prop.get("moves") or []:
        if ix.resolve(_path(m.get("from")))[0] == "folder":
            d = _path(m.get("to"))
            folder_dests.add((d[:-3] if d.lower().endswith(".md") else d).lower())

    def real(folder: str) -> bool:
        return not folder or folder.lower() in planned or folder.lower() in folder_dests

    def bad_dest(path: str, ref: Dict[str, Any], what: str) -> bool:
        """Destination folder is real (exists, in new_folders, a folder move's destination) or one new level
        under a real one; deeper undeclared paths = blocking (a description written as a path)."""
        folder = path if not path.lower().endswith(".md") else _folder(path)
        if real(folder) or real(_folder(folder)):
            return False
        issue("bad_destination", f"{what} {path}: no such folder and none planned (a destination is a folder or "
              f"page path; add new folders to new_folders, and say merges as merges, not inside a move).",
              [path], ref)
        return True

    if prop.get("clipped"):
        issue("too_many", f"{prop['clipped']} more item(s) than one proposal holds: move whole folders instead "
              "of their pages, or split the work over runs.", [])

    page_moves: Dict[str, Tuple[str, int]] = {}
    folder_moves: List[Tuple[str, str, int]] = []
    subfolders: List[Tuple[str, str, int]] = []
    instructions: List[Dict[str, Any]] = []
    moves_out: List[Dict[str, Any]] = []
    for i, m in enumerate(prop.get("moves") or []):
        src, to = _path(m.get("from")), _path(m.get("to"))
        row = {"i": i, "from": src, "to": to, "kind": "", "pages": 0, "status": "ok"}
        moves_out.append(row)
        if is_fixed(src) or is_fixed(to):
            row["status"] = "fixed"
            issue("fixed_folder", f"{src} -> {to}: internal folders never move and nothing moves into them.",
                  [src if is_fixed(src) else to], {"move": i})
            continue
        kind, path = ix.resolve(src)
        if not kind:
            inside = to.lower() + "/" + _name(src).lower()
            done = inside in ix.folder_lc or _md(inside) in ix.page_lc \
                or (to.lower().endswith(".md") and to.lower() in ix.page_lc)
            row["status"] = "applied" if done else "missing"
            if not done:
                issue("missing_source", f"{src}: no such folder or page.", [src], {"move": i})
            continue
        row.update(kind=kind, from_resolved=path)
        if bad_dest(to if kind == "page" else (to[:-3] if to.lower().endswith(".md") else to), {"move": i}, "move to"):
            row["status"] = "bad_destination"
            continue
        if kind == "folder":
            dest = to[:-3] if to.lower().endswith(".md") else to
            if dest.lower() == path.lower():
                row["status"] = "into_itself"
                issue("into_itself", f"{path} -> {dest}: a folder can't move onto itself.", [path], {"move": i})
                continue
            row["to"] = dest
            if _under(dest, path):
                row["status"] = "subfolder"
                subfolders.append((path, dest, i))
                continue
            folder_moves.append((path, dest, i))
        else:
            new = to if to.lower().endswith(".md") else (to + "/" + _name(path))
            if to.lower().endswith(".md") and _name(new).lower() != _name(path).lower():
                instructions.append({**_instruction("rename", path, new), "move": i})
            if path in page_moves and page_moves[path][0].lower() != new.lower():
                row["status"] = "conflict"
                issue("conflict", f"{path} is moved twice (to {page_moves[path][0]} and {new}).", [path], {"move": i})
                continue
            page_moves[path] = (new, i)
    for path, dest, i in subfolders:  # after explicit page moves: those win
        own = [pg for pg in ix.pages if _folder(pg).lower() == path.lower() and pg not in page_moves]
        for pg in own:
            page_moves[pg] = (dest + "/" + _name(pg), i)
        instructions.append({**_instruction("subfolder", path, dest, len(own)), "move": i})

    merge_of: Dict[str, Tuple[str, int]] = {}
    merges_out: List[Dict[str, Any]] = []
    for j, mg in enumerate(prop.get("merges") or []):
        into_given = _path(mg.get("into"))
        into_kind, into = ix.resolve(into_given)
        raws = [_path(x) for x in mg.get("pages") or []]
        if into_kind != "page":
            into = _md(into_given)
            if "/" not in into_given:
                named = {ix.resolve(x)[1].lower() for x in raws if ix.resolve(x)[0] == "page"}
                rest = [h for h in ix.stems.get(_stem(into_given)) or [] if h.lower() not in named]
                if len(rest) == 1:
                    into = rest[0]
        row = {"i": j, "into": into, "pages": [], "status": "ok", "missing": []}
        if into_kind != "page" and bad_dest(into, {"merge": j}, "merge into"):
            row["status"] = "bad_destination"
        also = []
        for a in mg.get("also") or []:
            a_kind, a_path = ix.resolve(_path(a))
            also.append(a_path if a_kind == "page" else _md(_path(a)))
            if a_kind != "page" and bad_dest(also[-1], {"merge": j}, "merge also into"):
                row["status"] = "bad_destination"
        if also:
            row["also"] = also
            for a in also:
                if is_fixed(a):
                    row["status"] = "fixed"
                    issue("fixed_folder", f"merge into {a}: internal folders take no merges.", [a], {"merge": j})
        merges_out.append(row)
        if is_fixed(into):
            row["status"] = "fixed"
            issue("fixed_folder", f"merge into {into}: internal folders take no merges.", [into], {"merge": j})
            continue
        for src in raws:
            if is_fixed(src):
                row["status"] = "fixed"
                issue("fixed_folder", f"merge of {src}: internal pages are never merged.", [src], {"merge": j})
                continue
            kind, path = ix.resolve(src)
            if kind != "page" and "/" not in src:
                rest = [h for h in ix.stems.get(_stem(src)) or [] if h.lower() != into.lower()]
                if len(rest) == 1:
                    kind, path = "page", rest[0]
            if kind != "page":
                row["missing"].append(src)
                continue
            if path.lower() == into.lower():
                row["split"] = True if also else row.get("split", False)
                continue
            if path in merge_of and merge_of[path][1] != j:
                issue("conflict", f"{path} is in two merges.", [path], {"merge": j})
                continue
            row["pages"].append(path)
            merge_of[path] = (into, j)
        if row["missing"]:
            row["status"] = "missing"
            issue("missing_source", f"merge into {into}: no such page(s).", row["missing"], {"merge": j})
        if (row["pages"] or row.get("split")) and row["status"] == "ok":
            names = row["pages"] + ([into] if row.get("split") else [])
            instructions.append({**_group_instruction("consolidate", names, into, mg.get("why", ""),
                                                      also=also), "merge": j})
        if mg.get("why"):
            row["why"] = mg["why"]

    gone_as: Dict[str, str] = {p_: "merged" for p_ in merge_of}

    done_word = {"compact": "compacted", "remove": "removed", "rewrite": "rewritten"}

    def take(src: str, ref: Dict[str, Any], what: str) -> Tuple[str, str]:
        """-> (path | "", problem)."""
        if is_fixed(src):
            issue("fixed_folder", f"{what} {src}: internal pages are never {done_word[what]}.", [src], ref)
            return "", "fixed"
        kind, path = ix.resolve(src)
        if kind != "page":
            return "", "missing"
        if path in gone_as:
            issue("conflict", f"{path} is {gone_as[path]} and can't also be {done_word[what]}.", [path], ref)
            return "", "conflict"
        return path, ""

    compact_of: Dict[str, Tuple[str, int]] = {}
    compacts_out: List[Dict[str, Any]] = []
    for j, cg in enumerate(prop.get("compacts") or []):
        into_given = _path(cg.get("into"))
        into_kind, into = ix.resolve(into_given)
        if into_kind != "page":
            into = _md(into_given)
        row = {"i": j, "into": into, "pages": [], "status": "ok", "missing": [], "why": cg.get("why", "")}
        compacts_out.append(row)
        if into_kind != "page" and bad_dest(into, {"compact": j}, "compact into"):
            row["status"] = "bad_destination"
            continue
        if is_fixed(into):
            row["status"] = "fixed"
            issue("fixed_folder", f"compact into {into}: internal folders take no compacted pages.", [into],
                  {"compact": j})
            continue
        for src in [_path(x) for x in cg.get("pages") or []]:
            path, bad = take(src, {"compact": j}, "compact")
            if bad == "missing":
                row["missing"].append(src)
            if not path or path.lower() == into.lower():
                continue
            row["pages"].append(path)
            compact_of[path] = (into, j)
            gone_as[path] = "compacted"
        if row["missing"]:
            row["status"] = "missing"
            issue("missing_source", f"compact into {into}: no such page(s).", row["missing"], {"compact": j})
        if row["pages"] and row["status"] == "ok":
            instructions.append({**_group_instruction("compact", row["pages"], into, row["why"]), "compact": j})

    removed: Dict[str, int] = {}
    removes_out: List[Dict[str, Any]] = []
    for j, rg in enumerate(prop.get("removes") or []):
        row = {"i": j, "pages": [], "status": "ok", "missing": [], "why": rg.get("why", "")}
        removes_out.append(row)
        for src in [_path(x) for x in rg.get("pages") or []]:
            path, bad = take(src, {"remove": j}, "remove")
            if bad == "missing":
                row["missing"].append(src)
            if not path:
                continue
            row["pages"].append(path)
            removed[path] = j
            gone_as[path] = "removed"
        if row["missing"]:
            row["status"] = "missing"
            issue("missing_source", "remove: no such page(s).", row["missing"], {"remove": j})
        if row["pages"]:
            instructions.append({**_group_instruction("remove", row["pages"], "", row["why"]), "remove": j})

    for j, cg in enumerate(compacts_out):
        host = cg["into"]
        if host in gone_as:
            cg["status"] = "conflict"
            issue("conflict", f"compact into {host}, which is {gone_as[host]} itself.", [host], {"compact": j})
    for j, mg in enumerate(merges_out):
        if mg["into"] in gone_as and mg["into"] not in merge_of:
            mg["status"] = "conflict"
            issue("conflict", f"merge into {mg['into']}, which is {gone_as[mg['into']]} itself.", [mg["into"]],
                  {"merge": j})

    rewrite_of: Dict[str, int] = {}
    rewrites_out: List[Dict[str, Any]] = []
    for j, rw in enumerate(prop.get("rewrites") or []):
        src = _path(rw.get("page"))
        row = {"i": j, "page": src, "status": "ok", "why": rw.get("why", "")}
        rewrites_out.append(row)
        path, bad = take(src, {"rewrite": j}, "rewrite")
        if bad == "missing":
            row["status"] = "missing"
            issue("missing_source", f"rewrite {src}: no such page.", [src], {"rewrite": j})
        elif bad:
            row["status"] = bad
        if not path:
            continue
        row["page"] = path
        rewrite_of[path] = j
        instructions.append({**_group_instruction("rewrite", [path], "", row["why"]), "rewrite": j})

    keep = [_path(k) for k in prop.get("keep") or []]

    def kept(p: str) -> bool:
        return any(p.lower() == k.lower() or _md(k).lower() == p.lower() or _under(p, k) for k in keep if k)

    by_depth = sorted(folder_moves, key=lambda t: -t[0].count("/"))
    rows: List[Dict[str, Any]] = []
    for pg in ix.pages:
        if pg in merge_of:
            to, ref = merge_of[pg]
            rows.append({"from": pg, "to": to, "how": "merge", "merge": ref})
            continue
        if pg in compact_of:
            to, ref = compact_of[pg]
            rows.append({"from": pg, "to": to, "how": "compact", "compact": ref})
            continue
        if pg in removed:
            rows.append({"from": pg, "to": pg, "how": "remove", "remove": removed[pg]})
            continue
        if pg in page_moves:
            to, ref = page_moves[pg]
            rows.append({"from": pg, "to": to, "how": "move", "move": ref})
            continue
        hit = next(((s, d, i) for s, d, i in by_depth if _under(pg, s)), None)
        if hit:
            s, d, i = hit
            rows.append({"from": pg, "to": d + pg[len(s):], "how": "folder", "move": i})
            continue
        rows.append({"from": pg, "to": pg, "how": "keep" if kept(pg) else "stay"})
    for r in rows:
        ref = r.get("move")
        if ref is not None and r["how"] in ("move", "folder"):
            moves_out[ref]["pages"] += 1
        if r["from"] in rewrite_of:
            r["rewrite"] = rewrite_of[r["from"]]
    split_of = {mg["into"]: mg for mg in merges_out if mg.get("split")}
    for r in rows:
        if r["from"] in split_of and r["how"] in ("stay", "keep"):
            r["split"] = split_of[r["from"]].get("also") or []
    with_files = {_path(x, 1000).lower() for x in attachments}
    for r in rows:
        if r["from"].lower() in with_files and r["to"].lower() != r["from"].lower():
            r["attachments"] = {"from": _note_dir(r["from"]), "to": _note_dir(r["to"])}

    landing: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        landing.setdefault(r["to"].lower(), []).append(r)
    for to_lc, group in landing.items():
        plain = [r for r in group if r["how"] not in ("merge", "compact", "remove")]
        if len(plain) > 1:
            for r in plain:
                r["collision"] = True
            issue("collision", f"{len(plain)} pages would land on {plain[0]['to']}.", [r["from"] for r in plain],
                  {"to": plain[0]["to"]})

    folder_dest = {s.lower(): (d, i) for s, d, i in folder_moves}
    before_lc = {f.lower() for f in ix.folders}

    def counts(paths: List[str], fs: Iterable[str]) -> Dict[str, Tuple[int, int]]:
        direct: Dict[str, int] = {}
        total: Dict[str, int] = {}
        for x in paths:
            f = _folder(x)
            direct[f.lower()] = direct.get(f.lower(), 0) + 1
            for a in _ancestors(f):
                total[a.lower()] = total.get(a.lower(), 0) + 1
        total[ROOT] = len(paths)
        return {f.lower(): (direct.get(f.lower(), 0), total.get(f.lower(), 0)) for f in fs}

    folded = ("merge", "compact")
    extra = {a for mg in merges_out if mg["pages"] or mg.get("split") for a in mg.get("also") or []}
    after_paths = [r["to"] for r in rows if r["how"] not in folded + ("remove",)] + sorted(
        {r["to"] for r in rows if r["how"] in folded and r["to"].lower() not in ix.page_lc}
        | {a for a in extra if a.lower() not in ix.page_lc}, key=str.lower)
    after_set: Dict[str, str] = {}
    for x in after_paths:
        for a in _ancestors(_folder(x)):
            after_set.setdefault(a.lower(), a)
    for f in prop.get("new_folders") or []:
        f = _path(f)
        if f and not is_fixed(f):
            for a in _ancestors(f):
                after_set.setdefault(a.lower(), a)
    for s, d, _i in folder_moves:
        for a in _ancestors(d):
            after_set.setdefault(a.lower(), a)
    gone = set()
    for f in ix.folders:
        if any(f.lower() == s.lower() or _under(f, s) for s, _d, _i in folder_moves):
            gone.add(f.lower())
        elif f.lower() not in after_set:
            after_set[f.lower()] = f
    in_out: Dict[str, List[int]] = {}
    for r in rows:
        a, b = _folder(r["from"]).lower(), _folder(r["to"]).lower()
        if a != b:
            in_out.setdefault(a, [0, 0])[1] += 1
            in_out.setdefault(b, [0, 0])[0] += 1
    now_counts = counts(ix.pages, ix.folders + [ROOT])
    root_pages = [x for x in ix.pages if "/" not in x]

    def moved_ancestor(f: str) -> Optional[Tuple[str, str, int]]:
        return next(((s, d, i) for s, d, i in by_depth if f.lower() == s.lower() or _under(f, s)), None)

    def how_moved(s: str, d: str) -> str:
        if d.lower() in before_lc and d.lower() not in gone:
            return "merged"
        return "renamed" if _folder(s).lower() == _folder(d).lower() else "moved"

    now = []
    for f in ([ROOT] if root_pages else []) + ix.folders:
        direct, total = now_counts.get(f.lower(), (0, 0))
        row = {"path": f, "pages": direct, "total": total, "status": "unchanged"}
        anc = moved_ancestor(f) if f else None
        if anc:
            s, d, i = anc
            row.update(status=how_moved(s, d), to=d + f[len(s):], move=i)
        else:
            gained, lost = in_out.get(f.lower(), [0, 0])
            row.update(moved_in=gained, moved_out=lost)
        now.append(row)
    after_counts = counts(after_paths, list(after_set.values()) + [ROOT])
    proposed = []
    by_dest = sorted(folder_moves, key=lambda t: -t[1].count("/"))
    root_after = [x for x in after_paths if "/" not in x]
    for f in ([ROOT] if root_after else []) + sorted(after_set.values(), key=str.lower):
        direct, total = after_counts.get(f.lower(), (0, 0))
        row = {"path": f, "pages": direct, "total": total, "status": "unchanged"}
        src = next(((s, d, i) for s, d, i in by_dest if f.lower() == d.lower() or _under(f, d)), None)
        existed = f == ROOT or (f.lower() in before_lc and f.lower() not in gone)
        if src and not existed:
            s, d, i = src
            row.update(status=how_moved(s, d), source=s + f[len(d):], move=i)
        elif not existed:
            row["status"] = "new"
        gained, lost = in_out.get(f.lower(), [0, 0])
        row.update(moved_in=gained, moved_out=lost)
        if existed and row["status"] == "unchanged":
            row["status"] = "moved_in" if gained else ("moved_out" if lost else "unchanged")
        proposed.append(row)
    wanted = {_path(f).lower() for f in prop.get("new_folders") or []}
    proposed = [r for r in proposed if r["total"] or r["path"].lower() in wanted
                or not now_counts.get(r["path"].lower(), (0, 0))[1]]
    after_total = {r["path"].lower(): r["total"] for r in proposed}
    for row in now:
        if row["status"] != "unchanged":
            continue
        gained, lost = row.get("moved_in", 0), row.get("moved_out", 0)
        if row["total"] and not after_total.get(row["path"].lower(), 0) and row["path"] != ROOT:
            row["status"] = "emptied"
        elif gained:
            row["status"] = "moved_in"
        elif lost:
            row["status"] = "moved_out"

    merged_from = {_folder(r["from"]).lower() for r in rows if r["how"] in folded}
    merged_to = {_folder(r["to"]).lower() for r in rows if r["how"] in folded}
    for side, hit in ((now, merged_from), (proposed, merged_to)):
        for row in side:
            if row["status"] == "unchanged" and row["path"].lower() in hit:
                row["status"] = "merged"
    trimmed = {_folder(r["from"]).lower() for r in rows if r["how"] == "remove"}
    for side in (now, proposed):
        for row in side:
            if row["status"] in ("unchanged", "moved_out") and row["path"].lower() in trimmed:
                row["status"] = "trimmed"

    if unplaced:
        partly = {f for f, (_g, lost) in in_out.items() if lost}
        left = [r["from"] for r in rows if r["how"] == "stay" and (
            "/" not in r["from"] or _folder(r["from"]).split("/", 1)[0].lower() == inbox.lower()
            or _folder(r["from"]).lower() in partly)]
        for r in rows:
            if r["from"] in left:
                r["unplaced"] = True
        if left:
            issue("unplaced", ("1 page has no destination: it stays" if len(left) == 1 else
                               f"{len(left)} pages have no destination: they stay") + " at the top level, in "
                  f"{inbox}/ or in a folder the rest of which moves.", left)

    counted = {"pages": len(rows), "moving": sum(1 for r in rows if r["how"] in ("move", "folder")),
               "merged": sum(1 for r in rows if r["how"] == "merge"),
               "compacted": sum(1 for r in rows if r["how"] == "compact"),
               "removed": sum(1 for r in rows if r["how"] == "remove"),
               "rewritten": sum(1 for r in rows if r.get("rewrite") is not None),
               "split": sum(1 for r in rows if r.get("split")),
               "unplaced": sum(1 for r in rows if r.get("unplaced")),
               "folders_before": len(ix.folders), "folders_after": sum(1 for r in proposed if r["path"])}
    return {"pages": rows, "now": now, "proposed": proposed, "moves": moves_out, "merges": merges_out,
            "compacts": compacts_out, "removes": removes_out, "rewrites": rewrites_out,
            "new_folders": [_path(f) for f in prop.get("new_folders") or []], "keep": keep,
            "issues": issues, "blocking": any(i["blocking"] for i in issues), "counts": counted,
            "instructions": instructions}


def summary(tree: Dict[str, Any]) -> Dict[str, Any]:
    """Stored with the brief: counts, issues and execution instructions (no page list)."""
    return {"counts": tree["counts"], "issues": tree["issues"], "blocking": tree["blocking"],
            "instructions": tree.get("instructions") or []}


EXCLUDE_KINDS = ("move", "merge", "folder", "page", "compact", "remove", "rewrite")


def exclusions(raw: Any, limit: int = 200) -> List[Dict[str, str]]:
    """User's Exclude ticks -> clean ``[{kind move | merge | folder | page | compact | remove | rewrite, from?, to?,
    into?, path?}]``."""
    out: List[Dict[str, str]] = []
    for x in raw if isinstance(raw, list) else []:
        if not isinstance(x, dict) or x.get("kind") not in EXCLUDE_KINDS:
            continue
        item = {"kind": x["kind"]}
        for k in ("from", "to", "into", "path"):
            v = _path(x.get(k))
            if v:
                item[k] = v
        if (item["kind"] == "move" and item.get("from")) or (item["kind"] in ("merge", "compact") and item.get("into")) \
                or (item["kind"] in ("folder", "page", "remove", "rewrite") and item.get("path")):
            if item not in out:
                out.append(item)
    return out[:limit]


def exclusion_lines(items: List[Dict[str, str]]) -> List[str]:
    """Exclusions as lines for the agent."""
    lines = []
    for x in items:
        if x["kind"] == "move":
            lines.append(f"- drop the move {x['from']} -> {x.get('to', '?')}: it stays where it is")
        elif x["kind"] == "merge":
            lines.append(f"- drop the merge into {x['into']}: those pages stay separate")
        elif x["kind"] == "compact":
            lines.append(f"- drop the compaction into {x['into']}: those pages stay as they are")
        elif x["kind"] == "remove":
            lines.append(f"- keep page {x['path']}: don't remove it")
        elif x["kind"] == "rewrite":
            lines.append(f"- don't rewrite {x['path']}: leave its text as it is")
        elif x["kind"] == "folder":
            lines.append(f"- leave folder {x['path']}/ as it is: nothing in it moves")
        else:
            lines.append(f"- leave page {x['path']} where it is")
    return lines
