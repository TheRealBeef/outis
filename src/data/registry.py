"""One inventory of user data (Settings > Data areas).

Every app.db table and ``DATA_DIR`` constant listed once; tests fail on unplaced ones.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from core.path_confinement import is_under

KEEP = "keep"
PURGE = "purge"


@dataclass(frozen=True)
class Area:
    id: str
    label: str
    hint: str
    reset: str = PURGE
    default_export: bool = True
    tables: Tuple[str, ...] = ()
    paths: Tuple[str, ...] = ()
    vault: Tuple[str, ...] = ()
    purge_tables: Tuple[str, ...] = ()
    purge_paths: Tuple[str, ...] = ()
    purge_top_files: Tuple[str, ...] = ()
    secret_keys: Tuple[str, ...] = field(default=())


AREAS: Tuple[Area, ...] = (
    Area("chats", "Chats", "Every chat with its messages, summaries, plans and uploads "
         "(and its workspace folder: attachments and the agent's files).",
         tables=("sessions", "chat_messages", "chat_summaries", "chat_message_archive", "chat_plans",
                 "prompt_part_texts", "background_tool_jobs",
                 "page_review_chats",
                 "chat_evidence"),
         paths=("UPLOAD_DIR", "CHATS_WORKSPACE_DIR"),
         purge_tables=("chat_messages_fts", "chat_messages_fts_map", "chat_messages_trgm_fts", "pending_tool_approvals", "pending_drafts",
                       "wiki_rewrites",
                       "draft_card_skips", "review_skips",
                       "chat_autonomy", "chat_wakeups", "chat_helpers", "chat_helper_messages",
                       "chat_helper_steps", "chat_autonomy_log",
                       "chat_goals",
                       "chat_queue_items", "chat_queue_state",
                       "lookout_deliveries",
                       "seen_marks",
                       "decision_snoozes",
                       "activity_events",
                       "user_questions"),
         purge_paths=("SESSIONS_FILE", "APPROVAL_REVIEW_LOG_FILE", "APPROVAL_DECISIONS_LOG_FILE",
                      "PROMPT_PROPOSALS_FILE", "LOOKOUT_LOG_FILE",
                      "LOOKOUT_PANE_DIR", "LOOKOUT_CONVO_DIR", "MESSAGE_UNDO_FILE",
                      "CHAT_STEER_DIR",
                      "CHAT_STEER_TRASH_DIR", "LOOKOUT_LOG_UNDO_FILE",
                      "NINFER_WIRE_MEDIA_DIR",
                      "WORKSPACE_TRASH_DIR", "WORKSPACE_PROVENANCE_FILE",
                      "PLAN_WATCH_FILE",
                      "LOOKOUT_TRENDS_FILE"),
         purge_top_files=("LOOKOUT_DIR",)),
    Area("wiki", "Wiki", "All wiki pages with their history, templates (incl. prompts) and attachments.",
         vault=("wiki", "templates"),
         paths=("VAULT_PDF_HIGHLIGHTS_DIR",),
         purge_tables=("vault_pages", "vault_links", "vault_doc_links", "vault_chunks", "vault_chunks_fts", "organise_cards",
                       "organise_harvest_marks",
                       "timeline_index"),
         purge_paths=("TRASH_LEDGER_FILE", "NOTEBOOK_JOBS_DIR",
                      "NOTES_RETIRED_FILE",
                      "BULK_TIDY_JOURNAL_FILE", "SHARE_INBOX_DIR",
                      "ORGANISE_STATE_FILE", "ORGANISE_LOOKED_FILE",
                      "ORGANISE_TAGS_STATE_FILE",
                      "ORGANISE_CARD_FAILS_FILE",
                      "SYSTEM_REVIEW_DIR",
                      "QUALITY_DIR")),
    Area("notes", "Daily notes", "Daily notes (wiki folder Daily/).",
         vault=("daily",)),
    Area("memories", "Memories", "Saved memories (wiki folder Memory/). Your user page and Rules page "
         "(Profile/) travel with the Wiki.",
         tables=("memory_index", "memories"),
         vault=("memory",),
         paths=("RULE_CHECKS_FILE",),
         purge_tables=("knowledge_uses",),
         purge_paths=("MEMORY_FILE",
                      "MEMORY_TRASH_FILE",
                      "USER_PROFILES_FILE",
                      "KNOWLEDGE_STATE_FILE",
                      "KNOWLEDGE_MIGRATION_FILE",
                      "KNOWLEDGE_MIGRATION_CLEAN_FILE")),
    Area("entities", "Entities", "People and organisations (wiki folder Entities/) and their links.",
         tables=("entity_index", "entity_rel_index", "entity_links",
                 "entity_trashed_links",
                 "entity_questions",
                 "entity_provenance",
                 "entity_meters", "entity_meter_readings",
                 "entity_not_same"),
         purge_tables=("item_talk",
                       "item_questions",
                       "knowledge_answers",
                       "entity_detail_index"),
         vault=("entities",)),
    Area("research", "Research", "Research questions, sources, findings and reports.",
         tables=("research_projects", "research_sources", "research_findings", "research_drafts",
                 "research_events"),
         paths=("DEEP_RESEARCH_DIR",),
         vault=("research",)),
    Area("projects", "Projects", "Projects with their files and PROJECT.md history (their pages "
         "travel with the Wiki, their chats with Chats: tick all three).",
         tables=("projects", "project_chats",
                 "forge_issue_links"),
         # earlier versions; unread
         purge_tables=("lead_runs", "lead_workers", "lead_events"),
         paths=("PROJECTS_DIR", "PROJECTS_WORKSPACE_DIR"),
         purge_paths=("PROJECT_SPOT_MOVE_FILE",)),
    Area("documents", "Documents", "Library documents with versions, comments, folders, templates and files.",
         tables=("documents", "document_versions", "document_comments", "document_share_links",
                 "document_folders", "trust_marks"),
         paths=("DOC_TEMPLATES_DIR",)),
    Area("gallery", "Gallery", "Albums, tags and the photo index and editor drafts "
         "(the image and video files themselves, chat images too, are in the wiki media folder: tick Wiki too).",
         tables=("gallery_albums", "gallery_images", "editor_drafts")),
    Area("automations", "Automations", "Automation definitions, their runs, notifications, Messages and web watches.",
         tables=("automations", "automation_runs", "notification_logs",
                 "user_messages",
                 "automation_run_trash",
                 "automation_trash",
                 "automation_versions"),
         paths=("WEB_WATCH_DIR",
                "AUTOMATION_SUGGESTIONS_FILE"),
         purge_tables=("notification_feed",),
         purge_paths=("AUTOMATION_HELD_CALLS_FILE", "AUTOMATION_INCIDENTS_FILE", "AUTOMATION_AUDIT_FILE",
                     "OVERNIGHT_QUEUE_FILE", "OVERNIGHT_PODCAST_DIR", "FOLDER_WATCH_STATE_FILE",
                     "MCP_HELD_CALLS_FILE")),
    Area("skills", "Skills and your tools", "Your own skills (wiki folder Skills/; built-in ones come back) "
         "and the mini-apps you made.",
         tables=("user_tools", "user_tool_data"),
         vault=("skills",),
         paths=("SKILLS_DIR",
                "SKILL_HISTORY_DIR"),
         purge_paths=("SKILLS_FILE", "SKILLS_FILE_MIGRATED",
                      "SKILL_TRASH_STATUS_FILE")),
    Area("personas", "Personas", "Custom personas and persona overrides.",
         paths=("PRESETS_FILE", "PERSONA_HISTORY_FILE")),
    Area("calendar", "Tasks and calendar", "Tasks, lists and dated items, and subscribed calendars "
         "(CalDAV ones come back on resync).",
         tables=("task_folders", "task_lists", "task_columns", "task_tags", "task_items",
                 "task_attachments", "task_templates",
                 "calendars", "calendar_events", "email_calendar_invitations")),
    Area("settings", "Settings", "App settings (incl. Lookout), feature switches and your preferences.",
         reset=KEEP,
         paths=("SETTINGS_FILE", "USER_PREFS_FILE", "LOOKOUT_INSTRUCTIONS_HISTORY_FILE",
                "USER_ZONES_FILE",
                "THEME_CSS_FILE",
                "CUSTOM_FONTS_DIR")),
    Area("models", "Models and hosts", "Hosts, models and roles (API keys only in the encrypted secrets).",
         reset=KEEP,
         tables=("model_endpoints",),
         paths=("MODEL_HOSTS_FILE", "EMBEDDING_ENDPOINT_FILE",
                "MODEL_PRESETS_FILE", "MODEL_PRESET_OVERRIDES_FILE")),
    Area("integrations", "Integrations", "Email accounts, MCP servers, webhooks and other connections "
         "(passwords and tokens only in the encrypted secrets).",
         reset=KEEP, default_export=False,
         tables=("email_accounts", "mcp_servers", "webhooks", "integrations", "signatures"),
         paths=("INTEGRATIONS_FILE",
                "KEYVAULT_DIR",
                "FORGE_WATCH_FILE")),
)

_TRUST_MARK_STORES: Dict[str, Tuple[str, ...]] = {
    "documents": ("document", "research"), "memories": ("memory",), "wiki": ("wiki",),
    "entities": ("entity",), "skills": ("skill",),
    "chats": ("chat", "upload"), "gallery": ("gallery",),
}
ROW_SCOPES: Dict[Tuple[str, str], Tuple[str, Tuple[str, ...]]] = {
    (area_id, "trust_marks"): ("store", stores) for area_id, stores in _TRUST_MARK_STORES.items()
}
SHARED_TABLES: Dict[str, Tuple[str, ...]] = {
    area_id: ("trust_marks",) for area_id in _TRUST_MARK_STORES if area_id != "documents"
}


def tables_of(a: "Area") -> Tuple[str, ...]:
    """Tables area exports / imports: own + shared rows."""
    return tuple(a.tables) + SHARED_TABLES.get(a.id, ())


def scope_of(area_id: str, table: str) -> Optional[Tuple[str, Tuple[str, ...]]]:
    return ROW_SCOPES.get((area_id, table))


def row_scope(table: str, area_id: str) -> Tuple[str, List[str]]:
    """(SQL condition, params) of area's rows in ``table`` ("1" = all)."""
    scope = scope_of(area_id, table)
    if not scope:
        return "1", []
    col, values = scope
    return f'"{col}" IN ({", ".join("?" for _ in values)})', list(values)


AREA_IDS: Tuple[str, ...] = tuple(a.id for a in AREAS)
_BY_ID: Dict[str, Area] = {a.id: a for a in AREAS}

# Purged by Reset, never exported.
TASKS_CACHE_TABLES = ("todo_event_seen", "todo_event_origin", "task_change_runs",
                      "task_moves")
HARVEST_RESET_AREAS = ("memories", "entities", "skills", "wiki")
CACHE_PATHS = ("SPEECH_ASSETS_DIR",
               "VISUAL_ROUTE_STATS_FILE",
               "LATEX_CACHE_DIR",
               "WORKSPACE_THUMB_DIR",
               "SOUND_ANALYSIS_CACHE_DIR",
               "STUDIO_PREVIEW_CACHE_DIR",
               "EMAIL_CACHE_DB", "EMAIL_URGENCY_CACHE_DIR", "MAIL_ATTACHMENTS_DIR", "TTS_CACHE_DIR",
               "TTS_OUTPUT_DIR", "TOOL_OUTPUT_SPILL_DIR", "BG_JOBS_DIR", "OPEN_TURNS_DIR", "BG_JOBS_FILE",
               "AGENT_WORKSPACE_DIR",
               "BOUND_KEY_DIR",
               "EMAIL_ACCOUNT_CHECKS_FILE",
               "RESEARCH_CHART_MPL_DIR",
               "VAULT_THUMB_DIR",
               "VISUAL_RASTER_CACHE_DIR",
               "SYSTEM_STATUS_STATE_FILE",
               "EMBED_LOCAL_BACKOFF_FILE",
               "MODEL_AUTOFIT_FILE")
VECTOR_PATHS = ("CHROMA_DIR", "MEMORY_VECTORS_DIR")

# Never exported, never purged.
SYSTEM_TABLES = ("api_tokens", "email_account_owner_locks",
                 "device_sessions",
                 "push_subscriptions")
SYSTEM_PATHS = ("APP_DB", "AUTH_FILE", "APP_KEY_FILE", "RESOURCE_FINGERPRINT_KEY_FILE",
                "API_KEYS_FILE", "API_KEY_SECRET_FILE",
                "BACKGROUND_LOCK_FILE", "WAKE_SIGNAL_DIR",
                "BACKUPS_DIR", "DB_PURGE_BACKUPS_DIR", "DATA_IMPORT_DIR", "DATA_MAINTENANCE_FILE",
                "DATA_BACKUP_CONFIG_FILE",
                "BACKUP_PINNED_FILE",
                "CONTAINMENT_STATE_FILE", "FASTEMBED_CACHE_DIR", "EMOJI_CACHE_DIR",
                "KOKORO_DIR",  # Kokoro model files; the image bakes them, a reset never removes them
                "SEARCH_CACHE_DIR", "CONTENT_CACHE_DIR",
                "PYTHON_PACKAGES_STATE_FILE", "PYPI_CACHE_DIR",
                "PROCESS_RESOURCES_DIR", "MCP_OAUTH_DIR",
                "SCHEDULED_EMAILS_DB",
                "KEYVAULT_KEY_FILE",
                "APP_LOG_FILE",
                "TRUST_ONEHOP_DONE_FILE",
                "FIRST_RUN_DB_STAMP_FILE",
                "APP_PAUSE_FILE",
                "AGENT_TIME_DB",
                "WEB_PUSH_VAPID_KEY_FILE",
                "MACHINES_DIR",
                "PROJECT_PURGE_TMP_DIR")
# Classified per child: never removed or exported whole.
CONTAINER_PATHS = ("LOOKOUT_META_DIR",)
NESTED_PATHS: tuple = ("RESEARCH_TRASH_DIR",
                       "RESEARCH_IMAGES_DIR",
                       "SKILL_USAGE_FILE",
                       "MACHINES_KNOWN_HOSTS_FILE", "MACHINES_KEY_TMP_DIR")
# App-managed vault folders: never exported.
VAULT_PATHS = ("VAULT_DIR", "VAULT_HISTORY_DIR")


def area(area_id: str) -> Optional[Area]:
    return _BY_ID.get(area_id)


def areas(ids: Optional[Iterable[str]] = None) -> List[Area]:
    if ids is None:
        return list(AREAS)
    wanted = set(ids)
    return [a for a in AREAS if a.id in wanted]


def purged_areas() -> List[Area]:
    return [a for a in AREAS if a.reset == PURGE]


def default_export_ids() -> List[str]:
    return [a.id for a in AREAS if a.default_export]


def path_of(name: str) -> str:
    """Current value of ``src.constants`` path constant."""
    from src import constants
    return str(getattr(constants, name))


def classified_tables() -> Dict[str, str]:
    """{table: group} for every known table."""
    out: Dict[str, str] = {}
    for a in AREAS:
        for t in a.tables:
            out[t] = a.id
        for t in a.purge_tables:
            out[t] = f"{a.id}:purge"
    for t in TASKS_CACHE_TABLES:
        out[t] = "tasks_cache"
    for t in SYSTEM_TABLES:
        out[t] = "system"
    return out


def classified_paths() -> Dict[str, str]:
    """{constant name: group} for every known DATA_DIR constant."""
    out: Dict[str, str] = {}
    for a in AREAS:
        for p in a.paths:
            out[p] = a.id
        for p in a.purge_paths + a.purge_top_files:
            out[p] = f"{a.id}:purge"
    for group, names in (("caches", CACHE_PATHS), ("vectors", VECTOR_PATHS), ("system", SYSTEM_PATHS),
                         ("container", CONTAINER_PATHS), ("nested", NESTED_PATHS), ("vault", VAULT_PATHS)):
        for p in names:
            out[p] = group
    return out


def data_dir_constants() -> Dict[str, str]:
    """{name: path} of ``src.constants`` strings under DATA_DIR."""
    from src import constants
    base = os.path.realpath(constants.DATA_DIR)
    out: Dict[str, str] = {}
    for name in dir(constants):
        if not name.isupper() or name == "DATA_DIR":
            continue
        value = getattr(constants, name)
        if isinstance(value, str) and value and is_under(base, os.path.realpath(value)):
            out[name] = value
    return out


def vault_category_folders() -> Dict[str, Tuple[str, ...]]:
    """Vault category -> top-level folders (``wiki`` = rest)."""
    from src.vault import export as vault_export
    return vault_export.categories()


def vault_category(rel: str) -> str:
    """Category of page path in owner's vault."""
    top = rel.replace("\\", "/").split("/", 1)[0] if "/" in rel else ""
    for name, folders in vault_category_folders().items():
        if top in folders:
            return name
    return "wiki"


def vault_categories_of(area_ids: Iterable[str]) -> Tuple[str, ...]:
    cats: List[str] = []
    for a in areas(area_ids):
        cats.extend(a.vault)
    return tuple(cats)


def describe() -> List[Dict[str, object]]:
    """Areas as Data page lists them."""
    return [{"id": a.id, "label": a.label, "hint": a.hint, "reset": a.reset,
             "default_export": a.default_export} for a in AREAS]
