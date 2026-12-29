"""Vault lint and link-safe merges."""
from __future__ import annotations

import os

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.vault import store as vs
from src.vault.store import VaultError
from core.jsonutil import loads_or

_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'-]{2,}")
_STOP = frozenset("the and for with that this from have are was were you your not but all can will "
                  "has had its into out about what when which their there them then than also just".split())
_META_KEYS = ("type", "summary", "tags")


def _skip_folders() -> Tuple[str, ...]:
    from src.constants import (VAULT_DAILY_FOLDER, VAULT_ENTITIES_FOLDER, VAULT_MANUAL_FOLDER,
                               VAULT_TEMPLATES_FOLDER, VAULT_TRASH_FOLDER)
    return (VAULT_ENTITIES_FOLDER, VAULT_DAILY_FOLDER, VAULT_TEMPLATES_FOLDER,
            VAULT_TRASH_FOLDER, VAULT_MANUAL_FOLDER)


def _in_folder(path: str, folder: str) -> bool:
    folder = folder.strip("/")
    return not folder or path == folder or path.startswith(folder + "/")


def _skipped(path: str) -> bool:
    return any(_in_folder(path, f) for f in _skip_folders())


def _words(text: str) -> frozenset:
    return frozenset(w.lower() for w in _WORD.findall(text) if w.lower() not in _STOP)


def _norm_title(title: str) -> str:
    from core.text_keys import title_key
    return title_key(title, punctuation=False)


def _scope_pages(sess, owner, folder: str):
    from core.database import VaultPage
    from src.constants import NOTEBOOK_LINT_MAX_PAGES
    rows = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()
    every = rows
    # Plan notes never linted
    scoped = [p for p in rows if _in_folder(p.path, folder) and not _skipped(p.path) and not vs.is_plan_row(p)]
    scoped.sort(key=lambda p: p.path.lower())
    return every, scoped[:NOTEBOOK_LINT_MAX_PAGES], len(scoped) > NOTEBOOK_LINT_MAX_PAGES


_LINT_CACHE: Dict[Any, Any] = {}


def lint(owner, folder: str = "") -> Dict[str, Any]:
    """Findings for one folder ('' = whole vault). Kept per wiki generation (Restructure overview + lint + agent
    lint each re-read every page, ~0.8 s on a 10k-page wiki)."""
    import copy
    import time as _time
    from src.constants import VAULT_TREE_CACHE_SECONDS
    sub = str(folder or "").strip().strip("/")
    try:
        root = vs.owner_root(owner)
        from core import database
        sess_bind = id(database.SessionLocal)
    except Exception:
        return _lint(owner, folder)
    key = (owner or None, sub, str(root), sess_bind)
    gen = vs.generation() if vs.generation_tracked() else None
    stamps = vs.dir_stamps(root, [sub] if sub else [])
    hit = _LINT_CACHE.get(key)
    now = _time.monotonic()
    if gen is not None and hit and hit[0] == (gen, stamps) and now - hit[1] < VAULT_TREE_CACHE_SECONDS:
        return copy.deepcopy(hit[2])
    report = _lint(owner, folder)
    if gen is not None:
        if len(_LINT_CACHE) > 32:
            _LINT_CACHE.clear()
        _LINT_CACHE[key] = ((gen, stamps), now, copy.deepcopy(report))
    return report


def _lint(owner, folder: str = "") -> Dict[str, Any]:
    from core.database import VaultLink
    from src.constants import NOTEBOOK_LINT_BIG_LINES, NOTEBOOK_LINT_DUP_SIMILARITY
    owner = owner or None
    folder = str(folder or "").strip().strip("/")
    root = vs.owner_root(owner)
    sess = vs._default_session()
    try:
        every, pages, clipped = _scope_pages(sess, owner, folder)
        ids = {p.id for p in pages}
        links = vs._owner_filter(sess.query(VaultLink), VaultLink.owner, owner).all()
    finally:
        sess.close()
    by_id = {p.id: p for p in every}
    incoming: Dict[str, int] = {}
    broken: List[Dict[str, str]] = []
    missing_files: List[Dict[str, str]] = []
    files: Optional[Dict[str, Any]] = None
    for link in links:
        if link.target_id and link.target_id != link.src_id:
            incoming[link.target_id] = incoming.get(link.target_id, 0) + 1
        if (link.src_id in ids and not link.target_id and not str(link.target).startswith("doc:")):
            src = by_id.get(link.src_id)
            if src is None:
                continue
            ext = os.path.splitext(str(link.target or ""))[1].lower()
            if ext and ext != ".md":
                if files is None:
                    from src.vault import export as vault_export
                    files = {rel: path for rel, path, _st in vault_export._walk(root)
                             if not rel.lower().endswith(".md")} if root.is_dir() else {}
                from src.vault.export import _resolve_file
                if not _resolve_file(link.target, files):
                    missing_files.append({"page": src.path, "file": link.target})
                continue
            broken.append({"page": src.path, "link": link.target})
    findings: Dict[str, List[Any]] = {"broken_links": broken, "missing_files": missing_files,
                                      "planned_links": [], "orphans": [],
                                      "missing_metadata": [], "oversized": [], "duplicate_titles": [],
                                      "near_duplicates": []}
    planned_by_path: Dict[str, set] = {}
    stubs: set = set()
    texts: Dict[str, frozenset] = {}
    titles: Dict[str, List[str]] = {}
    reader = vs.ConfinedReader(root)
    for p in pages:
        try:
            text = reader.read(p.path)
        except (OSError, VaultError):
            continue
        fm_text, body = vs.split_frontmatter(text)
        fm = vs.parse_frontmatter(fm_text)
        planned_by_path[p.path] = planned_names(fm)
        if not body.strip() and not _data_page(p.path, fm):
            stubs.add(p.id)
        if not incoming.get(p.id):
            findings["orphans"].append(p.path)
        missing = [k for k in _META_KEYS if not fm.get(k)]
        if missing:
            findings["missing_metadata"].append({"page": p.path, "missing": missing})
        lines = body.count("\n") + 1
        if lines > NOTEBOOK_LINT_BIG_LINES:
            findings["oversized"].append({"page": p.path, "lines": lines})
        titles.setdefault(_norm_title(Path(p.path).stem), []).append(p.path)
        # Hub / MOC pages never near-duplicate.
        if is_hub(p.path, body):
            continue
        words = _words(_LINK_TEXT.sub(" ", body))
        if len(words) >= 8:
            texts[p.path] = words
    for target_id in {l.target_id for l in links if l.src_id in ids and l.target_id} - ids:
        page = by_id.get(target_id)
        if page is None:
            continue
        try:
            text = reader.read(page.path)
        except (OSError, VaultError):
            continue
        fm_text, body = vs.split_frontmatter(text)
        if not body.strip() and not _data_page(page.path, vs.parse_frontmatter(fm_text)):
            stubs.add(target_id)
    for link in links:
        if link.src_id in ids and link.target_id in stubs and link.target_id != link.src_id:
            src, dst = by_id.get(link.src_id), by_id.get(link.target_id)
            if src is not None and dst is not None:
                findings["planned_links"].append({"page": src.path, "link": link.target, "stub": dst.path})
    keep, unwritten = [], []
    names = _NameIndex(owner, every)
    for item in broken:
        if is_planned(item["link"], planned_by_path.get(item["page"], set())):
            findings["planned_links"].append(item)
            continue
        hit = names.suggest(item["link"])
        if hit is None:
            unwritten.append(item)
        else:
            keep.append({**item, **hit})
    findings["broken_links"] = keep
    findings["unwritten_links"] = _dedupe(unwritten)
    findings["planned_links"] = _dedupe(findings["planned_links"])
    findings["broken_links"] = _dedupe(findings["broken_links"])
    findings["retarget_pairs"] = _retarget_pairs(findings["broken_links"])
    findings["alias_only"] = _alias_only(root, every, links, ids)
    for same in titles.values():
        if len(same) > 1 and len({x.casefold() for x in same}) > 1:
            findings["duplicate_titles"].append(sorted(same))
    in_scope = {p.path for p in pages}
    findings["case_duplicates"] = [g for g in vs.case_twin_groups(p.path for p in every) if in_scope & set(g)]
    folders = {p.path.rsplit("/", 1)[0] for p in every if "/" in p.path}
    findings["case_folders"] = [g for g in vs.case_twin_groups(folders)
                                if not folder or any(f == folder or f.startswith(folder + "/") for f in g)]
    near, near_total = near_duplicates(texts, NOTEBOOK_LINT_DUP_SIMILARITY)
    findings["near_duplicates"] = near
    findings["near_duplicates_total"] = near_total
    from src.vault import ambiguity as vault_ambiguity
    findings["ambiguous_links"] = vault_ambiguity.ambiguous_names(owner, ids)
    return {"folder": folder, "pages": len(pages), "clipped": clipped, "findings": findings}


def _minhash(words: frozenset, n: int) -> Tuple[int, ...]:
    import zlib
    hs = [zlib.crc32(w.encode("utf-8")) for w in words]
    return tuple(min(((h ^ salt) * 0x9E3779B1) & 0xFFFFFFFF for h in hs) for salt in _MINHASH_SALTS[:n])


def near_duplicates(texts: Dict[str, frozenset], similarity: float) -> Tuple[List[Dict[str, Any]], int]:
    """Page pairs sharing >= ``similarity`` of the smaller word set. MinHash bands pick the candidates (no
    all-pairs pass); each candidate checked exactly. Stops at NOTEBOOK_LINT_NEAR_DUP_MAX pairs. Returns
    (pairs, pairs found)."""
    from src.constants import NOTEBOOK_LINT_MINHASH_BANDS, NOTEBOOK_LINT_MINHASH_ROWS, NOTEBOOK_LINT_NEAR_DUP_MAX
    bands, rows = NOTEBOOK_LINT_MINHASH_BANDS, NOTEBOOK_LINT_MINHASH_ROWS
    buckets: Dict[Tuple[int, Tuple[int, ...]], List[str]] = {}
    for path in sorted(texts):
        sig = _minhash(texts[path], bands * rows)
        for b in range(bands):
            buckets.setdefault((b, sig[b * rows:(b + 1) * rows]), []).append(path)
    seen: set = set()
    out: List[Dict[str, Any]] = []
    total = 0
    for members in buckets.values():
        if len(members) < 2:
            continue
        for i, a in enumerate(members):
            wa = texts[a]
            for b in members[i + 1:]:
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                wb = texts[b]
                small = min(len(wa), len(wb))
                if small and len(wa & wb) / small >= similarity:
                    total += 1
                    out.append({"pages": [a, b], "overlap": round(len(wa & wb) / small, 2)})
                    if len(out) >= NOTEBOOK_LINT_NEAR_DUP_MAX:
                        out.sort(key=lambda d: (-d["overlap"], d["pages"]))
                        return out, total
    out.sort(key=lambda d: (-d["overlap"], d["pages"]))
    return out, total


_MINHASH_SALTS = tuple((0x5BD1E995 * (i + 1)) & 0xFFFFFFFF for i in range(64))


def trimmed(report: Dict[str, Any]) -> Dict[str, Any]:
    """Route copy: each finding list cut to NOTEBOOK_LINT_ROUTE_ITEMS, ``counts`` whole."""
    from src.constants import NOTEBOOK_LINT_ROUTE_ITEMS
    findings = report.get("findings") or {}
    counts = {k: (int(findings.get("near_duplicates_total") or len(v)) if k == "near_duplicates" else len(v))
              for k, v in findings.items() if isinstance(v, list)}
    cut = {k: (v[:NOTEBOOK_LINT_ROUTE_ITEMS] if isinstance(v, list) else v) for k, v in findings.items()}
    return {**report, "findings": cut, "counts": counts}


def _retarget_pairs(broken: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Suggested broken links as retarget pairs: [{from, to, count, pages}], biggest first."""
    groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for item in broken:
        if not item.get("suggest") or item.get("also"):
            continue
        g = groups.setdefault((vs._link_key(item["link"]), item["suggest"]),
                              {"from": item["link"], "to": item["suggest"], "count": 0, "pages": [],
                               "kind": item.get("kind"), "sure": bool(item.get("sure"))})
        g["count"] += 1
        if item["page"] not in g["pages"]:
            g["pages"].append(item["page"])
    return sorted(groups.values(), key=lambda g: (-g["count"], str(g["from"]).lower()))


def _alias_only(root: Path, rows, links, ids) -> List[Dict[str, Any]]:
    """Aliases that links in scope use but no page's text says: [{alias, page, count, linked_from}]."""
    by_id = {p.id: p for p in rows}
    found: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for link in links:
        if link.src_id not in ids or not link.target_id or link.target_id == link.src_id:
            continue
        dst, src = by_id.get(link.target_id), by_id.get(link.src_id)
        if dst is None or src is None or _skipped(dst.path):
            continue
        key = vs._link_key(link.target)
        if "/" in key or key == Path(dst.path).stem.casefold():
            continue
        try:
            aliases = loads_or(dst.aliases, [])
        except (TypeError, ValueError):
            continue
        alias = next((str(a) for a in aliases if isinstance(aliases, list) and str(a).strip().casefold() == key), "")
        if not alias:
            continue
        g = found.setdefault((key, dst.id), {"alias": alias.strip(), "page": dst.path, "count": 0, "linked_from": []})
        g["count"] += 1
        if src.path not in g["linked_from"]:
            g["linked_from"].append(src.path)
    if not found:
        return []
    from src.constants import VAULT_TRASH_FOLDER
    left = {k for k, _pid in found}
    said: set = set()
    reader = vs.ConfinedReader(root)
    for p in rows:
        if not left - said:
            break
        if _in_folder(p.path, VAULT_TRASH_FOLDER):
            continue
        try:
            text = reader.read(p.path)
        except (OSError, VaultError):
            continue
        body = " ".join(_LINK_TEXT.sub(" ", vs.split_frontmatter(text)[1]).split()).casefold()
        for key in left - said:
            if re.search(r"(?<!\w)" + re.escape(" ".join(key.split())) + r"(?!\w)", body):
                said.add(key)
    out = [g for (k, _pid), g in found.items() if k not in said]
    return sorted(out, key=lambda g: (-g["count"], g["alias"].lower()))


def _dedupe(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One row per (page, link), first kept."""
    seen: set = set()
    out = []
    for item in items:
        key = (item["page"], str(item["link"]).lower())
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


_LINK_TEXT = re.compile(r"!?\[\[[^\[\]\n]*\]\]")


def is_hub(rel: str, body: str) -> bool:
    """map-of-content page: a folder note (``<Folder>/<Folder>.md``) or mostly links."""
    from src.constants import NOTEBOOK_LINT_HUB_LINK_SHARE
    from src.vault.structure import note_rel
    rel = str(rel or "").replace("\\", "/").strip("/")
    if "/" in rel and rel == note_rel(rel.rsplit("/", 1)[0]):
        return True
    lines = [ln for ln in vs._without_code(body or "") if ln.strip() and not ln.lstrip().startswith("#")]
    linked = [ln for ln in lines if _LINK_TEXT.search(ln)]
    if len(_LINK_TEXT.findall(body or "")) < 3 or not lines:
        return False
    return len(linked) / len(lines) >= NOTEBOOK_LINT_HUB_LINK_SHARE


def _squash(name: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", str(name or "").casefold())


class _NameIndex:
    """Likely meaning of unresolved link; ``suggest(link)`` -> {kind, suggest, [sure], [also]} or None.
    ``sure``: one page only (moved, folder with one page of that name, same name bar case / punctuation);
    ``also``: a second fuzzy candidate about as close."""

    def __init__(self, owner, rows):
        self.owner = owner
        self.path_of = {p.id: p.path for p in rows if not vs.is_plan_row(p)}
        self.by_squash: Dict[str, str] = {}
        self.by_stem: Dict[str, str] = {}
        self.stem_paths: Dict[str, set] = {}
        self.squash_paths: Dict[str, set] = {}
        for pid, path in sorted(self.path_of.items(), key=lambda kv: (kv[1].count("/"), kv[1].lower())):
            stem = Path(path).stem
            self.by_stem.setdefault(stem.casefold(), path)
            self.stem_paths.setdefault(stem.casefold(), set()).add(path)
            self.by_squash.setdefault(_squash(stem), path)
            self.squash_paths.setdefault(_squash(stem), set()).add(path)
        for p in rows:
            if p.id not in self.path_of:
                continue
            try:
                aliases = loads_or(p.aliases, [])
            except (TypeError, ValueError):
                aliases = []
            for a in aliases if isinstance(aliases, list) else []:
                self.by_squash.setdefault(_squash(a), p.path)
                self.squash_paths.setdefault(_squash(a), set()).add(p.path)
        self._moved: Optional[Dict[str, str]] = None
        self._moved_bare_many: set = set()

    def moved(self) -> Dict[str, str]:
        if self._moved is None:
            self._moved = {}
            bare_now: Dict[str, set] = {}
            try:
                from src.vault import history as vault_history
                for prev, pid in vault_history.moved_paths(self.owner).items():
                    now = self.path_of.get(pid)
                    if now and prev != now:
                        key = vs._link_key(prev)
                        self._moved[key] = now
                        bare = key.rsplit("/", 1)[-1]
                        self._moved.setdefault(bare, now)
                        bare_now.setdefault(bare, set()).add(now)
            except Exception:
                pass
            self._moved_bare_many = {b for b, nows in bare_now.items() if len(nows) > 1}
        return self._moved

    def suggest(self, link: str) -> Optional[Dict[str, Any]]:
        import difflib
        from src.constants import NOTEBOOK_LINT_TYPO_GAP, NOTEBOOK_LINT_TYPO_SIMILARITY
        key = vs._link_key(link)
        if not key:
            return None
        bare = key.rsplit("/", 1)[-1]
        moved = self.moved()
        now = moved.get(key) or (moved.get(bare) if "/" not in key else None)
        if now:
            return {"kind": "moved", "suggest": now, "sure": key not in self._moved_bare_many}
        if "/" in key and bare in self.by_stem:
            out: Dict[str, Any] = {"kind": "folder", "suggest": self.by_stem[bare]}
            return {**out, "sure": True} if len(self.stem_paths.get(bare) or ()) == 1 else out
        sq = _squash(bare)
        if sq and sq in self.by_squash:
            out = {"kind": "typo", "suggest": self.by_squash[sq]}
            return {**out, "sure": True} if len(self.squash_paths.get(sq) or ()) == 1 else out
        if len(sq) >= 4:
            close = difflib.get_close_matches(sq, list(self.by_squash), n=4, cutoff=NOTEBOOK_LINT_TYPO_SIMILARITY)
            if close:
                first = self.by_squash[close[0]]
                out = {"kind": "typo", "suggest": first}
                top = difflib.SequenceMatcher(None, sq, close[0]).ratio()
                for cand in close[1:]:
                    other = self.by_squash[cand]
                    if other == first:
                        continue
                    if top - difflib.SequenceMatcher(None, sq, cand).ratio() < NOTEBOOK_LINT_TYPO_GAP:
                        out["also"] = other
                    break
                return out
        return None

    def closest(self, link: str, n: int = 3) -> List[str]:
        """Up to ``n`` page paths whose names are nearest ``link`` (loose; for hints only)."""
        import difflib
        sq = _squash(vs._link_key(link).rsplit("/", 1)[-1])
        if len(sq) < 3:
            return []
        out: List[str] = []
        for cand in difflib.get_close_matches(sq, list(self.by_squash), n=n * 3, cutoff=0.6):
            path = self.by_squash[cand]
            if path not in out:
                out.append(path)
            if len(out) >= n:
                break
        return out


def _data_page(path: str, fm: Dict[str, Any]) -> bool:
    """frontmatter-data page; empty body not a stub."""
    from src.constants import VAULT_TOOL_FOLDERS
    from src.entities import vault_entities
    return ("/" in path and path.split("/", 1)[0] in VAULT_TOOL_FOLDERS) or vault_entities.is_entity_page(fm)


def planned_names(fm: Dict[str, Any]) -> set:
    """Names a page lists under ``planned:`` (comparable form)."""
    return {_planned_name(x) for x in _planned_list((fm or {}).get("planned"))} - {""}


def planned_of(owner, rel: str) -> set:
    """``planned_names`` of page ``rel``; empty if unreadable."""
    try:
        text = vs.confine(vs.owner_root(owner), rel).read_text(encoding="utf-8", errors="replace")
    except (OSError, VaultError):
        return set()
    return planned_names(vs.parse_frontmatter(vs.split_frontmatter(text)[0]))


def _planned_list(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value]
    return [str(x) for x in value] if isinstance(value, list) else []


def _planned_name(value: Any) -> str:
    """Comparable link form: no ``.md``, case-folded."""
    target = vs.split_link(str(value or "").strip().removeprefix("[[").removesuffix("]]"))[0]
    return target.strip().strip("/").removesuffix(".md").strip().casefold()


def is_planned(link: Any, planned: set) -> bool:
    """``link`` in ``planned`` (whole paths if foldered)."""
    name = _planned_name(link)
    if not name:
        return False
    bare = name.rsplit("/", 1)[-1]
    for entry in planned:
        if "/" in name and "/" in entry:
            if name == entry:
                return True
        elif bare == entry.rsplit("/", 1)[-1]:
            return True
    return False


def render_lint(report: Dict[str, Any]) -> str:
    f = report["findings"]
    scope = report["folder"] or "the whole notebook"
    lines = [f"Lint of {scope}: {report['pages']} page(s)"
             + (" (only the first ones; narrow the folder for the rest)" if report.get("clipped") else "") + "."]

    def section(title, items, fmt, total=None):
        if items:
            total = max(len(items), int(total or 0))
            lines.append(f"\n{title} ({total}):")
            lines.extend("- " + fmt(i) for i in items[:60])
            if total > 60:
                lines.append(f"- ... {total - 60} more")

    why = {"moved": "page moved to", "folder": "name exists at", "typo": "did you mean"}
    section("Broken links (errors: likely typos or links left by a move; fix them)", f["broken_links"],
            lambda i: f"{i['page']}: [[{i['link']}]]"
                      + (f" -> {why.get(i.get('kind'), 'did you mean')} {i['suggest']}" if i.get("suggest") else "")
                      + (f" or {i['also']}" if i.get("also") else ""))
    pairs = f.get("retarget_pairs") or []
    if pairs:
        lines.append(f"Fix in one call (check each; drop wrong ones): organise_wiki retarget pairs="
                     + json.dumps([{"from": p["from"], "to": p["to"]} for p in pairs[:30]], ensure_ascii=False))
        lines.extend(f"- [[{p['from']}]] -> {p['to']}: {p['count']} link(s) in {', '.join(p['pages'][:3])}"
                     + (f" +{len(p['pages']) - 3} more" if len(p["pages"]) > 3 else "") for p in pairs[:30])
    section("Missing files (embeds / file links with no file in the wiki)", f.get("missing_files") or [],
            lambda i: f"{i['page']}: {i['file']}")
    section("Orphans (no page links to them)", f["orphans"], lambda i: i)
    section("Missing metadata", f["missing_metadata"], lambda i: f"{i['page']}: {', '.join(i['missing'])}")
    section("Oversized", f["oversized"], lambda i: f"{i['page']}: {i['lines']} lines")
    section("Ambiguous links (one name, several pages; the first is opened now; qualify as [[Folder/Name|Name]], "
            "the user has Qualify under Links in the page editor)", f.get("ambiguous_links") or [],
            lambda i: f"[[{i['name']}]] x{i['links']} in {', '.join(i['linked_from'][:5])}: "
                      + " | ".join(f"{p['path']} ({p['kind']})" for p in i["pages"]))
    section("Aliases only links use (no page text says them; a real other name: keep; a typo or old name: "
            "retarget {from: alias, to: page} and drop the alias)", f.get("alias_only") or [],
            lambda i: f"{i['alias']!r} alias of {i['page']}: {i['count']} link(s) in "
                      + ", ".join(i["linked_from"][:3]) + (f" +{len(i['linked_from']) - 3} more"
                                                           if len(i["linked_from"]) > 3 else ""))
    section("Case-only duplicates (one file on macOS / Windows / sync, edits race; merge them: write_wiki merge "
            "path=<one> into=<other>)", f.get("case_duplicates") or [], lambda i: " and ".join(i))
    section("Case-only folder twins (move one folder's pages into the other)", f.get("case_folders") or [],
            lambda i: " and ".join(f"{x}/" for x in i))
    section("Same title in several places", f["duplicate_titles"], lambda i: ", ".join(i))
    section("Near-duplicates", f["near_duplicates"], lambda i: f"{' and '.join(i['pages'])} ({int(i['overlap'] * 100)}% shared words)",
            f.get("near_duplicates_total"))
    groups: Dict[str, Dict[str, Any]] = {}
    for kind, items in (("planned", f.get("planned_links") or []), ("", f.get("unwritten_links") or [])):
        for i in items:
            g = groups.setdefault(str(i["link"]).casefold(), {"link": i["link"], "pages": [], "planned": False,
                                                               "stub": ""})
            g["pages"].append(i["page"])
            g["planned"] = g["planned"] or (kind == "planned" and not i.get("stub"))
            g["stub"] = g["stub"] or i.get("stub") or ""
    if groups:
        rows = sorted(groups.values(), key=lambda g: (-len(g["pages"]), str(g["link"]).lower()))
        lines.append(f"\nNot written yet (info, not errors: planned:, empty stubs or forward links; "
                     f"{len(rows)} target(s), {sum(len(g['pages']) for g in rows)} link(s)):")
        for g in rows[:60]:
            mark = " (planned)" if g["planned"] else (f" (stub {g['stub']})" if g["stub"] else "")
            pages = sorted(set(g["pages"]), key=str.lower)
            lines.append(f"- [[{g['link']}]] x{len(g['pages'])}{mark}: {', '.join(pages[:5])}"
                         + (f" +{len(pages) - 5} more" if len(pages) > 5 else ""))
        if len(rows) > 60:
            lines.append(f"- ... {len(rows) - 60} more")
    if len(lines) == 1:
        lines.append("Nothing to fix.")
    return "\n".join(lines)


# ── merge ─────────────────────────────────────────────────────────────────

def _link_pattern(stem: str) -> re.Pattern:
    return re.compile(r"(!?\[\[)(?:[^\[\]|#\n]*/)?" + re.escape(stem) + r"(?:\.md)?(?=[#|\]]|\\\|)", re.IGNORECASE)  # Escaped pipe too


def _keeping_level(owner, rel: str, keep_trust: bool):
    """``keep_trust`` keeps page's trust level."""
    from contextlib import nullcontext
    if not keep_trust:
        return nullcontext()
    from src.vault import history as vault_history, trust as vault_trust
    cur = vault_history.current()
    author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "system"
    return vault_history.actor(author, session=cur.get("session"), job=cur.get("job"),
                               reason=cur.get("reason"), trust=vault_trust.level_of_path(owner, rel))


def _repoint_links(owner, root: Path, source_id: str, source_stem: str, target_link: str,
                   skip: Tuple[str, ...], keep_trust: bool = False) -> List[str]:
    """Repoint [[links]] to ``source_id`` at ``target_link``; returns pages changed."""
    from src.vault import editor as vault_editor
    from src.plans import pages as plan_pages
    pat = _link_pattern(source_stem)
    changed = []
    for rel in _linkers(owner, source_id, skip):
        path = vs.confine(root, rel)
        data = path.read_bytes()
        text = data.decode("utf-8", errors="replace")
        _fm, body = vs.split_frontmatter(text)
        new_body = pat.sub(lambda m: m.group(1) + target_link, body)
        if new_body != body:
            with _keeping_level(owner, rel, keep_trust), plan_pages.link_follow():
                vault_editor.save_page(owner, rel, body=new_body, base_hash=vs._hash(data))
            changed.append(rel)
    return changed


def _linkers(owner, source_id: str, skip: Tuple[str, ...]) -> List[str]:
    """Pages linking ``source_id`` whose links can be rewritten; read-only ones (shipped manual, built-in
    skill) keep theirs, which still resolve through the survivor's alias."""
    from core.database import VaultLink, VaultPage
    from src.vault import skill_pages
    from src.vault.manual import installer as manual_installer
    sess = vs._default_session()
    try:
        srcs = {l.src_id for l in vs._owner_filter(sess.query(VaultLink), VaultLink.owner, owner)
                .filter(VaultLink.target_id == source_id).all()}
        rels = [p.path for p in (sess.get(VaultPage, s) for s in srcs) if p is not None and p.id not in skip]
    finally:
        sess.close()
    out = []
    for rel in rels:
        try:
            manual_installer.guard(owner, rel)
            skill_pages.guard_builtin(owner, rel)
        except VaultError:
            continue
        out.append(rel)
    return out


def merge(owner, source_rel: str, into_rel: str, content: Optional[str] = None, *,
          keep_trust: bool = False) -> Dict[str, Any]:
    """Merge ``source_rel`` into ``into_rel``; source trashed. ``keep_trust``."""
    from src.vault import editor as vault_editor
    owner = owner or None
    root = vs.owner_root(owner)
    if source_rel == into_rel:
        raise VaultError("A page can't be merged into itself.")
    for rel in (source_rel, into_rel):
        if _skipped(rel):
            raise VaultError(f"{rel} is a generated or system page; it can't be merged.")
    src_path = vs.confine(root, source_rel)
    dst_path = vs.confine(root, into_rel)
    if not src_path.is_file() or not dst_path.is_file():
        raise VaultError("Both pages must exist.")
    src_text = src_path.read_text(encoding="utf-8", errors="replace")
    src_fm_text, src_body = vs.split_frontmatter(src_text)
    src_fm = vs.parse_frontmatter(src_fm_text)
    dst_data = dst_path.read_bytes()
    dst_fm_text, dst_body = vs.split_frontmatter(dst_data.decode("utf-8", errors="replace"))
    dst_fm = vs.parse_frontmatter(dst_fm_text)
    source_stem, target_stem = src_path.stem, dst_path.stem
    if content is not None and str(content).strip():
        body = str(content)
    else:
        body = dst_body.rstrip() + f"\n\n## {source_stem}\n\n" + src_body.strip() + "\n"
    props: Dict[str, Any] = {}
    aliases = [str(a) for a in vs._as_list(dst_fm.get("aliases"))]
    for name in [source_stem, *[str(a) for a in vs._as_list(src_fm.get("aliases"))]]:
        if name and name.lower() != target_stem.lower() and name not in aliases:
            aliases.append(name)
    if aliases:
        props["aliases"] = aliases
    tags = [str(t) for t in vs._as_list(dst_fm.get("tags"))]
    for t in vs._as_list(src_fm.get("tags")):
        if str(t) not in tags:
            tags.append(str(t))
    if tags:
        props["tags"] = tags
    with vs._LOCK:
        vault_editor.save_page(owner, into_rel, body=body, base_hash=vs._hash(dst_data), set_props=props)
        from src.vault import attachments as vault_attachments
        vault_attachments.absorb(owner, source_rel, into_rel)
        sess = vs._default_session()
        try:
            from core.database import VaultPage
            src_row = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner) \
                .filter(VaultPage.path == source_rel).first()
            dst_row = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner) \
                .filter(VaultPage.path == into_rel).first()
            src_id = src_row.id if src_row else None
            dst_id = dst_row.id if dst_row else None
        finally:
            sess.close()
        repointed = []
        if src_id:
            repointed = _repoint_links(owner, root, src_id, source_stem, target_stem, skip=(dst_id or "",),
                                       keep_trust=keep_trust)
            sess = vs._default_session()
            try:
                vs.delete_note_file(sess, src_id, owner)
                sess.commit()
            except Exception:
                sess.rollback()
                raise
            finally:
                sess.close()
    return {"into": into_rel, "removed": source_rel, "relinked": repointed}


def render_merge(out: Dict[str, Any]) -> str:
    stem = Path(out["into"]).stem
    msg = f"Merged {out['removed']} into [[{stem}]] ({out['into']}); the old page is in the trash (restorable)."
    if out["relinked"]:
        msg += " Links updated in: " + ", ".join(out["relinked"]) + "."
    return msg


# ── notebook map ──────────────────────────────────────────────────────────

_MAP_CACHE: Dict[Tuple[str, str], Tuple[Tuple, Dict[str, Any]]] = {}


def _map_signature(rows) -> Tuple:
    from src.vault import search as vault_search
    stamp = max((str(getattr(p, "indexed_at", "") or "") for p in rows), default="")
    return (vault_search.generation(), len(rows), stamp)


def vault_map(owner, folder: str = "") -> Dict[str, Any]:
    """Notebook outline: ``{"text", "levels"}``; untrusted title-only. Never injected."""
    from core.database import VaultLink, VaultPage
    from src.vault import trust as vault_trust
    from src.constants import (VAULT_ENTITIES_FOLDER, VAULT_MAP_MAX_CHARS, VAULT_MAP_PAGES_PER_FOLDER,
                               VAULT_TRASH_FOLDER)
    from src.trust.prompt_security import neutralize_text
    owner = owner or None
    folder = str(folder or "").strip().strip("/")
    sess = vs._default_session()
    try:
        plans = vs.in_plans_folder(folder)
        rows = [p for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()
                if _in_folder(p.path, folder) and not _in_folder(p.path, VAULT_TRASH_FOLDER)
                and (plans or not vs.is_plan_row(p))]
        key = (vs.owner_dir_name(owner), folder)
        sig = _map_signature(rows)
        cached = _MAP_CACHE.get(key)
        if cached is not None and cached[0] == sig:
            return cached[1]
        links = vs._owner_filter(sess.query(VaultLink.src_id, VaultLink.target_id), VaultLink.owner, owner).all()
        levels = vault_trust.page_levels(sess, owner, rows)
    finally:
        sess.close()
    degree: Dict[str, int] = {}
    for src, tgt in links:
        if tgt and tgt != src:
            degree[tgt] = degree.get(tgt, 0) + 2
            degree[src] = degree.get(src, 0) + 1
    groups: Dict[str, List[Any]] = {}
    for p in rows:
        rest = p.path[len(folder) + 1:] if folder else p.path
        top = rest.split("/", 1)[0] if "/" in rest else ""
        groups.setdefault(top, []).append(p)
    scope = folder + "/" if folder else "the wiki"
    lines = [f"Map of {scope}: {len(rows)} pages. Search finds text; read opens a page; "
             "[untrusted: ...] pages show their title only."]
    shown: Dict[str, str] = {}
    for name in sorted(groups, key=lambda g: (g == "", g.lower())):
        pages = groups[name]
        pages.sort(key=lambda p: (-degree.get(p.id, 0), p.path.lower()))
        label = (f"{folder}/{name}/" if folder else f"{name}/") if name else (f"{folder}/ (top level)" if folder
                                                                              else "(top level)")
        lines.append(f"## {neutralize_text(label, untrusted=True)} ({len(pages)} pages)")
        if name:
            sub = f"{folder}/{name}" if folder else name
            note = next((p for p in pages if p.path == f"{sub}/{name}.md"), None)
            if note is not None and vault_trust.is_trusted(levels.get(note.id, vault_trust.UNKNOWN)):
                try:
                    nfm = loads_or(note.frontmatter, {})
                except ValueError:
                    nfm = {}
                for key, what in (("purpose", "purpose"), ("filing", "file here")):
                    value = " ".join(str(nfm.get(key) or "").split())[:200]
                    if value:
                        lines.append(f"- {what}: {neutralize_text(value)}")
        if (folder + "/" + name if folder else name) == VAULT_ENTITIES_FOLDER and len(pages) > VAULT_MAP_PAGES_PER_FOLDER:
            lines.append("- entity pages (people, organisations): search by name")
        for p in pages[:VAULT_MAP_PAGES_PER_FOLDER]:
            level = levels.get(p.id, vault_trust.UNKNOWN)
            title = neutralize_text(Path(p.path).stem, untrusted=True)
            line = f"- [[{title}]] {vault_trust.label(level)}"
            if vault_trust.is_trusted(level):
                try:
                    fm = loads_or(p.frontmatter, {})
                except ValueError:
                    fm = {}
                summary = " ".join(str(fm.get("summary") or "").split())[:160]
                if summary:
                    line += " - " + neutralize_text(summary)
            lines.append(line)
            shown[p.id] = level
        if len(pages) > VAULT_MAP_PAGES_PER_FOLDER:
            lines.append(f"- ({len(pages) - VAULT_MAP_PAGES_PER_FOLDER} more; map with folder or search)")
    text = "\n".join(lines)
    if len(text) > VAULT_MAP_MAX_CHARS:
        text = text[:VAULT_MAP_MAX_CHARS].rsplit("\n", 1)[0] + "\n(map clipped; ask for one folder with `folder`)"
    out = {"text": text, "levels": shown}
    from src.constants import VAULT_MAP_CACHE_MAX
    _MAP_CACHE.pop(key, None)
    _MAP_CACHE[key] = (sig, out)
    while len(_MAP_CACHE) > VAULT_MAP_CACHE_MAX:
        _MAP_CACHE.pop(next(iter(_MAP_CACHE)), None)
    return out


# ── retarget (repoint links by their written target) ──────────────────────

def names_target(key: str, want: str) -> bool:
    """Link written as ``key`` names ``want`` (both ``_link_key``): same, a longer path ending in it, or
    (bare ``want``) a path link whose last part is it."""
    if key == want:
        return True
    if "/" in want:
        return key.endswith("/" + want)
    return key.rsplit("/", 1)[-1] == want


def link_name(path: str, pages) -> str:
    """How a link names ``path``: bare title when it names only that page, else shortest unique path."""
    from src.vault import ambiguity as vault_ambiguity
    stem = Path(path).stem
    cands = vs.resolve_candidates(stem, pages)
    if len(cands) == 1 and cands[0][1] == path:
        return stem
    return vault_ambiguity.qualified_target(path, pages)


def _link_keys(owner, source: str, pages, by_id) -> Dict[str, set]:
    """{path: link keys naming ``source``} of the pages linking it, trash aside."""
    from core.database import VaultLink
    from src.constants import VAULT_TRASH_FOLDER
    want = vs._link_key(source)
    if not want:
        raise VaultError("retarget needs `from`: the link target to repoint.")
    meant = vs.resolve_target(source, pages)
    keys: Dict[str, set] = {}
    sess = vs._default_session()
    try:
        for t, s, tid in vs._owner_filter(sess.query(VaultLink.target, VaultLink.src_id, VaultLink.target_id),
                                          VaultLink.owner, owner).all():
            key = vs._link_key(t)
            if s in by_id and names_target(key, want) and (key == want or not tid or tid == meant):
                keys.setdefault(by_id[s].path, set()).add(key)
    finally:
        sess.close()
    return {rel: keys[rel] for rel in sorted(keys, key=str.lower) if not _in_folder(rel, VAULT_TRASH_FOLDER)}


def pages_linking(owner, source: str, *, check=None) -> List[str]:
    """Pages ``retarget`` would rewrite."""
    from src.vault import ambiguity as vault_ambiguity
    out = []
    for rel in _link_keys(owner, source, *vault_ambiguity.load(owner)):
        try:
            if check is not None:
                check(rel)
        except VaultError:
            continue
        out.append(rel)
    return out


def retarget(owner, source: str, to_rel: str, *, check=None) -> Dict[str, Any]:
    """Rewrite links whose target is ``source`` (every form) to name ``to_rel``; heading and display text kept.
    ``check(rel)`` raises VaultError to skip a page. Returns {pages, links, skipped: [{page, why}], target}."""
    from src.vault import ambiguity as vault_ambiguity, editor as vault_editor
    pages, by_id = vault_ambiguity.load(owner)
    keys = _link_keys(owner, source, pages, by_id)
    new = link_name(to_rel, pages)
    root = vs.owner_root(owner)
    out: Dict[str, Any] = {"pages": [], "links": 0, "skipped": [], "target": new}
    count = 0

    allowed: set = set()

    def fn(_bang, inner):
        nonlocal count
        target, heading, shown = vs.split_link(inner)
        if vs._link_key(target) not in allowed:
            return None
        sep = "\\|" if "\\|" in inner else "|"
        repl = new + (f"#{heading}" if heading else "") + (sep + shown if shown else "")
        if repl == inner:
            return None
        count += 1
        return repl
    for rel, allowed in keys.items():
        try:
            if check is not None:
                check(rel)
            path = vs.confine(root, rel)
            data = path.read_bytes()
            fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
            count = 0
            new_body = vault_ambiguity._map_links(body, fn)
            props = vault_ambiguity._map_props(vs.parse_frontmatter(fm_text), fn)
            if new_body == body and not props:
                continue
            with _keeping_level(owner, rel, True):
                vault_editor.save_page(owner, rel, body=new_body, base_hash=vs._hash(data), set_props=props or None)
        except (OSError, VaultError) as exc:
            out["skipped"].append({"page": rel, "why": str(exc).split(". ")[0][:160]})
            continue
        out["pages"].append(rel)
        out["links"] += count
    return out
