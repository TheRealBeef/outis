package dev.outis.app.feature.today

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.AppSpec
import dev.outis.app.core.network.AppSpecs
import dev.outis.app.core.network.Seen
import dev.outis.app.core.network.SeenMark
import dev.outis.app.core.platform.DeepLinks
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull

// ── Needs you (GET /api/needs-you; src/notify/needs_you.py `collect`) ───

data class NeedsItem(val id: String, val title: String, val detail: String, val link: JsonObject?, val question: EntityQuestion? = null,
                     /** A `questions` item's card (feature/questions), answered inline. */
                     val card: dev.outis.app.feature.questions.QuestionCard? = null,
                     /** `source:id`: the seen list `needs_you` id and the Decide later key. */
                     val key: String = "",
                     val source: String = "",
                     /** New / Changed since you looked (seen list `needs_you`). */
                     val seen: SeenMark = SeenMark(),
                     /** False = no Decide later (the item cannot wait). */
                     val snooze: Boolean = true,
                     /** Has a per-item Dismiss (`POST /api/needs-you/dismiss`). */
                     val dismissable: Boolean = false,
                     /** Has a per-item Apply (`POST /api/needs-you/apply`). */
                     val appliable: Boolean = false,
                     /** More lines under the row (what the change is). */
                     val lines: List<String> = emptyList(),
                     /** Its Dismiss or Apply can be undone (`POST /api/needs-you/restore`). */
                     val restorable: Boolean = false,
                     /** Roll-up count (one row standing for N). */
                     val weight: Int = 1,
                     /** A `knowledge_answers` item: the answer that needs you (acted on in place). */
                     val answer: KnowledgeAnswer? = null,
                     /** What its button does (paused work: Continue). */
                     val action: NeedsAction? = null,
                     /** An approval's message (tool, whole call), read in the row. */
                     val call: Pair<String, String>? = null)

/** The server's button of a Needs you row: a POST to [url]. */
data class NeedsAction(val label: String, val url: String)

/** A put-off decision (Later): back on Now at [until] (epoch s). */
data class NeedsLater(val source: String, val id: String, val key: String, val title: String, val detail: String,
                      val until: Double, val label: String, val link: JsonObject?)

/** An `entity_questions` item's card data (src/entities/questions.py `public`): the extractor was unsure and asks. */
data class EntityQuestion(
    val id: String,
    val name: String,
    val question: String,
    val options: List<String>,
    val quote: String,
    val source: String,
    val count: Int,
    val link: JsonObject?,
    /** "Is this right: ...?" (options Yes / No): the entity value it checks. */
    val check: EntityCheck? = null,
    /** Where it is answered: entity questions, or item questions (`/api/items/questions`, memories / wiki pages). */
    val api: String = EntityQuestions.API,
    /** The first question while a follow-up stands in its place. */
    val asked: String = "",
    /** Item yes / no question: "Not sure" stops the asking, the item stays unconfirmed (src/items/questions.py). */
    val unsure: Boolean = false,
    /** Homework's proposed answer (PAYLOAD `proposal`): Yes sends [QuestionProposal.choice], No "No", or own words. */
    val proposal: QuestionProposal? = null,
    /** Put off (Decide later): back on Needs you then (epoch s); a Questions list still shows it. */
    val laterUntil: Double? = null,
)

/** What Outis thinks the answer is, and where it read it (labels + quotes). */
data class QuestionProposal(val answer: String, val choice: String, val evidence: List<String>)

data class EntityCheck(val entityId: String, val key: String, val value: String?)

/** Entity question cards (web entities/questions.js): answered in place, never a chat. */
object EntityQuestions {
    const val SOURCE = "entity_questions"
    /** Questions about memories / wiki pages (src/items/questions.py): the same card. */
    const val ITEM_SOURCE = "item_questions"
    const val API = "/api/entities/questions"

    /** Needs-you sources drawn as question cards. */
    fun isCard(source: String): Boolean = source == SOURCE || source == ITEM_SOURCE
    private val WORDS = mapOf("same" to "Same", "different" to "Different", "skip" to "Skip")

    fun parse(o: JsonObject?): EntityQuestion? {
        val id = o?.s("id")?.takeIf { it.isNotBlank() } ?: return null
        return EntityQuestion(
            id = id,
            name = o.s("name").orEmpty(),
            question = o.s("question").orEmpty(),
            options = (o["options"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull?.takeIf(String::isNotBlank) },
            quote = o.s("quote").orEmpty(),
            source = o.s("source").orEmpty(),
            count = o.i("count") ?: 1,
            link = o["link"] as? JsonObject,
            check = (o["check"] as? JsonObject)?.let { c ->
                c.s("entity_id")?.takeIf { it.isNotBlank() }?.let { EntityCheck(it, c.s("key").orEmpty(), c.s("value")) }
            },
            api = o.s("api")?.takeIf { it.startsWith("/api/") && !it.contains("..") } ?: API,
            asked = o.s("asked").orEmpty(),
            laterUntil = (o["later_until"] as? JsonPrimitive)?.doubleOrNull,
            unsure = o["unsure"].let { it is JsonPrimitive && it.contentOrNull == "true" },
            proposal = (o["proposal"] as? JsonObject)?.let { p ->
                QuestionProposal(p.s("answer").orEmpty(), p.s("choice")?.takeIf(String::isNotBlank) ?: "Yes",
                    (p["evidence"] as? JsonArray).orEmpty().mapNotNull { e ->
                        val eo = e as? JsonObject ?: return@mapNotNull null
                        listOfNotNull(eo.s("label")?.takeIf(String::isNotBlank), eo.s("quote")?.takeIf(String::isNotBlank)?.let { "“$it”" })
                            .joinToString(": ").takeIf(String::isNotBlank)
                    })
            },
        )
    }

    /** Proposal cards answer Yes / No (or own words); others their option chips. */
    fun cardChips(q: EntityQuestion): List<Pair<String, String>> =
        q.proposal?.let { listOf(it.choice to "Yes", "No" to "No") } ?: chips(q)

    /** Option chips as (sent value, label): Skip has its own button; the direct words read as words. */
    fun chips(q: EntityQuestion): List<Pair<String, String>> =
        q.options.filter { it.lowercase() != "skip" }.map { it to (WORDS[it.lowercase()] ?: dev.outis.app.feature.entities.EntityKind.of(it.lowercase())?.takeUnless { k -> k.legacy }?.one ?: it) }

    /** "Masternak · 2 sources · Chat: Roof repairs". */
    fun meta(q: EntityQuestion): String =
        listOf(q.name, if (q.count > 1) "${q.count} sources" else "", q.source).filter(String::isNotBlank).joinToString(" · ")

    /** Snackbar after an answer: `{question:{status}, entities:[{name}], run_id, exchange?:{changes:[{label, new}]}}`
     *  (a model-read answer names what it changed; a follow-up keeps the question open). */
    fun done(reply: JsonObject): String {
        val status = (reply["question"] as? JsonObject)?.s("status")
        if (status == "skipped" || status == "dismissed") return "Skipped"
        if (status == "pending") return "One more question"
        val changes = ((reply["exchange"] as? JsonObject)?.get("changes") as? JsonArray).orEmpty().mapNotNull { c ->
            val o = c as? JsonObject ?: return@mapNotNull null
            val label = o.s("label") ?: o.s("field") ?: return@mapNotNull null
            val new = when (val v = o["new"]) {
                is JsonPrimitive -> v.contentOrNull
                is JsonArray -> v.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.joinToString(", ")
                else -> null
            }
            if (new.isNullOrBlank()) label else "$label: $new"
        }
        if (changes.isNotEmpty()) return "Updated: " + changes.joinToString("; ").take(160)
        val names = (reply["entities"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonObject)?.s("name") }
        return if (names.isEmpty()) "Answered" else "Saved ${names.joinToString(", ")}"
    }
}

data class NeedsSource(val key: String, val label: String, val target: String, val count: Int, val items: List<NeedsItem>)

data class NeedsYou(val total: Int, val sources: List<NeedsSource>, val asOf: Double?,
                    val later: List<NeedsLater> = emptyList(),
                    /** Seen list `needs_you`: cutoff and New count. */
                    val seenSince: Double? = null, val seenCount: Int = 0) {
    fun source(key: String): NeedsSource? = sources.firstOrNull { it.key == key }

    /** Without the item [key] (it left: answered, put off, stale): its source count drops by its weight. */
    fun without(key: String): NeedsYou {
        var dropped = 0
        val next = sources.map { s ->
            val hit = s.items.firstOrNull { it.key == key } ?: return@map s
            dropped = hit.weight
            s.copy(items = s.items - hit, count = maxOf(0, s.count - hit.weight))
        }
        return if (dropped == 0) this else copy(sources = next, total = maxOf(0, total - dropped))
    }
}

/** Where tapping a Needs-you item goes in the app. */
sealed interface NeedsTarget {
    data class Chat(val sessionId: String?) : NeedsTarget
    data class Feature(val key: String, val arg: String? = null) : NeedsTarget
    /** The Lookout window on System review (notify/needsYou.js:403-406 `openReview`). */
    data object Lookout : NeedsTarget
    /** No native screen for it: open the web. */
    data object Web : NeedsTarget
    /** An alert (source `alerts`, link kind `notification`): the entry's own link through the deep-link parser;
     * opening it reads feed entry [feedId] (web needsYou.js `openItem`). */
    data class Href(val href: String, val feedId: Long?) : NeedsTarget
}

/** Where a tap goes, and the seen mark it sets first ([seenList] + [seenId]: opened = seen). */
data class NeedsOpen(val target: NeedsTarget, val seenList: String? = null, val seenId: String? = null) {
    fun seen(list: String, id: String?): NeedsOpen = if (id.isNullOrBlank()) this else copy(seenList = list, seenId = id)
}

object NeedsYouMap {
    /**
     * An item's link (src/notify/needs_you.py:9-22) to an app destination, as static/js/notify/needsYou.js:369-420
     * `openItem` maps it to a window. Feature keys are feature/shell/Features.kt keys; `arg` is what
     * that feature opens (a todo id, an automation task id, a project id, a view name).
     */
    fun open(link: JsonObject?, source: NeedsSource?, spec: AppSpec = AppSpecs.current): NeedsOpen {
        val kind = link?.s("kind")
        val t: NeedsOpen? = when (kind) {
            null -> null
            "chat" -> link.s("session_id")?.let { sid ->
                NeedsOpen(link.s("helper_id")?.let { NeedsTarget.Feature(DeepLinks.HELPER_WINDOW, "$sid/$it") } ?: NeedsTarget.Chat(sid))
            }
            "automation_run" -> link.s("automation_id")?.let {
                val run = link.s("run_id")?.takeIf { r -> r.isNotBlank() }
                NeedsOpen(NeedsTarget.Feature("automations", run?.let { r -> "run:$r" } ?: it)).seen(Seen.ACTIVITY, run?.let { r -> "run:$r" })
            }
            "review" -> NeedsOpen(NeedsTarget.Feature("automations", "review:" + (link.s("object_type") ?: "automations")))
            "lookout_review" -> NeedsOpen(NeedsTarget.Lookout)
            "notification" -> NeedsOpen(NeedsTarget.Href(link.s("url").orEmpty(),
                (link["id"] as? JsonPrimitive)?.contentOrNull?.toLongOrNull()))
            "project" -> NeedsOpen(NeedsTarget.Feature("projects", link.s("project_id")?.let { pid ->
                link.s("tab")?.takeIf { it.isNotBlank() }?.let { "$pid/$it" } ?: pid } ?: "archived"))
            "trash" -> NeedsOpen(NeedsTarget.Feature(DeepLinks.ARCHIVE,
                DeepLinks.archiveArg(view = DeepLinks.TRASH_ARG, source = link.s("source"))))
            else -> spec.needsOpen[kind]?.let { o ->
                val (ok, arg) = o.argFor(link)
                if (ok) NeedsOpen(NeedsTarget.Feature(o.feature, arg)) else null
            }
        }
        return t ?: fallback(source, spec)
    }

    /** Tap on [item]: its link, and the item marked seen (web needsYou.js `seenApi.mark('needs_you', key)`). */
    fun open(item: NeedsItem, source: NeedsSource?, spec: AppSpec = AppSpecs.current): NeedsOpen =
        open(item.link, source, spec).let { if (it.seenList == null) it.seen(Seen.NEEDS_YOU, item.key) else it }

    /** No usable link: the window the source's badge feeds (`target`, src/notify/needs_you.py:24-25; spec `needs_you.targets`). */
    fun fallback(source: NeedsSource?, spec: AppSpec = AppSpecs.current): NeedsOpen = when (val f = spec.needsTargets[source?.target]) {
        null -> NeedsOpen(NeedsTarget.Web)
        "chats" -> NeedsOpen(NeedsTarget.Chat(null))
        "lookout" -> NeedsOpen(NeedsTarget.Lookout)
        else -> NeedsOpen(NeedsTarget.Feature(f))
    }

    fun parse(root: JsonElement): NeedsYou {
        val o = root as? JsonObject ?: return NeedsYou(0, emptyList(), null)
        val sources = (o["sources"] as? JsonArray).orEmpty().mapNotNull { s ->
            val so = s as? JsonObject ?: return@mapNotNull null
            val key = so.s("key") ?: return@mapNotNull null
            NeedsSource(
                key = key,
                label = so.s("label") ?: key,
                target = so.s("target").orEmpty(),
                count = so.i("count") ?: 0,
                items = (so["items"] as? JsonArray).orEmpty().mapNotNull { it ->
                    val io = it as? JsonObject ?: return@mapNotNull null
                    val id = (io["id"] as? JsonPrimitive)?.contentOrNull.orEmpty()
                    NeedsItem(
                        id = id,
                        key = io.s("key") ?: "$key:$id",
                        source = key,
                        seen = Seen.of(io),
                        snooze = (io["snooze"] as? JsonPrimitive)?.booleanOrNull != false,
                        dismissable = (io["dismissable"] as? JsonPrimitive)?.booleanOrNull == true,
                        appliable = (io["appliable"] as? JsonPrimitive)?.booleanOrNull == true,
                        lines = (io["lines"] as? JsonArray).orEmpty().mapNotNull { l -> (l as? JsonPrimitive)?.contentOrNull },
                        restorable = (io["restorable"] as? JsonPrimitive)?.booleanOrNull == true,
                        weight = io.i("weight")?.takeIf { w -> w > 0 } ?: 1,
                        title = io.s("title").orEmpty(),
                        detail = io.s("detail").orEmpty(),
                        link = io["link"] as? JsonObject,
                        action = (io["action"] as? JsonObject)?.let { a -> a.s("url")?.takeIf { u -> u.startsWith("/api/") }?.let { u -> NeedsAction(a.s("label") ?: "Continue", u) } },
                        call = (io["call"] as? JsonObject)?.let { x -> x.s("tool").orEmpty() to x.s("content").orEmpty() }
                            ?.takeIf { (tool, text) -> dev.outis.app.feature.chat.cards.HeldCalls.isMessage(tool, text) },
                        question = if (key == dev.outis.app.feature.questions.QuestionCards.NEEDS_SOURCE) null else EntityQuestions.parse(io["question"] as? JsonObject),
                        card = if (key == dev.outis.app.feature.questions.QuestionCards.NEEDS_SOURCE) dev.outis.app.feature.questions.QuestionCards.parse(io["question"] as? JsonObject) else null,
                        answer = if (key == Answers.SOURCE) Answers.parse(io["answer"] as? JsonObject) else null,
                    )
                },
            )
        }
        val later = (o["later"] as? JsonArray).orEmpty().mapNotNull { e ->
            val lo = e as? JsonObject ?: return@mapNotNull null
            val src = lo.s("source") ?: return@mapNotNull null
            val id = (lo["id"] as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null
            NeedsLater(src, id, lo.s("key") ?: "$src:$id", lo.s("title").orEmpty(), lo.s("detail").orEmpty(),
                (lo["until"] as? JsonPrimitive)?.doubleOrNull ?: 0.0, lo.s("label") ?: src, lo["link"] as? JsonObject)
        }
        val seen = o["seen"] as? JsonObject
        return NeedsYou(o.i("total") ?: sources.sumOf { it.count }, sources, (o["as_of"] as? JsonPrimitive)?.doubleOrNull,
            later = later, seenSince = (seen?.get("since") as? JsonPrimitive)?.doubleOrNull, seenCount = seen?.i("count") ?: 0)
    }
}

// ── Automations (GET /api/home/automations; src/automations/today_runs.py `latest`) ───

/** One automation's newest run: finished today, or older and still unread. */
data class AutoRun(
    val runId: String,
    val automationId: String,
    val name: String,
    val status: String,
    val statusLabel: String,
    val bad: Boolean,
    val summary: String,
    val finishedAt: String?,
    val unread: Boolean,
)

data class AutoRuns(val day: String?, val count: Int, val unread: Int, val items: List<AutoRun>, val asOf: Double?)

object TodayAutomations {
    fun parse(root: JsonElement): AutoRuns {
        val o = root as? JsonObject ?: return AutoRuns(null, 0, 0, emptyList(), null)
        val items = (o["items"] as? JsonArray).orEmpty().mapNotNull { e ->
            val io = e as? JsonObject ?: return@mapNotNull null
            AutoRun(
                runId = io.s("run_id") ?: return@mapNotNull null,
                automationId = io.s("automation_id") ?: return@mapNotNull null,
                name = io.s("name") ?: "Automation",
                status = io.s("status").orEmpty(),
                statusLabel = io.s("status_label").orEmpty(),
                bad = (io["bad"] as? JsonPrimitive)?.booleanOrNull == true,
                summary = io.s("summary").orEmpty(),
                finishedAt = io.s("finished_at"),
                unread = (io["unread"] as? JsonPrimitive)?.booleanOrNull == true,
            )
        }
        return AutoRuns(o.s("day"), o.i("count") ?: items.size, o.i("unread") ?: items.count { it.unread }, items,
            (o["as_of"] as? JsonPrimitive)?.doubleOrNull)
    }

    /** The run view in Automations (`run:<id>`), seen in Activity: as a Needs-you `automation_run` link. */
    fun open(run: AutoRun): NeedsOpen =
        NeedsOpen(NeedsTarget.Feature("automations", "run:${run.runId}")).seen(Seen.ACTIVITY, "run:${run.runId}".takeIf { run.unread })

    /** Status and the first result line, "Done · Rain later today". */
    fun subtitle(run: AutoRun): String = listOf(run.statusLabel, run.summary).filter(String::isNotBlank).joinToString(" · ")

    /** One run read: its row loses the marker at once. */
    fun read(runs: AutoRuns, runId: String?): AutoRuns {
        val hit = runs.items.any { it.unread && (runId == null || it.runId == runId) }
        if (!hit) return runs
        val items = runs.items.map { if (runId == null || it.runId == runId) it.copy(unread = false) else it }
        return runs.copy(items = items, unread = if (runId == null) 0 else maxOf(0, runs.unread - 1))
    }
}

// ── Today (GET /api/home/today; src/ui/routes/home.py `merge_today`): tasks and events in one list ───

data class TodayRow(
    val kind: String,
    val id: String?,
    val title: String,
    val start: String?,
    /** Events: end; tasks: due. */
    val end: String?,
    val allDay: Boolean,
    val day: String?,
    val location: String,
    val calendar: String?,
    /** Tasks: their list and priority, and whether past due. */
    val list: String? = null,
    val priority: String? = null,
    val overdue: Boolean = false,
    /** Events: the occurrence uid (the series uid is [id]). */
    val uid: String? = null,
) {
    val isTask: Boolean get() = kind == "task"
}

// ── Running work (GET /api/status; src/app/routes/status.py): live status records, server words ───

/** [total]: at work, without what is paused. [paused]: chats on hold; their own waiting records are left out of [records]. */
data class Running(val total: Int, val records: List<dev.outis.app.feature.status.StatusRecord>, val paused: List<PausedChat> = emptyList()) {
    val isEmpty: Boolean get() = records.isEmpty() && paused.isEmpty()
}

data class PausedChat(val sessionId: String, val title: String, val head: String, val reason: String, val action: NeedsAction?) {
    val why: String get() = listOf(head, reason).filter(String::isNotBlank).joinToString(" · ")
}

object TodayParse {
    fun today(root: JsonElement): List<TodayRow> =
        ((root as? JsonObject)?.get("items") as? JsonArray).orEmpty().mapNotNull { e ->
            val io = e as? JsonObject ?: return@mapNotNull null
            TodayRow(
                kind = io.s("kind") ?: "event",
                id = (io["id"] as? JsonPrimitive)?.contentOrNull,
                title = io.s("title").orEmpty(),
                start = io.s("start"),
                end = io.s("end") ?: io.s("due"),
                allDay = (io["all_day"] as? JsonPrimitive)?.booleanOrNull ?: false,
                day = io.s("day"),
                location = io.s("location").orEmpty(),
                calendar = io.s("calendar"),
                list = io.s("list"),
                priority = io.s("priority"),
                overdue = (io["overdue"] as? JsonPrimitive)?.booleanOrNull ?: false,
                uid = io.s("uid"),
            )
        }

    private val AT_WORK = setOf("running", "preparing", "waiting_you")

    private fun pausedChat(e: JsonElement): PausedChat? {
        val o = e as? JsonObject ?: return null
        val a = o["action"] as? JsonObject
        val url = a?.s("url")?.takeIf { it.startsWith("/api/") }
        return PausedChat(o.s("session_id") ?: return null, o.s("title").orEmpty(), o.s("head").orEmpty(), o.s("reason").orEmpty(),
            url?.let { NeedsAction(a.s("label") ?: "Continue", it) })
    }

    /** `GET /api/status` → `{records, count, paused_chats, at}`: the owner's live records, most urgent first, and paused chats. */
    fun running(root: JsonElement): Running {
        val o = root as? JsonObject ?: return Running(0, emptyList())
        val paused = (o["paused_chats"] as? JsonArray).orEmpty().mapNotNull(::pausedChat)
        val held = paused.mapTo(mutableSetOf()) { it.sessionId }
        val recs = dev.outis.app.feature.status.StatusRecord.list(o["records"])
            .filter { it.sessionId !in held || it.state in AT_WORK }
            .sortedBy { dev.outis.app.feature.status.StatusText.rank(it.state) }
        return Running(recs.count { it.state != "paused" }, recs, paused)
    }

    /** `GET /api/email/unread-state` (src/mail/routes/): count, or null when no account. */
    fun unread(root: JsonElement): Int? {
        val o = root as? JsonObject ?: return null
        if ((o["configured"] as? JsonPrimitive)?.booleanOrNull == false) return null
        return o.i("unread_count") ?: 0
    }
}

internal fun JsonObject.s(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.content
internal fun JsonObject.i(k: String): Int? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.let { it.intOrNull ?: it.doubleOrNull?.toInt() }

// ── Mail detail (ui/boot/homeDashboard.js:644-655 LOADERS.mail) ───

data class MailRow(val uid: String, val subject: String, val from: String, val date: String?)

/** [emails] null = rows asked for but the inbox is not cached yet ("Rows show once the inbox has been opened."). */
data class MailState(val configured: Boolean, val unread: Int = 0, val urgent: Int = 0, val emails: List<MailRow>? = emptyList())

// ── Recent chats (GET /api/home/recent-chats; src/ui/routes/home.py:109-155) ───

data class RecentChat(val id: String, val name: String, val lastAt: String?)

/** Rows, or with "Counts only" the [today] / [week] numbers and no names. */
data class RecentChats(val chats: List<RecentChat>, val today: Int? = null, val week: Int? = null)

// ── Model hosts (GET /api/model-hosts/status; src/models/routes/hosts.py:135-155) ───

data class HostStatus(
    val name: String,
    val state: String,
    val full: Boolean,
    val problem: String?,
    val latencyMs: Int?,
    val loaded: List<String>,
    val stale: Boolean,
) {
    /** ui/boot/homeDashboard.js RENDERERS.model_hosts: down / error / waking / full or a problem text. */
    val isProblem: Boolean get() = problem != null || state in setOf("down", "error", "waking") || full
    /** Up = answering (busy included); not down / error / waking / not checked yet. */
    val answering: Boolean get() = state.isNotBlank() && state !in setOf("down", "error", "waking", "unknown")
}

// ── Weather (GET /api/home/weather; src/ui/routes/home.py:61-70, src/ui/home_dashboard.py:225-256) ───

data class WeatherDay(val date: String, val max: Double?, val min: Double?, val label: String, val precip: Int?)

data class Weather(
    val configured: Boolean,
    val city: String = "",
    val error: String? = null,
    val location: String = "",
    val temp: Double? = null,
    val label: String = "",
    val wind: Double? = null,
    val tempUnit: String = "",
    val windUnit: String = "",
    val days: List<WeatherDay> = emptyList(),
)

object TodayWidgets {
    fun mail(state: JsonElement?, urgency: JsonElement?, list: JsonElement?, wantRows: Boolean): MailState {
        val s = state as? JsonObject
        if ((s?.get("configured") as? JsonPrimitive)?.booleanOrNull == false) return MailState(false)
        val emails = ((list as? JsonObject)?.get("emails") as? JsonArray)?.mapNotNull { e ->
            val o = e as? JsonObject ?: return@mapNotNull null
            MailRow(
                uid = (o["uid"] as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null,
                subject = o.s("subject").orEmpty(),
                from = o.s("from_name")?.takeIf(String::isNotBlank) ?: o.s("from_address").orEmpty(),
                date = o.s("date"),
            )
        }
        return MailState(
            configured = true,
            unread = s?.i("unread_count") ?: 0,
            urgent = (urgency as? JsonObject)?.i("total_urgent") ?: 0,
            emails = emails ?: if (wantRows) null else emptyList(),
        )
    }

    fun recent(root: JsonElement?): RecentChats {
        val o = root as? JsonObject ?: return RecentChats(emptyList())
        val chats = (o["chats"] as? JsonArray).orEmpty().mapNotNull { e ->
            val c = e as? JsonObject ?: return@mapNotNull null
            RecentChat(c.s("id") ?: return@mapNotNull null, c.s("name") ?: "Chat", c.s("last_message_at"))
        }
        return RecentChats(chats, o.i("today"), o.i("week"))
    }

    fun hosts(root: JsonElement?): List<HostStatus> =
        ((root as? JsonObject)?.get("hosts") as? JsonObject).orEmpty().values.mapNotNull { e ->
            val h = e as? JsonObject ?: return@mapNotNull null
            val problem = when (val p = h["problem"]) {
                is JsonObject -> p.s("text")
                is JsonPrimitive -> p.contentOrNull
                else -> null
            }
            HostStatus(
                name = h.s("name") ?: "Host",
                state = h.s("state") ?: "unknown",
                full = (h["full"] as? JsonPrimitive)?.booleanOrNull == true,
                problem = problem?.takeIf(String::isNotBlank),
                latencyMs = h.i("latency_ms"),
                loaded = (h["loaded"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                stale = (h["stale"] as? JsonPrimitive)?.booleanOrNull == true,
            )
        }

    fun weather(root: JsonElement?): Weather {
        val o = root as? JsonObject ?: return Weather(false)
        if ((o["configured"] as? JsonPrimitive)?.booleanOrNull != true) return Weather(false)
        val w = o["weather"] as? JsonObject
        val city = o.s("city").orEmpty()
        if (w == null) return Weather(true, city, error = o.s("error") ?: "No forecast.")
        val cur = w["current"] as? JsonObject
        val u = w["units"] as? JsonObject
        return Weather(
            configured = true, city = city, error = o.s("error"),
            location = w.s("location").orEmpty().ifBlank { city },
            temp = cur?.d("temperature"), label = cur?.s("label").orEmpty(), wind = cur?.d("wind"),
            tempUnit = u?.s("temperature").orEmpty(), windUnit = u?.s("wind").orEmpty(),
            days = (w["days"] as? JsonArray).orEmpty().mapNotNull { e ->
                val d = e as? JsonObject ?: return@mapNotNull null
                WeatherDay(d.s("date").orEmpty(), d.d("max"), d.d("min"), d.s("label").orEmpty(), d.i("precip_chance"))
            }.take(3),
        )
    }

    /** "12°C"; "–" when missing (ui/boot/homeDashboard.js RENDERERS.weather `fmt`). */
    fun temp(v: Double?, unit: String): String = if (v == null) "–" else "${Math.round(v)}$unit"

    private fun JsonObject.d(k: String): Double? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.doubleOrNull
}

// ── Projects (GET /api/home/projects; src/ui/routes/home.py `home_projects`) ───

data class HomeProject(val id: String, val name: String, val chats: Int, val lastActivity: String?,
                       val goal: dev.outis.app.feature.status.StatusRecord?)

data class HomeProjects(val count: Int, val running: Int, val waiting: Int, val items: List<HomeProject>)

/** Home "Saved filter" card (`GET /api/home/task-filter`, src/tasks/filters.py `card`). */
data class HomeFilterCard(
    val configured: Boolean,
    val missing: Boolean = false,
    val id: String = "",
    val name: String = "",
    val count: Int = 0,
    val overdue: Int = 0,
    /** The first rows, as task rows (tick in place). */
    val items: List<dev.outis.app.feature.tasks.TodoItem> = emptyList(),
)

// ── New in knowledge (GET /api/seen counts; core/seen.py) ───────

/** One knowledge seen list with [count] New / Changed items. */
data class KnowledgeCount(val kind: String, val count: Int)

object HomeCards {
    /** Home card id of Coming up (src/ui/home_dashboard.py `WIDGETS`). */
    const val COMING_UP = "coming_up"

    /** Coming up rows to draw: the first [rows] (Rows option), the rest as "and N more". */
    fun comingUpRows(entries: List<dev.outis.app.feature.timeline.TimelineEntry>, rows: Int): Pair<List<dev.outis.app.feature.timeline.TimelineEntry>, Int> =
        entries.take(rows.coerceAtLeast(1)).let { it to (entries.size - it.size) }

    /** Home card id of the Saved filter card (hidden by default; option `filter` = the filter id). */
    const val TASK_FILTER = "task_filter"

    fun taskFilter(root: JsonElement): HomeFilterCard {
        val o = root as? JsonObject ?: return HomeFilterCard(false)
        fun b(k: String) = (o[k] as? JsonPrimitive)?.booleanOrNull == true
        if (!b("configured") || b("missing")) return HomeFilterCard(b("configured"), b("missing"))
        val items = (o["items"] as? JsonArray).orEmpty().mapNotNull { e ->
            attempt { dev.outis.app.core.network.OutisJson.decodeFromJsonElement(dev.outis.app.feature.tasks.TodoItem.serializer(), e) }.getOrNull()
        }
        return HomeFilterCard(true, false, o.s("id").orEmpty(), o.s("name").orEmpty(), o.i("count") ?: items.size, o.i("overdue") ?: 0, items)
    }

    /** "Show on Home" (homeDashboard.js `showTaskFilter`): the Saved filter card on, showing filter [id]. */
    fun showFilter(layout: DashLayout, id: String): DashLayout =
        TodayLayout.update(layout, TASK_FILTER) { it.copy(hidden = false, opts = JsonObject(it.opts + ("filter" to JsonPrimitive(id)))) }

    /** Seen lists in card order (ui/boot/homeDashboard.js) with their nouns. */
    val KNOWLEDGE_KINDS = listOf("wiki" to ("wiki page" to "wiki pages"), "documents" to ("document" to "documents"),
        "memory" to ("memory" to "memories"), "entities" to ("entity" to "entities"), "skills" to ("skill" to "skills"))

    fun projects(root: JsonElement): HomeProjects {
        val o = root as? JsonObject ?: return HomeProjects(0, 0, 0, emptyList())
        val items = (o["items"] as? JsonArray).orEmpty().mapNotNull { e ->
            val p = e as? JsonObject ?: return@mapNotNull null
            val id = p.s("id") ?: return@mapNotNull null
            HomeProject(id, p.s("name").orEmpty(), p.i("chats") ?: 0, p.s("last_activity"),
                dev.outis.app.feature.status.StatusRecord.from(p["goal"] as? JsonObject))
        }
        return HomeProjects(o.i("count") ?: items.size, o.i("running") ?: 0, o.i("waiting") ?: 0, items)
    }

    /** Knowledge lists with New / Changed items (`GET /api/seen` counts), in [KNOWLEDGE_KINDS] order. */
    fun knowledge(counts: Map<String, Int>): List<KnowledgeCount> =
        KNOWLEDGE_KINDS.mapNotNull { (kind, _) -> counts[kind]?.takeIf { it > 0 }?.let { KnowledgeCount(kind, it) } }

    /** "3 new wiki pages" (New and Changed together, as the lists' New view). */
    fun knowledgeTitle(k: KnowledgeCount): String {
        val (one, many) = KNOWLEDGE_KINDS.firstOrNull { it.first == k.kind }?.second ?: ("item" to "items")
        return "${k.count} new ${if (k.count == 1) one else many}"
    }

    /** The feature that lists [kind] (feature key `notes` = the Wiki tab). */
    fun knowledgeFeature(kind: String): String = when (kind) {
        "wiki" -> "notes"; "documents" -> "library"; else -> kind
    }
}
