#!/usr/bin/env python3
"""The asset catalogue (Unicode emoji list as the list of things to draw).

    python scripts/dev/emoji_catalogue.py                 # counts
    python scripts/dev/emoji_catalogue.py --fetch         # refresh resources/emoji/emoji-test.txt from unicode.org
    python scripts/dev/emoji_catalogue.py --tier 1 --json out.json   # base items to draw (tier 1), for a workflow
    python scripts/dev/emoji_catalogue.py --missing simple           # draw items the "simple" pack lacks

The fetch is a plain GET of public Unicode data (EMOJI_TEST_URL) with a generic client name; nothing is sent.
Rules for folding / tiers: resources/emoji/rules.json. Parser: src/gallery/visuals/emoji_catalogue.py.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from src import constants as C  # noqa: E402
from src.gallery.visuals import assets as AS, emoji_catalogue as EC  # noqa: E402


def fetch() -> None:
    req = urllib.request.Request(C.EMOJI_TEST_URL, headers={"User-Agent": "outis-catalogue"})
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
        text = resp.read().decode("utf-8")
    rows, version = EC.parse(text)
    if len(rows) < 1000:
        raise SystemExit(f"unexpected file: {len(rows)} rows")
    with open(C.EMOJI_TEST_FILE, "w", encoding="utf-8") as fh:
        fh.write(text)
    EC.catalogue.cache_clear()
    print(f"wrote {C.EMOJI_TEST_FILE} (Emoji {version})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--tier", type=int)
    ap.add_argument("--status", default="draw", help="draw | colours | pose | skip | all")
    ap.add_argument("--group", default="")
    ap.add_argument("--json", help="write the items here")
    ap.add_argument("--missing", help="only items this style's pack lacks")
    a = ap.parse_args()
    if a.fetch:
        fetch()
    print(EC.summary())
    items = EC.items(tier=a.tier, status=None if a.status == "all" else a.status, group=a.group)
    if a.missing:
        have = {i for (s, i) in AS.index() if s == a.missing}
        items = [i for i in items if i["id"] not in have]
    items = [{**i, "styles": AS.allowed_styles(i["id"]) or list(AS.STYLES)} for i in items]
    if a.missing:
        items = [i for i in items if AS._style(a.missing) in i["styles"]]
    print(f"{len(items)} items selected")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(items, fh, indent=1)
        print(f"wrote {a.json}")


if __name__ == "__main__":
    main()
