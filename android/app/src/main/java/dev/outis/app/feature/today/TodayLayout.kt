package dev.outis.app.feature.today

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put

/**
 * The home dashboard layout shared with the web: catalogue from `GET /api/home/config`
 * (src/ui/routes/home.py:56-59, src/ui/home_dashboard.py:69-86 `catalog`), the per-user pref `home_dashboard`
 * written with `PUT /api/prefs/home_dashboard {value}` (src/settings/routes/prefs.py:187-206, validated by
 * src/ui/home_dashboard.py:149-179 `normalize_layout`; `value: null` resets). Mirrors static/js/ui/boot/homeDashboard.js
 * `_fit` / `_order` / `_move` / `_applyOrder`: the phone keeps its own order once one is set (`phone`).
 */

/** One option spec: kind "int" (min/max), "choice" (choices) or "text" (maxChars). */
data class OptSpec(
    val name: String,
    val kind: String,
    val default: JsonElement,
    val min: Int = 0,
    val max: Int = 0,
    val choices: List<String> = emptyList(),
    val maxChars: Int = 100,
)

data class WidgetSpec(
    val id: String,
    val label: String,
    val size: String,
    val sizes: List<String>,
    /** The windowRegistry key the card's open link goes to (null: none). */
    val window: String?,
    val opts: List<OptSpec>,
    /** Off until switched on in Edit (catalogue `hidden`, e.g. Quick add). */
    val hidden: Boolean = false,
)

data class WidgetEntry(val id: String, val size: String, val hidden: Boolean, val opts: JsonObject) {
    fun int(name: String, fallback: Int): Int = (opts[name] as? JsonPrimitive)?.intOrNull ?: fallback
    fun str(name: String, fallback: String): String = (opts[name] as? JsonPrimitive)?.contentOrNull ?: fallback
    /** "counts" = privacy: numbers only (src/ui/home_dashboard.py:32 DETAILS). */
    val countsOnly: Boolean get() = str("detail", "rows") == "counts"
}

data class DashLayout(val widgets: List<WidgetEntry>, val phone: List<String>?) {
    fun entry(id: String): WidgetEntry? = widgets.firstOrNull { it.id == id }
}

object TodayLayout {
    /** Option labels as the web (ui/boot/homeDashboard.js:69-72 OPT_LABELS / choice labels). */
    val OPT_LABELS = mapOf("rows" to "Rows", "detail" to "Shows", "days" to "Days ahead", "city" to "City", "units" to "Units")
    val CHOICE_LABELS = mapOf("rows" to "Titles", "counts" to "Counts only", "metric" to "Metric", "imperial" to "Imperial")

    fun parseCatalog(root: JsonElement?): List<WidgetSpec> =
        ((root as? JsonObject)?.get("widgets") as? JsonArray).orEmpty().mapNotNull { e ->
            val o = e as? JsonObject ?: return@mapNotNull null
            val id = o.str("id") ?: return@mapNotNull null
            val opts = (o["opts"] as? JsonObject).orEmpty().mapNotNull { (name, specEl) ->
                val s = specEl as? JsonObject ?: return@mapNotNull null
                OptSpec(
                    name = name,
                    kind = s.str("kind") ?: "text",
                    default = s["default"] ?: JsonNull,
                    min = s.int("min") ?: 0,
                    max = s.int("max") ?: 0,
                    choices = (s["choices"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                    maxChars = s.int("max_chars") ?: 100,
                )
            }
            WidgetSpec(
                id = id,
                label = o.str("label") ?: id,
                size = o.str("size") ?: "small",
                sizes = (o["sizes"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.ifEmpty { listOf("small", "large") },
                window = o.str("window"),
                opts = opts,
                hidden = (o["hidden"] as? JsonPrimitive)?.booleanOrNull == true,
            )
        }

    fun defaultOpts(spec: WidgetSpec): JsonObject = JsonObject(spec.opts.associate { it.name to it.default })

    fun defaultLayout(catalog: List<WidgetSpec>): DashLayout =
        DashLayout(catalog.map { WidgetEntry(it.id, it.size, it.hidden, defaultOpts(it)) }, null)

    /** The stored layout fitted to the catalogue (unknown ids and options dropped, new widgets appended): `_fit`. */
    fun fit(raw: JsonElement?, catalog: List<WidgetSpec>): DashLayout {
        val o = raw as? JsonObject ?: return defaultLayout(catalog)
        val byId = catalog.associateBy { it.id }
        val seen = mutableSetOf<String>()
        val widgets = mutableListOf<WidgetEntry>()
        for (e in (o["widgets"] as? JsonArray).orEmpty()) {
            val w = e as? JsonObject ?: continue
            val id = w.str("id") ?: continue
            val spec = byId[id] ?: continue
            if (!seen.add(id)) continue
            val given = w["opts"] as? JsonObject
            val opts = JsonObject(spec.opts.associate { s -> s.name to (given?.get(s.name)?.takeIf { it !is JsonNull } ?: s.default) })
            val size = w.str("size")?.takeIf { it in spec.sizes } ?: spec.size
            widgets += WidgetEntry(id, size, (w["hidden"] as? JsonPrimitive)?.booleanOrNull ?: spec.hidden, opts)
        }
        for (s in catalog) if (s.id !in seen) widgets += WidgetEntry(s.id, s.size, s.hidden, defaultOpts(s))
        val ids = widgets.map { it.id }
        val phone = (o["phone"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.filter { it in byId }?.distinct()
            ?.let { p -> p + ids.filter { it !in p } }
        return DashLayout(widgets, phone)
    }

    /** Widget ids in this screen's order: the phone order once set, else the desktop order (`_order`). */
    fun order(layout: DashLayout, phone: Boolean): List<String> {
        val desktop = layout.widgets.map { it.id }
        return if (phone && layout.phone != null) layout.phone.filter { it in desktop } else desktop
    }

    /** Move [id] by [delta] in this screen's order (`_move` + `_applyOrder`); null when it cannot move. */
    fun move(layout: DashLayout, id: String, delta: Int, phone: Boolean): DashLayout? {
        val order = order(layout, phone).toMutableList()
        val from = order.indexOf(id)
        val to = from + delta
        if (from < 0 || to < 0 || to >= order.size) return null
        order.add(to, order.removeAt(from))
        return if (phone) layout.copy(phone = order)
        else layout.copy(widgets = order.mapNotNull { k -> layout.widgets.firstOrNull { it.id == k } })
    }

    fun update(layout: DashLayout, id: String, change: (WidgetEntry) -> WidgetEntry): DashLayout =
        layout.copy(widgets = layout.widgets.map { if (it.id == id) change(it) else it })

    /** An option value clamped like `_setOpt`: ints into range, text trimmed / collapsed / cut, choices checked. */
    fun optValue(spec: OptSpec, input: String): JsonElement = when (spec.kind) {
        "int" -> JsonPrimitive((input.trim().toIntOrNull() ?: (spec.default as? JsonPrimitive)?.intOrNull ?: spec.min).coerceIn(spec.min, spec.max))
        "choice" -> JsonPrimitive(input.takeIf { it in spec.choices } ?: (spec.default as? JsonPrimitive)?.contentOrNull.orEmpty())
        else -> JsonPrimitive(input.split(Regex("\\s+")).filter(String::isNotEmpty).joinToString(" ").take(spec.maxChars))
    }

    fun withOpt(layout: DashLayout, id: String, name: String, value: JsonElement): DashLayout =
        update(layout, id) { it.copy(opts = JsonObject(it.opts + (name to value))) }

    fun toJson(layout: DashLayout): JsonObject = buildJsonObject {
        put("v", 1)
        put("widgets", buildJsonArray {
            layout.widgets.forEach { w ->
                add(buildJsonObject {
                    put("id", w.id)
                    put("size", w.size)
                    put("hidden", w.hidden)
                    put("opts", w.opts)
                })
            }
        })
        put("phone", layout.phone?.let { p -> buildJsonArray { p.forEach { add(JsonPrimitive(it)) } } } ?: JsonNull)
    }

    private fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.content
    private fun JsonObject.int(k: String): Int? = (this[k] as? JsonPrimitive)?.intOrNull
}
