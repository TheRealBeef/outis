"""App-wide constants and persisted paths."""
import os
import subprocess

from core.runtime_paths import get_app_root, get_default_data_dir

APP_VERSION = "1.1.1"
BUILTIN_SKILLS_DIR = os.path.join(get_app_root(), "resources", "skills")
APP_BUILD_VERSION = os.getenv("OUTIS_BUILD_VERSION", "").strip() or APP_VERSION


def _load_source_commit() -> str:
    """Source commit this process loaded, for provenance."""
    override = os.getenv("OUTIS_SOURCE_COMMIT", "").strip()
    if override:
        return override
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=get_app_root(),
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    commit = result.stdout.strip()
    return commit if result.returncode == 0 and commit else "unknown"


APP_SOURCE_COMMIT = _load_source_commit()

BASE_DIR = os.path.join(get_app_root(), "")
STATIC_DIR = os.path.join(BASE_DIR, "static")
# Cow mark (16/32/48) at /favicon.ico; server-rendered pages link it
FAVICON_FILE = os.path.join(STATIC_DIR, "icon.ico")
FAVICON_LINK_HTML = '<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">'
# content-hash URLs (src/app/static_versions.py)
STATIC_VERSIONED_DIRS = ("js", "css", "lib")
STATIC_HASH_CHARS = 12
STATIC_HASH_RECHECK_SECONDS = 2.0  # files re-stat'ed at most this often
STATIC_IMMUTABLE_MAX_AGE = 31536000  # hashed URL whose hash is current
SERVER_TICK_SECONDS = 1.0  # Uvicorn server loop wake (stock 0.1; core/server_tick.py)
# Empty means default; relative resolves against the app root, never the cwd.
DATA_DIR = os.path.abspath(os.path.join(get_app_root(), os.getenv("OUTIS_DATA_DIR") or get_default_data_dir()))

# Every persisted path lives under DATA_DIR, sole reader of OUTIS_DATA_DIR.
SESSIONS_FILE = os.path.join(DATA_DIR, "sessions.json")
MEMORY_FILE = os.path.join(DATA_DIR, "memory.json")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
AUTH_FILE = os.path.join(DATA_DIR, "auth.json")
USER_PREFS_FILE = os.path.join(DATA_DIR, "user_prefs.json")
# Admin Custom CSS per theme
THEME_CSS_FILE = os.path.join(DATA_DIR, "theme_custom_css.json")
THEME_CSS_MAX_CHARS = 20000
# per-mode Web toggle default
WEB_TOGGLE_PREF_KEY = "web_toggle"
WEB_TOGGLE_DEFAULTS = {"agent": True, "chat": False}  # composer defaults
# Home dashboard layout pref + weather cache
HOME_DASHBOARD_PREF_KEY = "home_dashboard"
HOME_WEATHER_CACHE_SECONDS = 30 * 60  # forecast reuse
HOME_WEATHER_ERROR_CACHE_SECONDS = 5 * 60  # failed lookup backoff
HOME_WEATHER_CACHE_MAX = 256  # (owner, city, units) entries
HOME_AUTOMATION_SUMMARY_CHARS = 160  # run line on the Automations card
# Saved layouts; ids match LAYOUT_PRESETS order
LAYOUT_PRESETS_PREF_KEY = "layout_presets"
LAYOUT_PRESETS_MAX = 24  # per user
LAYOUT_PRESET_NAME_MAX = 40  # chars
LAYOUT_PRESETS_MAX_BYTES = 256 * 1024  # whole pref as JSON
LAYOUT_SIZE_CLASSES = ("laptop", "desktop", "wide")
LAYOUT_PRESET_IDS = ("classic", "wide", "compact", "split", "right", "threepane",
                     "terminal", "sidechat", "workbench")
# Keyboard shortcuts per user (/api/prefs/keybinds; {} = defaults)
KEYBINDS_PREF_KEY = "keybinds"
PRESETS_FILE = os.path.join(DATA_DIR, "presets.json")
INTEGRATIONS_FILE = os.path.join(DATA_DIR, "integrations.json")
# Reviewer log (JSONL); automation calls held for approval
APPROVAL_REVIEW_LOG_FILE = os.path.join(DATA_DIR, "approval_reviews.jsonl")
AUTOMATION_HELD_CALLS_FILE = os.path.join(DATA_DIR, "automation_held_calls.json")
# MCP calls held by trust rule R1 / by the server (src/mcp_host/held.py)
MCP_HELD_CALLS_FILE = os.path.join(DATA_DIR, "mcp_held_calls.json")
# Decision log, rotated .1-.4
APPROVAL_DECISIONS_LOG_FILE = os.path.join(DATA_DIR, "approval_decisions.jsonl")
# code-checked rules (src/vault/rule_checks.py): compiled form per rule line
RULE_CHECKS_FILE = os.path.join(DATA_DIR, "rule_checks.json")
# Single owner of background loops; other workers skip them
BACKGROUND_LOCK_FILE = os.path.join(DATA_DIR, ".background.lock")
# per-user prompt profiles; proposed prompt edits inbox
USER_PROFILES_FILE = os.path.join(DATA_DIR, "user_profiles.json")  # legacy profile text; read once by the library migration
PROMPT_PROPOSALS_FILE = os.path.join(DATA_DIR, "prompt_proposals.json")
APP_KEY_FILE = os.path.join(DATA_DIR, ".app_key")
# provider API keys (Fernet-encrypted) and their key
API_KEYS_FILE = os.path.join(DATA_DIR, "api_keys.json")
API_KEY_SECRET_FILE = os.path.join(DATA_DIR, ".key")
# HMAC key for config fingerprints
RESOURCE_FINGERPRINT_KEY_FILE = os.path.join(DATA_DIR, ".resource_fingerprint_key")
EMBEDDING_ENDPOINT_FILE = os.path.join(DATA_DIR, "embedding_endpoint.json")
# Local embedding model load failures back off (seconds, doubling to the cap), across restarts
EMBED_LOCAL_BACKOFF_FILE = os.path.join(DATA_DIR, "embedding_local_backoff.json")
EMBED_LOCAL_BACKOFF_SECONDS = (300, 6 * 3600)
# per-host options by endpoint id; never token values
MODEL_HOSTS_FILE = os.path.join(DATA_DIR, "model_hosts.json")
BG_JOBS_FILE = os.path.join(DATA_DIR, "bg_jobs.json")
CONTAINMENT_STATE_FILE = os.path.join(DATA_DIR, "containment_grants.json")
SKILLS_FILE = os.path.join(DATA_DIR, "skills.json")
SKILLS_FILE_MIGRATED = SKILLS_FILE + ".migrated"  # set aside by the library migration; removed after VAULT_HISTORY_KEEP_DAYS
APP_DB = os.path.join(DATA_DIR, "app.db")
SCHEDULED_EMAILS_DB = os.path.join(DATA_DIR, "scheduled_emails.db")
# agent-staged email expiry
AGENT_EMAIL_DRAFT_EXPIRE_DAYS = 7
# Retry unreachable mail server, then fail
SCHEDULED_EMAIL_RETRY_MAX_SECONDS = 86400
# Min gap between forced Gallery syncs per owner
VAULT_GALLERY_FORCE_SYNC_SECONDS = 60
EMAIL_CACHE_DB = os.path.join(DATA_DIR, "email_cache.db")
# Last mail check result, persisted
EMAIL_ACCOUNT_CHECKS_FILE = os.path.join(DATA_DIR, "email_account_checks.json")
EMAIL_ACCOUNT_CHECK_SAVE_SECONDS = 600

EMOJI_CACHE_DIR = os.path.join(DATA_DIR, "emoji_cache")
CUSTOM_FONTS_DIR = os.path.join(DATA_DIR, "custom_fonts")  # font files added by hand; /api/fonts/custom
SEARCH_CACHE_DIR = os.path.join(DATA_DIR, "cache", "search")  # web search result cache
CONTENT_CACHE_DIR = os.path.join(DATA_DIR, "cache", "content")  # fetched page cache
CHROMA_DIR = os.path.join(DATA_DIR, "chroma")
CHROMA_RECONNECT_SECONDS = 60  # Retry down ChromaDB
CHROMA_REQUEST_TIMEOUT_SECONDS = 60.0  # read / write; connect is CHROMADB_CONNECT_TIMEOUT
BG_JOBS_DIR = os.path.join(DATA_DIR, "bg_jobs")
OPEN_TURNS_DIR = os.path.join(DATA_DIR, "open_turns")  # answers being written (src/chat/open_turns.py)
OPEN_TURN_SAVE_SECONDS = 2.0
PROCESS_RESOURCES_DIR = os.path.join(DATA_DIR, "process_resources")
DEEP_RESEARCH_DIR = os.path.join(DATA_DIR, "deep_research")
# Trashed research reports; dot-dir hides from *.json globs
RESEARCH_TRASH_DIR = os.path.join(DEEP_RESEARCH_DIR, ".trash")
# per-report write locks beside the JSONs; dot-dir hides from *.json globs
RESEARCH_LOCKS_SUBDIR = ".locks"
MCP_OAUTH_DIR = os.path.join(DATA_DIR, "mcp_oauth")
TTS_CACHE_DIR = os.path.join(DATA_DIR, "tts_cache")
EMAIL_URGENCY_CACHE_DIR = os.path.join(DATA_DIR, "email_urgency_cache")
SKILLS_DIR = os.path.join(DATA_DIR, "skills")
SKILL_USAGE_FILE = os.path.join(SKILLS_DIR, "_usage.json")  # "<owner>::<skill>" use counts
MEMORY_VECTORS_DIR = os.path.join(DATA_DIR, "memory_vectors")
# per-owner Obsidian-style vault
VAULT_DIR = os.getenv("OUTIS_VAULT_DIR") or os.path.join(DATA_DIR, "vault")
# Page history outside vault (no sync noise)
VAULT_HISTORY_DIR = os.path.join(DATA_DIR, "vault_history")
# Links re-pointed by outside edits
VAULT_OUTSIDE_MOVES_FILE = "outside-moved-links.json"
VAULT_OUTSIDE_MOVES_MAX = 200
# pre-page skill versions (read-only, restorable) + page-version marks + per-turn uses
SKILL_HISTORY_DIR = os.path.join(DATA_DIR, "skill_history")
# Notebook automations' filed records per owner
NOTEBOOK_JOBS_DIR = os.path.join(DATA_DIR, "notebook_jobs")
BACKUPS_DIR = os.path.join(DATA_DIR, "backups")
# Pre-rename automation store: dropped at startup after a copy of app.db (no migration)
DB_PURGE_BACKUPS_DIR = os.path.join(BACKUPS_DIR, "db-purge")
LEGACY_AUTOMATION_TABLES = ("task_runs", "task_run_trash", "scheduled_task_trash", "scheduled_tasks")
# table -> old column; table dropped while it has it, create_all rebuilds
LEGACY_AUTOMATION_COLUMNS = {"automation_runs": "task_id", "automation_run_trash": "task_id",
                             "automation_trash": "task_id", "automations": "task_type",
                             "notification_logs": "task_id", "notification_feed": "task_id",
                             "todo_event_origin": "task_id"}
LEGACY_AUTOMATION_FILES = ("task_audit.json", "task_incidents.json", "task_held_calls.json")
# now automation_<same>; settings.json copied, then these keys dropped
LEGACY_AUTOMATION_SETTING_KEYS = tuple("task_" + k for k in (
    "timezone_source", "timezone", "pause_all", "unattended_tools",
    "plain_llm_fallback", "retries_enabled", "run_timeout_seconds", "run_keep_days",
    "run_history_limit", "prewake_minutes", "max_wait_minutes", "idle_timeout_seconds",
    "catchup_max_minutes", "audit_time", "audit_day", "audit_enabled"))
SHARE_INBOX_DIR = os.path.join(DATA_DIR, "share_inbox")  # share-target payloads

# Only DATA_DIR part agent tools may touch; rest is app state.
AGENT_WORKSPACE_DIR = os.path.join(DATA_DIR, "agent_workspace")
# per-project app state; files under PROJECTS_WORKSPACE_FOLDER
PROJECTS_DIR = os.path.join(DATA_DIR, "projects")
# Project files in default workspace; visible folder
PROJECTS_WORKSPACE_FOLDER = "Projects"
PROJECTS_WORKSPACE_DIR = os.path.join(os.environ.get("OUTIS_WORKSPACE_DEFAULT", "").strip() or AGENT_WORKSPACE_DIR,
                                      PROJECTS_WORKSPACE_FOLDER)
# Upload spool outside project files
PROJECTS_TMP_DIRNAME = ".tmp"
PROJECT_MAIN_DOC_NAME = "PROJECT.md"  # workspace notes; goals / rules = the project page, history = its Log
PROJECT_DELETE_DAYS = 30  # setting project_delete_days
PROJECT_ONE_OFF_ARCHIVE_DAYS = 7  # a finished one-off project is archived after this long without activity
PROJECT_WARN_DAYS = 5  # setting project_warn_days
PROJECT_RECAP_EVERY = 10  # setting project_recap_every
PROJECT_TEXT_PUT_MAX_BYTES = 64 * 1024 * 1024  # JSON text save (in memory); uploads: workspace caps
PROJECT_MAX_FILES = 2000  # listed per project
PROJECT_HISTORY_KEEP = 100  # main-doc versions
PROJECT_NAME_MAX = 120
PROJECT_NAME_SUGGEST_WORDS = 6  # fallback name: first words of the goal
PROJECT_NAME_SUGGEST_TIMEOUT_SECONDS = 20  # utility model naming a project from its goal
PROJECT_NAME_SUGGEST_TOKENS = 32
PROJECT_MAIN_MAX_CHARS = 200_000  # server write cap
PROJECT_CONTEXT_MAIN_CHARS = 0  # in chat context; 0 = auto
# auto = window share (4 chars/token), clamped
PROJECT_CONTEXT_WINDOW_FRACTION = 0.06
PROJECT_CONTEXT_MIN_CHARS = 20_000
PROJECT_CONTEXT_MAX_CHARS = 500_000
PROJECT_CONTEXT_MAX_FILES = 60  # listed in context
# Project code (src/projects/code.py): repo, where it lives, agent work
PROJECT_CODE_ROLES = ("dev", "deploy", "data", "backup", "other")
PROJECT_CODE_AGENT_MODES = ("none", "sandbox", "host_path")
PROJECT_CODE_SIZES = ("S", "M", "L", "XL")  # board size (agent's judgement, owner-editable)
PROJECT_CODE_MAX_LOCATIONS = 20
PROJECT_CODE_TEXT_MAX = 500  # path / note / command / branch
PROJECT_CODE_NOTES_MAX = 4000
PROJECT_CODE_TLDR_MAX = 400
PROJECT_CODE_REPO_DIR = "repo"  # sandbox clone, under the project files folder
PROJECT_CODE_SETUP_TIMEOUT_SECONDS = 600  # sandbox clone
PROJECT_CODE_SETUP_LOG_CHARS = 4000  # kept of the clone / install output
PROJECT_CODE_FORGE_TIMEOUT_SECONDS = 8  # repo check against the forge
PROJECT_CODE_MAX_REQUIREMENTS = 200  # specs read from requirements / pyproject
# Project sections (src/projects/sections.py): switchable per project; Log is always on
PROJECT_SECTION_KEYS = ("code", "build", "place", "media", "steps")
PROJECT_SECTION_WORDS = {"code": "Code", "build": "Build", "place": "Place and time", "media": "Media and specs",
                         "steps": "Steps"}
PROJECT_SECTION_TEMPLATES = {  # New project templates: only switch sections on
    "general": ("steps",),
    "code": ("code", "steps"),
    "build": ("build", "place", "media", "steps"),
    "hybrid": ("code", "build", "media", "steps"),
}
PROJECT_SECTION_PART_STATES = ("need", "ordered", "have")
PROJECT_SECTION_LINK_KINDS = ("email", "wiki", "url")  # purchase links: an email, a wiki page (receipt), a web page
PROJECT_SECTION_DATE_KEYS = ("start", "target", "done")
PROJECT_SECTION_MAX_ROWS = 500  # per table (parts, purchases, measurements)
PROJECT_SECTION_MAX_PEOPLE = 50
PROJECT_SECTION_MAX_LINKS = 10  # per purchase / datasheets list x 5
PROJECT_SECTION_TEXT_MAX = 300  # one cell
PROJECT_SECTION_SPECS_MAX = 8000  # Media and specs: specs text
PROJECT_SECTION_CURRENCY_MAX = 8
# wiki mirror pages in the project's spot (readable copy that outlives the project record)
PROJECT_SECTION_PAGES = {"build": "Parts and purchases", "place": "Place and time", "media": "Media and specs"}
# Projects overview board (src/projects/board.py) Detailed project cards: facts a type can show (key: label;
# display order), any fact under any type (src/projects/facts.py)
PROJECT_CARD_FACTS = {
    "ci": "Build checks", "commit": "Last commit", "issues": "Open issues", "milestone": "Milestone",
    "parts": "Parts", "delivery": "Next delivery", "budget": "Spent",
    "place": "Where", "date": "Next date", "people": "People",
    "photo": "Newest photo", "measurement": "Latest measurement", "plan": "Plan", "log": "Last in the Log"}
PROJECT_CARD_FACT_TYPES = ("all", *PROJECT_SECTION_KEYS)  # "all" = every project; the rest = projects with that section on
PROJECT_CARD_FACTS_DEFAULT = {  # setting project_card_facts
    "all": ["log"], "code": ["ci", "commit", "issues", "milestone"], "build": ["parts", "delivery", "budget"],
    "place": ["place", "date", "people"], "media": ["photo", "measurement"], "steps": ["plan"]}
PROJECT_PRIORITIES = ("none", "low", "medium", "high")  # card priority, as tasks
PROJECT_BOARD_STALE_DAYS = 21  # no progress (none marked: no activity) this long = stale (filter chip, card mark)
PROJECT_GLANCE_PHOTOS = 6  # newest album photos on a project's Overview
PROJECT_PAGE_NEXT = 5  # project page: open tasks under Next steps
PROJECT_PAGE_LATEST = 5  # newest Log entries under Latest
PROJECT_PAGE_NEEDS = 500  # Needs you items read per source, before the project's own are picked
PROJECT_PAGE_CALL_CHARS = 1500  # a held tool call up to this long is shown whole and answered on the page
PROJECT_BOARD_REFRESH_COOLDOWN_SECONDS = 60  # Refresh summaries / Refresh summary press, per owner + scope
PROJECT_BOARD_REFRESH_MAX = 12  # cards one Refresh summaries press rewrites
PROJECT_BOARD_SUMMARY_TIMEOUT_SECONDS = 45  # one card's model call
PROJECT_BOARD_SUMMARY_TOKENS = 220
# Project brief (board.brief): what the card writer and the weekly review read
PROJECT_BRIEF_PAGE_CHARS = 6000
PROJECT_BRIEF_LOG_LINES = 40
PROJECT_BRIEF_SECTION_CHARS = 3000
PROJECT_BRIEF_TASK_TITLES = 12
# Weekly next-steps review of one project (src/projects/weekly_review.py)
PROJECT_REVIEW_ACTION = "project_review"
PROJECT_REVIEW_DEFAULT_DAY = 0  # Monday
PROJECT_REVIEW_DEFAULT_TIME = "08:00"  # automation time zone
PROJECT_REVIEW_MAX_STEPS = 5  # proposed tasks per run
PROJECT_REVIEW_TOKENS = 900
PROJECT_REVIEW_TIMEOUT_SECONDS = 120
PROJECT_REVIEW_AUTHOR = "Weekly review"
PROJECT_REVIEW_LOG_KIND = "Review"
# Project navigation (src/projects/nav.py): tags, pins, links, activity sparkline, saved views
PROJECT_TAGS_MAX = 12
PROJECT_TAG_MAX_CHARS = 32
PROJECT_LINKS_MAX = 60  # outgoing links per project (projects + entities)
PROJECT_LINK_NOTE_MAX = 200
PROJECT_ACTIVITY_WEEKS = 12  # card sparkline: weekly counts, oldest first
PROJECT_COMMITS_CHECK_SECONDS = 1800  # forge commit dates per repo (sparkline): forge watch tick
PROJECT_COMMITS_MAX = 200
PROJECT_BOARD_VIEWS_PREF_KEY = "project_board_views"  # saved board views (/api/prefs, web + phone)
PROJECT_BOARD_VIEWS_MAX = 20
PROJECT_BOARD_VIEW_NAME_MAX = 60
PROJECT_BOARD_GROUPS = ("", "category", "type", "status")  # board group by ("" = none)
PROJECT_BOARD_LAYOUTS = ("cards", "list", "wall")
PROJECT_BOARD_DETAILS = ("simple", "detailed")  # how much a card shows
PROJECT_BOARD_STATUSES = ("open", "active", "paused", "done", "archived", "all")  # filter; open = active + paused

# dedicated env overrides
# Extra CA / self-signed certificate (PEM) trusted for IMAP and SMTP
MAIL_CA_FILE = os.getenv("OUTIS_MAIL_CA_FILE", "").strip()
MAIL_ATTACHMENTS_DIR = os.getenv("OUTIS_MAIL_ATTACHMENTS_DIR", os.path.join(DATA_DIR, "mail-attachments"))
# `or`: compose sets "" when undefined; "" breaks FastEmbed.
FASTEMBED_CACHE_DIR = os.getenv("FASTEMBED_CACHE_PATH") or os.path.join(DATA_DIR, "fastembed_cache")
# One shared fastembed model per process; small batch, capped threads
FASTEMBED_BATCH_SIZE = 32
FASTEMBED_DEFAULT_THREADS = max(1, min(2, os.cpu_count() or 1))
# built-in model; 512-token window holds a full wiki section (VAULT_CHUNK_MAX_CHARS)
FASTEMBED_DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
# query-side instruction per model (retrieval queries only; stored text and pairs without)
_BGE_QUERY = "Represent this sentence for searching relevant passages: "
EMBEDDING_QUERY_PREFIX = {
    "BAAI/bge-small-en-v1.5": _BGE_QUERY,
    "BAAI/bge-base-en-v1.5": _BGE_QUERY,
    "BAAI/bge-large-en-v1.5": _BGE_QUERY,
}
EMBEDDING_SCORE_BASELINE = {
    "BAAI/bge-small-en-v1.5": 0.5,
}
# Local hosts' prompt-cache diagnostic (src/models/prompt_cache_stats.py)
PROMPT_CACHE_STATS_LAST = 20  # samples kept per (endpoint, model, workload)
PROMPT_CACHE_STATS_SESSIONS = 512  # session keys remembered (first turn is never flagged)
PROMPT_CACHE_REPROCESS_MIN_TOKENS = 2000  # flag: later turn processed at least this many prompt tokens
PROMPT_CACHE_REPROCESS_MAX_SHARE = 0.05  # ... while reusing at most this share of the prompt
# Agent time ledger (src/models/time_ledger.py, report src/agent/time_report.py)
AGENT_TIME_DB = os.path.join(DATA_DIR, "agent_time.db")  # own file: no app.db write lock
AGENT_TIME_FLUSH_SECONDS = 2.0  # writer thread batches spans this long
AGENT_TIME_FLUSH_ROWS = 200  # ... or until this many wait
AGENT_TIME_BUFFER_MAX = 20000  # rows held when the DB is unwritable; oldest dropped
AGENT_TIME_KEEP_DAYS = 30
AGENT_TIME_MAX_ROWS = 500_000
AGENT_TIME_PRUNE_SECONDS = 3600
AGENT_TIME_SETTING_TTL_SECONDS = 5.0  # on/off switch re-read
AGENT_TIME_REPORT_HOURS = 24  # default report window
AGENT_TIME_REPORT_RUNS = 20  # runs listed one by one
AGENT_TIME_TOP_SPANS = 10
AGENT_TIME_HELD_BY_MAX = 3  # purposes named per wait
AGENT_TIME_MIN_WAIT_SECONDS = 0.01  # shorter measured waits are not stored
# Report flags (src/agent/time_report.py)
AGENT_TIME_FLAG_CACHE_HIT_MIN = 0.5  # prompt tokens reused / prompt tokens
AGENT_TIME_FLAG_REVIEWER_PER_ROUND = 0.5  # reviewer calls per model round
AGENT_TIME_FLAG_CONTENTION_SHARE = 0.05  # wall share waiting behind background work
AGENT_TIME_FLAG_COMPETING_SHARE = 0.15  # background model time on the run's endpoint / run wall
AGENT_TIME_FLAG_TOOL_SECONDS = 120.0  # one tool call this long
AGENT_TIME_FLAG_APPROVAL_SHARE = 0.10
AGENT_TIME_FLAG_RETRY_SHARE = 0.05
AGENT_TIME_FLAG_RETRIES = 3  # retried calls in the window
AGENT_TIME_FLAG_PREFILL_TOKENS = 20000  # new prompt tokens per round
AGENT_TIME_FLAG_PREFILL_SHARE = 0.30
AGENT_TIME_FLAG_SHORT_ROUND_TOKENS = 150  # output tokens per round
AGENT_TIME_FLAG_SHORT_ROUNDS_MIN = 10  # rounds before short rounds count
AGENT_TIME_FLAG_UNACCOUNTED_SHARE = 0.15
# Model call purposes; caller module -> purpose (longest prefix wins), explicit tags override; a trailing ":*"
# adds the module's last name (research:synth).
MODEL_PURPOSE_MAIN = "main_turn"
MODEL_PURPOSE_TOOL_ROUND = "tool_round"
MODEL_PURPOSE_AGENT_REPAIR = "agent_repair"
MODEL_PURPOSE_COMPACTION = "compaction"
MODEL_PURPOSE_REVIEWER = "reviewer"
MODEL_PURPOSE_BY_MODULE = {
    "src.agent.context": MODEL_PURPOSE_COMPACTION,
    "src.agent.goal_check": "goal_check",
    "src.agent.teacher_escalation": "teacher",
    "src.agent.subagents": "helper",
    "src.plans": "plan_review",
    "src.trust.approvals": MODEL_PURPOSE_REVIEWER,
    "src.trust.review": "trust_triage",
    "src.lookout": "lookout:*",
    "src.memory.extractor": "memory_extraction",
    "src.memory.dedupe_judge": "memory_dedupe",
    "src.memory": "memory",
    "src.skills.extractor": "skill_extraction",
    "src.skills.quick_check": "skill_check",
    "src.skills": "skills",
    "src.search.web_digest": "web_digest",
    "src.search": "web_search",
    "src.research": "research:*",
    "src.organise": "organise:*",
    "src.data.knowledge_migration": "knowledge_migration",
    "src.vault": "vault",
    "src.chat.request": "title",
    "src.chat.processor": "chat_query",
    "src.chat.branch": "branch_summary",
    "src.chat.routes.chat": "chat_plain",
    "src.chat.turn": "chat_plain",  # turn code split out of chat/routes/chat.py
    "src.mail": "mail",
    "src.tasks": "calendar",
    "src.documents": "documents",
    "src.automations": "automation",
    "src.gallery": "gallery",
    "src.entities": "entity_extraction",
    "src.tools.impl.delegate": "helper",
    "src.tools.impl.session_tools": "session_tool",
    "src.tools.impl.model_interaction_tools": "ask_model",
    "src.sandbox": "sandbox_job",
    "src.app.routes": "settings_helper",
    "src.items": "item_talk",  # Tell / Ask on items
}
# Run kind by the module that started stream_agent_loop (same prefix rule).
AGENT_RUN_KIND_BY_MODULE = {
    "src.chat": "chat",
    "src.automations": "automation",
    "src.tools.impl.delegate": "helper",
    "src.agent.subagents": "helper",
    "src.agent.teacher_escalation": "teacher",
    "src.lookout": "lookout:*",
    "src.skills": "skill",
    "src.sandbox": "bg_followup",
}
# Purposes that run beside the user's own work (contention / "background" category).
MODEL_PURPOSES_FOREGROUND = frozenset({
    MODEL_PURPOSE_MAIN, MODEL_PURPOSE_TOOL_ROUND, MODEL_PURPOSE_AGENT_REPAIR, "chat_plain", "chat",
    "item_talk",  # Tell / Ask on items (user-triggered)
})
MODEL_PURPOSES_REVIEW = frozenset({MODEL_PURPOSE_REVIEWER, "plan_review", "goal_check"})
# Idle faster-whisper unload
WHISPER_IDLE_UNLOAD_SECONDS = 600
WHISPER_IDLE_CHECK_SECONDS = 60
FASTEMBED_IDLE_UNLOAD_SECONDS = 600  # built-in embed model freed after this idle (~350 MB; reload ~0.1 s)
FASTEMBED_IDLE_CHECK_SECONDS = 60
OCR_IDLE_UNLOAD_SECONDS = 600  # RapidOCR engine freed after this idle
IMAGE_MODEL_IDLE_UNLOAD_SECONDS = 600  # SAM / grounding torch models freed after this idle
HEAP_TRIM_SECONDS = 600  # Gc + malloc_trim cadence (core/heap.py)
WAKE_SIGNAL_DIR = os.path.join(DATA_DIR, ".wake")  # cross-process loop wakes (core/wake_signal.py)

# Agent output budget; over = spill + preview
TOOL_RESULT_MAX_CHARS = 100_000  # setting context_tool_output_chars, 0 = auto
TOOL_RESULT_MCP_MAX_CHARS = 50_000  # per MCP result
TOOL_STEP_MAX_CHARS = 200_000  # per step (context_tool_step_chars)
TOOL_READ_MAX_CHARS = 100_000  # per read page (context_read_chars)
TOOL_RESULT_PREVIEW_CHARS = 1_500  # spilled head + tail
TOOL_BUDGET_CHARS_PER_TOKEN = 4
TOOL_BUDGET_RESULT_FRACTION = 0.15
TOOL_BUDGET_STEP_FRACTION = 0.30
TOOL_BUDGET_MIN_RESULT_CHARS = 8_000
TOOL_BUDGET_MIN_STEP_CHARS = 16_000
# Floor ceilings as window share, so 2k-4k models fit
TOOL_BUDGET_RESULT_WINDOW_CEILING = 0.25
TOOL_BUDGET_STEP_WINDOW_CEILING = 0.50
# Native email tool names get MCP size
TOOL_RESULT_MCP_ALIASES = frozenset({
    "list_email_accounts", "list_emails", "read_email", "send_email", "reply_to_email",
    "manage_email", "download_attachment", "search_emails", "scan_email_unsubscribes",
    "scan_spam", "unsubscribe_email", "email_list_accounts", "email_list_messages",
    "email_get_message", "create_draft", "email_create_draft", "email_send_message",
    "email_reply_to_message", "draft_email",
})
# Room spill (budget.fit_round_to_room): round's results kept under compaction threshold
TOOL_ROOM_SPILL_MIN_PREVIEW_CHARS = 1_500  # preview floor when room is short
TOOL_ROOM_SPILL_RESERVE_TOKENS = 512  # next round's turn context
TOOL_ROOM_SPILL_REASON = "room"  # tool event spill_reason
# The chat's planning tools (src/tools/impl/plan_tools.py); propose_plan / update_goal apart
PLAN_TOOLS = frozenset({"update_steps", "log_plan_item", "update_acceptance", "report_plan_check"})
# Video tools split by job (src/tools/impl/video.py); writes per action in src/trust/capabilities.py
VIDEO_TOOLS = frozenset({"edit_video", "render_video", "find_cuts"})
# edit_video action=help about=<name> -> page under resources/manual/Agent/
VIDEO_GUIDES = {"guide_video": "Guides/Editing videos", "guide_video_sound": "Video sound and captions guide",
                "guide_board_to_video": "Storyboard to video guide"}
# Entity tools split by kind of action (src/tools/impl/entities.py); resolve_entity apart
ENTITY_TOOL_ACTIONS = {
    "find_entities": ("list", "search", "get", "duplicates", "upcoming", "questions"),
    "change_entity": ("add", "update", "delete", "archive", "merge", "to_wiki", "extract"),
    "entity_facts": ("add_fact", "edit_fact", "remove_fact", "move_fact", "add_alias", "remove_alias", "meter"),
    "link_entities": ("relate", "unrelate", "link", "unlink"),
}
ENTITY_ACTION_ALIASES = {"find": "search", "view": "get", "edit": "update"}
ENTITY_TOOLS = frozenset(ENTITY_TOOL_ACTIONS)
ENTITY_WRITE_TOOLS = ENTITY_TOOLS - {"find_entities"}
# every field an entity tool reads (schemas + aliases); a sibling's field gets a pointer to that tool
ENTITY_TOOL_FIELDS = frozenset({
    "action", "id", "uid", "path", "page", "name", "query", "email", "limit", "kind", "status", "days", "summary",
    "aliases", "context_words", "emails", "phone", "phones", "address", "org", "title", "notes", "birthday",
    "fields", "ids", "merge_id", "other_id", "folder", "paths", "fact", "fact_id", "facts", "text", "new", "date",
    "date_kind", "repeat", "to", "to_name", "reason", "alias", "meter", "to_id", "relation", "type", "since",
    "until", "relation_id", "target_type", "target_id", "link_id", "note", "undo",
})
# Task tools split by kind of job (src/tools/impl/task_tools.py); one engine (todos.run_task_action)
TASK_FIND_ACTIONS = ("today", "tomorrow", "upcoming", "overdue", "inbox", "all", "list", "search", "completed",
                     "notes", "unscheduled", "agenda", "calendars", "lists", "view", "filter", "templates")
TASK_PROJECT_READS = ("all", "today", "tomorrow", "upcoming", "overdue", "inbox", "list", "search", "completed", "notes",
                      "unscheduled")  # find_tasks actions its project filter narrows
TASK_CHANGE_ACTIONS = ("add", "update", "complete", "wont_do", "reopen", "delete", "duplicate", "check_item", "uncheck_item",
                       "attach", "detach")
TASK_ORGANISE_ACTIONS = ("bulk_update", "create_list", "update_list", "delete_list", "update_folder",
                         "delete_folder", "save_filter", "delete_filter", "plan_day", "save_template",
                         "delete_template")
TASK_LIST_VIEWS = {"list": "list", "board": "kanban", "timeline": "timeline"}  # organise_tasks view -> view_mode
TASK_TOOL_ACTIONS = {"find_tasks": TASK_FIND_ACTIONS, "change_task": TASK_CHANGE_ACTIONS,
                     "organise_tasks": TASK_ORGANISE_ACTIONS}
TASK_TOOLS = frozenset(TASK_TOOL_ACTIONS)
TASK_ACTION_ALIASES = {"create": "add", "new": "add", "edit": "update", "done": "complete", "finish": "complete",
                       "uncomplete": "reopen", "undone": "reopen", "remove": "delete", "get": "view", "show": "view",
                       "find": "search", "week": "upcoming", "next7": "upcoming", "projects": "lists",
                       "calendar": "agenda", "schedule": "agenda", "undated": "unscheduled"}
TASK_WRITE_TOOLS = frozenset({"change_task", "organise_tasks"})
# Wiki tools split by kind of action (src/tools/impl/wiki.py, src/tools/wiki_actions.py); one engine
# (wiki.run_wiki). Canonical actions; write_wiki edit / update / replace_section = partial write.
WIKI_TOOL_ACTIONS = {
    "find_wiki": frozenset({"search", "read", "list", "map", "overview", "graph", "daily", "manual", "history",
                           "format"}),  # format = a writing guide (src/vault/formats.py)
    "write_wiki": frozenset({"write", "append", "set_props", "link", "consolidate", "rewrite", "propose_rewrite",
                             "compact", "merge"}),
    "organise_wiki": frozenset({"move", "delete", "restore", "bulk_tag", "bulk_move", "retarget", "lint", "tidy",
                                "rehome", "attach"}),
    "file_to_wiki": frozenset({"file_chat", "file_email", "file_research", "okf_import", "okf_export"}),
    "wiki_canvas": frozenset({"canvas", "canvas_edit"}),
}
WIKI_TOOLS = frozenset(WIKI_TOOL_ACTIONS)
WIKI_WRITE_TOOLS = WIKI_TOOLS - {"find_wiki"}  # every one but find_wiki changes pages
WIKI_PARTIAL_EDITS = frozenset({"edit", "update", "replace_section"})  # > write, part of a page
WIKI_UNDO_ACTION = "undo"  # undo=<run id> with no action (any wiki write tool)
# action words -> canonical (any wiki tool; a sibling's action gets a teaching error)
WIKI_ACTION_ALIASES = {
    "find": "search", "view": "read", "open": "read", "get": "read", "show": "read", "backlinks": "read",
    "create": "write", "new": "write", "save": "write", "add": "write", "edit": "write", "update": "write",
    "replace_section": "write", "remove": "delete", "trash": "delete", "rename": "move", "outline": "map",
    "versions": "history", "file_chats": "file_chat", "file_emails": "file_email", "manual_map": "manual",
    "docs": "manual", "formats": "format", "style_guide": "format",
}
# Visual tools split by kind of visual (src/tools/impl/visual_tools.py); one engine (visuals.run_visual). Make
# tools render (and write their saved items); find_visual only reads / organises.
VISUAL_MAKE_TOOLS = frozenset({"make_graphic", "draw_custom", "animate_puppets"})
VISUAL_TOOLS = VISUAL_MAKE_TOOLS | {"find_visual"}
VISUAL_TOOL_ACTIONS = {  # old action names each make tool still takes (writes of its own saved kinds)
    "make_graphic": ("save_template", "save_card"),
    "draw_custom": (),
    "animate_puppets": ("save_rig", "save_motion", "save_expression", "save_face", "split_image", "auto_rig",
                        "motion_from_video", "check_rig"),
}
VISUAL_FIND_ACTIONS = ("list", "show", "search", "organise", "delete", "restore", "set_default_look")
# find_visual kind -> the saved-item word its old actions used (list_<plural> / show_<word> / ...)
VISUAL_SAVED_KINDS = {"look": "looks", "template": "templates", "card": "cards", "rig": "rigs",
                      "motion": "motions", "effects": "effects", "face": "faces", "expression": "expressions"}
VISUAL_FIND_LIST_MAX = 40  # Gallery visuals per find_visual kind=visual listing
# Removed tool names: a call is not run and gets this instead (no alias)
TOOL_RETIRED = {
    "lead_workers": ("lead_workers was removed with the project lead; nothing ran. Work for a helper: delegate_task "
                     "{\"task\": \"what to do and report\"} (a plan with a table: part = the folders whose rows it works on). A plan the user "
                     "must start: propose_plan {\"wait_for_start\": true, ...}. A helper's question to its main agent: "
                     "ask_main."),
    "manage_notes": ("manage_notes was removed with the Notes window; nothing ran. A note to keep is a wiki page: "
                     "write_wiki {\"action\": \"write\", \"title\": \"Boiler reset steps\", \"content\": \"...\"} (goes to "
                     "Inbox/, filed nightly). Find / read: find_wiki {\"query\": \"boiler reset\"}. To-dos, checklists, "
                     "shopping lists, reminders: change_task {\"action\": \"add\", \"title\": \"...\"}."),
    "make_video": ("make_video was split into three tools; nothing ran. The edit list (help, media, list, get, "
                   "validate, save, open): edit_video {\"action\": \"save\", \"spec\": {...}, \"version\": "
                   "\"<from get>\"}. Render jobs, chapters, draft, thumbnail: render_video {\"action\": \"render\", "
                   "\"mode\": \"preview\"}. Reads of a source (probe, scenes, silences, loudness, beats, sfx): "
                   "find_cuts {\"action\": \"scenes\", \"src\": \"/workspace/talk.mp4\"}. Subtitles: "
                   "transcribe_media {\"path\": \"/workspace/talk.mp4\", \"format\": \"srt\"}."),
    "update_plan": ("update_plan was replaced by four tools; nothing ran. Tick a step: update_steps "
                    "{\"step\": 2, \"done\": true, \"result\": \"...\"}. Issue / workaround / todo / note: "
                    "log_plan_item {\"kind\": \"issue\", \"text\": \"...\", \"step\": 3}. Acceptance point "
                    "met: update_acceptance {\"ticks\": [{\"item\": \"a1b2c\", \"met\": true, \"evidence\": "
                    "[\"ev3f9a1\"]}]}. Plan check verdict (check turn only): report_plan_check "
                    "{\"passed\": true, \"note\": \"...\"}."),
    "manage_tasks": ("manage_tasks was replaced by three tools; nothing ran. Read: find_tasks {\"action\": "
                     "\"today\"} (also agenda, search, view, lists, templates). One task: change_task {\"action\": "
                     "\"add\", \"title\": \"Call the dentist\", \"list\": \"Personal\", \"due\": \"friday 10am\"} "
                     "(also update, complete, reopen, delete, duplicate, check_item, attach). Lists, templates, many "
                     "at once: organise_tasks {\"action\": \"bulk_update\", \"filter\": \"overdue\", \"shift_days\": 1, "
                     "\"dry_run\": true}."),
    "manage_wiki": ("manage_wiki was replaced by five tools; nothing ran. Find / read: find_wiki {\"query\": "
                    "\"heat pump\"} or {\"action\": \"read\", \"target\": \"Heat pumps\"}. Change a page: write_wiki "
                    "{\"action\": \"edit\", \"target\": \"Heat pumps\", \"find\": \"old\", \"replace\": \"new\"}. "
                    "Move / delete / retag / lint / tidy: organise_wiki {\"action\": \"move\", \"target\": \"Heat "
                    "pumps\", \"new_title\": \"Home/Heat pumps\"}. Chats, emails, research, OKF into the wiki: "
                    "file_to_wiki {\"action\": \"file_chat\"}. Canvas: wiki_canvas {\"path\": \"Plans/Map.canvas\"}."),
    "manage_entity": ("manage_entity was replaced by four tools; nothing ran. Read: find_entities {\"query\": "
                      "\"Anna\"} or {\"id\": \"e12ab\"} (also duplicates, upcoming, questions). Save one: "
                      "change_entity {\"name\": \"Anna Berg\", \"kind\": \"person\"} (also update, delete, archive, "
                      "merge, to_wiki, extract). Facts, aliases, meters: entity_facts {\"id\": \"e12ab\", \"fact\": "
                      "\"Allergic to peanuts\"}. Relations and links: link_entities {\"id\": \"e12ab\", \"to_id\": "
                      "\"e98cd\", \"relation\": \"works_at\"}."),
    "make_visual": ("make_visual was replaced by four tools; nothing ran. Charts, diagrams, cards, codes, "
                    "Mermaid, ready recipes, saved templates: make_graphic {\"template\": \"bar\", \"fields\": "
                    "{\"categories\": [\"Q1\", \"Q2\"], \"values\": [3, 5]}}. Your own drawing or animation (scene, "
                    "storyboard states, raw SVG, python / Manim frames): draw_custom {\"scene\": {\"width\": 640, "
                    "\"height\": 360, \"elements\": [{\"type\": \"circle\", \"x\": 80, \"y\": 180, \"r\": 20}]}}. "
                    "Characters acting, rigs, motions: animate_puppets {\"recipe\": \"cutout\", \"scenery\": "
                    "\"meadow\", \"characters\": [{\"id\": \"fox\", \"rig\": \"fox\"}], \"beats\": [{\"who\": \"fox\", "
                    "\"do\": \"walk\", \"to\": \"right_edge\"}]}. Saved looks, templates, rigs, Gallery visuals: "
                    "find_visual {\"action\": \"list\", \"kind\": \"rig\"}."),
}
# never spilled for room: model acts on the whole text
TOOL_ROOM_SPILL_KEEP = frozenset({
    "ask_user",  # user's answer
    "request_tools",  # granted tool list
    "propose_plan",  # plan text the user approves
    "update_goal",  # goal checker verdict
}) | PLAN_TOOLS  # plan state the next step follows
TOOL_BUBBLE_MAX_CHARS = 10_000  # user-facing bubble, not model
# Result outcome (src/tools/outcome.py); first line of the model text when not ok
TOOL_OUTCOMES = ("ok", "partial", "failed", "changed")  # changed = done, not as asked
TOOL_OUTCOME_KEY = "tool_outcome"
TOOL_OUTCOME_REASON_KEY = "tool_outcome_reason"
TOOL_NOTES_KEY = "tool_notes"  # [{"kind", "text"}]
TOOL_NOTE_KINDS = ("changed", "lost", "info")  # shown in this order
TOOL_NOTE_LEAD_KINDS = frozenset({"changed", "lost"})  # before the body; info after it
TOOL_NOTE_LABELS = {"changed": "Changed from the request", "lost": "Incomplete", "info": "Note"}
TOOL_NOT_RUN_HEADING = "not run"  # dropped calls' answer (loop)
# an unknown tool name is answered with the turn's tools, up to this many
UNKNOWN_TOOL_LIST_MAX = 60
UNKNOWN_TOOL_NO_ANSWER = "No answer: the model only called tools it does not have"
TOOL_DROP_UNDECLARED = "not a tool of this request"
TOOL_DROP_UNOFFERED = "not offered this turn"
TOOL_DROP_DUPLICATE = "same call twice in one reply; ran once"
TOOL_DROP_UNREADABLE = "could not be read as a call of an offered tool"
TOOL_DROP_REPEATED_MUTATION = "this exact change already succeeded this turn"
TOOL_DROP_EDIT_FIRST = "the file change in this reply runs first; call it again after that if still needed"
TOOL_DROP_ARTIFACT_FIRST = "{missing} is still missing and is made first; call it again once it exists"
TOOL_DROP_REPLACED = "{missing} is still missing; ran the call that makes it instead: {call}"
# reply's tool markup had unpaired tags; calls were read anyway (note after the results)
TOOL_MARKUP_REPAIRED_NOTE = ("Note: unpaired tool-call tags in your reply ({tags}); the calls were read anyway. "
                             "Check each result is what you meant; keep every call's tags paired.")
# Params read outside the schema (model-sent aliases / Undo replays), per tool
VAULT_PROPOSAL_REF_ARG = "proposal_ref"  # held propose secret's stash key (src/trust/keyvault/proposals.py)
# Stored schedule columns the automation tools read internally (never model-facing)
AUTOMATION_LEGACY_SCHEDULE_FIELDS = ("scheduled_time", "scheduled_day", "scheduled_date", "cron_expression",
                                     "weekdays", "day_of_month")
# Automation tools split by verb (src/tools/impl/automation_tools.py); continue_later is run-only
AUTOMATION_TOOLS = ("find_automations", "save_automation", "automation_settings", "control_automation",
                    "overnight_queue")
# save_automation reshape (src/automations/tool_args.py): one when key, one what-runs key
AUTOMATION_WHEN_KEYS = ("when", "watch", "on", "on_files", "expect", "webhook")
AUTOMATION_RUN_KEYS = ("prompt", "research", "builtin")
# watch target key -> built-in watch it runs (url / script: a change check before a prompt run)
AUTOMATION_WATCH_BUILTINS = {"page": "watch_page", "price": "watch_price", "feed": "watch_feed",
                             "release": "watch_release", "hf_model": "watch_release"}
AUTOMATION_WATCH_CHECK_TARGETS = ("url", "script")
# built-ins save_automation creates (watch_* go through watch)
AUTOMATION_BUILTIN_TOOL_NAMES = ("notify", "consolidate_memory", "learn_sender_signatures", "test_skills",
                                 "audit_skills", "notebook_file_chats", "organise_tidy", "email_starred_tasks",
                                 "system_status", "file_inbox", "voice_memo_inbox")
# automation_settings keys (the editor's advanced settings)
AUTOMATION_SETTINGS_KEYS = ("quality", "context", "window", "batch", "run_mode", "count", "settle_seconds",
                            "max_retries", "max_hops", "outside_tools", "tool_names", "lessons", "reply_note",
                            "tags", "category", "overnight", "save_to", "confirm_permission_change")
# save_automation keys automation_settings points back to
AUTOMATION_SAVE_ONLY_KEYS = ("action", "name", "deliver", "tools", "starter", "fill", "confirm", "timezone",
                             "switch_run", *AUTOMATION_WHEN_KEYS, *AUTOMATION_RUN_KEYS)
# old save_automation shapes / stored names: refused with the new call (read by the handler, not the schema)
SAVE_AUTOMATION_RETIRED_ARGS = frozenset({
    "trigger", "automation_type", "action_name", "research_spec", "watch_project", "schedule", "trigger_type",
    "trigger_event", "trigger_count", "event_filter", "trigger_window", "trigger_offset", "trigger_batch",
    "trigger_expect", "trigger_folder", "change_check", "output_target", "output_checks", "self_check",
    "no_repeats", "forget_reported", "use_memory", "keep_runs", "gather_context", "since_viewed", "task_filter",
})
# Read outside the schema: converter aliases (src/tools/schemas.py) and handler aliases (src/tools/impl/*);
# any other name the schema lacks is refused
TOOL_ARGS_HONOURED = {
    "find_tasks": frozenset({"task_id"}),
    "change_task": frozenset({"timezone", "task_id", "notes"}),  # timezone: Undo replay of update
    "organise_tasks": frozenset({"task_id"}),
    "manage_vault": frozenset({VAULT_PROPOSAL_REF_ARG, "password"}),
    "manage_skills": frozenset({"skill_id", "body_extra", "problem", "solution", "teacher_model"}),
    "api_call": frozenset({"headers", "params"}),
    "find_wiki": frozenset({"keyword", "tool_action"}),  # Wiki tools (manual filters)
    "write_wiki": frozenset({"append", "pages"}),
    "organise_wiki": frozenset({"pages"}),
    **{t: ENTITY_TOOL_FIELDS for t in ENTITY_TOOLS},  # Entity tools (sibling fields get a pointer)
    "manage_documents": frozenset({"max_results", "id", "uid", "area", "source_url"}),
    "manage_gallery": frozenset({"description", "image_id"}),
    "manage_bg_jobs": frozenset({"id"}),
    "apply_patch": frozenset({"patch", "patchText"}),
    "edit_document": frozenset({"find", "replace", "old_string", "new_string", "oldString", "newString",
                                "pattern", "replacement"}),
    "extract_text": frozenset({"paths"}),
    "inspect_media": frozenset({"paths", "export", "observe", "timing", "time_range", "frames_per_page"}),
    "transcribe_media": frozenset({"paths", "transcription_type"}),
    "host_shell": frozenset({"action", "path", "cmd", "detach"}),
    "manage_memory": frozenset({"content", "id", "query", "tex", "value"}),
    "manage_session": frozenset({"keyword"}),
    "web_fetch": frozenset({"command", "file_path", "href", "link", "uri", "path"}),
    "web_search": frozenset({"q", "queries", "search_query", "text", "command", "freshness", "max_pages"}),
    "write_file": frozenset({"command"}),
    # save_automation reshape: old shapes and sibling keys reach the handler (teaching error)
    "save_automation": SAVE_AUTOMATION_RETIRED_ARGS | frozenset(AUTOMATION_SETTINGS_KEYS),
    "automation_settings": SAVE_AUTOMATION_RETIRED_ARGS | frozenset(AUTOMATION_SAVE_ONLY_KEYS),
}
VERIFIER_UNCHECKED_NOTE = "Completion check could not run"  # Not a pass
GOAL_CHECK_UNCHECKED = "unchecked"  # Goal checker crashed / no usable answer
# web_search wall-clock budgets
WEB_SEARCH_TIMEOUT_S = 30  # result list / comprehensive
WEB_SEARCH_FALLBACK_TIMEOUT_S = 12  # fallback after content timeout
WEB_SEARCH_WEATHER_RETRY_TIMEOUT_S = 20  # weather retry, no time filter
# Shell capture cap so spill file holds whole output
TOOL_OUTPUT_CAPTURE_CHARS = 2_000_000
# Spills in chat folder beside Uploads/
TOOL_OUTPUT_FOLDER = "tool-output"
# legacy in-workspace spill dir; purged once per process
LEGACY_TOOL_OUTPUT_SPILL_DIRNAME = ".tool-output"
# API tokens: new ones start with API_TOKEN_PREFIX; the legacy prefix still verifies.
API_TOKEN_PREFIX = "outis_"
LEGACY_API_TOKEN_PREFIX = "ody_"
API_TOKEN_PREFIXES = (API_TOKEN_PREFIX, LEGACY_API_TOKEN_PREFIX)
TOOL_OUTPUT_SPILL_MAX_FILE_BYTES = 20_000_000
TOOL_OUTPUT_SPILL_MAX_TOTAL_BYTES = 200_000_000  # per folder
TOOL_OUTPUT_SPILL_MAX_AGE_DAYS = 7
# Images / audio / files a tool returned (MCP content blocks), kept in the same folder; no age limit
TOOL_MEDIA_MAX_FILE_BYTES = 100_000_000
TOOL_MEDIA_MAX_TOTAL_BYTES = 1_000_000_000  # per folder, oldest go first
TOOL_MEDIA_MAX_ITEMS = 50  # per tool result
CHAT_MEDIA_KINDS = ("image", "video", "audio")  # shown inline in a chat
# A spilled output with a line longer than this gets byte tools in its note (head -c, grep -o)
TOOL_OUTPUT_LONG_LINE_CHARS = 20_000
TOOL_OUTPUT_REUSE_MAX = 256  # recent whole-output files reused by hash (one file per output)
# Job status wait=N (render_video status, manage_bg_jobs output): blocks until done / next phase / N s
JOB_STATUS_WAIT_MAX_SECONDS = 120
JOB_STATUS_WAIT_POLL_SECONDS = 0.5
# stale-write guard; over hash limit = mtime + size only
FILE_GUARD_MAX_FILES = 500  # per chat session
FILE_GUARD_MAX_SESSIONS = 200  # in memory
FILE_GUARD_HASH_MAX_BYTES = 20_000_000
# Script review thresholds (lines, statements, chars, heredoc, runtime code)
SCRIPT_REVIEW_MIN_LINES = 6
SCRIPT_REVIEW_MIN_CHARS = 400
# Long URL after outside content goes to reviewer (exfil)
OUTSIDE_URL_REVIEW_QUERY_CHARS = 64
OUTSIDE_URL_REVIEW_SEGMENT_CHARS = 64
OUTSIDE_URL_REVIEW_TOTAL_CHARS = 128  # path+query+userinfo+subdomains
OUTSIDE_URL_REVIEW_LABEL_CHARS = 24  # per subdomain label
# URLs seen in earlier results skip review after outside content
OUTSIDE_URL_SEEN_MAX = 4000
OUTSIDE_URL_SEEN_TEXT_CHARS = 400_000  # scanned per result
# Inherited chat-taint label; max distinct labels kept
CHAT_TAINT_SOURCE = "outside content earlier in this chat"
CHAT_TAINT_SOURCES_MAX = 12
# per-source trust (src/trust/source_trust.py); untrusted arms outside-content gate. Locked untrusted:
# internet, unknown (fail closed), marked_outside, stored_outside.
TRUST_SOURCE_DEFAULTS = {
    "internet": "untrusted", "email": "untrusted", "ticktick": "trusted", "caldav": "trusted",
    "uploads": "trusted", "shell": "trusted", "own": "trusted", "lookout": "trusted",
    "forge": "trusted",
}
TRUST_MCP_DEFAULT = "untrusted"
TRUST_INTEGRATION_DEFAULT = "untrusted"
TRUST_LOCKED_SOURCES = frozenset({"internet", "unknown", "marked_outside", "stored_outside"})
# Own items with outside text read as "<kind> from outside content". Tool -> kind.
TRUST_OUTSIDE_ITEM_SUFFIX = "from outside content"
TRUST_OUTSIDE_ITEM_KINDS = {
    "manage_documents": "document", "create_document": "document", "update_document": "document",
    "edit_document": "document", "suggest_document": "document",
    **{t: "wiki page" for t in WIKI_TOOLS}, "manage_memory": "memory", "manage_skills": "skill",
    "request_tools": "skill", **{t: "entity" for t in ENTITY_TOOLS}, "resolve_entity": "entity",
    "find_automations": "automation run", "control_automation": "automation run",
    # Readers whose producer marks outside items
    "read_chat": "chat", "search_chats": "chat", "send_to_session": "chat",
    "read_file": "file", "grep": "file", "extract_text": "file", "inspect_media": "file",
    "transcribe_media": "file",
}
# Management tools offered only with the whole inventory (prompt text and native schemas).
AGENT_ADMIN_TOOLS = frozenset({
    "manage_session", "manage_skills", *AUTOMATION_TOOLS,
    "manage_models", "manage_mcp", "manage_webhooks", "manage_tokens",
    "manage_documents", "manage_settings", "create_session", "list_sessions",
    "send_to_session", "search_chats", "read_chat",
})
# Tool -> source. MCP by server, api_call by integration; unlisted = "unknown".
TRUST_SOURCE_TOOLS = {
    "internet": frozenset({"web_search", "web_fetch", "youtube_tool", "trigger_research",
                           "manage_research"}),
    "email": frozenset({"list_emails", "read_email", "search_emails", "scan_spam",
                        "scan_email_unsubscribes", "download_attachment", "draft_email_reply",
                        "manage_email", "reply_to_email", "send_email", "unsubscribe_email"}),
    "ticktick": TASK_TOOLS,
    "shell": frozenset({"bash", "python", "host_shell", "manage_bg_jobs",
                        "install_packages"}),
    "lookout": frozenset({"ask_lookout"}),
    "own": frozenset({
        *PLAN_TOOLS, "ask_user", "request_tools", "use_tool", "propose_plan", "suggest_persona", "set_delivery",
        "send_user", "get_workspace", "glob", "grep", "ls", "read_file", "write_file", "edit_file", "apply_patch",
        "extract_archive",
        "inspect_media", "extract_text", "transcribe_media", "get_weather", "manage_vault",
        "time_calc",
        "list_email_accounts", "draft_email", "resolve_entity", *ENTITY_TOOLS, "search_chats",
        "read_chat", "list_sessions", "create_session", "manage_session", "send_to_session",
        "create_document", "manage_documents", "edit_document", "update_document", "suggest_document",
        "manage_memory", *WIKI_TOOLS, "manage_project", "manage_skills",
        "manage_review",  # Wiki review
        "manage_open_items",  # Wiki open items
        "manage_gallery",  # Gallery albums
        *VIDEO_TOOLS,  # Video timeline
        "manage_storyboard",  # Storyboards
        *AUTOMATION_TOOLS, *VISUAL_TOOLS, "continue_later", "generate_image", "edit_image", "text_to_speech",
        "chat_with_model", "ui_control", "app_api", "manage_models", "manage_mcp", "manage_settings",
        "manage_tokens", "manage_webhooks",
        "schedule_wakeup",  # server-written results
        "ask_main",  # helper's question to its main agent
        "update_goal",  # Chat goal progress
        # Helper report own text unless helper read outside
        "delegate_task",
    }),
}
# Web off = no web at all. Whole tools denied at every deny / report site; manage_research keeps reading, its
# search-starting actions are refused.
WEB_OFF_TOOLS = frozenset((TRUST_SOURCE_TOOLS["internet"] - {"manage_research"}) | {"get_weather"})
PRIVATE_CHAT_TOOLS = WEB_OFF_TOOLS - {"trigger_research"}  # all an incognito chat has, with the Web button on
WEB_OFF_RESEARCH_ACTIONS = frozenset({"answer", "dig", "revise"})
# One owner for the shell set. SHELL_TOOLS = every shell (hard-block rules, Plan-mode hold);
# SANDBOX_SHELL_TOOLS = in-sandbox shells only (host_shell has its own outside-sandbox approval).
SANDBOX_SHELL_TOOLS = frozenset({"bash", "python"})
SHELL_TOOLS = SANDBOX_SHELL_TOOLS | {"host_shell"}
# Context labels -> source. Unlisted labels carry producer's own flags.
TRUST_SOURCE_LABELS = {
    "web search results": "internet", "prefetched search context": "internet",
    "research context": "internet", "injected research context": "internet",
    "research findings": "internet", "research findings to file": "internet",
    "research": "internet", "youtube transcript": "internet", "webpage": "internet",
    "web page fetch failure": "internet",
    # webhook bodies: anyone with URL, locked
    "automation trigger data": "internet", "automation change check": "internet",
    "active email reader": "email", "recent email tool context": "email",
    "active email draft": "email", "email to file": "email",
    "active editor document": "own", "project": "own", "agents.md": "own",
    "entities mentioned": "own", "attached references": "own", "client runtime context": "own",
    "mcp tools": "mcp",
    # Wrappers of own/shell text
    "background job output": "shell", "internal tool request": "own",
    "automation continuation notes": "own", "tool visual evidence": "own",
    "wakeup trigger data": "own", "file marked from outside": "marked_outside",
    # owner-controlled outside content (src/mcp_host/policy.py); never trusted, so it still arms
    "watched folder event": "watched_folder", "documents sent in this run request": "run_documents",
}
TRUST_SOURCE_LABEL_PREFIXES = (("web page:", "internet"), ("saved memory", "own"),
                               ("lookout note", "lookout"))
# second-hand labels arm turn if untrusted, never mark chat or writes
TRUST_SECONDHAND_LABELS = frozenset({
    "compaction summary", "recent outside tool context", "recent tool context",
    "recent email tool context", "earlier turn tool results", "chat transcript",
    "plan items after outside content", "outside content earlier in this chat",
    "delegate_task", "helper result", "lookout note", "skills (from outside content)",
    "worker chat results", "project lead messages",  # rows of chats an update converted
})
TRUST_SECONDHAND_LABEL_PREFIXES = ("helper #",)
# one-shot startup re-check marker (src/trust/onehop.py)
TRUST_ONEHOP_DONE_FILE = os.path.join(DATA_DIR, ".trust-onehop-done")
# first_run skips its DB init while app.db and core/database.py match this stamp
FIRST_RUN_DB_STAMP_FILE = os.path.join(DATA_DIR, ".first-run-db-stamp")
# Trust review limits (src/trust/review.py)
TRUST_REVIEW_MAX_PER_STORE = 500
TRUST_REVIEW_CHECK_MAX_CHARS = 24000
TRUST_REVIEW_CHECK_MAX_TOKENS = 6000  # reasoning models need room
TRUST_REVIEW_MARKS_SHOWN = 200
TRUST_BADGE_PREF_KEY = "trust_badge"
# new-memory digest per owner (setting memory_ask_check)
TRUST_REVIEW_DIGEST_MINUTES = 15
TRUST_REVIEW_NEW_MAX = 200
TRUST_REVIEW_DIGEST_LINES = 5  # texts quoted per digest
# Digest after run end, else after QUIET s idle
TRUST_REVIEW_DIGEST_POLL_SECONDS = 5
TRUST_REVIEW_DIGEST_QUIET_SECONDS = 20
# Own uploads shown in Trust (src/trust/upload_trust.py)
TRUST_OWN_UPLOADS_SHOWN = 100
# Trust triage limits
TRUST_REVIEW_SCAN_BATCH = 60
TRUST_REVIEW_RISK_CACHE = 5000
TRUST_REVIEW_BATCH_MAX = 200
TRUST_REVIEW_SNOOZE_DAYS = 7
TRUST_REVIEW_STALE_DAYS = 30
TRUST_REVIEW_DIFF_LINES = 400
TRUST_REVIEW_NEEDS_YOU_TTL = 120
# live-events areas whose writes restart the shared Trust item read (src/trust/review.py)
TRUST_LIST_AREAS = frozenset({"wiki", "documents", "memory", "entities", "skills", "trust", "chats", "research",
                              "projects"})
# Automatic triage of Trust queue (src/trust/triage.py, setting trust_triage)
TRUST_TRIAGE_MODES = ("model", "scan", "off")
TRUST_TRIAGE_DEFAULT_MODE = "model"
TRUST_TRIAGE_INTERVAL_SECONDS = 900  # pass per owner
TRUST_TRIAGE_FIRST_DELAY_SECONDS = 120  # after start
TRUST_TRIAGE_FORCE_SECONDS = 24 * 3600  # Daily pass even with unchanged inputs (in-place file edits)
TRUST_TRIAGE_PER_PASS = 20  # items checked per owner per pass
TRUST_TRIAGE_MAX_TRIES = 3  # unreadable checks before flag
TRUST_TRIAGE_SCAN_ONLY_STORES = ("chat",)  # never sent to model, never trusted automatically
TRUST_TRIAGE_USER_ONLY_STORES = ("skill",)  # runnable instructions: always the user's call
TRUST_TRIAGE_DEFAULT_STRIP = True  # setting trust_triage_strip
TRUST_TRIAGE_CHECK_REASON = "trust triage"  # vault history reason of an automatic trust
TRUST_TRIAGE_STRIP_REASON = "trust triage: hidden characters removed"
# Script -> tool bridge limits per run (src/sandbox/script_bridge.py)
SCRIPT_TOOL_MAX_CALLS = 50  # per run
SCRIPT_TOOL_MAX_PER_MINUTE = 30  # rolling minute
SCRIPT_TOOL_REQUEST_MAX_BYTES = 262_144
SCRIPT_TOOL_RESULT_MAX_CHARS = 200_000
SCRIPT_TOOL_CALL_TIMEOUT_SECONDS = 120
# Bridge connections, handshake, finish wait (writes never cancelled).
SCRIPT_TOOL_MAX_CONNECTIONS = 4
SCRIPT_TOOL_HANDSHAKE_SECONDS = 5
SCRIPT_TOOL_FINISH_WAIT_SECONDS = 120
# Remote sandbox bridge socket dir (OUTIS_SHELL_TOOL_SOCKET_DIR)
SCRIPT_TOOL_REMOTE_SOCKET_DIR = "/tmp"
# Reviewer sees head + tail; longer call never auto-run, held for user. Shown size scales with the reviewer's
# context window, between floor and ceiling.
REVIEW_CALL_MAX_CHARS = 20_000  # floor (window unknown / small)
REVIEW_CALL_CEILING_CHARS = 200_000
REVIEW_CHARS_PER_TOKEN = 3.5
REVIEW_CONTEXT_PROBE_SECONDS = 5
REVIEW_TOOL_DESC_CHARS = 1200  # Tool description for reviewer
REVIEW_TOOL_PARAM_CHARS = 120  # per-parameter description for reviewer
# Reviewer denial breaker (src/trust/approvals/denials.py): blocks / fixes in one turn
REVIEW_DENIAL_STREAK_LIMIT = 3  # in a row (an allowed call resets)
REVIEW_DENIAL_TURN_LIMIT = 10  # whole turn
REVIEW_DENIAL_CALL_CHARS = 120  # per denied call in the list
REVIEW_DENIAL_REASON_CHARS = 200
REVIEW_DENIAL_CARD_SHOWN = 5  # latest denials listed on the approval card
REVIEW_STOP_ALLOW = "allow"  # card offers "Allow this call" + Deny
REVIEW_STOP_DENY_ONLY = "deny_only"  # a hard block in the streak: Deny alone
REVIEW_STOP_ALLOW_LABEL = "Allow this call"
REVIEW_STOP_NO_ALLOW = ("This card can only be denied: the reviewer refused one of these calls outright "
                        "(too destructive, you said no, the run's own delivery, or a high-risk sandbox call).")
# Max log record redacted whole; rest dropped
LOG_REDACT_MAX_CHARS = 200_000
# SQLite WAL-reset bug range (fixed 3.44.1; https://sqlite.org/wal.html#walresetbug)
SQLITE_WAL_RESET_BUG_RANGE = ((3, 7, 0), (3, 44, 0))
# Startup quick_check skips big DBs; busy DB retried
STORAGE_HEALTH_MAX_BYTES = 2_000_000_000
STORAGE_HEALTH_RETRY_SECONDS = 300
STORAGE_HEALTH_RETRIES = 3
# Compaction summarizer per-message limits.  raised; big transcripts chunked.
COMPACTION_MESSAGE_CHARS = 40000
COMPACTION_TOOL_ARGS_CHARS = 4000
COMPACTION_TOOL_RESULT_CHARS = 20000
# Summary call tries (chunk, merge, whole) before the round gives up; pause between tries
COMPACTION_SUMMARY_ATTEMPTS = 3
COMPACTION_SUMMARY_BACKOFF_SECONDS = (1.0, 3.0)
# overall deadline = N single-call timeouts
COMPACTION_SUMMARY_DEADLINE_FACTOR = 3
# Summary validator: shorter = near-empty; longer than N x budget = rejected; share of long lines copied
# verbatim from the input = echo
COMPACTION_SUMMARY_MIN_CHARS = 40
COMPACTION_SUMMARY_MAX_OVERSHOOT = 2.0
COMPACTION_SUMMARY_ECHO_SHARE = 0.6
COMPACTION_SUMMARY_ECHO_LINE_CHARS = 30
COMPACTION_SUMMARY_ECHO_MIN_LINES = 3
# Verbatim tail as window share; call + results never split
COMPACTION_TAIL_FRACTION = 0.3  # auto
COMPACTION_MANUAL_TAIL_FRACTION = 0.1  # /compact, recap-as-context
COMPACTION_MIN_TAIL_MESSAGES = 4
# Auto compaction runs at turn boundaries; inside a turn only this many percent past the start threshold (last
# resort, after pruning the tool trail)
COMPACTION_IN_TURN_EXTRA_PERCENT = 5  # Auto budget: trimming starts here too
# A summary must free at least this share of the window (else trim / wait; over the request limit it runs
# anyway)
COMPACTION_MIN_GAIN_FRACTION = 0.1
# Summary section with the user's own typed messages from the folded turns
COMPACTION_USER_WORDS_MAX_CHARS = 24_000
COMPACTION_USER_WORD_MAX_CHARS = 4_000
# The always-on set's overflow file in the chat's tool-output folder (named by content, never pruned)
ALWAYS_ON_SPILL_STEM = "pinned-always-on"
# Compaction marker row source (not "slash": an auto compaction is not a command)
COMPACTION_MARKER_SOURCE = "compaction"
# Hysteresis: re-compact only after REGROW growth since the last summary (any message share)
COMPACTION_MIN_MESSAGE_BUDGET_FRACTION = 0.15
COMPACTION_REGROW_FRACTION = 0.1
# Provider count below this share of estimate = partial; use estimate
PROMPT_USAGE_PROVIDER_MIN_RATIO = 0.5
# provider-neutral token estimate (scripts/evals/token_calibration.py). Runs ~15% high; under-count overflows
# window.
TOKEN_ESTIMATE_CHAR_FACTOR = 0.3
TOOL_SCHEMA_TOKENS_PER_TOOL = 8
# Sessions.last_prompt record version; older ignored, rewritten
PROMPT_RECORD_VERSION = 2
# summary = 20% of replaced, within [floor, min(5% ctx, cap)]
COMPACTION_BUDGET_SHARE = 0.2
COMPACTION_BUDGET_FLOOR = 1500
COMPACTION_BUDGET_CAP = 16000  # shorter preferred
COMPACTION_BUDGET_MIN = 512  # tiny-window minimum
RECAP_BUDGET_FLOOR = 800
RECAP_BUDGET_CAP = 16000
SUMMARY_REASONING_HEADROOM = 2048  # Extra output tokens if model thinks
SUMMARY_MAX_PERCENT_DEFAULT = 15  # % of window (setting compaction_summary_max_percent)
# after failed summary: no new try for N s (1st failure: next round, then 60/300/900)
COMPACTION_FAILURE_COOLDOWNS = (0, 60, 300, 900)
# old tool results over this -> one-line digest before summary decision
COMPACTION_PRUNE_TOOL_RESULT_CHARS = 4000
# Cheap pass only with this window headroom
COMPACTION_CHEAP_PASS_HEADROOM = 0.1
# Context limits defaults (src/agent/context/settings.py)
CONTEXT_AUTO_INPUT_MAX_PERCENT = 97  # Auto budget: never more of the window
CONTEXT_INPUT_BUDGET_FALLBACK = 16000  # unknown-window guess: room for history (fixed parts on top)
CONTEXT_INPUT_BUDGET_FIXED = 48000  # default number for budget mode Fixed
CONTEXT_SMALL_WINDOW_TOKENS = 8192  # small-window clamp up to this (0 = off)
CONTEXT_SMALL_WINDOW_INPUT_PERCENT = 40  # max input %
CONTEXT_SMALL_WINDOW_MIN_INPUT = 1200  # min input tokens
CONTEXT_SMALL_WINDOW_RESERVE = 1024  # min reply reserve
CONTEXT_SYSTEM_PROMPT_KEEP_CHARS = 20000  # Kept on first cut
# Oversized transcript summarized in overlapping chunks, merged recursively
COMPACTION_CHUNK_SPAN = 1.2
COMPACTION_CHUNK_MAX = 16
COMPACTION_CHUNK_MAX_DEPTH = 3
COMPACTION_PARALLEL_MAX = 4  # Summary chunk calls at once (and the host's slots)
COMPACTION_AHEAD_FRACTION = 0.05  # After a turn, compact in the background this close to the threshold
COMPACTION_AHEAD_WAIT_SECONDS = 180  # The next turn waits for it at most this long (then cancels it)
# Fixed budget / small window: compaction starts this many % before trimming would
COMPACTION_TRIM_LEAD_PERCENT = 10
# Emergency trim cuts to this share of the window, then stays append-only until over again
CONTEXT_TRIM_DEEP_FRACTION = 0.6
# read_chat / search_chats
CHAT_RECALL_SEARCH_LIMIT = 30  # default; limit=0 = all
CHAT_RECALL_HITS_PER_SESSION = 3
CHAT_FILING_READ_SPAN = 40  # Filing job guidance, not a cap
CHAT_RECALL_MESSAGE_CHARS = 3000
# Substring search narrowed by a trigram index (core/database.py, src/chat/session_search.py)
CHAT_TRIGRAM_TABLE = "chat_messages_trgm_fts"
CHAT_TRIGRAM_MAX_CANDIDATES = 2000  # more: matches dense, the ordered scan stops early
CHAT_SEARCH_MEDIA_PLACEHOLDER = "[inline media omitted from search index]"  # indexed text of inline-media rows

# plain-words tool call/result lines (src/tools/describe.py)
TOOL_DESCRIBE_ASKED_CHARS = 300
TOOL_DESCRIBE_LINK_LABEL_CHARS = 120
TOOL_DESCRIBE_MAX_LINKS = 10
TOOL_DESCRIBE_MAX_LINES = 8
TOOL_DESCRIBE_LINE_CHARS = 240
TOOL_DESCRIBE_SCAN_CHARS = 20000  # output scanned
# arg list limits, shared with the auto-review note
TOOL_DESCRIBE_ARG_KEYS = 12
TOOL_DESCRIBE_ARG_CHARS = 1500
TOOL_DESCRIBE_ARGS_TOTAL_CHARS = 6000
# Size goals warn, never refuse (src/documents/size_goals.py); server guards hard
SIZE_GOAL_REASON_KEY = "size_goal_exceeded"
SYSTEM_PROMPT_TOKENS_GOAL = 4100  # approx tokens
# why default prompt may exceed goal ("" = may not)
SYSTEM_PROMPT_SIZE_GOAL_EXCEEDED = "spill line names read-only sed/grep/tail; chat folder line"
SKILL_TOKENS_GOAL = 850  # est. tokens per skill
SKILL_STEPS_GOAL = 15  # procedure steps
SKILL_BODY_CHARS_GOAL = 6000  # local models: small contexts
DOC_COMMENT_CHARS_GOAL = 4000  # agent comment; users: DOC_COMMENT_MAX_CHARS
DOC_COMMENT_AGENT_MAX_CHARS = 64_000  # hard, per row
# Skill lint thresholds (src/skills/lint.py)
SKILL_LINT_DESCRIPTION_CHARS = 120  # index line; longer still saves
SKILL_LINT_DUPLICATE_SIMILARITY = 0.6  # Jaccard
# WebExplorer reader container; unset URL = built-in fetcher
WEBEXPLORER_URL = os.environ.get("WEBEXPLORER_URL", "").strip().rstrip("/")
WEBEXPLORER_TOKEN_ENV = "WEBEXPLORER_TOKEN"  # shared bearer token
WEBEXPLORER_FETCH_TIMEOUT_SECONDS = 260  # service download 60 s + PDF extraction 180 s + queue
WEBEXPLORER_HEALTH_TIMEOUT_SECONDS = 3
WEBEXPLORER_HEALTH_CACHE_SECONDS = 20  # down status cached
WEBEXPLORER_MAX_CHARS_LIMIT = 5_000_000  # API max_chars ceiling (= webexplorer config)
# JS render read: 60 static + 20 queue + 45 render + 10 kill margin
WEBEXPLORER_RENDER_FETCH_TIMEOUT_SECONDS = 300
WEBEXPLORER_RENDER_MODES = ("auto", "always", "never")
# Video animation frames drawn by WebExplorer's Chromium from the Gallery's SVG
WEBEXPLORER_FRAMES_CONNECT_SECONDS = 5
WEBEXPLORER_FRAMES_READ_SECONDS = 180  # between two frames (the first waits for a slot + page load)
# web_fetch mode=images (src/search/web_images.py)
WEB_IMAGE_MAX_BYTES = 15_000_000  # one picture
WEB_IMAGE_TIMEOUT_SECONDS = 10  # per read
WEB_IMAGE_DEADLINE_SECONDS = 30  # one picture incl. redirects
WEB_IMAGE_SAVE_MAX = 12  # pictures saved per call
WEB_FETCH_MAX_STEPS = 5  # per web_fetch
WEB_FETCH_RENDER_ACTIONS = ("open", "more", "next", "dismiss", "scroll")
WEB_FETCH_LINKS_SHOWN = 40  # under rendered page
WEB_FETCH_ELEMENTS_SHOWN = 25  # element refs shown
# Short render = partial; retried once, flagged
WEB_FETCH_RENDER_THIN_CHARS = 400
WEB_FETCH_RENDER_DROP_RATIO = 3
FETCH_BACKENDS = ("auto", "webexplorer", "builtin")
# web_fetch digest=true budgets (settings web_digest_*)
WEB_DIGEST_DEFAULTS = {"web_digest_max_urls": 12, "web_digest_parallel_fetches": 4,
                       "web_digest_utility_concurrency": 2, "web_digest_timeout_seconds": 240}
WEB_DIGEST_RANGES = {"web_digest_max_urls": (1, 40), "web_digest_parallel_fetches": (1, 8),
                     "web_digest_utility_concurrency": (1, 8), "web_digest_timeout_seconds": (30, 1800)}
# comprehensive: whole page read, every relevant fact kept (caps only bound a runaway model)
WEB_DIGEST_PAGE_CHARS = WEBEXPLORER_MAX_CHARS_LIMIT  # whole page
WEB_DIGEST_CHUNK_CHARS = 12_000  # every chunk digested, in parallel
WEB_DIGEST_MODEL_TIMEOUT_SECONDS = 180  # per utility call
WEB_DIGEST_MAX_TOKENS = 4_096
WEB_DIGEST_FACTS_MAX = 60  # per chunk
WEB_DIGEST_FACT_CHARS = 600
WEB_DIGEST_SUMMARY_CHARS = 3_000
WEB_DIGEST_OVERVIEW_CHARS = 8_000

# Ddgs rate-limit backoff
DDGS_BACKOFF_START_SECONDS = 60
DDGS_BACKOFF_MAX_SECONDS = 900
# Owner-only spills when no chat folder
TOOL_OUTPUT_SPILL_DIR = os.path.join(DATA_DIR, "tool-output")
# per-run 0600 key files, bound read-only into one call's sandbox
BOUND_KEY_DIR = os.path.join(DATA_DIR, "bound-keys")
# per-owner Fernet store + key, never exported. match sandbox *secret* / *.key deny on purpose.
KEYVAULT_DIR = os.path.join(DATA_DIR, "secrets")
KEYVAULT_KEY_FILE = os.path.join(DATA_DIR, "keyvault.key")
KEYVAULT_AUDIT_KEEP = 500  # per owner
KEYVAULT_REVEAL_TTL_SECONDS = 120  # one-time reveal link
KEYVAULT_TRASH_DAYS = 30  # restorable
KEYVAULT_MAX_VALUE_CHARS = 16_384  # fits SSH key
KEYVAULT_MAX_ENTRIES = 200
# Entry kinds; login = username + password, key = one value, ssh = key file (+ passphrase)
KEYVAULT_KINDS = ("login", "key", "ssh")
# Agent / guard / cleanup proposals waiting for the user
KEYVAULT_MAX_PROPOSALS = 100
KEYVAULT_PROPOSAL_STASH_SECONDS = 900  # parsed call value waits for its execution
# Reveal hardening (sign-in on): re-auth window, failed-unlock lockout, reveal rate
KEYVAULT_UNLOCK_SECONDS = 300
KEYVAULT_UNLOCK_MAX_FAILS = 5
KEYVAULT_UNLOCK_LOCKOUT_SECONDS = 900
KEYVAULT_REVEALS_PER_WINDOW = 10
KEYVAULT_REVEAL_WINDOW_SECONDS = 600
# Secret guard (memory / wiki writes) and cleanup pass
KEYVAULT_GUARD_MIN_CHARS = 8  # shorter text holds no credential plus context
KEYVAULT_GUARD_BATCH_CHARS = 6000  # per model call
KEYVAULT_GUARD_BATCH_ITEMS = 12
KEYVAULT_GUARD_REPLY_TOKENS = 600
KEYVAULT_GUARD_CHUNK_CHARS = 3000  # cleanup pass page chunk
KEYVAULT_GUARD_CHECKED_KEEP = 20_000  # checked-text hashes kept per owner
KEYVAULT_GUARD_WITHHELD = "[secret withheld: see Keys proposals]"
MAX_DIFF_LINES = 2000  # UI/history copy

# web_fetch download caps; agent may raise soft cap, never hard
WEB_FETCH_SOFT_MAX_BYTES = 2_000_000  # 2 MB default
WEB_FETCH_HARD_MAX_BYTES = 20_000_000  # 20 MB ceiling
# per-fetch wall clock (slow-drip guard)
WEB_FETCH_TOTAL_DEADLINE_SECONDS = 120
# RFC 8058 one-click unsubscribe POST timeout; no redirects
EMAIL_ONE_CLICK_UNSUBSCRIBE_TIMEOUT_SECONDS = 15
# unread-state uses local index only if fresh, else IMAP UNSEEN
EMAIL_UNREAD_INDEX_TTL_SECONDS = 90
EMAIL_LIST_CACHE_MAX = 64  # agent mail list results kept (owner x query)
# Bulk export of selected mails: .eml / zip, and the browser print view
MAIL_EXPORT_MAX_MESSAGES = 250
MAIL_EXPORT_MESSAGE_MAX_BYTES = 64 * 1024 ** 2
MAIL_EXPORT_TOTAL_MAX_BYTES = 512 * 1024 ** 2
MAIL_EXPORT_SPOOL_BYTES = 16 * 1024 ** 2  # zip kept in memory up to this, then on disk
MAIL_EXPORT_BATCH_MESSAGES = 20
MAIL_EXPORT_BATCH_BYTES = 16 * 1024 ** 2  # per FETCH; one bigger mail goes alone
MAIL_EXPORT_NAME_BYTES = 160  # subject part of a file name
MAIL_PRINT_MAX_MESSAGES = 20
# Pooled IMAP conn used this recently + quiet socket skips NOOP
EMAIL_IMAP_NOOP_SKIP_SECONDS = 10
# Attachment text for summaries/context: per-file decoded cap, plain-text names
MAIL_ATTACHMENT_TEXT_MAX_BYTES = 2_000_000
OFFICE_MARKUP_MAX_BYTES = 100_000_000  # XML / HTML of an Office or EPUB file, unpacked
PDF_INLINE_MAX_CHARS = 15_000  # PDF text put in a message
MAIL_ATTACHMENT_TEXT_EXTENSIONS = (".txt", ".md", ".csv", ".log", ".json")
# header+BODYSTRUCTURE then parts; mail this small is fetched whole instead (~1 RTT at 30 ms / 50 Mbit)
MAIL_PARTIAL_WHOLE_BELOW_BYTES = 200_000
# few-hit lookups also take BODY[]<0.N> in the header FETCH: mail this small needs 1 round trip; bigger mail
# wastes at most N bytes (~10 ms at 50 Mbit, < 1 RTT)
MAIL_PREFETCH_WHOLE_BYTES = 65_536
# message/* parts Python parses to header blocks with empty bodies (nothing to list or read); other non-rfc822
# message/* -> BODYSTRUCTURE walks give up (whole-message path)
MAIL_HEADER_ONLY_MESSAGE_TYPES = ("message/delivery-status", "message/disposition-notification")
# Zip entries stored, not deflated (already compressed; deflate gains <1%). PDFs stay deflated: 40 real PDFs
# ranged 0.40-1.00 deflate ratio and a first-64 KB probe misjudged them.
ZIP_STORED_EXTENSIONS = frozenset({
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".avif", ".jxl",
    ".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac",
    ".zip", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".zst",
    ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".epub", ".jar", ".apk",
})
ZIP_STORED_CONTENT_TYPES = frozenset({
    "image/jpeg", "image/png", "image/gif", "image/webp", "image/heic", "image/heif", "image/avif",
    "application/zip", "application/gzip", "application/x-7z-compressed", "application/x-rar-compressed",
    "application/vnd.rar", "application/x-bzip2", "application/x-xz", "application/zstd", "application/epub+zip",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
})
ZIP_STORED_CONTENT_PREFIXES = ("video/", "audio/mpeg", "audio/mp4", "audio/aac", "audio/ogg", "audio/opus", "audio/flac")
# manage_email actions; message ones take uids/all_unread
MANAGE_EMAIL_MESSAGE_ACTIONS = (
    "delete", "archive", "unarchive", "read", "unread", "junk",
    "favorite", "unfavorite", "done", "undone",
)
MANAGE_EMAIL_ACTIONS = MANAGE_EMAIL_MESSAGE_ACTIONS + ("block", "unblock", "list_blocked")

MAX_CONTEXT_MESSAGES = 90
REQUEST_TIMEOUT = 20
OPENAI_COMPAT_PATH = "/v1/chat/completions"

# web scrape UA: common desktop so pages serve normal HTML
WEB_FETCH_USER_AGENT = os.environ.get(
    "WEB_FETCH_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
)

# You.com search: free endpoint without a key (100 searches a day), Search API with one
YOU_COM_FREE_SEARCH_URL = "https://api.you.com/v1/agents/search"
YOU_COM_KEYED_SEARCH_URL = "https://ydc-index.io/v1/search"
YOU_COM_FREE_MAX_RESULTS = 50
YOU_COM_KEYED_MAX_RESULTS = 100

DEFAULT_HOST = os.getenv("LLM_HOST", "localhost")
LLM_HOSTS = [h.strip() for h in os.getenv("LLM_HOSTS", "").split(",") if h.strip()]
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
SEARXNG_INSTANCE = os.getenv("SEARXNG_INSTANCE", "http://localhost:8080")

# Scholarly lookups; one budget for whole SearXNG -> OpenAlex -> arXiv chain.
ARXIV_API_URL = "https://export.arxiv.org/api/query"
OPENALEX_API_URL = "https://api.openalex.org/works"
SCHOLARLY_LOOKUP_TIMEOUT = 12.0
SCHOLARLY_LOOKUP_TOTAL_BUDGET = 20.0

CLEANUP_ENABLED = os.getenv("CLEANUP_ENABLED", "True").lower() == "true"
CLEANUP_INTERVAL_HOURS = int(os.getenv("CLEANUP_INTERVAL_HOURS", "24"))

# Stable agent virtual root, mapped to active workspace
WORKSPACE_MOUNT = "/workspace"
# Workspace file API; trash + provenance outside shell reach
WORKSPACE_TRASH_DIR = os.path.join(DATA_DIR, "workspace_trash")
WORKSPACE_PROVENANCE_FILE = os.path.join(DATA_DIR, "workspace_provenance.json")
WORKSPACE_LIST_MAX_ENTRIES = 2000  # per folder
WORKSPACE_TREE_MAX_DIRS = 3000  # folder tree
WORKSPACE_FIND_MAX = 300  # Find in the file browser, results
WORKSPACE_SHELL_PING_SECONDS = 1.0  # Agent shell exits ping open views at most this often per chat
# File browser grid thumbnails (images, PDF first page), one file per version and size
WORKSPACE_THUMB_DIR = os.path.join(DATA_DIR, "cache", "workspace-thumbs")
WORKSPACE_THUMB_SIZES = (128, 256, 512)  # long side; a request snaps up to the next one
WORKSPACE_THUMB_QUALITY = 80
WORKSPACE_THUMB_MAX_SOURCE_BYTES = 64 * 1024 ** 2  # bigger sources get no thumbnail
WORKSPACE_FIND_DAYS_MAX = 3650  # Find "modified within" filter
# Space view of the file browser (src/workspace/space.py)
WORKSPACE_SPACE_SECONDS = 20.0  # one walk; past it the result is partial
WORKSPACE_SPACE_TRASH_SECONDS = 5.0  # sizing the Trash
WORKSPACE_SPACE_CACHE_SECONDS = 300
WORKSPACE_SPACE_CACHE_ENTRIES = 3  # walked folders kept
WORKSPACE_SPACE_DEPTH = 4  # rings
WORKSPACE_SPACE_ROWS = 200  # biggest items listed per folder
WORKSPACE_SPACE_RING_ITEMS = 40  # per folder in the outer rings
WORKSPACE_SPACE_MIN_SHARE = 0.004  # of the folder shown; smaller ones are summed in the outer rings
WORKSPACE_SPACE_TOP_FILES = 100  # Biggest files / Old and big
WORKSPACE_SPACE_MONTHS_MAX = 120
BYTES_PER_MB = 1024 ** 2
# per upload (zip members incl.); settings workspace_upload_max_files / _mb override
WORKSPACE_UPLOAD_MAX_FILES = 20000  # big Obsidian vaults
WORKSPACE_UPLOAD_MAX_BYTES = 4 * 1024 ** 3
WORKSPACE_UPLOAD_MAX_FILES_RANGE = (1, 200000)
WORKSPACE_UPLOAD_MAX_MB_RANGE = (1, 100 * 1024)
UPLOAD_MAX_SIZE_SETTING_PATH = "Settings > Agent Tools > Files > Max upload size"
UPLOAD_MAX_FILES_SETTING_PATH = "Settings > Agent Tools > Files > Max files per upload"
WORKSPACE_ZIP_MAX_ENTRIES = 10000  # per .zip
WORKSPACE_ZIP_MAX_RATIO = 200  # per member
WORKSPACE_ZIP_DOWNLOAD_MAX_FILES = 20000  # folder download
# extract_archive under upload caps; tar total <= RATIO x archive
ARCHIVE_ZIP_SUFFIXES = (".zip",)
ARCHIVE_TAR_SUFFIXES = (".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz", ".tbz2")
ARCHIVE_TAR_MAX_RATIO = 200
WORKSPACE_ZIP_DOWNLOAD_MAX_BYTES = 8 * 1024 ** 3
WORKSPACE_PREVIEW_TEXT_MAX_BYTES = 2 * 1024 ** 2
WORKSPACE_TEXT_SAVE_MAX_BYTES = 5 * 1024 ** 2  # Workspace window text editor save
WORKSPACE_OWN_HASH_MAX_BYTES = 64 * 1024 ** 2  # bigger never "own data"
WORKSPACE_ACTION_MAX_FILES = 50  # bulk file actions
WORKSPACE_LIBRARY_MAX_CHARS = 2_000_000  # per imported document
WORKSPACE_UPLOADS_FOLDER = "Uploads"  # chat attachments
WORKSPACE_ARCHIVED_FOLDER = "Archived"  # archived/deleted chat folders
WORKSPACE_CHAT_MARKER = ".outis-chat"  # chat id marker
WORKSPACE_CLEANUP_DAYS = 0  # setting workspace_cleanup_days, 0 = off
# Workspace layout: Chats/<name (id8)>/, Projects/<id>/, Shared/
CHATS_WORKSPACE_FOLDER = "Chats"
CHAT_HISTORY_FOLDER = "History"  # Chats/<chat>/History/history-<stamp>.md (compaction overflow)
SHARED_WORKSPACE_FOLDER = "Shared"
CHATS_WORKSPACE_DIR = os.path.join(os.environ.get("OUTIS_WORKSPACE_DEFAULT", "").strip() or AGENT_WORKSPACE_DIR,
                                   CHATS_WORKSPACE_FOLDER)
# cross-chat/project access reviewed (src/chat/folders.py)
CROSS_FOLDER_REASON_MAX_CHARS = 300
CROSS_FOLDER_APPROVAL_PREFIX = "cross:"
# One wording per approval answer (decision value -> button label; web, app spec)
APPROVAL_ANSWER_LABELS = {"approve_task": "Allow this time", "approve": "Allow for this chat", "deny": "Deny"}
# Agent uid 1001, workspace gid 1500 ("outis-ws"), umask 0002
SANDBOX_WS_GID = 1500
SANDBOX_WS_FIX_TIMEOUT = 20  # seconds
WORKSPACE_SHARED_DIR_MODE = 0o2775
WORKSPACE_SHARED_DIR_BITS = 0o2070  # added to existing folders: group rwx + setgid
WORKSPACE_SHARED_FILE_BITS = 0o060  # added to files: group rw (update.sh checks the same bits)
# Extra pip packages in hidden sandbox venvs, one per scope
SANDBOX_PY_BASELINE_DIR = os.environ.get("OUTIS_SANDBOX_PY_BASELINE", "/opt/outis-py").strip() or "/opt/outis-py"
SANDBOX_PYENV_ROOT = (os.environ.get("OUTIS_SANDBOX_PYENV_ROOT", "").strip()
                      or WORKSPACE_MOUNT + "/.outis/pyenv")
PYTHON_PACKAGES_STATE_FILE = os.path.join(DATA_DIR, "python_packages.json")
PYTHON_PACKAGES_TIMEOUT = 900  # seconds per pip run
PYTHON_PACKAGES_MAX = 100  # per scope
PYTHON_PACKAGES_SPEC_MAX_CHARS = 200  # per entry
PYTHON_PACKAGES_LOG_CHARS = 20000  # log tail kept
PYTHON_PACKAGES_HISTORY = 50  # run records (audit trail)
PYTHON_PACKAGES_SCOPES = ("shared", "chat", "project")
# Sandbox baseline venv names (docker/sandbox/Dockerfile); install_packages: known = these or approved before
# by the user; new names always go to the user's card
SANDBOX_PY_PREINSTALLED = (
    "numpy", "pandas", "scipy", "matplotlib", "seaborn", "openpyxl", "xlsxwriter", "python-docx", "python-pptx",
    "pypdf", "pdfplumber", "pillow", "requests", "httpx", "beautifulsoup4", "lxml", "html5lib", "pyyaml", "toml",
    "python-dateutil", "tzdata", "tabulate", "rich", "chardet", "markdown", "jinja2", "sympy", "networkx", "regex",
    "tqdm", "pydantic", "manim", "zxing-cpp",
)
PYTHON_PACKAGES_APPROVED_MAX = 500  # remembered user-approved names per owner
SANDBOX_PIP_SHIM = "/usr/local/bin/outis-pip-shim"  # docker/sandbox/outis-pip-shim
# optional sandbox package user; runs installs, owns venvs
SANDBOX_PKG_SSH_TARGET_ENV = "OUTIS_SHELL_PKG_SSH_TARGET"
SANDBOX_PKG_SSH_KEY_DEFAULT = "/app/.ssh/sandbox_pkg_ed25519"
# SSH connection reuse for agent shell (src/sandbox/remote_shell.py) switch OUTIS_SHELL_SSH_MUX (unset = on);
# socket dir override OUTIS_SHELL_SSH_MUX_DIR runtime only, not persisted; short: unix socket path limit
SANDBOX_SSH_MUX_DIR = os.path.join("/tmp", f"outis-ssh-{os.getuid()}")
SANDBOX_SSH_MUX_PATH_MAX = 90  # bytes; 108 sun_path minus ssh's bind suffix
SANDBOX_SSH_MUX_PERSIST = 600  # idle seconds before master closed (own ControlPersist)
SANDBOX_SSH_MUX_ALIVE_INTERVAL = 10  # master keepalive; dead link noticed in ~interval*count
SANDBOX_SSH_MUX_ALIVE_COUNT = 3
SANDBOX_SSH_MUX_EXIT_TIMEOUT = 5  # seconds for ``-O exit`` at shutdown
SANDBOX_SSH_MUX_RESTART_SECONDS = 30  # min gap between master starts (sandbox down)
# PyPI browser (src/sandbox/pypi_client.py), fetched app-side
PYPI_BASE_URL = (os.environ.get("OUTIS_PYPI_BASE_URL", "").strip() or "https://pypi.org").rstrip("/")
PYPI_CACHE_DIR = os.path.join(DATA_DIR, "pypi_cache")
PYPI_TIMEOUT_SECONDS = 10
PYPI_INDEX_TTL_SECONDS = 24 * 3600  # simple index names
PYPI_INFO_TTL_SECONDS = 3600  # per project JSON
PYPI_INDEX_MAX_BYTES = 64 * 1024 ** 2
PYPI_INFO_MAX_BYTES = 8 * 1024 ** 2
PYPI_SEARCH_MAX = 30
PYPI_DESCRIPTION_MAX_CHARS = 60000  # shown, sanitized
PYPI_AGENT_DESCRIPTION_CHARS = 1500  # agent package_info
PYPI_VERSIONS_MAX = 200  # newest first
PYPI_FETCH_DEADLINE_SECONDS = 30  # whole project fetch
PYPI_INDEX_DEADLINE_SECONDS = 180  # whole index fetch
PYPI_INDEX_RETRY_SECONDS = 300  # backoff after failed fetch
PYPI_INFO_CACHE_MAX_BYTES = 32 * 1024 ** 2  # in-memory total
PYPI_STORED_DESCRIPTION_MAX_CHARS = 200_000  # per entry
PYPI_REDIRECTS_MAX = 5  # same host, https only
# Agent shell /tmp inside workspace; dirname only (workspace varies)
AGENT_ISOLATED_TMP_DIRNAME = ".tmp"

USERNAME_MAX_LENGTH = 64
PASSWORD_MIN_LENGTH = 8
# Bcrypt 5 rejects > 72 bytes; refuse up front, not 500
PASSWORD_MAX_BYTES = 72
# per-account limits on 2FA failures and in-session password rechecks
TOTP_FAILURES_PER_WINDOW = 5
TOTP_FAILURE_WINDOW_SECONDS = 300
PASSWORD_RECHECKS_PER_WINDOW = 10
PASSWORD_RECHECK_WINDOW_SECONDS = 600
# Device sessions
DEVICE_SESSION_IDLE_DAYS = 90
DEVICE_SESSION_TOUCH_SECONDS = 60  # last_seen write throttle
DEVICE_TOKEN_PREFIX_LEN = 8  # clear prefix; rest sha256
DEVICE_NAME_MAX_CHARS = 80  # name/platform/version clip
# Device token -> short-lived cookie for WebView screens; revoked with device
WEB_SESSION_TTL_SECONDS = 600
# Notification feed, per-client cursor (src/notify/feed.py)
NOTIFICATION_FEED_KEEP_DAYS = 30
NOTIFICATION_LOG_KEEP_DAYS = 90  # notification_logs rows pruned by housekeeping Trash step
NOTIFICATION_FEED_KEEP_PER_OWNER = 500
NOTIFICATION_FEED_PAGE_MAX = 200
NOTIFICATION_FEED_BODY_CHARS = 2000
# Web Push (RFC 8291/8292), dormant; VAPID P-256 PEM made on first use
WEB_PUSH_VAPID_KEY_FILE = os.path.join(DATA_DIR, ".web_push_vapid.pem")
WEB_PUSH_TTL_SECONDS = 86400  # undelivered retention
WEB_PUSH_TIMEOUT_SECONDS = 10
WEB_PUSH_MAX_PER_OWNER = 20  # per owner, oldest dropped
WEB_PUSH_ENDPOINT_MAX_CHARS = 2048
WEB_PUSH_TEXT_MAX_CHARS = 1000  # title + body; services cap ~4 KB
WEB_PUSH_HIDDEN_TITLE = "Outis"
WEB_PUSH_HIDDEN_BODY = "1 new item"
WEB_PUSH_VAPID_SUBJECT = "mailto:outis@localhost"  # when app_public_url unset
# App SSE stream, one per device; heartbeat 300 s (radio sleeps)
EVENTS_HEARTBEAT_SECONDS = 300
APP_EVENTS_QUEUE_MAX = 256
APP_EVENTS_REPLAY_MAX = 500  # per resume
# Web project pings (src/projects/events.py): {project_id, what}, no content
PROJECT_EVENTS_HEARTBEAT_SECONDS = 25
PROJECT_EVENTS_QUEUE_MAX = 64  # per connection, oldest dropped
# app-wide change feed (src/app/live_events.py): {area, ids, what}, no content
LIVE_EVENTS_HEARTBEAT_SECONDS = 25
LIVE_EVENTS_QUEUE_MAX = 64  # per connection; overflow = one resync ping
LIVE_EVENTS_COALESCE_SECONDS = 0.25  # pings per owner + area merge
LIVE_EVENTS_FIRST_DELAY_SECONDS = 0.03  # First ping after a quiet spell goes out this soon
LIVE_EVENTS_CATCHUP_MAX = 2000  # Recent pings kept for a reconnect's catch-up (?since=)
API_ETAG_MIN_BYTES = 16 * 1024  # GET /api/ JSON at least this big gets a weak ETag (304 on match)
SQLITE_JOURNAL_SIZE_LIMIT = 64 * 1024 * 1024  # WAL kept at most this big after a checkpoint
SQL_IN_CHUNK = 500  # ids per IN query (core.database.query_in)
ENTITY_NAMES_PER_QUERY = 100  # names per entity name/alias lookup (each alias match is one LIKE)
LIVE_EVENTS_IDS_MAX = 50  # more = whole area
LIVE_EVENTS_TAGS_MAX = 50  # more per-page "<id>:<hash>" whats in one ping = all dropped, "tags-cut"
MODEL_ENDPOINT_KIND_CACHE_SECONDS = 30  # endpoint-kind memo backstop (writes clear it)
APP_EVENT_PREVIEW_CHARS = 300  # thinking stripped
APP_EVENT_SUMMARY_CHARS = 1000  # approval summary / question
# Short notification text (whole lines, word cut, "…"); feed keeps full body
NOTIFY_SUMMARY_CHARS = 280
NOTIFY_SUMMARY_LINES = 5
# App foreground presence; APP_SHOWN_SOURCES = shown on screen by the app
APP_PRESENCE_TTL_SECONDS = 1800.0
APP_SHOWN_SOURCES = ("approvals", "plan_changes", "waiting_for_you")
# Focused desktop window quiets "app" channel
DESKTOP_PRESENCE_TTL_SECONDS = 75.0
DESKTOP_PRESENCE_MAX_WINDOWS = 32  # per owner, oldest dropped
# decide/reply answer once turn has run id, or after timeout
APP_ACTION_START_TIMEOUT_SECONDS = 20
APP_REPLY_MAX_CHARS = 20000
# /api/version handshake; bump APP_API_LEVEL on breaking change
APP_API_LEVEL = 1
MIN_APP_API_LEVEL = 1
# Routes bearer API tokens reach; CHAT_SCOPE also needs "chat"
API_TOKEN_ROUTE_PATHS = (
    "/api/chat", "/api/chat_stream", "/api/session", "/api/sessions", "/api/history",
    "/api/conversations/topics", "/api/models", "/api/upload", "/api/v1/chat", "/api/v1/run",
    "/api/v1/log",  # Outside session summaries (log:write)
    "/api/companion",
    "/api/vault/gallery/image",  # chat-image URLs
)
API_TOKEN_CHAT_SCOPE_PATHS = ("/api/models", "/api/upload", "/api/vault/gallery/image")
# run-only permission: such a token reaches RUN_SCOPE_PATHS + /api/models, chat tokens not run
API_TOKEN_RUN_SCOPE = "agent:run"
API_TOKEN_RUN_SCOPE_PATHS = ("/api/v1/run",)
API_TOKEN_RUN_EXTRA_PATHS = ("/api/models",)
# log-only permission: outside agents' session summaries; reaches LOG_SCOPE_PATHS only
API_TOKEN_LOG_SCOPE = "log:write"
API_TOKEN_LOG_SCOPE_PATHS = ("/api/v1/log",)
# exclusive scope -> (own routes, extra routes it may also reach); never combined with other scopes
API_TOKEN_EXCLUSIVE_SCOPES = {
    API_TOKEN_RUN_SCOPE: (API_TOKEN_RUN_SCOPE_PATHS, API_TOKEN_RUN_EXTRA_PATHS),
    API_TOKEN_LOG_SCOPE: (API_TOKEN_LOG_SCOPE_PATHS, ()),
}
LOG_API_MAX_BODY_BYTES = 64 * 1024
LOG_API_MAX_TEXT_CHARS = 8000
LOG_API_MAX_COMMITS = 30
LOG_API_MAX_SESSION_CHARS = 120
LOG_API_MAX_KIND_CHARS = 40
LOG_API_MAX_PER_HOUR = 120  # posts per owner per rolling hour
LOG_API_AGENT_RE = r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}"
LOG_API_DEFAULT_AGENT = "Claude Code"
LOG_API_DEFAULT_KIND = "Session"
RUN_API_MAX_BODY_BYTES = 25 * 1024 * 1024  # whole request, documents included
RUN_API_MAX_TASK_CHARS = 200_000
RUN_API_MAX_DOCUMENTS = 20
RUN_API_DOCUMENT_TYPES = ("application/pdf", "image/png", "image/jpeg", "image/webp", "image/gif")
RUN_API_PDF_MAX_PAGES = 30  # page images sent / OCRed per PDF
RUN_API_PDF_RENDER_SCALE = 2.0
RUN_API_PDF_MIN_RENDER_SCALE = 0.5  # page refused when even this scale is over the pixel budget
RUN_API_PDF_MAX_PAGE_PIXELS = 20_000_000  # one rendered page (scale lowered to fit)
RUN_API_MAX_REQUEST_BYTES = RUN_API_MAX_BODY_BYTES * 4 // 3 + 64 * 1024  # bytes as sent: base64 4/3 + framing
RUN_API_MAX_CONCURRENT_PER_OWNER = 2  # renders outlive a 504, so runs per owner are capped (429 busy)
RUN_API_TEXT_LAYER_MIN_CHARS = 50  # PDF page text used instead of OCR at this length
RUN_API_OCR_MAX_CHARS = 400_000
RUN_API_TIMEOUT_DEFAULT = 300
RUN_API_TIMEOUT_MIN = 10
RUN_API_TIMEOUT_MAX = 900
RUN_API_MAX_STEPS_DEFAULT = 20
RUN_API_MAX_STEPS_CAP = 100
RUN_API_MAX_TOKENS_DEFAULT = 4096
RUN_API_TOOL_RESULT_CHARS = 100_000  # one tool result as the model sees it
RUN_API_STOP_MAX = 4  # OpenAI's stop list cap

DEFAULT_TEMPERATURE = 1.0
DEFAULT_MAX_TOKENS = 32768


# Automation run defaults/caps; per-automation values on Automation
AUTOMATION_CATEGORIES = ("Briefings", "Email", "Knowledge", "Monitoring", "Housekeeping", "Sync", "Backups", "Custom")
# Default deliver target = Automations inbox (Activity), no chat copy
AUTOMATION_DEFAULT_OUTPUT_TARGET = "inbox"
# Deliver words meaning the calling chat; deliveries that reach only the user (one-off ping check)
AUTOMATION_THIS_CHAT_TARGETS = frozenset({"this_chat", "this chat", "this-chat", "thischat", "here", "current",
                                          "current_chat", "current chat", "chat", "this_session", "this session"})
AUTOMATION_USER_ONLY_TARGETS = AUTOMATION_THIS_CHAT_TARGETS | {"inbox", "app", "notification", "session"}
AUTOMATION_DEFAULT_MAX_RETRIES = 2
AUTOMATION_DEFAULT_RETRY_DELAYS_MIN = "5,15"
AUTOMATION_DEFAULT_MAX_HOPS = 10
AUTOMATION_STATE_JSON_MAX_BYTES = 8192
AUTOMATION_CONTINUATION_MIN_DELAY_SECONDS = 300
# Folder of automation chats; Organise skips them
AUTOMATIONS_CHAT_FOLDER = "Automations"
# "Clear old runs" defaults/caps; newest run always stays
AUTOMATION_RUNS_CLEAR_DEFAULT_DAYS = 30
AUTOMATION_RUNS_CLEAR_DEFAULT_KEEP = 20
AUTOMATION_RUNS_CLEAR_MAX_DAYS = 3650
AUTOMATION_RUNS_CLEAR_MAX_KEEP = 1000
# Probed slot count reuse, seconds
MODEL_SLOTS_CACHE_SECONDS = 60
# Local host sharing per consumer (src/models/sharing.py)
MODEL_SHARE_CONSUMERS = ("lookout", "reviewer", "automations", "background",
                         "helpers")  # Background helpers
MODEL_SHARE_POLICIES = ("idle", "slot", "queue")
MODEL_SHARE_LEAVE_MAX = 8
MODEL_IDS_CACHE_SECONDS = 30
MODEL_IDS_CACHE_MAX = 64  # hosts, oldest evicted
# names-only skills pointer when skills don't fit
SKILLS_POINTER_MAX_CHARS = 600
# Skills index per turn: full lines for skills matching the request, names for the rest
SKILL_INDEX_FULL_MAX = 8  # full index lines per turn (best matches)
SKILL_INDEX_NAMES_MAX_CHARS = 3000  # names list past this: first names per category + count
# Llama.cpp /slots answer reuse
MODEL_SLOTS_PROBE_CACHE_SECONDS = 10
# per-model generation settings: field -> (lowest, highest, whole number); empty = server's own
MODEL_SAMPLING_RANGES = {
    "temperature": (0.0, 2.0, False), "top_p": (0.0, 1.0, False), "top_k": (0, 1000, True), "min_p": (0.0, 1.0, False),
    "presence_penalty": (-2.0, 2.0, False), "frequency_penalty": (-2.0, 2.0, False),
    "repetition_penalty": (0.1, 2.0, False),
}
MODEL_SAMPLING_TEXT = {  # field: (label, help)
    "temperature": ("Temperature", "higher varies more, lower is steadier"),
    "top_p": ("Top P", "picks only from the likeliest words that add up to this share"),
    "top_k": ("Top K", "picks only from this many likeliest words; 0 = no limit on most servers"),
    "min_p": ("Min P", "leaves out words less likely than this share of the likeliest one"),
    "presence_penalty": ("Presence penalty", "above 0 steers away from words already used"),
    "frequency_penalty": ("Frequency penalty", "above 0 steers away from words used often"),
    "repetition_penalty": ("Repetition penalty", "above 1 repeats less; 1 = off"),
}
NINFER_TOP_K_MAX = 20
MODEL_SLOTS_MAX = 64  # per-model parallel slots override (the Models window, model tab)
# Host status probe timings (src/models/hosts.py)
MODEL_HOST_PROBE_TIMEOUT_SECONDS = 2.5
MODEL_HOST_STATUS_TTL_SECONDS = 10
MODEL_HOST_STATUS_IDLE_TTL_SECONDS = 30  # idle host (no lane busy, no request here for a while): poll slower
MODEL_HOST_STATUS_IDLE_AFTER_SECONDS = 120
MODEL_HOST_RUNTIME_TTL_SECONDS = 600
MODEL_HOST_ACTION_TIMEOUT_SECONDS = 180
MODEL_HOST_MAINTENANCE_SECONDS = 60
MODEL_HOST_IDLE_UNLOAD_MAX_MINUTES = 1440
# Unset role = the model loaded on the primary host (src/models/role_resolve.py)
ROLE_LOADED_ROLES = ("main", "utility", "lookout", "reviewer", "task", "vision", "research")
# loaded-model states, best first: loaded > asleep > swap in progress > nothing loaded (startup model)
ROLE_LOADED_STATES = ("loaded", "sleeping", "loading", "startup")
# what a role needs from the loaded model; a loaded model lacking it is skipped
ROLE_NEEDS = {"main": ("tools",), "task": ("tools",), "lookout": ("tools",),
              "vision": ("vision",), "research": ("long_context",)}
ROLE_LONG_CONTEXT_MIN_TOKENS = 32768  # "long context": a known window below this is skipped
ROLE_LOADED_MAX_AGE_SECONDS = 300  # older host status = loaded model unknown (re-read asked)
# Manual context cap (0 = probe), wake wait cap
MODEL_HOST_MAX_CONTEXT = 10_000_000
MODEL_HOST_WAKE_MAX_SECONDS = 1800
MODEL_SLOTS_RETRY_SECONDS = 10
# NInfer profile control
MODEL_HOST_CONTROL_BASE = "/control"
MODEL_HOST_PROFILE_PATH = "/profile"
MODEL_HOST_PROFILE_FIT_PATH = "/fit"
# runtime state without starting it; save sessions + stop (idle unload)
MODEL_HOST_RUNTIME_STATUS_PATH = "/status"
MODEL_HOST_RUNTIME_STOP_PATH = "/stop"
# reset-failed + start after a failed start (start limit); runtime phases the control status reports
MODEL_HOST_RUNTIME_START_PATH = "/start"
MODEL_HOST_RUNTIME_PHASES = ("stopped", "starting", "restoring", "ready", "stopping", "failed", "unknown")
MODEL_HOST_CONTROL_TIMEOUT_SECONDS = 5.0
MODEL_HOST_PROFILE_FIT_TIMEOUT_SECONDS = 330.0
# runtime residency (/control/status `residency`; null = no suspend or not active) -> words
MODEL_HOST_RESIDENCY_LABELS = {"resident": "awake", "suspended": "asleep", "stopped": "stopped"}
MODEL_HOST_RUNTIME_SLEEP_PATH = "/sleep"  # POST: suspend the model now (Sleep now)
# contract profile keys by type; others dropped.
MODEL_HOST_PROFILE_INT_KEYS = ("max_context", "concurrency", "vision_max_tokens", "device_state_slots",
                               "prefill_chunk", "draft_tokens", "default_max_tokens", "thinking_budget",
                               "max_private_continuations", "max_shared_prefixes", "host_kv_mib",
                               "host_state_slots", "kv_capacity", "kv_headroom_mib", "host_cache_mib",
                               "device_snapshot_slots", "sleep_idle_seconds", "unload_idle_seconds",
                               "idle_stop_minutes", "models_max", "cuda_graph_allowance_mib",
                               "prefill_split_workspace_mib", "expert_cache_mib", "expert_cache_start_margin_mib",
                               "expert_cache_warm_margin_mib", "expert_miss_staging_mib", "ngram_ram_mib",
                               "host_ram_reserve_mib", "expert_span_share", "expert_group_share",
                               "expert_group_tokens", "expert_device_span_reserve_mib", "head_gather_mib",
                               "host_cache_pin_reserve_mib")
MODEL_HOST_PROFILE_BOOL_KEYS = ("vision", "prefill_cublas", "adaptive_mtp", "rope_yarn", "gdn_state_fp16",
                                "prefix_cache_persist", "structured_output", "embedding_q4", "lm_head_q6",
                                "lm_head_draft", "fast_prefill_kernel", "kv_lease_growth",
                                "sampled_mtp_drafts", "dflash2_drafter_q4")
# startup_model: which model a start loads, "last_used" or a catalogue key (a pin)
MODEL_HOST_PROFILE_STR_KEYS = ("model", "kv_dtype", "vision_residency", "spec", "cache_mode", "startup_model",
                               "embedding_residency", "gdn_value_tile", "cuda_sync", "engine_arch",
                               "expert_residency", "ngram_residency", "kv_resident", "expert_profile",
                               "expert_prefill_buffers")
MODEL_HOST_PROFILE_WORD = r"[A-Za-z0-9][A-Za-z0-9._:/+_-]{0,63}"
# ranges when the view sends no `checks` (key -> (min, max, step[, zero ok])); max_context max = native
MODEL_HOST_PROFILE_LIMITS = {
    "max_context": (4096, 0, 64), "concurrency": (1, 8, 1), "vision_max_tokens": (1024, 16384, 1024),
    "device_state_slots": (0, 16, 1), "prefill_chunk": (128, 8192, 128), "draft_tokens": (1, 15, 1),
    "default_max_tokens": (256, 262144, 1, True), "thinking_budget": (0, 262144, 1),
    "max_private_continuations": (1, 256, 1), "max_shared_prefixes": (0, 256, 1),
    "host_kv_mib": (0, 65536, 256), "host_state_slots": (0, 128, 1),
    "kv_capacity": (4096, 4194304, 64, True), "kv_headroom_mib": (0, 16384, 256),
    "host_cache_mib": (0, 131072, 256), "device_snapshot_slots": (0, 64, 1),
    "sleep_idle_seconds": (30, 86400, 1, True), "unload_idle_seconds": (60, 86400, 1, True),
    "idle_stop_minutes": (1, 1440, 1), "models_max": (1, 4, 1), "cuda_graph_allowance_mib": (16, 8192, 16, True),
    "prefill_split_workspace_mib": (16, 1024, 16, True),
    "expert_cache_mib": (1024, 65536, 512, True),  # Routed experts in host RAM, 0 = on the GPU
    # Engine patch P13, the expert cache's margins (upstream 1536 / 384 / 128 MiB)
    "expert_cache_start_margin_mib": (0, 65536, 64), "expert_cache_warm_margin_mib": (0, 65536, 64),
    "expert_miss_staging_mib": (0, 4096, 32),
    "ngram_ram_mib": (256, 65536, 256),  # ngram_residency ram-hot RAM (--ngram-ram-mib)
    "host_ram_reserve_mib": (0, 65536, 256),  # Host RAM the control's checks leave free
    # Engine patch P13, the family's other fixed sizes (0 = the engine's own where zero is allowed)
    "expert_span_share": (1, 4096, 1), "expert_group_share": (1, 4096, 1), "expert_group_tokens": (256, 1048576, 256),
    "expert_device_span_reserve_mib": (64, 65536, 64, True), "head_gather_mib": (1, 4096, 1),
    "host_cache_pin_reserve_mib": (1, 65536, 1, True),
}
# family ranges the control's `checks` leave wide (family -> key -> (min, max, step)): Inkling 2 sizes its own
# chunk workspaces
MODEL_HOST_FAMILY_LIMITS = {"inkling2": {"prefill_chunk": (512, 4096, 128)}}
MODEL_HOST_ROUTER_KEYS = ("sleep_idle_seconds", "unload_idle_seconds", "idle_stop_minutes", "models_max",
                          "cuda_sync", "engine_arch", "host_ram_reserve_mib")
MODEL_HOST_MODEL_STATES = ("unloaded", "loading", "loaded", "sleeping", "unloading")
MODEL_HOST_MODEL_ACTIONS = ("load", "unload", "sleep")
MODEL_HOST_MODEL_PATH = "/model"  # POST {"model", "action"}: preload / unload / sleep one model
# POST {model?}: fit records of one model (none: all) moved aside, the room estimator relearns; answers
# {forgotten, batch}
MODEL_HOST_HISTORY_FORGET_PATH = "/history/forget"
MODEL_HOST_HISTORY_RESTORE_PATH = "/history/restore"  # POST {batch}: that forget undone
MODEL_HOST_PROFILE_ENUMS = {  # when the view sends no `checks`
    "vision_residency": ("auto", "resident", "overlay", "cpu"), "spec": ("auto", "none", "mtp", "dflash2", "dspark"),
    "cache_mode": ("hybrid", "catalog", "own"), "embedding_residency": ("device", "host"),
    "gdn_value_tile": ("auto", "occupancy", "64", "32", "16", "8"),
    "cuda_sync": ("default", "auto", "spin", "blocking", "yield"), "engine_arch": ("build", "86", "89"),
    # Qwen4 / Flash-Next: experts, n-gram rows, GPU-resident KV positions per sequence
    "expert_residency": ("device", "host", "disk"), "ngram_residency": ("disk", "ram", "ram-hot"),
    "kv_resident": ("auto", "all", "16384", "32768", "65536", "131072"),
    # Recorded expert routing counts (off / record this run / use the recording)
    "expert_profile": ("off", "record", "use"),
    # GGUF host experts' prefill buffers (auto = the engine's: 2 with the automatic cache, else 1)
    "expert_prefill_buffers": ("auto", "1", "2"),
}
MODEL_HOST_PROFILE_HISTORY_MAX = 50
# NInfer reasoning efforts by engine family (the template's own levels; the control view's row
# `reasoning_levels` wins, and a per-model ladder wins over a host-wide one). Qwen3.8 takes low / medium /
# xhigh (high maps to xhigh); Qwen4 low / high / xhigh with high its default, so high goes as high
NINFER_REASONING_LEVELS = ("low", "medium", "xhigh")
NINFER_FAMILY_REASONING_LEVELS = {"qwen35": ("low", "medium", "xhigh"), "qwen4_exp": ("low", "high", "xhigh")}
# Levels a family's template renders as another of its levels (Outis level -> the level sent); the template's
# own rule wins over "highest at or below": Qwen4 renders medium as high and minimal as low
NINFER_FAMILY_REASONING_LEVEL_MAP = {"qwen4_exp": {"medium": "high", "minimal": "low"}}
MODEL_HOST_PROFILE_VIEW_REFRESH_SECONDS = 300.0  # profile view (kv_tokens, per-model settings) re-read for runtime use
MODEL_HOST_GPU_PROCESSES_MAX = 8  # GPU users kept per memory record
MODEL_HOST_RESERVES_MAX = 32  # Engine memory parts kept per memory record (reserves_mib)
MODEL_HOST_PROFILE_MODELS_MAX = 32  # catalogue rows kept from the view
# memory record failure kinds (fits null = not a memory failure: shown, never auto-fit)
MODEL_HOST_START_FAILURES = ("memory", "options", "startup")
# Profile estimate from the last start's measured KV pool (src/models/profile_estimate.py)
PROFILE_HOST_STATE_IMAGE_MIB = 147  # catalog host state image when no start reported its size
PROFILE_HOST_RAM_WARN_SHARE = 0.5  # pinned host RAM over this share of total: warn
# keys that change the VRAM plan besides max_context (a change = Test fit measures it)
PROFILE_POOL_KEYS = ("model", "concurrency", "vision", "vision_max_tokens", "vision_residency", "kv_dtype",
                     "kv_capacity", "kv_headroom_mib", "prefill_chunk", "prefill_cublas", "spec", "draft_tokens",
                     "rope_yarn", "gdn_state_fp16", "cache_mode", "device_snapshot_slots", "device_state_slots",
                     "embedding_q4", "lm_head_q6", "lm_head_draft", "cuda_graph_allowance_mib",
                     "embedding_residency", "prefill_split_workspace_mib", "dflash2_drafter_q4",
                     "expert_cache_mib", "expert_residency", "kv_resident", "expert_cache_start_margin_mib",
                     "expert_cache_warm_margin_mib", "expert_miss_staging_mib")
PROFILE_EMBEDDING_HOST_MIB = 1290  # pinned RAM of a host token table (control: EMBEDDING_HOST_MIB)
PROFILE_NGRAM_HOT_MIB = 4096  # ngram_residency ram-hot: the engine's default --ngram-ram-mib
PROFILE_HOST_RAM_RESERVE_MIB = 4096  # host RAM kept free for the system (control: host_ram_reserve_mib)
# presets: Long context lanes; vision preset tokens
PROFILE_PRESET_LONG_LANES = 3
PROFILE_PRESET_VISION_TOKENS = 6144
# Edited values stay per model.
PROFILE_FAMILY_PRESETS = {
    "inkling2": (
        ("normal", {"concurrency": 3, "vision": False, "spec": "dflash2", "draft_tokens": 7, "kv_dtype": "rk4v4",
                    "prefill_chunk": 1024, "expert_cache_mib": 0, "max_context": 157696}),
        # routed experts in host RAM (8 GiB GPU cache): the native 1M at one lane, 0.8x decode at 150k
        ("long", {"concurrency": 1, "vision": False, "spec": "dflash2", "draft_tokens": 7, "kv_dtype": "rk4v4",
                  "prefill_chunk": 1024, "expert_cache_mib": 8192, "max_context": 1048576}),
    ),
    # Qwen4-35B-A3B, experts in pinned host RAM (automatic GPU cache), KV past 32k streamed from pinned RAM,
    # Qwen4 planned alone (the others unload on a swap). Everyday, 3 x 512k: GPU expert cache about 10,960 MiB
    # (12,280 at 3 x 262k: 11% less; the decode target is within 15% of 3 x 262k, the search's --speed-drop),
    # indexer keys 2,112, KV staging 529, warm-up margin 768 for a growing desktop; the whole n-gram table in
    # RAM (the published table has no hot-row profile, so ram-hot cannot start; ab s-qwen4: ram +3.7%
    # decode@32k); pinned RAM about 49,840 (experts 17,000, streamed KV 17,460, n-gram table 10,987, host
    # cache 4,096, table 300). Long, 2 x the native 1M: expert cache about 11,720, indexer keys 2,816, KV
    # staging 1,058, knife-edge margins (start 1,024, warm 256, staging 128); pinned RAM 42,630 (streamed KV
    # 23,280, experts 17,000, host cache 2,048, table 300), n-gram rows from disk so RAM stays for the KV.
    # Vision stays resident where it is on (the overlay is not a Qwen4 option). Every preset of a family names
    # the same keys (Everyday the engine defaults where Long sets its own), so switching presets leaves
    # nothing behind.
    "qwen4_exp": (
        ("normal", {"concurrency": 3, "vision": True, "vision_residency": "resident", "spec": "mtp",
                    "draft_tokens": 3, "kv_dtype": "int8", "expert_residency": "host", "expert_cache_mib": 0,
                    "kv_resident": "auto", "host_cache_mib": 4096, "expert_cache_start_margin_mib": 1536,
                    "expert_cache_warm_margin_mib": 768, "expert_miss_staging_mib": 128, "ngram_residency": "ram",
                    "max_context": 524288}),
        ("long", {"concurrency": 2, "vision": False, "vision_residency": "resident", "spec": "mtp",
                  "draft_tokens": 3, "kv_dtype": "int8", "expert_residency": "host", "expert_cache_mib": 0,
                  "kv_resident": "auto", "host_cache_mib": 2048, "expert_cache_start_margin_mib": 1024,
                  "expert_cache_warm_margin_mib": 256, "expert_miss_staging_mib": 128, "ngram_residency": "disk",
                  "max_context": 1048576}),
    ),
    "qwen35": (
        ("normal", {"concurrency": 2, "vision": False, "spec": "mtp", "draft_tokens": 3, "kv_dtype": "rk4v4-e8",
                    "max_context": 262144}),
        # one lane: the whole pool for one request (its native window either way)
        ("long", {"concurrency": 1, "vision": False, "spec": "mtp", "draft_tokens": 3, "kv_dtype": "rk4v4-e8",
                  "max_context": 262144}),
    ),
}
PROFILE_CONTEXT_STEP = 1024  # context rounding
# Room estimator (src/models/room_estimate.py): GPU plan of an NInfer-all start, part by part. Figures from
# the NInfer-all docs (config-calculator.html, performance.md, cli.md, family pages); header sizes and the
# model's last measured start win over them.
ROOM_MARGIN_MAX_MIB = 16384  # host option room_margin_mib: largest safety margin (-1 = automatic)
ROOM_GPU_RESERVE_MIB = 2048  # CUDA context + driver + other GPU users (no start measured it)
# The engine's expert cache margins when the profile sets none (P13 options; upstream figures)
ROOM_EXPERT_MARGINS_MIB = {"expert_cache_start_margin_mib": 1536, "expert_cache_warm_margin_mib": 384,
                           "expert_miss_staging_mib": 128}
ROOM_KV_PAGE_TOKENS = 64  # paged KV: capacity in whole pages
ROOM_GRAPH_LANE_GROWTH = 0.25  # CUDA graph allowance growth per extra lane
ROOM_WORKSPACE_MIB_PER_CHUNK_TOKEN = 0.13  # workspace slope by prefill chunk (229 -> 628 MiB, 1024 -> 4096)
ROOM_WORKSPACE_BASE_CHUNK = 1024  # chunk the family workspace figures are for
ROOM_VISION_WORKSPACE_KIB_PER_TOKEN = 48  # resident vision encode workspace per merged token
ROOM_VISION_CPU_HOST_FACTOR = 2  # vision on CPU: tower decoded wider in host RAM
ROOM_DFLASH2_SHORT_CONTEXT = 8192  # DFlash2 graph allowance step
ROOM_GDN_FP16_FACTOR = 0.51  # gdn_state_fp16: state image 147 -> 75 MiB
ROOM_SPLIT_WORKSPACE_DEFAULT_MIB = 64  # prefill_split_workspace_mib 0 = the engine's 64 MiB (in workspace)
# learning from every measured start of a model (src/models/room_learn.py)
ROOM_OBSERVATIONS_MAX = 60  # measured records kept per model (control: HISTORY_PER_MODEL)
ROOM_EXACT_TOLERANCE_MIB = 1.0  # residual within MiB rounding: the solve is exact
ROOM_EXACT_TOLERANCE_KV_BYTES = 64.0  # KV bytes per token: rounding of the MiB pool figure
ROOM_BUILD_SPLIT_MIB = 16.0  # a build offset must remove more residual than this to split a part
# The engine's capacity refusal as data (memory record required_bytes / headroom_bytes / available_bytes;
# src/models/room_learn.py runtime fit, src/models/autofit.py deficit plan)
ROOM_DEFAULT_SNAPSHOT_EXTRA = 2  # hybrid: default GPU snapshot slots = lanes + this
ROOM_DEFAULT_HEADROOM_MIB = 1024  # engine default of --kv-headroom-mib (profile sets none)
ROOM_REFUSAL_ALTERNATIVES = (  # changes auto-fit names (never applies) when context alone cannot fit
    ({"spec": "mtp", "draft_tokens": 3}, "spec mtp"), ({"spec": "none"}, "spec none"),
    ({"concurrency": 1}, "1 concurrent request"), ({"kv_dtype": "rk2v4-e8"}, "KV type rk2v4-e8"),
    ({"gdn_state_fp16": True}, "half-size state (gdn_state_fp16)"), ({"kv_headroom_mib": 256}, "KV headroom 256 MiB"),
)
# settings that decide the GPU plan: equal on all = the same config (its measured parts reused)
ROOM_CONFIG_KEYS = ("concurrency", "vision", "vision_max_tokens", "vision_residency", "kv_dtype", "kv_capacity",
                    "kv_headroom_mib", "prefill_chunk", "spec", "draft_tokens", "rope_yarn", "gdn_state_fp16",
                    "cache_mode", "device_snapshot_slots", "device_state_slots", "max_context", "embedding_q4",
                    "lm_head_q6", "lm_head_draft", "fast_prefill_kernel", "cuda_graph_allowance_mib",
                    "embedding_residency", "prefill_split_workspace_mib", "dflash2_drafter_q4",
                    "expert_cache_mib", "expert_residency", "kv_resident", "expert_cache_start_margin_mib",
                    "expert_cache_warm_margin_mib", "expert_miss_staging_mib", "structured_output",
                    "expert_span_share", "expert_group_share", "expert_group_tokens",
                    "expert_device_span_reserve_mib", "head_gather_mib")
# kv_lease_growth, gdn_value_tile, cuda_sync, sampled_mtp_drafts (~80 KiB MTP buffers), ngram_residency (host
# RAM only): no VRAM change worth a config key
ROOM_DRAFTERS = ("mtp", "dflash2", "dspark")
ROOM_AUTO_DRAFTERS = ("dspark", "mtp")  # spec "auto": the artifact's drafter, first present
# Qwen3.5 core: KV bytes per token per (full-attention layer x KV head of 256 dims); Qwen3.8-27B = 64 units
ROOM_QWEN35_KV_UNIT_BYTES = {"bf16": 1024, "fp16": 1024, "bf16p": 784, "int8": 528, "fp8": 516, "rk8v4": 408,
                             "k8v4": 402, "nvfp4": 288, "rk4v4": 280, "rk4v4-e8": 280, "rk2v4-e8": 216}
ROOM_FAMILIES = {
    # pool: one shared KV pool (kv_capacity, auto = free VRAM less headroom); else each lane holds its window
    "qwen35": {"pool": True, "kv_units": 64, "mtp_kv_ratio": 1.0625, "seq_bytes_per_token": 0.0625,
               "state_mib": 147, "lane_fixed_mib": 40, "spec_lane_mib": {"mtp": 9, "dflash2": 107},
               "workspace_mib": 187, "graph_mib": {"none": 12, "mtp": 141, "dflash2": 384},
               "graph_short_mib": {"dflash2": 288}, "snapshots": True,
               "weights_mib": {"text": 16302, "vision": 604, "mtp": 430, "dflash2": 2120},
               "weight_options_mib": {"embedding_q4": -644, "lm_head_q6": -341, "draft_head": 340,
                                      "embedding_host": -1290, "dflash2_drafter_q4": -877}},
    # Each lane's text KV figure holds a fixed 418 MiB ring plus 8,960 B per token (kv_has_ring); DSpark's F16
    # caches add per token on top
    "inkling2": {"pool": False, "kv_has_ring": True,
                 "kv_bytes": {"bf16": 32190, "fp16": 32190, "mxfp8": 16770, "int8": 16770, "rk8v4": 12890,
                              "rk4v4": 8960,
                              "fp8": 16640, "k8v4": 12902, "nvfp4": 9216, "rk4v4-e8": 8960, "rk2v4-e8": 6912,
                              "sk4v4": 9114, "sk4v2": 7066, "sk2v2": 5018},
                 # DFlash2: no per-token cache; ~110 MiB a lane outside the KV figure, 606 MiB of weights
                 "drafter_kv_bytes": {"dspark": 4700}, "spec_ring_mib": {"dflash2": 110},
                 # headroom: free VRAM the engine still wants at its largest fit (between 339 and 556 MiB)
                 "ring_mib": 418, "headroom_mib": 448, "workspace_mib": 705, "graph_mib": {"none": 0, "dspark": 0, "dflash2": 0},
                 "weights_mib": {"text": 14997, "vision": 600, "dspark": 476, "dflash2": 606},
                 # host_experts (expert_cache_mib > 0): routed experts leave the GPU, 1143 MiB of weights
                 # stay; their transfer buffers (+1337 MiB) land in the workspace; the cache is its own part
                 "weight_options_mib": {"embedding_host": -469, "host_experts": -13385},
                 "workspace_options_mib": {"host_experts": 1337}},
    "gemma4": {"pool": False, "kv_bytes": {"bf16": 10240, "fp16": 10240, "int8": 5280, "fp8": 5160, "rk8v4": 5280,
                                           "k8v4": 5160, "nvfp4": 2880, "rk4v4": 2880, "rk4v4-e8": 2880,
                                           "rk2v4-e8": 2880},
               # sliding rings per lane (plain, --spec mtp), twice with the context cache
               "ring_mib": {"bf16": (200, 250), "fp16": (200, 250), "int8": (103, 129), "fp8": (101, 126),
                            "rk8v4": (80, 100), "k8v4": (79, 98), "nvfp4": (56, 70), "rk4v4": (55, 68),
                            "rk4v4-e8": (55, 68), "rk2v4-e8": (42, 53)},
               "shared_bytes_per_token": {"bf16": 2560, "fp16": 2560, "*": 4608}, "shared_fixed_mib": 24,
               "workspace_mib": 1126, "graph_mib": {"none": 12, "mtp": 86},
               "weights_mib": {"text": 13722, "vision": 600, "mtp": 256}},
    "flint": {"pool": False, "kv_bytes": {"bf16": 28672, "fp16": 28672, "int8": 14746, "rk8v4": 11469, "rk4v4": 7885},
              "ring_mib": 53, "shared_bytes_per_token": {"*": 2048}, "workspace_mib": 717,
              "graph_mib": {"none": 12}, "weights_mib": {"text": 23962}},
    "qwen4_exp": {"pool": False, "kv_stream": True, "kv_resident_auto": 32768,
                  "kv_bytes": {"bf16": 21760, "fp16": 21760, "bf16p": 16981, "int8": 11861, "fp8": 11605,
                               "rk8v4": 9472, "k8v4": 9301, "nvfp4": 7083, "rk4v4": 6912, "rk4v4-e8": 6912,
                               "rk2v4-e8": 5632},
                  "kv_layers": 10, "pooled_bytes_per_layer": 128, "kv_staging": True,
                  "ring_mib": 74, "lane_snapshot_mib": 74, "lane_hold_mib": 74, "expert_margins": True,
                  "workspace_mib": 2260, "graph_mib": {"none": 12, "mtp": 150, "dflash2": 300},
                  "weights_mib": {"text": 19160, "vision": 860, "mtp": 600, "dflash2": 512},
                  "weight_options_mib": {"embedding_host": -300, "host_experts": -17000},
                  "host_experts_mib": 17000, "embedding_host_mib": 300},
}
# per-image vision token cap (host option vision_max_tokens, 0 = unknown)
MODEL_HOST_VISION_MAX_TOKENS = 1_000_000
# wake-proxy switch wait; host wake_timeout_seconds wins
MODEL_HOST_CONTROL_WAKE_SECONDS = 300.0
MODEL_HOST_CONTROL_MAX_PORT = 65535
# Output cap "Auto" per time-ledger purpose (src/models/output_cap.py); local hosts reserve prompt + cap in
# the KV pool. Sizes from 72 h of real replies (p99 + headroom).
LOCAL_OUTPUT_CAP_AGENT = 49152  # agent rounds (main_turn / tool_round, other run kinds)
# agent purposes: Auto = LOCAL_OUTPUT_CAP_AGENT; per-model "No cap" applies to these only
LOCAL_OUTPUT_CAP_AGENT_PURPOSES = frozenset({
    "main_turn", "tool_round", "agent_repair", "chat_plain", "chat", "automation",
    "helper", "teacher", "skill", "bg_followup",
})
LOCAL_OUTPUT_CAP_BY_PURPOSE = {
    **{p: LOCAL_OUTPUT_CAP_AGENT for p in LOCAL_OUTPUT_CAP_AGENT_PURPOSES},
    "reviewer": 4096, "goal_check": 6144, "compaction": 12288, "lookout": 6144,
}
LOCAL_OUTPUT_CAP_OTHER = 8192  # every other side call
# Auto table shown on the Models window (src/models/output_cap.py auto_table): label, purposes
LOCAL_OUTPUT_CAP_GROUPS = (
    ("Agent rounds", ("main_turn",)), ("Compaction", ("compaction",)), ("Goal check", ("goal_check",)),
    ("Lookout", ("lookout",)), ("Tool review", ("reviewer",)),
)
LOCAL_OUTPUT_CAP_OTHER_LABEL = "Other side jobs"
MODEL_OUTPUT_CAP_MAX = 1_000_000  # per-model "Max output tokens" upper bound
MODEL_OUTPUT_CAP_NONE = "none"  # per-model "No cap" (stored in host option output_caps)
# Fitted budget below floor not sent; tiny caps cut agents mid-thought
LOCAL_MAX_TOKENS_FLOOR = 1024
# Replies cut by the output cap continue next round (agent loop), at most this often
AGENT_LENGTH_CONTINUATIONS_MAX = 3
# agent_step stage: the next round goes on in the part that was cut (server, static/js/chat/turnRendering.js,
# Android)
LENGTH_CONTINUE_STAGE = "length_continue"
# reasoning-only rounds (no text, no call) continue, at most this many in a row
AGENT_REASONING_ONLY_CONTINUATIONS_MAX = 3
# KV admission on local NInfer / llama.cpp (src/models/kv_admission.py)
KV_ADMISSION_POLL_SECONDS = 1.0  # re-check while waiting (also woken on every change)
KV_ADMISSION_UNKNOWN_OUTPUT = 8192  # output reserve when no cap is sent (NInfer default)
KV_WARM_GRACE_SECONDS = 20.0  # ended turn's cache still protected (goal / follow-up turn)
KV_ADMISSION_GROWTH_TOKENS = 8192  # hot chat's booking: next round's prompt growth (tool result + reply)
KV_LEASE_GROWTH_STEP_TOKENS = 4096  # NInfer kv_lease_growth: output window leased per round (NINFER-PATCHES.md P3)
KV_ADMISSION_SAFETY_FRACTION = 0.05  # pool share kept free: server lane overhead, token estimate error
KV_ADMISSION_MAX_WAIT_DEFAULT = 300  # host option cache_wait_max_seconds (the Models window, Server tab)
KV_ADMISSION_MAX_WAIT_MIN = 10
KV_ADMISSION_MAX_WAIT_MAX = 3600
MODEL_HOST_KV_POOL_MAX = 10_000_000  # host option kv_pool_tokens upper bound
# Background work never swaps a router host's model (src/models/swap_defer.py)
SWAP_DEFER_MAX_SECONDS = 1800  # wait for the named model to load, then the work is skipped
SWAP_DEFER_POLL_SECONDS = 5.0  # re-read the host's cached status while waiting
# NInfer-all reserved tool for an unreadable call; its arguments go back as the result
NINFER_MALFORMED_TOOL = "malformed_tool_call"
NINFER_MALFORMED_RETRIES_MAX = 3  # rounds of only broken calls in a turn before they are dropped
# NInfer-all router: a request for a model not loaded gets no byte while the router makes room (waits up to
# 600 s for the other model's requests) and loads it: first-byte / read wait for it
NINFER_MODEL_LOAD_WAIT_SECONDS = 900
# per-request NInfer thinking_budget from the output cap: thinking closes in time to answer
NINFER_THINKING_ANSWER_SHARE = 0.25  # of max_tokens kept for the answer / tool call
NINFER_THINKING_ANSWER_MIN = 2048  # at least this many tokens kept; smaller caps send no budget
# NInfer in-band stream errors -> HTTP statuses
NINFER_ERROR_CODE_STATUS = {
    "server_overloaded": 429,
    "request_queue_timeout": 503,
    "service_unavailable": 503,
    "internal_error": 500,
    "context_length_exceeded": 400,
    "client_disconnected": 499,
    "request_cancelled": 499,
    "model_not_found": 404,  # router: unknown model id
    "model_load_failed": 503,  # router: load / wake failed or no room in time (not retried)
    "model_not_loaded": 503,
    "model_loading": 503,  # startup model warming (Retry-After: 2)
}
NINFER_NO_RETRY_CODES = ("model_load_failed", "model_not_found")
# Research stops on no progress only (0 = never)
RESEARCH_STALL_TIMEOUT_SECONDS = 600
RESEARCH_STALL_TIMEOUT_MIN = 60
RESEARCH_STALL_CHECK_SECONDS = 5  # watchdog poll
# finished-run save attempts before error
RESEARCH_PERSIST_ATTEMPTS = 2
# Chat research run statuses; stopped = partial report kept
RESEARCH_STATUS_STOPPED = "stopped"
RESEARCH_READABLE_STATUSES = ("done", RESEARCH_STATUS_STOPPED)  # report to open / consume
RESEARCH_FINAL_STATUSES = ("done", RESEARCH_STATUS_STOPPED, "error", "cancelled")
# Research project wording (web projectApi.js / projectHub.js, app spec)
RESEARCH_STATUS_LABELS = {
    "draft": "Draft", "awaiting_answers": "Needs answers", "running": "Researching", "writing": "Writing",
    "done": "Done", "error": "Failed", "cancelled": "Cancelled",
}
RESEARCH_PHASE_LABELS = {
    "questions": "Questions", "scan": "First scan", "questions2": "Follow-up questions", "review": "Review",
    "rounds": "Research rounds", "consolidate": "Consolidate", "outline": "Outline", "write": "Write",
    "check": "Check", "render": "Render", "proposals": "Proposals", "done": "Done",
}
RESEARCH_HUB_FILTERS = (
    ("all", "All"), ("pinned", "Saved"), ("awaiting_answers", "Needs answers"), ("live", "Running"),
    ("done", "Done"), ("archived", "Archived"),
)
# Background tool jobs (src/sandbox/background_tool_jobs.py)
BACKGROUND_JOB_MAX_FAILURES = 3  # failed deliveries before failed
BACKGROUND_JOB_MAX_RUNNING_S = 6 * 3600  # longer = stalled
BACKGROUND_JOB_ERROR_CHARS = 300  # shown in chat
BACKGROUND_JOB_POLL_SECONDS = 2.0  # delivery pass while a job is running / ready
BACKGROUND_JOB_IDLE_POLL_SECONDS = 300.0  # backstop pass with none open (register / complete wake it)
BG_MONITOR_IDLE_POLL_SECONDS = 300.0  # bg-job monitor backstop with no job running (launch wakes it)
AUTOMATION_RUN_HISTORY_LIMIT = 200
# Delete finished runs older than N days (automation_run_keep_days; 0 = count only)
AUTOMATION_RUN_KEEP_DAYS = 0
AUTOMATION_MCP_WAKE_TIMEOUT_SECONDS = 15
# Automation idle watchdog; in-flight tool raises limit
AUTOMATION_IDLE_TIMEOUT_SECONDS = 600
AUTOMATION_RUN_HARD_CAP_SECONDS = 3600
AUTOMATION_RUN_HARD_CAP_MAX_SECONDS = 21600
AUTOMATION_TOOL_INFLIGHT_MAX_SECONDS = 1800
AUTOMATION_WATCHDOG_POLL_SECONDS = 5.0
# Failure alerts grouped, repeats muted; one recovery note
AUTOMATION_ALERT_REPEAT_HOURS = 24
AUTOMATION_INCIDENTS_FILE = os.path.join(DATA_DIR, "automation_incidents.json")
# Failure alert only after N failed runs in a row (Automation.alert_after_failures; Kind values above 1 hold
# only for automations that run at least every AUTOMATION_ALERT_FREQUENT_MINUTES: a rarer one (daily backup)
# alerts at once, else the alert would wait days
AUTOMATION_ALERT_AFTER_DEFAULTS = {"agent": 1, "action": 2, "watch": 3, "infra": 3}
AUTOMATION_ALERT_FREQUENT_MINUTES = 60
AUTOMATION_ALERT_AFTER_MAX = 20
# Dependency not reached (model host, MCP server, mail server, TickTick) = skipped run; alert only once it
# stays unreached this long (or no attempt is left inside it)
AUTOMATION_UNREACHABLE_GRACE_MINUTES = 60
# Infra built-ins: summaries out of chat; no feed / Needs-you / push for ok runs, one failure notice per
# streak, silent recovery; Activity keeps every run
AUTOMATION_INFRA_ACTIONS = frozenset({
    "email_assistant", "housekeeping", "learn_sender_signatures", "consolidate_memory",
    "test_skills", "audit_skills", "notebook_file_chats", "notebook_file_email",
    "notebook_file_research", "ticktick_sync", "vault_enrich", "organise_tidy",
    "organise_cards", "organise_harvest", "lookout_system_review", "bulk_tidy", "suggest_automations",
    "data_backup", "system_status", "memory_extract",
    "photo_read", "second_pass",  # Overnight queue passes
    "memory_tidy", "wiki_tidy", "documents_tidy", "entities_tidy", "chats_tidy",  # window Tidy
})
# Recurring automation "overdue" after two missed occurrences + grace
AUTOMATION_OVERDUE_GRACE_MINUTES = 60
# Weekly model-free automations report
AUTOMATION_AUDIT_WINDOW_DAYS = 7
AUTOMATION_AUDIT_QUIET_RUNS = 5
AUTOMATION_AUDIT_DEFAULT_DAY = 0
AUTOMATION_AUDIT_DEFAULT_TIME = "08:00"
AUTOMATION_AUDIT_FILE = os.path.join(DATA_DIR, "automation_audit.json")
# Monitor modes; "output"/"diff" deliver without model call
AUTOMATION_MONITOR_MODES = ("model", "output", "diff")
# Chain hop limit; per-run start/create caps
AUTOMATION_CHAIN_MAX_HOPS = 10
# Appended when last round hit output limit
AUTOMATION_ANSWER_CUT_MARKER = "\n\n[Cut off here: the model reached its output limit before the answer was finished.]"
AUTOMATION_AGENT_RUN_NOW_MAX_PER_RUN = 3
# Fallback answer / tool failure text kept per result; longer ends in cut marker
AUTOMATION_FALLBACK_TOOL_CHARS = 4000
AUTOMATION_TOOL_FAILURE_CHARS = 2000
AUTOMATION_TEXT_CUT_MARKER = " … [cut]"
# automation-run-only tools; refusal elsewhere says so
AUTOMATION_RUN_ONLY_TOOLS = frozenset({"set_delivery", "continue_later"})  # send_user: any context
DELEGATED_TASK_HEAD = "\n\nTask:\n"  # between a sub-agent's working rules and its task
HELPER_ONLY_TOOLS = frozenset({"ask_main"})  # a chat's helper only; no chat, catalog or automation has it
# Tools every run has; pinned run gets family tools + these
AUTOMATION_RUN_TOOLS = frozenset({"set_delivery", "send_user", "continue_later"}) | PLAN_TOOLS
# Tools a turn drops for its own kind (not user/security bans)
TURN_LOCAL_TOOLS = frozenset({"set_delivery", "send_user", "continue_later", "propose_plan", "suggest_persona", "ask_user",
                              "delegate_task", "schedule_wakeup", "update_goal"}) | PLAN_TOOLS  # plan tools: the chat's own plan note
# Restricted mode a helper inherits from its starting turn (label on its row / card)
INHERITED_MODE_PLAN = "plan"
INHERITED_MODE_ASK = "ask"
HELPER_MODE_READ_ONLY = "read_only"  # started while a plan waits for Start
INHERITED_MODE_LABELS = {INHERITED_MODE_PLAN: "Plan", INHERITED_MODE_ASK: "Ask", HELPER_MODE_READ_ONLY: "Read only"}
HELPER_PART_MAX = 20  # paths of a helper's part of the plan's table
AUTOMATION_AGENT_CREATE_MAX_PER_RUN = 5
# Monitor automations: URL check first, model only on change
AUTOMATION_MONITOR_FETCH_TIMEOUT_SECONDS = 15
AUTOMATION_MONITOR_MAX_BYTES = 1_000_000
AUTOMATION_MONITOR_VALUE_MAX_CHARS = 20_000
AUTOMATION_MONITOR_DIFF_MAX_CHARS = 4_000
AUTOMATION_MONITOR_REGEX_MAX_CHARS = 300
# Check limits: deadline, regex timeout, concurrency, rate
AUTOMATION_MONITOR_TOTAL_DEADLINE_SECONDS = 30
AUTOMATION_MONITOR_REGEX_TIMEOUT_SECONDS = 2
AUTOMATION_MONITOR_REGEX_INPUT_MAX_CHARS = 100_000
AUTOMATION_MONITOR_MAX_CONCURRENT = 4
AUTOMATION_MONITOR_TEST_PER_MINUTE = 6
# Concurrent "Check now" scripts per owner
AUTOMATION_SCRIPT_CHECK_NOW_CONCURRENCY = 1
# change-check script (reviewed on save, bound by hash): size, time, langs
AUTOMATION_MONITOR_SCRIPT_MAX_CHARS = 8_000
AUTOMATION_MONITOR_SCRIPT_TIMEOUT_SECONDS = 120
AUTOMATION_MONITOR_SCRIPT_LANGS = ("python", "bash")
# webhook/event follow-up runs per automation per hour
AUTOMATION_FOLLOWUP_MAX_PER_HOUR = 6
# Run modes + held triggers (src/automations/run_modes.py)
AUTOMATION_RUN_MODES = ("single", "queued", "restart")
AUTOMATION_RUN_MODE_DEFAULT = "queued"  # event / webhook; schedule runs always skip an overlap
AUTOMATION_RESTART_WAIT_SECONDS = 30  # stopped run's clean-up before the new one starts
AUTOMATION_DEBOUNCE_MAX_SECONDS = 3600
AUTOMATION_DEBOUNCE_MAX_FACTOR = 10  # a burst never holds a run past first trigger + factor x quiet time
AUTOMATION_BATCH_EVERY_MAX_MINUTES = 7 * 24 * 60
AUTOMATION_BATCH_AT_MAX = 12  # fixed clock times
AUTOMATION_BATCH_MAX_ITEMS = 200  # queued triggers kept while batching (else 20)
AUTOMATION_BATCH_MAX_CHARS = 48_000  # trigger data one batch run sees (else 16000)
AUTOMATION_DROPPED_KEEP_ITEMS = 20  # dropped triggers kept on one "Already running" row
# Versions, lessons, Improve, Compare (src/automations/versions.py, lessons.py, improve.py)
AUTOMATION_VERSIONS_KEEP = 50  # versions kept per automation (oldest dropped)
AUTOMATION_VERSION_SOURCES = {"user": "You", "agent": "Agent", "wizard": "Wizard", "lesson": "Lesson",
                              "improve": "Improve", "rollback": "Roll back", "undo": "Undo", "review": "Review",
                              "system": "Outis", "initial": "Before history"}
AUTOMATION_LESSONS_MAX = 20  # lessons per automation
AUTOMATION_LESSON_MAX_CHARS = 200
AUTOMATION_LESSONS_REJECTED_KEEP = 30  # rejected lessons remembered per automation
AUTOMATION_LESSON_PROPOSALS_PER_DAY = 3  # new lesson proposals per owner per day (ITEM_QUESTIONS_PER_DAY rate)
AUTOMATION_FEEDBACK_COMMENT_MAX_CHARS = 1000
AUTOMATION_FEEDBACK_EDIT_MAX_CHARS = 8000  # the user's edit of a run's output
AUTOMATION_LESSON_OUTPUT_CHARS = 4000  # run output the lesson call sees
AUTOMATION_LESSON_ANSWER_TOKENS = 200
AUTOMATION_IMPROVE_ANSWER_TOKENS = 2000
AUTOMATION_QUALITY_CALL_TIMEOUT_SECONDS = 120
AUTOMATION_COMPARE_JOBS_KEPT = 20  # compare jobs kept in memory
AUTOMATION_COMPARE_START_WAIT_SECONDS = 600  # wait for a busy automation before a compare side starts
# Adjust chat, context gathering, replies to a note (src/automations/adjust.py, gather.py, reply_note.py)
AUTOMATION_ADJUST_RUNS = 5  # recent runs the Adjust chat sees
AUTOMATION_ADJUST_VERSIONS = 5  # recent versions the Adjust chat sees
AUTOMATION_ADJUST_RUN_CHARS = 1500  # one run's output / messages in the Adjust context (cut marked)
AUTOMATION_GATHER_CONTEXT_CHARS = 6000  # related wiki / entities / memories block before a run
AUTOMATION_GATHER_QUERY_CHARS = 1000  # automation name + instructions used as the search query
AUTOMATION_REPLY_NOTE_QUESTION_CHARS = 160  # the question a saved reply answered (first line, cut)
# run-output quality (src/automations/output_quality.py, src/automations/reported.py)
AUTOMATION_OUTPUT_CHECK_TYPES = ("not_empty", "max_words", "max_chars", "min_items", "has_links", "valid_json",
                                 "headings")
AUTOMATION_OUTPUT_CHECKS_MAX = 8  # checks per automation
AUTOMATION_OUTPUT_CHECK_N_MAX = 100_000  # max_words / max_chars / min_items / has_links number
AUTOMATION_OUTPUT_CHECK_HEADINGS_MAX = 12
AUTOMATION_OUTPUT_CHECK_HEADING_CHARS = 80
AUTOMATION_SELF_CHECK_TIMEOUT_SECONDS = 120
AUTOMATION_SELF_CHECK_ANSWER_TOKENS = 300  # verdict JSON (thinking budget added on top)
AUTOMATION_SELF_CHECK_PROMPT_CHARS = 6000  # automation prompt the checker sees
AUTOMATION_SELF_CHECK_DRAFT_CHARS = 16_000  # draft the checker / revision turn sees (cut marked)
AUTOMATION_REPORTED_MAX = 150  # no-repeats memory per automation; oldest dropped
AUTOMATION_REPORTED_PER_MESSAGE = 50  # send_user items per message
AUTOMATION_REPORTED_KEY_CHARS = 300
AUTOMATION_REPORTED_TITLE_CHARS = 80

# Fork tunables, imported by modules named below. deep_research.py: empty extraction keeps bounded page
# excerpt
PAGE_FALLBACK_EVIDENCE_CHARS = 6000
PAGE_FALLBACK_SUMMARY_CHARS = 1200
RAW_EXTRACTION_EVIDENCE_CHARS = 3000
RAW_EXTRACTION_SUMMARY_CHARS = 500
# per-finding evidence + window total (27B with 16k ctx must fit)
SYNTHESIS_EVIDENCE_CHARS = 1500
SYNTHESIS_TOTAL_EVIDENCE_CHARS = 16000
# per-finding floor once total spent
SYNTHESIS_MIN_FINDING_CHARS = 300
# fallback reports return as trusted prior_report: summaries only, no excerpts
FALLBACK_REPORT_SUMMARY_CHARS = 600
FALLBACK_REPORT_MAX_CHARS = 12000
# low-quality check on opening only
RAW_EXTRACTION_QUALITY_PREFIX_CHARS = 200
# shorter excerpt not kept
PAGE_FALLBACK_MIN_CHARS = 120
# interstitial pages max length
PAGE_CHALLENGE_MAX_CHARS = 2500
# strict-JSON query retry
QUERY_RETRY_MAX_TOKENS = 1024
# src/tasks/routes/calendar.py Quick Add budget (reasoning models)
QUICK_PARSE_LLM_TIMEOUT_SECONDS = 120
QUICK_PARSE_MAX_TOKENS = 4096
QUICK_PARSE_REPAIR_TIMEOUT_SECONDS = 90
QUICK_PARSE_REPAIR_MAX_TOKENS = 1024
QUICK_PARSE_REPAIR_PREVIOUS_CHARS = 1500
AUDIT_LLM_TIMEOUT_SECONDS = 300
AUDIT_LLM_MAX_RETRIES = 1
# llm_core retries: doubling backoff + jitter; Retry-After up to cap
LLM_MAX_RETRIES = 3
LLM_RETRY_DELAY_S = 1.0
LLM_RETRY_BACKOFF_CAP_S = 8.0
LLM_RETRY_AFTER_CAP_S = 30.0
# "did you mean" ratio
UNKNOWN_TOOL_SUGGEST_CUTOFF = 0.6
# Approval reviewer may think with room to finish, then one compact <result> block; goal check / plan review
# the same budget. Verdict-only retry budget.
REVIEW_MAX_TOKENS = 4096
REVIEW_THINKING_MODE = None  # None = the route's own thinking; "off" only where a route must not think
JUDGE_MAX_TOKENS = 4096
REVIEW_RETRY_MAX_TOKENS = 4096  # some routes think even when told not to: room to finish
REVIEW_PLAN_CONTEXT_MAX = 2500  # approved-plan block in the reviewer prompt
# Reviewer "correct": false counts only with one of these kinds (would fail, or plainly against the user's
# explicit request); any other false = content / design opinion, call runs
REVIEW_INCORRECT_KINDS = ("fails", "contradicts_request")
# read-only Python probes skip review (src/trust/approvals/py_probe.py): code size cap, sandbox-image packages
# that may be imported besides stdlib (import runs module code)
PY_PROBE_MAX_CHARS = 4000
PY_PROBE_SAFE_PATH_ENV = "PYTHONSAFEPATH"  # exported for probe runs (Python 3.11+: no cwd on sys.path)
PY_PROBE_PACKAGES = frozenset({
    "outis_anim", "numpy", "pandas", "scipy", "matplotlib", "seaborn", "openpyxl", "xlsxwriter", "docx", "pptx",
    "pypdf", "pdfplumber", "PIL", "bs4", "lxml", "html5lib", "yaml", "toml", "dateutil", "tzdata", "tabulate",
    "rich", "chardet", "markdown", "jinja2", "sympy", "networkx", "regex", "tqdm", "pydantic", "manim",
    "zxingcpp",
})
# LM Studio probe reuse
LM_STUDIO_PROBE_CACHE_SECONDS = 600.0
# reasoning-effort support probe (src/models/reasoning_effort.py): TTL, timeout
REASONING_PROBE_TTL_SECONDS = 1800.0
REASONING_PROBE_TIMEOUT_SECONDS = 4.0
# cold-start NInfer probe wait
REASONING_COLD_PROBE_TIMEOUT_SECONDS = 2.0
REASONING_COLD_PROBE_RETRY_SECONDS = 60.0
# host_option_for_url reuse
HOST_OPTION_CACHE_SECONDS = 10.0
# Where vision is configured, for hints
VISION_SETTINGS_HINT = "Settings > Roles > Vision"
# vision_images.py: max image side (0 = original), choices, retry steps
DEFAULT_VISION_MAX_IMAGE_SIDE = 0
VISION_IMAGE_SIDES = (0, 768, 1024, 1280, 1600, 2048)
VISION_RESIZE_STEPS = (1024, 768, 512)
VISION_MAX_DECODE_PIXELS = 100_000_000  # skip decode above
# Qwen3-VL token estimate: ceil(w/32)*ceil(h/32)+2
VISION_TOKEN_PATCH_PX = 32
VISION_TOKEN_OVERHEAD = 2
VISION_TOKEN_FIT_MARGIN = 0.97
# Fitted images kept by size (agents resend every image each round; long animation chats hold hundreds); an
# image that fits costs only its key
VISION_FIT_CACHE_BYTES = 256 * 1024 * 1024
# Image part tokens in estimate_tokens (src/models/context.py): cells from the image header; reserve when
# unknown (remote URL, unreadable); dims remembered per data URL
MULTIMODAL_IMAGE_TOKEN_RESERVE = 1024
VISION_DIMS_CACHE_MAX = 4096

# TickTick integration (src/integrations/ticktick/): task sync + api_call row
TICKTICK_API_BASE = "https://api.ticktick.com/open/v1"
TICKTICK_API_INTEGRATION_ID = "ticktick"  # api_call id; results = trust source "ticktick"
TICKTICK_HTTP_TIMEOUT_SECONDS = 30
TICKTICK_HTTP_RETRIES = 3
TICKTICK_RETRY_BASE_SECONDS = 2.0
# TickTick dates within this of 1970-01-01T00:00Z = its old "no date" value (shifted to the user's zone, e.g.
# 1969-12-31T23:00): read as no date, healed by a push without dates; never sent
TICKTICK_CLEAR_DATE_WINDOW_HOURS = 14  # widest zone offset
# 1970 clear-date heal pushes per remote state (etag), then left
TICKTICK_CLEAR_DATE_HEAL_TRIES = 2
# Task dates outside these years = a typo: refused (change_task), never sent (TickTick push)
TASK_DATE_YEARS = (1900, 2999)
# Push guard: a task TickTick would misfile stays unsynced; sync_error = prefix + reason
TICKTICK_NOT_SENT_PREFIX = "Not sent to TickTick: "
DEFAULT_TICKTICK_SYNC_MINUTES = 2
# all-day reminder fire time (TickTick default)
ALL_DAY_REMINDER_TIME = "09:00"
# completed lookback on first sync
TICKTICK_COMPLETED_LOOKBACK_DAYS = 30
# per-owner pull deadline
TICKTICK_PULL_DEADLINE_SECONDS = 600
# Unchanged pull rewrites prefs (sync stamps) at most this often
TICKTICK_STATE_SAVE_SECONDS = 3600
# List icons (static/js/tasks/util.js); local only
LIST_ICONS = ("list", "briefcase", "home", "cart", "heart", "book", "star", "flag", "week", "plane",
              "dumbbell", "music", "code", "gift", "money", "people", "sun", "tasks")
# Default span of task dropped on calendar; default agenda days
TASK_DEFAULT_SPAN_MINUTES = 60
AGENDA_DEFAULT_DAYS = 7
# Drop stale unedited "+ New" drafts
TODO_DRAFT_MAX_AGE_HOURS = 12
# Tasks event triggers (src/tasks/events.py); older transitions never fire
TODO_EVENT_LOOKBACK_HOURS = 48
TODO_EVENT_MAX_PER_PASS = 50  # per owner per scan
TODO_EVENT_SEEN_KEEP_DAYS = 60  # dedup rows
# Automation trigger events (src/automations/triggers.py EVENTS describes each)
AUTOMATION_EVENTS = ("session_created", "message_sent", "document_created", "memory_added", "research_completed",
                     "email_received", "skill_added", "todo_completed", "todo_overdue", "todo_moved",
                     "todo_starts", "todo_ends",
                     "entity_date", "note_follow_up", "event_missing", "webhook_received",
                     "meter_due",  # Entity meter service point (src/entities/meters.py)
                     "file_added", "file_changed")  # Folder watch (src/automations/folder_watch.py)
# Event -> (one, many) nouns for "On each new email" / "After every 5 new emails" (web: util.js)
AUTOMATION_EVENT_NOUNS = {
    "session_created": ("new chat", "new chats"), "message_sent": ("message you send", "messages you send"),
    "document_created": ("new document", "new documents"), "memory_added": ("new memory", "new memories"),
    "research_completed": ("finished research report", "finished research reports"),
    "email_received": ("new email", "new emails"), "skill_added": ("new skill", "new skills"),
    "todo_completed": ("completed task", "completed tasks"), "todo_overdue": ("overdue task", "overdue tasks"),
    "todo_moved": ("moved task", "moved tasks"), "todo_starts": ("calendar start", "calendar starts"),
    "todo_ends": ("calendar end", "calendar ends"), "entity_date": ("dated entity fact", "dated entity facts"),
    "note_follow_up": ("note follow-up", "note follow-ups"),
    "event_missing": ("missed expectation", "missed expectations"),
    "webhook_received": ("webhook call", "webhook calls"), "meter_due": ("meter coming due", "meters coming due"),
    "file_added": ("new file in a watched folder", "new files in a watched folder"),
    "file_changed": ("changed file in a watched folder", "changed files in a watched folder"),
}
# calendar-relative triggers (todo_starts / todo_ends, src/tasks/events.py)
AUTOMATION_CALENDAR_OFFSET_MAX_MINUTES = 7 * 24 * 60  # offset either side of start / end
AUTOMATION_CALENDAR_CATCHUP_MINUTES = 30  # missed fire (Outis down) still runs this late; older skipped
# Dated triggers (entity_date, note_follow_up) share the calendar scan, longer reach
AUTOMATION_DATE_OFFSET_MAX_MINUTES = 400 * 24 * 60
AUTOMATION_DATE_ANCHOR_HOUR = 9  # a date without a time counts from 09:00 in the automation zone
AUTOMATION_NOTE_PAYLOAD_CHARS = 6000  # note_follow_up: page text sent with the trigger
# expected-but-missing trigger (event_missing, src/automations/expectations.py)
AUTOMATION_EXPECT_EVERY = ("day", "week", "month", "hours")
AUTOMATION_EXPECT_HOURS_MAX = 90 * 24  # "within N hours since last"
AUTOMATION_EXPECT_SEEN_FIELDS = 6  # payload fields of the last matching event kept for the next alert
# Structured trigger filters + time windows (src/automations/triggers.py)
AUTOMATION_FILTER_OPS = ("equals", "not_equals", "contains", "starts_with", "one_of", "regex",
                         "at_least", "at_most")  # at_least / at_most only on number fields
AUTOMATION_FILTER_NUMBER_OPS = ("equals", "not_equals", "at_least", "at_most")
AUTOMATION_FILTER_MAX_CONDITIONS = 10
AUTOMATION_FILTER_VALUE_MAX = 200  # per value; regex pattern too
AUTOMATION_FILTER_ONE_OF_MAX = 20
AUTOMATION_FILTER_REGEX_TEXT_MAX = 2000  # payload text a regex sees
# Folder watch trigger (file_added / file_changed, src/automations/folder_watch.py)
AUTOMATION_FILE_EVENTS = ("file_added", "file_changed")  # Folder watch events (trigger_folder)
FOLDER_WATCH_STATE_FILE = os.path.join(DATA_DIR, "folder_watch.json")  # fired file versions per automation
FOLDER_WATCH_POLL_SECONDS = 15  # rescan interval (inotify only wakes it early)
FOLDER_WATCH_SETTLE_TICK_SECONDS = 5  # rescan interval while a file settles
FOLDER_WATCH_SETTLE_DEFAULT = 30  # unchanged size + mtime for this long = written
FOLDER_WATCH_SETTLE_MAX = 3600
FOLDER_WATCH_MAX_FOLDERS = 5  # per automation
FOLDER_WATCH_MAX_FILES = 5000  # per folder scan (deeper files left out)
FOLDER_WATCH_MAX_DEPTH = 4  # subfolders scanned when recursive
FOLDER_WATCH_HASH_MAX_BYTES = 512 * 1024 ** 2  # bigger: version = size + mtime, no hash
# File actions journaled for undo (src/workspace/file_journal.py)
FILE_JOURNAL_OPS = ("move", "copy", "trash")
# Scan / download filer and voice memo inbox actions (src/automations/file_filer.py, voice_memos.py) built-ins
# that record each change on the run (Undo this run / per action) and support Test (no changes)
AUTOMATION_RECORDED_ACTIONS = ("file_inbox", "voice_memo_inbox")
FILER_DEFAULT_INBOX = "Shared/Inbox"
FILER_DEFAULT_FILED = "Shared/Filed"
FILER_DEFAULT_CATEGORIES = ("Bills", "Bank", "Insurance", "Medical", "Tax", "Receipts", "Other")
FILER_TEXT_CHARS = 6000  # extracted text the model sees per file
FILER_NAME_PART_CHARS = 60  # issuer / subject in the new file name
FILER_MAX_FILES_PER_RUN = 25
FILER_REPLY_TOKENS = 600
FILER_DOC_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".txt", ".md", ".docx", ".odt",
                  ".rtf", ".html", ".csv", ".xlsx")
VOICE_MEMO_DEFAULT_INBOX = "Shared/Voice memos"
VOICE_MEMO_DONE_FOLDER = "Done"  # inside the inbox: handled memos and their transcripts
VOICE_MEMO_MAX_FILES_PER_RUN = 10
VOICE_MEMO_INLINE_MAX_BYTES = 8 * 1024 ** 2  # bigger audio goes to the overnight queue's transcribe job
VOICE_MEMO_TRANSCRIPT_CHARS = 12000  # transcript the split call sees
VOICE_MEMO_REPLY_TOKENS = 900
VOICE_MEMO_MAX_ITEMS = 10  # tasks / notes / events per memo
# Entities  OSINT-style map kinds; things, works, topics, projects, events stay wiki / Projects / Calendar
ENTITY_KINDS = ("person", "org", "group", "place", "service", "identity", "vehicle", "device", "domain", "pet")
LEGACY_ENTITY_KINDS = ("project", "thing", "topic")  # pre-redesign rows; readable, editable, never created
ENTITY_STATUSES = ("confirmed", "new", "archived")
# per-kind field spec, read by server, web and Android (GET /api/entities/kinds; Android mirrors it in
# EntityKinds.kt). core = top-level entity key; else a key of the entity's ``fields`` map, flat in the page
# frontmatter. type: text | date | url | email | phone. Secrets never: a service names at most its Vault
# entry.
_EF = lambda key, label, type_="text", multi=False, core=False: {  # noqa: E731
    "key": key, "label": label, "type": type_, "multi": multi, "core": core}
ENTITY_KIND_SPEC = (
    {"id": "person", "label": "People", "one": "Person", "icon": "user-round", "fields": (
        _EF("emails", "Emails", "email", True, True), _EF("phones", "Phones", "phone", True, True),
        _EF("title", "Title", core=True), _EF("org", "Organisation", core=True),
        _EF("address", "Address", core=True), _EF("birthday", "Birthday", "date", core=True))},
    {"id": "org", "label": "Organisations", "one": "Organisation", "icon": "building-2", "fields": (
        _EF("emails", "Emails", "email", True, True), _EF("phones", "Phones", "phone", True, True),
        _EF("url", "Website", "url"), _EF("address", "Address", core=True))},
    {"id": "group", "label": "Groups", "one": "Group", "icon": "users", "fields": (
        _EF("group_type", "Type of group"), _EF("chat", "Group chat"))},
    {"id": "place", "label": "Places", "one": "Place", "icon": "map-pin", "fields": (
        _EF("address", "Address", core=True), _EF("coordinates", "Coordinates"), _EF("hours", "Opening hours"),
        _EF("phones", "Phones", "phone", True, True), _EF("url", "Website", "url"))},
    {"id": "service", "label": "Services", "one": "Service", "icon": "credit-card", "fields": (
        _EF("url", "Website", "url"), _EF("account", "Account name or email"), _EF("plan", "Plan"),
        _EF("renewal", "Renewal date", "date"), _EF("vault_entry", "Keys entry"))},
    {"id": "identity", "label": "Online identities", "one": "Online identity", "icon": "at-sign", "fields": (
        _EF("platform", "Platform"), _EF("handle", "Handle"), _EF("url", "Profile link", "url"))},
    {"id": "vehicle", "label": "Vehicles", "one": "Vehicle", "icon": "car", "fields": (
        _EF("make_model", "Make and model"), _EF("plate", "Plate"), _EF("vin", "VIN"), _EF("year", "Year"))},
    {"id": "device", "label": "Devices", "one": "Device", "icon": "plug", "fields": (
        _EF("make_model", "Make and model"), _EF("serial", "Serial number"), _EF("bought", "Bought", "date"),
        _EF("warranty", "Warranty until", "date"), _EF("url", "Manual or support page", "url"))},
    {"id": "domain", "label": "Domains", "one": "Domain", "icon": "earth", "fields": (
        _EF("url", "Website", "url"), _EF("expires", "Expires", "date"))},
    {"id": "pet", "label": "Pets", "one": "Pet", "icon": "paw-print", "fields": (
        _EF("species", "Species"), _EF("breed", "Breed"), _EF("birthday", "Birthday", "date", core=True),
        _EF("food", "Food"), _EF("dates", "Important dates", multi=True))},
)
LEGACY_ENTITY_KIND_SPEC = (  # Old rows show their kind until moved or folded
    {"id": "project", "label": "Projects (old)", "one": "Project (old kind)", "icon": "briefcase", "fields": ()},
    {"id": "thing", "label": "Things (old)", "one": "Thing (old kind)", "icon": "box", "fields": ()},
    {"id": "topic", "label": "Topics (old)", "one": "Topic (old kind)", "icon": "hash", "fields": ()},
)
ENTITY_EXTRA_FIELDS = tuple(dict.fromkeys(
    f["key"] for k in ENTITY_KIND_SPEC for f in k["fields"] if not f["core"]))  # keys of ``fields``
ENTITY_FIELD_MAX_CHARS = 500  # per extra field value
# The one relation vocabulary (link_entities schema, extractor, web, Android, docs)
ENTITY_RELATIONS = (
    "works_at", "member_of", "part_of", "owns", "family", "knows", "client_of", "lives_at", "located_at",
    "uses_service", "provided_by", "identity_of", "kept_at", "registered_to", "hosted_by", "registrar_of",
    "cares_for", "related_to")
# (from side, other side) wording; "Acme employs Maria"
ENTITY_RELATION_LABELS = {
    "works_at": ("works at", "employs"), "member_of": ("member of", "has member"),
    "part_of": ("part of", "includes"), "owns": ("owns", "owned by"), "family": ("family", "family"),
    "knows": ("knows", "knows"), "client_of": ("client of", "has client"), "lives_at": ("lives at", "home of"),
    "located_at": ("located at", "location of"), "uses_service": ("uses", "used by"),
    "provided_by": ("provided by", "provides"), "identity_of": ("identity of", "has identity"),
    "kept_at": ("kept at", "keeps"), "registered_to": ("registered to", "has registered"),
    "hosted_by": ("hosted by", "hosts"), "registrar_of": ("registrar of", "registered with"),
    "cares_for": ("cares for", "cared for by"), "related_to": ("related to", "related to"),
}
ENTITY_DUPLICATE_RELATION = "possible_duplicate"  # app-set marker, never offered
# pre-redesign relation types -> the vocabulary (B9 migration)
LEGACY_ENTITY_RELATIONS = {"owner_of": "owns", "friend_of": "knows", "family_of": "family",
                           "lives_in": "lives_at", "located_in": "located_at"}
ENTITY_LINK_TARGETS = ("note", "task", "event", "email", "document", "memory", "chat", "file", "project")  # project (NAV)
ENTITY_NAME_MAX_CHARS = 200
ENTITY_TEXT_MAX_CHARS = 4000  # summary / notes / fact
ENTITY_LIST_MAX_ITEMS = 50  # per list per entity
ENTITY_FACTS_MAX = 200
# Structured date on a fact (entity_date trigger); repeat yearly = birthdays, anniversaries
ENTITY_FACT_DATE_KINDS = ("expires", "renews", "deadline", "ends", "birthday", "anniversary", "other")
ENTITY_FACT_REPEATS = ("yearly",)
ENTITY_RELATIONS_MAX = 500  # per entity
ENTITY_LINKS_MAX = 1000  # per entity
ENTITY_EMAIL_HISTORY_TIMEOUT_S = 30  # email-history loopback
ENTITY_MATCH_MIN_CHARS = 3  # shorter never matches
ENTITY_RESOLVE_MARGIN = 2.0  # lead over runner-up
ENTITY_RECENT_DAYS = 30  # recency bonus window
ENTITY_CONTEXT_FACTS = 5  # per entity
ENTITY_CONTEXT_TEXT_CHARS = 1000  # Per text in block
ENTITY_TOUCH_MIN_SECONDS = 600  # last_seen_at throttle
# shared-detail links (src/entities/shared.py): derived from table entity_detail_index, never stored
ENTITY_SHARED_DETAILS = ("phone", "email", "address", "domain")
ENTITY_SHARED_LABELS = {"phone": "same phone", "email": "same email", "address": "same address",
                        "domain": "same network/domain"}
ENTITY_SHARED_STRONG = ("email", "phone")  # same kind + one of these = merge suggestion
ENTITY_SHARED_GROUP_MAX = 12  # a value more entities share links none (switchboard, ISP)
ENTITY_SHARED_GEO_DEGREES = 0.0005  # coordinates this close (~50 m) = same address
ENTITY_PHONE_MATCH_DIGITS = 9  # national / international forms match on the last N digits
ENTITY_PHONE_MIN_DIGITS = 6  # shorter: no phone key
ENTITY_PUBLIC_MAIL_DOMAINS = frozenset((  # webmail: a shared domain says nothing
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com", "yahoo.com",
    "icloud.com", "me.com", "mac.com", "aol.com", "proton.me", "protonmail.com", "pm.me", "gmx.com", "gmx.net",
    "gmx.de", "web.de", "mail.com", "yandex.com", "yandex.ru", "zoho.com", "fastmail.com", "tutanota.com",
    "tuta.io", "o2.pl", "wp.pl", "onet.pl", "interia.pl", "op.pl", "seznam.cz", "qq.com", "163.com",
    "example.com", "example.org"))
# Entities map edge styles, the one spec web (ui/widgets/graphView.js) and Android (GraphMap.kt) draw from
# (sent as GET /api/entities/graph ``edge_styles``; each edge carries its ``style`` id). dash in px at scale
# 1.
ENTITY_MAP_EDGE_STYLES = (
    {"id": 0, "name": "relation", "dash": (), "alpha": 1.0, "arrow": True},
    {"id": 1, "name": "mention", "dash": (4, 3), "alpha": 1.0, "arrow": True},
    {"id": 2, "name": "linked", "dash": (1, 3), "alpha": 1.0, "arrow": True},
    {"id": 3, "name": "shared", "dash": (9, 4), "alpha": 1.0, "arrow": False},
    {"id": 4, "name": "ended", "dash": (), "alpha": 0.4, "arrow": True},
)
# Fact sources + history (src/entities/provenance.py, table entity_provenance)
ENTITY_PROVENANCE_VALUE_CHARS = 300  # value kept per change row
ENTITY_PROVENANCE_LABEL_CHARS = 120
ENTITY_HISTORY_MAX = 300  # rows per history read
# Meter / counter facts (src/entities/meters.py)
ENTITY_METERS_MAX = 20  # per entity
ENTITY_METER_NAME_CHARS = 80
ENTITY_METER_UNIT_CHARS = 24
ENTITY_METER_NOTE_CHARS = 300
ENTITY_METER_HISTORY_MAX = 200  # rows per history read
ENTITY_METER_SOURCES = ("user", "agent", "webhook")
ENTITY_METER_WEBHOOK_MAX_BYTES = 4096  # webhook body
ENTITY_HISTORY_PAGE_EDIT_GAP_S = 5  # page version this close to a recorded change = that change
ENTITY_CHECK_QUESTION_FIELDS = ("emails", "phones", "address", "birthday", "org", "title")  # + kind fields
# /attach references (src/agent/context/refs.py)
CONTEXT_REF_KINDS = ("note", "todo", "doc", "chat", "file", "url", "memory", "workspace",
                     "studio",  # workspace = paths only; studio = a Studio library item + settings
                     "point",  # A frame the user marked in the media viewer (src/gallery/point_ref.py)
                     "format")  # A writing guide (src/vault/formats.py; own late message, not this one)
MEDIA_POINT_NOTE_MAX = 300  # Note on a pointed-out frame (twin: static/js/gallery/mediaPoint.js)
MEDIA_POINT_ITEMS_MAX = 8  # Drawn items (SVG data-outis-id) listed per point (twin: mediaPoint.js)
MEDIA_POINT_PARTS_MAX = 6  # parts named per item (twin: mediaPoint.js)
MEDIA_POINT_BEATS_MAX = 4  # cutout beats named as playing at the pointed-out time
MEDIA_POINT_EDGE_NEAR = 0.08  # position phrase: "near the <side> edge" within this share of the frame
CONTEXT_REF_MAX = 8  # per turn
# 0 = auto: refs share WINDOW_SHARE of window
CONTEXT_REF_MAX_CHARS = 0  # per reference
CONTEXT_REF_TOTAL_CHARS = 0  # per turn
CONTEXT_REF_WINDOW_SHARE = 0.5  # auto window share
CONTEXT_REF_READ_MAX_BYTES = 8_000_000  # server guard per file
CONTEXT_REF_CARRY_TURNS = 3  # turns refs stay attached
CONTEXT_REF_SEARCH_LIMIT = 20  # picker results
CONTEXT_REF_FILE_SCAN = 5000  # entries per file search
CONTEXT_REF_CHAT_MESSAGES = 40  # tail of attached chat

# Notes as .md files (src/vault/store.py)
VAULT_SCAN_SECONDS = 30  # outside-edit poll
VAULT_SCAN_INCREMENTAL_MAX = 300  # More changed files than this per poll: whole-vault scan
VAULT_UPKEEP_SECONDS = 600  # manual refresh, entity adoption, history prune, research backfill
VAULT_WATCH_RETRY_SECONDS = 600  # Inotify unavailable / over its limit: walk, retry after
VAULT_TREE_CACHE_SECONDS = 30  # Tree / file-name index backstop (generation drives it)
TREE_SNAPSHOTS_KEPT = 2  # Wiki trees kept (current + last) for `GET /api/vault/tree?since=` deltas
TREE_DELTA_MAX_ITEMS = 400  # bigger change: whole tree instead of a delta
SESSION_TOUCH_SECONDS = 60  # Chat last_accessed written at most this often
SESSION_HISTORY_CACHE_MAX = 24  # Chats keeping their history in memory (LRU)
SESSION_HISTORY_CACHE_MESSAGES = 20000  # ... and messages over all of them
INCOGNITO_IDLE_SECONDS = 600  # an incognito chat no device shows is deleted after this long unused
PRIVATE_FILES_ROOT = "/dev/shm"  # RAM file system for incognito chats' files (core/private_files.py)
PRIVATE_FILES_MAX_BYTES = 40_000_000  # tool output kept there per chat
SESSION_HISTORY_IDLE_SECONDS = 900  # ... dropping only chats untouched this long
VAULT_MAX_FILE_BYTES = 2_000_000  # larger not indexed
# Repeat wiki read still in context -> pointer, if at least this long
VAULT_REPEAT_REF_MIN_CHARS = 300
# Notes window gone (src/vault/retire_notes.py): its pages move once, few open ones to Inbox/
LEGACY_NOTES_FOLDER = "Notes"
NOTES_RETIRED_FOLDER = "Old notes"  # archived notes; every note when more than the Inbox takes
NOTES_RETIRED_INBOX_MAX = 40
NOTES_RETIRED_FILE = os.path.join(DATA_DIR, "notes_retired.json")  # done stamp + run ids per owner
# Default media folder for all images/videos (setting vault_media_folder)
VAULT_ATTACHMENTS_FOLDER = "Attachments"
# per-note attachments <note dir>/Attachments/<note stem>/ (src/vault/attachments.py)
VAULT_NOTE_ATTACHMENTS_DIR = "Attachments"
VAULT_ATTACHMENTS_KEY = "attachments"  # frontmatter: shared repo folder (note, or folder MOC for its folder)
VAULT_REHOME_MAX_FILES = 5000  # files one re-home run moves / copies
VAULT_REHOME_STALL_SECONDS = 60  # no progress this long = stalled
# Media folder change moves files + rewrites links (src/vault/media_folder_move.py)
MEDIA_MOVE_INLINE_MAX_FILES = 50  # more = background job
VAULT_MEDIA_MOVES_FILE = ".media-moves.json"  # hidden per-owner journal
MEDIA_MOVE_JOURNAL_KEEP = 20  # journal entries
VAULT_TRASH_FOLDER = ".trash"  # Obsidian trash folder
# Trashed folder records, so folders restore whole
VAULT_TRASH_FOLDERS_FILE = ".folders.json"
VAULT_TRASH_FILES_FILE = ".files.json"  # Single files likewise
# Unified Trash (src/data/trash.py); purge after keep days (0 = never)
TRASH_KEEP_DAYS = 30
# Idle archived chats -> Trash (0 = off; not pinned/project chats)
ARCHIVE_TRASH_DAYS = 14
TRASH_LIST_LIMIT = 500
# first-seen-in-Trash ledger; purge age counts from here, not updated_at
TRASH_LEDGER_FILE = os.path.join(DATA_DIR, "trash_ledger.json")
# Deleted memories for Trash (src/memory/trash.py)
MEMORY_TRASH_FILE = os.path.join(DATA_DIR, "memory_trash.json")
# Skill status before Trash, so Undo restores it
SKILL_TRASH_STATUS_FILE = os.path.join(DATA_DIR, "skill_trash_status.json")
# Token kept after Disconnect for Undo
TICKTICK_DISCONNECT_UNDO_MINUTES = 15
VAULT_MASS_DELETE_RATIO = 0.5  # more missing = delete nothing
VAULT_ENTITIES_FOLDER = "Entities"  # Generated entity pages
VAULT_DAILY_FOLDER = "Daily"  # YYYY-MM-DD.md
VAULT_TEMPLATES_FOLDER = "Templates"  # Daily.md template
VAULT_PROMPTS_FOLDER = "Templates/Prompts"  # /t <name>
PROMPT_TEMPLATE_MAX_CHARS = 20_000  # Filled template cap
# Wiki Obsidian parity (search operators, related pages, find mentions, templates, starred)
VAULT_SEARCH_OPERATORS = ("tag", "path", "folder", "type")  # wiki search box `op:value`
VAULT_RELATED_LIMIT = 8  # Links pane "Related pages"
VAULT_RELATED_MIN_SCORE = 0.35  # MiniLM-scale cosine floor for a related page (raw_floor per model)
VAULT_MENTIONS_MAX_CANDIDATES = 400  # page / entity names offered to the model
VAULT_MENTIONS_MAX_CHARS = 8_000  # page text sent to the model
VAULT_MENTIONS_MAX_HITS = 20
VAULT_TEMPLATE_MAX_CHARS = 50_000  # a filled page template
WIKI_STARRED_PREF_KEY = "wiki_starred"  # per-user starred page ids
WIKI_STARRED_MAX = 500
WIKI_TREE_SORT_PREF_KEY = "wiki_tree_sort"  # per-user wiki tree page order
WIKI_TREE_SORTS = ("name", "modified", "created")
LINK_TITLE_MAX_CHARS = 200  # "Use page title" chip
VAULT_EMBED_MAX_DEPTH = 3  # Nested embeds
VAULT_EMBED_MAX_CHARS = 20_000  # Per embedded page
VAULT_GRAPH_MAX_NODES = 2000  # best-linked kept
VAULT_FILE_MAX_BYTES = 20_000_000  # Served to embeds
VAULT_VIDEO_MAX_BYTES = 100 * 1024 * 1024  # Largest wiki video
# Grid thumbnails of wiki images (/api/vault/file?thumb=1), cached outside the vault
VAULT_THUMB_DIR = os.path.join(DATA_DIR, "cache", "vault-thumbs")
VAULT_THUMB_SIDE = 640  # short side: a 320 px tile at 2x density
VAULT_THUMB_QUALITY = 82
VAULT_THUMB_MIN_BYTES = 150_000  # smaller files are served as they are
# SVG visual posters: the saved file frozen at its poster time, never drawn in a request
VAULT_SVG_POSTER_RASTER_PX = 1280  # width rsvg draws the frozen SVG at (then shrunk to VAULT_THUMB_SIDE)
VAULT_SVG_POSTER_MAX_BYTES = 30_000_000  # bigger SVGs get no poster (served as they are)
VAULT_SVG_POSTER_QUEUE_MAX = 500  # files waiting for a poster; more are queued on a later request
VAULT_SVG_POSTER_NICE = 10  # poster worker thread's (and its rsvg's) nice increment
# File types the wiki stores (src/vault/file_types.py), group -> {ext: served type}. Content is sniffed
# against the group; image / video / audio / pdf are served inline, the rest as a download. XML-family files
# are served as octet-stream (never rendered).
VAULT_FILE_TYPES = {
    "image": {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
              ".webp": "image/webp", ".svg": "image/svg+xml", ".bmp": "image/bmp", ".avif": "image/avif"},
    "video": {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
              ".mkv": "video/x-matroska"},
    "audio": {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".oga": "audio/ogg",
              ".opus": "audio/ogg", ".wav": "audio/wav", ".flac": "audio/flac"},
    "document": {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".odt": "application/vnd.oasis.opendocument.text",
        ".ods": "application/vnd.oasis.opendocument.spreadsheet",
        ".odp": "application/vnd.oasis.opendocument.presentation",
        ".doc": "application/msword", ".xls": "application/vnd.ms-excel", ".ppt": "application/vnd.ms-powerpoint",
        ".rtf": "application/rtf"},
    "data": {".csv": "text/csv", ".tsv": "text/tab-separated-values", ".json": "application/json",
             ".geojson": "application/geo+json", ".yaml": "text/plain", ".yml": "text/plain", ".txt": "text/plain",
             ".log": "text/plain", ".ics": "text/calendar", ".vcf": "text/vcard",
             ".xml": "application/octet-stream", ".gpx": "application/octet-stream",
             ".kml": "application/octet-stream",
             ".canvas": "application/json"},  # JSON Canvas (src/vault/canvas.py)
    "archive": {".zip": "application/zip", ".7z": "application/x-7z-compressed", ".tar": "application/x-tar",
                ".gz": "application/gzip", ".tgz": "application/gzip"},
    # CAD / 3D (project files kept on purge); always a download
    "model": {".stl": "model/stl", ".step": "model/step", ".stp": "model/step", ".iges": "model/iges",
              ".igs": "model/iges", ".3mf": "model/3mf", ".obj": "model/obj", ".ply": "application/octet-stream",
              ".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".scad": "text/plain", ".dxf": "image/vnd.dxf",
              ".fcstd": "application/octet-stream", ".f3d": "application/octet-stream",
              ".blend": "application/octet-stream", ".gcode": "text/plain"},
}
VAULT_FILE_INLINE_GROUPS = ("image", "video", "audio")  # plus .pdf
# per group; image / video use VAULT_FILE_MAX_BYTES / VAULT_VIDEO_MAX_BYTES
VAULT_FILE_GROUP_MAX_BYTES = {"audio": 100 * 1024 * 1024, "document": 100 * 1024 * 1024,
                              "data": 50 * 1024 * 1024, "archive": 200 * 1024 * 1024,
                              "model": 200 * 1024 * 1024}
# refused with "programs and scripts" (active content), whatever else they claim to be
VAULT_REFUSED_FILE_EXTS = frozenset({
    ".exe", ".msi", ".msp", ".bat", ".cmd", ".com", ".scr", ".pif", ".cpl", ".msc", ".lnk", ".reg", ".dll",
    ".so", ".dylib", ".sys", ".sh", ".bash", ".zsh", ".csh", ".ps1", ".psm1", ".psd1", ".vbs", ".vbe", ".js",
    ".mjs", ".cjs", ".jse", ".wsf", ".wsh", ".hta", ".html", ".htm", ".xhtml", ".shtml", ".mht", ".mhtml",
    ".jar", ".apk", ".aab", ".app", ".dmg", ".pkg", ".deb", ".rpm", ".appimage", ".run", ".py", ".pyw", ".pl",
    ".rb", ".php", ".docm", ".xlsm", ".pptm", ".dotm", ".xlam", ".swf", ".svgz", ".xsl", ".xslt"})
VAULT_FILE_SNIFF_BYTES = 64 * 1024  # head read for the type check
VAULT_FILE_DELETE_MAX = 500  # Files per wiki-tree delete / usage call
VAULT_PREVIEW_SCAN_MAX_BYTES = 8 * 1024 * 1024  # read for a preview (rows / points counted in it)
VAULT_PREVIEW_TABLE_ROWS = 50  # csv / tsv rows shown
VAULT_PREVIEW_TABLE_COLS = 30  # columns shown
VAULT_PREVIEW_TEXT_MAX_CHARS = 20_000  # text preview / agent read of a file
VAULT_PREVIEW_ARCHIVE_MAX_ENTRIES = 500  # archive listing
VAULT_PREVIEW_TRACK_MAX_POINTS = 1500  # plotted (thinned), all counted
VAULT_PREVIEW_TRACK_MAX_SHAPES = 200  # lines / polygons plotted
VAULT_FILE_TRUST_HOPS = 20  # moves / copies followed back to the recorded copy
VAULT_THUMB_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")  # stills only; gif / svg / avif as they are
VAULT_THUMB_ANIM_TYPES = (".gif", ".webp", ".png")  # may be animated: grid tile = first-frame still, any size
# JSON Canvas files (src/vault/canvas.py; jsoncanvas.org 1.0)
VAULT_CANVAS_EXT = ".canvas"
VAULT_CANVAS_MAX_BYTES = 5_000_000  # one canvas file
VAULT_CANVAS_MAX_NODES = 5000
VAULT_CANVAS_MAX_EDGES = 10000
VAULT_CANVAS_NODE_TYPES = ("text", "file", "link", "group")
VAULT_CANVAS_SIDES = ("top", "right", "bottom", "left")
VAULT_CANVAS_ENDS = ("none", "arrow")
VAULT_CANVAS_BG_STYLES = ("cover", "ratio", "repeat")
VAULT_CANVAS_PRESET_COLOURS = ("1", "2", "3", "4", "5", "6")  # red orange yellow green cyan purple
VAULT_CANVAS_DEFAULT_SIZE = {"text": (260, 140), "file": (400, 300), "link": (400, 260), "group": (600, 400)}
VAULT_CANVAS_TEXT_MAX_CHARS = 100_000  # one text node
VAULT_CANVAS_SEARCH_MAX_FILES = 2000  # canvases read per search
VAULT_CANVAS_AUTOSAVE_MS = 800  # editor autosave debounce
VAULT_CANVAS_ZOOM_RANGE = (0.1, 4.0)
# BibTeX import into literature pages (src/vault/bibtex.py)
VAULT_REFERENCES_FOLDER = "References"
VAULT_BIBTEX_MAX_BYTES = 5_000_000
VAULT_BIBTEX_MAX_ENTRIES = 2000
VAULT_BIBTEX_PAGE_TYPE = "literature"
VAULT_BIBTEX_FIELDS = ("title", "author", "editor", "year", "doi", "url", "journal", "booktitle",
                       "publisher", "volume", "number", "pages", "isbn", "issn", "abstract", "keywords", "note")
# PDF reader highlights (src/vault/pdf_highlights.py)
VAULT_PDF_HIGHLIGHTS_DIR = os.path.join(DATA_DIR, "vault_pdf_highlights")
VAULT_PDF_RENDER_WIDTH = 1200  # page image width (px)
VAULT_PDF_RENDER_MAX_WIDTH = 2400
VAULT_PDF_MAX_HIGHLIGHTS = 2000  # per file
VAULT_PDF_HIGHLIGHT_MAX_CHARS = 4000  # quoted text per highlight
VAULT_PDF_HIGHLIGHT_MAX_RECTS = 200
VAULT_PDF_CARD_HEADING = "Highlights"
VAULT_PDF_HIGHLIGHT_COLOURS = ("yellow", "green", "blue", "red")
# Wiki MCP server for outside agents (src/vault/mcp_server.py)
WIKI_MCP_INBOX_FOLDER = "Inbox"
WIKI_MCP_SEARCH_LIMIT = 20
WIKI_MCP_READ_MAX_CHARS = 60_000
WIKI_MCP_LIST_MAX_ITEMS = 2000
GALLERY_WIKI_INDEX_SECONDS = 30  # Vault image re-read
GALLERY_WIKI_INDEX_MAX_NEW = 500  # per index pass
GALLERY_UPSCALE_TIMEOUT_S = 120  # AI upscale
GALLERY_STYLE_TRANSFER_TIMEOUT_S = 180  # img2img
GALLERY_VISION_TIMEOUT_S = 60  # vision auto-tag
# Gallery albums. Row origin = how Outis made the image; set at store time.
GALLERY_ORIGIN_GENERATED = "generated"  # visual-tool
GALLERY_ORIGIN_IMAGE_MODEL = "image_model"  # generate_image / Gallery Create > Image
GALLERY_ORIGIN_UPLOAD = "upload"  # Gallery upload
GALLERY_ORIGIN_CHAT = "chat"  # chat upload
GALLERY_ORIGIN_EDITED = "edited"  # edit_image / photo editor Save copy
GALLERY_ORIGIN_DOCUMENT = "document"  # Send to wiki figures
GALLERY_ORIGIN_VIDEO = "video"  # Video renders (src/video/)
GALLERY_ORIGINS = (GALLERY_ORIGIN_GENERATED, GALLERY_ORIGIN_IMAGE_MODEL, GALLERY_ORIGIN_UPLOAD,
                   GALLERY_ORIGIN_CHAT, GALLERY_ORIGIN_EDITED, GALLERY_ORIGIN_DOCUMENT, GALLERY_ORIGIN_VIDEO)
GALLERY_UPLOAD_ORIGINS = (GALLERY_ORIGIN_UPLOAD, GALLERY_ORIGIN_EDITED)  # what /api/gallery/upload may claim
# inspect_media reads these Gallery images as own (src/tools/impl/media_refs.py); others follow the file
GALLERY_OWN_ORIGINS = (GALLERY_ORIGIN_GENERATED, GALLERY_ORIGIN_IMAGE_MODEL, GALLERY_ORIGIN_UPLOAD,
                       GALLERY_ORIGIN_CHAT, GALLERY_ORIGIN_EDITED, GALLERY_ORIGIN_VIDEO)
# Built-in albums: derived (no stored membership), fixed order, hidden when empty, never renamed / deleted.
GALLERY_BUILTIN_PREFIX = "builtin:"
GALLERY_BUILTIN_ALBUMS = (("wiki", "Wiki"), ("generated", "Generated"), ("animations", "Animations"),
                          ("videos", "Videos"),  # Video renders
                          ("image_model", "Image model"), ("uploads", "Uploads"), ("chat", "Chat images"),
                          ("edited", "Edited"))
GALLERY_ALBUM_SORTS = ("date", "name", "manual")  # user album order
# album = folder under the wiki media folder (src/vault/album_folders.py); built-in album key -> folder. Wiki
# has none: page-linked images never move. A visual-tool animation goes to Animations.
GALLERY_BUILTIN_FOLDERS = {"generated": "Generated", "animations": "Animations", "videos": "Videos",
                           "image_model": "Image model", "uploads": "Uploads", "chat": "Chat images",
                           "edited": "Edited"}
GALLERY_ALBUM_FOLDER_FALLBACK = "Album"  # folder for an album whose name cleans to nothing
GALLERY_DELETE_COPIES = ("all", "this")  # Gallery delete: every unlinked identical copy (default) or this file
GALLERY_ANIM_PROBE_MAX = 200  # rows without an animated verdict probed per index pass
GALLERY_SVG_SNIFF_BYTES = 25 * 1024 ** 2  # SVG read to find CSS / SMIL animation (whole file up to the import cap)
GALLERY_AGENT_LIST_MAX = 50  # manage_gallery images per call
# Image decode in worker processes; bomb kills only worker
IMAGE_WORKER_PROCESSES = 2  # kept running
IMAGE_WORKER_MEMORY_MB = 1536  # per worker
IMAGE_WORKER_TIMEOUT_SECONDS = 60  # per job
IMAGE_WORKER_MAX_PIXELS = 120_000_000  # refused before decode
# Max agent upscale output
IMAGE_UPSCALE_MAX_OUTPUT_PIXELS = 64_000_000
IMAGE_REMOTE_RESULT_MAX_BYTES = 64 * 1024 * 1024  # edit provider download
# CalDAV subscription pull
CALDAV_PULL_INTERVAL_SECONDS = 15 * 60
VAULT_EXPORT_MAX_BYTES = 1_000_000_000  # Obsidian export, pre-zip
VAULT_EXPORT_CHUNK_BYTES = 256 * 1024  # zip chunk
# Open Knowledge Format exchange
OKF_VERSION = "0.2"  # written; newest readable
OKF_LOG_DAYS = 90  # log.md window
VAULT_KNOWLEDGE_FOLDER = "Knowledge"  # Ordinary folder (old default home; migration target)
VAULT_INBOX_FOLDER = "Inbox"  # New pages with no area; filed nightly (knowledge.md "Inbox")
# Frontmatter `type` (write_wiki set_props; knowledge.md 1.4 "Page type")
VAULT_PAGE_TYPES_WIKI = ("note", "folder", "log", "reference")  # wiki kinds the agent switches; folder = <F>/<F>.md
VAULT_PAGE_TYPES_APP = {  # app kinds: their own tool, never set_props
    "entity": "change_entity / entity_facts", "skill": "manage_skills", "memory": "manage_memory", "plan": "update_steps / log_plan_item",
    "manual": "the app (read-only)", "prompt": "prompt templates (/t)", "template": "Templates/"}
# Knowledge library special pages, known by path
VAULT_PROFILE_FOLDER = "Profile"  # Profile/<user>.md + Profile/Rules.md; internal
VAULT_RULES_PAGE = "Rules"  # Profile/Rules.md: global rules, always on
VAULT_USER_PAGE_DEFAULT = "Me"  # user page title without a login name
VAULT_RULES_HEADING = "Rules"  # project page section: project-scoped rules
# Frontmatter only the app reads (card summary, review body stamp); a write changing only these is internal:
# no live ping, no "updated" mark, hidden history row (src/vault/store.py internal_only_change)
VAULT_INTERNAL_PROPS = frozenset({"summary", "reviewed_hash"})
# summaries there are user-facing (About the user, project goal, person card): never internal
VAULT_INTERNAL_PROPS_EXEMPT_FOLDERS = (VAULT_PROFILE_FOLDER, VAULT_ENTITIES_FOLDER)
RECALL_WORD_ONLY_FLOOR = 0.2  # setting knowledge_word_only_floor default
VAULT_GOALS_HEADING = "Goals"  # user / project page section: goals (target atoms fold here)
VAULT_PROGRESS_HEADING = "Progress"  # retired project page section: the one-time move turns it into Log.md (src/projects/spot_move.py)
VAULT_ABOUT_HEADING = "About"  # user page section: who the user is (migrated identity / own contact lines)
PROFILE_MAX_CHARS = 2000  # user page summary ({{user_profile}})
VAULT_NOTES_HEADING = "Notes"  # project page section: facts and decisions (harvest writes here)
VAULT_PREFERENCES_HEADING = "Preferences"  # Rules page / project page section: preferences (defaults, not musts)
VAULT_PROJECT_SECTIONS = (VAULT_GOALS_HEADING, VAULT_RULES_HEADING, VAULT_PREFERENCES_HEADING, VAULT_NOTES_HEADING,
                          "Related")  # fixed order; history lives in the spot's Log.md
VAULT_RULES_PAGE_SECTIONS = (VAULT_RULES_HEADING, VAULT_PREFERENCES_HEADING)  # Rules page: fixed order
# Rule anchors: structural H2 headings on the Rules / project page
VAULT_TOOL_RULES_PREFIX = "When using"  # "## When using <tool>": only in turns that offer that tool
VAULT_FOLDER_RULES_PREFIX = "In"  # "## In <Folder>/": with the first wiki result in that folder per turn
VAULT_ON_REQUEST_HEADING = "Preferences on request"  # "### <description>" + lines: index only, body pulled
KNOWLEDGE_ALWAYS_ON_TARGET_CHARS = 2500  # always-on rules + preferences (global + one project): aim, not limit; over = nudge, never cut
# code-checked rules (knowledge.md "Code-checked rules"; TellOnce): a rule line compiles at save
RULE_CHECK_FORMS = ("check", "llm_check", "guidance", "inactive")  # + "pending" before the first compile
RULE_CHECK_OPS = ("equals", "in", "regex", "domain", "prefix", "exists", "time")
RULE_CHECK_CONDITIONS_MAX = 6  # per list (when / require / unless)
RULE_CHECK_VALUES_MAX = 20  # values of one "in" / "domain" condition
RULE_CHECK_REGEX_MAX = 200  # pattern chars
RULE_CHECK_ARG_CHARS = 4000  # call argument chars a condition reads
RULE_CHECK_CASES_MAX = 8  # compile's own example calls (checked before the check goes live)
RULE_CHECK_TEXT_CHARS = 300  # llm_check question / inactive ask / user note
RULE_CHECK_COMPILE_MAX_TOKENS = 1500
RULE_CHECK_COMPILE_TIMEOUT = 120
RULE_CHECK_SYNC_DELAY = 2.0  # seconds after a Rules / project page save before compiling
RULE_CHECK_LLM_PER_CALL = 4  # llm_check rules added to one reviewer prompt
PROJECT_PAGE_SHORT_ID = 6  # pj- id chars in a same-name project's page name: "<name> (<id6>).md"
# Project page summary is stable; status / next step are live lines (knowledge.md "Library structure")
PROJECT_SUMMARY_RULE = ("a project page's summary says only what the project is, its goal and when it is done; "
                        "never its status, next step or dates (those are '- Status:' / '- Next step:' lines on the page)")
PROJECT_STATUS_LABELS = ("Status", "Next step")  # read live into the project's chats
PROJECT_STATUS_CHARS = 300  # those lines, in the project block
# Project wiki spot <Category>/<Project>/ (src/projects/spot.py; knowledge.md "Projects")
PROJECT_DEFAULT_CATEGORY = "Projects"  # category of a project made without one (an ordinary area folder)
PROJECT_CATEGORY_DEPTH = 3  # nested categories listed down to this depth (Games/Skyrim/...)
PROJECT_FOLDERS_SHOWN = 150  # wiki folders manage_project names in one answer
PROJECT_ARCHIVE_FOLDER = "Archive/Projects"  # delete option "archive": the spot moves here
PROJECT_LOG_PAGE = "Log"  # <spot>/Log.md: dated entries, the project's history
PROJECT_LOG_FORMAT = "Log"  # frontmatter format of Log.md (Formats/ guide name)
PROJECT_LOG_TYPE = "log"  # frontmatter type of Log.md (found by it when renamed / case-changed)
PROJECT_FORMER_KEY = "former_project"  # purged project's folder note: its pj-id (a same-name project takes a fresh spot)
PROJECT_RELATED_HEADING = "Related"  # project page: pages pulled in as links
PROJECT_STAGES = ("active", "paused", "done")  # projects.stage; lifecycle archived / trashed stays in status
PROJECT_WIKI_ON_DELETE = ("keep", "archive", "delete")  # project delete: what happens to its spot
PROJECT_LOG_CONTEXT_LINES = 12  # newest Log lines in the project block / page state
PROJECT_LOG_LINE_CHARS = 600  # one appended entry
PROJECT_LOG_PROGRESS = "Progress"  # Log kind that also marks the card's last progress (src/projects/record.py)
PROJECT_LOG_LOOKS = {  # Log kind -> what the project views show it as (src/projects/log_book.py); others = note
    "progress": ("Progress",), "decision": ("Decision",), "failed": ("Problem", "Failed"), "tried": ("Tried", "Measurement"),
    "idea": ("Idea",), "note": ("Note", "Purchase", "Review", "Plan", "Question")}
PROJECT_TIMELINE_WEEKS = 26  # one screen of the projects Timeline
PROJECT_TIMELINE_WEEKS_MAX = 260
PROJECT_LOOK_BACK_DAYS = 7  # Weekly review: what was logged since the last one, at least this long
PROJECT_LOOK_BACK_DAYS_MAX = 28
PROJECT_LOOK_BACK_QUIET = 5  # quiet projects offered at once
PROJECT_QUIET_AGAIN_DAYS = 56  # setting project_quiet_again_days: a kept quiet project is offered again after this
PROJECT_WEEKLY_PREF_KEY = "project_weekly_done"  # when the last Weekly review was finished (ISO UTC)
PROJECT_TOPIC_KINDS = ("topic", "loose")  # projects.nav topic: an idea topic; loose = the one for ideas of no project
PROJECT_LOOSE_IDEAS_NAME = "Loose ideas"
PROJECT_IDEAS_CATEGORY = "Ideas"  # wiki folder of idea topics
PROJECT_IDEAS_MAX = 1000  # placed ideas per topic
PROJECT_IDEAS_SORT_BATCH = 30  # ideas one sorting call reads; batches until all are read
PROJECT_IDEAS_SORT_TOKENS = 2500
PROJECT_STORY_TIMEOUT_SECONDS = 300  # ideas sorting / write-up draft, one model call
PROJECT_STORY_TOKENS = 6000
PROJECT_STORY_PHOTOS = 12
PROJECT_STORY_NOTES_CHARS = 60_000  # record given to the draft, newest kept
PROJECT_WRITEUP_PAGE = "Write-up"  # <spot>/Write-up.md
PROJECT_WRITEUP_TYPE = "write-up"  # its frontmatter type (found by it when renamed)
PROJECT_PULL_MAX = 200  # pages per Pull into project
PROJECT_PULL_PROPOSALS_MAX = 20  # open agent pull proposals per project
# Purge sorts the project's files
PROJECT_PURGE_GROUPS = ("knowledge", "code", "other", "rebuildable")  # dialog order
PROJECT_PURGE_GROUP_LABELS = {"knowledge": "Keep in its wiki folder", "code": "Push to the forge",
                              "other": "Zip into the archive", "rebuildable": "Remove"}  # web mirrors via the API
PROJECT_PURGE_ARCHIVE_FOLDER = "Shared/Archive"  # setting project_purge_archive_folder (workspace-relative)
PROJECT_PURGE_WIKI_SUBFOLDER = "Files"  # knowledge lands in <spot>/Files/
PROJECT_PURGE_KEPT_BRANCH = "outis-kept"  # outis-kept/<date>/{HEAD,<refused branch>}
PROJECT_PURGE_REBUILD_MARKERS = ("CACHEDIR.TAG",)  # a folder holding one is rebuildable
PROJECT_PURGE_VENV_MARKER = "pyvenv.cfg"  # a venv: only what the venv tool / pip made is rebuildable
PROJECT_PURGE_VENV_NAMES = ("pyvenv.cfg", "bin", "lib", "lib64", "include", "Include", "Lib", "Scripts", "share",
                            "etc", "src", ".gitignore", ".lock", "CACHEDIR.TAG")  # src: pip's editable checkouts (repos inside kept as code)
PROJECT_PURGE_TMP_DIR = os.path.join(DATA_DIR, "project_purge_tmp")  # private: mirrors, zip / bundle parts
PROJECT_PURGE_TOOL_DIRS = ("node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
                           ".nox", ".gradle", ".parcel-cache", ".next", ".turbo")  # tool-made folders
PROJECT_PURGE_BUILD_MANIFESTS = ("pyproject.toml", "setup.py", "setup.cfg", "package.json", "Cargo.toml",
                                 "CMakeLists.txt", "Makefile", "build.gradle", "build.gradle.kts", "pom.xml",
                                 "go.mod", "meson.build", "platformio.ini")
PROJECT_PURGE_BUILD_DIRS = ("build", "dist", "target", "out", "_build")  # rebuildable only beside a manifest
PROJECT_PURGE_BUILT_EXTS = (".pyc", ".pyo", ".o", ".class", ".a", ".lib")  # compiler output
PROJECT_PURGE_PAGE_EXTS = (".md", ".markdown")  # become wiki pages
PROJECT_PURGE_MAX_DEPTH = 6  # a mixed folder deeper than this is one "other" item
PROJECT_PURGE_MAX_ITEMS = 300  # listed items; past it, mixed folders stay whole ("other")
PROJECT_PURGE_SUGGEST_ITEMS = 60  # unclear items sent to the utility model at most
PROJECT_PURGE_SUGGEST_TOKENS = 800
PROJECT_PURGE_SUGGEST_TIMEOUT_SECONDS = 45
PROJECT_PURGE_GIT_TIMEOUT_SECONDS = 300  # one git step (fetch / push / bundle)
PROJECT_SPOT_MOVE_FILE = os.path.join(DATA_DIR, "project_spot_move.json")  # one-time move: backup id, done
PROJECT_SPOT_MOVE_BACKOFF_SECONDS = 300  # owner whose move failed: next on-demand try after this, doubling
PROJECT_SPOT_MOVE_BACKOFF_MAX_SECONDS = 86400
BACKUP_PINNED_FILE = os.path.join(DATA_DIR, "backups_pinned.json")  # backup ids rotation never removes
# Filing rule for new pages: same words on every surface
VAULT_NEW_PAGE_HOME = (
    "new pages about a project go in its folder <Category>/<Project>/ (its page's folder); others in their area's folder next to the "
    "nearest subject page, else Inbox/ (filed nightly); the area's MOC lists them nightly (you may add the link)")
VAULT_MOC_KEY = "moc"  # frontmatter moc: true = a map of contents page, explicit only
# MOC line = linked page's description + outline + updated date (src/vault/outline.py)
VAULT_MOC_DESC_CHARS = 90  # description: summary's first clause / first prose line
VAULT_MOC_OUTLINE_ITEMS = 8  # labels / steps / headings named per line
VAULT_MOC_STEP_WORDS = 4  # step title without a bold title: its first words
VAULT_MOC_LINE_CHARS = 320  # whole decoration
VAULT_NAME_MATCH_RANK = 2.0  # Search score x this for a page whose title / alias is the query
VAULT_MOC_EXPAND_LINES = 400  # MOC lines expanded per read / index
VAULT_MOC_OTHER_HEADING = "Other pages"  # nightly: folder pages no MOC links are listed here
VAULT_MOC_ADD_MAX = 50  # lines one nightly pass adds to one MOC
# How a fact line changes (fold, write_wiki, knowledge skill; knowledge.md 1.9 Fold): same words everywhere.
KNOWLEDGE_FACT_HISTORY = (
    "a value that changed over time: update the line and keep the old value on it, '- Label: new (as of <date>; "
    "was old until <date>)'; not sure it is a correction: keep the 'was' (the default); only a clear correction "
    "(the old value was wrong) replaces it, the wrong value goes; a fact about a part with no page of its own: a "
    "label naming the part ('- Worktop cost: ...')")
KNOWLEDGE_FACT_RECALL = "'was X until <date>' on a line = its value before that date"
# Inline unconfirmed claims (src/vault/unconfirmed.py; knowledge.md "Wiki review", Facts)
KNOWLEDGE_UNCONFIRMED_SHORT = ("a claim you inferred (not said by the user or a source) goes in {?claim?}; never "
                               "file, link or build on one; it waits for review")  # schema
KNOWLEDGE_UNCONFIRMED = (
    "a claim you inferred rather than were told (by the user, a source or a tool result) goes wrapped inline as "
    "{?claim?} beside what it qualifies (e.g. 'Storm is {?part of the Skyrim pack?}'); never build on one (filing, "
    "linking, further claims): it waits for the user's review (manage_review confirm or correct once they say); "
    "ask only when the task depends on it")
KNOWLEDGE_FACT_HISTORY_SHORT = ("a change keeps the old value ('- X: new (as of D; was old until D)' = old before D; "
                                "unsure: keep was); only a clear correction replaces it; a part with no page: a "
                                "label naming it")  # schema
FOLD_LINKS_MAX = 5  # subject links one fold op adds
FOLD_LINKS_HEADING = "Related"
FOLD_MOC_LIST = 40  # MOC pages offered to one fold call
# What capture keeps and where it goes: same words on every capture surface.
KNOWLEDGE_CAPTURE_SCOPE = (
    "Keep durable knowledge reusable later, on any subject: the user, their people and orgs, home, things, "
    "devices, setup, places, projects, work, topics researched or decided, tools and services, how things are "
    "done, Outis itself (setup, quirks, lessons). Skip: chatter, today's request, moods, one-off task state, "
    "what is already saved or settings show, secrets / credentials, general knowledge a model already knows.")
KNOWLEDGE_CAPTURE_ROUTE = (
    "Where: one line (fact, pref, rule, target) -> memory atom, subject = the page it belongs on ("
    "\"Home network\", a project's name; none for the user themself); another person / org / place / vehicle / device "
    "-> their entity; multi-line topic knowledge -> a wiki page; a procedure -> a skill.")
# Kinds wording for every capture surface: pref unless an explicit standing order
KNOWLEDGE_KINDS_LINE = (
    "Kinds: fact; pref (how the user likes things done: the default for any preference, habit or style; a default "
    "the task may override); rule (only an explicit standing order from the user, must hold every time); target "
    "(an aim, not a task).")
# A tool's contract beats a stored note about it (always-on + recalled memories)
KNOWLEDGE_CONTRACT_WINS = (
    "A saved line about what a tool can or cannot do loses to that tool's contract (its schema, about= page, "
    "result) when they disagree.")
# always-on framing: what rules and preferences mean, conflict order
KNOWLEDGE_RULES_FRAMING = (
    "Rules: must follow; if one blocks the task, ask. Preferences: defaults; the task, a newer instruction or "
    "correctness wins; say when you deviate. Conflicts: rule over preference, narrower (tool, folder, project) over "
    "wider, newer (as of) over older. " + KNOWLEDGE_CONTRACT_WINS)
KNOWLEDGE_CAPTURE_FOUND = (
    "Preferences, lessons and targets may come from the user's words or from what the work shows (repeated "
    "behaviour, outcomes, tool failures, what worked); what the work shows is a pref, never a rule. "
    "No to-dos.")
# chat-only targets and the assistant's own claims (extractor prompts; src/memory/targets.py)
KNOWLEDGE_TARGET_SCOPE_LINE = (
    "A target that only matters in this chat (what this chat is trying to make or fix, \"in this chat, fix this "
    "script's crash\", cleaning up these memories) gets \"scope\": \"chat\" (kept a few days for this chat, then the user "
    "reviews it); a lasting aim has no scope.")
KNOWLEDGE_NO_SELF_CLAIMS = (
    "Never save what only the assistant's own messages claim about its tools, the app or its own work (how a "
    "tool behaves, what it can or cannot do, what it just did); only what the user said or confirmed.")
KNOWLEDGE_PREF_WANTS_ONLY = (
    "A pref or rule says what the user wants, never what a tool or the app can or cannot do (that is a fact, "
    "about capability).")
# Extractor ``about`` field (src/memory/extractor.py; task items dropped, capability items stamped)
KNOWLEDGE_ABOUT_LINE = (
    "\"about\": user (the user, their people, things, plans, likes) | world (topics, places, other systems) | "
    "capability (how Outis, its tools or the app behave, what they can do) | task (this chat's work in progress: "
    "what was made or changed, ids, files, status, next steps; never saved, so leave it out).")
VAULT_SKILLS_FOLDER = "Skills"  # Skills/<name>.md = a skill page, Skills/<name>/ its bundle; internal
VAULT_SKILLS_STATE_FILE = ".skills.json"  # hidden per-owner record of installed built-in skill pages
# Chat plans as notes Plans/<title> <chat id8>.md
VAULT_PLANS_FOLDER = "Plans"
# Plan-mode drafts: <folder>/<chat id8>/ (Plans/ itself holds only chat plans, agent read-only)
PLAN_DRAFTS_FOLDER = "Plan drafts"
# "Send to wiki" for documents (src/documents/wiki.py)
VAULT_DOCUMENTS_FOLDER = "Documents"  # pages from documents
DOC_WIKI_MAX_IMAGES = 40  # per send
DOC_WIKI_MAX_IMAGE_BYTES = 15_000_000  # per image copied
DOC_WIKI_PDF_MAX_PAGES = 60  # scanned for figures
DOC_WIKI_PDF_TIMEOUT_S = 60  # child render limit
DOC_WIKI_PDF_MIN_FIGURE_SHARE = 0.04  # smaller figure skipped
DOC_WIKI_PDF_MIN_PATHS = 25  # paths = drawing
DOC_WIKI_CSV_MAX_ROWS = 300  # larger = fenced block
DOC_WIKI_MAX_CHARS = 2_000_000  # converted page
DOC_WIKI_MAX_INPUT_CHARS = 64_000_000  # input incl. data URIs
DOC_WIKI_TABLE_MAX_ROWS = 200  # bigger stay pipe tables
DOC_WIKI_TABLE_MAX_CELL_LINES = 40  # per cell
# Reference shelf (src/documents/reference.py): original PDF + per-page text + wiki card
REFERENCE_FOLDER = "Reference"  # Library > Documents folder
REFERENCE_CARD_KIND = "reference"  # card frontmatter kind
REFERENCE_KINDS = ("datasheet", "manual", "standard", "paper", "other")  # card ref_kind
REFERENCE_CARD_FOLDER = VAULT_INBOX_FOLDER  # dialog default card folder
REFERENCE_MAX_BYTES = 200_000_000  # one PDF
REFERENCE_TEXT_MAX_CHARS = 3_000_000  # stored page text
REFERENCE_THIN_PAGE_CHARS = 400  # less text on a page = looked at
REFERENCE_LOOK_PAGES = 8  # page renders per card pass (vision)
REFERENCE_PAGE_EXCERPT_CHARS = 600  # per page in the card prompt
REFERENCE_PROMPT_CHARS = 40_000  # all page excerpts
REFERENCE_MAP_ITEMS = 60  # page map lines
REFERENCE_RENDER_DIMENSION = 1024  # page render for the vision pass
REFERENCE_CARD_TOKENS = 2500  # card reply
REFERENCE_VISION_TOKENS = 500  # per page reply
REFERENCE_READ_PAGES = 40  # manage_documents read pages=
REFERENCE_OUTLINE_LABELS = 4  # MOC line page-map labels
REFERENCE_JOB_KEEP_SECONDS = 3600  # finished job progress kept
VAULT_HISTORY_KEEP_DAYS = 90  # Prune older
VAULT_HISTORY_MAX_PER_PAGE = 200  # per page
VAULT_HISTORY_PRUNE_SECONDS = 3600  # prune interval
# Vault search + metadata
VAULT_CHUNK_MAX_CHARS = 1500  # longer sections split
VAULT_SEARCH_FTS_CANDIDATES = 200  # FTS per query
VAULT_SEARCH_VEC_CANDIDATES = 50  # vector per query
VAULT_SEARCH_VEC_MIN_SCORE = 0.25  # min cosine
VAULT_SEARCH_RRF_K = 60  # RRF constant
VAULT_EMBED_ON_SEARCH = 64  # embedded during search
VAULT_EMBED_BATCH = 256  # per background tick
# Wiki recall per chat turn (src/vault/recall.py; setting wiki_recall). No hit / size cap.
WIKI_RECALL_CACHE = 32  # (owner, query) results kept
# per-turn recall (memories, wiki, entities, related); relevance decides, no budget
RECALL_QUERY_PREVIOUS_TURNS = 2  # earlier user messages added to the retrieval query
RECALL_QUERY_MAX_CHARS = 2000  # query cap; latest message first
SEARCH_QUERY_HISTORY_TURNS = 4  # earlier messages shown to the model that writes the chat web-search query
SEARCH_QUERY_HISTORY_TURN_CHARS = 500
RECALL_LATEST_WEIGHT = 1.0  # weighted RRF: list for the latest message
RECALL_PREVIOUS_WEIGHT = 0.5  # weighted RRF: list for the earlier turns
# Relevance floor for a thin latest message: items only the earlier turns found (the chat's topic)
RECALL_PREVIOUS_ONLY_MAX = 3
# per-turn recall budget (memories + entities + wiki + related inline; over = spill + pointer)
RECALL_TURN_BUDGET_TOKENS = 3000
# Retired summary carry heading; stripped from older summaries and from summarizer output, never written
LEGACY_MEMORY_CARRY_HEADING = "### Memories in use"
MEMORY_RRF_K = 60  # RRF constant, BM25 rank + vector rank
RELATED_HUB_DEGREE = 30  # links above this: hub, not listed or expanded
RELATED_SUMMARY_CHARS = 160  # per related line
# Shared re-index job (src/models/reindex_job.py)
REINDEX_WIKI_MAX_SECONDS = 1800  # wiki embed stop
# token-lean notebook retrieval (src/vault/knowledge.py)
VAULT_SEARCH_LIMIT = 8  # default; limit=0 = all
VAULT_SEARCH_INLINE_HITS = 2  # inlined top hits
VAULT_SEARCH_QUERY_CACHE = 128  # LRU
VAULT_READ_MAX_CHARS = 16_000  # longer = outline + first section
VAULT_MAP_MAX_CHARS = 6000  # ~1.5k tokens
VAULT_MAP_PAGES_PER_FOLDER = 6  # per folder
VAULT_MAP_CACHE_MAX = 64  # (owner, folder) maps kept
VAULT_ENRICH_INTERVAL_SECONDS = 300  # background pass
VAULT_ENRICH_PER_TICK = 3  # model calls per pass
VAULT_ENRICH_QUIET_MINUTES = 10  # recent edits deferred
VAULT_ENRICH_MIN_CHARS = 40  # shorter: no tags
VAULT_ENRICH_MAX_TAGS = 6
# Memories as list items on Memory/ pages (src/vault/memories.py)
VAULT_MEMORY_FOLDER = "Memory"
VAULT_MEMORY_TOMBSTONE_DAYS = 90  # source kept after removal; = page history (fold Undo)
# Atoms: one line each on Memory/Facts.md; a trusted rule goes to the Rules page (or the project page's ##
# Rules) at capture
MEMORY_KINDS = ("fact", "rule", "pref", "target")
MEMORY_OPERATOR_KINDS = ("rule", "pref")  # always on from the Rules page / project page, never recalled
MEMORY_FACTS_PAGE = "Facts"  # Memory/Facts.md
MEMORY_SUBJECT_MAX_CHARS = 120  # subject page title
# Where a memory came from (src/memory/sources.py); stored as entry field ``origin``
MEMORY_ORIGIN_LABELS = {
    "chat": "Chat", "automation": "Automation", "research": "Research", "skill": "Skill check",
    "manual": "Added by hand", "import": "Imported", "answer": "Question answer", "lookout": "Lookout",
    "note": "Note", "document": "Document", "page": "Wiki page", "unknown": "Unknown source",
}
MEMORY_ORIGIN_TITLE_CHARS = 120  # title snapshot kept with the memory
MEMORY_ORIGIN_UNKNOWN = "unknown"  # group key of memories that recorded no source
MEMORY_ORIGIN_DELETED_CHAT = "Deleted chat {id} ({date})"  # no title recoverable: short id + first capture date
MEMORY_ORIGIN_ID_CHARS = 8  # short chat id in that label (= workspace chat folder suffix)
# chat-only targets (scope ``chat:<sid>``): recalled only in that chat, expire, then wait for review
MEMORY_CHAT_TARGET_DAYS = 2  # default days until a chat-only target expires (setting memory_chat_target_days)
MEMORY_CHAT_TARGET_DAYS_MIN = 1
MEMORY_CHAT_TARGET_DAYS_MAX = 3
MEMORY_CHAT_SCOPE_SINCE = "2026-12-01"  # targets saved before this (chat-only scope did not exist) get one review
# What an atom is about (extractor JSON / manage_memory add ``about``; entry field ``about``)
MEMORY_ABOUT_CAPABILITY = "capability"  # how Outis, its tools or the app behave: rechecked after an app update
MEMORY_ABOUT_TASK = "task"  # this chat's work in progress: never saved
MEMORY_ABOUT_VALUES = ("user", "world", MEMORY_ABOUT_CAPABILITY, MEMORY_ABOUT_TASK)
# Entry field ``provenance`` {app, manual, evidence?}: versions at save + the turn's evidence ids
MEMORY_PROVENANCE_EVIDENCE_MAX = 8  # evidence ids kept per atom
MEMORY_VERSION_CHARS = 12  # app commit / manual build key prefix stored
MEMORY_RECHECK_NOTE = "saved before an app update: recheck"  # capability atom from an older app version
MEMORY_TARGET_REVIEW_MAX = 200  # rows per target review list
# Fold atoms into pages
MEMORY_FOLD_TRIES = 3  # runs without a place before an atom rests
MEMORY_FOLD_REST_DAYS = 14  # that rest (ends early when its text changes)
MEMORY_FOLD_FAILS_STOP = 3  # model calls failing in a row end the run
MEMORY_FOLD_HOME_ATOMS = 16  # second look: atoms per call
MEMORY_FOLD_HOME_PAGES = 400  # and page paths it may name
MEMORY_FOLD_BATCH_ATOMS = 8  # per model call
MEMORY_FOLD_CANDIDATES = 3  # pages searched per atom
MEMORY_FOLD_BATCH_PAGES = 6  # pages per model call
MEMORY_FOLD_SECTION_CHARS = 1500  # per page section shown
MEMORY_FOLD_LINE_CHARS = 400  # folded line
MEMORY_FOLD_REPLY_TOKENS = 2500
# Delete / Forget "still mentioned on <page>": a summary / was sentence holding this share of the atom's
# content words (at least MIN of them)
MEMORY_LEFTOVER_MATCH = 0.6
MEMORY_LEFTOVER_MIN_WORDS = 2
# Nightly rewrite regression check (src/vault/regression.py): a fact line is lost when no line after holds
# this share of its content words; kept when the page body still holds KEPT of them; between = unsure
REGRESSION_LINE_LOST = 0.34
REGRESSION_LINE_KEPT = 0.7
REGRESSION_LINE_MIN_WORDS = 3
REGRESSION_MIN_LENGTH_SHARE = 0.5  # after shorter than this share of before: unsure (judge, else kept)
REGRESSION_VOLATILE_PROPS = ("updated", "review", "review_note", "todo", "reviewed", "reviewed_hash", "source_hash",
                             "status")
REGRESSION_JUDGE_CHARS = 12_000  # per side sent to the judge
REGRESSION_JUDGE_TOKENS = 300
# review_by set by Lookout / System review lessons; Organise re-checks
MEMORY_EXTRACT_MAX_PER_CHAT = 3  # per pass
MEMORY_EXTRACT_ANSWER_TOKENS = 2048  # + thinking room
# Extract after N new messages (sessions.extracted_count)
MEMORY_EXTRACT_EVERY_MESSAGES = 4
MEMORY_EXTRACT_TRANSCRIPT_CHARS = 160_000  # ~40k tokens
# near-duplicate memories (src/memory/dedupe.py)
MEMORY_NEAR_DUP_TEXT = 0.8  # Jaccard
MEMORY_NEAR_DUP_VECTOR = 0.92  # cosine
MEMORY_CONFLICT_TEXT = 0.75  # opposite polarity
# same-order share of common words
MEMORY_DUP_ORDER_MIN = 0.8
# Model duplicate judge (src/memory/dedupe_judge.py)
DEDUPE_JUDGE_BATCH = 60  # per call
DEDUPE_JUDGE_MAX_CALLS = 8  # per run
DEDUPE_JUDGE_REPLY_TOKENS = 3000  # per call
DEDUPE_JUDGE_ITEM_CHARS = 600  # per line
DEDUPE_JUDGE_TEXT_MAX = 2000  # merged text max
MEMORY_DEDUPE_CANDIDATE_TEXT = 0.3
MEMORY_DEDUPE_CANDIDATE_VECTOR = 0.75
DEDUPE_NO_MODEL_NOTE = "no model — text match only"
# big-store dedupe candidate thresholds
MEMORY_DEDUPE_NEIGHBOURS = 3
MEMORY_DEDUPE_NEIGHBOUR_FLOOR = 0.55
MEMORY_DEDUPE_SIM_CELLS = 8000000  # Dedupe similarity cells per block (64 MB; bounds RAM)
MEMORY_DEDUPE_TOPIC_OVERLAP = 0.5
DEDUPE_TOPIC_BATCH = 150
DEDUPE_TOPIC_ITEM_CHARS = 200
DEDUPE_TOPIC_REPLY_TOKENS = 3000
ENTITY_DUP_NAME_SIMILAR = 0.82  # entity name likeness
ENTITY_DUP_SIMILAR_MAX_ROWS = 800  # above: exact rules only
# Notebook automations (src/automations/notebook_jobs.py)
NOTEBOOK_JOB_MAX_ROUNDS = 60  # per phase
NOTEBOOK_JOB_MAX_TOOL_CALLS = 160  # per phase
NOTEBOOK_JOB_TIMEOUT_SECONDS = 1800  # per phase
NOTEBOOK_JOB_STEPS_KEPT = 200  # progress lines
NOTEBOOK_JOB_MAX_CHATS = 5  # per filing run
NOTEBOOK_SWEEP_LOOKBACK_DAYS = 7  # sweep window
NOTEBOOK_SWEEP_MIN_NEW_MESSAGES = 2  # min unfiled
NOTEBOOK_EMAIL_MAX_CHARS = 30_000  # Per email job
NOTEBOOK_RESEARCH_MAX_CHARS = 30_000  # Per research job
NOTEBOOK_IMPORT_MAX_FILES = 500  # per import
NOTEBOOK_IMPORT_MAX_BYTES = 50_000_000  # unpacked total
NOTEBOOK_IMPORT_MAX_MEDIA_FILES = 5000  # Images / attachments per import
NOTEBOOK_IMPORT_MEDIA_MAX_BYTES = 500_000_000  # their unpacked total
NOTEBOOK_IMPORT_UPLOAD_MAX_BYTES = NOTEBOOK_IMPORT_MAX_BYTES + NOTEBOOK_IMPORT_MEDIA_MAX_BYTES  # upload total
NOTEBOOK_LINT_MAX_PAGES = 600  # per lint pass
NOTEBOOK_LINT_BIG_LINES = 300  # "oversized"
NOTEBOOK_LINT_DUP_SIMILARITY = 0.6  # near-duplicate overlap
NOTEBOOK_LINT_MINHASH_BANDS = 24  # near-duplicate candidates (bands x rows MinHash)
NOTEBOOK_LINT_MINHASH_ROWS = 2
NOTEBOOK_LINT_NEAR_DUP_MAX = 300  # pairs kept (total counted)
NOTEBOOK_LINT_ROUTE_ITEMS = 200  # GET /api/vault/lint: items per finding (counts whole)
NOTEBOOK_LINT_TYPO_SIMILARITY = 0.8  # Typo similarity
NOTEBOOK_LINT_TYPO_GAP = 0.05  # Second fuzzy match this close = both named
WIKI_NEW_LINK_HINTS_MAX = 8  # Write result: unresolved new links listed
NOTEBOOK_LINT_HUB_LINK_SHARE = 0.6  # linked-line share = hub
# Android share target
SHARE_TTL_SECONDS = 3600  # wait for choice
SHARE_MAX_FILES = 10
SHARE_MAX_FILE_BYTES = 25_000_000
SHARE_MAX_TOTAL_BYTES = 60_000_000  # whole request
SHARE_MAX_TEXT_CHARS = 100_000
SHARE_INBOX_FOLDER = VAULT_INBOX_FOLDER  # "Save to wiki" folder
SHARE_ACCEPT_TYPES = (
    "image/*", "application/pdf", "text/plain", "text/markdown", "text/csv", "text/html",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.oasis.opendocument.text", "application/epub+zip", "application/json",
)
# CSP for served user files; no scripts/fetches
FILE_SANDBOX_CSP = ("default-src 'none'; style-src 'unsafe-inline'; font-src data:; img-src data:; "
                    "sandbox")  # SVG visuals' embedded fonts / raster inside
# Automation wizard + research watches
AUTOMATION_WIZARD_TTL_HOURS = 24  # idle end
RESEARCH_WATCH_SEEN_MAX = 3000  # fingerprints per watch
RESEARCH_WATCH_DIGEST_MAX = 25  # per delivery
RESEARCH_WATCH_FREQUENCIES = ("daily", "weekly", "monthly")
# Automatic entity extraction (src/entities/extraction.py)
ENTITY_EXTRACT_MAX_PER_RUN = 6  # per reply
ENTITY_EXTRACT_MIN_CONFIDENCE = 0.7  # Min confidence
ENTITY_EXTRACT_SINGLE_MENTION_CONFIDENCE = 0.85  # single mention
ENTITY_EXTRACT_FACTS_PER_ENTITY = 5  # per entity
ENTITY_EXTRACT_TEXT_CHARS = 300  # per summary / fact
ENTITY_EXTRACT_MAX_TOKENS = 4096  # reasoning models think first
ENTITY_EXTRACT_CONTEXT_MESSAGES = 6  # messages read
ENTITY_EXTRACT_MESSAGE_CHARS = 2000  # per message
# Entity import/export (src/entities/export.py)
ENTITY_IMPORT_MAX = 5000  # per import
ENTITY_IMPORT_MAX_BYTES = 10_000_000  # per body
# Import bounds
ENTITY_IMPORT_MAX_RELATIONS = 20_000  # per import
ENTITY_IMPORT_MAX_LINKS = 20_000  # per import
ENTITY_ID_MAX_CHARS = 64  # odd/longer get new id
# read-only CardDAV book of owner's people; API token = password
CARDDAV_ROOT = "/carddav"  # principal + home
CARDDAV_BOOK = "people"  # <root>/<book>/
CARDDAV_TOKEN_SCOPE = "contacts:read"
CARDDAV_MAX_BODY_BYTES = 65_536  # request body cap
CARDDAV_TOKEN_TOUCH_SECONDS = 300  # last_used_at throttle
CARDDAV_TOKEN_NAME_MAX = 60  # phone password name
ENTITY_NOTIFY_MIN_SECONDS = 600  # per owner window
ENTITY_AUTO_ACCEPT_CHECK_SECONDS = 3600  # Leftover "new" -> confirmed pass, at most hourly per owner (reads trigger it)
# Extraction from Tasks / Notes on save
ENTITY_ITEM_EXTRACT_MIN_CHARS = 20  # shorter skipped
ENTITY_ITEM_EXTRACT_MAX_CHARS = 4000  # per item
ENTITY_ITEM_EXTRACT_MIN_SECONDS = 300  # per item window, if changed
ENTITY_ITEM_EXTRACT_MAX_PER_HOUR = 20  # per owner per hour
ENTITY_ITEM_TRACK_MAX = 5000  # per-item records kept
ENTITY_ITEM_TRACK_SECONDS = 86400  # record TTL
ENTITY_ITEM_EXTRACT_CONCURRENCY = 2  # concurrent; extra skipped
# Entity questions (src/entities/questions.py): extractor asks instead of guessing  kind wording shared by
# every prompt that makes entities
ENTITY_USERNAME_PROMPT = (
    "A username is kind identity, never person, also when it writes, helps or is thanked like a person: one made-up "
    "word nobody is called in real life (NightOwl42, mycoolusername, dark_wolf). Real name known too: the person "
    "under the real name and the identity, related identity_of; not known: only the identity, invent no person. "
    "Listed as a known person but clearly a username: still identity")
ENTITY_DEVICE_PROMPT = (
    "device = one appliance or piece of equipment the user owns and keeps going (boiler, car charger, printer, "
    "camera), named by make and model or the user's own name for it; not a product they only talk about, a part or "
    "a consumable; computers and servers are in Machines")
# Which entities background jobs save (one text for every job)
ENTITY_WANTED_PROMPT = (
    "a named person, org, group, place, service (a provider the user has an account with), online identity (the "
    "username as written), vehicle, device, domain or pet that is part of the user's life or work; not one mentioned only in "
    "passing, famous people or places, general things, works, topics, projects or events. " + ENTITY_USERNAME_PROMPT + " "
    + ENTITY_DEVICE_PROMPT)
ENTITY_UNSURE_PROMPT = (
    "unsure?: when who it is, its kind, whether it is a known entity of that name, or a key fact (e.g. their "
    "employer) is unclear, never guess: add {\"question\": one short question for the user, \"about\": "
    "kind|identity|merge|fact|other, \"options\"?: [2-4 short answers; a kind word (person, org, group, "
    "place, service, identity, vehicle, device, domain, pet), same, different, skip exactly where they fit], \"target\"?: the known entity's name a same / merge question is about, "
    "\"quote\"?: the words that raised it, copied exactly (short)}; the item then waits for the user's answer "
    "instead of being saved. Clear: no unsure."
)
ENTITY_QUESTION_ABOUT = ("kind", "identity", "merge", "fact", "other")
ENTITY_QUESTION_DIRECT = (*ENTITY_KINDS, "same", "different", "skip", "yes", "no", "not sure")  # options applied without a model call
ENTITY_CHECK_ABOUT = "check"  # "Is this right?" on an unconfirmed field / relation
ENTITY_QUESTION_TEXT_CHARS = 240  # question
ENTITY_QUESTION_OPTION_CHARS = 60
ENTITY_QUESTION_OPTIONS_MAX = 4
ENTITY_QUESTION_QUOTE_CHARS = 240  # context snippet per source
ENTITY_QUESTION_SOURCES_MAX = 10  # per question (count goes on)
ENTITY_QUESTION_ANSWER_CHARS = 4000  # free-text answer (= KNOWLEDGE_ANSWER_CHARS)
ENTITY_QUESTIONS_MAX_PENDING = 100  # above: new questions dropped
ENTITY_QUESTION_KEEP_DAYS = 120  # answered / skipped rows kept (> QUESTION_SKIP_SUPPRESS_DAYS); unsure never pruned
# Tell / Ask on items (src/items/talk.py)
ITEM_TALK_TYPES = ("entity", "memory", "skill", "task", "automation", "wiki", "persona",
                   "entity_question")  # entity_question: an entity question's model-read answer
ITEM_TALK_THREAD_MAX = 8  # exchanges kept per item (user + reply = one)
ITEM_TALK_TEXT_CHARS = 2000  # user text per send
ITEM_TALK_ANSWER_CHARS = 4000  # per answer (= KNOWLEDGE_ANSWER_CHARS)
ITEM_TALK_ITEM_CHARS = 6000  # item view in the prompt
ITEM_TALK_VALUE_CHARS = 4000  # one field value
ITEM_TALK_CHANGES_MAX = 12  # per reply
ITEM_TALK_QUESTIONS_MAX = 3  # per reply
ITEM_TALK_OPEN_MAX = 6  # open questions kept across rounds
ITEM_TALK_OPTIONS_MAX = 4  # per question
ITEM_TALK_REPLY_TOKENS = 1500
ITEM_TALK_STATUS_POLL_SECONDS = 0.25  # live phrase poll while the model works
ITEM_TALK_INTERVIEW_QUESTIONS = 2  # interview: questions per round
ITEM_TALK_SUMMARY_CHARS = 600  # interview: closing summary
# Item questions (src/items/questions.py): asked about memories / wiki pages, answered via Tell / Ask
ITEM_QUESTION_SOURCES = ("memory", "wiki", "project")  # item types that get questions; skills / tasks / automations: no trigger
ITEM_QUESTION_KINDS = ("conflict", "unconfirmed", "stale", "claim", "review", "proposal")  # pick order within a source
ITEM_QUESTIONS_PER_DAY = {"memory": 3, "wiki": 3, "project": 5}  # new questions per source per day
ITEM_QUESTION_UNCAPPED_PREFIX = "lift:"  # Lifting proposals: outside the per-day cap, not counted
ITEM_QUESTIONS_MAX_PENDING = 30  # all sources; above: nothing new asked
ITEM_QUESTION_STALE_DAYS = 180  # memory not written / confirmed this long = "still true?"
ITEM_QUESTION_SCAN_PAGES = 200  # wiki pages read per scan
ITEM_QUESTION_REVIEW_CLAIMS = 5  # open claims listed on a review-due page's question
ITEM_QUESTION_TEXT_CHARS = 240
ITEM_QUESTION_QUOTE_CHARS = 300
ITEM_QUESTION_TITLE_CHARS = 80  # item title in a question card
ITEM_QUESTION_ASK_QUOTE_CHARS = 180  # text quoted inside the question line
ITEM_QUESTION_KEEP_DAYS = 365  # answered / dismissed rows kept (no re-ask while the item is unchanged)
ITEM_QUESTION_PHRASE_TOKENS = 1200  # background phrasing call
ITEM_QUESTION_NOTIFY_MIN_SECONDS = 3600  # batched notice at most this often
# Page review chat (src/vault/page_review.py) + rewrite cards (src/vault/rewrites.py)
PAGE_REVIEW_KIND = "page_review"
PAGE_REVIEW_PAGE_CHARS = 24000  # page text in the late context block
PAGE_REVIEW_CLAIMS_MAX = 30  # {?claim?} lines listed
PAGE_REVIEW_BACKLINKS_MAX = 12
PAGE_REVIEW_ENTITIES_MAX = 12
PAGE_REVIEW_STALE_DAYS = 14  # older last message: offer a new chat
PAGE_REVIEW_CHAT_NAME = "Review: {title}"
FORMAT_REFINE_CHAT_NAME = "Format: {title}"  # A writing guide's review chat (Refine with Outis)
WIKI_REWRITE_OUTCOMES_MAX = 5  # latest proposals named to the model
WIKI_REWRITE_REASON_CHARS = 500
WIKI_REWRITE_MAX_CHARS = 200000  # proposed page text
WIKI_REWRITE_KEEP_DAYS = 30  # decided cards purged after
WIKI_REWRITE_EARLIER_HEADING = "Earlier"
# text_to_speech tool: text cap, audio kept per owner for playback
TTS_TOOL_MAX_CHARS = 4000
TTS_TOOL_TIMEOUT_SECONDS = 120
TTS_OUTPUT_DIR = os.path.join(DATA_DIR, "tts_output")
TTS_OUTPUT_MAX_AGE_DAYS = 30
# per-owner audio caps (oldest dropped); sweep interval
TTS_OUTPUT_MAX_FILES_PER_OWNER = 200
TTS_OUTPUT_MAX_BYTES_PER_OWNER = 200_000_000
TTS_OUTPUT_SWEEP_SECONDS = 3600
# Speech engines. Server providers: none (devices only) | local | endpoint:<id>
SPEECH_PROVIDER_NONE = "none"
STT_SERVER_PROVIDERS = (SPEECH_PROVIDER_NONE, "local")
TTS_SERVER_PROVIDERS = (SPEECH_PROVIDER_NONE, "local")
TTS_DEFAULT_VOICES = {"local": "af_heart", "endpoint": "alloy"}  # tts_voice "" = provider's own
SPEECH_ENGINES = ("auto", "device", "server")  # per-user / per-device choice
SPEECH_MIC_MODES = ("toggle", "hold")
SPEECH_PREF_KEY = "speech"  # /api/prefs/speech
STT_REQUEST_TIMEOUT_SECONDS = 120  # endpoint transcription call
TTS_REQUEST_TIMEOUT_SECONDS = 120
TTS_TEXT_MAX_CHARS = 5000  # one /api/tts/synthesize call; longer = 413
# Whisper language codes (faster-whisper / transformers.js); stt_language "" = detect
STT_LANGUAGE_CODES = (
    "af", "am", "ar", "as", "az", "ba", "be", "bg", "bn", "bo", "br", "bs", "ca", "cs", "cy", "da", "de", "el",
    "en", "es", "et", "eu", "fa", "fi", "fo", "fr", "gl", "gu", "ha", "haw", "he", "hi", "hr", "ht", "hu", "hy",
    "id", "is", "it", "ja", "jw", "ka", "kk", "km", "kn", "ko", "la", "lb", "ln", "lo", "lt", "lv", "mg", "mi",
    "mk", "ml", "mn", "mr", "ms", "mt", "my", "ne", "nl", "nn", "no", "oc", "pa", "pl", "ps", "pt", "ro", "ru",
    "sa", "sd", "si", "sk", "sl", "sn", "so", "sq", "sr", "su", "sv", "sw", "ta", "te", "tg", "th", "tk", "tl",
    "tr", "tt", "uk", "ur", "uz", "vi", "yi", "yo", "zh", "yue")
STT_VAD_FILTER_DEFAULT = True  # stt_vad_filter: dictation skips non-speech (Silero VAD, as transcribe_media)
# Onnxruntime telemetry (src/models/onnx_runtime.py). Its 1DS client calls Microsoft during inference unless
# this env var is 1 before the library loads. Bump the checked version only after re-running the egress probe
# on the new release.
ORT_TELEMETRY_ENV = "ORT_DISABLE_TELEMETRY"
ONNXRUNTIME_TELEMETRY_CHECKED = "1.30.0"
# Kokoro-82M (local TTS, Apache-2.0) on onnxruntime: the int8 "timestamped" ONNX export, whose durations
# output gives word times. Voice name's first letter = its language.
KOKORO_ONNX_REPO = "onnx-community/Kokoro-82M-v1.0-ONNX-timestamped"
KOKORO_ONNX_REVISION = "dd4401a9add81ac692d20e240d22ec9dda82cc29"
KOKORO_MODEL_FILE = "onnx/model_quantized.onnx"
# model + voices; the Docker image bakes them into /opt/outis-kokoro and sets OUTIS_KOKORO_DIR
KOKORO_DIR = os.environ.get("OUTIS_KOKORO_DIR", "").strip() or os.path.join(DATA_DIR, "models", "kokoro")
KOKORO_FETCH_COMMAND = "python scripts/ops/fetch_kokoro.py"
_kokoro_threads = os.environ.get("OUTIS_KOKORO_THREADS", "").strip()
KOKORO_THREADS = max(1, int(_kokoro_threads)) if _kokoro_threads.isdigit() else 4  # onnxruntime intra-op
KOKORO_SAMPLE_RATE = 24000
KOKORO_FRAME_SAMPLES = 600  # audio samples per unit of the durations output
KOKORO_MAX_TOKENS = 510  # phoneme ids per model run (voice tables have 510 rows)
# voice letter -> espeak-ng language. Japanese (j) and Chinese (z) voices are not offered: espeak-ng spells
# kanji as "Chinese letter" and drops the tone marks Kokoro was trained on.
KOKORO_ESPEAK_LANGS = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "p": "pt-br"}
KOKORO_DROPPED_LANGS = {"j": "Japanese", "z": "Chinese"}
# text normalisation per voice letter: decimal word; thousands separators between digit groups
KOKORO_DECIMAL_WORDS = {"a": "point", "b": "point", "e": "coma", "f": "virgule", "h": "दशमलव", "i": "virgola",
                        "p": "vírgula"}
KOKORO_THOUSANDS_SEPARATORS = {"a": ",", "b": ",", "h": ",", "e": ".", "f": ". \u00a0\u202f", "i": ".", "p": "."}
# English: currency sign before a number -> (one, many, hundredths)
KOKORO_EN_CURRENCY = {"£": ("pound", "pounds", "pence"), "$": ("dollar", "dollars", "cents"),
                      "€": ("euro", "euros", "cents")}
KOKORO_EN_ABBREVIATIONS = {
    "Dr.": "Doctor", "Mr.": "Mister", "Mrs.": "Missus", "Ms.": "Miz", "Prof.": "Professor", "St.": "Saint",
    "Jr.": "Junior", "Sr.": "Senior", "vs.": "versus", "etc.": "et cetera.", "e.g.": "for example",
    "i.e.": "that is", "approx.": "approximately", "Mt.": "Mount", "Rd.": "Road", "Ave.": "Avenue",
}
KOKORO_VOICES = (
    "af_heart", "af_alloy", "af_aoede", "af_bella", "af_jessica", "af_kore", "af_nicole", "af_nova", "af_river",
    "af_sarah", "af_sky", "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx",
    "am_puck", "am_santa", "bf_alice", "bf_emma", "bf_isabella", "bf_lily", "bm_daniel", "bm_fable",
    "bm_george", "bm_lewis", "ef_dora", "em_alex", "em_santa", "ff_siwis", "hf_alpha", "hf_beta", "hm_omega",
    "hm_psi", "if_sara", "im_nicola", "pf_dora", "pm_alex", "pm_santa",
)
# pinned files: path -> (bytes, sha256); fetched by scripts/ops/fetch_kokoro.py, baked by the Dockerfile
KOKORO_FILES = {
    "onnx/model_quantized.onnx": (92361055, "c0c02b3299fd97c34ea92a98e6d41eaa1a739c8f77bf685aac34bd7b34c1132c"),
    "voices/af_alloy.bin": (522240, "c4a6b876047fd7fb472edf4ebd63cfac7c3b958a7cae7c106e8f038ca6308c45"),
    "voices/af_aoede.bin": (522240, "4a004c33430762e2461eedb2013fad808ef4ab3121f5300f554476caf58d8361"),
    "voices/af_bella.bin": (522240, "f69d836209b78eb8c66e75e3cda491e26ea838a3674257e9d4e5703cbaf55c8b"),
    "voices/af_heart.bin": (522240, "d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b"),
    "voices/af_jessica.bin": (522240, "a240a5e3c15b43563d6e923bdca8ef5613a23471d9b77653694012435df23bd8"),
    "voices/af_kore.bin": (522240, "9be5221b6a941c04b561959b8ff0b06e809444dcc4ab7e75a7b23606f691819e"),
    "voices/af_nicole.bin": (522240, "cd2191ab31b914ed7b318416b0e4440fdf392ddad9106a060819aa600a64f59a"),
    "voices/af_nova.bin": (522240, "18778272caa0d0eebaea251c35fd635f038434f9eee5e691d02a174bd328414f"),
    "voices/af_river.bin": (522240, "00a2bcf82b1d86e8f19902ede58c65ccf6c0e43b44b7d74fad54e5d8933c9c30"),
    "voices/af_sarah.bin": (522240, "4409fbc125afabacc615d94db5398d847006a737b0247d6892b7a9a0007a2f0a"),
    "voices/af_sky.bin": (522240, "4435255c9744f3f31659e0d714ab7689bf65d9e77ec1cce060f083912614f0b9"),
    "voices/am_adam.bin": (522240, "162b035ed91cfc48b6046982184c645f72edcdd1b82843347f605d7bf7b15716"),
    "voices/am_echo.bin": (522240, "3968b92c3c4cd1c4416dbded36c13eaa388a90d5788d02a13e4d781f5f8cf3c3"),
    "voices/am_eric.bin": (522240, "e8b5be17edd1e3636901ce7598baafe2dc8dd8ff707a0c23bf9e461add7e2832"),
    "voices/am_fenrir.bin": (522240, "c27989f741f7ee34d273a39d8a595cc0837d35f5ced9a29b7cc162614616df43"),
    "voices/am_liam.bin": (522240, "52403be32fd047c6a44517cb0bcd6b134f2a18baa73e70ef41651e0eab921ade"),
    "voices/am_michael.bin": (522240, "1d1f21dd8da39c30705cd4c75d039d265e9bc4a2a93ed09bc9e1b1225eb95ba1"),
    "voices/am_onyx.bin": (522240, "da5d135b424164916d75a68ffb4c2abce3d7d5ccc82dd1ee6cf447ce286145e6"),
    "voices/am_puck.bin": (522240, "fcf73c989033e9233e0b98713eca600c8c74dcc1614b37009d5450ff4a2274a0"),
    "voices/am_santa.bin": (522240, "61150cf726ab6c5ed7a99f90a304f91f5a72c00c592e89ec94e5df11c319227a"),
    "voices/bf_alice.bin": (522240, "08afa6ba24da61ea5e8efa139e5aadc938d83f0a6da5a900adaf763ac1da5573"),
    "voices/bf_emma.bin": (522240, "669fe0647f9dd04fcab92f1439a40eeb4c8b4ab1f82e4996fe3d918ce4a63b73"),
    "voices/bf_isabella.bin": (522240, "3754352c4aaa46d17f27654ab7518d65b62ad6163a0f55a5f4330c2da2c4e94f"),
    "voices/bf_lily.bin": (522240, "5e0ee32ebe64a467124976b14e69590746f1c4ce41a12b587a50c862edfea335"),
    "voices/bm_daniel.bin": (522240, "6b3194bbceffb746733cbc22c8f593dd44e401a71d53895a2dca891bc595a1e8"),
    "voices/bm_fable.bin": (522240, "f889083196807b4adb15e9204252165f503b8d33d3982e681c52443c49d798f1"),
    "voices/bm_george.bin": (522240, "c4b235a4c1f2cd3b939fed08b899ce9385638b763f7b73a59616c4fc9bd6c9bc"),
    "voices/bm_lewis.bin": (522240, "b8f671cef828c30e66fdf0b0756a76bba58f6bb3398cbbf27058642acbcedb97"),
    "voices/ef_dora.bin": (522240, "f66ec66bd295acb18372e37008533a9a3228483ccd294e7538d5d9294ac9a532"),
    "voices/em_alex.bin": (522240, "27809e9eafdcbcfff90a3016c697568676531de2a2c39cee29c96c7bd6b83e95"),
    "voices/em_santa.bin": (522240, "ad43b774e1ca24d05c6161297d8aeb770ac3d29bb95daf516727af5f7d543683"),
    "voices/ff_siwis.bin": (522240, "a35f5675ad08948e326ae75fd0ea16ba5d0042e4f76b5f3d1df77d0a48c54861"),
    "voices/hf_alpha.bin": (522240, "040be6a4425411cc01fda5fd06693c76bfa78572632852bc8cda9c99232ffb56"),
    "voices/hf_beta.bin": (522240, "cd83ae0bb9b2e4e4fb92b4973bd8d1822ca0036d3c498bf4fc89aa8e33917cc7"),
    "voices/hm_omega.bin": (522240, "b02d9222d9ed00ce26b302173a862c2c93f96cc40b5c422b8d14910b9ff34137"),
    "voices/hm_psi.bin": (522240, "644daf88ba8aeb7bd08950bbdcd4453bb280864e49dc4df93fabc6be32e03f37"),
    "voices/if_sara.bin": (522240, "409b69248798fcdc2542330c76953d230710f19b057e59cb82fdc3c4cf71265c"),
    "voices/im_nicola.bin": (522240, "bc578e510d52a96d6940d46f12e96d7b3df00905dbea075113226d100e6e1ab0"),
    "voices/pf_dora.bin": (522240, "3da7b5b2d91847ebf5646f57631af6ececae3c29a89cd300f06edf9aa6cfe9ee"),
    "voices/pm_alex.bin": (522240, "0175c753f59c54e7fd5a995bedef0c5ff2fb67e0043dd3dcb2ae74ec2acbeb2a"),
    "voices/pm_santa.bin": (522240, "8b012db3185778afe2e45a62cbad69db73021774fe68dda634bcc748a982eede"),
}
KOKORO_VOCAB = {
    ";": 1, ":": 2, ",": 3, ".": 4, "!": 5, "?": 6, "—": 9, "…": 10, "\"": 11, "(": 12, ")": 13, "“": 14,
    "”": 15, " ": 16, "̃": 17, "ʣ": 18, "ʥ": 19, "ʦ": 20, "ʨ": 21, "ᵝ": 22, "ꭧ": 23, "A": 24, "I": 25, "O": 31,
    "Q": 33, "S": 35, "T": 36, "W": 39, "Y": 41, "ᵊ": 42, "a": 43, "b": 44, "c": 45, "d": 46, "e": 47, "f": 48,
    "h": 50, "i": 51, "j": 52, "k": 53, "l": 54, "m": 55, "n": 56, "o": 57, "p": 58, "q": 59, "r": 60, "s": 61,
    "t": 62, "u": 63, "v": 64, "w": 65, "x": 66, "y": 67, "z": 68, "ɑ": 69, "ɐ": 70, "ɒ": 71, "æ": 72, "β": 75,
    "ɔ": 76, "ɕ": 77, "ç": 78, "ɖ": 80, "ð": 81, "ʤ": 82, "ə": 83, "ɚ": 85, "ɛ": 86, "ɜ": 87, "ɟ": 90, "ɡ": 92,
    "ɥ": 99, "ɨ": 101, "ɪ": 102, "ʝ": 103, "ɯ": 110, "ɰ": 111, "ŋ": 112, "ɳ": 113, "ɲ": 114, "ɴ": 115, "ø": 116,
    "ɸ": 118, "θ": 119, "œ": 120, "ɹ": 123, "ɾ": 125, "ɻ": 126, "ʁ": 128, "ɽ": 129, "ʂ": 130, "ʃ": 131,
    "ʈ": 132, "ʧ": 133, "ʊ": 135, "ʋ": 136, "ʌ": 138, "ɣ": 139, "ɤ": 140, "χ": 142, "ʎ": 143, "ʒ": 147,
    "ʔ": 148, "ˈ": 156, "ˌ": 157, "ː": 158, "ʰ": 162, "ʲ": 164, "↓": 169, "→": 171, "↗": 172, "↘": 173,
    "ᵻ": 177,
}
KOKORO_IDLE_UNLOAD_SECONDS = 600
# Browser speech runtime + models: downloaded by an admin, served only from Outis.
SPEECH_ASSETS_DIR = os.path.join(DATA_DIR, "speech_assets")
SPEECH_ASSET_ROUTE = "/api/speech/assets"
SPEECH_DOWNLOAD_TIMEOUT_SECONDS = 60  # per read
SPEECH_DOWNLOAD_CHUNK = 1 << 20
SPEECH_NPM_REGISTRY = "https://registry.npmjs.org"
SPEECH_HF_BASE = "https://huggingface.co"
# npm runtime pieces: (package, version, tarball sha512 integrity, ((member, out name, size, sha256), ...))
SPEECH_RUNTIME_SOURCES = (
    ("@huggingface/transformers", "4.3.2",
     "sha512-V3+dqf3iWlRYJ9I9GreM3zGQd0lAXnnoPeddmkOQYWAEE4l/+Fi6p7tx/qVUJlKQgLXGim2W76rTOzz+eC0i7g==",
     (("package/dist/transformers.min.js", "transformers.min.js", 587917,
       "8b5a3171f8876bab2b1820a7d65eb87628e3d30bb5ea85b9dd398e76eb34decb"),
      ("package/dist/ort-wasm-simd-threaded.jsep.mjs", "ort-wasm-simd-threaded.jsep.mjs", 46851,
       "c2f80e915e9df63289788a99d434d8c4e00e64e9c1f030f4b80b022458dd2c99"),
      ("package/LICENSE", "LICENSE-transformers.txt", 11358,
       "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"))),
    ("onnxruntime-web", "1.31.0-dev.20260914-8d85527a0",
     "sha512-Iy7rtadoBgxS/LLvDr3QW38DB1PNXRnr0GJMcL0TAt7c9qjgVQl83UlGCVyeAnK2InpmW8Uc3PL8XIuqtDeF6g==",
     (("package/dist/ort-wasm-simd-threaded.asyncify.mjs", "ort-wasm-simd-threaded.asyncify.mjs", 53057,
       "0966b6105cd936744498aa60df7a22cbd47af3374dbc64a9ab561c08a71e3611"),
      ("package/dist/ort-wasm-simd-threaded.asyncify.wasm", "ort-wasm-simd-threaded.asyncify.wasm", 26861777,
       "49871f5a4409519797e127440868a6d1923339d9185907f301a5b2a1d90af082"),
      ("package/dist/ort-wasm-simd-threaded.jsep.wasm", "ort-wasm-simd-threaded.jsep.wasm", 28352885,
       "62ff86b2f2fa3a79eb87a7e4720e8ea9051942bf975f314181bf7dcef2feac06"),
      ("package/dist/ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.mjs", 24381,
       "c57ca56328877353a575e51bbca6f18450027d6c9bf2307a2cb2c41363b4de9f"),
      ("package/dist/ort-wasm-simd-threaded.wasm", "ort-wasm-simd-threaded.wasm", 14264838,
       "06ba057753da3847e4c24f02d91ab133455b0817c69a44993a9a53a2146df9e3"))),
)
SPEECH_RUNTIME_PACK = "runtime"
# In-browser STT models: id -> (label, HF repo, pinned revision, languages, ((path, size, sha256), ...))
SPEECH_STT_MODEL_PACKS = {
    "whisper-tiny": ("Whisper tiny (fastest, multilingual)", "onnx-community/whisper-tiny",
                     "ff4177021cc41f7db950912b73ea4fdf7d01d8e7", "multilingual", (
        ("config.json", 2243, "46aeea0a406afbeb563fc8e59ca10609203df4299af6a83f73752fef369efd2d"),
        ("generation_config.json", 3772, "f5c67e5a4f7102f8cb4d058bc95da276bbc19eeec997267c3bb0f25ef68facd1"),
        ("preprocessor_config.json", 339, "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d"),
        ("tokenizer.json", 2480466, "27fc476bfe7f17299480be2273fc0608e4d5a99aba2ab5dec5374b4482d1a566"),
        ("tokenizer_config.json", 282683, "2a4c4281cf9f51ac6ccc406fdc711a087afe6530f671fa7b80953edc498275ce"),
        ("onnx/encoder_model_quantized.onnx", 10124990, "2af4a414ca47aa30f61246017e5fe82b0a8d229281d1255ba666a2a7f6b84d19"),
        ("onnx/decoder_model_merged_quantized.onnx", 30719241, "25e807a962b6349356d0ea5d0dfe530b7e5bf0e2a484aeca0359d03143faddd3"),
    )),
    "whisper-base": ("Whisper base (better, multilingual)", "onnx-community/whisper-base",
                     "27a07b4b52b3a4c5886134bb4320e93e1a4bbc7c", "multilingual", (
        ("config.json", 2243, "f4d0608f7d918166da7edb3e188de5ef1bfe70d9802e785d271fd88111e9cf4b"),
        ("generation_config.json", 3832, "61070cf8de25b1e9256e8e102ded49d8d24a8369ed36ef84fdf21549e68125a0"),
        ("preprocessor_config.json", 339, "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d"),
        ("tokenizer.json", 2480466, "27fc476bfe7f17299480be2273fc0608e4d5a99aba2ab5dec5374b4482d1a566"),
        ("tokenizer_config.json", 282682, "2e036e4dbacfdeb7242c7d4ec4149f4a16e86026048f94d1637e3a8ee9c6a573"),
        ("onnx/encoder_model_quantized.onnx", 23201314, "5862993336bf33acd23736071aae2b32261d3b1b2f37780194460d4ef974dd46"),
        ("onnx/decoder_model_merged_quantized.onnx", 53693315, "fa3ef9902734ce5ae6f9ef2bdb2ba9a6c4b5785b09f4f420ce036573dc9d090b"),
    )),
    "moonshine-base": ("Moonshine base (fast, English only)", "onnx-community/moonshine-base-ONNX",
                       "b1e9b6aae3c3c7298f10c3798393fdf38e8fbbad", "en", (
        ("config.json", 922, "fab7241d1e9fc6c2370c4c6dfb5da79bb54d67ed9ab6b507ac51d29d2abe01d1"),
        ("generation_config.json", 147, "f9b3f711b57be7def2e50a8942f64f36ee0a55fad5b84ff93a687b6c5bcc1d44"),
        ("preprocessor_config.json", 128, "fa43a7017ef85cd1d0fba0d9aae77c8adb16990ae6f11115631f41ec5d8aa679"),
        ("tokenizer.json", 3761754, "7b913404bdd039af4756783218af4440bc07fb7d6d8258d677e34f95b3ec416f"),
        ("tokenizer_config.json", 135735, "edaee394565d428ea98a663ae7209cdcfeefc5585c42d7a570ff7c986df2cd15"),
        ("onnx/encoder_model_quantized.onnx", 20513063, "1dd9ab0a7f987113d30affcba5a068d11c8f90fa0223caa3e491ade431ad9751"),
        ("onnx/decoder_model_merged_quantized.onnx", 42498870, "cc9f3cd6698a369c6008b41aa60aa3fb3322e7f03c9bdf19d8e6b7200afca4f3"),
    )),
}
SPEECH_DEFAULT_DEVICE_STT_MODEL = "whisper-base"
# delegate_task: fresh-context sub-agent, subset of parent's tools
DELEGATE_MAX_DEPTH = 1  # no nested delegation
DELEGATE_MAX_ROUNDS = 8  # per run
DELEGATE_MAX_TOOL_CALLS = 20  # per run
# 0 = server default (fixed caps starved thinking models)
DELEGATE_MAX_TOKENS = 0  # 0 = server default
DELEGATE_TIMEOUT_SECONDS = 300  # per run
DELEGATE_TASK_MAX_CHARS = 64_000  # Hard guard only
DELEGATE_PROGRESS_LINES = 12  # shown in card
# Wakeups + helpers defaults
CHAT_NOTICE_WAIT_SECONDS = 1800  # server chat line waits this long for a running turn
CHAT_NOTICE_POLL_SECONDS = 0.5
WAKEUP_MAX_PENDING = 3  # per chat
WAKEUP_MAX_IDLE = 3  # idle streak: note, never stop
WAKEUP_MIN_DELAY_MINUTES = 1  # min delay
WAKEUP_MAX_DELAY_DAYS = 7  # max wait
WAKEUP_NOTE_MAX_CHARS = 600  # agent's note
WAKEUP_POLL_SECONDS = 15  # trigger poll
WAKEUP_BUSY_RETRY_SECONDS = 10  # busy-chat retry
WAKEUP_TICKET_TTL_SECONDS = 60  # one-time ticket
WAKEUP_FAILED_MAX = 3  # failure streak: note, never stop
WAKEUP_RETRY_SECONDS = 300  # errored turn retry
WAKEUP_UNDO_SECONDS = 60  # Cancelled chip restore
WAKEUP_REPEAT_MAX = 100  # when=turn_end repeat=N: typo guard, the run review is the real check
# Chat queue (src/agent/chat_queue.py)
QUEUE_POLL_SECONDS = 15  # runner sweep (kicked on turn end)
QUEUE_IDLE_POLL_SECONDS = 300  # Backstop with nothing queued (enqueue kicks)
QUEUE_BUSY_RETRY_SECONDS = 20  # chat busy at start: retry
QUEUE_RECENT_SHOWN = 30  # finished items listed
QUEUE_RESULT_CHARS = 400  # result preview on the row
QUEUE_TIME_WAKEUP_GRACE_MINUTES = 15  # time wakeup later than this: queue moves on
QUEUE_REQUEST_FIELDS = ("preset_id", "mode", "plan_state", "allow_web_search", "allow_bash", "use_web",
                        "workspace", "thinking_mode", "reasoning_effort", "selected_model",
                        "selected_endpoint_url", "selected_endpoint_id", "attachments", "refs",
                        "attachments_original")
HELPER_MAX_PARALLEL = 8  # live per chat (setting helper_max_parallel); the host's free slots and cache rule below it
HELPER_STEP_CHECK = 100  # steps between progress reviews (setting helper_step_check)
AUTONOMOUS_RUN_CHECK = 25  # runs in a row without the user before a review (setting autonomous_run_check)
IDLE_RUNS_CHECK = 3  # runs in a row without a call: the review comes now, once
# A helper of an automation run: hard limits
AUTOMATION_HELPER_MAX_ROUNDS = 30
AUTOMATION_HELPER_TIMEOUT_MINUTES = 30
AUTOMATION_HELPER_MAX_TOOL_CALLS = 100
PROGRESS_REVIEW_RETRY_SECONDS = 120  # reviewer gave no answer: asked again after
PROGRESS_REVIEW_ASK_USER_SECONDS = 900  # chat waits this long for its review: Needs you
PROGRESS_REVIEW_SLOW_RETRY_SECONDS = 900  # retry after that
PROGRESS_REVIEW_STEERS_MAX = 3  # steers in a row without a change: paused
PROGRESS_REVIEW_HISTORY = 5  # earlier verdicts shown to the reviewer
PROGRESS_REVIEW_FILES = 60  # changed workspace files listed to the reviewer
PROGRESS_REVIEW_WALK_MAX = 50_000
HELPER_CHECK_MAX_CHARS = 2000  # done-check of a helper
HELPER_STALL_SECONDS = 600  # no event: note, never stop
HELPER_STEPS_TAIL = 8  # steps on the row (card, lists)
HELPER_STEPS_PAGE = 150  # transcript steps per load
HELPER_MESSAGES_KEEP_DAYS = 14  # saved messages of an ended helper
HELPER_OPEN_RESULT_MAX_CHARS = 200_000  # tool result kept with an unfinished round
HELPER_HOST_RETRY_SECONDS = 60  # paused for its model host: next look
HELPER_ASK_FIRST_SECONDS = 120  # last model slot kept for the answer to a helper's question before a queued sibling
HELPER_BUNDLE_SECONDS = 300  # reports nothing waits for: held this long for the helpers still at work
HELPER_RETRY_SECONDS = (5, 20, 60)  # model call failed with the host up: waits before the next tries, then failed
EMPTY_ANSWER_RETRY_SECONDS = 3  # a chat turn whose model answered with nothing: asked once more after
HELPER_CACHE_ROOM_TOKENS = 32_000  # cache the main chat is counted with while it has none booked
HELPER_PROMPT_TOKENS = 8_000  # a new helper's system prompt, not built yet while it queues
HELPER_PAUSES_ASK_USER = 2  # paused this often in a row without progress: the user is asked too
HELPER_PAUSES_USER_ONLY = 3  # then only the user continues it
HELPER_PROGRESS_WRITE_SECONDS = 2.0  # row write throttle
HELPER_STEER_MAX_CHARS = 2000  # per steer message
HELPER_RESULT_STORE_MAX_CHARS = 200_000  # Server guard only
# Helper reply budget = server default; no report -> wrap-up call
HELPER_MAX_TOKENS = 0
HELPER_WRAPUP_TOKENS = 1500  # + thinking room
HELPER_WRAPUP_EVIDENCE_CHARS = 24_000  # newest kept
HELPER_WRAPUP_TIMEOUT_SECONDS = 120
HELPER_STEP_TEXT_CHARS = 20_000  # per step (storage guard)
HELPER_NAME_MAX_CHARS = 40  # goal name
AUTONOMY_STATUS_MAX_CHARS = 1600  # live status block; over it whole lines go, least needed first
AUTONOMY_STATUS_HELPERS = 6  # helpers named in it
# Chat goals (src/agent/goals.py)
GOAL_MAX_IDLE = 3  # turns without progress: note, never stop
GOAL_TEXT_MAX_CHARS = 4000  # stored goal text
GOAL_LINE_TEXT_CHARS = 240  # goal text in the status line
GOAL_LINE_FIELD_CHARS = 120  # remaining / next there
GOAL_LINE_REASON_CHARS = 500  # checker's reason there
GOAL_FAILED_ASK_USER = 3  # failed goal turns in a row (each tried twice) on a host that answers: Needs you
GOAL_FAILED_RETRY_SECONDS = 600  # wait before the next try, doubled per failure
SHUTDOWN_GRACE_SECONDS = 3  # open requests may still end this long; Docker kills after 10 s (Dockerfile, docker/host-network.yml)
HELPERS_SAVE_SECONDS = 3  # shutdown: helpers save where they are
TURNS_SAVE_SECONDS = 2  # shutdown: running answers save what there is
JOB_RESULT_TRIES = 8  # a background job's output is offered to a failing model this often, spaced like GOAL_FAILED_*
GOAL_FAILED_RETRY_MAX_SECONDS = 21_600
GOAL_HOST_POLL_SECONDS = 60  # goal paused for the model host: re-check it this often (wakeup runner)
# Plan that waits for Start (src/plans/brief.py)
BRIEF_TEXT_MAX_CHARS = 2000  # goal / done-check / brief field
BRIEF_LIST_MAX = 10  # items per brief list (scope, constraints, assumptions, risks)
BRIEF_ITEM_CHARS = 300  # one brief list item
BRIEF_NOTE_CHARS = 1600  # brief in the [Background] note
# Guided runs: a review or Restructure as a normal chat (src/projects/guided.py)
GUIDED_RUN_ORIGIN = "guided"  # wakeup origin of the user's Start / answers / Restart
GUIDED_HELPERS_SHOWN = 12
# Why a chat's own work is paused: the one source of these words (banner, run strip, status chips)
PAUSE_HEADS = {"goal": "Paused by you", "dropped": "Paused: you dropped the plan", "restart": "Paused after a restart",
               "review": "Paused: no real progress", "model": "Paused: the model's answers fail",
               "host": "Paused: the model host does not answer", "review_wait": "Waiting for the progress review"}
PAUSE_DROPPED_REASON = "You dropped the plan. Write what to change, or Continue."
GUIDED_CONTROL_LABELS = {"running": "Running", "sleeping": "Running", "waiting:question": "Waiting for you",
                         "waiting:start": "Waiting for you", **{f"paused:{k}": v for k, v in PAUSE_HEADS.items()},
                         "ended:goal_met": "Ended · goal met",
                         "ended:stopped": "Ended · stopped by you", "ended:server": "Ended · stopped"}
LEAD_CHATS_ENDED = "an update made this a normal chat; write a message to go on"
LEAD_RUNS_ENDED = "an update ended this run; Restart goes on where it was"
LEAD_BRIEF_LABELS = {"done_when": "Done when", "in_scope": "In scope", "out_scope": "Out of scope",
                     "constraints": "Constraints", "assumptions": "Assumptions", "risks": "Risks"}
LEAD_PLAN_STEP = "Carry out the plan, one area after the other"
# what earlier versions wrote (read by the converter only)
LEGACY_LEAD_STEP = "Carry out the brief: one step per area, a done-check each (update_steps)"
LEGACY_LEAD_GOAL, LEGACY_LEAD_DONE = "- Goal (lead brief): ", "- Done when (lead brief): "
LEGACY_LEAD_SOURCE, LEGACY_LEAD_TITLE = "project_lead", "Project lead: "
LEGACY_LEAD_START_TITLES = ("Project lead: new removals to approve", "Project lead: review brief ready",
                            "Project lead: proposal ready")
GUIDED_ACTION_LABELS = {"pause": "Pause", "resume": "Continue", "start": "Start", "answer": "Answer",
                        "restart": "Restart"}
GOAL_FIELD_MAX_CHARS = 300  # update_goal remaining / next / evidence
GOAL_CHECK_EVIDENCE_CHARS = 12_000  # checker's view of the turn
GOAL_RECORD_CHARS = 6000  # the server's own count beside it
GOAL_RECORD_NAMED = 12  # open items named in it, the rest counted
AUTONOMY_LOG_KEEP_DAYS = 30  # chat_autonomy_log rows
WAKEUP_KEEP_DAYS = 30  # finished chat_wakeups rows
HELPER_STEPS_KEEP_DAYS = 90  # transcript of an ended helper
LOOKOUT_AUTONOMY_CHECK_SECONDS = 300  # Lookout check interval
LOOKOUT_AUTONOMY_MIN_AGE_SECONDS = 600  # min run age
LOOKOUT_WATCH_RETRY_SECONDS = 30  # watch preempted by a chat (one-slot host): next try
IDLE_SLOT_SETTLE_SECONDS = 1.0  # idle-slot-only call: the one-slot gate free this long before it runs


def internal_api_base() -> str:
    """Loopback base: OUTIS_INTERNAL_BASE, else 127.0.0.1:$APP_PORT, else :7011."""
    override = os.environ.get("OUTIS_INTERNAL_BASE")
    if override:
        return override.rstrip("/")
    return f"http://127.0.0.1:{os.environ.get('APP_PORT', '7011')}"

# Throwaway title = junk only if body has <= N real chars
DOC_JUNK_TITLE_MAX_CHARS = 20
# autosaves merge into latest "Manual edit" version within window
DOC_VERSION_COALESCE_SECONDS = 600
# binary formats; text import gives garbage
DOC_BINARY_IMPORT_EXTS = (
    ".pptx", ".ppt", ".odp", ".epub", ".pages", ".key",
    ".numbers", ".zip", ".7z", ".rar", ".gz", ".tar", ".exe", ".dmg", ".iso",
)
# converted to DOCX via LibreOffice
DOC_OFFICE_IMPORT_EXTS = (".doc", ".odt", ".rtf")
# server-converted imports (.pptx/.epub/.html)
DOC_CONVERT_IMPORT_EXTS = (".pptx", ".epub", ".html", ".htm")
DOC_CONVERT_IMPORT_MAX_BYTES = 50 * 1024 * 1024
DOC_CONVERT_IMPORT_MAX_CHARS = 2_000_000
# LibreOffice limits (src/documents/office_convert.py)
OFFICE_CONVERT_MAX_PARALLEL = 2
OFFICE_CONVERT_MAX_WAITING = 8
OFFICE_CONVERT_TIMEOUT_SECONDS = 120
OFFICE_CONVERT_MEMORY_BYTES = 4 * 1024 * 1024 * 1024
OFFICE_CONVERT_CPU_SECONDS = 240
OFFICE_CONVERT_FILE_BYTES = 512 * 1024 * 1024
# Templates, ranked search, PDF export (src/documents/extras.py)
DOC_TEMPLATES_DIR = os.path.join(DATA_DIR, "document_templates")
DOC_TEMPLATES_PER_OWNER = 100
DOC_TEMPLATE_MAX_CHARS = 500_000
# candidate docs per query (LIKE prefilter)
DOC_SEARCH_SCAN_LIMIT = 500
DOC_SEARCH_SNIPPET_CHARS = 180
# mm (width, height), portrait
DOC_PDF_PAGE_SIZES = {"A4": (210, 297), "Letter": (216, 279), "Legal": (216, 356), "A5": (148, 210)}
DOC_PDF_MARGIN_MM_RANGE = (5, 50)
DOC_PDF_MARGIN_MM_DEFAULT = 20
# HTML for server PDF, images as data: URIs
DOC_PDF_MAX_HTML_BYTES = 25 * 1024 * 1024
# Largest inline raster (data: URI chars)
DOC_PDF_MAX_IMAGE_CHARS = 12 * 1024 * 1024
# Export embeds every shown image as data: URI
DOC_EXPORT_IMAGE_MAX_BYTES = 25 * 1024 * 1024  # per source read
DOC_EXPORT_IMAGE_MAX_SIDE = 2400  # px; larger scaled down
DOC_EXPORT_IMAGES_MAX = 200  # per export
DOC_EXPORT_IMAGES_TOTAL_BYTES = 80 * 1024 * 1024  # per export
DOC_EXPORT_REMOTE_IMAGES_MAX = 40  # remote fetches per export
DOC_EXPORT_IMAGE_FETCH_TIMEOUT = 10  # s per read
DOC_EXPORT_IMAGE_FETCH_DEADLINE = 20  # s per image incl. redirects
DOC_EXPORT_IMAGE_DPI = 96  # CSS px per inch
# Tallest research figure, mm (print CSS + export)
DOC_EXPORT_RESEARCH_FIGURE_MAX_MM = 95
# Comments + share links (src/documents/comments.py)
DOC_COMMENT_MAX_CHARS = 4000
DOC_COMMENT_QUOTE_MAX_CHARS = 500
DOC_COMMENT_CONTEXT_CHARS = 40
DOC_COMMENTS_PER_DOC_MAX = 1000
DOC_COMMENTS_FOR_AGENT_MAX = 20
# Comment thread as agent reads it; marked cut beyond
DOC_COMMENT_AGENT_BODY_CHARS = 8000
DOC_COMMENT_AGENT_REPLY_CHARS = 4000
DOC_COMMENT_AGENT_QUOTE_CHARS = 2000
DOC_SHARE_LINKS_PER_DOC_MAX = 20
DOC_SHARE_MAX_DAYS = 365
DOC_SHARE_TOKEN_BYTES = 32
DOC_SHARE_VIEWS_PER_MINUTE = 60  # per link + client
DOC_SHARE_GUEST_COMMENTS_PER_HOUR = 20  # per link + client
DOC_SHARE_GUEST_NAME_MAX_CHARS = 60
# share-page hardening
DOC_COMMENTS_GUEST_PER_DOC_MAX = 300  # per document
DOC_SHARE_IP_REQUESTS_PER_MINUTE = 120  # per client, all tokens
DOC_SHARE_RATE_MAX_KEYS = 20000  # LRU
DOC_SHARE_LAST_USED_WRITE_SECONDS = 60  # per link
DOC_SHARE_PUBLIC_COMMENTS_MAX = 200  # on public page
DOC_SHARE_EXPIRED_PURGE_DAYS = 30  # purge after
DOC_COMMENT_ANCHOR_CACHE_MAX = 2048  # per (text, comment)

# persona UI state: hidden built-ins, chat -> persona
PERSONA_HIDDEN_MAX = 500
PERSONA_SESSIONS_MAX = 2000
# Persona edit history (last N), icon choices, field limits
PERSONA_HISTORY_FILENAME = "persona_history.json"
PERSONA_HISTORY_FILE = os.path.join(DATA_DIR, PERSONA_HISTORY_FILENAME)
PERSONA_HISTORY_MAX = 10
PERSONA_ICONS = ("compass", "search", "terminal", "book", "mail", "list", "eye", "pen", "brush", "user")
PERSONA_NAME_MAX = 60
PERSONA_INTRO_MAX = 500
PERSONA_INSTRUCTIONS_MAX = 6000
PERSONA_SKILLS_MAX = 6
# Greeting, avoid, operating prompt mode in persona editor
PERSONA_GREETING_MAX = 300
PERSONA_AVOID_MAX = 500
PERSONA_OPERATING_PROMPT_MODES = ("inherit", "compact", "off")
# auto agent manual = compact below this window, local endpoints
COMPACT_MANUAL_CONTEXT_LIMIT = 32768
# Working style (static, own prompt untouched), switch hints, questionnaire
PERSONA_WORKING_STYLE_MAX = 1200
PERSONA_USE_WHEN_MAX = 400  # when Outis should switch to it
PERSONA_USE_WHEN_EXAMPLES_MAX = 4  # example requests
PERSONA_USE_WHEN_EXAMPLE_CHARS = 120
PERSONA_HAND_BACK_MAX = 300  # when it should hand back
PERSONA_ROSTER_LINE_CHARS = 260  # one persona in the switch roster
PERSONA_ROSTER_CACHE_MAX = 256  # cached rosters (owner x persona x edit)


# Remote MCP static headers
MCP_MAX_REQUEST_HEADERS = 16
MCP_MAX_HEADER_VALUE_CHARS = 8192

# MCP server extras (src/mcp_host/server_meta.py)
MCP_INSTRUCTIONS_MAX_CHARS = 8000  # one trusted server's initialize instructions in the prompt
MCP_RUN_ID_META_KEY = "outis_run_id"  # tools/call params._meta key
MCP_RUN_ID_HEADER = "X-Outis-Run-Id"  # same id as a request header (http / sse transports)
MCP_RUN_ID_MAX_CHARS = 200
MCP_MODULE_META_KEY = "module"  # tool _meta key grouping a big server's tools
MCP_MODULE_NAME_MAX_CHARS = 40
MCP_MODULE_EXPAND_MAX = 40  # request_tools mcp:<server>:<module> grants up to this many
MCP_MODULE_LIST_MAX = 40  # tool names per module line in the TOOL CATALOG
MCP_CHAT_USES = ("needed", "always", "user")  # mcp_servers.chat_use: agent connects it / every chat / only the user
MCP_LINE_LIST_MAX = 8  # tool names on a connected server's catalog line
MCP_CONNECT_LIST_MAX = 80  # tool names a connect answers with (tools without a module)
MCP_PURPOSE_MAX_CHARS = 100
MCP_PURPOSE_WORDS = 4  # of an untrusted server: words its tool names share
MCP_CONNECT_TIMEOUT_DEFAULT_S = 20  # setting mcp_connect_timeout_seconds
# What a stdio MCP server inherits (upper case); anything else goes into its own env field
MCP_STDIO_BASE_ENV = frozenset({
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "TERM", "PWD", "TZ", "LANG", "LANGUAGE", "TMPDIR", "TMP", "TEMP",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "NODE_EXTRA_CA_CERTS",
    "PYTHONUNBUFFERED", "PYTHONIOENCODING", "PYTHONUTF8", "DISPLAY", "WAYLAND_DISPLAY",
    "APPDATA", "LOCALAPPDATA", "USERPROFILE", "USERNAME", "HOMEDRIVE", "HOMEPATH", "PATHEXT", "COMSPEC", "WINDIR",
    "SYSTEMDRIVE", "SYSTEMROOT", "PROGRAMDATA", "PROGRAMFILES", "PROCESSOR_ARCHITECTURE",
})
MCP_STDIO_BASE_ENV_PREFIXES = ("LC_", "XDG_", "UV_", "NPM_CONFIG_", "PLAYWRIGHT_")
MCP_CONNECT_TIMEOUT_RANGE_S = (5, 300)

# Trust rule R1 for trusted MCP servers (src/mcp_host/policy.py)
MCP_POLICIES = ("read", "write", "ask", "off", "server_held")  # tool_policy answers (None = untrusted)
MCP_OVERRIDES = ("run", "ask", "off")  # MCP server card per-tool override; "off" = the disabled list
MCP_APPROVAL_META_KEY = "approval"  # tool _meta key; value MCP_APPROVAL_SERVER = server holds it
MCP_APPROVAL_SERVER = "server"
MCP_HELD_POLICY = "mcp_held"  # result "policy" of a held MCP call (core/tool_outcome: held)
MCP_HELD_TEXT_CHARS = 400  # summary / reason kept per held entry
MCP_HELD_KEEP_DAYS = 14  # held entries older than this drop out
MCP_HELD_MAX = 500  # entries kept in MCP_HELD_CALLS_FILE
# Outside content from places the owner controls (owner's (c)): R1 writes stay unattended after it
MCP_WATCHED_FOLDER_LABEL = "watched folder event"
MCP_RUN_DOCUMENTS_LABEL = "documents sent in this run request"
MCP_OWNER_CONTROLLED_SOURCES = frozenset({"own", "uploads", "watched_folder", "run_documents"})

# OSV check before npx/uvx/pipx MCP launch; MAL- advisory blocks
OSV_QUERY_URL = "https://api.osv.dev/v1/query"
NPM_REGISTRY_URL = "https://registry.npmjs.org"
PYPI_JSON_URL = "https://pypi.org/pypi"
MCP_OSV_TIMEOUT_SECONDS = 8
MCP_OSV_CACHE_TTL_SECONDS = 6 * 3600

# Skills editor extras. unused agent-authored skills "stale" after
SKILL_STALE_DAYS = 60
# "Looks like <skill>" threshold
SKILL_SIMILAR_THRESHOLD = 0.38
# Merge suggestions shown; skills per suggestion
SKILL_MERGE_SUGGESTIONS_MAX = 6
SKILL_MERGE_GROUP_MAX = 4
# Versions per skill; turn signal rows TTL
SKILL_HISTORY_MAX_PER_SKILL = 60
SKILL_TURN_MARKS_KEEP_DAYS = 30  # turn signals (deny / stop / regenerate / edit / tool_failure): post-use review, rule lifting
# Knowledge shown / used rows (src/vault/uses.py); = page history
KNOWLEDGE_USES_KEEP_DAYS = 90
KNOWLEDGE_COST_CHARS_PER_TOKEN = 4  # shown item cost (~tokens) in knowledge_uses: chars / this
# post-use skill review
SKILL_REVIEW_SIGNALS = ("tool_failure", "deny", "stop", "regenerate", "edit")  # structured, never parsed
SKILL_REVIEW_MAX_PATCHES = 3  # per review
SKILL_REVIEW_SKILL_CHARS = 6000  # per skill shown
SKILL_REVIEW_TIMEOUT_SECONDS = 180  # 27B needs room
SKILL_ACTION_CARDS_PER_MESSAGE = 6  # per answer
SKILL_TEST_CLEANUP_ROUNDS = 6
SKILL_TEST_CLEANUP_CALL_CHARS = 400  # per leftover call shown to the agent
# Wiki page `sources` list
PAGE_SOURCES_MAX = 12
PAGE_SOURCE_TITLE_CHARS = 120
SKILL_EXTRACT_TIMEOUT_SECONDS = 180  # One attempt
# What a skill is; every skill writer + the skill check (src/skills/quick_check.py)
SKILL_DEFINITION = (
    "A skill = a repeatable procedure run with tools that will come up again and that no listed skill (built-ins "
    "too) or wiki page covers. Not a skill: how the user works or what they prefer -> a rule or memory; how "
    "something is organised or works -> a wiki page; a one-off task -> nothing.")
SKILL_KNOWN_NAMES_MAX = 120  # existing skill names shown to a skill writer
SKILL_CHECK_RULE_CHARS = 300  # skill check: rule text
SKILL_CHECK_PAGE_CHARS = 3000  # skill check: wiki page text
# "From this chat": messages + chars each
SKILL_FROM_CHAT_MESSAGES = 16
SKILL_FROM_CHAT_MESSAGE_CHARS = 800
# Save as skill / /learn / /refine call timeout
SKILL_ACTION_TIMEOUT_SECONDS = 180
# Skill editor Assist
SKILL_ASSIST_INSTRUCTION_CHARS = 2000  # per request
SKILL_ASSIST_TURNS = 6  # history pairs
SKILL_ASSIST_MAX_REFS = 3  # references
SKILL_ASSIST_REF_CHARS = 3000  # per reference
SKILL_ASSIST_REPLY_TOKENS = 3000
SKILL_ASSIST_TIMEOUT_SECONDS = 120

# Draft cards in chat; pending until answered unless pending_expiry_days
DRAFT_MAX_PENDING_PER_OWNER = 200
DRAFT_CONTEXT_MAX_NOTES = 5  # notes per turn
DRAFT_UNDO_SECONDS = 86400  # Undo window
MESSAGE_UNDO_SECONDS = 600  # Deleted message Undo
MESSAGE_UNDO_FILE = os.path.join(DATA_DIR, "message_undo.json")  # held rows, survive restart
DRAFT_SKIP_TTL_SECONDS = 30 * 86400  # skip scopes expire
DRAFT_SAVING_STALE_SECONDS = 600  # crashed save -> pending
DRAFT_PURGE_RESOLVED_DAYS = 30  # purge after
# "big" thresholds
DRAFT_BIG_FIELDS = 3  # fields
DRAFT_BIG_LINES = 20  # changed lines
DRAFT_BIG_MIN_LINES = 5  # or this + half the text
DRAFT_CARD_TEXT_CHARS = 20000  # preview; documents clipped

# "Review for updates"
REVIEW_MAX_OBJECTS = 25  # per job
REVIEW_MAX_OUTPUT_TOKENS = 2500  # per rewrite
REVIEW_TIMEOUT_SECONDS = 180  # per call
REVIEW_OBJECT_CHARS = 12000  # longer not reviewed
REVIEW_PROMPT_OVERHEAD_TOKENS = 1400  # for cost estimate
DRAFT_NOTE_NAME_CHARS = 60  # clipped in notes
CARD_REASON_MAX_CHARS = 500  # Reject/Discard/Deny reason

# request_tools per-turn limits
TOOL_REQUEST_MAX_CALLS = 12
TOOL_REQUEST_MAX_TOOLS = 48
MODEL_SELECTION_PREFETCH_MAX = 2
# Tools kept granted per chat (oldest dropped)
CHAT_TOOL_GRANTS_MAX = 48
# Compact tool descriptions by default (src/tools/detail.py)
TOOL_COMPACT_DESC_CHARS = 160  # first sentence, capped
TOOL_COMPACT_PARAM_CHARS = 70  # per required param
# Shorter optional params; trivial or name-only dropped (value lists kept)
TOOL_COMPACT_OPTIONAL_PARAM_CHARS = 40
TOOL_COMPACT_TRIVIAL_CHARS = 12
# Category expansion cap, else refused with names; expanded = compact
TOOL_REQUEST_EXPAND_MAX = 16
TOOL_USAGE_MAX_CHARS = 6000  # full usage in note
# Tools every turn may run; model-mode base adds request_tools
BASE_TURN_TOOLS = PLAN_TOOLS | frozenset({"ask_user",
                             "propose_plan",
                             "suggest_persona",
                             "ask_lookout",
                             "update_goal"})
# use_tool = fixed tools[] entry running granted tools (src/tools/use_tool.py)
MODEL_SELECTION_BASE_TOOLS = BASE_TURN_TOOLS | {"request_tools", "use_tool"}
# Tools no switch turns off (agent needs them to talk to the user)
ALWAYS_ON_TOOLS = frozenset({"ask_user", "request_tools", "use_tool"}) | PLAN_TOOLS
# Internal app writes that never go to the approval reviewer nor wait for a card, also after outside content.
# The one list for both gates: the chat-turn review tier and the auto-review gate. Tool -> actions (None =
# every action: authority class "direct", like update_steps). Each listed action has Undo (undo run, inverse
# action, Trash) or page history, or only moves a review's walk state. Never: non-undoable deletes, anything
# leaving the app, config / security, automations, skills. Plan mode, automation tool selection and arming
# unchanged; task tools only while TickTick is a trusted source.
REVIEWER_EXEMPT_ACTIONS = {
    "manage_review": None,  # wiki review
    "manage_project": frozenset({"update_main", "recap", "file_to_wiki",
                                 "create", "update_card", "update_section",  # one Undo run each (compose.undo_*)
                                 "link", "tags",  # Link / tags undone by unlink / tags
                                 "log", "propose_pull"}),  # Log entry (page history); a proposal waits for the user
    "change_task": frozenset({"add", "update", "complete", "wont_do", "reopen", "check_item", "uncheck_item",
                              "delete"}),  # to Trash, restorable
    "organise_tasks": frozenset({"bulk_update", "create_list", "update_list", "update_folder", "delete_folder",
                                 "save_filter", "delete_filter", "plan_day"}),  # delete_list stays reviewed
    # entity tools: undoable page edits, Undo run each, restorable
    "change_entity": frozenset({"add", "update", "delete", "archive", "merge", "to_wiki", "extract"}),
    "entity_facts": frozenset({"add_fact", "edit_fact", "remove_fact", "move_fact", "add_alias", "remove_alias"}),
    "link_entities": frozenset({"relate", "unrelate", "link", "unlink"}),
    "manage_research": frozenset({"draft", "pin", "unpin", "archive", "unarchive", "set_source",
                                  "delete"}),  # not revise: web
    "manage_documents": frozenset({"comment_resolve", "comment_reopen", "bulk_move", "to_wiki", "import",
                                   "comment_reply",  # only while unshared: a live share link makes it outward
                                   "delete"}),
    "manage_session": frozenset({"important", "unimportant", "archive", "unarchive", "rename", "delete"}),
    "manage_memory": frozenset({"add", "edit", "fold", "dedupe"}),
    # wiki open items: one vault job + undo run each (schedule: + new task to Trash); unschedule: task to
    # Trash
    "manage_open_items": frozenset({"tick", "untick", "answer", "move", "schedule", "unschedule"}),
    "manage_gallery": frozenset({"create", "add", "remove",  # album membership; files follow (album folders)
                                 "trash"}),  # images to Trash, one undo run restores them
    # Video tools: edit list versions + new Gallery files; renders run app-built ffmpeg in the sandbox
    "edit_video": frozenset({"save", "open"}),
    "render_video": frozenset({"render", "cancel", "thumbnail"}),
    # Storyboard versions, each kept in its history (restore puts one back)
    "manage_storyboard": frozenset({"new", "seed", "update", "save", "restore", "save_as", "duplicate", "rename", "delete", "undelete", "refresh_preview"}),
    # wiki tools: page history + job Undo; propose_rewrite reviews itself
    "write_wiki": frozenset({"write", "append", "set_props", "link", "merge", "propose_rewrite"}),
    "organise_wiki": frozenset({"move", "restore", "bulk_tag", "bulk_move", "retarget", "tidy", "attach", "rehome"}),
    "file_to_wiki": frozenset({"file_chat", "file_email", "file_research"}),
    "wiki_canvas": frozenset({"canvas_edit"}),
    # new files / versions, Trash or version history; drafts are never sent
    **{tool: None for tool in ("create_document", "edit_document", "update_document", "suggest_document",
                               "create_session", *VISUAL_TOOLS, "draft_email", "draft_email_reply",
                               "download_attachment", "extract_archive")},
    # look / navigation only; capability changes reviewed
    "ui_control": frozenset({"set_theme", "create_theme", "get_theme", "set_layout", "open_panel",
                             "highlight", "clear_highlight", "get_toggles"}),
}
# bash/python always offered compactly when executable
MODEL_SELECTION_CORE_EXEC_TOOLS = frozenset({"bash", "python"})
# A grant brings the tools its usual workflow needs (visual specs go to a file first)
TOOL_GRANT_COMPANIONS = {tool: ("write_file",) for tool in VISUAL_MAKE_TOOLS}
PERSONA_AUTO_SWITCH_MODES = ("off", "suggest", "auto")
PERSONA_SWITCH_PINGPONG_TURNS = 3  # No A->B->A within N turns
PERSONA_HANDOFF_MIN_MESSAGES = 4  # No recap for shorter chats
PERSONA_HANDOFF_RECAP_WORDS = 200  # Floor; longer chats more
PERSONA_HANDOFF_BUDGET_FLOOR = 300  # tokens; ~12% of chat, clamped
PERSONA_HANDOFF_BUDGET_CAP = 16000
# Lookout. Feature names never extracted as entities; lowercase.
OUTIS_FEATURE_NAMES = frozenset({
    "lookout", "lookout system review", "system review", "automations", "automation wizard",
    "entities", "wiki", "deep research", "personas", "persona chooser",
    "plan mode", "plan cards", "draft cards", "needs you", "trust review",
    "sub-agents", "sub-agent", "delegate_task", "continuations", "wakeups",
    "top bar", "stripe", "wizards", "starter gallery",
    "agent tools", "request_tools", "ask_lookout", "set_delivery", "send_user", "continue_later",
    *AUTOMATION_TOOLS, *TASK_TOOLS, *WIKI_TOOLS, *ENTITY_TOOLS,
})
# Features that are ordinary words; match exact capitalisation only
OUTIS_FEATURE_NAMES_CASED = frozenset({"Housekeeping", "Organise", "Organise harvest", "Tidy"})
LOOKOUT_DIR = os.path.join(DATA_DIR, "lookout")
LOOKOUT_EVERY_CHOICES = (1, 2, 3, 4, 5)  # user turns between reviews; 1 = every
# Notes injected into running turn at step boundary
LOOKOUT_INTERRUPT_MODES = ("off", "important", "all")  # lookout_interrupt
LOOKOUT_EVERY_DEFAULT = 1  # Every message
LOOKOUT_INTERRUPT_DEFAULT = "all"  # All notes injected
LOOKOUT_INTERRUPTS_PER_TURN = 2  # default lookout_interrupts_per_turn
LOOKOUT_INTERRUPTS_PER_TURN_MAX = 10  # Setting max
# Light pre-turn pass (lookout_first_answer) + mid-turn review
LOOKOUT_FIRST_ANSWER_MODES = ("off", "quick")  # lookout_first_answer
LOOKOUT_FIRST_ANSWER_DEFAULT = "quick"
LOOKOUT_FIRST_WAIT_SECONDS = 4.0  # round 1 wait from message save
LOOKOUT_FIRST_TIMEOUT_SECONDS = 20  # one no-tool call
LOOKOUT_FIRST_MAX_TOKENS = 300  # small output
LOOKOUT_FIRST_INPUT_CHARS = 8000  # transcript cap
LOOKOUT_MIDTURN_ROUND = 3  # after rounds 1-2
LOOKOUT_MIDTURN_EFFECT_GAP = 2  # Later looks after a round that wrote / rendered / sent, >= N rounds apart
LOOKOUT_MIDTURN_LOOKS_MAX = 4  # mid-turn looks per turn (round 3 + effect looks)
# Review of the finished turn while the chat is idle, notes ready for the next turn's round 1
LOOKOUT_POST_TURN_DELAY_SECONDS = 6.0  # idle this long after the save before it starts
LOOKOUT_POST_TURN_MIN_CHARS = 1500  # a tool-free answer shorter than this has nothing to review
# "still holds?" check of a note delivered after steps / a user message newer than its look
LOOKOUT_HOLDS_TIMEOUT_SECONDS = 8.0  # one short no-tool call; past it the app-made line only
LOOKOUT_HOLDS_PRETURN_SECONDS = 4.0  # same, before a new turn starts (the user waits)
LOOKOUT_HOLDS_MAX_TOKENS = 300
LOOKOUT_HOLDS_INPUT_CHARS = 6000  # steps + user message shown to it
LOOKOUT_HOLDS_STEP_CHARS = 300  # per step's result
LOOKOUT_HOLDS_WHY_MAX = 200  # its one-line reason
LOOKOUT_BEFORE_MAX = 60  # a note's "before" (the next action it concerns)
LOOKOUT_SETTLED_SHOWN = 4  # settled notes listed in the agent's one summary block (rest: "+N more")
LOOKOUT_SETTLED_LINE_CHARS = 140  # per settled note in that block
LOOKOUT_NOTE_FOLLOWUP_SHOWN = 8  # earlier notes with what the agent did next, per check
LOOKOUT_BUSY_TICK_MS = 1500  # browser tick after start
LOOKOUT_VIEW_MAX = 600  # short opinion
LOOKOUT_IDLE_DELAY_MS = 4000  # browser wait after end
LOOKOUT_MAX_SUGGESTIONS = 5
LOOKOUT_KINDS = ("hint", "memory", "skill", "persona", "file_chat", "task", "check", "lesson")
# Lesson cards (src/lookout/lessons.py)
LOOKOUT_LESSON_MODES = ("on", "problems")  # off = the Lesson feedback type
LOOKOUT_LESSON_DEFAULT = "on"
LOOKOUT_SAVED_SHOWN = 5  # Lookout's own saves listed with Open / Undo per chat
LOOKOUT_LESSON_KINDS = ("problem", "pattern", "approach", "preference", "shortcut")
LOOKOUT_LESSON_TARGETS = ("memory", "entity", "wiki", "skill")
LOOKOUT_LESSON_FIND_MAX = 1200  # quoted text + replacement
LOOKOUT_LESSON_SAVE_STALE = 120  # seconds Save holds card
# Claim checks (src/lookout/claims.py); "other" never verifiable
LOOKOUT_CLAIM_TYPES = ("page", "file", "task", "automation", "image", "other")  # image = Gallery item
LOOKOUT_CLAIM_REF_MIN = 4  # shorter refs never evidence
LOOKOUT_TOLD_SHOWN = 4  # "I told the agent" lines
LOOKOUT_AGENT_NOTE_KINDS = ("hint", "check")  # for main agent
LOOKOUT_MAX_ROUNDS = 8  # read-only rounds
LOOKOUT_MAX_TOOL_CALLS = 16
LOOKOUT_TIMEOUT_SECONDS = 240
LOOKOUT_MAX_TURNS = 24  # span messages
LOOKOUT_INPUT_CHARS = 24000  # transcript cap
# per-part transcript sizes; cuts marked "[view cut: ...]"
LOOKOUT_VIEW_MESSAGE_CHARS = 4000  # per message
LOOKOUT_VIEW_TOOL_ARGS_CHARS = 600  # per tool args
LOOKOUT_VIEW_TOOL_OUTPUT_CHARS = 1200  # per tool result
LOOKOUT_TEXT_MAX = 400
LOOKOUT_TASK_LISTS_MAX = 40  # task lists a Lookout task card offers (Inbox first)
LOOKOUT_REASON_MAX = 240
LOOKOUT_BASED_ON_MAX = 160  # A note's "based on" line (what Lookout saw)
LOOKOUT_NOTES_MAX = 1200
LOOKOUT_MAX_TOKENS = 4000
# Review JSON must carry one of these keys (tool-call args are no review)
LOOKOUT_REVIEW_KEYS = ("view", "notes", "suggestions", "update", "withdraw")
LOOKOUT_PANE_KEYS = ("view", "answer", "suggestions", "update", "withdraw")
# Fit prompt + reply into Lookout model's window (known window only)
LOOKOUT_FIT_CHARS_PER_TOKEN = 3  # conservative estimate
LOOKOUT_FIT_FIXED_TOKENS = 7000  # frame, lists, tool docs, tool rounds
LOOKOUT_FIT_REPLY_SHARE = 0.25  # reply at most this share of window
LOOKOUT_FIT_MIN_REPLY = 1024
LOOKOUT_FIT_MIN_SCALE = 0.1  # floor for scaled context budgets
LOOKOUT_FOLLOWUP_TOOL_CHARS = 6000  # tool results in no-tool JSON follow-up
LOOKOUT_KEEP_SUGGESTIONS = 60  # per chat, oldest settled dropped
LOOKOUT_STALE_SECONDS = 600  # longer "running" = dead
# saved-message chat busy until stream registers
LOOKOUT_TURN_START_SECONDS = 30
# content-word share marking repeat cards / covered mid-turn notes (dropped)
LOOKOUT_SIMILAR_TEXT = 0.6
# Cosine for same-meaning cards
LOOKOUT_SIMILAR_VECTOR = 0.8
# model-free fallback: >= 2 shared key entities + this word share
LOOKOUT_SIMILAR_ENTITY_TEXT = 0.45
LOOKOUT_QUICK_CONTEXT = 2  # quick-pass notes passed on
LOOKOUT_OFFERED_SHOWN = 20  # Earlier cards listed per review
# Lookout's own append-only conversation per subject (src/lookout/convo.py)
LOOKOUT_CONVO_VERSION = 1  # stored shape; other = fresh start
LOOKOUT_CONVO_SUBDIR = "convos"  # logs beside the state they belong to (chat: LOOKOUT_DIR, pane: LOOKOUT_PANE_DIR)
LOOKOUT_HISTORY_MAX_CHARS = 90000  # own history past this (x fit scale) = fresh start
LOOKOUT_PANE_CONVOS_KEPT = 8  # pane subjects kept per user, oldest dropped
LOOKOUT_EVENT_TEXT_CHARS = 160  # card text in "since your last check" lines
LOOKOUT_VECTOR_CACHE = 256  # per process
# direct asks (ask_lookout, tray Ask box)
LOOKOUT_ASK_TIMEOUT_SECONDS = 120
LOOKOUT_ASK_QUESTION_MAX = 1000
LOOKOUT_ASK_ANSWER_MAX = 3000
LOOKOUT_ANSWER_KIND = "answer"  # user question card
# Lookout on focused pane (src/lookout/pane.py)
LOOKOUT_PANE_DIR = os.path.join(LOOKOUT_DIR, "panes")  # JSON per user
LOOKOUT_CONVO_DIR = os.path.join(LOOKOUT_DIR, LOOKOUT_CONVO_SUBDIR)  # Chat Lookout logs, JSON per chat
LOOKOUT_PANE_KINDS = ("tip", "pointer", "action")
LOOKOUT_PANE_MAX_SUGGESTIONS = 4
LOOKOUT_PANE_KEEP = 40  # per user; actions wait
LOOKOUT_PANE_PRIOR_SHOWN = 12  # Earlier same-area cards in prompt, per list
LOOKOUT_PANE_READ_CHARS = 32000  # per read
LOOKOUT_PANE_DATA_CHARS = 64000  # all reads
LOOKOUT_PANE_MANUAL_CHARS = 6000  # Pane area guide (manual sections)
# Lookout pre-loaded context (src/lookout/context.py); quick pass gets the small slice
LOOKOUT_CONTEXT_QUERY_CHARS = 600  # query from latest turns
LOOKOUT_MEMORY_CHARS = 10000  # memories block
LOOKOUT_MEMORY_LINE_CHARS = 400  # per memory
LOOKOUT_MEMORY_PROFILE_SHARE = 0.4  # always-on lines (summary, rules) at most this share
LOOKOUT_MEMORY_FLOOR_SCALE = 0.5  # x main-turn score floors: wider recall
LOOKOUT_WIKI_HITS = 5  # wiki pages pre-loaded
LOOKOUT_WIKI_CHARS = 6000  # wiki block
LOOKOUT_WIKI_HIT_CHARS = 1500  # per page section
LOOKOUT_MANUAL_SECTIONS = 3  # manual sections by relevance
LOOKOUT_MANUAL_CHARS = 4000  # manual block
LOOKOUT_CONTEXT_SECONDS = 8.0  # context load cap
LOOKOUT_FIRST_MEMORY_CHARS = 2500  # quick pass
LOOKOUT_FIRST_WIKI_HITS = 2
LOOKOUT_FIRST_WIKI_CHARS = 1500
LOOKOUT_FIRST_CONTEXT_SECONDS = 1.5
# lookout_context_tasks: open tasks + upcoming subscribed events matching the chat
LOOKOUT_TASKS_CHARS = 3000  # tasks block
LOOKOUT_TASKS_DAYS = 14  # subscribed events this far ahead
LOOKOUT_TASKS_MIN_SCORE = 0.25  # calibrated meaning floor (as wiki vectors)
# Card "open" links; kinds with an in-app opener
LOOKOUT_OPEN_KINDS = ("wiki", "document", "automation", "task", "entity", "memory", "chat", "project",
                      "setting", "note")
LOOKOUT_OPEN_ID_MAX = 300
WIZARD_MANUAL_CHARS = 1200  # Wizard manual section
LOOKOUT_PANE_VIEW_MAX = 1500
LOOKOUT_PANE_ARGS_MAX = 2000  # action JSON args
LOOKOUT_PANE_TIMEOUT_SECONDS = 150
# Lookout result queued as note for another chat
LOOKOUT_SEND_TEXT_MAX = 4000  # per note
LOOKOUT_QUEUE_MAX = 12  # per chat, oldest dropped
LOOKOUT_PANE_VIEWS_KEEP = 20  # per user
LOOKOUT_CHIP_TEXT_MAX = 200  # composer chip
# Settings > Lookout (src/lookout/config.py)
LOOKOUT_EVERY_OFF = 0  # 0 = no auto reviews
LOOKOUT_PROMPT_MODES = ("chat", "pane", "ask")  # one prompt per mode
LOOKOUT_INSTRUCTIONS_MAX = 2000  # per mode
LOOKOUT_META_DIR = os.path.join(LOOKOUT_DIR, "meta")  # not a chat file
LOOKOUT_INSTRUCTIONS_HISTORY_FILE = os.path.join(LOOKOUT_META_DIR, "instructions_history.json")
LOOKOUT_INSTRUCTIONS_HISTORY_KEEP = 10  # per mode
LOOKOUT_LABEL_MAX = 40  # card label
# setting key -> (default, min, max)
LOOKOUT_BUDGETS = {"lookout_max_rounds": (LOOKOUT_MAX_ROUNDS, 1, 10),
                   "lookout_max_tool_calls": (LOOKOUT_MAX_TOOL_CALLS, 1, 20),
                   "lookout_timeout_seconds": (LOOKOUT_TIMEOUT_SECONDS, 30, 900)}
LOOKOUT_LOG_FILE = os.path.join(LOOKOUT_META_DIR, "log.json")  # said vs done
LOOKOUT_LOG_KEEP = 600  # all users, oldest dropped
LOOKOUT_LOG_UNDO_SECONDS = 600  # cleared-log Undo
LOOKOUT_LOG_UNDO_FILE = os.path.join(LOOKOUT_META_DIR, "log_undo.json")  # Undo store, survives restart
LOOKOUT_LOG_TEXT_MAX = 300
# Lookout effects: delivered cards and the agent's reaction (src/lookout/effects.py)
LOOKOUT_EFFECTS_TEXT_MAX = 8000  # card text / evidence per delivery
LOOKOUT_EFFECTS_ROW_MAX_BYTES = 262_144  # raw reaction ceiling per row (runaway guard, not compaction)
LOOKOUT_EFFECTS_KEEP_DAYS = 180  # rows older are deleted
LOOKOUT_EFFECTS_OWNER_MAX_ROWS = 20_000  # per owner, oldest deleted
LOOKOUT_EFFECTS_SETTLE_SECONDS = 6 * 3600  # no next user message by then: settled without one
LOOKOUT_EFFECTS_TOOL_ROUNDS = 2  # "tool_soon": a tool call within this many steps of delivery
LOOKOUT_EFFECTS_STORE_MAX_BYTES = 50 * 1024 * 1024  # nightly compaction above this
LOOKOUT_EFFECTS_NIGHT_ROWS = 200  # rows compacted per owner per night
LOOKOUT_EFFECTS_BATCH_CHARS = 48_000  # model input per compaction call
LOOKOUT_EFFECTS_PROMPT_ROW_CHARS = 16_000  # one row in that input
LOOKOUT_EFFECTS_CALL_TOKENS = 2000  # compaction reply
LOOKOUT_EFFECTS_COMPACT_FIELD_MAX = 1200  # one compacted field
LOOKOUT_EFFECTS_EXPORT_DAYS = (7, 30, 90)
LOOKOUT_EFFECTS_EXPORT_TTL_SECONDS = 1800  # finished export zip kept in memory
LOOKOUT_EFFECTS_RESPONSES = ("tool_soon", "answer_only", "stopped", "no_turn")
LOOKOUT_EFFECTS_LABELS = ("followed", "partly", "ignored", "pushed_back", "unclear")
LOOKOUT_TRENDS_FILE = os.path.join(LOOKOUT_META_DIR, "trends.json")  # weekly counts per owner
LOOKOUT_TRENDS_WEEKS = 26
# Delivered note in transcript (``injected_context``)
INJECTED_CONTEXT_TEXT_MAX = 2000
INJECTED_CONTEXT_MAX_ITEMS = 8
# per-turn prompt manifest (src/agent/prompt/manifest.py)
PROMPT_MANIFEST_MAX_BYTES = 16_000  # JSON per manifest
PROMPT_MANIFEST_MAX_PARTS = 48
PROMPT_MANIFEST_PREVIEW_CHARS = 160
PROMPT_MANIFEST_MAX_SECTIONS = 24  # per system part
PROMPT_MANIFEST_MAX_TOOLS = 96  # with sizes
PROMPT_PART_TEXT_MAX_CHARS = 400_000  # per part
PROMPT_PART_STORE_MAX_ROWS = 3000  # deduped by hash; oldest pruned
PROMPT_PART_STORE_MAX_BYTES = 150_000_000  # Total; oldest pruned
PROMPT_PART_PRUNE_SECONDS = 300  # Store size check at most this often
PROMPT_PART_PENDING_MAX_BYTES = 8_000_000  # in memory until saved
PLAN_CARDS_MODES = ("off", "big", "first_and_big", "always")  # When agent mode stops for a plan card
PLAN_CARDS_DEFAULT = "first_and_big"

# Ends a note that sends the model on after its answer was shown (src/agent/loop_answer_gates.py)
ANSWER_STAYS = ("The user already sees your answer above and it stays: do not write it again, say only what is new or "
                "different.")

# Foreground gate timings for background work
FOREGROUND_QUIET_SECONDS = 1.5  # after last foreground request
FOREGROUND_BROWSER_ACTIVE_SECONDS = 45.0  # visible-tab heartbeat
FOREGROUND_STALE_SECONDS = 1800.0  # older streams ignored
PLAN_STATUSES = ("proposed", "approved", "verifying", "done", "dropped")
# Check turn after the last tick (plan_verify)
PLAN_VERIFY_MAX_ROUNDS = 8  # model rounds of the check turn
PLAN_VERIFY_NOTE_MAX = 1200  # verdict note chars
PLAN_VERIFY_USER_MSGS = 12  # User messages since approval shown to the check (newest)
PLAN_VERIFY_USER_MSG_CHARS = 600  # each
PLAN_VERIFY_GALLERY_MAX = 20  # Gallery items made / replaced since approval, read for the check
PLAN_VERIFY_STATES = ("running", "passed", "failed", "stopped", "unchecked")
PLAN_VERIFY_VISUALS = 3  # Visual items whose report + frames the check gets
PLAN_VERIFY_REPORT_CHARS = 3000  # each report's text in the check's data block
# Why a tool is refused this turn (RequestAuthority.denial_causes key -> model-facing reason)
DENIAL_PLAN_CHECK = "plan_check"
DENIAL_CAUSES = {
    DENIAL_PLAN_CHECK: ("this turn is the plan check: it reads and reports with report_plan_check; a failed "
                        "verdict (passed false) opens the tools for the reopened step(s) in this same turn"),
    "plan_mode": "this chat is set to Plan: reads only until the plan is approved",
    "ask": ("this chat is set to Ask, so nothing may be changed; the user can pick another type (Auto, Plan, Goal) "
            "beside the persona"),
    "tool_switch": "it is switched off in Settings > Agent Tools",
    "privileges": "this user's privileges do not include it",
    "shell_off": "the Shell access button is off for this chat",
    "web_off": "web search is off for this chat (the Web search button, or no search service)",
    "incognito": "a private (Nobody) chat has no tools but the web ones, and those only with the Web button on",
    "email_reader": "an email is open in the reader (draft replies with draft_email_reply)",
    "delegated": "this request uses a delegated API token, capped at non-admin tools",
}
DENIAL_SWITCH_CAUSES = frozenset({"tool_switch", "shell_off", "web_off"})  # the user's to turn back on
DENIAL_AFTER = (" Do not call it again this turn: carry on with the tools you were given, "
                "or say plainly in your answer what could not be done.")
# The one next step for a tool switched off (denials, policy, request_tools, manual)
TOOL_OFF_NEXT = ("Carry on without it and say in the answer that the task needs it; turning it on is the user's "
                 "call. Never work around it with other tools.")
DENIAL_SWITCH_AFTER = " " + TOOL_OFF_NEXT
# Not run for a fault outside the call (outage, timeout): never shown as the agent's miss or a policy. cause
# -> (why, choices); authority_messages.fault_sentence
FAULT_CAUSES = {
    "server_fault": ("a server fault: no request authority was bound to this call (not a setting, and nothing "
                     "wrong with the call)", "say in the answer that this step hit a server fault"),
    "reviewer_outage": ("the auto-reviewer gave no usable answer (an outage, not a verdict on the call)",
                        "call it again once (the reviewer may be back); still failing: ask the user with ask_user "
                        "blocking=false (their answer wakes you) and carry on with what doesn't need it"),
    "card_timeout": ("nobody answered its approval card within {minutes} min (a timeout, not a denial)",
                     "if the work still needs it, ask again (ask_user blocking=false) and carry on with what "
                     "doesn't need it; else say in the answer that this step waits for approval"),
    "checker_outage": ("the goal checker gave no usable answer (an outage, not a finding about your work)",
                       "the goal stays open: carry on, and claim again with the same evidence when ready"),
}
# Acceptance checklist on a plan / checklist (src/plans/acceptance.py)
ACCEPTANCE_STATES = ("open", "met", "failed", "waived")  # waived = the user accepted it as it is
ACCEPTANCE_SETTLED = ("met", "waived")  # gate nothing, pass verify
ACCEPTANCE_WAIVED_LABEL = "waived by the user"
ACCEPTANCE_ORIGINS = ("request", "correction", "user", "proposed")  # proposed = drafted by the agent
ACCEPTANCE_PROPOSED = "proposed"
ACCEPTANCE_MAX_ITEMS = 30
ACCEPTANCE_TEXT_MAX = 300
ACCEPTANCE_NOTE_MAX = 600
ACCEPTANCE_EVIDENCE_MAX = 6  # evidence ids per item
ACCEPTANCE_USER_EVIDENCE = "user"  # the user's own tick in the plan panel
# Point drafting rule (prompts, tool schemas); reviewer shape flags (never hold a plan)
ACCEPTANCE_POINT_SHAPE = ("one checkable claim each, about the result, in the user's words where given; none "
                          "restating another; no process points (report, verify)")
ACCEPTANCE_SHAPE_ISSUES = ("compound", "restates", "not_of_result")
# One home for drafting points (plan / goal notes, plan tools)
ACCEPTANCE_DRAFT_RULE = ("the user's stated requirements (each requirement, limit, order, look) are the points; "
                         "none stated (or obvious ones left implicit): draft 2-5 from the request (what the user "
                         "will look at, the defaults you chose), marked proposed; points: " + ACCEPTANCE_POINT_SHAPE)
# One definition of evidence (plan check, goal check, ACTIVE PLAN note, update_acceptance)
EVIDENCE_RULE = ("evidence = a tool result that saw the current result (a read, run, test, search or inspection "
                 "of the deliverable as it is now, whatever the kind of work); step results, notes, specs, "
                 "descriptions and earlier answers are claims to check, never evidence")
# Chat evidence ledger (src/agent/chat_evidence.py)
EVIDENCE_ID_PREFIX = "ev"
EVIDENCE_TEXT_MAX = 400  # stored summary per record
EVIDENCE_NOTES_MAX = 12  # report notes kept per visual record
EVIDENCE_PER_CHAT_MAX = 400  # oldest pruned past this
# Approval -> action guard (src/agent/approval_guard.py)
APPROVAL_IDLE_READS_MAX = 8  # read-only calls after an approval with no change before one nudge
PLAN_MAX_STEPS = 30
PLAN_TEXT_MAX = 8192  # pinned into execution turn
# card-less plan items (todo = still to do)
PLAN_NOTE_KINDS = ("issue", "workaround", "todo", "note")
PLAN_NOTES_MAX = 120  # live items, storage guard
# Plan text kept whole; storage guards only
PLAN_NOTE_TEXT_MAX = 100_000
PLAN_STEP_RESULT_MAX = 100_000
PLAN_RESULT_PROMPT_CHARS = 400  # excerpt in ACTIVE PLAN note
PLAN_LOG_MAX = 80  # history rows per plan
# plan_edits_ask: reshape = card "always", only "outside", or "never" (applied, Undo)
PLAN_EDITS_ASK_MODES = ("always", "outside", "never")
PLAN_EDITS_ASK_DEFAULT = "never"
# plan_outside_adds: "ask" (card) or "direct" (marked)
PLAN_OUTSIDE_ADDS_MODES = ("ask", "direct")
PLAN_OUTSIDE_ADDS_DEFAULT = "direct"
# Minor plan reword applies directly, else card
PLAN_MINOR_REWORD_RATIO = 0.8
PLAN_MINOR_REWORD_ADDED_WORDS = 3
# What a chat does with the next message (plan_state)
PLAN_STATES = ("auto", "ask", "plan", "goal", "research")
PLAN_STATE_DEFAULT = "auto"
PLAN_APPROVALS = ("ask", "auto")  # who approves a Plan chat's plan: the user / auto-review; none = the approval setting
LEGACY_PLAN_STATES = {"autoplan": ("plan", "auto")}
CHAT_TYPE_LABELS = {"auto": "Auto", "ask": "Ask", "plan": "Plan", "goal": "Goal", "research": "Research"}
PRIVATE_TYPE_REFUSED = {"goal": "nothing of it is saved, so it can't keep working by itself",
                        "research": "nothing of it is saved, a report would be"}
CHAT_TYPE_TEXT_CHARS = 4000  # goal / question / request kept with a switch or suggestion
PLAN_WATCH_FILE = os.path.join(DATA_DIR, "plan_watch.json")  # rail heartbeats, survive restart
PLAN_WATCH_SECONDS = 90  # no heartbeat = user away

# Research area / pipeline / tidy contract
LIBRARY_AREAS = ("library", "research")
DOCUMENT_FOLDER_NAME_MAX_CHARS = 120
DOCUMENT_FOLDER_MAX_DEPTH = 8
# Automation delivery to documents (src/automations/doc_delivery.py)
AUTOMATION_DOC_FOLDER_NAME = "Automations"  # doc:new folder
AUTOMATION_DOC_TITLE_MAX_CHARS = 200
# Research mirrored to vault; automation answers to wiki
VAULT_RESEARCH_FOLDER = "Research"  # Research/<Project>/
VAULT_RESEARCH_SYNC_DELAY = 2.0  # seconds before rewrite
VAULT_RESEARCH_SOURCE_URLS_MAX = 100  # per Sources page
VAULT_AUTOMATION_FOLDER = "Automations"  # note:new without folder
RESEARCH_FORMATS = ("full_report", "classic", "literature_review", "brief", "decision_memo", "comparison_table",
                    "checklist", "faq", "digest", "slide_outline")
# Report formats with fixed frame
RESEARCH_FRAMED_FORMATS = ("classic", "literature_review")
RESEARCH_FORMAT_CITATION_DEFAULTS = {"classic": "links"}  # when spec names none
RESEARCH_META_FORMATS = ("classic", "literature_review")  # "Sources | Findings | Topics" line
RESEARCH_TITLE_MAX_CHARS = 120
RESEARCH_IMAGE_FORMATS = tuple(f for f in RESEARCH_FORMATS if f != "checklist")  # get source images
RESEARCH_LENGTHS = ("short", "medium", "long")
# No max length; "words:<n>" from floor up; "auto" = agent picks
RESEARCH_LENGTH_WORDS_MIN = 150
RESEARCH_LENGTH_WORDS = {"short": 600, "medium": 1500, "long": 3500}  # approx words
RESEARCH_AUTO_WORDS_PER_FINDING = 45  # rules fallback for big "auto"
RESEARCH_AUTO_WORDS_FROM_FINDINGS = 80  # from this many findings
# long reports split into sections; big sections in parts
RESEARCH_SECTION_WORDS = 900
RESEARCH_SECTION_WORDS_MAX = 1500
RESEARCH_OUTLINE_SCALE_FROM = 8
RESEARCH_SECTION_TOKENS_PER_WORD = 2.2  # section max_tokens factor (min 600)
RESEARCH_CITATION_STYLES = ("inline", "numbered", "links", "footnotes", "source_list")
RESEARCH_DEPTHS = ("quick", "outline", "full")
RESEARCH_SOURCE_MODES = ("web", "library", "both")
RESEARCH_QUESTION_MODES = ("ask", "skip")
RESEARCH_FOLLOWUP_MODES = ("auto", "always", "never")
# Draft style (STYLE_TEMPLATES); "auto" = agent picks
RESEARCH_STYLES = ("analytical", "narrative", "argument", "comparative", "technical", "briefing")
RESEARCH_AUTO = "auto"
RESEARCH_STYLE_FORMATS = ("full_report", "brief")
RESEARCH_AUTO_SECTIONS_RANGE = (2, 8)  # agent-picked sections; long targets scale past
RESEARCH_AUTO_SAMPLE_FINDINGS = 30  # shown to choice call
# ```chart blocks rendered to PNG server side; "off" = tables only
RESEARCH_CHARTS = ("auto", "off")
RESEARCH_CHART_FORMATS = ("full_report", "classic", "literature_review", "brief", "decision_memo",
                          "comparison_table", "digest", "slide_outline")
RESEARCH_CHART_ROWS_RANGE = (2, 12)  # chart rows; extras fold
RESEARCH_CHART_MIN_NUMERIC_FINDINGS = 2  # numeric findings before charts offered
RESEARCH_CHART_LABEL_MAX_CHARS = 40
RESEARCH_CHART_MAX_CATEGORIES = 12
RESEARCH_CHART_MAX_SERIES = 4
RESEARCH_CHART_PIE_MAX_PARTS = 5
RESEARCH_CHART_WIDTH_IN = 6.25  # 1600 px at DPI; narrow = larger phone type
RESEARCH_CHART_DPI = 256
RESEARCH_DRAFT_CHARTS_MAX = 10  # ceiling, not target
RESEARCH_CHART_MPL_DIR = os.path.join(DATA_DIR, "cache", "matplotlib")  # matplotlib font cache
# Writer cards (src/research/cards.py); stat numbers must come from findings
RESEARCH_CARD_STATS_MAX = 4  # per stat row
RESEARCH_CARD_COLUMNS_RANGE = (2, 4)  # compare card columns
RESEARCH_SOURCES_MAX_SITE_CHARS = 60
RESEARCH_SOURCE_CLASSES =("primary", "academic", "secondary", "news", "commercial_vendor",
                           "forum", "ai_slop", "own_document", "unknown")
RESEARCH_SOURCE_CLASS_WEIGHTS = {
    "primary": 90, "academic": 90, "own_document": 80, "news": 70, "secondary": 60,
    "forum": 45, "commercial_vendor": 35, "ai_slop": 10, "unknown": 40,
}
RESEARCH_PROJECT_STATUSES = ("draft", "awaiting_answers", "running", "writing", "done",
                             "error", "cancelled")
RESEARCH_PROJECT_PHASES = ("questions", "scan", "questions2", "review", "rounds", "consolidate", "outline",
                           "write", "check", "render", "proposals", "done")
RESEARCH_SOURCES_PER_DOC = 40
RESEARCH_SPEC_TEXT_MAX_CHARS = 200  # audience / tone / language
# request-size guard on spec sections, never shapes real report
RESEARCH_SPEC_SECTIONS_GUARD = 500
# rounds: model stop decision ends run; research_rounds_max caps
RESEARCH_ROUNDS_MAX_DEFAULT = 40
RESEARCH_ROUNDS_MAX_RANGE = (1, 500)
RESEARCH_DEFAULT_WEB_ROUNDS = 6
RESEARCH_WORDS_PER_ROUND = 1000
# library items per spec (setting research_library_items_max)
RESEARCH_LIBRARY_ITEMS_MAX_DEFAULT = 200
RESEARCH_LIBRARY_ITEMS_MAX_RANGE = (10, 5000)
# long sources read in chunks (setting research_source_chunks_max)
RESEARCH_SOURCE_CHUNK_CHARS = 15_000
RESEARCH_SOURCE_CHUNKS_MAX_DEFAULT = 8
RESEARCH_SOURCE_CHUNKS_MAX_RANGE = (1, 100)
RESEARCH_QUESTIONS_MAX = 6
RESEARCH_QUESTIONS_TIMEOUT_MINUTES = 30
RESEARCH_TIDY_AFTER_DAYS = 7
RESEARCH_TIDY_GRACE_DAYS = 30
RESEARCH_USER_PRESETS_MAX = 30
# Pipeline limits
RESEARCH_SOURCE_DOMAINS_FILE = os.path.join(get_app_root(), "resources", "research", "source_domains.json")
RESEARCH_SLOP_FORCE_SCORE = 0.6  # forces ai_slop
RESEARCH_CLAIMS_PER_SOURCE = 8
RESEARCH_DEDUPE_JACCARD = 0.6
# contradiction check: one call per 2+-claim topic
RESEARCH_CONTRADICTION_TOPICS_MIN = 8
RESEARCH_CONTRADICTION_FINDINGS_PER_TOPIC = 10
RESEARCH_CONTRADICTION_GROUP_MAX = 20
# findings per section call = max(MIN, budget / WORDS_PER_FINDING); excess = more parts
RESEARCH_SECTION_FINDINGS_MIN = 24
RESEARCH_SECTION_WORDS_PER_FINDING = 30
# Writer places images (``![caption](image:<id>)``); ceiling per draft; URL cap
RESEARCH_DRAFT_IMAGES_MAX = 100
RESEARCH_IMAGE_URL_MAX_CHARS = 2000
# Downloaded draft images per topic, served by API; dot-dir hides from *.json globs
RESEARCH_IMAGES_DIR = os.path.join(DEEP_RESEARCH_DIR, ".images")
RESEARCH_IMAGE_MAX_BYTES = 5 * 1024 * 1024  # per image
RESEARCH_IMAGE_MIN_SIDE = 200  # px; smaller = icon
RESEARCH_IMAGE_MAX_PIXELS = 40_000_000  # bomb guard
RESEARCH_IMAGE_MAX_ASPECT = 3.5  # banner / strip
RESEARCH_IMAGE_FETCH_TIMEOUT = 10  # s per read
RESEARCH_IMAGE_FETCH_DEADLINE = 20  # s per image incl. redirects
RESEARCH_IMAGE_TOTAL_SECONDS = 600  # per draft, minimum
RESEARCH_IMAGE_ALTERNATES = 2  # Swap image alternates
RESEARCH_SOURCE_IMAGES_MAX = 12  # per source
RESEARCH_IMAGE_CAPTION_MAX_CHARS = 300
RESEARCH_IMAGE_VISION_TIMEOUT = 60  # s per description
# Image candidates vision-described (cached by hash) for writer
RESEARCH_IMAGE_CANDIDATES_MIN = 100  # minimum per draft
RESEARCH_IMAGE_WORDS_PER_CANDIDATE = 40  # 12,000 words -> 300
RESEARCH_IMAGES_MAX_DEFAULT = 400  # setting research_images_max
RESEARCH_IMAGES_MAX_RANGE = (20, 2000)
RESEARCH_IMAGE_SECONDS_PER_CANDIDATE = 3  # time = max(TOTAL_SECONDS, n * this)
RESEARCH_IMAGE_CONCURRENCY = 4  # concurrent
RESEARCH_IMAGE_VISION_MAX_TOKENS = 300
RESEARCH_IMAGE_CATALOG_PROMPT_MAX = 24  # per section writer
RESEARCH_IMAGE_DESCRIPTION_MAX_CHARS = 240
# vision kinds; DROP ones never shown
RESEARCH_IMAGE_KINDS = ("chart", "diagram", "map", "table", "photo", "screenshot", "illustration", "artwork",
                        "document", "logo", "ad", "decorative", "stock", "other")
RESEARCH_IMAGE_DROP_KINDS = frozenset({"logo", "ad", "decorative", "stock"})
# outline findings budget
RESEARCH_OUTLINE_FINDINGS_MAX = 120
RESEARCH_OUTLINE_FINDINGS_PER_SECTION = 15
RESEARCH_OUTLINE_FINDINGS_PROMPT_MAX = 600
RESEARCH_OUTLINE_REPLY_TOKENS = 1500
RESEARCH_OUTLINE_TOKENS_PER_SECTION = 80
RESEARCH_OUTLINE_TOKENS_PER_FINDING = 6
RESEARCH_LIBRARY_SEARCH_RESULTS = 4
RESEARCH_PROPOSALS_MAX = 8
RESEARCH_QUESTIONS_LLM_TIMEOUT = 120
RESEARCH_DIG_DEFAULT_ROUNDS = 2
# "Research more" pass limits
RESEARCH_REVISE_MAX_CHANGES = 25  # each kind, per batch
RESEARCH_REVISE_MAX_REREADS = 5  # per batch
RESEARCH_REVISE_QUERIES_PER_ROUND = 6
RESEARCH_REVISE_PROMPT_SOURCES = 80
RESEARCH_REVISE_PROMPT_FINDINGS = 150
RESEARCH_REVISE_LLM_TIMEOUT = 120
# Quality gates (src/research/quality.py): format lint + claim reviewer
RESEARCH_LINT_PARAGRAPH_WORDS = {  # style > shape/format > default
    "default": 170, "narrative": 260, "argument": 220, "technical": 150, "briefing": 90,
    "brief": 80, "digest": 60, "slide_outline": 50, "checklist": 90, "faq": 160, "decision_memo": 120,
    "classic": 200, "literature_review": 200,
}
RESEARCH_LINT_STRUCTURED_FORMATS = ("full_report", "classic", "literature_review", "brief", "decision_memo",
                                    "comparison_table", "digest", "slide_outline", "checklist")
RESEARCH_LINT_PROSE_STYLES = ("narrative", "argument")  # plain paragraphs fine
RESEARCH_LINT_SHAPES = ("checklist", "faq", "comparison_table", "slide_outline", "digest",
                        "classic", "literature_review")  # fixed shapes
RESEARCH_LINT_PROSE_PART_KINDS = ("lead", "outro")  # framed: paragraphs only
RESEARCH_LINT_CHECKLIST_HEADINGS = ("steps",)  # must be task list
RESEARCH_LINT_TABLE_HEADINGS = ("comparison",)  # must be table
RESEARCH_LINT_SLIDE_BULLETS = (2, 7)
RESEARCH_LINT_STRUCTURE_MIN_WORDS = 220  # needs structure
RESEARCH_LINT_EMPTY_WORDS = 6  # fewer = empty
RESEARCH_LINT_HEADING_JACCARD = 0.8  # duplicate headings
RESEARCH_REVIEW_TOKENS_DEFAULT = 150000  # setting research_reviewer_tokens
RESEARCH_REVIEW_TOKENS_RANGE = (20000, 2000000)
RESEARCH_REVIEW_REPLY_TOKENS = 3000  # per reply
RESEARCH_REVIEW_ITEMS_MAX = 60  # per jury batch
RESEARCH_REVIEW_ITEM_CHARS = 1200
RESEARCH_REVIEW_CONTEXT_FINDINGS = 120  # extra finding lines
RESEARCH_REVIEW_CHANGES_MAX = 20  # per batch
RESEARCH_REVIEW_CHANGES_PER_OP = 4
RESEARCH_REVIEW_GROWTH_CHARS = 300  # after <= 2x before + this
# Word export without preserved original
DOC_DOCX_MAX_HTML_BYTES = 25 * 1024 * 1024
# Word fonts per look; LibreOffice has metric twins
DOC_DOCX_FONTS = {
    "research": {"body": "Cambria", "head": "Calibri", "mono": "Consolas"},
    "plain": {"body": "Calibri", "head": "Calibri", "mono": "Consolas"},
}
DOC_DOCX_BODY_PT = 11
DOC_DOCX_LIST_INDENT_TWIPS = 425  # per level; hanging 283
# ask_user `questions` card limits
ASK_USER_MAX_QUESTIONS = 10  # more = refused (review batches: REVIEW_QUESTIONS_MAX)
ASK_USER_MAX_OPTIONS = 6  # choice options
ASK_USER_MAX_LIST_OPTIONS = 12  # dropdown / rank
ASK_USER_KINDS = ("single", "multi", "yes_no", "dropdown", "number", "date", "time",
                  "datetime", "text", "rank", "cards",
                  "schedule")  # Schedule builder
ASK_USER_LAYOUTS = ("stack", "steps")
# One question system (src/questions/): every ask_user card is a stored question
QUESTION_SCOPES = ("chat", "project")  # chat: the asking chat + Needs you; project: + Overview, strip
QUESTION_STATUSES = ("open", "answered", "dismissed", "closed")  # closed = its run ended unanswered
QUESTION_SOURCES = ("ask_user", "walk", "rule_check")  # walk: a review page's checks; rule_check: an inactive rule
QUESTION_ABOUT_KINDS = ("page", "folder", "term", "area")  # what a question is about (chip)
QUESTION_EXCERPT_CHARS = 600  # quoted snippet, folded on the card
QUESTION_OPEN_MAX = 20  # open questions per chat
QUESTION_ANSWER_CHARS = 8000  # stored answer text
QUESTION_LIST_MAX = 100  # one list call
QUESTION_ORIGIN = "question"  # wakeup origin of an answer given outside the asking chat
# Wizard defs + automation starters (shipped, read-only)
WIZARD_DEFS_DIR = os.path.join(get_app_root(), "resources", "wizards", "defs")
# Settings hints from the web's cardDefs.js (scripts/dev/generate_settings_hints.py)
SETTINGS_HINTS_FILE = os.path.join(get_app_root(), "resources", "settings", "hints.json")
AUTOMATION_STARTERS_FILE = os.path.join(get_app_root(), "resources", "wizards", "automation_starters.json")
# Retired starters, for Review for updates
RETIRED_AUTOMATION_STARTERS_FILE = os.path.join(get_app_root(), "resources", "wizards", "retired_automation_starters.json")
WIZARD_TTL_HOURS = 24  # idle end
# first-run Set up chain; progress in user pref
SETUP_CHAIN_STEPS = ("host", "roles", "integrations", "done")
SETUP_CHAIN_PREF = "setup_chain"
NEEDS_YOU_ITEMS_PER_SOURCE = 5  # per source; count exact
# Background job task changes apply directly; one Undo per run (src/tasks/batches.py)
TASK_CHANGE_RUNS_KEEP = 100  # per owner; older runs dropped (no Undo)
TASK_CHANGE_RUNS_LIST = 20  # Tasks > Recent changes
TASK_RUN_UNDO_HINT = "Undo: Tasks > Recent changes"  # job result lines
# events in incoming mail (src/mail/pollers.py, src/mail/calendar_changes.py)
EMAIL_CALENDAR_MAX_TRIES = 3  # failed reads of one mail's events, then it is left alone
EMAIL_CALENDAR_CHANGES_KEEP_DAYS = 90  # decided changes kept (Undo, order of mails)
EMAIL_CALENDAR_LINE_CHARS = 240  # one line on a change card
NEEDS_YOU_TITLE_CHARS = 120
# Browser state as server prefs; key -> JSON types, null clears
APP_SYNC_PREF_TYPES = {
    "workspace": ("str",),  # outis-workspace
    "tool_toggles": ("dict",),  # outis-toggles
    "model_favorites": ("list",),  # outis-model-favorites
    "model_recents": ("list",),  # outis-model-recent
    "chat_folders": ("dict",),  # order + collapsed state
    "chat_sort": ("str",),
    "chat_tag_filter": ("str", "list"),
    "email_last_seen": ("int", "str", "dict"),  # last-seen uid, maybe per account
    "calendar_week_start": ("str",),  # "mon" | "sun"
    "research_defaults": ("dict",),
    "ui_visibility_mobile": ("dict",),  # phone visibility profile
    "cost_ledger": ("dict",),  # ody-session-cost
}
APP_PREF_VALUE_MAX_BYTES = 64_000
# Graph map saved views per account: {graph: [{name, view}]}
GRAPH_VIEWS_PREF_KEY = "graph_views"
GRAPH_VIEW_GRAPHS = ("wiki", "entities")
GRAPH_VIEWS_MAX = 30  # per graph
GRAPH_VIEW_NAME_MAX_CHARS = 60
GRAPH_VIEW_MAX_BYTES = 8_000  # one view's settings
# Web view settings per account: {localStorage key: kind}
WEB_VIEW_PREF_KEY = "web_view"
WEB_VIEW_PART_MAX_CHARS = 16_000  # per part
WEB_VIEW_PREF_PARTS = {
    # Appearance
    "outis-ui-visibility": "json",
    "outis-sensitive-blur": ("on", "off"),  # chat/censor.js
    "outis-toast-position": "str",  # ui/widgets/toastCenter.js
    "outis-toast-bell": "str",
    # chat list, projects, model picker
    "ody-session-date-section-collapsed": "json",
    "outis-session-sort": "str",
    "outis-session-tag-filter": "str",
    "outis-chat-opened": "json",  # chat/chatNav.js: opened lately
    "outis-recent-strip": "flag",  # chat/chatNav.js: strip on / off
    "outis-model-sort": "str",
    "outis-models-collapsed": "json",
    # chat view
    "outis-outside-line-collapsed": "json",
    "outis.diff.layout": "str",
    "lookoutPaneDocked": "flag",
    # notes, library, vault
    "outis-notes-view": ("list", "grid"),
    "outis-notes-labels-collapsed": "flag",
    "outis-wiki-show-internal": "flag",
    "outis-vault-side": "flag",
    "outis-vault-graph-depth": "int",
    "outis-vault-open": "json",
    "outis.vault.pcardFolded": "flag",
    # calendar, tasks
    "cal-wk-hour-px": "int",
    "cal-filters-collapsed": "flag",
    "cal-unsched-open": "flag",
    "outis.cal.detailH": "int",
    "outis.cal.splitSnap": "str",
    "todos-last-view": "str",
    "todos-collapsed-folders": "json",
    "outis-activity-show-skipped": "flag",
    "outis-activity-grouped": "flag",
    # documents
    "outis-doc-fontsize": "int",
    "outis-doc-md-editor": ("formatted", "source"),  # documents/editorPort.js
    "outis-doc-md-preview": "flag",
    "outis.docPdfOptions": "json",
    # email
    "outis.email.showTags": "flag",
    "outis.email.bubblesDisabled": "flag",
    "outis.email.summaryCollapsed": "flag",
    # research
    "outis-research-settings": "json",
    "outis-research-settings-collapsed": "flag",
    "outis-research-output-collapsed": "flag",
    # gallery, signature, skills, trust, wizards, settings
    "gallery-drafts-view": ("grid", "list"),
    "ge-right-panel-width": "int",
    "outis.signature.smoothness": "int",
    "skillsSectionsCollapsed": "json",
    "outis-trust-group": ("origin", "store", "none"),
    "outis-wizard-preview-side": "flag",
    "outis-settings-sidebar-width": "int",
    "outis-settings-sidebar-collapsed": "flag",
    "outis-settings-more-open": "json",
}
AUTOMATION_RESULTS_WINDOW_DAYS = 7  # older unread ignored
AUTOMATION_RESULTS_SCAN_ROWS = 300  # per poll page, newest first
RUN_CHANGES_MAX = 2000  # per run, server guard; rest counted
RUN_CHANGE_TEXT_CHARS = 20000  # per change for diff
RUN_CHANGE_LINKS = 4  # per change

# server-side visuals (visual-tool): PNG scale, page width (logical px)
VISUAL_PNG_SCALE = 2.0
VISUAL_BUILD_KEYS = ("template", "spec", "scene", "svg", "frames", "recipe", "mermaid", "from_workspace", "fields")
VISUAL_HELP_TEMPLATES = frozenset({"help", "list", "templates", "?"})  # visual-tool reference call (a read)
VISUAL_MIN_WIDTH = 600
VISUAL_MAX_WIDTH = 2000
VISUAL_GROW_MAX_WIDTH = 2400  # wide diagram max
# Gallery Create spec file "<image><suffix>" so Edit reopens form
VISUAL_SPEC_SUFFIX = ".visual.json"
# visual-tool's editable spec in the chat workspace ("<title><suffix>"; the whole spec)
VISUAL_SPEC_FILE_SUFFIX = ".spec.json"
VISUAL_PREVIEW_SCALE = 1.0
VISUAL_PREVIEW_NOTES_MAX = 8  # Render notes the Studio preview shows (X-Visual-Notes)
VISUAL_PREVIEW_NOTE_CHARS = 300
VISUAL_FILL_MAX_TOKENS = 2000
VISUAL_FILL_TIMEOUT_SECONDS = 180
VISUAL_FILL_DESCRIPTION_CHARS = 4000
VISUAL_FILL_FREE_MAX_TOKENS = 8000  # Scene / svg edits return the whole object
VISUAL_FILL_FREE_CURRENT_CHARS = 60000
VISUAL_DATA_MAX_BYTES = 50 * 1024 ** 2  # visual-tool data source file
# visual-tool output format; scene / raw SVG caps (src/gallery/visuals/scene.py, svgraw.py)
VISUAL_FORMATS = ("webp", "png")
VISUAL_DEFAULT_FORMAT = "webp"
# Vector output (src/gallery/visuals/vector.py); auto = SVG when every part is vector, else WebP
VISUAL_FORMAT_CHOICES = ("auto", "webp", "png", "svg")
VISUAL_FORMAT_SETTING_DEFAULT = "auto"
VISUAL_VECTOR_MAX_TEXT_STATES = 240  # distinct text states per text element (typing, counters) in SVG
VISUAL_VECTOR_HEADER = "Outis vector visual"  # comment in generated SVGs
VISUAL_POSTER_SAMPLES = 12  # Frames an SVG that starts empty is drawn at to pick its poster
VISUAL_POSTER_SAMPLE_PX = 160  # width those poster samples are drawn at
VISUAL_RASTER_CACHE_DIR = os.path.join(DATA_DIR, "cache", "visual-raster")  # SVG visuals as WebP for video renders
VISUAL_RASTER_CACHE_KEEP = 40  # newest rasterised SVG visuals kept
# app-wide visual render slots (visual-tool, exports, posters, video render sources)
VISUAL_RENDER_SLOTS = 2
VISUAL_RENDER_SLOT_WAIT_SECONDS = 900  # a render waiting longer for a slot fails with a busy message
# visual-tool renders, SVG looks and posters run in worker processes (src/gallery/render_jobs.py), off the
# app's GIL; "0" = in the app process (tests: module globals patched)
VISUAL_RENDER_PROCESS = os.environ.get("OUTIS_VISUAL_RENDER_PROCESS", "1").strip().lower() not in (
    "0", "false", "no", "off")
VISUAL_RENDER_JOB_WORKERS = VISUAL_RENDER_SLOTS + 1  # one per render slot + one for looks (inspect_media)
VISUAL_RENDER_JOB_IDLE_SECONDS = 300  # warm render processes stop after this long unused
VISUAL_RENDER_JOB_SECONDS = 1800  # one job past this = hung: its process is killed, the call fails
VISUAL_RENDER_JOB_NICE = 5  # render processes' nice increment (the app's requests first)
VISUAL_DRAFT_TAG = "draft"  # Gallery tag of a draft render (Draft badge, Render final)
VISUAL_WEBP_METHOD = 6  # lossless effort; 6 = smallest, still fast on flat art
VISUAL_WEBP_ANIM_FAST_WORK = 30_000_000  # frames x pixels above which animations encode at method 0
VISUAL_ENCODE_THREADS = 4  # animation frames encoded at once (capped by the CPU count)
VISUAL_ENCODE_AHEAD = 8  # frames queued or decoded ahead per writer (memory bound)
VISUAL_BLOCK_FPS = 30  # title_card / lower_third / end_card / bumper default (video rate)
VISUAL_BLOCK_MIN_CREDIT_PX = 36  # end_card credit size floor at 1080 (24 px at 720p, >= 3.2 % of H)
VISUAL_BLOCK_MIN_CREDIT_SHARE = 0.037  # end_card fine print >= this x the frame's short side (40 px at 1080, 27 at 720; tall video too)
VISUAL_BLOCK_OVERLAY_Y = 0.8  # Transparent title_card text band centre (share of H)
VISUAL_BLOCK_THIN_CONTRAST_STEP = 1.5  # Thin text (weight < 500) on a see-through plate: guard.contrast + this
VISUAL_GENERATE_MAX = 3  # {"generate": prompt} pictures per visual-tool call
VISUAL_GENERATE_SIZES = {"landscape": "1536x1024", "portrait": "1024x1536", "square": "1024x1024"}
# One placement convention on every surface (src/gallery/visuals/units.py; Coordinates guide)
VISUAL_UNITS_VERSION = 2  # stored boards / edit lists / saved scenes carry "units"; older ones convert on load
VISUAL_FRAME_DEFAULT = (1920, 1080)  # authoring frame of scene, cutout, storyboard and video (portrait: swapped)
VISUAL_FRAME_V1 = {"scene": (800, 450), "cutout": (1280, 720), "storyboard": (1280, 720), "recipe": (800, 450),
                   "annotate": (1280, 720)}  # units 1 defaults (converter)
VISUAL_POSITION_WORDS_X = {"left_edge": 0.06, "left": 0.2, "centre": 0.5, "middle": 0.5, "right": 0.8,
                           "right_edge": 0.94}
VISUAL_POSITION_WORDS_Y = {"top_edge": 0.06, "top": 0.2, "centre": 0.5, "middle": 0.5, "bottom": 0.8,
                           "bottom_edge": 0.94}
VISUAL_OFFSCREEN_WORDS = {"offscreen_left": "x", "offscreen_right": "x", "offscreen_top": "y",
                          "offscreen_bottom": "y"}
VISUAL_SIZE_WORDS = {"full": 1.0, "three_quarters": 0.75, "two_thirds": 2 / 3, "half": 0.5, "third": 1 / 3,
                     "quarter": 0.25, "fifth": 0.2, "tenth": 0.1}  # w / h: share of the frame side
VISUAL_TIE_SAMPLES = 6  # Frames sampled for the same-z overlap warning
VISUAL_TIE_MAX_ITEMS = 60  # items per layer it compares
VISUAL_TIE_MAX_NOTES = 3  # warnings per result (then a count)
VISUAL_SCALE_WORDS = {"tiny": 0.5, "small": 0.75, "medium": 1.0, "large": 1.3, "huge": 1.7}  # scale multipliers
VISUAL_ANCHORS = {"top_left": (0.0, 0.0), "top": (0.5, 0.0), "top_right": (1.0, 0.0), "left": (0.0, 0.5),
                  "centre": (0.5, 0.5), "right": (1.0, 0.5), "bottom_left": (0.0, 1.0), "bottom": (0.5, 1.0),
                  "bottom_right": (1.0, 1.0), "baseline_left": (0.0, None), "baseline": (0.5, None),
                  "baseline_right": (1.0, None)}  # None = the first text line's baseline (bottom on a box)
VISUAL_ANCHOR_DEFAULT = "top_left"
VISUAL_ANCHOR_CHARACTER = "bottom"  # cutout cast / props / scenery: x, y = the feet on the ground line
VISUAL_Z_GROUND = "ground"  # z word: sort by the element's bottom edge (lower on screen = in front)
VISUAL_VECTOR_Z_EXTRA_COPIES = 24
# Animated SVG writer (src/gallery/visuals/vector.py)
VECTOR_TF_KEEP_PX = 0.15  # every frame's transform stays this near the raster (on-screen px)
VECTOR_CURVE_X = (0.33, 0.67)  # fixed x controls of eased (cubic-bezier) segments
VECTOR_CURVE_SPANS = (4, 8, 16, 32)  # straight-line keys one eased segment may replace (fewer seldom pay)
VECTOR_CURVE_MAX_FRAMES = 240  # longest eased segment
VECTOR_FOLD_BIN = 0.5  # frames per bin when a repeat is folded onto one
VECTOR_FOLD_MISS = 1.0  # a written repeat may miss a sample by this many repeat tolerances
VECTOR_FOLD_TRIES = 12  # repeat lengths tried before the channel is written out
VECTOR_FOLD_STALE = 5  # tries in a row that miss about as badly: it does not repeat
VISUAL_SCENE_DEFAULT_SIZE = VISUAL_FRAME_DEFAULT
VISUAL_RECIPE_DESIGN_SIZE = (800, 450)  # layout recipes draw at this size, scaled to the frame as one group
VISUAL_SCENE_MIN_SIDE = 64
VISUAL_SCENE_MAX_SIDE = 1920
VISUAL_SCENE_MAX_PIXELS = 1920 * 1080  # per frame
VISUAL_SCENE_MAX_NODES = 50_000  # memory guard after repeat expansion (no element cap)
VISUAL_SCENE_REPEAT_MAX = 5000  # per repeat element
VISUAL_SCENE_MAX_KEYS = 3600  # per property track
VISUAL_SCENE_DEFAULT_FPS = 15
VISUAL_SCENE_MAX_FPS = 60
VISUAL_SCENE_MAX_DURATION = 120.0  # seconds
VISUAL_SCENE_MAX_FRAMES = 3000
VISUAL_SCENE_RENDER_SECONDS = 300  # whole render (all encode passes)
VIDEO_RGBA_REF_PIXELS = 854 * 480  # Video frames: the limit above is for this pass size (preview)
VIDEO_RGBA_RENDER_MAX_SECONDS = 1800  # At most this long for a full-size video frame pass
VISUAL_SCENE_SUPERSAMPLE = 2
# Picture warps kept between frames (a still camera: warped once), at most this many px a render
VISUAL_SCENE_WARP_KEEP_PX = 24_000_000
# Thick round-joined strokes (silhouette outlines) drawn as an exact-coverage mask (canvas._stroke_fine, Agg:
# PIL wide lines thin out on diagonals); a stroke whose box passes this many canvas px (RGBA buffer, 4 bytes a
# px) draws plain
VISUAL_STROKE_FINE_MAX_PX = 16_000_000
VISUAL_SCENE_MAX_DEPTH = 12  # nested groups / repeats (cutout rigs: hips > thigh > shin > foot ...)
# Render speed + drafts
VISUAL_SCENE_RENDER_WORKERS = 6  # frame-render processes (capped by CPUs - 1)
VISUAL_SCENE_PARALLEL_MIN_WORK = 60_000_000  # frames x output pixels below which one process renders
VISUAL_SCENE_RENDER_CHUNK = 6  # frames per worker task (most)
VISUAL_SCENE_POOL_IDLE_SECONDS = 120  # render processes stop after this long unused
VISUAL_SCENE_POOL_GRACE_SECONDS = 30.0  # A render task past the deadline by this long = a hung worker (killed)
VISUAL_SCENE_WORKER_FORGET_SECONDS = 2.0
VISUAL_SCENE_PAYLOAD_INLINE = 256 * 1024  # job payload sent with each task up to this; larger = one temp file
VISUAL_SCENE_QUALITIES = ("draft", "final")
VISUAL_SCENE_DRAFT_SIDE = 480  # draft: shorter side at most this (px)
VISUAL_SCENE_DRAFT_FPS = 12  # draft: fps at most this
VISUAL_SCENE_CHECK_SIDE = 360
VISUAL_SCENE_CHECK_FPS = 6  # ... and fps at most this (only a few frames are sampled)
VISUAL_SCENE_DRAFT_QUALITY = 70  # draft: lossy WebP quality (method 0)
VISUAL_SCENE_MAX_IMAGES = 16  # image / sprite elements' distinct refs
VISUAL_SCENE_IMAGE_SIDE = 1024  # image ref decoded to at most this side
VISUAL_SCENE_SPRITE_SIDE = 4096  # sprite sheet decoded to at most this side
VISUAL_SCENE_SPRITE_FPS = 12  # sprite playback default
VISUAL_SCENE_ANIM_REF_PREFIX = "frames:"  # Sprite ref = an animated picture's own frames, tiled
VISUAL_SCENE_ANIM_FRAMES = 64  # frames one animated picture brings as a sprite (more: every k-th)
VISUAL_SCENE_ANIM_SOURCE_FRAMES = 600  # source frames read from one animated picture
VISUAL_SCENE_ANIM_SHEET_PIXELS = 16_000_000  # its tiled sheet at most this many pixels
VISUAL_SCENE_MAX_SPRITE_CELLS = 1024  # cols x rows per sheet
VISUAL_SCENE_SPRITE_CACHE = 512  # scaled cells kept per render
# alpha (0-255) a picture pixel needs to count as drawn for z "ground" (its visible bottom)
VISUAL_GROUND_VISIBLE_ALPHA = 24
VISUAL_SCENE_SPRITE_CACHE_PIXELS = 24_000_000  # and at most this many cached pixels (~96 MB RGBA)
VISUAL_STORYBOARD_STEP = 1.5  # seconds between states without t
VISUAL_STORYBOARD_TRANSITION = 0.6  # tween into a state (at most the gap)
VISUAL_EXPR_MAX_CHARS = 400
VISUAL_EXPR_MAX_DEPTH = 32
# encoded output cap = setting image_visual_max_mb; lossless above LOSSY_ABOVE re-encodes lossy WebP
VISUAL_OUTPUT_MAX_MB_DEFAULT = 50  # Was 15
# Visuals settings group (Image role options, one section; add rows here + static/js/settings/visualDefs.js)
VISUAL_SETTING_KEYS = ("image_visual_font", "image_visual_theme", "image_visual_fps", "image_visual_format",
                       "image_visual_anim_quality", "image_visual_max_mb", "visual_canvas",
                       "visual_shadow",  # app-wide ground shadow default
                       "visual_art_style")  # Art style of rig names without one
# Manim renders (outis_anim.manim_render) in the sandbox; the setting reaches it as an env var
VISUAL_ANIM_QUALITIES = ("draft", "final")
# Manim sizes / rates per quality: the sandbox's outis_anim MANIM_QUALITY / MANIM_DRAFT_SIZE /
# MANIM_FINAL_SIZE (it imports nothing from the app; a test keeps them equal); the Settings labels read these
VISUAL_MANIM_DRAFT_SIZE = (640, 360)
VISUAL_MANIM_DRAFT_FPS = 8
VISUAL_MANIM_FINAL_SIZE = (1920, 1080)
VISUAL_MANIM_FINAL_FPS = 60
VISUAL_ANIM_QUALITY_DEFAULT = "draft"
VISUAL_ANIM_QUALITY_ENV = "OUTIS_ANIM_QUALITY"  # exported by remote_shell for every sandbox command
# Saved looks + saved visual templates (vault pages, per owner; history + Trash)
VAULT_VISUAL_LOOKS_FOLDER = "Templates/Looks"  # <name>.md: one look (```json block)
VAULT_VISUAL_TEMPLATES_FOLDER = "Templates/Visuals"  # <name>.md: one saved visual with slots
VAULT_VISUAL_RIGS_FOLDER = "Templates/Rigs"  # <name>.md: one cutout rig
VAULT_VISUAL_MOTIONS_FOLDER = "Templates/Motions"  # <name>.md: one motion clip
VAULT_VISUAL_EXPRESSIONS_FOLDER = "Templates/Expressions"  # <name>.md: one face expression
VAULT_VISUAL_FACES_FOLDER = "Templates/Faces"  # <name>.md: one face part set
VAULT_VISUAL_EFFECTS_FOLDER = "Templates/Effects"  # <name>.md: one saved effect stack
VAULT_VISUAL_CARDS_FOLDER = "Templates/Cards"  # <name>.md: one saved card method / variant
# Card methods (src/gallery/visuals/cards.py) and their structural variants, first = fallback
VISUAL_CARD_METHODS = {
    "figure": ("stacked", "split", "banner", "chart", "meter"),
    "figures": ("tiles", "strip", "list", "lead"),
    "compare": ("table", "transposed", "cards", "versus"),
    "ranking": ("bars", "list", "podium"),
    "steps": ("row", "column", "chevrons", "loop"),
    "timeline": ("axis", "vertical", "alternate"),
    "breakdown": ("bar", "donut", "waffle", "list"),
    "trend": ("headline", "chart", "side"),
    "change": ("columns", "stacked", "delta"),
    "tradeoff": ("columns", "ledger", "verdict", "stacked"),
    "definition": ("entry", "split", "glossary"),
    "quote": ("mark", "centred", "bar", "profile"),
    "callout": ("banner", "icon", "headline"),
    "profile": ("card", "side", "badge"),
    "matrix": ("quadrants", "plot"),
    "outline": ("indent", "columns"),
    "relations": ("hub", "list"),
    "checklist": ("checks", "agenda", "columns"),
    "digest": ("top", "cards", "summary"),
    "cover": ("left", "centred", "split"),
}
VISUAL_CARD_PICKS = ("auto", "all")  # variant: auto = picked from the data shape; all = contact sheet
VISUAL_CARD_DENSITY = {"compact": 0.66, "regular": 1.0, "airy": 1.4}  # spacing multiplier
VISUAL_CARD_ORDERS = ("given", "desc", "asc")
VISUAL_CARD_BATCH_MAX = 24  # cards per batch call (one per row / group)
VISUAL_CARD_UNIT_PREFIXES = ("$", "£", "€", "¥", "₹")  # Card unit before the number
VISUAL_CARD_SHEET_COLUMNS = 2  # variants: all contact sheet columns
# Card data semantics (column / fact keys, snake_case; structured keys, not text parsing)
VISUAL_CARD_PERSON_FACTS = ("born", "age", "email", "phone", "pronouns", "team", "job", "nationality", "joined")
VISUAL_CARD_ADDITIVE_KEYS = ("total", "count", "qty", "quantity", "stock", "units", "revenue", "sales", "amount",
                             "orders", "visits", "views", "downloads", "hours", "spend", "cost")  # summed in digests
VISUAL_CARD_DIGEST_ALL_ROWS = 8  # digest top / cards show every row up to this many
VISUAL_CARD_FACT_VALUE_RATIO = 1.6  # profile fact value size >= this x the label size
# One value-state rule for profile / digest / compare: 0 or false = bad (red); a stock-like column at or under
# the threshold = warn (amber); a price-like column with no unit -> note suggesting `unit`
VISUAL_CARD_LOW_KEYS = ("stock", "inventory", "qty", "quantity", "remaining", "available", "seats", "units")
VISUAL_CARD_LOW_THRESHOLD = 5
VISUAL_CARD_MONEY_KEYS = ("price", "cost", "fee", "revenue", "spend", "salary", "budget")
# Built card methods (card L4, src/gallery/visuals/card_build.py): a declarative layout of blocks bound to the
# method's own data shape, saved as a library card and used by name like a built-in method
VISUAL_CARD_BUILD_AS = ("hero", "title", "heading", "value", "label", "body", "caption", "delta", "chip")
VISUAL_CARD_BUILD_EACH_AS = ("grid", "rows", "columns", "chips")
VISUAL_CARD_BUILD_TONES = ("", "accent", "text", "soft", "muted", "good", "bad", "warn", "sign")
VISUAL_CARD_BUILD_MAX_LAYOUTS = 8
VISUAL_CARD_BUILD_MAX_BLOCKS = 80  # per layout, nested blocks counted
VISUAL_CARD_BUILD_MAX_DEPTH = 6
VISUAL_CARD_BUILD_MAX_FIELDS = 24
VISUAL_CARD_BUILD_LIST_MAX = 24  # entries per list field
VISUAL_CARD_SCENE_SCALE = 2.0  # Raster card scenes (pixel effects) at 2x, like stills
VISUAL_CARD_MIN_HEIGHT = 200  # Card height (with width: drawn at exactly that size)
VISUAL_LOOK_STATE_FILE = ".visual-looks.json"  # hidden per-owner: {"default": look name}
# Studio > Animation library (src/studio/library.py)
STUDIO_LIBRARY_STATE_FILE = ".studio-library.json"  # hidden per-owner: folders / tags / collections of items
ASSET_PACKS_STATE_FILE = ".asset-packs.json"  # Hidden per-owner: turned-off asset packs / items
STUDIO_LIBRARY_KINDS = ("rig", "motion", "expression", "face", "look", "template", "card", "effect", "storyboard",
                        "video", "sfx")  # list order; vault kinds not named here follow
STUDIO_LIBRARY_KIND_LABELS = {"rig": "Rigs", "motion": "Motion clips", "expression": "Expressions",
                              "face": "Faces", "look": "Looks", "template": "Templates", "card": "Card methods",
                              "effect": "Effect stacks", "storyboard": "Storyboards",
                              "video": "Video edit lists", "sfx": "Sound effects"}
STUDIO_NAME_MAX = 40  # folder level / tag / collection name
STUDIO_FOLDER_DEPTH = 3
STUDIO_TAGS_MAX = 20  # tags, and collections, per item
STUDIO_ORGANISE_MAX = 50  # items per organise call
STUDIO_AGENT_LIST_MAX = 60  # rows in find_visual action=list (Studio library)
# Animation library previews (src/studio/previews.py), rendered once, cached per item content
STUDIO_PREVIEW_CACHE_DIR = os.path.join(DATA_DIR, "cache", "studio-previews")  # <owner>/<item>/<variant>.<ext>
STUDIO_PREVIEW_VERSION = 1  # bump to re-render every cached preview
STUDIO_PREVIEW_PX = 240  # square preview tile (px)
STUDIO_PREVIEW_FPS = 12  # motion clip loops
STUDIO_PREVIEW_MAX_SECONDS = 4.0  # a clip loop: two cycles or the one-shot, at most this
STUDIO_PREVIEW_WORKERS = 2  # renders at once (the rest wait; lazy cards ask a few at a time)
STUDIO_PREVIEW_MAX_ITEMS = 4000  # cached files kept (oldest go first)
STUDIO_PREVIEW_WAVE_BARS = 48  # sound effect waveform bars
# reference rig (library item) a motion clip plays on, by the clip's first "for" kind; clips named here use
# theirs
STUDIO_PREVIEW_REF_RIGS = {"quadruped": "fox", "biped": "person", "bird": "bird", "plant": "deciduous_tree",
                           "object": "cloud", "vehicle": "automobile", "fish": "cloud", "": "person"}
STUDIO_PREVIEW_CLIP_RIGS = {"tail_wag": "fox", "stalk": "fox", "graze": "cow", "sway": "deciduous_tree",
                            "rain": "cloud_with_rain", "snow": "cloud", "steam": "hot_beverage",
                            "flicker": "light_bulb", "spin": "coin", "pulse": "sun", "sail": "outis_boat",
                            "ear_flick": "rabbit"}
STUDIO_PREVIEW_FACE_RIG = "person"  # expressions show on this library character's own face
# Studio item overview window (src/studio/overview.py)
STUDIO_OVERVIEW_PX = 360  # live preview square (px)
STUDIO_OVERVIEW_MAX_FIELDS = 40  # editable settings / colour slots listed per item
STUDIO_OVERVIEW_MAX_RIGS = 40  # rigs offered to try a motion clip / expression on
STUDIO_OVERVIEW_MAX_HISTORY = 20  # versions listed
STUDIO_CHIP_ID_MAX = 1900  # a studio chat chip's id (item ref + settings JSON); refs keep 2000
VISUAL_SAVED_VERSION = 1  # page format version (frontmatter visual_look / visual_template)
VISUAL_SAVED_NAME_MAX = 60
VISUAL_SAVED_MAX = 200  # looks, and templates, per owner
VISUAL_TEMPLATE_MAX_SLOTS = 24
VISUAL_TEMPLATE_MAX_BYTES = 200_000  # stored spec JSON
VISUAL_SLOT_TYPES = ("text", "image", "colour", "number", "list", "bool")
VISUAL_LOOK_VARIATIONS = 6  # look editor variations strip
VISUAL_LOOK_BACKDROP_MAX = 1920  # sample photo behind name strap previews (px, each side)
VISUAL_TITLE_WRAP_LINES = 4  # Checks fit "wrap": lines before an ellipsis
VISUAL_SCENE_TEXT_SIZE_MAX = 400  # Largest scene text size (px of the frame)
VISUAL_FONT_SETTING_CHOICES = ("theme", "worksans", "figtree", "sans", "opendyslexic", "serif", "mono")
VISUAL_APP_DEFAULT_FONT = "worksans"  # app theme default face (static/js/ui/theme/tokens.js DEFAULT_FONT)
VISUAL_APP_FONT_FAMILY = {"worksans": "worksans", "mono": "mono", "sans": "sans", "serif": "serif",
                          "opendyslexic": "opendyslexic"}  # app theme font id -> visuals family
VISUAL_LIGHT_THEME_PRESETS = ("light", "paper", "cute")  # built-in app themes with a light background
VISUAL_OUTPUT_MAX_MB_RANGE = (1, 500)  # was (1, 200)
VISUAL_SCENE_LOSSY_ABOVE = 8 * 1024 ** 2
VISUAL_SCENE_LOSSY_QUALITIES = (85, 70, 50)
VISUAL_SCENE_RICH_QUALITY = 92  # first lossy pass for grain / gradients / pictures (85 bands dark gradients)
VISUAL_SCENE_ANIM_TARGET_BPS = 800 * 1024
VISUAL_SCENE_ANIM_TARGET_ABOVE_PX = 1_000_000  # frame pixels above which that bytes-per-second target applies
VISUAL_SCENE_PROJECT_AFTER = 12  # frames before the size projection may switch to lossy
VISUAL_APNG_COMPRESS = 6  # zlib level per APNG frame
VISUAL_SVG_MAX_BYTES = 512 * 1024  # per raw SVG frame
VISUAL_SVG_MAX_FRAMES = 60
VISUAL_SVG_DEFAULT_FPS = 8
VISUAL_SVG_TIMEOUT_SECONDS = 20  # per rsvg-convert call
# Diagram canvas (setting visual_canvas; per-call field canvas)
VISUAL_CANVAS_MODES = ("fit", "template", "fixed")
VISUAL_CANVAS_DEFAULT = "fit"
VISUAL_CANVAS_FIT_MIN_WIDTH = 360  # fit never narrower (px, before scale)
VISUAL_CANVAS_MAX_HEIGHT = 4000  # canvas_height for fixed
# visual-tool recipes (src/gallery/visuals/recipes.py)
VISUAL_RECIPE_FIELD_MAX_CELLS = 65536  # 2-D grid cells (256 x 256); twin outis_anim.MAX_CELLS
VISUAL_RECIPE_FIELD_MAX_ROW = 400  # 1-D cells
VISUAL_RECIPE_FIELD_MAX_KEYFRAMES = 241  # frames given / sampled
VISUAL_RECIPE_FIELD_MAX_SAMPLES = 400_000  # cells x frames after interpolation (scene size, vector cells)
VISUAL_RECIPE_FIELD_RASTER_ABOVE = 4096  # 2-D grids with more cells draw as one picture per frame (sprite)
VISUAL_RECIPE_FIELD_RASTER_SAMPLES = 16_000_000  # cells x frames on the picture path (memory ~4 B each)
VISUAL_RECIPE_FIELD_KEY_RATE = 10  # frames per second: formula sampling, value interpolation
VISUAL_RECIPE_FIELD_DURATION = 6.0  # s, default span of an animated field
VISUAL_RECIPE_FIELD_HOLD_SHARE = 0.25  # Default end hold <= this share of a given duration
VISUAL_RECIPE_FIELD_GAP_MIN_CELL = 16  # px: grid auto draws hairline gaps only on cells this big
VISUAL_RECIPE_FIELD_SOURCE_EXT = (".json", ".csv", ".tsv")  # field source / from_workspace values file
# Data colour scales (src/gallery/visuals/colourscale.py; twin docker/sandbox/outis_anim.py)
VISUAL_SCALE_MODES = ("auto", "fixed", "frame", "log", "symmetric", "percentile")
VISUAL_SCALE_PERCENTILE = 2.0  # percentile mode: clip p% at each end
VISUAL_SCALE_AUTO_FRAME_SHARE = 0.25  # auto -> frame when a frame's spread is under this share
VISUAL_RECIPE_MAX_ITEMS = 60  # transfer things, cycle stages x 6, counters
VISUAL_RECIPE_MAX_PARTICLES = 600
# codes (src/gallery/visuals/codes.py, zxing-cpp) + annotate recipe
VISUAL_CODE_FORMATS = ("qr", "datamatrix", "aztec", "pdf417", "code128", "code39", "ean13", "ean8", "upca", "itf")
EXTRACT_CODES_PDF_PAGES = 12  # extract_text mode=codes: PDF pages read per call
VISUAL_ANNOTATE_MAX_HOTSPOTS = 12
VISUAL_ANNOTATE_MAX_FIELDS = 6  # detail rows per card
VISUAL_ANNOTATE_STEP = 1.2  # s between cards (sequence)
VISUAL_ANNOTATE_EXPAND = 0.6  # s a card takes to grow
VISUAL_ANNOTATE_HOLD = 2.0  # s on the finished picture before the loop
# visual-tool from_workspace (src/gallery/visual_import.py): frames folder / file convert
VISUAL_IMPORT_IMAGE_EXT = (".png", ".webp", ".jpg", ".jpeg", ".gif")  # frame files in a folder
VISUAL_IMPORT_ANIM_EXT = (".webp", ".gif", ".apng", ".png")  # animated file -> WebP
VISUAL_IMPORT_VIDEO_EXT = (".mp4", ".webm", ".mov", ".mkv", ".m4v")  # ffmpeg in the sandbox only
VISUAL_IMPORT_SPEC_EXT = (".json",)
VISUAL_IMPORT_SCRIPT_EXT = (".py",)
VISUAL_IMPORT_SVG_EXT = (".svg",)  # SVG file served as itself (CSS / SMIL animation kept)
VISUAL_IMPORT_SVG_MAX_BYTES = 25 * 1024 ** 2  # imported .svg file cap (raw svg / frames: VISUAL_SVG_MAX_BYTES)
VISUAL_IMPORT_MANIFEST = "frames.json"  # outis_anim.Frames writes it beside the frames
VISUAL_IMPORT_SCRIPT_COPY = "script.py"  # outis_anim.Frames copies the running script here
VISUAL_IMPORT_DEFAULT_FPS = 12
VISUAL_IMPORT_MAX_SIDE = 1280  # imported frames scaled down to this longest side
VISUAL_IMPORT_MAX_WORK_PIXELS = 700_000_000  # frames x width x height staged on disk (temp PNGs)
VISUAL_IMPORT_BATCH = 120  # frame files per image-worker job
VISUAL_IMPORT_THREADS = 8  # decode threads inside that job
VISUAL_IMPORT_MANIM_MAX_SIDE = 1920
VISUAL_IMPORT_MANIM_MAX_FPS = 30  # ... and every other frame above this rate (the .mp4 keeps them all)
VISUAL_IMPORT_MANIM_QUALITIES = (78, 65, 50)
VISUAL_IMPORT_CHECK_HEIGHT = 540  # frames measured at this height
VISUAL_IMPORT_EMPTY_INK = 0.005  # frame 0 drawn on less than this share of pixels ...
VISUAL_IMPORT_EMPTY_RATIO = 0.2  # ... and under this share of the later peak = "nearly empty" note
VISUAL_IMPORT_TEXT_MAX_INK = 0.35  # busier frames (photos, filled art) skip the lettering check
VISUAL_IMPORT_GLYPH_MIN = 0.01  # letter-sized blobs: taller than this share of the frame height ...
VISUAL_IMPORT_GLYPH_MAX = 0.08  # ... and up to this
VISUAL_IMPORT_TINY_TEXT = 0.027  # letters under this share (29 px at 1080p; Manim Text font_size < 26) count as tiny
VISUAL_IMPORT_TINY_MIN_GLYPHS = 4  # tiny note needs at least this many tiny letters ...
VISUAL_IMPORT_TINY_SHARE = 0.35  # ... making up at least this share of all letters
VISUAL_IMPORT_LINE_GAP = 2.0
VISUAL_IMPORT_LINE_HEIGHT_RATIO = 0.6  # ... in its row, at least this height ratio (lone grid ends / dots are not text)
VISUAL_IMPORT_RAW_STAGE_BYTES = 1536 * 1024 ** 2
VISUAL_IMPORT_VIDEO_TIMEOUT_SECONDS = 180  # ffmpeg frame extract in the sandbox
VISUAL_IMPORT_SCRIPT_KEEP_CHARS = 60_000  # script text kept in the spec
VISUAL_IMPORT_FIND_DEPTH = 2  # .py -> its frames folder: dirs searched below the script's folder
# visual-tool route memory per model + error ladder (src/gallery/visuals/route_stats.py)
VISUAL_ROUTE_STATS_FILE = os.path.join(DATA_DIR, "visual_route_stats.json")
VISUAL_ROUTE_STATS_MAX_MODELS = 64
VISUAL_ROUTE_LADDER_AFTER = 2  # validation failures on one route in a turn -> name the next route
VISUAL_ROUTE_FAIL_FLAG = 3  # failures (no success) before a route is called failing
VISUAL_ROUTE_UNDONE_WINDOW_SECONDS = 86400  # an agent visual deleted within this counts as undone
# model-facing text as a contract
VISUAL_ERROR_REFERENCE_MAX_CHARS = 1600  # an error carries its reference inline up to this; longer = the about= line
VISUAL_SEEN_NOTES_CHATS = 512  # chats whose shown visual-tool notes are remembered (once per chat)
VISUAL_SEEN_NOTES_PER_CHAT = 400  # note texts remembered per chat
VISUAL_PROBE_EXAMPLE_DURATION = 2  # the probe template's clip length (s) and fps: answers "does X do Y"
VISUAL_PROBE_EXAMPLE_FPS = 6
VISUAL_PREVIEW_SHEET_WIDTH = 960  # contact sheet (first / middle / last frame) for vision models
VISUAL_PREVIEW_LONG_SECONDS = 8  # past this, 2 more sheet frames per this many seconds
VISUAL_PREVIEW_MAX_FRAMES = 9  # sheet frames cap (3x3 grid)
VISUAL_PREVIEW_JPEG_QUALITY = 80
# The render report (src/gallery/visuals/render_report.py) and looks at the delivered file
RENDER_REPORT_MAX_SAMPLES = 240  # engine samples per clip (every frame up to this many)
RENDER_REPORT_HIDDEN_SECONDS = 1.0  # a character fully out of frame this long: note
RENDER_REPORT_OFF_FRAME_SHARE = 0.5  # more than this share of a character outside the frame ...
RENDER_REPORT_OFF_FRAME_SECONDS = 0.5  # ... this long (from the first frame: any length): note
RENDER_REPORT_DEPTH_TOLERANCE_PX = 6  # base lines closer than this count as level (depth note) ...
RENDER_REPORT_DEPTH_TOLERANCE_SHARE = 0.1  # ... or than this share of the character's height on screen
RENDER_REPORT_GROUND_CHANGE_PX = 4.0
RENDER_REPORT_OVERLAP_SHARE = 0.15  # outline overlap (share of the narrower) where a gap was asked: note
RENDER_REPORT_CAMERA_STILL_PX = 0.05  # camera moving less than this per frame (screen px) is still
RENDER_REPORT_CAMERA_MOVE_PX = 6.0  # A camera run travelling less than this in all (px) is a flicker
RENDER_REPORT_CAMERA_SETTLED_SHARE = 0.9  # a camera move's "90 %" point
RENDER_REPORT_SAME_GROUND_SHARE = 0.03  # Feet this close (share of H) stand on one ground line
RENDER_REPORT_CAST_OVERLAP_SHARE = 0.5  # Two characters overlapping this much of the narrower are noted
RENDER_REPORT_COVERED_SHARE = 0.4  # An actor this much under front scenery is noted
RENDER_REPORT_CHECK_MODULES = ("src.gallery.visuals.depth", "src.gallery.visuals.cover",  # Render
                               "src.gallery.visuals.pose_read",  # report checks, loaded before every report
                               "src.gallery.visuals.verb_check")  # Grip / placed
RENDER_REPORT_CAMERA_GAP_SECONDS = 0.5  # Camera pauses shorter than this join one move (a follow)
RENDER_REPORT_ZOOM_DRIFT = 0.02  # zoom change (log) after the last camera key that counts as a creep
RENDER_REPORT_CAPTION_READ_SECONDS = 1.0  # a caption fully visible for less: note
RENDER_REPORT_TEXT_LINES = 40  # report lines in a tool result (the stored report is whole)
RENDER_REPORT_MIN_PICK_GAP = 0.25  # frame picks closer than this (s) merge
VISUAL_CLOSEUP_MAX = 6  # close-up crops on the close-up sheet
VISUAL_CLOSEUP_TILE_PX = 360  # close-up tile height (px; crops come from the full-size frame)
VISUAL_CLOSEUP_PAD = 0.25  # crop padding, share of the character box's longer side
VISUAL_LOOK_MAX_TIMES = 12  # inspect_media at: most times in one look
VISUAL_LOOK_SCAN_FRAMES = 16  # Default look scans this many moments, picks by change
VISUAL_LOOK_SCAN_WIDTH = 160  # ... drawn this wide (greyscale) for the change measure
VISUAL_SUMMARY_SCAN_MAX = 240  # visual-tool summary scans every frame up to this many
VISUAL_SCAN_CHANGE_LEVEL = 3  # ... a scanned grey pixel changes past this (0-255; lossy noise below)
VIDEO_LOOK_WIDTH = 640  # video frames for the model (inspect_media in the sandbox, previews)
VIDEO_LOOK_DEFAULT_FRAMES = 4  # spread over a video when no times are given
VIDEO_LOOK_TIMEOUT_SECONDS = 120  # one frame-grab run (app or sandbox)
VIDEO_LOOK_MAX_FRAMES = 9  # render_video preview sheet: cut / marker frames
IMAGE_MODEL_WEBP_QUALITY = 90  # Image model results stored as lossy WebP
TIME_CALC_MAX_OCCURRENCES = 500  # time_calc next_occurrences bound
YOUTUBE_RESULTS_DEFAULT = 20  # youtube_tool max_results when not given
YOUTUBE_RESULTS_MAX = 50  # Asked over this = error, never a silent cut
# "Edit with agent" on one block (src/vault/block_edit.py)
BLOCK_EDIT_MAX_TOKENS = 4000
BLOCK_EDIT_TIMEOUT_SECONDS = 120
BLOCK_EDIT_SOURCE_CHARS = 20000
BLOCK_EDIT_CONTEXT_CHARS = 6000
BLOCK_EDIT_INSTRUCTION_CHARS = 4000
BLOCK_EDIT_HISTORY_TURNS = 8
# opt-in diagram PNG export (rsvg-convert)
DIAGRAM_PNG_MAX_SVG_BYTES = 4 * 1024 * 1024
DIAGRAM_PNG_MAX_DIAGRAMS = 40
DIAGRAM_PNG_TIMEOUT_SECONDS = 30
DIAGRAM_PNG_ZOOM = 2.0
# Report diagrams (setting research_diagrams)
RESEARCH_DIAGRAMS_MODES = ("classic", "visuals")

# web_fetch watch modes + watch_* actions; one snapshot file per owner
WEB_WATCH_DIR = os.path.join(DATA_DIR, "web_watch")
WEB_WATCH_MAX_KEYS_PER_OWNER = 500  # oldest dropped
WEB_WATCH_MAX_SEEN_IDS = 200  # per watch
WEB_WATCH_FEED_ITEMS = 10  # default shown
WEB_WATCH_FEED_MAX_ITEMS = 50
WEB_WATCH_FEED_PARSE_MAX_CHARS = 2_000_000  # Larger not parsed
WEB_WATCH_FEED_ENTITY_MAX = 200  # Internal entities used
WEB_WATCH_FEED_ENTITY_VALUE_MAX = 2000  # longer shown raw
WEB_WATCH_SUMMARY_CHARS = 300  # per item excerpt
WEB_WATCH_RELEASE_NOTES_CHARS = 1500
WEB_WATCH_ACTION_TIMEOUT_SECONDS = 120  # Whole watch_* run
GITHUB_API_BASE = "https://api.github.com"
HUGGINGFACE_API_BASE = "https://huggingface.co/api"

# Bulk tidy (src/data/bulk_tidy.py), journaled for `undo`
BULK_TIDY_MAX_ITEMS = 200  # per call
BULK_TIDY_JOURNAL_FILE = os.path.join(DATA_DIR, "bulk_tidy_runs.json")
BULK_TIDY_JOURNAL_KEEP = 50  # per owner
# manage_memory add items per call; atoms are one-liners, more is a wiki page (flood guard)
MEMORY_ADD_LIST_MAX = 50
# Edit / delete without memory_id: ids of the closest memories by the call's text
MEMORY_ID_HINT_MAX = 3
MEMORY_ID_HINT_TEXT_CHARS = 80
# Owned selector refusals (src/tools/runtime/resources.py OwnedIdentityError)
OWNED_IDENTITY_KINDS = ("not_found", "ambiguous", "trashed", "changed", "unavailable", "unknown_action",
                        "missing_arg")
OWNED_IDENTITY_CANDIDATES_SHOWN = 5  # ids listed in an ambiguous-prefix refusal
# Manual clean-up runs (src/data/housekeeping_runs.py)
HOUSEKEEPING_RECORD_ITEMS = 300  # per run
# Background run step timeline (core/run_steps.py, AutomationRun.steps "items")
RUN_STEP_KINDS = ("stage", "model", "tool", "write", "warn", "error", "note")
RUN_STEPS_MAX = 400  # per run; later model / tool / note steps only counted
RUN_STEPS_BAD_EXTRA = 50  # warn / error steps kept past the cap
RUN_STEPS_LABEL_CHARS = 160
RUN_STEPS_DETAIL_CHARS = 300
RUN_STEPS_EXCERPT_CHARS = 400  # optional stored excerpt (outside content labelled)
RUN_STEPS_COUNTS_MAX = 8  # count keys per step
RUN_STEPS_FLUSH_SECONDS = 1.5  # live writes to the run row at most this often
# Holder built-in for chat-turn memory extraction runs (rows only when it wrote or failed)
MEMORY_EXTRACT_ACTION = "memory_extract"
# Organise cards, one per item
ORGANISE_CARD_AREAS = ("chats", "documents", "notes", "wiki")
ORGANISE_CARD_SOURCE_CHARS = 24000  # head + tail
ORGANISE_CARD_REPLY_TOKENS = 900  # per build
ORGANISE_CARD_SUMMARY_WORDS = (150, 300)  # never padded
# Wiki page summary = what the page is, no values (knowledge.md "Library structure")
ORGANISE_CARD_WIKI_SUMMARY = ("one line (<= 25 words) saying what the page is; a person or organisation only as "
                              "a [[Name]] link to their entity page (\"[[Sam]]'s car\"); no other names, facts, "
                              "values, numbers or dates (they go stale; the page and its MOC outline hold them)")
KNOWLEDGE_ENTITY_LINK = "a page about a person's or org's thing links their entity page ('[[Sam]]'s car'), never a bare name"
ORGANISE_CARD_FACTS = 8  # per card
ORGANISE_CARD_TAGS = 6
ITEM_TAGS_MAX = 12  # Per chat / document
DOC_LINK_RESOLVE_MAX = 100  # Per resolve call
ORGANISE_CARD_ENTITIES = 12
ORGANISE_CARD_LINKS = 40  # per card
ORGANISE_CARD_NEIGHBOURS = 8  # per card
ORGANISE_CARD_NEIGHBOUR_FLOOR = 0.3  # min similarity
ORGANISE_CARD_MIN_CHARS = 40  # shorter: no model call
ORGANISE_CARD_RUN_TOKENS = 300000  # per nightly run
ORGANISE_EMBED_BATCH = 64  # Card vectors per embedding call
ORGANISE_CARD_KNOWN_TAGS = 40  # shown for reuse
ORGANISE_CARD_FACT_CHARS = 240  # per fact
ORGANISE_CARD_NAME_CHARS = 80  # per name
ORGANISE_CARD_CALL_FAILS = 3  # fail streak ends pass
# A card that keeps failing rests (not rebuilt) for a while; state per owner
WIKI_REVIEW_WALK_STEER_DELAY = 2.0  # S; quick walk clicks become one message to the chat
MEMORY_FOLD_RUN_TITLE = "Memory: fold into pages"  # A fold run's name in Activity
ORGANISE_CARD_FAIL_REST = 3  # failures in a row before it rests
ORGANISE_CARD_FAIL_REST_HOURS = 24
ORGANISE_CARD_FAILS_FILE = os.path.join(DATA_DIR, "organise_card_fails.json")
# Nightly aliases pass (src/organise/page_tags.py)
ORGANISE_TAGS_BATCH = 20  # pages per model call
ORGANISE_TAGS_LINE_CHARS = 240  # first-lines text per page
ORGANISE_TAGS_ALIASES = 5  # aliases one pass adds per page
ORGANISE_TAGS_ALIAS_CHARS = 60
ORGANISE_TAGS_REPLY_TOKENS = 1600  # per call
ORGANISE_TAGS_STATE_FILE = os.path.join(DATA_DIR, "organise_tags.json")  # per owner: {page id: body hash}
# model-free clustering (embeddings + links -> Louvain)
ORGANISE_CLUSTER_MAX = 60  # per cluster
ORGANISE_CLUSTER_MIN = 3  # smaller merge into neighbour
ORGANISE_CLUSTER_SEED = 107  # deterministic shuffle
ORGANISE_CLUSTER_RESOLUTION = 1.0  # x2 per split level
ORGANISE_CLUSTER_NEIGHBOURS = 8  # per card
ORGANISE_CLUSTER_MIN_SIMILARITY = 0.35  # no edge below
ORGANISE_CLUSTER_LINK_WEIGHT = 1.0  # [[link]] edge
ORGANISE_CLUSTER_FOLDER_WEIGHT = 0.2  # same-folder prior
ORGANISE_CLUSTER_FOLDER_BOOST = 0.25  # intra-folder boost
ORGANISE_DUP_SIMILARITY = 0.9  # near-duplicate cosine
ORGANISE_DUP_TITLE_GROUP_MAX = 5  # more = generic title
ORGANISE_DUP_MAX = 200  # to boundary step
ORGANISE_LINE_TITLES = 3  # per cluster line
ORGANISE_LINE_TAGS = 4  # per cluster line
ORGANISE_LINE_FOLDERS = 2  # per cluster line
ORGANISE_LINE_LINKS = 5  # by link count
ORGANISE_LINE_TITLE_CHARS = 48
# Organise perspectives = persona lenses (``tidy_lens``)
ORGANISE_STEPS = ("global", "local", "harvest", "jury")
ORGANISE_STEP_PERSONAS_DEFAULT = {  # settings organise_<step>_personas; 1 = no synthesis
    "global": ("librarian", "researcher", "critic"),
    "local": ("librarian", "researcher", "writer"),
    "harvest": ("researcher", "planner", "sysadmin"),
    "jury": ("critic", "researcher", "librarian"),
}
ORGANISE_MAX_PERSPECTIVES = 6  # per step
ORGANISE_OPS = ("move", "subfolder", "rename", "tag", "merge", "split", "rewrite", "link", "create",
                "entity_link", "entity_create", "harvest", "archive", "trash", "keep", "report", "undo",
                "ask")  # Page re-look question (src/organise/page_review.py)
ORGANISE_UNTRUSTED_OPS = ("link", "create", "move", "entity_link")  # only ops for untrusted items
ORGANISE_NO_TARGET_OPS = ("create", "keep", "report", "undo")  # may name no item
ORGANISE_CALL_TOKENS_MAX = 60000  # per call (Lost in the Middle)
ORGANISE_REPLY_TOKENS = 3000  # per perspective
ORGANISE_SYNTH_REPLY_TOKENS = 4000  # synthesis
ORGANISE_RETRY_ECHO_CHARS = 4000  # Bad reply echoed in JSON retry
ORGANISE_OPS_PER_PERSPECTIVE = 60  # per reply
ORGANISE_FINDINGS_MAX = 12  # per reply
ORGANISE_FINDING_CHARS = 240
ORGANISE_REASON_CHARS = 240
ORGANISE_CALL_TIMEOUT_SECONDS = 300
ORGANISE_RUN_TOKENS_DEFAULT = 0  # setting organise_run_tokens; 0 = no limit (the time limit ends a run)
ORGANISE_RUN_SECONDS_DEFAULT = 7200  # setting organise_run_limit_seconds; 0 = until all is done
ORGANISE_RUN_SECONDS_RANGE = (300, 86400)
ORGANISE_BATCH_ITEMS_DEFAULT = 5  # setting organise_batch_items: pages / memories per re-check call
ORGANISE_BATCH_ITEMS_RANGE = (1, 50)
ORGANISE_REVIEW_DAYS_DEFAULT = 90  # setting organise_review_days: a looked-at item rests this long; 0 = for good
ORGANISE_REVIEW_DAYS_MAX = 3650
ORGANISE_LOOKED_FILE = os.path.join(DATA_DIR, "organise_looked.json")  # per owner: what a run looked at, when
ORGANISE_PLAN_SHARE = 0.6  # run time gone before planning stops for the re-check steps
ORGANISE_RUN_TOKENS_RANGE = (50000, 10000000)
PERSONA_TIDY_LENS_MAX = 600  # 2-4 dense lines
PERSONA_REVIEW_LENS_MAX = 600  # System Review lens
# Organise engine
ORGANISE_REMOVE_DAYS = 30  # recent moves locked except merge/split
ORGANISE_STATE_FILE = os.path.join(DATA_DIR, "organise_state.json")  # per owner
ORGANISE_CARD_SHARE = 0.4  # card refresh budget share
ORGANISE_GLOBAL_TOKENS = 30000  # global step, largest first
ORGANISE_LOCAL_TOKENS = 40000  # per local call; chunked
ORGANISE_HANDOFF_MAX = 120  # boundary hand-offs
ORGANISE_BOUNDARY_PAIRS = 60  # boundary pairs
ORGANISE_FOLDERS_CHARS = 9000  # ~3k tokens
ORGANISE_INDEX_MIN_PAGES = 3  # fewer: no index page
ORGANISE_INDEX_SUMMARY_CHARS = 160  # per child line
ORGANISE_INDEX_ITEMS = 200  # per index
# Run entry points (buttons, organise_wiki tidy, /tidy, weekly)
ORGANISE_SCOPE_NEAR = 24  # page + neighbours
ORGANISE_SCOPE_PATHS = 20  # per scoped Tidy
# Long housekeeping stops on no progress only (setting organise_stall_timeout_seconds)
ORGANISE_STALL_TIMEOUT_SECONDS = 600  # 0 = never
ORGANISE_STALL_TIMEOUT_MIN = 60
# last stop for a stall-only run that keeps pinging (loop bug); real work stalls long before
HOUSEKEEPING_RUN_SAFETY_CAP_SECONDS = 48 * 3600
# Planned clusters kept until a run applies them ("Run again" resumes)
ORGANISE_PLAN_CACHE_FILE = os.path.join(DATA_DIR, "organise_plans.json")  # per owner
ORGANISE_PLAN_CACHE_DAYS = 7
ORGANISE_PLAN_CACHE_JOURNAL_BYTES = 2_000_000  # Plan puts appended, folded into the file past this
# Review jury: metrics + sample -> keep / report / undo
ORGANISE_REVIEW_SAMPLE = 40  # shown to jury
ORGANISE_REVIEW_CHANGE_CHARS = 360  # per line
ORGANISE_REVIEW_PROBES = 30  # retrieval probes
ORGANISE_REVIEW_PROBE_TOP = 5  # hit if in top N
ORGANISE_REVIEW_PROBE_WORDS = 14  # per query
ORGANISE_REVIEW_PROBE_MIN = 5  # fewer: never serious
ORGANISE_REVIEW_SEED = 107
# "seriously worse" thresholds; jury undo needs one, else report
ORGANISE_REVIEW_PROBE_DROP = 0.15  # absolute drop
ORGANISE_REVIEW_BROKEN_RISE = (5, 0.05)  # >= max(n, share x pages)
ORGANISE_REVIEW_ORPHAN_RISE = (10, 0.15)  # >= max(n, share x pages)
ORGANISE_REVIEW_DUP_RISE = (5, 0.05)  # >= max(n, share x pages)
ORGANISE_REVIEW_PAGE_LOSS = (5, 0.2)  # beyond recorded merges/trash
# per-hunk model review after code checks
ORGANISE_HUNK_REVIEW_TOKENS_DEFAULT = 100000  # setting organise_hunk_review_tokens
ORGANISE_HUNK_REVIEW_TOKENS_RANGE = (10000, 2000000)
ORGANISE_HUNK_REVIEW_CHARS = 6000  # per text; longer clipped, no edit
ORGANISE_HUNK_REVIEW_REPLY_TOKENS = 300  # accept / reject
ORGANISE_HUNK_REVIEW_EDIT_TOKENS = 2500  # edit allowed
ORGANISE_HUNK_REVIEW_FAILS = 3  # fail streak stops reviewer
# Document split (src/organise/doc_split.py)
ORGANISE_DOC_SPLIT_CHARS = 12000  # min document chars
ORGANISE_DOC_SPLIT_MAX_PARTS = 8  # per split
ORGANISE_DOC_TITLE_CHARS = 120  # per part title
# Chat harvest -> memories / entities / skills / wiki; emptied chats archived
ORGANISE_HARVEST_IDLE_DAYS = 2  # quiet before harvest
ORGANISE_HARVEST_WINDOW_CHARS = 48000  # per item; long chats split
ORGANISE_HARVEST_BATCH_CHARS = 72000  # per step call (~20k tokens)
ORGANISE_HARVEST_REPLY_TOKENS = 6000  # lens reply
ORGANISE_HARVEST_SYNTH_REPLY_TOKENS = 8000  # synthesis reply
ORGANISE_HARVEST_CONTEXT_CHARS = 12000  # "already known" per call
ORGANISE_HARVEST_KNOWN_MEMORIES = 40  # per call
ORGANISE_HARVEST_KNOWN_PAGES = 8  # append targets per chat
ORGANISE_HARVEST_WRITES_PER_ITEM = 12  # per item
ORGANISE_HARVEST_MEMORY_CHARS = 300
ORGANISE_HARVEST_WIKI_CHARS = 6000  # per wiki write
ORGANISE_HARVEST_SKILL_STEPS = 10
# admin-only settings, hidden from non-admins
ADMIN_ONLY_SETTING_KEYS = ("approval_reviewer_notes", "approval_reviewer_notes_default",
                           "approval_reviewer_notes_off",
                           "agent_system_prompt", "agent_prompt_sections",
                           "lookout_instructions", "lookout_feedback", "lookout_actions_off",
                           "notify_channels", "notify_sources", "notify_email_to",
                           "notify_email_account_id", "notify_webhook_integration_id",
                           "notify_webhook_payload_template",
                           "notify_phone_when_desktop_active",
                           "approval_watch_patterns", "approval_blocked_patterns", "trusted_mcp_servers",
                           "trusted_integrations", "automation_unattended_tools", "tool_path_extra_roots",
                           "python_packages_allow_custom_index", "python_packages_index_url",
                           "urgent_email_prompt", "email_writing_style", "email_writing_styles_by_account",
                           "document_writing_style", "app_public_url", "search_url",
                           "email_auto_reply_by_account", "email_auto_reply_message",
                           "forge_url", "forge_vault_entry", "outis_source_repo",  # Forge
                           "forge_commit_name", "forge_commit_email", "forge_coauthor",
                           "forge_agent_name", "forge_agent_email")
# Forge git token env + default Vault entry (src/integrations/forge.py)
FORGE_TOKEN_ENV = "FORGEJO_TOKEN"
FORGE_VAULT_ENTRY_DEFAULT = "forgejo_token"
# Forge probe via egress proxy by IP (names misroute)
EGRESS_PROXY_URL = os.getenv("OUTIS_EGRESS_PROXY", "").strip() or "http://172.30.99.3:8888"
FORGE_PROBE_TIMEOUT_SECONDS = 4.0  # per step
FORGE_STATUS_CACHE_SECONDS = 5.0  # fresh=1 skips
# Commit identity in forge repos
FORGE_IDENTITY_CACHE_SECONDS = 600.0
FORGE_IDENTITY_FAIL_CACHE_SECONDS = 30.0
FORGE_CACHE_MAX = 64  # token accounts / probes kept
FORGE_AGENT_NAME_DEFAULT = "Outis agent"
FORGE_SANDBOX_GIT_DIR = "~/.config/outis/git"  # sandbox home, written by the forge prelude
# Forgejo issues <-> project task list (src/integrations/forge_issues*.py)
FORGE_API_TIMEOUT_SECONDS = 15.0  # per API call
FORGE_API_REPLY_MAX_BYTES = 4_000_000  # one API answer
FORGE_ISSUES_PAGE_SIZE = 50  # issues per API page
FORGE_ISSUES_MAX_PAGES = 20  # pages per sync pull (1000 issues)
FORGE_ISSUES_SYNC_SECONDS = 600  # scheduled sync per enabled project
FORGE_ISSUES_SOON_SECONDS = 20  # after a task edit in a synced list
FORGE_ISSUES_SINCE_SLACK_SECONDS = 120  # pull "since" overlap (clock skew)
FORGE_ISSUES_ALERT_AFTER = 3  # failed syncs in a row before a Needs-you alert
FORGE_ISSUES_BODY_CHARS = 1_500  # issue body summary in the task
FORGE_ISSUES_TOOL_LIST_MAX = 50  # find_issues list rows
FORGE_ISSUES_TOOL_COMMENTS_MAX = 50  # find_issues show: comments
FORGE_ISSUES_TOOL_TEXT_CHARS = 4_000  # find_issues show: body / comment text
FORGE_ISSUES_PREFS_KEY = "forge_issues_state"  # per-project sync state {pid: {...}} in user prefs
FORGE_ISSUES_LISTS_CACHE_SECONDS = 30  # Synced list ids kept for the trust checks
ISSUE_TOOL_ACTIONS = {"find_issues": ("list", "show", "ci", "milestones"),
                      "change_issue": ("create", "comment", "close", "reopen", "label")}
ISSUE_TOOLS = frozenset(ISSUE_TOOL_ACTIONS)
# CI status, milestones, dependency watch for known forge repos (src/integrations/forge_watch.py)
FORGE_WATCH_FILE = os.path.join(DATA_DIR, "forge_watch.json")  # per owner: listed repos, switches, state
FORGE_WATCH_REPOS_MAX = 50  # listed repos per owner
FORGE_CI_CHECK_SECONDS = 300  # CI state per repo
FORGE_CI_TASKS_LIMIT = 50  # action tasks read per check (newest first)
FORGE_CI_ALERT_AFTER = 2  # failed default-branch runs in a row before a Needs-you alert
FORGE_CI_LOG_TAIL_CHARS = 12_000  # find_issues ci run: log tail per failed job
FORGE_CI_LOG_JOBS_MAX = 3  # failed jobs whose log is shown
FORGE_MILESTONES_CHECK_SECONDS = 1_800  # forge milestones per repo
FORGE_DEPS_CHECK_SECONDS = 7 * 86_400  # dependency watch per repo (weekly)
FORGE_DEPS_MAX_PACKAGES = 150  # pinned packages checked per repo
FORGE_DEPS_FILES_MAX = 6  # requirements*.txt + pyproject.toml read per repo
FORGE_DEPS_FILE_MAX_BYTES = 256 * 1024
FORGE_DEPS_SHOWN_MAX = 30  # outdated / findings listed in the Log entry and the Overview
PYPI_JSON_URL = "https://pypi.org/pypi"  # package JSON API (latest version, known vulnerabilities per release)
PYPI_TIMEOUT_SECONDS = 10.0
FORGE_REPOS_PICK_MAX = 200  # New project from: repo list
PROJECT_FROM_KINDS = ("repo", "folder", "email", "research")
PROJECT_FROM_PICKS_MAX = 40
PROJECT_FROM_FOLDER_DEPTH = 2  # workspace folders offered (under Shared/, Chats/<chat>/)
# Full Organise run re-checks due Outis memories (keep/rewrite/trash, undoable)
ORGANISE_MEMORY_REVIEW_SETTINGS = 6  # per memory
ORGANISE_MEMORY_REVIEW_MANUAL = 2  # per memory
ORGANISE_MEMORY_REVIEW_MANUAL_CHARS = 500  # per section
ORGANISE_MEMORY_REVIEW_NEWER = 30  # newer related
ORGANISE_MEMORY_REVIEW_CONTEXT_CHARS = 12000  # per call
# Wiki page review fields (src/vault/stale.py; knowledge.md "Wiki review")
VAULT_REVIEW_EVERY = {"week": 7, "month": 30, "year": 365, "never": 0}  # review_every -> days (0 = never due)
VAULT_REVIEW_STATES = ("needs_more", "in_review")  # frontmatter review
VAULT_REVIEW_CHANGED_LINES = 3  # changed since review: lines added or removed since reviewed_hash
VAULT_REVIEW_NOTE_CHARS = 200  # review_note
# Page follow-up date (frontmatter, YYYY-MM-DD or YYYY-MM-DDTHH:MM local; note_follow_up trigger)
VAULT_FOLLOW_UP_KEY = "follow_up"
VAULT_REVIEW_TODO_MAX = 20  # todo items per page
VAULT_REVIEW_TODO_CHARS = 160  # per todo item
VAULT_STALE_RANK = 0.8  # review-due hit score factor
ORGANISE_PAGE_REVIEW_PAGE_CHARS = 4000  # per page
ORGANISE_PAGE_REVIEW_MANUAL = 2  # per page
ORGANISE_PAGE_REVIEW_CONTEXT_CHARS = 12000  # per call
# Page re-look + lifting (src/organise/lift.py)
KNOWLEDGE_RELOOK_MIN_AGE_DAYS = 30  # unchanged at least this long to be picked
KNOWLEDGE_RELOOK_ASK_GAP_DAYS = 3  # one open question at a time, at least this far apart (Needs-you budget)
KNOWLEDGE_RELOOK_ASK_KEEP_DAYS = 30  # unanswered question lapses; page may be picked again
KNOWLEDGE_STATE_FILE = os.path.join(DATA_DIR, "knowledge_library.json")  # per owner: re-looks, asks, last lift
# Knowledge library migration from the pre-redesign layout
KNOWLEDGE_MIGRATION_FILE = os.path.join(DATA_DIR, "knowledge_migration.json")  # backup id, plan, steps, runs
KNOWLEDGE_MIGRATION_CLEAN_FILE = os.path.join(DATA_DIR, "knowledge_migration_clean.json")  # "nothing pending" stamp
KNOWLEDGE_MIGRATION_VERSION = 1  # Bump when scan() learns a new old-layout marker
KNOWLEDGE_MIGRATION_BATCH = 25  # memories per plan call
KNOWLEDGE_MIGRATION_REPLY_TOKENS_PER_ITEM = 80
KNOWLEDGE_MIGRATION_RULE_MAX_CHARS = 300  # a rule line the plan rephrases as a directive
KNOWLEDGE_MIGRATION_START_DELAY_SECONDS = 120  # after startup: vault scan first
KNOWLEDGE_MIGRATION_RETRY_SECONDS = 1800  # no model / failed: try again
KNOWLEDGE_MIGRATED_MARKER = ".migrated-to-library"  # in a moved SKILL.md folder: not old layout
ORGANISE_LIFT_WINDOW_DAYS = 7  # signals / chats / atoms looked at per lift
ORGANISE_LIFT_MIN_SIGNALS = 2  # corrections: repeated = at least this many signalled turns
ORGANISE_LIFT_CHATS_MAX = 8  # chats per lift call
ORGANISE_LIFT_CHAT_CHARS = 2400  # transcript tail per chat
ORGANISE_LIFT_MIN_TOOL_CALLS = 6  # procedures: a chat's tool calls to count
ORGANISE_LIFT_TRACE_STEPS = 24  # tool steps shown per chat
ORGANISE_LIFT_SKILLS_CONTEXT = 30  # existing skills listed (no duplicates)
ORGANISE_LIFT_REPLY_TOKENS = 1500
ORGANISE_LIFT_RULE_MIN_CHATS = 2  # pref -> rule proposal: correction signals in at least this many chats
ORGANISE_LIFT_GLOBAL_MIN_PROJECTS = 2  # project -> global proposal: the same pref in at least this many projects
ORGANISE_LIFT_PROPOSALS_MAX = 3  # proposal question cards per lift
ORGANISE_LIFT_LINES_MAX = 80  # known rules / preferences lines shown to a lift call
# always-on set over KNOWLEDGE_ALWAYS_ON_TARGET_CHARS: Tidy merges, shortens and moves lines (src/organise/rules_trim.py)
ORGANISE_TRIM_BATCH = 15  # lines per sorting / shortening call
ORGANISE_TRIM_MERGE_LINES = 40  # per merging call, most alike together
ORGANISE_TRIM_LINE_CHARS = 6000  # one line a merge / shorten call takes; also the text per shortening call
ORGANISE_TRIM_SEEN_CHARS = 500  # of a line shown to the sorting call
ORGANISE_TRIM_SHORT_CHARS = 90  # shorter lines are not shortened further
ORGANISE_TRIM_SHORTEN_MIN_SHARE = 0.15  # a shorter wording must save at least this share of the line
ORGANISE_TRIM_DESC_CHARS = 80  # on-request description ("### <description>")
ORGANISE_TRIM_REPLY_TOKENS = 4000
ORGANISE_TRIM_FAILS_STOP = 3  # calls without a usable reply in a row end the step
ORGANISE_TRIM_KEEP_MAX = 300  # line ids kept as the user undid them (oldest dropped)
# Failed items retried next run; marked after N failures of same content
ORGANISE_HARVEST_MAX_ATTEMPTS = 3
# Entity source prefix for trusted harvest writes
ENTITY_CLEAN_SOURCE_PREFIX = "clean:"
# Entity tool writes record run taint; no bound run = outside (fail closed)
ENTITY_AGENT_OUTSIDE_SOURCE = "agent:outside"
# non-chat harvest sources, read-only (src/organise/harvest_sources.py)
ORGANISE_HARVEST_SOURCES = ("chats", "documents", "notes", "research", "wiki", "email")  # run order
ORGANISE_HARVEST_ITEM_CHARS = 96000  # head; rest cut, marked
# Wiki pages -> entities + links on the page (src/organise/harvest_sources.WikiSource)
ORGANISE_HARVEST_WIKI_PAGES_MAX = 1000  # per manual run (folder / pages / agent)
ORGANISE_HARVEST_WIKI_BATCH_CHARS = 24000  # per step call: small batches, marks land often
ORGANISE_HARVEST_WIKI_WRITES_PER_PAGE = 30  # entity ops per page
ORGANISE_HARVEST_WIKI_KNOWN_ENTITIES = 60  # named in the batch, listed as Context
ORGANISE_HARVEST_WIKI_MENTION_CHARS = 120  # quoted mention span
# Email harvest, trusted mail only, read-only IMAP
ORGANISE_EMAIL_HARVEST_LOOKBACK_DAYS = 14  # Sent mail window
ORGANISE_EMAIL_HARVEST_SCAN = 400  # headers checked per account
ORGANISE_EMAIL_HARVEST_MAX_BYTES = 2_000_000  # bigger: text parts only
ORGANISE_EMAIL_HARVEST_MESSAGE_CHARS = 12000  # user's own words
ORGANISE_EMAIL_HARVEST_ATTACHMENTS = 10  # listed per email
# Attachment text read as untrusted, own create-only item
ORGANISE_EMAIL_HARVEST_ATTACHMENT_BYTES = 5_000_000  # bigger: listed only
ORGANISE_EMAIL_HARVEST_ATTACHMENT_CHARS = 8000  # per attachment
ORGANISE_EMAIL_HARVEST_ATTACHMENTS_CHARS = 24000  # per email
ORGANISE_EMAIL_HARVEST_PART_BYTES = 400_000  # per text part
# Harvest privileges required
ORGANISE_HARVEST_SOURCE_PRIVILEGE = {"documents": "can_use_documents", "research": "can_use_research"}
ORGANISE_HARVEST_ROUTE_PRIVILEGE = {"memory": "can_manage_memory", "skill": "can_manage_memory"}
# user-facing privilege names (matches settings/admin.js PRIV_LABELS)
PRIVILEGE_LABELS = {"can_use_agent": "Agent mode", "can_use_bash": "Shell / Python / Files",
                    "can_use_documents": "Document editor", "can_use_research": "Research",
                    "can_generate_images": "Image generation", "can_manage_memory": "Memory & skills"}
# Reworded fact = duplicate if words contained or Jaccard >= this
ENTITY_FACT_SIMILAR = 0.75
BULK_TIDY_ARCHIVE_DAYS = 90  # archive_old age
ENTITY_UPCOMING_DAYS = 14  # upcoming window
ENTITY_UPCOMING_MAX_DAYS = 366
# Wiki Improve proposers, Organise's content half
WIKI_IMPROVE_PAGE_TOKENS = 4000  # ~4 chars/token
WIKI_IMPROVE_REPLY_TOKENS = 2500  # per call
WIKI_IMPROVE_MAX_HUNKS = 12  # per page and kind
WIKI_IMPROVE_MAX_LINKS = 8  # per page
WIKI_IMPROVE_RELATED = 8  # per page
WIKI_IMPROVE_MERGE_KEEP = 0.9  # words merged text keeps
ORGANISE_MERGE_REPEAT_SIMILAR = 0.6  # repeat sentence Jaccard
WIKI_IMPROVE_CREATE_SOURCES = 5  # create: source pages offered
WIKI_IMPROVE_CREATE_MIN_SOURCES = 2  # create: min sources
WIKI_IMPROVE_CREATE_NEW_WORDS = 0.35  # create: new-word share allowed
WIKI_IMPROVE_FOLDERS = 80  # folders listed
WIKI_IMPROVE_FOLDER_DEPTH = 4  # max folder depth
WIKI_IMPROVE_SPLIT_CHARS = 12000  # split: min body chars
WIKI_IMPROVE_SPLIT_MAX_PARTS = 8  # split: max parts
# read-only app manual in Manual/ (src/vault/manual/installer.py)
MANUAL_SOURCE_DIR = os.path.join(get_app_root(), "resources", "manual")
MANUAL_COVERAGE_FILE = os.path.join(get_app_root(), "resources", "manual", "coverage.json")
VAULT_MANUAL_FOLDER = "Manual"
VAULT_MANUAL_NOTES_FOLDER = "Manual/Notes"
VAULT_MANUAL_STATE_FILE = ".manual.json"  # hidden per-owner record
# Pictures shipped beside manual pages (resources/manual/Attachments/<Page>/ -> Manual/Attachments/<Page>/,
# embedded ``![[Manual/Attachments/<Page>/x.webp]]``); kept out of the Gallery
MANUAL_ATTACHMENTS_FOLDER = "Manual/Attachments"
MANUAL_FILE_TYPES = (".webp", ".png")
MANUAL_FILE_MAX_BYTES = 400_000
MANUAL_PAGE_CHARS_GOAL = 16_000  # <= VAULT_READ_MAX_CHARS
MANUAL_REFERENCE_FOLDER = "Reference"  # Manual/Reference/<Page>.md
MANUAL_AGENT_FOLDER = "Agent"  # Manual/Agent/<Library>.md, agent library references
MANUAL_AGENT_GUIDES_FOLDER = "Guides"  # Manual/Agent/Guides/<Page>.md, agent how-to guides
# Formats = writing guides (src/vault/formats.py; knowledge.md "Formats")
VAULT_FORMATS_FOLDER = "Formats"  # generic guides Formats/<name>.md; Library > Formats
FORMATS_PROJECT_SUBFOLDER = "Formats"  # a project's own guides: <project spot>/Formats/<name>.md
FORMAT_MODES = ("extends", "replaces")  # project guide frontmatter format_mode (default extends)
FORMAT_REPO_CONVENTIONS = "Repo conventions"  # loaded in chats of a project with the Code section on
FORMAT_LOG = "Log"
FORMAT_CONTEXT_MAX_CHARS = 12_000  # one guide's text in context (longer: cut, read the rest)
FORMAT_TURN_MAX = 3  # guides one turn gets from chat chips
FORMAT_NAME_MAX = 80
# Internal wiki folders, hidden by default
VAULT_INTERNAL_FOLDERS = (VAULT_MEMORY_FOLDER, VAULT_ENTITIES_FOLDER, VAULT_MANUAL_FOLDER,
                          VAULT_TEMPLATES_FOLDER, VAULT_RESEARCH_FOLDER, VAULT_DAILY_FOLDER,
                          VAULT_PLANS_FOLDER,  # chat plans: Plan window
                          VAULT_PROFILE_FOLDER,  # special pages known by path
                          VAULT_SKILLS_FOLDER,  # skill pages: Skills window
                          VAULT_FORMATS_FOLDER)  # writing guides: Formats view
# tool-written folders; bare [[Name]] shared with wiki page means wiki page
VAULT_TOOL_FOLDERS = (VAULT_ENTITIES_FOLDER, VAULT_MEMORY_FOLDER, VAULT_MANUAL_FOLDER,
                      VAULT_PLANS_FOLDER, VAULT_SKILLS_FOLDER)
# Restructure = a guided run (knowledge.md "Restructure"); internal folders never move
PROJECT_KIND_WIKI_STRUCTURE = "wiki_structure"  # projects.kind; one per owner; its plan waits for Start
WIKI_STRUCTURE_PROJECT_NAME = "Wiki structure"
WIKI_FIXED_FOLDERS = VAULT_INTERNAL_FOLDERS  # never moved, merged or deleted by a restructure run
WIKI_STRUCTURE_GOAL = (
    "Restructure the wiki per the library structure rules: area folders, one MOC inside each folder "
    "(<Area>/<Area> MOC.md, moc: true), pages next to their nearest subject page, Inbox/ emptied, broken "
    "links retargeted, pages on one subject consolidated into one page organised by subject (every fact kept), "
    "what is worth keeping but not at hand compacted into key points on a page that stays, what holds nothing "
    "worth keeping removed (to Trash), muddled pages rewritten, each area's files beside their notes "
    "(organise_wiki rehome folder=, dry_run first). Rules: Manual/Wiki structure. Read "
    "find_wiki overview first, then ask one round of questions about what you don't understand (unclear "
    "pages / folders, names you can't place, overlapping areas, what may go); then the plan with its proposal (moves with "
    "a destination for every page that moves, merges, compacts, removes, rewrites, new folders, keep, why).")
WIKI_STRUCTURE_DONE_WHEN = ("every ordinary page sits in an area folder with an MOC listing it, Inbox/ is "
                            "empty (untrusted pages excepted) and organise_wiki lint shows no broken links")
# What people see of the run's goal; the texts above go to the model only
WIKI_STRUCTURE_SHOWN = ("Restructure the wiki: put every page in its area, merge pages about one subject and empty the "
                        "Inbox.",
                        "Every page is in an area that lists it, the Inbox is empty and no link is broken.")
WIKI_OVERVIEW_TOP_PAGES = 5  # most-linked pages named per folder
WIKI_OVERVIEW_MAX_CHARS = 12_000  # find_wiki overview text
WIKI_PROPOSAL_FOLDERS_MAX = 80  # brief proposal: new folders
WIKI_PROPOSAL_MOVES_MAX = 300  # brief proposal: moves (more = refused: move folders instead)
WIKI_PROPOSAL_MERGES_MAX = 60  # brief proposal: merge groups
WIKI_PROPOSAL_MERGE_PAGES_MAX = 40  # pages in one merge group (consolidated into one page)
WIKI_PROPOSAL_REWRITES_MAX = 200  # brief proposal: pages rewritten whole in place
WIKI_PROPOSAL_COMPACTS_MAX = 60  # brief proposal: compact groups (key facts into a host page)
WIKI_PROPOSAL_REMOVES_MAX = 300  # brief proposal: pages to Trash
WIKI_PROPOSAL_KEEP_MAX = 80  # brief proposal: kept paths
WIKI_PROPOSAL_ISSUE_PATHS = 40  # paths named per issue
WIKI_TREE_PAGES_MAX = 5000  # pages in the resulting-tree view (GET .../review/run/tree)
# Wiki review slices = guided runs (knowledge.md "Wiki review"; src/vault/review.py)
PROJECT_KIND_WIKI_REVIEW = "wiki_review"  # projects.kind; one per slice; its plan waits for Start
WIKI_REVIEW_SLICE_KINDS = ("folder", "tag", "moc", "entity", "project", "query", "paths", "due")
WIKI_REVIEW_PROJECT_PREFIX = "Review: "
WIKI_REVIEW_GOAL = "Review the wiki slice {slice}: every page read, right, in its proper home and marked reviewed"
WIKI_REVIEW_DONE_WHEN = ("every page of the slice is reviewed (or marked as needing more, with a note) and walked "
                         "with you, the brief's musts hold and links resolve")
WIKI_REVIEW_SLICE_MAX = 200  # pages in one slice
WIKI_REVIEW_PACK_PAGES = 60  # slice pages detailed in the pack (rest listed by title)
WIKI_REVIEW_PACK_RELATED = 40  # related pages outside the slice in the pack
WIKI_REVIEW_PACK_SEARCH = 8  # top search matches for the slice topic
WIKI_REVIEW_PACK_MAX_CHARS = 16_000  # pack text
WIKI_REVIEW_QUEUE_MAX = 200  # queue rows per category
WIKI_REVIEW_BRIEF_ITEMS = 20  # slice brief list items
WIKI_REVIEW_EXPECTS_MAX = 30  # MOC expects items
WIKI_REVIEW_SOURCE_PAGES = 10  # due-pages pack: source_url re-reads per pack
WIKI_REVIEW_SOURCE_FETCH_CHARS = 6000  # read per source
WIKI_REVIEW_SOURCE_EXCERPT_CHARS = 600  # "source now" excerpt in the pack
WIKI_REVIEW_SOURCE_PARALLEL = 3  # re-reads at once
WIKI_REVIEW_PACK_CLAIMS = 12  # unconfirmed claims listed per page in the pack
WIKI_REVIEW_CHECK_KINDS = ("unconfirmed", "doubt", "contradiction", "gap", "placement")  # walk check kinds
# later: left with an open question, to come back to
WIKI_REVIEW_WALK_STATUSES = ("pending", "checking", "checked", "skipped", "later")
WIKI_REVIEW_CHECKS_MAX = 20  # stored checks per page
WIKI_REVIEW_CHECK_CHARS = 400  # per check text / question
WIKI_REVIEW_RIPPLE_CANDIDATES = 30  # pages a correction's ripple search returns
WIKI_REVIEW_RIPPLE_SNIPPETS = 3  # matching lines shown per candidate
WIKI_REVIEW_RIPPLE_ROWS = 40  # rows in one ripple batch
WIKI_REVIEW_RIPPLE_KEEP = 20  # ripple batches kept per review (newest)
WIKI_REVIEW_RIPPLE_TEXT_CHARS = 2000  # before / after per ripple row
# List reviews (knowledge.md "List reviews"; src/projects/review_lists.py): the wiki walk over other lists;
# one project kind per list, same walk / Start machinery
REVIEW_LISTS = ("wiki", "memories", "entities", "rules", "skills", "projects")
REVIEW_PROJECT_KINDS = {"wiki": PROJECT_KIND_WIKI_REVIEW, "memories": "memory_review",
                        "entities": "entity_review", "rules": "rules_review", "skills": "skill_review",
                        "projects": "projects_review"}
REVIEW_PROJECT_KIND_SET = frozenset(REVIEW_PROJECT_KINDS.values())
# lists the user walks alone: no scoping, brief or Start, no model needed; questions are prepared a few items ahead
REVIEW_SELF_WALK_LISTS = ("projects",)
REVIEW_SELF_WALK_KINDS = frozenset(REVIEW_PROJECT_KINDS[x] for x in REVIEW_SELF_WALK_LISTS)
REVIEW_AHEAD_ITEMS = 3  # items after the current one whose questions are prepared
REVIEW_AHEAD_QUESTIONS = 3  # questions per item
REVIEW_AHEAD_TOKENS = 1200
REVIEW_AHEAD_TIMEOUT_SECONDS = 180
REVIEW_AHEAD_RETRY_SECONDS = 600  # model unavailable: tried again after this
REVIEW_LIST_LABELS = {"wiki": "Wiki pages", "memories": "Memories", "entities": "Entities",
                      "rules": "Rules & preferences", "skills": "Skills", "projects": "Projects"}
REVIEW_LIST_NOUNS = {"wiki": "page", "memories": "memory", "entities": "entity", "rules": "line", "skills": "skill",
                     "projects": "project"}
# list -> slice kinds (filters) the Review… dialogs offer (due = reviewed + rhythm passed, the default once
# any item has a rhythm); value kinds: months (stale), text (kind / type / category / scope), picked (refs)
REVIEW_LIST_FILTERS = {
    "memories": ("due", "all", "unreviewed", "stale", "kind", "waiting", "picked"),
    "entities": ("due", "all", "unreviewed", "stale", "no_facts", "type", "picked"),
    "rules": ("due", "all", "unreviewed", "stale", "kind", "scope", "picked"),
    "skills": ("due", "all", "unreviewed", "stale", "category", "picked"),
    "projects": ("due", "all", "unreviewed", "stale", "status", "category", "no_progress", "missing", "picked"),
}
REVIEW_MONTH_FILTERS = ("stale", "no_progress")  # value = months
REVIEW_PROJECT_STATUS_LABELS = {"active": "Active", "paused": "Paused", "done": "Done", "idea": "Idea topic",
                                "archived": "Archived"}
REVIEW_PROJECT_MISSING = {"any": "Any detail", "card": "Summary", "target": "Target date", "next": "Next step"}
REVIEW_PROJECT_LOG_LINES = 5  # newest Log lines on a project's page of the walk
REVIEW_PROJECT_TASKS = 8  # open tasks shown there
REVIEW_STALE_MONTHS_DEFAULT = 6  # "not reviewed in N months" filter default
REVIEW_LINES_FM_KEY = "line_reviews"  # rules / project page frontmatter: ["<line hash>:<YYYY-MM-DD>", ...]
REVIEW_ITEM_TEXT_CHARS = 4000  # item text in the walk view / pack
REVIEW_LINE_SAME_RATIO = 0.5  # a rule line edited since its ref was given: this alike or more = the same line
REVIEW_LIST_GOAL = "Review the {list} {slice}: every item read with you, right, complete and marked reviewed"
REVIEW_LIST_DONE_WHEN = "every item of the slice is reviewed (or marked as needing more) and walked with you"
REVIEW_SELF_WALK_REFUSED = ("The user moves this walk in the Review tab; only go=view here. Carry out their answers, then end the "
                            "turn: they wake you, and the run ends by itself when the user reaches the end.")
REVIEW_SELF_WALK_GOAL = "Go through {slice} with you, one at a time, and carry your answers into each {noun}"
REVIEW_SELF_WALK_DONE_WHEN = "you reached the end of the walk and every answer you gave is carried out"
# shown to people; {name} = the slice, {nouns} = pages / memories / ...
REVIEW_SHOWN = ("Review {name}: go through its {nouns} one by one.",
                "You went through every {noun}, and your answers are worked in.")
REVIEW_LIST_NOUNS_MANY = {"wiki": "pages", "memories": "memories", "entities": "entities", "rules": "lines",
                          "skills": "skills", "projects": "projects"}
# no-loss check of wiki rewrites (src/vault/keep_facts.py)
KEEP_FACTS_OLD_MAX_CHARS = 80_000  # old text the model pass reads (more: anchors only)
KEEP_FACTS_REPLY_TOKENS = 1500  # model pass reply
KEEP_FACTS_MAX_LINES = 40  # missing lines listed
KEEP_FACTS_LINE_CHARS = 240  # per missing line
KEEP_FACTS_CONFIRM_MAX_AGE_H = 24  # answered question card that confirms a removal (rewrite confirmed=)
# Nightly consolidation of near-duplicate pages (src/organise/consolidate.py)
ORGANISE_CONSOLIDATE_GROUP_PAGES = 6  # pages in one group (bigger groups: Restructure)
ORGANISE_CONSOLIDATE_GROUP_CHARS = 40_000  # page text per group the model rewrites
ORGANISE_CONSOLIDATE_REPLY_TOKENS = 12_000
# Nightly Inbox filing (src/organise/inbox_filing.py)
ORGANISE_INBOX_BATCH = 15  # pages per model call
ORGANISE_INBOX_PAGE_CHARS = 6000  # of a page in the prompt; longer = filed only, never dropped
ORGANISE_INBOX_BATCH_CHARS = 24000  # pages per model call
ORGANISE_INBOX_NEW_FOLDERS = 2  # new folders one night may make
ORGANISE_INBOX_FOLDERS_LISTED = 60  # folders (+ MOC outline) in the prompt
ORGANISE_INBOX_EXPECTS_CHARS = 120  # per MOC expects item in the prompt
ORGANISE_INBOX_REPLY_TOKENS = 3000  # per call
# Settings > Data: versioned zip export/import, reset (backup, then purge)
DATA_EXPORT_FORMAT = "outis-data"  # manifest "format"
DATA_EXPORT_VERSION = 1  # import refuses newer
DATA_MAINTENANCE_FILE = os.path.join(DATA_DIR, "data_maintenance.json")  # last reset / import
DATA_UPLOAD_MAX_BYTES = 4 * 1024 ** 3  # uploaded zip
DATA_IMPORT_MAX_BYTES = 8 * 1024 ** 3  # all unpacked
DATA_IMPORT_MAX_ENTRY_BYTES = 2 * 1024 ** 3
DATA_IMPORT_MAX_FILES = 200_000
DATA_IMPORT_MAX_RATIO = 200  # per entry (zip bombs)
DATA_IMPORT_MAX_TABLE_ROWS = 2_000_000  # per table file
DATA_IMPORT_MAX_MANIFEST_BYTES = 256 * 1024 ** 2  # Read whole
DATA_BACKUPS_KEEP = 5  # oldest dropped
DATA_BACKUP_FREE_MARGIN_BYTES = 200 * 1024 ** 2  # beyond estimate
DATA_BACKUP_PART_STALE_SECONDS = 900  # Stale .part = crash leftover
DATA_RESET_CANCEL_WAIT_SECONDS = 10  # wait for automations to stop
DATA_SECRETS_KDF_ITERATIONS = 390_000  # PBKDF2-SHA256
DATA_UPLOAD_TTL_SECONDS = 3600  # wait for import
DATA_INTERRUPTED_NOTICE_SECONDS = 7 * 86400  # interrupted-import notice
DATA_IMPORT_DIR = os.path.join(BACKUPS_DIR, "incoming")  # pending uploads
# Scheduled backup options (folder, keep, vectors, passphrase)
DATA_BACKUP_CONFIG_FILE = os.path.join(DATA_DIR, "backup_config.json")
DATA_BACKUPS_KEEP_MAX = 100  # max "keep"
DATA_BACKUPS_MAX_GB_MAX = 100_000  # max "total size cap" (GB; 0 = no cap)
DB_PURGE_COPY_DAYS = 30  # one-off pre-migration copies (DB_PURGE_BACKUPS_DIR) kept this long
DATA_BACKUP_TIME = "03:40"  # default daily time
# choices/ranges for settings that replaced env switches (src/settings/specs.py)
AUTO_REASONING_EFFORT = "high"
QWEN_ROUTE_THINKING_MODES = ("auto", "on", "off")
STT_MEDIA_MODELS = ("", "tiny", "base", "small")  # "" = small <= 5 min, else base
VISUAL_EVIDENCE_MAX = 8  # per inspect_media call
FIRST_TOKEN_TIMEOUT_MAX_SECONDS = 600
TTS_CACHE_MAX_MB_LIMIT = 100_000
# Notification channels + sources (src/notify/notifications.py)
NOTIFY_CHANNELS = ("browser", "app", "email", "webhook")
# what a notice of an incognito chat keeps of its ``data``: ids and flags, no words
NOTIFY_PRIVATE_DATA_KEYS = ("chat_id", "approval_id", "question_id", "message_id", "expires_at", "silent", "source")
NOTIFY_SOURCES = {
    "reminders": "Task reminders",
    "automation_results": "Automation results (delivery: Notify me)",
    "failures": "Automation failures, missed runs and the weekly audit",
    "approvals": "An automation needs approval",
    "research_done": "Research finished",
    "urgent_email": "Urgent email",
    "mail_calendar": "An email changes or cancels an event in your calendar",
    # App channel only
    "new_email": "New email (Outis app only)",
    "system_review": "Lookout system review finished",
    "system_status": "System status changed (services, backups, disk, sandbox)",
    "trust_review": "Trust: outside content flagged by triage, or new memories to check (triage off)",
    "plan_changes": "A plan change waits for your approval while you are away",
    "background_work": "Continuations and helpers: a card waiting for you, finished, failed or stopped",
    "goal": "Chat goals and reviews: met, stopped or a question waiting for you",
    # Only while chat not open anywhere
    "turn_done": "A chat turn finished while no app or tab had the chat open",
    "waiting_for_you": "An approval, question or plan waiting while no app or tab had the chat open",
    "queue": "Chat queue: what the queued chats did, once the queue is through (or at the digest time)",
    "vault": "Keys: a value shown or copied, a wrong unlock password or a lock, an entry proposed",
    "entity_questions": "Entity questions waiting for you",
    "item_questions": "Questions about your memories and wiki pages",
    "messages": "Messages Outis sends you from a chat (automation messages notify as automation results)",
    "forge": "Git forge: CI failing on a default branch, security findings in a repo's dependencies",
}
# Listed first, under Security, with a warning line while off
NOTIFY_SECURITY_SOURCES = ("vault", "system_status", "trust_review")
# Phone app notification channels (GET /api/app/spec): (id, label, description, high importance)
APP_NOTIFY_CHANNELS = (
    ("security", "Security", "Keys use, system status and Trust triage flags", True),
    ("turns", "Chat turns", "A chat turn finished while the app was closed", False),
    ("approvals", "Approvals", "A tool call waits for your approval", True),
    ("questions", "Questions", "The agent asked you something", True),
    ("plan_changes", "Plan changes", "A plan change waits for you", False),
    ("helpers", "Helpers and continuations", "Helpers and goals: finished, failed or stopped", False),
    ("automations", "Automations", "Automation results and failures", False),
    ("email", "Email", "New and urgent email", True),
    ("reminders", "Task reminders", "Reminders for your tasks", True),
    ("messages", "Messages", "Messages Outis sends you", True),  # src/messages/
    ("other", "Other", "Research finished, reviews and other notices", False),
)
# every NOTIFY_SOURCES key -> app channel id; security sources on "security"
NOTIFY_SOURCE_CHANNELS = {
    "reminders": "reminders", "automation_results": "automations", "failures": "automations",
    "approvals": "approvals", "research_done": "other", "urgent_email": "email", "new_email": "email",
    "mail_calendar": "email",
    "system_review": "other", "system_status": "security", "trust_review": "security",
    "plan_changes": "plan_changes", "background_work": "helpers", "goal": "helpers",
    "turn_done": "turns", "waiting_for_you": "approvals", "queue": "turns", "vault": "security",
    "entity_questions": "questions", "item_questions": "questions", "messages": "messages",
    "forge": "other",  # src/integrations/forge_watch.py
}
# Needs-you link kind -> phone app screen: (feature key, arg, needed); {field} = link field; "notes" = the
# phone's Wiki screen; a missing field: no arg, or (needed) the source's target screen
NEEDS_YOU_APP_OPEN = {
    "automation": ("automations", "{automation_id}", False), "memory_conflicts": ("memory", "conflicts", False),
    "entity_questions": ("entities", "questions", False),
    "research": ("research", "{project_id}", False), "todo": ("tasks", "{id}", True),
    "email_pending": ("email", "scheduled", False), "email_message": ("email", "{folder}:{uid}", True),
    "trust_item": ("trust", "{store}:{id}", True),
    "vault_proposal": ("vault", "proposals", False), "vault_page": ("notes", "{path}", True),
}
# Needs-you source target -> phone app screen when the link has none ("chats" / "lookout": own screens)
NEEDS_YOU_APP_TARGETS = {
    "chats": "chats", "automations": "automations", "memory": "memory",
    "entities": "entities", "research": "research", "tasks": "tasks", "email": "email", "projects": "projects",
    "library": "notes", "trust": "trust", "vault": "vault", "lookout": "lookout",
}
# Email account presets (Settings account form, set-up wizard, phone app); wizard = wizard option label
EMAIL_PROVIDER_PRESETS = (
    {"key": "gmail", "label": "Gmail", "wizard": "Gmail", "email_example": "you@gmail.com",
     "imap": {"host": "imap.gmail.com", "port": 993, "starttls": False},
     "smtp": {"host": "smtp.gmail.com", "port": 465, "security": "ssl"},
     "note": {"title": "Gmail needs an App Password",
              "body": "Your regular Google password won't work for IMAP. Generate a 16-character App Password (requires 2-Step Verification enabled) and paste it as the Password.",
              "url": "https://myaccount.google.com/apppasswords"}},
    {"key": "google_workspace", "label": "Google Workspace / .edu", "email_example": "you@yourschool.edu", "oauth": "google",
     "imap": {"host": "imap.gmail.com", "port": 993, "starttls": False},
     "smtp": {"host": "smtp.gmail.com", "port": 587, "security": "starttls"}},
    {"key": "migadu", "label": "Migadu", "email_example": "you@yourdomain.com",
     "imap": {"host": "imap.migadu.com", "port": 993, "starttls": False},
     "smtp": {"host": "smtp.migadu.com", "port": 465, "security": "ssl"}},
    {"key": "icloud", "label": "iCloud", "wizard": "iCloud", "email_example": "you@icloud.com",
     "imap": {"host": "imap.mail.me.com", "port": 993, "starttls": False},
     "smtp": {"host": "smtp.mail.me.com", "port": 587, "security": "starttls"},
     "note": {"title": "iCloud needs an App-Specific Password",
              "body": "Sign in to your Apple ID, go to Sign-In and Security → App-Specific Passwords, and generate one (requires 2FA on your Apple ID).",
              "url": "https://account.apple.com/account/manage"}},
    # Microsoft: IMAP 993 SSL/TLS, SMTP 587 STARTTLS
    {"key": "outlook", "label": "Outlook / Office 365", "wizard": "Outlook", "email_example": "you@outlook.com",
     "imap": {"host": "outlook.office365.com", "port": 993, "starttls": False},
     "smtp": {"host": "smtp.office365.com", "port": 587, "security": "starttls"},
     "note": {"title": "Outlook / Office 365 needs OAuth",
              "body": "Microsoft disables normal password login for IMAP/SMTP in most Outlook and Microsoft 365 accounts. Outis does not support Microsoft OAuth/Graph mail yet, so this preset is only a placeholder for future support.",
              "url": "https://learn.microsoft.com/exchange/clients-and-mobile-in-exchange-online/disable-basic-authentication-in-exchange-online",
              "link_label": "Read Microsoft note"}},
    {"key": "fastmail", "label": "Fastmail", "wizard": "Fastmail", "email_example": "you@fastmail.com",
     "imap": {"host": "imap.fastmail.com", "port": 993, "starttls": False},
     "smtp": {"host": "smtp.fastmail.com", "port": 465, "security": "ssl"}},
    {"key": "yahoo", "label": "Yahoo", "email_example": "you@yahoo.com",
     "imap": {"host": "imap.mail.yahoo.com", "port": 993, "starttls": False},
     "smtp": {"host": "smtp.mail.yahoo.com", "port": 465, "security": "ssl"},
     "note": {"title": "Yahoo needs an App Password",
              "body": "Generate an App Password from Yahoo Account Security (requires 2-Step Verification enabled) and paste it as the Password.",
              "url": "https://login.yahoo.com/account/security/app-passwords"}},
    {"key": "dovecot", "label": "Dovecot IMAP (no SMTP)", "email_example": "you@example.com",
     "imap": {"host": "", "port": 31143, "starttls": False},
     "smtp": {"host": "", "port": 465, "security": "ssl"}},
)
# Mail tags shown on rows and offered as list filters (tag, label); order = filter order
EMAIL_VISIBLE_TAGS = (("urgent", "Urgent"), ("reply-soon", "Reply soon"), ("action-needed", "Action needed"),
                      ("calendar", "Calendar"), ("bills", "Bills"), ("receipt", "Receipt"), ("travel", "Travel"))
# list filters before the tags; `tag:spam` (spam verdict) after them
EMAIL_LIST_FILTERS = (("all", "All"), ("unread", "Unread"), ("favorites", "Favourites"), ("undone", "Undone"),
                      ("reminders", "Reminders"), ("unanswered", "Unanswered"), ("pending_30d", "Pending · 30d"),
                      ("stale_30d", "Stale · >30d"))
EMAIL_SPAM_FILTER = ("tag:spam", "Spam")
NOTIFY_TEXT_MAX_CHARS = 4000  # webhook / email body
# new_email channels (never email); N messages named, rest counted
NEW_EMAIL_NOTIFY_CHANNELS = ("app",)
NEW_EMAIL_NOTIFY_NAMED = 5
# System Review collector budgets
SYSTEM_REVIEW_BUNDLE_TOKENS = 40000  # est. tokens
SYSTEM_REVIEW_SECTION_CHARS = 24000  # stats section
SYSTEM_REVIEW_CONTENT_CHARS = 60000  # content section
SYSTEM_REVIEW_ITEM_CHARS = 1500  # per item
SYSTEM_REVIEW_CONTENT_ITEMS = 40  # per source, changed first
SYSTEM_REVIEW_LINE_CHARS = 400  # per line
SYSTEM_REVIEW_MAX_MESSAGES = 20000  # per collect, newest first
SYSTEM_REVIEW_TOP = 15  # "top N" rows
SYSTEM_REVIEW_TASK_DAYS = 31  # tasks done-per-day series: at most this many days
SYSTEM_REVIEW_DETOUR_ROUNDS = 8  # long detour
SYSTEM_REVIEW_CONTEXT_FULL_PCT = 90  # overflow risk
SYSTEM_REVIEW_REPEAT_MIN_CHATS = 3  # automation/skill candidate
SYSTEM_REVIEW_LOG_GROUPS = 60  # app.log groups (admin)
SYSTEM_REVIEW_LOG_BYTES = 4_000_000  # per log file tail
SYSTEM_REVIEW_FOLDER = "Reviews"  # Reviews/YYYY-MM-DD.md
# System Review engine (src/lookout/review.py)
SYSTEM_REVIEW_STEP = "review"  # run_step name
SYSTEM_REVIEW_PERSONAS_DEFAULT = ("sysadmin", "researcher", "planner", "critic", "librarian")  # setting lookout_review_personas
SYSTEM_REVIEW_RUN_TOKENS = 400000  # setting lookout_review_tokens
SYSTEM_REVIEW_REPLY_TOKENS = 4000  # per lens reply
SYSTEM_REVIEW_SYNTH_REPLY_TOKENS = 6000  # bundle merge (Main)
SYSTEM_REVIEW_MODEL_REPLY_TOKENS = 3000  # model evaluation
SYSTEM_REVIEW_RANK_REPLY_TOKENS = 2500  # ranking
SYSTEM_REVIEW_KINDS = ("finding", "memory", "entity", "wiki", "setting", "automation", "skill", "persona", "change")
SYSTEM_REVIEW_AUTO_KINDS = ("memory", "entity", "wiki")  # auto-written (Undo); rest proposals
SYSTEM_REVIEW_MEMORY_KINDS = ("fact", "pref", "rule")  # Outis setup / lessons; procedures: skill op
SYSTEM_REVIEW_TASK_KINDS = ("chat", "agent", "research", "tidy", "extraction", "lookout", "automations")
SYSTEM_REVIEW_GRADES = ("good", "mixed", "poor")
SYSTEM_REVIEW_TOP_POINTS = 5  # top of report
SYSTEM_REVIEW_WRITES_MAX = 20  # auto writes per review
SYSTEM_REVIEW_CARDS_MAX = 12  # action cards per review
SYSTEM_REVIEW_CANDIDATES_MAX = 120  # seen by ranking
SYSTEM_REVIEW_MODEL_ROWS = 40  # scorecard rows
SYSTEM_REVIEW_TEXT_CHARS = 600  # per field
SYSTEM_REVIEW_EVIDENCE_MAX = 3000  # evidence ids per review
SYSTEM_REVIEW_LENS_CHARS = 72000  # per bundle (~22k tokens)
SYSTEM_REVIEW_DEFAULT_DAYS = 7  # first look-back; later since last
# System Review freshness + already-reported
SYSTEM_REVIEW_FRESH_UPTIME_SECONDS = 3600
# Silence resolves repeating group only after N gaps + a restart-free day
SYSTEM_REVIEW_SILENCE_GAPS = 3
SYSTEM_REVIEW_SILENCE_MIN_UPTIME_SECONDS = 86400
SYSTEM_REVIEW_RESOLVED_MAX = 40
SYSTEM_REVIEW_REPORTED_CONTEXT = 30
SYSTEM_REVIEW_REC_REFS = 8  # per recommendation
# Scoped settings shown to lenses; findings resting only on them dropped
SYSTEM_REVIEW_SETTING_SCOPE = {
    "lookout_mode": "chat Lookout per-message review only; System Review runs on its own",
    "lookout_every": "chat Lookout per-message review only; System Review runs on its own",
    "lookout_interrupt": "chat Lookout interrupts only; System Review runs on its own",
}
SYSTEM_REVIEW_SIMILAR = 0.6  # lens notes merge share
SYSTEM_REVIEW_NOTE_SIMILAR = 0.35  # Lower share when same tool/setting/model named
SYSTEM_REVIEW_PANE = "lookout-review"  # pane id
SYSTEM_REVIEW_DIR = os.path.join(DATA_DIR, "system_review")  # JSON per owner
SYSTEM_REVIEW_KEEP_REVIEWS = 60  # per owner
SYSTEM_REVIEW_KEEP_RECS = 400  # per owner, oldest settled dropped
SYSTEM_REVIEW_ISSUE_IDS_MAX = 100  # Issues per Clear / restore call
# regenerate/edit signals per owner; unanswered grace (running turns excluded)
SYSTEM_REVIEW_KEEP_SIGNALS = 2000
SYSTEM_REVIEW_SIGNAL_KINDS = ("regenerate", "edit")
SYSTEM_REVIEW_UNANSWERED_GRACE_SECONDS = 900
# Weekly built-in + "Review now" (src/lookout/review_entry.py)
SYSTEM_REVIEW_ACTION = "lookout_system_review"  # built-in action
# built-in system_status (src/automations/system_status.py)
SYSTEM_STATUS_STATE_FILE = os.path.join(DATA_DIR, "system_status.json")  # last statuses per owner
SYSTEM_STATUS_TIME = "07:10"  # default daily time
SYSTEM_STATUS_DISK_DEGRADED_PCT = 10  # data disk free below = degraded
SYSTEM_STATUS_DISK_DOWN_PCT = 3  # below = down
SYSTEM_STATUS_BACKUP_STALE_HOURS = 50  # active Data Backup older = degraded
SYSTEM_STATUS_PROBE_TIMEOUT_SECONDS = 5  # sandbox SSH greeting
SYSTEM_REVIEW_CRON = "0 0 * * 1"  # Mon: joins the overnight queue (after Sunday Tidy)
SYSTEM_REVIEW_TIMEOUT_SECONDS = 3600  # per run
# Automation suggestions from requests repeated in chats (src/automations/suggestions.py)
AUTOMATION_SUGGEST_ACTION = "suggest_automations"  # built-in action
AUTOMATION_SUGGEST_CRON = "0 0 * * 1"  # Mon: joins the overnight queue (after the System Review)
AUTOMATION_SUGGEST_PER_WEEK = 1  # new suggestions per owner per 7 days, decided or not
AUTOMATION_SUGGEST_WINDOW_DAYS = 28  # user messages read back
AUTOMATION_SUGGEST_MESSAGES_MAX = 3000  # newest user messages read
AUTOMATION_SUGGEST_MIN_WORDS = 3  # shorter messages ("ok thanks") never count
AUTOMATION_SUGGEST_MESSAGE_CHARS = 300  # text compared per message (longer cut)
AUTOMATION_SUGGEST_MIN_DAYS = 3  # distinct days a request recurs on
AUTOMATION_SUGGEST_SIMILARITY = 0.5  # trigram cosine joining a cluster / matching a dismissal
AUTOMATION_SUGGEST_COVER_SIMILARITY = 0.6  # draft vs existing automation = already covered
AUTOMATION_SUGGEST_TIME_SPREAD_MINUTES = 90  # time-of-day spread of a regular request
AUTOMATION_SUGGEST_CANDIDATES = 3  # clusters the model sees
AUTOMATION_SUGGEST_EXAMPLES = 5  # example requests per cluster
AUTOMATION_SUGGEST_EXAMPLE_CHARS = 200
AUTOMATION_SUGGEST_LIST_PROMPT_CHARS = 300  # an existing automation's instructions in the model's list
AUTOMATION_SUGGEST_DISMISSED_KEEP = 100  # dismissed patterns remembered per owner
AUTOMATION_SUGGEST_ANSWER_TOKENS = 1200
AUTOMATION_SUGGESTIONS_FILE = os.path.join(DATA_DIR, "automation_suggestions.json")  # dismissals per owner
AUTOMATION_SUGGEST_DELIVERIES = ("inbox", "app", "notification")  # targets a suggestion may pick
# Quality signals + notes
QUALITY_DIR = os.path.join(DATA_DIR, "quality")  # JSON per owner: weekly aggregates + notes
QUALITY_AREAS = ("tasks", "calendar", "shell", "research", "knowledge", "trust", "mail", "other")
QUALITY_SIGNAL_KINDS = ("undo", "reviewer_refused", "approval_denied", "tool_failed_twice", "goal_not_met",
                        "research_failed", "slow_turn", "corrected")
QUALITY_KEEP_WEEKS = 104
QUALITY_TREND_WEEKS = 4  # previous weeks compared
QUALITY_WORST = 5  # worst examples per area
QUALITY_SLOW_FACTOR = 3.0  # turn >= N x chat median = slow
QUALITY_SLOW_MIN_SECONDS = 60  # and at least this long
QUALITY_SLOW_MIN_TURNS = 4  # chat turns before a median counts
QUALITY_JUDGE_SAMPLE = 24  # turns judged per weekly review
QUALITY_JUDGE_TOKENS = 200  # reply cap per verdict
QUALITY_JUDGE_CHARS = 3000  # per message shown
QUALITY_NOTES_MAX = 5  # notes written per review
QUALITY_NOTE_TOKENS = 400
QUALITY_NOTES_KEEP = 100  # per owner, oldest dropped
APP_LOG_FILE = os.path.join(DATA_DIR, "logs", "app.log")  # app.py RotatingFileHandler path
# Stop wait for cancelled run to save
CHAT_STOP_SAVE_WAIT_SECONDS = 5.0
# End of the hold reason the reviewer reads for a tool with effects; cards show plain words instead
TOOL_REVIEW_ASK = "judge it against what the user's own request asks for"
# Ids clients give their messages, so one is never taken twice (src/chat/received.py)
CLIENT_MESSAGE_ID_CHARS = 64
CLIENT_MESSAGE_IDS_KEPT = 1000
# Detached run sends `turn_status` after N idle seconds (src/agent/turn_status.py)
TURN_STATUS_HEARTBEAT_SECONDS = 10.0
# Live model phrase on the status line (src/agent/live_status.py)
TURN_STATUS_PUSH_MIN_SECONDS = 1.0  # same-state updates pushed at most this often
NINFER_SLOTS_POLL_SECONDS = 2.0  # /slots while a request waits for a lane; one poller per host
NINFER_ADMIT_GRACE_SECONDS = 0.8  # no prompt_progress this long after the start chunk = queued
NINFER_SLOTS_POLL_TIMEOUT_SECONDS = 2.0
# in-turn model calls named on the line (time-ledger purpose -> words)
MODEL_PURPOSE_STATUS_WORDS = {
    "compaction": "Compacting the chat",
    "reviewer": "Reviewing the tool call",
    "plan_review": "Reviewing the plan",
    "goal_check": "Checking the goal",
    "teacher": "Asking the teacher model",
    "trust_triage": "Checking the source",
    "branch_summary": "Summarising the branch",
}
# who holds the model (purpose, or its part before ":") -> words
MODEL_PURPOSE_HOLDER_WORDS = {
    "main_turn": "another chat", "tool_round": "another chat", "agent_repair": "another chat",
    "chat_plain": "another chat", "chat": "another chat", "lookout": "Lookout",
    "compaction": "chat compaction", "reviewer": "the tool reviewer", "plan_review": "the plan reviewer",
    "goal_check": "a goal check", "teacher": "the teacher model", "helper": "a helper",
    "research": "Research", "automation": "an automation",
    "memory": "memory upkeep", "memory_extraction": "memory upkeep", "memory_dedupe": "memory upkeep",
    "skills": "skill upkeep", "skill_extraction": "skill upkeep", "skill_check": "skill upkeep",
    "organise": "Organise", "vault": "Notes", "title": "chat titles", "mail": "Mail",
    "calendar": "the calendar", "documents": "Documents", "web_digest": "web search",
    "web_search": "web search", "entity_extraction": "entity upkeep", "sandbox_job": "a background job",
    "item_talk": "an item edit", "item_questions": "item questions",
}
# Providers that take reasoning_content back: every earlier round and answer keeps its thinking there
# (append-only replay, reasoning_effort.replay_thinking); elsewhere thinking is never sent back
THINKING_REPLAY_PROVIDERS = frozenset({"local", "openai-compatible", "deepseek", "ollama-v1"})
# Every agent turn saved as sent, replayed append-only (src/models/ninfer_wire.py)
SAID_ONCE_KEY = "_said_once"  # on a context row: what it says in short (src/agent/context/said_once.py)
NINFER_WIRE_KEY = "ninfer_wire"
NINFER_WIRE_MAX_CHARS = 1_000_000  # a turn over it replays as the trail (prefix miss from that turn on)
NINFER_WIRE_VERSION = 3  # append-only (late context, thinking kept as sent)
# First row of each turn's late context; kept in history, so older blocks read as past
QUESTION_ANSWER_FENCE = "ask-answers"  # code fence of a question card's answers in the user's message
TURN_CONTEXT_LABEL = ("[Outis context for turn {n}: as of that turn's message; a later turn's context "
                      "supersedes it]")
# Saved turns' image bytes, once per SHA-256 (src/models/wire_media.py); the record holds refs
NINFER_WIRE_MEDIA_DIR = os.path.join(DATA_DIR, "wire_media")
NINFER_WIRE_IMAGE_REF = "outis_image_ref"  # part type standing in for an image_url part
# Compaction forks the chat's last agent request (ninfer_wire.remember_request); chats kept, age
NINFER_FORK_MAX_CHATS = 16
NINFER_FORK_TTL_SECONDS = 3600
PRESERVE_THINKING_CHOICES = ("auto", "on", "off")
# per-chat steer queue (src/chat/steer.py); item count + length caps
CHAT_STEER_DIR = os.path.join(DATA_DIR, "chat_steer")
# Trashed chat's queue until Restore or purge
CHAT_STEER_TRASH_DIR = os.path.join(DATA_DIR, "chat_steer_trash")
CHAT_STEER_MAX_ITEMS = 10
# Rewind/Undo-send holds cut rows + SFT lines for Undo, survives restart
CHAT_REWIND_UNDO_SECONDS = 15 * 60
CHAT_STEER_TEXT_MAX = 8000
# One settings store; changed keys log, open cards poll changes
SETTINGS_CHANGE_LOG_MAX = 500
SETTINGS_CHANGES_POLL_SECONDS = 15
# GET paths POST /api/auth/settings/batch may read for the caller (src/settings/batch.py): the reads of
# Settings field cards, drawn at once by field search (static/js/settings/lazy.js FIELD_READS)
SETTINGS_BATCH_PATHS = frozenset({
    "/api/auth/settings", "/api/auth/settings/sections", "/api/auth/settings/specs",
    "/api/auth/settings/context-effective", "/api/auth/settings/env-sources",
    "/api/integrations/ticktick/status", "/api/approval-reviews", "/api/approval-reviews/trust-options",
    "/api/approval-reviews/patterns", "/api/approval-reviews/sandbox", "/api/lookout/settings/meta",
    "/api/trust/sources", "/api/trust/rules", "/api/model-endpoints", "/api/model-hosts/roles", "/api/version",
    "/api/diagnostics/webexplorer", "/api/diagnostics/prompt-cache", "/api/drafts/skips",
    "/api/prefs/trust_badge", "/api/settings/forge/status",
    "/api/todos/reminders", "/api/shell/python-packages", "/api/personas", "/api/tools",
})
SETTINGS_BATCH_TIMEOUT_SECONDS = 4  # a slower read is left out; the card reads it itself
SETTINGS_TEXT_MAX = 20000  # free-text value
SETTINGS_LINE_MAX = 500  # per list entry
SETTINGS_LIST_MAX = 200  # list entries
# Retired built-in actions -> replacement (None = none). Merged built-ins: old -> (new, option).
MERGED_BUILTIN_ACTIONS = {
    "tidy_sessions": ("housekeeping", "empty_chats"),
    "tidy_documents": ("housekeeping", "junk_documents"),
    "tidy_research": ("housekeeping", "broken_research"),
    "research_tidy": ("housekeeping", "old_research"),
    "archive_trash": ("housekeeping", "archived_chats"),
    "purge_trash": ("housekeeping", "trash"),
    "projects_lifecycle": ("housekeeping", "projects"),
    "purge_drafts": ("housekeeping", "drafts"),
    "null_owner_sweep": ("housekeeping", "ownerless"),
    "summarize_emails": ("email_assistant", "summaries"),
    "draft_email_replies": ("email_assistant", "replies"),
    "email_auto_translate": ("email_assistant", "translate"),
    "extract_email_events": ("email_assistant", "events"),
    "check_email_urgency": ("email_assistant", "tags"),
}
HOUSEKEEPING_TIME = "03:15"  # local time
EMAIL_ASSISTANT_CRON = "0 * * * *"  # hourly
EMAIL_ASSISTANT_DEFAULT_STEPS = ("summaries", "tags")  # fresh row options

RETIRED_BUILTIN_ACTIONS = {
    **{old: new for old, (new, _option) in MERGED_BUILTIN_ACTIONS.items()},
    "wiki_improve": "organise_tidy",
    "notebook_tidy": "organise_tidy",
    "notebook_reorganize": "organise_tidy",
    "notes_tidy": "organise_tidy",
    "classify_events": None,
    "mark_email_boundaries": None,
    "cookbook_serve": None,
    "shopping_list": None,
    "notebook_structure": None,  # Structure wizard -> Restructure (a guided run)
}

# Outis wire names + legacy forms accepted on read
LEGACY_PRODUCT_NAME = "odysseus"
LEGACY_ENV_PREFIX = "ODYSSEUS_"  # hard cut: warned, never read
ATTACHMENT_URI_PREFIX = "outis://attachment/"  # writers
LEGACY_URI_SCHEME = "odysseus://"
# outis:// parser fragment; drop legacy = edit here
URI_SCHEME_RE = r"(?:outis|odysseus)://"  # Legacy Odysseus name accepted on read
MAIL_HEADER_PREFIX = "X-Outis-"
LEGACY_MAIL_HEADER_PREFIX = "X-Odysseus-"
MAIL_ORIGIN = "outis-ui"
LEGACY_MAIL_ORIGIN = "odysseus-ui"
REMINDER_SUBJECT_TAG = "Reminder (Outis):"
LEGACY_REMINDER_SUBJECT = "Reminder (Odysseus):"
AUTO_REPLY_MARKER = "Outis email auto reply - account:"
LEGACY_AUTO_REPLY_MARKER = "Odysseus email auto reply - account:"
TOOLS_MODULE = "outis_tools"
LEGACY_TOOLS_MODULE = "odysseus_tools"
LEGACY_WEBHOOK_HEADERS = {"X-Outis-Event": "X-Odysseus-Event", "X-Outis-Signature": "X-Odysseus-Signature"}
# TUI bridge header; external client may read legacy only, so both sent
TUI_BRIDGE_TOKEN_HEADER = "X-Outis-TUI-Bridge-Token"
LEGACY_TUI_BRIDGE_TOKEN_HEADER = "X-Odysseus-TUI-Bridge-Token"
# execution bridge header; both names sent for installed clients
EXECUTION_TOKEN_HEADER = "X-Outis-Execution-Token"
LEGACY_EXECUTION_TOKEN_HEADER = "X-Odysseus-Execution-Token"
# legacy ``<key>: entity`` frontmatter (no writer left)
LEGACY_ENTITY_FM_KEY = "odysseus"
# wire ids shared with external clients
SURFACE_TUI = "odysseus-tui"  # Legacy Odysseus name (wire id)
SURFACE_NATIVE = "odysseus-native"  # Legacy Odysseus name (wire id)
# Android client: interactive owner session, detached runs, never unattended, no host bridge or client tools.
SURFACE_ANDROID = "outis-android"

# user-approved bash/python may run outside sandbox (src/sandbox/outside_run.py)
RUN_SCOPE_HEADER = "# outis: run_scope "
RUN_SCOPE_SANDBOX = "sandbox"
RUN_SCOPE_OUTIS = "outis"  # app container
RUN_SCOPE_HOST = "host"  # host via SSH, dedicated user
RUN_SCOPES = (RUN_SCOPE_SANDBOX, RUN_SCOPE_OUTIS, RUN_SCOPE_HOST)
# user@host; "Run on host" only when set
HOST_SHELL_SSH_TARGET_ENV = "OUTIS_HOST_SHELL_SSH_TARGET"
HOST_SHELL_SSH_KEY_DEFAULT = "/app/.ssh/host_ed25519"
HOST_SHELL_SSH_KNOWN_HOSTS_DEFAULT = "/app/.ssh/known_hosts_host"

# ──  Settings > Integrations > Machines + Claude Code launcher (src/machines/) ──
MACHINES_SETTING = "machines"
MACHINES_DIR = os.path.join(DATA_DIR, "machines")
MACHINES_KNOWN_HOSTS_FILE = os.path.join(MACHINES_DIR, "known_hosts")  # only "Trust this host key" writes it
MACHINES_KEY_TMP_DIR = os.path.join(MACHINES_DIR, "keys-tmp")  # per-call SSH key, 0700, emptied at startup
MACHINES_MAX = 32
MACHINE_KINDS = ("server", "desktop", "laptop", "other")
MACHINE_NAME_RE = r"[a-z0-9][a-z0-9_-]{0,31}"
MACHINE_NOTES_MAX_CHARS = 500
MACHINES_SSH_CONNECT_TIMEOUT_SECONDS = 8
MACHINES_SSH_CALL_TIMEOUT_SECONDS = 25  # whole guard call (connect + verb)
MACHINES_KEYSCAN_TIMEOUT_SECONDS = 8
MACHINES_HOST_SCAN_TTL_SECONDS = 600  # a shown fingerprint may be trusted this long
MACHINES_GUARD_REPLY_MAX_BYTES = 64 * 1024
# guard verb argument (same rule in scripts/machines/outis-cc-guard); tmux turns "." / ":" into "_", so
# neither is allowed; no leading "-"
CC_SESSION_NAME_RE = r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}"
CC_COMMANDS_MAX = 20
CC_COMMAND_MAX_CHARS = 1000
CC_PUSH_MAX_BYTES = 16 * 1024
# Machine online status, Wake-on-LAN, git state, run actions (src/machines/)
MACHINE_WOL_VIA = ("auto", "outis", "host")  # auto = outis on host networking, else the Run on host machine
MACHINE_WOL_PORT = 9
MACHINE_WOL_BROADCAST_DEFAULT = "255.255.255.255"
MACHINES_ONLINE_TTL_SECONDS = 60  # one TCP check of the SSH port per machine per this
MACHINES_ONLINE_PROBE_TIMEOUT_SECONDS = 2
MACHINES_GIT_STATE_TTL_SECONDS = 300  # git state re-read when older (and the machine is online)
MACHINES_GIT_STATE_MAX_REPOS = 40
MACHINES_GIT_HOST_TIMEOUT_SECONDS = 30  # all locations of the Run on host machine in one SSH call
MACHINES_GIT_SUBJECT_MAX = 200  # last commit subject kept per repo
MACHINES_GUARD_LIST_TTL_SECONDS = 15  # one guard `list` per machine per this (mirror: ccButton.js LIST_TTL_MS)
MACHINES_SSH_STDERR_MAX_CHARS = 8192  # guard call stderr kept for the error line
MACHINE_ACTION_NAME_RE = r"[A-Za-z0-9_][A-Za-z0-9_-]{0,47}"  # guard: tmux "outis-run-<action>"
MACHINE_ACTION_MODES = ("capture", "tmux")
MACHINE_ACTION_TIMEOUT_MAX = 120  # guard cap for a capture run
MACHINES_RUN_CALL_TIMEOUT_SECONDS = 150  # Outis waits this long for a capture run's reply
CONTAINER_NETWORK_MODE_ENV = "OUTIS_CONTAINER_NETWORK_MODE"  # "host" set by docker/host-network.yml

# UI helper calls keep thinking, stripped from reply
UI_HELPER_THINKING_TOKENS = 8192
# helper read timeout; reasoning is slower
UI_HELPER_TIMEOUT_SECONDS = 180
# Email poller answer sizes; thinking tokens added on top
EMAIL_POLL_REPLY_TOKENS = 1024
EMAIL_POLL_URGENCY_TOKENS = 200
EMAIL_POLL_CLASSIFY_TOKENS = 512
EMAIL_POLL_HEAD_BATCH = 20  # Poller header+BODYSTRUCTURE prefetch per FETCH
EMAIL_SYNTH_ANSWER_TOKENS = 1200  # read_email fact answer

# CSP of public document share pages (core/middleware.py)
DOC_SHARE_PUBLIC_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
LIVE_QUIET_COMMIT = "live_quiet"  # Session.info flag: commit is bookkeeping, no live pings

# ```query fence in wiki pages (src/vault/query_block.py; knowledge.md "Query blocks")
QUERY_BLOCK_SOURCES = ("pages", "open-items", "tasks", "questions")  # `from:`; tasks / questions = open items of that type
QUERY_BLOCK_VIEWS = ("table", "list")
QUERY_BLOCK_DEFAULT_LIMIT = 50
QUERY_BLOCK_MAX_ROWS = 200
QUERY_BLOCK_MAX_FIELDS = 12
QUERY_BLOCK_MAX_CHARS = 4000  # fence text read
QUERY_BLOCK_CELL_CHARS = 300  # one shown value
QUERY_BLOCK_PAGE_FIELDS = ("title", "tags", "updated")  # default columns
QUERY_BLOCK_ITEM_FIELDS = ("text", "page", "due", "status")
# model-facing (write_wiki description, block edit): the fence format
QUERY_BLOCK_HOWTO = (
    "Live table in a page: a ```query fence holding YAML/JSON: from pages|open-items|tasks|questions (default pages); "
    "filters folder, tags [..], text (search words), after/before YYYY-MM-DD (pages: updated/created; items: due); "
    "pages also where {prop: value | [any of] | {eq|ne|gt|gte|lt|lte|contains|exists: v}}, type, entity; "
    "items also status open|done|cancelled|all (default open), who; fields [title, path, folder, tags, summary, "
    "created, updated or any frontmatter key | items: text, page, status, type, due, scheduled, done, owners, tags, "
    "heading]; sort 'field desc' (list ok); limit (default 50, max 200); view table|list. "
    "The app runs it on every view; write the fence, never the results.")
# Wiki draw pad (src/vault/drawing.py): SVG with this attribute = re-editable drawing
DRAWING_MARKER = "data-outis-drawing"
DRAWING_MAX_BYTES = 8 * 1024 * 1024

# Open items in wiki pages (src/vault/open_items.py)
OPEN_ITEM_TYPES = ("task", "question")
OPEN_ITEM_STATUSES = ("open", "done", "cancelled")  # an answered question is settled in place: no item
OPEN_ITEMS_PAGE_MAX = 300  # items indexed per page
OPEN_ITEMS_QUERY_MAX = 200  # rows one query returns
OPEN_ITEMS_TEXT_CHARS = 300  # item text kept in the index / shown
OPEN_ITEMS_ANSWER_CHARS = 2000  # one written answer
OPEN_ITEM_BLOCK_PREFIX = "t-"  # block ids the app adds (^t-xxxxxx); others are the user's
OPEN_ITEM_ME = ("me",)
# Outis-only task lists for scheduled wiki lines / Timeline items
TASK_LIST_WIKI = "From the wiki"
TASK_LIST_TIMELINE = "Timeline"
# per-task TickTick mirror + the ```outis notes block
OUTIS_BLOCK_INFO = "outis"  # fence info string of the block at the end of a mirrored task's notes
OUTIS_BLOCK_VERSION = 1  # readers take v <= this; a higher v is kept verbatim, never rewritten
OUTIS_BLOCK_MAX_BYTES = 2048  # hard cap; names dropped first, ids never cut
OUTIS_BLOCK_HASH_CHARS = 4  # ``h``: hex of the canonical JSON (edit check)
OUTIS_BLOCK_RESTORE_MAX = 3  # deletes in TickTick before Outis stops putting the block back
OUTIS_META_KINDS = ("tl", "wiki", "user")  # ``k``: where the task came from
TICKTICK_MIRROR_DETAILS_PREF = "ticktick_mirror_details"
TICKTICK_MIRROR_DETAILS = ("ids", "names")
TASK_MIRROR_CHOICES = ("on", "off", "list")  # change_task mirror: on / off / follow the list
OPEN_ITEM_TASK_ID_PREFIX = "oi:"  # task tools' id of a wiki to-do line (oi:<Page>#^<block> / #L<n>)
# Tasks parity
TASK_FILTERS_PREF = "task_filters"  # per-user saved filters (smart lists)
TASK_FILTERS_MAX = 50
TASK_FILTER_NAME_CHARS = 60
TASK_FILTER_SOURCES = ("ticktick", "outis", "wiki", "timeline", "mirrored")
TASK_FILTER_DUE = ("any", "overdue", "today", "tomorrow", "week", "later", "none")
TASK_FILTER_STATUSES = ("open", "done", "wont_do")
AUTOMATION_TASK_FILTER_ROWS = 100  # automation task-filter input: rows put in the run
HOME_TASK_FILTER_ID_CHARS = 64  # Home "Saved filter" card option (a filter id)
TASK_META_PROJECT = "pj"  # outis_meta keys (ids / numbers only, ride in the ```outis block)
TASK_META_BLOCKED_BY = "dep"
TASK_META_ESTIMATE = "est"
TASK_BLOCKERS_MAX = 20
TASK_ESTIMATE_MAX_MINUTES = 10080  # a week
TASK_PLAN_DAY_MAX_TASKS = 40  # today + overdue tasks sent to the planner
TASK_PLAN_DAY_MAX_TOKENS = 1500
TASK_PLAN_DAY_TIMEOUT_SECONDS = 120
# Tasks T15 / T16
TASK_ATTACHMENT_KINDS = ("file", "page", "email")  # workspace file (default-root path), wiki page path, Message-ID
TASK_ATTACHMENTS_MAX = 30  # per task
TASK_ATTACHMENT_REF_CHARS = 500
TASK_ATTACHMENT_TITLE_CHARS = 200
TASK_TEMPLATE_KINDS = ("task", "list")
TASK_TEMPLATES_MAX = 100  # per user
TASK_TEMPLATE_NAME_CHARS = 80
TASK_TEMPLATE_MAX_TASKS = 200  # tasks (with subtasks) one list template holds
TASK_STATS_DAYS = 365  # heatmap span
TASK_STATS_DAYS_MAX = 731
TASK_MOVES_KEEP_HOURS = 96  # move log rows (todo_moved) older than this go
OPEN_ITEMS_QUESTION_SOURCE = "wiki_item"  # question cards of @me wiki questions

# ── Status records ── One server record per running thing; clients draw `label` and never build their own
# words.
STATUS_KINDS = ("chat_turn", "helper", "wakeup", "bg_job", "queue_item", "goal", "plan",
                "research", "automation_run", "lookout_review")
STATUS_STATES = ("queued", "preparing", "running", "waiting", "waiting_you", "paused",
                 "idle", "done", "failed", "stopped")
STATUS_LIVE_STATES = ("queued", "preparing", "running", "waiting", "waiting_you", "paused")
STATUS_TERMINAL_STATES = ("done", "failed", "stopped")
STATUS_REASONS = ("approval", "answer", "plan", "card", "host", "cache", "model", "limit", "user", "restart",
                  "next_turn", "time", "idle", "verify", "claim", "review", "review_wait", "main", "goal",
                  "dropped", "helpers", "you", "")
STATUS_SOURCES = ("facts", "model")
# "<state>" or "<state>:<reason>"; "{when}" = the wakeup's trigger in words ("at 14:05", "after this turn")
STATUS_LABELS = {"queued": "Queued", "preparing": "Preparing", "running": "Running", "waiting": "Waiting",
                 "waiting_you": "Waiting for you",
                 "waiting_you:approval": "Waiting for your approval", "waiting_you:answer": "Waiting for your answer",
                 "waiting_you:plan": "Waiting for your Start", "waiting_you:card": "Waiting for you",
                 "waiting:host": "Waiting for the model host", "waiting:cache": "Waiting for the model cache",
                 "waiting:model": "Loading the model",
                 "waiting:next_turn": "Continues by itself",
                 "waiting:helpers": "Waiting for its helpers", "waiting:you": "Waiting for you",
                "waiting:time": "Continues {when}",
                 "running:verify": "Checking the result", "running:claim": "Checking the claim",
                 "paused": "Paused", **{f"paused:{k}": v for k, v in PAUSE_HEADS.items()}, "paused:user": "Paused",
                 "paused:answer": "Waiting for you", "paused:main": "Waiting for the main agent",
                 "paused:goal": "Paused with the goal",
                 "waiting_you:review": "Waiting for you: no real progress",
                 "paused:limit": "Paused at a limit", "idle": "Not running",
                 "done": "Done", "failed": "Failed", "stopped": "Stopped"}
PAUSED_WORK_WORDS = {"goal_wait": "{who} waits for you",
                     "review": "{who} is paused: no real progress",
                     "model": "{who} is stuck: the model's answers fail",
                     "review_wait": "{who} waits: its progress review gets no answer",
                     "restart": "Paused after a restart: {who}",
                     "dropped": "{who} is paused: you dropped the plan"}  # Needs you, by pause kind
STATUS_ACTIONS = {"stop": "Stop", "cancel": "Cancel", "answer": "Answer", "resume": "Continue",
                  "open": "Open", "run_anyway": "Run anyway", "pause": "Pause"}
STATUS_MODEL_MARK = "agent reports"  # prefix of a progress entry the model reported (source "model")
STATUS_PLAN_MODEL_MARK = "ticked by the agent"
STATUS_RESEARCH_PHASE_LABELS = {"probing": "Checking the model", "planning": "Planning", "searching": "Searching",
                                "reading": "Reading sources", "analyzing": "Analysing", "writing": "Writing",
                                "warning": "Running", "error": "Failed"}
STATUS_PING_AREA = "status"
NOTIFICATIONS_PING_AREA = "notifications"
STATUS_STEPS_PING_SECONDS = 2.0  # chat turn step count pings at most this often per chat
STATUS_RESEARCH_PING_SECONDS = 2.0  # research progress pings at most this often per job
STATUS_BACKSTOP_SECONDS = 60  # web / phone backstop poll while the feed is up
NOTIFICATIONS_BACKSTOP_SECONDS = 120
STATUS_RECENT_SECONDS = 3600  # GET /api/status?all=1: terminal records this recent
STATUS_TURN_ENDS_KEPT = 500  # chat turn end times kept in memory (frozen clocks)
STATUS_LIST_MAX = 200  # records one owner listing returns
TURN_STATUS_WAKE_STATES = ("waking", "loading")  # turn_status phases while the model host wakes / loads
MODEL_WAKE_GRACE_SECONDS = 2.0  # no byte from the model this long after the request = probe the host
MODEL_WAKE_PROBE_SECONDS = 3.0  # re-probe while the host wakes / the model loads
MODEL_WAKE_LABELS = {"waking": "Waking the model server", "loading": "Loading the model"}
# cause from src/models/status.model_phase (server state, not a guess) -> label / detail; {model} = model id
MODEL_WAKE_CAUSE_LABELS = {"server": "Waking the model server", "sleeping": "Waking the model",
                           "loading": "Loading {model}", "warmup": "Loading the model"}
MODEL_WAKE_CAUSE_DETAILS = {
    "server": "The model server is asleep or not answering yet; the request goes through once it wakes.",
    "sleeping": "The model is asleep to free GPU memory; it wakes for this request in a few seconds.",
    "loading": "The server is loading this model (or swapping it in); the request starts once it is loaded.",
    "warmup": "The model server is starting and loading the model; the request starts once it is ready.",
}
# A router load whose settings will not fit (src/models/hosts.load_warning_for_url)
MODEL_LOAD_WARNING_LABEL = "Loading {model}: its settings likely won't fit"  # the line; the numbers in the detail
MODEL_LOAD_WARNING_DETAIL = "The load will likely fail; lower its context or change its settings in the Models window"
MODEL_WAKE_DETAILS = {
    "waking": "The model server is asleep or not answering yet; the request goes through once it wakes.",
    "loading": "The model server is up and loading the model; the request starts once it is loaded.",
}
STATUS_RESEARCH_START_LABEL = "Starting"  # phase word before the first progress event
RESEARCH_QUIET_PHASES = ("warning",)  # progress events that keep the last phase word
RESEARCH_ENDED_LISTED_SECONDS = 600  # /api/research/active `ended`: runs that ended this recently
STATUS_QUEUE_KIND_WORDS = {"new": "New chat", "followup": "Follow-up"}  # queue_item record detail
CHAT_ARCHIVED_REASON = "the chat is archived"
CHAT_TRASHED_REASON = "the chat is in the Trash"
PROJECT_ARCHIVED_REASON = "the chat's project is archived"  # words autonomy / chat_queue use
PROJECT_TRASHED_REASON = "the chat's project is in the Trash"
LIFECYCLE_HOLD_REASONS = (CHAT_ARCHIVED_REASON, CHAT_TRASHED_REASON, PROJECT_ARCHIVED_REASON, PROJECT_TRASHED_REASON)  # hold, never cancel
LIFECYCLE_KEEP_SOURCES = ("memory_conflicts", "entity_questions", "item_questions", "relook_questions",
                          "vault_proposals", "rules_size", "wiki_items", "review_proposals",
                          "automation_results", "held_automation_calls", "task_conflicts", "email_sends",
                          "review_cards")  # Needs-you sources the archive filter skips
STATUS_REASONS = STATUS_REASONS + ("archived",)
STATUS_LABELS["paused:archived"] = "Parked: archived"
ARCHIVE_KINDS = ("chats", "projects", "research", "entities", "memories")
ARCHIVE_KIND_LABELS = {"chats": "Chats", "projects": "Projects", "research": "Research",
                       "entities": "Entities", "memories": "Memories"}
ARCHIVE_LIST_MAX = 200
PURGED_CHAT_REASON = "the chat was deleted"
PURGED_PROJECT_REASON = "the project was deleted"
LIST_KIT_SEARCH_DEBOUNCE_MS = 150  # client-side search
LIST_KIT_SERVER_SEARCH_DEBOUNCE_MS = 250  # server search
LIST_KIT_PAGE_SIZE = 50  # rows per page when a list pages from the server
LIST_KIT_FIRST_CHUNK = 40  # rows drawn first in a long client list
LIST_KIT_CHUNK = 80  # rows added per scroll step after that
DISPLAY_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DISPLAY_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
                  "September", "October", "November", "December")
DISPLAY_TIME_FMT = "%H:%M"  # 24 h only
DISPLAY_DATE_NUM_FMT = "%d/%m/%Y"  # numeric date
DISPLAY_FILE_STAMP_FMT = "%Y%m%d-%H%M%S"  # UTC stamp in file names
# One time grammar (src/settings/when.py); tool help quotes these
WHEN_EXAMPLES = ('"2026-11-20 14:00", "tomorrow 9am", "today at 14:20", "in 20m", "friday 17:00", '
                 '"next monday", "2026-W44"')
WHEN_IN_UNITS = {"s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
                 "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
                 "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
                 "d": 86400, "day": 86400, "days": 86400,
                 "w": 604800, "wk": 604800, "wks": 604800, "week": 604800, "weeks": 604800}
ITEM_QUESTION_STATUSES = ("pending", "answered", "dismissed", "unsure", "held", "dropped")  # unsure: never re-asked, never pruned
ITEM_QUESTION_YES_NO_KINDS = ("conflict", "unconfirmed", "stale")  # server words kept (no phrasing); "Not sure"
ITEM_READ_TOOLS = ("find_wiki", "manage_memory", "resolve_entity", "find_entities",
                   "read_file", "grep", "glob", "ls")  # no web, no shell, no writes
ITEM_READ_WORKSPACE_TOOLS = ("read_file", "grep", "glob", "ls")  # only with the source chat's workspace
ITEM_READ_SOURCE_CHARS = 4000  # source chat excerpt
ITEM_READ_PHRASE_ROUNDS = 4  # phrase(): background, idle slot
ITEM_READ_PHRASE_TOOL_CALLS = 6
ITEM_READ_PHRASE_TIMEOUT = 240.0
ITEM_READ_TALK_ROUNDS = 5  # talk(): the user is waiting
ITEM_READ_TALK_TOOL_CALLS = 8
ITEM_READ_TALK_TIMEOUT = 180.0
ITEM_READ_STEPS_MAX = 12  # read steps kept on a Tell / Ask exchange
SEEN_LISTS = ("needs_you", "activity", "chats", "entities", "trust_new")
SEEN_SNAPSHOT_CHARS = 2000  # stored snap JSON per item (longest text fields clipped first)
SEEN_MARK_ALL_MAX = 2000  # items one Mark all read stores (newest first)
SEEN_DIFF_LINES = 200  # unified diff lines per long text field
SEEN_UNDO_KEEP = 200  # Mark all read undo tokens kept in memory (oldest dropped)
DECIDE_LATER_SECONDS = 3 * 86400  # one snooze length for every decision kind
DECIDE_LATER_LABEL = "Decide later"
DECISION_STALE_TEXT = "Already changed"  # StaleDecision default message (HTTP 409 code "stale")
DECISION_STALE_CODE = "stale"
# kept Needs-you sources (decisions only), list order
NEEDS_YOU_DECISION_SOURCES = ("memory_conflicts", "tool_approvals", "plan_cards", "plan_changes", "draft_cards",
                              "wiki_rewrites", "review_proposals", "lookout_cards", "questions", "paused_work",
                              "project_pulls", "project_purges", "held_automation_calls", "mcp_held", "research_waiting", "task_conflicts", "email_sends",
                              "mail_calendar_changes",
                              "review_cards", "relook_questions", "vault_proposals", "entity_questions",
                              "item_questions", "trust_flagged")
NOTIFY_SOURCES["projects"] = "Projects: an archived project goes to the Trash soon"
NOTIFY_SOURCE_CHANNELS["projects"] = "other"
ENTITY_CHECK_ROLLUP_MIN = 3  # an entity with this many "Is this right?" cards = one Needs-you row
ENTITY_QUESTION_STALE = "stale"  # entity question closed: its subject changed or went
ACTIVITY_EVENT_KINDS = ("helper", "goal", "plan", "research",
                        "mcp",  # Trusted MCP calls run unattended / held (src/mcp_host/held.py)
                        "issues")  # Project issue sync (src/integrations/forge_issues_sync.py)
ACTIVITY_EVENT_STATES = ("done", "failed", "stopped", "met", "limit", "held",
                         "conflict", "skipped")  # Issue sync
ACTIVITY_STATE_LABELS = {"done": "Done", "failed": "Failed", "stopped": "Stopped", "met": "Goal met",
                         "limit": "Ended at a limit", "held": "Waiting for approval",
                         "conflict": "Changed on both sides", "skipped": "Skipped (not reachable)"}
ACTIVITY_EVENTS_KEEP_DAYS = 90  # older events pruned by housekeeping
ACTIVITY_LOG_LIMIT = 200  # most events one GET /api/activity/log returns
ACTIVITY_EVENT_DEDUPE_SECONDS = 60  # same ending of the same thing twice within this = one row
ACTIVITY_PING_AREA = "activity"  # live-feed area of activity_events + seen list "activity"
TIMELINE_KINDS = ("event", "change", "deadline", "goal")  # T1 shares
TIMELINE_STATUSES = ("open", "met", "missed", "dropped")  # goals and deadlines only
TIMELINE_RELS = ("at", "by", "from", "until")
TIMELINE_TEXT_CHARS = 200  # one entry line
TIMELINE_EXTRACT_MAX_PER_CHAT = 5  # extractor items kept per pass
TIMELINE_UPCOMING_DAYS = 30  # manage_timeline list without subject
TIMELINE_PAGES_BATCH = 8  # Organise timeline_from_pages: pages per model call
TIMELINE_PAGES_PAGE_CHARS = 3000  # page text shown per page
TIMELINE_PAGES_REPLY_TOKENS = 1200
TIMELINE_PAGES_MAX_PER_PAGE = 6  # items kept per page per run
TRUST_SOURCE_TOOLS["own"] = TRUST_SOURCE_TOOLS["own"] | {"manage_timeline"}
TRUST_OUTSIDE_ITEM_KINDS["manage_timeline"] = "timeline entry"
# TIMELINE_KINDS / STATUSES / RELS / TEXT_CHARS above) ──
TIMELINE_STATUS_KINDS = ("deadline", "goal")  # kinds that carry a status
TIMELINE_PRECISIONS = ("year", "quarter", "month", "day")
TIMELINE_SUBJECT_TYPES = ("entity", "project", "page", "memory")
TIMELINE_ORIGINS = ("stored", "derived", "memory")  # read model: page line | computed on read | memory dates
TIMELINE_SECTION = "Timeline"  # ``## Timeline`` on entity / project / wiki pages
TIMELINE_ID_CHARS = 6  # ``tl=`` id length (base 36)
TIMELINE_FRONTMATTER_KEYS = ("date", "start", "end", "deadline", "due")  # page dates shown on its Timeline
ENTITY_TIMELINE_HISTORY_FIELDS = ("title", "org", "address", "birthday", "renewal", "expires")
TIMELINE_ROLLUP_SHOW = 5  # items shown per Tasks / Calendar roll-up
TIMELINE_ENTRIES_MAX = 500  # entries per read
TIMELINE_UPCOMING_MAX_DAYS = 3650
TIMELINE_PING_AREA = "timeline"  # live area of timeline_index
TIMELINE_EDIT_LOCKS = 64  # striped locks: one page's Timeline edits run one at a time
TIMELINE_EDIT_TRIES = 3  # page saves per edit when an outside write races it
# ── TickTick delete sync ── deletes sent for a task TickTick still lists unchanged, then it is restored here
TICKTICK_DELETE_RESENDS = 3
# GETs per pull for tasks missing from their lists (big clean-outs carry on next pull)
TICKTICK_RESOLVE_GETS_PER_PULL = 100
TICKTICK_GET_CONCURRENCY = 4
# completed tasks deleted in TickTick: sweep of local done tasks against /task/completed
TICKTICK_COMPLETED_SWEEP_HOURS = 24  # one round per day
TICKTICK_COMPLETED_SWEEP_WINDOW_DAYS = 30  # completion-time window per listing call
TICKTICK_COMPLETED_SWEEP_WINDOWS = 4  # windows per pull (cursor in sync state)
TICKTICK_COMPLETED_WINDOW_MAX = 100  # an answer this long may be cut: window halved
TICKTICK_SWEEP_GETS_PER_PULL = 100  # completed tasks checked with GET per pull
NOTIFY_SOURCES["ticktick_deletes"] = "TickTick: tasks deleted in TickTick moved to the Trash here"
NOTIFY_SOURCE_CHANNELS["ticktick_deletes"] = "other"
# ── Model auto-fit and saved server presets (src/models/autofit.py, src/models/presets.py) ──
MODEL_AUTOFIT_FILE = os.path.join(DATA_DIR, "model_autofit.json")  # host id -> auto-fit run / reduced state
MODEL_PRESETS_FILE = os.path.join(DATA_DIR, "model_presets.json")  # host id -> saved server presets
MODEL_AUTOFIT_MAX_ATTEMPTS = 3  # tries before it waits for the user
MODEL_AUTOFIT_CONTEXT_SHRINK = 0.10  # each context try drops this share of the last try's window
MODEL_AUTOFIT_CONCURRENCY_FLOOR = 2  # first try: concurrent requests down to this (only when above it)
MODEL_AUTOFIT_MIN_CONTEXT = 4096  # never below (the profile's own minimum)
MODEL_AUTOFIT_CONTEXT_STEP = 1024  # reduced windows round down to this
MODEL_AUTOFIT_STEP_TIMEOUT_SECONDS = 900  # a try that neither runs nor fails this long: stop
MODEL_AUTOFIT_DRAIN_SECONDS = 600  # a load retry's restart waits this long at most for replies in flight
MODEL_AUTOFIT_STATES = ("retrying", "reduced", "gave_up")
MODEL_PRESETS_MAX = 30  # saved presets per host
MODEL_PRESET_NAME_CHARS = 60
# host options a preset keeps (with the profile and per-model model_slots / output_caps)
MODEL_PRESET_HOST_OPTIONS = ("context_window", "kv_pool_tokens", "vision_max_tokens", "cache_wait",
                             "cache_wait_max_seconds", "preserve_thinking")
# built-in presets per model (long / vision / max): edited values kept here, Reset to default drops them
MODEL_PRESET_OVERRIDES_FILE = os.path.join(DATA_DIR, "model_preset_overrides.json")  # host -> model -> id -> profile
MODEL_BUILTIN_PRESET_NAMES = {"normal": "Everyday", "long": "Long context", "vision": "Vision", "max": "Max context"}
# Models window: per-model state words (one state per model), poll intervals, restart wording
MODEL_HOST_STATE_LABELS = {"loaded": "Loaded", "sleeping": "Asleep", "loading": "Loading…",
                           "unloading": "Unloading…", "unloaded": "Not loaded", "missing": "File missing",
                           "failed": "Failed", "unservable": "Cannot be served", "stopped": "Not loaded",
                           "starting": "Starting…", "sleeping_now": "Going to sleep…"}
MODEL_HOST_FILE_MISSING_HINT = "Model file missing on the GPU machine: download {key} there"
MODEL_HOST_STATE_POLL_BUSY_MS = 2000  # while a model loads / unloads or the server starts
MODEL_HOST_STATE_POLL_IDLE_MS = 15000  # otherwise, while the window is open
MODEL_HOST_RESTART_HINT_SECONDS = 60  # "Applying restarts the server (about N s)" before one is measured
NOTIFY_SOURCES["model_hosts"] = "A model server did not fit after its automatic retries"
NOTIFY_SOURCE_CHANNELS["model_hosts"] = "other"
STATUS_KINDS = STATUS_KINDS + ("model_host",)
STATUS_LABELS["waiting:fit"] = "Fitting the model"
STATUS_REASONS = STATUS_REASONS + ("fit",)
USER_ZONES_FILE = os.path.join(DATA_DIR, "user_zones.json")  # owner -> IANA zone last sent by their browser / phone
# ── Final wrap-up (F1) ──
PARKED_ACTION_REFUSAL = "Restore the chat first: its work is parked while it is archived or in the Trash."
# ── Automation messages (src/automations/messages.py) ──
AUTOMATION_MESSAGES_MAX_PER_RUN = 10  # send_user calls kept per run / reply
AUTOMATION_MESSAGE_MAX_CHARS = 20000  # one send_user message; longer is refused, not cut
# Messages (src/messages/): every send_user message, any context
MESSAGE_SOURCE_KINDS = ("automation", "chat")
MESSAGES_PAGE_SIZE = 50
MESSAGES_PAGE_MAX = 200
MESSAGE_PREVIEW_CHARS = 200  # notification text of a message
MESSAGES_PER_CHAT_TURN_MAX = 5  # send_user calls in one chat turn
# Messages with pictures
MESSAGE_ATTACH_MAX = 4  # pictures per message
MESSAGE_ATTACH_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")  # stills, animations, vector
MESSAGE_ATTACH_MAX_BYTES = DOC_WIKI_MAX_IMAGE_BYTES  # one picture (same cap as a wiki image copy)
MESSAGE_ATTACH_REF_CHARS = 500  # one attach ref as given
NOTIFY_EMAIL_IMAGE_MAX_BYTES = RESEARCH_IMAGE_MAX_BYTES  # one still in a notification email; bigger: link line
# Questions in messages
MESSAGE_CHECKLIST_KIND = "checklist"  # send_user-only question kind (ask_user kinds otherwise)
MESSAGE_CHECKLIST_MAX_ENTRIES = 30  # entries on one checklist
MESSAGE_CHECKLIST_STATES = ("done", "not_done", "snooze")  # per-entry answer; snooze takes a date
MESSAGE_QUESTION_REF_CHARS = 200  # an entry's ref as given (task id, oi:..., any id)
MESSAGE_ANSWER_TEXT_MAX_CHARS = 16000  # the answers as the reply / chat message the agent reads
AUTOMATION_KEEP_RUNS_DEFAULT = 5  # "keep past runs" switched on without a count
AUTOMATION_KEEP_RUNS_MAX = 20
AUTOMATION_HISTORY_ENTRY_CHARS = 2000  # one message / reply in the past-runs context (cut marked)
AUTOMATION_REPLY_MAX_CHARS = 4000  # one user reply to a run
AUTOMATION_THREAD_MAX = 40  # thread entries kept per run
AUTOMATION_MESSAGE_CONTEXT_CHARS = 8000  # one sent message as a reply turn sees it
# ── Answer work in Running (src/app/status.py "in-memory jobs"; item talk rounds, automation replies) ──
STATUS_KINDS = STATUS_KINDS + ("item_talk", "automation_reply")
ITEM_TALK_STATUS_LABELS = {"answer": "Checking your answer", "tell": "Working on your message",
                           "interview": "Interviewing"}  # item_talk record label (+ " · <current read>")
AUTOMATION_REPLY_STATUS_LABEL = "Answering your reply"
STATUS_JOBS_KEPT = 200  # in-memory job records kept (live + recently ended)
WINDOW_TIDY_ACTIONS = {"memory": "memory_tidy", "wiki": "wiki_tidy",
                       "documents": "documents_tidy", "entities": "entities_tidy", "chats": "chats_tidy",
                       "skills": "audit_skills", "research": "research_tidy"}
# windows whose Tidy is one existing action: (step label, help)
WINDOW_TIDY_SINGLE_STEPS = {"skills": ("Audit skills", "Test every skill, then publish it or move it to draft"),
                            "research": ("Old research", "Condense, archive or delete old unpinned research")}
# review lists whose agent checks each item's Timeline (manage_timeline offered with manage_review)
REVIEW_TIMELINE_LISTS = ("wiki", "entities")
REVIEW_MODES = {"wiki": ("walk", "restructure"), "skills": ("walk", "updates")}  # others: walk only
LIST_KIT_MATCH_MAX = BULK_TIDY_MAX_ITEMS  # "Select all matching" picks at most this many (one bulk call)
MAIL_ACCOUNT_REMOVED_REASON = "Account removed: not sent"  # scheduled emails / agent drafts of a deleted account
MAIL_ACCOUNT_MISSING_REASON = "Mail account removed or turned off: not sent"  # send-time: named account gone, never another
REINDEX_STATUS_LABEL = "Re-indexing"  # embed_reindex record (+ " · <step>")
DATA_JOB_STATUS = {"export": ("data_export", "Exporting"), "backup": ("data_export", "Backing up"),
                   "import": ("data_import", "Importing")}  # data job kind -> (status kind, running words)
DATA_JOB_TITLES = {"export": "Export", "backup": "Backup", "import": "Import"}
TRUST_CHECK_STATUS_LABEL = "Checking with the model"  # trust_check record (+ " · n of N")
KEYS_SCAN_STATUS_LABEL = "Looking for passwords"  # keys_scan record (+ " · n of N checked")
KEYS_SCAN_FOLLOW_SECONDS = 1.0  # in-process read of the scan counters for its record
SPEECH_PACK_STATUS_LABEL = "Downloading"  # speech_pack record (+ " · n%")
MODEL_HOST_ACTIVITY_LABELS = {"starting": "Starting the model server", "restoring": "Restoring sessions",
                              "testing": "Testing the fit"}  # model_host running records (autofit.status_records)
MODEL_HOST_ACTIVITY_SECONDS = 900  # a starting / restoring phase read longer ago is dropped
TRUST_BADGE_BACKSTOP_SECONDS = 300  # Trust badge count backstop while the feed is up
STATUS_KINDS = STATUS_KINDS + ("ticktick_sync", "doc_import", "image_gen", "gallery_tag", "reference_shelf",
                               "skill_test", "wiki_rescan", "research_queue", "embed_reindex", "data_export",
                               "data_import", "trust_check", "speech_pack", "keys_scan")
TICKTICK_SYNC_STATUS_LABEL = "Syncing with TickTick"  # ticktick_sync record (+ " · <step>")
TICKTICK_SYNC_PING_WHAT = "ticktick_sync"  # `tasks` ping after each sync: re-read the sync status
HOUSEKEEPING_FOLLOW_BACKSTOP_MS = 30000
DOC_JOB_LABELS = {"convert": "Converting", "export": "Exporting"}  # doc_import record running words
IMAGE_GEN_STATUS_LABEL = "Generating"  # image_gen record
GALLERY_TAG_STATUS_LABEL = "Tagging"  # gallery_tag record (+ " · n/N")
GALLERY_TAG_ALL_MAX = 500  # Tag All: untagged photos per run
REFERENCE_STATUS_LABELS = {"add": "Keeping as reference", "rebuild": "Rebuilding the page map"}  # reference_shelf
SKILL_TEST_STATUS_LABEL = "Testing"  # skill_test record (+ " · <tool>")
WIKI_RESCAN_STATUS_LABEL = "Rescanning"  # wiki_rescan record
RESEARCH_QUEUE_STATUS_LABEL = "Researching one by one"  # research_queue record (+ " · n/N · <query>")
RESEARCH_QUEUE_WAIT_SECONDS = 3.0  # queue runner: re-check that the current run ended
RESEARCH_QUEUE_MAX_ITEMS = 50  # items per "Run queued one by one"
# -- Review batching (RB) --
REVIEW_QUESTIONS_MAX = 10  # questions on one batched walk card (<= ASK_USER_MAX_QUESTIONS)
REVIEW_LIST_NOUNS_PLURAL = {"wiki": "pages", "memories": "memories", "entities": "entities", "rules": "lines",
                            "skills": "skills", "projects": "projects"}
SEEN_KNOWLEDGE_LISTS = ("memory", "wiki", "documents", "skills")  # seen lists; key = the window's live area
SEEN_LISTS = SEEN_LISTS + SEEN_KNOWLEDGE_LISTS
SEEN_OWN_AUTHORS = ("user", "external")  # vault history authors = your own write (seen as written)
SEEN_OWN_REASONS = ("import", "share", "app skills")  # writes you started, shipped skills: not news
SEEN_DOC_OWN_SOURCES = ("user", "upload", "import")  # document version sources = your own
SEEN_BODY_CHARS = 1500  # page / note body kept in a seen snap (first lines; digest covers the rest)
# views ("what changed since you last looked"; core/seen.viewed / since_viewed)
SEEN_VIEW_LISTS = ("automations", "research")  # views-only seen lists (not counted as New anywhere)
SEEN_SINCE_VIEWED_MAX = 40  # items one since-viewed read returns (newest change first)
SEEN_SINCE_VIEWED_SCAN = 300  # latest views read per list
SEEN_VIEWED_IDS_MAX = 50  # ids one POST /api/seen/{list}/viewed takes
SEEN_SINCE_VIEWED_CONTEXT_CHARS = 6000  # automation "Changes since you last looked" block
# -- Entity facts (EF) --
ENTITY_FACT_ID_CHARS = 7  # hex chars of a fact id ("f" + sha1 of its text), shown by get
ENTITY_FACT_HISTORY_KEY = "fact"  # entity_provenance key of fact removed / changed / moved rows
TRASH_PURGE_ATTEMPTS = 3  # chat / project purge tries on a busy database (one transaction each)
TRASH_PURGE_BACKOFF_SECONDS = 0.5  # first wait between tries; doubles each try
TRASH_KEPT_RETRY = "retry"  # Empty Trash kept item action: try again (busy database, other error)
TRASH_KEPT_BUSY_REASON = "database busy"
TRASH_KEPT_ACTION_LABELS = {"retry": "Try again"}  # web mirrors
AUTOMATION_OWNER_TRASHED_RECHECK_SECONDS = 3600  # due automation of a user in the Trash: next look
DATA_RESET_SYNC_TIMEOUT_SECONDS = 60  # Reset: one owner's TickTick sync before the purge
TIMELINE_ALL_SUBJECTS = ("entity",)  # /api/timeline/entries subject types (all-entities listing)
TIMELINE_ALL_LIMIT = 100  # entries per page of /api/timeline/entries
TIMELINE_ALL_LIMIT_MAX = 500
HOME_COMING_UP_DAYS = 30  # Home Coming up card: days ahead (overdue always shown)
HOME_COMING_UP_DAYS_MAX = 365
SEARCH_ALL_LIMIT_MAX = 25  # Ctrl+K hits per kind (GET /api/search/all limit cap)
SEARCH_ALL_PROJECT_PAGE_HITS = 50  # project pages read from the vault index for a Goals match
# -- Gaps critic --
STATUS_KINDS = STATUS_KINDS + ("review_updates",)
REVIEW_UPDATES_STATUS_LABEL = "Reviewing"  # review_updates record (+ " · <name>")
ENTITY_FACT_USER_TARGET = "me"  # move_fact to=me: the user's own page (Profile/<user>.md), asks first
ENTITY_FACT_USER_HEADING = "Facts"  # user page section a moved fact lands under
SKILL_TEST_STATUS_KIND = "skill_test"  # status record kind of a skill test run (Running, Needs you)
VAULT_BOOKKEEPING_SUMMARY = "summary"  # vault history kind: auto summary rewrite
VAULT_BOOKKEEPING_LINKS = "links"  # link rewrite after another page's rename / move / delete
VAULT_BOOKKEEPING_TAGS = "tags"  # tag upkeep (Tidy retag, auto tags)
VAULT_BOOKKEEPING_TIMELINE = "timeline"  # timeline entry id re-key
VAULT_BOOKKEEPING_PROVENANCE = "provenance"  # only <!-- --> comments changed (app / agent write)
VAULT_BOOKKEEPING_KINDS = (VAULT_BOOKKEEPING_SUMMARY, VAULT_BOOKKEEPING_LINKS, VAULT_BOOKKEEPING_TAGS,
                           VAULT_BOOKKEEPING_TIMELINE, VAULT_BOOKKEEPING_PROVENANCE)
VAULT_BOOKKEEPING_HASHES_MAX = 2000  # pages whose last bookkeeping hash is kept (live ping filter)
MEMORY_TRIM_MIN_CHARS = 160  # memories this long or longer are offered to Tidy's Trim step
MEMORY_TRIM_BATCH = 12  # memories per model call (shorten call, then one no-loss check call)
MEMORY_TRIM_MAX_RATIO = 0.9  # a shortened text must be at most this share of the old length
MEMORY_TRIM_ITEM_CHARS = 2000  # per memory shown to the model
MEMORY_TRIM_REPLY_TOKENS = 3000
MEMORY_CONFLICT_ANSWER_KINDS = ("conflict", "fold")  # item question kinds the Memory window answers in place
MEMORY_CONFLICT_UNDO_PREFIX = "memory-conflict-"  # vault job of a conflict settled with a button
ITEM_QUESTION_KINDS = ITEM_QUESTION_KINDS + ("fold", "project_log")  # memory vs the wiki page it was folded into; whose Log a chat's line goes in
ITEM_INFO_TEXT_CHARS = 600  # item text under a question card
ITEM_INFO_FACTS = 6  # entity facts listed under a question card
NEEDS_YOU_DECISION_SOURCES = NEEDS_YOU_DECISION_SOURCES + ("skill_tests",)  # skill test waiting for an OK
NEEDS_YOU_APP_OPEN["skill"] = ("skills", "{name}", True)
NEEDS_YOU_APP_TARGETS["skills"] = "skills"
PLAN_PROPOSE_RETRY_MAX = 2  # failed propose_plan calls the turn asks again for (then it ends)
TOOL_INVALID_INPUT_KEY = "invalid_input"
TOOL_QUIET_EXIT_KEY = "quiet_exit"
# true = failure worth a later retry (timeout, unreachable host, dropped link); never a counted failed round
TOOL_TRANSIENT_KEY = "transient"
TOOL_TRANSIENT_FAILURE_KINDS = frozenset({"timeout", "mcp_timeout", "mcp_transport"})  # failure_kind labels
# failure kinds of src.tools.outcome.failure_kind (ok / partial = ran; held = not run, waiting)
TOOL_FAILURE_KINDS = ("ok", "partial", "held", "input", "transient", "hard")
AGENT_REPEATED_FAILED_ROUND_LIMIT = 3  # chat turn: failed rounds repeating an earlier failure before forced answer
AGENT_FAILED_ROUND_HARD_CAP = 6  # any turn: consecutive rounds where every call failed (any kind)
INVALID_INPUT_IDENTITY_KINDS = ("unknown_action", "missing_arg")  # owned-selector refusals that are argument errors
IMAGE_GUARD_SKIP = "skip"  # chat send field image_guard: continue without the images
IMAGE_GUARD_EVENT = "image_model_needed"  # SSE: card "This needs a model that can see images"
IMAGE_GUARD_SWITCH_EVENT = "image_model_switch"  # SSE: turn ran on the image fallback / switched back
IMAGE_GUARD_STATUS_KIND = "image_guard"  # status record while the card waits
IMAGE_GUARD_STATUS_REASON = "image_model"
IMAGE_GUARD_CHOICES_MAX = 8  # models / presets the card lists
IMAGE_GUARD_SETTING = "image_guard_enabled"  # off: images go to the chat's model as they are (no card, no switch)
IMAGE_GUARD_FALLBACK_SETTING = "image_model_fallback"  # "" | "model:<endpoint id>|<model>" | "preset:<host id>|<preset id>"
IMAGE_GUARD_PRESET_READY_SECONDS = 240  # wait for a host restarted on its image preset
IMAGE_GUARD_PRESET_POLL_SECONDS = 3.0
STATUS_KINDS = STATUS_KINDS + (IMAGE_GUARD_STATUS_KIND,)
STATUS_REASONS = STATUS_REASONS + (IMAGE_GUARD_STATUS_REASON,)
STATUS_LABELS["waiting_you:" + IMAGE_GUARD_STATUS_REASON] = "Waiting for you: image-capable model"
# -- App-wide pause --
APP_PAUSE_FILE = os.path.join(DATA_DIR, "app_pause.json")  # the user's own "Pause all" (survives a restart)
APP_PAUSE_STATUS_KIND = "app_pause"  # status record while new work is held
APP_PAUSE_STATUS_REASON = "app_pause"
APP_PAUSE_MANUAL_REASON = "Paused from Running"
APP_PAUSE_IMAGE_KEY = "image_preset:"  # + host id: the image fallback's preset switch
IMAGE_GUARD_OTHERS_REASON = "other_chats"  # image_guard record: waiting for other chats' turns to end
IMAGE_GUARD_OTHERS_WAIT_SECONDS = 300  # then the fallback gives up (the card shows instead)
IMAGE_GUARD_OTHERS_POLL_SECONDS = 1.0
STATUS_KINDS = STATUS_KINDS + (APP_PAUSE_STATUS_KIND,)
STATUS_REASONS = STATUS_REASONS + (APP_PAUSE_STATUS_REASON, IMAGE_GUARD_OTHERS_REASON)
STATUS_LABELS["paused:" + APP_PAUSE_STATUS_REASON] = "New work paused"
STATUS_LABELS["waiting:" + IMAGE_GUARD_OTHERS_REASON] = "Waiting for other chats to finish"
LIVE_BOOKKEEPING_WHAT = "bookkeeping"  # live ping what of a bookkeeping vault write (New / Changed watchers skip)
ORGANISE_THINKING_CHOICES = ("off", "on", "low", "medium", "high")  # setting organise_thinking; on = model's own
ORGANISE_THINKING_DEFAULT = "off"
SIDE_CALL_THINKING_EXTRA_TOKENS = 4096  # side model call reply budget added when thinking (reasoning shares it)
ORGANISE_CALL_TOKENS_RANGE = (8000, 400000)  # setting organise_call_tokens (default ORGANISE_CALL_TOKENS_MAX)
NOTIFY_SOURCES["automation_done"] = "Automation finished without a message for you (no send_user; the result stays in the Inbox)"
NOTIFY_SOURCE_CHANNELS["automation_done"] = "automations"
# routine success pings: switch shown, default off (fresh start: stored choices kept as they are)
NOTIFY_SOURCES_DEFAULT_OFF = ("automation_done", "new_email", "system_review", "ticktick_deletes")
# Inbox attention: one definition for the web inbox, phone payloads and badges. action = Needs you (counted):
# a decision's ping or a failure; info = read-only notice; routine = listed, never pings or counts
NOTIFY_DECISION_KINDS = ("approval", "ask_user", "plan", "card")  # feed kinds whose decision a Needs-you source lists
# "missed" (runs skipped while Outis was down) is a read-only notice: nothing to fix or resolve
NOTIFY_ALERT_STATUSES = ("error", "delivery_failed")  # automation entries reporting a failure
NOTIFY_ALERT_SOURCES = ("failures", "model_hosts", "forge")  # notify() sources reporting a failure
# routine success pings: switch off = still listed (feed entry ``data.silent``), no ping; switch on = pings
NOTIFY_ROUTINE_SOURCES = ("automation_done", "system_review", "ticktick_deletes")
NOTIFY_ALERTS_MAX = 100  # unread failure entries the Needs-you source "alerts" reads
NEEDS_YOU_APP_TARGETS["notifications"] = "today"  # alerts without a link: the phone's Today (Needs you)
NEEDS_YOU_CACHE_SECONDS = 5.0  # /api/needs-you roll-up kept per owner at most this long
# live ping areas that leave the owner's cached roll-up in place (every other ping drops it; the TTL covers
# what these carry, e.g. skill tests waiting in a status record)
NEEDS_YOU_CACHE_KEEP_AREAS = frozenset({"status", "activity", "notifications"})
# agent-turn traffic keeps it too: Gallery saves, and chat pings that only say messages were added or a run
# started / ended (approvals, plans, drafts, questions ping "needs_you" themselves)
NEEDS_YOU_CACHE_KEEP_AREAS = NEEDS_YOU_CACHE_KEEP_AREAS | {"gallery"}
NEEDS_YOU_CACHE_KEEP_WHATS = {"chats": frozenset({"messages", "run_start", "run_end"})}
# -- Questions: homework before asking --
ENTITY_PROVENANCE_REJECTED = "rejected"
MEMORY_USER_STATED_SOURCE = "user_stated"  # extractor memory the user's own clean-chat message states: trusted, no check
QUESTION_HELD = "held"  # made, waiting for the nightly homework (never listed, never counted)
QUESTION_DROPPED = "dropped"  # homework: low value; suppressed like Skip
QUESTION_UNSURE = "unsure"  # "Not sure": never asked again
QUESTION_NOT_SURE_OPTION = "Not sure"
QUESTION_SKIP_SUPPRESS_DAYS = 90  # Skip / drop / answered: the same semantic key is not asked again this long
QUESTION_DAILY_CARDS = 5  # cards (one per subject) surfaced a day, all sources, value-ranked
QUESTION_GROUP_MAX = REVIEW_QUESTIONS_MAX  # questions on one subject's card
QUESTION_URGENT_DAYS = 3  # unconfirmed timeline date this close: asked at once (no hold)
QUESTION_URGENT_PER_DAY = 2  # such cards a day
QUESTION_TIMELINE_ABOUT = "timeline"  # entity question about an unconfirmed timeline entry
QUESTION_HELD_KEEP_DAYS = 30  # a held question never surfaced is dropped after this long
QUESTION_KIND_VALUE = {"conflict": 5.0, "fold": 4.0, "identity": 4.0, "merge": 4.0, "check": 3.0,
                       "unconfirmed": 3.0, "claim": 3.0, "timeline": 2.5, "kind": 2.0, "fact": 2.0,
                       "proposal": 2.0, "review": 1.5, "other": 1.5, "stale": 1.0}  # value score base per kind
QUESTION_OUTSIDE_DOUBT = 1.5  # value x this when the value came from outside content
QUESTION_MODEL_VALUE = {1: 0.6, 2: 1.0, 3: 1.5}  # homework's own 1-3 value rating -> multiplier
QUESTION_MIN_VALUE = 1.0  # below: not surfaced (stays held until it expires)
HOMEWORK_TOOLS = ITEM_READ_TOOLS + ("manage_timeline",)  # read-only; source chats pre-loaded (no free read_chat)
HOMEWORK_SOURCE_CHARS = 2000  # source chat excerpt per candidate
HOMEWORK_BATCH = 6  # candidates per homework run (one subject's cluster stays together)
HOMEWORK_RUNS_MAX = 8  # homework runs per night (the rest wait for the next night)
HOMEWORK_ROUNDS = 6
HOMEWORK_TOOL_CALLS = 14
HOMEWORK_TIMEOUT = 900.0
HOMEWORK_REPLY_TOKENS = 3000
HOMEWORK_REDO_DAYS = 14  # held candidate's homework reused this long, then redone
HOMEWORK_EVIDENCE_MAX = 3  # evidence links kept per answer
HOMEWORK_EVIDENCE_QUOTE_CHARS = 200
HOMEWORK_ANSWER_CHARS = 200
HOMEWORK_VERDICTS = ("settled", "probable", "unknown", "drop")
HOMEWORK_SETTLED_VERB = "answered from your notes"  # Activity item of a value homework settled itself
EXTRACT_SEEN_MESSAGES = 64  # per chat: message hashes already extracted (context only next time)
EXTRACT_KNOWN_NAMES_MAX = 20  # known entities named in the extraction prompt
EXTRACT_KNOWN_NAME_WORDS = 3  # longest name (words) looked up from the transcript
# -- Questions: answer queue + intake (src/items/answer_queue.py, src/items/intake.py) --
KNOWLEDGE_ANSWER_CHARS = 4000  # one typed answer, newlines kept (web box mirrors it)
KNOWLEDGE_ANSWER_HELD = "answered_pending"  # question row status while its answer is queued / worked on
KNOWLEDGE_ANSWER_STATUSES = ("queued", "working", "applied", "needs_you", "failed", "undone", "closed")
KNOWLEDGE_ANSWER_OPEN = ("queued", "working")  # still being worked on
KNOWLEDGE_ANSWER_ATTENTION = ("needs_you", "failed")  # Needs you badge + notice
# An answer off Needs you without a new reply (result ``closed.why``): Dismiss, or what it waits on changed /
# went since (watched items' field hash, src/items/answer_queue.py ``_stale``)
KNOWLEDGE_ANSWER_CLOSED_WHY = {"dismissed": "You dismissed it.",
                               "changed": "Closed: what it was about changed since.",
                               "gone": "Closed: what it was about is gone."}
KNOWLEDGE_ANSWER_RETRY_SECONDS = (30, 120, 600)  # model error / timeout / swap: waits before each retry, then failed
KNOWLEDGE_ANSWER_BURST_SECONDS = 120  # an answer this soon after the last one runs on the idle slot
KNOWLEDGE_ANSWER_POLL_SECONDS = 15.0  # runner wakes at least this often while answers wait
KNOWLEDGE_ANSWER_KEEP_DAYS = 30  # Answered rows kept
KNOWLEDGE_ANSWER_LIST_MAX = 100  # Answered list rows
KNOWLEDGE_ANSWER_NOTIFY_SECONDS = 60  # failed / needs-you answers collected this long into one notice
KNOWLEDGE_ANSWER_SOURCE = "knowledge_answers"  # Needs-you source + notify source
KNOWLEDGE_ANSWER_STATUS_KIND = "answer_intake"  # Running record kind (answer_intake:<id>)
KNOWLEDGE_ANSWER_STATUS_LABEL = "Taking in your answer"
INTAKE_ROUNDS = 6  # read rounds before the change list
INTAKE_TOOL_CALLS = 10
INTAKE_TIMEOUT = 300.0
INTAKE_REPLY_TOKENS = 6000  # change list + reasoning (thinking on)
INTAKE_REPAIR_TOKENS = 3000  # repair ask / structured retry
INTAKE_OPS_MAX = 24  # ops per change list
INTAKE_PRIOR_CHARS = 3000  # earlier change list shown to an Adjust
INTAKE_OPS = ("question", "entity_new", "entity_set", "fact_add", "fact_edit", "fact_remove", "fact_move",
              "relate", "unrelate", "memory_add", "memory_edit", "memory_confirm", "memory_remove",
              "timeline_add", "wiki_edit")  # all apply at once, in the answer's one undoable job
INTAKE_THINKING = None  # None = each model's own Thinking setting
STATUS_KINDS = STATUS_KINDS + (KNOWLEDGE_ANSWER_STATUS_KIND,)
NOTIFY_SOURCES[KNOWLEDGE_ANSWER_SOURCE] = "Answers to questions that failed or need you again"
NOTIFY_SOURCE_CHANNELS[KNOWLEDGE_ANSWER_SOURCE] = "questions"
NEEDS_YOU_DECISION_SOURCES = NEEDS_YOU_DECISION_SOURCES + (KNOWLEDGE_ANSWER_SOURCE,)
NEEDS_YOU_DECISION_SOURCES = ("alerts",) + NEEDS_YOU_DECISION_SOURCES  # Unread failure notices, on top

VIDEO_PRESETS = {  # name -> (width, height, fps)
    "yt_1080p30": (1920, 1080, 30), "yt_1080p60": (1920, 1080, 60), "4k30": (3840, 2160, 30),
    "shorts_1080x1920": (1080, 1920, 30),
}
VIDEO_DEFAULT_PRESET = "yt_1080p30"
VIDEO_FORMATS = ("mp4", "webm")  # mp4 = h264/aac, webm = vp9/opus
VIDEO_MAX_SECONDS = 60 * 60  # timeline length
VIDEO_MAX_WIDTH, VIDEO_MAX_HEIGHT = 3840, 3840  # 4K either way round
VIDEO_MAX_OUTPUT_BYTES = 4 * 1024 ** 3  # ffmpeg -fs; also the Gallery index cap for videos
VIDEO_MAX_TRACKS = 16
VIDEO_MAX_CLIPS = 400  # all tracks
VIDEO_MAX_SPEC_BYTES = 512 * 1024  # one edit list as JSON
VIDEO_TRACK_KINDS = ("video", "image", "animation", "text", "audio")
VIDEO_TRANSITIONS = ("cut", "fade", "crossfade", "wipe")
VIDEO_TEXT_STYLES = ("title", "lower_third", "caption")
VIDEO_SPEED_RANGE = (0.25, 4.0)
VIDEO_VOLUME_MAX = 4.0
VIDEO_TRANSITION_MAX_SECONDS = 5.0
VIDEO_DEFAULT_IMAGE_SECONDS = 5.0  # image / text clip without duration
VIDEO_AUDIO_TAIL_FADE_SECONDS = 1.5  # Audio past the picture ends with this fade-out
VIDEO_NARRATION_CUT_FADE_SECONDS = 0.25  # Narration cut short by its clip ends on this fade
VIDEO_SEEK_MARGIN_SECONDS = 5.0  # A picture read with -i seeks this far before its in-point, then trims
VIDEO_OVERLAY_SNAP_SECONDS = 0.5  # Overlay visual ending this near the picture end runs to it
VIDEO_OVERLAY_FADE_SECONDS = 0.35  # Default exit fade of an overlay visual clip
VIDEO_OVERLAY_TITLE_HOLD_SECONDS = 2.5  # Overlay title_card without duration: hold ...
VIDEO_OVERLAY_TITLE_FADE_SECONDS = 0.4  # ... then its exit (clip = hold + this) ...
VIDEO_OVERLAY_TITLE_MAX_SHARE = 0.6  # ... at most this share of the picture under it
VIDEO_CAPTION_GAP = 0.02  # Caption moved above an overlay text box, gap (share of H)
VIDEO_DUCK_BED_LUFS = -20.0  # Ducked music normalised to this before ducking
VIDEO_FRAME_WRITE_THREADS = 8  # Threads writing an animation clip's PNG frames
# Who draws engine animation clips: "browser" (WebExplorer's Chromium plays the Gallery's SVG; falls back to
# the engine with a job note) or "engine" (the Python/PIL frame engine only)
VIDEO_FRAME_RENDERER_ENV = "OUTIS_VIDEO_FRAME_RENDERER"
VIDEO_FRAME_RENDERERS = ("browser", "engine")
VIDEO_FRAME_RENDERER_DEFAULT = "browser"
VIDEO_LOUDNESS_TARGET = -14.0  # LUFS (YouTube)
VIDEO_DUCK_RATIO = 8  # sidechain compression of ducked music under voice
VIDEO_CAPTION_CHARS = 84
VIDEO_CAPTION_MIN_WORDS = 3
VIDEO_PREVIEW_HEIGHT = 480  # preview render (shorter side)
VIDEO_PREVIEW_FPS_MAX = 30
VIDEO_RENDER_MAX_MINUTES_DEFAULT = 120  # setting video_render_max_minutes
VIDEO_RENDER_MAX_MINUTES_LIMIT = 24 * 60
VIDEO_HELPER_TIMEOUT_SECONDS = 600  # probe / scenes / silences / loudness / thumbnail run
VIDEO_PROBE_TIMEOUT_SECONDS = 120  # ffprobe of a render's inputs
VIDEO_PROGRESS_POLL_SECONDS = 1.0  # app reads the render's ffmpeg -progress file
# Render watchdog. No ffmpeg progress (frame / out_time) for VIDEO_STALL_SECONDS -> killed, failed "stalled"
# with ffmpeg's last log lines; status says "no progress for N s" from VIDEO_STALL_WARN_SECONDS.
VIDEO_STALL_SECONDS = 180
VIDEO_STALL_WARN_SECONDS = 30
VIDEO_PASS_BASE_SECONDS = 600  # one ffmpeg pass's time limit: this + timeline seconds x ...
VIDEO_PASS_REALTIME_FACTOR = 12  # ... this x (W x H x fps / 1080p30); capped by video_render_max_minutes
VIDEO_CANCEL_WAIT_SECONDS = 20  # cancel (tool / route) waits this long for the job's end state
VIDEO_KILL_GRACE_SECONDS = 10  # after a kill, the sandbox call gets this long before it is dropped
VIDEO_LOG_TAIL_LINES = 12  # ffmpeg log lines quoted in a failed / stalled job's error
VIDEO_ANIM_MAX_FRAMES = 3000  # animation clip frames staged as PNGs
VIDEO_SUBJECT_WIDTH = 320  # An overlay title's subject boxes: cast drawn this wide ...
VIDEO_SUBJECT_FPS = 4  # ... at this many frames a second
VIDEO_SUBJECT_BANDS = 16  # Column bands per subject frame (a skyline, not one union box)
VIDEO_MEDIA_BIN_MAX = 200  # media bin entries per read
VIDEO_SCOPE_FOLDER = "videos"  # chat / project folder holding edit lists
VIDEO_JOBS_FOLDER = ".jobs"  # render job folders inside VIDEO_SCOPE_FOLDER
VIDEO_DEFAULT_ID = "main"
VIDEO_ID_MAX = 40
VIDEO_JOB_KEEP = 3  # finished job folders kept per scope
# Persisted render files in VIDEO_SCOPE_FOLDER (format with vid=, fmt=)
VIDEO_PREVIEW_NAME = "{vid}.preview.{fmt}"
VIDEO_PREVIEW_META_NAME = ".{vid}.preview.json"
# Render key = edit list hash + stat fingerprint of its sources (src/video/freshness.py)
VIDEO_RENDER_KEY_MAX_REFS = 200  # source refs fingerprinted per edit list
VIDEO_RENDER_KEY_DEPTH = 2  # Gallery visual specs followed this deep for their own refs
VIDEO_RENDER_KEY_REF_MAX_CHARS = 400  # longer strings are text, not refs
VIDEO_HELPER_PREFIX = "helper-"  # helper staging folders in VIDEO_JOBS_FOLDER
VIDEO_HELPER_MAX_AGE_SECONDS = 3600  # a helper folder older than this is left over (swept)
VIDEO_LOOK_STAGE_FOLDER = ".outis-look"  # workspace-root folder: a file outside the workspace staged for a look
VIDEO_ORPHAN_KILL_SECONDS = 15  # killing a render left running by an app restart / shutdown
VIDEO_SPEC_KIND = "video"  # gallery sidecar {"kind": "video", "edit_list": ...}
VIDEO_STATUS_KIND = "video_render"  # Running record kind
VIDEO_STATUS_LABELS = {"stage": "Preparing", "preview": "Rendering preview", "final": "Rendering"}
VIDEO_PING_AREA = "video"  # live area: an edit list or render changed
VIDEO_CARD_TRACKS, VIDEO_CARD_CLIPS = 8, 40  # chat card timeline sketch: tracks, clips per track
VIDEO_NO_SANDBOX = ("Video rendering runs ffmpeg in the sandbox container, and no sandbox container is set up "
                    "(OUTIS_SHELL_SSH_TARGET is empty). Set up the agent shell (README.md) "
                    "to render or probe videos; the edit list is saved either way.")
STATUS_KINDS = STATUS_KINDS + (VIDEO_STATUS_KIND,)

# --  video placement (units 2; src/video/placement.py) --
VIDEO_AUTHORING_SHORT_SIDE = 1080  # authoring frame = the preset's aspect with this short side (1920 x 1080)
VIDEO_CLIP_SCALE_RANGE = (0.01, 20.0)  # clip scale multiplier, absolute (negative mirrors)
VIDEO_TEXT_PLACE = {  # text clip style -> default x, y, anchor (authoring frame units)
    "title": ("centre", "28%", "centre"), "lower_third": ("6%", "76%", "top_left"),
    "caption": ("centre", "86%", "centre"),
}
VIDEO_TEXT_SIZE = {"title": 84, "lower_third": 46, "caption": 44}  # px of the authoring frame
VIDEO_TEXT_WRAP = {"title": 0.84, "caption": 0.8}  # default wrap width, share of the frame width
VIDEO_TITLE_TOP_MARGIN = 0.08  # a title at its default y keeps its top this far down (share of H)

# LaTeX in the sandbox: equation images for PDF / Word exports, the LaTeX export (.tex + theme files + PDF),
# export themes (src/documents/latex/).
LATEX_THEMES_DIR = os.path.join(get_app_root(), "resources", "latex")  # outis-*.cls, outis-base.sty
LATEX_THUMBS_DIR = os.path.join(STATIC_DIR, "img", "latex")  # first-page thumbnails (generated)
LATEX_THUMBS_URL = "/static/img/latex"
LATEX_CACHE_DIR = os.path.join(DATA_DIR, "cache", "latex")  # equation SVG / PNG by content hash
LATEX_JOBS_FOLDER = ".outis/latex-jobs"  # job folders under the default workspace root (sandbox sees them)
LATEX_KINDS = ("document", "report")  # export theme sets: documents, research reports
LATEX_THEME_IDS = ("classic", "modern", "academic", "tufte", "memo", "briefing")  # outis-<id>.cls
LATEX_VARIATION_IDS = ("neutral", "accent", "app", "print")
LATEX_DEFAULT_THEME = {"document": "classic", "report": "classic"}
LATEX_DEFAULT_VARIATION = "neutral"
LATEX_APP_ACCENT = "C24E2C"  # Real Beef accent darkened for paper (app colour variation default)
LATEX_APP_INK = "1C2A38"  # Real Beef background as ink on paper
LATEX_EQ_PT = 11  # equation size (Word body text size)
LATEX_EQ_PAD_PT = 1  # blank edge around each equation image
LATEX_EQ_PNG_ZOOM = 4.0  # equation PNG pixels per SVG px (print sharpness)
LATEX_EQ_MAX = 300  # equations typeset per export
LATEX_EQ_MAX_CHARS = 4000  # one equation's source
LATEX_EQ_TIMEOUT_SECONDS = 90  # one equation batch (latex + dvisvgm)
LATEX_DOC_TIMEOUT_SECONDS = 240  # one document compile (latexmk, all passes)
LATEX_CACHE_MAX_ENTRIES = 4000  # equation cache entries kept (oldest go first)
LATEX_JOB_KEEP_SECONDS = 600  # finished job folders older than this are removed
LATEX_EXPORT_MAX_IMAGES = 200  # images written into a LaTeX export
LATEX_THUMB_WIDTH = 220  # px, first-page thumbnails
LATEX_NO_SANDBOX = ("LaTeX runs in the sandbox container, and no sandbox container is set up "
                    "(OUTIS_SHELL_SSH_TARGET is empty). Without it, PDF / Word exports keep equations as source and "
                    "the LaTeX export holds the .tex files without a typeset PDF.")

STORYBOARD_SCOPE_FOLDER = "storyboards"  # chat / project folder holding board JSON files
STORYBOARD_HISTORY_FOLDER = ".history"  # earlier versions per board inside STORYBOARD_SCOPE_FOLDER
STORYBOARD_HISTORY_KEEP = 40  # versions kept per board
STORYBOARD_DEFAULT_ID = "main"
STORYBOARD_ID_MAX = 40
STORYBOARD_DEFAULT_SIZE = VISUAL_FRAME_DEFAULT  # panel px; blocks are px in this frame
STORYBOARD_SIDE_RANGE = (160, 3840)
STORYBOARD_MAX_PANELS = 60
STORYBOARD_MAX_BLOCKS = 200  # per panel
STORYBOARD_SEED_MAX_BLOCKS = 60  # blocks one seed makes per panel (the rest stay in the source)
STORYBOARD_MAX_BYTES = 1024 * 1024  # one board as JSON
STORYBOARD_SOURCE_MAX_BYTES = 256 * 1024  # a seeded panel's kept scene (larger: elements not kept)
STORYBOARD_LABEL_MAX = 120
STORYBOARD_TEXT_MAX = 600  # block description / text
STORYBOARD_NOTES_MAX = 2000  # panel notes
STORYBOARD_DEFAULT_SECONDS = 3.0  # panel duration
STORYBOARD_MAX_SECONDS = 600.0
STORYBOARD_BLOCK_KINDS = ("text", "image", "logo", "shape", "arrow", "line", "note", "group", "element",
                          "character")  # A cutout rig, posed (rig_pose.py)
STORYBOARD_EMPHASIS = ("low", "normal", "high")
STORYBOARD_SHAPES = ("rect", "ellipse")
STORYBOARD_ALIGN = ("left", "centre", "right")  # stored style.align of boards before the text rule (read once)
# A stored style.align becomes the text block's anchor (the words hung from the box top)
STORYBOARD_ALIGN_ANCHOR = {"left": "top_left", "centre": "top", "right": "top_right"}
STORYBOARD_LAYER_Z_SPAN = 1e7  # states scene: z per board layer (layer rank x span + depth in the layer)
STORYBOARD_ROTATE_MAX = 3600.0  # block rotate kept as given (720 = two turns), within +-10 turns
STORYBOARD_Z_OPS = ("front", "back", "forward", "backward")
STORYBOARD_PREVIEW_WIDTH = 640  # read preview image for vision models
STORYBOARD_PING_AREA = "storyboard"  # live area: a board changed
STORYBOARD_OPS_MAX = 200  # ops in one update call
STORYBOARD_CARD_PANELS = 12  # panel thumbnails on the chat card
STORYBOARD_CARD_BLOCKS = 40  # blocks drawn per thumbnail
STORYBOARD_PATH_POINTS = 64  # motion path points per block (thinned above this)
STORYBOARD_REF_FRAMES = 3  # reference clip frames a read gives vision models
STORYBOARD_SCRIPT_MAX_BYTES = 256 * 1024  # seed from a script (Manim / outis_anim)
STORYBOARD_LLM_SCRIPT_CHARS = 24000  # script text the utility model sees
STORYBOARD_LLM_MAX_TOKENS = 4000
STORYBOARD_LLM_TIMEOUT_SECONDS = 120
STORYBOARD_PREVIEW_FOLDER = ".previews"  # code-seeded boards: the draft-render script + its measured boxes
STORYBOARD_VISUAL_PREFIX = "v-"  # board id of one chat visual (Adjust): v-<first 8 of the image id>
# Storyboard on the shared placement convention (units 2; src/gallery/visuals/units.py)
STORYBOARD_ALIGN_V1 = {"start": "left", "middle": "centre", "end": "right"}  # units-1 boards (converter)
STORYBOARD_PREVIEW_SUPERSAMPLE = 2  # read preview drawn at this x STORYBOARD_PREVIEW_WIDTH, then shrunk

# Cutout faces, lip sync, IK, physics touches (src/gallery/visuals/rig_face.py, lipsync.py, ik.py, physics.py,
# motion_fx.py)
CUTOUT_RIG_EXAMPLES = 12  # rig names an empty-characters error shows (list_rigs has all)
CUTOUT_FACE_SIZE = 80.0  # face width px when a face element gives no size
CUTOUT_BLINK_EVERY = (2.4, 5.6)  # seconds between blinks (seeded pick in this range)
CUTOUT_SWAP_BLINK_EVERY = (2.2, 5.2)  # eye-swap rigs (no face config): seconds between blinks
CUTOUT_BLINK_SECONDS = 0.16  # one blink, closed and open again
CUTOUT_EAR_LAG_GAIN = 0.6
CUTOUT_EAR_LAG_SECONDS = 0.1
# Head gestures (nod) move the head's farthest point at least TRAVEL of its height (turns scaled up to
# MAX_GAIN); a one-shot gesture gets at least GESTURE_MIN_SECONDS per swing (dip)
CUTOUT_HEAD_GESTURE_TRAVEL = 0.12
CUTOUT_HEAD_GESTURE_MAX_GAIN = 2.0
CUTOUT_GESTURE_MIN_SECONDS = 0.25
CUTOUT_AIM_CLIPS = ("reach", "point", "give")
CUTOUT_AIM_IN = 0.45
CUTOUT_AIM_BEND_MAX_DEG = 35.0
CUTOUT_AIM_CROUCH_MAX = 0.3
CUTOUT_LUNGE_TOUCH_SECONDS = 0.08  # a lunge with gap "touch" meets its target at least this long
CUTOUT_LUNGE_PRESS_SHARE = 0.12  # ... pressing into it at most this share of the smaller one's height
CUTOUT_AIM_LEAN_MAX_DEG = 75.0  # a reach stopping short of a lower target pitches the whole trunk forward at most this
CUTOUT_AIM_LEAN_STEPS = 8  # ... tried in this many steps, then halved half as often
CUTOUT_AIM_LEAN_OK_PX = 1.0  # ... until the end lands this near
CUTOUT_AIM_LEAN_LOW = 0.03  # ... belly and head at most this share of the height under the ground line
CUTOUT_AIM_SHIFT_MAX = 0.15  # ... and the body's weight moves over the standing feet at most this share of the height
CUTOUT_AIM_SHIFT_SLIP_PX = 0.25  # ... a leg already short of its spot gets at most this much shorter
CUTOUT_AIM_SNOUT_PAST = 2.0  # a head this many front leg reaches ahead of the shoulder hides what the paw touches
CUTOUT_AIM_STAND_NEAR = 0.04  # share of the height: a foot this near the ground stands, once the body has stopped
CUTOUT_AIM_TRUNK_MAX_DEG = 70.0  # an elephant's trunk part bends at most this from its clip's pose
CUTOUT_AIM_KNEEL_MAX = 0.5  # A reach to the ground ({"ground": true}) may lower the hips this x height, a knee down to the ground
CUTOUT_AIM_TORSO = ("hips", "spine", "chest")  # Torso parts (an embrace stands with these touching)
CUTOUT_THROW_AHEAD_MAX = 6.0  # Release {"to": {"ahead": n}}: lands at most n x the thrower's height ahead
CUTOUT_AIM_LOOK_SHARE = 0.6
CUTOUT_AIM_LOOK_MAX_DEG = 30.0
CUTOUT_AIM_GAP_SHARE = 0.8
CUTOUT_AIM_HANDOFF_SHARE = 0.65  # a hand-off: shoulders this share of both reaches apart (no bow needed)
CUTOUT_AIM_HANDOFF_CLEAR = 0.08  # And their heads this share of the shorter height apart
CUTOUT_AIM_HANDOFF_REACH = 0.95  # ... while both hands still meet (arms at most this share out)
CUTOUT_AIM_CCD_PASSES = 12  # Was 4 (stopped short from a clip's pose); ends early once there
CUTOUT_AIM_MISS_PX = 4.0  # a reach ending further than this (rig px x scale) from its target: not met
CUTOUT_WALK_HIGH_SHARE = 0.25  # a walk to a part this far (of the walker) above its ground: a note that it stays down
CUTOUT_HIDE_PAD = 0.05  # a body hidden behind a thing stands this far (of its width) inside the edge
CUTOUT_LOOK_OUT_PAD = 0.1  # ... and looks out with its face this far (of its width) past the edge
CUTOUT_HIDE_ROWS = (0.2, 0.8)  # ... the edge between these shares of its height (a worktop hangs over, corners are round)
CUTOUT_AIM_LOW_SHARE = 0.7  # A miss mostly downward (target below the tip): raise it, not stand nearer
CUTOUT_AIM_STAND_STEPS = 8  # Gap "reach": bisection steps to where the solver lands the reach
CUTOUT_AIM_STAND_MARGIN = 0.5  # A walk to reach stands where the rest-pose reach lands within this share of the miss limit
CUTOUT_AIM_STAND_BACK = 1.5
CUTOUT_AIM_TIP_PASSES = 3  # Wrist moved by the hand tip's miss this many times (hands off the forearm line)
CUTOUT_AIM_INSET = 0.15  # no point given: the part outline point nearest the reacher, this share in from it
CUTOUT_AIM_FOOT_SLIP_PX = 1.5  # a crouch deeper than the legs fold to (feet would slide) stops here
CUTOUT_AIM_KNEE_SHIN = 0.5  # nor so deep a knee comes within half a shin of its ankle's height (no kneel)
CUTOUT_AIM_MEET_DROP = 0.45  # a give + take meet this share of the shorter reach below the shoulders (= meet low)
CUTOUT_AIM_CYCLES = {
    "still": {"path": "none"},
    "stroke": {"path": "outline", "mode": "sweep", "span": 0.55, "lift": 0.05, "period": 1.0},
    "pat": {"path": "tap", "lift": 0.08, "period": 0.45},
    "scratch": {"path": "outline", "mode": "rock", "span": 0.14, "period": 0.24},
    "rub": {"path": "circle", "size": 0.05, "period": 0.5},
    "tap": {"path": "tap", "lift": 0.05, "period": 0.3},
    "shake": {"path": "line", "axis": "y", "size": 0.07, "period": 0.36},
    "nuzzle": {"path": "tap", "lift": 0.12, "period": 0.7},
    "peck": {"path": "tap", "lift": 0.16, "period": 0.32},
    "wave": {"path": "line", "axis": "x", "size": 0.12, "period": 0.5},
}
CUTOUT_AIM_CYCLE_PATHS = ("none", "outline", "tap", "circle", "line")
CUTOUT_AIM_CYCLE_NUMBERS = {"span": (0.0, 2.0), "lift": (0.0, 1.0), "size": (0.0, 1.0), "period": (0.1, 10.0),
                            "swing": (0.0, 180.0)}
CUTOUT_FACE_POINTS = ("brow", "ear")  # a clip's hand ``to``: spots on any head, reached by the hand itself
CUTOUT_FACE_EAR_BACK = 0.33  # no ear part: this share of the head's width from its back
CUTOUT_FACE_BROW_UP = 0.06  # the brow this share of the head's height over the eye
CUTOUT_FACE_SHRUG_MAX = 0.1  # an arm too short for them: the shoulder moves at most this share of the height
CUTOUT_TIP_SWING_DEG = 60.0  # a tap with a held thing's tip turns it back this far at the top
CUTOUT_TIP_BACK_SHARE = 0.65  # ... raised over this share of the period, down in the rest
CUTOUT_TIP_ANGLE_MAX = 80.0  # a tool in line with the arm: at most this steep
CUTOUT_AIM_RAISES = ("up", "front", "back")  # reach to {"raise": up | back}: the rig's own raised arm (aim.raise_rel)
CUTOUT_AIM_RAISE_REACH = 0.995  # ... the arm this share of its reach (straight: a bent elbow swings over the face)
CUTOUT_AIM_RAISE_STEP_DEG = 5.0  # ... angles tried outward from straight up in these steps
CUTOUT_AIM_RAISE_CLEAR = 0.5  # ... its palm at least this x the hand's size off the head's outline (reads)
CUTOUT_AIM_RAISE_BACK_DEG = 40.0  # ... back: from this far behind straight up (a throw's wind-up)
CUTOUT_AIM_MEET_CLEAR = 1.5  # Meeting palms this x the hand size off both heads (both hands beside the faces)
CUTOUT_AIM_CYCLE_MIN_TRAVEL = 0.2  # a contact cycle's end travels at least this share of the actor's head height
CUTOUT_AIM_CYCLE_MAX_GAIN = 4.0  # ... engine-default amplitudes lifted at most this x to get there
CUTOUT_AIM_CYCLE_REACH_MAX = 0.4  # ... or to this share of the limb's reach where that is more (a short arm)
CUTOUT_AIM_CYCLE_SLACK = 0.8  # measured travel under this x the minimum = not met (the body could not follow)
CUTOUT_AIM_LIFTED_SHARE = 0.05  # a tap frame lifted past this share of its lift is not a contact frame
CUTOUT_AIM_CYCLE_HEAD_SHARE = 0.25  # no head drawn: its height taken as this share of the body's
CUTOUT_AIM_PACES = {"slow": 1.5, "normal": 1.0, "fast": 0.65}
CUTOUT_AIM_REPEATS_MAX = 40
CUTOUT_AIM_SWEEP_SHARE = 0.7  # a sweep cycle: this share along the surface, the rest lifted back
CUTOUT_AIM_PATH_POINTS = 64  # a part's outline resampled to this many points for a cycle along it
# where two hands reaching for each other meet: share of the shorter reach below (+) / above (-) the shoulders
CUTOUT_AIM_MEETS = {"low": 0.45, "chest": 0.15, "high": None, "embrace": None}
CUTOUT_AIM_MEET_IN_REACH = 0.9  # A meet point past either limb's reach comes in to this share
# of it from that shoulder (a dog's paw and a person's hand meet where the paw reaches)
CUTOUT_AIM_MEET_HIGH_REACH = 0.95  # high: hands up at the head tops, or this share of the shorter reach up
# verbs = data over the action primitives (src/gallery/visuals/verbs.py)
VERBS_FILE = os.path.join(get_app_root(), "resources", "actions", "verbs.json")  # the one verb table
VERB_BODIES = ("biped", "quadruped", "bird", "fish", "snake", "hand")  # body plans a verb lists steps for
VERB_BODY_LABELS = {"biped": "biped (free hands)", "quadruped": "quadruped", "bird": "bird", "fish": "fish",
                    "snake": "snake", "hand": "hand glyph (hands only)"}
VERB_HAND_SUBGROUP = "hand"  # an item whose catalogue subgroup starts so is a hand glyph (waving_hand, thumbs_up)
VERB_NEEDS = ("none", "target", "partner", "prop")  # what the call names: to a character / a partner who acts / what
VERB_PARAMS = {"repeats": None, "pace": None, "hand": None, "height": None, "times": None}  # call-tunable step values
VERB_CALL_KEYS = ("who", "do", "to", "what", "start", "wait", "length", "say", "expression", "facing", "speed",
                  "caption")  # a verb beat takes these + its params
VERB_STRIP_FRAMES = 6  # review strip: stills per body plan row
VERB_STRIP_TILE_PX = (180, 320)  # ... each still this tall (one crop per row: the cast, or the acting bodies), up to
VERB_STRIP_ACTOR_PX = 100  # ... the second where the actor would be under this
VERB_STRIP_WIDTH = 1800  # px: a row's stills wrap past this width
VERB_STRIP_ACTOR_MIN = 0.5  # an actor under this share of the cast's height: cropped to the acting bodies ...
VERB_STRIP_ACTOR_PAD = 0.35  # ... with this share of their height free round them
VERB_STRIP_PARTNER_MAX = 4.0  # ... an acting partner over this many times the actor's size is cut too
VERB_STRIP_DRAFT_PX = 8.0  # stage px: the draft that finds drops and bubbles past the rigs is this coarse (ink too)
VERB_CHECK_CORES = 0.5  # asset_tool.py verbs / verb-save: rows and packs checked at once, share of the cores (--jobs)
VERB_CHECK_WORKERS_MAX = 16
VERB_CAST = (("short-legged", "legs", -1), ("long-bodied", "trunk", 1), ("long-tailed", "tail", 1),
             ("big-headed", "head", 1), ("very small", "cm", -1))  # verbs --cast: the library's extreme per body plan
VERB_CAST_APART = 1.2  # ... that far off the kind's median, else the trait is left out
VERB_CAST_MIN_CM = 5.0  # ... very small: not under this (nothing real-size is in its reach)
VERB_OVERLAP_SHARE = 0.6  # Two bodies drawn over each other past this share of the smaller
# one (two hand glyphs stacked) = a verb check line
VERB_HIDDEN_MAX = 0.05  # a step's hide.hidden: at most this share of the body still shows past the thing
VERB_SHOWN_MIN = 0.1  # ... hide.shown: at least this share shows
VERB_STRIP_PAD = 0.05  # strip stage: room round the cast (share of its longer side; line width, shadow)
VERB_STRIP_MAX_SIDE = 1920  # px: longest side of one strip still
VERB_GRIP_SLACK = 1.5  # a held thing's outline may sit this x CUTOUT_AIM_MISS_PX off the grip point (outline ink)
VERB_DEMO_ACTORS = {"biped": "person", "quadruped": "dog", "bird": "bird", "fish": "fish", "snake": "snake",
                    "hand": "waving_hand"}  # review cast: the actor per body plan (asset_tool.py verbs --item: another)
VERB_DEMO_AT = (200, 430, 330)  # review stage x: actor, target / partner, prop (640 x 360); the last two further
# off where the actor could not reach out in front of itself
VERB_DEMO_FPS = 12
VERB_DEMO_STAGE = (640, 360)
VERB_DEMO_RUN_UP = 3.0  # a verb that rushes at its target / fetches: this many body lengths free before it
VERB_EYES_COVERED = 0.2  # a limb over at least this share of a drawn eye covers it ...
VERB_EYES_COVERED_TIME = 0.5  # ... for more than this share of the verb = a fact line (covers_eyes: meant)
VERB_THING_KINDS = ("object", "plant", "vehicle")  # rig kinds that are things, not bodies
VERB_ARRIVE_REACH = 0.98  # a clip's placed hand / foot is meant to be there from this much ``reach`` on
VERB_ARRIVE_MISS = 0.15  # ... it may sit this share of the height off (0.14: at the ear for the brow; 0.16: at the chest)
VERB_LIMB_SHOWN_MIN = 0.15  # a placed hand / aimed wing shows at least this much past its own body
VERB_WING_TURN_MIN = 20.0  # an aimed wing counts where the clip turns it at least this far (deg)
VERB_WING_SAMPLES = 12
VERB_WING_OFF_DEG = 30.0  # ... may point this far off (17: reads as aimed; 78 and more: at the tail for ahead)
VERB_PART_INSIDE_SHARE = 0.9  # a part this much within the thing's other parts lies inside it
VERB_PART_EDGE_SHARE = 0.25  # ... a touch nearer its rim than this share of its half width sits on the rim
VERB_HEIGHT_GAP = 0.15  # a verb at a part, without a reach: the mouth this share of the other's height off it at most
VERB_HEADS_SHARE = 0.25  # two heads may share this much of the smaller one (0.23: cheek to cheek; 0.38: in the face) ...
VERB_AIR_MISS_SHARE = 0.15  # a hand held out to a point in the open air (no thing there): off by this share of the reach
VERB_FEET_MIN_PX = 1.5  # a planted paw's slide under this is not seen (a body of a few px)
VERB_HEADS_TIME = 0.2  # ... for up to this share of the verb (a jump past a head is shorter)
VERB_TOOL_ALONG = 0.5  # a tool meets its target past this share of the way from the hand to its far end
VERB_TURN_READS_DEG = 15.0  # a held or used thing's turn worth a still of its own
VERB_ROW_STYLES = ("rounded", "professional", "simple")  # verb-save: the biped review actor in each of these
VERB_GUIDE_PAGE = "Making actions"  # Manual/Agent/Guides/<page>.md: the verb builder prompt (## Prompt block)
CUTOUT_AIM_USES = ("hand", "paw", "foot", "mouth")  # Reach with: what touches
CUTOUT_AIM_FRONT_SHARE = (0.25, 0.85)  # a thing this tall (of the walker) is worked on from in front ("above" it); else beside it
CUTOUT_AIM_FEET_ROWS = 0.12  # ... except the lowest share of the shorter height: feet pass beside each other
CUTOUT_AIM_ROW_PX = 4.0  # gap "reach": outlines touch row by row in bands this tall (heads pass over / under)
CUTOUT_THROW_APEX_SHARE = 0.35  # a throw with no height: its arc rises this share of the way across
CUTOUT_THROW_MIN_AIR = 0.25  # seconds a throw / drop is in the air at least
CUTOUT_BLINK_QUIET_CLIPS = ("nod", "jump_body", "reach", "point", "give")
CUTOUT_BLINK_LINE_QUIET = 0.3
CUTOUT_BLINK_MOVE = 1.5
CUTOUT_BLINK_HALF_MIN_PX = 5.0
CUTOUT_LIPSYNC_CHARS_PER_SECOND = 14.0  # speaking rate when no audio length is known
CUTOUT_LIPSYNC_CJK_PER_SECOND = 5.0  # CJK characters (about a syllable each) spoken a second
CUTOUT_LIPSYNC_MIN_VISEME = 0.05  # shortest mouth shape held (s); shorter ones merge
CUTOUT_LIPSYNC_GAP_REST = 0.12  # silence between words longer than this closes the mouth
CUTOUT_LIPSYNC_ENVELOPE_STEP = 0.02  # loudness window (s) for audio without word times
CUTOUT_LIPSYNC_SILENCE = 0.06  # loudness (0-1 of the peak) below which a window is silent
CUTOUT_LIPSYNC_MAX_SECONDS = 600.0  # audio analysed per line
CUTOUT_GRAVITY = 2600.0  # px/s^2 at 450 px scene height (scaled with the scene)
# Rise x the jumper's height; small is small (was 0.6 / jump 1.0 / leap 2.2)
CUTOUT_JUMP_HEIGHTS = {"hop": 0.15, "small": 0.3, "jump": 0.5, "big": 0.8, "leap": 1.2}
# A standing jump's pose scales with its size = rise / (POSE_RISE x height), clamped to POSE_SIZE; per group
# (arm chain, rest of the body) the gain is the size within (floor, cap): a hop still crouches, a leap never
# swings the arms over the head
CUTOUT_JUMP_POSE_RISE = 0.5
CUTOUT_JUMP_POSE_SIZE = (0.25, 1.6)
CUTOUT_JUMP_POSE_GAIN = {"arm": (0.35, 1.15), "body": (0.5, 1.3)}
CUTOUT_JUMP_FRAME_MARGIN = 0.04
CUTOUT_SQUASH = 0.22  # landing squash (fraction of height)
CUTOUT_STRETCH = 0.14  # stretch in flight
CUTOUT_DUST_PUFFS = 7  # puffs per landing
CUTOUT_DUST_SECONDS = 0.55
CUTOUT_DUST_COLOUR = "#c8bba6"  # dust puffs (any scene colour; dust: {colour})
CUTOUT_DUST_SIZE = 0.16
CUTOUT_DUST_REF_DROP = 0.5
CUTOUT_DUST_MIN_PX = 4.0
CUTOUT_DUST_MAX_SHARE = 0.27
CUTOUT_DUST_SHRINK = 0.4
CUTOUT_DUST_SHRINK_TO = 0.35
CUTOUT_DUST_BLUR = 0.22
CUTOUT_DUST_LIGHTEN = 0.4
CUTOUT_SETTLE_SECONDS = 0.45  # overshoot / settle spring length
CUTOUT_BOUNCE_DECAY = 0.5  # each bounce this fraction of the last height
CUTOUT_IK_ITERATIONS = 24  # FABRIK passes per solve
CUTOUT_IK_TOLERANCE = 0.25  # px
CUTOUT_PLANT_BLEND = 0.08  # s to blend foot planting in / out
CUTOUT_FX_MAX_SAMPLES = 1800  # keys one physics / IK track may add

# auto-rig, motion from video, camera and staging, sound sync, style passes (src/gallery/visuals/autorig.py,
# mocap.py, staging.py, soundsync.py; src/gallery/sfx.py)
CAMERA_FRAMINGS = {"wide": 0.25, "full": 0.5, "medium": 0.65, "close": 2.6, "extreme_close": 5.0}  # subject / frame height
CAMERA_FRAMING_AIM = {"wide": 0.5, "full": 0.5, "medium": 0.5, "close": 0.18, "extreme_close": 0.12}  # aim down the subject
CAMERA_FRAMING_WIDTH = {"wide": 0.4, "full": 0.75, "medium": 0.8}
CAMERA_FRAMING_LONG = {"full": 0.6, "medium": 0.45}
CAMERA_PAIR_MAX_ZOOM = 1.6
CAMERA_PAIR_HEIGHT_FILL = 0.42
CAMERA_OFF_FRAME_SECONDS = 0.5
CAMERA_ZOOM_CUT_SHARE = 0.95
CAMERA_TWO_ZOOM_OUT_RATE = 0.9
CAMERA_TWO_ZOOM_IN_SECONDS = 0.9  # ... and back in with this time constant ...
CAMERA_TWO_ZOOM_HYSTERESIS = 0.08  # ... only when the wanted zoom is this much closer (no breathing)
CAMERA_TWO_ZOOM_AHEAD_SECONDS = 0.6  # ... and starts zooming out this long before the pair needs the room
CAMERA_HEAD_SHARE = {"close": 0.34, "extreme_close": 0.7}
CAMERA_HEAD_AIM = 0.42
CAMERA_HEAD_PARTS = ("head", "ear_l", "ear_r", "hair", "jaw")  # rig part ids framed as "the head" ("head" first)
CAMERA_OTS_FILL = 1.5  # over_the_shoulder: the other's height / frame height
CAMERA_SHOTS = ("wide", "full", "medium", "close", "extreme_close", "over_the_shoulder", "two_shot")
CAMERA_ZOOM_RANGE = (0.1, 12.0)
CAMERA_LAG_MAX = 3.0  # s: follow-cam smoothing time constant
CAMERA_LEAD_MAX = 2.0  # s: look ahead along the target's motion
CAMERA_LEAD_ROOM_DEFAULT = 0.12  # share of the frame width ahead of a followed subject (lead_room unset)
CAMERA_LEAD_ROOM_MAX = 0.4  # lead_room px held to this share of the width
CAMERA_KEYS_MAX = 120
CAMERA_KEY_LENGTH_SECONDS = 1.5
CAMERA_START_TOL_PX = 0.5
CAMERA_START_TOL_ZOOM = 0.001
CAMERA_CAST_FRAMINGS = ("wide", "full")
CAMERA_KEY_LENGTH_MAX = 60.0
CAMERA_JUMP_BREATHE_SECONDS = 0.3
CAMERA_JUMP_BREATHE_MIN = 0.55  # ... to at most this x its zoom (a framing's own zoom only); the rest: the camera rises
CAMERA_JUMP_RISE_SMOOTH_SECONDS = 0.08
CAMERA_HELD_NOTE_SHARE = 0.02
CAMERA_REPORT_KEYS = 8  # report text lists at most this many camera keys
CAMERA_DEPTH_RANGE = (-0.8, 50.0)  # element depth: <0 nearer (moves faster), >0 further (slower)
# Named layers (scene elements, storyboard blocks). Built-ins usable without declaring them; a declared
# ``layers`` list sets the order (undeclared: background at the back, the rest by built-in order).
LAYER_NAMES = ("background", "midground", "foreground", "top")
LAYER_DEFAULT = "midground"  # where an element / block without ``layer`` goes
LAYER_MAX = 24  # declared layers per scene / board
LAYER_NAME_MAX = 40
CAMERA_LETTERBOX_DEFAULT = 2.39  # cinema ratio when letterbox: true
CAMERA_SAFE_ACTION = 0.05  # action-safe margin (share of each side)
CAMERA_SAFE_TITLE = 0.1  # title-safe margin
SOUND_ANALYSIS_CACHE_DIR = os.path.join(DATA_DIR, "cache", "sound-analysis")  # beats per audio file hash (rebuilt)
SOUND_ANALYSIS_MAX_BYTES = 200 * 1024 * 1024
SOUND_ANALYSIS_MAX_SECONDS = 20 * 60
SOUND_DECODE_TIMEOUT_SECONDS = 180
FFMPEG_SAFE_INPUT_FORMATS = "wav,mp3,ogg,flac,aac,mov,matroska,avi,mpegts,gif,flv,asf"
SOUND_MARKERS_MAX = 4000  # markers stored on one timeline
SOUND_SNAP_WITHIN = 0.15  # s: default snap window
SFX_BUNDLED_DIR = os.path.join(get_app_root(), "resources", "sfx")  # CC0 set (scripts/dev/sfx_bundle.py)
VAULT_SOUNDS_FOLDER = "Templates/Sounds"  # the user's own sound effects (moves with wiki backups)
SFX_UPLOAD_MAX_BYTES = 20 * 1024 * 1024
SFX_EXTENSIONS = (".wav", ".mp3", ".ogg", ".oga", ".flac", ".m4a", ".opus", ".aac", ".webm")
SFX_NAME_MAX = 40
AUTORIG_MAX_SIDE = 1024  # picture side the parts are cut at
AUTORIG_JOINT_OVERLAP = 0.6  # x joint radius each child part also keeps (no gaps when it turns)
AUTORIG_LIMB_JOINT_OVERLAP = 1.05  # X limb half-width a forearm / shin keeps round its joint (round elbows / knees)
AUTORIG_KINDS = ("biped", "quadruped", "bird", "plant", "object")
# side-view biped arms from limb blobs (colour unlike the torso's, sum |dRGB| over this), blobs this elongated
# (long / short axis) count as limbs; pixels coloured like the torso stay on the torso
AUTORIG_COLOUR_SPLIT = 70
AUTORIG_LIMB_ELONGATION = 2.0
AUTORIG_SPINE_SHARE = 0.38
AUTORIG_FAR_ARM_MIN_SHARE = 0.4
AUTORIG_SEAM_GROW = 2
AUTORIG_ELBOW_BEND = 10.0
AUTORIG_VISION_TIMEOUT_SECONDS = 90
AUTORIG_VISION_MAX_TOKENS = 1800
MOCAP_MAX_FRAMES = 1800  # frames read from a reference clip
MOCAP_DEFAULT_FPS = 24
MOCAP_MIN_SCORE = 0.25  # keypoint confidence below this is filled in from neighbours
MOCAP_TIMEOUT_SECONDS = 900
MOCAP_CYCLE_MIN_STRENGTH = 0.3
MOCAP_CROSS_MIN_DEGREES = 8.0
MOCAP_STILL_DEGREES = 1.5
MOCAP_STILL_TRIM_MIN_SECONDS = 0.3  # ... when that still run is at least this long
MOCAP_STILL_SHARE = 0.2
MOCAP_STILL_NOISE_TIMES = 1.5
MOCAP_STILL_SMOOTH = 7
MOCAP_STILL_WINDOW_SECONDS = 0.3
MOCAP_STILL_KEEP_SECONDS = 0.1

# Cutout L1 vocabulary (src/gallery/visuals/cutout.py): place words (x as a share of the width), speed / size
# multipliers, timing words (s), gaps (x the mover's body length), scenery, starts, motion params
CUTOUT_PLACES = {k: v for k, v in VISUAL_POSITION_WORDS_X.items() if k != "middle"}
CUTOUT_OFFSCREEN = ("offscreen_left", "offscreen_right")
CUTOUT_SPEEDS = {"very_slow": 0.5, "slow": 0.72, "normal": 1.0, "fast": 1.35, "very_fast": 1.75}
CUTOUT_GAIT_PACE = {"walk": (0.12, 0.2), "hop": (0.12, 0.24), "run": (0.2, 0.3), "gallop": (0.22, 0.34)}
CUTOUT_GAIT_CADENCE = (0.7, 4.0)
CUTOUT_STATE_BEAT_SECONDS = 0.4  # an idle beat that only sets facing / expression: its default length (a turn fits in it)
CUTOUT_TIMINGS = {"instant": 0.15, "short": 0.5, "medium": 1.0, "long": 2.0, "very_long": 3.5}
CUTOUT_GAPS = {"touch": 0.0, "close": 0.3, "near": 0.8, "far": 1.8}  # x the mover's body length
CUTOUT_SIZES = VISUAL_SCALE_WORDS  # character scale words
# "medium" = the cast's biggest rig fills this share of the frame (height, width; the tighter wins), the rest
# keep their size against it; scale kept within (min, max) x frame-height / 720
CUTOUT_FRAME_FILL = (0.30, 0.30)
CUTOUT_FRAME_FILL_CLAMP = (0.6, 3.0)  # U23h: 3.0 (was 2.0): library assets are drawn ~100-180 px tall, the old rigs ~200
CUTOUT_SAY_TAIL_SECONDS = 0.2  # A beat with say lasts the line's estimate + this
CUTOUT_CHASE_LEAD_SECONDS = 0.6  # L1 lead-in (look / crouch) before a chase, unless length
CUTOUT_SAFE_MARGIN = 0.05  # Share of the frame kept clear at the edges
CUTOUT_JUMP_HEADROOM = 0.5  # a jumper's rise (x its height) kept inside the frame
CUTOUT_JUMP_MIN_FIT = 0.85
CUTOUT_JUMP_CROUCH_SECONDS = 0.3  # anticipation crouch before a gravity jump take-off (biped / quadruped)
CUTOUT_WAVE_SECONDS = 1.3
CUTOUT_TALK_CYCLE_MIN_SECONDS = 3.0  # A line's gesture cycle (5 s) fits the line, at least this
CUTOUT_TALK_PHASES = (0.9, 0.34, 0.72)
# Behaviour that matches what people mean (cutout.py, face_rig.py, staging.py)
CUTOUT_TURN_SECONDS = 0.3  # a standing facing change: squash turn this long (mirrors at the thinnest point)
CUTOUT_TURN_MIN_SCALE = 0.55  # ... narrowest width share during the turn (a side view stays a body)
CUTOUT_TURN_DIP = 0.05  # ... height share it settles by at the middle (weight in the turn)
CUTOUT_CAPTION_BASE_SECONDS = 1.0  # a caption stays fully shown at least this ...
CUTOUT_CAPTION_PER_CHAR_SECONDS = 0.05  # ... plus this per character (reading speed)
CUTOUT_CAPTION_FADE_SECONDS = 0.12  # caption fade in / out
CUTOUT_BUBBLE_SIZE = 0.16  # captions "bubble": text height x the speaker's height
CUTOUT_BUBBLE_MIN_SHARE = 0.35  # a bubble with no room above the head shrinks its text to this share at most
CUTOUT_BUBBLE_GAP = 0.35
CUTOUT_CAPTION_CLEAR_SHARE = 0.05
# How a say line shows: top-level captions (every line), beat caption (one line)
CUTOUT_CAPTION_STYLES = ("bubble", "subtitle")  # first = default
CUTOUT_NARRATION_ID = "narration"  # a say beat with no who: report / SVG tag name
CUTOUT_BUBBLE_EDGE_SHARE = 0.5  # speaker off screen this share of its line: edge bubble with its name
CUTOUT_SPEED_STRIDE_MAX = 1.4  # speed above 1 lengthens the stride up to this x first, then quickens the steps
CUTOUT_STRIDE_HARD_MAX = 2.0  # stride x the most a fast gait stretches to keep its cycle sampled
CUTOUT_STRIDE_MIN_SHARE = 0.05
CUTOUT_CYCLE_MIN_SAMPLES = 8  # a gait cycle gets at least this many frames at the output fps (else note)
CUTOUT_SWING_MIN_SAMPLES = 3  # frames per swing of a one-shot (nod): a shorter beat plays it slower
CUTOUT_FIT_RANGE = (0.33, 3.0)  # fit: beat timings scale by at most this (slower, faster)
CUTOUT_FRAMED_WORLD = 0.2  # a camera closer than wide: scenery runs this x the width past each side (same plant count)
CUTOUT_DURATION_SLACK = 0.05  # s: a clip running past the call's duration by more: note
CUTOUT_DURATION_RUN_ON_SECONDS = 3.0  # s: beats needing at most this much past a duration lengthen the clip (noted); more are cut
CUTOUT_END_WAIT_NOTE_SECONDS = 2.0
CUTOUT_FRAME_FILL_SOLO = 0.45  # One talking character (face / say): medium fill, large ~0.58
CUTOUT_FRAME_FILL_TALK = 0.56  # Any say beat, no size given: height fill (medium-close)
CUTOUT_FRAME_FILL_CAST = 0.38
CUTOUT_PLAIN_GROUND = 0.8  # scenery plain: ground line
CUTOUT_FRAME_FILL_AUTO = 0.5  # Auto framing: no camera and an unsized actor: the biggest fills this height share
CUTOUT_FRAME_FILL_PORTRAIT = 0.4
CUTOUT_PLAIN_GROUND_PORTRAIT = 0.74
CUTOUT_SKY_ITEMS = ("cloud", "cloud_with_rain", "sun", "moon", "star")
CUTOUT_SKY_GROUND = 0.42
CUTOUT_TINY_NOTE_SHARE = 0.04
CUTOUT_PLAIN_POOL_LIGHT = 0.12
CUTOUT_PLAIN_POOL_GRAIN = 0.035
CUTOUT_PLAIN_VIGNETTE = 0.22
CUTOUT_PLAIN_FLOOR_TINT = 0.07
CUTOUT_PLAIN_FLOOR_SPOT = 0.10
CUTOUT_PLAIN_BOARDS = 0.05
CUTOUT_PLAIN_BOARD_SPACING = 0.1
CUTOUT_TRACK_MIN_OFFSET = 0.12
CUTOUT_TRACK_MIN_TRAVEL = 0.15  # ... having travelled at least this share that way: the camera pans with it
CUTOUT_TRACK_SMOOTH_SECONDS = 1.0
CUTOUT_WALK_ON_HURRY_MAX = 1.4
CUTOUT_WALK_ON_HURRY_SLACK = 0.5
CUTOUT_REST_LIVELY_SECONDS = 1.0
CUTOUT_REST_LIVELY_AMP = 2.2
CUTOUT_REST_LOOK_SECONDS = 4.5  # ... and gaps this long look round once in the middle
MOCAP_MIN_ARM_SWING = 8.0  # deg: a walk-like video clip whose arms swing less gets the library walk's arm swing
CUTOUT_ROOT_KEY_DOWN_MAX = 0.35
CUTOUT_ROOT_KEY_UP_MAX = 1.5  # ... and highest rise; x past this gets a note (a slide may travel)
CUTOUT_FLEE_REACTION_SECONDS = 0.25  # beat flee: the chased one sets off this long after the chaser
CUTOUT_END_HOLD_SECONDS = 0.6
CUTOUT_HOLD_MAX_SECONDS = 30.0  # top-level end_hold (seconds after the beats)
CUTOUT_POUNCE_STALK_SECONDS = 0.45
CUTOUT_FOLLOW_WORLD = 0.6
CUTOUT_TOUCH_PAD = 0.03
CUTOUT_CAPTION_SIZE = 0.045
CUTOUT_EMPHASIS_SCALE = 0.12
CUTOUT_WAIT_NOTE_SECONDS = 0.8
CUTOUT_LAND_SETTLE_SECONDS = 0.45
STORYBOARD_READ_SECONDS_PER_WORD = 0.25
STORYBOARD_READ_MIN_SECONDS = 1.0  # ... and at least this long (the board's animation lengthens its panel)
CUTOUT_FLEE_SPEED_MIN = 0.7  # x its motion's normal pace
CUTOUT_FLEE_SPEED_MAX = 2.4
CUTOUT_REACTIONS = ("flinch", "flee", "none")  # Beat react (a pounce's target)
CUTOUT_REACT_FLEE_SPEED = 1.5
VISUAL_SPLIT_SAM_PROMPTS = 10  # split_image on one blob: mask-model point prompts (one encode each)
CUTOUT_STARTS = ("with_previous",)  # no start = after the step above (list = story); a number = seconds
CUTOUT_FACINGS = ("auto", "left", "right", "turn")
CUTOUT_CURVES = {"steady": "linear", "ease_in": "in", "ease_out": "out", "ease_in_out": "in_out",
                 "linear": "linear", "in": "in", "out": "out", "in_out": "in_out"}
CUTOUT_SCENERY = ("meadow", "park", "forest", "night", "plain", "studio", "none")
# Scenery layer depths (camera parallax + depth_of_field focus by id); characters, the ground and back plants
# stay at 0 (the camera plane)
CUTOUT_SCENERY_DEPTHS = {"sky": 9.0, "sun": 9.0, "clouds": 6.0, "hills": 3.0, "front": -0.15,
                         "backdrop": 1.5}  # Backdrop items in the cast (mountain, cityscape)
# Cutout scenery pieces a scenery "layer" map can put on named layers (ids for above / below), back to front,
# with their default layer: the drawn backdrop (sky, sun, clouds, hills, ground), then the plants
CUTOUT_SCENERY_PIECES = {"backdrop": "background", "trees": "background", "back_grass": "background",
                         "flowers": "background", "front_grass": "foreground", "front_grass_2": "foreground",
                         "front_grass_3": "foreground",
                         "room": "background"}  # The room's slot items
CUTOUT_FRONT_ROWS_MAX = 3
# ground-plane depth (base screen-y = depth; lower on screen = nearer the camera)
CUTOUT_FRONT_ROW_GAP = 14.0  # front grass row 1 base this far (px at 720) below the nearest cast feet
CUTOUT_FRONT_ROW_STEP = 34.0  # each further row this much lower (px at 720)
CUTOUT_FRONT_ROW_ROOM = 6.0  # a front row needs its base this far (px at 720) above the frame bottom
# Every scenery object key (anything else is an error) and the tree_size range
CUTOUT_SCENERY_KEYS = ("preset", "grass", "grass_size", "flowers", "trees", "tree_size", "tree_rows", "front_rows",
                       "clouds", "sun", "rainbow", "wind", "layer", "areas",
                       "room")  # An interior set (about=rooms)
# Scenery areas [{at, width, plants, depth}]: what grows across a strip of ground
CUTOUT_AREA_KEYS = ("at", "width", "plants", "depth", "vary", "seed")  # vary / seed: of what thick adds
CUTOUT_AREA_PLANTS = {"open": 0.0, "sparse": 0.3, "thick": 2.0}  # every piece x this in the strip
CUTOUT_AREA_AMOUNTS = {"none": 0.0, "few": 0.3, "some": 1.0, "lots": 2.0}  # per piece {grass, flowers, trees}
CUTOUT_AREA_PIECES = {"grass": "grass", "flower": "flowers"}  # plant rig -> area piece (else trees)
CUTOUT_AREA_DEPTHS = ("all", "back", "front")  # back: behind the cast; front: the front rows
CUTOUT_AREA_WIDTH = 0.2  # default strip width (x the frame width) ...
CUTOUT_AREA_CAST_WIDTH = 3.0  # ... or this x a character's body at one
CUTOUT_TREE_SIZE_RANGE = (0.05, 5.0)
CUTOUT_TREE_BACK_GAP = 34.0
CUTOUT_TREE_DISTANCES = {"near": 0.0, "middle": 10.0, "far": 60.0}
CUTOUT_TREE_DISTANCE_MAX = 500.0
CUTOUT_TREE_DISTANCE_DEFAULT = "middle"
CUTOUT_PRESET_TREE_DISTANCE = {"forest": 0.0}  # a preset's own default (the call's distance wins)
# no tree_size given: real size unless the nearest row's average tree (the kinds mixed in it) would top out
# above this share of the height; then drawn as big as keeps it there (crowns mostly in view, the tallest kind
# a little cut; the forest still well over a person standing in front of it)
CUTOUT_TREE_CROWN_TOP = -0.04
CUTOUT_TREE_ROW_METRES = 5.0
CUTOUT_TREE_ROWS_MAX = 4
# backdrop distance -> screen: a pinhole camera with this vertical field of view (degrees), at the distance
# where the cast's real scale is drawn; without a real scale (no size_cm) the camera stands this many metres
# from it
CUTOUT_CAMERA_VFOV = 40.0
CUTOUT_CAMERA_FALLBACK_M = 5.0
# natural tree scatter defaults (inside the vary limits): size spread, depth jitter (px at 720, further back;
# at most CUTOUT_TREE_ROW_JITTER_SHARE of the gap to the next row so rows never swap), the species mixed where
# the style pack has them; spacing is uneven by default (seeded gaps: clumps and clearings) unless vary.x is
# given
CUTOUT_TREE_VARY = 0.22
CUTOUT_TREE_VARY_Y = 14.0
CUTOUT_TREE_ROW_JITTER_SHARE = 0.45
CUTOUT_TREE_SPECIES = ("deciduous_tree", "evergreen_tree")
# perspective (cutout depth_factor): on-screen size = real size at the cast's scale x (ground line - horizon)
# / (scene ground line - horizon); the horizon at this share of the height; the factor never under
# CUTOUT_DEPTH_MIN (a piece at or past the horizon stays a speck, not mirrored)
CUTOUT_HORIZON = 0.40
CUTOUT_DEPTH_MIN = 0.05
CUTOUT_DEPTH_STEPS = 24  # samples of a walk's way in drawn strides (depth changes size)
# top-level perspective: how much of that factor applies (0 = flat stage: real size at any depth; 1 = full);
# off by default
CUTOUT_PERSPECTIVE_DEFAULT = 0.0
CUTOUT_PERSPECTIVE_RANGE = (0.0, 1.0)
# Scattered scenery (grass, flowers, trees): {amount, only | except: [x0, x1], vary, seed} and its vary axes:
# x (px or "NN%" of the width, +-), y (px, away from the cast), size (+- share), rotate (+- deg)
CUTOUT_SCATTER_KEYS = ("amount", "only", "except", "vary", "seed")
CUTOUT_SCATTER_GAP_MIN = 0.2  # no vary.x: uneven spacing, the smallest gap a share of the mean spacing
CUTOUT_VARY_KEYS = ("x", "y", "size", "rotate", "flip")
CUTOUT_VARY_RANGE = {"x": (0.0, 4000.0), "y": (0.0, 400.0), "size": (0.0, 0.9), "rotate": (0.0, 45.0)}
CUTOUT_VARY_HELP = {"x": 'the most an item moves along the ground either way: px or "NN%" of the width (0 = none)',
                    "y": "the most an item stands further from the cast (px, 0-400; 0 = none)",
                    "size": "the most an item's size differs, a share 0-0.9 (0.3 = 70-130 %; 0 = none)",
                    "rotate": "the most an item leans either way, degrees 0-45 (0 = none)"}
# forest preset: trees (frame-wide count, over its rows), rows
CUTOUT_FOREST = {"trees": 30, "rows": 3}
# The largest scale a scenery plant's drawing gets (under the scene engine's scale range, 20; row shrink and
# size spread only make it smaller)
CUTOUT_PLANT_SCALE_MAX = 16.0
# Character cover {by, share | part, from, until}: world-fixed plants just nearer than it
CUTOUT_COVER_BY = {"grass": "grass", "flowers": "flower"}  # word -> scenery rig (else a plant / prop rig name)
CUTOUT_COVER_PARTS = {"feet": 0.12, "legs": "hips", "body": "neck", "head": 1.0}  # share, or up to that joint
CUTOUT_COVER_TOLERANCE = 0.15  # measured painted share within this of the asked one: met
CUTOUT_COVER_FILL = 0.8  # a cover row's painted top / its drawn height (blades taper)
CUTOUT_COVER_SPACING = 0.3  # cover pieces this x their width apart on average (scenery scatter: uneven)
CUTOUT_GRASS_VARY = {"x": None, "y": None, "size": 0.25, "rotate": 0.0, "flip": True}  # grass scatter defaults
CUTOUT_COVER_MAX_GAP = 0.6  # no gap between cover pieces wider than this x a piece's width (count grows)
CUTOUT_COVER_DEPTH_SPREAD = 0.5  # cover y spread: up to this x CUTOUT_FRONT_ROW_GAP further down (nearer)
CUTOUT_COVER_SAMPLES = 5  # painted coverage measured at this many times a cover span
CUTOUT_COVER_SCALE = 0.25  # masks drawn at this x the frame size
CUTOUT_COVER_KEY_SAMPLES = 6  # no cover asked: measured at most this many beat moments a character
CUTOUT_GROUND_LEVEL_PX = 6.0  # ground lines closer than this (px at 720) count as level (no reorder)
CUTOUT_GROUND_RANK_Z = 0.001  # z step between cast members ordered by their ground line
CUTOUT_GROUND_SAMPLE_SECONDS = 0.1  # ground-line order sampled this often
CUTOUT_AMOUNTS = {"none": 0, "few": 5, "some": 10, "lots": 18}
CUTOUT_WINDS = {"calm": 0.4, "breeze": 1.0, "windy": 1.8}
CUTOUT_GROUNDS = {"low": 0.86, "middle": 0.78, "high": 0.68}
CUTOUT_GROUND_RANGE = (0.3, 0.98)  # where a ground line may go (share of the height; px / "NN%" / words held to it)
CUTOUT_MOTION_PARAMS = {"speed": (1.0, 0.1, 5.0), "stride": (1.0, 0.0, 3.0), "bounce": (1.0, 0.0, 4.0),
                        "amp": (1.0, 0.0, 4.0), "lean": (0.0, -30.0, 30.0), "overlap": (1.0, 0.0, 4.0),
                        "energy": (1.0, 0.2, 3.0)}  # (default, min, max), every motion clip reads these
CUTOUT_BLEND_SECONDS = 0.22  # cross-fade between a character's beats
CUTOUT_REST_BLEND_SECONDS = 0.3  # into the rest motion (idle / sway)
CUTOUT_PLANT_FADE_SECONDS = 0.06  # foot planting eases in / out at touch-down and lift-off
# A travelling cycle with its own advance (hop) spreads its way over the advance its phases make; below this
# share of its cycles (a beat ending inside a contact) it moves steadily instead
CUTOUT_ADVANCE_MIN_SHARE = 0.25
# A held foot past its leg's reach brings the body down (share of the character's height at most), eased over
# these seconds either side; any shortfall left slides
CUTOUT_PLANT_MAX_DIP = 0.1
CUTOUT_ROOT_KEPT_NOTE = 0.75  # A beat whose body planted / grounded legs held to less
# than this share of its keyed height / tilt gets a render note (_root_ease)
CUTOUT_PLANT_DIP_EASE_SECONDS = 0.08
CUTOUT_FLOOR_SLANT = 0.35  # px up the picture per px of ground a gait covers walking away or nearer
CUTOUT_FLOOR_TURN_SECONDS = 0.1  # steps turn with the way over this long either side of a corner
RIG_JOINT_LIMITS = {
    "biped": {"arm_lower": (-1, 150.0, 3.0), "leg_lower": (1, 150.0, 3.0)},
    "quadruped": {"arm_lower": (1, 140.0, 12.0), "leg_lower": (0, 150.0, 5.0)},
}
# What carries a lying / sitting body, and what hangs off it (std name, else part id; first word parts)
RIG_BEARING_PARTS = ("hips", "spine", "chest", "neck", "head", "jaw", "body", "arm", "hand", "leg", "foot", "thorax",
                     "belly", "waist", "shell", "elytra", "pack")
RIG_SOFT_PARTS = ("tail", "tails", "tuft", "paddle", "wing", "wings", "cape", "cloak", "skirt", "hem", "gown", "train",
                  "veil", "scarf", "rags", "ribbon", "ear")
RIG_FACE_PARTS = ("head", "jaw", "mouth", "nose", "beak", "snout", "muzzle")  # never under the ground
RIG_BODY_TAIL_PLANS = ("crawling", "insect")  # tail_1 is the hind body, not a tail
RIG_WING_CASE_PLANS = ("crawling",)  # wings folded over the back carry weight
RIG_SOFT_MIN_REACH = 0.2  # a soft part reaching less than this share of the height from its joint keeps its pose
RIG_LEANING_DEG = 50.0  # trunk this far from upright: a biped of the "leaning" plan
RIG_GROUND_KINDS = ("biped", "quadruped", "bird", "snake")
RIG_GROUND_PLANS = ("flipper",)  # ... and swimmers that lie ashore
CUTOUT_SETTLE_FREE = 0.015  # off the ground by less (share of the height): left as keyed
CUTOUT_SETTLE_ALOFT = 0.04  # root keyed this far above rest (share of the height): in the air on purpose
CUTOUT_SETTLE_ALOFT_TURNED = 0.7  # ... while the body is turned over (its keyed height is a guess for this rig)
CUTOUT_SETTLE_TURNED_DEG = 60.0
CUTOUT_SETTLE_EASE_SECONDS = 0.1
CUTOUT_SETTLE_TILT_MAX_DEG = 30.0  # a held pose that would tip over leans onto its next bearing part, at most this far
CUTOUT_SETTLE_HEAD_UP_DEG = 50.0  # neck and head together turn up at most this far to keep a snout off the ground
CUTOUT_SETTLE_ROLL_MAX_DEG = 60.0  # ... a body laid down already rolls on this far
CUTOUT_SETTLE_TILT_FROM = 0.5  # ... eased in over the clip from this phase on
CUTOUT_SETTLE_LIES_SECONDS = 0.5  # turned over on the ground this long: it lies there, else it only passes
CUTOUT_SETTLE_LIES_DEG = 110.0  # turned over: at least this far
CUTOUT_SETTLE_ROLL_SAMPLES = 6
CUTOUT_SETTLE_SWING_DIP = 0.03  # of the height: a limb that digs may go this far under the ground
CUTOUT_SETTLE_STILL_DEG = 1.0  # the body's keys stand still: turn and height (rig units) change by less
CUTOUT_SETTLE_STILL_Y = 0.02
RIG_FEET_HOLD_PER_DEG = 0.005  # on its feet: body middle past them by this share per degree it would fall
RIG_FEET_HOLD_MAX = 0.17
CUTOUT_SETTLE_BALANCE = 0.05  # body middle past what it rests on by less (share of rigs.ground_size): it stands
CUTOUT_DRAPE_MAX_DEG = 170.0
CUTOUT_DRAPE_JOIN_SECONDS = 0.3  # time to swing in before a part meets the ground, and back out after
CUTOUT_DRAPE_UNDER_COST = 100.0  # the whole height under the ground for a second, against ...
CUTOUT_DRAPE_SHALLOW_COST = 10.0  # ... the first 3 % of it (a thick tail lies half in the line), against ...
CUTOUT_DRAPE_FLAT_DEG = 45.0  # a turn within this comes ...
CUTOUT_DRAPE_THICK = 0.08  # ... this near to clear (share of the height): the part lies there, never on end
CUTOUT_DRAPE_SEEN_SECONDS = 1 / 15  # a frame under the ground counts at least this long
CUTOUT_DRAPE_SWING_COST = 0.3  # ... a swing of 180 degrees (a turn of 180 degrees held for a second = 1)
CUTOUT_DRAPE_EASE_SECONDS = 0.07
CUTOUT_DRAPE_MIN_SQUASH = 0.4
CUTOUT_DRAPE_BACK_DEG = 45.0  # trunk turned less than this: a cape or veil trails behind, never in front
CUTOUT_DRAPE_TAIL_BACK_DEG = 90.0  # ... a tail, all through the stretch: it never sweeps through the ground
RIG_JOINT_DRAWN_MIN_DEG = 5.0  # a drawn bend under this reads as straight (side from the table)
IK_STRAIGHT_SIN = 0.05  # |sin(bend)| under this = straight: IK takes the natural side
# Beat switches: position / joint ease-in window, joint turn cap per second inside it
CUTOUT_SWITCH_BLEND_SECONDS = 0.15
CUTOUT_SWITCH_MAX_DEG_PER_S = 900.0
# attach = one connect constraint for anything (a character on another's part, a hat on a head, a cup in a
# hand, an element on a moving group): follow modes, attach points on a part, detach upright ease
ATTACH_FOLLOWS = {"position": (False, False), "position_rotation": (True, False),
                  "position_rotation_scale": (True, True)}  # follow -> (turns with it, scales with it)
ATTACH_FOLLOW_ALIASES = {"rotation": "position_rotation", "all": "position_rotation_scale",
                         "scale": "position_rotation_scale", "position_scale": "position_rotation_scale",
                         "pos": "position", "default": "position_rotation"}
ATTACH_DEFAULT_FOLLOW = "position_rotation"
ATTACH_POINTS = ("top", "joint", "centre", "bottom", "back", "grip")  # where on a rig part (top = the part's top line: stands on
ATTACH_GRIP_SHARE = 0.55
ATTACH_GRIP_MOUTH_SHARE = 0.8
ATTACH_BITE_SHARE = 0.12  # of the head's height: how deep a thing caught in a mouth sits in it
ATTACH_WORK_PARTS = ("tip", "work", "blade", "bristles", "head", "rose", "spout", "nib")  # a held thing's working end by part id
ATTACH_WORK_FRONT_SHARE = 0.75  # ... no such part: the front end when it is this near to the farthest end's distance
ATTACH_GRIP_PARTS = ("hand",)  # std / id prefixes held at grip by default (a mouth / foot hold: grip true on a beat)
# Part words a held thing names instead of a rig's part id: its near hand, its mouth / beak, or grip =
# whichever it holds with (free hands, else the mouth); held at the grip point
ATTACH_HOLD_WORDS = ("hand", "mouth", "grip")
ATTACH_TOP_BAND = 0.25  # top line: highest drawing point within this share of the part's width of its middle
ATTACH_UPRIGHT_SECONDS = 0.35  # a living character detached in place eases back upright (objects keep the tilt)
ATTACH_MAX_DEPTH = 8  # attach chains (a cup on a tray in a hand on a rider on a boat)
ATTACH_FIT_RANGE = (0.05, 10.0)
ATTACH_FIT_WORDS = {"held": "held", "real": "held", "real_size": "held", "hand": "held", "in_hand": "held"}
ATTACH_HELD = {"boost": 1.25, "floor": 0.11, "max": 0.6}
# IK knee-fold cap in the planting step: a planted / grounded leg's lower joint bends at most this many
# degrees from straight (per rig kind; the hips stop sinking into a deep crouch on a trot)
CUTOUT_PLANT_MAX_FOLD_DEG = {"quadruped": 45.0, "biped": 95.0, "default": 90.0}
CUTOUT_PLANT_FOLD_OVER_DRAWN_DEG = 12.0  # A leg drawn bent may fold its drawn bend + this
# Water craft tags
ASSET_WATER_TAGS = ("boat", "ship", "sailboat", "canoe", "kayak", "raft", "ferry", "yacht", "water_craft",
                    "watercraft")
# Ground shadow as one option (``shadow``): true | false | ellipse | long | none | {on, kind, opacity, size,
# softness}; layers app setting visual_shadow < style sheet < scene < item < character
ASSET_SHADOW_KINDS = ("ellipse", "long", "none")
ASSET_SHADOW_SETTING_CHOICES = ("style", "ellipse", "long", "none")  # Visuals setting visual_shadow
ASSET_SHADOW_SETTING_DEFAULT = "style"  # each style's own kind (style sheet render.ground_shadow)
ASSET_SHADOW_OPACITY = 0.16  # ellipse alpha (long: the style's long_shadow)
ASSET_SHADOW_SIZE_RANGE = (0.2, 3.0)  # size: x the computed half-width
ASSET_SHADOW_SOFT_RINGS = 3  # softness > 0: this many feathered rings out to (1 + 0.45 x softness)
# item defaults by metadata (first match wins; a row / asset ``shadow`` beats them): subgroup + optional
# kinds, or tags; ``floats``: not for a living body drawn standing on the ground
ASSET_SHADOW_RULES = ({"subgroup": "sky & weather", "kinds": ("prop",), "shadow": "none"},  # sun, cloud, rain, snow
                      {"subgroup": "transport-water", "shadow": "none"},  # water craft float
                      {"tags": ASSET_WATER_TAGS, "shadow": "none"},
                      {"tags": ("floating", "airborne", "flying"), "floats": True, "shadow": "none"},
                      {"group": "smileys_emotion", "floats": True, "shadow": "none"},
                      {"plans": ("hovering",), "shadow": "none"},
                      {"group": "symbols", "shadow": "none"},
                      {"ids": ("musical_note", "musical_notes"), "shadow": "none"},
                      {"subgroups": ("hand-fingers-open", "hand-fingers-partial", "hand-single-finger",
                                     "hand-fingers-closed", "hands"), "shadow": "none"},
                      {"layers": ("backdrop", "ground"), "shadow": "none"},
                      {"subgroup": "place-geographic", "shadow": "none"},
                      {"subgroup": "transport-air", "shadow": "none"})
ASSET_LAYER_USES = {"backdrop": "background", "ground": "background"}
ASSET_LAYER_LABELS = {"backdrop": "far-plane scenery behind the cast: mountain, beach, island, park, cityscape",
                      "ground": "a flat strip or decal on the ground: motorway, railway track, footprints"}
ASSET_MOTION_NONE = ("none", "still", "off", "no")
ASSET_CLOCK_HANDS = ("hand_hour", "hand_minute", "hand_second", "hand_min", "hand_sec", "hour", "minute", "second")
ASSET_CLIP_STATES = {"drive": ("taxi", "ground", "gear_down")}
ASSET_HAND_SUBGROUPS = ("hand-fingers-open", "hand-fingers-partial", "hand-single-finger", "hand-fingers-closed",
                        "hands")
PROP_EMIT_PRESETS = {
    "rain": {"dir": "down", "copies": 3, "period": 0.9, "distance": 1.0, "drift": 0.0, "grow": 0.0, "fade": 0.18},
    "snow": {"dir": "down", "copies": 3, "period": 3.2, "distance": 1.0, "drift": 0.12, "grow": 0.0, "fade": 0.2},
    "steam": {"dir": "up", "copies": 3, "period": 2.6, "distance": 0.9, "drift": 0.1, "grow": 0.35, "fade": 0.3},
}
PROP_EMIT_ALIASES = {"smoke": "steam", "drops": "rain", "drizzle": "rain", "flakes": "snow", "vapour": "steam",
                     "vapor": "steam", "falling_rain": "rain", "falling_snow": "snow", "rising_steam": "steam",
                     "rising_smoke": "steam"}
PROP_EMIT_MAX_COPIES = 6
PROP_EMIT_DISTANCE_RANGE = (0.2, 4.0)
PROP_EMIT_PERIOD_RANGE = (0.2, 12.0)
# glow helper (outis_anim Rig.glow): halo discs (radius x r, opacity) + rays (inner, outer x r, opacity)
PROP_GLOW_DISCS = ((1.7, 0.12), (1.4, 0.18), (1.15, 0.26))
PROP_GLOW_RAYS = (1.3, 1.75, 0.55)
PROP_GLOW_DARK = {"rings": 8, "core": 0.6, "inner": 0.55, "falloff": 1.5, "saturate": 1.1, "rays": 1.3}
# asset prompt step 7: stage-scale sizes (size_cm) for subgroups whose real size would shrink a cast to dots
ASSET_NOMINAL_SIZES = {
    "sky & weather": ("stage scale, not real size (a real cloud is a kilometre tall): sun / moon / planet h 100, "
                      "star h 60, cloud h 250 (w as drawn, about 500), rain / snow / storm cloud h 300 with asset "
                      "ground [0, 0] (the cloud floats, its emitter part falls to the ground), rainbow h 250, comet "
                      "h 100, snowflake / raindrop / lightning bolt h 30-120 (big enough to read beside a person); "
                      "props of the sky cast no ground shadow (items rule)"),
    "place-geographic": ("stage scale: mountain / volcano h 1500, island w 1200, desert / beach scenes h 400 (a "
                         "backdrop piece, not to scale with people)"),
}
# check sheet motion row: default motion of an item when its template has none (items row / asset ``motion``
# first)
ASSET_MOTION_RULES = ({"emit": True, "motion": "emit"},  # the emitter's own clip (rain / snow / steam)
                      {"templates": ("vehicle_wheeled",), "motion": "drive"},
                      {"subgroup": "time", "tags": ("clock", "watch", "stopwatch", "mantelpiece clock"),
                       "motion": "tick"},
                      {"glow": True, "motion": "flicker"},  # a light's glow state (shown in it)
                      {"tags": ("sun", "star"), "motion": "pulse"},  # spin turns the drawn shade round too
                      {"subgroup": "sky & weather", "kinds": ("prop",), "motion": "drift"},
                      {"subgroup": "dishware", "templates": ("object_rigid",), "motion": "none"},
                      {"subgroup": "sport", "tags": ("ball",), "motion": "bounce"},
                      {"subgroups": ASSET_HAND_SUBGROUPS, "motion": "float"},
                      {"group": "food_drink", "templates": ("object_rigid",), "motion": "pulse"},
                      {"subgroup": "household", "templates": ("object_rigid",), "motion": "none"})
# Which root prop clips suit an item (motion matrix, motions strip); first hit wins, an item's own row / asset
# ``motion`` always suits; items no rule names take every clip
ASSET_PROP_CLIPS = ("drift", "float", "spin", "pulse", "shake", "sail", "fall")
ASSET_INSTRUMENT_CLIP_TAGS = {"drum": ("drum", "drums", "snare", "snare drum", "drum kit", "long drum"),
                              "strum": ("guitar", "ukulele", "banjo", "harp", "lute", "mandolin")}
# One table for the check: ASSET_TAGGED_CLIPS
ASSET_TAGGED_CLIPS = {**ASSET_INSTRUMENT_CLIP_TAGS,
                      "roll": ("ball", "football", "soccer ball", "basketball", "tennis ball", "bowling ball",
                               "marble", "beach ball", "baseball", "softball", "volleyball", "rugby ball",
                               "pool ball", "billiard ball", "ball of yarn"),
                      "bounce": ("ball", "football", "soccer ball", "basketball", "tennis ball", "beach ball",
                                 "baseball", "softball", "volleyball", "rugby ball"),
                      "hand_wave": ("waving hand", "hand wave", "raised back of hand"),  # not "wave": flags wave
                      "beacon": ("emergency", "police", "police car", "ambulance", "fire engine", "siren",
                                 "beacon", "warning light", "emergency vehicle"),
                      "rotor": ("helicopter", "rotorcraft", "chopper", "rotor"),
                      "tick": ("clock", "watch", "stopwatch", "alarm clock", "mantelpiece clock", "wristwatch"),
                      "whirl": ("tornado", "twister", "whirlwind", "dust devil", "cyclone", "waterspout"),
                      "drop": ("droplet", "drop", "raindrop", "drip", "teardrop", "water drop")}
ASSET_FALL_TAGS = ("leaf", "leaves", "feather", "petal", "petals")
ASSET_PROP_CLIP_RULES = (
    {"ids": ("motorway", "railway_track", "footprints", "railway", "road", "crosswalk"), "clips": ()},
    {"subgroups": ("place-geographic", "place-other", "place-religious", "place-map"), "clips": ()},
    {"ids": ("traffic_light", "vertical_traffic_light", "stop_sign", "fuel_pump", "construction", "bus_stop",
             "barber_pole", "postbox", "parking_meter"), "clips": ("shake",)},
    {"subgroup": "transport-ground", "clips": ("shake",)},
    {"subgroup": "transport-air", "clips": ("float", "drift")},
    {"subgroup": "body-parts", "clips": ("float", "pulse", "shake")},
    {"ids": ("tornado", "cyclone"), "clips": ("drift",)},
    {"ids": ("water_wave",), "clips": ("float",)},
    {"ids": ("snowman", "snowman_without_snow"), "clips": ("shake",)},
    {"ids": ("droplet", "thermometer", "high_voltage", "zap"), "clips": ("float", "pulse", "shake")},
    {"ids": ("musical_note", "musical_notes"), "clips": ("float", "pulse", "shake")},
    {"subgroup": "clothing", "clips": ("float", "shake")},
    {"subgroups": ASSET_HAND_SUBGROUPS, "clips": ("float", "pulse", "shake")},
    {"ids": ("file_cabinet", "wastebasket", "ladder", "filing_cabinet", "card_file_box", "toolbox"),
     "clips": ("shake",)},
    {"ids": ("fireworks", "party_popper", "sparkler", "firecracker", "confetti_ball"), "clips": ()},
    {"ids": ("christmas_tree", "tanabata_tree", "pine_decoration"), "clips": ("shake",)},
    {"ids": ("teddy_bear",), "clips": ("float", "shake")},
    {"ids": ("kite",), "clips": ("float", "drift")},
    {"ids": ("video_game", "joystick"), "clips": ("float", "shake")},
    {"subgroup": "game", "clips": ("float", "spin", "shake")},
    {"subgroup": "sport", "tags": ("ball",), "clips": ("float", "spin", "shake")},
    {"subgroups": ("sport", "event", "award-medal", "arts & crafts", "science", "other-object"),
     "clips": ("float", "shake")},
    {"subgroups": ("music", "musical-instrument", "sound"), "clips": ("float", "shake")},
    {"subgroup": "household", "clips": ()},  # beds, doors, windows, buckets
    {"subgroup": "place-building", "clips": ()},
    {"subgroup": "dishware", "clips": ("float", "shake")},
    {"group": "food_drink", "clips": ("float", "pulse")},
    {"group": "flags", "clips": ("float", "shake")},
    {"group": "smileys_emotion", "clips": ("float", "pulse", "shake")},
    {"group": "symbols", "clips": ("float", "pulse", "shake")},
    {"subgroups": ("computer", "office", "writing", "book-paper", "mail", "lock", "tool", "light & video",
                   "phone", "time", "medical"), "clips": ("float", "pulse", "shake")},
    {"subgroup": "sky & weather", "clips": ("drift", "float", "spin", "pulse")},
    {"subgroup": "transport-water", "clips": ("drift", "float", "sail")},
)
ASSET_LIGHT_CLIPS = ("shake", "drift", "float", "pulse")  # not for an object that stands heavy on the floor
ASSET_LIGHT_MAX_CM = (80, 40)  # longest, other side of an object a hand can lift
ASSET_LIGHT_SUBGROUPS = ("clothing", "game", "sky_weather")
ASSET_SHAKE_MAX_CM = (300, 600)  # taller / wider things are not rattled
ASSET_WHEEL_GROUND = 0.08  # a wheel this share of the height off the lowest point still stands on the ground
# Keys as above + ``plans`` (body plan) and ``ids`` (item ids)
ASSET_FLIGHTLESS = ("penguin", "dodo", "ostrich", "emu", "kiwi")
ASSET_CLIP_SKIP_RULES = (
    {"templates": ("bird",), "skip": ("drift", "float")},  # fliers fly; drifting like a cloud is a prop's
    {"ids": ASSET_FLIGHTLESS, "skip": ("fly",)},
    {"templates": ("fish",), "skip": ("jump", "crouch")},  # no ground to push off
    {"templates": ("snake",), "subgroup": "animal-bug", "skip": ("tail_wag", "jump", "crouch")},  # snail, worm
    {"plans": ("crawling",), "skip": ("gallop", "crouch_pounce", "graze", "ear_flick", "tail_wag", "stalk")},
    {"plans": ("crawling",), "subgroup": "animal-bug", "skip": ("wave",)},  # a crab waves a claw; an ant has none
    {"templates": ("plant",), "skip": ("drift",)},  # rooted
    {"legs": 0, "skip": ("sit", "kneel", "crouch", "crawl", "tiptoe", "march", "skip", "limp", "trip", "hop", "jump",
                         "slide", "stand_up", "stalk", "duck", "dodge", "dance")},  # nothing to stand on
    {"legs": 1, "skip": ("kneel", "crawl", "tiptoe", "march", "skip", "limp", "stalk", "trip")},  # one tail
    {"subgroups": ("place-building", "place-geographic", "place-other", "place-religious", "place-map"),
     "skip": ("sway", "roll", "bounce")},
    {"subgroups": ("transport-ground", "transport-air", "time", "body-parts", "person-symbol"), "skip": ("sway",)},
)
ASSET_PLANS = {
    "quadruped": ("paw", "hoofed", "hopping", "long_neck", "heavy", "crawling"),
    "biped": ("upright", "hopping", "hovering", "leaning"),
    "bird": ("perching", "waddling", "insect"),
    "fish": ("finned", "flipper"),  # Seals / sea lions (no dorsal fin, crawl ashore)
    "snake": ("slithering", "creeping"),  # Snails, caterpillars: short, no coils
}
ASSET_PLAN_LABELS = {
    "paw": "paws, soft trot (fox, dog, cat)", "hoofed": "hooves, four-beat walk with a head nod (cow, horse, deer, "
    "goat)", "hopping": "moves by hops (rabbit, kangaroo, frog)", "long_neck": "paces, long neck swings (giraffe)",
    "heavy": "slow, straight-legged, no flight (elephant, bear)", "upright": "walks upright (person, monkey)",
    "hovering": "no feet, floats along (ghost, genie); read from the drawing",
    "leaning": "level trunk over two legs, tail as counterweight (t_rex); lies down like a bird; read from the drawing",
    "perching": "small steps and hops (songbird, pigeon)", "waddling": "short-legged, rocking waddle (penguin, duck)",
    "crawling": "six or eight legs that step in turn, no gallop (ant, spider, crab)",
    "insect": "winged bug: fast wide wing beat, hovers (butterfly, bee)",
    "finned": "swims with tail and fins (fish, whale, dolphin)",
    "flipper": "seal / sea lion: swims with its flippers, crawls on its belly ashore (walk); no dorsal fin",
    "slithering": "long limbless body in curves, coils up (snake)",
    "creeping": "short body on one foot or many stubs, no coils (snail, caterpillar, worm)",
}
ASSET_STANDARD_JOINTS = {
    "quadruped": ("neck", "hand_l", "hand_r", "foot_l", "foot_r", "tail_1", "ear_l", "ear_r", "eye_r"),
    "bird": ("neck", "leg_lower_l", "leg_lower_r", "foot_l", "foot_r", "tail_1", "eye_r"),
}
# Crawling: the middle leg pair (a spider's second middle pair = leg_mid2_*); insect: antennae, the front /
# hind leg pairs beside the standard (middle) legs (bee and butterfly share one skeleton)  template joints a
# plan's animals never have (a seal has no dorsal fin): clips skip them with no "no fin_top" note
ASSET_PLAN_LACKS = {"flipper": ("fin_top",)}
ASSET_PLAN_JOINTS = {"long_neck": ("neck",), "waddling": ("foot_l", "foot_r"), "crawling": ("leg_mid_l", "leg_mid_r"),
                     "insect": ("antenna_l", "antenna_r", "leg_front_l", "leg_front_r", "leg_hind_l", "leg_hind_r")}
RIG_TAIL_BEND_MAX = {"fish": 36.0}
# per-plan joint-limit rows over RIG_JOINT_LIMITS (same format): hooved legs fold less at the carpus / hock
RIG_JOINT_LIMITS_BY_PLAN = {
    "hoofed": {"arm_lower": (1, 125.0, 8.0)},
    "heavy": {"arm_lower": (1, 70.0, 6.0), "leg_lower": (0, 70.0, 5.0)},
    "long_neck": {"arm_lower": (1, 110.0, 8.0)},
}
MOTION_MATRIX_SAMPLES = 8
MOTION_MATRIX_CONTACT_MARGIN = 0.06
MOTION_MATRIX_LIMIT_SLACK = 0.5
MOTION_MATRIX_MOUTH_FIT = 0.4  # The give row's box for a muzzle / beak: width share of its part
MOTION_MATRIX_SLIP_MAX = 0.07
MOTION_MATRIX_GAP_MAX = 0.06
MOTION_MATRIX_TOUCH = 0.01  # parts this near at rest (share of the height) touch
MOTION_MATRIX_LOOSE = 0.05  # a part drawn this far from its parent hangs on what it touches instead
MOTION_MATRIX_FLOAT_MAX = 0.04  # body off the ground in a clip that keeps to it (share of the height)
MOTION_MATRIX_SINK_MAX = 0.06
MOTION_MATRIX_SOFT_SINK_MAX = 0.12  # a tail / wing / hem under the ground in the held pose
MOTION_MATRIX_SOFT_DIP_MAX = 0.16  # ... at its worst moment on the way
MOTION_MATRIX_BALANCE_MAX = 0.08  # body middle past what it rests on (share of rigs.ground_size)
MOTION_MATRIX_PROPPED_DEG = 16.0  # lying turned over, this far from flat (rocking to and fro stays under it)
MOTION_MATRIX_DRIFT_DEG = 6.0  # a held body turning on by itself after its keys stop
MOTION_MATRIX_DRIFT_MAX = 0.1  # ... or changing height (share of the height)
MOTION_MATRIX_CONTACT_BAND = 0.04  # touching: within this share of rigs.ground_size of the ground
MOTION_MATRIX_SECONDS_MAX = 4.0
MOTION_MATRIX_AIM_AT = {"arm": ((0.75, 0.3), (0.6, 0.5)),  # Matrix reach targets (share of the reach
                        "muzzle": ((0.25, 0.3), (0.0, 0.35), (-0.2, 0.35), (0.15, 0.15))}  # ahead, down) from the shoulder / snout tip
MOTION_MATRIX_AIM_SHARES = (1.0, 0.9, 1.1, 0.8, 1.2, 0.7, 0.55, 0.4)  # ... moved along it until the solver lands it
MOTION_MATRIX_AIM_MARGIN = 0.3  # ... landing within this share of CUTOUT_AIM_MISS_PX from rest (the beat starts from its clip)
POSE_READ_GRID = 96
POSE_READ_SAMPLES = 60
POSE_READ_GAP_SAMPLES = 12
POSE_READ_CHAINS = {"arm": ("arm_upper", "arm_lower", "hand"), "leg": ("leg_upper", "leg_lower", "foot")}
POSE_READ_HEAD_SKIP = ("ear_",)
POSE_READ_FACE_SHARE = 0.35  # Share of one face feature (eye / mouth box, in the head) a limb may cover
POSE_READ_FACE_PARTS = ("eye", "mouth", "nose", "jaw", "beak")  # std name heads of face features
POSE_READ_CROSS_CELLS = 48  # Cells over a head's height for another body's cover
POSE_READ_FACE_PAD = 0.04  # face box padding, share of the head height
POSE_READ_PAIR_APART_DEG = 10.0
POSE_READ_PAIR_BENT_DEG = 25.0
POSE_READ_HEAD_GAP = 0.02
POSE_READ_STEP_DEG = 5.0
POSE_READ_MAX_TURN_DEG = 120.0
POSE_READ_PAIR_SPREAD_MAX_DEG = 14.0
POSE_READ_EASE_SECONDS = 0.12
POSE_READ_BACK_MAX_DEG = 40.0  # a head leans back from a tool before its face at most this far ...
POSE_READ_BEHIND_SHOWS = 0.5  # a held thing goes behind its holder only where this share of it still shows
POSE_READ_BACK_EASE_SECONDS = 0.4  # ... eased in and out over this
POSE_READ_FIX_PASSES = 16  # Fix passes (each re-measures what is left; ends when one finds nothing)
MOTION_MATRIX_STATE_LEAD = 0.2  # A state strip starts in another state
# One effect catalogue (src/gallery/visuals/effects.py): frame / group / element / clip stacks
VISUAL_EFFECTS_MAX = 12  # effects in one stack
VISUAL_EFFECT_TEXT_MAX = 1_200_000  # an inline .cube LUT's text (33^3 rows)
VISUAL_LUT_MAX_SIZE = 33  # LUT_3D_SIZE (33^3 rows ~ 36k lines)
VISUAL_LUT_MAX_LINE_BYTES = 40  # cube text cap = MAX_SIZE^3 rows x this
VISUAL_EFFECT_PAD_MAX = 400  # scene px an element's picture may grow by (shadow, glow, blur)
# Asset library: built-in packs, emoji catalogue (the "what should exist" list), asset metadata
ASSET_PACKS_DIR = os.path.join(get_app_root(), "resources", "assets")  # <style>/<group>/<item>.json + .png poster
EMOJI_DATA_DIR = os.path.join(get_app_root(), "resources", "emoji")  # Unicode emoji-test.txt + rules.json
EMOJI_TEST_FILE = os.path.join(EMOJI_DATA_DIR, "emoji-test.txt")
EMOJI_RULES_FILE = os.path.join(EMOJI_DATA_DIR, "rules.json")
EMOJI_TEST_URL = "https://unicode.org/Public/emoji/latest/emoji-test.txt"  # scripts/dev/emoji_catalogue.py
ASSET_STYLES = ("rounded", "simple", "professional")
ASSET_STYLE_LABELS = {"rounded": "Rounded", "simple": "Simple", "professional": "Professional"}
ASSET_DEFAULT_STYLE = "rounded"  # a rig / pack item named without a style (Visuals setting visual_art_style)
ASSET_KINDS = ("character", "creature", "object", "plant", "vehicle", "food", "prop", "place")
ASSET_VIEWS = ("side", "three_quarter", "front")
ASSET_SKIN_TONES = {"light": "#f4d3b5", "medium_light": "#e2b48c", "medium": "#c68f63", "medium_dark": "#8d5a3b",
                    "dark": "#5a3826"}  # skin_tone variant -> the "skin" slot (emoji modifier names)
ASSET_HAIR_COLOURS = {"black": "#2b2420", "brown": "#6a4630", "blond": "#d8b469", "red": "#b5532f",
                      "white": "#e8e4df", "grey": "#9a958f"}  # hair variant -> the "hair" slot
ASSET_COLOUR_WORDS = {"red": "#d2483f", "orange": "#e8892f", "yellow": "#efc93f", "green": "#5aa356",
                      "blue": "#3f7fd0", "light_blue": "#8cc4ec", "purple": "#8a5bc2", "pink": "#ee8fb5",
                      "brown": "#8a5a3a", "black": "#2a2a2e", "white": "#f2f2f0", "grey": "#9a9aa0"}
ASSET_POSTER_PX = 160  # pack poster PNG (square)
ASSET_STATE_BLEND_SECONDS = 0.45  # do "<state>": eases into the named state over this
ASSET_STATE_SLOW_BLEND_SECONDS = 0.8  # ... with parts that come late or travel an arc
ASSET_STATE_STEPS = ("delay", "arc", "fade")  # how a part gets into a state, not where it ends
ASSET_STATE_DELAY_MAX = 0.9
RIG_STILL = {"place": "keeps its place on the stage while the rest moves: rail, column, cable, hill",
             "level": "goes along but never tilts or bobs: a water line",
             "car": "moves over the still part it hangs on (a part with std body does by itself)"}
RIG_PART_USES = {"feet": "the feet of who sits rest on it: a floor",
                 "stand": "a rider stands on it: a deck", "astride": "a rider sits astride: a saddle",
                 "sit": "sat on, legs over its front edge", "hold": "a rider's hands go here: a handlebar",
                 "over": "drawn in front of whoever rides: an arm rest, a door edge"}
RIG_SEAT_FACES = {"front": "the way the vehicle faces", "back": "to its rear"}
CUTOUT_STANDING_CLIPS = ("shake",)  # rock about the base: the lowest point stays on the ground
CUTOUT_POSTURE_STDS = ("hips", "spine", "chest", "neck", "head", "arm_", "leg_", "foot_")  # end with the next gait
CUTOUT_HANDLE_SECONDS = 0.35  # a rider's hands on their way to the handlebar
CUTOUT_SEAT_SINK = 0.75  # share of half a thigh a sitter is above the cushion's top
CUTOUT_ROCK_LIFT = 0.05  # a rocked thing's edge lifts this share of its height at most
ASSET_GROUND_TOLERANCE = 0.04  # ground contact y off 0 by more than this share of the height: a check
ASSET_SIZE_RATIO_TOLERANCE = 0.15  # size_cm w / h vs the drawn box
ASSET_FRONT_WIDTH_TOLERANCE = 0.25  # Front view width vs max(real depth, head width)
# A facing view's part only the head hides at rest (in sight share at most HIDDEN) that shows past the body
# (share over its rest) when the head-turn clip plays, sampled SAMPLES times
ASSET_HEAD_TURN_CLIP = "look_around"
ASSET_HEAD_TURN_SAMPLES = 6
ASSET_HEAD_TURN_HIDDEN = 0.3
ASSET_HEAD_TURN_SHOWN = 0.2
# Cutout scenery plants (pack items) drawn this tall in px at a 720 px high frame, before the per-plant size
# jitter (the old hand-drawn grass / flower / tree heights)
CUTOUT_SCENERY_PLANT_PX = {"grass": 70.0, "flower": 84.0, "deciduous_tree": 240.0, "evergreen_tree": 260.0}
# Style sheets, check sheets, the asset prompt
ASSET_STYLES_DIR = os.path.join(ASSET_PACKS_DIR, "styles")  # <style>.json: palette, outline, shading, proportions
ASSET_GUIDE_PAGE = "Making assets"  # Manual/Agent/Guides/<page>.md: the asset prompt (## Prompt block)
ASSET_SHEET_TILE_PX = 300  # check sheet: tile height (px)
ASSET_SHEET_RENDER_PX = 640  # check sheet: square render canvas per tile before cropping
ASSET_SHEET_LIGHT = "#f4f1ea"  # check sheet / contact grid backgrounds (light, dark)
ASSET_SHEET_DARK = "#24262b"
ASSET_SHEET_STRIP_FRAMES = 6  # motion strip frames
ASSET_SHEET_INSET_SHARE = 0.15  # real-size row adds an inset under
ASSET_SHEET_INSET_ZOOM = 4  # this share of the person's height, magnified this much
ASSET_SHEET_MAX_COMBOS = 16  # variants x views / view x state tiles per row
ASSET_REFERENCE_PERSON = "person"  # size row: the same style's pack item
# dark-theme silhouette check (style palette.dark_contrast = the lightness gap needed)
ASSET_DARK_CONTRAST_DEPTH = 0.012  # look this share of the still's size inside the edge (outline + fill)
ASSET_DARK_CONTRAST_SHARE = 0.12  # flag when more than this share of the silhouette edge is weak
ASSET_SHEET_CLOSEUP_PX = 420  # check sheet: close-up tile height (each view's rest pose, faces)
ASSET_SHEET_CLOSEUP_PAD = 0.05  # ... with this share of the height free under a face, else it moves down to it
ASSET_SHEET_CLOSEUP_SHARE = 0.45  # the top share of the still it shows (head and shoulders)
# Pixel style: one grid for the whole cast (cell = the reference person's height / its style's pixel_cells,
# from the cast's real sizes), tiny props enlarged to a few cells, pixel scenery when all are pixel
ASSET_PIXEL_REF_CM = 172  # the height that is pixel_cells cells tall (a person)
ASSET_PIXEL_MIN_CELLS = 12  # smallest pixel asset height in cells (a mug is enlarged past real scale)
ASSET_FILLET_MAX_TURN = 40.0  # A poly turning <= this at every corner is not "sharp"
ASSET_AGES = ("baby", "child", "adult", "older")  # Asset.age (people head-share bands)
ASSET_HAIR_SKIN_CONTRAST = 1.8  # skin_tone without a hair colour: hair below this contrast turns black
ASSET_PAPER_MIN_OFFSET_PX = 1.4  # Papercraft layer shadow: smallest offset in scene px (depth at icon size)
# cross-style item table, state pair checks, the asset budget, pack recheck
ASSET_ITEMS_FILE = os.path.join(ASSET_PACKS_DIR, "items.json")  # per item: default colours, drawn view, views
ASSET_ITEMS_LOCK = ASSET_ITEMS_FILE + ".lock"  # items-table writers take turns on it
# Room sets (src/gallery/visuals/interiors.py): a room shell in the cutout's perspective, named slots, pack
# items snapped into them; one set = resources/assets/interiors/<set>.json (any style)
INTERIOR_SETS_DIR = os.path.join(ASSET_PACKS_DIR, "interiors")
INTERIOR_COLUMNS = ("left", "centre", "right")
INTERIOR_FLOOR_ROWS = ("back", "middle", "front")
INTERIOR_WALL_SLOTS = tuple(f"wall_{c}" for c in INTERIOR_COLUMNS)  # the back wall, left to right
INTERIOR_SIDE_SLOTS = ("side_left_back", "side_left", "side_left_front", "side_right_back", "side_right",
                       "side_right_front")  # along each side wall, from the back corner to the camera
INTERIOR_FLOOR_SLOTS = tuple(f"floor_{r}_{c}" for r in INTERIOR_FLOOR_ROWS for c in INTERIOR_COLUMNS)
INTERIOR_SLOTS = INTERIOR_WALL_SLOTS + INTERIOR_SIDE_SLOTS + ("ceiling",) + INTERIOR_FLOOR_SLOTS
INTERIOR_PLACES = {"floor": "stands on the floor", "wall": "hangs on a wall (mount_cm: its bottom above the floor)",
               "ceiling": "hangs from the ceiling (mount_cm: how far its top hangs below it)"}
INTERIOR_SLOT_PLACE = {**{s: "wall" for s in INTERIOR_WALL_SLOTS + INTERIOR_SIDE_SLOTS}, "ceiling": "ceiling",
                   **{s: "floor" for s in INTERIOR_FLOOR_SLOTS}}
INTERIOR_WALL_MATERIALS = ("paint", "wallpaper", "tiles", "brick", "wood")
INTERIOR_FLOOR_MATERIALS = ("boards", "tiles", "carpet", "stone")
INTERIOR_PART_KEYS = ("set", "size", "walls", "floor", "ceiling", "slots")  # scenery.room {...}
INTERIOR_SET_KEYS = ("id", "name", "about", "size", "walls", "floor", "ceiling", "slots")
INTERIOR_SLOT_KEYS = ("item", "state", "variant", "facing", "size_cm", "mount_cm", "shift_cm")
INTERIOR_SIZE_DEFAULT = {"width": 4.5, "height": 2.6, "depth": 3.0}  # metres: back wall width, ceiling height
# back wall behind the cast's ground line
INTERIOR_SIZE_RANGE = {"width": (2.0, 30.0), "height": (2.0, 12.0), "depth": (1.0, 25.0)}
# real sizes per room kind (width, height, depth behind the cast's ground line; the floor seen in front of
# that line adds about 1.5 m at the default framing, so kitchen 2.8 = a room about 4.3 m deep)
INTERIOR_SIZE_PRESETS = {
    "kitchen": (4.0, 2.5, 2.8), "living_room": (5.0, 2.6, 3.2), "bedroom": (4.0, 2.5, 2.8), "bathroom": (2.8, 2.4, 1.8),
    "classroom": (8.0, 3.0, 5.0), "office": (5.0, 2.7, 3.2), "shop": (7.0, 3.0, 4.0), "cafe": (6.0, 3.0, 3.5),
    "restaurant": (8.0, 3.0, 4.5), "hospital_room": (4.5, 2.7, 3.2), "library": (8.0, 3.2, 5.0),
    "workshop": (6.0, 3.0, 4.0), "hall": (12.0, 7.0, 10.0), "hotel_room": (4.0, 2.6, 3.0), "lobby": (9.0, 4.0, 6.0),
    "station_hall": (20.0, 10.0, 12.0), "carriage": (2.8, 2.3, 1.4), "bus": (2.5, 2.2, 1.2), "cabin": (3.6, 2.1, 1.4),
    "castle_hall": (14.0, 8.0, 10.0), "cave": (8.0, 4.0, 6.0)}
INTERIOR_ROW_KEYS = ("place", "mount_cm", "through", "clear_cm")  # items.json <item>.room
INTERIOR_HIDE_SHARE = 0.5  # a floor item in front may hide at most this share of a working face (clear_cm item)
INTERIOR_MATERIAL_DEFAULT = {"walls": ("paint", "white"), "floor": ("boards", "brown"), "ceiling": (None, "white")}
INTERIOR_COLUMN_SHARE = 1.0 / 3.0  # column centres at -/+ this x the width (centre at 0): the width a frame sees there
INTERIOR_FRAME_ASPECT = 16.0 / 9.0  # the frame slot columns and room-check go by, whatever the call's frame is
INTERIOR_OUT_SHARE = 0.25  # room-check: an item with more than this share of its drawing outside that frame
INTERIOR_TOP_OUT_SHARE = 0.5  # the same through the frame's top for a ceiling or floor item (a high room's cord, a pillar)
INTERIOR_HIDDEN_SHARE = 0.6  # room-check: an item with more than this share behind nearer ones
INTERIOR_CEILING_HIDE_SHARE = 0.25  # room-check: a ceiling item over more than this share of a wall item
INTERIOR_MIDDLE_ROW = 0.4  # floor middle row, side / ceiling slots (at least): this share of depth behind the line
INTERIOR_CEILING_FAR = 0.75  # a high room's ceiling item hangs further back to stay in sight, at most this far
INTERIOR_FRONT_ROW_M = 0.9  # floor front row: metres in front of the cast's ground line (nearer the camera)
INTERIOR_ITEM_DEPTH_SHARE = 0.6  # a floor item's footprint depth without size_cm d: x its width
INTERIOR_MOUNT_CM = {"floor": 0.0, "wall": 90.0, "ceiling": 0.0}  # default mount when the items row gives none
INTERIOR_OVERLAP_CM = 8.0  # slot neighbours may overlap this much (cm) before it is an error
INTERIOR_PLANE_TOLERANCE = 0.04  # a placed drawing off its plane by more than this share of its height: error
INTERIOR_PERSPECTIVE_DEFAULT = 1.0  # a room's perspective when the call gives none (walls recede: size with depth)
INTERIOR_PERSPECTIVE_MIN = 0.3  # under this a room's floor and walls would not recede: an error
INTERIOR_GROUND = 0.8  # a room's ground line when the call gives none (share of the height)
INTERIOR_REFERENCE_PERSON_CM = 180.0  # a walk-through item (door) is checked against this without a cast
INTERIOR_HEADROOM_CM = 5.0  # a walk-through item at least this much taller than the tallest of the cast
INTERIOR_FALLBACK_PX_M = 0.32  # no cast at real size: px a metre at the ground line, x the frame height
INTERIOR_SKIRTING_CM = 10.0  # skirting board on every wall
INTERIOR_PATTERN_CM = {"wallpaper": 26.0, "tiles": 15.0, "brick": (30.0, 10.0), "wood": 16.0, "boards": 16.0,
                   "floor_tiles": 40.0, "stone": 55.0, "carpet": 30.0}  # pattern repeat (carpet: border width)
INTERIOR_CAST_NOTES_MAX = 6  # notes about the cast leaving the room / walking through furniture
INTERIOR_SAMPLE_SECONDS = 0.25  # cast checks sample where everyone stands this often
ASSET_GROUND_SHADOWS = ("ellipse", "long", "none")  # render ground_shadow: the one shadow kind a style casts
ASSET_STATE_PAIR_TOLERANCE = 0.5  # degrees / 0.01 scale: state a -> b must end where b drawn alone ends
ASSET_STATE_MIN_SCALE = 0.02  # a baked scale_x / scale_y state is never flatter than this
ASSET_STATE_MAX_SCALE = 20.0  # A state blend's squash factor (scene limit)
ASSET_LIT_STATES = ("on", "lit", "lights", "glowing")
ASSET_DARK_STATES = ("off", "out", "unlit", "closed", "plain")
ASSET_LIT_MIN_SHARE = 0.015  # a lit state changes at least this share of the drawing
ASSET_STATE_SAME_SHARE = 0.0004  # two states whose pictures differ on less of the picture look the same
ASSET_STATE_MAX_GROW = 3.0  # a state whose drawing is wider / taller than this x the rest drawing: self-check
ASSET_BUDGET_TOKENS_PER_STYLE = 15000  # asset prompt: rough token budget per style of one item
ASSET_BUDGET_SHEET_ROUNDS = 4
                                             # re-pilot items took 2-6; most needed 3-4)
ASSET_SHEET_MAX_PAIRS = 12  # check sheet: state change tiles (every ordered pair, capped)
ASSET_HUE_TOLERANCE = 40  # main colour hue vs the items table's colour word (degrees)
ASSET_NEUTRAL_SATURATION = 0.25  # at or under this saturation a colour counts as neutral (grey / silver)
# One coherent method pass after the re-pilot (renderer colour edges, sheet checks)
ASSET_WORKED_EXAMPLE = "rabbit"  # the asset prompt's worked example (first among same-template examples)
ASSET_EDGE_FEATURE_SLOTS = ("belly", "inner", "muzzle", "bib")  # inner_edges colour: these fills always get an edge
ASSET_TAIL_TAPER_MAX = 0.75  # tail width near the tip / its widest above this: a rod (sheet check)
ASSET_TAIL_MIN_LENGTH = 1.8  # tail length / base width under this: a puff (rabbit), not checked
ASSET_TAIL_TUFT_SWELL = 1.15  # Wider than this x the base past 60 %: a tuft, measured at its tip
ASSET_HEAD_SKIP_SLOTS = ("horn", "antler")  # Fill slots the head share leaves out
ASSET_OUTLINE_DARK_DE = 15.0  # CIELAB delta E: an outline pixel closer than this to the dark ground melts
ASSET_OUTLINE_DARK_SHARE = 0.5  # flag when more than this share of the silhouette ring melts on dark
# pre-run fixes before the third pilot (outline lift on dark, shadow width, flap, hinge swap)
ASSET_OUTLINE_LIFT_MARGIN = 6.0  # render outline_lift: the outline ink is lifted to the check's delta E + this
ASSET_SHADOW_FOOT_SHARE = 0.58  # asset ground shadow half-width >= this x its footprint (base on the
ASSET_SHADOW_FOOT_BAND = 0.06  # ground: drawing within this share of the height above the lowest point)
ASSET_SHADOW_MIN_HEIGHT_SHARE = 0.15  # ... and >= this share of its height (tall narrow things) ...
ASSET_SHADOW_MAX_WIDTH_SHARE = 1.0  # ... capped at this share of its drawn width (a bottle, a person)
ASSET_SHADOW_OFF_MIDDLE = 0.06  # a footprint this share of the width off the middle takes the shadow with it
MOTION_SWAP_FALLBACK = {"down": "open"}  # a clip's swap drawing a part lacks -> this one (a wing with no
                                             # downstroke drawing flaps on its open one)
# builder-side shape checks (scripts/dev/assets/items/_shape_checks.py; review checker's front-box +
# patch-outside, until asset_sheet takes them at the next unfreeze)
ASSET_FRONT_FILL_MAX = 0.70  # quadruped / bird front fills more of its box than this: a box / column
ASSET_FRONT_LEG_BAND = 0.30  # bottom share of the front's height checked for a solid slab of legs
ASSET_FRONT_LEG_FILL_MAX = 0.80  # flagged when that band is this solid (and the whole is near-box)
ASSET_PATCH_OUT_SHARE = 0.08  # living kinds: a marking with more than this share outside the body ...
ASSET_PATCH_OUT_SIL = 0.003  # ... and more than this share of the silhouette's area: flagged
ASSET_SHAPE_MASK_PX = 500  # mask size (px, longest side) the shape checks measure on
# Gap check (style sheet detail.min_gap, outline widths): a piece of background lost to an opening by a disc
# of min_gap / 2 outline widths, bigger than ASSET_GAP_CORE_AREA x radius^2 and ASSET_GAP_MIN_SIL of the
# silhouette, is a slot the outline fills (a corner's fill is ~0.2, a V notch's 1-5; legs 2 outline widths
# apart ~6); a hole the outline ring shuts in counts when ASSET_GAP_HOLE (outline widths^2) big
ASSET_GAP_CORE_AREA = 5.25
ASSET_GAP_MIN_SIL = 0.008
ASSET_GAP_HOLE = (0.5, 4.0)
# builder-side 3-style grid check (scripts/dev/assets/items/_style_grid.py): each style pair must differ in
# shape-independent tells (face kit, shade model, ink, gloss, outline weight)
ASSET_GRID_MIN_TELLS = 2  # differing tells a style pair needs (face / shade / ink / gloss / line)
ASSET_GRID_INK_DE = 10.0  # CIELAB distance at which two styles' $line inks count as different
ASSET_GRID_WEIGHT_RATIO = 1.6  # outline weights this far apart count as a tell (0.038 / 0.027 do not)
ASSET_GRID_CATCH_MAX = 0.004  # a white shape up to this share of the silhouette = an eye catchlight
ASSET_GRID_STREAK_MAX = 0.05  # objects: a white shape up to this share = a gloss streak
# ... when unstroked, at least this long / wide, and not a level bar (a white message bar, a label: within
# ASSET_GRID_PANEL_TILT degrees of level / upright and its oriented box filled past ASSET_GRID_PANEL_FILL)
ASSET_GRID_STREAK_ASPECT = 1.6
ASSET_GRID_PANEL_TILT = 6.0
ASSET_GRID_PANEL_FILL = 0.88
ASSET_GRID_ROUND_GAP = 0.25  # round-shape area share gap reported as a shape tell (not counted)
ASSET_GRID_SIMPLE_ROUND_MAX = 0.6  # simple: body area in round shapes above this share = facet it
FACE_EYE_DRAWINGS = ("open", "closed", "half", "happy", "wide", "angry", "sad")
FACE_BROW_DRAWINGS = ("neutral", "raised", "frown", "sad")
FACE_MOUTH_DRAWINGS = ("neutral", "smile", "grin", "frown", "open", "o")
FACE_VISEME_DRAWINGS = ("a", "e", "u", "mbp", "fv", "l", "wq", "etc")  # Preston Blair (lipsync.VISEMES, snake)
FACE_PLAIN = {"eyes": "open", "brows": "neutral", "mouth": "neutral"}  # the part's plain drawing is this one
# a drawing a part lacks -> the next one it has (the plain drawing last)
FACE_FALLBACK = {
    "eyes": {"half": ("closed",), "happy": ("closed",), "wide": ("open",), "angry": ("half",), "sad": ("half",)},
    "brows": {"raised": ("neutral",), "frown": ("neutral",), "sad": ("neutral",)},
    "mouth": {"grin": ("smile", "open"), "smile": ("neutral",), "frown": ("neutral",), "open": ("o", "grin"),
              "o": ("open",), "a": ("open",), "e": ("grin", "open"), "u": ("o", "open"), "wq": ("u", "o", "open"),
              "mbp": ("neutral",), "fv": ("mbp", "neutral"), "l": ("open",), "etc": ("e", "open")},
}
# what lip sync shows for a viseme: the mouth's own viseme drawing, else this (then FACE_FALLBACK)
FACE_VISEME_MOUTH = {"rest": "neutral", "A": "a", "E": "e", "O": "o", "U": "u", "MBP": "mbp", "FV": "fv",
                     "L": "l", "WQ": "wq", "etc": "etc"}
FACE_NO_BLINK = ("closed", "happy")  # eye drawings a blink leaves alone
FACE_HALF_LID = (0.1, 0.5)  # Half lid: middle at cy - 0.1 ry, corners 0.5 ry lower (a curve)
# An open viseme's mouth opens at least MIN_PX on the stage (scaled up, at most MAX_GAIN)
FACE_OPEN_MOUTHS = ("a", "e", "o", "u", "wq", "open", "etc", "l")
FACE_MOUTH_OPEN_MIN_PX = 6.0
FACE_MOUTH_OPEN_MAX_GAIN = 1.8
# An open profile mouth: a jaw drawn behind the head drops (degrees per drawing x its height scale, at most MAX); a
# head with no jaw gets a lower lip (share of the opening's depth) where the opening leaves the head
FACE_JAW_OPEN = {"open": 20.0, "a": 20.0, "l": 14.0, "o": 12.0, "wq": 8.0, "e": 9.0, "etc": 9.0, "u": 7.0,
                 "grin": 9.0}
FACE_JAW_OPEN_MAX = 32.0
FACE_LIP_SHARE = 0.35
FACE_LIP_OUT_SHARE = 0.15  # at least this share of the opening's outline outside the head
# expressions as data: slot drawings + per-part drawings (std name) + small offsets (x / y: "NN%" of the
# part's own drawn size, as face_rig.OFFSET_HELP; rotate deg, scale) + look [dx, dy]
FACE_EXPRESSIONS = {
    "neutral": {"eyes": "open", "brows": "neutral", "mouth": "neutral"},
    "happy": {"eyes": "open", "brows": "raised", "mouth": "smile"},
    "joy": {"eyes": "happy", "brows": "raised", "mouth": "grin"},
    "laugh": {"eyes": "happy", "brows": "raised", "mouth": "open"},
    "sad": {"eyes": "sad", "brows": "sad", "mouth": "frown", "offsets": {"mouth": {"y": "15%"}}},
    "angry": {"eyes": "angry", "brows": "frown", "mouth": "frown"},
    "surprised": {"eyes": "wide", "brows": "raised", "mouth": "o", "offsets": {"brows": {"y": "-25%"}}},
    "scared": {"eyes": "wide", "brows": "sad", "mouth": "open", "offsets": {"mouth": {"scale": 0.8}}},
    "smug": {"eyes": "half", "brows": "neutral", "brow_l": "raised", "mouth": "smile",
             "offsets": {"mouth": {"rotate": -8, "x": "10%"}}},
    "sleepy": {"eyes": "half", "brows": "neutral", "mouth": "neutral", "offsets": {"eyes": {"y": "8%"}}},
    "determined": {"eyes": "angry", "brows": "frown", "mouth": "neutral"},
    "worried": {"eyes": "open", "brows": "sad", "mouth": "frown", "offsets": {"mouth": {"scale": 0.8}}},
    "cheeky": {"eyes": "open", "eye_l": "closed", "brows": "raised", "mouth": "grin"},
    "grin": {"eyes": "open", "brows": "raised", "mouth": "grin"},
    "tongue_out": {"eyes": "open", "brows": "raised", "mouth": "open", "tongue": "out"},
}
RIG_ROOT_ROUND = 1.1  # a part's root end under its parent: rounded at this x the body's half width at the joint
RIG_ROOT_BEND = 12.0  # ... in a clip that bends the joint more than this (degrees)
RIG_ROOT_LIKE = 0.7  # ... only where the two are about as wide there (this share)
RIG_ROOT_MIN_POINTS = 12  # ... an outline of at least this many points
RIG_EDGE_JOINT_PAST = 1.3  # overlapping parts with an edge: the joint stays open this x the outline past the body
# The tongue made from a body's own mouth (face_rig.with_tongue); shares are of the head's shorter side
FACE_TONGUE_KINDS = ("biped", "quadruped")
FACE_TONGUE_NOT_PLANS = ("insect", "crawling")
FACE_TONGUE_COLOUR = "#f08a9c"
FACE_TONGUE_DEEP = "#9c2f48"  # crease, and what a tongue lying on pink is darkened with
FACE_TONGUE_HUE = (0.92, 0.02)  # a pack's pink that may colour it: hue above / below
FACE_TONGUE_NOT_SLOTS = ("skin", "fur", "body", "hair", "shirt", "dress", "coat", "cheek", "blush")
FACE_TONGUE_DE = 18.0  # least CIELAB distance from what it lies on
FACE_TONGUE_WIDTH = (0.55, 0.13, 0.24)  # x the mouth's width, at least, at most
FACE_TONGUE_LENGTH = (0.3, 0.55, 2.5, 1.9)  # at least, at most, at most x its own width (from the side, the front)
FACE_TONGUE_OVER = 0.6  # x its width: hangs at least this far out of the open mouth
FACE_TONGUE_PAST = 0.12  # seen from the side it is long enough to pass the snout by this
FACE_TONGUE_LEAN = 35.0  # seen from the side: degrees forward of straight down
FACE_TONGUE_FRONT_SHARE = 0.17  # a rig without views: mouth this near the head's middle (x its width) = from the front
FACE_TONGUE_ROOT = 0.35  # its root, x the mouth's width behind the front corner
FACE_TONGUE_DEPTH = 0.45  # ... and down the opening
FACE_TONGUE_EDGE = 0.55  # its edge line x the mouth's line
FACE_TONGUE_SLIDE_SECONDS = 0.12
FACE_TONGUE_LEAST = 0.15
# old face-element state names (saved expressions, define) -> contract drawings
FACE_STATE_ALIASES = {"eyes": {"wink_l": "open", "wink_r": "open"},
                      "brows": {"up": "raised", "angry": "frown", "none": "neutral"},
                      "mouth": {"flat": "neutral", "open_smile": "grin", "smirk": "smile", "wobble": "frown",
                                "rest": "neutral"}}
# The face element (rig_face) also takes the rig contract's drawing names
FACE_ELEMENT_ALIASES = {"mouth": {"neutral": "flat", "open": "open_smile"}, "brows": {"frown": "angry"}}
FACE_LOOK_PUPIL_REACH = 0.35  # pupil travel (x the eye's drawn height) at look 1
FACE_LOOK_EYE_REACH = 0.3  # no pupil part: the eye itself moves this far in its socket
FACE_LOOK_NEAR = 2.0  # look_at: a target nearer than this x the head height looks less far
FACE_ASSET_KINDS = ("character", "creature")  # asset kinds that must draw the face contract
# minimum drawings per template (each required view); visemes map onto these (FACE_VISEME_MOUTH +
# FACE_FALLBACK)
FACE_MINIMUM = {"default": {"eyes": ("open", "closed"), "mouth": ("neutral", "smile", "open")},
                "bird": {"eyes": ("open", "closed"), "mouth": ("neutral", "smile", "open")},
                "fish": {"eyes": ("open", "closed"), "mouth": ("neutral", "open")}}
# A beak's smile drawing: the gape this many degrees open, both halves turned up by the second (the tip lifts:
# an upturned, slightly open beak instead of falling back to neutral)
FACE_BEAK_SMILE = (9.0, 7.0)
FACE_SHEET_EXPRESSIONS = ("neutral", "happy", "sad", "angry", "surprised", "smug")  # check sheet Face row
FACE_SHEET_LINE = "Hello, how are you?"  # check sheet lip-sync strip line
FACE_SHEET_STRIP_FRAMES = 8
FACE_MOUTH_MIN_DEFAULT = {"width": 0.045, "line": 0.009, "width_head": 0.12, "line_head": 0.03,
                          "ink_lightness": 0.5}
# ──  endpoint secrets never stored per session row ── header names (lower-cased) holding a credential; any
# name containing one of these marks counts. Session rows keep only the rest (sessions.headers); auth is
# resolved from the bound endpoint at call time.
SECRET_HEADER_MARKS = ("authorization", "api-key", "apikey", "api_key", "token", "secret", "cookie", "password",
                       "credential")
# Reviewer verdicts kept per (chat, user message, call shape)
REVIEW_VERDICT_CACHE_MAX = 512
# Each of Lookout's own tool results: head + tail + spill path past this
LOOKOUT_TOOL_RESULT_CHARS = 24000
# Cloud metadata services; refused by every outbound URL policy (src/trust/net_class.py)
METADATA_HOSTNAMES = frozenset({"metadata", "metadata.google.internal", "instance-data",
                                "instance-data.ec2.internal", "metadata.azure.internal"})
METADATA_ADDRESSES = frozenset({"169.254.169.254", "fd00:ec2::254", "100.100.100.200"})
# ──  overnight GPU queue (src/overnight/) ──
OVERNIGHT_QUEUE_FILE = os.path.join(DATA_DIR, "overnight_queue.json")
OVERNIGHT_PODCAST_DIR = os.path.join(DATA_DIR, "overnight_podcast")  # <owner key>/<item id>.<ext> + work/
OVERNIGHT_JOB_KINDS = {  # kind -> (label, what it needs: a model role or "tts" / "stt" / "embeddings")
    "automation_run": ("Automation run", "automation"),  # an automation set to run in the overnight window
    "podcast": ("Reading list to podcast", "tts"),
    "transcribe": ("Transcribe audio files", "stt"),
    "reembed": ("Re-embed after an embedding model change", "embeddings"),
}
OVERNIGHT_ENQUEUE_TIME = "00:00"  # built-in overnight automations join the queue at this time of their day
OVERNIGHT_JOB_STATES = ("queued", "running", "paused", "done", "failed", "cancelled")
OVERNIGHT_OPEN_STATES = ("queued", "running", "paused")
OVERNIGHT_CREATORS = ("user", "automation", "agent", "system")
OVERNIGHT_PRIORITY_MIN, OVERNIGHT_PRIORITY_MAX, OVERNIGHT_PRIORITY_DEFAULT = 1, 9, 5  # higher runs first
OVERNIGHT_TICK_SECONDS = 15.0  # worker: how often it checks idle / window when nothing runs
OVERNIGHT_WATCH_SECONDS = 1.0  # while a job runs: how often it looks for the user
OVERNIGHT_MAX_OPEN_JOBS = 200  # queued + paused + running, per owner
OVERNIGHT_KEEP_FINISHED = 100  # finished jobs kept per owner (newest)
OVERNIGHT_ATTEMPTS_MAX = 3  # a job that errors this often fails (a pause is no attempt)
OVERNIGHT_PAYLOAD_MAX_CHARS = 4000  # enqueue payload, as JSON
OVERNIGHT_RESULTS_MAX = 50  # result links kept per job
OVERNIGHT_PODCAST_MAX_ITEMS = 200  # reading-list entries per owner
OVERNIGHT_PODCAST_FEED_ITEMS = 50  # newest episodes in the feed
OVERNIGHT_PODCAST_TEXT_MAX_CHARS = 60000  # article text read aloud (longer: cut, said in the episode notes)
OVERNIGHT_PODCAST_CHUNK_CHARS = 900  # one TTS call (<= TTS_TEXT_MAX_CHARS), split at sentence ends
OVERNIGHT_PODCAST_TITLE_CHARS = 200
OVERNIGHT_CAPTION_MAX_TOKENS = 700
OVERNIGHT_CAPTION_TIMEOUT_SECONDS = 180.0
OVERNIGHT_CAPTION_TEXT_MAX_CHARS = 8000  # text read off one photo, kept for search
OVERNIGHT_CAPTION_CHARS = 400
OVERNIGHT_DOCUMENT_TAG = "document"  # ai_tags entry of a photo of a page / receipt / screen of text
OVERNIGHT_AUDIO_EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".webm", ".aac")
OVERNIGHT_TRANSCRIPT_SUFFIX = ".transcript.md"
OVERNIGHT_AUDIO_MAX_BYTES = 200 * 1024 * 1024
OVERNIGHT_TRANSCRIBE_MAX_FILES = 500  # one job, one folder walk
OVERNIGHT_SECOND_PASS_HOURS = 24  # runs since the last second pass, at most this far back
OVERNIGHT_SECOND_PASS_MAX_RUNS = 50
OVERNIGHT_SECOND_PASS_TIMEOUT_SECONDS = 300.0
NOTIFY_SOURCES["overnight"] = "Overnight queue: the morning card of what got done, failed or still waits"
NOTIFY_SOURCE_CHANNELS["overnight"] = "other"
# Project chat context split (src/projects/store.py context_text): app lines = trusted late system row
PROJECT_CONTEXT_APP_LABEL = "project app context"
FORMATS_CONTEXT_LABEL = "formats: writing guides"  # Format chip guides' late system row (src/vault/formats.py)
# Late rows sent whole once, then this while byte-identical to the newest replayed copy
# (src/agent/loop_context.py unchanged_late_rows): metadata source -> what the marker calls it
CONTEXT_UNCHANGED_SOURCES = {PROJECT_CONTEXT_APP_LABEL: "Project context", "project": "Project pages and files",
                             FORMATS_CONTEXT_LABEL: "Writing guides"}
CONTEXT_UNCHANGED_TEXT = "[{what}: unchanged since turn {n}; sent whole there]"
# manage_project actions by effect (src/tools/impl/projects.py, src/trust/capabilities.py)
PROJECT_TOOL_READ_ACTIONS = frozenset({"list", "status", "sections", "timeline", "ideas", "story", "delete_preview"})
PROJECT_TOOL_WRITE_ACTIONS = frozenset({"create", "update_main", "recap", "log", "file_to_wiki", "propose_pull", "link", "tags",
                                        "update_section", "update_card", "move_chats", "change_log", "sort_idea", "keep",
                                        "draft_story", "delete"})
PROJECT_DELETE_PREVIEW_ITEMS = 60  # files manage_project delete_preview names
PROJECT_CARD_FIELDS = ("name", "summary", "size", "size_reason", "stage", "category", "folder", "tags", "progress", "progress_on",
                       "waiting_on", "waiting_since", "priority", "target", "picture")  # manage_project update_card
