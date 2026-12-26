package dev.outis.app.core.network

import dev.outis.app.core.ui.attempt
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/**
 * Server prefs the web and the app share:
 * `GET /api/prefs/{key}` -> `{key, value}`, `PUT /api/prefs/{key}` `{value}` (null clears; 422 for a
 * wrong JSON type or more than 64 kB). Keys and types: `src/constants.APP_SYNC_PREF_TYPES`
 * (src/settings/routes/prefs.py `USER_EDITABLE_PREF_KEYS`). The web keeps the same values in localStorage
 * and mirrors them (static/js/ui/boot/prefsMirror.js), so the shapes here are the web's ([SyncPrefShapes]).
 *
 * Callers keep their DataStore copy as the first-paint cache: read the cache, then [get]; a non-null
 * server value wins and is written to the cache; a change goes to the cache and then [put].
 */
class ServerPrefs(private val api: OutisApi) {
    /**
     * The stored value, or null when unset. Throws on network / HTTP errors. Served from one shared
     * `GET /api/prefs` (every editable key; unset keys absent), so the start-up readers cost one request.
     * Read-modify-write callers pass [maxAgeMs] 0 (always a fresh read).
     */
    suspend fun get(key: String, maxAgeMs: Long = PREFS_FRESH_MS): JsonElement? {
        val all = try {
            api.prefsRead.get(maxAgeMs) { api.get("/api/prefs").jsonElement() as? JsonObject ?: JsonObject(emptyMap()) }
        } catch (e: ApiException) {
            if (e.status != 404 && e.status != 405) throw e
            null
        }
        if (all != null) return all[key]?.takeUnless { it is JsonNull }
        val o = api.get("/api/prefs/$key").jsonElement() as? JsonObject
        return o?.get("value")?.takeUnless { it is JsonNull }
    }

    suspend fun put(key: String, value: JsonElement?) {
        api.putJson("/api/prefs/$key", JsonObject(mapOf("value" to (value ?: JsonNull))))
    }

    /** [put] that never throws (offline: the cache still has it; the next change sends it again). */
    suspend fun putSoft(key: String, value: JsonElement?) {
        attempt { put(key, value) }
    }

    companion object {
        /** How long one `GET /api/prefs` serves other readers (start-up bursts); any write drops it. */
        const val PREFS_FRESH_MS = 5_000L
        const val WORKSPACE = "workspace"
        const val TOOL_TOGGLES = "tool_toggles"
        const val MODEL_FAVORITES = "model_favorites"
        const val MODEL_RECENTS = "model_recents"
        const val CHAT_FOLDERS = "chat_folders"
        const val CHAT_SORT = "chat_sort"
        const val CHAT_TAG_FILTER = "chat_tag_filter"
        const val CALENDAR_WEEK_START = "calendar_week_start"
        /** The web's view settings, `{localStorage key: text}`; a PUT is a merged patch (src/ui/web_view_prefs.py). */
        const val WEB_VIEW = "web_view"
    }
}

/**
 * The web's value shapes (static/js/ui/boot/prefsMirror.js and the modules it names), as pure functions.
 */
object SyncPrefShapes {
    /** Web recents keep 5 (static/js/models/picker.js `RECENT_MAX`). */
    const val RECENTS_MAX = 5

    /** The web's folder that starts collapsed until the user opens it (static/js/chat/sessions.js). */
    const val AUTOMATIONS_FOLDER = "Automations"

    fun strings(el: JsonElement?): List<String>? =
        (el as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull?.takeIf(String::isNotBlank) }

    fun stringList(list: List<String>): JsonArray = JsonArray(list.map(::JsonPrimitive))

    fun string(el: JsonElement?): String? = (el as? JsonPrimitive)?.takeIf { it.isString }?.content

    /**
     * `model_recents`: the web stores `<endpoint id or url>::<model id>` (models/picker.js
     * `_pickerModelKey`) or a bare model id. The model ids, newest first, duplicates dropped.
     */
    fun recentModels(raw: List<String>): List<String> = raw.map { it.substringAfterLast("::") }.filter(String::isNotBlank).distinct()

    /** Push one pick in the web's key form; the same key moves to the front, at most [RECENTS_MAX]. */
    fun pushRecent(raw: List<String>, endpointKey: String?, model: String): List<String> {
        val key = if (endpointKey.isNullOrBlank()) model else "$endpointKey::$model"
        return (listOf(key) + raw.filter { it != key && it != model }).take(RECENTS_MAX)
    }

    /**
     * `tool_toggles` = the web's `outis-toggles` object (static/js/ui/boot/storage.js, static/js/app.js
     * `MODE_TOOLS`): `web_agent`, `web_chat`, `bash_agent`, `bash_chat`, `research`, `group`,
     * `mode`, ... Missing keys keep [fallback]. The app's Shell chip is `bash_agent`.
     */
    data class Toggles(val webAgent: Boolean, val webChat: Boolean, val shell: Boolean, val research: Boolean)

    fun toggles(el: JsonElement?, fallback: Toggles): Toggles {
        val o = el as? JsonObject ?: return fallback
        fun b(k: String, d: Boolean) = (o[k] as? JsonPrimitive)?.booleanOrNull ?: d
        return Toggles(b("web_agent", fallback.webAgent), b("web_chat", fallback.webChat),
            b("bash_agent", fallback.shell), b("research", fallback.research))
    }

    /** [t] merged into the server's object, so web-only keys (`mode`, `group`, `bash_chat`) stay. */
    fun mergeToggles(server: JsonElement?, t: Toggles): JsonObject {
        val base = (server as? JsonObject)?.toMutableMap() ?: mutableMapOf()
        base["web_agent"] = JsonPrimitive(t.webAgent)
        base["web_chat"] = JsonPrimitive(t.webChat)
        base["bash_agent"] = JsonPrimitive(t.shell)
        base["research"] = JsonPrimitive(t.research)
        return JsonObject(base)
    }

    /** `chat_folders` `{order: [...], state: {folder: expanded}}`; `false` = collapsed (chat/sessions.js `_isFolderCollapsed`). */
    data class Folders(val order: List<String>, val collapsed: Set<String>)

    fun folders(el: JsonElement?): Folders? {
        val o = el as? JsonObject ?: return null
        val order = strings(o["order"]).orEmpty()
        val state = o["state"] as? JsonObject ?: JsonObject(emptyMap())
        val collapsed = state.filterValues { (it as? JsonPrimitive)?.booleanOrNull == false }.keys.toMutableSet()
        if (AUTOMATIONS_FOLDER !in state) collapsed += AUTOMATIONS_FOLDER
        return Folders(order, collapsed)
    }

    /** The app's order + collapsed set over the server's object: other folders' state is kept. */
    fun mergeFolders(server: JsonElement?, f: Folders): JsonObject {
        val prev = ((server as? JsonObject)?.get("state") as? JsonObject)?.toMutableMap() ?: mutableMapOf()
        for (k in prev.keys.toList()) if (k !in f.collapsed && (prev[k] as? JsonPrimitive)?.booleanOrNull == false) prev[k] = JsonPrimitive(true)
        for (k in f.collapsed) prev[k] = JsonPrimitive(false)
        if (AUTOMATIONS_FOLDER !in f.collapsed && AUTOMATIONS_FOLDER !in prev) prev[AUTOMATIONS_FOLDER] = JsonPrimitive(true)
        return JsonObject(mapOf("order" to stringList(f.order), "state" to JsonObject(prev)))
    }

    /** `chat_tag_filter`: the web keeps one tag (string); a list is accepted too. */
    fun tagFilter(el: JsonElement?): Set<String>? = when (el) {
        is JsonPrimitive -> el.contentOrNull?.takeIf(String::isNotBlank)?.let { setOf(it) } ?: emptySet()
        is JsonArray -> strings(el).orEmpty().toSet()
        else -> null
    }

    /** One tag as a string (what the web reads), several as a list, none clears. */
    fun tagFilterValue(tags: Set<String>): JsonElement? = when (tags.size) {
        0 -> null
        1 -> JsonPrimitive(tags.first())
        else -> stringList(tags.sorted())
    }
}
