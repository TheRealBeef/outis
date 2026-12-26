package dev.outis.app.core.platform

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/** One row of the command palette / quick switcher. */
data class PaletteItem(
    val group: String,
    val title: String,
    val detail: String?,
    val link: DeepLink,
    /** (ref_kind, id, title) when the result can be attached to the next message (search/palette.js `attachResult`). */
    val ref: Triple<String, String, String>? = null,
)

/** Matching and parsing for the command palette (pure, unit-tested). */
object PaletteSearch {
    private val GROUP_LABELS = mapOf(
        "chat" to "Chats", "wiki" to "Wiki", "memory" to "Memories", "entity" to "Entities", "todo" to "Tasks",
        "doc" to "Library", "research" to "Research", "automation" to "Automations",
    )

    /** Windows whose label or key matches [q] (case-insensitive; prefix matches first). */
    fun matchFeatures(q: String, features: List<Pair<String, String>>): List<PaletteItem> {
        val s = q.trim().lowercase().removePrefix("/open").trim()
        val hits = features.filter { (k, l) -> s.isEmpty() || l.lowercase().contains(s) || k.contains(s) }
            .sortedBy { (k, l) -> if (l.lowercase().startsWith(s) || k.startsWith(s)) 0 else 1 }
        return hits.map { (k, l) -> PaletteItem("Windows", l, null, DeepLink.Feature(k)) }
    }

    /** Chats by name from the cached `/api/sessions` list. */
    fun matchChats(q: String, chats: List<AppShortcuts.RecentChat>, max: Int = 8): List<PaletteItem> {
        val s = q.trim().lowercase()
        if (s.isEmpty()) return chats.take(max).map { PaletteItem("Recent chats", it.name, null, DeepLink.Chat(it.id), Triple("chat", it.id, it.name)) }
        return chats.filter { it.name.lowercase().contains(s) }.take(max).map { PaletteItem("Chats", it.name, null, DeepLink.Chat(it.id), Triple("chat", it.id, it.name)) }
    }

    /**
     * `GET /api/search/all?q=&limit=` → `{groups:[{kind, items:[{kind,id,title,snippet,detail,ref_kind,path}]}]}`
     * (src/search/routes/search_all.py:14-21, src/search/search_all.py:30-34, 188-211).
     */
    fun parseServer(el: JsonElement, known: Set<String>): List<PaletteItem> {
        val groups = (el as? JsonObject)?.get("groups") as? JsonArray ?: return emptyList()
        val out = mutableListOf<PaletteItem>()
        for (g in groups) {
            val go = g as? JsonObject ?: continue
            val kind = (go["kind"] as? JsonPrimitive)?.contentOrNull ?: continue
            val items = go["items"] as? JsonArray ?: continue
            for (it in items) {
                val o = it as? JsonObject ?: continue
                val id = (o["id"] as? JsonPrimitive)?.contentOrNull ?: continue
                val title = (o["title"] as? JsonPrimitive)?.contentOrNull ?: "Untitled"
                val detail = ((o["snippet"] as? JsonPrimitive)?.contentOrNull ?: (o["detail"] as? JsonPrimitive)?.contentOrNull)
                    ?.takeIf { s -> s.isNotBlank() }
                val link: DeepLink = if (kind == "chat") DeepLink.Chat(id) else {
                    val feature = DeepLinks.KIND_TO_FEATURE[kind] ?: continue
                    if (feature !in known) continue
                    DeepLink.Feature(feature, id)
                }
                val refKind = (o["ref_kind"] as? JsonPrimitive)?.contentOrNull?.takeIf { k -> k.isNotBlank() }
                out += PaletteItem(GROUP_LABELS[kind] ?: kind, title, detail, link, refKind?.let { Triple(it, id, title) })
            }
        }
        return out
    }
}
