"""Git state of the repos on each machine (branch, ahead / behind its upstream, uncommitted, last commit).
Read-only, admin button / view only; never an agent tool.

Two routes, one shape (``GitState``: ``{path, ok, error, branch, detached, upstream, ahead, behind,
uncommitted, untracked, last_commit: {sha, at, subject} | None, checked_at}``):

- A PC with the guard: guard verb ``git-state`` (only when its file sets ``allow_git_state: true``); the guard
  reads only the folders its owner listed (session cwds + ``repos``), Outis never sends a path.
- The Run on host machine (``run_on_host``): the project locations on it, read in one call over the Run on
  host SSH with a fixed script (paths quoted). The agent's outside-run policy does not count git as a read
  (repo config can run programs), so this is not an agent call at all: the app runs it for an admin's view,
  with fsmonitor, hooks, signatures, pager and every configured filter driver switched off.

Ahead / behind compare with the remote-tracking branch as of the last fetch (no fetch is run).
Cached per (machine, path) for ``MACHINES_GIT_STATE_TTL_SECONDS``; an offline machine keeps its last state.
"""
from __future__ import annotations

import asyncio
import re
import shlex
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from core.timefmt import iso_utc, now_iso
from src.constants import (MACHINES_GIT_HOST_TIMEOUT_SECONDS, MACHINES_GIT_STATE_MAX_REPOS,
                           MACHINES_GIT_STATE_TTL_SECONDS, MACHINES_GIT_SUBJECT_MAX,
                           MACHINES_GUARD_LIST_TTL_SECONDS)
from src.machines import launcher, store

_REPOS: Dict[Tuple[str, str], Dict[str, Any]] = {}
_MACHINE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_LOCKS: Dict[str, asyncio.Lock] = {}


def parse_status(text: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"branch": "", "detached": False, "upstream": "", "ahead": None, "behind": None,
                           "uncommitted": 0, "untracked": 0, "oid": ""}
    for ln in text.splitlines():
        if ln.startswith("# branch.oid "):
            out["oid"] = ln[13:].strip()
        elif ln.startswith("# branch.head "):
            head = ln[14:].strip()
            out["detached"] = head == "(detached)"
            out["branch"] = "" if out["detached"] else head
        elif ln.startswith("# branch.upstream "):
            out["upstream"] = ln[18:].strip()
        elif ln.startswith("# branch.ab "):
            m = re.fullmatch(r"\+(\d+) -(\d+)", ln[12:].strip())
            if m:
                out["ahead"], out["behind"] = int(m.group(1)), int(m.group(2))
        elif ln[:2] in ("1 ", "2 ", "u "):
            out["uncommitted"] += 1
        elif ln.startswith("? "):
            out["untracked"] += 1
    return out


def _clip(text: Any, n: int) -> str:
    return "".join(c for c in str(text or "") if c >= " " or c == "\t")[:n]


def clean_state(raw: Any, path: str) -> Dict[str, Any]:
    """Guard / script reply -> GitState with plain types only (the reply is the PC's word, not trusted)."""
    raw = raw if isinstance(raw, dict) else {}
    out: Dict[str, Any] = {"path": path, "ok": raw.get("ok") is True, "error": _clip(raw.get("error"), 300),
                           "checked_at": now_iso()}
    if not out["ok"]:
        return out
    num = (lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 10 ** 7 else None)
    out.update(branch=_clip(raw.get("branch"), 200), detached=raw.get("detached") is True,
               upstream=_clip(raw.get("upstream"), 200), ahead=num(raw.get("ahead")), behind=num(raw.get("behind")),
               uncommitted=num(raw.get("uncommitted")) or 0, untracked=num(raw.get("untracked")) or 0)
    lc = raw.get("last_commit")
    if isinstance(lc, dict) and re.fullmatch(r"[0-9a-f]{7,64}", str(lc.get("sha") or "")) \
            and isinstance(lc.get("at"), int) and not isinstance(lc.get("at"), bool) and 0 < lc["at"] < 2 ** 40:
        out["last_commit"] = {"sha": lc["sha"], "at": iso_utc(datetime.fromtimestamp(lc["at"], timezone.utc),
                                                              timespec="seconds"),
                              "subject": _clip(lc.get("subject"), MACHINES_GIT_SUBJECT_MAX)}
    else:
        out["last_commit"] = None
    return out


_HOST_FN = r"""export LC_ALL=C GIT_TERMINAL_PROMPT=0 GIT_OPTIONAL_LOCKS=0
g() {
  printf '@@repo %s\n' "$1"
  cd -- "$2" 2>/dev/null || { echo '@@err folder does not exist'; return; }
  [ "$(git rev-parse --is-inside-work-tree 2>/dev/null)" = true ] || { echo '@@err not a git work tree'; return; }
  o=(--no-pager -c core.fsmonitor=false -c core.hooksPath=/dev/null -c log.showSignature=false)
  while IFS= read -r k; do
    case "$k" in *=*) echo "@@err repo config has a filter git can't switch off for a read"; return;; esac
    [ -n "$k" ] && o+=(-c "$k=")
  done < <(git "${o[@]}" config --name-only --get-regexp '^filter\..*\.(clean|smudge|process)$' 2>/dev/null)
  echo '@@status'
  git "${o[@]}" status --porcelain=v2 --branch --untracked-files=normal --ignore-submodules=all 2>/dev/null \
    || { echo '@@err git status failed'; return; }
  echo '@@log'
  git "${o[@]}" log -1 --no-show-signature --format='%H%x1f%ct%x1f%s' 2>/dev/null
  echo '@@end'
}
"""


def host_script(paths: List[str]) -> str:
    lines = [_HOST_FN]
    for i, p in enumerate(paths):
        lines.append(f"g {i} {shlex.quote(p)}")
    return "\n".join(lines) + "\n"


def parse_host_output(text: str, paths: List[str]) -> List[Dict[str, Any]]:
    blocks: Dict[int, Dict[str, Any]] = {}
    cur: Optional[Dict[str, Any]] = None
    part = ""
    for ln in text.splitlines():
        if ln.startswith("@@repo "):
            idx = ln[7:].strip()
            cur = {"status": [], "log": [], "err": "", "end": False} if idx.isdigit() else None
            if cur is not None:
                blocks[int(idx)] = cur
            part = ""
        elif cur is None:
            continue
        elif ln.startswith("@@err "):
            cur["err"] = ln[6:]
        elif ln in ("@@status", "@@log"):
            part = ln[2:]
        elif ln == "@@end":
            cur["end"] = True
            part = ""
        elif part:
            cur[part].append(ln)
    out = []
    for i, p in enumerate(paths):
        b = blocks.get(i)
        if b is None:
            out.append(clean_state({"ok": False, "error": "no answer for this folder"}, p))
            continue
        if b["err"] or not b["end"]:
            out.append(clean_state({"ok": False, "error": b["err"] or "read cut short"}, p))
            continue
        info = parse_status("\n".join(b["status"]))
        oid = info.pop("oid")
        last = None
        parts = ("\n".join(b["log"])).split("\x1f")
        if oid not in ("", "(initial)") and len(parts) == 3 and parts[1].strip().isdigit():
            last = {"sha": parts[0].strip(), "at": int(parts[1].strip()), "subject": parts[2]}
        out.append(clean_state({"ok": True, **info, "last_commit": last}, p))
    return out


async def _read_host(paths: List[str]) -> Tuple[str, str, List[Dict[str, Any]]]:
    from src.sandbox.remote_shell import host_profile, run_remote
    prof = host_profile()
    if not prof:
        return "error", "Run on host is not set up (OUTIS_HOST_SHELL_SSH_TARGET).", []
    if not paths:
        return "ok", "", []
    res = await run_remote(host_script(paths), tool="bash", timeout=MACHINES_GIT_HOST_TIMEOUT_SECONDS,
                           profile={**prof, "workdir": "", "label": "host"}, raw=True)
    text = str(res.get("output") or "")
    if res.get("error") and "@@repo" not in text:
        return "error", _clip(res.get("error"), 300), []
    return "ok", "", parse_host_output(text, paths)


async def _read_guard(owner: Any, name: str) -> Tuple[str, str, List[Dict[str, Any]]]:
    try:
        reply = await launcher.call(owner, name, "git-state")
    except launcher.MachineError as exc:
        off = exc.extra.get("code") == "refused" and "allow_git_state" in str(exc)
        return ("off" if off else "error"), str(exc), []
    repos = []
    for r in (reply.get("repos") or [])[:MACHINES_GIT_STATE_MAX_REPOS]:
        if isinstance(r, dict) and isinstance(r.get("path"), str) and r["path"].startswith("/"):
            st = clean_state(r, _clip(r["path"], 4096))
            st["name"] = _clip(r.get("name"), 64)
            repos.append(st)
    return "ok", "", repos


async def machine_repos(owner: Any, name: str, *, refresh: str = "stale") -> Dict[str, Any]:
    """``{machine, source, state, message, repos, checked_at}``; ``refresh`` = stale | force | never."""
    m = store.get(name)
    if m is None:
        raise launcher.MachineError(404, f"No machine named {name}.")
    source = "host" if m["run_on_host"] else "guard"
    lock = _LOCKS.setdefault(m["name"], asyncio.Lock())
    async with lock:
        hit = _MACHINE.get(m["name"])
        fresh = hit and time.monotonic() - hit[0] < MACHINES_GIT_STATE_TTL_SECONDS
        if refresh == "never" or (refresh == "stale" and fresh):
            if hit:
                return dict(hit[1])
            return {"machine": m["name"], "source": source, "state": "unknown", "message": "", "repos": [],
                    "checked_at": ""}
        if refresh == "stale":
            from src.machines import online
            st = (await online.statuses()).get(m["name"]) or {}
            if st.get("state") == "offline":
                return ({**hit[1], "stale": True} if hit else
                        {"machine": m["name"], "source": source, "state": "offline",
                         "message": f"{m['name']} is offline.", "repos": [], "checked_at": ""})
        if source == "host":
            from src.projects import code as project_code
            paths = sorted({loc["path"] for loc in await asyncio.to_thread(project_code.locations_of, owner,
                                                                              machine=m["name"])})
            state, message, repos = await _read_host(paths[:MACHINES_GIT_STATE_MAX_REPOS])
        elif not m["ssh_target"]:
            state, message, repos = "off", "No SSH target and not the Run on host machine.", []
        else:
            state, message, repos = await _read_guard(owner, m["name"])
        for r in repos:
            _REPOS[(m["name"], r["path"])] = r
        summary = {"machine": m["name"], "source": source, "state": state, "message": message, "repos": repos,
                   "checked_at": now_iso()}
        _MACHINE[m["name"]] = (time.monotonic(), summary)
        return dict(summary)


def _norm(path: str) -> str:
    return path.rstrip("/") or "/"


def cached_for(machine: str, path: str) -> Optional[Dict[str, Any]]:
    """Last known GitState of ``path`` on ``machine`` (no network)."""
    want = _norm(str(path or ""))
    for (mach, p), st in _REPOS.items():
        if mach == machine and _norm(p) == want:
            return dict(st)
    return None


def forget(machine: str = "") -> None:
    for key in [k for k in _REPOS if not machine or k[0] == machine]:
        _REPOS.pop(key, None)
    for key in [k for k in _MACHINE if not machine or k == machine]:
        _MACHINE.pop(key, None)


_LISTS: Dict[str, Tuple[float, Dict[str, Any]]] = {}


async def guard_list(owner: Any, name: str, *, fresh: bool = False) -> Dict[str, Any]:
    hit = _LISTS.get(name)
    if hit and not fresh and time.monotonic() - hit[0] < MACHINES_GUARD_LIST_TTL_SECONDS:
        return hit[1]
    reply = await launcher.call(owner, name, "list")
    _LISTS[name] = (time.monotonic(), reply)
    return reply


def forget_list(name: str = "") -> None:
    if name:
        _LISTS.pop(name, None)
    else:
        _LISTS.clear()


def actions_of(reply: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for a in reply.get("actions") or []:
        if isinstance(a, dict) and isinstance(a.get("action"), str) and launcher._ACTION.fullmatch(a["action"]):
            out.append({"action": a["action"], "mode": "tmux" if a.get("mode") == "tmux" else "capture",
                        "cwd": _clip(a.get("cwd"), 4096), "running": a.get("running") is True})
    return out


async def project_view(owner: Any, pid: str, *, refresh: str = "never") -> Dict[str, Any]:
    """``{locations: [{id, machine, path, online, git}], actions: [{machine, action, mode, cwd, running,
    location_id}]}`` for project ``pid`` (owner-checked by ``get_code``)."""
    from src.machines import online
    from src.projects import code as project_code
    code = await asyncio.to_thread(project_code.get_code, owner, pid)
    locs = [l for l in code.get("locations") or [] if l.get("machine")]
    known = {m["name"]: m for m in await asyncio.to_thread(store.all_machines)}
    status = await online.statuses() if locs else {}
    machines = sorted({l["machine"] for l in locs if l["machine"] in known})
    if refresh != "never":
        await asyncio.gather(*(machine_repos(owner, n, refresh=refresh) for n in machines
                               if (status.get(n) or {}).get("state") != "offline"), return_exceptions=True)
    actions: List[Dict[str, Any]] = []
    for n in machines:
        m = known[n]
        if not (m["ssh_target"] and m["key"]) or (status.get(n) or {}).get("state") == "offline":
            continue
        try:
            reply = await guard_list(owner, n)
        except launcher.MachineError:
            continue
        for a in actions_of(reply):
            home = next((l for l in locs if l["machine"] == n and project_code.path_inside(a["cwd"], l["path"])),
                        None)
            if home:
                actions.append({"machine": n, **a, "location_id": home.get("id")})
    return {"locations": [{"id": l.get("id"), "machine": l["machine"], "path": l.get("path") or "",
                           "online": status.get(l["machine"]), "git": cached_for(l["machine"], l.get("path") or "")}
                          for l in locs],
            "actions": actions}
