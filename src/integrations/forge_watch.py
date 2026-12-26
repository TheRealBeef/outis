"""CI status, milestones and dependency watch for the forge repos Outis knows.

Repos = linked projects' ``code.repo`` + the owner's listed repos (Settings > Git forge). Per repo:
- CI: Forgejo Actions tasks on the default branch (newest run's state, failed runs in a row); forges without the
  tasks API fall back to the combined commit status of the branch head. FORGE_CI_ALERT_AFTER failed runs in a row
  -> one Needs-you alert (notify source ``forge``), settled when the branch is green again. First failure of a
  streak and the recovery go to linked projects' Logs.
- Milestones: open forge milestones + project dates (SECTIONS Place and time).
- Commits (sparkline): dates of the default branch's recent commits of project repos, for the board's activity
  counts (``nav.activity`` reads them; a board read never calls the forge).
- Dependencies (weekly): pinned packages of ``requirements*.txt`` / ``pyproject.toml`` read over the forge
  API, checked against PyPI's JSON API through the egress proxy, whose allowlist already has pypi.org (never
  widened). Results to linked projects' Logs when they change; new findings -> Needs you.

State lives in FORGE_WATCH_FILE (per owner: listed repos, switches, per-repo state). Checks run on
``tasks.tick`` (one thread per owner) and on the Overview's Check now.
"""
from __future__ import annotations

import fnmatch
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from core.timefmt import iso_utc, now_iso, parse_iso
from src import constants as C
from src.integrations.forge_issues import ForgeIssuesClient, ForgeIssuesError, clean_repo

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_RUNNING: set = set()
_RUNNING_GUARD = threading.Lock()
_RUN_STATES = ("running", "waiting", "blocked", "pending")
_FAIL_STATES = ("failure", "error")
_OK_STATES = ("success", "skipped")
_RUN_LINK = re.compile(r"/actions/runs/(\d+)(?:/jobs/(\d+))?")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_REQ = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")


def _epoch(iso: Any) -> float:
    dt = parse_iso(iso)
    return dt.timestamp() if dt else 0.0


def _load_all() -> Dict[str, Any]:
    import json
    try:
        with open(C.FORGE_WATCH_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.warning("forge watch file unreadable; starting empty", exc_info=True)
        return {}
    return data if isinstance(data, dict) else {}


def _save_all(data: Dict[str, Any]) -> None:
    import os
    from core.atomic_io import atomic_write_json
    try:
        os.makedirs(os.path.dirname(C.FORGE_WATCH_FILE), exist_ok=True)
    except OSError:
        pass
    atomic_write_json(C.FORGE_WATCH_FILE, data)


def _box(data: Dict[str, Any], owner: str) -> Dict[str, Any]:
    box = data.get(owner)
    if not isinstance(box, dict):
        box = data[owner] = {}
    return box


def settings_of(owner: Any) -> Dict[str, Any]:
    """``{"repos": [listed owner/name], "ci": bool, "deps": bool}`` (switches default on)."""
    with _LOCK:
        box = _load_all().get(str(owner or "")) or {}
    repos = [r for r in box.get("repos") or () if isinstance(r, str)]
    return {"repos": repos, "ci": box.get("ci") is not False, "deps": box.get("deps") is not False}


def clean_repos(value: Any) -> List[str]:
    """Listed repos from a list or text (one per line / comma); ValueError with a user message."""
    if isinstance(value, str):
        value = re.split(r"[\s,]+", value)
    if not isinstance(value, (list, tuple)):
        raise ValueError("repos: a list of owner/name")
    out: List[str] = []
    for item in value:
        text = str(item or "").strip()
        if not text:
            continue
        try:
            repo = clean_repo(text)
        except ForgeIssuesError as exc:
            raise ValueError(exc.message) from None
        if repo.lower() not in {r.lower() for r in out}:
            out.append(repo)
    if len(out) > C.FORGE_WATCH_REPOS_MAX:
        raise ValueError(f"at most {C.FORGE_WATCH_REPOS_MAX} listed repos")
    return out


def set_settings(owner: Any, *, repos: Any = None, ci: Optional[bool] = None,
                 deps: Optional[bool] = None) -> Dict[str, Any]:
    owner = str(owner or "")
    cleaned = clean_repos(repos) if repos is not None else None
    with _LOCK:
        data = _load_all()
        box = _box(data, owner)
        if cleaned is not None:
            box["repos"] = cleaned
        if ci is not None:
            box["ci"] = bool(ci)
        if deps is not None:
            box["deps"] = bool(deps)
        _save_all(data)
    return settings_of(owner)


def states(owner: Any) -> Dict[str, Dict[str, Any]]:
    """repo (lower) -> state of every repo of one owner (one file read)."""
    with _LOCK:
        box = _load_all().get(str(owner or "")) or {}
    got = box.get("state") if isinstance(box.get("state"), dict) else {}
    return {k: dict(v) for k, v in got.items() if isinstance(v, dict)}


def state_of(owner: Any, repo: str) -> Dict[str, Any]:
    return states(owner).get(repo.lower(), {})


def _update_state(owner: str, repo: str, **values: Any) -> Dict[str, Any]:
    with _LOCK:
        data = _load_all()
        box = _box(data, owner)
        states = box.get("state") if isinstance(box.get("state"), dict) else {}
        box["state"] = states
        one = states.get(repo.lower()) if isinstance(states.get(repo.lower()), dict) else {}
        one.update(values)
        states[repo.lower()] = one
        _save_all(data)
        return dict(one)


def prune(owner: str, known: Dict[str, Dict[str, Any]]) -> List[str]:
    """Drop state of repos no project links and the list leaves out (unlinked, project archived / gone); their
    open alerts settle. Returns the repos dropped."""
    with _LOCK:
        data = _load_all()
        st = (data.get(owner) or {}).get("state")
        gone = [k for k in st if k not in known] if isinstance(st, dict) else []
        for k in gone:
            st.pop(k, None)
        if gone:
            _save_all(data)
    for k in gone:
        _settle(owner, f"forge-ci:{k}")
        _settle(owner, f"forge-deps:{k}")
    return gone


def known_repos(owner: Any) -> Dict[str, Dict[str, Any]]:
    """repo (lower) -> ``{"repo", "branch", "projects": [(pid, name)], "listed"}`` for one owner."""
    from src.projects import code as project_code
    owner = str(owner or "")
    out: Dict[str, Dict[str, Any]] = {}
    for hit in project_code.repos_of(owner):
        full = str(hit["repo"]["full_name"])
        one = out.setdefault(full.lower(), {"repo": full, "branch": str(hit["repo"].get("default_branch") or ""),
                                            "projects": [], "listed": False})
        one["projects"].append((hit["pid"], hit["project"]))
    for full in settings_of(owner)["repos"]:
        one = out.setdefault(full.lower(), {"repo": full, "branch": "", "projects": [], "listed": True})
        one["listed"] = True
    return out


def _owners() -> List[str]:
    from src.projects import code as project_code
    owners = {hit["owner"] for hit in project_code.repos_of(None)}
    with _LOCK:
        data = _load_all()
    owners |= {o for o, box in data.items() if isinstance(box, dict) and (box.get("repos") or box.get("state"))}
    return sorted(owners)


def _run_state(states: List[str]) -> str:
    if any(s in _RUN_STATES for s in states):
        return "running"
    if any(s in _FAIL_STATES for s in states):
        return "failure"
    if any(s == "cancelled" for s in states):
        return "cancelled"
    if states and all(s in _OK_STATES for s in states):
        return "success"
    return "unknown"


def _runs_from_tasks(tasks: List[dict], branch: str, web: str, repo: str) -> List[Dict[str, Any]]:
    """Runs on ``branch``, newest first: ``{"run", "state", "title", "url", "sha", "at", "jobs": [(id, status)]}``."""
    runs: Dict[int, Dict[str, Any]] = {}
    for t in tasks:
        if branch and str(t.get("head_branch") or "") != branch:
            continue
        try:
            n = int(t.get("run_number") or 0)
        except (TypeError, ValueError):
            continue
        one = runs.setdefault(n, {"run": n, "title": str(t.get("display_title") or t.get("name") or "")[:200],
                                  "url": f"{web}/{repo}/actions/runs/{n}" if n else "",
                                  "sha": str(t.get("head_sha") or "")[:40], "at": "", "jobs": [],
                                  "branch": str(t.get("head_branch") or "")[:100]})
        one["jobs"].append((int(t.get("id") or 0), str(t.get("status") or "").lower(), str(t.get("name") or "")))
        at = str(t.get("updated_at") or t.get("created_at") or "")
        if at > one["at"]:
            one["at"] = at
    out = sorted(runs.values(), key=lambda r: r["run"], reverse=True)
    for r in out:
        r["jobs"].sort()
        r["state"] = _run_state([s for _i, s, _n in r["jobs"]])
    return out


def _streak(runs: List[Dict[str, Any]]) -> Tuple[int, Optional[Dict[str, Any]]]:
    """(failed finished runs in a row from the newest, newest finished run)."""
    n, last = 0, None
    for r in runs:
        if r["state"] in ("running", "cancelled", "unknown"):
            continue
        if last is None:
            last = r
        if r["state"] != "failure":
            break
        n += 1
    return n, last


def _ci_from_status(status: dict, prev: Dict[str, Any]) -> Dict[str, Any]:
    raw = str(status.get("state") or "").lower()
    rows = [s for s in status.get("statuses") or () if isinstance(s, dict)]
    state = {"success": "success", "pending": "running", "failure": "failure", "error": "failure"}.get(raw, "")
    if not rows:
        state = "none"
    sha = str(status.get("sha") or "")[:40]
    url, run = "", 0
    for s in rows:
        m = _RUN_LINK.search(str(s.get("target_url") or ""))
        if m:
            url, run = str(s.get("target_url") or "").split("/jobs/")[0], int(m.group(1))
            break
    streak = int(prev.get("streak") or 0)
    if state == "failure" and not (prev.get("state") == "failure" and prev.get("sha") == sha):
        streak += 1
    elif state == "success":
        streak = 0
    at = max((str(s.get("updated_at") or s.get("created_at") or "") for s in rows), default="")
    title = str((rows[0].get("context") if rows else "") or "")[:200]
    done = {"run": run, "state": state} if state in ("success", "failure") else prev.get("last_done")
    return {"state": state or "unknown", "run": run, "title": title, "url": url, "sha": sha, "at": at,
            "streak": streak, "last_done": done, "source": "status"}


def read_ci(client: ForgeIssuesClient, repo: str, branch: str, prev: Optional[Dict[str, Any]] = None
            ) -> Dict[str, Any]:
    """CI state of ``branch`` (see module doc). ForgeIssuesError when the forge fails."""
    prev = prev or {}
    tasks = client.action_tasks(repo, limit=C.FORGE_CI_TASKS_LIMIT)
    if tasks is None:
        out = _ci_from_status(client.commit_status(repo, branch), prev)
    else:
        runs = _runs_from_tasks(tasks, branch, client._web, repo)
        streak, last = _streak(runs)
        top = runs[0] if runs else None
        out = {"state": top["state"] if top else "none", "run": top["run"] if top else 0,
               "title": top["title"] if top else "", "url": top["url"] if top else "",
               "sha": top["sha"] if top else "", "at": top["at"] if top else "", "streak": streak,
               "last_done": {"run": last["run"], "state": last["state"]} if last else None, "source": "tasks"}
    out.update(branch=branch, checked_at=now_iso())
    return out


def _branch(client: ForgeIssuesClient, owner: str, info: Dict[str, Any]) -> str:
    if info.get("branch"):
        return info["branch"]
    st = state_of(owner, info["repo"])
    if st.get("branch") and time.time() - _epoch(st.get("branch_at")) < C.FORGE_DEPS_CHECK_SECONDS:
        return st["branch"]
    branch = str(client.get_repo(info["repo"]).get("default_branch") or "main")
    _update_state(owner, info["repo"], branch=branch, branch_at=now_iso())
    return branch


def _notify(owner: str, title: str, body: str, ref: str, pid: str = "") -> None:
    try:
        from src.notify.notifications import spawn
        spawn("forge", title, body, owner=owner or None, ref=ref, open=f"#open=project:{pid}" if pid else "")
    except Exception:
        logger.debug("forge alert not sent", exc_info=True)


def _settle(owner: str, ref: str) -> None:
    try:
        from src.notify.notifications import settle
        settle(owner or None, ref)
    except Exception:
        logger.debug("forge alert not settled", exc_info=True)


def _log(owner: str, pid: str, text: str, kind: str) -> None:
    """Forge / PyPI words (commit titles, package ids) into the project's Log: outside text."""
    from src.projects import spot
    from src.vault import trust as vault_trust
    try:
        spot.append_log(owner, pid, text, author="Outis", kind=kind, trust=vault_trust.GENERATED)
    except Exception:
        logger.info("project Log not written for %s", pid, exc_info=True)


def check_ci(owner: str, client: ForgeIssuesClient, info: Dict[str, Any]) -> Dict[str, Any]:
    repo = info["repo"]
    prev_state = state_of(owner, repo)
    prev = prev_state.get("ci") or {}
    ci = read_ci(client, repo, _branch(client, owner, info), prev)
    ref = f"forge-ci:{repo.lower()}"
    pid = info["projects"][0][0] if info.get("projects") else ""
    alerted = bool(prev_state.get("ci_alerted"))
    done, prev_done = ci.get("last_done") or {}, prev.get("last_done") or {}
    new_done = bool(done) and (done.get("run"), done.get("state")) != (prev_done.get("run"), prev_done.get("state"))
    if ci["streak"] >= C.FORGE_CI_ALERT_AFTER and not alerted:
        alerted = True
        _notify(owner, f"CI failing: {repo}",
                f"{ci['streak']} runs in a row failed on {ci['branch']}. Last: #{ci['run']} {ci['title']}".strip(),
                ref, pid)
    if ci["streak"] == 0 and done.get("state") == "success" and alerted:
        alerted = False
        _settle(owner, ref)
    if new_done and prev:
        for p, _name in info.get("projects") or ():
            if done.get("state") == "failure" and ci["streak"] == 1:
                _log(owner, p, f"CI failed on {ci['branch']} ({repo}): run #{done.get('run')} "
                                     f"{ci['title']} {ci['url']}".strip(), "CI")
            elif done.get("state") == "success" and int(prev.get("streak") or 0) > 0:
                _log(owner, p, f"CI passing again on {ci['branch']} ({repo}), run #{done.get('run')}, "
                                     f"after {prev.get('streak')} failed", "CI")
    _update_state(owner, repo, ci=ci, ci_alerted=alerted, ci_error="")
    return ci


def read_milestones(client: ForgeIssuesClient, repo: str) -> List[Dict[str, Any]]:
    out = []
    for m in client.milestones(repo, state="open"):
        try:
            done, left = int(m.get("closed_issues") or 0), int(m.get("open_issues") or 0)
        except (TypeError, ValueError):
            continue
        out.append({"title": str(m.get("title") or "")[:80], "done": done, "total": done + left,
                    "due": str(m.get("due_on") or "")[:10], "source": "forge",
                    "url": f"{client._web}/{repo}/milestone/{int(m.get('id') or 0)}"})
    out.sort(key=lambda m: (m["due"] or "9999-12-31", m["title"].lower()))
    return out[:20]


def check_milestones(owner: str, client: ForgeIssuesClient, info: Dict[str, Any]) -> List[Dict[str, Any]]:
    ms = read_milestones(client, info["repo"])
    _update_state(owner, info["repo"], milestones=ms, milestones_at=now_iso())
    return ms


def _date_milestones(dates: Dict[str, str]) -> List[Dict[str, Any]]:
    """Place and time dates (``sections.dates_of``) as milestones: target, start."""
    done = str(dates.get("done") or "")[:10]
    out = []
    for key, title in (("target", "Target"), ("start", "Start")):
        due = str(dates.get(key) or "")[:10]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
            out.append({"title": title, "due": due, "done": 1 if done else 0, "total": 1, "source": "project",
                        "url": "", "finished": done})
    return out


def _dates_of(owner: str, pids: List[str]) -> Dict[str, Dict[str, str]]:
    """pid -> Place and time dates, one DB read."""
    from core.database import Project
    from src.projects import sections, store as projects
    if not pids:
        return {}
    db = projects._db()
    try:
        rows = projects._query(db, projects._owner(owner)).filter(Project.id.in_(pids)).all()
        return {r.id: sections.dates_of(r) for r in rows}
    finally:
        db.close()


def milestones_of(owner: Any, pid: str, repo: str = "", *, st: Optional[Dict[str, Any]] = None,
                  dates: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """Forge milestones of ``repo`` (stored state; ``st`` when already read) + the project's dates."""
    owner = str(owner or "")
    if st is None:
        st = state_of(owner, repo) if repo else {}
    if dates is None:
        dates = _dates_of(owner, [pid]).get(pid, {})
    return list(st.get("milestones") or []) + _date_milestones(dates)


def pick_milestone(items: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Card milestone: the forge one due first (undated last), else the project's open target date."""
    forge = [m for m in items if m.get("source") == "forge" and m.get("total")]
    if forge:
        return forge[0]
    open_dates = [m for m in items if m.get("source") == "project" and not m.get("finished")]
    return open_dates[0] if open_dates else None


def milestone_label(m: Dict[str, Any]) -> str:
    if m.get("source") == "forge":
        return f"{m.get('title')}: {m.get('done')}/{m.get('total')}"
    return f"{m.get('title')}: {m.get('due')}"


def pypi_client() -> httpx.Client:
    """PyPI through the egress proxy (allowlisted). Tests replace this."""
    return httpx.Client(proxy=C.EGRESS_PROXY_URL, timeout=C.PYPI_TIMEOUT_SECONDS,
                        headers={"Accept": "application/json", "User-Agent": "outis-deps"})


def _canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_spec(line: str) -> Optional[Tuple[str, str]]:
    """``(name, pinned version or "")`` of one requirement; None for options / URLs / paths."""
    line = line.split(" #", 1)[0].split(";", 1)[0].strip()
    if not line or line.startswith(("#", "-", ".", "/")) or "://" in line or " @ " in line:
        return None
    m = _REQ.match(line)
    if not m:
        return None
    rest = m.group(3).strip()
    pin = re.fullmatch(r"===?\s*([A-Za-z0-9][A-Za-z0-9.+!_-]*)", rest)
    return m.group(1), pin.group(1) if pin and "*" not in rest else ""


def _dep_files(client: ForgeIssuesClient, repo: str, branch: str) -> List[Tuple[str, str]]:
    listing = client.contents(repo, "", ref=branch)
    names = [str(e.get("name") or "") for e in listing or () if isinstance(e, dict) and e.get("type") == "file"]
    picked = [n for n in names if fnmatch.fnmatch(n.lower(), "requirements*.txt")]
    picked = sorted(picked)[:C.FORGE_DEPS_FILES_MAX - 1] + (["pyproject.toml"] if "pyproject.toml" in names else [])
    out = []
    for name in picked:
        text = client.raw_file(repo, name, ref=branch, max_bytes=C.FORGE_DEPS_FILE_MAX_BYTES)
        if text is not None:
            out.append((name, text))
    return out


def _specs(files: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    lines: List[str] = []
    for name, text in files:
        if name == "pyproject.toml":
            try:
                import tomllib
                data = tomllib.loads(text)
            except Exception:
                continue
            proj = data.get("project") or {}
            lines += [d for d in proj.get("dependencies") or () if isinstance(d, str)]
            for group in (proj.get("optional-dependencies") or {}).values():
                lines += [d for d in group or () if isinstance(d, str)]
        else:
            lines += text.splitlines()
    out: Dict[str, Tuple[str, str]] = {}
    for line in lines:
        spec = parse_spec(line)
        if spec and (_canon(spec[0]) not in out or spec[1]):
            out[_canon(spec[0])] = spec
    return list(out.values())


def _newer(latest: str, pinned: str) -> bool:
    try:
        from packaging.version import Version
        return Version(latest) > Version(pinned)
    except Exception:
        return bool(latest) and latest != pinned


def _pypi(http: httpx.Client, path: str) -> Optional[dict]:
    try:
        resp = http.get(f"{C.PYPI_JSON_URL}/{path}/json")
    except httpx.TransportError as exc:
        raise ForgeIssuesError(f"PyPI not reachable ({type(exc).__name__})", offline=True) from exc
    if resp.status_code == 404:
        return None
    if resp.status_code >= 400:
        raise ForgeIssuesError(f"PyPI answered {resp.status_code}", status=resp.status_code,
                               offline=resp.status_code in (502, 503, 504))
    try:
        body = resp.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def read_deps(client: ForgeIssuesClient, repo: str, branch: str, *,
              http_factory: Optional[Callable[[], httpx.Client]] = None) -> Dict[str, Any]:
    files = _dep_files(client, repo, branch)
    specs = _specs(files)
    pinned = [(n, v) for n, v in specs if v][:C.FORGE_DEPS_MAX_PACKAGES]
    outdated, vulns = [], []
    if pinned:
        with (http_factory or pypi_client)() as http:
            for name, version in pinned:
                info = _pypi(http, quote_name(name))
                latest = str(((info or {}).get("info") or {}).get("version") or "")
                if latest and _newer(latest, version):
                    outdated.append({"name": name, "pinned": version, "latest": latest})
                rel = _pypi(http, f"{quote_name(name)}/{quote_name(version)}")
                for v in (rel or {}).get("vulnerabilities") or ():
                    if not isinstance(v, dict) or v.get("withdrawn"):
                        continue
                    vulns.append({"name": name, "version": version, "id": str(v.get("id") or "")[:60],
                                  "aliases": [str(a)[:60] for a in v.get("aliases") or ()][:4],
                                  "fixed_in": [str(f)[:40] for f in v.get("fixed_in") or ()][:4],
                                  "summary": " ".join(str(v.get("summary") or v.get("details") or "").split())[:240],
                                  "link": _web_link(v.get("link"))})
    return {"checked_at": now_iso(), "branch": branch, "files": [n for n, _t in files], "packages": len(specs),
            "pinned": len(pinned), "unpinned": len(specs) - len([1 for _n, v in specs if v]),
            "outdated": outdated, "vulns": vulns, "error": ""}


def _web_link(value: Any) -> str:
    """An http(s) link from outside data; "" otherwise (never a javascript: / data: href)."""
    text = str(value or "").strip()[:300]
    return text if re.match(r"https?://[^\s/]", text, re.IGNORECASE) else ""


def quote_name(text: str) -> str:
    from urllib.parse import quote
    return quote(str(text), safe="")


def _deps_line(repo: str, deps: Dict[str, Any]) -> str:
    n = C.FORGE_DEPS_SHOWN_MAX
    bits = [f"Dependency check {repo}: {deps['pinned']} pinned of {deps['packages']}"]
    if deps["outdated"]:
        bits.append(f"{len(deps['outdated'])} outdated (" + ", ".join(
            f"{o['name']} {o['pinned']} -> {o['latest']}" for o in deps["outdated"][:n]) + ")")
    if deps["vulns"]:
        bits.append(f"{len(deps['vulns'])} security finding(s) (" + ", ".join(
            f"{v['name']} {v['version']}: {v['id']}" + (f" fixed in {v['fixed_in'][0]}" if v["fixed_in"] else "")
            for v in deps["vulns"][:n]) + ")")
    if not deps["outdated"] and not deps["vulns"]:
        bits.append("all current, no known findings")
    return "; ".join(bits)


def check_deps(owner: str, client: ForgeIssuesClient, info: Dict[str, Any], *,
               http_factory: Optional[Callable[[], httpx.Client]] = None) -> Dict[str, Any]:
    repo = info["repo"]
    prev_state = state_of(owner, repo)
    deps = read_deps(client, repo, _branch(client, owner, info), http_factory=http_factory)
    key = sorted([f"o:{o['name']}:{o['latest']}" for o in deps["outdated"]] +
                 [f"v:{v['name']}:{v['version']}:{v['id']}" for v in deps["vulns"]])
    seen = set(prev_state.get("deps_seen") or ())
    fresh = [v for v in deps["vulns"] if f"{v['name']}:{v['version']}:{v['id']}" not in seen]
    if fresh:
        _notify(owner, f"Security: {repo} dependencies",
                f"{len(fresh)} new finding(s): " + ", ".join(f"{v['name']} {v['version']} {v['id']}"
                                                            for v in fresh[:C.FORGE_DEPS_SHOWN_MAX]),
                f"forge-deps:{repo.lower()}", info["projects"][0][0] if info.get("projects") else "")
    if deps["packages"] and key != prev_state.get("deps_key"):
        for pid, _name in info.get("projects") or ():
            _log(owner, pid, _deps_line(repo, deps), "Dependencies")
    seen |= {f"{v['name']}:{v['version']}:{v['id']}" for v in deps["vulns"]}
    _update_state(owner, repo, deps=deps, deps_key=key, deps_seen=sorted(seen)[-500:])
    return deps


def check_commits(owner: str, client: ForgeIssuesClient, info: Dict[str, Any]) -> List[str]:
    """Commit dates (ISO) of the repo's default branch in the sparkline window; projects pinged on a change."""
    from src.projects import events
    repo = info["repo"]
    since = datetime.now(timezone.utc) - timedelta(days=7 * C.PROJECT_ACTIVITY_WEEKS)
    dates = []
    for c in client.commits(repo, since=iso_utc(since, timespec="seconds"), limit=C.PROJECT_COMMITS_MAX):
        dt = parse_iso(c.get("created") or ((c.get("commit") or {}).get("committer") or {}).get("date"))
        if dt:
            dates.append(iso_utc(dt, timespec="seconds"))
    if dates != (state_of(owner, repo).get("commits") or []):
        _update_state(owner, repo, commits=dates)
        for pid, _name in info.get("projects") or ():
            events.publish(owner, pid, "activity")
    return dates


def _due(st: Dict[str, Any], key: str, every: float, now: float) -> bool:
    return now - _epoch(st.get(key)) >= every


def due_jobs(owner: str, now: Optional[float] = None, *, known: Optional[Dict[str, Dict[str, Any]]] = None
             ) -> List[Tuple[Dict[str, Any], List[str]]]:
    now = time.time() if now is None else now
    sw = settings_of(owner)
    all_states = states(owner)
    out = []
    for info in (known if known is not None else known_repos(owner)).values():
        st = all_states.get(info["repo"].lower(), {})
        parts = []
        if sw["ci"] and _due(st, "ci_at", C.FORGE_CI_CHECK_SECONDS, now):
            parts.append("ci")
        if sw["ci"] and _due(st, "milestones_at", C.FORGE_MILESTONES_CHECK_SECONDS, now):
            parts.append("milestones")
        if sw["deps"] and _due(st, "deps_at", C.FORGE_DEPS_CHECK_SECONDS, now):
            parts.append("deps")
        if info["projects"] and _due(st, "commits_at", C.PROJECT_COMMITS_CHECK_SECONDS, now):
            parts.append("commits")
        if parts:
            out.append((info, parts))
    return out


def run_checks(owner: str, jobs: List[Tuple[Dict[str, Any], List[str]]], *,
               client: Optional[ForgeIssuesClient] = None) -> Dict[str, Any]:
    """Run ``jobs`` for one owner; errors per repo land in its state (``error``)."""
    from src.integrations import forge
    results: Dict[str, Any] = {}
    own = client is None
    try:
        client = client or forge.client_for(owner, by="forge-watch")
    except ForgeIssuesError as exc:
        return {"error": exc.message}
    try:
        for info, parts in jobs:
            repo, res = info["repo"], {}
            for part in parts:
                stamp = f"{part}_at"
                _update_state(owner, repo, **{stamp: now_iso()})
                try:
                    if part == "ci":
                        res["ci"] = check_ci(owner, client, info)
                    elif part == "milestones":
                        res["milestones"] = check_milestones(owner, client, info)
                    elif part == "commits":
                        res["commits"] = check_commits(owner, client, info)
                    else:
                        res["deps"] = check_deps(owner, client, info)
                except ForgeIssuesError as exc:
                    res[f"{part}_error"] = exc.message
                    _update_state(owner, repo, **{f"{part}_error": exc.message})
                    if exc.offline:
                        break
                except Exception as exc:
                    logger.warning("forge watch %s %s failed", part, repo, exc_info=True)
                    _update_state(owner, repo, **{f"{part}_error": type(exc).__name__})
            results[repo] = res
    finally:
        if own:
            client.close()
    return results


def _run_owner(owner: str, jobs) -> None:
    try:
        run_checks(owner, jobs)
    finally:
        with _RUNNING_GUARD:
            _RUNNING.discard(owner)


def tick() -> None:
    """``tasks.tick``: due checks, one thread per owner (forge / PyPI calls never hold the reminder loop)."""
    try:
        from src.integrations import forge
        if not forge.forge_url():
            return
        owners = _owners()
    except Exception:
        logger.debug("forge watch: owners not read", exc_info=True)
        return
    for owner in owners:
        with _RUNNING_GUARD:
            if owner in _RUNNING:
                continue
        try:
            known = known_repos(owner)
            prune(owner, known)
            jobs = due_jobs(owner, known=known)
        except Exception:
            logger.debug("forge watch: due check failed", exc_info=True)
            continue
        if not jobs:
            continue
        with _RUNNING_GUARD:
            _RUNNING.add(owner)
        threading.Thread(target=_run_owner, args=(owner, jobs), name="forge-watch", daemon=True).start()


def check_project(owner: Any, pid: str, *, deps: bool = False,
                  client: Optional[ForgeIssuesClient] = None) -> Dict[str, Any]:
    """Overview Check now: CI + milestones (+ dependencies) of the project's repo."""
    owner = str(owner or "")
    info = _project_info(owner, pid)
    if info is None:
        raise ForgeIssuesError("this project has no linked repo")
    return run_checks(owner, [(info, ["ci", "milestones"] + (["deps"] if deps else []))], client=client)


def _project_info(owner: str, pid: str) -> Optional[Dict[str, Any]]:
    from src.projects import code as project_code
    repo = project_code.get_code(owner, pid).get("repo") or {}
    if not repo.get("full_name"):
        return None
    info = known_repos(owner).get(str(repo["full_name"]).lower())
    return info or {"repo": repo["full_name"], "branch": repo.get("default_branch") or "", "projects": [(pid, "")],
                    "listed": False}


def public_ci(st: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    ci = st.get("ci")
    if not isinstance(ci, dict):
        return None
    keys = ("state", "branch", "run", "title", "url", "at", "streak", "checked_at", "source")
    return {**{k: ci.get(k) for k in keys}, "error": st.get("ci_error") or ""}


def overview(owner: Any, pid: str) -> Dict[str, Any]:
    """``GET /api/projects/{pid}/forge``."""
    owner = str(owner or "")
    from src.projects import code as project_code
    repo = (project_code.get_code(owner, pid).get("repo") or {}).get("full_name") or ""
    st = state_of(owner, repo) if repo else {}
    ms = milestones_of(owner, pid, repo)
    deps = st.get("deps") if isinstance(st.get("deps"), dict) else None
    if deps:
        deps = {**deps, "outdated": deps["outdated"][:C.FORGE_DEPS_SHOWN_MAX],
                "vulns": deps["vulns"][:C.FORGE_DEPS_SHOWN_MAX]}
    return {"repo": repo, "ci": public_ci(st) if repo else None, "milestones": ms,
            "milestone": pick_milestone(ms), "deps": deps, "deps_error": st.get("deps_error") or "",
            "watch": settings_of(owner) | {"repos": None}}


def decorate(owner: Any, rows: List[Dict[str, Any]]) -> None:
    """Board rows: ``board.ci`` and ``board.milestone`` (one state read, one dates read). Never raises."""
    owner = str(owner or "")
    try:
        sw = settings_of(owner)
        all_states = states(owner)
        dates = _dates_of(owner, [r["id"] for r in rows])
    except Exception:
        logger.debug("board forge fields not read", exc_info=True)
        return
    for r in rows:
        repo = (((r.get("code_summary") or {}).get("repo")) or {}).get("full_name") or ""
        st = all_states.get(repo.lower(), {}) if repo else {}
        board = r.setdefault("board", {})
        board["ci"] = public_ci(st) if repo and sw["ci"] else None
        m = pick_milestone(milestones_of(owner, r["id"], repo, st=st, dates=dates.get(r["id"], {})))
        board["milestone"] = None if m and m["source"] == "project" and m["title"] == "Target" else m


def watch_view(owner: Any) -> Dict[str, Any]:
    """Settings > Git forge: switches, listed repos, every known repo with its state."""
    owner = str(owner or "")
    rows = []
    for info in known_repos(owner).values():
        st = state_of(owner, info["repo"])
        deps = st.get("deps") or {}
        rows.append({"repo": info["repo"], "listed": info["listed"],
                     "projects": [{"id": p, "name": n} for p, n in info["projects"]],
                     "ci": public_ci(st), "deps": {"checked_at": deps.get("checked_at") or "",
                                                   "outdated": len(deps.get("outdated") or ()),
                                                   "vulns": len(deps.get("vulns") or ())} if deps else None,
                     "error": st.get("ci_error") or st.get("deps_error") or ""})
    rows.sort(key=lambda r: r["repo"].lower())
    return {**settings_of(owner), "known": rows}


def ci_text(client: ForgeIssuesClient, repo: str, branch: str = "", run: int = 0) -> str:
    """Model text: state + recent runs; with ``run``, that run's failed job logs (tail). Untrusted output."""
    branch = branch or str(client.get_repo(repo).get("default_branch") or "main")
    tasks = client.action_tasks(repo, limit=C.FORGE_CI_TASKS_LIMIT)
    if not run:
        if tasks is None:
            ci = _ci_from_status(client.commit_status(repo, branch), {})
            return (f"{repo} {branch}: CI {ci['state']}" + (f" (run #{ci['run']} {ci['url']})" if ci["run"] else "")
                    + "\n(this forge has no Actions task list; state from the branch head's commit status)")
        all_runs = _runs_from_tasks(tasks, "", client._web, repo)
        head = _runs_from_tasks(tasks, branch, client._web, repo)
        streak, _last = _streak(head)
        lines = [f"{repo} {branch}: CI {head[0]['state'] if head else 'none'}"
                 + (f", {streak} failed in a row" if streak else "")]
        for r in all_runs[:15]:
            lines.append(f"#{r['run']} [{r['state']}] {r['title']} · {r['branch']} · {str(r['at'])[:16]} · {r['url']}")
        lines.append("Pass {\"action\": \"ci\", \"run\": N} for a failed run's job logs.")
        return "\n".join(lines)
    jobs: List[Tuple[int, str]] = []
    if tasks is not None:
        runs = {r["run"]: r for r in _runs_from_tasks(tasks, "", client._web, repo)}
        r = runs.get(int(run))
        if r is None:
            return f"{repo}: run #{run} is not among the last {C.FORGE_CI_TASKS_LIMIT} jobs"
        jobs = [(i, name) for i, (_id, status, name) in enumerate(r["jobs"]) if status in _FAIL_STATES]
        head = f"{repo} run #{run} [{r['state']}] {r['title']} {r['url']}"
    else:
        status = client.commit_status(repo, branch)
        for s in status.get("statuses") or ():
            m = _RUN_LINK.search(str(s.get("target_url") or "")) if isinstance(s, dict) else None
            if m and int(m.group(1)) == int(run) and m.group(2) is not None and \
                    str(s.get("status") or s.get("state") or "") in _FAIL_STATES:
                jobs.append((int(m.group(2)), str(s.get("context") or "")))
        head = f"{repo} run #{run}"
    if not jobs:
        return head + "\nno failed jobs in this run"
    out = [head]
    for idx, name in jobs[:C.FORGE_CI_LOG_JOBS_MAX]:
        text = client.job_log(repo, int(run), idx)
        if text is None:
            out += ["", f"— job {idx} {name}: log not available to the token (open the run page)"]
            continue
        text = _ANSI.sub("", text)
        tail = text[-C.FORGE_CI_LOG_TAIL_CHARS:]
        out += ["", f"— job {idx} {name} (last {len(tail)} of {len(text)} chars):", tail]
    return "\n".join(out)


def milestones_text(client: ForgeIssuesClient, repo: str) -> str:
    ms = read_milestones(client, repo)
    if not ms:
        return f"{repo}: no open milestones"
    return "\n".join([f"{repo}: {len(ms)} open milestone(s)"] + [
        f"{milestone_label(m)}" + (f" · due {m['due']}" if m["due"] else "") + f" · {m['url']}" for m in ms])
