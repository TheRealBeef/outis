"""Knowledge library migration.

Runs once from the pre-redesign layout (git 93d029d1) to the library: memory category pages
``Memory/<Category>.md`` -> atoms on ``Memory/Facts.md``, Rules / user page lines, project pages,
person / org facts or skill drafts; ``user_profile`` text -> user page summary; pre-redesign entity
kinds kept as entities; relations outside ``ENTITY_RELATIONS`` renamed; ``SKILL.md`` bundles and
``SKILLS_FILE`` rows -> ``Skills/`` pages; ``PROJECT.md`` Goals / Done so far -> the project page; per-turn skill uses ->
``knowledge_uses``; then the first fold.

Runs whenever ``scan`` finds the old layout (a restored pre-migration backup runs it again); no stored
"done" decides. Steps (state file ``KNOWLEDGE_MIGRATION_FILE``, resumable): backup (full, every area), plan,
pages, atoms, lines, entities, skills, uses, fold, record, retire. Every vault write runs under job
``migrate-<run>-<step>``; per owner one Activity run, Undo per change (within the new layout). Model calls
only in plan (scope / home of judged items, trusted items only) and fold. Idempotent: provenance
``from:m:<id>`` / existing pages / moved items skip.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from core.text_clip import clip, one_line

logger = logging.getLogger(__name__)

STEPS = ("backup", "plan", "pages", "atoms", "lines", "cleanup", "entities", "skills", "uses", "fold", "record")
ACTION = "organise_harvest"
UNDO_OP = "migrate_line_undo"
_LOCK = threading.Lock()
_RUNNING = {"on": False}

_OLD_ALIASES = {"event": "fact", "person": "contact", "people": "contact", "contacts": "contact",
                "name": "identity", "about me": "identity", "preferences": "preference", "goals": "goal",
                "facts": "fact", "inbox memories": "inbox"}
JUDGED = ("contact", "preference", "convention", "goal", "setup", "lesson")
_RULE_CATS = ("preference", "convention")
_SETUP_CATS = ("setup", "lesson")
_OLD_DONE = "Done so far"

PLAN_SYSTEM = (
    "You place a user's saved memories in their knowledge library. Reply JSON only: "
    '{"items":[{"n":1,...}]}, one object per numbered memory. By its ask:\n'
    '- contact: "to": "user" (the user\'s own details) | "person" | "org" (someone else); with person / org: '
    '"name" = that person / organisation as written.\n'
    '- rule: "scope": "global", or a project id from Projects when the rule is only about that project; '
    '"text": the same rule as one directive line ("Use metric units"), meaning unchanged.\n'
    '- target: "scope" as for rule.\n'
    '- setup: "as": "rule" (a standing directive) | "fact" (how things are); with rule also "scope" and '
    '"text" as for rule.\n'
    '- workflow: "as": "skill" | "rule" | "fact", with rule also "scope" and "text" as for rule. '
    + C.SKILL_DEFINITION + "\n"
    "Never add facts or merge memories.")


class MigrationError(RuntimeError):
    pass


# ── state ─────────────────────────────────────────────────────────────────

def _state_path() -> Path:
    return Path(C.KNOWLEDGE_MIGRATION_FILE)


def load_state() -> Dict[str, Any]:
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(state: Dict[str, Any]) -> None:
    from core.atomic_io import atomic_write_json
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    state["updated"] = time.time()
    atomic_write_json(str(path), state, indent=1)


def flat(text: Any, limit: int = 0) -> str:
    """One line; over ``limit`` (0 = none) cut ending in '~'."""
    return clip(text, limit, ellipsis="~", flat=True) if limit else one_line(text)


def _hash(text: Any) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()[:16]


# ── scan: what of the pre-redesign layout is left ─────────────────────────

def _old_category(fm: Dict[str, Any], rel: str) -> str:
    raw = " ".join(str((fm or {}).get("category") or Path(rel).stem).split()).lower()
    return _OLD_ALIASES.get(raw, raw) or "fact"


def _memory_pages() -> List[Dict[str, Any]]:
    """Old category pages: ``{owner, rel, page_id, category, items}``."""
    from src.vault import memories as vm, store as vs
    out = []
    facts = vm.facts_rel().lower()
    for owner, root in vs.known_owner_roots():
        folder = root / C.VAULT_MEMORY_FOLDER
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            rel = vs.rel_path(root, path)
            if rel.lower() == facts or path.is_symlink():
                continue
            try:
                fm_text, body = vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            fm = vs.parse_frontmatter(fm_text)
            if not vm.is_memory_page(fm):
                continue
            out.append({"owner": owner or None, "rel": rel, "page_id": str(fm.get("id") or ""),
                        "category": _old_category(fm, rel), "items": vm.parse_items(body, str(fm.get("id") or ""))})
    return out


def _entries() -> Dict[str, Dict[str, Any]]:
    from src.vault import memories as vm
    try:
        return {e["id"]: e for e in vm.load(vm.ANY)}
    except Exception:
        return {}


def _profiles() -> Dict[Optional[str], str]:
    """Pre-library profile text per owner: ``USER_PROFILES_FILE`` entries, the ``user_profile`` setting for
    the no-login owner and admins without their own."""
    out: Dict[Optional[str], str] = {}
    try:
        data = json.loads(Path(C.USER_PROFILES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    for owner, text in (data.items() if isinstance(data, dict) else ()):
        if isinstance(text, str) and text.strip():
            out[str(owner)] = text.strip()[:C.PROFILE_MAX_CHARS]
    state = load_state()
    copy = (state.get("profile_copy") or {}) if state.get("status") != "done" else {}
    shared = _settings_profile() or str(copy.get("setting") or "")
    if shared.strip():
        for owner in _owner_candidates():
            if owner not in out and _gets_shared_profile(owner):
                out[owner] = shared.strip()[:C.PROFILE_MAX_CHARS]
    return out


def _owner_candidates() -> List[Optional[str]]:
    from src.vault import store as vs
    owners: List[Optional[str]] = [o or None for o, _r in vs.known_owner_roots()]
    try:
        from core.owner_identity import auth_disabled, DEFAULT_LOCAL_OWNER
        if auth_disabled() and DEFAULT_LOCAL_OWNER not in owners:
            owners.append(DEFAULT_LOCAL_OWNER)
    except Exception:
        pass
    return owners


def _gets_shared_profile(owner: Optional[str]) -> bool:
    from core.owner_identity import auth_disabled, is_default_local_owner
    if not owner:
        return auth_disabled()
    if is_default_local_owner(owner):
        return True
    try:
        from src.trust.security import owner_is_admin_or_single_user
        return bool(owner_is_admin_or_single_user(owner))
    except Exception:
        return False


def _projects() -> List[Dict[str, Any]]:
    from core.database import Project, SessionLocal
    with SessionLocal() as db:
        try:
            rows = db.query(Project).filter(Project.status != "trashed").all()
            return [{"id": r.id, "owner": r.owner or None, "name": r.name} for r in rows if r.name]
        except Exception as exc:
            logger.debug("projects not read: %s", exc)
            return []


def _old_main(pid: str) -> Dict[str, str]:
    """``{text, goals, done}`` of a pre-redesign PROJECT.md ('' when none)."""
    from src.projects import store as projects
    from src.vault import library
    text = projects._read_main_raw(pid)
    return {"text": text, "goals": library.section(text, C.VAULT_GOALS_HEADING),
            "done": library.section(text, _OLD_DONE),
            "has": bool(_heading_rx(C.VAULT_GOALS_HEADING).search(text) or _heading_rx(_OLD_DONE).search(text))}


def _heading_rx(heading: str) -> "re.Pattern":
    return re.compile(r"^#{1,6}\s+" + re.escape(heading) + r"\s*#*\s*$", re.M | re.I)


def _entity_pages() -> List[Dict[str, Any]]:
    """Entity pages needing work: pre-redesign kind, relation type outside the vocabulary, or a fact line
    under another heading. ``{owner (vault), rel, id, kind, name, why, weak?}``; ``weak``: also written in the
    new layout (stray fact line, a relation type of the user's own), old layout only next to a definite marker."""
    from src.vault import store as vs
    out = []
    seen = set()
    for owner, root in vs.known_owner_roots():
        folder = root / C.VAULT_ENTITIES_FOLDER
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*.md")):
            if path.is_symlink():
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            key = (str(path), owner)
            seen.add(key)
            stamp = (st.st_mtime_ns, st.st_size)
            hit = _ENTITY_VERDICTS.get(key)
            if hit is None or hit[0] != stamp:
                hit = (stamp, _entity_verdict(owner, root, path))
                _ENTITY_VERDICTS[key] = hit
            if hit[1] is not None:
                out.append(dict(hit[1]))
    for key in [k for k in _ENTITY_VERDICTS if k not in seen]:
        _ENTITY_VERDICTS.pop(key, None)
    return out


_ENTITY_VERDICTS: Dict[Any, Any] = {}


def _entity_verdict(owner, root, path) -> Optional[Dict[str, Any]]:
    """One entity page's migration item, or None."""
    from src.entities import vault_entities as ve
    from src.vault import store as vs
    try:
        fm_text, body = vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    fm = vs.parse_frontmatter(fm_text)
    if not ve.is_entity_page(fm):
        return None
    kind = str(fm.get("kind") or "person").strip().lower()
    rel = vs.rel_path(root, path)
    item = {"owner": owner or None, "rel": rel, "id": str(fm.get("id") or ""), "kind": kind,
            "name": str(fm.get("name") or path.stem)}
    rels = [r["type"] for r in ve.parse_relations(fm)]
    if any(not _known_relation(t) for t in rels):
        old = any(_legacy_relation(t) for t in rels)
        return {**item, "why": "fix", **({} if old else {"weak": True})}
    if _stray_facts(body):
        return {**item, "why": "fix", "weak": True}
    return None


def _known_relation(rel_type: str) -> bool:
    return rel_type in C.ENTITY_RELATIONS or rel_type == C.ENTITY_DUPLICATE_RELATION


def _legacy_relation(rel_type: str) -> bool:
    return rel_type in C.LEGACY_ENTITY_RELATIONS


_FACT_ITEM = re.compile(r"^\s*[-*+]\s+.+<!--[^>]*\bsource=[^>]*-->\s*$")


def _stray_facts(body: str) -> List[str]:
    """App fact lines (``<!-- source=... -->``) under a heading other than ``## Facts``."""
    out, head = [], None
    for line in (body or "").split("\n"):
        m = re.match(r"^##\s+(.*?)\s*$", line)
        if m:
            head = m.group(1).strip().lower()
            continue
        if head not in (None, "facts") and _FACT_ITEM.match(line):
            out.append(line)
    return out


def _skill_files() -> List[Dict[str, Any]]:
    """Pre-page ``SKILLS_DIR/<category>/<name>/SKILL.md`` bundles (built-ins left out: they install)."""
    from src.skills.format import Skill
    root = Path(C.SKILLS_DIR)
    out = []
    if not root.is_dir():
        return out
    for base, _dirs, files in os.walk(root, followlinks=False):
        if "SKILL.md" not in files:
            continue
        path = Path(base) / "SKILL.md"
        try:
            sk = Skill.from_markdown(path.read_text(encoding="utf-8"), path=str(path))
        except Exception as exc:
            logger.warning("Migration: %s not read: %s", path, exc)
            continue
        if (sk.source == "builtin" and not sk.owner) or (Path(base) / C.KNOWLEDGE_MIGRATED_MARKER).exists():
            continue
        out.append({"path": str(path), "owner": sk.owner or None, "name": sk.name})
    return out


def _old_skill_rows() -> List[Dict[str, Any]]:
    """Pre-page ``SKILLS_FILE`` rows (title / problem / solution / steps)."""
    path = Path(C.SKILLS_FILE)
    if not path.is_file():
        return []
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Migration: %s not read: %s", path, exc)
        return []
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _skill_history_db() -> Path:
    return Path(C.SKILL_HISTORY_DIR) / "history.db"


def _old_skill_uses() -> int:
    path = _skill_history_db()
    if not path.is_file():
        return 0
    try:
        with sqlite3.connect(str(path)) as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='skill_turn_uses'").fetchone():
                return 0
            return int(conn.execute("SELECT COUNT(*) FROM skill_turn_uses").fetchone()[0] or 0) or -1
    except sqlite3.Error:
        return 0


def scan() -> Dict[str, Any]:
    """What is left to migrate (cheap; no model)."""
    from src.vault import library, store as vs
    out: Dict[str, Any] = {"memory_pages": [], "profiles": {}, "projects": [], "entities": [], "skills": [],
                           "skill_rows": [], "skill_uses": 0}
    if not vs.enabled():
        return out
    out["memory_pages"] = _memory_pages()
    out["profiles"] = {o: t for o, t in _profiles().items() if not library.profile_text(o)}
    for p in _projects():
        main = _old_main(p["id"])
        rel = library.project_pages(p["owner"]).get(p["id"])
        page = library._page_at(p["owner"], rel) if rel else None
        if page is None or main["has"]:
            out["projects"].append({**p, "page": page is not None, "main": main["has"]})
    out["entities"] = _entity_pages()
    out["skills"] = [s for s in _skill_files() if not _skill_page_exists(s)]
    out["skill_rows"] = _old_skill_rows()
    out["skill_uses"] = _old_skill_uses()
    if not _definite(out):
        out["projects"] = [p for p in out["projects"] if not p["page"]]
        out["entities"] = [e for e in out["entities"] if not e.get("weak")]
    return out


def _definite(found: Dict[str, Any]) -> bool:
    """A marker only the pre-redesign layout has (or a run under way, which one started)."""
    if load_state().get("status") in ("running", "failed"):
        return True
    return bool(found["memory_pages"] or found["profiles"] or found["skills"] or found["skill_rows"]
                or found["skill_uses"] > 0 or _profile_stores()
                or any(not e.get("weak") for e in found["entities"]))


def _profile_stores() -> bool:
    """Old profile file or the held ``user_profile`` setting still there (retired by a finished run)."""
    if Path(C.USER_PROFILES_FILE).is_file():
        return True
    try:
        from src.settings import store as settings_store
        return "user_profile" in settings_store._read_saved()
    except Exception:
        return False


def _skill_page_exists(s: Dict[str, Any]) -> bool:
    from src.vault import skill_pages as pages
    from src.skills.format import slugify
    try:
        return pages.page_path(s["owner"], slugify(s["name"], fallback="skill")).is_file()
    except Exception:
        return False


def keys(found: Dict[str, Any]) -> List[str]:
    """One key per old-layout item ``scan`` found (what a finished run lists as skipped)."""
    out: List[str] = []
    for p in found.get("memory_pages") or []:
        ids = [it["id"] for it in p.get("items") or []]
        out += [f"memory:{p['owner'] or ''}:{i}" for i in ids] or [f"memory page:{p['owner'] or ''}:{p['rel']}"]
    out += [f"profile:{o or ''}" for o in found.get("profiles") or {}]
    out += [f"project:{p['id']}" for p in found.get("projects") or []]
    out += [f"entity:{e['owner'] or ''}:{e['rel']}" for e in found.get("entities") or []]
    out += [f"skill:{s['path']}" for s in found.get("skills") or []]
    out += [f"skills.json:{r.get('owner') or ''}:{r.get('id') or r.get('title') or ''}"
            for r in found.get("skill_rows") or []]
    if found.get("skill_uses"):
        out.append("skill uses")
    return sorted(set(out))


def _skipped() -> set:
    """Items a finished run could not move: left as they were, never a reason to run again."""
    state = load_state()
    return set(state.get("skipped") or []) if state.get("status") == "done" else set()


def pending(found: Optional[Dict[str, Any]] = None) -> bool:
    """Old layout found that the last finished run did not already skip."""
    found = scan() if found is None else found
    return bool(set(keys(found)) - _skipped())


# ── plan (dry run) ────────────────────────────────────────────────────────

def _route(category: str) -> str:
    if category == "identity":
        return "identity"
    if category == "contact":
        return "contact"
    if category in _RULE_CATS:
        return "rule"
    if category == "goal":
        return "target"
    if category in _SETUP_CATS:
        return "setup"
    if category == "workflow":
        return "skill"
    return "fact"


def _fixed(item: Dict[str, Any], entry: Dict[str, Any], category: str, user_title: str) -> Dict[str, Any]:
    """Decision without a model: fixed rows and every untrusted item (stays an atom of its kind)."""
    from src.memory.context import memory_is_untrusted
    route = _route(category)
    untrusted = memory_is_untrusted(entry)
    if route == "skill" and untrusted:
        return {"to": "atom", "kind": "fact"}  # outside text never becomes runnable steps
    if untrusted:
        kind = {"rule": "rule", "target": "target"}.get(route, "fact")
        return {"to": "atom", "kind": kind, **({"subject": user_title} if route == "identity" else {})}
    if route == "identity":
        return {"to": "user"}
    if route == "fact":
        return {"to": "atom", "kind": "fact"}
    return {}


def _ask(route: str) -> str:
    return {"contact": "contact", "rule": "rule", "target": "target", "setup": "setup", "skill": "workflow"}[route]


def plan_messages(items: List[Dict[str, Any]], projects: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    lines = ["Projects: " + ("; ".join(f"{p['id']} {flat(p['name'], 80)}" for p in projects) or "(none)"),
             "Memories:"]
    for n, it in enumerate(items, 1):
        lines.append(f"{n} [{_ask(_route(it['category']))}] {flat(it['text'], 400)}")
    return [{"role": "system", "content": PLAN_SYSTEM}, {"role": "user", "content": "\n".join(lines)}]


def _clean_decision(route: str, got: Dict[str, Any], text: str, project_ids: Iterable[str]) -> Dict[str, Any]:
    pids = set(project_ids)

    def scope(value: Any) -> str:
        v = str(value or "").strip()
        v = v.split(":", 1)[1] if v.lower().startswith("project:") else v
        return f"project:{v}" if v in pids else "global"

    def directive(value: Any) -> str:
        v = flat(value, C.KNOWLEDGE_MIGRATION_RULE_MAX_CHARS)
        return v or text

    if route == "contact":
        to = str(got.get("to") or "").strip().lower()
        name = flat(got.get("name"), 120)
        if to == "user":
            return {"to": "user"}
        if to in ("person", "org") and name:
            return {"to": "entity", "kind": to, "name": name}
        return {"to": "atom", "kind": "fact"}
    if route == "rule":
        return {"to": "rule", "scope": scope(got.get("scope")), "text": directive(got.get("text"))}
    if route == "target":
        return {"to": "target", "scope": scope(got.get("scope"))}
    if route in ("setup", "skill"):
        what = str(got.get("as") or "").strip().lower()
        if what == "rule":
            return {"to": "rule", "scope": scope(got.get("scope")), "text": directive(got.get("text"))}
        if what == "skill" and route == "skill":
            return {"to": "skill", "judged": True}
        return {"to": "atom", "kind": "fact"}
    return {"to": "atom", "kind": "fact"}


async def _judge(owner, items: List[Dict[str, Any]], projects: List[Dict[str, Any]], model_call) -> Dict[str, Dict]:
    """``{memory id: decision}`` for model-judged items, batched."""
    from src.organise import perspectives as op
    out: Dict[str, Dict[str, Any]] = {}
    pids = [p["id"] for p in projects]
    size = max(1, int(C.KNOWLEDGE_MIGRATION_BATCH))
    for start in range(0, len(items), size):
        batch = items[start:start + size]
        raw = await op._call(model_call, plan_messages(batch, projects),
                             C.KNOWLEDGE_MIGRATION_REPLY_TOKENS_PER_ITEM * len(batch) + 200)
        if isinstance(raw, tuple):
            raw = raw[0]
        data = op.parse_json(raw, keys=("items",)) or {}
        got: Dict[int, Dict[str, Any]] = {}
        for d in data.get("items") or []:
            try:
                got[int(d.get("n"))] = d
            except (TypeError, ValueError, AttributeError):
                continue
        for n, it in enumerate(batch, 1):
            if n not in got:
                raise MigrationError(f"plan: the model left out memory {it['id']}")
            out[it["id"]] = _clean_decision(_route(it["category"]), got[n], it["text"], pids)
    return out


async def plan(*, model_call=None, found: Optional[Dict[str, Any]] = None,
               state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Dry run: every memory's new home (decisions reused for unchanged items), counts per mapping row and
    the other stores' work. Writes nothing but the plan in the state file."""
    from src.vault import library, store as vs
    state = load_state() if state is None else state
    await asyncio.to_thread(vs.scan_all)
    found = await asyncio.to_thread(scan) if found is None else found
    entries = await asyncio.to_thread(_entries)
    old = (state.get("plan") or {}).get("memories") or {}
    decisions: Dict[str, Dict[str, Any]] = {}
    ask: Dict[Optional[str], List[Dict[str, Any]]] = {}
    projects = _projects()
    for page in found["memory_pages"]:
        owner = page["owner"]
        title = Path(library.user_rel(owner)).stem
        for it in page["items"]:
            entry = entries.get(it["id"]) or {"id": it["id"], "text": it["text"], "source": "unknown"}
            key = {"hash": _hash(it["text"]), "category": page["category"]}
            prev = old.get(it["id"])
            if prev and prev.get("hash") == key["hash"] and prev.get("category") == key["category"] \
                    and not (prev.get("to") == "skill" and not prev.get("judged")):
                decisions[it["id"]] = prev
                continue
            dec = _fixed(it, entry, page["category"], title)
            if dec:
                decisions[it["id"]] = {**key, "owner": owner, **dec}
            else:
                ask.setdefault(owner, []).append({"id": it["id"], "text": it["text"], "category": page["category"],
                                                   **key})
    for owner, items in ask.items():
        if model_call is None:
            from src.organise import perspectives as op
            model_call = op.role_model_call("utility", owner)
        mine = [p for p in projects if (p["owner"] or None) == (owner or None)]
        got = await _judge(owner, items, mine, model_call)
        for it in items:
            decisions[it["id"]] = {"hash": it["hash"], "category": it["category"], "owner": owner, **got[it["id"]]}
    state["plan"] = {"memories": decisions, "at": time.time()}
    state["counts"] = counts(found, decisions)
    _save_state(state)
    return state


def counts(found: Dict[str, Any], decisions: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
    out: Dict[str, int] = {}

    def add(key: str, n: int = 1) -> None:
        if n:
            out[key] = out.get(key, 0) + n
    for d in decisions.values():
        cat = d.get("category")
        to = d.get("to")
        label = {"user": "memory -> user page", "rule": "memory -> rule line", "target": "memory -> goal line",
                 "entity": "contact -> person / org fact", "skill": "workflow -> skill draft",
                 "atom": "memory -> atom"}.get(to, "memory -> atom")
        if to == "atom" and d.get("kind") in ("rule", "target"):
            label = f"memory -> {d['kind']} atom (untrusted)"
        add(f"{label} ({cat})")
    add("profile text -> user page summary", len(found.get("profiles") or {}))
    add("project page made", sum(1 for p in found.get("projects") or [] if not p.get("page")))
    add("PROJECT.md goals / done -> project page", sum(1 for p in found.get("projects") or [] if p.get("main")))
    add("entity relations / facts tidied", sum(1 for e in found.get("entities") or [] if e["why"] == "fix"))
    add("SKILL.md -> Skills/ page", len(found.get("skills") or []))
    add("skills.json row -> Skills/ draft", len(found.get("skill_rows") or []))
    if found.get("skill_uses"):
        add("skill uses -> shown / used")
    return out


# ── apply helpers ─────────────────────────────────────────────────────────

class _Run:
    """Per-owner records (items + undo steps) kept in the state file."""

    def __init__(self, state: Dict[str, Any]):
        self.state = state
        self.run = state.setdefault("run", uuid.uuid4().hex[:10])
        self.recs: Dict[str, Dict[str, Any]] = state.setdefault("records", {})

    def _rec(self, owner) -> Dict[str, Any]:
        return self.recs.setdefault(str(owner or ""), {"items": [], "undo": [], "jobs": []})

    def job(self, step: str, key: str = "") -> str:
        """``migrate-<run>-<step>`` or, for one item, ``migrate-<run>-<step>-<key8>``."""
        return f"migrate-{self.run}-{step}" + (f"-{re.sub(r'[^A-Za-z0-9]', '', str(key))[:8]}" if key else "")

    def step_of(self, job: str) -> str:
        return job[len(f"migrate-{self.run}-"):].split("-", 1)[0] if job.startswith(f"migrate-{self.run}-") else ""

    def item(self, owner, change: str, label: Any, *, before: Any = None, after: Any = None, kind: str = "",
             step: str = "", undo: Optional[Dict[str, Any]] = None) -> None:
        """One Activity line; ``step``: undone by reverting that step's vault job, ``undo``: by that step
        (its ``job`` names it); neither: no Undo (a format change whose Undo would bring the old layout back)."""
        from src.data import housekeeping_runs as hr
        it = hr.item(change, label, before=before, after=after, kind=kind)
        if undo is not None:
            it["job"] = undo["job"]
            self._rec(owner)["undo"].append(undo)
        elif step:
            it["job"] = step if step.startswith("migrate-") else self.job(step)
            self.touched(owner, step)
        self._rec(owner)["items"].append(it)

    def touched(self, owner, step: str) -> None:
        rec = self._rec(owner)
        job = step if step.startswith("migrate-") else self.job(step)
        if job not in rec["jobs"]:
            rec["jobs"].append(job)


def _actor(run: _Run, step: str, author: str = "system", trust: Optional[str] = None):
    from src.vault import history as vault_history
    job = step if step.startswith("migrate-") else run.job(step)
    return vault_history.actor(author, job=job, reason="knowledge migration", trust=trust)


def _manager():
    from src.organise.harvest import _memory_manager
    return _memory_manager()


def _source_author(entry: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    from src.vault import library
    return library._write_level(str(entry.get("source") or ""))


def _read_page(owner, rel: str) -> Optional[Tuple[str, Dict[str, Any], str, str]]:
    """(text, frontmatter, body, hash) of ``rel`` or None."""
    from src.vault import store as vs
    try:
        data = vs.confine(vs.owner_root(owner or None), rel).read_bytes()
    except Exception:
        return None
    text = data.decode("utf-8", errors="replace")
    fm_text, body = vs.split_frontmatter(text)
    return text, vs.parse_frontmatter(fm_text), body, vs._hash(data)


def _append_lines(owner, rel: str, heading: Optional[str], lines: List[str]) -> int:
    """Lines not yet on the page appended under ``heading`` (created when missing). Returns lines added."""
    from src.vault import editor as vault_editor, library
    got = _read_page(owner, rel)
    if got is None:
        return 0
    text, _fm, body, digest = got
    new = [ln for ln in lines if ln.strip() and _line_key(ln) not in {_line_key(x) for x in body.split("\n")}]
    if not new:
        return 0
    out = body
    for ln in new:
        out = library._with_rule(out, ln, heading)
    vault_editor.save_page(owner or None, rel, body=out, base_hash=digest)
    return len(new)


def _line_key(line: str) -> str:
    return " ".join(re.sub(r"<!--.*?-->", "", str(line or "")).split()).lower().lstrip("-*+ ")


def _memory_line(entry: Dict[str, Any], text: Optional[str] = None) -> str:
    from src.vault import library
    return library.rule_line({**entry, "text": text if text is not None else entry.get("text")})


# ── steps ─────────────────────────────────────────────────────────────────

def _step_backup(state: Dict[str, Any]) -> None:
    from src.data import backups
    if state.get("backup"):
        return
    from src.data import registry
    got = backups.create("backup", area_ids=list(registry.AREA_IDS), user=None, prune_old=False)
    state["backup"] = got.get("id")
    if not state["backup"]:
        raise MigrationError("backup not made")
    state["profile_copy"] = {"setting": _settings_profile() or str(state.pop("prev_setting", "") or ""),
                             "file": _profiles_file()}


def _settings_profile() -> str:
    """Raw ``user_profile`` (retired key; settings save keeps it until ``profile_copy`` exists)."""
    from src.settings.store import _read_saved
    value = _read_saved().get("user_profile")
    return value if isinstance(value, str) else ""


def _profiles_file() -> Dict[str, str]:
    try:
        data = json.loads(Path(C.USER_PROFILES_FILE).read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _step_pages(run: _Run, found: Dict[str, Any]) -> None:
    """User / Rules pages, project pages, PROJECT.md Goals / Done so far -> the page."""
    from src.vault import library
    owners = {p["owner"] for p in found["memory_pages"]} | set(found["profiles"])
    for owner in owners:
        with _actor(run, "pages"):
            made = {k for k in (library.USER, library.RULES) if library.find(owner, k) is None}
            library.ensure_pages(owner)
        for k in made:
            run.item(owner, "created", library.user_rel(owner) if k == library.USER else library.rules_rel(),
                     kind="page")
    for p in found["projects"]:
        owner = p["owner"]
        with _actor(run, "pages"):
            if not p.get("page"):
                made = library.ensure_project_page(owner, p["id"], p["name"])
                if made:
                    run.item(owner, "created", made["path"], kind="page")
            if p.get("main"):
                _move_main(run, owner, p)


def _main_level(pid: str) -> Tuple[str, Optional[str]]:
    """(author, level) of PROJECT.md's newest version (``user`` / agent)."""
    from src.projects import store as projects
    from src.vault import trust as vault_trust
    versions = projects._versions(pid)
    src = versions[-1].stem.split("-", 1)[-1] if versions else "user"
    return ("user", None) if src == "user" else ("agent", vault_trust.AGENT)


def _drop_sections(text: str, headings: Iterable[str]) -> str:
    lines, out, skip = (text or "").split("\n"), [], None
    wanted = {h.lower() for h in headings}
    for ln in lines:
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", ln)
        if m and skip is not None and len(m.group(1)) <= skip:
            skip = None
        if m and skip is None and m.group(2).strip().lower() in wanted:
            skip = len(m.group(1))
            continue
        if skip is None:
            out.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def _move_main(run: _Run, owner, p: Dict[str, Any]) -> None:
    from src.projects import store as projects
    from src.vault import history as vault_history, library
    main = _old_main(p["id"])
    if not main["has"]:
        return
    page = library.ensure_project_page(owner, p["id"], p["name"])
    if page is None:
        return
    author, level = _main_level(p["id"])
    with vault_history.actor(author, job=run.job("pages"), reason="knowledge migration", trust=level):
        _append_lines(owner, page["path"], C.VAULT_GOALS_HEADING, library.blocks(main["goals"]))
        from src.projects import spot as project_spot
        done = [" ".join(b.split()) for b in library.blocks(main["done"])]
        project_spot.append_lines(owner, p["id"], [b if b.startswith(("- ", "* ")) else f"- {b}" for b in done if b],
                                  skip_known=True)
    rest = _drop_sections(main["text"], (C.VAULT_GOALS_HEADING, _OLD_DONE))
    if not re.sub(r"^#\s+.*$", "", rest, flags=re.M).strip():
        rest = projects.render_main(p["name"])
    projects._write_main_text(p["id"], rest, source="migrate")
    run.item(owner, "moved", f"{p['name']}: PROJECT.md Goals / Done so far",
             after=f"{page['path']} ## {C.VAULT_GOALS_HEADING} / {C.PROJECT_LOG_PAGE}.md", kind="project")


def _decided(state: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return (state.get("plan") or {}).get("memories") or {}


def _step_atoms(run: _Run, state: Dict[str, Any], found: Dict[str, Any]) -> None:
    """Atoms (facts, untrusted rules / targets / identity) to ``Memory/Facts.md``, ids and source kept."""
    from src.memory.store import MEMORY_STORE_LOCK
    from src.vault import memories as vm
    plan = _decided(state)
    by_owner: Dict[Optional[str], Dict[str, Dict[str, Any]]] = {}
    labels: Dict[str, Tuple[Any, str, str]] = {}
    for page in found["memory_pages"]:
        for it in page["items"]:
            d = plan.get(it["id"])
            if not d or d.get("to") != "atom" or d.get("hash") != _hash(it["text"]):
                continue
            by_owner.setdefault(page["owner"], {})[it["id"]] = {
                "kind": d.get("kind") or "fact", "subject": d.get("subject")}
            labels[it["id"]] = (page["owner"], it["text"], page["rel"])
    for owner, changes in by_owner.items():
        with MEMORY_STORE_LOCK, _actor(run, "atoms"):
            moved = vm.move_to_facts(changes)
        for mid in moved:
            o, text, rel = labels[mid]
            run.item(o, "moved", text, before=rel, after=f"{vm.facts_rel()} ({changes[mid]['kind']})",
                     kind="memory")


def _remove_memories(run: _Run, manager, ids: Dict[str, Tuple[str, str]]) -> None:
    """Drop migrated memories (written elsewhere) and record where each went (``folded``)."""
    from src.memory.store import MEMORY_STORE_LOCK
    from src.vault import memories as vm
    if not ids:
        return
    with MEMORY_STORE_LOCK, _actor(run, "remove"):  # old category page writes: never undone
        entries = manager.load_all_for_update()
        manager.save([e for e in entries if e.get("id") not in ids])
    from src.memory import dedupe as memory_dedupe
    _m, vector = _manager()
    for mid, (page_id, anchor) in ids.items():
        vm.mark_folded(mid, page_id, anchor)
        memory_dedupe._vector_put(vector, mid, None)


def _step_lines(run: _Run, state: Dict[str, Any], found: Dict[str, Any]) -> None:
    """Trusted identity / own contact -> user page ``## About``; rules -> Rules page / project ``## Rules``;
    targets -> ``## Goals``; other people's contacts -> their entity's ``## Facts``; workflows -> skill drafts;
    profile text -> user page summary."""
    manager, _vector = _manager()
    plan = _decided(state)
    entries = _entries()
    done: Dict[str, Tuple[str, str]] = {}
    identity: Dict[Optional[str], List[Dict[str, Any]]] = {}
    for page in found["memory_pages"]:
        owner = page["owner"]
        for it in page["items"]:
            d = plan.get(it["id"])
            entry = entries.get(it["id"])
            if not d or not entry or d.get("hash") != _hash(it["text"]) or d.get("to") in (None, "atom"):
                continue
            to = d["to"]
            try:
                if to == "user":
                    where = _to_user_page(run, owner, entry)
                    if where:
                        done[entry["id"]] = where
                        identity.setdefault(owner, []).append(entry)
                elif to in ("rule", "target"):
                    _to_library(run, owner, entry, d, manager)
                elif to == "entity":
                    where = _to_entity(run, owner, entry, d)
                    if where:
                        done[entry["id"]] = where
                elif to == "skill" and d.get("judged"):
                    where = _to_skill(run, owner, entry)
                    if where:
                        done[entry["id"]] = where
            except Exception as exc:
                logger.warning("Migration: memory %s (%s) not moved: %s", it["id"], to, exc)
    _remove_memories(run, manager, done)
    for owner in set(found["profiles"]) | set(identity):
        _summary(run, owner, found["profiles"].get(owner, ""), identity.get(owner) or [])


def _atom_back(entry: Dict[str, Any], **over) -> Dict[str, Any]:
    """The memory as the atom a per-change Undo puts back on ``Memory/Facts.md`` (new layout)."""
    atom = {k: v for k, v in entry.items() if k not in ("category", "folded", "uses", "used", "as_of", "fold_conflict")}
    atom.update({k: v for k, v in over.items() if v})
    atom.setdefault("kind", "fact")
    return atom


def _line_undo(run: _Run, entry: Dict[str, Any], dest: Dict[str, Any], **over) -> Dict[str, Any]:
    return {"op": UNDO_OP, "owner": "", "job": run.job("lines", entry["id"]), "dest": dest,
            "atom": _atom_back(entry, **over)}


def _to_user_page(run: _Run, owner, entry: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    from src.vault import history as vault_history, library
    page = library.ensure_pages(owner).get(library.USER)
    if page is None:
        return None
    author, level = _source_author(entry)
    marker = f"from:m:{entry['id']}"
    got = _read_page(owner, page["path"])
    if got and marker not in got[0]:
        with vault_history.actor(author, job=run.job("lines", entry["id"]), reason="knowledge migration",
                                 trust=level):
            library_body = got[2]
            from src.vault import editor as vault_editor
            vault_editor.save_page(owner or None, page["path"],
                                   body=library._with_rule(library_body, _memory_line(entry), C.VAULT_ABOUT_HEADING),
                                   base_hash=got[3])
    run.item(owner, "moved", entry["text"], after=f"{page['path']} ## {C.VAULT_ABOUT_HEADING}", kind="memory",
             undo=_line_undo(run, entry, {"type": "page", "path": page["path"]},
                             subject=Path(page["path"]).stem))
    return page["id"], C.VAULT_ABOUT_HEADING


def _to_library(run: _Run, owner, entry: Dict[str, Any], d: Dict[str, Any], manager) -> None:
    from src.vault import library
    atom = {**entry, "kind": d["to"], "scope": d.get("scope") or "global"}
    if d["to"] == "rule" and d.get("text"):
        atom["text"] = d["text"]
    fn = library.capture_rule if d["to"] == "rule" else library.place_target
    job = run.job("lines", entry["id"])
    with _actor(run, job):
        placed = fn(owner, atom, manager, job=job)
    if placed:
        before = entry["text"] if atom["text"] == entry["text"] else f"{entry['text']} (now: {atom['text']})"
        run.item(owner, "moved", before, after=placed["path"], kind="memory",
                 undo=_line_undo(run, atom, {"type": "page", "path": placed["path"]}))


def _entity_source(entry: Dict[str, Any]) -> str:
    from src.memory.context import USER_ONLY_SOURCES
    return "user" if str(entry.get("source") or "") in USER_ONLY_SOURCES else C.ENTITY_CLEAN_SOURCE_PREFIX + "memory"


def _to_entity(run: _Run, owner, entry: Dict[str, Any], d: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    from src.entities import resolve as entity_resolve, store as entity_store, vault_entities as ve
    e_owner = ve.entity_owner(owner)
    src = _entity_source(entry)
    got = entity_resolve.resolve(e_owner, d["name"], entry["text"], kind=None)
    target = got.get("winner") or ((got.get("candidates") or [None])[0] if not got.get("partial") else None)
    if isinstance(target, dict) and target.get("entity"):
        target = target["entity"]
    if target and str(target.get("owner") or "") != e_owner:
        target = None
    with _actor(run, run.job("lines", entry["id"])):
        if not target or not target.get("id"):
            target = entity_store.create_entity(e_owner, {"name": d["name"], "kind": d.get("kind") or "person"},
                                                origin=src)
            run.state.setdefault("made_entities", []).append(target["id"])
            run.item(owner, "created", d["name"], kind="entity")
        ref = f"m:{entry['id']}"
        fact = {"text": flat(entry["text"], C.ENTITY_TEXT_MAX_CHARS), "source": src,
                "at": datetime.fromtimestamp(float(entry.get("timestamp") or time.time()),
                                             tz=timezone.utc).isoformat(), "ref": ref}

        def change(_sess, _row, entity, _relations):
            facts = [f for f in entity.get("facts") or [] if isinstance(f, dict)]
            if any(f.get("ref") == ref for f in facts):
                return False
            entity["facts"] = (facts + [fact])[-C.ENTITY_FACTS_MAX:]
        stored = entity_store._edit(e_owner, target["id"], change, source=src)
    eid = str(stored.get("id") or target["id"])
    run.item(owner, "moved", entry["text"], after=f"{stored.get('name')} ## Facts", kind="memory",
             undo=_line_undo(run, entry, {"type": "entity", "owner": e_owner, "id": eid,
                                          "made": eid in (run.state.get("made_entities") or [])},
                             subject=stored.get("name") or d["name"]))
    return eid, "Facts"


def _skills_manager():
    from src.skills.store import SkillsManager
    return SkillsManager(C.DATA_DIR)


def _to_skill(run: _Run, owner, entry: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    from src.memory.context import memory_is_untrusted
    from src.skills import history as skill_history
    from src.skills.format import slugify
    sm = _skills_manager()
    text = str(entry.get("text") or "").strip()
    first = text.split("\n", 1)[0]
    untrusted = memory_is_untrusted(entry)
    from src.organise import fold
    from src.vault import skill_pages as pages
    author = "user" if _source_author(entry)[0] == "user" else "agent"
    job = run.job("lines", entry["id"])
    steps = [ln.strip() for ln in text.split("\n") if ln.strip()]
    steps[-1] = f"{steps[-1]} <!-- {fold.marker(entry['id'])} -->"
    with skill_history.actor(author, op="migrate", job=job, outside=untrusted or None):
        got = sm.add_skill(name=slugify(first[:60], fallback="workflow"), description=flat(first, 200),
                           when_to_use=flat(first, 200), procedure=steps,
                           source="user" if author == "user" else "learned", owner=owner, status="draft",
                           outside_content=True if untrusted else None)
    if got.get("_duplicate_of"):
        return None
    name = got.get("name")
    try:
        page_id = pages.page_id_of(pages.page_path(owner, name).read_text(encoding="utf-8"))
    except OSError:
        page_id = None
    run.item(owner, "moved", text, after=f"skill draft {name}", kind="memory",
             undo=_line_undo(run, entry, {"type": "skill", "name": name}))
    return (page_id, fold.SKILL_ANCHOR) if page_id else None


def undo_line(owner, step: Dict[str, Any]) -> Dict[str, int]:
    """Per-change Undo of a moved memory, within the new layout: its line leaves the destination (page line by
    provenance, entity fact by ref, skill draft by its job) and the memory is an atom on ``Memory/Facts.md``
    again. Old category pages are never touched."""
    from src.memory import dedupe as memory_dedupe
    from src.memory.store import MEMORY_STORE_LOCK
    from src.organise import fold
    from src.vault import history as vault_history
    atom = copy.deepcopy(step.get("atom") or {})
    mid = str(atom.get("id") or "")
    dest = step.get("dest") or {}
    vo = step.get("owner") or owner or None
    if not mid:
        return {"undone": 0, "conflicts": 1}
    kind = dest.get("type")
    try:
        if kind == "page":
            _strip_marker(vo, str(dest.get("path") or ""), mid)
        elif kind == "entity":
            _drop_entity_fact(str(dest.get("owner") or ""), str(dest.get("id") or ""), mid)
            if dest.get("made"):
                _drop_made_entity(str(dest.get("owner") or ""), str(dest.get("id") or ""),
                                  str(step.get("atom", {}).get("subject") or ""))
        elif kind == "skill":
            got = vault_history.undo(vo, job=str(step.get("job") or ""))
            if int(got.get("conflicts") or 0):
                return {"undone": 0, "conflicts": 1}
    except vault_history.HistoryError:
        pass
    except Exception:
        logger.warning("Migration undo: %s not removed from %s", mid, kind, exc_info=True)
        return {"undone": 0, "conflicts": 1}
    manager, vector = _manager()
    with MEMORY_STORE_LOCK:
        entries = manager.load_all_for_update()
        if any(e.get("id") == mid for e in entries):
            return {"undone": 1, "conflicts": 0}
        with vault_history.actor("user", reason="undo migration change"):
            manager.save(entries + [atom])
    fold._set_row_extra(mid, folded=None)
    memory_dedupe._vector_put(vector, mid, atom.get("text"))
    return {"undone": 1, "conflicts": 0}


def _strip_marker(vo, rel: str, mid: str) -> None:
    from src.organise import fold
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    got = _read_page(vo, rel) if rel else None
    if got is None:
        return
    _text, fm, body, digest = got
    new = fold._strip_lines(body, fold._marker_rx(mid))
    if new == body:
        return
    level = vault_trust.page_level(vo, str(fm.get("id") or ""), digest)
    with vault_history.actor("user", reason="undo migration change", trust=None if level == vault_trust.USER else level):
        vault_editor.save_page(vo, rel, body=new, base_hash=digest)


_CARD_FIELDS = ("aliases", "summary", "context_words", "emails", "phones", "address", "birthday", "org", "title",
                "notes")


def _drop_made_entity(e_owner: str, eid: str, name: str) -> None:
    """A person / org the migration made goes (to the Trash) once its last migrated fact is undone and it holds
    nothing else: no facts, card fields, relations or links, the name it was made with."""
    from src.entities import store as entity_store
    if not eid:
        return
    try:
        ent = entity_store.get_entity(e_owner, eid)
    except Exception:
        return
    if ent.get("facts") or any(ent.get(k) for k in _CARD_FIELDS) or (name and ent.get("name") != name):
        return
    if entity_store.relations_of(e_owner, eid) or entity_store.links_of(e_owner, eid):
        return
    entity_store.delete_entity(e_owner, eid, source="user")


def _drop_entity_fact(e_owner: str, eid: str, mid: str) -> None:
    from src.entities import store as entity_store
    ref = f"m:{mid}"

    def change(_sess, _row, entity, _relations):
        facts = [f for f in entity.get("facts") or [] if isinstance(f, dict)]
        keep = [f for f in facts if f.get("ref") != ref]
        if len(keep) == len(facts):
            return False
        entity["facts"] = keep
    if eid:
        entity_store._edit(e_owner, eid, change, source="user")


def _summary(run: _Run, owner, profile: str, identity: List[Dict[str, Any]]) -> None:
    """User page summary: the old profile text, else the trusted identity lines (only while empty)."""
    from src.memory.context import USER_ONLY_SOURCES
    from src.vault import editor as vault_editor, history as vault_history, library, trust as vault_trust
    if library.profile_text(owner):
        return
    text = profile.strip()
    author, level = "user", None
    if not text and identity:
        text = "\n".join(flat(e["text"]) for e in identity)[:C.PROFILE_MAX_CHARS].strip()
        if any(str(e.get("source") or "") not in USER_ONLY_SOURCES for e in identity):
            author, level = "agent", vault_trust.AGENT
    if not text:
        return
    page = library.ensure_pages(owner).get(library.USER)
    got = _read_page(owner, page["path"]) if page else None
    if got is None:
        return
    job = run.job("lines", "summary")
    with vault_history.actor(author, job=job, reason="knowledge migration", trust=level):
        vault_editor.save_page(owner or None, page["path"], body=got[2], base_hash=got[3],
                               set_props={"summary": text})
    run.item(owner, "changed", "user page summary", after=flat(text, 200), kind="page", step=job)


def _step_entities(run: _Run, found: Dict[str, Any]) -> None:
    for e in found["entities"]:
        try:
            _fix_entity(run, e)
        except Exception as exc:
            logger.warning("Migration: entity page %s not migrated: %s", e.get("rel"), exc)


def _trash(owner, rel: str) -> None:
    from src.vault import history as vault_history, store as vs
    with vs._LOCK:
        sess = vs._default_session()
        try:
            from core.database import VaultPage
            row = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner or None).filter(
                VaultPage.path == rel).first()
            if row is not None:
                vs.delete_note_file(sess, row.id, owner or None)
            else:
                path = vs.confine(vs.owner_root(owner or None), rel)
                if path.is_file():
                    vault_history._trash(owner or None, path)
            sess.commit()
        finally:
            sess.close()


def _fix_entity(run: _Run, e: Dict[str, Any]) -> None:
    """Relation types onto ``ENTITY_RELATIONS``; app fact lines under other headings -> ``## Facts``."""
    from src.entities import store as entity_store, vault_entities as ve
    e_owner = ve.entity_owner(e["owner"])
    changed: List[str] = []

    def change(_sess, _row, entity, relations):
        keep = []
        for r in relations:
            t = str(r.get("type") or "")
            if _known_relation(t):
                keep.append(r)
            else:
                new = C.LEGACY_ENTITY_RELATIONS.get(t, "related_to")
                keep.append({**r, "type": new})
                changed.append(f"{t} -> {new}")
        relations[:] = keep
        notes = str(entity.get("notes") or "")
        stray = _stray_facts("## x\n" + notes) if notes else []
        if stray:
            facts = [f for f in entity.get("facts") or [] if isinstance(f, dict)]
            fm_body = "## Facts\n" + "\n".join(stray)
            moved, _n = ve.parse_body(fm_body)
            facts.extend(m for m in moved if not entity_store.fact_known(m["text"], facts, similar=False))
            entity["facts"] = facts[-C.ENTITY_FACTS_MAX:]
            entity["notes"] = _drop_empty_headings("\n".join(ln for ln in notes.split("\n") if ln not in stray))
            changed.append(f"{len(stray)} fact line(s) -> ## Facts")
        if not changed:
            return False
    if not e.get("id"):
        return
    with _actor(run, "entities"):
        entity_store._edit(e_owner, e["id"], change, source="system")
    if changed:
        run.item(e["owner"], "changed", f"entity {e['name']}", after="; ".join(changed), kind="entity")


def _drop_empty_headings(text: str) -> str:
    lines = (text or "").split("\n")
    out = []
    for i, ln in enumerate(lines):
        if re.match(r"^#{1,6}\s", ln):
            rest = next((x for x in lines[i + 1:] if x.strip()), "")
            if not rest or re.match(r"^#{1,6}\s", rest):
                continue
        out.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _step_skills(run: _Run, found: Dict[str, Any]) -> None:
    for s in found["skills"]:
        try:
            _skill_page(run, s)
        except Exception as exc:
            logger.warning("Migration: skill %s not moved: %s", s.get("path"), exc)
    if found.get("skill_rows"):
        _skill_rows(run, found["skill_rows"])


def _skill_rows(run: _Run, rows: List[Dict[str, Any]]) -> None:
    """``SKILLS_FILE`` rows -> ``Skills/<name>.md`` drafts; the file set aside as ``SKILLS_FILE_MIGRATED``."""
    from src.skills import history as skill_history
    from src.skills.format import slugify
    from src.vault import skill_pages as pages
    sm = _skills_manager()
    for row in rows:
        owner = row.get("owner") or None
        name = slugify(row.get("title") or row.get("id") or "skill", fallback="skill")
        try:
            if pages.page_path(owner, name).is_file():
                continue
            src = str(row.get("source") or "")
            author = {"user": "user", "imported": "import"}.get(src, "agent")
            steps = [str(x).strip() for x in row.get("steps") or [] if str(x).strip()]
            solution = str(row.get("solution") or "").strip()
            with skill_history.actor(author, op="migrate", job=run.job("skills", name), reason="knowledge migration"):
                got = sm.add_skill(name=name, description=flat(row.get("title") or name, 200),
                                   when_to_use=flat(row.get("problem") or "", 200),
                                   procedure=steps or [ln.strip() for ln in solution.split("\n") if ln.strip()],
                                   tags=[str(t) for t in row.get("tags") or []],
                                   source="user" if src == "user" else (src or "imported"), owner=owner,
                                   status="draft")
        except Exception as exc:
            logger.warning("Migration: skills.json row %s not moved: %s", name, exc)
            continue
        run.item(owner, "moved", name, before=Path(C.SKILLS_FILE).name,
                 after=f"{C.VAULT_SKILLS_FOLDER}/{got.get('_duplicate_of') or got.get('name') or name}.md",
                 kind="skill", step=run.job("skills", name) if not got.get("_duplicate_of") else "")
    old = Path(C.SKILLS_FILE)
    if old.is_file():
        old.replace(C.SKILLS_FILE_MIGRATED)
        os.utime(C.SKILLS_FILE_MIGRATED)


def _skill_page(run: _Run, s: Dict[str, Any]) -> None:
    import shutil
    from src.skills import history as skill_history, store as skill_store
    from src.vault import skill_pages as pages
    from src.skills.format import Skill, slugify
    sm = _skills_manager()
    path = Path(s["path"])
    sk = Skill.from_markdown(path.read_text(encoding="utf-8"), path=None)
    sk.name = slugify(sk.name or path.parent.name, fallback="skill")
    sk.owner = s["owner"]
    sk.path = None
    page = pages.page_path(sk.owner, sk.name, create=True)
    if page.is_file():
        _mark_migrated(path.parent, sk.name)
        return
    bundle = pages.bundle_dir(page)
    for base, _dirs, files in os.walk(path.parent, followlinks=False):
        for name in files:
            src = Path(base) / name
            if src == path or src.is_symlink():
                continue
            dest = bundle / src.relative_to(path.parent)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    author = {"user": "user", "imported": "import"}.get(sk.source or "", "agent")
    with skill_history.actor(author, op="migrate", job=run.job("skills", sk.name), reason="knowledge migration",
                             outside=bool(sk.outside_content) or None):
        sm._write_skill(sk)
    usage = sm._load_usage()
    entry = usage.get(sm._usage_key(sk.name, sk.owner))
    if isinstance(entry, dict):
        fp = skill_store._fp_of(sk)
        if entry.get("audit_verdict") and not entry.get("audit_fp"):
            entry["audit_fp"] = fp
        for key in ("uses", "last_used"):
            entry.pop(key, None)
        sm._save_usage(usage)
    _mark_migrated(path.parent, sk.name)
    run.item(sk.owner, "moved", sk.name, before=str(path.relative_to(Path(C.SKILLS_DIR))),
             after=f"{C.VAULT_SKILLS_FOLDER}/{sk.name}.md", kind="skill", step=run.job("skills", sk.name))


def _mark_migrated(folder: Path, name: str) -> None:
    """``prune_old_skills`` removes it later."""
    (folder / C.KNOWLEDGE_MIGRATED_MARKER).write_text(f"{C.VAULT_SKILLS_FOLDER}/{name}.md\n", encoding="utf-8")


def _step_uses(run: _Run) -> int:
    """``skill_turn_uses`` rows in the kept window -> ``knowledge_uses`` howto rows; the table dropped."""
    from src.vault import uses
    path = _skill_history_db()
    if not path.is_file():
        return 0
    cutoff = time.time() - C.KNOWLEDGE_USES_KEEP_DAYS * 86400
    n = 0
    try:
        conn = sqlite3.connect(str(path))
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='skill_turn_uses'").fetchone():
                return 0
            rows = conn.execute("SELECT owner, session, turn, name, via, ts FROM skill_turn_uses WHERE ts>=?",
                                (cutoff,)).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        logger.warning("Migration: old skill uses not read: %s", exc)
        return 0
    sess = uses._session()
    try:
        for owner, session, turn, name, via, ts in rows:
            event = uses._SKILL_EVENT.get(str(via or ""))
            if not event or not name or not turn:
                continue
            if uses._insert(sess, {"owner": str(owner or ""), "session": str(session or ""), "turn": str(turn),
                                   "kind": "howto", "item": str(name)[:300], "event": event,
                                   "via": "recall" if via == "howto" else str(via)[:40], "handle": str(name)[:300],
                                   "ts": float(ts or 0)}):
                n += 1
        sess.commit()
    finally:
        sess.close()
    uses._HOWTO_CACHE.clear()
    try:
        with sqlite3.connect(str(path)) as conn:
            conn.execute("DROP TABLE IF EXISTS skill_turn_uses")
    except sqlite3.Error as exc:
        logger.warning("Migration: skill_turn_uses not dropped: %s", exc)
    return n


async def _step_fold(run: _Run, owners: Iterable[Optional[str]], model_call=None) -> None:
    from src.organise import fold
    for owner in owners:
        rec = {"items": [], "undo": []}
        try:
            out = await fold.run(owner, rec, model_call=model_call)
        except Exception as exc:
            logger.warning("Migration: first fold for %s failed: %s", owner, exc)
            continue
        r = run._rec(owner)
        r.setdefault("fold", {"items": [], "undo": []})
        base = len(r["fold"]["undo"])
        for it in rec.get("items") or []:
            if isinstance(it.get("step"), int):
                it["step"] += base
            r["fold"]["items"].append(it)
        r["fold"]["undo"].extend(rec.get("undo") or [])
        if out.get("errors"):
            r.setdefault("errors", []).extend(out["errors"][:5])


def _record(run: _Run) -> Dict[str, str]:
    """One Activity run per owner: fold changes first, then each change's own Undo step, newest step first."""
    from src.data import housekeeping_runs as hr
    out: Dict[str, str] = {}
    for key, r in run.recs.items():
        if r.get("run_id"):
            out[key] = r["run_id"]
            continue
        owner = key or None
        fold_part = r.get("fold") or {"items": [], "undo": []}
        undo = list(fold_part["undo"])
        mine = [{**st, "owner": key} for st in r["undo"]] + [
            {"op": "vault_job", "owner": key, "job": j, "reindex": "memory"} for j in r["jobs"]]
        order = {s: i for i, s in enumerate(STEPS)}
        mine.sort(key=lambda st: order.get(run.step_of(str(st.get("job") or "")), 0), reverse=True)
        index = {}
        for st in mine:
            index.setdefault(st.get("job"), len(undo))
            undo.append(st)
        items = list(fold_part["items"])
        for it in r["items"]:
            job = it.pop("job", None)
            if job in index:
                it["step"] = index[job]
            items.append(it)
        if not items and not undo:
            continue
        rec = hr.new_record("organise", items, undo, step_undo_only=True)
        line = "Knowledge library migration: " + moved_summary(items)
        if r.get("errors"):
            line += f" ({len(r['errors'])} fold errors)"
        try:
            view = hr.record_run(owner, ACTION, rec, result=line)
            r["run_id"] = out[key] = str((view or {}).get("id") or "")
        except Exception:
            logger.warning("Migration: run for %s not recorded in Activity", key, exc_info=True)
    return out


def _cleanup_pages(run: _Run, state: Dict[str, Any]) -> None:
    """Items still on old category pages (a page write refused) -> atoms of their planned kind; the
    emptied pages -> trash (history keeps them)."""
    from src.memory.store import MEMORY_STORE_LOCK
    from src.vault import library, memories as vm
    plan = _decided(state)
    left: Dict[Optional[str], Dict[str, Dict[str, Any]]] = {}
    texts: Dict[str, str] = {}
    for page in _memory_pages():
        for it in page["items"]:
            texts[it["id"]] = it["text"]
            d = plan.get(it["id"]) or {}
            kind = d.get("to") if d.get("to") in ("rule", "target") else (d.get("kind") or "fact")
            subject = d.get("name") if d.get("to") == "entity" else (
                Path(library.user_rel(page["owner"])).stem if d.get("to") == "user" else d.get("subject"))
            over = {"kind": kind if kind in C.MEMORY_KINDS else "fact", "subject": subject}
            if d.get("scope") and d.get("scope") != "global":
                over["scope"] = d["scope"]
            left.setdefault(page["owner"], {})[it["id"]] = over
    for owner, changes in left.items():
        with MEMORY_STORE_LOCK, _actor(run, "cleanup"):
            moved = vm.move_to_facts(changes)
        for mid in moved:
            run.item(owner, "moved", texts.get(mid, mid), after=f"{vm.facts_rel()} ({changes[mid]['kind']})",
                     kind="memory")
    for page in _memory_pages():
        if page["items"]:
            continue
        with _actor(run, "cleanup"):
            _trash(page["owner"], page["rel"])


def _retire_profile_stores() -> None:
    """Old profile text gone once the run is done (copy in the state file and the backup), so it is never
    taken for old layout again."""
    try:
        Path(C.USER_PROFILES_FILE).unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Migration: %s not removed: %s", C.USER_PROFILES_FILE, exc)
    try:
        from src.settings import store as settings_store
        if "user_profile" in settings_store._read_saved():
            settings_store.save_settings(settings_store.load_settings())
    except Exception:
        logger.warning("Migration: retired user_profile setting not dropped", exc_info=True)


# ── entry points ──────────────────────────────────────────────────────────

async def apply(*, model_call=None, backup: bool = True,
                progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Backup, plan, migrate, first fold, Activity runs, one notification. Resumes an interrupted run; after a
    finished one it starts a new run only when ``scan`` finds the old layout again (a restored backup)."""
    from src.vault import store as vs
    say = progress or (lambda _t: None)
    with _LOCK:
        if _RUNNING["on"]:
            raise MigrationError("the migration is running")
        _RUNNING["on"] = True
    try:
        state = load_state()
        if not vs.enabled():
            raise MigrationError("the wiki is off")
        if state.get("status") == "done":
            if not await asyncio.to_thread(pending):
                return state
            state = {"plan": state.get("plan"),
                     "prev_setting": (state.get("profile_copy") or {}).get("setting") or ""}
        state["status"] = "running"
        state.setdefault("started", time.time())
        state.setdefault("steps", [])
        state.pop("error", None)
        _save_state(state)
        await asyncio.to_thread(vs.scan_all)
        found = await asyncio.to_thread(scan)
        if not pending(found) and not state.get("records"):
            state.update(status="done", finished=time.time(), counts={})
            _save_state(state)
            return state
        run = _Run(state)
        steps = state["steps"]
        owners = state.setdefault("owners", sorted({p["owner"] or "" for p in found["memory_pages"]}))

        async def step(name: str, fn, *args) -> None:
            if name in steps:
                return
            say(f"migration: {name}")
            res = fn(*args)
            if asyncio.iscoroutine(res):
                await res
            steps.append(name)
            _save_state(state)

        if backup:
            await step("backup", lambda: asyncio.to_thread(_step_backup, state))
        if "plan" not in steps:
            await plan(model_call=model_call, found=found, state=state)
            steps.append("plan")
            _save_state(state)
        await step("pages", lambda: asyncio.to_thread(_step_pages, run, found))
        await step("atoms", lambda: asyncio.to_thread(_step_atoms, run, state, found))
        await step("lines", lambda: asyncio.to_thread(_step_lines, run, state, found))
        if "lines" in steps and "cleanup" not in steps:
            await asyncio.to_thread(_cleanup_pages, run, state)
            steps.append("cleanup")
            _save_state(state)
        await step("entities", lambda: asyncio.to_thread(_step_entities, run, found))
        await step("skills", lambda: asyncio.to_thread(_step_skills, run, found))
        await step("uses", lambda: asyncio.to_thread(_step_uses, run))
        await step("fold", lambda: _step_fold(run, [o or None for o in owners], model_call))
        runs = await asyncio.to_thread(_record, run)
        left = await asyncio.to_thread(scan)
        state.update(status="done", finished=time.time(), runs=runs, skipped=keys(left))
        _save_state(state)
        await asyncio.to_thread(_retire_profile_stores)
        _notify(state)
        return state
    except Exception as exc:
        state = load_state() if "state" not in locals() else state
        state.update(status="failed", error=f"{type(exc).__name__}: {exc}"[:500])
        try:
            _save_state(state)
        except Exception:
            pass
        raise
    finally:
        _RUNNING["on"] = False


_PLURAL = {"memory": "memories", "entity": "entities"}


def moved_summary(items: List[Dict[str, Any]]) -> str:
    """'8 memories moved, 2 skills moved, 1 page created' from run items."""
    out: Dict[Tuple[str, str], int] = {}
    for it in items:
        key = (str(it.get("kind") or "item"), str(it.get("change") or "changed"))
        out[key] = out.get(key, 0) + 1
    parts = [f"{n} {kind if n == 1 else _PLURAL.get(kind, kind + 's')} {change}"
             for (kind, change), n in sorted(out.items(), key=lambda kv: (-kv[1], kv[0]))]
    return ", ".join(parts) or "nothing changed"


def _notify(state: Dict[str, Any]) -> None:
    try:
        from src.notify import notifications
        for key, rec in (state.get("records") or {}).items():
            if not (state.get("runs") or {}).get(key):
                continue
            items = list(rec.get("items") or []) + list((rec.get("fold") or {}).get("items") or [])
            notifications.spawn("system_status", "Knowledge library ready",
                                f"Moved into the library: {moved_summary(items)}. Each change has Undo in "
                                f"Running > Activity. Backup {state.get('backup') or '-'} (Settings > Data) "
                                f"is for going back to the previous app version.", owner=key or None)
    except Exception:
        logger.debug("migration notification not sent", exc_info=True)


def status() -> Dict[str, Any]:
    state = load_state()
    return {k: state.get(k) for k in ("status", "backup", "started", "finished", "steps", "counts", "runs", "error",
                                      "skipped")}


def prune_old_skills(now: Optional[float] = None) -> int:
    """Migrated ``SKILL.md`` folders (marked) and ``SKILLS_FILE_MIGRATED`` removed after
    ``VAULT_HISTORY_KEEP_DAYS`` (the per-change Undo window)."""
    import shutil
    now = time.time() if now is None else now
    keep = C.VAULT_HISTORY_KEEP_DAYS * 86400

    def old(p: Path) -> bool:
        try:
            return now - p.stat().st_mtime >= keep
        except OSError:
            return False
    n = 0
    moved = Path(C.SKILLS_FILE_MIGRATED)
    if moved.is_file() and old(moved):
        try:
            moved.unlink()
        except OSError as exc:
            logger.warning("Migration: %s not removed: %s", moved, exc)
    root = Path(C.SKILLS_DIR)
    if not root.is_dir():
        return 0
    base = root.resolve()
    for marker in list(root.rglob(C.KNOWLEDGE_MIGRATED_MARKER)):
        d = marker.parent
        try:
            if d.is_symlink() or not d.resolve().is_relative_to(base) or d.resolve() == base or not old(marker):
                continue
            if (d / "SKILL.md").is_file():
                shutil.rmtree(d)
                n += 1
        except OSError as exc:
            logger.warning("Migration: old skill folder %s not removed: %s", d, exc)
    return n


def _clean_marker() -> Dict[str, Any]:
    """What a "nothing pending" stamp vouches for: migration version, the finished run, and the files only the old
    layout writes (a restored backup changes one of them)."""
    def stat(path: str):
        try:
            st = os.stat(path)
            return [st.st_size, st.st_mtime_ns]
        except OSError:
            return None
    def memory_pages() -> List[List[str]]:
        from src.vault import store as vs
        out = []
        for owner, root in vs.known_owner_roots():
            folder = root / C.VAULT_MEMORY_FOLDER
            names = sorted(p.name for p in folder.glob("*.md")) if folder.is_dir() else []
            out.append([str(owner or ""), *names])
        return out
    state = load_state()
    return {"version": C.KNOWLEDGE_MIGRATION_VERSION, "status": state.get("status"),
            "finished": state.get("finished"),
            "files": [stat(C.SKILLS_FILE), stat(C.USER_PROFILES_FILE), stat(C.SKILLS_DIR)],
            "memory_pages": memory_pages()}


def clean_stamped() -> bool:
    """The last start found nothing pending and nothing it vouches for changed."""
    try:
        stamp = json.loads(Path(C.KNOWLEDGE_MIGRATION_CLEAN_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return stamp == _clean_marker() and stamp.get("status") == "done"


def _stamp_clean() -> None:
    from core.atomic_io import atomic_write_json
    marker = _clean_marker()
    if marker["status"] != "done":
        return
    try:
        Path(C.KNOWLEDGE_MIGRATION_CLEAN_FILE).parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(C.KNOWLEDGE_MIGRATION_CLEAN_FILE, marker)
    except OSError:
        logger.debug("knowledge migration stamp not written", exc_info=True)


async def startup_loop() -> None:
    """Each start: wait for the vault scan, then migrate when ``scan`` finds the old layout (first update, or a
    pre-migration backup restored); a missing model is retried later. A "nothing pending" stamp
    (KNOWLEDGE_MIGRATION_CLEAN_FILE) skips the scan (~1.7 s CPU per start on a big store)."""
    from src.vault import store as vs
    await asyncio.sleep(C.KNOWLEDGE_MIGRATION_START_DELAY_SECONDS)
    while True:
        try:
            if not vs.enabled():
                return
            stamp = False
            if not await asyncio.to_thread(clean_stamped):
                stamp = (await apply() or {}).get("status") == "done"
            await asyncio.to_thread(prune_old_skills)
            if stamp:
                await asyncio.to_thread(_stamp_clean)
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Knowledge library migration paused (retry in %ss): %s",
                           C.KNOWLEDGE_MIGRATION_RETRY_SECONDS, exc)
        await asyncio.sleep(C.KNOWLEDGE_MIGRATION_RETRY_SECONDS)
