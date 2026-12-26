#!/usr/bin/env python3
"""Fetch the pinned Kokoro-82M TTS files (int8 ONNX + voices) for a checkout outside Docker.

The Docker image bakes them (Dockerfile stage ``kokoro-model``); a source checkout needs them once:

    python scripts/ops/fetch_kokoro.py              # into KOKORO_DIR (data/models/kokoro, or $OUTIS_KOKORO_DIR)
    python scripts/ops/fetch_kokoro.py --dest DIR   # somewhere else (then set OUTIS_KOKORO_DIR=DIR)

Every file is checked against its pinned size and sha256 (src/constants.py KOKORO_FILES); files already
present and correct are kept; a bad download is deleted, never left in place.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.constants import KOKORO_DIR, KOKORO_FILES, KOKORO_ONNX_REPO, KOKORO_ONNX_REVISION, SPEECH_HF_BASE  # noqa: E402

CHUNK = 1 << 20


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def is_good(path: Path, size: int, digest: str) -> bool:
    try:
        return path.stat().st_size == size and sha256_of(path) == digest
    except OSError:
        return False


def fetch(dest: Path, client=None) -> list[str]:
    """Download missing / wrong files into ``dest``; returns the paths fetched. Raises on any bad file."""
    import httpx
    own = client is None
    client = client or httpx.Client(follow_redirects=True, timeout=60)
    fetched: list[str] = []
    try:
        for rel, (size, digest) in KOKORO_FILES.items():
            target = dest / rel
            if is_good(target, size, digest):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(target.name + ".part")
            url = f"{SPEECH_HF_BASE}/{KOKORO_ONNX_REPO}/resolve/{KOKORO_ONNX_REVISION}/{rel}"
            h = hashlib.sha256()
            got = 0
            with client.stream("GET", url) as r:
                r.raise_for_status()
                with open(part, "wb") as fh:
                    for block in r.iter_bytes(CHUNK):
                        got += len(block)
                        if got > size:
                            break
                        h.update(block)
                        fh.write(block)
            if got != size or h.hexdigest() != digest:
                part.unlink(missing_ok=True)
                raise ValueError(f"{rel}: got {got} bytes, sha256 {h.hexdigest()}; pinned {size} bytes, {digest}")
            os.replace(part, target)
            fetched.append(rel)
    finally:
        if own:
            client.close()
    return fetched


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dest", default=KOKORO_DIR, help=f"target folder (default {KOKORO_DIR})")
    args = ap.parse_args(argv)
    dest = Path(args.dest)
    try:
        got = fetch(dest)
    except Exception as e:  # noqa: BLE001
        print(f"Kokoro fetch failed: {e}", file=sys.stderr)
        return 1
    total = sum(s for s, _ in KOKORO_FILES.values())
    print(f"Kokoro files ready in {dest} ({len(KOKORO_FILES)} files, {total / 1e6:.0f} MB; fetched {len(got)}).")
    if Path(args.dest).resolve() != Path(KOKORO_DIR).resolve():
        print(f"Set OUTIS_KOKORO_DIR={dest} for the app to use them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
