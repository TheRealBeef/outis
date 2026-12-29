#!/usr/bin/env python3
"""The asset workflow's tools (asset prompt, check sheets, style contact grids, saving).

    python scripts/dev/assets/asset_tool.py prompt rabbit                   # the asset prompt for every style
    python scripts/dev/assets/asset_tool.py prompt rabbit simple            # ... or for one style
    python scripts/dev/assets/asset_tool.py sheet rabbit.rig.json -o sheet.png   # check sheet + self-check list
    python scripts/dev/assets/asset_tool.py sheet simple/rabbit -o sheet.png     # a pack item (or a built-in name)
    python scripts/dev/assets/asset_tool.py save rabbit.rig.json            # validate + write the pack item + poster
    python scripts/dev/assets/asset_tool.py grid simple -o grid.png         # every pack item of a style (light / dark)
    python scripts/dev/assets/asset_tool.py grid --item rabbit -o grid.png  # one item in every style
    python scripts/dev/assets/asset_tool.py styles                          # the style sheets (checked)
    python scripts/dev/assets/asset_tool.py recheck [--full] [--style s] [--item i]   # self-check saved packs again
    python scripts/dev/assets/asset_tool.py row rabbit '{"hues": ["brown"]}'  # items-table row (locked write)
    python scripts/dev/assets/asset_tool.py motions --item cow [--style s] [--clip walk,run] [--view side] -o out/
    python scripts/dev/assets/asset_tool.py room-prompt kitchen [--about "..."] [--building house]   # set prompt
    python scripts/dev/assets/asset_tool.py room-check kitchen|kitchen.json   # a room set in every style
    python scripts/dev/assets/asset_tool.py room-sheet kitchen -o sheet.png   # light + dark, empty shell, a walk
    python scripts/dev/assets/asset_tool.py room-save kitchen.json            # check + write resources/assets/interiors/
    python scripts/dev/assets/asset_tool.py verb-prompt hug [--about "..."] [--bodies biped]   # verb prompt
    python scripts/dev/assets/asset_tool.py verbs hug --file hug.json -o out/ # preview an entry, nothing saved
    python scripts/dev/assets/asset_tool.py verbs hug [--file hug.json] --cast -o out/   # ... on odd-shaped bodies
    python scripts/dev/assets/asset_tool.py verb-save hug.json [--allow "biped=why"]   # saved only when all is clear
    python scripts/dev/assets/asset_tool.py verbs pet [--body biped] [--item X] [--partner Y] -o out/  # review strip + checks (exit 1 = look)

``save`` refuses an asset whose self-check is not clear unless --force. ``recheck`` re-runs the checks on
every saved pack (after any tooling or style-sheet change;  tooling freeze); exit 1 when any fails. Prompt
text: the ``## Prompt`` block of resources/manual/Agent/Guides/Making assets.md; style sheets:
resources/assets/styles/; worked example: scripts/dev/assets/items/rabbit.py. Item list:
scripts/dev/emoji_catalogue.py.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)


def _raw(ref: str):
    """A rig dict from a .json file or a library asset name (style/item, or an id in the default art style)."""
    from src.gallery.visuals import assets as AS
    if ref.endswith(".json") and os.path.isfile(ref):
        with open(ref, encoding="utf-8") as fh:
            return json.load(fh)
    pack = AS.load(ref)
    if pack is not None:
        return pack
    raise SystemExit(f"no rig file or library asset {ref!r}" + AS.unknown_note(ref))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prompt", help="the asset prompt for one catalogue item in one style")
    p.add_argument("item")
    p.add_argument("style", nargs="?", default="all", help="one style, or all (default)")
    p = sub.add_parser("sheet", help="check sheet of one asset")
    p.add_argument("rig")
    p.add_argument("-o", "--out", default="sheet.png")
    p = sub.add_parser("save", help="save an asset into its pack (resources/assets/<style>/<group>/)")
    p.add_argument("rig")
    p.add_argument("--force", action="store_true", help="save even when the self-check is not clear")
    p = sub.add_parser("grid", help="contact grid of a style's pack items, or of one item in every style")
    p.add_argument("style", nargs="?")
    p.add_argument("--item", help="one item in every style instead")
    p.add_argument("--cols", type=int, default=6)
    p.add_argument("-o", "--out", default="grid.png")
    p = sub.add_parser("row", help="add / change an items-table row (locked: parallel builders never drop rows)")
    p.add_argument("item")
    p.add_argument("json", nargs="?", default="", help='keys to set, e.g. \'{"hues": ["red"], "colours": "..."}\' '
                   "(null drops a key); none = print the row")
    p.add_argument("--replace", action="store_true", help="replace the whole row instead of merging keys")
    p.add_argument("--append", action="store_true", help="add list entries (interiors, tags) to the row's lists")
    p.add_argument("--delete", action="store_true", help="remove the row")
    sub.add_parser("styles", help="list the style sheets (validated)")
    p = sub.add_parser("recheck", help="self-check every saved pack item again (after tooling changes)")
    p.add_argument("--root", help="packs folder (default resources/assets)")
    p.add_argument("--style", default="", help="only this style")
    p.add_argument("--full", action="store_true", help="render each check sheet too (contrast checks)")
    p.add_argument("--item", default="", help="only this item id (every style)")
    p = sub.add_parser("motions", help="contact strip of every clip that suits an item (+ the motion matrix checks)")
    p.add_argument("--item", required=True)
    p.add_argument("--style", default="", help="one style (default: every style of the item)")
    p.add_argument("--clip", default="", help="only these clips (comma list; state:<name> for a state)")
    p.add_argument("--frames", type=int, default=6)
    p.add_argument("--theme", default="light", choices=("light", "dark"))
    p.add_argument("--no-check", action="store_true", help="pictures only (skip the matrix checks)")
    p.add_argument("--view", default="", help="play in this view (front, three_quarter, side)")
    p.add_argument("-o", "--out", default=".", help="folder for <item>-<style>-motions.png")
    p = sub.add_parser("room-prompt", help="the room-set prompt for one set (new or existing)")
    p.add_argument("set")
    p.add_argument("--about", default="", help="what the room holds (a new set)")
    p.add_argument("--building", default="", help="the building item it is inside (a new set)")
    p = sub.add_parser("room-check", help="check a room set (id or .json) in every style; exit 1 on problems")
    p.add_argument("set")
    p = sub.add_parser("room-sheet", help="review sheet of a room set: light + dark, empty shell, a person walking")
    p.add_argument("set")
    p.add_argument("-o", "--out", default="room-sheet.png")
    p.add_argument("--style", default="", help="one style (default: every style)")
    p = sub.add_parser("room-save", help="check a room set .json and write it into resources/assets/interiors/")
    p.add_argument("set")
    p.add_argument("--force", action="store_true", help="save even with problems")
    p = sub.add_parser("verb-prompt", help="the verb builder prompt for one verb (new or existing)")
    p.add_argument("verb")
    p.add_argument("--about", default="", help="what the verb does (a new verb)")
    p.add_argument("--bodies", default="", help="body plans it suits (comma list)")
    p = sub.add_parser("verb-save", help="validate a verb .json ({name: entry} or an entry with --name) and write it "
                       "into resources/actions/verbs.json (locked)")
    p.add_argument("file", nargs="?", default="")
    p.add_argument("--name", default="")
    p.add_argument("--delete", action="store_true", help="remove the verb --name")
    p.add_argument("--allow", action="append", default=[], metavar="ROW=REASON", help="save although this row (biped, "
                   "fish/flipper) or pack (simple/crocodile) fails; stored in the entry, shown as known later")
    p.add_argument("--jobs", type=int, default=0, help="rows and packs at once (default: half the cores)")
    p = sub.add_parser("verbs", help="review strip of a verb (a row per body plan) + every verb check")
    p.add_argument("verb", nargs="*", help="verbs (default: every verb)")
    p.add_argument("--file", default="", help="preview this .json entry instead of the saved one (nothing is saved)")
    p.add_argument("--cast", action="store_true", help="on the library's short-legged, long-bodied, long-tailed, "
                   "big-headed and very small bodies instead of the stock actors")
    p.add_argument("--full", action="store_true", help="its own clips on every pack (default: one per style and plan)")
    p.add_argument("--body", default="", help="only these body plans (comma list)")
    p.add_argument("--item", default="", help="this actor (item or style/item): only the row of its own body")
    p.add_argument("--partner", default="", help="target / partner item instead of the verb's demo one")
    p.add_argument("--frames", type=int, default=6)
    p.add_argument("--theme", default="light", choices=("light", "dark"))
    p.add_argument("--no-check", action="store_true", help="pictures only")
    p.add_argument("--jobs", type=int, default=0, help="rows and packs at once (default: half the cores)")
    p.add_argument("-o", "--out", default=".", help="folder for verb-<name>.png")
    a = ap.parse_args(argv)
    if a.cmd.startswith("verb"):
        return _verbs(a)

    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import asset_styles as ST
    from src.gallery.visuals import assets as AS
    if a.cmd == "prompt":
        print(ST.prompt(a.item, a.style))
    elif a.cmd == "sheet":
        sheet, found = SH.check_sheet(_raw(a.rig))
        sheet.save(a.out)
        print(a.out)
        print("\n".join(["Self-check: all clear"] if not found else ["Self-check:"] + [f"- {x}" for x in found]))
        return 1 if found else 0
    elif a.cmd == "save":
        raw = _raw(a.rig)
        _rig, found = SH.issues(raw)
        if found and not a.force:
            print("Not saved; self-check:\n" + "\n".join(f"- {x}" for x in found))
            return 1
        print(AS.save_item(raw))
    elif a.cmd == "grid":
        if a.item:
            names = [f"{s}/{a.item}" for s in AS.styles_of(a.item)]
        else:
            names = [f"{r['style']}/{r['id']}" for r in AS.rows(style=ST._style(a.style or ""))]
        if not names:
            print("no pack items")
            return 1
        SH.contact_grid([AS.load(n) for n in names], cols=a.cols, labels=names).save(a.out)
        print(a.out, len(names), "items")
    elif a.cmd == "recheck":
        res = SH.recheck(a.root, full=a.full, style=ST._style(a.style) if a.style else "", item=a.item)
        bad = {k: v for k, v in res.items() if v}
        for name, found in sorted(bad.items()):
            print(f"{name}:\n" + "\n".join(f"- {x}" for x in found))
        print(f"{len(res)} pack items checked, {len(bad)} with issues")
        return 1 if bad else 0
    elif a.cmd == "row":
        if a.delete:
            AS.set_item_row(a.item, None)
            print(f"{a.item}: removed")
        elif a.json:
            try:  # Hue words outside the families are refused (names the valid ones)
                row = AS.set_item_row(a.item, json.loads(a.json), merge=not a.replace, append=a.append)
            except ValueError as exc:
                print(f"not changed: {exc}", file=sys.stderr)
                return 1
            print(json.dumps({a.item: row}, ensure_ascii=False))
            lacks = AS.row_lacks(a.item, row)
            if lacks:
                print(f"warning: {a.item} is not in the emoji catalogue and its row has no {', '.join(lacks)}; "
                      f"the prompt needs them (kind one of {', '.join(AS.KINDS)}; group a catalogue group, "
                      "e.g. animals_nature)", file=sys.stderr)
        else:
            print(json.dumps({a.item: AS.item_row(a.item)}, ensure_ascii=False))
    elif a.cmd == "motions":
        from src.gallery.visuals import motion_matrix as MM
        styles = [ST._style(a.style)] if a.style else AS.styles_of(a.item)
        if not styles:
            print(f"no pack item {a.item!r}" + AS.unknown_note(a.item))
            return 1
        os.makedirs(a.out, exist_ok=True)
        from src.gallery.visuals import motions as M
        bad = unfit = 0
        for style in styles:
            raw = _raw(f"{style}/{a.item}")
            clips = [c.strip() for c in a.clip.split(",") if c.strip()] or None
            path = os.path.join(a.out, f"{a.item}-{style}-motions{'-' + a.view if a.view else ''}"
                                f"{'-dark' if a.theme == 'dark' else ''}.png")
            from src.gallery.visuals import rigs as R
            rig, _e = R.validate_rig(raw)
            fits = MM.applicable(rig)
            names = clips or fits
            unknown = [n for n in names if not n.startswith("state:") and _builtin(n) is None]
            if unknown:
                print(f"no built-in clip {', '.join(unknown)}; clips that suit it: {', '.join(MM.applicable(rig))}")
                return 1
            if not names:
                print(f"{style}/{a.item}: no clips")
                continue
            shown = [n for n in names if n in fits or n.startswith("state:")]
            if shown:
                _motion_sheet(raw, shown, a).save(path)
                print(path)
            for name in names:
                if name not in shown:
                    clip = _builtin(name)
                    why = (f"is made for {', '.join(clip['for'])}, this is a {rig['kind']}" if not M.suits(clip, rig)
                           else f"does not suit this {rig['kind']} (nothing it moves here)")
                    print(f"  {style}/{a.item} {name}: left out: {why}")
                    unfit += 1
                    continue
                if a.no_check:
                    continue
                found = MM.findings(MM.measure(raw, name))
                bad += bool(found)
                for x in found:
                    print(f"  {style}/{a.item} {name}: {x}")
        text = [f"{bad} clip(s) to look at"] if bad else []
        text += [f"{unfit} clip(s) do not suit it"] if unfit else []
        print("motion checks:", "not run" if a.no_check else "; ".join(text) or "clear")
        return 1 if bad or unfit else 0
    elif a.cmd.startswith("room-"):
        return _room(a)
    elif a.cmd == "styles":
        for s in ST.STYLES:
            sh = ST.load(s)
            print(f"{s}: {sh['summary'] if sh else 'MISSING or invalid'}")
    return 0


def _builtin(name):
    from src.gallery.visuals import motions as M
    return M.builtin(name)


def _motion_sheet(raw, names, a):
    """The contact strip, aim clips (reach / point / give) at the matrix's own target."""
    from PIL import Image
    from src import constants as C
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import motion_matrix as MM
    aim = [n for n in names if n in C.CUTOUT_AIM_CLIPS]
    rest = [n for n in names if n not in aim]
    sheet = MM.contact_strip(raw, rest, frames=a.frames, theme=a.theme, view=a.view) if rest else None
    rows = SH.aim_rows(raw, aim, frames=a.frames, theme=a.theme, view=a.view) if aim else []
    if not rows:
        return sheet
    parts = ([sheet] if sheet else []) + rows
    out = Image.new("RGB", (max(p.width for p in parts), sum(p.height for p in parts)),
                    C.ASSET_SHEET_LIGHT if a.theme == "light" else C.ASSET_SHEET_DARK)
    y = 0
    for p in parts:
        out.paste(p, (0, y))
        y += p.height
    return out


def _room(a) -> int:
    """room-prompt / room-check / room-sheet / room-save."""
    from src.gallery.visuals import room_sheet as RS
    from src.gallery.visuals import asset_styles as ST
    ref = a.set
    if ref.endswith(".json") and os.path.isfile(ref):
        with open(ref, encoding="utf-8") as fh:
            ref = json.load(fh)
    if a.cmd == "room-prompt":
        print(RS.prompt(a.set, a.about, a.building))
        return 0
    if a.cmd == "room-save":
        if not isinstance(ref, dict):
            print("room-save takes a set .json file")
            return 1
        path, found = RS.save(ref, force=a.force)
        print("\n".join([f"saved {path}" if path else "Not saved; problems:"] + [f"- {x}" for x in found]))
        return 0 if path else 1
    if a.cmd == "room-check":
        room, found = RS.check(ref)
        lack = RS.missing_items(room)
        print("\n".join(["Room check: all clear"] if not found else ["Room check:"] + [f"- {x}" for x in found]))
        if lack:
            print("Packs still missing: " + "; ".join(f"{i} ({', '.join(s)})" for i, s in lack.items()))
        return 1 if found else 0
    styles = [ST._style(a.style)] if a.style else None
    path, notes = RS.sheet(ref, a.out, **({"styles": styles} if styles else {}))
    print(path)
    print("\n".join(f"- {n}" for n in notes))
    return 0


def _verbs(a) -> int:
    """verb-prompt / verb-save / verbs."""
    from src.gallery.visuals import verb_check as VC
    from src.gallery.visuals import verbs as VB
    if a.cmd == "verb-prompt":
        print(VC.prompt(a.verb, a.about, a.bodies))
        return 0
    if a.cmd == "verb-save":
        return _verb_save(a)
    for x in VB.problems():
        print(f"table: {x}")
    names, entries = list(a.verb), None
    if a.file:
        entries = _entries(a.file, names[0] if len(names) == 1 else "")
        lost = [n for n in names if n not in entries]
        if lost:
            print(f"{a.file} has no entry {', '.join(lost)}; it has {', '.join(entries)}")
            return 1
        names = names or list(entries)
    unknown = [n for n in names if n not in (entries or {}) and VB.find(n) is None]
    if unknown:
        print(f"no verb {', '.join(unknown)}; the table has {', '.join(VB.names())}")
        return 1
    if a.cast and a.item:
        print("--cast or --item, not both")
        return 1
    try:
        got = VC.review(names or VB.names(), bodies=[b.strip() for b in a.body.split(",") if b.strip()] or None,
                        item=a.item, partner=a.partner, frames=a.frames, theme=a.theme, check=not a.no_check,
                        matrix="all" if a.full else "plans", cast=a.cast, entries=entries, workers=max(0, a.jobs))
    except ValueError as exc:
        print(f"not played: {exc}")
        return 1
    os.makedirs(a.out, exist_ok=True)
    bad = known = played = 0
    for name, res in got.items():
        for why in res["left_out"]:
            print(f"  {name}: left out: {why}")
        ok = ((entries or {}).get(name) or VB.find(name) or {}).get("known") or {}
        if res["rows"]:
            path = os.path.join(a.out, f"verb-{name}{'-cast' if a.cast else ''}{'-dark' if a.theme == 'dark' else ''}.png")
            VC.compose(name, [r[1] for r in res["rows"] if r[1]], a.theme, "not saved" if entries else "",
                       ((entries or {}).get(name) or {}).get("description", "")).save(path)
            print(path + (" (preview: nothing saved)" if entries else ""))
            played += 1
        b, k = _verb_lines(name, res, ok)
        bad, known = bad + b, known + k
    if a.full:
        _full_note(a, list(got), entries or {})
    if a.no_check or not played:
        print("verb checks: not run" if a.no_check else "verb checks: nothing played")
        return 0 if played else 1
    print("verb checks:", (f"{bad} row(s) to look at" if bad else "clear") + (f"; {known} known" if known else ""))
    return 1 if bad or VB.problems() else 0


def _full_note(a, names, entries):
    """Says so where ``--full`` changed nothing."""
    from src.gallery.visuals import verb_check as VC
    if a.cast or a.item or a.no_check:
        print("--full adds nothing with --cast, --item or --no-check: no pack matrix is run there")
        return
    with open(VC.C.VERBS_FILE, encoding="utf-8") as fh:
        table = {**(json.load(fh).get("verbs") or {}), **entries}
    same = [n for n in names if not VC.full_adds(table.get(n) or {}, n)]
    if same:
        print(f"--full adds nothing for {', '.join(same)}: no clip of its own that plays on more packs")


def _entries(path, name=""):
    """{verb: entry} of a verb .json ({name: entry}, or one entry with its name given)."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    rows = {name: data} if name and isinstance(data, dict) and name not in data else data
    if not isinstance(rows, dict) or not rows or not all(isinstance(e, dict) for e in rows.values()):
        raise SystemExit(f"{path}: takes {{name: entry}} (or one entry, with its name on the command line)")
    from src.gallery.visuals.words import snake
    return {snake(n): e for n, e in rows.items()}


def _verb_lines(name, res, ok):
    """Prints a verb's findings; (rows to look at, known rows). ``ok``: {row: reason} accepted at the save."""
    bad = known = 0
    for row, _im, m in res["rows"]:
        head = f"  {name} {row}: " + (f"known ({ok[row]}): " if row in ok else "")
        for x in m["lines"]:
            print(head + x)
        for x in m["body_lines"]:
            text = " ".join(ln.strip().lstrip("- ") for ln in x.splitlines() if ln.strip()
                            and not ln.strip().startswith("Invalid cutout"))
            print(f"{head}{text} (body limit: pick a part this body reaches)")
        for x in m["facts"]:
            print(f"  {name} {row}: {x} (a fact, not a fault)")
        if m["lines"] or m["body_lines"]:  # a body limit is a row to look at, never clear
            known, bad = known + (row in ok), bad + (row not in ok)
    for pack, lines in sorted(res["matrix"].items()):
        print(f"  {name} matrix {pack}: " + (f"known ({ok[pack]}): " if pack in ok else "") + "; ".join(lines))
        known, bad = known + (pack in ok), bad + (pack not in ok)
    return bad, known


def _verb_save(a) -> int:
    """Every row of the strip, a step verb's person in every style and every pack its clips play on must be clear, or
    named by --allow; the --cast rows are printed with their count and hold nothing back."""
    from src.gallery.visuals import verb_check as VC
    from src.gallery.visuals import verbs as VB
    if a.delete:
        if not a.name:
            print("verb-save --delete needs --name")
            return 1
        VB.set_verb(a.name, None)
        print(f"{a.name}: removed")
        return 0
    if not a.file:
        print("verb-save takes a .json file ({name: entry}, or an entry with --name)")
        return 1
    allow = {}
    for x in a.allow:
        row, eq, why = x.partition("=")
        if not eq or not row.strip() or not why.strip():
            print(f'--allow {x!r}: "<row>=<reason>", e.g. "biped=the arm crosses the face"')
            return 1
        allow[row.strip()] = why.strip()
    entries = _entries(a.file, a.name)
    if allow and len(entries) > 1:
        print("--allow: one verb at a time")
        return 1
    try:
        got = VC.review(list(entries), picture=False, matrix="all", entries=entries, workers=max(0, a.jobs), styles=True)
        steps = [n for n, e in entries.items() if e.get("bodies")]
        cast = VC.review(steps, picture=False, matrix="", cast=True, entries=entries,
                         workers=max(0, a.jobs)) if steps else {}
    except ValueError as exc:
        print(f"not saved:\n{exc}")
        return _refused(a.file, entries)
    for name, res in got.items():
        entry = dict(entries[name])
        if entry.pop("known", None) and not allow:
            print(f"{name}: known in the file is not read: give --allow again")
        fails = {r for r, _im, m in res["rows"] if m["lines"] or m["body_lines"]} | set(res["matrix"])
        bad, _known = _verb_lines(name, res, allow)
        if name in cast:
            odd, _known = _verb_lines(f"{name} cast", cast[name], {})
            print(f"{name}: {odd} of {len(cast[name]['rows'])} --cast rows to look at (information: the save does not "
                  "wait for them)")
        if bad:
            print(f"{name}: not saved: {bad} row(s) fail. Fix the entry (never the packs), or accept a row: --allow "
                  '"<row>=<reason>"')
            return _refused(a.file, entries)
        for row in sorted(set(allow) - fails):
            print(f"{name}: --allow {row}: no such failing row, not stored")
        known = {r: allow[r] for r in sorted(fails)}
        try:
            VB.set_verb(name, {**entry, **({"known": known} if known else {})})
        except ValueError as exc:
            print(f"{name}: not saved:\n{exc}")
            return _refused(a.file, entries)
        print(f"{name}: saved in {os.path.relpath(VB.C.VERBS_FILE, ROOT)}" + (
            f", known: {', '.join(known)}" if known else ""))
    return 0


def _refused(path, entries) -> int:
    from src.gallery.visuals import verbs as VB
    for name in entries:
        print(f"{name}: " + ("the table still has the old entry: `verbs " if VB.find(name) else
                             "not in the table: `verbs ") + f"{name}` does not show this one. Look at it with "
              f"`verbs {name} --file {path} -o out/`")
    return 1


if __name__ == "__main__":
    sys.exit(main())
