package dev.outis.app.feature.notes

import dev.outis.app.core.network.OutisJson
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.longOrNull

/**
 * `GET /api/vault/tree?since=` deltas (src/vault/editor.py tree_delta; web twin `_applyTreeDelta`,
 * static/js/vault/editor.js). A delta is `{version, changed, removed}`; new items in `changed` carry
 * `_after` = path before them (null = first), known paths replace in place.
 */
object TreeDelta {
    data class Changed(val item: TreeItem, val after: String?)

    fun apply(old: List<TreeItem>, changed: List<Changed>, removed: Collection<String>): List<TreeItem> {
        val gone = removed.toHashSet()
        val out = if (gone.isEmpty()) old.toMutableList() else old.filterTo(ArrayList(old.size)) { it.path !in gone }
        val at = HashMap<String, Int>(out.size * 2).apply { out.forEachIndexed { i, it -> put(it.path, i) } }
        val added = ArrayList<Changed>()
        for (c in changed) {
            val i = at[c.item.path]
            if (i != null) out[i] = c.item else added += c
        }
        for (c in added) {
            val i = if (c.after == null) -1 else out.indexOfFirst { it.path == c.after }
            out.add(i + 1, c.item)
        }
        return out
    }

    /** The response as a full tree, or null when it is a delta. */
    fun full(o: JsonObject): TreeResponse? =
        if (o["items"] is JsonArray) OutisJson.decodeFromJsonElement<TreeResponse>(o) else null

    /** A delta response applied to [base]. */
    fun applyTo(base: TreeResponse, o: JsonObject): TreeResponse {
        val changed = (o["changed"] as? JsonArray).orEmpty().mapNotNull { e ->
            val c = e as? JsonObject ?: return@mapNotNull null
            val after = (c["_after"] as? JsonPrimitive)?.takeUnless { it is JsonNull }?.contentOrNull
            Changed(OutisJson.decodeFromJsonElement<TreeItem>(c), after)
        }
        val removed = (o["removed"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        val items = if (changed.isEmpty() && removed.isEmpty()) base.items else apply(base.items, changed, removed)
        return TreeResponse(items, (o["folder_rules"] as? JsonObject) ?: base.folderRules, version(o))
    }

    fun version(o: JsonObject): Long = (o["version"] as? JsonPrimitive)?.longOrNull ?: 0L
}

/**
 * The last tree and its version; loads ask for changes since then. Loads run one at a time, so a
 * delta always applies to the base it was asked against; a delta with no base reloads in full.
 */
class TreeSync(private val fetch: suspend (since: Long?) -> JsonObject) {
    private val lock = Mutex()
    private var held: TreeResponse? = null

    suspend fun load(): TreeResponse = lock.withLock {
        val base = held?.takeIf { it.version > 0 }
        val o = fetch(base?.version)
        val next = TreeDelta.full(o)
            ?: base?.let { TreeDelta.applyTo(it, o) }
            ?: TreeDelta.full(fetch(null))
            ?: error("No tree in the response")
        held = next
        next
    }
}
