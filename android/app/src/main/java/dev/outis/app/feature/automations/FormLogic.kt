package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** A form check that names the field to fix (web form.js:1490 `_fieldError`). */
class FormError(message: String, val field: String = "") : Exception(message)

/** Stored reply note target (`note:<page>`) -> the page the form shows. */
fun replyNotePage(target: String?): String = target.orEmpty().let { if (it.startsWith("note:", ignoreCase = true)) it.substring(5) else it }

/** The form's reply note as the API value ("" clears); throws [FormError] when on without a page. */
fun replyNoteTarget(s: FormState): String {
    if (!s.replyNoteOn) return ""
    val page = s.replyNote.trim().replace(Regex("\\s+"), " ")
    if (page.isEmpty()) throw FormError("Enter the wiki page for your replies, e.g. Work log, or turn it off.", "reply_note")
    return "note:$page"
}

/** Change-check kind / mode (web form.js:446-526, AutomationCreate.monitor). */
data class MonitorFields(
    val kind: String = "url",
    val url: String = "",
    val selector: String = "",
    val jsonPath: String = "",
    val regex: String = "",
    val lang: String = "python",
    val script: String = "",
    /** model | output | diff */
    val mode: String = "model",
)

/** Where an answer is saved (web form.js:1244 `_SAVE_MODES`). */
enum class SaveMode(val label: String, val refLabel: String?, val placeholder: String) {
    APPEND("A dated section in a Library document", "Document title", "e.g. Weekly review"),
    NEW("A new Library document per run", null, ""),
    NOTE_DAILY("A section in today's daily note (wiki)", null, ""),
    NOTE_PAGE("A dated section in a wiki page", "Page", "e.g. Briefs/Weekly"),
    NOTE_NEW("A new wiki page per run", "Folder", "e.g. Briefs"),
}

/** One built-in action of `GET /meta/actions` (src/automations/routes/automations.py:2904-2921). */
data class ActionMeta(
    val name: String,
    val description: String = "",
    val usesModel: Boolean = false,
    val options: List<Triple<String, String, String>> = emptyList(),
    val defaultOptions: List<String> = emptyList(),
)

/** One model choice of `GET /api/models` (`<url>::<model>`, web form.js:354 `_fillModels`). */
data class ModelChoice(val key: String, val label: String, val group: String)

/**
 * Everything the native automation form edits (web static/js/automations/form.js `renderForm` / `_payload`).
 * [existing] is the raw automation (`GET /api/automations/{id}`), null for a new one; [source] the raw seed
 * (a starter, Duplicate or AI draft) for a new one.
 */
data class FormState(
    val existing: JsonObject? = null,
    val source: JsonObject? = null,
    val zone: String = "UTC",
    val name: String = "",
    /** "" = Default (only offered for a new automation without a category). */
    val category: String = "",
    val tagsText: String = "",
    val type: String = "llm",
    val prompt: String = "",
    /** "" = Default, else `<endpoint url>::<model>`. */
    val modelKey: String = "",
    val persona: String = "",
    val action: String = "",
    val reminder: String = "",
    val command: String = "",
    /** Ticked options of a merged built-in; null = not shown. */
    val options: Set<String>? = null,
    val actionAccount: String = "",
    val trigger: String = "schedule",
    val scheduleText: String = "daily 09:00",
    val scheduleDirty: Boolean = true,
    val event: String = "",
    val triggerCount: String = "5",
    val countTouched: Boolean = false,
    /** Structured trigger filter, calendar offset, time window (src/automations/triggers.py). */
    val filterMatch: String = "all",
    val conditions: List<Condition> = emptyList(),
    val offsetMinutes: String = "30",
    val offsetBefore: Boolean = true,
    /** Offset unit (m / h / d) and the event_missing expectation (src/automations/triggers.py). */
    val offsetUnit: String = "m",
    val expectWatch: String = "",
    val expectEvery: String = "month",
    val expectAt: String = "09:00",
    val expectDay: String = "1",
    val expectHours: String = "24",
    /** Watched folders of file_added / file_changed (one per line), settle seconds, subfolders. */
    val folders: String = "",
    val settleSeconds: String = "30",
    val folderRecursive: Boolean = false,
    val windowOn: Boolean = false,
    val windowFrom: String = "09:00",
    val windowTo: String = "17:00",
    val windowDays: Set<Int> = (0..6).toSet(),
    /** Run mode, held triggers (event / webhook; [RunModeLogic]). */
    val runMode: RunModeForm = RunModeForm(),
    /** Delivery choice: session, notification, app, email, doc, none, chat, tool. */
    val delivery: String = "inbox",
    /** The stored output target the form opened with (chat:, an MCP tool). */
    val currentTarget: String = "inbox",
    /** The picked MCP send tool (delivery `tool`), seeded from [currentTarget]. */
    val toolPick: String = "",
    val emailTo: String = "",
    val emailAccount: String = "",
    val docMode: SaveMode = SaveMode.APPEND,
    val docRef: String = "",
    val saveToOn: Boolean = false,
    val saveMode: SaveMode = SaveMode.APPEND,
    val saveRef: String = "",
    val notify: Boolean = true,
    val needsYou: Boolean = true,
    val families: Set<String> = emptySet(),
    val famTouched: Boolean = false,
    val famLegacy: Boolean = false,
    /** Exact tools; null = every tool of the ticked families. */
    val tools: Set<String>? = null,
    val hadTools: Boolean = false,
    val outside: String = "review",
    val useMemory: Boolean = false,
    /** Past runs in context (src/automations/messages.py keep_runs): on + how many. */
    val keepRuns: Boolean = false,
    val keepRunsN: String = "",
    /** Highest count the server takes (form-info `defaults.keep_runs_max`); null = not loaded. */
    val keepRunsMax: Int? = null,
    /** Answer check, output checks, no repeats ([QualityLogic]). */
    val quality: QualityForm = QualityForm(),
    /** Related wiki / entities / memories before each run; user replies saved to a wiki page
     * (src/automations/gather.py, reply_note.py). [replyNote] = the page without `note:`. */
    val gatherContext: Boolean = false,
    val sinceViewed: Boolean = false,
    val overnight: Boolean = false,
    val replyNoteOn: Boolean = false,
    val replyNote: String = "",
    /** Saved task filter id whose current tasks go into each run ("" = none); its name for a deleted one. */
    val taskFilter: String = "",
    val taskFilterName: String = "",
    val monitor: MonitorFields = MonitorFields(),
    val spec: Map<String, String> = emptyMap(),
    val hadSpec: Boolean = false,
    val retries: String = "",
    val delays: String = "",
    val hops: String = "",
    val initialRetries: String = "",
    val initialDelays: String = "",
    val initialHops: String = "",
    /** Failure alert after N failed runs in a row (blank = default). */
    val alertAfter: String = "",
    val initialAlertAfter: String = "",
    val thenAutomation: String = "",
)

object FormLogic {
    private val NOT_DELIVERY = Regex("(?:^|_)(?:block|draft|delete|archive|unsubscribe|mark|move|label|spam|remove|cancel|update|edit)(?:_|$)", RegexOption.IGNORE_CASE)

    /** MCP tools that can send a result (web automations/util.js:553 `toolDeliveryTargets`): (value, label). */
    fun toolDeliveryTargets(targets: List<DeliveryChoice>): List<Pair<String, String>> =
        targets.filter { it.value.startsWith("mcp__") && !NOT_DELIVERY.containsMatchIn(it.value.substringAfterLast("__")) }
            .map { it.value to (it.label ?: toolLabel(it.value)) }

    /** `mcp__server__tool` -> "server > tool". */
    fun toolLabel(value: String): String = value.removePrefix("mcp__").replace("__", " > ")

    val TYPES = listOf("llm" to "Prompt", "research" to "Research", "action" to "Action")
    val TRIGGERS = listOf("schedule" to "Schedule", "event" to "Event", "webhook" to "Webhook")
    val COMMAND_ACTIONS = setOf("run_script", "run_local", "ssh_command")
    val EMAIL_ACCOUNT_ACTIONS = setOf("email_assistant")
    val SPEC_KEYS = listOf("preset", "format", "length", "depth", "citation_style")
    val SPEC_LENGTHS = listOf("short" to "Short", "medium" to "Medium", "long" to "Long")
    val SPEC_BUILTIN_LABELS = linkedMapOf(
        "full_report" to "Full report", "classic_report" to "Classic report", "literature_review" to "Literature review",
        "quick_brief" to "Quick brief", "decision_memo" to "Decision memo",
        "compare_options" to "Compare options", "how_to_checklist" to "How-to checklist", "faq" to "FAQ",
        "weekly_digest" to "Weekly digest", "slide_outline" to "Slide outline",
    )

    /** Settings keys of the research spec defaults (static/js/research/specDefaults.js:12). */
    val SPEC_SETTING_KEYS = mapOf("format" to "research_default_format", "depth" to "research_default_depth", "citation_style" to "research_citation_style")

    /** Web util.js:521 `OUTPUT_HELP`. */
    val OUTPUT_HELP = mapOf(
        "inbox" to "The result waits in Automations > Activity (New) until you open it.",
        "session" to "The result goes into the automation's own chat (reply there); also in Activity.",
        "notification" to "Sent on your notification channels (Settings > Notifications); also kept in the run history.",
        "email" to "Emailed through your email account; also kept in the run history.",
        "chat" to "Posted into the chat the automation was set up from; also kept in the run history.",
        "doc" to "Saved to a Library document or a wiki page (a dated section, today's daily note, or a new page per run); also kept in the run history.",
        "none" to "Only the run history.",
        "tool" to "The result is sent with the chosen tool; also kept in the run history.",
    )

    /** Web util.js:517. */
    const val WEBHOOK_DATA_NOTE = "The request body (JSON or text, up to 16 KB) is handed to the run as outside data next to the saved prompt. " +
        "Calls made while it runs are queued for a follow-up run."

    private val EVENT_LABELS = mapOf("todo_completed" to "Task completed (Tasks / TickTick)", "todo_overdue" to "Task overdue (Tasks / TickTick)",
        "todo_moved" to "Task moved to another list or section",
        "todo_starts" to "Before / after a calendar event starts", "todo_ends" to "Before / after a calendar event ends",
        "meter_due" to "A meter reaches its service point (mileage, hours)",
        "entity_date" to "Before / after a dated entity fact (expiry, birthday)", "note_follow_up" to "Before / after a wiki page's follow-up date",
        "event_missing" to "Expected event did not happen", "webhook_received" to "Another automation's webhook was called",
        "file_added" to "A file lands in a watched folder", "file_changed" to "A file in a watched folder changes")
    private val EVENT_GETS = mapOf(
        "email_received" to "the sender, subject, account and folder of each new email",
        "document_created" to "the id and title of each new document",
        "session_created" to "the id and name of each new chat, when known",
        "research_completed" to "the id and question of each finished research report",
        "todo_completed" to "the title, list and tags of each completed task",
        "todo_overdue" to "the title, list, tags and due time of each overdue task",
        "todo_starts" to "the title, list, tags, notes, start and end of the event or task, and the offset",
        "todo_ends" to "the title, list, tags, notes, start and end of the event or task, and the offset",
        "meter_due" to "the entity, meter, unit, current value, service point, what is left and the state (soon or due)",
        "file_added" to "the path, name, type, size and hash of each new file",
        "file_changed" to "the path, name, type, size and hash of each changed file",
    )

    /** Web util.js:472 `eventLabel`. */
    fun eventLabel(e: String): String = EVENT_LABELS[e] ?: e.replace('_', ' ').replaceFirstChar { it.uppercase() }

    /** Web util.js:510 `eventDataNote`. */
    fun eventDataNote(e: String, type: String): String {
        if (type != "llm" && type != "research") return ""
        return EVENT_GETS[e]?.let { "Each run gets $it, as outside data next to the prompt." }
            ?: "Each run gets only the time the events fired (no details about them)."
    }

    fun todoEvent(e: String) = e == "todo_completed" || e == "todo_overdue" || e == "todo_moved" || e in TriggerLogic.CALENDAR_EVENTS
    fun oneEach(e: String) = e == "email_received" || e == "event_missing" || e == "webhook_received" || todoEvent(e) ||
        e in TriggerLogic.FOLDER_EVENTS

    /** Web util.js:662 `actionLabel`. */
    fun actionLabel(name: String): String = if (name == "notify") "Reminder (no AI)" else name.replace('_', ' ').trim().replaceFirstChar { it.uppercase() }

    fun notifiesOnFinish(type: String) = type == "llm" || type == "research"

    fun usesModel(type: String, action: String, actions: List<ActionMeta>): Boolean =
        type == "llm" || type == "research" || actions.firstOrNull { it.name == action }?.usesModel == true

    /** Web util.js:100 `parseTags`. */
    fun parseTags(text: String): List<String> {
        val out = mutableListOf<String>()
        val seen = mutableSetOf<String>()
        text.split(',').forEach { raw ->
            val tag = raw.replace('#', ' ').trim().replace(Regex("\\s+"), " ").take(24)
            if (tag.isNotEmpty() && seen.add(tag.lowercase())) out.add(tag)
        }
        return out
    }

    /** Web util.js:587 `parseEmailTarget`: (enabled, to, accountId). */
    fun parseEmailTarget(output: String?): Triple<Boolean, String, String> {
        val raw = output.orEmpty().trim()
        if (raw.isEmpty()) return Triple(false, "", "")
        if (raw == "email") return Triple(true, "", "")
        if (!raw.startsWith("email:")) {
            return if (Regex("""^[^@\s]+@[^@\s]+\.[^@\s]+$""").matches(raw)) Triple(true, raw, "") else Triple(false, "", "")
        }
        var payload = raw.drop(6).trim()
        var account = ""
        val idx = payload.indexOf("|account=")
        if (idx >= 0) { account = payload.substring(idx + 9).trim(); payload = payload.substring(0, idx).trim() }
        return Triple(true, if (payload.isNotEmpty() && payload != "self") payload else "", account)
    }

    /** Web util.js:600 `buildEmailTarget`. */
    fun buildEmailTarget(to: String, accountId: String): String {
        val t = to.trim()
        val a = accountId.trim()
        val base = "email:${t.ifEmpty { "self" }}"
        return if (a.isNotEmpty()) "$base|account=$a" else if (t.isNotEmpty()) base else "email"
    }

    /** The delivery choice of a stored output target (web form.js:1076 `_choiceFor`). */
    fun choiceFor(target: String?, plain: Set<String>): String {
        val raw = target?.takeIf { it.isNotBlank() } ?: "inbox"
        val low = raw.lowercase()
        return when {
            parseEmailTarget(raw).first -> "email"
            raw.startsWith("chat:") -> "chat"
            low.startsWith("doc:") || low.startsWith("note:") -> "doc"
            raw in plain || raw in setOf("inbox", "session", "notification", "none", "app") -> raw
            else -> "tool"
        }
    }

    /** Web form.js:1252 `_saveMode`. */
    fun saveMode(target: String?): Pair<SaveMode, String> {
        val t = target.orEmpty()
        val low = t.lowercase()
        return when {
            low == "doc:new" -> SaveMode.NEW to ""
            low.startsWith("doc:") -> SaveMode.APPEND to t.drop(4)
            low == "note:daily" -> SaveMode.NOTE_DAILY to ""
            low == "note:new" -> SaveMode.NOTE_NEW to ""
            low.startsWith("note:new:") -> SaveMode.NOTE_NEW to t.drop(9)
            low.startsWith("note:") -> SaveMode.NOTE_PAGE to t.drop(5)
            else -> SaveMode.APPEND to ""
        }
    }

    /** Web form.js:1288 `_docTarget`. */
    fun docTarget(mode: SaveMode, refRaw: String, field: String): String {
        val ref = refRaw.trim()
        return when (mode) {
            SaveMode.NEW -> "doc:new"
            SaveMode.NOTE_DAILY -> "note:daily"
            SaveMode.NOTE_NEW -> if (ref.isNotEmpty()) "note:new:$ref" else "note:new"
            SaveMode.NOTE_PAGE -> if (ref.isEmpty()) throw FormError("Enter the wiki page, e.g. Briefs/Weekly, or pick another way to save.", field) else "note:$ref"
            SaveMode.APPEND -> if (ref.isEmpty()) throw FormError("Enter the Library document title, or pick \"A new Library document per run\".", field) else "doc:$ref"
        }
    }

    /** A JSON prompt config of a built-in (web util.js:607 `promptConfig`). */
    fun promptConfig(prompt: String?): JsonObject =
        attempt { dev.outis.app.core.network.OutisJson.parseToJsonElement(prompt.orEmpty().trim()) as? JsonObject }.getOrNull() ?: JsonObject(emptyMap())

    /** The category shown for a raw automation (web util.js:93 `categoryFor`). */
    fun categoryOf(t: JsonObject?): String {
        val c = t.js("category")
        if (c != null && c in AutomationLogic.CATEGORIES) return c
        return "Custom"
    }

    /**
     * The form opened on [existing] (edit) or on [seed] (a new automation; empty = blank). [zone] is the
     * scheduler timezone; [defaultMaxHops] decides whether a saved hop limit shows as custom.
     */
    fun initial(existing: JsonObject?, seed: JsonObject?, zone: String, defaultMaxHops: Int?): FormState {
        val src = existing ?: seed ?: JsonObject(emptyMap())
        val type = src.js("automation_type") ?: "llm"
        val trigger = src.js("trigger_type") ?: "schedule"
        val z = existing.js("timezone") ?: zone
        val scheduleText = when {
            existing != null -> ScheduleText.fromAutomationText(existing, z)
            seed.js("schedule_text") != null -> seed.js("schedule_text").orEmpty()
            seed.has("schedule") -> ScheduleText.fromDraft(seed)
            else -> "daily 09:00"
        }
        val target = src.js("output_target") ?: "inbox"
        val (emailOn, emailTo, emailAcc) = parseEmailTarget(target)
        val (docMode, docRef) = saveMode(target)
        val saveTo = src.js("save_to").orEmpty()
        val (saveMode, saveRef) = saveMode(saveTo)
        val fam = (src["tool_families"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }
        val toolNames = src.jstrs("tool_names")
        val mon = src.jo("monitor")
        val spec = src.jo("research_spec")
        val retry = existing.jo("retry")
        val retriesCustom = existing != null && !retry.jb("is_default")
        val hops = existing.jo("continuation").ji("max_hops")
        val hopsText = if (existing != null && hops != null && hops != defaultMaxHops) hops.toString() else ""
        val retriesText = if (retriesCustom) retry.ji("max_retries")?.toString().orEmpty() else ""
        val alerts = existing.jo("alerts")
        val alertAfterText = if (existing != null && alerts != null && !alerts.jb("is_default")) alerts.ji("after_failures")?.toString().orEmpty() else ""
        val delaysText = if (retriesCustom) retry.ja("delays").joinToString(", ") { (it as? JsonPrimitive)?.content.orEmpty() } else ""
        val event = src.js("trigger_event").orEmpty()
        val filter = src.jo("event_filter")
        val win = src.jo("trigger_window")
        val expect = src.jo("trigger_expect")
        val folder = src.jo("trigger_folder")
        val action = src.js("action").orEmpty()
        val prompt = src.js("prompt").orEmpty()
        val cfg = promptConfig(if (type == "action") prompt else "")
        return FormState(
            existing = existing,
            source = seed,
            zone = z,
            name = src.js("name").orEmpty(),
            category = if (existing != null || src.js("category") != null) categoryOf(src) else "",
            tagsText = src.jstrs("tags").joinToString(", "),
            type = type,
            prompt = if (type == "action") "" else prompt,
            modelKey = if (!src.js("endpoint_url").isNullOrBlank() && !src.js("model").isNullOrBlank()) "${src.js("endpoint_url")}::${src.js("model")}" else "",
            persona = src.js("character_id").orEmpty().lowercase(),
            action = action,
            reminder = if (action == "notify") prompt else "",
            command = if (action in COMMAND_ACTIONS) prompt else "",
            options = src.jstrs("options_on").takeIf { src.has("options_on") }?.toSet(),
            actionAccount = cfg.js("account_id") ?: cfg.js("email_account_id") ?: "",
            trigger = trigger,
            scheduleText = scheduleText,
            scheduleDirty = existing == null,
            event = event,
            triggerCount = (src.ji("trigger_count") ?: if (oneEach(event)) 1 else 5).toString(),
            filterMatch = if (filter.js("match") == "any") "any" else "all",
            conditions = TriggerLogic.conditionsOf(filter),
            offsetMinutes = (src.ji("trigger_offset")?.let { kotlin.math.abs(it) / (TriggerLogic.UNITS.first { u -> u.first == TriggerLogic.unitFor(event, it) }.third) }
                ?: if (event == "entity_date") 30 else if (event in TriggerLogic.DATE_EVENTS) 0 else 30).toString(),
            offsetBefore = (src.ji("trigger_offset") ?: if (event == "note_follow_up") 0 else -30) < 0,
            offsetUnit = src.ji("trigger_offset")?.let { TriggerLogic.unitFor(event, it) } ?: if (event in TriggerLogic.DATE_EVENTS) "d" else "m",
            expectWatch = expect.js("watch").orEmpty(),
            expectEvery = expect.js("every") ?: "month",
            expectAt = expect.js("at") ?: "09:00",
            expectDay = (expect.ji("day") ?: 1).toString(),
            expectHours = (expect.ji("hours") ?: 24).toString(),
            folders = folder.jstrs("folders").joinToString("\n"),
            settleSeconds = (folder.ji("settle_seconds") ?: TriggerLogic.SETTLE_DEFAULT).toString(),
            folderRecursive = folder.jb("recursive"),
            windowOn = win.has("from"),
            windowFrom = win.js("from") ?: "09:00",
            windowTo = win.js("to") ?: "17:00",
            windowDays = TriggerLogic.windowDays(win),
            runMode = RunModeLogic.from(src),
            delivery = choiceFor(target, emptySet()).let { if ((it == "session" || it == "inbox") && existing.jb("is_builtin")) "none" else it },
            currentTarget = target,
            toolPick = if (target.startsWith("mcp__")) target else "",
            emailTo = if (emailOn) emailTo else "",
            emailAccount = if (emailOn) emailAcc else "",
            docMode = docMode,
            docRef = if (target.lowercase().startsWith("doc:") || target.lowercase().startsWith("note:")) docRef else "",
            saveToOn = saveTo.isNotBlank(),
            saveMode = saveMode,
            saveRef = saveRef,
            notify = !(src["notifications_enabled"] is JsonPrimitive && src.js("notifications_enabled") == "false"),
            needsYou = src.js("needs_you") != "false",
            families = fam.orEmpty().toSet(),
            famTouched = fam != null,
            famLegacy = existing != null && fam == null,
            tools = toolNames.takeIf { it.isNotEmpty() }?.toSet(),
            hadTools = existing != null && toolNames.isNotEmpty(),
            outside = if (src.js("outside_tools") == "refuse") "refuse" else "review",
            useMemory = src.jb("use_memory"),
            keepRuns = (src.js("keep_runs")?.toIntOrNull() ?: 0) > 0,
            keepRunsN = src.js("keep_runs")?.toIntOrNull()?.takeIf { it > 0 }?.toString().orEmpty(),
            quality = QualityLogic.from(src).let { if (existing == null) it.copy(reportedCount = 0) else it },
            gatherContext = src.jb("gather_context"),
            sinceViewed = src.jb("since_viewed"),
            overnight = src.jb("overnight"),
            replyNoteOn = !src.js("reply_note").isNullOrBlank(),
            replyNote = replyNotePage(src.js("reply_note")),
            taskFilter = src.js("task_filter").orEmpty(),
            taskFilterName = src.js("task_filter_name").orEmpty(),
            monitor = MonitorFields(
                kind = mon.js("kind") ?: if (mon.has("script")) "script" else "url",
                url = mon.js("url").orEmpty(),
                selector = mon.js("selector").orEmpty(),
                jsonPath = mon.js("json_path").orEmpty(),
                regex = mon.js("regex").orEmpty(),
                lang = mon.js("lang") ?: "python",
                script = mon.js("script").orEmpty(),
                mode = mon.js("mode")?.takeIf { it == "output" || it == "diff" } ?: "model",
            ),
            spec = spec?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.content?.let { k to it } }?.toMap().orEmpty(),
            hadSpec = existing != null && spec != null && spec.isNotEmpty(),
            retries = retriesText,
            delays = delaysText,
            hops = hopsText,
            initialRetries = retriesText,
            initialDelays = delaysText,
            initialHops = hopsText,
            alertAfter = alertAfterText,
            initialAlertAfter = alertAfterText,
            thenAutomation = existing.js("then_automation_id").orEmpty(),
        )
    }

    /** Every tool name of the ticked families. */
    fun selectedFamilyTools(s: FormState, catalog: List<ToolFamily>): Set<String> =
        catalog.filter { it.id in s.families }.flatMap { f -> f.allTools.map { it.name } }.toSet()

    fun toolOn(s: FormState, name: String) = s.tools == null || name in s.tools

    /** A family box changed: its tools follow it (web form.js:774 `_setFamily`). */
    fun setFamily(s: FormState, catalog: List<ToolFamily>, id: String, on: Boolean): FormState {
        val fams = if (on) s.families + id else s.families - id
        var tools = s.tools
        if (tools != null && on) catalog.firstOrNull { it.id == id }?.let { f -> tools = tools!! + f.allTools.map { it.name } }
        return s.copy(families = fams, tools = tools, famTouched = true)
    }

    /** Tick / untick one exact tool (web form.js:761 `_setTool`). */
    fun setTool(s: FormState, catalog: List<ToolFamily>, name: String, on: Boolean): FormState {
        var tools = (s.tools ?: selectedFamilyTools(s, catalog)).toMutableSet()
        if (on) tools.add(name) else tools.remove(name)
        val fams = s.families.filter { id ->
            val f = catalog.firstOrNull { it.id == id } ?: return@filter true
            f.allTools.any { it.name in tools }
        }.toSet()
        val next = s.copy(families = fams, famTouched = true)
        val all = selectedFamilyTools(next, catalog)
        return next.copy(tools = if (all.all { it in tools }) null else tools)
    }

    /** Ticked families that are not available now (web form.js:802). */
    fun unavailable(s: FormState, catalog: List<ToolFamily>?): List<ToolFamily> =
        if (s.type != "llm" || catalog == null) emptyList() else catalog.filter { it.id in s.families && !it.available }

    /** What a new prompt automation needs that is not set up (web form.js:818 `_needsSetup`). */
    fun needsSetup(s: FormState, catalog: List<ToolFamily>?): List<ToolFamily> {
        val out = unavailable(s, catalog).toMutableList()
        if (s.type != "llm" || catalog == null || s.trigger != "event" || s.event != "email_received") return out
        if (out.any { it.id.startsWith("email") }) return out
        catalog.firstOrNull { it.id.startsWith("email_") && !it.available && it.offline }?.let { out.add(it.copy(label = "Email")) }
        return out
    }

    fun monitorPayload(m: MonitorFields): JsonObject? {
        if (m.kind == "script") {
            if (m.script.isBlank()) return null
            return buildJsonObject {
                put("kind", "script"); put("lang", m.lang.ifBlank { "python" }); put("script", m.script)
                if (m.mode != "model") put("mode", m.mode)
            }
        }
        val url = m.url.trim()
        if (url.isEmpty()) return null
        return buildJsonObject {
            put("kind", "url"); put("url", url)
            if (m.mode != "model") put("mode", m.mode)
            if (m.selector.isNotBlank()) put("selector", m.selector.trim())
            if (m.jsonPath.isNotBlank()) put("json_path", m.jsonPath.trim())
            if (m.regex.isNotBlank()) put("regex", m.regex.trim())
        }
    }

    /** Keep-runs limits from form-info `defaults` (`keep_runs`, `keep_runs_max`); blank count takes the default. */
    fun withKeepRuns(s: FormState, defaults: JsonObject?): FormState {
        val def = defaults.ji("keep_runs")
        return s.copy(keepRunsMax = defaults.ji("keep_runs_max"),
            keepRunsN = s.keepRunsN.ifBlank { def?.toString().orEmpty() })
    }

    private fun whole(text: String, label: String, lo: Int, hi: Int, field: String): Int {
        val n = text.trim().toIntOrNull()
        if (n == null || n < lo || n > hi) throw FormError("$label must be a whole number from $lo to $hi.", field)
        return n
    }

    /**
     * The save body (web form.js:1540 `_payload`). [catalog] null = the family list has not loaded
     * (nothing about tools is sent); [actions] the action list (null = still loading). [skipDelivery]:
     * a test run that is not delivered leaves the delivery out.
     */
    fun payload(
        s: FormState,
        catalog: List<ToolFamily>?,
        actions: List<ActionMeta>?,
        modelsLoaded: Boolean,
        personasLoaded: Boolean,
        deliveryLoaded: Boolean,
        skipDelivery: Boolean = false,
    ): JsonObject {
        val ex = s.existing
        val out = LinkedHashMap<String, JsonElement>()
        out["automation_type"] = JsonPrimitive(s.type)
        out["trigger_type"] = JsonPrimitive(s.trigger)
        s.name.trim().takeIf { it.isNotEmpty() }?.let { out["name"] = JsonPrimitive(it) }
        if (s.category.isNotEmpty() && !ex.jb("is_builtin") && (ex == null || s.category != categoryOf(ex))) out["category"] = JsonPrimitive(s.category)
        val tags = parseTags(s.tagsText)
        if (tags.size > 8) throw FormError("At most 8 tags.", "tags")
        val hadTags = (ex ?: s.source).jstrs("tags")
        if (tags.isNotEmpty() || hadTags.isNotEmpty()) out["tags"] = JsonArray(tags.map(::JsonPrimitive))
        if (s.type == "llm" || s.type == "research") {
            val prompt = s.prompt.trim()
            if (prompt.isEmpty()) throw FormError(if (s.type == "research") "Enter a research question." else "Enter a prompt.", "prompt")
            out["prompt"] = JsonPrimitive(prompt)
            if (s.type == "llm") { if (personasLoaded || ex == null) out["character_id"] = JsonPrimitive(s.persona) } else out["character_id"] = JsonPrimitive("")
        } else {
            if (actions == null) throw FormError("The action list is still loading.")
            if (s.action.isEmpty()) throw FormError("Pick an action.", "action")
            out["action"] = JsonPrimitive(s.action)
            out["character_id"] = JsonPrimitive("")
            val meta = actions.firstOrNull { it.name == s.action }
            when {
                s.action == "notify" -> {
                    val text = s.reminder.trim()
                    if (text.isEmpty()) throw FormError("Enter the reminder text.", "reminder")
                    out["prompt"] = JsonPrimitive(text)
                }
                s.action in COMMAND_ACTIONS -> out["prompt"] = JsonPrimitive(s.command)
                (meta?.options?.isNotEmpty() == true) || s.action in EMAIL_ACCOUNT_ACTIONS -> {
                    val cfg = LinkedHashMap<String, JsonElement>()
                    if (meta != null && meta.options.isNotEmpty()) {
                        val on = s.options ?: meta.defaultOptions.toSet()
                        val steps = meta.options.map { it.first }.filter { it in on }
                        if (steps.joinToString(",") != meta.defaultOptions.joinToString(",")) {
                            cfg["steps"] = JsonArray(steps.map(::JsonPrimitive))
                            cfg["options_seen"] = JsonArray(meta.options.map { JsonPrimitive(it.first) })
                        }
                    }
                    if (s.action in EMAIL_ACCOUNT_ACTIONS && s.actionAccount.isNotBlank()) cfg["account_id"] = JsonPrimitive(s.actionAccount)
                    out["prompt"] = JsonPrimitive(if (cfg.isEmpty()) "" else JsonObject(cfg).toString())
                }
            }
        }
        if (usesModel(s.type, s.action, actions.orEmpty()) && modelsLoaded) {
            val i = s.modelKey.indexOf("::")
            out["endpoint_url"] = JsonPrimitive(if (i > 0) s.modelKey.substring(0, i) else "")
            out["model"] = JsonPrimitive(if (i > 0) s.modelKey.substring(i + 2) else "")
        } else if (ex == null && !s.source.js("model").isNullOrBlank() && !s.source.js("endpoint_url").isNullOrBlank()) {
            out["endpoint_url"] = JsonPrimitive(s.source.js("endpoint_url")); out["model"] = JsonPrimitive(s.source.js("model"))
        }
        if (s.type == "llm") {
            if (catalog != null && (ex == null || s.famTouched || !s.famLegacy)) {
                out["tool_families"] = JsonArray(s.families.map(::JsonPrimitive))
                if (s.tools != null) {
                    val allowed = selectedFamilyTools(s, catalog)
                    val names = s.tools.filter { it in allowed }
                    if (names.isEmpty() && s.families.isNotEmpty()) throw FormError("Pick at least one tool, or untick its group.", "families")
                    out["tool_names"] = JsonArray((if (names.size < allowed.size) names else emptyList()).map(::JsonPrimitive))
                } else if (s.hadTools) out["tool_names"] = JsonArray(emptyList())
            }
            out["outside_tools"] = JsonPrimitive(s.outside)
            out["use_memory"] = JsonPrimitive(s.useMemory)
            out["keep_runs"] = when {
                !s.keepRuns -> JsonPrimitive(0)
                s.keepRunsN.isBlank() -> JsonPrimitive(true)
                else -> JsonPrimitive(whole(s.keepRunsN, "Past runs kept", 1, s.keepRunsMax ?: Int.MAX_VALUE, "keep_runs"))
            }
            out.putAll(QualityLogic.payload(s.quality))
            out["gather_context"] = JsonPrimitive(s.gatherContext)
            out["since_viewed"] = JsonPrimitive(s.sinceViewed)
            out["overnight"] = JsonPrimitive(s.overnight)
            out["reply_note"] = JsonPrimitive(replyNoteTarget(s))
            if (s.taskFilter.isNotEmpty() || !ex.js("task_filter").isNullOrEmpty()) out["task_filter"] = JsonPrimitive(s.taskFilter)
            val mon = monitorPayload(s.monitor)
            if (mon != null || ex.has("monitor")) out["monitor"] = mon ?: JsonNull
        }
        if (s.type == "research") {
            val spec = s.spec.filterValues { it.isNotBlank() }
            if (spec.isNotEmpty() || s.hadSpec) out["research_spec"] = if (spec.isEmpty()) JsonNull else JsonObject(spec.mapValues { JsonPrimitive(it.value) })
        }
        when (s.trigger) {
            "schedule" -> if (s.scheduleDirty || ex == null) {
                val text = s.scheduleText.trim()
                if (text.isEmpty()) throw FormError("Enter when the automation should run.", "schedule")
                out["schedule_text"] = JsonPrimitive(text)
            }
            "webhook" -> {
                out["trigger_window"] = TriggerLogic.windowJson(s.windowOn, s.windowFrom, s.windowTo, s.windowDays) ?: JsonNull
                out.putAll(RunModeLogic.payload(s.runMode))
            }
            "event" -> {
                if (s.event.isEmpty()) throw FormError("Pick an event.", "event")
                out["trigger_event"] = JsonPrimitive(s.event)
                out["trigger_count"] = JsonPrimitive(whole(s.triggerCount, "\"Run after every\"", 1, 1000, "count"))
                out["event_filter"] = TriggerLogic.filterJson(s.filterMatch, s.conditions) ?: JsonNull
                if (s.event in TriggerLogic.CALENDAR_EVENTS) out["trigger_offset"] = JsonPrimitive(TriggerLogic.offsetMinutes(s.offsetMinutes, s.offsetBefore, s.offsetUnit, s.event))
                if (s.event == TriggerLogic.EXPECT_EVENT) out["trigger_expect"] = TriggerLogic.expectJson(s.expectWatch, s.expectEvery, s.expectAt, s.expectDay, s.expectHours)
                if (s.event in TriggerLogic.FOLDER_EVENTS) out["trigger_folder"] = TriggerLogic.folderJson(s.folders, s.settleSeconds, s.folderRecursive)
                out["trigger_window"] = TriggerLogic.windowJson(s.windowOn, s.windowFrom, s.windowTo, s.windowDays) ?: JsonNull
                out.putAll(RunModeLogic.payload(s.runMode))
            }
        }
        if (deliveryLoaded && !skipDelivery) {
            out["output_target"] = JsonPrimitive(
                when (s.delivery) {
                    "email" -> buildEmailTarget(s.emailTo, s.emailAccount)
                    "tool" -> s.toolPick.ifEmpty { s.currentTarget.takeIf { it.startsWith("mcp__") } }
                        ?: throw FormError("Pick the tool that sends the result.", "tool")
                    "chat" -> s.currentTarget
                    "doc" -> docTarget(s.docMode, s.docRef, "doc")
                    else -> s.delivery
                },
            )
            val next = if (s.saveToOn && s.delivery != "doc") docTarget(s.saveMode, s.saveRef, "saveTo") else ""
            if (next.isNotEmpty() || !ex.js("save_to").isNullOrEmpty()) out["save_to"] = JsonPrimitive(next)
        } else if (ex == null && !skipDelivery) {
            out["output_target"] = JsonPrimitive("inbox")
        }
        if (notifiesOnFinish(s.type)) out["notifications_enabled"] = JsonPrimitive(if (s.delivery == "notification") true else s.notify)
        out["needs_you"] = JsonPrimitive(s.needsYou)
        out["then_automation_id"] = JsonPrimitive(s.thenAutomation)
        fun limit(now: String, initial: String, parse: (String) -> JsonElement): JsonElement? {
            if (now.trim() == initial.trim()) return null
            return if (now.isBlank()) JsonNull else parse(now.trim())
        }
        limit(s.retries, s.initialRetries) { JsonPrimitive(whole(it, "Retries on failure", 0, 10, "retries")) }
            ?.let { if (ex != null || it !is JsonNull) out["max_retries"] = it }
        limit(s.delays, s.initialDelays) { JsonPrimitive(it) }?.let { if (ex != null || it !is JsonNull) out["retry_delays_min"] = it }
        limit(s.hops, s.initialHops) { JsonPrimitive(whole(it, "Max follow-up runs", 1, 100, "hops")) }
            ?.let { if (ex != null || it !is JsonNull) out["max_hops"] = it }
        limit(s.alertAfter, s.initialAlertAfter) { JsonPrimitive(whole(it, "Alert after failed runs", 1, 20, "alertAfter")) }
            ?.let { if (ex != null || it !is JsonNull) out["alert_after_failures"] = it }
        return JsonObject(out)
    }

    /** The draft as a `POST /test-run` body (web form.js:1841 `_testBody`): an edited automation merged under it. */
    fun testBody(payload: JsonObject, existing: JsonObject?, alsoDeliver: Boolean): JsonObject {
        val body = LinkedHashMap<String, JsonElement>()
        if (existing != null) {
            listOf("name", "prompt", "automation_type", "action", "model", "endpoint_url", "output_target", "character_id", "outside_tools")
                .forEach { k -> existing.js(k)?.takeIf { it.isNotEmpty() }?.let { body[k] = JsonPrimitive(it) } }
            body["use_memory"] = JsonPrimitive(existing.jb("use_memory"))
            existing["notifications_enabled"]?.let { body["notifications_enabled"] = it }
            (existing["tool_families"] as? JsonArray)?.let { body["tool_families"] = it }
            (existing["tool_names"] as? JsonArray)?.takeIf { it.isNotEmpty() }?.let { body["tool_names"] = it }
            if (existing.js("automation_type") == "research") existing.jo("research_spec")?.let { body["research_spec"] = it }
        }
        body.putAll(payload)
        listOf("then_automation_id", "schedule_text", "trigger_event", "trigger_count", "event_filter", "trigger_window", "trigger_offset", "trigger_expect", "trigger_folder", "run_mode", "trigger_batch", "retry_delays_min", "max_hops").forEach(body::remove)
        body["trigger_type"] = JsonPrimitive("webhook")
        body["max_retries"] = JsonPrimitive(0)
        if ((body["tool_names"] as? JsonArray)?.isEmpty() == true) body.remove("tool_names")
        val target = body.js("output_target")
        if (!alsoDeliver || target.isNullOrEmpty() || target == "session" || target == "inbox") body["output_target"] = JsonPrimitive("none")
        if (!alsoDeliver) body.remove("save_to")
        return JsonObject(body)
    }

    private fun Map<String, JsonElement>.js(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content

    /** A seed for the form from a starter / Duplicate draft ([AutomationDraft.extras] plus the form fields). */
    fun seedOf(d: AutomationDraft): JsonObject {
        val m = LinkedHashMap<String, JsonElement>()
        d.extras?.forEach { (k, v) -> if (v !is JsonNull) m[k] = v }
        if (d.name.isNotBlank()) m["name"] = JsonPrimitive(d.name)
        if (d.prompt.isNotBlank()) m["prompt"] = JsonPrimitive(d.prompt)
        if (d.scheduleText.isNotBlank()) m["schedule_text"] = JsonPrimitive(d.scheduleText)
        m["output_target"] = JsonPrimitive(d.outputTarget)
        m["needs_you"] = JsonPrimitive(d.needsYou)
        return JsonObject(m)
    }

    /** An AI draft of `POST /parse` as a seed (web form.js:1474: `schedule_text` from its schedule fields). */
    fun seedOfParse(draft: JsonObject): JsonObject = JsonObject(draft + ("schedule_text" to JsonPrimitive(ScheduleText.fromDraft(draft))))

    /**
     * An update draft's form (web automations/index.js:1080-1097 `_openDraftForm`): the automation's current values with only the
     * fields the draft changes ([changes]) taken from [seed]; `id` stays the automation's.
     */
    fun overlayDraft(current: JsonObject, seed: JsonObject, changes: List<String>): JsonObject {
        val m = LinkedHashMap<String, JsonElement>(current)
        changes.forEach { k -> if (k != "id" && seed.containsKey(k)) m[k] = seed[k]!! }
        current["id"]?.let { m["id"] = it }
        return JsonObject(m)
    }

    /**
     * The form of an update draft: fields from [overlayDraft], compared against the automation as it is (so the
     * changed schedule, retries and category are sent).
     */
    fun draftForm(current: JsonObject, d: DraftEdit, zone: String, defaultMaxHops: Int?): FormState {
        val base = initial(current, null, zone, defaultMaxHops)
        val over = initial(overlayDraft(current, d.seed, d.changes), null, zone, defaultMaxHops)
        val schedChanged = d.changes.any { it.startsWith("schedule") || it == "cron" || it == "trigger_type" }
        return over.copy(
            existing = current,
            scheduleText = d.seed.js("schedule_text")?.takeIf { schedChanged && it.isNotBlank() } ?: over.scheduleText,
            scheduleDirty = schedChanged,
            initialRetries = base.initialRetries, initialDelays = base.initialDelays, initialHops = base.initialHops,
        )
    }
}

/**
 * A draft card's Edit opened in the form (Review for updates, agent/draftCard.js:236 `_openEditor`): the form's Save marks
 * the draft "edited" with the saved automation (form.js:1724 `_markDraftSaved`).
 */
data class DraftEdit(val draftId: String, val sessionId: String, val targetId: String?, val seed: JsonObject, val changes: List<String>)

/** "Tasks as input" choices (web form.js `_fillTaskFilters`): None, the saved filters, a deleted current one
 * kept. */
internal fun taskFilterChoices(filters: List<Pair<String, String>>, loaded: Boolean, current: String, currentName: String): List<Pair<String, String>> {
    val out = mutableListOf("" to "None")
    out += filters
    if (current.isNotEmpty() && filters.none { it.first == current }) out += current to (if (!loaded && currentName.isNotBlank()) currentName else "Deleted filter")
    return out
}
