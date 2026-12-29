package dev.outis.app.feature.automations

import dev.outis.app.core.network.restoreTrash
import dev.outis.app.core.network.TrashRef
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


/** `{utc, local}` pair (src/automations/routes/automations.py:610 `_time_pair`). */
@Serializable
data class TimePair(val utc: String? = null, val local: String? = null)

/** `last_run_detail` (src/automations/routes/automations.py:738-753). */
@Serializable
data class LastRunDetail(
    val status: String? = null,
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("finished_at") val finishedAt: String? = null,
    @SerialName("duration_ms") val durationMs: Long? = null,
    @SerialName("delivery_status") val deliveryStatus: String? = null,
    val error: String? = null,
    @SerialName("result_preview") val resultPreview: String? = null,
    @SerialName("waiting_reason") val waitingReason: String? = null,
    val dismissed: Boolean = false,
)

/** `health` (src/automations/info.automation_health -> src/automations/scheduler.automation_health); every field optional. */
@Serializable
data class AutomationHealth(
    @SerialName("runs_total_7") val runsTotal7: Int = 0,
    @SerialName("runs_ok_7") val runsOk7: Int = 0,
    @SerialName("last_delivery_failed") val lastDeliveryFailed: Boolean = false,
    val overdue: Boolean = false,
    @SerialName("consecutive_failures") val consecutiveFailures: Int = 0,
)

/** Failure alerts (`alerts` in `_automation_overview`): after N failed runs in a row; [mute] null = not muted. */
@Serializable
data class AlertMute(val mode: String = "", val until: String? = null)

@Serializable
data class AutomationAlerts(
    @SerialName("after_failures") val afterFailures: Int = 1,
    val default: Int = 1,
    @SerialName("is_default") val isDefault: Boolean = true,
    val mute: AlertMute? = null,
)

/**
 * One automation (`_automation_to_dict`, src/automations/routes/automations.py:461-620, plus `_automation_overview` :687-764).
 * Ids are strings (core/database.py:1099).
 */
@Serializable
data class Automation(
    val id: String,
    val name: String? = null,
    val prompt: String? = null,
    @SerialName("automation_type") val automationType: String = "llm",
    val action: String? = null,
    val schedule: String? = null,
    @SerialName("trigger_type") val triggerType: String = "schedule",
    @SerialName("trigger_event") val triggerEvent: String? = null,
    /** Calendar offset minutes, structured filter, time window (src/automations/triggers.py). */
    @SerialName("trigger_offset") val triggerOffset: Int? = null,
    @SerialName("event_filter") val eventFilter: JsonObject? = null,
    @SerialName("trigger_window") val triggerWindow: JsonObject? = null,
    /** event_missing expectation and when it was last met (src/automations/expectations.py). */
    @SerialName("trigger_expect") val triggerExpect: JsonObject? = null,
    @SerialName("expect_last_seen") val expectLastSeen: String? = null,
    /** Folder watch `{folders, settle_seconds, recursive}`; server-said Test (no changes) support. */
    @SerialName("trigger_folder") val triggerFolder: JsonObject? = null,
    @SerialName("can_dry_run") val canDryRun: Boolean? = null,
    /** Run mode and held triggers, as sentences (src/automations/run_modes.py `describe`). */
    @SerialName("run_mode_text") val runModeText: String? = null,
    @SerialName("trigger_batch_text") val triggerBatchText: String? = null,
    @SerialName("next_run") val nextRun: String? = null,
    @SerialName("last_run") val lastRun: String? = null,
    val status: String? = null,
    @SerialName("output_target") val outputTarget: String? = null,
    @SerialName("output_chat_name") val outputChatName: String? = null,
    @SerialName("session_id") val sessionId: String? = null,
    val model: String? = null,
    @SerialName("run_count") val runCount: Int = 0,
    @SerialName("notifications_enabled") val notificationsEnabled: Boolean = true,
    @SerialName("needs_you") val needsYou: Boolean = true,
    @SerialName("is_builtin") val isBuiltin: Boolean = false,
    @SerialName("is_modified") val isModified: Boolean = false,
    /** daily / weekly / custom for a built-in that has the switch, else null. */
    val cadence: String? = null,
    val category: String? = null,
    val tags: List<String> = emptyList(),
    @SerialName("uses_model") val usesModel: Boolean? = null,
    @SerialName("needs_privilege") val needsPrivilege: String? = null,
    val timezone: String? = null,
    @SerialName("schedule_description") val scheduleDescription: String? = null,
    @SerialName("next_runs") val nextRuns: List<TimePair> = emptyList(),
    @SerialName("live_state") val liveState: String? = null,
    @SerialName("last_run_status") val lastRunStatus: String? = null,
    @SerialName("last_run_dismissed") val lastRunDismissed: Boolean = false,
    @SerialName("last_run_result") val lastRunResult: String? = null,
    @SerialName("last_run_detail") val lastRunDetail: LastRunDetail? = null,
    @SerialName("held_call") val heldCall: JsonElement? = null,
    val retired: JsonElement? = null,
    @SerialName("waiting_reason") val waitingReason: String? = null,
    val health: AutomationHealth? = null,
    val alerts: AutomationAlerts? = null,
    @SerialName("created_via") val createdVia: String? = null,
    /** Remembered answers to held calls (src/automations/routes/automations.py:573-574, src/automations/approval_rules.py:327 `public`). */
    @SerialName("approval_rules") val approvalRules: List<ApprovalRule> = emptyList(),
    /** Secret of a webhook trigger (src/automations/routes/automations.py:461-620; null for agent views). */
    @SerialName("webhook_token") val webhookToken: String? = null,
    /** run-output quality (src/automations/output_quality.py, reported.py). */
    @SerialName("self_check") val selfCheck: Boolean = false,
    @SerialName("output_checks") val outputChecks: List<JsonObject> = emptyList(),
    @SerialName("no_repeats") val noRepeats: Boolean = false,
    @SerialName("reported_count") val reportedCount: Int = 0,
    /** Context gathering, replies saved to a wiki page (src/automations/gather.py, reply_note.py). */
    @SerialName("gather_context") val gatherContext: Boolean = false,
    /** What changed on items the user opened, since their last look (core/seen.since_viewed). */
    @SerialName("since_viewed") val sinceViewed: Boolean = false,
    /** Due runs wait in the overnight queue (src/overnight/). */
    val overnight: Boolean = false,
    @SerialName("reply_note") val replyNote: String = "",
    /** Accepted lessons and the current version (src/automations/lessons.py, versions.py). */
    val lessons: List<Lesson> = emptyList(),
    val version: Int? = null,
)

/** One lesson every run follows (src/automations/info.py `normalise_lessons`). */
@Serializable
data class Lesson(val id: String = "", val text: String = "", val at: String? = null, @SerialName("run_id") val runId: String? = null)

/** One remembered approval (src/automations/approval_rules.py:327-337). */
@Serializable
data class ApprovalRule(
    val id: String,
    val decision: String? = null,
    val tool: String? = null,
    val description: String? = null,
    @SerialName("created_at") val createdAt: Double? = null,
    @SerialName("from_run_id") val fromRunId: String? = null,
    val note: String = "",
)

/** The held call as the owner sees it (src/automations/held_calls.py:178-195 `public`). */
@Serializable
data class HeldCall(
    val tool: String = "",
    val command: String = "",
    val reason: String? = null,
    val review: JsonObject? = null,
    @SerialName("held_at") val heldAt: Double? = null,
    val approved: Boolean = false,
    @SerialName("remember_as") val rememberAs: String = "",
    /** Held during a reply on this run: Approve answers that reply again instead of a new run. */
    @SerialName("reply_run_id") val replyRunId: String? = null,
)

/** `GET/POST /api/automations/pause-all` (src/automations/routes/automations.py:1392-1413). */
@Serializable
data class PauseAll(val paused: Boolean = false, @SerialName("can_change") val canChange: Boolean = false)

@Serializable
data class AutomationList(val automations: List<Automation> = emptyList())

/** One run (`_run_to_dict`, src/automations/routes/automations.py:767-787); Activity rows add automation fields (:2735-2760). */
@Serializable
data class AutomationRun(
    val id: String,
    @SerialName("automation_id") val automationId: String? = null,
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("finished_at") val finishedAt: String? = null,
    val status: String? = null,
    val result: String? = null,
    val error: String? = null,
    val model: String? = null,
    val attempt: Int? = null,
    @SerialName("delivery_status") val deliveryStatus: String? = null,
    @SerialName("duration_ms") val durationMs: Long? = null,
    /** JSON text (or object) with `rounds` (core/database.py AutomationRun.steps; web runs.js:93). */
    val steps: JsonElement? = null,
    @SerialName("waiting_reason") val waitingReason: String? = null,
    val warnings: List<JsonElement> = emptyList(),
    /** Activity rows: seen list `activity` state ("new" / null; core/seen.py). */
    @SerialName("seen_state") val seenState: String? = null,
    @SerialName("automation_name") val automationName: String? = null,
    @SerialName("automation_type") val automationType: String? = null,
    @SerialName("session_id") val sessionId: String? = null,
    @SerialName("research_id") val researchId: String? = null,
    @SerialName("tokens_used") val tokensUsed: Long? = null,
    @SerialName("tool_failures") val toolFailures: List<JsonElement> = emptyList(),
    /** Outcome details: `changes`, `record`, `notebook`, `undo`, `fallback_from` (src/automations/routes/automations.py:768-789 `details`). */
    val details: JsonObject? = null,
    @SerialName("ran_model") val ranModel: String? = null,
    @SerialName("output_target") val outputTarget: String? = null,
    val action: String? = null,
    @SerialName("needs_privilege") val needsPrivilege: String? = null,
    /** Test run (no changes, not delivered), the run it replays, stored trigger input (detail only). */
    @SerialName("dry_run") val dryRun: Boolean = false,
    @SerialName("replay_of") val replayOf: String? = null,
    @SerialName("input_count") val inputCount: Int = 0,
    @SerialName("trigger_input") val triggerInput: List<RunInputItem> = emptyList(),
    /** The automation version the run used (src/automations/versions.py). */
    val version: Int? = null,
) {
    /** In Activity New (arrived since you looked, not opened). */
    val isNew: Boolean get() = seenState == "new"
}

/** One stored trigger of a run (event or webhook data; untrusted outside text). */
@Serializable
data class RunInputItem(val kind: String? = null, val at: String? = null, val data: String? = null)

/** `GET /{id}/runs` (src/automations/routes/automations.py:2768-2788). */
@Serializable
data class RunPage(
    val runs: List<AutomationRun> = emptyList(),
    val total: Int = 0,
    val offset: Int = 0,
    @SerialName("has_more") val hasMore: Boolean = false,
)

/** `GET /runs/recent` (src/automations/routes/automations.py:2668-2765). */
@Serializable
data class RecentRuns(
    val runs: List<AutomationRun> = emptyList(),
    @SerialName("has_more") val hasMore: Boolean = false,
    @SerialName("skipped_count") val skippedCount: Int? = null,
    @SerialName("skipped_clearable") val skippedClearable: Int? = null,
)

@Serializable
data class RunDetail(val run: AutomationRun? = null)

/** A delivery choice of `GET /meta/output-targets` `choices` (src/automations/schedule.py:539-570). */
@Serializable
data class DeliveryChoice(
    val value: String,
    val label: String? = null,
    val description: String? = null,
    val available: Boolean = true,
    val reason: String? = null,
)

/** `choices` = the built-in delivery choices; `targets` = what is usable now, incl. MCP send tools (`mcp__...`). */
@Serializable
data class OutputTargets(val choices: List<DeliveryChoice>? = null, val targets: List<DeliveryChoice>? = null)

/** `POST /preview-schedule` (src/automations/routes/automations.py:1308-1340). */
@Serializable
data class SchedulePreview(
    val ok: Boolean = false,
    val error: String? = null,
    val description: String? = null,
    val timezone: String? = null,
    @SerialName("next_runs") val nextRuns: List<TimePair> = emptyList(),
)

/** One waiting wakeup: a `wakeup` status record of `GET /api/status` ([WakeupRecords]; src/app/status.py `wakeup_record`). */
@Serializable
data class Wakeup(
    val id: String,
    @SerialName("session_id") val sessionId: String,
    val chat: String? = null,
    val kind: String? = null,
    val note: String? = null,
    val status: String? = null,
    @SerialName("loop_n") val loopN: Int? = null,
    @SerialName("loop_text") val loopText: String? = null,
    @SerialName("when_text") val whenText: String? = null,
    @SerialName("due_at") val dueAt: String? = null,
    /** The record's own words ("Continues 14:05", "Paused: restart"). */
    val label: String? = null,
)

/** Wakeup rows from status records (pure, JVM-tested): kind `wakeup`, live; chat names from the chats' turn records. */
object WakeupRecords {
    fun from(records: List<dev.outis.app.feature.status.StatusRecord>): List<Wakeup> {
        val chats = records.filter { it.kind == "chat_turn" && it.title.isNotBlank() }.associate { it.id to it.title }
        return records.filter { it.kind == "wakeup" && !it.sessionId.isNullOrBlank() }.map { r ->
            val turns = r.progress.firstOrNull { it.unit == "turns" }
            Wakeup(
                id = r.id,
                sessionId = r.sessionId!!,
                chat = chats[r.sessionId],
                note = r.title.takeIf { it.isNotBlank() },
                status = if (r.state == "paused") "paused" else r.state,
                loopN = turns?.total?.toInt(),
                loopText = r.detail.takeIf { it.isNotBlank() } ?: turns?.label,
                label = r.text(),
            )
        }
    }
}

/** Chat queue item (`GET /api/queue`, view src/agent/chat_queue.py `_view`). */
@Serializable
data class QueueItem(
    val id: String,
    @SerialName("session_id") val sessionId: String,
    val kind: String? = null,
    val chat: String? = null,
    val message: String? = null,
    val status: String? = null,
    @SerialName("status_text") val statusText: String? = null,
    @SerialName("start_text") val startText: String? = null,
    @SerialName("start_kind") val startKind: String? = null,
    @SerialName("start_session_id") val startSessionId: String? = null,
    @SerialName("start_at") val startAt: String? = null,
    val reason: String? = null,
    val result: String? = null,
    val files: Int = 0,
    @SerialName("plan_state") val planState: String? = null,
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("finished_at") val finishedAt: String? = null,
)

/** `state` of `GET /api/queue` (src/agent/chat_queue.py `_state_view`): pause, the queue's start time, the digest time, the last digest. */
@Serializable
data class QueueSwitches(
    val paused: Boolean = false,
    @SerialName("paused_reason") val pausedReason: String? = null,
    @SerialName("hold_clock") val holdClock: String? = null,
    @SerialName("hold_until") val holdUntil: String? = null,
    @SerialName("digest_clock") val digestClock: String? = null,
    @SerialName("last_digest") val lastDigest: QueueDigest? = null,
)

/** `last_digest` (src/agent/chat_queue.py `_digests`): the last digest sent, `{at, title, lines}`. */
@Serializable
data class QueueDigest(val at: String? = null, val title: String = "", val lines: List<String> = emptyList())

@Serializable
data class QueueState(
    val items: List<QueueItem> = emptyList(),
    val recent: List<QueueItem> = emptyList(),
    val state: QueueSwitches = QueueSwitches(),
)

/**
 * One chat-side ending (`GET /api/activity/log`, core/activity_log.py `public`): a helper, goal, plan, research
 * or old project lead run that finished, failed or stopped. Seen id `ev:<id>`.
 */
data class ActivityEvent(
    val id: String,
    val key: String,
    val kind: String,
    val state: String,
    val label: String,
    val title: String,
    val detail: String,
    val href: String,
    val sessionId: String?,
    /** Epoch seconds. */
    val at: Double,
    val seenState: String?,
) {
    val isNew: Boolean get() = seenState == "new"
}

/** `GET /api/activity/log` body: endings newest first, and the Activity New count (runs + endings). */
data class ActivityLog(val events: List<ActivityEvent>, val new: Int)

@Serializable
data class DeleteResult(val ok: Boolean = false, val undo: TrashRef? = null)

/** The common fields the native form edits (AutomationCreate / AutomationUpdate, src/automations/routes/automations.py:57-188). */
data class AutomationDraft(
    val name: String = "",
    val prompt: String = "",
    /** One schedule phrase ("daily 07:30"); blank on edit = keep the current schedule (web: form.js:1633-1636). */
    val scheduleText: String = "daily 09:00",
    val outputTarget: String = "inbox",
    val needsYou: Boolean = true,
    /**
     * Fields the native form does not edit but a new automation carries (a starter's tools, trigger,
     * action, research spec; a Duplicate's copied settings). Sent first on create; the form's fields win.
     */
    val extras: JsonObject? = null,
    /** Where [extras] came from, for the form's note ("Daily brief", "Copy of ..."). */
    val source: String? = null,
)

object AutomationsJson {
    fun list(text: String): List<Automation> = OutisJson.decodeFromString(AutomationList.serializer(), text).automations
    fun automation(text: String): Automation = OutisJson.decodeFromString(Automation.serializer(), text)
    fun runPage(text: String): RunPage = OutisJson.decodeFromString(RunPage.serializer(), text)
    fun recent(text: String): RecentRuns = OutisJson.decodeFromString(RecentRuns.serializer(), text)
    fun queue(text: String): QueueState = OutisJson.decodeFromString(QueueState.serializer(), text)
    fun preview(text: String): SchedulePreview = OutisJson.decodeFromString(SchedulePreview.serializer(), text)
    fun deleteResult(text: String): DeleteResult = OutisJson.decodeFromString(DeleteResult.serializer(), text)
    fun outputs(text: String): OutputTargets = OutisJson.decodeFromString(OutputTargets.serializer(), text)

    /** `GET /api/activity/log` (src/app/routes/activity.py): rows without an id or time are dropped. */
    fun activityLog(text: String): ActivityLog {
        val o = OutisJson.parseToJsonElement(text) as? JsonObject ?: return ActivityLog(emptyList(), 0)
        fun JsonObject.str(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.content
        val events = (o["events"] as? kotlinx.serialization.json.JsonArray).orEmpty().mapNotNull { e ->
            val r = e as? JsonObject ?: return@mapNotNull null
            val id = (r["id"] as? JsonPrimitive)?.content?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
            val at = (r["at"] as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toDoubleOrNull() ?: return@mapNotNull null
            ActivityEvent(
                id = id, key = r.str("key") ?: "ev:$id", kind = r.str("kind").orEmpty(), state = r.str("state").orEmpty(),
                label = r.str("label").orEmpty(), title = r.str("title").orEmpty(), detail = r.str("detail").orEmpty(),
                href = r.str("href").orEmpty(), sessionId = r.str("session_id")?.takeIf { it.isNotBlank() }, at = at,
                seenState = r.str("seen_state"),
            )
        }
        val n = (o["new"] as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toIntOrNull() ?: events.count { it.isNew }
        return ActivityLog(events, n)
    }

    /**
     * Create / update body. On create every field is sent (automation_type llm, schedule trigger);
     * on edit only what the form owns, and `schedule_text` only when typed (keeps an event /
     * webhook trigger or the old schedule). Prompt is left out for non-prompt types.
     */
    fun draftBody(d: AutomationDraft, existing: Automation?): JsonObject = buildJsonObject {
        if (existing == null) {
            d.extras?.forEach { (k, v) -> if (v !is JsonNull) put(k, v) }
            if (d.extras?.containsKey("automation_type") != true) put("automation_type", "llm")
            if (d.extras?.containsKey("trigger_type") != true) put("trigger_type", "schedule")
            if (d.name.isNotBlank()) put("name", d.name.trim())
            put("prompt", d.prompt.trim())
            if (d.scheduleText.isNotBlank()) put("schedule_text", d.scheduleText.trim())
            put("output_target", d.outputTarget)
            put("needs_you", d.needsYou)
        } else {
            if (d.name.isNotBlank()) put("name", d.name.trim())
            if (existing.automationType == "llm" || existing.automationType == "research") put("prompt", d.prompt.trim())
            if (existing.triggerType == "schedule" && d.scheduleText.isNotBlank()) put("schedule_text", d.scheduleText.trim())
            if (d.outputTarget != existing.outputTarget) put("output_target", d.outputTarget)
            if (d.needsYou != existing.needsYou) put("needs_you", d.needsYou)
        }
    }

    /** The held call, or null (also null for the agent view's `{tool, held}` stub). */
    fun held(a: Automation): HeldCall? {
        val h = a.heldCall as? JsonObject ?: return null
        return dev.outis.app.core.ui.attempt { OutisJson.decodeFromJsonElement(HeldCall.serializer(), h) }.getOrNull()
    }

    /** Whether the held call is still waiting (web util.js:168 `needsApproval`). */
    fun heldWaiting(a: Automation): Boolean {
        val h = a.heldCall as? JsonObject ?: return false
        val approved = h["approved"]
        return !(approved is JsonPrimitive && approved !is JsonNull && approved.content == "true")
    }
}

private fun id(s: String) = s.encodeURLPathPart()

/** Endpoint calls for Automations; paths as in static/js/automations/api.js. */
class AutomationsApi(private val api: OutisApi) {
    /** The app client, for shared pieces (the queue's chat picker). */
    internal val outis: OutisApi get() = api

    /** Saved task filters (id, name) for "Tasks as input" (`GET /api/todos/filters`). */
    suspend fun taskFilters(): List<Pair<String, String>> =
        dev.outis.app.feature.tasks.TasksApi(api).filters().map { it.id to it.name }

    /** `GET /api/automations?include_last_run=true` (src/automations/routes/automations.py:1029-1061). */
    suspend fun list(): List<Automation> = api.get("/api/automations", mapOf("include_last_run" to true)).parsed(AutomationsJson::list)

    /** `GET /api/automations/{id}` (src/automations/routes/automations.py:1736-1748). */
    suspend fun get(automationId: String): Automation = api.get("/api/automations/${id(automationId)}").parsed { AutomationsJson.automation(it) }

    /** `POST /api/automations` (src/automations/routes/automations.py:1143-1306); returns the saved automation. */
    suspend fun create(d: AutomationDraft): Automation =
        api.postJson("/api/automations", AutomationsJson.draftBody(d, null)).parsed { AutomationsJson.automation(it) }

    /** `PUT /api/automations/{id}` (src/automations/routes/automations.py:1750-2005). */
    suspend fun update(existing: Automation, d: AutomationDraft): Automation =
        api.putJson("/api/automations/${id(existing.id)}", AutomationsJson.draftBody(d, existing)).parsed { AutomationsJson.automation(it) }

    /** `DELETE /api/automations/{id}`: to the Trash, `{undo:{source,id}}` (src/automations/routes/automations.py:2007-2028). */
    suspend fun delete(automationId: String): DeleteResult = api.delete("/api/automations/${id(automationId)}").parsed { AutomationsJson.deleteResult(it) }

    /** `POST /api/trash/{source}/{id}/restore` (src/data/routes/trash.py:66-72). */
    suspend fun restore(undo: TrashRef) { api.restoreTrash(undo) }

    /** `POST /{id}/pause` / `/{id}/resume` (src/automations/routes/automations.py:2030-2078). */
    suspend fun setEnabled(automationId: String, enabled: Boolean) {
        api.postJson("/api/automations/${id(automationId)}/${if (enabled) "resume" else "pause"}")
    }

    /** `GET /api/automations/{id}` as raw JSON, for Duplicate (copies fields the DTO does not keep). */
    suspend fun getRaw(automationId: String): JsonObject =
        api.get("/api/automations/${id(automationId)}").jsonElement() as JsonObject

    /**
     * `POST /{id}/run` (src/automations/routes/automations.py:2258); 409 when already running or queued. [force] = "Run anyway"
     * (start without waiting for idle; web automations/api.js:48 `?force=true`).
     */
    suspend fun runNow(automationId: String, force: Boolean = false) {
        api.send(io.ktor.http.HttpMethod.Post, "/api/automations/${id(automationId)}/run", params = if (force) mapOf("force" to "true") else emptyMap())
    }

    /** `POST /{id}/dry-run` ("Test (no changes)"); 409 when already running. */
    suspend fun dryRun(automationId: String) { api.postJson("/api/automations/${id(automationId)}/dry-run") }

    /** `POST /runs/{run_id}/rerun {dry_run}`: current instructions on that run's stored trigger input. */
    suspend fun rerun(runId: String, dryRun: Boolean) {
        api.postJson("/api/automations/runs/${id(runId)}/rerun", buildJsonObject { put("dry_run", dryRun) })
    }

    /**
     * Held call answers (src/automations/routes/automations.py:2307-2407): `approve-held` / `deny-held` with
     * `{remember, held_at, via?}` (held_at: refuse when a newer call is held, 409), `dismiss-held`.
     */
    suspend fun approveHeld(automationId: String, remember: Boolean, heldAt: Double?, via: String? = null) {
        api.postJson("/api/automations/${id(automationId)}/approve-held", heldBody(remember, heldAt, via))
    }

    suspend fun denyHeld(automationId: String, remember: Boolean, heldAt: Double?) {
        api.postJson("/api/automations/${id(automationId)}/deny-held", heldBody(remember, heldAt, null))
    }

    suspend fun dismissHeld(automationId: String) { api.postJson("/api/automations/${id(automationId)}/dismiss-held") }

    private fun heldBody(remember: Boolean, heldAt: Double?, via: String?) = buildJsonObject {
        put("remember", remember)
        if (heldAt != null) put("held_at", heldAt)
        if (via != null) put("via", via)
    }

    /** "Always allow for this automation": `POST /{id}/allow-tool {tool}` (src/automations/routes/automations.py:3048). */
    suspend fun allowTool(automationId: String, tool: String) {
        api.postJson("/api/automations/${id(automationId)}/allow-tool", buildJsonObject { put("tool", tool) })
    }

    /** Forget a remembered approval: `DELETE /{id}/approval-rules/{rule_id}` (src/automations/routes/automations.py:2443). */
    suspend fun deleteRule(automationId: String, ruleId: String) { api.delete("/api/automations/${id(automationId)}/approval-rules/${id(ruleId)}") }

    /** `POST /api/automations` with the full form body (web form.js `_payload`); returns the saved automation's JSON text. */
    suspend fun createRaw(body: JsonObject): String = api.postJson("/api/automations", body).bodyAsText()

    /** `PUT /api/automations/{id}` with the form body (src/automations/routes/automations.py:1761). */
    suspend fun updateRaw(automationId: String, body: JsonObject): String = api.putJson("/api/automations/${id(automationId)}", body).bodyAsText()

    /** Adjust: `POST /{id}/adjust {run_id?}` -> `{session_id, created}` (src/automations/adjust.py): the
     * automation's chat, where every turn sees its definition, lessons, versions and recent runs and can edit
     * it; from a run the chat gets a line naming it. Returns the chat id (web automations/actions.js `adjust`). */
    suspend fun adjust(automationId: String, runId: String? = null): String =
        api.postJson("/api/automations/${id(automationId)}/adjust", buildJsonObject { if (!runId.isNullOrBlank()) put("run_id", runId) })
            .jsonOrEmpty().js("session_id").orEmpty()

    /** The paired server's base URL (webhook URLs). */
    suspend fun baseUrl(): String? = api.baseUrlNow()

    /** `GET /pause-all` (src/automations/routes/automations.py:1392). */
    suspend fun pauseAll(): PauseAll = api.get("/api/automations/pause-all").decode(PauseAll.serializer())

    /** `POST /pause-all {paused}`, admin only (src/automations/routes/automations.py:1398-1413). */
    suspend fun setPauseAll(paused: Boolean): PauseAll =
        api.postJson("/api/automations/pause-all", buildJsonObject { put("paused", paused) }).decode(PauseAll.serializer())

    /** The starter catalogue `GET /api/wizards/automation-starters` (src/settings/routes/wizards.py:37, src/automations/starters.py:45). */
    suspend fun starters(): StarterCatalogue =
        api.get("/api/wizards/automation-starters").decode(StarterCatalogue.serializer())

    /** `GET /meta/tool-families` `families` (src/automations/routes/automations.py:2858-2871), for a starter's "Needs ..." badge. */
    suspend fun families(): List<ToolFamily> =
        api.get("/api/automations/meta/tool-families").decode(ToolFamilies.serializer()).families

    /**
     * Starts the automation wizard in chat [sessionId]: `POST /api/wizards/state
     * {session_id, wizard_id: "automation", active: true, starter?, answers?}` (src/settings/routes/wizards.py:47-61),
     * as the web's startChatWizard (static/js/settings/wizards/chatWizard.js:120-145).
     */
    suspend fun startWizard(sessionId: String, starter: String?, answers: JsonObject?) {
        api.postJson("/api/wizards/state", buildJsonObject {
            put("session_id", sessionId)
            put("wizard_id", "automation")
            put("active", true)
            if (starter != null) put("starter", starter)
            if (answers != null) put("answers", answers)
        })
    }

    /** `POST /{id}/stop` (src/automations/routes/automations.py:2450). */
    suspend fun stop(automationId: String) { api.postJson("/api/automations/${id(automationId)}/stop") }

    /** `POST /{id}/dismiss-failure` (src/automations/routes/automations.py:2398). */
    suspend fun dismissFailure(automationId: String) { api.postJson("/api/automations/${id(automationId)}/dismiss-failure") }

    /** `POST /{id}/mute {mode: success|until|off, until?}`: failure alert mute (runs still land in history). */
    suspend fun mute(automationId: String, mode: String, until: String? = null) {
        api.postJson("/api/automations/${id(automationId)}/mute", buildJsonObject {
            put("mode", mode)
            if (until != null) put("until", until)
        })
    }

    /** `POST /{id}/forget-reported`: no repeats memory cleared; how many items it held. */
    suspend fun forgetReported(automationId: String): Int =
        api.postJson("/api/automations/${id(automationId)}/forget-reported").parsed { (OutisJson.parseToJsonElement(it) as? JsonObject).ji("forgot") ?: 0 }

    /** `GET /{id}/runs?offset&limit` (src/automations/routes/automations.py:2768-2788). */
    suspend fun runs(automationId: String, offset: Int, limit: Int = 20): RunPage =
        api.get("/api/automations/${id(automationId)}/runs", mapOf("offset" to offset, "limit" to limit)).parsed { AutomationsJson.runPage(it) }

    /** `GET /runs/recent?limit&max_result_chars[&skipped=false]` (src/automations/routes/automations.py:2679-2777; web automations/api.js `recentRuns`). */
    suspend fun recent(limit: Int = 40, skipped: Boolean = false): RecentRuns = AutomationsJson.recent(
        api.get("/api/automations/runs/recent", buildMap {
            put("limit", limit); put("max_result_chars", 8000)
            if (!skipped) put("skipped", false)
        }).bodyAsText(),
    )

    /** `GET /runs/{run_id}/detail` (src/automations/routes/automations.py:2508-2518). */
    suspend fun run(runId: String): AutomationRun? =
        api.get("/api/automations/runs/${id(runId)}/detail").decode(RunDetail.serializer()).run

    /** `GET /meta/output-targets` `choices` (src/automations/routes/automations.py:2790-2801). */
    suspend fun deliveryChoices(): List<DeliveryChoice> = outputTargets().choices.orEmpty()

    /**
     * A draft saved through the form's Edit: `POST /api/drafts/{id}/resolve {decision: edited, result_id, session_id}`
     * (src/agent/routes/drafts.py; web automations/form.js:1724 `_markDraftSaved`). The server resumes a waiting chat turn itself.
     */
    suspend fun markDraftEdited(draftId: String, automationId: String, sessionId: String) {
        api.postJson("/api/drafts/${id(draftId)}/resolve", buildJsonObject {
            put("decision", "edited"); put("result_id", automationId); put("session_id", sessionId)
        })
    }

    /** `GET /meta/output-targets` -> `{targets, choices}` (src/automations/routes/automations.py:2801-2812). */
    suspend fun outputTargets(): OutputTargets = api.get("/api/automations/meta/output-targets").parsed { AutomationsJson.outputs(it) }

    /** `POST /preview-schedule {schedule}` (src/automations/routes/automations.py:1308-1340). */
    suspend fun preview(text: String): SchedulePreview =
        api.postJson("/api/automations/preview-schedule", buildJsonObject { put("schedule", text) }).parsed { AutomationsJson.preview(it) }

    /** Waiting wakeups: `wakeup` records of `GET /api/status` (src/app/routes/status.py). */
    suspend fun wakeups(): List<Wakeup> = WakeupRecords.from(dev.outis.app.feature.status.StatusApi(api).all())

    /** `POST /api/autonomy/chat/{sid}/wakeups/{wid}/cancel` (src/agent/routes/autonomy.py:88-94). */
    suspend fun cancelWakeup(w: Wakeup) { dev.outis.app.feature.chat.ChatEndpoints(api).cancelWakeup(w.sessionId, w.id) }

    /** `POST .../restore`: Undo of a cancel, within the server's undo window (src/agent/routes/autonomy.py:96-102, src/agent/wakeups.py:622). */
    suspend fun restoreWakeup(w: Wakeup) { dev.outis.app.feature.chat.ChatEndpoints(api).restoreWakeup(w.sessionId, w.id) }

    /** Chat queue (`GET /api/queue`, src/agent/routes/queue.py). */
    suspend fun queue(): QueueState = api.get("/api/queue").parsed { AutomationsJson.queue(it) }

    /** Overnight queue (`GET /api/overnight`, src/overnight/routes.py). */
    suspend fun overnight(): OvernightState = api.get("/api/overnight").parsed { OvernightText.parse(it) }

    /** `POST /api/overnight/jobs/{id}/{pause|resume|cancel}`. */
    suspend fun overnightJob(jobId: String, verb: String) { api.postJson("/api/overnight/jobs/${id(jobId)}/$verb", buildJsonObject { }) }

    /** `POST /api/overnight/jobs/{id}/move {delta}` (-1 up, 1 down). */
    suspend fun moveOvernight(jobId: String, delta: Int) {
        api.postJson("/api/overnight/jobs/${id(jobId)}/move", buildJsonObject { put("delta", delta) })
    }

    /** `POST /api/overnight/pause {paused}`: no job starts while paused. */
    suspend fun pauseOvernight(paused: Boolean) { api.postJson("/api/overnight/pause", buildJsonObject { put("paused", paused) }) }

    /** Reading list + private feed address (`GET /api/overnight/podcast`). */
    suspend fun podcast(): PodcastList = api.get("/api/overnight/podcast").parsed { OvernightText.parsePodcast(it) }

    suspend fun addPodcastLink(url: String) { api.postJson("/api/overnight/podcast", buildJsonObject { put("url", url) }) }

    suspend fun removePodcastLink(itemId: String) { api.delete("/api/overnight/podcast/${id(itemId)}") }

    suspend fun rotatePodcastFeed() { api.postJson("/api/overnight/podcast/rotate", buildJsonObject { }) }

    /** Cancel: a waiting item is removed (`DELETE /api/queue/{id}`), a running one stopped (`POST .../stop`). */
    suspend fun cancelQueued(item: QueueItem) {
        if (item.status == "running") api.postJson("/api/queue/${id(item.id)}/stop", buildJsonObject { })
        else api.delete("/api/queue/${id(item.id)}")
    }

    /** `POST /api/queue/reorder {ids}`: waiting items in this order; returns the listing. */
    suspend fun reorderQueue(ids: List<String>): QueueState =
        api.postJson("/api/queue/reorder", buildJsonObject { put("ids", JsonArray(ids.map { JsonPrimitive(it) })) }).parsed { AutomationsJson.queue(it) }

    /** `PATCH /api/queue/{id} {message, start_kind, ...}`: a waiting item's text and start condition (409 once it left the queue). */
    suspend fun updateQueued(itemId: String, message: String, start: QueueStart) {
        api.patchJson("/api/queue/${id(itemId)}", JsonObject(start.fields() + ("message" to JsonPrimitive(message))))
    }

    /** `POST /api/queue/{id}/run_now` -> `{item, next}`; `next` = it starts after the running one. */
    suspend fun runQueuedNow(itemId: String): Boolean =
        api.postJson("/api/queue/${id(itemId)}/run_now", buildJsonObject { }).jsonOrEmpty().jb("next")

    /** `DELETE /api/queue/{id}`: a finished item off the list. */
    suspend fun removeQueued(itemId: String) { api.delete("/api/queue/${id(itemId)}") }

    /** `POST /api/queue/pause {paused}`: no new item starts while paused. */
    suspend fun pauseQueue(paused: Boolean) { api.postJson("/api/queue/pause", buildJsonObject { put("paused", paused) }) }

    /** `POST /api/queue/hold {clock, tz}` ("" = start at once) / `POST /api/queue/digest {clock, tz}` ("" = when the queue is through). */
    suspend fun queueClock(which: String, clock: String) {
        api.postJson("/api/queue/$which", buildJsonObject { put("clock", clock); put("tz", java.time.ZoneId.systemDefault().id) })
    }

    /**
     * `POST /api/queue {session_id, kind, message, request, start_*}` (composer Send later, web chat/sendLater.js):
     * [kind] `followup` (this chat) or `new` (a chat made for it); [request] the turn's fields (persona, plan state, ...).
     */
    suspend fun addQueued(sessionId: String, kind: String, message: String, request: JsonObject, start: QueueStart): JsonObject =
        api.postJson("/api/queue", JsonObject(start.fields() + mapOf(
            "session_id" to JsonPrimitive(sessionId), "kind" to JsonPrimitive(kind), "message" to JsonPrimitive(message), "request" to request,
        ))).jsonOrEmpty()

    /** Chat-side endings for Activity (`GET /api/activity/log?limit`). */
    suspend fun activityLog(limit: Int = 200): ActivityLog =
        api.get("/api/activity/log", mapOf("limit" to limit)).parsed { AutomationsJson.activityLog(it) }

    /** Seen service (list `activity`: `run:<id>`, `ev:<id>`). */
    val seen: dev.outis.app.core.network.SeenApi get() = dev.outis.app.core.network.SeenApi(api)

    /** Opened: the run / ending leaves New. */
    suspend fun markSeen(vararg ids: String) { seen.mark(dev.outis.app.core.network.Seen.ACTIVITY, ids.toList()) }


    private fun t(automationId: String) = "/api/automations/${id(automationId)}"

    /** "Revert to default": `POST /{id}/revert` (src/automations/routes/automations.py:2091-2141). */
    suspend fun revert(automationId: String) { api.postJson("${t(automationId)}/revert") }

    /** `POST /{id}/cadence {cadence}`: a built-in runs daily or weekly. */
    suspend fun setCadence(automationId: String, cadence: String) {
        api.postJson("${t(automationId)}/cadence", buildJsonObject { put("cadence", cadence) })
    }

    /** "Clear cache": `POST /{id}/clear-cache` -> `{ok, cleared:{table:n}, files?}` (src/automations/routes/automations.py:1468). */
    suspend fun clearCache(automationId: String): JsonObject = api.postJson("${t(automationId)}/clear-cache").jsonOrEmpty()

    /** `POST /{id}/webhook-regenerate` -> `{webhook_token}` (src/automations/routes/automations.py:3156-3170). */
    suspend fun regenerateWebhook(automationId: String): String? = api.postJson("${t(automationId)}/webhook-regenerate").jsonOrEmpty().js("webhook_token")

    /**
     * "Send and run": `POST /{id}/test-payload {body}` (src/automations/routes/automations.py:3011-3046); 202 `{queued, message}`
     * when the automation is busy.
     */
    suspend fun testPayload(automationId: String, body: JsonElement): JsonObject =
        api.postJson("${t(automationId)}/test-payload", buildJsonObject { put("body", body) }).jsonOrEmpty()

    /** `POST /{id}/runs/clear-old {mode: older|keep, value, dry_run}` -> `{count, batch_id}` (src/automations/routes/automations.py:2647-2677). */
    suspend fun clearOldRuns(automationId: String, mode: String, value: Int, dryRun: Boolean): JsonObject =
        api.postJson("${t(automationId)}/runs/clear-old", buildJsonObject { put("mode", mode); put("value", value); put("dry_run", dryRun) }).jsonOrEmpty()

    /** `POST /runs/clear {status: [...]}` -> `{deleted, trashed:[{id,count}]}` (src/automations/routes/automations.py:2599-2633). */
    suspend fun clearRuns(statuses: List<String>): JsonObject = api.postJson("/api/automations/runs/clear", buildJsonObject {
        put("status", kotlinx.serialization.json.JsonArray(statuses.map(::JsonPrimitive)))
    }).jsonOrEmpty()

    /** `DELETE /runs/{id}` / `POST /runs/delete {ids}` (src/automations/routes/automations.py:2500, 2580): finished runs, for good. */
    suspend fun deleteRuns(ids: List<String>) {
        if (ids.size == 1) api.delete("/api/automations/runs/${id(ids[0])}")
        else api.postJson("/api/automations/runs/delete", buildJsonObject { put("ids", kotlinx.serialization.json.JsonArray(ids.map(::JsonPrimitive))) })
    }

    /** `POST /runs/{id}/reply {text}` (src/automations/messages.py): reply to a run's message; the automation answers in its thread. */
    suspend fun reply(runId: String, text: String) {
        api.postJson("/api/automations/runs/${id(runId)}/reply", buildJsonObject { put("text", text) })
    }


    /** `GET /{id}/versions`: `{current, versions: [{number, source_label, at, current, first, runs, changes}]}`. */
    suspend fun versions(automationId: String): JsonObject = api.get("${t(automationId)}/versions").jsonOrEmpty()

    /** `POST /{id}/versions/{n}/rollback`: restores version [n] as a new version. */
    suspend fun rollback(automationId: String, n: Int) { api.postJson("${t(automationId)}/versions/$n/rollback") }

    /** `PUT /{id}` with the whole lessons list; [baseVersion] refuses a stale edit (409). */
    suspend fun setLessons(automationId: String, lessons: List<Lesson>, baseVersion: Int?) {
        api.putJson(t(automationId), QualityText.lessonsBody(lessons, baseVersion))
    }

    /** `POST /runs/{run_id}/feedback {rating, comment, edited}`: `{feedback, proposing}`. */
    suspend fun feedback(runId: String, rating: String?, comment: String, edited: String): JsonObject =
        api.postJson("/api/automations/runs/${id(runId)}/feedback", QualityText.feedbackBody(rating, comment, edited)).jsonOrEmpty()

    /** `POST /{id}/improve`: a proposed rewrite (`before`, `after`, `notes`, `lost`, `base_version`); nothing saved. */
    suspend fun improve(automationId: String): JsonObject =
        api.send(io.ktor.http.HttpMethod.Post, "${t(automationId)}/improve", timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    /** Saves an accepted Improve rewrite as a new version (source "improve"). */
    suspend fun applyImprove(automationId: String, prompt: String, baseVersion: Int?) {
        api.putJson(t(automationId), buildJsonObject {
            put("prompt", prompt); put("version_source", "improve")
            if (baseVersion != null) put("base_version", baseVersion)
        })
    }

    /** `POST /{id}/compare`: two dry runs (current, proposed) on [runId]'s stored input; nothing delivered. */
    suspend fun compare(automationId: String, prompt: String, runId: String?): JsonObject =
        api.postJson("${t(automationId)}/compare", buildJsonObject { put("prompt", prompt); if (runId != null) put("run_id", runId) }).jsonOrEmpty()

    /** `GET /compare/{id}`: `{status, current, candidate}` run views. */
    suspend fun compareJob(compareId: String): JsonObject = api.get("/api/automations/compare/${id(compareId)}").jsonOrEmpty()

    /** Restore several Trash entries of one source (web data/trash.js `_restoreGroups`). */
    suspend fun restoreAll(source: String, ids: List<String>) { ids.forEach { restore(TrashRef(source, it)) } }

    /** What a run changed, resolved: `GET /runs/{id}/changes` (src/automations/routes/automations.py:2531, src/automations/run_changes.py:501 `resolve`). */
    suspend fun runChanges(runId: String): RunChanges = RunLogic.changes(api.get("/api/automations/runs/${id(runId)}/changes").jsonOrEmpty())

    /** Undo this run for a Prompt run: `POST /runs/{id}/undo` -> `{undo, summary}` (src/automations/routes/automations.py:2555, src/automations/run_undo.py). */
    suspend fun undoPromptRun(runId: String): JsonObject = api.postJson("/api/automations/runs/${id(runId)}/undo").jsonOrEmpty().jo("undo") ?: JsonObject(emptyMap())

    /** `POST /runs/{id}/undo {key}`: one journaled change (a file move) of the run. */
    suspend fun undoRunItem(runId: String, key: String): JsonObject =
        api.postJson("/api/automations/runs/${id(runId)}/undo", buildJsonObject { put("key", key) }).jsonOrEmpty().jo("undo") ?: JsonObject(emptyMap())

    /** Notebook run undo `POST /notebook-runs/{id}/undo` -> `{run:{details}}` (src/automations/routes/automations.py:1601). */
    suspend fun undoNotebookRun(runId: String): JsonObject = api.postJson("/api/automations/notebook-runs/${id(runId)}/undo").jsonOrEmpty()

    /** Clean-up run undo `POST /housekeeping-runs/{id}/undo` -> `{run:{record}}` (src/automations/routes/automations.py:1708). */
    suspend fun undoHousekeepingRun(runId: String): JsonObject = api.postJson("/api/automations/housekeeping-runs/${id(runId)}/undo").jsonOrEmpty()

    /** One change of a clean-up run `POST /housekeeping-runs/{id}/undo/{step}` (src/automations/routes/automations.py:1720). */
    suspend fun undoHousekeepingStep(runId: String, step: Int): JsonObject = api.postJson("/api/automations/housekeeping-runs/${id(runId)}/undo/$step").jsonOrEmpty()

    /** One op of an Organise run `POST /housekeeping-runs/{id}/undo-op/{n}` (src/automations/routes/automations.py:1733). */
    suspend fun undoOrganiseOp(runId: String, n: Int): JsonObject = api.postJson("/api/automations/housekeeping-runs/${id(runId)}/undo-op/$n").jsonOrEmpty()

    suspend fun audit(fresh: Boolean): JsonObject = (if (fresh) api.send(io.ktor.http.HttpMethod.Post, "/api/automations/audit", timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS)
        else api.get("/api/automations/audit")).jsonOrEmpty()

    /** "Draft with AI": `POST /parse {description}` -> `{success, draft, message}` (src/automations/routes/automations.py:3173). */
    suspend fun parseDraft(description: String): JsonObject = api.send(io.ktor.http.HttpMethod.Post, "/api/automations/parse", buildJsonObject { put("description", description) },
            timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    /** `POST /test-run[?also_deliver=1]` -> `{automation_id, started}` (src/automations/routes/automations.py:2970-3009). */
    suspend fun testRun(body: JsonObject, alsoDeliver: Boolean): JsonObject = api.send(io.ktor.http.HttpMethod.Post, "/api/automations/test-run", body, params = if (alsoDeliver) mapOf("also_deliver" to "1") else emptyMap()).jsonOrEmpty()

    /** `DELETE /{id}?forever=1`: the test-run vehicle, for good (web automations/api.js `deleteAutomation`). */
    suspend fun deleteForever(automationId: String) { api.send(io.ktor.http.HttpMethod.Delete, t(automationId), params = mapOf("forever" to "1")) }

    /** `GET /meta/form-info` -> `{model:{configured,name}, defaults, retries_enabled}` (src/automations/routes/automations.py:2873-2902). */
    suspend fun formInfo(): JsonObject = api.get("/api/automations/meta/form-info").jsonOrEmpty()

    /** `GET /meta/actions` (src/automations/routes/automations.py:2904-2921). */
    suspend fun actions(): List<ActionMeta> = api.get("/api/automations/meta/actions").jsonOrEmpty().jos("actions").map { a ->
        ActionMeta(
            name = a.js("name").orEmpty(),
            description = a.js("description").orEmpty(),
            usesModel = a.jb("uses_model"),
            options = a.jos("options").map { o -> Triple(o.js("key").orEmpty(), o.js("label").orEmpty(), o.js("help").orEmpty()) },
            defaultOptions = a.jstrs("default_options"),
        )
    }

    /** `GET /meta/events` -> events with their filter fields (src/automations/triggers.py `event_catalogue`). */
    suspend fun events(): List<TriggerEvent> =
        TriggerLogic.parseEvents(api.get("/api/automations/meta/events").jsonOrEmpty().jos("events"))

    /** `GET /meta/personas` -> `[{id, label}]` (src/automations/routes/automations.py:2941-2950). */
    suspend fun personas(): List<Pair<String, String>> =
        api.get("/api/automations/meta/personas").jsonOrEmpty().jos("personas").map { it.js("id").orEmpty() to it.js("label").orEmpty() }

    /** Families with the prompt's self-delivery warnings: `GET /meta/tool-families?prompt&target` (src/automations/routes/automations.py:2858). */
    suspend fun familiesFor(prompt: String?, target: String?): ToolFamilies = api.get("/api/automations/meta/tool-families", buildMap {
            if (prompt != null) put("prompt", prompt)
            if (prompt != null && !target.isNullOrBlank()) put("target", target)
        }).decode(ToolFamilies.serializer())

    /** The model choices: LLM endpoints of `GET /api/models` with their models (web form.js:354 `_fillModels`). */
    suspend fun models(): List<ModelChoice> = api.get("/api/models").jsonOrEmpty().jos("items")
        .filter { (it.js("model_type") ?: "llm") == "llm" && !it.jb("offline") }
        .flatMap { it ->
            val url = it.js("url").orEmpty()
            val group = it.js("endpoint_name") ?: it.js("host") ?: "endpoint"
            (it.jstrs("models") + it.jstrs("models_extra")).distinct().sorted().map { m -> ModelChoice("$url::$m", m, group) }
        }

    /** Enabled email accounts `GET /api/email/accounts` -> (id, label) (web automations/api.js `emailAccounts`). */
    suspend fun emailAccounts(): List<Pair<String, String>> = api.get("/api/email/accounts").jsonOrEmpty().jos("accounts")
        .filter { it["enabled"]?.let { e -> (e as? JsonPrimitive)?.content != "false" } ?: true }
        .map { a ->
            val aid = a.js("id").orEmpty()
            aid to ((a.js("name") ?: a.js("from_address") ?: a.js("imap_user") ?: aid.take(8)) + if (a.jb("is_default")) " (default)" else "")
        }

    /** "Check now": `POST /monitor/test {monitor, automation_id}` -> `{ok, value, length, truncated, changed, error}` (src/automations/routes/automations.py:2152). */
    suspend fun monitorTest(monitor: JsonObject, automationId: String?): JsonObject = api.send(io.ktor.http.HttpMethod.Post, "/api/automations/monitor/test", buildJsonObject {
            put("monitor", monitor)
            if (automationId != null) put("automation_id", automationId) else put("automation_id", JsonNull)
        }, timeoutMs = dev.outis.app.core.network.HttpTimeouts.LONG_CALL_MS).jsonOrEmpty()

    /** "Approve script": `POST /{id}/monitor/approve-script {hash}` -> `{automation}` (src/automations/routes/automations.py:2234). */
    suspend fun approveScript(automationId: String, hash: String): JsonObject = api.postJson("${t(automationId)}/monitor/approve-script", buildJsonObject { put("hash", hash) }).jsonOrEmpty()

    /** Settings values (`GET /api/auth/settings`): the scheduler zone `automation_timezone` and the research spec defaults. */
    suspend fun settings(): JsonObject = api.get("/api/auth/settings").jsonOrEmpty()

    /** Settings specs (`GET /api/auth/settings/specs` `specs`): option lists of the research spec defaults. */
    suspend fun settingsSpecs(): JsonObject = api.get("/api/auth/settings/specs").jsonOrEmpty().jo("specs") ?: JsonObject(emptyMap())

    /** `GET /api/research/presets` (src/research/routes.py:1189). */
    suspend fun researchPresets(): JsonObject = api.get("/api/research/presets").jsonOrEmpty()

    /** `PUT /api/auth/settings`-style write of the shared triage rules (web form.js:1790 posts `/api/auth/settings`). */
    suspend fun saveSetting(key: String, value: String) { api.postJson("/api/auth/settings", buildJsonObject { put(key, value) }) }

    // ── Review for updates (src/automations/routes/review_updates.py; web static/js/agent/reviewUpdates.js) ───

    private fun ru(path: String) = "/api/review-updates$path"

    suspend fun reviewEstimate(type: String): JsonObject = api.get(ru("/estimate"), mapOf("object_type" to type)).jsonOrEmpty()
    suspend fun reviewStart(type: String): JsonObject = api.postJson(ru("/start"), buildJsonObject { put("object_type", type) }).jsonOrEmpty()
    suspend fun reviewLatest(type: String): JsonObject? = api.get(ru("/jobs/latest"), mapOf("object_type" to type)).jsonOrEmpty().jo("job")
    suspend fun reviewJob(jobId: String): JsonObject = api.get(ru("/jobs/${id(jobId)}")).jsonOrEmpty()
    suspend fun reviewCancel(jobId: String): JsonObject = api.postJson(ru("/jobs/${id(jobId)}/cancel")).jsonOrEmpty()
    suspend fun reviewProposals(type: String): List<JsonObject> = api.get(ru("/proposals"), mapOf("object_type" to type)).jsonOrEmpty().jos("proposals")
}
