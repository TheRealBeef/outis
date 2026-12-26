"""Settings keys grouped into Settings sections."""
from __future__ import annotations

from functools import lru_cache
import copy
import os
import re
from typing import Any

from src.settings.store import DEFAULT_SETTINGS

SECTIONS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("agent", "Agent loop", "tools", (
        "agent_max_tool_calls", "agent_max_rounds", "agent_verifier_subagent",
        "agent_stream_timeout_seconds",
        "full_tool_descriptions", "chat_tool_grants", "chat_grant_groups", "tool_grants_as_messages",
        "plan_cards_mode", "plan_verify", "long_output_to_page",
        "agent_empty_final_retry", "prompt_manifest",
        "agent_time_ledger",
        "wakeup_*", "helper_*", "goal_*", "video_render_max_minutes",
    )),
    ("personas", "Personas", "personas", ("persona_auto_switch", "agent_system_prompt*", "agent_prompt_*")),
    ("context", "Context", "tools", (
        "agent_input_token_budget_mode", "agent_input_token_budget", "auto_compact_*",
        "compaction_summary_max_percent", "context_*", "tool_output_spill",
    )),
    # Own section: loop-limit reset keeps reviewer setup. Settings > Security > Approve
    ("approvals", "Approve", "trust", ("agent_approval_mode", "approval_*", "draft_cards_mode",
                                         "pending_expiry_days",
                                         "outside_sandbox_runs",
                                         "outside_sandbox_approval", "plan_edits_ask", "plan_outside_adds",
                                         "agent_email_confirm", "rule_checks", "automation_unattended_tools")),
    ("web", "Web & research", "search", (
        "search_*", "fetch_backend", "brave_api_key", "google_pse_*", "tavily_api_key",
        "serper_api_key", "ydc_api_key", "research_*", "web_digest_*",
        "web_fetch_render",
    )),
    ("files", "Files", "tools", ("tool_path_extra_roots", "file_write_guard",
                                 "workspace_upload_max_mb", "workspace_upload_max_files")),
    ("python", "Python packages", "tools", ("python_packages_*",)),
    ("trust", "Trust", "trust", ("chat_uploads_trusted", "source_trust", "memory_ask_check", "memory_digest_when",
                                 "vault_after_outside", "vault_secret_guard", "vault_auto_store_proposals", "trust_triage", "trust_triage_strip")),
    ("media", "Media", "roles", (
        "image_*", "vision_*", "visual_*",
    )),
    ("voice", "Voice", "voice", ("tts_*", "stt_*")),
    ("documents", "Library & documents", "library", ("document_writing_style", "documents_ai_tidy",
                                                     "latex_*",
                                                     "trash_keep_days", "archive_trash_days",
                                                     "workspace_cleanup_days")),
    ("email", "Email", "email", ("email_writing_style", "urgent_email_prompt",
                                 "email_translate_language", "email_calendar_changes")),
    ("automations", "Automations", "automations", ("automation_*", "overnight_*")),
    ("sharing", "Sharing a local host", "roles", ("model_share_*",)),
    ("notifications", "Notifications", "notifications", ("notify_*",)),
    ("projects", "Projects", "library", ("project_*", "lead_*")),
    ("organise", "Tidy", "library", ("organise_*",
                                    "vault_enrich", "vault_media_folder")),
    ("memory", "Memory & skills", "memory", ("memory_*", "skill_*",
                                            "wiki_vectors", "tool_vectors", "wiki_recall*",
                                            "knowledge_*")),
    ("entities", "Entities", "memory", ("entity_*",)),
    ("lookout", "Lookout", "lookout", ("lookout_*",)),
    ("wizards", "Wizards", "setup", ("wizard_overrides",)),
    ("roles", "Roles", "roles", (
        "default_*", "utility_*", "teacher_*",
        "main_model_fallbacks",
        "lookout_endpoint_id", "lookout_model",
        "reviewer_endpoint_id", "reviewer_model", "reviewer_model_fallbacks",
        "primary_model_host",
        "task_endpoint_id", "task_model", "research_endpoint_id", "research_model",
    )),
    ("requests", "Requests", "hosts", (
        "first_token_timeout_seconds",
    )),
    ("integrations", "MCP & integrations", "integrations", (
        "trusted_mcp_servers", "trusted_integrations", "mcp_call_timeout_seconds", "mcp_connect_timeout_seconds",
        "wiki_mcp_enabled",
    )),
    ("forge", "Git forge", "integrations", ("forge_*", "outis_source_repo")),
    ("machines", "Machines", "integrations", ("machines",)),
    ("system", "Server", "users", ("app_public_url",)),
)

_SECRET = re.compile(r"(?:_api_key|_key|_token|_secret|_password)$")
NOT_RESETTABLE = frozenset({
    "agent_system_prompt", "agent_prompt_sections", "agent_prompt_variant",
    "agent_system_prompt_enabled", "agent_system_prompt_base_version",
})

INLINE_RESETS = {"email_writing_style": ("email_writing_styles_by_account", {})}

INLINE_DEFAULT_KEYS = {
    "email_auto_*": "auto-reply/auto-calendar state written by the Email page; absent until set up",
    "email_writing_styles_by_account": "each mail account's own writing style (Email Preferences)",
    "email_view_inline_images*": "show embedded images, global and per mail account (Email Preferences)",
    "disabled_tools": "managed by the tool switches on the Tools pages",
    "builtin_tool_overrides": "managed by the tool switches on the Tools pages",
    "mcp_tool_overrides": "managed by the per-tool rule picks of a trusted MCP server (Integrations > MCP servers)",
    "agent_disabled_tools": "tools the agent itself turned off (only these it may turn back on)",
}

_LABELS = {
    "agent_max_tool_calls": "Tool calls per message (0 = no limit)", "agent_max_rounds": "Steps per message (at most)",
    "wakeup_loop_max": "Continuations per loop", "wakeup_lookout_watch": "Lookout watches continuations and helpers",
    "wakeup_max_pending": "Wakeups waiting per chat", "wakeup_max_per_day": "Continuations per chat per day (0 = off)",
    "wakeup_max_idle": "Wakeups in a row without progress", "wakeup_min_delay_minutes": "Shortest wakeup delay",
    "goal_max_turns": "Goal: most turns", "goal_max_hours": "Goal: most hours",
    "video_render_max_minutes": "Video render time limit (minutes)",
    "goal_max_idle": "Goal: turns without progress",
    "lead_max_hours": "Project lead: most hours", "lead_max_turns": "Project lead: most turns",
    "lead_max_chats": "Project lead: max chats",
    "helper_max_parallel": "Helpers at once per chat (0 = off)", "helper_max_per_day": "Helpers per chat per day",
    "helper_max_rounds": "Steps per helper", "helper_timeout_minutes": "Time limit per helper",
    "model_share_helpers": "Helpers: uses", "model_share_helpers_leave": "Helpers: slots left for chat",
    "agent_approval_mode": "Tool approvals", "full_tool_descriptions": "Full tool descriptions",
    "chat_tool_grants": "Requested tools stay for the chat",
    "chat_grant_groups": "Requested tool groups stay",
    "tool_grants_as_messages": "Announce newly granted tools in a message",
    "wizard_overrides": "Wizards shown and their defaults",
    "plan_cards_mode": "Propose a plan", "plan_edits_ask": "Plan edits ask", "plan_outside_adds": "Steps added after outside content", "plan_verify": "Check a finished plan","compaction_summary_max_percent": "Summary may use up to (% of context)", "persona_auto_switch": "Persona switching", "lookout_mode": "Lookout", "lookout_every": "Review the chat every (messages)", "lookout_tell_agent": "Lookout may tell the agent directly", "lookout_feedback": "Lookout feedback types", "lookout_actions_off": "Lookout actions turned off", "lookout_pane_auto": "Lookout reviews these windows on open", "lookout_interrupt": "Lookout notes during a turn", "lookout_interrupts_per_turn": "Lookout notes per answer", "lookout_first_answer": "Lookout check before the first answer", "lookout_lessons": "Lookout lesson cards","lookout_mute_new_chats": "New chats start with Lookout muted", "lookout_needs_you": "Lookout cards count in Needs you", "lookout_context_tasks": "Lookout starts with matching tasks and events", "lookout_thinking": "Lookout model thinks first", "lookout_effects_compact": "Compact Lookout effect records", "lookout_instructions": "Lookout instructions", "lookout_max_rounds": "Lookout tool rounds per run", "lookout_max_tool_calls": "Lookout tool calls per run", "lookout_timeout_seconds": "Lookout time limit (seconds)", "lookout_review_personas": "System review lenses", "lookout_review_tokens": "System review: token budget per review", "long_output_to_page": "Long answers go to a page", "vault_enrich": "Fill in wiki page tags", "vault_media_folder": "Wiki media folder", "draft_cards_mode": "Agent changes: show or ask first", "fetch_backend": "Page reader",
    "search_result_count": "Result count",
    "organise_global_personas": "Tidy: whole-collection plan perspectives",
    "organise_local_personas": "Tidy: per-topic changes perspectives",
    "organise_harvest_personas": "Tidy: chat harvest perspectives",
    "organise_jury_personas": "Tidy: review jury perspectives",
    "organise_chat_lens": "Tidy started in a chat: its persona leads",
    "organise_run_tokens": "Tidy: token budget per run",
    "organise_run_limit_seconds": "Tidy: time limit per run",
    "organise_batch_items": "Tidy: pages or memories per batch",
    "organise_review_days": "Days until an item is reviewed again (0 = never)",
    "organise_call_tokens": "Tidy: token cap per model call",
    "organise_thinking": "Tidy: model thinking",
    "organise_stall_timeout_seconds": "Stop a Tidy run with no progress after",
    "organise_harvest_email": "Tidy: harvest emails you sent",
    "organise_hunk_review": "Tidy: model review of each text change",
    "organise_inbox_filing": "File Inbox pages each night",
    "organise_consolidate": "Consolidate near-duplicate pages",
    "organise_hunk_review_tokens": "Tidy: change review token cap per run",
    "web_digest_max_urls": "Pages per digest",
    "web_fetch_render": "JavaScript rendering",
    "web_digest_parallel_fetches": "Parallel fetches", "web_digest_utility_concurrency": "Model calls at once",
    "web_digest_timeout_seconds": "Digest time limit (seconds)",
    "search_fallback_chain": "Fallback chain", "search_url": "SearXNG URL",
    "google_pse_cx": "Google PSE engine id", "tts_provider": "Text to speech provider",
    "stt_provider": "Speech to text provider", "vision_max_image_side": "Photo size sent to the model",
    "tool_output_spill": "Save oversized tool output to a file", "entity_context": "Add entities picked with @ to the chat",
    "entity_recall": "Suggest entities matching the chat",
    "entity_extraction": "Create entities from chats automatically",
    "file_write_guard": "Refuse writes to files the agent has not read",
    "workspace_upload_max_mb": "Max upload size", "workspace_upload_max_files": "Max files per upload",
    "machines": "Machines",
    "forge_url": "Forge URL", "forge_vault_entry": "Keys entry with the forge token",
    "outis_source_repo": "Outis source repository",
    "forge_commit_name": "Commit author name", "forge_commit_email": "Commit author email",
    "forge_coauthor": "Co-authored-by Outis agent",
    "forge_agent_name": "Outis agent name", "forge_agent_email": "Outis agent email",
    "app_public_url": "Public app URL", "documents_ai_tidy": "Documents Tidy button: AI junk suggestions",
    "latex_document_theme": "LaTeX export: document theme", "latex_document_variation": "LaTeX export: document variation",
    "latex_report_theme": "LaTeX export: research report theme",
    "latex_report_variation": "LaTeX export: research report variation",
    "pending_expiry_days": "Pending approvals expire after (days)",
    "notify_channels": "Notification channels", "notify_sources": "What sends notifications",
    "notify_email_to": "Notification email to", "notify_email_account_id": "Notification email from",
    "notify_webhook_integration_id": "Notification webhook", "notify_webhook_payload_template": "Webhook payload",
    "notify_phone_when_desktop_active": "Notify the phone while I'm at the computer",
    "agent_empty_final_retry": "Continue after reasoning only", "prompt_manifest": "Record what the model saw", "agent_time_ledger": "Record where agent time goes",
    "research_diagrams": "Research report diagrams",
    "vision_evidence_images": "Images shown to the model per inspection",
    "vision_evidence_frames": "Video frames shown to the model per inspection",
    "image_grounding_model": "Find-objects model", "image_mask_model": "Mask model",
    "skill_semantic_retrieval": "Match skills by meaning",
    "skill_semantic_threshold": "Skill match threshold (0-1)",
    "stt_media_model": "Model for audio and video files", "tts_cache_max_mb": "Speech cache limit (MB)",
    "first_token_timeout_seconds": "Wait for the first reply from a local host (seconds)",
    "trash_keep_days": "Trash keeps items for (days)", "automation_run_keep_days": "Keep Activity runs for (days)",
    "archive_trash_days": "Archived chats go to the Trash after (days)",
    "workspace_cleanup_days": "Archived chat folders go to the Trash after (days)",
    "python_packages_allow_custom_index": "Allow a custom package index",
    "python_packages_index_url": "Custom package index URL",
    "project_delete_days": "Move an archived project to the Trash after (days)",
    "project_warn_days": "Warn before a project moves to the Trash (days)",
    "project_quiet_again_days": "Ask again about a quiet project you kept after (days)",
    "project_recap_every": "Add a chat's results to its project Log every (messages)",
    "project_card_facts": "Facts on detailed project cards",
    "project_purge_archive_folder": "Archive folder for archived and deleted projects' files",
    "agent_email_confirm": "Agent email to others needs an OK", "rule_checks": "Check calls against your rules", "image_gen_enabled": "Image generation",
    "image_endpoint_id": "Image role host", "image_model": "Image model", "image_quality": "Image quality",
    "image_visual_max_mb": "Max visual size", "image_visual_font": "Visuals font",
    "image_visual_theme": "Visuals colours", "image_visual_fps": "Animation frame rate",
    "image_visual_format": "Visuals file format",
    "image_visual_anim_quality": "Animation render quality",
    "visual_canvas": "Diagram canvas",
    "visual_shadow": "Ground shadow",
    "visual_art_style": "Default art style",
    "vision_endpoint_id": "Vision role host", "vision_model": "Vision model", "vision_enabled": "Vision",
    "vision_resize_retry": "Shrink and retry too-large images", "vision_model_fallbacks": "Vision fallbacks", "image_model_fallback": "Image fallback for models that cannot see", "image_guard_enabled": "Ask before sending images to a model that cannot see them",
    "tts_enabled": "Text to speech", "tts_model": "Speech model", "tts_voice": "Voice", "tts_speed": "Speed",
    "stt_enabled": "Speech to text", "stt_model": "Transcription model", "stt_language": "Language",
    "stt_vad_filter": "Skip background noise",
    "search_provider": "Search provider", "search_safesearch": "SafeSearch",
    "brave_api_key": "Brave API key", "google_pse_key": "Google PSE API key", "tavily_api_key": "Tavily API key",
    "serper_api_key": "Serper API key", "ydc_api_key": "You.com API key",
    "research_endpoint_id": "Research role host", "research_model": "Research model",
    "research_search_provider": "Research search", "research_action_planning": "Plan each research step",
    "research_max_tokens": "Max report tokens (chat and automation research)", "research_extraction_timeout_seconds": "Page timeout (seconds)",
    "research_planning_timeout_seconds": "Planning call timeout (seconds)",
    "research_query_timeout_seconds": "Query call timeout (seconds)",
    "research_extraction_concurrency": "Pages at once", "research_stall_timeout_seconds": "Stop a research run with no progress after",
    "research_in_search": "Research in document search", "research_questions": "Clarifying questions",
    "research_followup_questions": "Follow-up questions", "research_questions_timeout_minutes": "Questions timeout (minutes)",
    "research_tidy_after_days": "Tidy research after (days)", "research_tidy_grace_days": "Archive grace (days)",
    "research_default_format": "Report format", "research_default_depth": "Depth",
    "research_default_style": "Report style", "research_default_length": "Report length",
    "research_images_max": "Images read per report (at most)",
    "research_rounds_max": "Research rounds (at most)",
    "research_source_chunks_max": "Chunks read per long source (at most)",
    "research_library_items_max": "Library documents per research (at most)",
    "research_personal_context": "Personal context", "research_citation_style": "Citations",
    "research_reviewer": "Claim reviewer", "research_reviewer_tokens": "Claim reviewer tokens",
    "agent_verifier_subagent": "Claim checker sub-agent",
    "lookout_endpoint_id": "Lookout role host", "lookout_model": "Lookout model",
    "primary_model_host": "Primary host (unset roles use its loaded model)",
    "reviewer_endpoint_id": "Approval reviewer role host", "reviewer_model": "Approval reviewer model",
    "reviewer_model_fallbacks": "Approval reviewer fallbacks", "approval_reviewer_timeout": "Reviewer timeout (seconds)",
    "approval_card_timeout_minutes": "Unanswered approval cards are denied after (minutes, 0 = wait)",
    "approval_script_review": "Review scripts before they run", "approval_script_min_lines": "Review scripts from (lines)",
    "outside_sandbox_runs": "Outside-sandbox runs",
    "outside_sandbox_approval": "Outside-sandbox approval",
    "approval_reviewer_notes": "Reviewer notes", "approval_reviewer_notes_off": "No reviewer notes",
    "approval_decision_log_enabled": "Keep the decision log", "approval_decision_log_max_mb": "Decision log size limit (MB)",
    "automation_timezone": "Fixed timezone",
    "automation_prewake_minutes": "Wake the model before (minutes)",
    "model_share_lookout": "Lookout: uses", "model_share_lookout_leave": "Lookout: slots left for chat",
    "model_share_reviewer": "Approval reviewer: uses",
    "model_share_reviewer_leave": "Approval reviewer: slots left for chat",
    "model_share_automations": "Automations: uses",
    "model_share_automations_leave": "Automations: slots left for chat",
    "model_share_background": "After-turn and tidy work: uses",
    "model_share_background_leave": "After-turn and tidy work: slots left for chat",
    "automation_max_wait_minutes": "Max wait (minutes)", "automation_run_timeout_seconds": "Run timeout",
    "automation_idle_timeout_seconds": "Idle timeout", "automation_pause_all": "Pause all automations",
    "automation_catchup_max_minutes": "Skip missed runs older than (minutes)",
    "automation_plain_llm_fallback": "Plain model answer when the agent fails",
    "automation_retries_enabled": "Retry failed runs", "automation_audit_enabled": "Weekly audit",
    "automation_suggestions": "Suggest automations",
    "overnight_queue_enabled": "Overnight queue", "overnight_idle_minutes": "Idle before it starts (minutes)",
    "overnight_window_from": "Window from", "overnight_window_to": "Window to",
    "overnight_morning_time": "Morning card at", "overnight_allow_model_swap": "Jobs may load the model they need",
    "automation_audit_day": "Audit day", "automation_audit_time": "Audit time",
    "automation_run_history_limit": "Runs kept per automation",
    "approval_watch_patterns": "Watch list", "approval_blocked_patterns": "Hard-block list",
    "wiki_mcp_enabled": "Wiki MCP server for outside agents", "trusted_mcp_servers": "Trusted MCP servers (tools offered, may write unattended, results and instructions trusted)", "trusted_integrations": "Integrations always offered to api_call",
    "automation_unattended_tools": "Automation unattended tools",
    "agent_system_prompt_enabled": "Send the agent manual", "agent_system_prompt": "Agent manual override",
    "agent_prompt_sections": "Agent manual sections",
    "agent_prompt_variant": "Agent manual length", "agent_system_prompt_base_version": "Agent manual base version",
    "agent_input_token_budget_mode": "Input token budget",
    "agent_input_token_budget": "Fixed input token budget",
    "agent_stream_timeout_seconds": "Agent stream timeout (seconds)",
    "auto_compact_threshold_percent": "Auto-compact at (% of context)",
    "context_small_window_tokens": "Treat as a small model up to (tokens, 0 = off)",
    "context_small_window_input_percent": "Small window: input share",
    "context_fold_old_results": "Fold old tool results before trimming",
    "context_system_prompt_keep_chars": "System prompt kept when cut (characters)",
    "context_skills_pointer": "Skills index shrinks to names when tight",
    "context_auto_compact": "Summarise old turns automatically",
    "context_compact_cheap_pass": "Compaction: fold first, summarise only if needed",
    "context_compact_keep_recent_percent": "Recent turns kept verbatim (% of context)",
    "context_digest_chars": "Fold tool results longer than (characters)",
    "context_tool_output_chars": "Largest tool result (characters, 0 = auto)",
    "context_tool_step_chars": "All tool results of one step (characters, 0 = auto)",
    "context_read_chars": "One file or document read (characters, 0 = auto)",
    "context_repeat_refs": "Point to repeated wiki results",
    "context_repeat_ref_min_chars": "Repeated results pointed to from (characters)",
    "context_earlier_work": "Earlier turns keep their tool work",
    "context_project_doc_chars": "Project page goals, Log and PROJECT.md in context (characters, 0 = auto)",
    "context_ref_max_chars": "One attached reference (characters, 0 = auto)",
    "context_ref_total_chars": "All attached references (characters, 0 = auto)",
    "auto_compact_summary_timeout": "Compaction summary timeout (seconds)",
    "mcp_call_timeout_seconds": "MCP call timeout (seconds)",
    "mcp_connect_timeout_seconds": "MCP connect timeout (seconds)", "tool_path_extra_roots": "Extra folders file tools may use",
    "task_endpoint_id": "Automations & jobs host", "task_model": "Automations & jobs model",
    "default_endpoint_id": "Main role host", "default_model": "Main model", "main_model_fallbacks": "Main fallbacks",
    "document_writing_style": "Document writing style", "email_writing_style": "Email writing style",
    "email_translate_language": "Translate emails to",
    "email_calendar_changes": "Event changes and cancellations found in mail",
    "utility_endpoint_id": "Utility role host", "utility_model": "Utility model", "utility_model_fallbacks": "Utility fallbacks",
    "teacher_endpoint_id": "Teacher role host", "teacher_model": "Teacher model", "teacher_enabled": "Ask the teacher automatically",
    "teacher_tier2_enabled": "Teacher second tier",
    "skill_autosave_min_confidence": "Minimum skill confidence (0-1)", "skill_max_injected": "Skills per request",
    "memory_min_vector_score": "Memory: minimum relevance (meaning, 0-1)",
    "memory_stale_days": "Memory: treat auto-saved memories as stale after (days)",
    "memory_dedupe_turns": "Memory: don't repeat a memory for (your messages)",
    "memory_chat_target_days": "Memory: chat-only targets last (days)",
    "memory_ask_check": "Ask me to check new memories",
    "trust_triage": "Check outside content automatically",
    "trust_triage_strip": "Remove hidden characters before checking",
    "memory_digest_when": "Notify about new memories",
    "chat_uploads_trusted": "My uploads are trusted",
    "source_trust": "Source trust",
    "vault_after_outside": "Keys secrets after outside content",
    "vault_secret_guard": "Keep passwords out of memory and the wiki",
    "vault_auto_store_proposals": "Store proposed Keys entries without asking",
    "memory_vectors": "Meaning search for memories", "wiki_vectors": "Meaning search for wiki pages",
    "wiki_recall": "Offer matching wiki pages in chats",
    "knowledge_word_only_floor": "Keyword-only matches need meaning at least (0–1, 0 = off)",
    "knowledge_lifting": "Learn rules, skills and pages from what repeats",
    "tool_vectors": "Meaning search for tool suggestions", "urgent_email_prompt": "What counts as an urgent email",
}


def _matches(key: str, pattern: str) -> bool:
    return key.startswith(pattern[:-1]) if pattern.endswith("*") else key == pattern


def sections_of(key: str) -> list[str]:
    """Sections matching ``key``; exact key beats prefix."""
    return list(_sections_of(key, id(SECTIONS)))


@lru_cache(maxsize=4096)
def _sections_of(key: str, _sections_id: int) -> tuple:
    exact = [section_id for section_id, _label, _tab, patterns in SECTIONS if key in patterns]
    if exact:
        return tuple(exact)
    return tuple(section_id for section_id, _label, _tab, patterns in SECTIONS
                 if any(_matches(key, p) for p in patterns))


def section_of(key: str) -> str | None:
    found = sections_of(key)
    return found[0] if found else None


def tab_of(key: str) -> str | None:
    """Settings page (web panel id) of the key's section."""
    sid = section_of(key)
    return next((tab for section_id, _label, tab, _p in SECTIONS if section_id == sid), None)


def is_secret(key: str) -> bool:
    return bool(_SECRET.search(key))


def resettable(key: str) -> bool:
    return key not in NOT_RESETTABLE and not is_secret(key)


def label_of(key: str) -> str:
    if key in _LABELS:
        return _LABELS[key]
    text = key.replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def section_keys(section_id: str) -> list[str]:
    return [k for k in DEFAULT_SETTINGS if section_of(k) == section_id]


def _shown(key: str, value: Any) -> Any:
    if is_secret(key):
        return "set" if value else ""
    return value


def payload(current: dict) -> dict:
    """Sections with keys, defaults, values (secrets as set/""), changed flags."""
    sections = []
    for section_id, label, tab, _patterns in SECTIONS:
        rows = []
        for key in section_keys(section_id):
            default = DEFAULT_SETTINGS[key]
            value = current.get(key, default)
            rows.append({
                "key": key, "label": label_of(key), "default": _shown(key, default),
                "current": _shown(key, value), "changed": value != default,
                "resettable": resettable(key),
            })
        sections.append({"id": section_id, "label": label, "tab": tab, "keys": rows,
                         "changed": sum(1 for r in rows if r["changed"])})
    return {"sections": sections}


def reset_updates(section_id: str, current: dict, keys: list[str] | None = None) -> dict:
    """Defaults for changed resettable keys. Raises KeyError for unknown section."""
    if section_id not in {s[0] for s in SECTIONS}:
        raise KeyError(section_id)
    wanted = section_keys(section_id)
    if keys is not None:
        wanted = [k for k in wanted if k in set(keys)]
    updates = {
        k: copy.deepcopy(DEFAULT_SETTINGS[k]) for k in wanted
        if resettable(k) and current.get(k, DEFAULT_SETTINGS[k]) != DEFAULT_SETTINGS[k]
    }
    for key in wanted:
        inline = INLINE_RESETS.get(key)
        if inline and current.get(inline[0]):
            updates[inline[0]] = copy.deepcopy(inline[1])
    return updates


_PANEL_RE = re.compile(r"definePanel\(\{\s*id:\s*'([\w-]+)',\s*label:\s*'([^']+)'")


def panel_labels() -> dict:
    """Panel id -> sidebar label ({} on failure)."""
    from src.constants import STATIC_DIR
    try:
        text = open(os.path.join(STATIC_DIR, "js", "settings", "registry.js"), encoding="utf-8").read()
    except OSError:
        return {}
    start = text.find("SETTINGS_PANELS")
    return dict(_PANEL_RE.findall(text[start:] if start >= 0 else text))
