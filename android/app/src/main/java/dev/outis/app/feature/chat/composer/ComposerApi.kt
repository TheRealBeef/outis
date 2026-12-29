package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.PlanState
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put

internal fun JsonElement?.obj(): JsonObject? = this as? JsonObject
internal fun JsonElement?.arr(): List<JsonElement> = (this as? JsonArray).orEmpty()
internal fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.contentOrNull
internal fun JsonObject.bool(k: String): Boolean = (this[k] as? JsonPrimitive)?.booleanOrNull ?: false

/** A persona row of `GET /api/personas` (src/chat/routes/presets.py:93; built-ins src/agent/personas/registry.py:55-156). */
data class Persona(val id: String, val name: String, val mode: String, val description: String, val planDefault: Boolean, val planLocked: Boolean) {
    val agent: Boolean get() = mode != "chat"
}

data class PersonaList(val personas: List<Persona>, val default: String?, val current: String?)

/** One model route of `GET /api/models` (src/models/routes/models.py:1728-1760). */
data class ModelRoute(
    val endpointId: String?,
    val endpointName: String,
    val url: String,
    val category: String,
    val offline: Boolean,
    val models: List<String>,
    val metadata: Map<String, JsonObject>,
)

/** One Thinking choice (static/js/models/picker.js:1153-1185). */
data class ThinkingChoice(val value: String, val label: String, val desc: String = "", val aliases: List<String> = emptyList())

/** A popup row: a reference, an entity, or a slash command. */
sealed interface PopupItem {
    val title: String
    val help: String
    data class RefItem(val ref: Ref, val detail: String) : PopupItem {
        override val title get() = ref.label
        override val help get() = listOf(refKindLabel(ref.kind), detail).filter { it.isNotBlank() }.joinToString(" · ")
    }
    data class EntityItem(val id: String, val name: String, val kind: String, val summary: String) : PopupItem {
        override val title get() = "@$name"
        override val help get() = listOf(kind.replaceFirstChar { it.uppercase() }, summary).filter { it.isNotBlank() }.joinToString(" · ")
    }
    data class CommandItem(val cmd: SlashCommand) : PopupItem {
        override val title get() = cmd.token
        override val help get() = cmd.help + if (cmd.action is SlashAction.Web) "  (opens in web)" else ""
    }
}

class ComposerApi(private val c: AppContainer) {
    private val api: OutisApi get() = c.api
    private val endpoints get() = dev.outis.app.feature.chat.ChatEndpoints(c.api)

    // ── personas ────────────────────────────────────────────────────

    /** `GET /api/personas?session_id=` → `{personas:[...], default, current?}` (src/chat/routes/presets.py:93). */
    suspend fun personas(sessionId: String?): PersonaList {
        val o = api.get("/api/personas", mapOf("session_id" to sessionId)).jsonElement().obj() ?: return PersonaList(emptyList(), null, null)
        val list = o["personas"].arr().mapNotNull { it.obj() }.filterNot { it.bool("hidden") }.mapNotNull { p ->
            val id = p.str("id") ?: return@mapNotNull null
            Persona(id, p.str("name") ?: id, p.str("mode") ?: "agent", p.str("description").orEmpty(), p.bool("plan_default"), p.bool("plan_locked"))
        }
        return PersonaList(list, o.str("default"), o.str("current"))
    }

    /** `POST /api/personas/switch` `{session_id, persona:"persona:<id>"}` → `{persona, from, marker_id}` (src/chat/routes/presets.py:346). */
    suspend fun switchPersona(sessionId: String, personaId: String): String? {
        val o = api.postJson("/api/personas/switch", buildJsonObject {
            put("session_id", sessionId); put("persona", "persona:$personaId")
        }).jsonElement().obj()
        return o?.str("marker_id")
    }

    // ── plan state ──────────────────────────────────────────────────

    /** `GET /api/plans/state?session_id=`: the chat's type; "" = what a new chat starts with. */
    suspend fun planState(sessionId: String): ChatTypeView? =
        ChatTypeView.from(api.get("/api/plans/state", mapOf("session_id" to sessionId)).jsonElement().obj())

    /** `PUT /api/plans/state`: the user's choice for the chat; [approval] only when picked here. */
    suspend fun setPlanState(sessionId: String, state: PlanState, approval: String? = null): ChatTypeView? =
        ChatTypeView.from(api.putJson("/api/plans/state", buildJsonObject {
            put("session_id", sessionId); put("state", state.wire)
            if (approval != null) put("approval", approval)
        }).jsonElement().obj())

    /** `POST /api/personas/handoff/{sid}/{marker_id}/undo` (src/chat/routes/presets.py:370). */
    suspend fun undoSwitch(sessionId: String, markerId: String) { endpoints.undoHandoff(sessionId, markerId) }

    // ── models ──────────────────────────────────────────────────────

    /** `GET /api/models?background=false` (or `refresh=true&wait_refresh=true`) (static/js/models/index.js:201-204, src/models/routes/models.py:1763). */
    suspend fun models(refresh: Boolean): List<ModelRoute> {
        val params = if (refresh) mapOf("refresh" to "true", "wait_refresh" to "true") else mapOf("background" to "false")
        val o = api.get("/api/models", params).jsonElement().obj() ?: return emptyList()
        return o["items"].arr().mapNotNull { it.obj() }.map { r ->
            val meta = r["models_metadata"].obj()?.mapNotNull { (k, v) -> v.obj()?.let { k to it } }?.toMap().orEmpty()
            ModelRoute(
                endpointId = r.str("endpoint_id"),
                endpointName = r.str("endpoint_name") ?: r.str("url").orEmpty(),
                url = r.str("url").orEmpty(),
                category = r.str("category") ?: "",
                offline = r.bool("offline"),
                models = r["models"].arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                metadata = meta,
            )
        }
    }

    /** `PATCH /api/session/{sid}` form `model, endpoint_url, endpoint_id` (static/js/models/picker.js:758-763). */
    suspend fun setSessionModel(sid: String, m: ModelPick) {
        val f = linkedMapOf("model" to m.model, "endpoint_url" to m.endpointUrl)
        m.endpointId?.let { f["endpoint_id"] = it }
        api.patchForm("/api/session/$sid", f)
    }

    /** `POST /api/session/{sid}/generation-settings` `{thinking_mode}` (src/chat/routes/history.py:1320-1377). */
    suspend fun setThinking(sid: String, value: String) {
        api.postJson("/api/session/$sid/generation-settings", buildJsonObject { put("thinking_mode", value.ifEmpty { "default" }) })
    }

    /** The chat's route and Thinking choice from its `/api/sessions` row (src/chat/routes/sessions.py:466-490). */
    suspend fun sessionRoute(sid: String): Pair<ModelPick?, String> {
        val row = api.get("/api/sessions").jsonElement().arr().mapNotNull { it.obj() }.firstOrNull { it.str("id") == sid } ?: return null to ""
        val model = row.str("model")
        val pick = if (model.isNullOrBlank()) null else ModelPick(model, row.str("endpoint_url").orEmpty(), row.str("endpoint_id"), row.str("endpoint_name"))
        return pick to (row.str("thinking_mode") ?: "")
    }

    /** `GET /api/default-chat` (src/models/routes/models.py:2776-2836). */
    suspend fun defaultRoute(): ModelPick? {
        val d = api.defaultChat()
        return d.model?.takeIf { it.isNotBlank() }?.let { ModelPick(it, d.endpointUrl.orEmpty(), d.endpointId, d.endpointName) }
    }

    /**
     * `GET /api/auth/settings` `chat_uploads_trusted`, `vision_max_image_side` (chat/fileHandler.js:36-62): whether
     * chips get the "from outside sources" toggle (off = every upload is outside anyway) and the Full size cap.
     */
    suspend fun uploadSettings(): Pair<Boolean, Int> {
        val o = api.get("/api/auth/settings").jsonElement().obj() ?: return true to 0
        val trusted = (o["chat_uploads_trusted"] as? JsonPrimitive)?.booleanOrNull != false
        val side = (o["vision_max_image_side"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt() ?: 0
        return trusted to side
    }

    /** `GET /api/auth/status` `privileges` (src/app/routes/auth.py:444-470; keys core/auth.py:24-39). */
    suspend fun privileges(): Privileges {
        val p = api.get("/api/auth/status").jsonElement().obj()?.get("privileges").obj() ?: return Privileges()
        fun f(k: String) = (p[k] as? JsonPrimitive)?.booleanOrNull ?: true
        return Privileges(agent = f("can_use_agent"), bash = f("can_use_bash"), research = f("can_use_research"))
    }

    /** `PUT /api/prefs/web_toggle` `{value:{agent, chat}}` — the one toggle the web mirrors (static/js/app.js:1726-1760). */
    suspend fun saveWebToggle(agent: Boolean, chat: Boolean) {
        api.putJson("/api/prefs/web_toggle", buildJsonObject { put("value", buildJsonObject { put("agent", agent); put("chat", chat) }) })
    }

    /** `GET /api/prefs/web_toggle` → `{key, value:{agent, chat}}` (src/settings/routes/prefs.py:158-163). */
    suspend fun webToggle(): Pair<Boolean, Boolean>? {
        val v = dev.outis.app.core.network.ServerPrefs(api).get("web_toggle").obj() ?: return null
        return ((v["agent"] as? JsonPrimitive)?.booleanOrNull ?: true) to ((v["chat"] as? JsonPrimitive)?.booleanOrNull ?: false)
    }

    // ── steer queue (src/chat/routes/steer.py) ──────────────────────

    suspend fun queue(sid: String): List<SteerItem> = SteerItem.list(api.get("/api/chat/queue/$sid").jsonElement())
    suspend fun enqueue(sid: String, text: String): SteerItem? =
        SteerItem.from(api.postJson("/api/chat/queue/$sid", buildJsonObject { put("text", text) }).jsonElement().obj()?.get("item"))
    suspend fun claim(sid: String): List<SteerItem> = SteerItem.list(api.postJson("/api/chat/queue/$sid/claim").jsonElement())
    suspend fun editQueued(sid: String, id: String, text: String): SteerItem? =
        SteerItem.from(api.patchJson("/api/chat/queue/$sid/$id", buildJsonObject { put("text", text) }).jsonElement().obj()?.get("item"))
    suspend fun removeQueued(sid: String, id: String) { api.delete("/api/chat/queue/$sid/$id") }

    // ── uploads / voice ─────────────────────────────────────────────

    /**
     * `POST /api/upload` multipart `files` (repeated) + `session_id` → `{files:[{id, name, mime, size, ...}]}`
     * (src/documents/routes/uploads.py:355; web static/js/chat/fileHandler.js:482-497). Progress via Ktor `onUpload`.
     */
    suspend fun upload(sessionId: String?, name: String, mime: String, bytes: ByteArray, outside: Boolean = false, onProgress: (Float) -> Unit): String {
        val resp = api.postMultipart(
            "/api/upload",
            fields = buildMap {
                if (!sessionId.isNullOrBlank()) put("session_id", sessionId)
                if (outside) put("outside", "1")
            },
            files = listOf(OutisApi.FilePart("files", name, mime, bytes)),
            onProgress = onProgress,
        )
        val body = attempt { resp.jsonElement() }.getOrNull()
        return body.obj()?.get("files").arr().firstOrNull().obj()?.str("id") ?: throw ApiException(500, "Upload gave no id")
    }

    /**
     * `POST /api/stt/transcribe` multipart `file` → `{text}` ("" = no speech heard); errors 400 empty, 413 too big,
     * 422 `bad_audio`, 502 `server_stt_failed`, 503 `no_server_stt` (src/speech/routes/stt.py; wording sttErrorText).
     */
    suspend fun transcribe(fileName: String, mime: String, bytes: ByteArray): String {
        val r = api.postMultipart("/api/stt/transcribe", files = listOf(OutisApi.FilePart("file", fileName, mime, bytes)))
        return r.jsonElement().obj()?.str("text").orEmpty()
    }

    /** `GET /api/stt/stats` (enabled, available = server engine) + `/api/prefs/speech` (engine choice). */
    suspend fun speechSetup(): Triple<Boolean, Boolean, dev.outis.app.feature.chat.SpeechEngines.Pref> {
        val stats = attempt { api.get("/api/stt/stats").jsonElement().obj() }.getOrNull()
        val pref = attempt { api.get("/api/prefs/speech").jsonElement().obj()?.get("value").obj() }.getOrNull()
        val enabled = stats?.let { it.bool("enabled") || (it.str("provider") ?: "disabled") != "disabled" } ?: false
        return Triple(enabled, stats?.bool("available") ?: false,
            dev.outis.app.feature.chat.SpeechEngines.parse(pref?.str("stt_engine"), pref?.str("tts_engine"), pref?.str("mic_mode")))
    }

    // ── references ──────────────────────────────────────────────────

    /** `GET /api/refs/search?kind=&q=&workspace=&session_id=` → `{items:[{kind,id,label,detail}], workspace}` (src/agent/routes/context_refs.py:12). */
    suspend fun searchRefs(kind: String, q: String, sessionId: String?, workspace: String?): Pair<List<PopupItem.RefItem>, String?> {
        val o = api.get("/api/refs/search", mapOf(
            "kind" to kind, "q" to q,
            "workspace" to workspace?.takeIf { kind == "file" && it.isNotBlank() },
            "session_id" to sessionId?.takeIf { kind == "file" },
        )).jsonElement().obj() ?: return emptyList<PopupItem.RefItem>() to null
        val items = o["items"].arr().mapNotNull { it.obj() }.mapNotNull { i ->
            val id = i.str("id") ?: return@mapNotNull null
            PopupItem.RefItem(Ref(i.str("kind") ?: kind, id, i.str("label") ?: id), i.str("detail").orEmpty())
        }
        return items to o.str("workspace")
    }

    /** `GET /api/entities?q=` → `{entities:[...]}`, archived dropped, 8 shown (static/js/entities/mention.js:38-47). */
    suspend fun entities(q: String): List<PopupItem.EntityItem> {
        val el = api.get("/api/entities", mapOf("q" to q)).jsonElement()
        val list = (el as? JsonArray) ?: el.obj()?.get("entities") as? JsonArray ?: return emptyList()
        return list.mapNotNull { it.obj() }.filter { it.str("status") != "archived" }.mapNotNull { e ->
            val id = e.str("id") ?: return@mapNotNull null
            val name = e.str("name") ?: return@mapNotNull null
            PopupItem.EntityItem(id, name, e.str("kind").orEmpty(), e.str("summary").orEmpty())
        }.take(8)
    }

    /** `GET /api/refs/pins?session_id=` → `{pins:[{kind,id,label}]}` (src/agent/routes/context_refs.py:36). */
    suspend fun pins(sid: String): List<Ref> = parseRefs(api.get("/api/refs/pins", mapOf("session_id" to sid)).jsonElement().obj()?.get("pins"))

    /** `PUT /api/refs/pins` `{session_id, pins}` replaces the list (src/agent/routes/context_refs.py:45). */
    suspend fun savePins(sid: String, pins: List<Ref>): List<Ref> = parseRefs(api.putJson("/api/refs/pins", buildJsonObject {
        put("session_id", sid)
        put("pins", buildJsonArray { pins.forEach { r -> add(buildJsonObject { put("kind", r.kind); put("id", r.id); put("label", r.label) }) } })
    }).jsonElement().obj()?.get("pins"))

    private fun parseRefs(el: JsonElement?): List<Ref> = el.arr().mapNotNull { it.obj() }.mapNotNull { p ->
        val id = p.str("id") ?: return@mapNotNull null
        Ref(p.str("kind") ?: return@mapNotNull null, id, p.str("label") ?: id)
    }

    // ── slash ───────────────────────────────────────────────────────

    /** `GET /api/skills/slash-catalog` → `{skills:[{token, name, category, help, usage}]}` (src/skills/routes.py:1975). */
    suspend fun skillCatalog(): List<SlashCommand> =
        api.get("/api/skills/slash-catalog").jsonElement().obj()?.get("skills").arr().mapNotNull { it.obj() }.mapNotNull { s ->
            val name = s.str("name") ?: return@mapNotNull null
            val token = s.str("token") ?: "/$name"
            if (!token.startsWith("/")) null else SlashCommand(token, s.str("help") ?: "Run skill", SlashAction.Skill(name), s.str("usage") ?: "$token <request>")
        }

    /** `POST /api/skills/{name}/invoke` `{request}` → `{message}`, then sent as a turn (static/js/chat/slashCommands.js:130-147). */
    suspend fun invokeSkill(name: String, request: String): String? =
        api.postJson("/api/skills/$name/invoke", buildJsonObject { put("request", request) }).jsonElement().obj()?.str("message")

    // ── chat-scoped chips ───────────────────────────────────────────

    /** `GET /api/lookout/{sid}` `queued:[{id, text, ...}]` (src/lookout/routes.py:352). */
    suspend fun lookoutNotes(sid: String): List<Pair<String, String>> =
        api.get("/api/lookout/$sid").jsonElement().obj()?.get("queued").arr().mapNotNull { it.obj() }.mapNotNull { n ->
            val id = n.str("id") ?: return@mapNotNull null
            id to (n.str("text") ?: "")
        }

    /** `POST /api/lookout/{sid}/notes/{id}/remove` (src/lookout/routes.py:334). */
    suspend fun removeLookoutNote(sid: String, id: String) { api.postJson("/api/lookout/$sid/notes/$id/remove") }

    /** `GET /api/autonomy/chat/{sid}` `wakeups:[{id, status, loop_text, when_text, note}]` (src/agent/routes/autonomy.py:68-96). */
    suspend fun loops(sid: String): List<Pair<String, String>> =
        endpoints.autonomyChat(sid)["wakeups"].arr().mapNotNull { it.obj() }
            .filter { (it.str("status") ?: "pending") in setOf("pending", "paused", "firing") }
            .mapNotNull { w ->
                val id = w.str("id") ?: return@mapNotNull null
                id to wakeupLabel(w.str("status"), (w["loop_n"] as? JsonPrimitive)?.intOrNull,
                    (w["loop_left"] as? JsonPrimitive)?.intOrNull, w.str("loop_text"), w.str("when_text"))
            }

    suspend fun cancelLoop(sid: String, id: String) { endpoints.cancelWakeup(sid, id) }
    suspend fun restoreLoop(sid: String, id: String) { endpoints.restoreWakeup(sid, id) }

    /** `GET /api/session/{sid}/tool-grants` → `{enabled, tools:[{name,label,active}]}` (src/chat/routes/branch.py:79-108). */
    suspend fun grants(sid: String): List<Triple<String, String, Boolean>> {
        val o = api.get("/api/session/$sid/tool-grants").jsonElement().obj() ?: return emptyList()
        return o["tools"].arr().mapNotNull { it.obj() }.mapNotNull { t ->
            val name = t.str("name") ?: return@mapNotNull null
            Triple(name, t.str("label") ?: name, (t["active"] as? JsonPrimitive)?.booleanOrNull ?: true)
        }
    }

    /** `POST .../tool-grants/remove {name}` → `{undo_token}`; `.../restore {undo_token}`. */
    suspend fun removeGrant(sid: String, name: String): String? =
        api.postJson("/api/session/$sid/tool-grants/remove", buildJsonObject { put("name", name) }).jsonElement().obj()?.str("undo_token")

    suspend fun restoreGrant(sid: String, token: String) {
        api.postJson("/api/session/$sid/tool-grants/restore", buildJsonObject { put("undo_token", token) })
    }

    // ── overrides ───────────────────────────────────────────────────

    /** `GET /api/presets` `custom:{enabled, inject_prefix, inject_suffix}` (src/chat/routes/presets.py:66-81). */
    suspend fun inject(): Triple<Boolean, String, String> {
        val cst = api.get("/api/presets").jsonElement().obj()?.get("custom").obj() ?: return Triple(false, "", "")
        return Triple(cst.bool("enabled"), cst.str("inject_prefix").orEmpty(), cst.str("inject_suffix").orEmpty())
    }

    /** `POST /api/presets/custom` `{enabled, inject_prefix, inject_suffix}` (admin only). */
    suspend fun saveInject(enabled: Boolean, prefix: String, suffix: String) {
        api.postJson("/api/presets/custom", buildJsonObject { put("enabled", enabled); put("inject_prefix", prefix); put("inject_suffix", suffix) })
    }

    // ── slash command targets ───────────────────────────────────────

    /** `POST /api/lookout/{sid}/run` `{incognito}` → `{started, reason?}` (src/lookout/routes.py:373; lookout/index.js:429). */
    suspend fun lookoutRun(sid: String, incognito: Boolean): JsonObject? =
        api.postJson("/api/lookout/$sid/run", buildJsonObject { put("incognito", incognito) }).jsonElement().obj()

    /** `POST /api/lookout/{sid}/ask` `{question, incognito}` → `{ok, suggestion}` (src/lookout/routes.py:384). */
    suspend fun lookoutAsk(sid: String, question: String, incognito: Boolean): JsonObject? =
        api.postJson("/api/lookout/$sid/ask", buildJsonObject { put("question", question); put("incognito", incognito) }).jsonElement().obj()

    /** `GET /api/workspace/vet?path=` → `{ok, path}`; 403 for non-admins (src/workspace/routes.py:84-97). */
    suspend fun vetWorkspace(path: String): String? {
        val o = api.get("/api/workspace/vet", mapOf("path" to path)).jsonElement().obj() ?: return null
        return if (o.bool("ok")) o.str("path") else null
    }

    /** `GET /api/workspace/browse?path=` → `{path, parent, dirs:[{name, path}], truncated, selectable}` (src/workspace/routes.py:33-82, admin only). */
    suspend fun browseWorkspace(path: String?): FolderListing {
        val o = api.get("/api/workspace/browse", mapOf("path" to path?.takeIf { it.isNotBlank() })).jsonElement().obj() ?: error("Empty answer")
        return FolderListing(
            path = o.str("path").orEmpty(),
            parent = o.str("parent"),
            dirs = o["dirs"].arr().mapNotNull { it.obj() }.mapNotNull { d -> d.str("path")?.let { p -> (d.str("name") ?: p) to p } },
            truncated = o.bool("truncated"),
            selectable = (o["selectable"] as? JsonPrimitive)?.booleanOrNull ?: true,
        )
    }

    /** `GET /api/vault/templates` → `{templates:[{name, title, description, args, by_agent}], folder}` (src/vault/routes/prompt_templates.py:35-38). */
    suspend fun templates(): Pair<List<PromptTemplate>, String> {
        val o = api.get("/api/vault/templates").jsonElement().obj() ?: return emptyList<PromptTemplate>() to "Templates/Prompts"
        val list = o["templates"].arr().mapNotNull { it.obj() }.mapNotNull { t ->
            val name = t.str("name") ?: return@mapNotNull null
            PromptTemplate(name, t.str("title") ?: name, t.str("description").orEmpty(),
                t["args"].arr().mapNotNull { a -> a.obj()?.str("name") ?: (a as? JsonPrimitive)?.contentOrNull }, t.bool("by_agent"))
        }
        return list to (o.str("folder") ?: "Templates/Prompts")
    }

    /** `POST /api/vault/templates/fill` `{name, args, selection, date}` → `{text, missing, by_agent}`; 404 unknown (src/vault/routes/prompt_templates.py:39-45). */
    suspend fun fillTemplate(name: String, args: String, date: String): FilledTemplate {
        val o = api.postJson("/api/vault/templates/fill", buildJsonObject {
            put("name", name); put("args", args.take(2000)); put("selection", ""); put("date", date)
        }).jsonElement().obj()
        return FilledTemplate(o?.str("text").orEmpty(), o?.get("missing").arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }, o?.bool("by_agent") ?: false)
    }

    /** `POST /api/memory/add` `{text, category:"fact", source:"user"}` → `{action}`; true = already saved (quickAdd.js:63-66, src/memory/routes.py:115). */
    suspend fun addMemory(text: String): Boolean =
        api.postJson("/api/memory/add", buildJsonObject { put("text", text); put("category", "fact"); put("source", "user") }).jsonElement().obj()?.str("action") == "duplicate"

    /** `POST /api/vault/page` in the wiki's Inbox (quickAdd.js). */
    suspend fun addPage(title: String, body: String) {
        api.postJson("/api/vault/page", buildJsonObject { put("folder", dev.outis.app.feature.widgets.QuickAdd.WIKI_FOLDER); put("title", title); put("body", body) })
    }

    /** `POST /api/todos/items` `{title, content?, start?, due?, duration?}` (quickAdd.js:56, src/tasks/routes/tasks.py:22-41, 371-382). */
    suspend fun addTodo(title: String, body: String, fields: Map<String, String>) {
        api.postJson("/api/todos/items", buildJsonObject {
            put("title", title)
            if (body.isNotBlank()) put("content", body)
            fields.forEach { (k, v) -> put(k, v) }
        })
    }
}

/** One folder listing of the workspace browser. [dirs]: (name, full path). */
data class FolderListing(val path: String, val parent: String?, val dirs: List<Pair<String, String>>, val truncated: Boolean, val selectable: Boolean)

/** A prompt template (src/vault/prompt_templates.py `list_templates`). */
data class PromptTemplate(val name: String, val title: String, val description: String, val args: List<String>, val byAgent: Boolean)

data class FilledTemplate(val text: String, val missing: List<String>, val byAgent: Boolean)

/** Thinking choices of a model route's metadata (static/js/models/picker.js:1153-1185). */
fun thinkingChoices(meta: JsonObject?): List<ThinkingChoice> {
    if (meta == null) return listOf(ThinkingChoice("", "Default", "Provider default; set in Settings > Models"))
    val levels = meta["supported_reasoning_levels"].arr()
    fun rowName(v: String): String = levels.mapNotNull { it.obj() }.firstOrNull { o -> o["aliases"].arr().any { (it as? JsonPrimitive)?.contentOrNull == v } }?.str("effort") ?: v
    val def = meta.str("thinking_default").orEmpty()
    val defDesc = when {
        def == "off" -> "Model default: off"
        def == "on" -> "Model default: on"
        def.isNotEmpty() -> "Model default (${rowName(def)})"
        meta.str("default_reasoning_level") != null -> "Provider default (${rowName(meta.str("default_reasoning_level")!!)})"
        else -> "Provider default"
    }
    val out = mutableListOf(ThinkingChoice("", "Default", "$defDesc; set in Settings > Models"))
    if (meta.bool("can_turn_off")) out += ThinkingChoice("off", "Off", "No thinking")
    if (meta.bool("thinking_toggle")) out += ThinkingChoice("on", "On", "Thinking on at the provider level")
    val budget = meta.str("reasoning_style") == "anthropic_budget"
    levels.forEachIndexed { i, l ->
        val o = l.obj()
        val eff = ((l as? JsonPrimitive)?.contentOrNull ?: o?.str("effort"))?.lowercase() ?: return@forEachIndexed
        val desc = o?.str("description").orEmpty()
        val aliases = o?.get("aliases").arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull?.lowercase()?.let { a -> "effort:$a" } }
        val tokens = if (budget) Regex("""(\d+)-token""").find(desc)?.groupValues?.get(1).orEmpty() else ""
        val cap = eff.replaceFirstChar { it.uppercase() }
        val top = if (aliases.isNotEmpty() && i == levels.lastIndex && eff !in setOf("max", "ultra")) " (max for this model)" else ""
        out += ThinkingChoice("effort:$eff", if (tokens.isNotEmpty()) "$cap · $tokens tokens" else cap + top,
            if (tokens.isNotEmpty()) "" else desc.replace(Regex(""" \(chat only;.*$"""), ""), aliases)
    }
    return out
}

/** A wakeup's chip label, as static/js/chat/autonomy.js:127-132 `wakeupLabel`. */
fun wakeupLabel(status: String?, loopN: Int?, loopLeft: Int?, loopText: String?, whenText: String?): String {
    val lead = if (status == "paused") "Paused: continues" else "Continues"
    return if (loopN != null && loopN > 0) "$lead · ${loopText?.ifBlank { null } ?: "${loopLeft ?: 0} of $loopN left"}"
    else "$lead ${whenText.orEmpty()}".trim()
}
