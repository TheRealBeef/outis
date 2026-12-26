#!/usr/bin/env python3
"""App manual generator (src/vault/manual/installer.py, src/vault/manual/reference.py).

    python scripts/dev/generate_manual.py --check        # coverage report; exit 1 when items are uncovered
    python scripts/dev/generate_manual.py --out DIR      # write every page as installed (preview)
    python scripts/dev/generate_manual.py --stubs        # create missing area pages + index (never overwrites)

App builds same pages on startup; this is for writers and CI.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _settings_lines(patterns):
    from src.vault.manual import reference as mr
    from src.settings import sections as ss
    keys = [k for k in mr.settings_keys() if any(mr.matches(k, p) for p in patterns)]
    by_section = {}
    for key in keys:
        by_section.setdefault(ss.section_of(key), []).append(key)
    labels = {sid: label for sid, label, _tab, _p in ss.SECTIONS}
    return [f"- {', '.join(f'`{k}`' for k in ks)}: {mr.page_link('Reference/Settings', labels[sid])}"
            for sid, ks in by_section.items()]


def stub_text(area: dict) -> str:
    """New area page: template sections pre-filled with area's inventory."""
    from src.vault.manual import installer as manual_installer
    from src.vault.manual import reference as mr
    cmds = mr.slash_commands()
    todo = "Not written yet."
    sections = {name: [] for name in manual_installer.TEMPLATE_SECTIONS}
    for name in area.get("slash") or []:
        d = cmds.get(name) or {}
        sections["What you can do"].append(
            f"- `{d.get('usage') or '/' + name}`: {mr.page_link('Reference/Slash commands', '/' + name)}")
    for name in area.get("shortcuts") or []:
        sections["What you can do"].append(f"- Shortcut `{name}`: {mr.page_link('Reference/Shortcuts')}")
    for tool in area.get("tools") or []:
        sections["Agent tools"].append(f"- `{tool}`: {mr.page_link('Reference/Tools', tool)}")
    sections["Settings"] += _settings_lines(area.get("settings") or [])
    for action in area.get("actions") or []:
        sections["Automations"].append(f"- `{action}`: {mr.page_link('Reference/Automations built-ins', action)}")
    for wiz in area.get("wizards") or []:
        sections["Automations"].append(f"- Wizard `{wiz}`: {mr.page_link('Reference/Wizards', wiz)}")
    sections["See also"].append(f"- {mr.page_link('Manual')}: all areas")
    from src.vault import store as vs
    lines = ["---", f"area: {area['id']}", f"title: {vs._emit_value(area['page'])}",
             f"summary: {vs._emit_value(area['summary'])}", "status: stub", "---", f"# {area['page']}", "", area["summary"], ""]
    for name in manual_installer.TEMPLATE_SECTIONS:
        lines += [f"## {name}", ""]
        if name not in ("Agent tools", "Settings", "Automations", "See also") or not sections[name]:
            lines += [todo, ""]
        if sections[name]:
            lines += sections[name] + [""]
    return "\n".join(lines)


def index_text() -> str:
    from src.vault.manual import reference as mr
    lines = ["---", "area: manual", "title: Manual", "summary: \"Map of the app manual: one page per area, "
             "plus generated reference pages.\"", "aliases: [App manual, Outis manual]", "---", "# Manual", "",
             "What the app can do, one page per area. Terse. Pages are read-only (shipped, refreshed on upgrade); "
             "\"Make a personal copy\" keeps your own notes in Manual/Notes/.", "",
             "Agent: find the section with `find_wiki` action `manual` (filter `area`, `tool`, `panel`, `kind`, "
             "`query`) or search (folder Manual), then read one section: "
             "`find_wiki` read with target `Manual/<Page>#<Section>`.", "", "## Areas", ""]
    for area in mr.areas():
        lines.append(f"- {mr.page_link(area['page'])}: {area['summary']}")
    lines += ["", "## Reference", "", "Generated from the source on every upgrade.", ""]
    for title, _render, _kind in mr.REFERENCE_PAGES:
        lines.append(f"- {mr.page_link('Reference/' + title)}")
    lines.append("")
    return "\n".join(lines)


def make_stubs() -> list:
    from src.vault.manual import installer as manual_installer
    from src.vault.manual import reference as mr
    from src.constants import MANUAL_SOURCE_DIR
    root = Path(MANUAL_SOURCE_DIR)
    root.mkdir(parents=True, exist_ok=True)
    made = []
    index = root / manual_installer.INDEX_PAGE
    if not index.exists():
        index.write_text(index_text(), encoding="utf-8")
        made.append(index.name)
    for area in mr.areas():
        path = root / f"{area['page']}.md"
        if not path.exists():
            path.write_text(stub_text(area), encoding="utf-8")
            made.append(path.name)
    return made


def check() -> int:
    from src.vault.manual import reference as mr
    problems = 0
    for kind, items in mr.uncovered().items():
        if items:
            problems += len(items)
            print(f"No area claims these {kind}: {', '.join(items)}")
    for claim in mr.stale_claims():
        problems += 1
        print(f"Claim matches nothing: {claim}")
    if not problems:
        print("Every tool, setting, slash command, built-in action, wizard and shortcut is covered.")
    from src.vault.manual import installer as manual_installer
    for row in manual_installer.size_goal_findings(manual_installer.build_pages()):
        head = f"Over the size goal: {row['page']} ({row['chars']} > {row['goal']} characters)"
        print(f"{head}; reason: {row['reason']}" if row["reason"] else
              f"Warning: {head}, no `size_goal_exceeded` reason; trim it, split it, or give a reason.")
    return 1 if problems else 0


def write_out(out: Path) -> int:
    from src.vault.manual import installer as manual_installer
    from src.vault import store as vs
    pages = manual_installer.build_pages()
    for rel, page in pages.items():
        path = out / manual_installer.folder() / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        fm = vs.edit_frontmatter(None, {**page["props"], "manual_version": page["version"]})
        path.write_text(vs.join_frontmatter(fm, page["body"]), encoding="utf-8")
    print(f"Wrote {len(pages)} pages under {out / manual_installer.folder()}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="report uncovered items; exit 1 if any")
    ap.add_argument("--out", type=Path, help="write the built pages under this folder")
    ap.add_argument("--stubs", action="store_true", help="create missing area pages and the index")
    args = ap.parse_args(argv)
    if not (args.check or args.out or args.stubs):
        ap.print_help()
        return 0
    rc = 0
    if args.stubs:
        made = make_stubs()
        print("Created: " + (", ".join(made) if made else "nothing (all pages exist)"))
    if args.out:
        rc |= write_out(args.out)
    if args.check:
        rc |= check()
    return rc


if __name__ == "__main__":
    import os
    import tempfile
    with tempfile.TemporaryDirectory(prefix="outis-manual-") as _tmp:
        os.environ["OUTIS_DATA_DIR"] = _tmp
        sys.exit(main())
