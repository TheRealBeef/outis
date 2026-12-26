package dev.outis.app.feature.widgets

import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/**
 * The one quick-capture path, as static/js/chat/quickAdd.js: the palette's quick-add chips and the quick capture sheet
 * save a typed text as a task, wiki page or memory. The kind is always picked explicitly (a chip); nothing
 * guesses it from the text.
 */
object QuickAdd {
    enum class Kind(val label: String, val noun: String) { PAGE("Wiki page", "wiki page"), TASK("Task", "task"), MEMORY("Memory", "memory") }

    /** Where a quick wiki page goes (quickAdd.js QUICK_WIKI_FOLDER). */
    const val WIKI_FOLDER = "Inbox"
    private const val TITLE_MAX = 80

    data class Shape(val title: String, val body: String)

    /** Title = first line (cut to 80 with "…", then the body is the whole text); body = the lines after it (`quickShape`). */
    fun shape(text: String): Shape {
        val full = text.trim()
        val nl = full.indexOf('\n')
        val first = (if (nl < 0) full else full.substring(0, nl)).trim()
        if (first.length > TITLE_MAX) return Shape(first.take(TITLE_MAX - 3).trimEnd() + "…", full)
        return Shape(first, if (nl < 0) "" else full.substring(nl + 1).trim())
    }

    /** What a save made: the toast line and the item to open. */
    data class Result(val kind: Kind, val title: String, val id: String?, val duplicate: Boolean = false) {
        val toast: String get() = if (duplicate) "That memory is already saved" else "Added ${kind.noun}: $title"
    }

    /**
     * Save [text] as [kind]: `POST /api/todos/items` (src/tasks/routes/tasks.py:371-382, [taskExtra] adds start / due),
     * `POST /api/vault/page {folder,title,body}` (src/vault/routes/vault.py:201-207),
     * `POST /api/memory/add {text,category:"fact",source:"user"}` (src/memory/routes.py:115).
     */
    suspend fun save(api: OutisApi, kind: Kind, text: String, taskExtra: JsonObject? = null): Result {
        val full = text.trim()
        require(full.isNotEmpty()) { "Nothing to add." }
        val (title, body) = shape(full)
        fun JsonObject.str(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull
        return when (kind) {
            Kind.TASK -> {
                val req = buildJsonObject {
                    put("title", title)
                    if (body.isNotEmpty()) put("content", body)
                    taskExtra?.forEach { (k, v) -> put(k, v) }
                }
                val out = api.postJson("/api/todos/items", req).jsonElement() as? JsonObject
                Result(kind, title, out?.str("id") ?: (out?.get("item") as? JsonObject)?.str("id"))
            }
            Kind.PAGE -> {
                val out = api.postJson("/api/vault/page", buildJsonObject {
                    put("folder", WIKI_FOLDER); put("title", title); put("body", body)
                }).jsonElement() as? JsonObject
                Result(kind, title, out?.str("path"))
            }
            Kind.MEMORY -> {
                val out = api.postJson("/api/memory/add", buildJsonObject {
                    put("text", full); put("category", "fact"); put("source", "user")
                }).jsonElement() as? JsonObject
                Result(kind, full, null, duplicate = out?.str("action") == "duplicate")
            }
        }
    }

    /** The feature (and arg) that shows a saved item. */
    fun openTarget(r: Result): Pair<String, String?> = when (r.kind) {
        Kind.TASK -> "tasks" to r.id
        Kind.PAGE -> "notes" to r.id
        Kind.MEMORY -> "memory" to null
    }
}
