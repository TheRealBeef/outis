"""What each done plan step changed."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

STEP_RESULTS_MAX = 40
_DIFF_TEXT_MAX = 20_000


def _turns(db, session_id: str) -> List[dict]:
    """Chat messages in order (live + compacted): [{id, role, meta, ts}]."""
    from core.database import ChatMessage, ChatMessageArchive
    rows = []
    for model in (ChatMessage, ChatMessageArchive):
        for m in db.query(model.id, model.role, model.meta_data, model.timestamp).filter(
                model.session_id == session_id).all():
            rows.append({"id": m[0], "role": m[1], "meta": m[2], "ts": m[3]})
    rows.sort(key=lambda r: (r["ts"] is None, r["ts"] or 0))
    return rows


def _turn(rows: List[dict], n: int) -> Optional[dict]:
    """Turn ``n`` (1-based): user msg id + assistant metadata."""
    seen = 0
    out = None
    for r in rows:
        if r["role"] == "user":
            seen += 1
            if out is not None:
                break
            if seen == n:
                out = {"user": r["id"], "metas": []}
            continue
        if out is not None and r["role"] == "assistant":
            meta = loads_or(r["meta"], {})
            if meta:
                out["metas"].append(meta)
    return out


def _run(rows: List[dict], run: str) -> dict:
    """Run ``run``: answer metadata, user msg it answers, write time window."""
    hits = [i for i, r in enumerate(rows) if r["role"] == "assistant" and loads_or(r["meta"], {}).get("skill_turn") == run]
    first = hits[0] if hits else len(rows)
    user = next((rows[i]["id"] for i in range(first - 1, -1, -1) if rows[i]["role"] == "user"), None)
    return {"user": user, "metas": [loads_or(rows[i]["meta"], {}) for i in hits],
            "after": rows[first - 1]["ts"] if first > 0 else None,
            "until": rows[hits[-1]]["ts"] if hits else None}
def _page_items(owner, jobs: List[str]) -> List[dict]:
    from src.vault import history as vault_history
    from src.constants import VAULT_PLANS_FOLDER
    from src.automations.run_changes import _page_href
    items: Dict[str, dict] = {}
    for job in jobs:
        try:
            pages = vault_history.job_changes(owner, job)
        except Exception:
            logger.debug("plan step results: vault history of %s not read", job, exc_info=True)
            continue
        for p in pages:
            path = p.get("path") or ""
            if not path or path.split("/", 1)[0] == VAULT_PLANS_FOLDER:
                continue
            ops = [o for o in p.get("ops") or [] if o != "baseline"]
            if not ops:
                continue
            change = "deleted" if ops[-1] == "delete" else ("created" if ops[0] in ("create", "new") else "edited")
            item = items.setdefault(p["id"], {"kind": "page", "label": path.rsplit("/", 1)[-1].removesuffix(".md"),
                                              "path": path, "change": change, "href": _page_href(path, p["id"])})
            item["change"] = change if change == "deleted" else item["change"]
            if item["href"].startswith("#open=library") and change != "deleted":
                item["diff_href"] = item["href"] + "&history=1"
    return list(items.values())


def _doc_items(db, user_msg_id: Optional[str], *, after=None, until=None) -> List[dict]:
    """Document versions of turn's user message (``after`` / ``until`` = one run's window)."""
    from core.database import Document, DocumentVersion
    if not user_msg_id:
        return []
    q = (db.query(DocumentVersion.document_id, DocumentVersion.version_number, Document.title)
         .join(Document, Document.id == DocumentVersion.document_id)
         .filter(DocumentVersion.source_msg == user_msg_id))
    if after is not None:
        q = q.filter(DocumentVersion.created_at >= after)
    if until is not None:
        q = q.filter(DocumentVersion.created_at <= until)
    rows = q.order_by(DocumentVersion.version_number).all()
    docs: Dict[str, dict] = {}
    for doc_id, num, title in rows:
        d = docs.setdefault(doc_id, {"kind": "document", "label": title or "Untitled", "change": "edited",
                                     "href": "#document-" + quote(str(doc_id), safe=""), "from": num, "to": num})
        d["to"] = num
    for d in docs.values():
        d["detail"] = f"v{d['from']}" if d["from"] == d["to"] else f"v{d['from']}-v{d['to']}"
        if d["from"] <= 1:
            d["change"] = "created"
    return list(docs.values())


def _file_items(metas: List[dict]) -> List[dict]:
    out = []
    for meta in metas:
        for ev in meta.get("tool_events") or []:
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
            label = path or str(diff.get("file") or "file")
            out.append({"kind": "file", "label": label.rsplit("/", 1)[-1], "path": path,
                        "change": "created" if diff.get("new_file") else "edited",
                        "detail": f"+{int(diff.get('added') or 0)} -{int(diff.get('removed') or 0)}",
                        "diff": str(diff["text"])[:_DIFF_TEXT_MAX]})
    return out


def step_results(owner: Any, plan: dict) -> Dict[str, Any]:
    """``{steps: {"<index>": {items, more, steps}}}`` for plan card ``plan``."""
    sid = plan.get("session_id")
    steps = plan.get("steps") or []
    groups: Dict[tuple, List[int]] = {}
    for i, s in enumerate(steps):
        if not s.get("done"):
            continue
        run, t = s.get("done_run"), s.get("done_turn")
        if isinstance(run, str) and run:
            groups.setdefault(("run", run), []).append(i)
        elif isinstance(t, int) and t > 0:
            groups.setdefault(("turn", t), []).append(i)
    out: Dict[str, Any] = {}
    if not sid or not groups:
        return {"steps": out}
    from core.database import SessionLocal
    with SessionLocal() as db:
        rows = _turns(db, sid)
        for (kind, key), idxs in groups.items():
            if kind == "run":
                turn = _run(rows, key)
                jobs = [key]
                docs = _doc_items(db, turn["user"], after=turn["after"], until=turn["until"])
            else:
                turn = _turn(rows, key)
                if turn is None:
                    continue
                jobs = [m.get("skill_turn") for m in turn["metas"] if isinstance(m.get("skill_turn"), str)]
                docs = _doc_items(db, turn["user"])
            items = _page_items(owner, jobs) + docs + _file_items(turn["metas"])
            if not items:
                continue
            entry = {"steps": idxs, "items": items[:STEP_RESULTS_MAX], "more": max(0, len(items) - STEP_RESULTS_MAX)}
            entry["run" if kind == "run" else "turn"] = key
            out[str(idxs[-1])] = entry
    return {"steps": out}
