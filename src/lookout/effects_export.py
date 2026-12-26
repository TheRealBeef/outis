"""Lookout effects export for analysis: scrubbed zip (cards.jsonl, summary.json, trends.json, README.md).

Admin only (src/lookout/routes.py). Uncompacted rows in the period are compacted first when
the setting is on.
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import time
import uuid
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from src.lookout import effects
from src.trust.net_class import ip_literal, norm_host

logger = logging.getLogger(__name__)


_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_URL = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.\-]{1,15}://[^\s<>\"'`)\]]+")
_PATH = re.compile(r"(?:/home/[^/\s'\"`]+|/Users/[^/\s'\"`]+|/root(?=[/\s'\"`]|$)|[A-Za-z]:\\Users\\[^\\\s'\"`]+)"
                   r"(?:[/\\][^\s'\"`)\]]*)?")
_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{1,4}:){3,7}[0-9A-Fa-f]{1,4}(?![\w:])")
_TOKEN = re.compile(r"(?<![\w\-])(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{32,}(?![\w\-])")
_PHONE = re.compile(r"(?<![\w+\[])\+?\(?\d[\d \t().\-]{6,}\d(?![\w])")
_DATE_START = re.compile(r"\d{4}-\d{2}-\d{2}")
_DIGITS = re.compile(r"(?<![\w\[])\d{7,}(?![\w])")


class Scrubber:
    """PII scrub with consistent pseudonyms within one export."""

    def __init__(self, *, users: Iterable[str] = (), people: Iterable[Iterable[str]] = (),
                 orgs: Iterable[Iterable[str]] = ()):
        self._seen: Dict[str, Dict[str, int]] = defaultdict(dict)
        self._ci: Dict[str, Tuple[str, str]] = {}
        self._cs: Dict[str, Tuple[str, str]] = {}
        for cls, groups in (("USER", [[u] for u in users]), ("PERSON", people), ("ORG", orgs)):
            for group in groups:
                surfaces = [" ".join(str(s or "").split()) for s in group]
                surfaces = [s for s in surfaces if len(s) >= 3]
                if not surfaces:
                    continue
                key = surfaces[0].lower()
                for s in surfaces:
                    if cls == "USER" or " " in s:
                        self._ci.setdefault(s.lower(), (cls, key))
                    else:
                        self._cs.setdefault(s, (cls, key))
                        self._cs.setdefault(s[:1].upper() + s[1:], (cls, key))
        self._ci_re = self._alt(self._ci, re.I)
        self._cs_re = self._alt(self._cs, 0)

    @staticmethod
    def _alt(names: Dict[str, Any], flags: int) -> Optional[re.Pattern]:
        if not names:
            return None
        body = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
        return re.compile(rf"(?<![\w@])(?:{body})(?![\w])", flags)

    def pseudo(self, cls: str, key: str) -> str:
        seen = self._seen[cls]
        if key not in seen:
            seen[key] = len(seen) + 1
        return f"[{cls} {seen[key]}]"

    def user(self, owner: Any) -> str:
        return self.pseudo("USER", str(owner or "").lower()) if owner else "[USER none]"

    def _url(self, m: re.Match) -> str:
        url = m.group(0)
        scheme = url.split(":", 1)[0].lower()
        host = re.sub(r"^[a-z][a-z0-9+.\-]*://(?:[^@/]*@)?", "", url, flags=re.I).split("/", 1)[0]
        host = norm_host(host.rsplit(":", 1)[0])
        ip = ip_literal(host)
        local = (host == "localhost" or host.endswith((".local", ".lan", ".internal", ".home"))
                 or (ip is not None and not ip.is_global))
        return f"[URL {self._seen_n('URL', url)} {scheme} {'local' if local else 'public'}]"

    def _seen_n(self, cls: str, key: str) -> int:
        seen = self._seen[cls]
        if key not in seen:
            seen[key] = len(seen) + 1
        return seen[key]

    def _phone(self, m: re.Match) -> str:
        s = m.group(0)
        if _DATE_START.match(s.lstrip("+(")) or sum(ch.isdigit() for ch in s) < 9:
            return s
        return self.pseudo("PHONE", re.sub(r"\D", "", s))

    def _name(self, table: Dict[str, Tuple[str, str]], lower: bool):
        def repl(m: re.Match) -> str:
            hit = table.get(m.group(0).lower() if lower else m.group(0))
            return self.pseudo(*hit) if hit else m.group(0)
        return repl

    def text(self, value: Any) -> str:
        from core.log_safety import redact_text
        out = redact_text(str(value if value is not None else ""))
        out = _EMAIL.sub(lambda m: self.pseudo("EMAIL", m.group(0).lower()), out)
        out = _URL.sub(self._url, out)
        out = _PATH.sub(lambda m: self.pseudo("PATH", m.group(0)), out)
        out = _IPV4.sub(lambda m: self.pseudo("IP", m.group(0)), out)
        out = _IPV6.sub(lambda m: self.pseudo("IP", m.group(0).lower()), out)
        out = _TOKEN.sub("[TOKEN]", out)
        if self._ci_re is not None:
            out = self._ci_re.sub(self._name(self._ci, True), out)
        if self._cs_re is not None:
            out = self._cs_re.sub(self._name(self._cs, False), out)
        out = _PHONE.sub(self._phone, out)
        out = _DIGITS.sub(lambda m: self.pseudo("NUMBER", m.group(0)), out)
        return out

    def obj(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {k: self.obj(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.obj(v) for v in value]
        return value


def known_names(usernames: Iterable[str] = ()) -> Dict[str, List]:
    """Users, entity people (name + aliases) and organisations known to the app."""
    users = {str(u) for u in usernames if u}
    people: List[List[str]] = []
    orgs: List[List[str]] = []
    try:
        from core.database import EntityIndex, LookoutDelivery, SessionLocal
        from src.entities.store import entity_dict
        with SessionLocal() as db:
            users |= {str(o) for (o,) in db.query(LookoutDelivery.owner).distinct().all() if o}
            for row in db.query(EntityIndex).all():
                try:
                    ent = entity_dict(row)
                except Exception:
                    continue
                group = [ent.get("name") or ""] + [a for a in ent.get("aliases") or [] if isinstance(a, str)]
                (orgs if ent.get("kind") == "org" else people).append(group)
                if ent.get("kind") != "org" and ent.get("org"):
                    orgs.append([str(ent["org"])])
    except Exception:
        logger.debug("lookout export: entity names not read", exc_info=True)
    return {"users": sorted(users), "people": people, "orgs": orgs}


_TERMINAL = ("accepted", "sent", "told_agent", "told_agent_live", "sent_to_chat", "ran", "failed", "dismissed",
             "stale", "trayed", "after", "dropped", "withdrawn", "undone", "restored", "deferred")


def _iso(value: Any) -> str:
    if isinstance(value, (int, float)):
        value = datetime.fromtimestamp(float(value), timezone.utc).replace(tzinfo=None)
    return value.isoformat(timespec="seconds") + "Z" if isinstance(value, datetime) else ""


def _rows(since: datetime) -> List[Any]:
    from core.database import LookoutDelivery, SessionLocal
    with SessionLocal() as db:
        rows = (db.query(LookoutDelivery).filter(LookoutDelivery.delivered_at >= since)
                .order_by(LookoutDelivery.delivered_at).all())
        db.expunge_all()
    return rows


def _corrected_msgs(owners: Iterable[str]) -> set:
    """Assistant turns the weekly review judged corrected (System Review quality weeks)."""
    out = set()
    try:
        from src.lookout import quality
        for o in owners:
            for w in quality.weeks(o):
                out |= {str(s.get("msg")) for s in w.get("worst") or [] if s.get("kind") == "corrected" and s.get("msg")}
    except Exception:
        logger.debug("lookout export: quality weeks not read", exc_info=True)
    return out


def _delivery(row, scrub: Scrubber, corrected: set) -> Dict[str, Any]:
    reaction = effects._meta(row.reaction) if row.reaction else None
    out = {"how": row.how, "sender": row.sender, "at": _iso(row.delivered_at), "round": row.round,
           "turn_n": row.turn_n, "untrusted": bool(row.untrusted), "settled": row.settled_at is not None,
           "response": row.response, "label": row.label, "label_reason": scrub.text(row.label_reason or ""),
           "compacted": row.compacted_at is not None, "corrected": bool(row.message_id) and row.message_id in corrected}
    if reaction is not None:
        if "compact" in reaction:
            out["reaction"] = scrub.obj(reaction["compact"])
        else:
            raw = dict(reaction)
            out["next_user"] = scrub.text(raw.pop("next_user", ""))
            out["signals"] = raw.pop("signals", [])
            out["reaction"] = scrub.obj(raw)
    return out


def build(since: datetime, scrub: Scrubber, *, errors: Optional[List[str]] = None, days: int = 0) -> bytes:
    """The zip (bytes)."""
    from src.lookout import log as lookout_log
    errors = errors if errors is not None else []
    cut = since.replace(tzinfo=timezone.utc).timestamp()
    rows = _rows(since)
    events = [e for e in lookout_log._read() if float(e.get("t") or 0) >= cut]
    corrected = _corrected_msgs({r.owner for r in rows} | {str(e.get("owner") or "") for e in events})
    chats: Dict[str, str] = {}

    def chat(sid: str) -> str:
        if not sid:
            return ""
        if sid not in chats:
            chats[sid] = f"[CHAT {len(chats) + 1}]"
        return chats[sid]

    cards: Dict[Tuple[str, str], Dict[str, Any]] = {}
    order: List[Tuple[str, str]] = []
    for e in events:
        ev = str(e.get("event") or "")
        cid = str(e.get("card") or "")
        if not cid or ev in lookout_log.RUN_NOTES or ev == "repeat":
            continue
        key = (str(e.get("owner") or ""), cid)
        card = cards.get(key)
        if card is None:
            card = cards[key] = {"card": cid, "user": scrub.user(key[0]), "chat": chat(str(e.get("chat") or "")),
                                 "kind": e.get("kind") or "", "where": e.get("where") or "", "text": "",
                                 "offered_at": "", "timeline": [], "deliveries": []}
            order.append(key)
        if ev in ("offered", "said"):
            card["offered_at"] = _iso(e.get("t"))
            card["text"] = card["text"] or scrub.text(e.get("text") or "")
            card["kind"] = e.get("kind") or card["kind"]
        step = {"event": ev, "at": _iso(e.get("t"))}
        if isinstance(e.get("round"), int):
            step["round"] = e["round"]
        card["timeline"].append(step)
    for r in rows:
        key = (r.owner, r.card_id)
        card = cards.get(key)
        if card is None:
            card = cards[key] = {"card": r.card_id, "user": scrub.user(r.owner), "chat": chat(r.session_id),
                                 "kind": r.kind, "where": r.area, "text": "", "offered_at": "", "timeline": [],
                                 "deliveries": []}
            order.append(key)
        card["text"] = scrub.text(r.text)
        if r.evidence and "evidence" not in card:
            card["evidence"] = scrub.obj(effects._meta(r.evidence))
        card["deliveries"].append(_delivery(r, scrub, corrected))
    summary: Dict[str, Dict[str, Any]] = {}
    lines = []
    for key in order:
        card = cards[key]
        done = [s["event"] for s in card["timeline"] if s["event"] in _TERMINAL]
        card["outcome"] = done[-1] if done else ("delivered" if card["deliveries"] else "none")
        card["used"] = any(ev in lookout_log.USED for ev in done) or bool(card["deliveries"])
        lines.append(json.dumps(card, ensure_ascii=False))
        s = summary.setdefault(f"{card['kind'] or '?'}|{card['where'] or '?'}", defaultdict(int))
        if any(st["event"] in ("offered", "said") for st in card["timeline"]):
            s["offered"] += 1
        if card["used"]:
            s["used"] += 1
        for ev in ("dismissed", "withdrawn", "stale", "dropped", "trayed", "after"):
            if ev in done:
                s[ev] += 1
        for d in card["deliveries"]:
            s["delivered"] += 1
            if d.get("response"):
                s["r_" + d["response"]] += 1
            if d.get("label"):
                s["l_" + d["label"]] += 1
            if d.get("corrected"):
                s["corrected"] += 1
    by_kind = []
    for key, counts in sorted(summary.items()):
        kind, _, where = key.partition("|")
        counts = dict(counts)
        by_kind.append({"kind": kind, "where": where, "counts": counts, "rates": effects.rates(counts)})
    summary_doc = {"period_days": days, "since": _iso(since), "made": _iso(datetime.now(timezone.utc).replace(tzinfo=None)),
                   "cards": len(lines), "deliveries": len(rows), "by_kind": by_kind, "errors": errors}
    trends_doc = {"weeks": effects.weeks(None), "note": "all users summed; counts per ISO week and 'kind|where'"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("cards.jsonl", "\n".join(lines) + ("\n" if lines else ""))
        zf.writestr("summary.json", json.dumps(summary_doc, ensure_ascii=False, indent=1))
        zf.writestr("trends.json", json.dumps(trends_doc, ensure_ascii=False, indent=1))
        zf.writestr("README.md", README)
    return buf.getvalue()


README = """# Lookout effects export

What Lookout suggested, what reached the agent, and what the agent did next. Made by
Settings > Lookout > Lookout log > Export for analysis (admin only).

## Files

- `cards.jsonl`: one JSON object per card.
  - `card` card id, `user` / `chat` pseudonyms, `kind` (hint, check, memory, ...), `where` (chat or window area)
  - `text` the card text (whole when it reached the agent; else the log's first 300 characters)
  - `offered_at`, `timeline` (Lookout log events: offered, told_agent, sent, dismissed, stale, ...),
    `outcome` (last terminal event), `used` (used or delivered)
  - `evidence` what the card rests on (reason, claim, revised quick note), when the card carried it
  - `deliveries`: one per time it reached the agent:
    - `how`: auto (Lookout told the agent with the next message), accepted / sent (the user),
      sent_to_chat (from a window look), after (note on the previous answer, the turn was over),
      live (joined a running turn at step `round`), first (quick check before the first answer),
      closing (one more step only for the note)
    - `sender` lookout / you / answer, `untrusted` (rests on outside content), `turn_n`
    - `response` from recorded structure only: tool_soon (a tool call within 2 steps of delivery),
      answer_only, stopped (user stopped the turn), no_turn (no saved turn found)
    - `label` model judgement: followed / partly / ignored / pushed_back / unclear, `label_reason`
    - `reaction`: compacted (`card`, `reaction`, `quotes`, `after`) when `compacted`, else raw:
      `from_round`, `rounds` (text / thinking per step from delivery on), `thinking` (whole turn
      when not split by step), `tools` (round, tool, args, status), `final`, `stopped`
    - `next_user` the user's next message (raw rows; in `after` when compacted), `signals`
      (tool_failed_twice:<tool>, stopped), `corrected` (System Review judged the next message a correction)
- `summary.json`: per kind / where: counts (offered, used, dismissed, withdrawn, stale, delivered,
  r_<response>, l_<label>, corrected) and rates.
- `trends.json`: weekly counts per kind / where (all users summed), as kept for the settings table.

## Scrub

Every text field went through: the app's secret redaction (keys, tokens, passwords, JWTs, private
keys), then emails -> [EMAIL n], URLs -> [URL n scheme local|public], home-dir paths -> [PATH n],
IP addresses -> [IP n], long key-like tokens -> [TOKEN], user names, Entities people (name + aliases)
and organisations -> [USER n] / [PERSON n] / [ORG n], phone numbers -> [PHONE n], digit runs of 7+
-> [NUMBER n]. The same value gets the same pseudonym within this export only. Chat ids -> [CHAT n].
No settings values, keys or tokens are included.

## What the scrub can miss

- Names not known as entities or users (free-text people, places, companies), nicknames, misspellings.
- Single-word entity names only match with their stored or capitalised spelling.
- Addresses, birthdays and other personal facts written as prose.
- URLs without a scheme (example.com/x), short numbers, IDs under 32 characters.
- Over-scrub: a user name that is also a common word is replaced everywhere.
Read before sharing outside this machine.
"""


_JOBS: Dict[str, Dict[str, Any]] = {}
_TASKS: set = set()


def _gc() -> None:
    now = time.time()
    for jid in [j for j, v in _JOBS.items() if v.get("finished") and now - v["finished"] > C.LOOKOUT_EFFECTS_EXPORT_TTL_SECONDS]:
        _JOBS.pop(jid, None)


def job(job_id: str, owner: Any) -> Optional[Dict[str, Any]]:
    j = _JOBS.get(str(job_id or ""))
    return j if j is not None and j["owner"] == str(owner or "") else None


def public(j: Dict[str, Any]) -> Dict[str, Any]:
    return {k: j.get(k) for k in ("id", "state", "step", "done", "total", "size", "errors", "days")}


def start(owner: Any, days: int, *, usernames: Iterable[str] = (), call=None) -> Dict[str, Any]:
    """Start an export job on the running loop -> public job."""
    _gc()
    if days not in C.LOOKOUT_EFFECTS_EXPORT_DAYS:
        raise ValueError(f"days must be one of {', '.join(map(str, C.LOOKOUT_EFFECTS_EXPORT_DAYS))}")
    j = {"id": uuid.uuid4().hex[:16], "owner": str(owner or ""), "state": "running", "step": "settling",
         "done": 0, "total": 0, "size": 0, "errors": [], "days": days, "zip": None, "finished": 0}
    _JOBS[j["id"]] = j
    from core.off_loop import spawn
    spawn(run(j, usernames=list(usernames), call=call), keep=_TASKS)
    return public(j)


async def run(j: Dict[str, Any], *, usernames: List[str], call=None) -> None:
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=int(j["days"]))
    try:
        await asyncio.to_thread(effects.flush)
        await asyncio.to_thread(effects.settle_pending, None, since)
        if effects.compaction_on():
            ids = await asyncio.to_thread(effects.uncompacted_ids, None, since)
            if ids:
                j.update(step="compacting", total=len(ids))
                if call is None:
                    from src.organise.perspectives import role_model_call
                    call = role_model_call("utility", j["owner"])
                await effects.compact(ids, call=call, errors=j["errors"],
                                      progress=lambda done, total: j.update(done=done))
        j["step"] = "writing"
        names = await asyncio.to_thread(known_names, usernames)
        scrub = Scrubber(users=names["users"], people=names["people"], orgs=names["orgs"])
        data = await asyncio.to_thread(build, since, scrub, errors=j["errors"], days=int(j["days"]))
        j.update(state="done", step="done", zip=data, size=len(data))
    except Exception as exc:
        logger.warning("Lookout effects export failed: %s", exc, exc_info=True)
        j.update(state="failed", step="failed")
        j["errors"].append(f"export failed ({type(exc).__name__})")
    finally:
        j["finished"] = time.time()
