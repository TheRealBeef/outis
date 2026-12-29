"""Background scheduler for Automation execution.

Entry module: public names live in the submodules below and are re-exported here, so
``from src.automations.scheduler import X`` and ``scheduler.X`` keep working.
- context: per-run state, prompt framing, answer checks, delivery choice, output rows
- watchdog: run timeouts, progress / stall watchdog, run pruning, result records
- outcomes: tool write checks, alerts, retry policy, schedule advance, health
- tools: unattended tools and endpoint, tool / service failure checks
- timing: time zones, next-run computation
- defaults: built-in automations and their seeding (``_DefaultsMixin``)
- lifecycle / execute / agent_run / delivery / control: ``AutomationScheduler`` mixins
Names tests patch on this module (``_utcnow``, ``current_automation_run``, ...) are looked up
through it by the submodules (``_sched.name``), so a patch here reaches every caller.
"""
import asyncio  # noqa: F401
import logging

from src.automations.action_policy import owner_has_admin_automation_privileges  # noqa: F401

from .context import (  # noqa: F401
    AutomationOutput,
    AutomationRunTimeout,
    HOUSEKEEPING_STALL_ACTIONS,
    PUSH_TITLE_MAX_CHARS,
    RUN_DELIVERY_MODES,
    RUN_OUTCOMES,
    UnregisteredEndpointError,
    _ACTIVE_RUN_IDS,
    _ANNOUNCEMENT_MAX_CHARS,
    _ANNOUNCEMENT_RE,
    _AUTOMATION_RUN_HEADER,
    _DATETIME_CONTEXT_PREFIX,
    _DEFAULT_AUTOMATION_PREAMBLE,
    _GATE_FREE_SOURCES,
    _PARTIAL_REASONS,
    _PLACEHOLDER_ANSWERS,
    _RETRYABLE_PARTIAL,
    _RUN_INFO,
    _URL_RE,
    _alert_text,
    _automation_context_text,
    _automation_run_message,
    _background_owner_filter,
    _chain_max_hops,
    _delivery_error_text,
    _is_announcement_only,
    _is_placeholder_answer,
    _is_sft_fixture_owner,
    _json_obj_or_empty,
    _keep_in_automations_folder,
    _new_row,
    _operating_prompt_enabled,
    _partial_reason_text,
    _set_cols,
    _utcnow,
    current_automation_run,
    is_quiet_run,
    note_run_action,
    push_fields,
    run_delivery,
    run_open_link,
    set_run_delivery,
)
from .watchdog import (  # noqa: F401
    _PROGRESS_LOCK,
    _automation_research_spec,
    _clock,
    _idle_timeout_seconds,
    _organise_stall_seconds,
    _pause_all,
    _research_project_runner,
    _research_timeout_seconds,
    _retries_enabled,
    _run_history_limit,
    _run_keep_days,
    _run_timeout_seconds,
    _save_result_record,
    _stall_message,
    _store_run_changes,
    _with_run_timeout,
    _with_run_watchdog,
    _with_stall_watchdog,
    note_run_progress,
    prune_old_runs,
    run_stall_guarded,
)
from .outcomes import (  # noqa: F401
    _SHELL_TOOLS,
    _UNCERTAIN_FAILURE_RE,
    _advance_schedule,
    _api_call_method,
    _app_channel_on,
    _automation_retry_policy,
    _held_approval_data,
    _note_run_health,
    _raw_check_mode,
    _tool_changed_something,
    _tool_may_write,
    _tool_write_uncertain,
    automation_health,
    automation_health_rows,
    is_infra_action,
    once_date_problem,
    parse_retry_delays,
    reset_continuation,
)
from .tools import (  # noqa: F401
    AUTOMATION_DEFAULT_SHELL_TOOLS,
    _STREAM_ERROR_MARK,
    _all_tool_names,
    _continuation_context_message,
    _marked_cut,
    _mcp_servers_in_authority,
    _normalize_chat_endpoint,
    _only_runnable,
    _resolve_unattended_tools,
    _service_failed,
    _tool_failure,
    compose_automation_relevant_tools,
    unattended_tool_entries,
)
from .timing import (  # noqa: F401
    _TZ_ADOPT_LOCK,
    _resolve_automation_timezone,
    recompute_owner_next_runs,
    automation_timezone_for,
    compute_next_run,
    convert_automation_times,
    default_automation_timezone,
    owner_automation_timezone,
    update_settings_converting_automations,
)
from .defaults import (  # noqa: F401
    BUILTIN_CONFIG_FIELDS,
    HOUSEKEEPING_DEFAULTS,
    cadence_of,
    listed,
    set_cadence,
    QUIET_NOOP_ACTIONS,
    _action_authority_failure,
    _builtin_applies,
    _new_builtin_row,
    apply_ticktick_schedule,
    builtin_config_snapshot,
    builtin_defaults_for,
    builtin_start_failure,
    mark_builtin_customized,
    retired_action_info,
    seal_builtin_authority,
    ticktick_cron,
    _DefaultsMixin,
)
from .lifecycle import _LifecycleMixin
from .execute import _ExecuteMixin
from .delivery import _DeliveryMixin
from .agent_run import _AgentRunMixin
from .control import _ControlMixin

logger = logging.getLogger(__name__)


class AutomationScheduler(_LifecycleMixin, _ExecuteMixin, _AgentRunMixin, _DeliveryMixin, _ControlMixin,
                          _DefaultsMixin):
    """Background automation runner; methods live in the mixin modules by concern."""


from core.split_module import install_split_facade  # noqa: E402

install_split_facade(__name__, *(f"{__name__}.{m}" for m in (
    "context", "watchdog", "outcomes", "tools", "timing", "defaults",
    "lifecycle", "execute", "delivery", "agent_run", "control")))
