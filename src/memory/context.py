"""How saved memories reach model.

Profile snapshot (early, per session) + retrieved memories (late, per turn); prefix stays byte-identical for KV cache.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import time
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)


# Atom kinds: fact, pref (a default), rule (a must), target (an aim). People / orgs = entities; procedures =
# how-to pages / skills.
from src.constants import MEMORY_KINDS, MEMORY_OPERATOR_KINDS  # noqa: E402

KIND_HELP = {"fact": "a one-line fact, folded later into the page it belongs on",
             "rule": "a standing order the user gave, one directive line (\"Never email clients after 6pm\")",
             "pref": "how the user likes things done, a default the task may override (\"Use metric units\")",
             "target": "an aim of the user's or a project's (not Goal mode)"}


def is_operator(memory: Dict[str, Any]) -> bool:
    """Rule or preference: always on from its page, never recalled."""
    return kind_of(memory) in MEMORY_OPERATOR_KINDS


def clean_kind(value: Any) -> Optional[str]:
    """``value`` when it is an atom kind (exact, any case), else None."""
    text = str(value or "").strip().lower()
    return text if text in MEMORY_KINDS else None


def kind_of(memory: Dict[str, Any]) -> str:
    """Atom kind (``fact`` when unset)."""
    return clean_kind((memory or {}).get("kind")) or "fact"


_CHAT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")


def clean_scope(value: Any) -> Optional[str]:
    """``global`` / ``project:<pj-id>`` / ``chat:<sid>`` (chat-only target); None when malformed. Empty =
    global."""
    text = str(value or "").strip()
    if not text or text.lower() == "global":
        return "global"
    if text.lower().startswith("project:"):
        pid = text.split(":", 1)[1].strip()
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", pid):
            return f"project:{pid}"
    if text.lower().startswith("chat:"):
        sid = text.split(":", 1)[1].strip()
        if _CHAT_ID.fullmatch(sid):
            return f"chat:{sid}"
    return None


def resolve_scope(value: Any, session_id: Optional[str]) -> Any:
    """The word ``chat`` (tool / extractor / UI field) -> ``chat:<this chat>``; ValueError without a chat. Anything
    else unchanged."""
    if str(value or "").strip().lower() != "chat":
        return value
    if not str(session_id or "").strip():
        raise ValueError("scope chat needs a chat (this chat's targets only)")
    return f"chat:{str(session_id).strip()}"


def scope_chat(memory: Dict[str, Any]) -> str:
    """Chat id of a chat-only atom (scope ``chat:<sid>``), else ''."""
    scope = str((memory or {}).get("scope") or "")
    return scope.split(":", 1)[1] if scope.startswith("chat:") else ""


EXPIRES_KEY = "expires"


def chat_target_days() -> int:
    """Setting ``memory_chat_target_days`` (clamped), default MEMORY_CHAT_TARGET_DAYS."""
    from src.constants import MEMORY_CHAT_TARGET_DAYS
    try:
        from src.settings.read import setting
        return int(coerce_memory_setting("memory_chat_target_days", setting("memory_chat_target_days")))
    except Exception:
        return MEMORY_CHAT_TARGET_DAYS


def expiry_from(now: Optional[float] = None, days: Optional[int] = None) -> str:
    """``expires`` date (YYYY-MM-DD UTC) of a chat-only target saved / extended at ``now``."""
    d = chat_target_days() if days is None else int(days)
    ts = (time.time() if now is None else now) + d * 86400
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def clean_expires(value: Any) -> Optional[str]:
    return _review_date(value)


def target_expired(memory: Dict[str, Any], now: Optional[float] = None) -> bool:
    """A chat-only target whose ``expires`` date has passed (waits for the user's review)."""
    exp = clean_expires((memory or {}).get(EXPIRES_KEY))
    if not scope_chat(memory) or not exp:
        return False
    today = datetime.fromtimestamp(time.time() if now is None else now, tz=timezone.utc).strftime("%Y-%m-%d")
    return exp < today


def stamp_expiry(entry: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """Chat-only scope only on targets; a chat-only target gets ``expires`` when it has none; anything else
    loses ``expires``. Returns ``entry``."""
    if scope_chat(entry) and kind_of(entry) != "target":
        entry.pop("scope", None)
    if scope_chat(entry):
        if not clean_expires(entry.get(EXPIRES_KEY)):
            entry[EXPIRES_KEY] = expiry_from(now)
    else:
        entry.pop(EXPIRES_KEY, None)
    return entry


def targets_to_review(entries: Iterable[Dict[str, Any]], now: Optional[float] = None) -> Dict[str, List]:
    """``{expired: chat-only targets past their date, unsorted: lasting targets with a chat saved before
    MEMORY_CHAT_SCOPE_SINCE and not yet looked at}``, oldest first."""
    from src.constants import MEMORY_CHAT_SCOPE_SINCE
    since = datetime.strptime(MEMORY_CHAT_SCOPE_SINCE, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
    expired, unsorted = [], []
    for e in entries:
        if not isinstance(e, dict) or e.get("archived") or kind_of(e) != "target":
            continue
        if target_expired(e, now):
            expired.append(e)
        elif (not scope_chat(e) and not scope_project(e) and e.get("session_id") and not e.get(SCOPE_CHECKED_KEY)
              and float(e.get("timestamp") or 0) < since):
            unsorted.append(e)
    key = lambda e: float(e.get("timestamp") or 0)  # noqa: E731
    return {"expired": sorted(expired, key=key), "unsorted": sorted(unsorted, key=key)}


SCOPE_CHECKED_KEY = "scope_checked"


def clean_anchor(value: Any) -> Optional[str]:
    """Rule / preference anchor, combined with the scope: ``tool:<name>`` / ``folder:<Folder>``; '' = none (always
    on); None when malformed."""
    text = str(value or "").strip()
    if not text or text.lower() == "always":
        return ""
    if text.lower().startswith("tool:"):
        name = text.split(":", 1)[1].strip().strip("`")
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,79}", name):
            return f"tool:{name}"
    if text.lower().startswith("folder:"):
        folder = text.split(":", 1)[1].strip().strip("/").strip()
        if folder and len(folder) <= 160 and not re.search(r"[;<>\n\r\\]|-->|\.\.", folder):
            return f"folder:{folder}"
    return None


def anchor_of(memory: Dict[str, Any]) -> str:
    """``tool:<name>`` / ``folder:<Folder>`` of an anchored rule / preference atom, else ''."""
    return clean_anchor((memory or {}).get("anchor")) or ""


def scope_project(memory: Dict[str, Any]) -> str:
    """Project id of a project-scoped atom, else ''."""
    scope = str((memory or {}).get("scope") or "")
    return scope.split(":", 1)[1] if scope.startswith("project:") else ""


def session_project(session_id: Optional[str], owner: Optional[str] = None) -> str:
    """pj-id of the chat's project ('' when none)."""
    if not session_id:
        return ""
    try:
        from src.projects import store as projects
        got = projects.project_of_session(session_id, owner)
    except Exception:
        return ""
    return str((got or {}).get("id") or "")


def default_scope(session_id: Optional[str], owner: Optional[str] = None) -> str:
    """Narrowest durable scope for a rule / preference saved with none: ``project:<pj>`` in a project chat, else
    ``global`` (widening is a later, asked step)."""
    pid = session_project(session_id, owner)
    return f"project:{pid}" if pid else "global"


def clean_subject(value: Any) -> str:
    """Subject page handle as a bare title ('' when empty): ``[[Page]]`` brackets dropped, no
    comment / separator characters."""
    from src.constants import MEMORY_SUBJECT_MAX_CHARS
    text = " ".join(str(value or "").split())
    if text.startswith("[[") and text.endswith("]]"):
        text = text[2:-2]
    text = re.sub(r"[;<>|]", "", text.split("#", 1)[0]).replace("--", "-").strip()
    return text[:MEMORY_SUBJECT_MAX_CHARS].strip()


REVIEW_KEY = "review_by"


def _review_date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None
    return text


def review_date_from(now: Optional[float] = None) -> str:
    """review_by date for memory checked at ``now``; "" = not again."""
    from src.organise.config import review_days
    days = review_days()
    if not days:
        return ""
    ts = (time.time() if now is None else now) + days * 86400
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def stamp_review(entry: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """Drop a malformed review_by (writers that re-check set it: Lookout / System review lessons).
    Returns ``entry``."""
    if REVIEW_KEY in entry and not _review_date(entry.get(REVIEW_KEY)):
        entry.pop(REVIEW_KEY, None)
    return entry


def review_due(entries: Iterable[Dict[str, Any]], now: Optional[float] = None) -> List[Dict[str, Any]]:
    """Live memories with review_by due, oldest first."""
    today = datetime.fromtimestamp(time.time() if now is None else now, tz=timezone.utc).strftime("%Y-%m-%d")
    due = [e for e in entries if isinstance(e, dict) and not e.get("archived")
           and (_review_date(e.get(REVIEW_KEY)) or "9999") <= today]
    return sorted(due, key=lambda e: e[REVIEW_KEY])


from src import constants as C  # noqa: E402

MEMORY_SETTING_SPECS: Dict[str, Tuple[Any, Any, Any, type]] = {
    "memory_min_vector_score": (0.45, 0.0, 1.0, float),
    "memory_stale_days": (180, 0, 3650, int),
    "memory_dedupe_turns": (0, 0, 50, int),
    "memory_chat_target_days": (C.MEMORY_CHAT_TARGET_DAYS, C.MEMORY_CHAT_TARGET_DAYS_MIN,
                                C.MEMORY_CHAT_TARGET_DAYS_MAX, int),
}
MEMORY_SETTING_DEFAULTS = {k: spec[0] for k, spec in MEMORY_SETTING_SPECS.items()}


def coerce_memory_setting(key: str, value: Any) -> Any:
    """Clamp one retrieval setting to type/range; ValueError if not a number."""
    default, lo, hi, kind = MEMORY_SETTING_SPECS[key]
    if isinstance(value, bool):
        raise ValueError(f"{key} must be a number")
    try:
        number = kind(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number")
    if kind is float and not math.isfinite(number):
        raise ValueError(f"{key} must be a number")
    return max(lo, min(number, hi))


def retrieval_settings() -> Dict[str, Any]:
    """Current retrieval rules; bad stored values -> default."""
    from src.settings.read import setting
    out = {}
    for key, default in MEMORY_SETTING_DEFAULTS.items():
        raw = setting(key)
        try:
            out[key] = coerce_memory_setting(key, raw)
        except ValueError:
            out[key] = default
    return out


RETRIEVED_LABEL = "saved memory: retrieved context"
RETRIEVED_HEADER = (
    "Background facts saved earlier. They may be outdated. Use one only if it "
    "directly bears on the current request. If the conversation or the user's "
    "current message disagrees, the conversation wins. " + C.KNOWLEDGE_CONTRACT_WINS + " Don't mention them "
    "unless relevant. "
    "Best match last; [m:id] = manage_memory id."
)
_SOURCE_LABELS = {"user": "you said", "approved": "you approved", "auto": "from chat", "user_stated": "you said",
                  "ai_agent": "agent", "ai_agent_clean": "agent",
                  "auto_outside": "from chat", "ai_agent_outside": "agent"}
USER_SOURCE = "user"
APPROVED_SOURCE = "approved"
# Writer in user's words (Trust window, Needs you); never raw source id.
_SOURCE_WORDS = {"user": "you", "approved": "you approved", "auto": "chat extractor", "user_stated": "you, in chat",
                 "ai_agent": "agent", "ai_agent_clean": "agent", "lookout": "Lookout",
                 "restored": "restored", "system": "app",
                 "auto_outside": "chat extractor", "ai_agent_outside": "agent"}


def source_words(memory: Dict[str, Any]) -> str:
    source = str((memory or {}).get("source") or "").strip().lower()
    ref = str((memory or {}).get("source_ref") or "")
    if ref.startswith(LIFT_REF) and source in ("ai_agent", "ai_agent_clean"):
        return "Organise lifting"
    if ref.startswith("review:"):
        return "Lookout system review"
    if ref.startswith(SKILL_CHECK_REF):
        return "skill check"
    if ref.startswith(LOOKOUT_REF):
        return "Lookout"
    if ref and not ref.startswith("msg:") and source in ("auto", "ai_agent", "ai_agent_clean", *OUTSIDE_SOURCES):
        return "Organise harvest"
    return _SOURCE_WORDS.get(source) or (source.replace("_", " ") if source else "unknown")


LIFT_REF = "lift:"
LOOKOUT_REF = "lookout:"
SKILL_CHECK_REF = "skill-check:"


def inferred_by(memory: Dict[str, Any]) -> str:
    """Background job that found ``memory`` itself (chat extractor / Organise harvest / lifting), else ''."""
    source = str((memory or {}).get("source") or "").strip().lower()
    ref = str((memory or {}).get("source_ref") or "")
    if source in AUTO_SOURCES or (source in ("ai_agent", "ai_agent_clean", *OUTSIDE_SOURCES)
                                  and ref and not ref.startswith("msg:")):
        return source_words(memory)
    return ""
AGENT_CLEAN_SOURCE = "ai_agent_clean"
AGENT_TAINTED_SOURCE = "ai_agent_outside"
AUTO_OUTSIDE_SOURCE = "auto_outside"
OUTSIDE_SOURCES = frozenset({AGENT_TAINTED_SOURCE, AUTO_OUTSIDE_SOURCE})
AUTO_SOURCES = frozenset({"auto", AUTO_OUTSIDE_SOURCE})
from src.constants import MEMORY_USER_STATED_SOURCE  # noqa: E402
GATE_EXEMPT_SOURCES = frozenset({USER_SOURCE, APPROVED_SOURCE, AGENT_CLEAN_SOURCE, MEMORY_USER_STATED_SOURCE})
# user action only, never agent
USER_ONLY_SOURCES = frozenset({USER_SOURCE, APPROVED_SOURCE})
_OUTSIDE_CONTEXTS = frozenset({"research"})


def agent_source() -> str:
    """Source for agent-written memory: approved, ai_agent_clean or ai_agent_outside."""
    try:
        from src.tools.execution import exact_approved_tool
        if exact_approved_tool() == "manage_memory":
            return APPROVED_SOURCE
    except Exception:
        pass
    try:
        from src.vault import trust as vault_trust
        return AGENT_CLEAN_SOURCE if vault_trust.run_taint() is False else AGENT_TAINTED_SOURCE
    except Exception:
        return AGENT_TAINTED_SOURCE


def memory_unconfirmed(memory: Dict[str, Any]) -> bool:
    """Inferred by the chat extractor and not confirmed since (no answer, no check found it in the user's
    records): folds as an unconfirmed claim ``{?...?}``, never into a page summary."""
    source = str((memory or {}).get("source") or "").strip().lower()
    checked = (memory or {}).get("checked")
    return source in AUTO_SOURCES and not (isinstance(checked, dict) and checked.get("at"))


def memory_is_untrusted(memory: Dict[str, Any]) -> bool:
    """Memory from outside content (source or outside mark)."""
    if not isinstance(memory, dict):
        return True
    source = str(memory.get("source") or "").strip().lower()
    if source == APPROVED_SOURCE:
        return False
    if source in OUTSIDE_SOURCES:
        return True
    if memory.get("untrusted") or memory.get("source_url") or memory.get("research_spinoff_from"):
        return True
    return str(memory.get("context") or "").strip().lower() in _OUTSIDE_CONTEXTS


HIGH_USES = 5


def _uses(memory: Dict[str, Any]) -> int:
    try:
        return int(memory.get("uses") or 0)
    except (TypeError, ValueError):
        return 0


def _saved_date(memory: Dict[str, Any]) -> str:
    try:
        ts = float(memory.get("timestamp") or 0)
    except (TypeError, ValueError):
        ts = 0
    if ts <= 0:
        return ""
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


MEMORY_ID_CHARS = 8


def memory_ref(memory: Dict[str, Any]) -> str:
    """``[m:<id prefix>]`` (manage_memory edit / delete id), or "" without id."""
    mid = str(memory.get("id") or "")
    return f"[m:{mid[:MEMORY_ID_CHARS]}] " if mid else ""


def memory_ref_id(ref: str) -> str:
    """``[m:abc]`` / ``m:abc`` / ``abc`` -> ``abc``."""
    ref = str(ref or "").strip()
    if ref.startswith("[") and ref.endswith("]"):
        ref = ref[1:-1].strip()
    return ref[2:].strip() if ref.lower().startswith("m:") else ref


def memory_unchecked(memory: Dict[str, Any], now: Optional[float] = None) -> bool:
    """Its ``review_by`` is past, or it is flagged as contradicting another atom or its page (not settled)."""
    m = memory or {}
    due = _review_date(m.get(REVIEW_KEY))
    today = datetime.fromtimestamp(time.time() if now is None else now, tz=timezone.utc).strftime("%Y-%m-%d")
    if due and due < today:
        return True
    from src.memory.dedupe import CONFLICT_KEY, CONFLICT_OK_KEY
    from src.organise.fold import CONFLICT_KEY as FOLD_CONFLICT_KEY
    open_ = set(m.get(CONFLICT_KEY) or []) - set(m.get(CONFLICT_OK_KEY) or [])
    return bool(open_ or m.get(FOLD_CONFLICT_KEY))


def format_memory_line(memory: Dict[str, Any]) -> str:
    """``- [m:<id>] <text> (as of YYYY-MM-DD[, unchecked] · you said|from chat|agent · <kind>[ · project <pj>][ ·
    [[subject]]])``; unchecked = :func:`memory_unchecked`."""
    text = memory_ref(memory) + re.sub(r"\s+", " ", str(memory.get("text") or "")).strip()
    source = str(memory.get("source") or "").strip().lower()
    parts = []
    date = _saved_date(memory)
    note = ", unchecked" if memory_unchecked(memory) else ""
    if recheck_due(memory):
        note += ", " + C.MEMORY_RECHECK_NOTE
    parts.append(f"as of {date}{note}" if date else f"saved earlier{note}")
    parts.append(_SOURCE_LABELS.get(source, "from chat"))
    parts.append(kind_of(memory))
    if scope_project(memory):
        parts.append(f"project {scope_project(memory)}")
    if scope_chat(memory):
        exp = clean_expires(memory.get(EXPIRES_KEY))
        parts.append(f"only chat {scope_chat(memory)[:8]}" + (f", expires {exp}" if exp else ""))
    if memory.get("subject"):
        parts.append(f"[[{memory['subject']}]]")
    return f"- {text} ({' · '.join(parts)})"


ABOUT_KEY = "about"
PROVENANCE_KEY = "provenance"


def clean_about(value: Any) -> str:
    """``value`` when it is one of ``MEMORY_ABOUT_VALUES`` (any case), else ''."""
    text = str(value or "").strip().lower()
    return text if text in C.MEMORY_ABOUT_VALUES else ""


_VERSIONS: Dict[str, str] = {}


def current_versions() -> Dict[str, str]:
    """{app: source commit prefix ('' unknown), manual: shipped manual build key prefix ('' unknown)}."""
    if not _VERSIONS:
        app = str(C.APP_SOURCE_COMMIT or "").strip()
        manual = ""
        try:
            from src.vault.manual import installer
            manual = installer.shipped_key()
        except Exception:
            logger.debug("manual version not read", exc_info=True)
        _VERSIONS.update(app="" if app in ("", "unknown") else app[:C.MEMORY_VERSION_CHARS],
                         manual=str(manual or "")[:C.MEMORY_VERSION_CHARS])
    return dict(_VERSIONS)


def stamp_provenance(entry: Dict[str, Any], *, evidence: Iterable[str] = ()) -> Dict[str, Any]:
    """Set ``entry[provenance]`` = the versions now (+ ``evidence`` ids, at most
    ``MEMORY_PROVENANCE_EVIDENCE_MAX``); a save or an edit re-stamps (an edit = rechecked)."""
    prov: Dict[str, Any] = {k: v for k, v in current_versions().items() if v}
    ids = [str(i).strip() for i in evidence or () if str(i or "").strip()][:C.MEMORY_PROVENANCE_EVIDENCE_MAX]
    if ids:
        prov["evidence"] = ids
    if prov:
        entry[PROVENANCE_KEY] = prov
    else:
        entry.pop(PROVENANCE_KEY, None)
    return entry


def recheck_due(memory: Dict[str, Any]) -> bool:
    """A capability atom saved under another app version (commit; manual build key when a commit is unknown)."""
    m = memory or {}
    if clean_about(m.get(ABOUT_KEY)) != C.MEMORY_ABOUT_CAPABILITY:
        return False
    prov = m.get(PROVENANCE_KEY)
    if not isinstance(prov, dict):
        return False
    now = current_versions()
    for key in ("app", "manual"):
        saved = str(prov.get(key) or "")
        if saved and now.get(key):
            return saved != now[key]
    return False


_RENDERED_HEAD = re.compile(r"^(?:-\s+)?\[m:[0-9A-Za-z-]{1,40}\]\s+")
_RENDERED_DATE = re.compile(r"^(?:as of \d{4}-\d{2}-\d{2}|saved earlier)(?:, unchecked)?(?:, (?P<note>.+))?$")


def _rendered_tail(text: str) -> int:
    """Start of a trailing :func:`format_memory_line` metadata group in ``text``, or -1."""
    if not text.endswith(")"):
        return -1
    at = max(text.rfind(" (as of "), text.rfind(" (saved earlier"))
    if at < 0:
        return -1
    parts = text[at + 2:-1].split(" · ")
    if len(parts) < 3:
        return -1
    head = _RENDERED_DATE.match(parts[0])
    if head is None or (head.group("note") and head.group("note") != C.MEMORY_RECHECK_NOTE):
        return -1
    if parts[1] not in set(_SOURCE_LABELS.values()) or parts[2] not in MEMORY_KINDS:
        return -1
    for extra in parts[3:]:
        if not (extra.startswith(("project ", "only chat ")) or (extra.startswith("[[") and extra.endswith("]]"))):
            return -1
    return at


def strip_rendered(text: Any) -> str:
    """``text`` minus what :func:`format_memory_line` adds (``- [m:id]`` head, ``(as of … · source · kind …)``
    tail, repeated), so a rendered line saved back keeps only the atom text."""
    out = str(text or "").strip()
    while True:
        head = _RENDERED_HEAD.match(out)
        at = _rendered_tail(out)
        if head is None and at < 0:
            return out
        if at >= 0:
            out = out[:at].rstrip()
        if head is not None:
            out = _RENDERED_HEAD.sub("", out, count=1).strip()


def arms_tool_gate(memories: Iterable[Dict[str, Any]]) -> bool:
    """Any memory from outside content (``memory_is_untrusted``)."""
    return any(memory_is_untrusted(m) for m in memories)


def _memory_message(label: str, header: str, memories: List[Dict[str, Any]]) -> Dict[str, Any]:
    from src.trust.prompt_security import untrusted_context_message
    body = header + "\n" + "\n".join(format_memory_line(m) for m in memories)
    armed = arms_tool_gate(memories)
    msg = untrusted_context_message(label, body, arm_tool_gate=armed)
    if armed:
        from src.trust.source_trust import outside_label
        msg["metadata"]["sources"] = [outside_label("memory")]
    return msg


def retrieved_message(memories: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Untrusted context message for per-turn memories (given best first; shown best last,
    nearest the user turn), before latest user turn."""
    if not memories:
        return None
    msg = _memory_message(RETRIEVED_LABEL, RETRIEVED_HEADER, list(reversed(memories)))
    msg["_placement"] = "late"
    return msg


_FOREIGN_CONTEXTS = frozenset({"research", "persona"})
_spinoff_cache: "OrderedDict[str, bool]" = OrderedDict()
_spinoff_lock = threading.Lock()
_SPINOFF_CACHE_MAX = 2048


def _research_spinoff_sessions(session_ids: Iterable[str]) -> set:
    """Given session ids that are research "Discuss" spin-offs."""
    ids = {str(s) for s in session_ids if s}
    if not ids:
        return set()
    with _spinoff_lock:
        unknown = [s for s in ids if s not in _spinoff_cache]
    found = set()
    if unknown:
        try:
            from core.database import ChatMessage, SessionLocal
            with SessionLocal() as db:
                rows = (
                    db.query(ChatMessage.session_id)
                    .filter(ChatMessage.session_id.in_(unknown))
                    .filter(ChatMessage.role == "system")
                    .filter(ChatMessage.meta_data.like("%research_spinoff_from%"))
                    .all()
                )
                found = {r[0] for r in rows}
        except Exception:
            logger.debug("spin-off session lookup skipped", exc_info=True)
            return set()
        with _spinoff_lock:
            for sid in unknown:
                _spinoff_cache[sid] = sid in found
                _spinoff_cache.move_to_end(sid)
            while len(_spinoff_cache) > _SPINOFF_CACHE_MAX:
                _spinoff_cache.popitem(last=False)
    with _spinoff_lock:
        return {s for s in ids if _spinoff_cache.get(s)}


def foreign_context_ids(entries: List[Dict[str, Any]]) -> Dict[str, str]:
    """Memory id -> reason, for memories saved in another context (research, persona)."""
    out = {}
    by_session: Dict[str, List[str]] = {}
    for m in entries:
        mid = m.get("id")
        if not mid:
            continue
        ctx = str(m.get("context") or "").strip().lower()
        if ctx in _FOREIGN_CONTEXTS:
            out[mid] = f"{ctx}_context"
        elif m.get("research_spinoff_from"):
            out[mid] = "research_context"
        elif m.get("session_id") and str(m.get("source") or "") in AUTO_SOURCES:
            by_session.setdefault(str(m["session_id"]), []).append(mid)
    if by_session:
        for sid in _research_spinoff_sessions(by_session):
            for mid in by_session[sid]:
                out[mid] = "research_context"
    return out


# ── Skip rules ──  structural only (explicit syntax / turn kind); message words never skip retrieval.

_TOOL_ONLY_NAMES = frozenset({"api_call", "bash", "shell", "run_shell", "execute_command", "remote_shell"})


_WORD_RE = re.compile(r"[^\W_]+(?:[-_][^\W_]+)*")
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]")


def _content_tokens(text: str) -> list:
    """Content words of ``text``, Unicode-aware; CJK -> char bigrams."""
    from src.chat.processor import _STOPWORDS
    out: List[str] = []
    for word in _WORD_RE.findall(str(text or "").casefold()):
        if _CJK_RE.search(word):
            chars = [c for c in word if not c.isspace()]
            if len(chars) == 1:
                out.append(chars[0])
            out.extend(chars[i] + chars[i + 1] for i in range(len(chars) - 1))
            continue
        if len(word) >= 3 and word not in _STOPWORDS:
            out.append(word)
    return out


def _message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    return ""


def conversation_parts(message: str, history: Any = None, *, latest_in_history: bool = True) -> Tuple[str, str]:
    """(latest message, earlier turns): up to ``RECALL_QUERY_PREVIOUS_TURNS`` earlier user messages of
    this chat's ``history``, newest first; both within ``RECALL_QUERY_MAX_CHARS``, latest kept first.
    ``latest_in_history``: history already ends with this turn's user message (skipped)."""
    from src.constants import RECALL_QUERY_MAX_CHARS, RECALL_QUERY_PREVIOUS_TURNS
    latest = " ".join(str(message or "").split())[:RECALL_QUERY_MAX_CHARS]
    earlier: List[str] = []
    skip = 1 if latest_in_history else 0
    for m in reversed(history if isinstance(history, list) else []):
        if len(earlier) >= RECALL_QUERY_PREVIOUS_TURNS:
            break
        role = m.get("role") if isinstance(m, dict) else getattr(m, "role", None)
        if role != "user":
            continue
        if skip:
            skip -= 1
            continue
        content = m.get("content") if isinstance(m, dict) else getattr(m, "content", "")
        text = " ".join(_message_text(content).split())
        if text:
            earlier.append(text)
    room = max(RECALL_QUERY_MAX_CHARS - len(latest) - 1, 0)
    return latest, "\n".join(earlier)[:room].strip()


def conversation_query(message: str, history: Any = None, *, latest_in_history: bool = True) -> str:
    """Whole retrieval query: latest message, then the earlier turns (see :func:`conversation_parts`)."""
    return "\n".join(p for p in conversation_parts(message, history, latest_in_history=latest_in_history)
                     if p).strip()


def fuse_ranked(lists: Iterable[Tuple[List[Any], float]], key: Callable[[Any], Any],
                k: Optional[int] = None) -> List[Tuple[Any, float]]:
    """Weighted RRF over ranked lists (best first): ``[(item, score)]`` best first, an item's first-seen
    copy kept. Recall: latest-message list at ``RECALL_LATEST_WEIGHT``, earlier turns lower."""
    from src.constants import MEMORY_RRF_K
    k = MEMORY_RRF_K if k is None else k
    score: Dict[Any, float] = {}
    first: Dict[Any, Any] = {}
    order: Dict[Any, int] = {}
    for ranked, weight in lists:
        for rank, item in enumerate(ranked or []):
            kid = key(item)
            if kid not in first:
                first[kid], order[kid] = item, len(order)
            score[kid] = score.get(kid, 0.0) + float(weight) / (k + rank + 1)
    return [(first[kid], sc) for kid, sc in sorted(score.items(), key=lambda kv: (-kv[1], order[kv[0]]))]


def cap_earlier_only(fused: List[Any], latest_keys: Iterable[Any], key: Callable[[Any], Any],
                     limit: Optional[int] = None) -> List[Any]:
    """Relevance floor for recall: of the fused items (best first) only the best ``limit``
    (``RECALL_PREVIOUS_ONLY_MAX``) that the latest message did not find stay. A thin latest message ("lets
    do it") then gets the chat's topic, not everything the earlier turns ever matched."""
    from src.constants import RECALL_PREVIOUS_ONLY_MAX
    limit = RECALL_PREVIOUS_ONLY_MAX if limit is None else limit
    latest = set(latest_keys)
    out, earlier = [], 0
    for item in fused:
        if key(item) not in latest:
            earlier += 1
            if earlier > limit:
                continue
        out.append(item)
    return out


def injection_skip_reason(
    message: str,
    *,
    continuation: bool = False,
    selected_tools: Optional[Iterable[str]] = None,
    vector_healthy: Optional[bool] = None,
) -> Optional[str]:
    """Why per-turn retrieval skipped, or None. ``message`` = retrieval query; ``vector_healthy`` None = check index."""
    if continuation:
        return "approval_continuation"
    text = str(message or "").strip()
    if not text:
        return "no_content"
    if text.startswith("/"):
        return "slash_command"
    if selected_tools is not None:
        tools = {str(t) for t in selected_tools if t}
        if tools and all(t in _TOOL_ONLY_NAMES or t.startswith("mcp__") for t in tools):
            return "tool_only_turn"
    if not _content_tokens(text):
        if vector_healthy is None:
            vector_healthy = vector_index_available(_runtime.get("memory_vector"))
        if not vector_healthy:
            return "no_content"
    return None


def vector_index_available(memory_vector) -> bool:
    """Semantic (vector) memory index searchable."""
    return bool(memory_vector is not None and getattr(memory_vector, "healthy", False))


COMMON_WORD_MIN_DOCS = 8
COMMON_WORD_SHARE = 0.5
MIN_MATCHED_IDF = 1.0
NEAR_MISS_MARGIN = 0.05
STALE_DEMOTE = 0.6


def _ranks(scores: Dict[str, float]) -> Dict[str, int]:
    """0-based rank by score (positive only); equal scores share a rank."""
    out: Dict[str, int] = {}
    prev, rank = None, 0
    for i, (mid, sc) in enumerate(sorted(((m, s) for m, s in scores.items() if s > 0), key=lambda kv: -kv[1])):
        if sc != prev:
            prev, rank = sc, i
        out[mid] = rank
    return out


def score_memories(
    message: str,
    entries: List[Dict[str, Any]],
    *,
    memory_vector=None,
    k: Optional[int] = None,
    settings: Optional[Dict[str, Any]] = None,
    now: Optional[float] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Rank memories for ``message`` by RRF over BM25 rank + vector rank.
    Bar: calibrated vector score >= ``memory_min_vector_score`` or a BM25 keyword match; a keyword-only
    match also needs vector score >= ``knowledge_word_only_floor`` while vectors are up.
    Returns ``(accepted, rejected)`` of ``{memory, score, vector_score, keyword_score, stale}`` (+ ``reason``);
    accepted best first, ``k`` None = all.
    """
    from src.constants import MEMORY_RRF_K
    settings = settings or retrieval_settings()
    if not entries or not str(message or "").strip() or (k is not None and k <= 0):
        return [], []
    now = time.time() if now is None else now
    query_tokens = _content_tokens(message)
    has_vector = bool(memory_vector is not None and getattr(memory_vector, "healthy", False))
    if not query_tokens and not has_vector:
        return [], []

    entries = [m for m in entries if isinstance(m, dict) and m.get("id") and m.get("text")]
    if not entries:
        return [], []
    n_docs = len(entries)
    doc_freq: Counter = Counter()
    token_cache: Dict[str, set] = {}
    for mem in entries:
        toks = set(_content_tokens(mem["text"]))
        token_cache[mem["id"]] = toks
        for t in toks:
            doc_freq[t] += 1
    avg_len = max(sum(len(v) for v in token_cache.values()) / n_docs, 1)
    if n_docs >= COMMON_WORD_MIN_DOCS:
        query_tokens = [t for t in query_tokens if doc_freq.get(t, 0) <= COMMON_WORD_SHARE * n_docs]
    query_set = set(query_tokens)

    def idf(token: str) -> float:
        df = doc_freq.get(token, 0)
        return math.log((n_docs - df + 0.5) / (df + 0.5) + 1)

    def keyword_match(mem_id: str) -> bool:
        mem_toks = token_cache.get(mem_id, set())
        matched = sum(idf(t) for t in query_set if t in mem_toks)
        if not matched:
            return False
        return n_docs < COMMON_WORD_MIN_DOCS or matched >= MIN_MATCHED_IDF

    def bm25(mem_id: str) -> float:
        mem_toks = token_cache.get(mem_id, set())
        if not mem_toks or not query_tokens:
            return 0.0
        score = 0.0
        k1, b = 1.5, 0.75
        for qt in query_tokens:
            if qt not in mem_toks:
                continue
            score += idf(qt) * ((k1 + 1) / (1 + k1 * (1 - b + b * len(mem_toks) / avg_len)))
        return score

    ids = {m["id"] for m in entries}
    vector_scores: Dict[str, float] = {}
    if has_vector:
        try:
            results = memory_vector.search(message, k=max(n_docs, 1))
        except Exception:
            logger.debug("memory vector search failed", exc_info=True)
            results = []
            has_vector = False
        for r in results or []:
            if r.get("memory_id") in ids:
                vector_scores[r["memory_id"]] = max(float(r.get("score") or 0.0), 0.0)

    kw_scores = {m["id"]: bm25(m["id"]) for m in entries} if query_set else {}
    kw_rank = _ranks(kw_scores)
    vec_rank = _ranks(vector_scores)
    rrf_k = MEMORY_RRF_K

    min_vec = settings["memory_min_vector_score"]
    stale_days = settings["memory_stale_days"]
    from src.vault.recall import word_only_floor
    word_floor = word_only_floor()

    scored, rejected = [], []
    for mem in entries:
        mid = mem["id"]
        vs = vector_scores.get(mid, 0.0)
        kw = kw_scores.get(mid, 0.0)
        try:
            ts = float(mem.get("timestamp") or 0)
        except (TypeError, ValueError):
            ts = 0.0
        days_old = max((now - ts) / 86400, 0) if ts > 0 else 0.0
        stale = bool(
            stale_days
            and ts > 0
            and days_old > stale_days
            and str(mem.get("source") or "") in AUTO_SOURCES
            and _uses(mem) < HIGH_USES
        )
        demote = STALE_DEMOTE if stale else 1.0
        rrf = sum(1.0 / (rrf_k + r + 1) for r in (kw_rank.get(mid), vec_rank.get(mid)) if r is not None)
        by_meaning = bool(has_vector and vs * demote >= min_vec)
        by_words = bool(kw > 0 and keyword_match(mid))
        word_only = (by_words and not by_meaning and has_vector and mid in vector_scores
                     and word_floor > 0 and vs < word_floor)
        passes = by_meaning or (by_words and not word_only)
        item = {
            "memory": mem,
            "score": round(rrf * demote, 6),
            "vector_score": round(vs, 4),
            "keyword_score": round(kw, 4),
            "stale": stale,
            "age_days": round(days_old, 1) if ts > 0 else None,
            "ranks": {name: r + 1 for name, r in (("words", kw_rank.get(mid)), ("meaning", vec_rank.get(mid)))
                      if r is not None},
            "_ts": ts,
        }
        if passes:
            scored.append(item)
        elif vs > 0 or kw > 0:
            item["reason"] = "word_only" if word_only else "stale" if stale else "below_threshold"
            gap = min_vec - vs * demote
            if has_vector and vs > 0 and gap <= NEAR_MISS_MARGIN:
                value = round(vs * demote, 4)
                at = math.floor(value * 100) / 100
                item["near_miss"] = {"setting": "memory_min_vector_score", "value": value,
                                     "floor": min_vec, "would_pass_at": at,
                                     "hint": f"would be included at memory_min_vector_score = {at:.2f}"}
            rejected.append(item)

    scored.sort(key=lambda x: (x["score"], x["_ts"]), reverse=True)
    for item in scored + rejected:
        item.pop("_ts", None)
    if k is None:
        return scored, rejected
    for extra in scored[k:]:
        extra["reason"] = "cap"
        rejected.append(extra)
    return scored[:k], rejected


def rank_hits(query: str, hits: List[Dict[str, Any]], entries: List[Dict[str, Any]], *,
              memory_vector=None) -> List[Dict[str, Any]]:
    """``hits`` best first for an explicit search. Recall's score (BM25 + vector RRF) first; then BM25 over every
    query word; ties newer first. Same items, order only."""
    if len(hits) < 2:
        return list(hits)
    accepted, rejected = score_memories(query, entries, memory_vector=memory_vector)
    recall = {h["memory"]["id"]: h["score"] for h in accepted}
    near = {h["memory"]["id"]: h["score"] for h in rejected}
    terms = list(dict.fromkeys(_content_tokens(query)))
    toks = {m.get("id"): set(_content_tokens(m.get("text") or "")) for m in entries if isinstance(m, dict)}
    n = max(len(toks), 1)
    df: Counter = Counter(t for ts in toks.values() for t in ts if t in terms)
    avg = max(sum(len(v) for v in toks.values()) / n, 1)

    def bm25(mem: Dict[str, Any]) -> float:
        mt = toks.get(mem.get("id")) or set(_content_tokens(mem.get("text") or ""))
        return sum(math.log((n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5) + 1)
                   * (2.5 / (1 + 1.5 * (0.25 + 0.75 * len(mt) / avg))) for t in terms if t in mt)

    def ts(mem: Dict[str, Any]) -> float:
        try:
            return float(mem.get("timestamp") or 0)
        except (TypeError, ValueError):
            return 0.0
    return sorted(hits, key=lambda m: (-recall.get(m.get("id"), 0.0), -near.get(m.get("id"), 0.0),
                                       -bm25(m), -ts(m)))


def score_turn(message: str, previous: str, entries: List[Dict[str, Any]], **kw):
    """:func:`score_memories` for the latest message and the earlier turns apart, fused by weighted RRF
    (latest counts more). Fused items keep the latest list's fields; ``earlier`` = ranks in the
    earlier-turns list. ``(accepted, rejected)``."""
    from src.constants import RECALL_LATEST_WEIGHT, RECALL_PREVIOUS_WEIGHT
    latest_ok, latest_no = score_memories(message, entries, **kw)
    if not str(previous or "").strip():
        return latest_ok, latest_no
    prev_ok, prev_no = score_memories(previous, entries, **kw)
    mid = lambda item: item["memory"]["id"]  # noqa: E731
    prev_by = {mid(i): i for i in prev_ok}
    latest_ids = {mid(i) for i in latest_ok}
    accepted = []
    fused = cap_earlier_only(fuse_ranked(((latest_ok, RECALL_LATEST_WEIGHT), (prev_ok, RECALL_PREVIOUS_WEIGHT)), mid),
                             latest_ids, lambda pair: mid(pair[0]))
    for item, score in fused:
        item = dict(item, score=round(score, 6))
        if mid(item) not in latest_ids:
            item["ranks"] = {}
        if mid(item) in prev_by:
            item["earlier"] = prev_by[mid(item)].get("ranks") or {}
        accepted.append(item)
    taken = {mid(i) for i in accepted}
    rejected = [i for i in latest_no if mid(i) not in taken]
    seen = {mid(i) for i in rejected}
    rejected += [i for i in prev_no if mid(i) not in taken and mid(i) not in seen]
    return accepted, rejected


_SESSION_STATE: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_STATE_LOCK = threading.Lock()
_STATE_MAX = 512


def _state(session_id: str) -> Dict[str, Any]:
    with _STATE_LOCK:
        state = _SESSION_STATE.get(session_id)
        if state is None:
            state = {"injected": []}
            _SESSION_STATE[session_id] = state
        _SESSION_STATE.move_to_end(session_id)
        while len(_SESSION_STATE) > _STATE_MAX:
            _SESSION_STATE.popitem(last=False)
        return state


def reset_session_state() -> None:
    """Forget per-session memory state (tests)."""
    with _STATE_LOCK:
        _SESSION_STATE.clear()
    with _spinoff_lock:
        _spinoff_cache.clear()


def _recent_injected(session_id: Optional[str], turn: Optional[int], window: int) -> set:
    if not session_id or turn is None or window <= 0:
        return set()
    with _STATE_LOCK:
        state = _SESSION_STATE.get(session_id)
        rows = list(state["injected"]) if state else []
    return {
        mid
        for t, ids in rows
        if turn - window <= t < turn
        for mid in ids
    }


def _record_injected(session_id: Optional[str], turn: Optional[int], ids: List[str], window: int) -> None:
    if not session_id or turn is None:
        return
    state = _state(session_id)
    with _STATE_LOCK:
        rows = [(t, i) for t, i in state["injected"] if t != turn and t >= turn - max(window, 1)]
        rows.append((turn, list(ids)))
        state["injected"] = rows


def session_turn(sess: Any) -> Optional[int]:
    """User turns in session history (None when unknown)."""
    history = getattr(sess, "history", None)
    if not isinstance(history, list):
        return None
    count = 0
    for m in history:
        role = m.get("role") if isinstance(m, dict) else getattr(m, "role", None)
        if role == "user":
            count += 1
    return count


def plan_injection(
    message: str,
    entries: List[Dict[str, Any]],
    *,
    memory_vector=None,
    session_id: Optional[str] = None,
    turn: Optional[int] = None,
    skip_reason: Optional[str] = None,
    record: bool = True,
    settings: Optional[Dict[str, Any]] = None,
    now: Optional[float] = None,
    previous: str = "",
    project: Optional[str] = None,
) -> Dict[str, Any]:
    """Decide which atoms go into this turn; ``record=False`` = dry run. ``message`` = latest
    message, ``previous`` = earlier turns, searched apart and fused (:func:`score_turn`). Rules are never
    recalled (always on from the Rules page); a project-scoped atom only in ``project``'s chats, a chat-only
    target only in its chat.
    Returns {"vector_index", "retrieved", "skipped", "skip_reason", "settings"}.
    """
    settings = dict(MEMORY_SETTING_DEFAULTS, **(settings or retrieval_settings()))
    # archived (e.g. promoted to the user page): kept, never injected
    entries = [m for m in entries or [] if isinstance(m, dict) and not m.get("archived")
               and not is_operator(m) and scope_project(m) in ("", project or "")
               and scope_chat(m) in ("", str(session_id or ""))]
    plan: Dict[str, Any] = {
        "vector_index": vector_index_available(memory_vector),
        "retrieved": [],
        "skipped": [],
        "skip_reason": skip_reason,
        "settings": settings,
    }
    if skip_reason:
        return plan

    foreign = foreign_context_ids(entries)
    recent = _recent_injected(session_id, turn, settings["memory_dedupe_turns"])
    candidates = []
    for m in entries:
        mid = m.get("id")
        if mid in foreign:
            plan["skipped"].append({"memory": m, "reason": foreign[mid]})
            continue
        candidates.append(m)

    if not candidates:
        return plan

    accepted, rejected = score_turn(
        message, previous, candidates, memory_vector=memory_vector, settings=settings, now=now,
    )
    plan["skipped"].extend(rejected)
    for item in accepted:
        if item["memory"].get("id") in recent:
            item["reason"] = "recently_injected"
            plan["skipped"].append(item)
        else:
            plan["retrieved"].append(item)
    plan["retrieved"].sort(key=lambda i: memory_unchecked(i["memory"], now))

    if record:
        _record_injected(
            session_id, turn,
            [i["memory"].get("id") for i in plan["retrieved"]],
            settings["memory_dedupe_turns"],
        )
    return plan


_runtime: Dict[str, Any] = {"memory_manager": None, "memory_vector": None}


def configure(memory_manager=None, memory_vector=None) -> None:
    """Register app's memory store (called by ChatProcessor)."""
    if memory_manager is not None:
        _runtime["memory_manager"] = memory_manager
    if memory_vector is not None:
        _runtime["memory_vector"] = memory_vector


def _memory_backend():
    manager = _runtime.get("memory_manager")
    vector = _runtime.get("memory_vector")
    if manager is None:
        try:
            from src.agent import ai_interaction
            manager = getattr(ai_interaction, "_memory_manager", None)
            vector = vector or getattr(ai_interaction, "_memory_vector", None)
        except Exception:
            manager = None
    return manager, vector


def automation_memory_message(owner: Optional[str], prompt: str) -> Optional[Dict[str, Any]]:
    """Memories relevant to automation prompt as one untrusted message, or None."""
    return retrieved_message(automation_memories(owner, prompt))


def automation_memories(owner: Optional[str], prompt: str) -> List[Dict[str, Any]]:
    """Memories relevant to an automation prompt, best first (uses counted)."""
    manager, vector = _memory_backend()
    if manager is None or not str(prompt or "").strip():
        return []
    try:
        entries = manager.load(owner=owner)
    except Exception:
        logger.warning("automation memory load failed", exc_info=True)
        return []
    settings = dict(retrieval_settings())
    plan = plan_injection(
        prompt, entries, memory_vector=vector, record=False,
        settings=settings,
    )
    memories = [i["memory"] for i in plan["retrieved"]]
    if memories and hasattr(manager, "increment_uses"):
        try:
            manager.increment_uses([m["id"] for m in memories if m.get("id")])
        except Exception:
            logger.debug("automation memory uses bump failed", exc_info=True)
    return memories


def memory_public(item: Dict[str, Any]) -> Dict[str, Any]:
    """JSON-safe memory / scored item for dry-run route."""
    mem = item.get("memory", item)
    out = {
        "id": mem.get("id"),
        "text": mem.get("text"),
        "kind": kind_of(mem),
        "scope": mem.get("scope") or "global",
        "expires": clean_expires(mem.get(EXPIRES_KEY)) or None,
        "anchor": anchor_of(mem),
        "subject": mem.get("subject") or "",
        "source": mem.get("source") or "unknown",
        "saved": _saved_date(mem) or None,
        "uses": _uses(mem),
        "used": int(mem.get("used") or 0),
        "line": format_memory_line(mem),
    }
    for key in ("score", "vector_score", "keyword_score", "ranks", "earlier", "stale", "age_days", "reason",
                "near_miss"):
        if key in item:
            out[key] = item[key]
    return out
