"""visual-tool ``about=<library>`` -> the agent library reference in the manual.

The references are manual pages (``resources/manual/Agent/<Library>.md``, installed as ``Manual/Agent/...``);
about= returns the page's summary, its first section in full (the starting point) and the other sections with
one line each plus the read call, so the agent reads only the section it needs.
"""
from __future__ import annotations

import os
from typing import Optional

TOPICS = {
    "Manim": ("manim_reference", "manim_api", "manim_render", "mathtex"),
    "Manim graphs and 3D": ("manim_graphs", "manim_3d", "manim_axes", "manim_camera", "threedscene"),
    "Manim objects": ("manim_objects", "mobjects", "manim_mobjects", "manim_shapes", "manim_positioning"),
    "Manim examples basics": ("manim_examples", "manim_examples_basics", "manim_add_play", "manim_z_index",
                              "manim_copy", "manim_vgroup", "manim_fonts"),
    "Manim examples animations and timing": ("manim_examples_animation", "manim_examples_timing", "manim_transform",
                                             "manim_rotate", "manim_rate_func", "manim_lagged_start"),
    "Manim examples updaters and graphs": ("manim_examples_updaters", "manim_examples_graphs", "manim_updaters",
                                           "manim_valuetracker", "manim_traced_path", "manim_riemann", "manim_plot"),
    "Manim examples maths and geometry": ("manim_examples_maths", "manim_examples_geometry", "manim_brace",
                                          "manim_angle", "manim_boolean_ops", "manim_transform_matching_tex"),
    "Manim examples tables charts and code": ("manim_examples_tables", "manim_table", "manim_code", "manim_barchart",
                                              "manim_graph_network"),
    "Manim examples camera and 3D": ("manim_examples_camera", "manim_examples_3d", "manim_moving_camera",
                                     "manim_zoomed_scene", "manim_surface"),
    "Cutout examples cast and places": ("cutout_examples", "cutout_examples_cast", "cutout_examples_places",
                                        "chase_examples", "scenery_examples"),
    "Cutout examples beats and timing": ("cutout_examples_timing", "cutout_examples_beats", "beat_examples",
                                         "jump_examples", "pose_examples"),
    "Faces examples characters": ("faces_examples", "face_examples", "faces_examples_characters", "lipsync_examples",
                                  "expression_examples", "caption_examples"),
    "Faces examples scene faces": ("faces_examples_scene", "face_element_examples", "viseme_examples"),
    "Camera and sound examples framing and moves": ("camera_examples", "camera_sound_examples", "framing_examples",
                                                    "parallax_examples"),
    "Camera and sound examples music and sound": ("sound_examples", "music_examples", "marker_examples",
                                                  "sfx_examples"),
    "Rigs examples library and motions": ("rigs_examples", "rig_examples", "motion_examples", "rigs_examples_library",
                                          "params_examples"),
    "Rigs examples props and other bodies": ("rigs_examples_props", "prop_motion_examples", "vehicle_examples",
                                             "bird_fish_examples"),
    "Rigs examples looks and joints": ("rigs_examples_looks", "rigs_examples_map", "recolour_examples",
                                       "variant_examples", "map_examples", "retarget_examples"),
    "Rigs examples building your own": ("rigs_examples_build", "own_rig_examples", "save_rig_examples",
                                        "emitter_examples"),
    "Rigs examples own motions": ("rigs_examples_motions", "own_motion_examples", "save_motion_examples",
                                  "by_plan_examples"),
    "Rigs examples auto-rig and video": ("rigs_examples_autorig", "autorig_examples", "mocap_examples",
                                         "motion_from_video_examples"),
    "Rigs examples physics and IK": ("rigs_examples_physics", "physics_examples", "ik_examples", "bounce_examples"),
    "Rigs examples attach and layers": ("rigs_examples_attach", "attach_examples", "rigs_examples_layers",
                                        "draw_order_examples"),
    "Animation examples": ("animation_examples", "examples_index", "all_examples", "example_pages"),
    "Storyboard examples seed and render": ("storyboard_examples", "board_examples", "storyboard_examples_seed",
                                            "storyboard_examples_render"),
    "Storyboard examples blocks and ops": ("storyboard_examples_ops", "board_examples_ops", "storyboard_examples_blocks",
                                           "storyboard_examples_characters"),
    "Video examples timeline": ("video_examples", "make_video_examples", "video_examples_timeline",
                                "video_examples_clips", "video_examples_transitions"),
    "Video examples helpers": ("video_examples_helpers", "video_examples_probe", "video_examples_transcribe",
                               "video_examples_thumbnail", "video_examples_silences"),
    "Video examples layers and delivery": ("video_examples_layers", "video_examples_final", "video_examples_delivery",
                                           "video_examples_chapters"),
    "Video examples sound and captions": ("video_examples_sound", "video_examples_narration", "video_examples_music",
                                          "video_examples_captions", "video_examples_beats"),
    "Code frames examples matplotlib and NumPy": ("code_examples", "code_frames_examples", "matplotlib_examples",
                                                  "numpy_examples", "simulation_examples"),
    "Code frames examples Pillow and helpers": ("pillow_examples", "outis_anim_examples", "frames_examples",
                                                "code_examples_pillow"),
    "SVG and Lottie examples": ("svg_examples", "animated_svg_examples", "lottie_examples", "css_examples",
                                "smil_examples"),
    "Scene examples shapes and text": ("scene_examples", "scene_examples_shapes", "shape_examples", "text_examples",
                                       "arrow_examples", "icon_examples"),
    "Scene examples colour and light": ("scene_examples_colour", "gradient_examples", "colour_scale_examples",
                                        "glow_examples", "clip_examples"),
    "Scene examples motion and keys": ("scene_examples_motion", "keys_examples", "easing_examples", "pivot_examples",
                                       "counting_examples"),
    "Scene examples timing and order": ("scene_examples_timing", "squash_examples", "draw_order_examples",
                                        "loop_examples"),
    "Scene examples maths and paths": ("scene_examples_maths", "path_examples", "along_examples", "repeat_examples",
                                       "flicker_examples"),
    "Scene examples groups states and layers": ("scene_examples_states", "states_examples", "joint_examples",
                                                "sprite_examples", "layer_examples", "spec_file_examples"),
    "Recipe examples ready motions": ("recipe_examples", "transfer_examples", "counter_examples", "progress_examples",
                                      "field_examples", "particles_examples", "annotate_examples", "cycle_examples"),
    "Template examples charts and diagrams": ("template_examples", "chart_examples", "diagram_examples",
                                              "animate_examples", "mermaid_examples", "qr_examples",
                                              "data_file_examples"),
    "Card examples figures and comparisons": ("card_examples", "card_examples_figures", "figure_examples",
                                              "compare_examples", "ranking_examples"),
    "Card examples lists and words": ("card_examples_lists", "steps_examples", "timeline_examples", "quote_examples",
                                      "profile_examples"),
    "Card examples batches and saved cards": ("card_examples_saved", "batch_examples", "saved_card_examples",
                                              "card_method_examples"),
    "Title examples blocks and series": ("title_examples", "title_card_examples", "lower_third_examples",
                                         "end_card_examples", "bumper_examples"),
    "Effects examples finish and style": ("effects_examples", "effect_examples", "style_pass_examples",
                                          "grade_examples", "light_effect_examples"),
    "Effects examples layers keys and stacks": ("effects_examples_keys", "keyed_effect_examples",
                                                "rack_focus_examples", "saved_effects_examples",
                                                "clip_effect_examples"),
    "Look examples looks and templates": ("look_examples", "looks_examples", "saved_look_examples",
                                          "look_part_examples", "saved_template_examples"),
    "outis_anim helpers": ("outis_anim_reference", "outis_anim_api", "frames_helpers", "sprite_sheet",
                           "contact_sheet", "colourise"),
    "Animated SVG": ("animated_svg", "svg_animation", "css_animation", "smil", "svg_css", "raw_svg_animation"),
    "Pillow": ("pillow", "pil", "imagedraw"),
    "Matplotlib animation": ("matplotlib", "mpl", "funcanimation", "matplotlib_animation"),
    "NumPy simulation": ("numpy", "simulation", "simulate", "numpy_simulation"),
    "LaTeX": ("tex", "latex_reference", "latex_packages", "tikz", "pgfplots"),
    "Lottie and SVG animation": ("lottie", "lottie_json", "bodymovin", "lottie_reference"),
    "Animation guide": ("guide_animation", "animation_guide", "guide_levels", "guide_hub", "guide_routes",
                        "animation", "animations", "how_to_animate", "guide_chain"),
    "Cutout animation guide": ("guide_cutout", "cutout_guide", "guide_characters", "character_guide"),
    "Rigs and motion guide": ("guide_rigs", "guide_rig", "guide_motion", "guide_motions", "guide_retarget",
                              "rig_guide", "motion_guide"),
    "Building rigs and motions guide": ("guide_build_rigs", "guide_build_motions", "guide_own_rig", "guide_save_rig",
                                        "build_rig_guide", "guide_rig_format", "guide_motion_format"),
    "Faces and lip sync guide": ("guide_faces", "guide_face", "guide_lipsync", "guide_lip_sync", "guide_expressions",
                                 "face_guide", "lipsync_guide"),
    "IK and physics guide": ("guide_physics", "guide_ik", "guide_jump", "physics_guide", "ik_guide"),
    "Auto-rig and motion from video guide": ("guide_autorig", "guide_auto_rig", "guide_mocap", "guide_motion_from_video",
                                             "autorig_guide", "mocap_guide"),
    "Camera and sound guide": ("guide_camera", "guide_sound", "guide_staging", "guide_beats", "camera_guide",
                               "sound_guide"),
    "Scenes and layers guide": ("guide_scenes", "guide_scene", "scene_guide"),
    "Layers and stacking guide": ("guide_layers", "guide_stacking", "guide_draw_order", "layers_guide"),
    "Recipes and templates guide": ("guide_recipes", "guide_recipe", "recipes_guide"),
    "Effects and style guide": ("guide_effects", "guide_style", "guide_finish", "effects_guide", "style_guide"),
    "Storyboard and Adjust guide": ("guide_storyboard", "guide_adjust", "storyboard_guide", "adjust_guide"),
    "Storyboard blocks and ops guide": ("guide_board_ops", "guide_storyboard_ops", "storyboard_ops_guide",
                                        "guide_board_keys", "guide_board_attach"),
    "Storyboard to video guide": ("guide_board_to_video", "guide_storyboard_video", "storyboard_video_guide",
                                  "guide_scene_to_video"),
    "Coordinates and placement guide": ("coordinates", "coordinate", "coords", "axes", "axis", "units", "origin",
                                        "rotation", "rotate", "pivot", "pivots", "positions", "position",
                                        "positioning", "guide_coordinates", "coordinates_guide"),
    "Character and board placement guide": ("placement", "placing", "place", "guide_placement", "placement_guide",
                                            "ground_line", "size_cm", "gap", "facing"),
    "Placement details guide": ("placement_details", "guide_placement_details", "placement_details_guide",
                                "gradient_direction", "gradient_centre", "recipe_lengths", "old_documents",
                                "code_routes"),
    "Video sound and captions guide": ("guide_video_sound", "guide_narration", "guide_captions",
                                       "video_sound_guide"),
}
SUMMARY_LINE = 150


def section_line(text: str, limit: int = SUMMARY_LINE) -> str:
    """A section's index line: its first sentence whole (never cut mid-definition); a sentence past 2 x ``limit``
    stops at its last clause break before that and says the rest is in the section."""
    first = next((ln.strip(" -") for ln in str(text or "").splitlines() if ln.strip() and not ln.startswith("```")
                  and not ln.lstrip().startswith(("|", "!["))), "")
    end = next((i + 1 for i, ch in enumerate(first) if ch in ".!?" and (i + 1 == len(first) or first[i + 1] == " ")
                and i + 1 > 3), len(first))
    sent = first[:end].strip()
    if len(sent) <= 2 * limit:
        return sent
    cut = max(sent.rfind("; ", 0, 2 * limit), sent.rfind(": ", 0, 2 * limit), sent.rfind(", ", 0, 2 * limit))
    return (sent[:cut] if cut > limit // 2 else sent[:2 * limit].rsplit(" ", 1)[0]).rstrip(" ,;:") + \
        " (more in the section)"
GUIDE_FOR = {
    "guide_cutout": ("cutout", "cutout_animation", "recipe_cutout"),
    "guide_rigs": ("rig", "rigs", "motion", "motions", "clip", "clips"),
    "guide_faces": ("face", "faces", "expression", "expressions", "lipsync", "lip_sync", "visemes"),
    "guide_physics": ("physics", "jump", "land", "ik", "look_at", "touches", "motion_fx", "bounce", "settle",
                      "attach", "attaching", "detach", "connect", "attach_to", "riding", "carry"),
    "guide_autorig": ("autorig", "auto_rig", "rig_from_picture", "rig_from_image", "mocap", "motion_from_video",
                      "pose", "pose_track", "motion_capture"),
    "guide_camera": ("camera", "staging", "parallax", "depth", "letterbox", "framing", "follow",
                     "follow_cam", "sound", "sounds", "audio", "beats", "beat", "markers", "snap", "sfx", "sound_sync"),
    "guide_layers": ("layers", "layer", "stacking", "z_order", "draw_order", "above", "below",
                     "cutout_layers"),
    "guide_recipes": ("recipe", "recipes", "transfer", "cycle", "before_after", "counter", "progress", "field",
                      "particles", "annotate", "mermaid"),
    "guide_effects": ("effects", "finish", "post", "style", "styles", "style_passes", "passes", "line_boil", "boil",
                      "cel", "rim", "ink", "paper", "film", "grade", "colour_grade"),
}


HUB = "guide_animation"


def hub_line() -> str:
    """One line naming the hub (no topic, an unknown one, the guide list)."""
    return (f"Animation or video, any route: start at about={HUB} (Manual/Agent/{page_for(HUB)}): pick a route, "
            "levels L1-L4, every guide by route and level, board to final video.")


def reference(about: str, body: str = "") -> str:
    """An error's tail: a short reference inline, a long one as its about= call (an error is a repair line, never a
    sheet dump)."""
    from src.constants import VISUAL_ERROR_REFERENCE_MAX_CHARS
    if body and len(body) <= VISUAL_ERROR_REFERENCE_MAX_CHARS:
        return "\n\nExpected:\n" + body
    from src.tools.impl.visual_text import TOOL
    from src.tools.impl.visual_tools import topic_owner
    tool = topic_owner(about) or TOOL.get()
    return f'\n\nReference (not repeated here): {tool} {{"about": "{about}"}}.'


def route_label(fields) -> str:
    """The route an error header names ("Invalid cutout", "Invalid scene")."""
    return str((fields or {}).get("_route") or "scene") if isinstance(fields, dict) else "scene"


def is_guide(page: str) -> bool:
    return page.endswith(" guide")


def guide_pointer(topic: str) -> str:
    """"" or one line naming the step-by-step guide for a reference topic."""
    key = str(topic or "").strip().lower().replace("-", "_").replace(" ", "_")
    if key.startswith("effects_"):
        key = "effects"
    hit = next((about for about, words in GUIDE_FOR.items() if key in words), "")
    if not hit:
        from src.gallery.visuals import effects as FX
        hit = "guide_effects" if FX.wants_topic(key) else ""
    if not hit:
        return ""
    return (f"Step by step (procedure by level, calls that work as written): about={hit} "
            f"(Manual/Agent/{page_for(hit)}); all guides: about=guides.")


def page_for(topic: str) -> Optional[str]:
    key = str(topic or "").strip().lower().replace("-", "_").replace(" ", "_")
    for page, words in TOPICS.items():
        if key in words:
            return page
    return None


def describe(topic: str) -> Optional[str]:
    """about= text for a library topic, None when ``topic`` is not one."""
    page = page_for(topic)
    if not page:
        return None
    from src import constants as C
    from src.vault import store as vs
    from src.vault.manual.map import parse_sections
    path = os.path.join(C.MANUAL_SOURCE_DIR, C.MANUAL_AGENT_FOLDER, page + ".md")
    try:
        with open(path, encoding="utf-8") as fh:
            fm_text, body = vs.split_frontmatter(fh.read())
    except OSError:
        return None
    fm = vs.parse_frontmatter(fm_text)
    target = f"{C.VAULT_MANUAL_FOLDER}/{C.MANUAL_AGENT_FOLDER}/{page}"
    secs = [s for s in parse_sections(body) if s["level"] == 2]
    out = [f"{page}{'' if is_guide(page) else ' reference'}: {fm.get('summary') or ''}".strip()]
    if secs:
        out += ["", f"## {secs[0]['heading']}", secs[0]["text"]]
    if len(secs) > 1:
        out += ["", f"More sections (find_wiki action=read target=\"{target}#<Section>\"):"]
        for s in secs[1:]:
            out.append(f"- {s['heading']}: {section_line(s['text'])}")
    if is_guide(page):
        out += ["", "Other guides: about=guides lists them."]
        return "\n".join(out)
    others = [p for p in TOPICS if p != page and not is_guide(p)]
    out += ["", "Other library references: " + ", ".join(f"about={TOPICS[p][0]}" for p in others) + "."]
    return "\n".join(out)
