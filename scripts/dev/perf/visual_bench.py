"""Visual render budgets, pass / fail.

Exit 1 when a budget (``BUDGETS`` x ``--factor``) is exceeded. Guard:
``tests/gallery/visuals/test_visual_perf_budgets.py`` (slow lane).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

FOX_SCENE = REPO_ROOT / "tests" / "fixtures" / "fox_scene_probe.json"

BUDGETS = {
    "fox_final_s": 40.0,
    "fox_draft_s": 5.0,
    "import_drawn_s": 15.0,
    "import_photo_s": 15.0,
}
IMPORT_FRAMES = (300, 1440, 1000)


def fox(quality: str = "final", workers=None, scene_file=None) -> dict:
    from src.gallery.visuals import scene
    spec = json.loads(Path(scene_file or FOX_SCENE).read_text())
    t0 = time.perf_counter()
    r = scene.render_scene(spec, fmt="webp", quality=quality, workers=workers)
    return {"seconds": round(time.perf_counter() - t0, 2), "frames": r.frames, "width": r.width,
            "height": r.height, "bytes": r.bytes}


def make_frames(folder: Path, kind: str = "drawn", n: int = IMPORT_FRAMES[0], w: int = IMPORT_FRAMES[1],
                h: int = IMPORT_FRAMES[2]) -> Path:
    """``n`` PNG frames: ``drawn`` (flat shapes moving) or ``photo`` (smooth texture panning + static grain)."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    folder.mkdir(parents=True, exist_ok=True)
    big = fine = None
    if kind == "photo":
        rng = np.random.default_rng(2)
        wide = w + 4 * n
        blur = Image.fromarray(rng.integers(0, 255, (h, wide, 3), dtype=np.uint8)).filter(ImageFilter.GaussianBlur(6))
        tint = np.linspace(0, 1, wide)[None, :, None] * np.array([90, 40, -30])[None, None, :]
        big = Image.fromarray(np.clip((np.asarray(blur).astype(np.float32) - 128) * 3 + 128 + tint, 0, 255)
                              .astype(np.uint8))
        fine = Image.fromarray(rng.integers(0, 40, (h, w, 3), dtype=np.uint8))
    for i in range(n):
        if big is not None:
            im = Image.blend(big.crop((i * 4, 0, i * 4 + w, h)), fine, 0.15)
        else:
            im = Image.new("RGB", (w, h), (30 + i % 60, 60, 90))
            d = ImageDraw.Draw(im)
            for k in range(12):
                x = (i * (k + 3) * 4) % w
                d.ellipse([x, 80 * k, x + 160, 80 * k + 140], fill=(200 - 10 * k, 40 + 15 * k, 120))
            d.text((40, h - 80), f"frame {i}", fill=(255, 255, 255))
        im.save(folder / f"f_{i:04d}.png", compress_level=1)
    return folder


def frames_import(folder: Path, fps: int = 24) -> dict:
    """draw_custom from_workspace on ``folder`` (resolve bypassed) -> {seconds, frames, width, height, bytes}."""
    from src.gallery import visual_import as vi
    real = vi.resolve
    vi.resolve = lambda *a, **k: str(folder)
    try:
        t0 = time.perf_counter()
        render, _stored, _note = vi.prepare_frames({"from_workspace": folder.name, "fps": fps}, owner=None,
                                                   session_id=None)
        v = vi.render_frames_kind(render, "webp")
        took = time.perf_counter() - t0
    finally:
        vi.resolve = real
    return {"seconds": round(took, 2), "frames": v.frames, "width": v.width, "height": v.height,
            "bytes": len(v.raster or b"")}


def run(parts=("fox", "import"), keep: str = "", scene_file=None) -> dict:
    out: dict = {"cpus": os.cpu_count(), "load1": round(os.getloadavg()[0], 2)}
    if "fox" in parts:
        out["fox_final"] = fox("final", scene_file=scene_file)
        out["fox_draft"] = fox("draft", scene_file=scene_file)
    if "import" in parts:
        tmp = Path(keep or tempfile.mkdtemp(prefix="outis-visual-perf-"))
        try:
            for kind in ("drawn", "photo"):
                folder = tmp / f"{kind}_frames"
                if not (folder.is_dir() and len(list(folder.glob("*.png"))) == IMPORT_FRAMES[0]):
                    make_frames(folder, kind)
                out[f"import_{kind}"] = frames_import(folder)
        finally:
            if not keep:
                shutil.rmtree(tmp, ignore_errors=True)
    try:
        from src.gallery.visuals import render_pool
        render_pool.shutdown()
    except Exception:  # noqa: BLE001  # pool never started
        pass
    return out


def check(result: dict, factor: float = 1.0, budgets: dict = BUDGETS) -> list:
    """Budget misses of a ``run`` result (empty = within budget x ``factor``)."""
    bad = []
    for key, limit in budgets.items():
        got = (result.get(key[:-2]) or {}).get("seconds")
        if got is not None and got > limit * factor:
            bad.append(f"{key[:-2]}: {got:.1f} s > {limit * factor:.1f} s")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("parts", nargs="*", default=["fox", "import"], choices=["fox", "import"])
    ap.add_argument("--factor", type=float, default=1.0, help="multiply every budget (slow or loaded box)")
    ap.add_argument("--json", default="", help="write the result here")
    ap.add_argument("--scene", default="", help="fox scene JSON (the Docker image has no tests/ folder)")
    ap.add_argument("--keep", default="", help="frames folder to keep / reuse between runs")
    args = ap.parse_args(argv)
    result = run(tuple(args.parts), args.keep, args.scene or None)
    bad = check(result, args.factor)
    result["misses"] = bad
    text = json.dumps(result, indent=2)
    print(text)
    if args.json:
        Path(args.json).write_text(text)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
