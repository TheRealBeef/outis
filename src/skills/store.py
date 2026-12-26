"""Skills storage: ``Skills/<name>.md`` pages in each owner's vault (``src/vault/skill_pages.py``)."""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from core.path_confinement import confine

from .format import Skill, _now_iso, slugify


_CONTENT_FIELDS = ("description", "when_to_use", "procedure", "pitfalls", "verification",
                   "body_extra", "requires_toolsets", "requires_any_toolsets",
                   "fallback_for_toolsets", "platforms")

# Unused agent skills go stale; never auto-archived.
AGENT_SKILL_SOURCES = ("learned", "teacher-escalation")


def _created_epoch(created) -> Optional[float]:
    if not created:
        return None
    try:
        from datetime import datetime
        text = str(created).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        return dt.timestamp() if dt.tzinfo else dt.replace(tzinfo=None).timestamp()
    except (TypeError, ValueError):
        return None


def _apply_uses(rows: List[Dict]) -> None:
    """Counters from the one measure store (``knowledge_uses``, src/vault/uses.py): ``shown`` / ``uses``
    (turns that ran it), ``corrected`` (of those, turns the user then corrected), ``tokens`` (~per shown
    turn), ``last_used``,
    ``uses_since_patch``; then the stale flag."""
    from src.vault import uses as knowledge_uses
    usage = knowledge_uses.skill_usage()
    fixed: Dict[str, Dict[str, int]] = {}
    cost: Dict[str, Dict[str, int]] = {}
    for vault in {str(d.get("owner") or d.get("_vault") or "") for d in rows}:
        fixed[vault] = knowledge_uses.corrected(vault, "howto")
        cost[vault] = knowledge_uses.costs(vault, "howto")
    for d in rows:
        vault, name = str(d.get("owner") or d.get("_vault") or ""), str(d.get("name") or "")
        d["corrected"] = int((fixed.get(vault) or {}).get(name) or 0)
        d["tokens"] = int((cost.get(vault) or {}).get(name) or 0)
        u = (usage or {}).get((str(d.get("owner") or d.get("_vault") or ""), str(d.get("name") or ""))) or {}
        d["shown"] = int(u.get("shown") or 0)
        d["uses"] = int(u.get("used") or 0)
        d["last_used"] = u.get("last_used")
        try:
            since = float(d.get("last_patched_at") or 0)
        except (TypeError, ValueError):
            since = 0.0
        d["uses_since_patch"] = sum(1 for ts in u.get("used_ts") or () if ts > since)
        d["stale_days"] = stale_days(d)
        d["stale"] = d["stale_days"] is not None


def stale_days(skill: dict, now: Optional[float] = None) -> Optional[int]:
    """Days since agent skill last used (or created) if >= SKILL_STALE_DAYS, else None."""
    from src.constants import SKILL_STALE_DAYS
    if str(skill.get("source") or "") not in AGENT_SKILL_SOURCES:
        return None
    if skill.get("status") == "binned" or skill.get("pinned"):
        return None
    now = time.time() if now is None else now
    stamps = []
    for key in ("last_used", "last_patched_at"):
        try:
            if skill.get(key):
                stamps.append(float(skill.get(key)))
        except (TypeError, ValueError):
            pass
    since = max(stamps) if stamps else _created_epoch(skill.get("created"))
    if since is None:
        return None
    days = int((now - since) // 86400)
    return days if days >= SKILL_STALE_DAYS else None

logger = logging.getLogger(__name__)


# ── Similarity helpers ────────────────────────────────────────────────────

def _tokenize(text: str) -> set:
    return {w.strip('.,!?";:()[]') for w in (text or "").lower().split() if len(w) > 1}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _shipped_builtin_names() -> set:
    """Names of shipped built-ins (src/skills/builtin.py)."""
    try:
        from src.skills.builtin import _BUILTIN_ROOT
        if not _BUILTIN_ROOT.is_dir():
            return set()
        names = set()
        for path in _BUILTIN_ROOT.rglob("SKILL.md"):
            try:
                names.add(Skill.from_markdown(path.read_text(encoding="utf-8")).name)
            except Exception:
                continue
        return names
    except Exception:
        return set()


def known_names(sm, owner: Optional[str], *, exclude: str = "") -> List[str]:
    """Live skill names a skill writer sees (owner's + built-ins, binned left out)."""
    from src.constants import SKILL_KNOWN_NAMES_MAX
    try:
        rows = sm.load(owner=owner or None) if sm is not None else []
    except Exception:
        rows = []
    names = {str(s.get("name") or "") for s in rows if isinstance(s, dict) and s.get("status") != "binned"}
    names |= _shipped_builtin_names()
    names.discard("")
    names.discard(exclude)
    return sorted(names)[:SKILL_KNOWN_NAMES_MAX]


def is_trusted_builtin(skill) -> bool:
    """Shipped built-in is ownerless; user skill claiming ``source: builtin`` isn't trusted."""
    if isinstance(skill, dict):
        return skill.get("source") == "builtin" and not (skill.get("owner") or "")
    return getattr(skill, "source", None) == "builtin" and not (getattr(skill, "owner", None) or "")


def offered_before_audit(skill) -> bool:
    """Offered at once: published clean user skill, or agent skill past its quick check."""
    if not isinstance(skill, dict):
        return False
    from src.skills.quick_check import ready
    if ready(skill):
        return True
    if skill.get("status") != "published":
        return False
    if str(skill.get("source") or "").strip().lower() != "user":
        return False
    return skill.get("from_outside") is False or (
        skill.get("from_outside") is None and not _skill_from_outside(skill))


def _skill_from_outside(skill) -> bool:
    """src/skills/injection.skill_from_outside, late import (circular)."""
    from src.skills.injection import skill_from_outside
    return skill_from_outside(skill)


def _fp_of(sk: Skill) -> str:
    """Content fingerprint of a Skill (= skill_trust_fingerprint of its row)."""
    import hashlib
    payload = {k: getattr(sk, k, None) for k in _CONTENT_FIELDS}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _skills_folder() -> str:
    from src.constants import VAULT_SKILLS_FOLDER
    return VAULT_SKILLS_FOLDER


def _hash_bytes(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def _file_hash(path: str) -> Optional[str]:
    try:
        with open(path, "rb") as f:
            return _hash_bytes(f.read())
    except OSError:
        return None


def skill_trust_fingerprint(skill) -> str:
    """Hash of skill row text fields.

    Mark trusted holds only while text matches.
    """
    import hashlib
    payload = {k: (skill.get(k) if isinstance(skill, dict) else None)
               for k in _CONTENT_FIELDS}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def eligible_skills(skills: List[Dict], *, min_confidence: float = 0.0,
                    available_toolsets: Optional[Iterable[str]] = None,
                    platform: Optional[str] = None) -> List[Dict]:
    out = [
        s for s in skills or []
        if s.get("status") in ("published", "draft")
        and str(s.get("audit_verdict") or "").lower() not in {"needs_work", "fail", "skipped"}
    ]
    available = set(available_toolsets) if available_toolsets is not None else None
    if available is not None:
        out = [
            skill for skill in out
            if all(tool in available for tool in (skill.get("requires_toolsets") or []))
            and (not skill.get("requires_any_toolsets")
                 or any(tool in available for tool in skill["requires_any_toolsets"]))
            and not any(tool in available for tool in (skill.get("fallback_for_toolsets") or []))
        ]
    if platform:
        out = [skill for skill in out if not skill.get("platforms") or platform in skill.get("platforms", [])]
    if min_confidence > 0:
        def _passes(s):
            if is_trusted_builtin(s) or offered_before_audit(s):
                return True
            return (
                s.get("status") == "published"
                and str(s.get("audit_verdict") or "").lower() == "pass"
                and _to_float(s.get("confidence"), 0.0) >= min_confidence
            )
        out = [s for s in out if _passes(s)]
    return out


def _to_float(x, default: float = 0.0) -> float:
    """Float from hand-edited frontmatter, never raising."""
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _approval_policy(owner: Optional[str]) -> tuple[bool, float]:
    """User's auto skill-approval gate, without breaking retrieval."""
    try:
        from src.settings.routes.prefs import _load_for_user
        prefs = _load_for_user(owner) or {}
    except Exception:
        prefs = {}
    # Floor is the setting, never a pref.
    from src.settings.schema import read
    return bool(prefs.get("auto_approve_skills", True)), float(read("skill_autosave_min_confidence"))


# ── SkillsManager ─────────────────────────────────────────────────────────


_WRITE_GENERATION = [0]

_LOAD_CACHE: Dict[str, tuple] = {}


def bump_skills_generation() -> None:
    _WRITE_GENERATION[0] += 1
    from core import hooks
    hooks.run("live.publish", "", "skills")


class SkillsManager:
    """Read / write skill pages ``Skills/<name>.md`` (``src/vault/skill_pages.py``) and their usage store."""

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.skills_root = os.path.join(data_dir, "skills")
        self.usage_file = os.path.join(self.skills_root, "_usage.json")
        os.makedirs(self.skills_root, exist_ok=True)

    # ── Path helpers ──────────────────────────────────────────────────────────

    def _page_file(self, owner: Optional[str], name: str, *, create: bool = False) -> str:
        """``Skills/<name>.md`` in ``owner``'s vault."""
        from src.vault import skill_pages as pages
        return str(pages.page_path(owner or None, slugify(name, fallback="skill"), create=create))

    # ── usage file ────────────────────────────────────────────────────────────

    def _load_usage(self) -> Dict[str, Dict]:
        from core.json_store import read_json
        return read_json(self.usage_file, dict)

    def _save_usage(self, usage: Dict[str, Dict]) -> None:
        bump_skills_generation()
        ctx = getattr(self, "_ctx", None)
        if ctx:
            ctx["usage"] = usage
        from core.json_store import write_json
        write_json(self.usage_file, usage, indent=2)

    @staticmethod
    def _usage_key(name: str, owner: Optional[str] = None) -> str:
        return f"{owner}::{name}" if owner else name

    def _usage_entry(self, usage: Dict[str, Dict], name: str, owner: Optional[str] = None) -> Dict:
        key = self._usage_key(name, owner)
        entry = usage.get(key)
        if isinstance(entry, dict):
            return entry
        return {}

    def set_audit(self, name: str, verdict: str, by_teacher: bool = False,
                  worker_model: str = "", teacher_model: str = "",
                  owner: Optional[str] = None, saved_turns: Optional[int] = None,
                  saved_tool_calls: Optional[int] = None,
                  baseline_verdict: Optional[str] = None,
                  usefulness: Optional[float] = None,
                  audit_summary: Optional[str] = None) -> None:
        """Keyed by content fingerprint; holds only while the page text matches."""
        import time as _t
        audit_fp = self.content_fingerprint(name, owner)
        usage = self._load_usage()
        key = self._usage_key(name, owner)
        e = usage.setdefault(key, {})
        e["audit_verdict"] = verdict
        e["audit_fp"] = audit_fp
        e["audit_summary"] = str(audit_summary or "")[:2000]
        e["audit_version"] = 2
        e["audit_by_teacher"] = bool(by_teacher)
        if worker_model:
            e["audit_worker_model"] = worker_model
        if teacher_model:
            e["audit_teacher_model"] = teacher_model
        if saved_turns is not None:
            try:
                e["saved_turns"] = int(saved_turns)
            except (TypeError, ValueError):
                e.pop("saved_turns", None)
        if saved_tool_calls is not None:
            try:
                e["saved_tool_calls"] = int(saved_tool_calls)
            except (TypeError, ValueError):
                e.pop("saved_tool_calls", None)
        if baseline_verdict is not None:
            e["baseline_verdict"] = str(baseline_verdict or "unknown")
        if usefulness is not None:
            try:
                e["usefulness"] = float(usefulness)
            except (TypeError, ValueError):
                e.pop("usefulness", None)
        e["audited_at"] = _t.time()
        e["last_audit_at"] = e["audited_at"]
        self._save_usage(usage)

    _AUDIT_KEYS = ("audit_verdict", "audit_fp", "audit_summary", "audit_version", "audit_by_teacher",
                   "audit_worker_model", "audit_teacher_model", "audited_at",
                   "saved_turns", "saved_tool_calls", "baseline_verdict", "usefulness")
    CONTENT_FIELDS = _CONTENT_FIELDS

    def content_fingerprint(self, name: str, owner: Optional[str] = None) -> Optional[str]:
        """Hash of audited content fields; None if missing."""
        for path in self._iter_skill_files():
            sk = self._read_skill(path)
            if not sk or sk.name != name or (sk.owner or "") != (owner or ""):
                continue
            return _fp_of(sk)
        return None

    def clear_audit(self, name: str, owner: Optional[str] = None) -> None:
        usage = self._load_usage()
        entry = usage.get(self._usage_key(name, owner))
        if not isinstance(entry, dict):
            return
        changed = False
        for key in self._AUDIT_KEYS:
            if key in entry:
                entry.pop(key, None)
                changed = True
        if changed:
            self._save_usage(usage)

    def set_review(self, name: str, review: Dict, owner: Optional[str] = None) -> None:
        usage = self._load_usage()
        e = usage.setdefault(self._usage_key(name, owner), {})
        e["review"] = {"reviewed": str(review.get("reviewed") or ""), "every": str(review.get("every") or "")}
        self._save_usage(usage)

    def set_quick_check(self, name: str, fp: str, result: Dict, owner: Optional[str] = None) -> None:
        """Quick check (src/skills/quick_check.py) for the text with ``fp``."""
        usage = self._load_usage()
        e = usage.setdefault(self._usage_key(name, owner), {})
        e["quick_check"] = {"fp": fp, "kind": result.get("kind"), "sends_online": result.get("sends_online"),
                            "reason": str(result.get("reason") or "")[:200], "at": int(time.time()),
                            "v": result.get("v")}
        self._save_usage(usage)

    def set_necessity(self, name: str, necessary: bool,
                      redundant_with=None, reason: str = "",
                      owner: Optional[str] = None, kind: Optional[str] = None) -> None:
        """Record necessity judgment in usage file (``kind``: src/skills/quick_check.py KINDS)."""
        usage = self._load_usage()
        key = self._usage_key(name, owner)
        e = usage.setdefault(key, {})
        e["necessity"] = {
            "necessary": bool(necessary),
            "redundant_with": list(redundant_with or []),
            "reason": str(reason or ""),
        }
        if kind:
            e["necessity"]["kind"] = str(kind)
        self._save_usage(usage)

    # ── Disk scan ─────────────────────────────────────────────────────────────

    def _context(self) -> Dict:
        """Usage + per-page owner / id / hash / level / built-in mark, one pass."""
        from src.vault import skill_pages as pages
        from src.vault import trust as vault_trust
        info: Dict[str, Dict] = {}
        by_owner: Dict[Optional[str], Dict[str, tuple]] = {}
        for owner, path in pages.iter_pages():
            try:
                data = path.read_bytes()
            except OSError:
                continue
            text = data.decode("utf-8", errors="replace")
            by_owner.setdefault(owner, {})[str(path)] = (pages.page_id_of(text), _hash_bytes(data))
        for owner, items in by_owner.items():
            levels = pages.levels(owner, {pid: h for pid, h in items.values() if pid})
            state = pages.load_state(owner)
            for p, (pid, h) in items.items():
                level = levels.get(pid) if pid else None
                builtin = state.get(Path(p).stem) == h and level == vault_trust.APP
                info[p] = {"owner": owner, "page_id": pid, "hash": h, "level": level, "builtin": builtin}
        return {"usage": self._load_usage(), "info": info}

    def _iter_skill_files(self) -> Iterable[str]:
        ctx = self._context()
        self._ctx = ctx
        for path in list(ctx["info"]):
            self._ctx = ctx
            yield path

    def _page_meta(self, path: str) -> Optional[Dict]:
        ctx = getattr(self, "_ctx", None)
        meta = ctx["info"].get(path) if ctx else None
        if meta is None or not os.path.isfile(path) or _file_hash(path) != meta.get("hash"):
            ctx = self._ctx = self._context()
            meta = ctx["info"].get(path)
        return meta

    def _read_skill(self, path: str) -> Optional[Skill]:
        """Page -> Skill: owner from vault, state from usage store (fingerprint-checked)."""
        from src.vault import trust as vault_trust
        meta = self._page_meta(path)
        if meta is None:
            return None
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            sk = Skill.from_markdown(text, path=path)
        except Exception as e:
            logger.warning(f"Failed to parse {path}: {e}")
            return None
        stem = Path(path).stem
        sk.name = stem if slugify(stem) == stem else sk.name
        if meta["builtin"]:
            sk.owner, sk.source, sk.status, sk.confidence, sk.outside_content = None, "builtin", "published", 1.0, False
            return sk
        sk.owner = meta["owner"]
        entry = self._usage_entry(self._ctx["usage"], sk.name, sk.owner)
        st = entry.get("state") if isinstance(entry.get("state"), dict) else {}
        sk.status = str(st.get("status") or "draft")
        sk.confidence = _to_float(st.get("confidence"), 0.8)
        sk.source = str(st.get("source") or "user")
        if sk.source == "builtin":
            sk.source, sk.status = "user", ("binned" if sk.status == "binned" else "draft")
        sk.teacher_model = st.get("teacher_model") or None
        sk.outside_content = st.get("outside_content") if st.get("outside_content") in (True, False) else None
        if st.get("fp") and st["fp"] != _fp_of(sk) and sk.status == "published":
            sk.status = "draft"  # page changed outside the Skills API: never self-published
        level = meta.get("level")
        if level and not vault_trust.is_trusted(level):
            sk.outside_content = True
        return sk

    def _write_skill(self, sk: Skill) -> str:
        """Write page (pinned trust from writer) + state record."""
        from src.vault import skill_pages as pages
        from src.skills import history as skill_history
        owner = sk.owner or None
        path = sk.path if sk.path and os.path.isfile(sk.path) and (self._page_meta(sk.path) or {}).get(
            "owner", owner) == owner and Path(sk.path).stem == sk.name else None
        path = path or self._page_file(owner, sk.name, create=True)
        try:
            with open(path, encoding="utf-8") as f:
                old_text = f.read()
        except OSError:
            old_text = None
        page_id = (pages.page_id_of(old_text) if old_text else None) or pages.new_id()
        who = skill_history.current()
        builtin = is_trusted_builtin(sk)
        outside = sk.outside_content is True or bool(who.get("outside"))
        pages.write(owner, Path(path), sk.to_page(page_id), page_id, who=who,
                    trust=pages.trust_for(who, outside=outside, builtin=builtin))
        sk.path = path
        if not builtin:
            usage = self._load_usage()
            e = usage.setdefault(self._usage_key(sk.name, owner), {})
            e["state"] = {"status": sk.status or "draft", "confidence": round(_to_float(sk.confidence, 0.8), 3),
                          "source": sk.source or "learned", "teacher_model": sk.teacher_model,
                          "outside_content": sk.outside_content, "fp": _fp_of(sk)}
            self._save_usage(usage)
        bump_skills_generation()
        self._ctx = None
        return path

    def fix_owned_builtins(self) -> int:
        """Owned page whose record claims ``source: builtin`` -> user draft, verdict cleared.

        Built-ins are known by their installed app-level page, never a record; runs every startup.
        """
        usage = self._load_usage()
        fixed = []
        for key, e in usage.items():
            st = e.get("state") if isinstance(e, dict) else None
            if "::" in key and isinstance(st, dict) and st.get("source") == "builtin":
                st["source"] = "user"
                if st.get("status") != "binned":
                    st["status"] = "draft"
                for k in self._AUDIT_KEYS:
                    e.pop(k, None)
                fixed.append(key)
        if fixed:
            self._save_usage(usage)
            logger.warning("Skills: %d owned skill(s) claimed source 'builtin'; now user drafts", len(fixed))
        return len(fixed)

    def backfill_owner(self, primary_owner: str, valid_owners: Optional[set[str]] = None) -> int:
        """Move ownerless (``_default`` vault) skill pages to the primary owner, else UI looks empty."""
        from src.vault import skill_pages as pages
        primary_owner = (primary_owner or "").strip()
        if not primary_owner:
            return 0
        changed = 0
        for path in list(self._iter_skill_files()):
            meta = self._page_meta(path) or {}
            if meta.get("builtin") or meta.get("owner"):
                continue
            sk = self._read_skill(path)
            if not sk:
                continue
            dest = Path(self._page_file(primary_owner, sk.name, create=True))
            if dest.exists():
                logger.warning("Skill %s not moved to %s: a page of that name exists", sk.name, primary_owner)
                continue
            try:
                pages.move_owner(None, primary_owner, Path(path), dest)
            except Exception as e:
                logger.warning("Failed to backfill owner for skill %s: %s", sk.name, e)
                continue
            usage = self._load_usage()
            if sk.name in usage:
                usage[self._usage_key(sk.name, primary_owner)] = usage.pop(sk.name)
                self._save_usage(usage)
            self._ctx = None
            changed += 1
        return changed

    # ── Public API ────────────────────────────────────────────────────────────

    def _tree_signature(self) -> tuple:
        """Stat of every skill page / bundle file / built-in record."""
        from src.vault import skill_pages as pages
        return tuple(pages.signature())

    def load_all(self) -> List[Dict]:
        """Every skill as plain dict.

        module-level cache; returns deep copies.
        """
        rows = self._rows()
        out, seen = [], set()
        for d in rows:
            vault = d.pop("_vault", None)
            if d.get("source") == "builtin" and not d.get("owner"):
                if d["name"] in seen:
                    continue
                seen.add(d["name"])
            del vault
            out.append(d)
        return out

    def _rows(self) -> List[Dict]:
        """Every page row incl. ``_vault`` (the vault it lives in); deep copies."""
        import copy
        from src import constants
        root = os.path.abspath(self.skills_root) + "|" + str(constants.VAULT_DIR)
        key = (_WRITE_GENERATION[0], int(time.time() // 3600), self._tree_signature())
        cached = _LOAD_CACHE.get(root)
        if cached is None or cached[0] != key:
            cached = (key, self._load_all_uncached())
            _LOAD_CACHE[root] = cached
        rows = copy.deepcopy(cached[1])
        _apply_uses(rows)
        return rows

    def _load_all_uncached(self) -> List[Dict]:
        usage = self._load_usage()
        out: List[Dict] = []
        for path in self._iter_skill_files():
            sk = self._read_skill(path)
            if not sk:
                continue
            meta = self._page_meta(path) or {}
            d = sk.to_dict()
            d["_vault"] = meta.get("owner")
            d["page_id"] = meta.get("page_id")
            d["page"] = f"{_skills_folder()}/{Path(path).name}"
            u = self._usage_entry(usage, sk.name, sk.owner)
            fp_ok = u.get("audit_fp") == _fp_of(sk)
            audit_verdict = u.get("audit_verdict")
            try:
                audit_version = int(u.get("audit_version") or 0)
            except (TypeError, ValueError):
                audit_version = 0
            if audit_verdict == "inconclusive" and audit_version < 2:
                audit_verdict = None
            if not fp_ok:
                audit_verdict = None
            d["audit_verdict"] = audit_verdict
            d["audit_summary"] = u.get("audit_summary", "") if audit_verdict else ""
            d["audit_version"] = audit_version
            d["audit_by_teacher"] = bool(u.get("audit_by_teacher"))
            d["audit_worker_model"] = u.get("audit_worker_model")
            d["audit_teacher_model"] = u.get("audit_teacher_model")
            d["audited_at"] = u.get("audited_at") if audit_verdict else None
            d["saved_turns"] = u.get("saved_turns")
            d["saved_tool_calls"] = u.get("saved_tool_calls")
            d["baseline_verdict"] = u.get("baseline_verdict")
            d["usefulness"] = u.get("usefulness")
            d["necessity"] = u.get("necessity")
            qc = u.get("quick_check")
            d["quick_check"] = qc if isinstance(qc, dict) and qc.get("fp") == _fp_of(sk) else None
            d["pinned"] = bool(u.get("pinned"))
            d["review"] = u.get("review") if isinstance(u.get("review"), dict) else None
            d["archived_at"] = u.get("archived_at") if d.get("status") == "binned" else None
            routed = u.get("routed")
            d["routed"] = ({k: routed.get(k) for k in ("kind", "label")}
                           if d.get("status") == "binned" and isinstance(routed, dict) else None)
            d["patch_count"] = int(u.get("patch_count") or 0)
            d["last_patched_at"] = u.get("last_patched_at")
            d["last_audit_at"] = u.get("last_audit_at")
            trusted_fp = u.get("user_trusted_fp")
            if trusted_fp and u.get("user_trusted_refs") != self._refs_digest(path):
                trusted_fp = None
            d["user_trusted_fp"] = trusted_fp or None
            d["user_trusted_at"] = u.get("user_trusted_at") if trusted_fp else None
            try:
                d["from_outside"] = _skill_from_outside(d)
            except Exception:
                d["from_outside"] = True
            d["user_trusted"] = bool(trusted_fp) and not d["from_outside"]
            out.append(d)
        self._ctx = None
        return out

    def load(self, owner: Optional[str] = None) -> List[Dict]:
        if owner is None:
            return self.load_all()
        # SECURITY: strict owner filter; ownerless skills would leak.
        rows = self._rows()
        own = [s for s in rows if s.get("owner") == owner]
        builtins = [s for s in rows if s.get("source") == "builtin" and not s.get("owner")]
        mine = {s["name"] for s in builtins if s.get("_vault") == owner}
        seen: set = set()
        out = own
        for s in sorted(builtins, key=lambda r: r.get("_vault") != owner):
            if s["name"] in seen or (s["name"] in mine and s.get("_vault") != owner):
                continue
            seen.add(s["name"])
            out.append(s)
        for s in out:
            s.pop("_vault", None)
        return out

    # ── CRUD ──────────────────────────────────────────────────────────────────

    def add_skill(
        self,
        title: str = "",
        problem: str = "",
        solution: str = "",
        steps: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        source: str = "learned",
        teacher_model: Optional[str] = None,
        confidence: float = 0.8,
        session_id: Optional[str] = None,
        owner: Optional[str] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        category: str = "general",
        when_to_use: Optional[str] = None,
        procedure: Optional[List[str]] = None,
        pitfalls: Optional[List[str]] = None,
        verification: Optional[List[str]] = None,
        platforms: Optional[List[str]] = None,
        requires_toolsets: Optional[List[str]] = None,
        fallback_for_toolsets: Optional[List[str]] = None,
        requires_any_toolsets: Optional[List[str]] = None,
        status: str = "draft",
        version: str = "1.0.0",
        outside_content: Optional[bool] = None,
    ) -> Dict:
        nm = slugify(name or title or description or "skill")

        # LLM-authored near-duplicates skipped; user-authored never.
        _all = self.load_all()
        _dedup_pool = _all if owner is None else [s for s in _all if s.get("owner") == owner]
        if source != "user":
            cand = _tokenize(" ".join([
                nm, (description or title or ""),
                (when_to_use if when_to_use is not None else (problem or "")),
                " ".join(procedure if procedure is not None else (steps or [])),
            ]))
            if cand:
                for s in _dedup_pool:
                    ex = _tokenize(" ".join([
                        s.get("name", ""), s.get("description", ""),
                        s.get("when_to_use", ""),
                        " ".join(s.get("procedure", []) or []),
                    ]))
                    if _jaccard(cand, ex) >= 0.82:
                        return {**s, "_deduped": True, "_duplicate_of": s.get("name")}

        # don't clobber same-name skill
        existing = {s["name"] for s in _all
                    if (s.get("owner") or None) == (owner or None) or s.get("source") == "builtin"}
        existing |= _shipped_builtin_names()
        base = nm
        i = 2
        while nm in existing:
            nm = f"{base}-{i}"
            i += 1

        sk = Skill(
            name=nm,
            description=(description or title or "").strip(),
            version=version,
            category=category or "general",
            tags=list(tags or []),
            platforms=list(platforms or []),
            requires_toolsets=list(requires_toolsets or []),
            fallback_for_toolsets=list(fallback_for_toolsets or []),
            requires_any_toolsets=list(requires_any_toolsets or []),
            status=status or "draft",
            confidence=float(confidence),
            source=source,
            teacher_model=teacher_model,
            owner=owner,
            when_to_use=(when_to_use if when_to_use is not None else (problem or "")),
            procedure=list(procedure if procedure is not None else (steps or [])),
            pitfalls=list(pitfalls or []),
            verification=list(verification or []),
            body_extra=(solution if solution and not procedure else ""),
            outside_content=outside_content,
            created=_now_iso(),
        )
        self._write_skill(sk)
        self._record_version(sk, None, op="create")

        return sk.to_dict()

    def _record_version(self, sk: Skill, old_text: Optional[str], *, op: str = "edit",
                        outside: bool = False) -> None:
        """The page write is the version (vault history); mark it with the skill's author / op."""
        if not sk.owner or is_trusted_builtin(sk):
            return  # built-ins never patched
        try:
            from src.skills import history as skill_history
            with open(sk.path or self._page_file(sk.owner, sk.name), encoding="utf-8") as f:
                text = f.read()
            skill_history.record(sk.owner, sk.name, text, old_text=old_text, op=op,
                                 outside=outside or sk.outside_content is True)
        except Exception as exc:
            logger.warning("Skill history: %s not recorded: %s", sk.name, exc)

    def _bump_patch(self, name: str, owner: Optional[str]) -> None:
        key = self._usage_key(name, owner)
        usage = self._load_usage()
        e = usage.setdefault(key, {})
        e["patch_count"] = int(e.get("patch_count") or 0) + 1
        e["last_patched_at"] = int(time.time())
        self._save_usage(usage)

    def mark_outside_content(self, skill_id: str, owner: Optional[str] = None) -> bool:
        """Skill text now holds outside content. Sticky."""
        for path in self._iter_skill_files():
            sk = self._read_skill(path)
            if not sk or sk.name != skill_id or (sk.owner or "") != (owner or ""):
                continue
            if sk.outside_content is not True:
                sk.outside_content = True
                from src.skills import history as skill_history
                with skill_history.actor(skill_history.current().get("author") or "agent", outside=True):
                    self._write_skill(sk)
            from src.vault import skill_pages as pages
            pages.mark_untrusted(owner, Path(path))
            from src.skills import history as skill_history
            skill_history.mark_outside(owner, skill_id)
            self.clear_user_trust(skill_id, owner)
            return True
        return False

    def import_bundle_from_files(
        self,
        files: Dict[str, str],
        *,
        owner: Optional[str] = None,
        source_url: str = "",
        category: str = "imported",
    ) -> Dict:
        """Install fetched bundle (relative path -> text): page ``Skills/<name>.md`` + bundle dir."""
        from .importer import SkillImportError, pick_skill_md, _safe_relpath
        from core.atomic_io import atomic_write_text
        from src.vault import skill_pages as pages

        if not files:
            raise SkillImportError("empty bundle")
        _rel, skill_md = pick_skill_md(files)
        sk = Skill.from_markdown(skill_md)
        nm = slugify(sk.name or _rel.split("/")[-2] or "skill")
        cat = slugify(category or sk.category or "imported", fallback="imported")

        existing = {s["name"] for s in self.load_all()
                    if (s.get("owner") or None) == (owner or None) or s.get("source") == "builtin"}
        existing |= _shipped_builtin_names()
        base = nm
        i = 2
        while nm in existing or os.path.exists(self._page_file(owner, nm)):
            nm = f"{base}-{i}"
            i += 1

        page = self._page_file(owner, nm, create=True)
        skill_dir = str(pages.bundle_dir(page))
        for rel, content in files.items():
            if rel == _rel:
                continue
            safe = _safe_relpath(rel)
            dest = os.path.join(skill_dir, safe)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            atomic_write_text(dest, content)

        sk.name = nm
        sk.category = cat
        sk.owner = owner
        sk.source = "imported"
        sk.status = "draft"
        sk.outside_content = True
        sk.path = None
        if source_url:
            extra = (sk.body_extra or "").strip()
            note = f"Imported from {source_url}"
            sk.body_extra = f"{extra}\n\n{note}".strip() if extra else note
        from src.skills import history as skill_history
        with skill_history.actor("import", op="import", outside=True,
                                 reason=f"from {source_url}" if source_url else "uploaded bundle"):
            self._write_skill(sk)
            self._record_version(sk, None, op="import", outside=True)
        return sk.to_dict()

    def update_skill(self, skill_id: str, updates: Dict, owner: Optional[str] = None, *,
                     _outside: object = ...) -> bool:
        """Update skill by slug; rename moves file on disk.

        Owner-scoped: ``owner=None`` matches ownerless only; ``updates["owner"]`` ignored. ``_outside``
        (restore only) sets ``outside_content``.
        """
        for path in self._iter_skill_files():
            sk = self._read_skill(path)
            if not sk or sk.name != skill_id:
                continue
            if (sk.owner or "") != (owner or ""):
                continue
            if is_trusted_builtin(sk):
                return False

            before = {k: getattr(sk, k, None) for k in self.CONTENT_FIELDS}
            before_tags = list(sk.tags or [])
            try:
                with open(path, encoding="utf-8") as f:
                    old_text = f.read()
            except OSError:
                old_text = None
            if _outside is not ...:
                sk.outside_content = _outside if _outside in (True, False) else None

            scalar_keys = (
                "description", "version", "category", "status", "confidence",
                "source", "teacher_model", "when_to_use",
                "body_extra",
            )
            for k in scalar_keys:
                if k in updates:
                    setattr(sk, k, updates[k])
            list_keys = ("tags", "procedure", "pitfalls", "verification",
                         "platforms", "requires_toolsets", "requires_any_toolsets",
                         "fallback_for_toolsets")
            for k in list_keys:
                if k in updates:
                    setattr(sk, k, list(updates[k] or []))

            if "title" in updates and "description" not in updates:
                sk.description = updates["title"]
            if "problem" in updates and "when_to_use" not in updates:
                sk.when_to_use = updates["problem"]
            if "solution" in updates and "body_extra" not in updates and not sk.procedure:
                sk.body_extra = updates["solution"]
            if "steps" in updates and "procedure" not in updates:
                sk.procedure = list(updates["steps"] or [])

            new_name = slugify(updates.get("name") or sk.name)
            if new_name != sk.name:
                sk.name = new_name

            new_path = self._page_file(sk.owner, sk.name)
            if new_path != path:
                if os.path.exists(new_path):
                    logger.warning(f"Skill rename target exists: {new_path}")
                    return False
                from src.vault import skill_pages as pages
                pages.move(sk.owner, Path(path), Path(new_path))
                sk.path = new_path
                self._ctx = None
                usage = self._load_usage()
                old_usage_key = self._usage_key(skill_id, sk.owner)
                if old_usage_key in usage:
                    usage[self._usage_key(sk.name, sk.owner)] = usage.pop(old_usage_key)
                    self._save_usage(usage)
                if sk.name != skill_id:
                    from src.vault import uses as knowledge_uses
                    knowledge_uses.rename_skill(sk.owner or "", skill_id, sk.name)
                if sk.name != skill_id and sk.owner:
                    try:
                        from src.skills import history as skill_history
                        skill_history.rename(sk.owner, skill_id, sk.name)
                    except Exception:
                        logger.warning("Skill history of %s not renamed", skill_id, exc_info=True)
            self._write_skill(sk)
            content_changed = any(getattr(sk, k, None) != v for k, v in before.items())
            if content_changed:
                self.clear_audit(sk.name, sk.owner)
                self.clear_user_trust(sk.name, sk.owner)
            if sk.name != skill_id and not content_changed:
                self._record_version(sk, old_text, op="rename")
            if content_changed or list(sk.tags or []) != before_tags:
                self._record_version(sk, old_text, op="edit")
                if sk.owner and not is_trusted_builtin(sk):
                    self._bump_patch(sk.name, sk.owner)
            return True
        return False

    def restore_version(self, name: str, v: int, owner: Optional[str] = None, *,
                        base_key: Optional[str] = None, op: str = "restore") -> Dict:
        from src.skills import history as sh
        cur = self._owned_skill(name, owner)
        if not cur:
            raise sh.HistoryError("Skill not found.")
        if is_trusted_builtin(cur):
            raise sh.HistoryError("Built-in skills have no history.")
        ver = sh.version(owner, name, v)
        cur_key = sh.content_key(cur)
        if base_key and base_key != cur_key:
            raise sh.HistoryConflict("The skill changed since you opened its history; reload and try again.")
        if ver["ckey"] == cur_key:
            raise sh.HistoryError("That version is the skill's current text.")
        undo_v = sh.latest_with_key(owner, name, cur_key)
        old = Skill.from_markdown(ver["text"])
        cur_raw_outside = cur.get("outside_content") is True
        retrust = bool(ver["user_trusted"]) and ver["fp"] == skill_trust_fingerprint(old.to_dict())
        raw_flag: Optional[bool]
        if ver["outside"] or old.outside_content is True or cur_raw_outside or cur.get("from_outside"):
            outside_flag = raw_flag = True
        elif retrust:
            outside_flag = False
            raw_flag = old.outside_content if old.outside_content in (True, False) else None
        else:
            outside_flag = raw_flag = False
        updates = {k: getattr(old, k) for k in sh.HISTORY_FIELDS}
        updates["version"] = old.version
        who = sh.current()
        author = who.get("author") if who.get("author") in sh.AUTHORS else "user"
        with sh.actor(author, op=op, job=who.get("job"), reason=f"{op} to version {int(v)}",
                      outside=outside_flag):
            if not self.update_skill(name, updates, owner=owner, _outside=raw_flag):
                raise sh.HistoryError("The skill could not be restored.")
        if retrust:
            row = self._owned_skill(name, owner) or {}
            if self._refs_digest(row.get("path")) == ver.get("trusted_refs"):
                self.set_user_trusted(name, True, owner=owner)
        after = self._owned_skill(name, owner) or {}
        return {"name": name, "restored": int(v), "undo_v": undo_v, "ckey": sh.content_key(after),
                "from_outside": bool(after.get("from_outside")), "user_trusted": bool(after.get("user_trusted"))}

    def undo_job(self, name: str, job: str, owner: Optional[str] = None) -> Dict:
        """Revert ``name`` to text before ``job``; refused if changed since."""
        from src.skills import history as sh
        item = next((c for c in sh.job_changes(owner, job) if c["name"] == name), None)
        if item is None:
            raise sh.HistoryError("This run did not change that skill.")
        if not item.get("before_v"):
            raise sh.HistoryError("No earlier version to go back to.")
        cur = self._owned_skill(name, owner)
        if not cur:
            raise sh.HistoryError("Skill not found.")
        if sh.content_key(cur) != item["last_ckey"]:
            raise sh.HistoryConflict("Changed again after this run; open its History to pick a version.")
        return self.restore_version(name, item["before_v"], owner=owner, op="undo")

    def delete_skill(self, skill_id: str, owner: Optional[str] = None) -> bool:
        for path in self._iter_skill_files():
            sk = self._read_skill(path)
            if not sk or sk.name != skill_id:
                continue
            if (sk.owner or "") != (owner or ""):
                continue
            if is_trusted_builtin(sk) and (self._page_meta(path) or {}).get("owner") != (owner or None):
                continue
            from src.vault import skill_pages as pages
            try:
                pages.remove(sk.owner if not is_trusted_builtin(sk) else owner, Path(path))
            except Exception as e:
                logger.warning(f"Failed to remove skill page {path}: {e}")
                return False
            self._ctx = None
            bump_skills_generation()
            usage = self._load_usage()
            usage_key = self._usage_key(skill_id, sk.owner)
            if usage_key in usage:
                del usage[usage_key]
                self._save_usage(usage)
            if sk.owner:
                try:
                    from src.skills import history as skill_history
                    skill_history.purge_skill(sk.owner, skill_id)
                except Exception:
                    logger.warning("Skill history of %s not removed", skill_id, exc_info=True)
            return True
        return False

    def _usage_row(self, usage: Dict[str, Dict], name: str, owner: Optional[str]) -> Dict:
        return usage.setdefault(self._usage_key(name, owner), {})

    def orphan_pages(self, owner: Optional[str]) -> Dict[str, Path]:
        """``Skills/*.md`` pages of ``owner``'s vault no skill reads from -> {stem: path}: unreadable, or a second page
        resolving to a name another page holds (the one named after it wins)."""
        from src.vault import skill_pages as pages
        self._ctx = None
        out: Dict[str, Path] = {}
        by_name: Dict[str, List[Path]] = {}
        for page_owner, path in pages.iter_pages():
            if (page_owner or None) != (owner or None):
                continue
            sk = self._read_skill(str(path))
            if sk is None:
                out[path.stem] = path
            else:
                by_name.setdefault(sk.name, []).append(path)
        for name, paths in by_name.items():
            keep = next((p for p in paths if p.stem == name), paths[0])
            out.update({p.stem: p for p in paths if p != keep})
        return out

    def trash_orphan_page(self, name: str, owner: Optional[str]) -> bool:
        """An orphan ``Skills/`` page (no skill reads from it) -> wiki Trash (restorable)."""
        from src.vault import skill_pages as pages
        path = self.orphan_pages(owner).get(name)
        if path is None:
            return False
        pages.trash_page(owner, path)
        self._ctx = None
        bump_skills_generation()
        return True

    def _owned_skill(self, name: str, owner: Optional[str]) -> Optional[Dict]:
        for s in self.load_all():
            if s.get("name") == name and (s.get("owner") or "") == (owner or ""):
                return s
        return None

    def set_pinned(self, name: str, pinned: bool, owner: Optional[str] = None) -> bool:
        if not self._owned_skill(name, owner):
            return False
        usage = self._load_usage()
        entry = self._usage_row(usage, name, owner)
        if pinned:
            entry["pinned"] = True
        else:
            entry.pop("pinned", None)
        self._save_usage(usage)
        return True

    _TRUST_KEYS = ("user_trusted_at", "user_trusted_fp", "user_trusted_refs")

    @staticmethod
    def bundle_files(skill_path: Optional[str]) -> List[tuple]:
        """Sorted ``(relative path, bytes or None)`` of the page's bundle dir ``Skills/<name>/``."""
        from src.vault import skill_pages as pages
        out: List[tuple] = []
        if not skill_path:
            return out
        root = str(pages.bundle_dir(skill_path))
        if not os.path.isdir(root):
            return out
        for base, _dirs, files in sorted(os.walk(root, followlinks=False)):
            for fn in sorted(files):
                full = os.path.join(base, fn)
                if full == skill_path:
                    continue
                try:
                    with open(full, "rb") as f:
                        data = f.read()
                except OSError:
                    data = None
                out.append((os.path.relpath(full, root), data))
        return out

    @staticmethod
    def _refs_digest(skill_path: Optional[str]) -> str:
        """Hash of every bundle file."""
        import hashlib
        h = hashlib.sha256()
        for rel, data in SkillsManager.bundle_files(skill_path):
            h.update(rel.encode("utf-8", "replace") + b"\0")
            h.update(b"<unreadable>" if data is None else data)
            h.update(b"\0")
        return h.hexdigest()

    def trust_key(self, skill: Dict) -> str:
        """Hash of what trust mark covers (text + bundle files)."""
        import hashlib
        return hashlib.sha256((skill_trust_fingerprint(skill) + ":"
                               + self._refs_digest(skill.get("path"))).encode()).hexdigest()

    def set_user_trusted(self, name: str, trusted: bool, owner: Optional[str] = None, *,
                         expect: Optional[tuple] = None) -> Optional[Dict]:
        """Set or clear owner's trust mark. Returns row after, None if no such skill.

        ``expect``: mark only while skill matches what user reviewed.
        """
        skill = self._owned_skill(name, owner)
        if not skill:
            return None
        usage = self._load_usage()
        entry = self._usage_row(usage, name, owner)
        fp = skill_trust_fingerprint(skill)
        refs = self._refs_digest(skill.get("path"))
        if trusted and expect is not None and tuple(expect) != (fp, refs):
            return None
        if trusted:
            entry["user_trusted_at"] = int(time.time())
            entry["user_trusted_fp"] = fp
            entry["user_trusted_refs"] = refs
        else:
            for key in self._TRUST_KEYS:
                entry.pop(key, None)
        self._save_usage(usage)
        from src.skills import history as skill_history
        skill_history.set_trusted(owner, name, fp if trusted else None, refs, trusted)
        return self._owned_skill(name, owner)

    def clear_user_trust(self, name: str, owner: Optional[str] = None) -> None:
        usage = self._load_usage()
        entry = usage.get(self._usage_key(name, owner))
        if isinstance(entry, dict) and any(k in entry for k in self._TRUST_KEYS):
            for key in self._TRUST_KEYS:
                entry.pop(key, None)
            self._save_usage(usage)

    def archive_skill(self, name: str, owner: Optional[str] = None) -> bool:
        skill = self._owned_skill(name, owner)
        if not skill:
            return False
        if skill.get("status") == "binned":
            return True
        if not self.update_skill(name, {"status": "binned"}, owner=owner):
            return False
        usage = self._load_usage()
        entry = self._usage_row(usage, name, owner)
        entry["archived_at"] = int(time.time())
        entry.pop("pinned", None)
        self._save_usage(usage)
        return True

    def set_routed(self, name: str, info: Dict, owner: Optional[str] = None) -> None:
        """Binned by the skill check into a rule / wiki page; ``info["undo"]`` = run undo steps."""
        usage = self._load_usage()
        self._usage_row(usage, name, owner)["routed"] = info
        self._save_usage(usage)

    def restore_skill(self, name: str, owner: Optional[str] = None) -> bool:
        """Binned -> draft; a skill check's rule / wiki page goes again (changed since = kept)."""
        skill = self._owned_skill(name, owner)
        if not skill:
            return False
        if skill.get("status") != "binned":
            return True
        if not self.update_skill(name, {"status": "draft"}, owner=owner):
            return False
        usage = self._load_usage()
        row = self._usage_row(usage, name, owner)
        row.pop("archived_at", None)
        routed = row.pop("routed", None)
        self._save_usage(usage)
        self.clear_audit(name, owner)
        if isinstance(routed, dict) and routed.get("undo"):
            from src.data import housekeeping_runs as hr
            for step in reversed(routed["undo"]):
                got = hr._apply_step(owner, step)
                if got.get("conflicts"):
                    logger.info("Skill %s restored; its %s was changed since and stays", name, routed.get("kind"))
        return True

    # ── Single-skill read ─────────────────────────────────────────────────────

    @staticmethod
    def _name_matches(sk: Skill, name: str, qualified: Optional[str]) -> bool:
        """Match by name or ``<category>/<name>``."""
        if sk.name == name:
            return True
        return bool(qualified) and f"{sk.category}/{sk.name}" == qualified

    @staticmethod
    def _qualified(name: str) -> Optional[str]:
        if not isinstance(name, str) or "/" not in name:
            return None
        return name

    def _find_path(self, name: str, owner: Optional[str]) -> Optional[str]:
        """Page path of ``name`` visible to ``owner``: own page, else the owner's built-in copy, else any."""
        qualified = self._qualified(name)
        fallback = None
        for path in self._iter_skill_files():
            sk = self._read_skill(path)
            if not sk or not self._name_matches(sk, name, qualified):
                continue
            if (sk.owner or "") == (owner or "") and not is_trusted_builtin(sk):
                return path
            if is_trusted_builtin(sk):
                if (self._page_meta(path) or {}).get("owner") == (owner or None):
                    return path
                fallback = fallback or path
        return fallback

    def read_skill_md(self, name: str, owner: Optional[str] = None) -> Optional[str]:
        """The skill page text (run block + body)."""
        path = self._find_path(name, owner)
        if not path:
            return None
        try:
            with open(path, encoding="utf-8") as f:
                return f.read()
        except Exception:
            return None

    def read_skill_reference(self, name: str, ref_path: str, owner: Optional[str] = None) -> Optional[str]:
        """Read bundle file (``Skills/<name>/references/...``). Refuses traversal."""
        from src.vault import skill_pages as pages
        path = self._find_path(name, owner)
        if not path:
            return None
        # allow_root=False refuses bundle dir; realpath both sides
        try:
            target = confine(str(pages.bundle_dir(path)), ref_path, allow_root=False)
        except (ValueError, OSError):
            return None
        if not os.path.isfile(target):
            return None
        try:
            with open(target, encoding="utf-8") as f:
                return f.read()
        except Exception:
            return None

    # ── Index ─────────────────────────────────────────────────────────────────

    def index_for(
        self,
        owner: Optional[str] = None,
        *,
        active_toolsets: Optional[List[str]] = None,
        platform: Optional[str] = None,
    ) -> List[Dict]:
        """``[{name, description, category, status}]`` the agent sees in system prompt."""
        auto_approve, min_confidence = _approval_policy(owner)
        out = []
        for s in self.load(owner=owner):
            status = s.get("status")
            if status not in ("published", None):
                if status == "draft" and s.get("source") == "teacher-escalation":
                    pass
                elif status == "draft" and auto_approve and offered_before_audit(s):
                    pass
                else:
                    continue
            audit_verdict = str(s.get("audit_verdict") or "").lower()
            if audit_verdict in {"needs_work", "fail"}:
                continue
            if not is_trusted_builtin(s) and auto_approve and not offered_before_audit(s):
                if status != "published" or audit_verdict != "pass":
                    continue
                if _to_float(s.get("confidence"), 0.0) < min_confidence:
                    continue
            necessity = s.get("necessity") or {}
            if isinstance(necessity, dict) and necessity.get("necessary") is False:
                continue
            if platform and s.get("platforms") and platform not in s["platforms"]:
                continue
            req = s.get("requires_toolsets") or []
            if req and active_toolsets is not None and not all(t in active_toolsets for t in req):
                continue
            req_any = s.get("requires_any_toolsets") or []
            if req_any and active_toolsets is not None and not any(t in active_toolsets for t in req_any):
                continue
            fb = s.get("fallback_for_toolsets") or []
            if fb and active_toolsets and any(t in active_toolsets for t in fb):
                continue
            out.append({
                "name": s["name"],
                "description": s.get("description") or s.get("title", ""),
                "category": s.get("category", "general"),
                "status": status or "published",
                "builtin": is_trusted_builtin(s),
                "from_outside": _skill_from_outside(s),
            })
        out.sort(key=lambda x: (x["category"], x["name"]))
        return out

    # ── Relevance search ──────────────────────────────────────────────────────

    def get_relevant_skills(
        self,
        query: str,
        skills: Optional[List[Dict]] = None,
        threshold: float = 0.3,
        max_items: int = 5,
        min_confidence: float = 0.0,
        available_toolsets: Optional[Iterable[str]] = None,
        platform: Optional[str] = None,
        scores: Optional[Dict[str, Dict]] = None,
    ) -> List[Dict]:
        """``scores`` filled per eligible skill (editor "try a query")."""
        if skills is None:
            skills = self.load_all()
        if not skills or not query.strip():
            return []
        skills = eligible_skills(skills, min_confidence=min_confidence, available_toolsets=available_toolsets,
                                 platform=platform)
        if not skills:
            return []

        query_tokens = _tokenize(query)
        semantic_scores: Dict[int, float] = {}
        from src.settings.specs import read as _read_setting
        semantic_enabled = _read_setting("skill_semantic_retrieval")
        if semantic_enabled:
            try:
                from src.skills.index import semantic_skill_scores

                semantic_scores = semantic_skill_scores(query, skills)
            except Exception as exc:
                logger.debug("Semantic skill retrieval unavailable: %s", exc)
        semantic_threshold = _read_setting("skill_semantic_threshold")

        scored = []
        for position, sk in enumerate(skills):
            text = " ".join([
                sk.get("name", ""),
                sk.get("description", ""),
                sk.get("when_to_use", ""),
                " ".join(sk.get("tags", []) or []),
                " ".join(sk.get("procedure", []) or []),
            ])
            lexical_score = _jaccard(query_tokens, _tokenize(text))
            for tag in sk.get("tags", []) or []:
                tag_tokens = _tokenize(tag)
                if tag_tokens and tag_tokens <= query_tokens:
                    lexical_score = max(lexical_score, 0.3) * 1.3
            if query.lower() in (sk.get("description") or "").lower():
                lexical_score = max(lexical_score, 0.6)
            semantic_score = semantic_scores.get(position, -1.0)
            matched = not (lexical_score < threshold and semantic_score < semantic_threshold)
            if scores is not None:
                scores[sk.get("name", "")] = {
                    "lexical": round(lexical_score, 3),
                    "semantic": round(semantic_score, 3),
                    "lexical_threshold": threshold,
                    "semantic_threshold": semantic_threshold,
                    "matched": matched,
                }
            if not matched:
                continue
            score = max(lexical_score, semantic_score)
            score *= 1.0 + _to_float(sk.get("confidence"), 0.5) * 0.1
            if sk.get("uses", 0) > 0:
                score *= 1.05
            scored.append((score, sk))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [sk for _, sk in scored[:max_items]]


# ── skills used per turn ──────────────────────────────────────────────────

def record_used_in_turn(names, via: str, *, owner: Optional[str] = None,
                        session_id: Optional[str] = None, turn_id: Optional[str] = None) -> int:
    """Record skill ``names`` used this turn via ``via``. Never raises; returns count."""
    try:
        from src.tools.runtime.authority import active_request_authority
        auth = active_request_authority()
        session_id = session_id or (getattr(auth, "session_id", None) if auth is not None else None)
        turn_id = turn_id or (getattr(auth, "request_id", None) if auth is not None else None)
        if owner is None and auth is not None:
            owner = getattr(auth, "owner", None)
        if isinstance(names, str):
            names = [names]
        from src.vault import uses as knowledge_uses
        return knowledge_uses.on_skills(list(names or []), via, owner=owner, session=session_id, turn=turn_id)
    except Exception:
        logger.debug("record_used_in_turn failed", exc_info=True)
        return 0
