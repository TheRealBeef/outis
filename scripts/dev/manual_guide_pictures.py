"""Pictures in the agent guides and the user manual, made from the guides' own examples.

1. Dump every guide call's result (two runners, two folders; the runners left tests/, take them from git 8578348f):
     OUTIS_GUIDE_DUMP=<dir>/raw  python -m pytest -q tests/vault/test_agent_animation_guides.py -k every_call
     OUTIS_GUIDE_DUMP=<dir>/raw2 python -m pytest -q tests/gallery/test_agent_guides.py -k every_call
2. python scripts/dev/manual_guide_pictures.py --raw <dir>/raw --raw2 <dir>/raw2
   writes a small WebP per picked example under resources/manual/Attachments/Agent/<page>/, puts
   `![[...]]` + an italic caption line under the example's block (matched by the call's JSON; a re-run replaces
   them), and remakes the manual sheets under Attachments/Visuals/. Options: --no-md (pictures only),
   --only slug,slug, --probe slug (8 frames with their times -> --out, to pick frame times),
   --review OUT (start / middle / end strip of every dumped render, to look over a whole dump).

Frame times are per picture (`at`, seconds, at the beats the caption names); `crop` = as fractions of the
frame. Needs Chromium (playwright) for the SVG renders. Rerun after an engine change.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import pathlib
import re
import sys

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "resources/manual"
ATT = SRC / "Attachments"
FONTS = ROOT / "static/fonts"
CELL_W, ONE_W, GAP = 320, 480, 3
DIVIDER = (113, 121, 129)
CLEAR = (92, 99, 112)
PICKS = (0.04, 0.5, 0.97)

SEEK_JS = """t => new Promise(done => {
    const go = () => { for (const a of document.getAnimations()) { a.pause(); a.currentTime = t * 1000; }
        const s = document.querySelector('svg'); if (s && s.pauseAnimations) { s.pauseAnimations(); s.setCurrentTime(t); } };
    go(); requestAnimationFrame(() => { go(); requestAnimationFrame(() => requestAnimationFrame(done)); }); })"""

A = "Agent/{} guide"
G = "Agent/Guides/{}"
TABLE = [
    (A.format("Cutout animation"), ("raw", "Cutout_animation_guide-01-"), "strip", "l1-chase",
     "The fox looks round and gallops after the rabbit (it turns and hops away; the camera follows both), "
     "pounces through the air and lands nose to nose."),
    (A.format("Cutout animation"), ("raw", "Cutout_animation_guide-02-"), "strip", "l1-talk-jump",
     "Pip waves and talks, turns, jumps and smiles, is surprised at \"Wow!\", ends smiling; 7 s."),
    (A.format("Cutout animation"), ("raw", "Cutout_animation_guide-03-"), "strip", "l2-dog-walk",
     "The large dog walks right with a longer stride, then wags its tail."),
    (A.format("Cutout animation"), ("raw", "Cutout_animation_guide-05-"), "strip", "l3-cat-path",
     "The cat walks the curved path (eased), then holds the pose."),
    (A.format("Cutout animation"), ("raw", "Cutout_animation_guide-06-"), "strip", "l3-keyed-pounce",
     "The rabbit grazes; the fox creeps in low, freezes, then pounces nose to nose."),
    (A.format("Cutout animation"), ("raw", "Cutout_animation_guide-08-"), "strip", "mixed-levels",
     "The fox walks in slowly, holds a listening pose, then gallops after the fleeing rabbit."),
    (A.format("Cutout animation"), ("raw", "Cutout_animation_guide-11-"), "strip", "final-paper",
     "The final: paper texture over the chase, full size; the draft looks the same, smaller."),
    (A.format("Camera and sound"), ("raw", "Camera_and_sound_guide-01-"), "strip", "framing-medium",
     "Medium framing on the walking fox, letterbox bars top and bottom."),
    (A.format("Camera and sound"), ("raw", "Camera_and_sound_guide-02-"), "strip", "follow-numbers",
     "Zoomed follow with lag and lead room: the running dog keeps space ahead of it."),
    (A.format("Camera and sound"), ("raw", "Camera_and_sound_guide-03-"), "strip", "keys-cuts",
     "Wide on the rabbit, a push in from 0.5 s to 1.5 s, then a cut to the fox (medium) as it sets off."),
    (A.format("Camera and sound"), ("raw", "Camera_and_sound_guide-04-"), "strip", "parallax",
     "The camera follows the car; the far hills (depth 6) slide slower than the road."),
    (A.format("Camera and sound"), ("raw", "Camera_and_sound_guide-06-"), "strip", "on-the-beat",
     "The fox looks round on beat 3 and pounces on downbeat 3 of song.wav."),
    (A.format("Camera and sound"), ("raw", "Camera_and_sound_guide-08-"), "strip", "markers",
     "Pip walks in at the door marker, then flinches, surprised, at the crash marker."),
    (A.format("Effects and style"), ("raw", "Effects_and_style_guide-01-"), "strip", "frame-bloom-vignette",
     "Bloom and vignette on the whole frame (raster draft)."),
    (A.format("Effects and style"), ("raw", "Effects_and_style_guide-04-"), "strip", "style-passes-final",
     "Line boil, paper and a warm grade over the chase (the final)."),
    (A.format("Effects and style"), ("raw", "Effects_and_style_guide-05-"), "strip", "character-glow",
     "Only the pale cat glows; the dog walks in and cowers."),
    (A.format("Effects and style"), ("raw", "Effects_and_style_guide-06-"), "strip", "element-stacks",
     "The card rises in with a drop shadow under it; the title glows."),
    (A.format("Effects and style"), ("raw", "Effects_and_style_guide-07-"), "strip", "keyed-blur",
     "The frame starts blurred and is sharp by 1.2 s; the circle's edge warps."),
    (A.format("Effects and style"), ("raw", "Effects_and_style_guide-08-"), "strip", "rack-focus",
     "Focus racks from the hills to the fox by 1.5 s."),
    (A.format("Effects and style"), ("raw", "Effects_and_style_guide-10-"), "strip", "saved-stack",
     "The saved stack Dreamy (bloom, pastel grade, vignette) on a waving Pip."),
    (A.format("Faces and lip sync"), ("raw", "Faces_and_lip_sync_guide-01-"), "strip", "talking",
     "Ann (yellow shirt) says her line, then Ben (red shirt) answers angry, each caption naming its speaker; then Ann nods cheeky."),
    (A.format("Faces and lip sync"), ("raw", "Faces_and_lip_sync_guide-02-"), "strip", "face-element",
     "A face element on a drawn head: happy, the mouth shaping the lipsync text."),
    (A.format("Faces and lip sync"), ("raw", "Faces_and_lip_sync_guide-05-"), "strip", "keyed-face",
     "Neutral, then surprised looking left, then laughing."),
    (A.format("Faces and lip sync"), ("raw", "Faces_and_lip_sync_guide-07-"), "strip", "saved-expression",
     "Ann talks with the saved Sly face (wink, raised brow, smirk), then nods happy."),
    (A.format("Faces and lip sync"), ("raw", "Faces_and_lip_sync_guide-09-"), "strip", "part-set",
     "The Robot part set on a square head: mouth at rest, then the O and A shapes as the line is spoken."),
    (A.format("IK and physics"), ("raw", "IK_and_physics_guide-01-"), "strip", "cutout-jumps",
     "Pip in the air on the big jump; the dog hops, then leaps in a run to the centre and lands."),
    (A.format("IK and physics"), ("raw", "IK_and_physics_guide-02-"), "strip", "element-touches",
     "The ball bounces, the crate jumps big, the card slides in and settles."),
    (A.format("IK and physics"), ("raw", "IK_and_physics_guide-03-"), "strip", "jump-onto",
     "The blob jumps onto the rock (squash, hang), then hops off to the right and lands."),
    (A.format("IK and physics"), ("raw", "IK_and_physics_guide-08-"), "strip", "ik-arm",
     "The hand stays on the moving apple; the elbow bends one way throughout."),
    (A.format("IK and physics"), ("raw", "IK_and_physics_guide-09-"), "strip", "foot-plant",
     "Close up, start and end of the contact: the body has moved right, the planted toe has not."),
    (A.format("Rigs and motion"), ("raw", "Rigs_and_motion_guide-07-"), "strip", "recoloured-fox",
     "The saved Arctic fox (the library fox recoloured) walks at night."),
    (A.format("Building rigs and motions"), ("raw", "Building_rigs_and_motions_guide-02-"), "strip", "penguin-inline",
     "The penguin rig walking: feet on the ground, far flipper and foot behind the body."),
    (A.format("Building rigs and motions"), ("raw", "Building_rigs_and_motions_guide-04-"), "strip", "waddle-by-name",
     "The saved Waddle by name on the penguin and on a person (slower, wider)."),
    (A.format("Building rigs and motions"), ("raw", "Building_rigs_and_motions_guide-08-"), "strip", "python-snowman",
     "The python-built Snowman plays its saved Head bob: the head tips back and forth on each beat (carrot up, then down)."),
    (A.format("Rigs and motion"), ("raw", "Rigs_and_motion_guide-05-"), "strip", "per-character-params",
     "One clip, two dogs: the big one with a longer stride, the pup bouncier and running ahead."),
    (A.format("Auto-rig and motion from video"), ("raw", "Auto_rig_and_motion_from_video_guide-04-"), "strip",
     "auto-rig-walk", "The Paper fox cut from a picture walks on the library walk (raster draft)."),
    (A.format("Auto-rig and motion from video"), ("raw", "Auto_rig_and_motion_from_video_guide-10-"), "strip",
     "captured-walk", "The captured My walk (blue) beside the library walk (red)."),
    (A.format("Storyboard and Adjust"), ("raw", "Storyboard_and_Adjust_guide-04-"), "strip", "board-render",
     "The board as one animation: the fox looks around, then gallops after the rabbit, which flees and cowers; "
     "the camera follows."),
    (A.format("Storyboard and Adjust"), ("raw", "Storyboard_and_Adjust_guide-16-"), "mid", "adjusted-card",
     "The replace changed only the subtitle (Up 14% on Q2); the stored title and look were kept."),
    (G.format("Making cards"), ("raw2", "Making_cards-01-"), "still", "figures-auto",
     "Three figures with their changes (method and variant picked from the data)."),
    (G.format("Making cards"), ("raw2", "Making_cards-02-"), "still", "compare",
     "compare: the plans as columns, the criteria as rows."),
    (G.format("Making cards"), ("raw2", "Making_cards-03-"), "still", "ranking-podium",
     "ranking, variant podium: first place in the middle, raised."),
    (G.format("Making cards"), ("raw2", "Making_cards-04-"), "still", "variants-all",
     "variant all: one labelled sheet of every variant that fits the data."),
    (G.format("Making cards"), ("raw2", "Making_cards-05-"), "still", "figures-lead",
     "figures, variant lead: Signups emphasised on top, the rest below, compact."),
    (G.format("Making cards"), ("raw2", "Making_cards-06-"), "still", "batch-banner",
     "The first card of the batch (one Gallery image per row)."),
    (G.format("Making cards"), ("raw2", "Making_cards-07-"), "still", "batch-profile",
     "A profile card per row of people.csv; extra columns become facts."),
    (G.format("Making cards"), ("raw2", "Making_cards-09-"), "strip", "animate-build",
     "animate build: the title, then the steps one by one, then the whole card. (Frame 0 of the file is the "
     "finished card, so a still viewer shows it; the build starts as it fades.)"),
    (G.format("Making cards"), ("raw2", "Making_cards-10-"), "still", "quote-glow",
     "A quote card with a glow (vector effect, still SVG)."),
    (G.format("Making cards"), ("raw2", "Making_cards-12-"), "still", "saved-price-tile",
     "The saved Price tile filled by name (first of the batch)."),
    (G.format("Title cards and blocks"), ("raw2", "Title_cards_and_blocks-01-"), "mid", "title-card",
     "title_card at its hold: kicker, title, rule, subtitle."),
    (G.format("Title cards and blocks"), ("raw2", "Title_cards_and_blocks-02-"), "mid", "lower-third",
     "lower_third at its hold, bottom left (transparent; grey here)."),
    (G.format("Title cards and blocks"), ("raw2", "Title_cards_and_blocks-03-"), "mid", "end-card",
     "end_card: title, next, links and credits."),
    (G.format("Title cards and blocks"), ("raw2", "Title_cards_and_blocks-04-"), "mid", "bumper",
     "bumper: the number above the title."),
    (G.format("Title cards and blocks"), ("raw2", "Title_cards_and_blocks-06-"), "strip", "own-look",
     "A kinetic mix: the colour-band wipe in, then the giant layout held in the bottom left."),
    (G.format("Title cards and blocks"), ("raw2", "Title_cards_and_blocks-07-"), "mid", "transparent-title",
     "A transparent title_card sits in a low band, clear of the action (grey here)."),
    (G.format("Title cards and blocks"), ("raw2", "Title_cards_and_blocks-10-"), "mid", "template-refill",
     "The Guest strap template refilled: Alan Turing, Engineer."),
    (G.format("Looks and saved templates"), ("raw2", "Looks_and_saved_templates-02-"), "mid", "editorial",
     "look editorial on a title card: serif subtitle, rules, paper colours."),
    (G.format("Looks and saved templates"), ("raw2", "Looks_and_saved_templates-03-"), "still", "ocean-light",
     "style ocean, theme light on a callout card."),
    (G.format("Looks and saved templates"), ("raw2", "Looks_and_saved_templates-04-"), "mid", "own-mix",
     "An own mix: editorial base, split layout (the band on the right), duotone blue and orange (hue 210 / 30)."),
    (G.format("Looks and saved templates"), ("raw2", "Looks_and_saved_templates-06-"), "still", "saved-look-card",
     "The saved look Harbour Night on a figures card."),
]

OPTS: dict = {
    "l1-chase": {"at": (0.2, 2.0, 4.4, 5.9)},
    "l2-dog-walk": {"at": (0.1, 2.0, 4.1)},
    "talking": {"at": (2.0, 6.0, 8.8), "zoom": ((0.15, 0.17, 0.27, 0.40), (0.73, 0.17, 0.85, 0.40))},
    "saved-expression": {"at": (0.3, 2.9, 5.9), "zoom": ((0.38, 0.15, 0.62, 0.42),)},
    "markers": {"at": (0.3, 1.6, 3.0), "crop": (0.0, 0.06, 0.66, 0.94)},
    "keys-cuts": {"at": (0.2, 1.4, 2.8, 4.2)},
    "part-set": {"at": (0.1, 1.29, 1.71), "crop": (0.2, 0.08, 0.8, 0.92)},
    "cutout-jumps": {"at": (0.6, 0.95, 1.9, 3.0)},
    "jump-onto": {"at": (0.75, 2.0, 2.8, 4.6)},
    "foot-plant": {"at": (0.0, 1.55), "crop": (0.3, 0.45, 0.6, 0.88)},
    "python-snowman": {"at": (0.0, 0.15, 0.45), "crop": (0.33, 0.25, 0.67, 0.85)},
    "own-look": {"at": (0.85, 2.0)},
    "animate-build": {"at": (1.4, 2.6, 3.4, 5.2), "stack": True, "w": 640},
    "variants-all": {"w": 960},
    "compare": {"w": 640},
    "figures-auto": {"w": 640},
    "figures-lead": {"w": 640},
    "batch-profile": {"w": 640},
}


def raw_file(dirs, key):
    where, prefix = key
    hits = sorted(p for p in dirs[where].glob(prefix + "*") if p.suffix in (".svg", ".webp"))
    if len(hits) != 1:
        calls = sorted(p.name for p in dirs[where].glob(prefix + "*"))
        raise SystemExit(f"TABLE out of step with the guides: {prefix} has no single render in {where} "
                         f"(found {calls or 'nothing'}); renumber the row from the dump's file names")
    return hits[0]


def check_table(dirs, only=None):
    """Every row (or every --only row) names exactly one dumped render (example numbers shift when a page changes)."""
    bad = []
    for _page, key, _mode, slug, _cap in TABLE:
        if only and _page not in {r[0] for r in TABLE if r[3] in only}:
            continue
        try:
            raw_file(dirs, key)
        except SystemExit as e:
            bad.append(f"{slug}: {e}")
    if bad:
        raise SystemExit("\n".join(bad))


def duration(path):
    txt = path.with_suffix(".txt")
    m = re.search(r"Summary: .*?, ([\d.]+)s,", txt.read_text(errors="replace")) if txt.is_file() else None
    if m:
        return float(m.group(1))
    if path.suffix == ".svg":
        m = re.search(r'data-duration="([\d.]+)"', path.read_text(errors="replace")[:4000])
        if m:
            return float(m.group(1))
    if path.suffix == ".webp":
        return sum(_webp_durations(path)) / 1000
    return 0.0


def times_for(path, slug, mode):
    o = OPTS.get(slug, {})
    if o.get("at"):
        return tuple(o["at"])
    dur = duration(path)
    picks = PICKS if mode == "strip" else (0.5,)
    return tuple(round(p * dur, 3) for p in picks) if dur else (0.0,)


def svg_frames(pg, path, times):
    head = path.read_text(errors="replace")[:2000]
    m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', head)
    w, h = (float(m.group(1)), float(m.group(2))) if m else (1280.0, 720.0)
    mw = re.search(r'<svg[^>]*? width="([\d.]+)"[^>]*? height="([\d.]+)"', head)
    if mw:
        w, h = float(mw.group(1)), float(mw.group(2))
    pg.set_viewport_size({"width": round(w), "height": round(h)})
    pg.goto(path.resolve().as_uri())
    try:
        pg.wait_for_function("document.getAnimations().length > 0", timeout=1500)
        animated = True
    except Exception:  # noqa: BLE001
        animated = False

    def shot():
        im = Image.open(io.BytesIO(pg.screenshot(omit_background=True))).convert("RGBA")
        bg = Image.new("RGBA", im.size, CLEAR + (255,))
        return Image.alpha_composite(bg, im).convert("RGB")
    if not animated:
        return [shot()]
    out = []
    for t in times:
        pg.evaluate(SEEK_JS, t)
        out.append(shot())
    return out


def _webp_durations(path):
    """Per-frame ms (WebP durations need load() after seek)."""
    with Image.open(path) as im:
        out = []
        for i in range(getattr(im, "n_frames", 1)):
            im.seek(i)
            im.load()
            out.append(im.info.get("duration") or 0)
        return out


def webp_frames(path, times):
    durs = _webp_durations(path)
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d / 1000
    want = [max(i for i, s in enumerate(starts) if s <= x + 1e-6) for x in times]
    with Image.open(path) as im:
        out = []
        for i in want:
            im.seek(i)
            out.append(im.convert("RGB").copy())
        return out


def frames_of(pg, path, times):
    return svg_frames(pg, path, times) if path.suffix == ".svg" else webp_frames(path, times)


def crop(im, box):
    if not box:
        return im
    x0, y0, x1, y1 = box
    return im.crop((round(x0 * im.width), round(y0 * im.height), round(x1 * im.width), round(y1 * im.height)))


def with_zoom(frame, cell, boxes):
    """The frame cell with close-ups (e.g. the speakers' heads) of `boxes` in a row under it."""
    n = len(boxes)
    zw = (cell.width - GAP * (n - 1)) // n
    zs = [crop(frame, b) for b in boxes]
    zs = [z.resize((zw, round(z.height * zw / z.width)), Image.LANCZOS) for z in zs]
    out = Image.new("RGB", (cell.width, cell.height + GAP + max(z.height for z in zs)), DIVIDER)
    out.paste(cell, (0, 0))
    for k, z in enumerate(zs):
        out.paste(z, (k * (zw + GAP), cell.height + GAP))
    return out


def sheet(frames, w=None, stack=False, box=None, zoom=None):
    full = frames
    frames = [crop(f, box) for f in frames]
    w = w or (CELL_W if len(frames) > 1 and not stack else ONE_W)
    cells = [f.resize((w, round(f.height * w / f.width)), Image.LANCZOS) for f in frames]
    if zoom:
        cells = [with_zoom(f, c, zoom) for f, c in zip(full, cells)]
    if stack:
        out = Image.new("RGB", (w, sum(c.height for c in cells) + GAP * (len(cells) - 1)), DIVIDER)
        for k, c in enumerate(cells):
            out.paste(c, (0, k * (c.height + GAP)))
        return out
    out = Image.new("RGB", (sum(c.width for c in cells) + GAP * (len(cells) - 1), max(c.height for c in cells)),
                    DIVIDER)
    x = 0
    for c in cells:
        out.paste(c, (x, 0))
        x += c.width + GAP
    return out


def guides(pg, dirs, only=None, write_md=True):
    rows_by_page = {}
    pages = {r[0] for r in TABLE if not only or r[3] in only}
    for page, key, mode, slug, caption in TABLE:
        if page not in pages:
            continue
        src = raw_file(dirs, key)
        line = int(re.search(r"-L(\d+)\.", src.name).group(1))
        rel = f"{page}/{slug}.webp"
        rows_by_page.setdefault(page, []).append((line, rel, caption, src))
        if only and slug not in only:
            continue
        times = times_for(src, slug, mode)
        frs = frames_of(pg, src, times)
        if mode != "strip":
            frs = frs[:1]
        o = OPTS.get(slug, {})
        dest = ATT / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet(frs, w=o.get("w"), stack=o.get("stack", False), box=o.get("crop"), zoom=o.get("zoom")).save(
            dest, "WEBP", quality=72, method=6)
        print(f"{rel} at {times} -> {dest.stat().st_size} B")
    if write_md:
        for page, rows in rows_by_page.items():
            embed_blocks(page, rows)


def probe(pg, dirs, slug, out_dir):
    """8 frames of one picture's render with their times, to choose `at`."""
    row = next(r for r in TABLE if r[3] == slug)
    src = raw_file(dirs, row[1])
    dur = duration(src) or 1.0
    times = [round(dur * k / 7, 2) for k in range(8)]
    frs = frames_of(pg, src, times)
    cells = []
    for t, f in zip(times, frs):
        f = f.resize((480, round(f.height * 480 / f.width)), Image.LANCZOS)
        ImageDraw.Draw(f).text((6, 4), f"{t:.2f}s", fill=(255, 255, 0))
        cells.append(f)
    out = Image.new("RGB", (480 * 4 + 9, (cells[0].height + 3) * 2), DIVIDER)
    for k, c in enumerate(cells):
        out.paste(c, ((k % 4) * 483, (k // 4) * (c.height + 3)))
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{slug}-probe.png"
    out.save(dest)
    print(dest, "duration", dur)


def review(pg, dirs, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    for d in dirs.values():
        for p in sorted(x for x in d.iterdir() if x.suffix in (".svg", ".webp")):
            dur = duration(p)
            frs = frames_of(pg, p, tuple(round(k * dur, 3) for k in PICKS) if dur else (0.0,))
            dest = out_dir / (p.stem + ".webp")
            sheet(frs).save(dest, "WEBP", quality=72, method=6)
            print(dest.name, len(frs))


def _call_json(src):
    return json.loads(src.with_suffix(".txt").read_text(encoding="utf-8").partition("\n\n")[0])


def embed_blocks(page, rows):
    """Each picture goes under the block whose call it shows (matched by the call's JSON, not by line, so the
    page may have changed since the dump). This script's earlier picture + caption lines are replaced; other
    embeds on the page are left alone."""
    path = SRC / (page + ".md")
    text = path.read_text(encoding="utf-8")
    ours = {f"![[Manual/Attachments/{rel}]]" for _l, rel, _c, _s in rows}
    clean, skip_caption = [], False
    for ln in text.split("\n"):
        if ln.strip() in ours:
            skip_caption = True
            if clean and clean[-1] == "":
                clean.pop()
            continue
        if skip_caption:
            skip_caption = False
            if ln.startswith("*") and ln.endswith("*"):
                continue
        clean.append(ln)
    lines = clean
    for line, rel, caption, src in sorted(rows, key=lambda r: -r[0]):
        want = _call_json(src)
        hit, i = None, 0
        while i < len(lines):
            if lines[i].startswith("```json"):
                j = i + 1
                while not lines[j].startswith("```"):
                    j += 1
                try:
                    got = json.loads("\n".join(lines[i + 1:j]))
                except ValueError:
                    got = None
                if got is not None and _same(got, want):
                    hit = j
                    break
                i = j + 1
                continue
            i += 1
        assert hit is not None, (page, line, src.name)
        tail = [] if hit + 1 >= len(lines) or lines[hit + 1] == "" else [""]
        lines[hit + 1:hit + 1] = ["", f"![[Manual/Attachments/{rel}]]", f"*{caption}*"] + tail
    path.write_text("\n".join(lines), encoding="utf-8")
    print("embedded", len(rows), "in", path.relative_to(ROOT))


def _same(got, want):
    """The dumped call has placeholders filled in (ids, versions): compare with those keys dropped."""
    def norm(v):
        if isinstance(v, dict):
            return {k: norm(x) for k, x in v.items() if k not in ("replace", "image_id", "version", "_chat")}
        if isinstance(v, list):
            return [norm(x) for x in v]
        return v
    return norm(got) == norm(want)


# ── user-manual sheets (Visuals page): labelled, theme fonts and colours ───

MANUAL_CSS = """
@font-face {{ font-family: Body; src: url('{body}'); }}
@font-face {{ font-family: Head; src: url('{head}'); }}
body {{ margin: 0; background: #1c2a38; color: #d0e4e1; font: 14px Body, sans-serif; }}
.wrap {{ padding: 12px; display: inline-block; }} .row {{ display: flex; gap: 8px; margin-bottom: 10px; }}
.cell {{ display: flex; flex-direction: column; gap: 4px; }} img {{ display: block; border-radius: 4px; }}
.lab {{ font-size: 14px; color: #d0e4e1; opacity: 0.85; }}
.rowlab {{ font: 600 16px Head, sans-serif; margin: 2px 0 6px; color: #d0e4e1; }}
"""


def _uri(im, w):
    im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _shoot(browser, html, out, width):
    def font(name):  # data URI: file:// fonts do not load into a set_content page
        return "data:font/woff2;base64," + base64.b64encode((FONTS / name).read_bytes()).decode()
    css = MANUAL_CSS.format(body=font("WorkSans-Regular.woff2"), head=font("Figtree-SemiBold.woff2"))
    pg = browser.new_page(viewport={"width": width, "height": 400}, device_scale_factor=1)
    pg.set_content(f"<!doctype html><meta charset=utf-8><style>{css}</style><div class=wrap>{html}</div>")
    pg.evaluate("document.fonts.ready.then(() => [...document.fonts].map(f => f.status))")
    pg.wait_for_timeout(200)
    png = pg.locator(".wrap").screenshot()
    pg.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.open(io.BytesIO(png)).convert("RGB").save(out, "WEBP", quality=80, method=6)
    print(out.relative_to(ROOT), out.stat().st_size, "B")


def _slug_frames(pg, dirs, slug, times=None):
    row = next(r for r in TABLE if r[3] == slug)
    src = raw_file(dirs, row[1])
    return frames_of(pg, src, times or times_for(src, slug, row[2]))


def manual(browser, pg, dirs):
    cells = ""
    for slug, lab in (("title-card", "Title card"), ("lower-third", "Name strap (clear background, grey here)"),
                      ("end-card", "End card"), ("bumper", "Bumper")):
        im = _slug_frames(pg, dirs, slug)[0]
        cells += f"<div class=cell><img src='{_uri(im, 400)}'><span class=lab>{lab}</span></div>"
    _shoot(browser, f"<div style='display:grid;grid-template-columns:400px 400px;gap:8px'>{cells}</div>",
           ATT / "Visuals/title-blocks.webp", 900)
    rows = ""
    for slug, times, lab, words in (
            ("talking", None, "Two characters talking: each line shows as a subtitle, faces change with it",
             ("Ann speaks", "Ben answers, angry", "Ann nods, cheeky")),
            ("cutout-jumps", (0.6, 1.9, 3.0), "Jumping and landing",
             ("Pip in the air", "the dog leaps", "the dog lands"))):
        o = OPTS.get(slug, {})
        w = 400
        cells_ = []
        for f in _slug_frames(pg, dirs, slug, times):
            c = crop(f, o.get("crop"))
            c = c.resize((w, round(c.height * w / c.width)), Image.LANCZOS)
            cells_.append(with_zoom(f, c, o["zoom"]) if o.get("zoom") else c)
        row = "".join(f"<div class=cell><img src='{_uri(c, w)}'><span class=lab>{t}</span></div>"
                      for c, t in zip(cells_, words))
        rows += f"<div class=rowlab>{lab}</div><div class=row>{row}</div>"
    _shoot(browser, rows, ATT / "Visuals/faces-and-jumps.webp", 1300)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", type=pathlib.Path, required=True, help="dump of tests/vault/test_agent_animation_guides.py")
    ap.add_argument("--raw2", type=pathlib.Path, required=True, help="dump of tests/gallery/test_agent_guides.py")
    ap.add_argument("--no-md", action="store_true", help="pictures only, leave the pages alone")
    ap.add_argument("--no-manual", action="store_true", help="skip the Visuals sheets")
    ap.add_argument("--only", default="", help="comma-separated slugs")
    ap.add_argument("--probe", default="", help="slug: 8 frames with times into --out")
    ap.add_argument("--review", action="store_true", help="strips of every dumped render into --out")
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("."))
    a = ap.parse_args(argv)
    dirs = {"raw": a.raw.resolve(), "raw2": a.raw2.resolve()}
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page()
        if a.probe:
            for s in a.probe.split(","):
                probe(pg, dirs, s, a.out)
        elif a.review:
            review(pg, dirs, a.out)
        else:
            only = {s for s in a.only.split(",") if s}
            check_table(dirs, only or None)
            guides(pg, dirs, only=only or None, write_md=not a.no_md)
            if not a.no_manual and not only:
                manual(b, pg, dirs)
        b.close()


if __name__ == "__main__":
    sys.exit(main())
