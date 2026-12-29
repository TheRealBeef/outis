package dev.outis.app.feature.today

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.SeenApi
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import dev.outis.app.feature.memory.enc
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.JsonNull

class TodayApi(private val api: OutisApi) {
    private suspend fun json(path: String, params: Map<String, Any?> = emptyMap()): JsonElement = api.get(path, params).jsonElement()

    /** `GET /api/needs-you` -> `{total, sources:[{key,label,target,count,items}], later, seen, as_of}` (src/notify/needs_you.py `collect`). */
    suspend fun needsYou(): NeedsYou = NeedsYouMap.parse(OutisJson.parseToJsonElement(api.needsYouBody()))

    /** The seen service (marks of opened items, Mark all read). */
    val seen = SeenApi(api)

    /** Decide later: `POST /api/needs-you/later {source, id}` -> `{until}` (epoch s); 409 stale when the item went. */
    suspend fun later(source: String, id: String): Double? {
        val o = api.postJson("/api/needs-you/later", buildJsonObject { put("source", source); put("id", id) }).jsonElement() as? JsonObject
        return (o?.get("until") as? kotlinx.serialization.json.JsonPrimitive)?.content?.toDoubleOrNull()
    }

    /** Bring back: `POST /api/needs-you/wake {source, id}`. */
    suspend fun wake(source: String, id: String) {
        api.postJson("/api/needs-you/wake", buildJsonObject { put("source", source); put("id", id) })
    }

    /** Per-item Dismiss (sources with one): `POST /api/needs-you/dismiss {source, id}`. */
    suspend fun dismiss(source: String, id: String) {
        api.postJson("/api/needs-you/dismiss", buildJsonObject { put("source", source); put("id", id) })
    }

    /** An opened alert is read: `POST /api/notifications/feed/read {ids}` (it leaves Needs you). */
    suspend fun readNotification(id: Long) {
        api.postJson("/api/notifications/feed/read", dev.outis.app.feature.shell.FeedRows.readBody(listOf(id), null))
    }

    /** Per-item Apply (sources with one): `POST /api/needs-you/apply {source, id}`. */
    suspend fun apply(source: String, id: String) {
        api.postJson("/api/needs-you/apply", buildJsonObject { put("source", source); put("id", id) })
    }

    /** Undo of Dismiss or Apply (restorable items): `POST /api/needs-you/restore {source, id}`. */
    suspend fun restore(source: String, id: String) {
        api.postJson("/api/needs-you/restore", buildJsonObject { put("source", source); put("id", id) })
    }

    /** `POST {base}/{id}/answer {option?, text?}` -> `{answer_id, status, answer}` (answer queue: 202 queued, or 200
     *  applied for a plain option); base = `/api/entities/questions` or `/api/items/questions`. */
    suspend fun answerQuestion(base: String, id: String, option: String?, text: String?): JsonObject =
        api.postJson("$base/${enc(id)}/answer", buildJsonObject {
                if (option != null) put("option", option)
                if (text != null) put("text", text)
            }).jsonElement() as? JsonObject ?: JsonObject(emptyMap())

    /** `POST {base}/{id}/skip` (nothing made / not asked again). */
    suspend fun skipQuestion(base: String, id: String): JsonObject =
        api.postJson("$base/${enc(id)}/skip", buildJsonObject {}).jsonElement() as? JsonObject ?: JsonObject(emptyMap())

    /** `POST {base}/{id}/unskip` (item questions whose skip said `can_undo`): it waits again. */
    suspend fun unskipQuestion(base: String, id: String) {
        api.postJson("$base/${enc(id)}/unskip", buildJsonObject {})
    }

    /** `POST {base}/{id}/unsure` (item yes / no questions): not asked again, the item stays unconfirmed. */
    suspend fun unsureQuestion(base: String, id: String) {
        api.postJson("$base/${enc(id)}/unsure", buildJsonObject {})
    }

    /** Every waiting question of [home] (put-off ones too). */
    suspend fun questions(home: QuestionHome): List<EntityQuestion> = KnowledgeQuestions.parse(json(home.path) as? JsonObject, home)

    /** An answer (option or text), Skip or Not sure; the reply (Not sure: empty). */
    suspend fun sendQuestion(q: EntityQuestion, option: String?, text: String?, act: String?): JsonObject = when {
        act == null -> answerQuestion(q.api, q.id, option, text)
        act == "unsure" && q.api == EntityQuestions.API -> answerQuestion(q.api, q.id, "Not sure", null)
        act == "unsure" -> { unsureQuestion(q.api, q.id); JsonObject(emptyMap()) }
        else -> skipQuestion(q.api, q.id)
    }

    /** Needs you > Answered (`GET /api/items/answers`; src/items/answer_queue.py). */
    suspend fun answers(): AnswersList = Answers.parseList(api.get("/api/items/answers").jsonElement() as? JsonObject)
        .copy(questions = dev.outis.app.feature.questions.QuestionsApi(api).list(status = "answered").sortedByDescending { it.answeredAt ?: it.createdAt })

    /** An Answered row's action: undo / adjust {text} / retry {text?} / dismiss / reopen. */
    suspend fun answerAction(id: String, action: String, text: String? = null) {
        api.postJson("/api/items/answers/${enc(id)}/$action", buildJsonObject { if (text != null) put("text", text) })
    }

    /** Undo an answer's Activity run (`POST /api/automations/housekeeping-runs/{id}/undo`). */
    suspend fun undoRun(runId: String) {
        api.postJson("/api/automations/housekeeping-runs/${enc(runId)}/undo")
    }

    /** `GET /api/home/automations?limit=` — newest run per automation, today or unread (src/ui/routes/home.py `automations`). */
    suspend fun automations(limit: Int = 5): AutoRuns = TodayAutomations.parse(json("/api/home/automations", mapOf("limit" to limit)))

    /**
     * `GET /api/home/today?days=&limit=` — one Today block (src/ui/routes/home.py `merge_today`): overdue tasks, then per
     * day all-day events, timed tasks and events, untimed tasks; a task once. Max 10 rows.
     */
    suspend fun today(days: Int = 1, limit: Int = 10): List<TodayRow> =
        TodayParse.today(json("/api/home/today", mapOf("days" to days, "limit" to limit)))

    /** Coming up: `GET /api/timeline/upcoming?days=` (open goals and deadlines across entities, projects, pages), overdue first. */
    suspend fun comingUp(days: Int = dev.outis.app.feature.timeline.ComingUp.DAYS): List<dev.outis.app.feature.timeline.TimelineEntry> =
        dev.outis.app.feature.timeline.TimelineApi(api).upcoming(days)

    /** `GET /api/email/unread-state?folder=INBOX` (src/mail/routes/); null = no mail account. */
    suspend fun unreadMail(): Int? = TodayParse.unread(json("/api/email/unread-state", mapOf("folder" to "INBOX")))

    /** `GET /api/status` — every live status record of the owner (src/app/routes/status.py). */
    suspend fun running(): Running = TodayParse.running(json("/api/status"))

    /** `GET /api/home/projects?limit=` -> active projects by last activity, each with its live goal. */
    suspend fun projects(limit: Int = 5): HomeProjects = HomeCards.projects(json("/api/home/projects", mapOf("limit" to limit)))

    /** `GET /api/home/task-filter?limit=` -> the Saved filter card (the filter picked in the layout's options). */
    suspend fun taskFilter(limit: Int = 5): HomeFilterCard = HomeCards.taskFilter(json("/api/home/task-filter", mapOf("limit" to limit)))

    /** "Show on Home" from Tasks: the Saved filter card on, showing filter [id] (homeDashboard.js
     * `showTaskFilter`). */
    suspend fun showFilterOnHome(id: String) {
        val root = config()
        val lay = TodayLayout.fit((root as? JsonObject)?.get("layout"), TodayLayout.parseCatalog(root))
        saveLayout(TodayLayout.toJson(HomeCards.showFilter(lay, id)))
    }

    /** `GET /api/seen` counts: New / Changed per knowledge list (wiki, documents, memory, entities, skills, notes). */
    suspend fun knowledgeNew(): List<KnowledgeCount> = HomeCards.knowledge(seen.counts())

    /** Quick add card: one note or task (feature/widgets QuickAdd, web chat/quickAdd.js). */
    suspend fun quickAdd(kind: dev.outis.app.feature.widgets.QuickAdd.Kind, text: String) = dev.outis.app.feature.widgets.QuickAdd.save(api, kind, text)

    /** `GET /api/home/config` -> `{widgets, layout}` (src/ui/routes/home.py:56-59). */
    suspend fun config(): JsonElement = json("/api/home/config")

    /** `PUT /api/prefs/home_dashboard {value}` (src/settings/routes/prefs.py:187-206); null resets to the default. */
    suspend fun saveLayout(value: JsonElement) {
        api.putJson("/api/prefs/home_dashboard", buildJsonObject { put("value", value) })
    }

    /** `GET /api/home/weather` (src/ui/routes/home.py:61-70): forecast for the stored city. */
    suspend fun weather(): Weather = TodayWidgets.weather(json("/api/home/weather"))

    /** `GET /api/home/recent-chats?limit=&detail=rows|counts` (src/ui/routes/home.py:109-155). */
    suspend fun recentChats(limit: Int, counts: Boolean): RecentChats =
        TodayWidgets.recent(json("/api/home/recent-chats", mapOf("limit" to limit, "detail" to if (counts) "counts" else "rows")))

    /**
     * `GET /api/model-hosts/status?wait=` (src/models/routes/hosts.py:135-155); cached states first and one short
     * wait when a host was never probed, as ui/boot/homeDashboard.js:638-643.
     */
    suspend fun hosts(): List<HostStatus> {
        val first = TodayWidgets.hosts(json("/api/model-hosts/status", mapOf("wait" to "false")))
        if (first.none { it.state == "unknown" }) return first
        return attempt { TodayWidgets.hosts(json("/api/model-hosts/status", mapOf("wait" to "true"))) }.getOrDefault(first)
    }

    /**
     * Mail widget: unread state, urgency (`GET /api/email/urgency-state`, src/mail/routes/) and, for
     * Titles, the newest cached unread (`GET /api/email/list?filter=unread&cached_only=1`, src/mail/routes/).
     */
    suspend fun mail(rows: Int, wantRows: Boolean): MailState {
        val state = json("/api/email/unread-state", mapOf("folder" to "INBOX"))
        if (((state as? kotlinx.serialization.json.JsonObject)?.get("configured") as? kotlinx.serialization.json.JsonPrimitive)?.content == "false") {
            return MailState(false)
        }
        val urgency = attempt { json("/api/email/urgency-state") }.getOrNull()
        val list = if (wantRows) attempt {
            json("/api/email/list", mapOf("folder" to "INBOX", "filter" to "unread", "limit" to rows, "cached_only" to 1))
        }.getOrNull() else null
        return TodayWidgets.mail(state, urgency, list, wantRows)
    }

    /** `POST /api/autonomy/stop_all` -> `{chats, helpers, wakeups}` (src/agent/routes/autonomy.py:153-156, src/agent/autonomy.py:1080). */
    suspend fun stopAll() {
        api.postJson("/api/autonomy/stop_all")
    }

    /** One of a status record's actions (`POST /api/status/{kind}/{id}/{action}`). */
    suspend fun statusAction(rec: dev.outis.app.feature.status.StatusRecord, action: String) {
        dev.outis.app.feature.status.StatusApi(api).act(rec, action)
    }

    /** A Needs you row's own button. */
    suspend fun run(action: NeedsAction) {
        api.postJson(action.url)
    }
}
