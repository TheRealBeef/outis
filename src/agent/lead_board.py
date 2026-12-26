"""Overview / Plan tab read model of a lead run.

From run state only, no model: progress, the summary line, Now, Since you last looked, the board columns,
step detail and outputs. ``decorate`` is pure (the browser tests build their mock views with it); ``outputs``,
``seen_at``, ``mark_seen`` and ``detail`` read the database.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from src.constants import (LEAD_BOARD_COLUMNS, LEAD_DETAIL_LINES, LEAD_OUTPUTS_MAX, LEAD_OUTPUTS_SHOWN,
                           LEAD_SINCE_MAX, LEAD_STATE_WORDS, LEAD_SUB_WEIGHT)
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

ACTIVE_LOOKS = ("running", "needs_you", "checking")
LINE_ORDER = ("needs_you", "stuck", "running", "checking", "queued", "todo", "done", "failed", "stopped")


def ts(value: Any) -> Optional[float]:
    """Epoch seconds of an ISO time ("…Z", offset or naive UTC), a datetime or a number; None if unreadable."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def iso(epoch: Optional[float]) -> Optional[str]:
    if epoch is None:
        return None
    return datetime.fromtimestamp(epoch, timezone.utc).replace(tzinfo=None).isoformat() + "Z"


# ── progress ──────────────────────────────────────────────────────────────

def sub_counts(step: Dict[str, Any]) -> tuple:
    """(done, total) sub-steps of the workers shown in full under the step (their own plans)."""
    done = total = 0
    for w in step.get("workers") or []:
        sp = w.get("subplan") or {}
        t = int(sp.get("total") or len(sp.get("steps") or []))
        if t > 0:
            total += t
            done += min(t, int(sp.get("done") or 0))
    return done, total


def step_fraction(step: Dict[str, Any]) -> float:
    """1 ticked; with sub-steps LEAD_SUB_WEIGHT x their share; being checked LEAD_SUB_WEIGHT; else 0."""
    if step.get("done"):
        return 1.0
    done, total = sub_counts(step)
    if total:
        return LEAD_SUB_WEIGHT * done / total
    if step.get("look") == "checking" or step.get("state") == "checking":
        return LEAD_SUB_WEIGHT
    return 0.0


def progress(steps: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Each lead step weighs the same: ``{value 0..1, percent, done, total}``."""
    if not steps:
        return {"value": 0.0, "percent": 0, "done": 0, "total": 0}
    value = sum(step_fraction(s) for s in steps) / len(steps)
    return {"value": round(value, 4), "percent": int(round(value * 100)),
            "done": sum(1 for s in steps if s.get("done")), "total": len(steps)}


def counts(steps: List[Dict[str, Any]]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for s in steps:
        k = s.get("look") or ("done" if s.get("done") else "todo")
        out[k] = out.get(k, 0) + 1
    return out


def summary_line(steps: List[Dict[str, Any]], questions: int = 0, changes: int = 0) -> str:
    """"2 steps in progress, 1 waiting to start, 1 done · 1 question for you"."""
    c = counts(steps)
    parts = []
    for k in LINE_ORDER:
        n = c.get(k)
        if not n:
            continue
        word = LEAD_STATE_WORDS.get(k, k)
        parts.append(f"{n} {'step' if n == 1 else 'steps'} {word}" if not parts else f"{n} {word}")
    line = ", ".join(parts)
    asks = []
    if questions:
        asks.append(f"{questions} question{'s' if questions != 1 else ''} for you")
    if changes:
        asks.append(f"{changes} plan change{'s' if changes != 1 else ''} to approve")
    return " · ".join(x for x in (line, ", ".join(asks)) if x)


# ── Now ───────────────────────────────────────────────────────────────────

def moved_at(w: Dict[str, Any]) -> Optional[float]:
    """Newest of the worker's own write and its plan's."""
    times = [ts(w.get(k)) for k in ("updated_at", "ended_at", "started_at", "created_at")]
    times.append(ts((w.get("subplan") or {}).get("updated_at")))
    times = [t for t in times if t is not None]
    return max(times) if times else None


def _now_worker(w: Dict[str, Any]) -> Dict[str, Any]:
    sp = w.get("subplan") or {}
    total = int(sp.get("total") or len(sp.get("steps") or []))
    return {"id": w.get("id"), "label": w.get("label") or "", "name": w.get("name") or "",
            "look": w.get("look") or "", "line": w.get("last_line") or "", "session_id": w.get("session_id") or "",
            "sub_done": int(sp.get("done") or 0) if total else 0, "sub_total": total,
            "moved_at": iso(moved_at(w))}


def now_rows(steps: List[Dict[str, Any]], other: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What happens this minute: each step in progress / being checked / needing you with its active
    workers shown under it (latest line, sub-step count, moved time); then active Other work."""
    rows = []
    for s in steps:
        if s.get("look") not in ACTIVE_LOOKS:
            continue
        ws = [_now_worker(w) for w in s.get("workers") or [] if w.get("look") in ACTIVE_LOOKS]
        if not ws:
            continue
        times = [ts(w["moved_at"]) for w in ws if w["moved_at"]]
        rows.append({"step": s.get("n"), "text": s.get("text") or "", "look": s.get("look"), "workers": ws,
                     "moved_at": iso(max(times)) if times else None})
    for w in other:
        if w.get("look") in ACTIVE_LOOKS:
            nw = _now_worker(w)
            rows.append({"step": None, "text": w.get("reason") or "", "look": w.get("look"), "workers": [nw],
                         "moved_at": nw["moved_at"]})
    return rows


# ── board ─────────────────────────────────────────────────────────────────

def column_of(look: str) -> str:
    for key, _title, looks in LEAD_BOARD_COLUMNS:
        if look in looks:
            return key
    return LEAD_BOARD_COLUMNS[0][0]


def board(steps: List[Dict[str, Any]], other: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Columns To do / In progress / Being checked / Done; cards ``{step: n}`` (lead steps in plan order)
    then ``{worker: id}`` (Other work, start order)."""
    cols = [{"key": k, "title": t, "cards": []} for k, t, _ in LEAD_BOARD_COLUMNS]
    at = {c["key"]: c for c in cols}
    for s in steps:
        at[column_of(s.get("look") or "todo")]["cards"].append({"step": s.get("n")})
    for w in other:
        at[column_of(w.get("look") or "todo")]["cards"].append({"worker": w.get("id")})
    return cols


# ── since you last looked ─────────────────────────────────────────────────

def first_line(text: Any, limit: int = 200) -> str:
    line = next((ln.strip() for ln in str(text or "").splitlines() if ln.strip()), "")
    from core.text_clip import clip
    return clip(line, limit)


def since(run: Dict[str, Any], steps: List[Dict[str, Any]], outputs: List[Dict[str, Any]],
          seen: Optional[float]) -> Dict[str, Any]:
    """Steps ticked, workers ended, the report and outputs after ``seen`` (None: since the run started)."""
    mark = seen if seen is not None else ts(run.get("started_at"))
    items = []
    for s in steps:
        t = ts(s.get("done_at"))
        if s.get("done") and t is not None and (mark is None or t > mark):
            items.append({"kind": "step", "step": s.get("n"), "text": s.get("text") or "", "at": iso(t)})
    for w in run.get("workers") or []:
        t = ts(w.get("ended_at"))
        if w.get("status") in ("checking", "done", "failed", "stopped") and t is not None and (mark is None or t > mark):
            items.append({"kind": "worker", "label": w.get("label") or "", "name": w.get("name") or "",
                          "look": w.get("look") or w.get("status"), "session_id": w.get("session_id") or "",
                          "text": w.get("result_line") or w.get("last_line") or "", "at": iso(t)})
    rep = run.get("last_report") or {}
    t = ts(rep.get("at"))
    if t is not None and (mark is None or t > mark):
        items.append({"kind": "report", "text": rep.get("summary") or rep.get("title") or "", "at": iso(t)})
    items.sort(key=lambda x: ts(x["at"]) or 0, reverse=True)
    new_out = [o for o in outputs if mark is None or (ts(o.get("at")) or 0) > mark]
    return {"seen_at": iso(seen), "items": items[:LEAD_SINCE_MAX], "more": max(0, len(items) - LEAD_SINCE_MAX),
            "outputs": len(new_out)}


# ── the view ──────────────────────────────────────────────────────────────

def decorate(view: Dict[str, Any], *, seen: Optional[float] = None,
             outputs: Optional[Dict[str, Any]] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Add ``state_words``, ``summary``, ``now``, ``since``, ``board``, ``outputs``, ``server_now`` to a lead
    view (route ``_lead_view``); steps get ``sub_done`` / ``sub_total`` / ``moved_at``, workers ``moved_at``.
    Pure: ``seen`` = the user's marker (epoch), ``outputs`` = ``outputs()``'s result."""
    view["state_words"] = dict(LEAD_STATE_WORDS)
    view["server_now"] = iso(now if now is not None else datetime.now(timezone.utc).timestamp())
    out = outputs or {"items": [], "total": 0}
    view["outputs"] = {"items": out.get("items", [])[:LEAD_OUTPUTS_SHOWN], "total": int(out.get("total") or 0)}
    run, plan = view.get("run"), view.get("plan")
    steps = (plan or {}).get("steps") or [] if run else []
    other = (plan or {}).get("other") or [] if run else []
    ended = bool(run) and run.get("status") != "active"
    for s in steps:
        if ended and s.get("look") in ("stuck", "needs_you"):
            s["look"] = "stopped"
        d, t = sub_counts(s)
        s["sub_done"], s["sub_total"] = d, t
        times = [moved_at(w) for w in s.get("workers") or []] + [ts(s.get("done_at"))]
        times = [x for x in times if x is not None]
        s["moved_at"] = iso(max(times)) if times else None
        for w in s.get("workers") or []:
            w["moved_at"] = iso(moved_at(w))
    for w in other:
        w["moved_at"] = iso(moved_at(w))
    if run:
        for w in run.get("workers") or []:
            w.setdefault("look", "needs_you" if w.get("status") == "blocked" else w.get("status"))
    live = bool(run) and not ended
    questions = sum(1 for q in (run or {}).get("waiting") or [] if q.get("status") == "open") if live else 0
    pending = 1 if ((plan or {}).get("pending_change") or {}).get("status") == "pending" and run else 0
    prog = progress(steps)
    view["summary"] = {**prog, "counts": counts(steps), "questions": questions, "changes": pending,
                       "line": summary_line(steps, questions, pending) if steps else ""}
    view["now"] = now_rows(steps, other) if run and run.get("status") == "active" else []
    view["since"] = since(run, steps, out.get("items", []), seen) if run else {"seen_at": iso(seen), "items": [],
                                                                               "more": 0, "outputs": 0}
    view["board"] = board(steps, other) if steps or other else []
    return view


# ── seen marker ───────────────────────────────────────────────────────────

def seen_at(owner: Any, project_id: str) -> Optional[float]:
    from core.database import Project, SessionLocal
    with SessionLocal() as db:
        row = db.query(Project.overview_seen_at).filter(Project.id == project_id).first()
        return ts(row[0]) if row and row[0] else None


def mark_seen(owner: Any, project_id: str, at: Any = None) -> Optional[float]:
    """Marker = ``at`` (the view's ``server_now`` the user saw; never later than now, never backwards)."""
    from core.database import Project, SessionLocal
    now = datetime.now(timezone.utc).timestamp()
    t = ts(at)
    t = now if t is None or t > now else t
    with SessionLocal() as db:
        row = db.query(Project).filter(Project.id == project_id).first()
        if row is None:
            return None
        old = ts(row.overview_seen_at)
        if old is None or t > old:
            row.overview_seen_at = datetime.fromtimestamp(t, timezone.utc).replace(tzinfo=None)
            db.commit()
            return t
        return old


# ── outputs ───────────────────────────────────────────────────────────────

def _files_href(project_id: str) -> str:
    return "#open=projects&id=" + quote(str(project_id or ""), safe="") + "&tab=files"


def outputs(owner: Any, project_id: str, workers: List[Dict[str, Any]], *,
            limit: int = LEAD_OUTPUTS_MAX) -> Dict[str, Any]:
    """Everything the run's workers produced, newest first: wiki pages changed (vault history by chat), files
    written (their turns' file diffs), documents created / edited (versions by their turns' messages).
    ``{items: [{kind, label, path, href, change, at, worker, name, session_id, steps}], total}``."""
    by_sid = {w["session_id"]: w for w in workers if w.get("session_id")}
    if not by_sid:
        return {"items": [], "total": 0}
    items: List[Dict[str, Any]] = []
    try:
        items += _page_outputs(owner, list(by_sid))
    except Exception:
        logger.debug("lead outputs: pages not read", exc_info=True)
    try:
        items += _message_outputs(project_id, list(by_sid))
    except Exception:
        logger.debug("lead outputs: files / documents not read", exc_info=True)
    for it in items:
        w = by_sid.get(it.pop("_sid", "")) or {}
        it.update(worker=w.get("label") or "", name=w.get("name") or "", session_id=w.get("session_id") or "",
                  steps=list(w.get("steps") or []))
    items.sort(key=lambda x: ts(x.get("at")) or 0, reverse=True)
    return {"items": items[:max(1, int(limit))], "total": len(items)}


def _page_outputs(owner: Any, sids: List[str]) -> List[Dict[str, Any]]:
    from src.automations.run_changes import _page_href
    from src.constants import VAULT_PLANS_FOLDER
    from src.vault import history as vault_history
    out = []
    for p in vault_history.session_changes(owner, sids):
        path = p.get("path") or ""
        ops = [o for o in p.get("ops") or [] if o != "baseline"]
        if not path or not ops or path.split("/", 1)[0] == VAULT_PLANS_FOLDER:
            continue
        change = "deleted" if ops[-1] == "delete" else ("created" if ops[0] in ("create", "new") else "edited")
        out.append({"kind": "page", "label": path.rsplit("/", 1)[-1].removesuffix(".md"), "path": path,
                    "change": change, "href": "" if change == "deleted" else _page_href(path, p["id"]),
                    "at": iso(p.get("last")), "_sid": p.get("session") or ""})
    return out


def _message_outputs(project_id: str, sids: List[str]) -> List[Dict[str, Any]]:
    """Files from the chats' turn file diffs (one message query) and documents from their versions (one join)."""
    from core.database import ChatMessage, Document, DocumentVersion, SessionLocal
    with SessionLocal() as db:
        rows = (db.query(ChatMessage.session_id, ChatMessage.meta_data, ChatMessage.timestamp)
                .filter(ChatMessage.session_id.in_(sids), ChatMessage.role == "assistant",
                        ChatMessage.meta_data.like('%"diff"%')).all())
        docs = (db.query(DocumentVersion.document_id, DocumentVersion.version_number, DocumentVersion.created_at,
                         Document.title, ChatMessage.session_id)
                .join(Document, Document.id == DocumentVersion.document_id)
                .join(ChatMessage, ChatMessage.id == DocumentVersion.source_msg)
                .filter(ChatMessage.session_id.in_(sids)).all())
    files: Dict[tuple, Dict[str, Any]] = {}
    for sid, raw, at in rows:
        try:
            meta = loads_or(raw, {})
        except (TypeError, ValueError):
            continue
        for ev in (meta.get("tool_events") or []) if isinstance(meta, dict) else []:
            diff = ev.get("diff") if isinstance(ev, dict) else None
            if not isinstance(diff, dict) or not diff.get("text"):
                continue
            path = ""
            try:
                args = json.loads(ev.get("command") or "{}")
                if isinstance(args, dict):
                    path = str(args.get("path") or args.get("file_path") or "")
            except (TypeError, ValueError):
                pass
            path = path or str(diff.get("file") or "file")
            t = ts(at)
            cur = files.get((sid, path))
            if cur is None:
                files[(sid, path)] = cur = {"kind": "file", "label": path.rsplit("/", 1)[-1], "path": path,
                                            "change": "created" if diff.get("new_file") else "edited",
                                            "href": _files_href(project_id), "at": iso(t), "_sid": sid}
            elif diff.get("new_file"):
                cur["change"] = "created"
            if t is not None and (ts(cur["at"]) or 0) < t:
                cur["at"] = iso(t)
    docmap: Dict[str, Dict[str, Any]] = {}
    for doc_id, num, at, title, sid in docs:
        d = docmap.get(doc_id)
        t = ts(at)
        if d is None:
            d = docmap[doc_id] = {"kind": "document", "label": title or "Untitled", "path": "",
                                  "change": "edited", "href": "#document-" + quote(str(doc_id), safe=""),
                                  "at": iso(t), "_sid": sid, "_low": num}
        d["_low"] = min(d["_low"], num)
        if t is not None and (ts(d["at"]) or 0) < t:
            d["at"] = iso(t)
    for d in docmap.values():
        if d.pop("_low") <= 1:
            d["change"] = "created"
    return list(files.values()) + list(docmap.values())


# ── step detail ───────────────────────────────────────────────────────────

def _latest_lines(db, session_id: str, n: int = LEAD_DETAIL_LINES) -> List[str]:
    from core.database import ChatMessage
    rows = (db.query(ChatMessage.content).filter(ChatMessage.session_id == session_id, ChatMessage.role == "assistant")
            .order_by(ChatMessage.timestamp.desc()).limit(n * 3).all())
    out = []
    for (content,) in rows:
        line = first_line(content)
        if line and line not in out:
            out.append(line)
        if len(out) >= n:
            break
    return out


def _turns(db, session_id: str) -> int:
    from core.database import ChatGoal
    return sum(int(g.turns or 0) for g in db.query(ChatGoal.turns).filter(ChatGoal.session_id == session_id).all())


def lead_talk(row) -> List[Dict[str, Any]]:
    """Worker <-> lead messages of a worker row (oldest first)."""
    if row is None:
        return []
    from src.agent.lead import talk_of
    return talk_of(row)


def detail(owner: Any, project_id: str, view: Dict[str, Any], *, step: Optional[int] = None,
           worker: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Step panel of a decorated view: the step (done-check, full result) or one Other-work worker; each worker
    (latest lines, turns, hours, full result, Stop / Steer allowed) and their outputs (newest first)."""
    from core.database import LeadWorker, SessionLocal
    run, plan = view.get("run"), view.get("plan") or {}
    if not run:
        return None
    steps = plan.get("steps") or []
    head: Dict[str, Any]
    ws: List[Dict[str, Any]]
    if step is not None:
        s = next((x for x in steps if x.get("n") == step), None)
        if s is None:
            return None
        pointer_ids = {p.get("id") for p in s.get("pointers") or []}
        extra = [w for x in steps for w in x.get("workers") or [] if w.get("id") in pointer_ids]
        ws = list(s.get("workers") or []) + extra
        head = {"kind": "step", "n": s.get("n"), "text": s.get("text") or "", "check": s.get("check") or "",
                "result": s.get("result") or "", "look": s.get("look") or "", "done": bool(s.get("done")),
                "sub_done": s.get("sub_done", 0), "sub_total": s.get("sub_total", 0)}
    else:
        pool = [w for x in steps for w in x.get("workers") or []] + list(plan.get("other") or [])
        w = next((x for x in pool if x.get("id") == worker), None)
        if w is None:
            return None
        ws = [w]
        head = {"kind": "worker", "n": None, "text": w.get("reason") or ("step removed" if w.get("removed") else ""),
                "check": w.get("check") or "", "result": "", "look": w.get("look") or "", "done": False,
                "sub_done": 0, "sub_total": 0}
    active = run.get("status") == "active"
    with SessionLocal() as db:
        full = {r.id: r for r in db.query(LeadWorker).filter(LeadWorker.id.in_([w.get("id") for w in ws])).all()}
        rows = []
        for w in ws:
            r = full.get(w.get("id"))
            start, end = ts(w.get("started_at")), ts(w.get("ended_at"))
            nowt = datetime.now(timezone.utc).timestamp()
            hours = round(max(0.0, ((end or nowt) - start) / 3600), 2) if start else 0.0
            status = w.get("status") or ""
            rows.append({"id": w.get("id"), "label": w.get("label") or "", "name": w.get("name") or "",
                         "status": status, "look": w.get("look") or "", "session_id": w.get("session_id") or "",
                         "goal": w.get("goal") or "", "check": w.get("check") or "",
                         "result": (r.result if r is not None else "") or "",
                         "lines": _latest_lines(db, w.get("session_id") or ""),
                         "turns": _turns(db, w.get("session_id") or ""), "hours": hours,
                         "moved_at": w.get("moved_at") or iso(moved_at(w)), "subplan": w.get("subplan"),
                         "can_stop": active and status in ("queued", "running", "blocked"),
                         "can_steer": active and status in ("running", "blocked"),
                         "talk": lead_talk(r)})
    mine = {w.get("session_id") for w in ws}
    outs = outputs(owner, project_id, [w for w in run.get("workers") or [] if w.get("session_id") in mine])
    return {"head": head, "workers": rows, "outputs": outs, "state_words": dict(LEAD_STATE_WORDS)}
