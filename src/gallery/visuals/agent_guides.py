"""Visual tools' ``about=guides`` / ``about=guide_<topic>`` -> agent how-to guides.

Guides are manual pages (``resources/manual/Agent/Guides/<Name>.md``, installed as ``Manual/Agent/Guides/...``):
step-by-step procedures per agent level with calls to copy (every ``json <tool>`` block is one tool call's
arguments, run by tests/gallery/test_agent_guides.py). about= returns the whole guide (they stay short); a guide
over ``GUIDE_FULL_CHARS`` returns its first section plus one line per other section and the read call.
"""
from __future__ import annotations

import os
from typing import Optional

GUIDES = {
    "Making cards": ("guide_cards", "guide_card", "card_guide", "cards_guide", "guide_batch"),
    "Looks and saved templates": ("guide_looks", "guide_look", "guide_templates", "guide_saved_templates", "looks_guide"),
    "Title cards and blocks": ("guide_titles", "guide_title_cards", "guide_blocks", "titles_guide", "blocks_guide"),
    "Choosing the output format": ("guide_vector", "guide_svg", "guide_lottie", "guide_format", "vector_guide"),
    "Editing videos": ("guide_video", "guide_timeline", "guide_make_video", "guide_media_bin", "video_guide"),
    "Exporting LaTeX": ("guide_latex", "guide_latex_export", "guide_export", "latex_guide"),
    "Manim route": ("guide_manim", "manim_guide_steps", "guide_maths"),
    "Organising the Studio library": ("guide_studio", "guide_library", "guide_organise", "studio_guide", "library_guide"),
    "Making assets": ("guide_assets", "guide_asset", "assets_guide", "guide_art_styles"),
    "Making actions": ("guide_actions", "guide_verbs", "guide_verb", "actions_guide", "verbs_guide"),
    "Making interiors": ("guide_interiors", "guide_rooms", "guide_room", "interiors_guide", "guide_sets"),
    "Using library assets": ("guide_library_assets", "library_assets", "assets", "asset_library", "props",
                             "prop_motions", "prop_motion", "shadow", "ground_shadow", "packs", "asset_packs",
                             "body_plans", "plans", "variants", "states", "views", "art_style", "guide_props"),
    "Code routes": ("guide_code", "guide_python", "guide_code_routes", "code_guide", "python_guide", "guide_frames"),
    "Card methods of your own": ("guide_card_methods", "guide_card_method", "guide_card_layout", "guide_own_card",
                                 "card_method_guide"),
}
LIST_WORDS = ("guides", "guide", "how_to", "howto", "agent_guides")
GUIDE_FULL_CHARS = 9000
SUMMARY_LINE = 150


def page_for(topic: str) -> Optional[str]:
    key = str(topic or "").strip().lower().replace("-", "_").replace(" ", "_")
    for page, words in GUIDES.items():
        if key in words:
            return page
    return None


def _folder() -> str:
    from src import constants as C
    return os.path.join(C.MANUAL_SOURCE_DIR, C.MANUAL_AGENT_FOLDER, C.MANUAL_AGENT_GUIDES_FOLDER)


def _target(page: str) -> str:
    from src import constants as C
    return f"{C.VAULT_MANUAL_FOLDER}/{C.MANUAL_AGENT_FOLDER}/{C.MANUAL_AGENT_GUIDES_FOLDER}/{page}"


def _read(page: str):
    from src.vault import store as vs
    try:
        with open(os.path.join(_folder(), page + ".md"), encoding="utf-8") as fh:
            fm_text, body = vs.split_frontmatter(fh.read())
    except OSError:
        return None, ""
    return vs.parse_frontmatter(fm_text), body


def _short(summary: str) -> str:
    """Summary without its "Agent guide to X in Outis:" lead, cut at a word."""
    text = str(summary or "")
    if text.startswith("Agent guide") and ": " in text:
        text = text.split(": ", 1)[1]
    if len(text) > SUMMARY_LINE:
        text = text[:SUMMARY_LINE].rsplit(" ", 1)[0] + " ..."
    return text


def _other_guides(keep=None) -> list:
    """Guide pages kept beside the library references (``Manual/Agent/<Name> guide``), read by their target."""
    from src import constants as C
    from src.vault import store as vs
    folder = os.path.join(C.MANUAL_SOURCE_DIR, C.MANUAL_AGENT_FOLDER)
    out = []
    try:
        names = sorted(f for f in os.listdir(folder) if f.endswith(" guide.md"))
    except OSError:
        return out
    for name in names:
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                fm = vs.parse_frontmatter(vs.split_frontmatter(fh.read())[0])
        except OSError:
            continue
        if keep is not None and not keep(name[:-3]):
            continue
        target = f"{C.VAULT_MANUAL_FOLDER}/{C.MANUAL_AGENT_FOLDER}/{name[:-3]}"
        from src.gallery.visuals.library_refs import TOPICS as _REFS
        words = _REFS.get(name[:-3])
        how = f"about={words[0]}, " if words else ""
        out.append(f"- {how}{name[:-3]} (find_wiki action=read target=\"{target}\"): {_short(fm.get('summary'))}")
    return out


def listing(tool: str = "draw_custom", keep=None) -> str:
    """The guide list for ``tool``'s about=guides; ``keep(page)`` false = another tool's guide (left out)."""
    from src.gallery.visuals.library_refs import hub_line
    out = [hub_line(),
           f"Agent guides (step-by-step, by level, calls to copy): {tool} about=<name>, or find_wiki "
           "action=read target=\"Manual/Agent/Guides/<Page>\"."]
    for page, words in GUIDES.items():
        if keep is not None and not keep(page):
            continue
        fm, _body = _read(page)
        out.append(f"- about={words[0]} ({page}): {_short((fm or {}).get('summary'))}")
    return "\n".join(out + _other_guides(keep))


def describe(topic: str) -> Optional[str]:
    """about= text for a guide topic (or the guide list), None when ``topic`` is neither."""
    key = str(topic or "").strip().lower().replace("-", "_").replace(" ", "_")
    if key in LIST_WORDS:
        return listing()
    page = page_for(key)
    if not page:
        return None
    fm, body = _read(page)
    if fm is None:
        return None
    head = f"{page} guide: {fm.get('summary') or ''}".strip()
    body = body.strip()
    if len(body) <= GUIDE_FULL_CHARS:
        return head + "\n\n" + body
    from src.vault.manual.map import parse_sections
    secs = [s for s in parse_sections(body) if s["level"] == 2]
    out = [head]
    if secs:
        out += ["", f"## {secs[0]['heading']}", secs[0]["text"]]
    if len(secs) > 1:
        out += ["", f"More sections (find_wiki action=read target=\"{_target(page)}#<Section>\"):"]
        for s in secs[1:]:
            from src.gallery.visuals.library_refs import section_line
            out.append(f"- {s['heading']}: {section_line(s['text'], SUMMARY_LINE)}")
    return "\n".join(out)
