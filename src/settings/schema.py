"""One spec and one check per settings key."""
from __future__ import annotations

import functools
import json
import math
import re
from typing import Any, Callable

from src import constants as C
from src.settings.store import DEFAULT_SETTINGS, RETIRED_SETTING_KEYS

# ── choices (value, label): one option list per key ───────────────────────

_ONOFF = (("off", "Off"), ("on", "On"))

CHOICES: dict[str, tuple[tuple[Any, str], ...]] = {
    "image_quality": (("low", "Low"), ("medium", "Medium"), ("high", "High")),
    "image_visual_font": (("theme", "Theme font"), ("worksans", "Work Sans"), ("figtree", "Figtree"),
                          ("sans", "Inter"), ("opendyslexic", "OpenDyslexic"), ("serif", "Serif"),
                          ("mono", "Monospace")),
    "image_visual_theme": (("app", "Match app theme"), ("dark", "Dark"), ("light", "Light")),
    "image_visual_format": (("auto", "Auto (SVG when all vector)"), ("webp", "WebP"), ("png", "PNG"),
                            ("svg", "SVG (vector when possible)")),
    "image_visual_anim_quality": (
        ("draft", f"Draft (drawings {C.VISUAL_SCENE_DRAFT_SIDE}p, up to {C.VISUAL_SCENE_DRAFT_FPS} fps; Manim "
                  f"{C.VISUAL_MANIM_DRAFT_SIZE[0]}x{C.VISUAL_MANIM_DRAFT_SIZE[1]}, {C.VISUAL_MANIM_DRAFT_FPS} fps)"),
        ("final", f"Final (drawings full size; Manim {C.VISUAL_MANIM_FINAL_SIZE[0]}x{C.VISUAL_MANIM_FINAL_SIZE[1]}, "
                  f"{C.VISUAL_MANIM_FINAL_FPS} fps)")),
    "vision_max_image_side": tuple((n, "Original (shrunk only when the model's limit needs it)" if n == 0 else f"{n} px") for n in C.VISION_IMAGE_SIDES),
    "tts_speed": (("0.5", "0.5x"), ("0.75", "0.75x"), ("1", "1x (normal)"), ("1.25", "1.25x"),
                  ("1.5", "1.5x"), ("2", "2x")),
    "stt_media_model": (("", "Auto (small for short clips)"), ("tiny", "tiny (fastest)"), ("base", "base"),
                        ("small", "small")),
    "search_provider": (("auto", "Auto (SearXNG, then fallbacks)"), ("searxng", "SearXNG (self-hosted)"),
                        ("duckduckgo", "DuckDuckGo (free, no key)"), ("brave", "Brave Search"),
                        ("google_pse", "Google PSE"), ("tavily", "Tavily"), ("serper", "Serper.dev"),
                        ("you_com", "You.com (free, key optional)"), ("disabled", "Disabled")),
    "research_search_provider": (("", "Same as web search"), ("auto", "Auto (SearXNG, then fallbacks)"),
                                 ("searxng", "SearXNG (self-hosted)"), ("duckduckgo", "DuckDuckGo (free, no key)"),
                                 ("brave", "Brave Search"), ("google_pse", "Google PSE"), ("tavily", "Tavily"),
                                 ("serper", "Serper.dev"), ("you_com", "You.com (free, key optional)"),
                                 ("disabled", "Disabled")),
    "fetch_backend": (("auto", "Auto (WebExplorer when the stack runs it)"), ("webexplorer", "WebExplorer container"),
                      ("builtin", "Built-in fetcher")),
    "search_safesearch": (("strict", "Strict"), ("moderate", "Moderate"), ("off", "Off")),
    "research_questions": (("ask", "Ask before the run"), ("skip", "Skip")),
    "research_followup_questions": (("auto", "When useful"), ("always", "Always"), ("never", "Never")),
    "research_default_format": (("full_report", "Full report"), ("classic", "Classic report"),
                                ("literature_review", "Literature review"), ("brief", "Brief"),
                                ("decision_memo", "Decision memo"),
                                ("comparison_table", "Comparison table"), ("checklist", "Checklist"), ("faq", "FAQ"),
                                ("digest", "Digest"), ("slide_outline", "Slide outline"),
                                ("auto", "Let the agent decide")),
    "research_default_style": (("analytical", "Analytical"), ("narrative", "Narrative"), ("argument", "Argument"),
                               ("comparative", "Comparative"), ("technical", "Technical"), ("briefing", "Briefing"),
                               ("auto", "Let the agent decide")),
    "research_default_length": (("", "For the format"), ("short", "Short"), ("medium", "Medium"), ("long", "Long"),
                                ("auto", "Let the agent decide")),
    "research_default_depth": (("full", "Full synthesis"), ("outline", "Outline first"), ("quick", "Quick")),
    "research_citation_style": (("numbered", "Numbered [1]"), ("inline", "Inline (Author, site)"), ("links", "Links"),
                                ("footnotes", "Footnotes"), ("source_list", "Source list only")),
    "research_diagrams": (("classic", "Classic"), ("visuals", "Visuals (light and dark)")),
    "visual_canvas": (("fit", "Fit the content"), ("template", "Template width")),
    "visual_shadow": (("style", "Each style's own"), ("ellipse", "Soft ellipse"), ("long", "Long cast shadow"),
                      ("none", "None")),
    "visual_art_style": tuple((s, C.ASSET_STYLE_LABELS[s]) for s in C.ASSET_STYLES),
    "latex_document_theme": (("classic", "Classic"), ("modern", "Modern"), ("academic", "Academic"),
                             ("tufte", "Tufte"), ("memo", "Memo")),
    "latex_report_theme": (("classic", "Classic"), ("modern", "Modern"), ("academic", "Academic"),
                           ("tufte", "Tufte"), ("briefing", "Briefing")),
    "latex_document_variation": (("neutral", "Neutral"), ("accent", "Accent"), ("app", "App theme, compact"),
                                 ("print", "Two-column print")),
    "latex_report_variation": (("neutral", "Neutral"), ("accent", "Accent"), ("app", "App theme, compact"),
                               ("print", "Two-column print")),
    "agent_approval_mode": (("auto_review", "Auto-review"), ("manual", "Manual only")),
    "vault_after_outside": (("review", "Auto-review decides"), ("ask", "Ask me each use")),
    "outside_sandbox_runs": (("on", "Outis container, and host when set up"), ("outis", "Outis container only"),
                             ("off", "Off")),
    "outside_sandbox_approval": (("manual", "Ask every call"), ("auto_review", "Auto-review"),
                                 ("chat", "Ask once per chat, then auto-review")),
    "persona_auto_switch": (("off", "Only when I pick"), ("suggest", "Suggest a switch"), ("auto", "Switch automatically")),
    "plan_cards_mode": (("first_and_big", "First message and big tasks"), ("big", "Big tasks"),
                        ("always", "Before any change"), ("off", "Only in Plan mode")),
    "plan_edits_ask": (("always", "Always"), ("outside", "Only after outside content"),
                       ("never", "Never (applied, shown as changed, Undo)")),
    "plan_outside_adds": (("ask", "Ask with a plan change card"), ("direct", "Apply directly (marked)")),
    "chat_grant_groups": (("at_once", "At once"), ("on_use", "Once one of them is called")),
    "agent_empty_final_retry": _ONOFF,
    "agent_input_token_budget_mode": (("auto", "Auto: scale to the model"), ("fixed", "Fixed"), ("off", "Off: no trimming")),
    "lookout_mode": _ONOFF,
    "lookout_tell_agent": _ONOFF,
    "lookout_every": ((0, "Off (Review only)"), (1, "Every message"),
                      *((n, f"Every {n} messages") for n in C.LOOKOUT_EVERY_CHOICES if n != 1)),
    "lookout_interrupt": (("off", "Off (next message only)"), ("important", "Important only"),
                          ("all", "All tips and checks")),
    "lookout_first_answer": (("off", "Off"), ("quick", "Quick check")),
    "lookout_lessons": (("on", "Fixes, patterns, preferences, shortcuts"), ("problems", "Only when something went wrong")),
    "email_calendar_changes": (("ask", "Ask first"), ("auto", "Apply, tell me, with Undo")),
    "memory_ask_check": (("all", "All new memories"), ("outside", "Only from outside content"), ("off", "Off")),
    "trust_triage": (("model", "Scan, then reviewer model: clean = trusted"), ("scan", "Scan only: flags, never trusts"),
                     ("off", "Off: every item waits for you")),
    "memory_digest_when": (("minutes", f"At most every {C.TRUST_REVIEW_DIGEST_MINUTES} minutes"),
                           ("run", "Once per run, when it ends")),
    **{f"model_share_{c}": (("idle", "Wait until the model is idle"),
                            ("slot", "Use a free slot (leave some for chat)"),
                            ("queue", "Run anyway (queue on the server)"),
                            *((("cancel", "Wait until idle, stop when I use Outis"),) if c == "automations" else ()))
       for c in C.MODEL_SHARE_CONSUMERS},
    "automation_audit_day": tuple((i, d) for i, d in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                                                         "Saturday", "Sunday"))),
    "agent_prompt_variant": (("auto", "Auto"), ("full", "Full"), ("compact", "Compact")),
    "organise_thinking": (("off", "Off (fastest)"), ("on", "On: the model's own default"), ("low", "Low"),
                          ("medium", "Medium"), ("high", "High")),
}
SWITCHES = {"lookout_mode": ("off", "on"), "lookout_tell_agent": ("off", "on")}
DRAFT_CARD_MODE_CHOICES = (("notify", "Save and show"), ("always", "Ask before saving"),
                           ("big", "Ask for big changes"), ("never", "Save silently"))
_DRAFT_TYPE_LABELS = {"automations": "Automations", "skills": "Skills", "tasks": "Tasks", "documents": "Documents"}

DISPLAY_SCALES: dict[str, tuple[int, str]] = {
    "automation_run_timeout_seconds": (60, "minutes"),
    "automation_idle_timeout_seconds": (60, "minutes"),
    "research_stall_timeout_seconds": (60, "minutes (0 = never)"),
    "organise_stall_timeout_seconds": (60, "minutes (0 = never)"),
    "organise_run_limit_seconds": (60, "minutes (0 = no limit)"),
}

# ── numbers: (low, high, step, unit) ──────────────────────────────────────

NUMBERS: dict[str, tuple] = {
    "agent_max_rounds": (1, 500, 1, "steps"),
    "wakeup_max_pending": (1, 10, 1, "wakeups"),
    "wakeup_max_per_day": (0, 500, 1, "wakeups"),
    "wakeup_max_idle": (1, 10, 1, "wakeups"),
    "wakeup_min_delay_minutes": (1, 60, 1, "min"),
    "wakeup_loop_max": (1, 50, 1, "turns"),
    "goal_max_turns": (1, 1000, 1, "turns"),
    "goal_max_hours": (1, 168, 1, "h"),
    "video_render_max_minutes": (1, C.VIDEO_RENDER_MAX_MINUTES_LIMIT, 1, "min"),
    "goal_max_idle": (1, 20, 1, "turns"),
    "lead_max_hours": (1, C.LEAD_MAX_HOURS_CAP, 1, "h"),
    "lead_max_turns": (1, C.LEAD_MAX_TURNS_CAP, 1, "turns"),
    "lead_max_chats": (1, C.LEAD_MAX_CHATS_CAP, 1, "chats"),
    "helper_max_parallel": (0, 8, 1, "helpers"),
    "helper_max_per_day": (0, 200, 1, "helpers"),
    "helper_max_rounds": (1, 200, 1, "steps"),
    "helper_timeout_minutes": (1, 480, 1, "min"),
    "agent_max_tool_calls": (0, 1000, 1, "calls"),
    "auto_compact_threshold_percent": (50, 95, 1, "%"),
    "compaction_summary_max_percent": (2, 25, 1, "%"),
    "auto_compact_summary_timeout": (10, 900, 1, "s"),
    "approval_reviewer_timeout": (5, 600, 1, "s"),
    "approval_card_timeout_minutes": (0, 1440, 1, "min"),
    "approval_script_min_lines": (1, 1000, 1, "lines"),
    "approval_decision_log_max_mb": (1, 10000, 1, "MB"),
    "automation_prewake_minutes": (0, 30, 1, "min"),
    **{f"model_share_{c}_leave": (0, C.MODEL_SHARE_LEAVE_MAX, 1, "slots") for c in C.MODEL_SHARE_CONSUMERS},
    "automation_max_wait_minutes": (0, 1440, 1, "min"),
    "overnight_idle_minutes": (0, 720, 1, "min"),
    "automation_run_timeout_seconds": (60, 21600, 1, "s"),
    "automation_idle_timeout_seconds": (0, 7200, 1, "s"),
    "automation_catchup_max_minutes": (0, 10080, 1, "min"),
    "automation_run_history_limit": (10, 5000, 1, "runs"),
    "automation_run_keep_days": (0, 3650, 1, "days"),
    "trash_keep_days": (0, 3650, 1, "days"),
    "archive_trash_days": (0, 3650, 1, "days"),
    "workspace_cleanup_days": (0, 3650, 1, "days"),
    "workspace_upload_max_mb": (*C.WORKSPACE_UPLOAD_MAX_MB_RANGE, 256, "MB"),
    "workspace_upload_max_files": (*C.WORKSPACE_UPLOAD_MAX_FILES_RANGE, 1000, "files"),
    "project_delete_days": (0, 3650, 1, "days"),
    "project_warn_days": (0, 365, 1, "days"),
    "project_recap_every": (0, 1000, 1, "messages"),
    "project_quiet_again_days": (7, 730, 7, "days"),
    "mcp_call_timeout_seconds": (10, 900, 1, "s"),
    "mcp_connect_timeout_seconds": (5, 300, 1, "s"),
    "research_questions_timeout_minutes": (1, 1440, 1, "min"),
    "research_tidy_after_days": (0, 3650, 1, "days"),
    "research_tidy_grace_days": (0, 3650, 1, "days"),
    "research_reviewer_tokens": (*C.RESEARCH_REVIEW_TOKENS_RANGE, 10000, "tokens"),
    "research_images_max": (*C.RESEARCH_IMAGES_MAX_RANGE, 10, "images"),
    "image_visual_max_mb": (*C.VISUAL_OUTPUT_MAX_MB_RANGE, 1, "MB"),
    "image_visual_fps": (1, C.VISUAL_SCENE_MAX_FPS, 1, "fps"),
    "research_rounds_max": (*C.RESEARCH_ROUNDS_MAX_RANGE, 1, "rounds"),
    "research_source_chunks_max": (*C.RESEARCH_SOURCE_CHUNKS_MAX_RANGE, 1, "chunks"),
    "research_library_items_max": (*C.RESEARCH_LIBRARY_ITEMS_MAX_RANGE, 10, "documents"),
    "pending_expiry_days": (0, 3650, 1, "days"),
    **{k: (lo, hi, 1, "") for k, (lo, hi) in C.WEB_DIGEST_RANGES.items()},
    "search_result_count": (1, 50, 1, "results"),
    "research_max_tokens": (1024, 200000, 256, "tokens"),
    "research_extraction_timeout_seconds": (15, 3600, 1, "s"),
    "research_planning_timeout_seconds": (15, 3600, 1, "s"),
    "research_query_timeout_seconds": (15, 3600, 1, "s"),
    "research_extraction_concurrency": (1, 12, 1, ""),
    "research_stall_timeout_seconds": (0, 86400, 1, "s"),  # 0 = never, else at least 60
    "agent_input_token_budget": (1000, 10_000_000, 1, "tokens"),
    "context_small_window_tokens": (0, 131_072, 1, "tokens"),
    "context_small_window_input_percent": (10, 90, 1, "%"),
    "context_system_prompt_keep_chars": (500, 200_000, 1, "chars"),
    "context_compact_keep_recent_percent": (5, 80, 1, "%"),
    "context_digest_chars": (100, 50_000, 1, "chars"),
    "context_tool_output_chars": (0, 2_000_000, 1, "chars"),
    "context_tool_step_chars": (0, 4_000_000, 1, "chars"),
    "context_read_chars": (0, 2_000_000, 1, "chars"),
    "context_repeat_ref_min_chars": (50, 1_000_000, 1, "chars"),
    "context_project_doc_chars": (0, 2_000_000, 1, "chars"),
    "context_ref_max_chars": (0, 2_000_000, 1, "chars"),
    "context_ref_total_chars": (0, 4_000_000, 1, "chars"),
    "agent_stream_timeout_seconds": (30, 86400, 1, "s"),
    "agent_system_prompt_base_version": (0, 1_000_000, 1, ""),
    "skill_autosave_min_confidence": (0.0, 1.0, 0.05, ""),
    "skill_max_injected": (0, 20, 1, "skills"),
    **{k: (lo, hi, 1, "s" if k.endswith("seconds") else "") for k, (_d, lo, hi) in C.LOOKOUT_BUDGETS.items()},
    "lookout_interrupts_per_turn": (1, C.LOOKOUT_INTERRUPTS_PER_TURN_MAX, 1, "notes"),
    "lookout_review_tokens": (*C.ORGANISE_RUN_TOKENS_RANGE, 10000, "tokens"),
    "organise_run_tokens": (0, C.ORGANISE_RUN_TOKENS_RANGE[1], 10000, "tokens"),
    "organise_run_limit_seconds": (0, C.ORGANISE_RUN_SECONDS_RANGE[1], 1, "s"),
    "organise_batch_items": (*C.ORGANISE_BATCH_ITEMS_RANGE, 1, "items"),
    "organise_review_days": (0, C.ORGANISE_REVIEW_DAYS_MAX, 1, "days"),
    "organise_call_tokens": (*C.ORGANISE_CALL_TOKENS_RANGE, 1000, "tokens"),
    "organise_stall_timeout_seconds": (0, 86400, 1, "s"),  # 0 = never, else at least 60
    "organise_hunk_review_tokens": (*C.ORGANISE_HUNK_REVIEW_TOKENS_RANGE, 10000, "tokens"),
}
RESEARCH_STALL_TIMEOUT_MIN = C.RESEARCH_STALL_TIMEOUT_MIN

_BOOL_KEYS_EXTRA: frozenset = frozenset()

LINES = frozenset({"approval_watch_patterns", "approval_blocked_patterns", "trusted_mcp_servers",
                   "trusted_integrations", "automation_unattended_tools", "tool_path_extra_roots",
                   "search_fallback_chain"})
TEXTAREAS = frozenset({"document_writing_style", "email_writing_style", "urgent_email_prompt",
                       "notify_webhook_payload_template", "agent_system_prompt",
                       "approval_reviewer_notes"})
_TEXT_MAX = {"python_packages_index_url": 500, "email_translate_language": 64, "app_public_url": 500, "search_url": 500,
             "document_writing_style": 4000, "email_writing_style": 4000, "urgent_email_prompt": 4000,
             "notify_webhook_payload_template": 4000, "notify_email_to": 320, "stt_language": 16,
             "tts_voice": 120, "tts_model": 120, "stt_model": 120,
             "vault_media_folder": 120, "project_purge_archive_folder": 200}

_ROLE_TEXT = frozenset({"image_endpoint_id", "image_model", "vision_endpoint_id", "vision_model",
                        "research_endpoint_id", "research_model", "lookout_endpoint_id", "lookout_model",
                        "task_endpoint_id", "task_model", "default_endpoint_id", "default_model",
                        "utility_endpoint_id", "utility_model", "teacher_endpoint_id", "teacher_model",
                        "reviewer_endpoint_id", "reviewer_model", "primary_model_host"})
_ROLE_FALLBACKS = frozenset({"vision_model_fallbacks", "main_model_fallbacks", "utility_model_fallbacks",
                             "reviewer_model_fallbacks"})


CARD_OF: dict[str, str] = {}


def _card(card_id: str, *keys: str) -> None:
    for key in keys:
        CARD_OF[key] = card_id


ADVANCED: set[str] = set()


def _adv(*keys: str) -> None:
    ADVANCED.update(keys)


CARD_TITLES: dict[str, str] = {
    "agent.context": "Context", "agent.continuations": "Long runs", "agent.diagnostics": "Diagnostics",
    "agent.loop": "Agent",
    "approvals.log": "Decision log", "approvals.review": "Approve", "automations.run": "Automations",
    "documents.writing": "Documents",
    "entities.chat": "Entities", "files.access": "Files", "hosts.requests": "Requests",
    "integrations.forge": "Git forge", "integrations.offered": "MCP & integrations",
    "integrations.machines": "Machines",
    "integrations.wiki_mcp": "Wiki MCP server",
    "library.structure": "Wiki upkeep", "library.trash": "Trash", "lookout.core": "Lookout",
    "lookout.feedback": "What Lookout may suggest", "lookout.limits": "Model and limits",
    "lookout.review": "System review", "memory.library": "Knowledge library", "memory.retrieval": "Memories",
    "personas.manual": "Agent manual", "personas.switch": "Persona switching", "projects.lifecycle": "Projects",
    "python.packages": "Python packages", "research.defaults": "Research", "role.image": "Image role",
    "role.task": "Automations & jobs role", "role.teacher": "Teacher role", "role.vision": "Vision role",
    "roles.sharing": "Sharing a local host", "skills.injection": "Skills", "tidy.run": "Tidy",
    "trust.sources": "Trust", "trust.vault": "Keys", "voice.stt": "Speech to text", "voice.tts": "Text to speech",
    "web.reader": "Reading pages", "web.search": "Web search",
}

INTERNAL: frozenset[str] = frozenset({
    "agent_system_prompt_base_version",
    "agent_system_prompt", "agent_prompt_sections",
})


_card("lookout.core", "lookout_mode", "lookout_tell_agent", "lookout_every", "lookout_interrupt",
      "lookout_interrupts_per_turn", "lookout_first_answer", "lookout_lessons", "lookout_mute_new_chats",
      "lookout_needs_you", "lookout_context_tasks", "lookout_pane_auto")
_adv("lookout_interrupt", "lookout_interrupts_per_turn", "lookout_first_answer", "lookout_context_tasks",
     "lookout_pane_auto")
_card("lookout.limits", "lookout_thinking", "lookout_effects_compact", "lookout_max_rounds", "lookout_max_tool_calls",
      "lookout_timeout_seconds", "lookout_instructions")
_adv("lookout_thinking", "lookout_effects_compact", "lookout_max_rounds", "lookout_max_tool_calls",
     "lookout_timeout_seconds", "lookout_instructions")
_card("lookout.feedback", "lookout_feedback", "lookout_actions_off")
_adv("lookout_actions_off")
_card("lookout.review", "lookout_review_personas", "lookout_review_tokens")
_adv("lookout_review_tokens")
_card("tidy.run", "organise_chat_lens", "organise_harvest_email", "organise_run_limit_seconds",
      "organise_review_days", "organise_batch_items", "organise_run_tokens",
      *sorted(k for k in DEFAULT_SETTINGS if k.startswith("organise_") and not k.endswith("_personas")
              and k not in RETIRED_SETTING_KEYS))
_adv("organise_batch_items", "organise_run_tokens", "organise_call_tokens", "organise_thinking", "organise_stall_timeout_seconds",
     "organise_hunk_review", "organise_hunk_review_tokens",
     "organise_global_personas", "organise_local_personas", "organise_harvest_personas", "organise_jury_personas")
_card("library.structure", "organise_inbox_filing", "organise_consolidate",
      "vault_enrich", "vault_media_folder")
_card("projects.lifecycle", "project_delete_days", "project_warn_days", "project_recap_every", "project_quiet_again_days",
      "project_purge_archive_folder", "project_card_facts",
      "lead_max_hours", "lead_max_turns", "lead_max_chats")
_adv("lead_max_hours", "lead_max_turns", "lead_max_chats")
_card("agent.loop", "plan_cards_mode", "plan_verify", "long_output_to_page", "chat_tool_grants",
      "agent_max_tool_calls", "agent_max_rounds", "agent_empty_final_retry", "full_tool_descriptions",
      "chat_grant_groups", "tool_grants_as_messages", "agent_verifier_subagent",
      "agent_stream_timeout_seconds")
_adv("agent_max_rounds", "agent_max_tool_calls", "agent_stream_timeout_seconds", "agent_empty_final_retry",
     "agent_verifier_subagent", "full_tool_descriptions", "chat_grant_groups", "tool_grants_as_messages")
_card("agent.continuations", "helper_max_parallel", "wakeup_max_per_day", "wakeup_lookout_watch",
      "wakeup_loop_max", "wakeup_max_pending", "wakeup_max_idle", "wakeup_min_delay_minutes",
      "goal_max_turns", "goal_max_hours", "goal_max_idle",
      "helper_max_per_day", "helper_max_rounds", "helper_timeout_minutes", "video_render_max_minutes")
_adv("wakeup_loop_max", "wakeup_max_pending", "wakeup_max_idle", "wakeup_min_delay_minutes", "goal_max_turns",
     "goal_max_hours", "goal_max_idle", "helper_max_per_day", "helper_max_rounds", "helper_timeout_minutes",
     "video_render_max_minutes")
_card("personas.switch", "persona_auto_switch")
_card("agent.context", "agent_input_token_budget_mode", "agent_input_token_budget", "auto_compact_threshold_percent",
      "compaction_summary_max_percent", "auto_compact_summary_timeout", "tool_output_spill",
      *sorted(k for k in DEFAULT_SETTINGS if k.startswith("context_")))
_adv(*(k for k, c in CARD_OF.items() if c == "agent.context"
       and k not in ("context_auto_compact", "auto_compact_threshold_percent")))
_card("agent.diagnostics", "agent_time_ledger", "prompt_manifest")
_adv("agent_time_ledger", "prompt_manifest")
# Security > Approve (tool approvals, agent changes, rules, plan edits, email / automation exemptions)
_card("approvals.review", "agent_approval_mode", "outside_sandbox_runs", "outside_sandbox_approval",
      "approval_script_review", "approval_script_min_lines", "draft_cards_mode", "plan_edits_ask", "plan_outside_adds",
      "agent_email_confirm", "rule_checks", "approval_reviewer_timeout", "approval_card_timeout_minutes", "pending_expiry_days",
      "approval_reviewer_notes", "approval_reviewer_notes_off", "approval_watch_patterns", "approval_blocked_patterns",
      "automation_unattended_tools")
_adv("plan_outside_adds", "approval_reviewer_timeout", "pending_expiry_days", "approval_reviewer_notes",
     "approval_reviewer_notes_off", "approval_watch_patterns", "approval_blocked_patterns",
     "automation_unattended_tools")
_card("approvals.log", "approval_decision_log_enabled", "approval_decision_log_max_mb")
_adv("approval_decision_log_enabled", "approval_decision_log_max_mb")
_card("integrations.offered", "trusted_mcp_servers", "trusted_integrations", "mcp_call_timeout_seconds",
      "mcp_connect_timeout_seconds")
_adv("mcp_call_timeout_seconds", "mcp_connect_timeout_seconds")
_card("integrations.wiki_mcp", "wiki_mcp_enabled")
_card("files.access", "file_write_guard", "tool_path_extra_roots", "workspace_upload_max_mb",
      "workspace_upload_max_files")
_adv("workspace_upload_max_mb", "workspace_upload_max_files")
_card("python.packages", "python_packages_allow_custom_index", "python_packages_index_url")
_adv("python_packages_allow_custom_index", "python_packages_index_url")
_card("personas.manual", "agent_system_prompt_enabled", "agent_prompt_variant", "agent_prompt_sections",
      "agent_system_prompt")
_adv("agent_prompt_sections", "agent_system_prompt")
_card("integrations.forge", "forge_url", "forge_vault_entry", "outis_source_repo",
      "forge_commit_name", "forge_commit_email", "forge_coauthor", "forge_agent_name", "forge_agent_email")
_adv("forge_commit_name", "forge_commit_email", "forge_coauthor", "forge_agent_name", "forge_agent_email")
_card("integrations.machines", "machines")
_card("documents.writing", "document_writing_style", "documents_ai_tidy", "latex_document_theme",
      "latex_document_variation", "latex_report_theme", "latex_report_variation")
_card("web.search", "search_provider", "search_url", "google_pse_cx", "brave_api_key", "google_pse_key",
      "tavily_api_key", "serper_api_key", "ydc_api_key", "search_result_count", "search_safesearch",
      "search_fallback_chain")
_adv("search_result_count")
_card("web.reader", "fetch_backend", "web_fetch_render", *C.WEB_DIGEST_RANGES)
_adv(*C.WEB_DIGEST_RANGES)
_card("research.defaults", "research_search_provider", "research_default_format", "research_default_style",
      "research_default_length", "research_default_depth", "research_citation_style", "research_diagrams",
      "research_questions", "research_followup_questions", "research_personal_context", "research_reviewer",
      "research_max_tokens", "research_rounds_max", "research_extraction_timeout_seconds",
      "research_extraction_concurrency", "research_stall_timeout_seconds", "research_source_chunks_max",
      "research_library_items_max", "research_images_max", "research_action_planning",
      "research_planning_timeout_seconds", "research_query_timeout_seconds", "research_reviewer_tokens",
      "research_questions_timeout_minutes", "research_in_search", "research_tidy_after_days", "research_tidy_grace_days")
_adv("research_rounds_max", "research_extraction_timeout_seconds",
     "research_extraction_concurrency", "research_stall_timeout_seconds", "research_source_chunks_max",
     "research_library_items_max", "research_images_max", "research_action_planning",
     "research_planning_timeout_seconds", "research_query_timeout_seconds", "research_reviewer_tokens",
     "research_questions_timeout_minutes", "research_in_search", "research_tidy_after_days", "research_tidy_grace_days")
_card("memory.retrieval", "wiki_recall", "memory_stale_days", "memory_vectors", "wiki_vectors", "tool_vectors")
_adv("memory_stale_days", "memory_vectors", "wiki_vectors", "tool_vectors")
_card("memory.library", "knowledge_word_only_floor", "knowledge_lifting")
_adv("knowledge_word_only_floor")
# Security > Trust (sources, triage, new memories)
_card("trust.sources", "source_trust", "chat_uploads_trusted", "trust_triage", "memory_ask_check",
      "memory_digest_when", "trust_triage_strip")
_adv("trust_triage_strip", "memory_digest_when")
_card("trust.vault", "vault_secret_guard", "vault_auto_store_proposals", "vault_after_outside")
_card("skills.injection", "skill_max_injected", "skill_autosave_min_confidence", "skill_semantic_retrieval",
      "skill_semantic_threshold")
_adv("skill_max_injected", "skill_autosave_min_confidence", "skill_semantic_retrieval", "skill_semantic_threshold")
_card("entities.chat", "entity_context", "entity_recall", "entity_extraction")
_card("voice.tts", "tts_enabled", "tts_provider", "tts_model", "tts_voice", "tts_speed", "tts_cache_max_mb")
_adv("tts_cache_max_mb")
_card("voice.stt", "stt_enabled", "stt_provider", "stt_model", "stt_language", "stt_vad_filter", "stt_media_model")
_adv("stt_media_model")
_card("library.trash", "trash_keep_days", "archive_trash_days", "workspace_cleanup_days")
_card("hosts.requests", "first_token_timeout_seconds")
_card("role.teacher", "teacher_endpoint_id", "teacher_model", "teacher_enabled", "teacher_tier2_enabled")
_card("role.image", "image_endpoint_id", "image_model", "image_quality", "image_gen_enabled", "image_grounding_model",
      "image_mask_model", *C.VISUAL_SETTING_KEYS)
_adv("image_visual_max_mb", "visual_canvas", "visual_shadow")
_card("role.vision", "vision_endpoint_id", "vision_model", "vision_enabled", "vision_max_image_side",
      "vision_resize_retry", "vision_model_fallbacks", "vision_evidence_images", "vision_evidence_frames",
      "image_model_fallback", "image_guard_enabled")
_adv("image_model_fallback", "image_guard_enabled")
_adv("vision_resize_retry", "vision_evidence_images", "vision_evidence_frames", "image_grounding_model",
     "image_mask_model", "teacher_tier2_enabled")
_card("role.task", "task_endpoint_id", "task_model")
_card("lookout.limits", "lookout_endpoint_id", "lookout_model")
_card("research.defaults", "research_endpoint_id", "research_model")
_card("automations.run", "automation_timezone", "automation_prewake_minutes",
      "automation_max_wait_minutes", "automation_run_timeout_seconds", "automation_idle_timeout_seconds", "automation_catchup_max_minutes",
      "automation_pause_all", "automation_retries_enabled", "automation_run_history_limit", "automation_run_keep_days",
      "automation_plain_llm_fallback", "automation_audit_enabled", "automation_audit_day", "automation_audit_time",
      "automation_suggestions",
      "overnight_queue_enabled", "overnight_idle_minutes", "overnight_window_from", "overnight_window_to", "overnight_morning_time", "overnight_allow_model_swap")
_adv("overnight_idle_minutes", "overnight_window_from", "overnight_window_to", "overnight_morning_time",
     "overnight_allow_model_swap")
_adv("automation_prewake_minutes", "automation_max_wait_minutes", "automation_run_timeout_seconds",
     "automation_idle_timeout_seconds", "automation_catchup_max_minutes", "automation_retries_enabled",
     "automation_plain_llm_fallback", "automation_run_history_limit", "automation_run_keep_days",
     "automation_audit_day", "automation_audit_time")
_card("roles.sharing",
      *(f"model_share_{c}{suffix}" for c in C.MODEL_SHARE_CONSUMERS for suffix in ("", "_leave")))
_adv(*(f"model_share_{c}{suffix}" for c in C.MODEL_SHARE_CONSUMERS for suffix in ("", "_leave")))
_card("memory.retrieval", "memory_min_vector_score", "memory_dedupe_turns", "memory_chat_target_days")
_adv("memory_min_vector_score", "memory_dedupe_turns", "memory_chat_target_days")

# ── checks ────────────────────────────────────────────────────────────────


def _label(key: str) -> str:
    from src.settings.sections import label_of
    return label_of(key)


def _fail(key: str, what: str) -> ValueError:
    return ValueError(f"{_label(key)} must be {what} ({key})")


def _bool(key: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise _fail(key, "true or false")
    return value


def _number(key: str, value: Any) -> Any:
    lo, hi, step, _unit = NUMBERS[key]
    is_float = isinstance(DEFAULT_SETTINGS.get(key), float) or isinstance(step, float)
    what = (f"a number from {lo:g} to {hi:g}" if is_float else f"a whole number from {lo} to {hi}")
    if isinstance(value, bool) or value is None or isinstance(value, (list, dict)):
        raise _fail(key, what)
    try:
        number = float(value) if is_float else _int(value)
    except (TypeError, ValueError, OverflowError):
        raise _fail(key, what) from None
    if is_float and not math.isfinite(number):
        raise _fail(key, what)
    if not lo <= number <= hi:
        raise _fail(key, what)
    if key == "research_stall_timeout_seconds" and 0 < number < RESEARCH_STALL_TIMEOUT_MIN:
        raise _fail(key, f"0 (never) or a whole number from {RESEARCH_STALL_TIMEOUT_MIN} to {hi}")
    return number


def _int(value: Any) -> int:
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError("not whole")
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not re.fullmatch(r"-?\d+", text):
            raise ValueError("not whole")
        return int(text)
    if isinstance(value, int):
        return value
    raise TypeError("not a number")


def _choice(key: str, value: Any) -> Any:
    allowed = [v for v, _label in CHOICES[key]]
    if isinstance(value, bool) or value not in allowed:
        shown = ", ".join(repr(v) if v == "" else str(v) for v in allowed)
        raise _fail(key, f"one of {shown}")
    return value


def _text(key: str, value: Any, *, max_len: int | None = None) -> str:
    limit = max_len or _TEXT_MAX.get(key) or C.SETTINGS_TEXT_MAX
    if value is None:
        value = ""
    if not isinstance(value, str) or len(value) > limit:
        raise _fail(key, f"text of at most {limit} characters")
    return value if key in TEXTAREAS else value.strip()


def _lines(key: str, value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise _fail(key, "a list of text")
    out = []
    for v in value:
        v = v.strip()
        if v and v not in out:
            out.append(v)
    if len(out) > C.SETTINGS_LIST_MAX or any(len(v) > C.SETTINGS_LINE_MAX for v in out):
        raise _fail(key, f"at most {C.SETTINGS_LIST_MAX} entries of up to {C.SETTINGS_LINE_MAX} characters")
    return out


def _speech_provider(key: str, value: Any) -> str:
    text = value.strip() if isinstance(value, str) else None
    builtins = C.TTS_SERVER_PROVIDERS if key == "tts_provider" else C.STT_SERVER_PROVIDERS
    if not text or not (text in builtins or re.fullmatch(r"endpoint:[A-Za-z0-9_.:-]{1,80}", text)):
        raise _fail(key, ", ".join(builtins) + " or endpoint:<host id>")
    return text


def _stt_language(key: str, value: Any) -> str:
    text = value.strip().lower() if isinstance(value, str) else None
    if text is None or (text and text not in C.STT_LANGUAGE_CODES):
        raise _fail(key, "a Whisper language code such as en, de or sv, or empty to detect it")
    return text


def _fallbacks(key: str, value: Any) -> list:
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise _fail(key, "a list of {endpoint_id, model}")
    from src.models.hosts import _clean_fallbacks
    return _clean_fallbacks(value)


def keybinds_value(value: Any) -> dict:
    """Per-user shortcut map (pref ``keybinds``); '' = unbound."""
    if not isinstance(value, dict) or len(value) > C.SETTINGS_LIST_MAX or any(
            not isinstance(k, str) or not isinstance(v, str) or len(k) > 80 or len(v) > 64
            for k, v in value.items()):
        raise ValueError("Keyboard shortcuts must be a map of shortcut names to key combinations")
    return value


def _url(key: str, value: Any) -> str:
    text = _text(key, value)
    if text and not re.fullmatch(r"https?://[^\s<>\"']+", text):
        raise _fail(key, "empty or an http(s):// address")
    return text.rstrip("/") if key == "app_public_url" else text


def _search_fallbacks(key: str, value: Any) -> list[str]:
    """Fallback providers in order; [] = built-in, ["disabled"] = none."""
    from src.search.providers import PROVIDER_INFO
    items = _lines(key, value)
    if items == ["disabled"]:
        return items
    bad = [p for p in items if p not in PROVIDER_INFO or p in ("auto", "disabled")]
    if bad:
        raise _fail(key, "a list of search providers (" + ", ".join(
            p for p in PROVIDER_INFO if p not in ("auto", "disabled")) + "), or [\"disabled\"] for none")
    return items


def _patterns(key: str, value: Any) -> list[str]:
    items = _lines(key, value)
    from src.trust.approvals.reviewer import bad_patterns
    bad = bad_patterns(items)
    if bad:
        raise ValueError(f"Invalid pattern: {bad[0]} ({key})")
    return items


def _extra_roots(key: str, value: Any) -> list[str]:
    import os
    items = _lines(key, value)
    bad = [p for p in items if not os.path.isabs(p)]
    if bad:
        raise ValueError(f"{_label(key)}: every entry must be an absolute path ({bad[0]}) ({key})")
    return items


def _reviewer_notes(key: str, value: Any) -> Any:
    if value is not None and (not isinstance(value, str) or len(value) > 2000):
        raise ValueError(f"{key} must be text of at most 2000 characters")
    return value


def _vault_media_folder(key: str, value: Any) -> str:
    from src.vault.store import normalize_media_folder
    if value is None or (isinstance(value, str) and not value.strip()):
        value = C.VAULT_ATTACHMENTS_FOLDER
    if not isinstance(value, str):
        raise _fail(key, "a folder name")
    if len(value) > _TEXT_MAX[key]:
        raise ValueError(f"The wiki media folder must be at most {_TEXT_MAX[key]} characters ({key})")
    try:
        return normalize_media_folder(value)
    except ValueError as exc:
        raise ValueError(f"{exc} ({key})") from None


def _workspace_folder(key: str, value: Any) -> str:
    """A folder under the workspace (relative, no ``..``); blank = default."""
    from core.path_policy import RelPathRules, clean_rel_path
    if value is None or (isinstance(value, str) and not value.strip()):
        return C.PROJECT_PURGE_ARCHIVE_FOLDER
    if not isinstance(value, str) or len(value) > _TEXT_MAX[key]:
        raise _fail(key, f"a folder of at most {_TEXT_MAX[key]} characters")
    return clean_rel_path(value, RelPathRules(absolute="strip", spaces="strip", dot="drop", allow_empty=False,
                                              max_len=None, error=ValueError,
                                              message=f"{_label(key)} must be a folder in the workspace ({key})"))


def _notify(key: str, value: Any) -> Any:
    from src.notify import notifications as _notif
    return (_notif.clean_channels if key == "notify_channels" else _notif.clean_sources)(value)


def _draft_modes(key: str, value: Any) -> dict:
    from src.agent.draft_cards.cards import CARD_MODES
    if not isinstance(value, dict) or any(not isinstance(k, str) or v not in CARD_MODES for k, v in value.items()):
        raise ValueError(f"{key} must map object types to one of {', '.join(CARD_MODES)}")
    return value


def _wizards(key: str, value: Any) -> dict:
    from src.settings.wizards import clean_overrides
    return clean_overrides(value)


def _audit_time(key: str, value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", value.strip()):
        raise ValueError(f"{key} must be a time like 08:00")
    return value.strip()


def _clock_or_empty(key: str, value: Any) -> str:
    """HH:MM or "" (overnight window: empty = any idle time)."""
    if isinstance(value, str) and not value.strip():
        return ""
    return _audit_time(key, value)


def _timezone(key: str, value: Any) -> str:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"Unknown timezone: {value}")
    text = str(value or "").strip()
    if text:
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(text)
        except Exception:
            raise ValueError(f"Unknown timezone: {text}") from None
    return text


def _memory(key: str, value: Any) -> Any:
    from src.memory.context import MEMORY_SETTING_SPECS
    _default, lo, hi, kind = MEMORY_SETTING_SPECS[key]
    what = "a whole number" if kind is int else "a number"
    if isinstance(value, bool):
        raise ValueError(f"{_label(key)} must be {what} from {lo} to {hi} ({key})")
    try:
        number = _int(value) if kind is int else float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{_label(key)} must be {what} from {lo} to {hi} ({key})") from None
    if (kind is float and not math.isfinite(number)) or not lo <= number <= hi:
        raise ValueError(f"{_label(key)} must be {what} from {lo} to {hi} ({key})")
    return number


def _delegate(module: str, func: str) -> Callable[[str, Any], Any]:
    def check(key: str, value: Any) -> Any:
        import importlib
        return getattr(importlib.import_module(module), func)(key, value)
    return check


_CHECKS: dict[str, Callable[[str, Any], Any]] = {
    "tts_provider": _speech_provider, "stt_provider": _speech_provider,
    "stt_language": _stt_language,
    "app_public_url": _url, "search_url": _url,
    "search_fallback_chain": _search_fallbacks,
    "approval_watch_patterns": _patterns, "approval_blocked_patterns": _patterns,
    "tool_path_extra_roots": _extra_roots,
    "python_packages_index_url": _delegate("src.sandbox.python_packages", "clean_index_url"),
    "approval_reviewer_notes": _reviewer_notes,
    "vault_media_folder": _vault_media_folder,
    "project_purge_archive_folder": _workspace_folder,
    "notify_channels": _notify, "notify_sources": _notify,
    "draft_cards_mode": _draft_modes, "wizard_overrides": _wizards,
    "source_trust": _delegate("src.trust.source_trust", "clean_setting"),
    "mcp_tool_overrides": _delegate("src.mcp_host.policy", "clean_setting"),
    "automation_audit_time": _audit_time, "automation_timezone": _timezone,
    "overnight_window_from": _clock_or_empty, "overnight_window_to": _clock_or_empty,
    "overnight_morning_time": _audit_time,
    "image_model_fallback": _delegate("src.models.image_guard", "clean_setting"),
    "machines": _delegate("src.machines.store", "clean_setting"),
}
for _k in ("forge_url", "forge_vault_entry", "outis_source_repo",
           "forge_commit_name", "forge_commit_email", "forge_agent_name", "forge_agent_email"):
    _CHECKS[_k] = _delegate("src.integrations.forge", "clean_setting")
for _k in ("vision_evidence_images", "vision_evidence_frames", "image_grounding_model", "image_mask_model",
           "skill_semantic_retrieval", "skill_semantic_threshold", "first_token_timeout_seconds",
           "tts_cache_max_mb", "knowledge_word_only_floor"):
    _CHECKS[_k] = _delegate("src.settings.specs", "clean")
for _k in ("agent_system_prompt_enabled", "agent_system_prompt", "agent_system_prompt_base_version",
           "agent_prompt_sections", "agent_prompt_variant"):
    _CHECKS[_k] = _delegate("src.agent.prompt.system_prompt", "validate_setting")
_CHECKS["project_card_facts"] = _delegate("src.projects.facts", "clean_setting")
for _k in _ROLE_FALLBACKS:
    _CHECKS[_k] = _fallbacks


def kind_of(key: str) -> str:
    if key in _ROLE_TEXT or key in _ROLE_FALLBACKS:
        return "role"
    if key in CHOICES:
        return "choice"
    if key in LINES:
        return "lines"
    if key in TEXTAREAS:
        return "textarea"
    if key.startswith("memory_") and key not in ("memory_vectors",):
        from src.memory.context import MEMORY_SETTING_SPECS
        if key in MEMORY_SETTING_SPECS:
            return "float" if MEMORY_SETTING_SPECS[key][3] is float else "int"
    from src.settings.sections import is_secret
    if is_secret(key) or key in ("google_pse_cx",):
        return "secret"
    default = DEFAULT_SETTINGS.get(key)
    if isinstance(default, bool):
        return "bool"
    if key in NUMBERS or key in _number_keys_from_specs():
        default_is_float = isinstance(default, float) or (key in NUMBERS and isinstance(NUMBERS[key][2], float))
        return "float" if default_is_float else "int"
    if isinstance(default, (dict, list)):
        return "json"
    return "text"


def _number_keys_from_specs() -> dict:
    from src.settings.specs import NUMBERS as M15
    return M15


def validate(key: str, value: Any) -> Any:
    """Value to store. Raises ValueError (user message) or KeyError (unknown)."""
    if key not in DEFAULT_SETTINGS or key in RETIRED_SETTING_KEYS:
        raise KeyError(key)
    if key in _ROLE_TEXT:
        if not isinstance(value, str) or len(value) > 300:
            raise _fail(key, "text")
        return value.strip()
    if key.startswith("lookout_"):
        from src.lookout.config import validate_setting
        return validate_setting(key, value)
    if key.startswith("organise_"):
        from src.organise.config import validate_setting
        return validate_setting(key, value)
    if key in _CHECKS:
        return _CHECKS[key](key, value)
    kind = kind_of(key)
    if key.startswith("memory_") and kind in ("int", "float"):
        return _memory(key, value)
    if kind == "bool":
        return _bool(key, value)
    if kind == "choice":
        return _choice(key, value)
    if kind in ("int", "float"):
        return _number(key, value)
    if kind == "lines":
        return _lines(key, value)
    if kind in ("text", "textarea", "secret"):
        return _text(key, value)
    if kind == "role":
        if not isinstance(value, str) or len(value) > 300:
            raise _fail(key, "text")
        return value.strip()
    if kind == "json":
        raise ValueError(f"{_label(key)} is edited on its own Settings page ({key})")
    return value


def read(key: str) -> Any:
    """Saved ``key`` if valid, else default."""
    from src.settings.store import get_setting
    default = DEFAULT_SETTINGS[key]
    try:
        return validate(key, get_setting(key, default))
    except (ValueError, TypeError, KeyError):
        return default


# ── specs for the browser ─────────────────────────────────────────────────


@functools.lru_cache(maxsize=1)
def _hints() -> dict:
    """{key: hint} the web shows (resources/settings/hints.json); {} when missing."""
    try:
        with open(C.SETTINGS_HINTS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def spec(key: str) -> dict:
    """One key's spec dict."""
    from src.settings.store import AGENT_PROTECTED_SETTING_KEYS
    kind = kind_of(key)
    default = DEFAULT_SETTINGS.get(key)
    out: dict[str, Any] = {"key": key, "label": _label(key), "kind": kind,
                           "protected": key in AGENT_PROTECTED_SETTING_KEYS}
    if kind != "secret":
        out["default"] = default
    if key in CHOICES:
        out["choices"] = [{"value": v, "label": label} for v, label in CHOICES[key]]
    if key in SWITCHES:
        out["switch"] = list(SWITCHES[key])
    numbers = NUMBERS.get(key)
    if numbers is None and kind in ("int", "float"):
        from src.settings.specs import NUMBERS as M15
        from src.memory.context import MEMORY_SETTING_SPECS
        if key in M15:
            lo, hi, typ = M15[key]
            numbers = (lo, hi, 1 if typ is int or hi > 1 else 0.05, "")
        elif key in MEMORY_SETTING_SPECS:
            _d, lo, hi, typ = MEMORY_SETTING_SPECS[key]
            numbers = (lo, hi, 1 if typ is int else 0.05, "")
        elif key == "organise_run_tokens":
            numbers = (0, C.ORGANISE_RUN_TOKENS_RANGE[1], 10000, "tokens")
    if numbers:
        lo, hi, step, unit = numbers
        out.update({"min": lo, "max": hi, "step": step})
        if unit:
            out["unit"] = unit
    if key in DISPLAY_SCALES:
        scale, shown = DISPLAY_SCALES[key]
        out["display"] = {"scale": scale, "unit": shown}
    if key in _TEXT_MAX or kind in ("text", "textarea"):
        out["max_length"] = _TEXT_MAX.get(key, C.SETTINGS_TEXT_MAX)
    if key in CARD_OF:
        out["card"] = CARD_OF[key]
        if CARD_OF[key] in CARD_TITLES:
            out["card_title"] = CARD_TITLES[CARD_OF[key]]
    from src.settings.sections import SECTIONS, section_of, tab_of
    tab = tab_of(key)
    if tab:
        sid = section_of(key)
        out["tab"], out["section"] = tab, sid
        out["section_label"], out["section_order"] = next(
            (label, i) for i, (s, label, _t, _p) in enumerate(SECTIONS) if s == sid)
    if key in INTERNAL:
        out["internal"] = True
    if key in ADVANCED:
        out["advanced"] = True
    hint = _hints().get(key)
    if hint:
        out["hint"] = hint
    if key == "draft_cards_mode":
        out["choices"] = [{"value": v, "label": label} for v, label in DRAFT_CARD_MODE_CHOICES]
        out["entries"] = [{"key": k, "label": _DRAFT_TYPE_LABELS.get(k, k.title()), "default": v}
                          for k, v in DEFAULT_SETTINGS["draft_cards_mode"].items()]
    return out


def public_specs() -> dict:
    """{key: spec} for every setting (secrets without default)."""
    return {key: spec(key) for key in DEFAULT_SETTINGS if key not in RETIRED_SETTING_KEYS}


def card_keys(card_id: str) -> list[str]:
    return [k for k, c in CARD_OF.items() if c == card_id]
