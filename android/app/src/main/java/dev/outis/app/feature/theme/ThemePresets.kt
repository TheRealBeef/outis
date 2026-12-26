package dev.outis.app.feature.theme

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlin.random.Random

/**
 * The user's saved themes (`custom-themes` pref, `{name: entry}`), ported from static/js/ui/theme/presets.js
 * (pure helpers) and static/js/ui/theme/index.js:92-224 (save / delete with Undo / rename / import). An entry is
 * `{bg, fg, panel, border, red, advanced?, font?, density?, bgPattern?, ..., style?, id}`.
 */
object ThemePresets {
    const val MAX_PRESETS = 24
    const val NAME_MAX = 32
    const val BUNDLE_KIND = "outis-theme-presets"
    val COLOR_KEYS = listOf("bg", "fg", "panel", "border", "red")
    private val HEX = Regex("^#[0-9a-fA-F]{6}$")
    private val ID = Regex("^p-[0-9a-f]{10}$")
    private val RESERVED = setOf("custom")
    private val DENSITIES = setOf("compact", "comfortable", "spacious")
    private val OPT_NUMBERS = listOf("bgEffectIntensity", "bgEffectSize", "bgEffectSpeed")

    fun builtInNames(): Set<String> = ThemeCatalog.builtIns.map { it.name }.toSet()

    fun isHex(s: String?): Boolean = s != null && HEX.matches(s)

    /** ui/theme/presets.js `newPresetId`: 'p-' + 10 hex. */
    fun newId(rnd: Random = Random.Default): String = "p-" + (1..5).joinToString("") { "%02x".format(rnd.nextInt(256)) }

    /** ui/theme/presets.js `presetSlug`. */
    fun slug(name: String): String = name.trim().lowercase()
        .replace(Regex("\\s+"), "-").replace(Regex("[^a-z0-9-]"), "")
        .replace(Regex("-+"), "-").trim('-')
        .take(NAME_MAX)

    /** ui/theme/presets.js `nameProblem` ('' = fine). */
    fun nameProblem(slug: String, presets: JsonObject, builtins: Set<String> = builtInNames(), except: String = ""): String = when {
        slug.isEmpty() -> "Enter a name."
        slug in builtins || slug in RESERVED -> "That name is taken by a built-in theme."
        slug != except && presets.containsKey(slug) -> "A preset with that name exists."
        else -> ""
    }

    /** ui/theme/presets.js `uniqueName`. */
    fun uniqueName(raw: String, presets: Map<String, Any?>, builtins: Set<String> = builtInNames()): String {
        val base = slug(raw).ifEmpty { "preset" }
        fun taken(n: String) = presets.containsKey(n) || n in builtins || n in RESERVED
        if (!taken(base)) return base
        var i = 2
        while (true) {
            val tail = "-$i"
            val n = base.take(NAME_MAX - tail.length) + tail
            if (!taken(n)) return n
            i++
        }
    }

    /** ui/theme/presets.js `renamePreset`: same order, [from] renamed. */
    fun rename(presets: JsonObject, from: String, to: String): JsonObject =
        JsonObject(LinkedHashMap<String, JsonElement>().apply { presets.forEach { (k, v) -> put(if (k == from) to else k, v) } })

    /** ui/theme/presets.js `insertPreset` (Undo of a delete). */
    fun insert(presets: JsonObject, name: String, entry: JsonElement, index: Int): JsonObject {
        val list = presets.entries.filter { it.key != name }.map { it.key to it.value }.toMutableList()
        list.add(index.coerceIn(0, list.size), name to entry)
        return JsonObject(LinkedHashMap(list.toMap()))
    }

    fun without(presets: JsonObject, name: String): JsonObject = JsonObject(presets.filterKeys { it != name })

    fun with(presets: JsonObject, name: String, entry: JsonObject): JsonObject =
        JsonObject(LinkedHashMap<String, JsonElement>(presets).apply { put(name, entry) })

    /** ui/theme/presets.js `entryFromTheme`: a stored entry from one exported theme, or the error. */
    fun entryFromTheme(raw: JsonElement?): Result<JsonObject> {
        val o = raw as? JsonObject ?: return Result.failure(IllegalArgumentException("Not a theme."))
        val colors = o["colors"] as? JsonObject ?: o
        fun s(src: JsonObject, k: String) = (src[k] as? JsonPrimitive)?.takeIf { it.isString }?.content
        val missing = COLOR_KEYS.filter { s(colors, it).isNullOrEmpty() }
        if (missing.isNotEmpty()) return Result.failure(IllegalArgumentException("Missing: " + missing.joinToString(", ")))
        COLOR_KEYS.firstOrNull { !isHex(s(colors, it)) }?.let { return Result.failure(IllegalArgumentException("Bad hex for $it")) }
        val e = LinkedHashMap<String, JsonElement>()
        COLOR_KEYS.forEach { e[it] = JsonPrimitive(s(colors, it)!!) }
        (colors["advanced"] as? JsonObject)?.let { adv ->
            val ok = adv.filter { (_, v) -> isHex((v as? JsonPrimitive)?.content) }
            if (ok.isNotEmpty()) e["advanced"] = JsonObject(ok)
        }
        s(o, "font")?.takeIf { it.isNotEmpty() }?.let { e["font"] = JsonPrimitive(it) }
        s(o, "density")?.takeIf { it in DENSITIES }?.let { e["density"] = JsonPrimitive(it) }
        s(o, "bgPattern")?.takeIf { it.isNotEmpty() }?.let { e["bgPattern"] = JsonPrimitive(it) }
        s(o, "bgEffectColor")?.takeIf(::isHex)?.let { e["bgEffectColor"] = JsonPrimitive(it) }
        OPT_NUMBERS.forEach { k -> (o[k] as? JsonPrimitive)?.doubleOrNull?.let { e[k] = JsonPrimitive(it.coerceIn(0.0, 2.0)) } }
        (o["frosted"] as? JsonPrimitive)?.let { e["frosted"] = JsonPrimitive(it.booleanOrNull ?: (it.content.isNotEmpty() && it.content != "0")) }
        (o["style"] as? JsonObject)?.let { e["style"] = it }
        return Result.success(JsonObject(e))
    }

    /** ui/theme/presets.js `themeFromEntry`: one preset as an exported theme `{name, colors, ...look}`. */
    fun themeFromEntry(name: String, entry: JsonObject): JsonObject {
        val colors = LinkedHashMap<String, JsonElement>()
        COLOR_KEYS.forEach { k -> entry[k]?.let { colors[k] = it } }
        entry["advanced"]?.let { colors["advanced"] = it }
        val out = LinkedHashMap<String, JsonElement>()
        out["name"] = JsonPrimitive(name)
        out["colors"] = JsonObject(colors)
        (listOf("font", "density", "bgPattern", "bgEffectColor") + OPT_NUMBERS + listOf("frosted", "style")).forEach { k -> entry[k]?.let { out[k] = it } }
        return JsonObject(out)
    }

    /** ui/theme/presets.js `exportBundle`. */
    fun exportBundle(presets: JsonObject, names: List<String>? = null): JsonObject {
        val pick = names?.filter { presets[it] is JsonObject } ?: presets.keys.toList()
        return JsonObject(
            mapOf(
                "kind" to JsonPrimitive(BUNDLE_KIND),
                "version" to JsonPrimitive(1),
                "presets" to JsonArray(pick.map { themeFromEntry(it, presets[it] as JsonObject) }),
            ),
        )
    }

    data class ImportPlan(val add: List<Pair<String, JsonObject>>, val skipped: List<String>, val error: String)

    /** ui/theme/presets.js `planImport`: never overwrites; clashing names get a suffix; past [max] the rest are skipped. */
    fun planImport(data: JsonElement?, presets: JsonObject, builtins: Set<String> = builtInNames(), max: Int = MAX_PRESETS): ImportPlan {
        val list: List<JsonElement> = ((data as? JsonObject)?.get("presets") as? JsonArray) ?: listOfNotNull(data)
        if (list.isEmpty()) return ImportPlan(emptyList(), emptyList(), "No themes in that file.")
        val taken = LinkedHashMap<String, Any?>(presets)
        val add = mutableListOf<Pair<String, JsonObject>>()
        val skipped = mutableListOf<String>()
        for (raw in list) {
            val label = ((raw as? JsonObject)?.get("name") as? JsonPrimitive)?.takeIf { it.isString && it.content.isNotEmpty() }?.content ?: "imported"
            val entry = entryFromTheme(raw)
            if (entry.isFailure) { skipped += "$label: ${entry.exceptionOrNull()?.message}"; continue }
            if (taken.size >= max) { skipped += "$label: preset limit ($max) reached"; continue }
            val name = uniqueName(label, taken, builtins)
            taken[name] = entry.getOrThrow()
            add += name to entry.getOrThrow()
        }
        return ImportPlan(add, skipped, if (add.isNotEmpty()) "" else skipped.firstOrNull() ?: "Nothing to import.")
    }

    /** ui/theme/index.js `saveCustomTheme`: the entry with a kept or new id, no layout. */
    fun entryFor(colors: JsonObject, old: JsonObject?, rnd: Random = Random.Default): JsonObject {
        val e = LinkedHashMap<String, JsonElement>(colors.filterKeys { it != "id" && it != "layout" && it != "label" })
        val id = (old?.get("id") as? JsonPrimitive)?.content?.takeIf { ID.matches(it) } ?: newId(rnd)
        e["id"] = JsonPrimitive(id)
        return JsonObject(e)
    }
}
