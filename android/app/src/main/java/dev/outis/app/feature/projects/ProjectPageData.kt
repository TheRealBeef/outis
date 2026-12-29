package dev.outis.app.feature.projects

import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.stampedChatName
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.attempt
import dev.outis.app.feature.today.NeedsYou
import dev.outis.app.feature.today.NeedsYouMap
import dev.outis.app.feature.wizards.ChatKickoff
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import java.time.LocalDate

@Serializable
data class PageHelper(val id: String = "", val label: String = "", val name: String = "", val status: String = "", val rounds: Int = 0)

@Serializable
data class PageBar(val done: Int = 0, val total: Int = 0)

/** A chat of the project with work under way; [state]: running | pausing | paused | waiting | idle. */
@Serializable
data class PageRun(@SerialName("session_id") val sessionId: String = "", val chat: String = "", val state: String = "",
                   val paused: Boolean = false, val text: String = "", val goal: Boolean = false, val head: String = "", val wait: String = "", val busy: Boolean = false,
                   val progress: PageBar? = null, val helpers: List<PageHelper> = emptyList())

@Serializable
data class PageStep(val text: String = "", val done: Boolean = false, val current: Boolean = false, val result: String = "", val helper: PageHelper? = null)

@Serializable
data class PageChange(val id: String = "", val diff: List<DiffRow> = emptyList())

@Serializable
data class PagePlan(val id: String = "", val title: String = "", val status: String = "", @SerialName("session_id") val sessionId: String = "",
                    val chat: String = "", val steps: List<PageStep> = emptyList(), val total: Int = 0,
                    @SerialName("updated_at") val updatedAt: String? = null, val note: String = "", val change: PageChange? = null,
                    val state: String = "", val goal: Boolean = false, val helpers: Int = 0)

@Serializable
data class PageTask(val id: String = "", val title: String = "", val day: String? = null)

@Serializable
data class PageCounts(val tasks: Int = 0, val items: Int = 0, val plans: Int = 0, val work: Int = 0, val log: Int = 0)

/** `GET /api/projects/{pid}/page` (src/projects/page.py). */
@Serializable
data class PageData(val needs: JsonArray = JsonArray(emptyList()), val running: List<PageRun> = emptyList(), val plans: List<PagePlan> = emptyList(),
                    val next: List<PageTask> = emptyList(), val latest: List<LogEntry> = emptyList(),
                    val counts: PageCounts = PageCounts())

@Serializable
data class PageEntries(val path: String = "", val entries: List<LogEntry> = emptyList())

/** A held tool call shown whole, answered on the page. */
data class HeldCall(val id: String, val title: String, val detail: String, val tool: String, val content: String, val helper: String, val chat: String)

class ProjectPageApi(val api: OutisApi) {
    suspend fun page(pid: String): PageData = api.get("/api/projects/$pid/page").decode(PageData.serializer())
    suspend fun entries(pid: String): PageEntries = api.get("/api/projects/$pid/entries").decode(PageEntries.serializer())
    suspend fun pause(sid: String) { api.postJson("/api/autonomy/chat/$sid/goal/pause", buildJsonObject { }) }
    suspend fun stop(sid: String) { api.postJson("/api/autonomy/chat/$sid/stop", buildJsonObject { }) }
    suspend fun goOn(sid: String) { api.postJson("/api/autonomy/chat/$sid/resume", buildJsonObject { }) }

    /** Null = no longer waiting. */
    suspend fun waiting(pid: String, w: ProjectWaiting?) {
        api.patchJson("/api/projects/$pid", buildJsonObject {
            put("waiting", w?.let { buildJsonObject { put("text", it.text); put("since", it.since) } } ?: JsonNull)
        })
    }

    suspend fun decide(c: HeldCall, allow: Boolean) {
        api.postJson(if (c.helper.isNotEmpty()) "/api/autonomy/helpers/${c.helper}/approval" else "/api/approvals/${c.id}/decide",
            buildJsonObject { put("decision", if (allow) "approve_task" else "deny") })
    }
}

/** Needs you source of plan step changes that wait. */
const val PLAN_CHANGES = "plan_changes"

object PageText {
    val LIVE = setOf("queued", "running", "waiting", "paused")
    private val HELPER = mapOf("running" to "", "queued" to "waiting to start", "waiting" to "waiting for your approval", "paused" to "paused")
    private val PLAN = mapOf("proposed" to "waiting for your Start", "verifying" to "being checked")

    private fun s(o: JsonObject, k: String) = (o[k] as? JsonPrimitive)?.contentOrNull.orEmpty()

    /** "House DIY · Active · High priority · last active 2 days ago" / the archive line. */
    fun head(p: Project, last: String): String = (if (!p.isActive) listOf(last, ProjectLifecycle.describe(p))
        else listOf(if (p.oneOff) "One-off" else ProjectNavLogic.categoryLabel(p.category), SpotText.stageLabel(p.stage),
            if (p.priority in setOf("high", "medium", "low")) p.priority.replaceFirstChar { it.uppercase() } + " priority" else "", last))
        .filter { it.isNotEmpty() }.joinToString(" · ")

    fun helper(h: PageHelper): String =
        listOf(HELPER[h.status] ?: h.status, if (h.rounds > 0) "step ${h.rounds}" else "").filter { it.isNotEmpty() }.joinToString(" · ")

    /** What a chat's work does when it isn't simply running. */
    fun stateWords(r: PageRun): String = when (r.state) {
        "pausing" -> when (val n = r.helpers.count { it.status == "running" }) {
            0 -> "pausing: the answer being written still ends"
            1 -> "pausing: 1 helper finishes its step"
            else -> "pausing: $n helpers finish their step"
        }
        "paused" -> listOf(r.head.ifEmpty { "Paused" }, r.wait).filter { it.isNotEmpty() }.joinToString(": ")
        "waiting" -> r.wait.ifEmpty { "Waiting for you" }
        else -> ""
    }

    fun runLine(r: PageRun): String = listOf("chat \"${r.chat}\"", stateWords(r)).filter { it.isNotEmpty() }.joinToString(" · ")

    fun planLine(p: PagePlan): String = listOf("chat \"${p.chat}\"",
        if (p.status == "done") listOf("finished", DateText.isoDate(p.updatedAt.orEmpty())).filter { it.isNotEmpty() }.joinToString(" ") else PLAN[p.status] ?: p.state,
        if (p.status == "done") "${p.total} step${if (p.total == 1) "" else "s"}" else if (p.helpers > 0) "${p.helpers} helper${if (p.helpers == 1) "" else "s"}" else "",
    ).filter { it.isNotEmpty() }.joinToString(" · ")

    /** Late, soon (today, tomorrow) or neither, with its words. */
    fun due(t: PageTask, today: LocalDate = LocalDate.now()): Pair<String, Int>? {
        val d = attempt { LocalDate.parse(t.day) }.getOrNull() ?: return null
        val words = when (d) { today -> "Today"; today.plusDays(1) -> "Tomorrow"; else -> DateText.shortDate(d) }
        return words to if (d < today) 2 else if (d <= today.plusDays(1)) 1 else 0
    }

    fun waitingAge(w: ProjectWaiting, today: LocalDate = LocalDate.now()): String {
        val days = attempt { java.time.temporal.ChronoUnit.DAYS.between(LocalDate.parse(w.since.take(10)), today) }.getOrNull() ?: return ""
        return if (days <= 0) "since today" else "$days day${if (days == 1L) "" else "s"}"
    }

    /** Held calls that are short enough to answer here. */
    fun calls(needs: JsonArray): List<HeldCall> = needs.mapNotNull { it as? JsonObject }.flatMap { src -> (src["items"] as? JsonArray).orEmpty() }
        .mapNotNull { it as? JsonObject }.mapNotNull { i ->
            val call = (i["call"] as? JsonObject)?.takeIf { s(it, "tool").isNotEmpty() } ?: return@mapNotNull null
            HeldCall(s(i, "id"), s(i, "title"), s(i, "detail"), s(call, "tool"), s(call, "content"), s(call, "helper"),
                (i["scope"] as? JsonObject)?.let { s(it, "session_id") }.orEmpty())
        }

    /** The rest of Needs you; page proposals have their own card. */
    fun needs(needs: JsonArray, calls: List<HeldCall>): NeedsYou {
        val held = calls.map { it.id }.toSet()
        val all = NeedsYouMap.parse(buildJsonObject { put("sources", needs) })
        return all.copy(sources = all.sources.filter { it.key != "project_pulls" }.map { src -> src.copy(items = src.items.filter { it.id !in held }) })
    }
}

/** A normal chat of [pid] that works at [goal] until it is met; returns its id. */
internal suspend fun startGoalChat(container: AppContainer, pid: String, goal: String): String {
    val def = container.api.defaultChat()
    val chat = container.api.createSession(stampedChatName(def.model.orEmpty().substringAfterLast('/').ifEmpty { "model" }), def)
    ProjectsApi(container.api).addChat(pid, chat.id)
    container.api.putJson("/api/plans/state", buildJsonObject { put("session_id", chat.id); put("state", dev.outis.app.core.network.PlanState.GOAL.wire) })
    if (goal.isNotBlank()) ChatKickoff.post(chat.id, goal.trim(), goal = true)
    return chat.id
}
