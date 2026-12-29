package dev.outis.app.feature.theme

import dev.outis.app.core.ui.ThemeTokens
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** A theme the picker shows: a built-in or one of the user's presets (`custom-themes` pref). */
data class ThemeChoice(val name: String, val label: String, val tokens: ThemeTokens, val custom: Boolean, val colors: JsonObject)

/**
 * The built-in themes, copied from static/js/ui/theme/catalog.js `THEMES` (and their labels,
 * `THEME_LABELS`). The web is the source; a new built-in there shows up here as soon as it is in
 * the user's saved `theme` pref (its colours travel with the record).
 */
object ThemeCatalog {
    /** catalog.js DEFAULT_THEME. */
    const val DEFAULT = "beef"

    private val BUILT_IN: List<Pair<String, Array<String>>> = listOf(
        "beef" to arrayOf("#1c2a38", "#d0e4e1", "#111a23", "#717981", "#ff7449"),
        "dark" to arrayOf("#282c34", "#9cdef2", "#111111", "#62808d", "#f28b93"),
        "light" to arrayOf("#f3f5f7", "#1f2a33", "#ffffff", "#7d8995", "#a52f42"),
        "paper" to arrayOf("#f4eee1", "#2f2519", "#fbf7ee", "#8c7b60", "#953a1b"),
        "contrast" to arrayOf("#000000", "#ffffff", "#0d0d0d", "#9a9a9a", "#ff6b5e"),
        "terminal" to arrayOf("#0b1110", "#b8e6c1", "#060a09", "#3f7a55", "#2fb35f"),
        "gpt" to arrayOf("#212121", "#ececec", "#171717", "#7a7a7a", "#a0a0a0"),
        "claude" to arrayOf("#1f1e1b", "#f5f1e8", "#2b2926", "#7a7166", "#ea8a6b"),
        "cyberpunk" to arrayOf("#140f22", "#e6dcff", "#1d1530", "#7a5fb0", "#f2559f"),
        "blueprint" to arrayOf("#10263b", "#e8f1f5", "#0b1d2e", "#5f8ba3", "#e8a33a"),
        "cute" to arrayOf("#fff4f7", "#5a2c41", "#fffafc", "#b07a91", "#a2305a"),
    )
    private val LABELS = mapOf("beef" to "Real Beef", "dark" to "Original", "gpt" to "GPT", "contrast" to "High contrast")

    /** ui/theme/tokens.js PRESET_DIFFS `font` of the built-ins that set one (others: [DEFAULT_FONT]). */
    private val PRESET_FONTS = mapOf("beef" to "worksans", "paper" to "serif", "gpt" to "sans", "claude" to "sans", "cute" to "sans",
        "terminal" to "mono", "cyberpunk" to "mono")

    /** tokens.js DEFAULT_FONT: Real Beef fonts (Work Sans, Figtree headings) unless a theme or the user picks another. */
    const val DEFAULT_FONT = "worksans"

    /**
     * The look's `font` of a saved `theme` record (tokens.js resolveLook: the record's own, else its
     * built-in's preset, else [DEFAULT_FONT]); no record = the default theme's.
     */
    fun fontOfRecord(record: JsonElement?): String {
        val o = record as? JsonObject ?: return PRESET_FONTS[DEFAULT] ?: DEFAULT_FONT
        (o["font"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.takeIf { it.isNotEmpty() }?.let { return it }
        val name = (o["name"] as? JsonPrimitive)?.content
        return PRESET_FONTS[name] ?: DEFAULT_FONT
    }

    fun label(name: String): String = LABELS[name] ?: name.replaceFirstChar { it.uppercase() }

    fun colorsJson(c: Array<String>): JsonObject = JsonObject(
        listOf("bg", "fg", "panel", "border", "red").zip(c.toList()).associate { (k, v) -> k to JsonPrimitive(v) },
    )

    val builtIns: List<ThemeChoice> by lazy {
        BUILT_IN.map { (name, c) ->
            ThemeChoice(name, label(name), ThemeTokens.fromHex(c[0], c[1], c[2], c[3], c[4])!!, false, colorsJson(c))
        }
    }

    fun builtIn(name: String): ThemeChoice? = builtIns.firstOrNull { it.name == name }

    /** Tokens of a `colors` object (`{bg, fg, panel, border, red, advanced?}`). */
    fun tokensOf(colors: JsonElement?): ThemeTokens? {
        val o = colors as? JsonObject ?: return null
        fun s(k: String) = (o[k] as? JsonPrimitive)?.takeIf { it.isString }?.content
        return ThemeTokens.fromHex(s("bg"), s("fg"), s("panel"), s("border"), s("red"))
    }

    /**
     * The tokens for a saved `theme` pref record (static/js/ui/theme/index.js:985-1013 `save`:
     * `{name, colors, ...}`): a built-in by name, else the record's own colours, else the default.
     */
    fun tokensOfRecord(record: JsonElement?): ThemeTokens {
        val o = record as? JsonObject ?: return ThemeTokens.Default
        val name = (o["name"] as? JsonPrimitive)?.content
        return tokensOf(o["colors"]) ?: name?.let { builtIn(it)?.tokens } ?: ThemeTokens.Default
    }

    /**
     * "Follow system": the record's theme when its light / dark already matches [systemDark]; else its
     * variant by name (`<base>-light` / `<base>-dark`, or `<base>` itself, among [customs] and the built-ins,
     * the default pair for the default / `dark` / `light`); else the built-in `light` / the default
     * (mode.js DEFAULT_PICKS).
     */
    fun forSystem(record: JsonElement?, customs: List<ThemeChoice>, systemDark: Boolean): ThemeTokens {
        val current = tokensOfRecord(record)
        if (current.isLight != systemDark) return current
        val name = ((record as? JsonObject)?.get("name") as? JsonPrimitive)?.content.orEmpty().lowercase()
        val base = name.removeSuffix("-light").removeSuffix("-dark")
        val want = if (systemDark) "dark" else "light"
        val pick = if (systemDark) DEFAULT else "light"
        val names = buildList {
            if (base.isNotEmpty()) { add("$base-$want"); add(base) }
            if (base == DEFAULT || base == "dark" || base == "light" || base.isEmpty()) add(pick)
        }
        val all = customs + builtIns
        for (n in names) {
            val hit = all.firstOrNull { it.name.lowercase() == n && it.tokens.isLight != systemDark }
            if (hit != null) return hit.tokens
        }
        return builtIn(pick)!!.tokens
    }

    /** The user's presets from the `custom-themes` pref (`{name: colors}`), built-in names skipped. */
    fun customs(value: JsonElement?): List<ThemeChoice> {
        val o = value as? JsonObject ?: return emptyList()
        return o.mapNotNull { (name, c) ->
            if (builtIn(name) != null) return@mapNotNull null
            val colors = c as? JsonObject ?: return@mapNotNull null
            val t = tokensOf(colors) ?: return@mapNotNull null
            val label = (colors["label"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: name
            ThemeChoice(name, label, t, true, colors)
        }
    }
}
