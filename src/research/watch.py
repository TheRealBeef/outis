"""Research topic watch, new findings only."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from src.constants import RESEARCH_WATCH_DIGEST_MAX, RESEARCH_WATCH_FREQUENCIES, RESEARCH_WATCH_SEEN_MAX

_TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|ref_src$)")


def _norm_url(url: Any) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        parts = urlsplit(text)
    except ValueError:
        return text.lower()
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k.lower())])
    path = parts.path.rstrip("/") or ""
    return urlunsplit(("", host, path, query, "")).lstrip("/")


def _claim_key(claim: Any) -> str:
    words = re.findall(r"[a-z0-9]+", str(claim or "").lower())
    return " ".join(words)


def fingerprints(finding: Dict[str, Any], url: str = "") -> List[str]:
    out = []
    key = _claim_key(finding.get("claim"))
    if key:
        out.append("c:" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16])
    norm = _norm_url(url)
    if norm:
        out.append("u:" + hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16])
    return out


def loads(raw: Any) -> Optional[Dict[str, Any]]:
    """Stored watch state; None when not a watch."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else None
        except ValueError:
            return None
    if not isinstance(raw, dict):
        return None
    seen = [str(s) for s in (raw.get("seen") or []) if isinstance(s, str)]
    return {"project_id": str(raw.get("project_id") or ""), "seen": seen[-RESEARCH_WATCH_SEEN_MAX:],
            "runs": int(raw.get("runs") or 0)}


def dumps(state: Dict[str, Any]) -> str:
    return json.dumps(state, ensure_ascii=False)


def _project_findings(owner: str, project_id: str) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """(finding, source) pairs of project's active findings."""
    from src.research import store as research_store
    sources = {s["id"]: s for s in research_store.list_sources(owner, project_id)}
    return [(f, sources.get(f.get("source_id") or "") or {})
            for f in research_store.list_findings(owner, project_id)]


def _add_seen(seen: List[str], new: Iterable[str]) -> List[str]:
    known = set(seen)
    out = list(seen)
    for fp in new:
        if fp not in known:
            known.add(fp)
            out.append(fp)
    return out[-RESEARCH_WATCH_SEEN_MAX:]


def watch_defaults(owner: str, project_id: str) -> Dict[str, Any]:
    """Watch setup for owner's project. ValueError when not theirs."""
    from src.research import store as research_store
    from src.research.spec import AUTOMATION_SPEC_KEYS
    project = research_store.get_project(owner, project_id)
    if not project:
        raise ValueError("Research not found.")
    question = str(project.get("question") or "").strip()
    if not question:
        raise ValueError("This research has no question to watch.")
    spec = {k: v for k, v in (project.get("spec") or {}).items() if k in AUTOMATION_SPEC_KEYS and v not in (None, "", [])}
    seen: List[str] = []
    for finding, source in _project_findings(owner, project_id):
        seen = _add_seen(seen, fingerprints(finding, source.get("url") or ""))
    title = str(project.get("title") or question)[:70]
    return {"question": question, "name": f"Watch: {title}", "spec": spec,
            "state": {"project_id": project_id, "seen": seen, "runs": 0}}


def schedule_text(frequency: str, time_hhmm: str = "08:00") -> str:
    """Schedule phrase for watch frequency."""
    if frequency not in RESEARCH_WATCH_FREQUENCIES:
        raise ValueError(f"frequency must be one of {', '.join(RESEARCH_WATCH_FREQUENCIES)}")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time_hhmm or ""):
        raise ValueError("time must be HH:MM")
    return {"daily": f"daily {time_hhmm}", "weekly": f"every mon {time_hhmm}",
            "monthly": f"monthly 1 {time_hhmm}"}[frequency]


def new_findings(owner: str, run_project_id: str, state: Dict[str, Any]
                 ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Unreported findings plus updated state."""
    seen = list(state.get("seen") or [])
    known = set(seen)
    fresh: List[Dict[str, Any]] = []
    all_fps: List[str] = []
    for finding, source in _project_findings(owner, run_project_id):
        url = source.get("url") or ""
        fps = fingerprints(finding, url)
        all_fps.extend(fps)
        if fps and not (set(fps) & known):
            fresh.append({"claim": str(finding.get("claim") or "").strip(), "url": url,
                          "title": str(source.get("title") or "").strip(), "topic": finding.get("topic")})
            known.update(fps)
    out = dict(state)
    out["seen"] = _add_seen(seen, all_fps)
    out["runs"] = int(state.get("runs") or 0) + 1
    return fresh, out


def digest(name: str, run_project: Dict[str, Any], fresh: List[Dict[str, Any]]) -> str:
    """Markdown delivery for new findings."""
    lines = [f"## {name}: {len(fresh)} new finding{'s' if len(fresh) != 1 else ''}", ""]
    for item in fresh[:RESEARCH_WATCH_DIGEST_MAX]:
        claim = " ".join(item["claim"].split())[:400]
        if item.get("url"):
            label = item.get("title") or _norm_url(item["url"]).split("/")[0] or "source"
            lines.append(f"- {claim} ([{label}]({item['url']}))")
        else:
            lines.append(f"- {claim}")
    if len(fresh) > RESEARCH_WATCH_DIGEST_MAX:
        lines.append(f"- …and {len(fresh) - RESEARCH_WATCH_DIGEST_MAX} more in the research.")
    title = run_project.get("title") or "this run"
    lines += ["", f"Full report: research \"{title}\" (Research panel)."]
    return "\n".join(lines)


async def run(automation: Any, db: Any, state: Dict[str, Any], runner: Any, **runner_kwargs: Any) -> str:
    """One watch run; state on ``automation``. Raises ``AutomationNoop`` when nothing new."""
    from src.research import store as research_store
    from src.automations.builtin_actions import AutomationNoop
    owner = str(getattr(automation, "owner", "") or "")
    from src.research import vault as research_vault
    with research_vault.suppressed():
        result = await runner(automation=automation, return_project=True, **runner_kwargs)
    if isinstance(result, tuple):
        _markdown, run_project_id = result
    else:
        return str(result or "")
    fresh, new_state = new_findings(owner, run_project_id, state)
    automation.research_watch = dumps(new_state)
    db.commit()
    if not fresh:
        raise AutomationNoop("No new findings since the last run.")
    project = research_store.get_project(owner, run_project_id) or {}
    if state.get("project_id"):
        try:
            research_vault.log_watch(owner, state["project_id"], fresh, run_title=str(project.get("title") or ""))
        except Exception:
            import logging
            logging.getLogger(__name__).warning("Watch log page of %s not written", state["project_id"],
                                                exc_info=True)
    return digest(str(getattr(automation, "name", "") or "Topic watch"), project, fresh)
