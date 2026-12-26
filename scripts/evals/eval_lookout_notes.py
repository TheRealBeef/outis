#!/usr/bin/env python3
"""Lookout note eval, scripted Lookout model, old flow vs new.

Runs tests/lookout/_note_eval.py in a throwaway data dir (no model, no network) and prints per scenario when the
note reached the agent, redundant notes and whether a stale note carried its "Checked at delivery" line.

  ./venv/bin/python scripts/evals/eval_lookout_notes.py [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true", help="print the raw results")
    args = ap.parse_args()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="outis-lookout-eval-"))
    os.environ.setdefault("OUTIS_DATA_DIR", str(tmp / "data"))
    os.environ.setdefault("CHROMADB_PORT", "1")
    import pytest
    from tests.lookout import _note_eval
    with pytest.MonkeyPatch.context() as mp:
        results = _note_eval.run(mp, tmp / "lookout")
    if args.json:
        print(json.dumps(results, indent=1))
    s = _note_eval.summary(results)
    rows = [("notes before the action they concern", "notes_before_action", s["new"]["timing_cases"]),
            ("redundant notes", "redundant_notes", None),
            ("stale note delivered", "stale_note_delivered", 1),
            ("stale note annotated at delivery", "stale_note_annotated", 1)]
    print(f"{'metric':40} {'baseline':>10} {'new':>10}")
    for label, key, of in rows:
        tail = f"/{of}" if of else ""
        print(f"{label:40} {str(s['baseline'][key]) + tail:>10} {str(s['new'][key]) + tail:>10}")
    for name in ("keep_runs", "replace_missed"):
        b, n = results[name]["baseline"], results[name]["new"]
        when = [f"step {r['note_round']}" if r["note_round"] else "no note" for r in (b, n)]
        print(f"  {name}: {when[0]} (old) vs {when[1]} (new); the action runs at step 1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
