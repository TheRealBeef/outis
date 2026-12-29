"""Detailed project cards: the facts a glance needs, by the project's type (its sections on).

Setting ``project_card_facts`` = {type: [fact keys]} (``PROJECT_CARD_FACT_TYPES`` / ``PROJECT_CARD_FACTS``): any fact
under any type; a project shows those of "all" and of each of its types, once, in ``PROJECT_CARD_FACTS`` order, only the
ones it has data for. ``decorate`` runs last in ``board.decorate`` and adds ``row["facts"]`` =
``[{key, label, text, warn?, url?, image?}]`` (web, phone and ``manage_project`` list show the same).
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timezone
from typing import Any, Callable, Dict, List, Optional

from core.timefmt import label_date_short, parse_iso, user_today, user_zone
from src import constants as C
from src.projects import sections as project_sections, spot

logger = logging.getLogger(__name__)

_CI_WORDS = {"success": "Passing", "failure": "Failing", "error": "Failing", "running": "Running", "pending": "Running"}


def clean_setting(_key: str, value: Any) -> Dict[str, List[str]]:
    """``project_card_facts`` checked; a type left out shows none."""
    if not isinstance(value, dict) or any(k not in C.PROJECT_CARD_FACT_TYPES or not isinstance(v, list)
                                          for k, v in value.items()):
        raise ValueError(f"Project card facts: lists under {', '.join(C.PROJECT_CARD_FACT_TYPES)}.")
    bad = sorted({str(f) for v in value.values() for f in v if f not in C.PROJECT_CARD_FACTS})
    if bad:
        raise ValueError(f"Project card facts: {', '.join(bad)} is none of {', '.join(C.PROJECT_CARD_FACTS)}.")
    return {t: [f for f in C.PROJECT_CARD_FACTS if f in value.get(t, [])] for t in C.PROJECT_CARD_FACT_TYPES}


def chosen(setting: Dict[str, List[str]], sections_on: List[str]) -> List[str]:
    want = {f for t in ("all", *sections_on) for f in setting.get(t) or []}
    return [f for f in C.PROJECT_CARD_FACTS if f in want]


def _date(day: str) -> str:
    d = datetime.strptime(day, "%Y-%m-%d")
    return label_date_short(datetime.combine(d, time(12), tzinfo=user_zone()), year=d.year != user_today().year)


def _money(value: Any, currency: str) -> str:
    return project_sections._money(value, currency)


def _ci(row, _data):
    ci = (row.get("board") or {}).get("ci") or {}
    word = _CI_WORDS.get(str(ci.get("state") or ""))
    return {"text": word, "warn": word == "Failing", "url": ci.get("url") or ""} if word else None


def _issues(row, _data):
    n = ((row.get("board") or {}).get("issues") or {}).get("open")
    return {"text": str(n)} if n is not None else None


def _milestone(row, _data):
    from src.integrations.forge_watch import milestone_label
    m = (row.get("board") or {}).get("milestone")
    return {"text": milestone_label(m)} if m else None


def _parts(_row, data):
    n = project_sections.build_totals(data["build"])["parts"]
    bits = [f"{n['need']} to order" if n["need"] else "", f"{n['ordered']} on the way" if n["ordered"] else ""]
    text = ", ".join(b for b in bits if b) or (f"All {n['have']} here" if n["have"] else "")
    return {"text": text} if text else None


def _delivery(_row, data):
    due = sorted((p["delivery"], p["order"]) for p in data["build"]["purchases"] if p.get("delivery") and not p.get("delivered"))
    return {"text": f"{_date(due[0][0])}: {due[0][1]}", "warn": due[0][0] < user_today().isoformat()} if due else None


def _budget(_row, data):
    t = project_sections.build_totals(data["build"])
    if not t["spent"] and t["budget"] is None:
        return None
    of = f" of {_money(t['budget'], t['currency'])}" if t["budget"] is not None else ""
    return {"text": _money(t["spent"], t["currency"]) + of, "warn": t["left"] is not None and t["left"] < 0}


def _place(row, _data):
    name = (row.get("place") or {}).get("name")
    return {"text": name} if name else None


def _next_date(_row, data):
    dates, today = data["place"]["dates"], user_today().isoformat()
    ahead = sorted((dates[k], word) for k, word in (("start", "Start"), ("target", "Target")) if dates.get(k, "") >= today)
    return {"text": f"{ahead[0][1]} {_date(ahead[0][0])}"} if ahead else None


def _people(_row, data):
    names = [(p.get("entity") or {}).get("name") for p in data["place"]["people"]]
    return {"text": ", ".join(n for n in names if n)} if any(names) else None


def _measurement(_row, data):
    rows = data["media"]["measurements"]
    if not rows:
        return None
    m = max(enumerate(rows), key=lambda x: (x[1].get("date") or "", x[0]))[1]
    text = f"{m['name']} {' '.join(x for x in (m.get('value'), m.get('unit')) if x)}".strip()
    return {"text": text + (f", {_date(m['date'])}" if m.get("date") else "")}


def _plan(row, _data):
    p = (row.get("board") or {}).get("plan")
    return {"text": f"{p['done']} of {p['total']} steps done"} if p else None


def _log(row, _data):
    last = (row.get("nav") or {}).get("last_entry") or ""
    day, text = spot.plain_entry(last.partition("\n")[0])
    return {"text": f"{_date(day)}: {text}" if day else text} if text else None


_READ: Dict[str, Callable] = {"ci": _ci, "issues": _issues, "milestone": _milestone, "parts": _parts, "delivery": _delivery,
                              "budget": _budget, "place": _place, "date": _next_date, "people": _people,
                              "measurement": _measurement, "plan": _plan, "log": _log}


def _commits(owner: Optional[str], rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    from src.integrations import forge_watch
    states = forge_watch.states(owner)
    out = {}
    for r in rows:
        repo = ((r.get("code_summary") or {}).get("repo") or {}).get("full_name") or ""
        times = [t for t in map(parse_iso, (states.get(repo.lower()) or {}).get("commits") or []) if t] if repo else []
        if times:
            out[r["id"]] = {"text": label_date_short(max(times), year=True)}
    return out


def _photos(albums: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """pid -> the newest still image of its album."""
    from core import database
    from src.vault.gallery import is_video_name, stable_url
    img, out = database.GalleryImage, {}
    with database.SessionLocal() as db:
        for pid, album in albums.items():
            newest = (db.query(img.id, img.vault_path, img.created_at, img.width, img.height)
                      .filter(img.album_id == album, img.is_active == True, img.vault_path.isnot(None))  # noqa: E712
                      .order_by(img.created_at.desc()).limit(20).all())
            hit = next((r for r in newest if not is_video_name(r.vault_path)), None)
            if hit:
                at = hit.created_at.replace(tzinfo=timezone.utc) if hit.created_at else None
                out[pid] = {"text": label_date_short(at, year=True) if at else "", "image": stable_url(hit.id) + "?thumb=1",
                            "width": hit.width, "height": hit.height}
    return out


def decorate(owner: Optional[str], rows: List[Dict[str, Any]]) -> None:
    from core.database import Project, SessionLocal, in_chunks
    from src.settings.store import get_setting
    setting = get_setting("project_card_facts", C.PROJECT_CARD_FACTS_DEFAULT)
    want = {r["id"]: chosen(setting, r.get("sections") or []) for r in rows}
    data: Dict[str, Dict[str, Any]] = {}
    with SessionLocal() as db:
        for chunk in in_chunks(list(want)):
            for pid, raw in db.query(Project.id, Project.sections).filter(Project.id.in_(chunk)).all():
                data[pid] = project_sections._load(raw)
    many: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for key, read in (("commit", lambda: _commits(owner, [r for r in rows if "commit" in want[r["id"]]])),
                      ("photo", lambda: _photos({p: d["media"]["album_id"] for p, d in data.items()
                                                 if "photo" in want[p] and d["media"]["album_id"]}))):
        try:
            many[key] = read()
        except Exception:
            logger.debug("card fact %s not read", key, exc_info=True)
    for r in rows:
        out = []
        for key in want[r["id"]]:
            try:
                got = many.get(key, {}).get(r["id"]) if key not in _READ else _READ[key](r, data[r["id"]])
            except Exception:
                logger.debug("card fact %s not read", key, exc_info=True)
                continue
            if got:
                out.append({"key": key, "label": C.PROJECT_CARD_FACTS[key], **got})
        r["facts"] = out
