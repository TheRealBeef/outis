"""The asset catalogue: Unicode's emoji list as the list of things the asset packs should have.

Source: ``EMOJI_TEST_FILE`` (Unicode emoji-test.txt, Unicode licence, see resources/emoji/LICENCE.md; refreshed by
scripts/dev/emoji_catalogue.py) read with ``EMOJI_RULES_FILE`` (resources/emoji/rules.json). Only names, groups and
code points are used: no emoji artwork, every asset is drawn fresh.

Base items: fully-qualified emoji folded so that skin tones, hair, beards, gender, facing, colour and state variants
become ``params`` on one item (an asset parameter, not a separate asset). Each item::

    {"id": slug, "name": CLDR name, "emoji": "1F98A" (code points of the base form), "version": "E3.0",
     "group": slug, "group_name", "subgroup", "kind", "template", "status": draw | colours | pose | skip,
     "reason" (colours / pose / skip), "rig" (pose: the asset it poses), "tier": 1-3 (1 = most useful for
     animation; None when skipped), "plan" (body plan from rules.json names, when set), "params": {param:
     [values]}, "variants": rows folded in, "tags": [...]}
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C

SKIN_TONES = {"1F3FB": "light", "1F3FC": "medium_light", "1F3FD": "medium", "1F3FE": "medium_dark",
              "1F3FF": "dark"}
_TONE_WORDS = {"light skin tone": "light", "medium-light skin tone": "medium_light",
               "medium skin tone": "medium", "medium-dark skin tone": "medium_dark", "dark skin tone": "dark"}
_PEOPLE_WORDS = {"man", "woman", "person", "boy", "girl", "child", "adult", "men", "women", "people"}
_LINE = re.compile(r"^([0-9A-F ]+?)\s*;\s*([a-z-]+)\s*#\s*\S+\s+(E\d+\.\d+)\s+(.+)$")
STATUSES = ("draw", "colours", "pose", "skip")


def slug(name: str) -> str:
    """CLDR name -> asset id: ascii, lower case, words joined by _ ("piñata" -> "pinata")."""
    s = name.replace("’", "").replace("'", "").replace("#", " hash ").replace("*", " asterisk ")
    s = unicodedata.normalize("NFKD", s)
    s = s.encode("ascii", "ignore").decode().casefold()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def parse(text: str) -> Tuple[List[Dict[str, Any]], str]:
    """emoji-test.txt -> (fully-qualified rows {cps, name, version, group, subgroup}, file version)."""
    rows: List[Dict[str, Any]] = []
    group = subgroup = version = ""
    for line in text.splitlines():
        if line.startswith("# group:"):
            group = line[8:].strip()
        elif line.startswith("# subgroup:"):
            subgroup = line[11:].strip()
        elif line.startswith("# Version:"):
            version = line[10:].strip()
        elif line and not line.startswith("#"):
            m = _LINE.match(line)
            if m and m.group(2) == "fully-qualified" and group != "Component":
                rows.append({"cps": m.group(1).split(), "name": m.group(4).strip(), "version": m.group(3),
                             "group": group, "subgroup": subgroup})
    return rows, version


def _suffix_params(suffix: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    people: List[str] = []
    for piece in [p.strip() for p in suffix.split(",") if p.strip()]:
        if piece in _TONE_WORDS:
            out.setdefault("skin_tone", _TONE_WORDS[piece])
        elif piece.endswith(" hair") or piece == "bald":
            word = piece[:-5] if piece.endswith(" hair") else piece
            out["hair_colour" if word in C.ASSET_HAIR_COLOURS else "hair_style"] = word
        elif piece == "beard":
            out["beard"] = "beard"
        elif piece in _PEOPLE_WORDS:
            people.append(piece)
        else:
            out["variant"] = piece
    if people:
        out["members"] = ", ".join(people)
    return out


def _fold_once(name: str, row: Dict[str, Any], names: set, rules: Dict[str, Any]) -> Tuple[str, Dict[str, str]]:
    """One folding step: (new name, params it adds); the same name back when nothing applies."""
    fold = rules.get("fold") or {}
    if name in fold:
        target, params = fold[name]
        return target, dict(params)
    if ": " in name and row["group"] != "Flags" and row["subgroup"] != "keycap":
        base, suffix = name.split(": ", 1)
        return base, _suffix_params(suffix)
    if name.endswith(" facing right"):
        return name[:-len(" facing right")], {"facing": "right"}
    for prefix, view in (rules.get("view_prefixes") or {}).items():
        if name.startswith(prefix) and name[len(prefix):] in names:
            return name[len(prefix):], {"view": view}
    if name.endswith(" face") and row["group"] in (rules.get("face_suffix_groups") or ()) and name[:-5] in names:
        return name[:-5], {"view": "front"}
    words = name.split(" ")
    if len(words) > 1 and words[0] in ("man", "woman"):
        rest = " ".join(words[1:])
        for cand in ("person " + rest, rest):
            if cand in names:
                return cand, {"gender": words[0]}
    if len(words) > 1 and words[-1] in ("man", "woman"):
        cand = " ".join(words[:-1] + ["person"])
        if cand in names:
            return cand, {"gender": words[-1]}
    if len(words) > 1 and words[0] in ("men", "women"):
        cand = " ".join(["people"] + words[1:])
        if cand in names:
            return cand, {"members": words[0]}
    return name, {}


def _base_of(row: Dict[str, Any], names: set, rules: Dict[str, Any]) -> Tuple[str, Dict[str, str]]:
    name, params = row["name"], {}
    tones = [SKIN_TONES[c] for c in row["cps"] if c in SKIN_TONES]
    if tones:
        params["skin_tone"] = tones[0]
    for _ in range(6):
        new, more = _fold_once(name, row, names, rules)
        for k, v in more.items():
            params.setdefault(k, v)
        if new == name:
            break
        name = new
    return name, params


def _tags(name: str, subgroup: str) -> List[str]:
    words = [w for w in re.split(r"[^a-z0-9]+", slug(name).replace("_", " ") + " " + subgroup.casefold()) if w]
    return list(dict.fromkeys(w for w in words if len(w) > 1 and w not in ("with", "and", "of", "the", "in")))


def build(rows: List[Dict[str, Any]], rules: Dict[str, Any], version: str = "") -> Dict[str, Any]:
    """Rows + rules -> {"version", "items": [...], "counts"} (items in Unicode's CLDR order)."""
    names = set()
    for r in rows:
        n = r["name"].split(": ", 1)[0] if r["group"] != "Flags" and r["subgroup"] != "keycap" else r["name"]
        names.add(n)
        names.add(r["name"])
    names |= {v[0] for v in (rules.get("fold") or {}).values()}
    by_name: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for r in rows:
        base, params = _base_of(r, names, rules)
        it = by_name.get(base)
        if it is None:
            it = by_name[base] = {"rows": [], "params": {}}
            order.append(base)
        it["rows"].append(r)
        for k, v in params.items():
            vals = it["params"].setdefault(k, [])
            if v not in vals:
                vals.append(v)
    groups = rules.get("groups") or {}
    subs = rules.get("subgroups") or {}
    per_name = rules.get("names") or {}
    tier1 = set(rules.get("tier1") or ())
    patterns = [(re.compile(p["pattern"]), p["reason"]) for p in rules.get("skip_patterns") or ()]
    items: List[Dict[str, Any]] = []
    seen_ids: Dict[str, int] = {}
    for base in order:
        it = by_name[base]
        canon = next((r for r in it["rows"] if r["name"] == base), it["rows"][0])
        sub = subs.get(canon["subgroup"], {})
        rule = {**sub, **per_name.get(base, {})}
        status = rule.get("status", "draw")
        reason = rule.get("reason", "") if status != "draw" else ""
        for rx, why in patterns:
            if rx.search(base):
                status, reason = "skip", why
        sid = slug(base)
        if sid in seen_ids:
            seen_ids[sid] += 1
            sid = f"{sid}_{seen_ids[sid]}"
        else:
            seen_ids[sid] = 1
        cps = [c for c in canon["cps"] if c not in SKIN_TONES]
        item = {"id": sid, "name": base, "emoji": " ".join(cps), "version": canon["version"],
                "group": groups.get(canon["group"], slug(canon["group"])), "group_name": canon["group"],
                "subgroup": canon["subgroup"], "kind": rule.get("kind", "object"),
                "template": rule.get("template", "object_rigid"), "status": status,
                "tier": None if status == "skip" else (1 if base in tier1 else int(rule.get("tier", 3))),
                "params": {k: v for k, v in it["params"].items()}, "variants": len(it["rows"]),
                "tags": _tags(base, canon["subgroup"])}
        if rule.get("plan"):
            item["plan"] = rule["plan"]
        if reason:
            item["reason"] = reason
        if status == "pose":
            item["rig"] = rule.get("rig", "person")
        items.append(item)
    counts = {s: sum(1 for i in items if i["status"] == s) for s in STATUSES}
    counts.update({f"tier_{t}": sum(1 for i in items if i["tier"] == t) for t in (1, 2, 3)})
    counts["rows"] = len(rows)
    return {"version": version, "items": items, "counts": counts}


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


@lru_cache(maxsize=1)
def catalogue() -> Dict[str, Any]:
    """The parsed catalogue (cached; the data files ship with the app)."""
    rows, version = parse(_read(C.EMOJI_TEST_FILE))
    return build(rows, json.loads(_read(C.EMOJI_RULES_FILE)), version)


def items(*, tier: Optional[int] = None, status: Optional[str] = "draw", group: str = "", subgroup: str = "",
          kind: str = "") -> List[Dict[str, Any]]:
    """Catalogue items filtered (status None = every status; tier = that tier or better)."""
    out = []
    for it in catalogue()["items"]:
        if status and it["status"] != status:
            continue
        if tier is not None and (it["tier"] is None or it["tier"] > tier):
            continue
        if group and it["group"] != group:
            continue
        if subgroup and it["subgroup"] != subgroup:
            continue
        if kind and it["kind"] != kind:
            continue
        out.append(it)
    return out


def find(name: Any) -> Optional[Dict[str, Any]]:
    """An item by id, CLDR name (any case) or a folded variant's name ("woman astronaut" -> astronaut)."""
    key = str(name or "").strip()
    if not key:
        return None
    sid = slug(key)
    cat = catalogue()["items"]
    hit = next((i for i in cat if i["id"] == sid or i["name"].casefold() == key.casefold()), None)
    if hit is not None:
        return hit
    rows, _v = parse(_read(C.EMOJI_TEST_FILE))
    row = next((r for r in rows if r["name"].casefold() == key.casefold()), None)
    if row is None:
        return None
    rules = json.loads(_read(C.EMOJI_RULES_FILE))
    names = {r["name"] for r in rows} | {r["name"].split(": ", 1)[0] for r in rows}
    base, _p = _base_of(row, names | {v[0] for v in (rules.get("fold") or {}).values()}, rules)
    return next((i for i in cat if i["name"] == base), None)


def suggest(name: Any, limit: int = 6) -> List[str]:
    """Catalogue ids close to ``name`` (prefix / word / spelling matches, drawn items first): "tree" ->
    deciduous_tree, evergreen_tree, palm_tree ..."""
    import difflib
    sid = slug(str(name or ""))
    if not sid:
        return []
    cat = catalogue()["items"]
    order = sorted(cat, key=lambda i: (i["status"] != "draw", i["tier"] or 9, i["id"]))
    words = set(sid.split("_"))
    hits = [i["id"] for i in order if i["id"].startswith(sid) or words <= set(i["id"].split("_"))]
    hits += [i["id"] for i in order if i["id"] not in hits and any(
        t.startswith(sid) for t in i["id"].split("_") + [slug(x) for x in i.get("tags") or []])]
    hits += [x for x in difflib.get_close_matches(sid, [i["id"] for i in order], n=limit, cutoff=0.7) if x not in hits]
    return hits[:limit]


def groups() -> List[Tuple[str, str]]:
    """[(group slug, Unicode group name)] in catalogue order."""
    seen: Dict[str, str] = {}
    for it in catalogue()["items"]:
        seen.setdefault(it["group"], it["group_name"])
    return list(seen.items())


def summary(names: Iterable[str] = ()) -> str:
    """One line per count (for scripts / the workflow)."""
    c = catalogue()["counts"]
    return (f"Emoji {catalogue()['version']}: {c['rows']} rows -> {len(catalogue()['items'])} base items; "
            f"draw {c['draw']}, colours {c['colours']}, pose {c['pose']}, skip {c['skip']}; tier 1 {c['tier_1']}, "
            f"tier 2 {c['tier_2']}, tier 3 {c['tier_3']}")
