package dev.outis.app.core.ui.graph

import dev.outis.app.core.ui.attempt
import android.content.Context
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.ServerPrefs
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.floatOrNull

/**
 * Per-device map memory (the web keeps these in localStorage: `outis-graph-layout:<key>`, `outis-graph-prefs:<key>`,
 * `outis-graph-local`): node positions, display prefs, the local graph's In / Out / Between. Saved views are the
 * shared server pref ([GraphViewsPref], via [loadViews] / [saveViews]).
 */
class GraphStore(context: Context) {
    private val sp = context.applicationContext.getSharedPreferences("outis_graph", Context.MODE_PRIVATE)

    fun layout(key: String): Map<String, FloatArray> {
        memory[key]?.let { return it }
        val raw = sp.getString("layout:$key", null)
        val out = LinkedHashMap<String, FloatArray>()
        attempt { OutisJson.parseToJsonElement(raw ?: "{}") as? JsonObject }.getOrNull()?.forEach { (id, v) ->
            val a = (v as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.floatOrNull } ?: return@forEach
            if (a.size >= 2) out[id] = a.toFloatArray()
        }
        memory[key] = out
        return out
    }

    /** Positions of [ids] merged into [key]'s layout (newest last, oldest dropped past [LAYOUT_MAX]). */
    fun saveLayout(key: String, ids: List<String>, nodes: List<SimNode>) {
        if (key.isEmpty()) return
        val map = LinkedHashMap(layout(key))
        ids.forEachIndexed { i, id ->
            val n = nodes[i]
            if (!n.x.isFinite() || !n.y.isFinite()) return@forEachIndexed
            map.remove(id)
            map[id] = if (n.pinned) floatArrayOf(Math.round(n.x).toFloat(), Math.round(n.y).toFloat(), 1f)
            else floatArrayOf(Math.round(n.x).toFloat(), Math.round(n.y).toFloat())
        }
        while (map.size > LAYOUT_MAX) map.remove(map.keys.first())
        memory[key] = map
        val json = JsonObject(map.mapValues { (_, a) -> JsonArray(a.map { JsonPrimitive(it.toInt()) }) })
        sp.edit().putString("layout:$key", json.toString()).apply()
    }

    fun clearLayout(key: String) {
        memory.remove(key)
        sp.edit().remove("layout:$key").apply()
    }

    fun prefs(key: String): GraphPrefs {
        val raw = sp.getString("prefs:$key", null) ?: return GraphPrefs()
        return GraphViewsPref.prefsOf(attempt { OutisJson.parseToJsonElement(raw) as? JsonObject }.getOrNull())
    }

    fun savePrefs(key: String, p: GraphPrefs) { sp.edit().putString("prefs:$key", GraphViewsPref.viewOf(p).toString()).apply() }

    var localLinks: LocalLinks
        get() = LocalLinks(sp.getBoolean("local_in", true), sp.getBoolean("local_out", true), sp.getBoolean("local_between", true))
        set(v) { sp.edit().putBoolean("local_in", v.incoming).putBoolean("local_out", v.outgoing).putBoolean("local_between", v.siblings).apply() }

    companion object {
        const val LAYOUT_MAX = 6000
        private val memory = HashMap<String, Map<String, FloatArray>>()

        /** The `graph_views` value (null when unset). Throws on network errors. */
        suspend fun loadViews(api: OutisApi): JsonElement? = ServerPrefs(api).get(GraphViewsPref.KEY)

        /** Writes the whole `graph_views` value; a 422 names the problem. */
        suspend fun saveViews(api: OutisApi, store: JsonObject) = ServerPrefs(api).put(GraphViewsPref.KEY, store)
    }
}
