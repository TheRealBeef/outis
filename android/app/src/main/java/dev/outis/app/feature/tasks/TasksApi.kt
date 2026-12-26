package dev.outis.app.feature.tasks

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.TrashRef
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import io.ktor.client.statement.readRawBytes
import io.ktor.http.HttpMethod
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.KSerializer
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put
import java.time.LocalDate

/**
 * Endpoints of the Tasks + Calendar screens. Every call goes through [OutisApi] (device auth,
 * `X-TZ-Name` / `X-TZ-Offset`, which the todo routes read for "day" and plain dates:
 * src/tasks/routes/tasks.py:76-87).
 */
/** List size from which [TasksApi] decodes rows off Main. */
private const val OFF_MAIN_LIST = 200

class TasksApi(private val api: OutisApi) {

    private suspend fun obj(path: String, params: Map<String, Any?> = emptyMap()): JsonObject = api.get(path, params).jsonElement().jsonObject

    private suspend fun <T> listOf(o: JsonObject, key: String, ser: KSerializer<T>): List<T> {
        val arr = o[key] as? JsonArray ?: return emptyList()
        return if (arr.size < OFF_MAIN_LIST) OutisJson.decodeFromJsonElement(ListSerializer(ser), arr)
        else withContext(Dispatchers.Default) { OutisJson.decodeFromJsonElement(ListSerializer(ser), arr) }
    }

    /** `GET /api/todos/lists?include_closed=` -> `{lists}` (src/tasks/routes/tasks.py:183-196). */
    suspend fun lists(): List<TodoList> = listOf(obj("/api/todos/lists"), "lists", TodoList.serializer())

    /** `GET /api/todos/folders` -> `{folders}` (src/tasks/routes/tasks.py:536-543). */
    suspend fun folders(): List<TodoFolder> = listOf(obj("/api/todos/folders"), "folders", TodoFolder.serializer())

    /** `GET /api/todos/tags` -> `{tags}` (src/tasks/routes/tasks.py:623-639). */
    suspend fun tags(): List<TodoTag> = listOf(obj("/api/todos/tags"), "tags", TodoTag.serializer())

    /**
     * `GET /api/todos/items?view=&list_id=&days=&q=&tag=` -> `{view, items}` (src/tasks/routes/tasks.py:198-212;
     * views src/tasks/store.py:20).
     */
    suspend fun items(
        view: String, listId: String? = null, days: Int? = null, q: String? = null, tag: String? = null,
        limit: Int? = null, offset: Int? = null, project: String? = null,
    ): List<TodoItem> =
        listOf(
            obj("/api/todos/items", mapOf("view" to view, "list_id" to listId, "days" to days, "q" to q?.takeIf { it.isNotBlank() }, "tag" to tag,
                "limit" to limit, "offset" to offset?.takeIf { it > 0 }, "project" to project)),
            "items", TodoItem.serializer(),
        )

    /** `GET /api/todos/counts` -> `{today, upcoming}`: drawer counts without item bodies (src/tasks/routes/tasks.py). */
    suspend fun counts(): Map<String, Int> =
        obj("/api/todos/counts").mapNotNull { (k, v) -> (v as? JsonPrimitive)?.content?.toIntOrNull()?.let { k to it } }.toMap()

    /** `GET /api/todos/items/{id}` -> task (src/tasks/routes/tasks.py:321-330). */
    suspend fun item(id: String): TodoItem =
        api.get("/api/todos/items/${enc(id)}").decode(TodoItem.serializer())

    /** `GET /api/todos/items/{id}/subtasks` -> `{items}` (src/tasks/routes/tasks.py:308-319). */
    suspend fun subtasks(id: String): List<TodoItem> = listOf(obj("/api/todos/items/${enc(id)}/subtasks"), "items", TodoItem.serializer())

    /** `POST /api/todos/items` ItemBody -> `{ok, message, id}` (src/tasks/routes/tasks.py:22-41, 371-382). */
    suspend fun create(body: JsonObject): String? {
        val o = api.postJson("/api/todos/items", body).jsonElement().jsonObject
        return (o["id"] as? JsonPrimitive)?.contentOrNull
    }

    /** `PATCH /api/todos/items/{id}` ItemBody (`title` renames; src/tasks/routes/tasks.py:410-421). */
    suspend fun update(id: String, body: JsonObject) {
        api.patchJson("/api/todos/items/${enc(id)}", body)
    }

    /** `POST /api/todos/items/order {ids}`: board lane order (evenly spaced, synced sort_order). */
    suspend fun orderItems(ids: List<String>) {
        api.postJson("/api/todos/items/order", body("ids" to ids))
    }

    /** `POST /api/todos/items/{id}/complete?done=` (src/tasks/routes/tasks.py:423-428). */
    suspend fun complete(id: String, done: Boolean) {
        api.send(HttpMethod.Post, "/api/todos/items/${enc(id)}/complete", params = mapOf("done" to done.toString()))
    }

    /** `POST /api/todos/items/{id}/wont-do {on}`: Won't do (status -1) on / off. */
    suspend fun wontDo(id: String, on: Boolean) {
        api.postJson("/api/todos/items/${enc(id)}/wont-do", body("on" to on))
    }

    // ── wiki to-do lines (src/vault/routes/open_items.py) ────────

    /** `GET /api/vault/open-items?type=task&status=open` -> the open to-do lines of wiki pages. */
    suspend fun wikiTodos(): List<WikiTodo> = TasksWiki.parse(obj("/api/vault/open-items", mapOf("type" to "task", "status" to "open")))

    /** `POST /api/vault/open-items/tick|untick {handle}` -> `{ok, text, undo}`: the toast text and the undo run id. */
    suspend fun tickWikiLine(handle: String, on: Boolean): Pair<String?, String?> {
        val o = api.postJson("/api/vault/open-items/${if (on) "tick" else "untick"}", body("handle" to handle)).jsonElement().jsonObject
        return o.stringOrNull("text")?.takeIf { it.isNotBlank() } to o.stringOrNull("undo")?.takeIf { it.isNotBlank() }
    }

    /** `POST /api/bulk-tidy/undo {run_id}`: Undo of a wiki line change (static/js/vault/openItems.js `_undo`). */
    suspend fun undoRun(runId: String) {
        api.postJson("/api/bulk-tidy/undo", body("run_id" to runId))
    }

    /** `POST /api/todos/items/{id}/checklist/{key}?done=` (src/tasks/routes/tasks.py:430-434; key = entry id or index). */
    suspend fun check(id: String, key: String, done: Boolean) {
        api.send(HttpMethod.Post, "/api/todos/items/${enc(id)}/checklist/${enc(key)}", params = mapOf("done" to done.toString()))
    }

    /** `DELETE /api/todos/items/{id}` -> `{ok, undo: {source, id}}`: the task is in the Trash (src/tasks/routes/tasks.py:436-441). */
    suspend fun delete(id: String): Pair<String, String> {
        val o = api.delete("/api/todos/items/${enc(id)}").jsonElement().jsonObject
        val undo = o["undo"] as? JsonObject
        val source = (undo?.get("source") as? JsonPrimitive)?.contentOrNull ?: "tasks"
        val uid = (undo?.get("id") as? JsonPrimitive)?.contentOrNull ?: id
        return source to uid
    }

    /** `POST /api/trash/{source}/{id}/restore`: the delete toast's Undo (src/data/routes/trash.py:66-70; static/js/data/trash.js:60). */
    suspend fun restore(source: String, id: String) {
        api.postJson("/api/trash/${enc(source)}/${enc(id)}/restore")
    }

    /** `POST /api/todos/items/{id}/dismiss-conflict` (src/tasks/routes/tasks.py:443-456). */
    suspend fun dismissConflict(id: String) {
        api.postJson("/api/todos/items/${enc(id)}/dismiss-conflict")
    }

    // ── TickTick integration (optional sync; src/integrations/routes/ticktick.py, Settings > Integrations) ───

    /**
     * `GET /api/integrations/ticktick/status` plus the task-reminder state of `GET /api/todos/reminders`
     * (a task setting, src/tasks/routes/tasks.py `reminders_status`), merged into one [SyncStatus].
     */
    suspend fun syncStatus(reminders: Boolean = true): SyncStatus =
        api.get("/api/integrations/ticktick/status").decode(SyncStatus.serializer())
            .let { if (reminders) withReminders(it) else it }

    private suspend fun withReminders(st: SyncStatus): SyncStatus = attempt {
        val r = obj("/api/todos/reminders")
        st.copy(reminders = (r["reminders"] as? JsonPrimitive)?.content == "true",
            remindersAllowed = (r["reminders_allowed"] as? JsonPrimitive)?.content == "true")
    }.getOrDefault(st)

    /**
     * `POST /api/integrations/ticktick/token {token}`: a token connects (400 when TickTick rejects it) and pulls;
     * an empty token disconnects and returns `disconnected_until` (the Undo window).
     */
    suspend fun setToken(token: String): JsonObject =
        api.postJson("/api/integrations/ticktick/token", body("token" to token)).jsonElement().jsonObject

    /** `POST /api/integrations/ticktick/reconnect`: Undo of Disconnect; 410 when the kept token is gone. */
    suspend fun reconnect(): JsonObject =
        api.postJson("/api/integrations/ticktick/reconnect").jsonElement().jsonObject

    /** `POST /api/integrations/ticktick/settings {interval_minutes}` (0-1440, 0 = on demand) -> the status. */
    suspend fun setSyncInterval(minutes: Int): SyncStatus = withReminders(
        api.postJson("/api/integrations/ticktick/settings", body("interval_minutes" to minutes)).decode(SyncStatus.serializer()))

    /**
     * `GET /api/auth/settings` -> `notify_sources` (the "Task reminders" box saves `reminders` in it: true / false /
     * "auto"; static/js/settings/cardDefs.js:940-985 `_tasksReminders`). Null when the account cannot read settings.
     */
    suspend fun notifySources(): JsonObject? = attempt { obj("/api/auth/settings")["notify_sources"] as? JsonObject ?: JsonObject(emptyMap()) }.getOrNull()

    /** `POST /api/auth/settings {notify_sources}` merged with [reminders] (admin; src/app/routes/auth.py:1002-1056). */
    suspend fun setReminders(saved: JsonObject, reminders: JsonElement) {
        api.postJson("/api/auth/settings", buildJsonObject { put("notify_sources", JsonObject(LinkedHashMap(saved).apply { put("reminders", reminders) })) })
    }

    /** `POST /api/todos/drafts/discard {ids}` (src/tasks/routes/tasks.py:384-397): drop unedited "+ New" drafts. */
    suspend fun discardDrafts(ids: List<String>? = null): Int {
        val o = api.postJson("/api/todos/drafts/discard", body("ids" to ids)).jsonElement().jsonObject
        return o.stringOrNull("discarded")?.toIntOrNull() ?: 0
    }

    /** `GET /api/entities/{id}` -> its links (src/entities/routes.py:276-285); the task ids linked to it (tasks/index.js:418-430 `_setEntityFilter`). */
    suspend fun entityTaskIds(entityId: String): Set<String> {
        val links = obj("/api/entities/${enc(entityId)}")["links"] as? JsonArray ?: return emptySet()
        return links.mapNotNull { l ->
            val o = l as? JsonObject ?: return@mapNotNull null
            if (o.stringOrNull("target_type") == "task") o.stringOrNull("target_id") else null
        }.toSet()
    }

    /** `GET /api/entities?q=` -> `{entities}` (src/entities/routes.py:127-138; the web's entity picker). Pairs of id, name. */
    suspend fun searchEntities(q: String): List<Pair<String, String>> {
        val arr = obj("/api/entities", mapOf("q" to q.trim().ifBlank { null }))["entities"] as? JsonArray ?: return emptyList()
        return arr.mapNotNull { e -> (e as? JsonObject)?.let { o -> o.stringOrNull("id")?.let { it to (o.stringOrNull("name") ?: it) } } }
    }

    /** `POST /api/integrations/ticktick/sync`: push, then pull. */
    suspend fun syncNow() {
        api.postJson("/api/integrations/ticktick/sync")
    }

    /**
     * `GET /api/todos/calendar?start=&end=&include_done=false` -> `{events}`: dated tasks, repeats
     * expanded (src/tasks/routes/tasks.py:214-239; src/tasks/store.py:332-410). Dates without a time are
     * read in the viewer's zone; the web sends `YYYY-MM-DD` (static/js/tasks/calendar.js:131-135).
     */
    suspend fun calendarTasks(start: LocalDate, end: LocalDate): List<CalEntryDto> = listOf(
        obj("/api/todos/calendar", mapOf("start" to start.toString(), "end" to end.toString(), "include_done" to "false")),
        "events", CalEntryDto.serializer(),
    )

    /** `GET /api/calendar/events?start=&end=` -> `{events}`: subscribed, read-only (src/tasks/routes/calendar.py:992-1056). */
    suspend fun subscribedEvents(start: LocalDate, end: LocalDate): List<CalEntryDto> = listOf(
        obj("/api/calendar/events", mapOf("start" to start.toString(), "end" to end.toString())),
        "events", CalEntryDto.serializer(),
    )

    /**
     * `GET /api/calendar/events/{uid}` -> `{event}` (src/tasks/routes/calendar.py `get_event`; a
     * recurrence instance uid resolves to its series). 404 when gone.
     */
    suspend fun subscribedEvent(uid: String): CalEntryDto =
        OutisJson.decodeFromJsonElement(
            CalEntryDto.serializer(),
            obj("/api/calendar/events/" + java.net.URLEncoder.encode(uid, "UTF-8").replace("+", "%20"))["event"]!!,
        )

    /** `GET /api/calendar/calendars` -> `{calendars}` (src/tasks/routes/calendar.py:974-990). */
    suspend fun calendars(): List<SubscribedCalendar> = listOf(obj("/api/calendar/calendars"), "calendars", SubscribedCalendar.serializer())

    /**
     * `GET /api/prefs` -> flat object of user-editable keys (src/settings/routes/prefs.py:152-156).
     * `calendar_week_start` is read when present.
     */
    suspend fun weekStartPref(): String? = obj("/api/prefs").stringOrNull("calendar_week_start")

    // ── quick add ───────────────────────────────────────────────────

    /**
     * `POST /api/calendar/quick-parse {text, tz, tz_offset}` -> `{ok, task}` (src/tasks/routes/calendar.py:1338-1523;
     * the web's static/js/tasks/quickAdd.js `parseLine`). The utility model reads the line; `{ok:false, error}`
     * (no model, unreadable reply) throws, and the caller saves the line as typed.
     */
    suspend fun quickParse(text: String, zone: java.time.ZoneId = java.time.ZoneId.systemDefault()): ParsedTask {
        val offset = zone.rules.getOffset(java.time.Instant.now()).totalSeconds / 60
        val o = api.postJson("/api/calendar/quick-parse", buildJsonObject {
                put("text", text); put("tz", zone.id); put("tz_offset", offset)
            }).jsonElement().jsonObject
        val ok = (o["ok"] as? JsonPrimitive)?.contentOrNull == "true"
        if (!ok) throw IllegalStateException(o.stringOrNull("error") ?: "Could not read the text")
        val task = o["task"] as? JsonObject ?: return ParsedTask()
        return OutisJson.decodeFromJsonElement(ParsedTask.serializer(), task)
    }

    // ── lists and folders (src/tasks/routes/tasks.py:475-573) ───────

    private suspend fun listOut(r: io.ktor.client.statement.HttpResponse): TodoList? =
        attempt { r.decode(TodoList.serializer()) }.getOrNull()

    /** `POST /api/todos/lists {name, kind, color?, folder_id?}` -> the new list (src/tasks/routes/tasks.py:475-480). */
    suspend fun createList(name: String, kind: String, color: String? = null, folderId: String? = null): TodoList? =
        listOut(api.postJson("/api/todos/lists", body("name" to name, "kind" to kind, "color" to color, "folder_id" to folderId)))

    /**
     * `PATCH /api/todos/lists/{id}` ListBody: name / color / closed (archive) / folder_id ("" = none) /
     * view_mode ("list" | "kanban") / icon (src/tasks/routes/tasks.py:482-488).
     */
    suspend fun updateList(id: String, body: JsonObject): TodoList? = listOut(api.patchJson("/api/todos/lists/${enc(id)}", body))

    /** `GET /api/todos/lists?include_closed=true`: archived lists too (the Archived group). */
    suspend fun allLists(): List<TodoList> =
        listOf(obj("/api/todos/lists", mapOf("include_closed" to "true")), "lists", TodoList.serializer())

    /** `GET /api/todos/lists/{id}/delete-info` (src/tasks/routes/tasks.py:499-504). */
    suspend fun deleteInfo(id: String): DeleteInfo =
        api.get("/api/todos/lists/${enc(id)}/delete-info").decode(DeleteInfo.serializer())

    /** `DELETE /api/todos/lists/{id}?confirm=true` -> `{undo:{source:"task_lists", id}}` (src/tasks/routes/tasks.py:506-516). */
    suspend fun deleteList(id: String): TrashRef {
        val o = api.send(HttpMethod.Delete, "/api/todos/lists/${enc(id)}", params = mapOf("confirm" to "true")).jsonElement().jsonObject
        val undo = o["undo"] as? JsonObject
        return TrashRef(undo?.stringOrNull("source") ?: "task_lists", undo?.stringOrNull("id") ?: id)
    }

    /** `POST /api/todos/lists/order {ids}` (src/tasks/routes/tasks.py:586-590). */
    suspend fun orderLists(ids: List<String>) {
        api.postJson("/api/todos/lists/order", body("ids" to ids))
    }

    /** `POST /api/todos/folders {name}` -> `{id, name}` (src/tasks/routes/tasks.py:545-548). */
    suspend fun createFolder(name: String): String? =
        api.postJson("/api/todos/folders", body("name" to name)).jsonElement().jsonObject.stringOrNull("id")

    /** `PATCH /api/todos/folders/{id} {name}` (src/tasks/routes/tasks.py:550-554). */
    suspend fun renameFolder(id: String, name: String) {
        api.patchJson("/api/todos/folders/${enc(id)}", body("name" to name))
    }

    /** `DELETE /api/todos/folders/{id}` -> `{undo}` (src/tasks/routes/tasks.py:556-560); [restoreFolder] takes the undo back. */
    suspend fun deleteFolder(id: String): JsonElement? =
        api.delete("/api/todos/folders/${enc(id)}").jsonElement().jsonObject["undo"]

    /** `POST /api/todos/folders/restore {undo}` (src/tasks/routes/tasks.py:562-568). */
    suspend fun restoreFolder(undo: JsonElement?) {
        api.postJson("/api/todos/folders/restore", buildJsonObject { if (undo != null) put("undo", undo) })
    }

    // ── kanban sections (src/tasks/routes/tasks.py:576-620) ─────────

    suspend fun columns(listId: String): List<TodoColumn> =
        listOf(obj("/api/todos/lists/${enc(listId)}/columns"), "columns", TodoColumn.serializer())

    suspend fun createColumn(listId: String, name: String) {
        api.postJson("/api/todos/lists/${enc(listId)}/columns", body("name" to name))
    }

    suspend fun orderColumns(listId: String, ids: List<String>) {
        api.postJson("/api/todos/lists/${enc(listId)}/columns/order", body("ids" to ids))
    }

    suspend fun renameColumn(id: String, name: String) {
        api.patchJson("/api/todos/columns/${enc(id)}", body("name" to name))
    }

    /** `DELETE /api/todos/columns/{id}` -> `{undo}`; 400 for a section already in TickTick. */
    suspend fun deleteColumn(id: String): JsonElement? =
        api.delete("/api/todos/columns/${enc(id)}").jsonElement().jsonObject["undo"]

    suspend fun restoreColumn(undo: JsonElement?) {
        api.postJson("/api/todos/columns/restore", buildJsonObject { if (undo != null) put("undo", undo) })
    }

    // ── Tasks parity routes (src/tasks/routes/parity.py) ────────────

    /** `GET /api/todos/items?view=filter&filter_id=` -> a saved filter's tasks (404 when the filter is gone). */
    suspend fun filterItems(filterId: String, q: String? = null): List<TodoItem> = listOf(
        obj("/api/todos/items", mapOf("view" to "filter", "filter_id" to filterId, "q" to q?.takeIf { it.isNotBlank() })),
        "items", TodoItem.serializer(),
    )

    /** `GET /api/todos/filters` -> `{filters}`. */
    suspend fun filters(): List<TaskFilter> = listOf(obj("/api/todos/filters"), "filters", TaskFilter.serializer())

    /** `POST /api/todos/filters` (new) or `PUT /api/todos/filters/{id}` -> the saved filter; 400 for a bad or taken name. */
    suspend fun saveFilter(f: TaskFilter, id: String? = null): TaskFilter {
        val body = OutisJson.encodeToJsonElement(TaskFilter.serializer(), f).jsonObject.let { o -> JsonObject(o - "id") }
        val r = if (id.isNullOrBlank()) api.postJson("/api/todos/filters", body) else api.putJson("/api/todos/filters/${enc(id)}", body)
        return r.decode(TaskFilter.serializer())
    }

    /** `DELETE /api/todos/filters/{id}` -> `{filter}`: the deleted one, for Undo. */
    suspend fun deleteFilter(id: String): TaskFilter? {
        val o = api.delete("/api/todos/filters/${enc(id)}").jsonElement().jsonObject
        return (o["filter"] as? JsonObject)?.let { attempt { OutisJson.decodeFromJsonElement(TaskFilter.serializer(), it) }.getOrNull() }
    }

    /** One batch result: the bulk run to undo (null = nothing changed) and how many tasks changed. */
    data class BatchResult(val runId: String?, val changed: Int)

    /** `POST /api/todos/items/batch {ids, op, value}` -> `{run_id, changed}`; one Undo for the whole change. */
    suspend fun batch(ids: List<String>, op: String, value: String? = null): BatchResult {
        val o = api.postJson("/api/todos/items/batch", body("ids" to ids, "op" to op, "value" to value)).jsonElement().jsonObject
        return BatchResult(o.stringOrNull("run_id")?.takeIf { it.isNotBlank() }, o.stringOrNull("changed")?.toIntOrNull() ?: 0)
    }

    /** `POST /api/todos/batch/{run_id}/undo` (409 when undone already). */
    suspend fun undoBatch(runId: String) {
        api.postJson("/api/todos/batch/${enc(runId)}/undo")
    }

    /** `POST /api/todos/plan-day` -> a draft (502 when the planner cannot answer). Nothing changes. */
    suspend fun planDay(): PlanDraft = api.postJson("/api/todos/plan-day").decode(PlanDraft.serializer())

    /** `POST /api/todos/plan-day/apply {plan}` -> `{run: {id}|null, changed}`: the run's id for Undo (`/runs/{id}/undo`). */
    suspend fun applyPlan(plan: List<PlanStep>): Pair<String?, Int> {
        val steps = OutisJson.encodeToJsonElement(ListSerializer(PlanStep.serializer()), plan)
        val o = api.postJson("/api/todos/plan-day/apply", buildJsonObject { put("plan", steps) }).jsonElement().jsonObject
        return (o["run"] as? JsonObject)?.stringOrNull("id") to (o.stringOrNull("changed")?.toIntOrNull() ?: 0)
    }

    /** `GET /api/projects?status=active` -> the projects a task can link to. */
    suspend fun projects(): List<ProjectChoice> {
        val arr = obj("/api/projects", mapOf("status" to "active"))["projects"] as? JsonArray ?: return emptyList()
        return arr.mapNotNull { (it as? JsonObject)?.let { o -> o.stringOrNull("id")?.let { id -> ProjectChoice(id, o.stringOrNull("name") ?: id) } } }
    }

    // ── T16 attachments, duplicate, templates, Stats (src/tasks/routes/extras.py) ───

    /** `POST /items/{id}/attachments {kind, ref, title}` -> the attachment (the same kind + ref twice gives the first). */
    suspend fun attach(id: String, kind: String, ref: String, title: String?): TaskAttachment {
        val o = api.postJson("/api/todos/items/${enc(id)}/attachments", body("kind" to kind, "ref" to ref, "title" to title)).jsonElement().jsonObject
        return OutisJson.decodeFromJsonElement(TaskAttachment.serializer(), o["attachment"]!!)
    }

    /** `DELETE /items/{id}/attachments/{aid}` (Undo = attach it again). */
    suspend fun detach(id: String, attachmentId: String) {
        api.delete("/api/todos/items/${enc(id)}/attachments/${enc(attachmentId)}")
    }

    /** `POST /items/{id}/duplicate` -> (the copy's id, run id for Undo via [undoTaskRun]). */
    suspend fun duplicateItem(id: String): Pair<String?, String?> {
        val o = api.postJson("/api/todos/items/${enc(id)}/duplicate").jsonElement().jsonObject
        return o.stringOrNull("id") to o.stringOrNull("run_id")?.takeIf { it.isNotBlank() }
    }

    suspend fun templates(): List<TaskTemplate> = listOf(obj("/api/todos/templates"), "templates", TaskTemplate.serializer())

    /** `POST /templates {kind:"task", item_id | kind:"list", list_id, name?}`; 400 for a taken name. */
    suspend fun saveTemplate(kind: String, id: String, name: String?): TaskTemplate =
        api.postJson("/api/todos/templates", body("kind" to kind, if (kind == "list") "list_id" to id else "item_id" to id, "name" to name))
            .decode(TaskTemplate.serializer())

    suspend fun renameTemplate(id: String, name: String): TaskTemplate =
        api.patchJson("/api/todos/templates/${enc(id)}", body("name" to name)).decode(TaskTemplate.serializer())

    /** `DELETE /templates/{id}` -> `{template}` whole, for [restoreTemplate]. */
    suspend fun deleteTemplate(id: String): JsonObject? =
        api.delete("/api/todos/templates/${enc(id)}").jsonElement().jsonObject["template"] as? JsonObject

    suspend fun restoreTemplate(template: JsonObject) {
        api.postJson("/api/todos/templates/restore", buildJsonObject { put("template", template) })
    }

    /** What using a template made: a task (Undo = run) or a list (Undo = delete the list to the Trash). */
    data class TemplateUse(val kind: String, val id: String?, val listId: String?, val runId: String?)

    /** `POST /templates/{id}/use` {list_id?} (task) or {name?} (list). */
    suspend fun useTemplate(id: String, listId: String? = null, name: String? = null): TemplateUse {
        val o = api.postJson("/api/todos/templates/${enc(id)}/use", body("list_id" to listId, "name" to name)).jsonElement().jsonObject
        return TemplateUse(o.stringOrNull("kind") ?: "task", o.stringOrNull("id"), o.stringOrNull("list_id"), o.stringOrNull("run_id")?.takeIf { it.isNotBlank() })
    }

    /** `GET /stats?days=` (7..731). */
    suspend fun stats(days: Int = 365): TaskStats = api.get("/api/todos/stats", mapOf("days" to days)).decode(TaskStats.serializer())

    /** `GET /api/vault/search?q=&limit=40` -> wiki pages as (path, title). */
    suspend fun searchPages(q: String): List<Pair<String, String>> {
        val arr = obj("/api/vault/search", mapOf("q" to q, "limit" to 40))["items"] as? JsonArray ?: return emptyList()
        return arr.mapNotNull { (it as? JsonObject)?.let { o -> o.stringOrNull("path")?.let { p -> p to (o.stringOrNull("title") ?: p) } } }
    }

    /** `GET /api/workspace/files/find?q=` -> files (not folders) as (path, name). */
    suspend fun searchFiles(q: String): List<Pair<String, String>> {
        val arr = obj("/api/workspace/files/find", mapOf("q" to q))["entries"] as? JsonArray ?: return emptyList()
        return arr.mapNotNull { e ->
            val o = e as? JsonObject ?: return@mapNotNull null
            if (o.stringOrNull("kind") == "folder" || o.stringOrNull("is_dir") == "true") return@mapNotNull null
            o.stringOrNull("path")?.let { p -> p to (o.stringOrNull("name") ?: p.substringAfterLast('/')) }
        }
    }

    /** `GET /api/email/search?q=&limit=30` -> emails with a Message-ID as (Message-ID, subject). */
    suspend fun searchEmails(q: String): List<Pair<String, String>> {
        val arr = obj("/api/email/search", mapOf("q" to q, "limit" to 30))["emails"] as? JsonArray ?: return emptyList()
        return arr.mapNotNull { e ->
            val o = e as? JsonObject ?: return@mapNotNull null
            o.stringOrNull("message_id")?.takeIf { it.isNotBlank() }?.let { it to (o.stringOrNull("subject")?.ifBlank { null } ?: "(no subject)") }
        }
    }

    // ── background jobs' task changes, one Undo per run (src/tasks/batches.py) ───

    /** `GET /api/todos/runs` -> `{runs}` newest first. */
    suspend fun taskRuns(): List<TaskChangeRun> = listOf(obj("/api/todos/runs"), "runs", TaskChangeRun.serializer())

    /** `POST /api/todos/runs/{id}/undo`: the run after its Undo (`undone`, `skipped`); 409 when undone already. */
    suspend fun undoTaskRun(id: String): TaskChangeRun =
        api.postJson("/api/todos/runs/${enc(id)}/undo").decode(TaskChangeRun.serializer())

    // ── comments (TickTick only; src/integrations/routes/ticktick.py) ───

    /** 409 when TickTick is not connected or the task is not synced yet. */
    suspend fun comments(id: String): List<TaskComment> =
        listOf(obj("/api/integrations/ticktick/tasks/${enc(id)}/comments"), "comments", TaskComment.serializer())

    suspend fun addComment(id: String, text: String) {
        api.postJson("/api/integrations/ticktick/tasks/${enc(id)}/comments", body("text" to text))
    }

    // ── subscribed calendars (src/tasks/routes/calendar.py:944-1335) ───

    /** `POST /api/calendar/sync`: pull the CalDAV calendars now. */
    suspend fun syncCalendars() {
        api.postJson("/api/calendar/sync")
    }

    /** `PUT /api/calendar/calendars/{id}?name=&color=` (query parameters; src/tasks/routes/calendar.py:1069-1090). */
    suspend fun updateCalendar(id: String, name: String? = null, color: String? = null) {
        api.send(HttpMethod.Put, "/api/calendar/calendars/${enc(id)}", params = mapOf("name" to name, "color" to color))
    }

    /** `DELETE /api/calendar/calendars/{id}`: the calendar and its events (src/tasks/routes/calendar.py:954-972). */
    suspend fun deleteCalendar(id: String) {
        api.delete("/api/calendar/calendars/${enc(id)}")
    }

    /** `POST /api/calendar/import` multipart `file` (src/tasks/routes/calendar.py:1096-1270): a new or same-named calendar. */
    suspend fun importIcs(fileName: String, bytes: ByteArray) {
        api.postMultipart("/api/calendar/import", files = listOf(OutisApi.FilePart("file", fileName, "text/calendar", bytes)))
    }

    /** `GET /api/calendar/export/{id}` -> the .ics text (src/tasks/routes/calendar.py:1273-1335). */
    suspend fun exportIcs(id: String): ByteArray = api.get("/api/calendar/export/${enc(id)}").readRawBytes()

    /** `PUT /api/prefs/calendar_week_start {value}` ("mon" | "sun"; src/settings/routes/prefs.py:88-89, 187-191). */
    suspend fun setWeekStart(value: String) {
        api.putJson("/api/prefs/calendar_week_start", body("value" to value))
    }

    companion object {
        fun enc(s: String): String = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")

        fun body(vararg pairs: Pair<String, Any?>): JsonObject = buildJsonObject {
            for ((k, v) in pairs) when (v) {
                null -> {}
                is String -> put(k, v)
                is Boolean -> put(k, v)
                is Number -> put(k, v)
                is JsonElement -> put(k, v)
                is List<*> -> put(k, JsonArray(v.map { JsonPrimitive(it.toString()) }))
                else -> put(k, v.toString())
            }
        }
    }
}
