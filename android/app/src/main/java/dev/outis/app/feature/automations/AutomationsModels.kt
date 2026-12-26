package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.DateText
import java.time.Duration
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Row state, as the web's `automationState` (static/js/automations/util.js:180-190). */
enum class AutomationState(val label: String) {
    RUNNING("Running"), WAITING("Waiting"), APPROVAL("Needs approval"), PAUSED("Paused"),
    DONE("Done"), FAILED("Failed"), ACTIVE("Active"),
}

/** Sort of the list (web automations/index.js:264 `SORTS`). */
enum class AutomationSort(val label: String) { NEXT("Next run"), NAME("Name"), STATE("State") }

/** Mine / Built-in scope chips (web automations/index.js:370-373 `_scopeAutomations`). */
enum class AutomationScope(val label: String) { MINE("Mine"), BUILTIN("Built-in") }

/** Status filter chips (web util.js:198-207; manual "All, Active, Paused, Done, Needs attention"). */
enum class StatusFilter(val label: String) { ALL("All"), ACTIVE("Active"), PAUSED("Paused"), DONE("Done"), ATTENTION("Needs attention") }

object AutomationLogic {
    /** Run status words (web util.js:209-212). */
    val RUN_STATUS_LABELS = mapOf(
        "success" to "Success", "partial" to "Partial", "needs_approval" to "Needs approval", "error" to "Failed",
        "failed" to "Failed", "running" to "Running", "queued" to "Queued", "aborted" to "Stopped", "skipped" to "Skipped",
    )

    fun runStatusLabel(status: String?): String = RUN_STATUS_LABELS[status] ?: (status ?: "")

    fun isBadRun(status: String?): Boolean = status == "error" || status == "failed" || status == "needs_approval"

    /** web util.js:172-177: the last run failed and the failure is not dismissed. */
    fun lastRunFailed(a: Automation): Boolean {
        val st = a.lastRunDetail?.status ?: a.lastRunStatus ?: ""
        val dismissed = a.lastRunDetail?.dismissed ?: a.lastRunDismissed
        return (st == "error" || st == "failed") && !dismissed
    }

    fun state(a: Automation): AutomationState {
        when (a.liveState ?: "idle") {
            "running" -> return AutomationState.RUNNING
            "queued", "waiting_idle" -> return AutomationState.WAITING
        }
        if (AutomationsJson.heldWaiting(a)) return AutomationState.APPROVAL
        return when (a.status?.lowercase()) {
            "paused" -> AutomationState.PAUSED
            "completed" -> AutomationState.DONE
            else -> if (lastRunFailed(a)) AutomationState.FAILED else AutomationState.ACTIVE
        }
    }

    fun matches(a: Automation, f: StatusFilter): Boolean = when (f) {
        StatusFilter.ALL -> true
        StatusFilter.ATTENTION -> state(a).let { it == AutomationState.APPROVAL || it == AutomationState.FAILED } ||
            (a.health?.overdue == true && a.status == "active")
        StatusFilter.PAUSED -> a.status == "paused"
        StatusFilter.DONE -> a.status == "completed"
        StatusFilter.ACTIVE -> a.status == "active"
    }

    /** Type word: Prompt / Research / Action (manual "Type (Prompt / Research / Action)"). */
    fun typeLabel(a: Automation): String = when (a.automationType) {
        "research" -> "Research"
        "action" -> if (a.usesModel == true) "Action (Agent)" else "Action (Script)"
        else -> "Prompt"
    }

    fun triggerText(a: Automation): String = when (a.triggerType) {
        "event" -> TriggerLogic.describeOffset(a.triggerEvent, a.triggerOffset)
            .ifEmpty { if (a.triggerEvent == TriggerLogic.EXPECT_EVENT) TriggerLogic.describeExpect(a.triggerExpect) else "" }
            .ifEmpty { "On event" + (a.triggerEvent?.let { " $it" } ?: "") }
        "webhook" -> "Webhook"
        else -> a.scheduleDescription?.takeIf { it.isNotBlank() } ?: (a.schedule ?: "")
    }

    /** Can Run now / Resume be offered (a retired built-in refuses both, src/automations/routes/automations.py:450-459). */
    fun canStart(a: Automation): Boolean = a.retired == null || a.retired.toString() == "null"

    /** Row second line: type, trigger, next run or "running now", health (web automations/index.js:446-470). */
    fun rowLine(a: Automation, now: Instant): String {
        val parts = mutableListOf(typeLabel(a))
        triggerText(a).takeIf { it.isNotBlank() }?.let(parts::add)
        val next = a.nextRuns.firstOrNull()?.utc ?: a.nextRun
        val st = state(a)
        if (next != null && a.status == "active") relTime(next, now)?.let { parts.add("next $it") }
        else if (st == AutomationState.RUNNING) parts.add("running now")
        val h = a.health
        if (h != null && h.runsTotal7 > 0 && (h.runsOk7 < h.runsTotal7 || h.lastDeliveryFailed)) {
            parts.add("${h.runsOk7}/${h.runsTotal7} ok" + if (h.lastDeliveryFailed) ", delivery failed" else "")
        }
        if (h?.overdue == true && a.status == "active") parts.add("overdue")
        else if (h != null && h.consecutiveFailures > 1) parts.add("${h.consecutiveFailures} failed in a row")
        if (a.createdVia == "agent") parts.add("by assistant")
        if (a.tags.isNotEmpty()) parts.add(a.tags.joinToString(" ") { "#$it" })
        return parts.joinToString(" · ")
    }

    /** "Last run: Failed, 3 h ago" (web automations/index.js:466-468), or null without a run. */
    fun lastRunLine(a: Automation, now: Instant): String? {
        val d = a.lastRunDetail
        val status = d?.status ?: a.lastRunStatus ?: return null
        val at = d?.finishedAt ?: d?.startedAt ?: a.lastRun
        return "Last run: ${runStatusLabel(status)}" + (at?.let { relTime(it, now) }?.let { ", $it" } ?: "")
    }

    /** Mine first (web "My automations"), built-ins after (collapsed "Built-in" group). */
    fun split(all: List<Automation>, filter: StatusFilter): Pair<List<Automation>, List<Automation>> {
        val shown = all.filter { matches(it, filter) }
        return shown.filterNot { it.isBuiltin } to shown.filter { it.isBuiltin }
    }

    fun deliveryText(a: Automation): String {
        val t = a.outputTarget ?: "inbox"
        return when {
            a.outputChatName != null -> "Chat: ${a.outputChatName}"
            t == "inbox" -> "Results"
            t == "session" -> "Automation chat"
            t == "notification" -> "Notify me"
            t.startsWith("email") -> "Email" + t.removePrefix("email").removePrefix(":").let { if (it.isBlank()) " me" else " $it" }
            t == "none" -> "Nowhere"
            t.startsWith("doc:") -> "Document: ${t.removePrefix("doc:")}"
            else -> t
        }
    }

    /** Wakeup row line (web automations/wakeups.js:51): "continues · 3 of 5 left" / "continues after this turn". */
    fun wakeupWhen(w: Wakeup): String =
        if ((w.loopN ?: 0) > 0) "continues · ${w.loopText.orEmpty()}" else "continues ${w.whenText.orEmpty()}".trimEnd()

    fun durationText(ms: Long?): String? {
        if (ms == null || ms < 0) return null
        val s = ms / 1000
        return when {
            s < 1 -> "${ms} ms"
            s < 60 -> "${s} s"
            s < 3600 -> "${s / 60} min ${s % 60} s"
            else -> "${s / 3600} h ${(s % 3600) / 60} min"
        }
    }

    /** Parses a server time: `...Z` (naive UTC + Z, maybe with microseconds) or with an offset. */
    fun parseTime(iso: String): Instant? = dev.outis.app.core.ui.RelTime.parse(iso)

    /** [RelTime] of a server time; null when unreadable. */
    fun relTime(iso: String, now: Instant): String? = parseTime(iso)?.let { dev.outis.app.core.ui.RelTime.of(it, now) }

    /** Absolute local time for a detail line. */
    fun absTime(iso: String, zone: ZoneId = ZoneId.systemDefault()): String =
        parseTime(iso)?.let { DateText.weekdayMonthDay(it.atZone(zone)) + ", " + DateText.time(it.atZone(zone)) } ?: iso

    /** The detail's "Failure alerts" line; null without `alerts` (list rows). */
    fun alertsText(a: Automation): String? {
        val al = a.alerts ?: return null
        val base = if (al.afterFailures > 1) "After ${al.afterFailures} failed runs in a row" else "After a failed run"
        val mute = when (al.mute?.mode) {
            "success" -> " — muted until it works again"
            "until" -> " — muted until " + (al.mute.until?.let { absTime(it) } ?: "later")
            else -> ""
        }
        return base + (if (al.isDefault) " (default)" else "") + mute
    }

    /** A `next_runs` entry in the automation's own zone ("Mon 21 Oct, 09:00"); falls back to the UTC value. */
    fun localTime(p: TimePair): String {
        p.local?.let { l -> attempt { return OffsetDateTime.parse(l).let { DateText.weekdayMonthDay(it) + ", " + DateText.time(it) } } }
        return p.utc?.let { absTime(it) }.orEmpty()
    }

    /** Form check before save (web form.js:1633-1636 "Enter when the automation should run."). */
    fun validate(d: AutomationDraft, existing: Automation?): String? = when {
        (existing?.automationType ?: StarterLogic.automationType(d)) == "llm" && d.prompt.isBlank() -> "Enter a prompt."
        existing == null && StarterLogic.triggerType(d) == "schedule" && d.scheduleText.isBlank() && !StarterLogic.hasSchedule(d) ->
            "Enter when the automation should run."
        else -> null
    }

    /** List categories (web automations/util.js:86 `CATEGORIES`, src/automations/category.CATEGORIES). */
    val CATEGORIES = listOf("Briefings", "Email", "Knowledge", "Monitoring", "Housekeeping", "Sync", "Backups", "Custom")

    /** Built-in action -> category (web automations/util.js:77-84 `CATEGORY_MAP`). */
    private val CATEGORY_MAP = mapOf(
        "housekeeping" to "Housekeeping", "bulk_tidy" to "Housekeeping", "email_assistant" to "Email",
        "learn_sender_signatures" to "Email", "daily_brief" to "Briefings", "consolidate_memory" to "Knowledge",
        "test_skills" to "Knowledge", "audit_skills" to "Knowledge", "notebook_file_chats" to "Knowledge",
        "notebook_file_email" to "Knowledge", "notebook_file_research" to "Knowledge",
        "vault_enrich" to "Knowledge", "organise_tidy" to "Knowledge", "organise_cards" to "Knowledge",
        "organise_harvest" to "Knowledge", "lookout_system_review" to "Monitoring", "watch_feed" to "Monitoring",
        "watch_page" to "Monitoring", "watch_price" to "Monitoring", "watch_release" to "Monitoring",
        "ticktick_sync" to "Sync", "email_starred_tasks" to "Sync", "data_backup" to "Backups", "system_status" to "Monitoring",
        "suggest_automations" to "Housekeeping",
    )

    /** web util.js:93 `categoryFor`. */
    fun categoryFor(a: Automation): String = when {
        a.category != null && a.category in CATEGORIES -> a.category
        a.automationType == "action" && a.action != null -> CATEGORY_MAP[a.action] ?: "Custom"
        else -> "Custom"
    }

    /** web util.js:146 `CACHE_LABELS`: what "Clear cache" clears, by built-in action. */
    private val CACHE_LABELS = mapOf(
        "email_assistant" to "email summaries, reply drafts, translations, calendar cache and tags",
        "learn_sender_signatures" to "sender signatures",
    )

    fun cacheLabel(a: Automation): String? = a.action?.let { CACHE_LABELS[it] }

    /** Rows grouped by category in [CATEGORIES] order, or null when [picked] is set or one category holds all (web automations/index.js:500). */
    fun categoryGroups(items: List<Automation>, picked: String?): List<Pair<String, List<Automation>>>? {
        if (picked != null) return null
        val cats = items.map { categoryFor(it) }.toSet()
        if (cats.size < 2) return null
        val order = { c: String -> CATEGORIES.indexOf(c).let { if (it < 0) CATEGORIES.size else it } }
        return items.groupBy { categoryFor(it) }.toList().sortedBy { order(it.first) }
    }

    /** "Times in Europe/Berlin · now 14:05" (web automations/index.js:256 zone clock). */
    fun zoneClock(zone: String, now: Instant): String {
        val z = attempt { ZoneId.of(zone) }.getOrNull() ?: return "Times in $zone"
        return "Times in $zone · now " + DateText.time(now.atZone(z))
    }

    /** web util.js:135 `searchText`: name, prompt, action, tags. */
    fun matchesSearch(a: Automation, q: String): Boolean {
        val t = q.trim().lowercase()
        if (t.isEmpty()) return true
        return "${a.name.orEmpty()} ${a.prompt.orEmpty()} ${a.action.orEmpty()} ${a.tags.joinToString(" ")}".lowercase().contains(t)
    }

    /** Counts of a facet (category or each tag) over [items], first spelling of a tag wins (web util.js `facetCounts`). */
    fun categoryCounts(items: List<Automation>): Map<String, Int> = items.groupingBy { categoryFor(it) }.eachCount()

    fun tagCounts(items: List<Automation>): Map<String, Int> {
        val out = LinkedHashMap<String, Int>()
        items.flatMap { it.tags }.forEach { t ->
            val key = out.keys.firstOrNull { it.equals(t, ignoreCase = true) } ?: t
            out[key] = (out[key] ?: 0) + 1
        }
        return out
    }

    private val STATE_RANK = mapOf(
        AutomationState.RUNNING to 0, AutomationState.WAITING to 1, AutomationState.APPROVAL to 2, AutomationState.FAILED to 3,
        AutomationState.ACTIVE to 4, AutomationState.PAUSED to 5, AutomationState.DONE to 6,
    )

    /** Sort as web automations/index.js:376-398 `_visibleAutomations`: Next run (default), Name, State. */
    fun sorted(items: List<Automation>, sort: AutomationSort): List<Automation> {
        val byName = compareBy<Automation> { it.name.orEmpty().lowercase() }
        val byState = compareBy<Automation> { STATE_RANK[state(it)] ?: 9 }
        return when (sort) {
            AutomationSort.NAME -> items.sortedWith(byName)
            AutomationSort.STATE -> items.sortedWith(byState.then(byName))
            AutomationSort.NEXT -> items.sortedWith(
                compareBy<Automation> { a ->
                    val n = a.nextRuns.firstOrNull()?.utc ?: (if (a.status == "active") a.nextRun else null)
                    n?.let { parseTime(it)?.toEpochMilli() } ?: Long.MAX_VALUE
                }.then(byState).then(byName),
            )
        }
    }

    /** Readable tool name (web util.js:745 `toolLabel`): "mcp__email__draft_email" -> "Email: draft email". */
    fun toolLabel(name: String?): String {
        val raw = name.orEmpty().trim()
        Regex("""^mcp__([^_](?:.*?[^_])?)__(.+)$""").matchEntire(raw)?.let { m ->
            val server = m.groupValues[1].replace(Regex("[_-]+"), " ").trim()
            return server.replaceFirstChar { it.uppercase() } + ": " + m.groupValues[2].replace('_', ' ').trim()
        }
        return raw.replace('_', ' ').trim().replaceFirstChar { it.uppercase() }
    }

    private fun minify(text: String): String {
        val sb = StringBuilder()
        var inStr = false
        var esc = false
        for (ch in text) {
            if (inStr) {
                sb.append(ch)
                if (esc) esc = false else if (ch == '\\') esc = true else if (ch == '"') inStr = false
            } else if (ch == '"') { inStr = true; sb.append(ch) } else if (!ch.isWhitespace()) sb.append(ch)
        }
        return sb.toString()
    }

    private val FIELD_ORDER = listOf("action", "to", "cc", "bcc", "subject", "title", "url", "path", "command", "body", "content", "text", "message")

    /**
     * Labelled fields of a held call whose content is a plain JSON object (web util.js:716 `heldCallFields`);
     * null when the text is not exactly one JSON object, then the raw call is shown.
     */
    fun heldCallFields(content: String?): List<Pair<String, String>>? {
        val raw = content.orEmpty().trim()
        if (!raw.startsWith("{")) return null
        var obj = attempt { dev.outis.app.core.network.OutisJson.parseToJsonElement(raw) }.getOrNull() as? kotlinx.serialization.json.JsonObject
            ?: return null
        if (obj.toString() != minify(raw)) return null
        val args = obj["arguments"]
        if (obj.size == 1 && args is kotlinx.serialization.json.JsonObject) obj = args
        if (obj.isEmpty()) return null
        return obj.entries.sortedBy { (k, _) -> FIELD_ORDER.indexOf(k).let { if (it < 0) 99 else it } }.map { (k, v) ->
            val label = k.replace('_', ' ').trim().replaceFirstChar { it.uppercase() }.ifEmpty { "(no name)" }
            val value = when {
                v is kotlinx.serialization.json.JsonNull -> ""
                v is kotlinx.serialization.json.JsonPrimitive && v.isString -> v.content
                else -> v.toString()
            }
            label to value
        }
    }

    /** "Approved: send email runs on the next run" / "Needs approval: Send email" (web detail.js:270-272). */
    fun heldTitle(h: HeldCall): String {
        val tool = h.tool.ifBlank { "a tool call" }
        return if (h.approved) "Approved: $tool runs on the next run" else "Needs approval: $tool"
    }

    /** Can a run be retried (web detail.js:772-774). */
    fun canRetry(a: Automation, r: AutomationRun): Boolean {
        val running = r.status == "running" || r.status == "queued"
        return !running && isBadRun(r.status) && r.status != "needs_approval" && a.status != "completed" &&
            a.liveState != "running" && a.liveState != "queued" && canStart(a)
    }

    fun draftFrom(a: Automation): AutomationDraft = AutomationDraft(
        name = a.name.orEmpty(),
        prompt = if (a.automationType == "action") "" else a.prompt.orEmpty(),
        scheduleText = "",
        outputTarget = a.outputTarget ?: "inbox",
        needsYou = a.needsYou,
    )
}

/**
 * `ctx.arg` of the Automations feature: an automation id (`Automation.id`, a string) opens its
 * detail; `run:<run_id>` opens that run (e.g. a Needs-you Automation results link); anything else
 * is ignored; `review:<type>` opens "Review for updates".
 */
sealed interface AutomationsArg {
    data class Open(val automationId: String) : AutomationsArg
    data class Run(val runId: String) : AutomationsArg
    /** `review:<object type>` (Today's Needs-you "review" link, feature/today/TodayModels.kt). */
    data class Review(val type: String) : AutomationsArg
    /** `queue`: the Queue tab (the chat header's "Later" chip). */
    data object Queue : AutomationsArg

    companion object {
        fun parse(arg: String?): AutomationsArg? {
            val a = arg?.trim().orEmpty()
            if (a.isEmpty()) return null
            if (a == "queue") return Queue
            if (a.startsWith("review:")) return Review(a.removePrefix("review:").takeIf { it == "skills" } ?: "automations")
            if (a.startsWith("run:")) return a.removePrefix("run:").takeIf { it.isNotBlank() }?.let(::Run)
            return Open(a)
        }
    }
}
