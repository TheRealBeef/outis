package dev.outis.app.feature.settings

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull

/**
 * Field kinds of src/settings/schema.py `kind_of` (module docstring): bool, int, float, choice
 * (with `switch` = [off, on] shown as a switch), text, textarea, lines, secret, json, role.
 * Anything else is [UNKNOWN] and shows "Edit on web".
 */
enum class FieldKind(val wire: String) {
    BOOL("bool"), INT("int"), FLOAT("float"), CHOICE("choice"), TEXT("text"), TEXTAREA("textarea"),
    LINES("lines"), SECRET("secret"), JSON("json"), ROLE("role"), UNKNOWN("");

    companion object {
        fun of(wire: String?): FieldKind = entries.firstOrNull { it.wire == wire && it != UNKNOWN } ?: UNKNOWN
    }
}

data class Choice(val value: JsonElement, val label: String)

/** One `entries` row of a per-type choice map (draft_cards_mode). */
data class MapEntry(val key: String, val label: String, val default: JsonElement?)

/**
 * One key's spec from `GET /api/auth/settings/specs` (src/settings/schema.py:675-713 `spec`):
 * `{key, label, kind, default?, choices?, switch?, min?, max?, step?, unit?, max_length?, card?,
 * advanced?, protected, entries?}`. Secrets come without `default`.
 */
data class SettingSpec(
    val key: String,
    val label: String,
    val kind: FieldKind,
    val rawKind: String,
    val default: JsonElement?,
    val choices: List<Choice> = emptyList(),
    /** (value when off, value when on) for a choice shown as a switch. */
    val switch: Pair<JsonElement, JsonElement>? = null,
    val min: Double? = null,
    val max: Double? = null,
    val step: Double? = null,
    val unit: String? = null,
    val maxLength: Int? = null,
    val card: String? = null,
    /** The agent may not change it (src/settings/store.py AGENT_PROTECTED_SETTING_KEYS). */
    val protected: Boolean = false,
    val entries: List<MapEntry> = emptyList(),
    /** Stored value = shown value × [scale] (a seconds setting shown in minutes, cardDefs.js `scale`). */
    val scale: Int = 1,
    /** One-line help (the web's cardDefs.js row `hint`, served by schema.spec). */
    val hint: String? = null,
    /** Shown in the card's closed "Advanced" group (schema.py ADVANCED). */
    val advanced: Boolean = false,
    /** The card's heading as the web titles it (schema.py CARD_TITLES, spec `card_title`). */
    val servedCardTitle: String? = null,
    /** Bookkeeping or widget-only key (schema.py INTERNAL): never a generic row. */
    val internal: Boolean = false,
    /** The web settings page of the key's section (schema.spec `tab`): groups pages without `/sections`. */
    val tab: String? = null,
    /** The key's server section (schema.spec `section`), with [tab]. */
    val section: String? = null,
    /** The section's heading and place in sections.SECTIONS (spec `section_label` / `section_order`). */
    val sectionLabel: String? = null,
    val sectionOrder: Int? = null,
) {
    /** What the native screen draws for this key. */
    val control: Control
        get() = when {
            kind == FieldKind.BOOL || switch != null -> Control.SWITCH
            kind == FieldKind.CHOICE -> Control.CHOICE
            kind == FieldKind.INT || kind == FieldKind.FLOAT -> Control.NUMBER
            kind == FieldKind.TEXT -> Control.TEXT
            kind == FieldKind.TEXTAREA -> Control.TEXTAREA
            kind == FieldKind.LINES -> Control.LINES
            kind == FieldKind.SECRET -> Control.SECRET
            kind == FieldKind.JSON && entries.isNotEmpty() && choices.isNotEmpty() -> Control.CHOICE_MAP
            kind == FieldKind.ROLE -> Control.READ_ONLY
            else -> Control.WEB_ONLY
        }

    enum class Control { SWITCH, CHOICE, NUMBER, TEXT, TEXTAREA, LINES, SECRET, CHOICE_MAP, READ_ONLY, WEB_ONLY }

    /** The served card title, else the part after the dot of `card` ("lookout.when" -> "When"). */
    val cardTitle: String?
        get() = servedCardTitle ?: card?.substringAfter('.')?.let(::humanise)
}

/** One card on a generic page: everyday rows, then the rows of its closed "Advanced" group. */
data class CardBlock(val title: String?, val everyday: List<SettingSpec>, val advanced: List<SettingSpec>, val card: String? = null)

object SettingsCards {
    /** Specs grouped by card (first-seen order), each split by the spec's `advanced` flag; cardless keys under [fallbackTitle]. */
    fun blocks(specs: List<SettingSpec>, fallbackTitle: String? = null): List<CardBlock> =
        specs.groupBy { it.cardTitle ?: fallbackTitle }.map { (title, list) ->
            CardBlock(title, list.filterNot { it.advanced }, list.filter { it.advanced }, list.firstNotNullOfOrNull { it.card })
        }
}

/** One server section (`/settings/sections`): its keys and the web settings tab it belongs to. */
data class SettingsSection(val id: String, val label: String, val tab: String, val keys: List<String>)

/**
 * A settings page: the sections of one web tab ([parts], admins) or a card group. [nativeRoute] = an admin
 * screen draws these keys (the page is not listed, search still finds its keys).
 */
data class SettingsPage(
    val id: String,
    val label: String,
    val keys: List<String>,
    val parts: List<SettingsSection> = listOf(SettingsSection(id, label, id, keys)),
    val nativeRoute: String? = null,
)

/** How server sections map onto Android pages: one page per web tab, as the web's panels. */
object SettingsTabs {
    /** Web panel labels (static/js/settings/registry.js); "users" holds only the public URL and About. */
    val LABELS = mapOf(
        "tools" to "Agent Tools", "trust" to "Security", "search" to "Research & Web", "library" to "Library & Wiki",
        "memory" to "Memory & Skills", "voice" to "Voice", "email" to "Email", "automations" to "Automations",
        "notifications" to "Notifications", "lookout" to "Lookout", "setup" to "Wizards", "users" to "Public URL & about",
        "personas" to "Personas", "roles" to "Roles", "hosts" to "Hosts", "integrations" to "Integrations",
    )

    /** Tabs a native admin screen draws: tab -> (admin route, page label). */
    val NATIVE = mapOf(
        "roles" to ("roles" to "Roles"), "personas" to ("prompt" to "System prompt"),
        "integrations" to ("integrations" to "Integrations"), "hosts" to ("hosts" to "Hosts"),
    )
}

object SettingsParse {

    /** `{"specs": {key: spec}, "poll_seconds": n}` (src/app/routes/auth.py:1108-1118). Order as sent. */
    fun specs(root: JsonElement): List<SettingSpec> {
        val specs = (root as? JsonObject)?.get("specs") as? JsonObject ?: return emptyList()
        return specs.mapNotNull { (key, v) -> (v as? JsonObject)?.let { spec(key, it) } }
    }

    fun spec(key: String, o: JsonObject): SettingSpec {
        val rawKind = o.str("kind").orEmpty()
        val choices = (o["choices"] as? JsonArray).orEmpty().mapNotNull { c ->
            val co = c as? JsonObject ?: return@mapNotNull null
            Choice(co["value"] ?: JsonNull, co.str("label") ?: co["value"].display())
        }
        val sw = (o["switch"] as? JsonArray)?.takeIf { it.size == 2 }?.let { it[0] to it[1] }
        val entries = (o["entries"] as? JsonArray).orEmpty().mapNotNull { e ->
            val eo = e as? JsonObject ?: return@mapNotNull null
            val k = eo.str("key") ?: return@mapNotNull null
            MapEntry(k, eo.str("label") ?: humanise(k), eo["default"])
        }
        return SettingSpec(
            key = o.str("key") ?: key,
            label = o.str("label") ?: humanise(key),
            kind = FieldKind.of(rawKind),
            rawKind = rawKind,
            default = o["default"],
            choices = choices,
            switch = sw,
            min = o.num("min"),
            max = o.num("max"),
            step = o.num("step"),
            unit = o.str("unit")?.takeIf(String::isNotBlank),
            maxLength = o.num("max_length")?.toInt(),
            card = o.str("card"),
            protected = (o["protected"] as? JsonPrimitive)?.booleanOrNull ?: false,
            entries = entries,
            hint = o.str("hint")?.takeIf(String::isNotBlank),
            advanced = (o["advanced"] as? JsonPrimitive)?.booleanOrNull ?: false,
            servedCardTitle = o.str("card_title")?.takeIf(String::isNotBlank),
            internal = (o["internal"] as? JsonPrimitive)?.booleanOrNull ?: false,
            tab = o.str("tab")?.takeIf(String::isNotBlank),
            section = o.str("section")?.takeIf(String::isNotBlank),
            sectionLabel = o.str("section_label")?.takeIf(String::isNotBlank),
            sectionOrder = o.num("section_order")?.toInt(),
        ).let { sp -> display(o, sp.key)?.let { (scale, unit) -> sp.copy(scale = scale, unit = unit) } ?: sp }
    }

    /** The spec's `display {scale, unit}` (src/settings/schema.py DISPLAY_SCALES), else [DISPLAY_SCALES]. */
    private fun display(o: JsonObject, key: String): Pair<Int, String>? {
        val d = o["display"] as? JsonObject
        val scale = d?.num("scale")?.toInt()
        val unit = d?.str("unit")
        if (scale != null && scale > 0 && !unit.isNullOrBlank()) return scale to unit
        return DISPLAY_SCALES[key]
    }

    /**
     * Fallback for servers without `display`: key -> (stored per shown unit, shown unit), as
     * src/settings/schema.py DISPLAY_SCALES (timeouts stored in seconds, shown in minutes).
     */
    val DISPLAY_SCALES: Map<String, Pair<Int, String>> = mapOf(
        "automation_run_timeout_seconds" to (60 to "minutes"),
        "automation_idle_timeout_seconds" to (60 to "minutes"),
        "research_stall_timeout_seconds" to (60 to "minutes (0 = never)"),
        "organise_stall_timeout_seconds" to (60 to "minutes (0 = never)"),
        "organise_run_limit_seconds" to (60 to "minutes (0 = no limit)"),
    )

    /**
     * `GET /api/auth/settings/sections` (admin only; src/settings/sections.py `payload`):
     * `{sections: [{id, label, tab, keys: [{key, ...}], changed}]}`.
     */
    fun sections(root: JsonElement): List<SettingsSection> {
        val arr = (root as? JsonObject)?.get("sections") as? JsonArray ?: return emptyList()
        return arr.mapNotNull { s ->
            val so = s as? JsonObject ?: return@mapNotNull null
            val id = so.str("id") ?: return@mapNotNull null
            val keys = (so["keys"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonObject)?.str("key") }
            SettingsSection(id, so.str("label") ?: humanise(id), so.str("tab") ?: id, keys)
        }
    }

    /**
     * Pages for the settings list. With the server's sections (admins): one page per web tab, its sections
     * as [SettingsPage.parts] in server order, labelled as the web panel ([SettingsTabs]); tabs a native
     * screen owns come back with [SettingsPage.nativeRoute]. Without sections
     * (non-admins): the same pages from each spec's `tab`, all listed (read-only; no native admin screen);
     * specs without `tab` (older server): pages by card group (the part of `card` before the dot).
     * Keys nothing claims go to "Other"; internal keys go nowhere.
     */
    fun pages(specs: List<SettingSpec>, sections: List<SettingsSection>?): List<SettingsPage> {
        val shown = specs.filterNot { it.internal }.map { it.key }
        val known = shown.toSet()
        val out = mutableListOf<SettingsPage>()
        val placed = mutableSetOf<String>()
        val fromSpecs = sections.isNullOrEmpty() && specs.any { it.tab != null }
        val parts = if (fromSpecs) {
            specs.filter { it.tab != null && !it.internal }.groupBy { it.tab!! to (it.section ?: it.tab) }.entries
                .sortedBy { (_, list) -> list.first().sectionOrder ?: Int.MAX_VALUE }
                .map { (ids, list) -> SettingsSection(ids.second, list.first().sectionLabel ?: humanise(ids.second), ids.first, list.map { it.key }) }
        } else sections
        if (!parts.isNullOrEmpty()) {
            val byTab = LinkedHashMap<String, MutableList<SettingsSection>>()
            for (s in parts) {
                val keys = s.keys.filter { it in known && it !in placed }
                if (keys.isEmpty()) continue
                placed += keys
                byTab.getOrPut(s.tab) { mutableListOf() } += s.copy(keys = keys)
            }
            for ((tab, tabParts) in byTab) {
                val native = SettingsTabs.NATIVE[tab]
                val label = (if (fromSpecs) null else native?.second) ?: SettingsTabs.LABELS[tab] ?: tabParts.first().label
                out += SettingsPage(tab, label, tabParts.flatMap { it.keys }, tabParts, native?.first.takeUnless { fromSpecs })
            }
        } else {
            val byGroup = LinkedHashMap<String, MutableList<String>>()
            for (sp in specs) {
                if (sp.internal) continue
                val g = sp.card?.substringBefore('.') ?: continue
                byGroup.getOrPut(g) { mutableListOf() } += sp.key
            }
            for ((g, keys) in byGroup) {
                placed += keys
                out += SettingsPage(g, humanise(g), keys)
            }
        }
        val rest = shown.filter { it !in placed }
        if (rest.isNotEmpty()) out += SettingsPage("other", "Other", rest)
        return out
    }

    /** The page that shows [id]: a page id or one of its sections (deep links name sections). */
    fun pageOf(pages: List<SettingsPage>, id: String): SettingsPage? =
        pages.firstOrNull { it.id == id } ?: pages.firstOrNull { p -> p.parts.any { it.id == id } }

    /** Values from `GET /api/auth/settings` (src/app/routes/auth.py:976-989): a flat object. */
    fun values(root: JsonElement): Map<String, JsonElement> = (root as? JsonObject).orEmpty()
}

/** One search hit: the page and the key. */
data class SearchHit(val page: SettingsPage, val spec: SettingSpec)

object SettingsSearch {
    /**
     * Every setting whose label, key, card or page name contains all words of [query]
     * (case-insensitive); empty query = nothing. Choice labels match too ("SearXNG" finds the
     * search provider).
     */
    fun filter(query: String, pages: List<SettingsPage>, specs: Map<String, SettingSpec>): List<SearchHit> {
        val words = query.lowercase().split(Regex("\\s+")).filter(String::isNotEmpty)
        if (words.isEmpty()) return emptyList()
        val out = mutableListOf<SearchHit>()
        for (page in pages) {
            for (k in page.keys) {
                val sp = specs[k] ?: continue
                val hay = buildString {
                    append(sp.label).append(' ').append(sp.key).append(' ').append(sp.key.replace('_', ' '))
                    append(' ').append(sp.cardTitle.orEmpty()).append(' ').append(page.label)
                    sp.choices.forEach { append(' ').append(it.label) }
                }.lowercase()
                if (words.all { it in hay }) out += SearchHit(page, sp)
            }
        }
        return out
    }
}

fun humanise(id: String): String {
    val t = id.replace('_', ' ').replace('-', ' ').trim()
    return t.replaceFirstChar { it.uppercase() }
}

internal fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.content
internal fun JsonObject.num(k: String): Double? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.doubleOrNull

/** A JSON value as one line of text for summaries. */
fun JsonElement?.display(): String = when (this) {
    null, JsonNull -> ""
    is JsonPrimitive -> contentOrNull ?: ""
    is JsonArray -> joinToString(", ") { it.display() }
    is JsonObject -> entries.joinToString(", ") { "${it.key}: ${it.value.display()}" }
}

/** JSON equality the web uses (`_same`: JSON.stringify), with 1 == 1.0 for numbers. */
fun sameJson(a: JsonElement?, b: JsonElement?): Boolean {
    if (a == null || b == null) return a == b
    if (a is JsonPrimitive && b is JsonPrimitive && !a.isString && !b.isString) {
        val x = a.doubleOrNull
        val y = b.doubleOrNull
        if (x != null && y != null) return x == y
    }
    return a == b
}

/** Typed values from what the user entered, checked like static/js/settings/kit.js fieldFromSpec. */
object SettingInput {
    sealed interface Parsed {
        data class Ok(val value: JsonElement) : Parsed
        data class Bad(val message: String) : Parsed
    }

    private fun fmt(d: Double): String = if (d == Math.floor(d) && !d.isInfinite()) d.toLong().toString() else d.toString()

    /** int / float within min..max (kit.js:195-233); whole numbers for int. A scaled key is typed in its shown unit. */
    fun number(spec: SettingSpec, text: String): Parsed {
        val whole = spec.kind == FieldKind.INT
        val sc = spec.scale.coerceAtLeast(1).toDouble()
        val range = if (spec.min != null && spec.max != null) " from ${fmt(spec.min / sc)} to ${fmt(spec.max / sc)}" else ""
        val what = if (whole && sc == 1.0) "a whole number" else "a number"
        val t = text.trim()
        if (t.isEmpty()) return Parsed.Bad("Enter $what$range.")
        val shown = t.toDoubleOrNull() ?: return Parsed.Bad("${spec.label} must be $what$range.")
        if (shown.isNaN() || shown.isInfinite()) return Parsed.Bad("${spec.label} must be $what$range.")
        val d = if (sc == 1.0) shown else Math.round(shown * sc).toDouble()
        if (whole && d != Math.floor(d)) return Parsed.Bad("${spec.label} must be $what$range.")
        if ((spec.min != null && d < spec.min) || (spec.max != null && d > spec.max)) return Parsed.Bad("${spec.label} must be $what$range.")
        return Parsed.Ok(if (whole) JsonPrimitive(d.toLong()) else JsonPrimitive(d))
    }

    /** text / textarea / secret: trimmed except textarea (settings_schema._text), max_length checked. */
    fun text(spec: SettingSpec, text: String): Parsed {
        val v = if (spec.kind == FieldKind.TEXTAREA) text else text.trim()
        val max = spec.maxLength
        if (max != null && v.length > max) return Parsed.Bad("At most $max characters.")
        return Parsed.Ok(JsonPrimitive(v))
    }

    /** lines: one entry per line, blanks dropped (kit.js:234-246). */
    fun lines(text: String): Parsed =
        Parsed.Ok(JsonArray(text.split('\n').map(String::trim).filter(String::isNotEmpty).distinct().map { JsonPrimitive(it) }))

    /** What an editor shows for the current value. */
    fun editText(spec: SettingSpec, value: JsonElement?): String = when (spec.kind) {
        FieldKind.LINES -> (value as? JsonArray)?.joinToString("\n") { it.display() }.orEmpty()
        FieldKind.SECRET -> ""
        FieldKind.INT, FieldKind.FLOAT -> (value as? JsonPrimitive)?.doubleOrNull?.let { fmt(it / spec.scale.coerceAtLeast(1)) }.orEmpty()
        else -> value.display()
    }

    /** One-line summary of the value for the row. */
    fun summary(spec: SettingSpec, value: JsonElement?): String = when (spec.control) {
        SettingSpec.Control.SWITCH -> ""
        SettingSpec.Control.CHOICE ->
            spec.choices.firstOrNull { sameJson(it.value, value) }?.label
                ?: if (value == null) "" else "Saved: ${value.display().ifEmpty { "(empty)" }}"
        SettingSpec.Control.NUMBER -> {
            val n = editText(spec, value)
            if (n.isEmpty()) "" else n + (spec.unit?.let { " $it" } ?: "")
        }
        SettingSpec.Control.SECRET -> if (value.display().isNotEmpty()) "Set" else "Not set"
        SettingSpec.Control.LINES -> {
            val n = (value as? JsonArray)?.size ?: 0
            if (n == 0) "None" else (value as JsonArray).take(2).joinToString(", ") { it.display() } + if (n > 2) " (+${n - 2})" else ""
        }
        SettingSpec.Control.CHOICE_MAP -> {
            val o = value as? JsonObject
            spec.entries.joinToString(", ") { e ->
                val v = o?.get(e.key) ?: e.default
                "${e.label}: " + (spec.choices.firstOrNull { sameJson(it.value, v) }?.label ?: v.display())
            }
        }
        else -> value.display().lineSequence().firstOrNull().orEmpty().ifEmpty { "(empty)" }.take(120)
    }

    /** Switch state of a bool / switch-choice value. */
    fun isOn(spec: SettingSpec, value: JsonElement?): Boolean {
        val sw = spec.switch
        return if (sw != null) sameJson(value, sw.second) else (value as? JsonPrimitive)?.booleanOrNull == true
    }

    fun switchValue(spec: SettingSpec, on: Boolean): JsonElement {
        val sw = spec.switch
        return if (sw != null) (if (on) sw.second else sw.first) else JsonPrimitive(on)
    }

    /** Changed from its default (secrets have no default to compare with). */
    fun changed(spec: SettingSpec, value: JsonElement?): Boolean =
        spec.default != null && value != null && !sameJson(spec.default, value)
}

/** Where a key the generic row cannot edit is edited natively (an admin page of Settings). */
object SettingsNav {
    /** Fallback lists Settings > Roles edits per role (src/models/hosts.py role fallbacks). */
    val FALLBACKS = setOf("main_model_fallbacks", "utility_model_fallbacks", "vision_model_fallbacks", "reviewer_model_fallbacks")

    /** (admin route id, page label) or null when only the web edits it. */
    fun nativePage(spec: SettingSpec): Pair<String, String>? = when {
        spec.kind == FieldKind.ROLE || spec.key in FALLBACKS -> "roles" to "Roles"
        spec.key.startsWith("agent_prompt_") || spec.key.startsWith("agent_system_prompt") -> "prompt" to "System prompt"
        spec.key == "agent_disabled_tools" || spec.key == "disabled_tools" -> "tools" to "Tools"
        spec.key in LOOKOUT_SHEET_KEYS -> LOOKOUT_SHEET to "Lookout options"
        else -> null
    }

    /** Route of the Lookout pane's options sheet (chat/drawer/LookoutPane.kt `LookoutSettingsSheet`). */
    const val LOOKOUT_SHEET = "lookout_sheet"
    private val LOOKOUT_SHEET_KEYS = setOf("lookout_feedback", "lookout_actions_off", "lookout_pane_auto", "lookout_instructions")
}
