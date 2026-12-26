"""Synthetic large data for perf runs.

    python scripts/dev/perf/seed.py --data /tmp/outis-perf/data [--owner admin] [--scale 1.0]

Data dir must not be in use. Account itself created by ``measure.py``.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

DEFAULTS = {
    "chats": 300,
    "long_chat_messages": 1000,
    "chat_messages": 12,
    "wiki_pages": 5000,
    "wiki_folders": 50,
    "gallery": 10000,
    "automations": 200,
    "runs_per_automation": 20,
    "events": 3000,
}

LONG_CHAT_ID = "perf-long-chat"
_WORDS = ("alpha beta gamma delta harbor river stone lantern orbit signal "
          "garden ledger copper meadow vector kernel atlas ember quartz tide").split()


def _text(rng: random.Random, words: int) -> str:
    return " ".join(rng.choice(_WORDS) for _ in range(words))


def _counts(scale: float, overrides: dict | None = None) -> dict:
    out = {k: max(1, int(round(v * scale))) for k, v in DEFAULTS.items()}
    out.update({k: int(v) for k, v in (overrides or {}).items() if k in DEFAULTS})
    return out


def seed(data_dir: str, owner: str = "admin", scale: float = 1.0, seed_value: int = 7,
         counts: dict | None = None) -> dict:
    """Seed in child interpreter (``OUTIS_DATA_DIR`` read at import). Returns counts and timings."""
    env = dict(os.environ, OUTIS_DATA_DIR=str(data_dir), CHROMADB_PORT=os.environ.get("CHROMADB_PORT", "1"))
    env.pop("DATABASE_URL", None)
    out = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--data", str(data_dir), "--owner", owner,
         "--scale", str(scale), "--seed", str(seed_value), "--in-process",
         *[f"--set={k}={v}" for k, v in (counts or {}).items()]],
        cwd=str(REPO_ROOT), env=env, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError("seed failed:\n" + out.stderr[-4000:])
    return json.loads(out.stdout.strip().splitlines()[-1])


def _seed_in_process(owner: str, scale: float, seed_value: int, overrides: dict | None = None) -> dict:
    sys.path.insert(0, str(REPO_ROOT))
    os.environ.setdefault("OUTIS_TICKTICK_SYNC", "0")
    from core import database as dbm
    from src import constants

    rng = random.Random(seed_value)
    n = _counts(scale, overrides)
    timings = {}
    t0 = time.perf_counter()
    dbm.init_db()
    timings["init_db_s"] = round(time.perf_counter() - t0, 2)
    now = datetime.utcnow().replace(microsecond=0)
    endpoint = "http://127.0.0.1:9/v1/chat/completions"

    t0 = time.perf_counter()
    sessions, messages = [], []
    chat_ids = [LONG_CHAT_ID] + [f"perf-chat-{i:04d}" for i in range(n["chats"] - 1)]
    for i, sid in enumerate(chat_ids):
        count = n["long_chat_messages"] if sid == LONG_CHAT_ID else n["chat_messages"]
        start = now - timedelta(days=i, hours=count // 10 + 1)
        last = start
        for j in range(count):
            role = "user" if j % 2 == 0 else "assistant"
            words = 25 if role == "user" else 140
            last = start + timedelta(minutes=j * 3)
            body = _text(rng, words)
            if role == "assistant" and j % 7 == 1:
                body += "\n\n```python\nfor i in range(10):\n    print(i)\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |"
            messages.append({"id": f"{sid}-m{j:05d}", "session_id": sid, "role": role,
                             "content": body, "meta_data": None, "timestamp": last})
        sessions.append({
            "id": sid, "name": "Long chat (1,000 messages)" if sid == LONG_CHAT_ID else f"Chat {i:04d} {_text(rng, 3)}",
            "endpoint_url": endpoint, "model": "perf-model", "owner": owner,
            "archived": False, "is_important": i % 37 == 0, "message_count": count,
            "folder": f"Folder {i % 6}" if i % 4 == 0 else None, "mode": "agent",
            "created_at": start, "updated_at": last, "last_accessed": last, "last_message_at": last,
            "headers": {}, "total_input_tokens": 0, "total_output_tokens": 0, "total_cost_usd": 0.0,
        })
    with dbm.engine.begin() as conn:
        conn.execute(dbm.Session.__table__.insert(), sessions)
        for k in range(0, len(messages), 5000):
            conn.execute(dbm.ChatMessage.__table__.insert(), messages[k:k + 5000])
    timings["chats_s"] = round(time.perf_counter() - t0, 2)

    t0 = time.perf_counter()
    albums = [{"id": f"perf-album-{a}", "name": f"Album {a}", "owner": owner,
               "created_at": now, "updated_at": now} for a in range(8)]
    images = []
    for i in range(n["gallery"]):
        created = now - timedelta(minutes=i * 17)
        images.append({
            "id": f"perf-img-{i:05d}", "filename": f"perf_{i:05d}.png", "prompt": _text(rng, 12),
            "caption": "", "model": rng.choice(("sdxl", "flux", "photo", None)), "size": "1024x1024",
            "tags": ",".join(rng.sample(_WORDS, 2)), "ai_tags": ",".join(rng.sample(_WORDS, 3)) if i % 3 else "",
            "session_id": chat_ids[i % len(chat_ids)] if i % 5 == 0 else None,
            "album_id": albums[i % 8]["id"] if i % 4 == 0 else None, "owner": owner,
            "is_active": True, "favorite": i % 50 == 0, "width": 1024, "height": 1024,
            "file_size": 1_000_000, "created_at": created, "updated_at": created,
        })
    with dbm.engine.begin() as conn:
        conn.execute(dbm.GalleryAlbum.__table__.insert(), albums)
        for k in range(0, len(images), 5000):
            conn.execute(dbm.GalleryImage.__table__.insert(), images[k:k + 5000])
    timings["gallery_s"] = round(time.perf_counter() - t0, 2)

    t0 = time.perf_counter()
    automations, runs = [], []
    for i in range(n["automations"]):
        tid = f"perf-auto-{i:04d}"
        sched = ("daily", "weekly", "monthly", "cron")[i % 4]
        automations.append({
            "id": tid, "owner": owner, "name": f"Automation {i:04d} {_text(rng, 2)}",
            "prompt": _text(rng, 30), "automation_type": "llm", "schedule": None if sched == "cron" else sched,
            "cron_expression": "*/30 * * * *" if sched == "cron" else None,
            "scheduled_time": f"{i % 24:02d}:{(i * 7) % 60:02d}", "scheduled_day": i % 7,
            "trigger_type": "schedule", "status": "paused" if i % 3 == 0 else "active",
            # far future: never runs
            "next_run": now + timedelta(days=3650), "last_run": now - timedelta(hours=i),
            "run_count": n["runs_per_automation"], "created_at": now, "updated_at": now,
            "created_via": "user",
        })
        for r in range(n["runs_per_automation"]):
            started = now - timedelta(hours=i + r * 24)
            runs.append({"id": f"{tid}-r{r:03d}", "automation_id": tid, "started_at": started,
                         "finished_at": started + timedelta(seconds=40),
                         "status": "error" if r % 9 == 0 else "success",
                         "result": _text(rng, 60), "duration_ms": 40000, "attempt": 1,
                         "model": "perf-model"})
    with dbm.engine.begin() as conn:
        conn.execute(dbm.Automation.__table__.insert(), automations)
        for k in range(0, len(runs), 5000):
            conn.execute(dbm.AutomationRun.__table__.insert(), runs[k:k + 5000])
    timings["automations_s"] = round(time.perf_counter() - t0, 2)

    t0 = time.perf_counter()
    cal_id = "perf-cal"
    events = []
    span_days = 730
    for i in range(n["events"]):
        day = now.replace(hour=0, minute=0, second=0) + timedelta(days=rng.randint(-span_days // 2, span_days // 2))
        start = day + timedelta(hours=rng.randint(7, 19), minutes=rng.choice((0, 15, 30, 45)))
        all_day = i % 11 == 0
        events.append({
            "uid": f"perf-ev-{i:05d}", "calendar_id": cal_id, "summary": f"Event {i} {_text(rng, 2)}",
            "description": _text(rng, 15), "location": "", "dtstart": day if all_day else start,
            "dtend": (day + timedelta(days=1)) if all_day else start + timedelta(minutes=45),
            "all_day": all_day, "is_utc": False, "rrule": "FREQ=WEEKLY" if i % 97 == 0 else "",
            "recurrence_exdates": "", "status": "confirmed",
            "created_at": now, "updated_at": now,
        })
    with dbm.engine.begin() as conn:
        conn.execute(dbm.CalendarCal.__table__.insert(), [{
            "id": cal_id, "owner": owner, "name": "Perf", "color": "#5b8abf", "source": "caldav",
            "created_at": now, "updated_at": now}])
        for k in range(0, len(events), 5000):
            conn.execute(dbm.CalendarEvent.__table__.insert(), events[k:k + 5000])
    timings["calendar_s"] = round(time.perf_counter() - t0, 2)

    t0 = time.perf_counter()
    from src.vault import store as vault_store
    root = vault_store.owner_root(owner, create=True)
    folders = [f"Projects/Area {f // 10}/Topic {f:02d}" for f in range(n["wiki_folders"])]
    titles = [f"Page {i:05d} {_text(rng, 2)}" for i in range(n["wiki_pages"])]
    for i, title in enumerate(titles):
        folder = root / folders[i % len(folders)]
        folder.mkdir(parents=True, exist_ok=True)
        links = " ".join(f"[[{titles[rng.randrange(len(titles))]}]]" for _ in range(3))
        body = (f"# {title}\n\n{_text(rng, 80)}\n\n## Notes\n\n{_text(rng, 120)} {links}\n\n"
                f"## Tasks\n\n- [ ] {_text(rng, 5)}\n- [x] {_text(rng, 5)}\n\n#{rng.choice(_WORDS)}\n")
        fm = f"---\nid: perf-page-{i:05d}\ntitle: {title}\ntags: [{rng.choice(_WORDS)}, perf]\n---\n"
        (folder / (vault_store.safe_filename(title) + ".md")).write_text(fm + body, encoding="utf-8")
    timings["wiki_files_s"] = round(time.perf_counter() - t0, 2)
    t0 = time.perf_counter()
    stats = vault_store.scan_owner(owner)
    timings["wiki_scan_s"] = round(time.perf_counter() - t0, 2)
    return {"counts": n, "timings": timings, "wiki_scan": stats, "owner": owner,
            "long_chat_id": LONG_CHAT_ID, "data_dir": constants.DATA_DIR}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", required=True, help="data directory to fill (created if missing)")
    ap.add_argument("--owner", default="admin")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--set", action="append", default=[], metavar="NAME=COUNT",
                    help="override one count, e.g. --set wiki_pages=2000 (names: " + ", ".join(DEFAULTS) + ")")
    ap.add_argument("--in-process", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    Path(args.data).mkdir(parents=True, exist_ok=True)
    overrides = dict(item.split("=", 1) for item in args.set)
    if args.in_process:
        os.environ["OUTIS_DATA_DIR"] = str(Path(args.data).resolve())
        result = _seed_in_process(args.owner, args.scale, args.seed, overrides)
    else:
        result = seed(args.data, args.owner, args.scale, args.seed, overrides)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
