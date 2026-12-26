package dev.outis.app.feature.automations

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull


@Serializable
data class StarterCategory(val id: String, val title: String = "", val description: String = "")

@Serializable
data class StarterOption(val label: String = "")

/** One question of a starter (kinds: text, number, single, multi, schedule, datetime). */
@Serializable
data class StarterQuestion(
    val id: String,
    val question: String = "",
    val kind: String = "text",
    val options: List<StarterOption> = emptyList(),
    val default: JsonElement? = null,
    val min: Double? = null,
    val max: Double? = null,
    val unit: String? = null,
    val required: Boolean = true,
    val placeholder: String? = null,
)

@Serializable
data class Starter(
    val id: String,
    val category: String = "",
    val title: String = "",
    val description: String = "",
    val questions: List<StarterQuestion> = emptyList(),
    val prefill: JsonObject = JsonObject(emptyMap()),
    @SerialName("list_category") val listCategory: String? = null,
)

@Serializable
data class StarterCatalogue(val categories: List<StarterCategory> = emptyList(), val starters: List<Starter> = emptyList())

/** One tool of a family's exact-tool picker (`tool_details`, src/automations/tool_families.py:268-275). */
@Serializable
data class FamilyTool(val name: String, val label: String? = null, @SerialName("read_only") val readOnly: Boolean = false)

/** A tool family (src/automations/tool_families.py:268 `family_catalog`: id, label, description, group, tools, tool_details, available, reason). */
@Serializable
data class ToolFamily(
    val id: String,
    val label: String = "",
    val available: Boolean = true,
    val reason: String? = null,
    val group: String? = null,
    val description: String? = null,
    val tools: List<String> = emptyList(),
    @SerialName("tool_details") val toolDetails: List<FamilyTool> = emptyList(),
    val offline: Boolean = false,
) {
    /** Tool details, or names only on an older backend (web form.js:703 `_famTools`). */
    val allTools: List<FamilyTool> get() = toolDetails.ifEmpty { tools.map { FamilyTool(it) } }
}

/** `GET /meta/tool-families[?prompt&target]` (src/automations/routes/automations.py:2858-2871): `delivery_warnings` with a prompt and target. */
@Serializable
data class ToolFamilies(
    val families: List<ToolFamily> = emptyList(),
    @SerialName("delivery_warnings") val deliveryWarnings: List<String> = emptyList(),
)

object StarterLogic {
    private val PLACEHOLDER = Regex("""\{\{|\}\}|\{([a-z][a-z0-9_]*)\}""")
    private val LOCAL_DT = Regex("""^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$""")

    /** The starting answer of a question (its default; multi: a list). */
    fun defaultAnswer(q: StarterQuestion): JsonElement = q.default ?: JsonNull

    /** Families a starter needs that are not set up (starterGallery.js `starterNeeds`). */
    fun needs(s: Starter, families: List<ToolFamily>): List<ToolFamily> {
        val byId = families.associateBy { it.id }
        val ids = linkedSetOf<String>()
        (s.prefill["tools"] as? JsonArray)?.forEach { e -> (e as? JsonPrimitive)?.contentOrNull?.let(ids::add) }
        val event = (s.prefill["trigger_event"] as? JsonPrimitive)?.contentOrNull
        val action = (s.prefill["action_name"] as? JsonPrimitive)?.contentOrNull.orEmpty()
        if (event == "email_received" || action.startsWith("email_")) ids.add("email_read")
        return ids.mapNotNull { byId[it] }.filter { !it.available }
    }

    private fun text(v: JsonElement?): String = when (v) {
        null, JsonNull -> ""
        is JsonArray -> v.joinToString(", ") { text(it) }
        is JsonPrimitive -> v.doubleOrNull?.takeIf { v.isString.not() && it == Math.floor(it) && !it.isInfinite() }?.toLong()?.toString()
            ?: v.content
        is JsonObject -> v.toString()
    }

    private fun empty(v: JsonElement?): Boolean = v == null || v is JsonNull || (v is JsonArray && v.isEmpty()) ||
        (v is JsonPrimitive && v.isString && v.content.isEmpty())

    /** Readable "question answer" lines (starterGallery.js `answerLines`). */
    fun answerLines(questions: List<StarterQuestion>, answers: Map<String, JsonElement>): List<String> = questions.map { q ->
        val v = answers[q.id]
        val t = if (empty(v)) "(default)" else text(v)
        "- ${q.question} $t"
    }

    /** The chat kickoff for a picked starter (starterGallery.js `starterKickoff`). */
    fun kickoff(s: Starter, answers: Map<String, JsonElement>): String {
        val lines = mutableListOf("Set up the starter \"${s.title}\": ${s.description}")
        val details = answerLines(s.questions, answers)
        if (details.isNotEmpty()) { lines.add("My answers:"); lines.addAll(details) }
        return lines.joinToString("\n")
    }

    /** Fills the prefill's `{id}` placeholders from the answers (starterGallery.js `resolveStarter`, src/automations/starters.resolve). */
    fun resolve(s: Starter, answers: Map<String, JsonElement>): JsonObject {
        val values = s.questions.associate { q ->
            var v = answers[q.id]
            if (empty(v)) v = q.default
            var t = text(v).trim()
            if (LOCAL_DT.matches(t)) t = t.replace('T', ' ')
            q.id to t
        }
        fun fill(e: JsonElement): JsonElement? = when (e) {
            is JsonPrimitive -> if (e.isString) {
                JsonPrimitive(PLACEHOLDER.replace(e.content) { m ->
                    when (m.value) { "{{" -> "{"; "}}" -> "}"; else -> values[m.groupValues[1]] ?: "" }
                })
            } else e
            // An object that lost a key to an unanswered optional answer drops out (filter condition)
            is JsonArray -> JsonArray(e.mapNotNull { v -> fill(v)?.takeUnless { f -> v is JsonObject && f is JsonObject && f.size < v.size } })
            is JsonObject -> JsonObject(e.mapNotNull { (k, v) ->
                val f = fill(v)
                if (f == null || f is JsonNull || (f is JsonPrimitive && f.isString && f.content.isEmpty())) null else k to f
            }.toMap())
            JsonNull -> e
        }
        val out = (fill(s.prefill) as? JsonObject ?: JsonObject(emptyMap())).toMutableMap()
        out.remove("params")?.let { out["prompt"] = JsonPrimitive(it.toString()) }
        if (s.listCategory != null && "category" !in out) out["category"] = JsonPrimitive(s.listCategory)
        return JsonObject(out)
    }

    private fun str(o: JsonObject, k: String): String? = (o[k] as? JsonPrimitive)?.takeIf { it.isString }?.content

    /**
     * A native form draft from a resolved prefill (starterGallery.js `starterFormDraft`): the form edits
     * name, prompt, schedule and delivery; the rest (type, action, trigger, tools, change check,
     * research spec, category, also save to) travels in [AutomationDraft.extras].
     */
    fun draft(resolved: JsonObject, title: String): AutomationDraft {
        val extras = buildJsonObject {
            put("automation_type", JsonPrimitive(str(resolved, "automation_type") ?: "llm"))
            put("trigger_type", JsonPrimitive(str(resolved, "trigger_type") ?: "schedule"))
            str(resolved, "action_name")?.let { put("action", JsonPrimitive(it)) }
            str(resolved, "trigger_event")?.let { put("trigger_event", JsonPrimitive(it)) }
            (resolved["tools"] as? JsonArray)?.let { put("tool_families", it) }
            (resolved["event_filter"] as? JsonObject)?.let { put("event_filter", it) }
            (resolved["trigger_window"] as? JsonObject)?.let { put("trigger_window", it) }
            (resolved["trigger_offset"] as? JsonPrimitive)?.content?.let(TriggerLogic::parseOffset)?.let { put("trigger_offset", JsonPrimitive(it)) }
            (resolved["trigger_expect"] as? JsonObject)?.let { x ->
                put("trigger_expect", JsonObject(x.mapValues { (k, v) ->
                    if ((k == "day" || k == "hours") && v is JsonPrimitive) v.content.trim().toIntOrNull()?.let { n -> JsonPrimitive(n) } ?: v else v
                }))
            }
            (resolved["research_spec"] as? JsonObject)?.let { put("research_spec", it) }
            str(resolved, "save_to")?.let { put("save_to", JsonPrimitive(it)) }
            str(resolved, "category")?.let { put("category", JsonPrimitive(it)) }
            (resolved["use_memory"] as? JsonPrimitive)?.let { put("use_memory", it) }
            (resolved["keep_runs"] as? JsonPrimitive)?.let { put("keep_runs", it) }
            str(resolved, "reply_note")?.let { put("reply_note", JsonPrimitive(it)) }
            (resolved["gather_context"] as? JsonPrimitive)?.let { put("gather_context", it) }
            (resolved["since_viewed"] as? JsonPrimitive)?.let { put("since_viewed", it) }
            (resolved["overnight"] as? JsonPrimitive)?.let { put("overnight", it) }
            (resolved["output_checks"] as? JsonArray)?.let { put("output_checks", it) }
            (resolved["no_repeats"] as? JsonPrimitive)?.let { put("no_repeats", it) }
            (resolved["tool_names"] as? JsonArray)?.let { put("tool_names", it) }
            str(resolved, "outside_tools")?.let { put("outside_tools", JsonPrimitive(it)) }
            (resolved["change_check"] as? JsonObject)?.let { c ->
                val m = c.toMutableMap()
                m["kind"] = JsonPrimitive(if (c.containsKey("script")) "script" else "url")
                if (str(c, "mode") == null) m["mode"] = JsonPrimitive("model")
                put("monitor", JsonObject(m))
            }
        }
        return AutomationDraft(
            name = str(resolved, "name").orEmpty(),
            prompt = str(resolved, "prompt").orEmpty(),
            scheduleText = str(resolved, "schedule").orEmpty(),
            outputTarget = str(resolved, "deliver")?.takeIf { it.isNotBlank() } ?: "inbox",
            needsYou = true,
            extras = extras,
            source = title,
        )
    }

    /** Fields web Duplicate copies (static/js/automations/actions.js:198-217), plus the schedule fields it turns into a phrase. */
    private val DUP_KEYS = listOf(
        "automation_type", "action", "trigger_type", "trigger_event", "trigger_count", "model", "endpoint_url", "character_id",
        "notifications_enabled", "use_memory", "keep_runs", "tool_families", "tool_names", "outside_tools", "event_filter",
        "trigger_window", "trigger_offset", "trigger_expect",
        "gather_context", "reply_note",
        "since_viewed",
        "overnight",
        "research_spec", "save_to", "category", "tags",
        "schedule", "scheduled_time", "scheduled_day", "scheduled_date", "cron_expression",
    )

    /** "Duplicate": a new-automation draft from an automation's raw JSON; nothing is saved until Create. */
    fun duplicate(raw: JsonObject): AutomationDraft {
        val name = "Copy of ${str(raw, "name") ?: "automation"}".take(120)
        val extras = JsonObject(DUP_KEYS.mapNotNull { k -> raw[k]?.takeIf { it !is JsonNull }?.let { k to it } }.toMap())
        return AutomationDraft(
            name = name,
            prompt = str(raw, "prompt").orEmpty(),
            scheduleText = "",
            outputTarget = str(raw, "output_target") ?: "inbox",
            needsYou = (raw["needs_you"] as? JsonPrimitive)?.contentOrNull != "false",
            extras = extras,
            source = name,
        )
    }

    /** The extras' type / trigger as words for the form note. */
    fun extrasSummary(extras: JsonObject?): String? {
        if (extras == null) return null
        val parts = mutableListOf<String>()
        when (str(extras, "automation_type")) {
            "action" -> parts.add("action " + (str(extras, "action") ?: ""))
            "research" -> parts.add("research")
        }
        str(extras, "trigger_type")?.takeIf { it != "schedule" }?.let { t ->
            parts.add(if (t == "event") "on event " + (str(extras, "trigger_event") ?: "") else t)
        }
        (extras["tool_families"] as? JsonArray)?.takeIf { it.isNotEmpty() }?.let { a ->
            parts.add("tools: " + a.joinToString(", ") { (it as? JsonPrimitive)?.content.orEmpty() })
        }
        if (extras.containsKey("monitor")) parts.add("change check")
        str(extras, "save_to")?.let { parts.add("also saves to $it") }
        str(extras, "category")?.let { parts.add("category $it") }
        if (extras.containsKey("schedule") && !extras.containsKey("schedule_text")) parts.add("its schedule")
        return parts.joinToString(" · ").trim().ifEmpty { null }
    }

    fun automationType(d: AutomationDraft): String = (d.extras?.get("automation_type") as? JsonPrimitive)?.contentOrNull ?: "llm"
    fun triggerType(d: AutomationDraft): String = (d.extras?.get("trigger_type") as? JsonPrimitive)?.contentOrNull ?: "schedule"
    fun hasSchedule(d: AutomationDraft): Boolean = d.extras?.get("schedule")?.let { it !is JsonNull } == true
}
